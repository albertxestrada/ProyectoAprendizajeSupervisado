"""
Integración jerárquica de las probabilidades fuera de pliegue (`oof_probs.parquet`, C7)
como variables predictoras adicionales del regresor (`I1`, `PLAN_v2.md` §5.4 y §10).

Garantías clave (`Principios 2, 4 y 6` de `PLAN_v2.md`):
  1. Unión estricta 1:1 por clave oficial (`FLIGHT_KEY` con `OriginAirportID` si está
     presente en ambas tablas, o `DEFAULT_KEY_COLS` de 6 columnas en `datos-v2`), jamás
     por posición de fila, normalizando resolución de timestamps UTC y fechas.
  2. Soporte transparente para 5 clases (`Delay_Security` fusionada en `Delay_Carrier`,
     `D18`) o 6 clases, así como para `p_delay` y `1 - prob_OnTime`.
  3. Las tres configuraciones de `I1` (`none`, `binary_only`, `all_causes`) se entrenan y
     evalúan sobre **exactamente el mismo universo de filas y cortes activos**, aislando el
     efecto puro Δk en **RMSE** (principal) y **MedAE** (secundaria).
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Callable, Iterable, Literal, Sequence

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator

if str(Path(__file__).resolve().parents[2]) not in sys.path:
    sys.path.append(str(Path(__file__).resolve().parents[2]))

import config as _config
from src.regression.evaluate import evaluate_model_cv
from src.regression.io import LoadedSplit
from src.regression.metrics import paired_block_comparison
from src.regression.schema import DEFAULT_KEY_COLS
from src.regression.splits import ExpandingTemporalSplitter, TemporalBlock

ProbabilityMode = Literal["none", "binary_only", "all_causes"]
BINARY_PROB_COL: str = "prob_delay_binary"
KNOWN_CLASS_SUFFIXES: tuple[str, ...] = (
    "OnTime",
    "Delay_Carrier",
    "Delay_Weather",
    "Delay_NAS",
    "Delay_Security",
    "Delay_LateAircraft",
)


def resolve_oof_join_key(
    left_cols: Iterable[str],
    right_cols: Iterable[str],
    *,
    requested_key: Sequence[str] | None = None,
) -> tuple[str, ...]:
    """
    Determina la clave común de unión 1:1 entre `LoadedSplit` y `oof_probs.parquet`:
      1. Si se especifica `requested_key`, exige que esté en ambos lados.
      2. Si `config.FLIGHT_KEY` existe y sus columnas están en ambos lados, la usa
         (añadiendo `CRSDep_utc` si también figura en ambos lados para desambiguar dobles salidas).
      3. En caso contrario, usa `DEFAULT_KEY_COLS` (clave de 6 columnas de `datos-v2`).
    """
    l_set = set(left_cols)
    r_set = set(right_cols)
    common = l_set & r_set

    if requested_key is not None:
        req = tuple(requested_key)
        missing = [c for c in req if c not in common]
        if missing:
            raise ValueError(
                f"Faltan columnas de la clave de unión solicitada entre split y OOF: {missing}."
            )
        return req

    cfg_key = getattr(_config, "FLIGHT_KEY", None)
    if cfg_key:
        cfg_tuple = tuple(cfg_key)
        if set(cfg_tuple).issubset(common):
            if "CRSDep_utc" in common and "CRSDep_utc" not in cfg_tuple:
                return (*cfg_tuple, "CRSDep_utc")
            return cfg_tuple

    missing_def = [c for c in DEFAULT_KEY_COLS if c not in common]
    if missing_def:
        raise ValueError(
            f"No se pudo resolver clave común con `oof_probs`: faltan {missing_def}."
        )
    return DEFAULT_KEY_COLS


def _normalize_key_frame(df: pd.DataFrame, key_cols: Sequence[str]) -> pd.DataFrame:
    """Homogeneiza tipos de fecha/hora y texto en claves antes de `merge(validate='one_to_one')`."""
    out = df.loc[:, list(key_cols)].copy()
    for col in key_cols:
        if col == "FlightDate":
            s = pd.to_datetime(out[col], errors="raise")
            if s.dt.tz is not None:
                s = s.dt.tz_convert("UTC").dt.tz_localize(None)
            out[col] = s.dt.normalize().astype("datetime64[ns]")
        elif col.endswith("_utc"):
            out[col] = pd.to_datetime(out[col], utc=True, errors="raise").dt.as_unit("ns")
        elif pd.api.types.is_integer_dtype(out[col]) or col in (
            "Flight_Number_Reporting_Airline",
            "OriginAirportID",
            "DestAirportID",
        ):
            out[col] = pd.to_numeric(out[col], errors="raise").astype("int64")
        else:
            out[col] = out[col].astype(str)
    return out


def _detect_multiclass_prob_columns(df: pd.DataFrame, prob_prefix: str = "prob_") -> list[str]:
    """Localiza columnas multiclase `prob_<Clase>`, el formato C7 `p_<Clase>` o nombres directos."""
    prefixed = [
        c
        for c in df.columns
        if c.startswith(prob_prefix) and c not in (BINARY_PROB_COL, "prob_delay")
    ]
    if prefixed:
        return prefixed

    c7_prefixed = [
        c for c in df.columns if c.startswith("p_") and c != "p_delay"
    ]
    if c7_prefixed:
        return c7_prefixed

    direct = [c for c in KNOWN_CLASS_SUFFIXES if c in df.columns]
    if len(direct) >= 2:
        return direct
    raise ValueError(
        "No se encontraron columnas multiclase (`prob_*`, `p_*` o nombres de clase) en `oof_probs`."
    )


def load_and_validate_oof(
    oof_path: Path | str,
    key_cols: Sequence[str] | None = None,
    *,
    ontime_col: str = "prob_OnTime",
    sum_tol: float = 2e-3,
) -> pd.DataFrame:
    """
    Lee y valida el artefacto `oof_probs.parquet` entregado por `C7`:
      - Verifica existencia de clave única sin duplicados ni nulos.
      - Normaliza `p_<Clase>` (formato C7), nombres de clase directos o `prob_<Clase>`
        al esquema interno `prob_<Clase>`, exige valores finitos en `[0, 1]`
        y comprueba que las probabilidades multiclase sumen `1 ± sum_tol` (5 o 6 clases).
      - Calcula `prob_delay_binary = 1.0 - prob_OnTime` en `float32` (y si `p_delay` viene
        presente, comprueba consistencia frente a `1 - prob_OnTime`).
    """
    p = Path(oof_path)
    if not p.is_file():
        raise FileNotFoundError(
            f"No existe el archivo de probabilidades fuera de pliegue en '{p}'."
        )
    raw = pd.read_parquet(p)
    if raw.empty:
        raise ValueError("El archivo `oof_probs.parquet` está vacío.")

    resolved_key = resolve_oof_join_key(raw.columns, raw.columns, requested_key=key_cols)
    norm_keys = _normalize_key_frame(raw, resolved_key)
    if norm_keys.isna().any().any():
        raise ValueError("La clave de vuelo en `oof_probs` contiene valores nulos.")
    n_dup = int(norm_keys.duplicated().sum())
    if n_dup > 0:
        raise ValueError(
            f"Se encontraron {n_dup} claves de vuelo duplicadas en `oof_probs`."
        )

    raw_mc_cols = _detect_multiclass_prob_columns(raw)
    rename_map: dict[str, str] = {}
    mc_cols: list[str] = []
    for col in raw_mc_cols:
        if col.startswith("prob_"):
            target_name = col
        elif col.startswith("p_"):
            target_name = f"prob_{col.removeprefix('p_')}"
        else:
            target_name = f"prob_{col}"
        rename_map[col] = target_name
        mc_cols.append(target_name)

    work = raw.rename(columns=rename_map).copy()
    for k_col in resolved_key:
        work[k_col] = norm_keys[k_col].to_numpy()

    if ontime_col not in mc_cols:
        raise ValueError(
            f"Falta la columna puntual '{ontime_col}' en `oof_probs`; encontradas {mc_cols}."
        )
    if len(mc_cols) not in (5, 6):
        raise ValueError(
            f"Se esperaban 5 o 6 clases operadas en `oof_probs` (D18); encontradas {len(mc_cols)}: {mc_cols}."
        )

    # Validar filas con predicción OOF presente (permitiendo filas NaN solo si están todas NaN, que se filtran al unir)
    any_present = work[mc_cols].notna().any(axis=1)
    all_present = work[mc_cols].notna().all(axis=1)
    if not (any_present == all_present).all():
        raise ValueError(
            "Filas con probabilidades parcialmente nulas detectadas en `oof_probs`."
        )
    valid_mask = all_present.to_numpy()
    if not valid_mask.any():
        raise ValueError("Ninguna fila de `oof_probs` contiene probabilidades no nulas.")

    mat = work.loc[valid_mask, mc_cols].to_numpy(dtype="float64")
    if not np.isfinite(mat).all():
        raise ValueError("Valores infinitos detectados en las probabilidades de `oof_probs`.")
    if (mat < -1e-4).any() or (mat > 1.0 + 1e-4).any():
        raise ValueError(
            f"Probabilidades fuera de rango [0, 1] en `oof_probs` "
            f"(min={mat.min():.4f}, max={mat.max():.4f})."
        )

    row_sums = mat.sum(axis=1)
    max_dev = float(np.max(np.abs(row_sums - 1.0)))
    if max_dev > sum_tol:
        raise ValueError(
            f"Las probabilidades multiclase de `oof_probs` no suman 1 (desviación máx {max_dev:.5f} > {sum_tol})."
        )

    clipped = np.clip(mat, 0.0, 1.0).astype("float32")
    clean = work.loc[valid_mask, list(resolved_key)].copy().reset_index(drop=True)
    for j, col in enumerate(mc_cols):
        clean[col] = clipped[:, j]

    ontime_vals = clean[ontime_col].to_numpy(dtype="float64")
    bin_delay = np.clip(1.0 - ontime_vals, 0.0, 1.0).astype("float32")

    if "p_delay" in work.columns:
        given_p = pd.to_numeric(work.loc[valid_mask, "p_delay"], errors="raise").to_numpy(dtype="float64")
        if np.max(np.abs(given_p - bin_delay)) > sum_tol:
            raise ValueError(
                "Inconsistencia en `oof_probs`: `p_delay` no coincide con `1 - prob_OnTime`."
            )
    clean[BINARY_PROB_COL] = bin_delay

    for provenance_col in ("oof_fold", "oof_month"):
        if provenance_col in work.columns:
            clean[provenance_col] = (
                work.loc[valid_mask, provenance_col].astype(str).to_numpy()
            )

    clean.attrs["multiclass_prob_cols"] = tuple(mc_cols)
    clean.attrs["key_cols"] = tuple(resolved_key)
    return clean


def attach_oof_probabilities(
    split_info: LoadedSplit,
    oof_df: pd.DataFrame,
    mode: ProbabilityMode,
    *,
    ontime_col: str = "prob_OnTime",
) -> tuple[LoadedSplit, dict]:
    """
    Une 1:1 `split_info` con `oof_df` por la clave de vuelo resuelta y proyecta el
    mismo subconjunto exacto de vuelos cubiertos por `oof_df` para los tres modos:
      - `'none'`: 0 columnas de probabilidad (línea base sobre exactamente las mismas filas).
      - `'binary_only'`: añade únicamente `(prob_delay_binary,)`.
      - `'all_causes'`: añade todas las probabilidades multiclase (`prob_OnTime`, `prob_Delay_*`).
    """
    if mode not in ("none", "binary_only", "all_causes"):
        raise ValueError(
            f"Modo OOF inválido '{mode}'; usa 'none', 'binary_only' o 'all_causes'."
        )

    # Reunir posibles columnas de clave presentes en `keys` o `meta`
    left_key_pool = pd.concat(
        [
            split_info.keys,
            split_info.meta[
                [c for c in split_info.meta.columns if c not in split_info.keys.columns]
            ],
        ],
        axis=1,
    )
    join_key = resolve_oof_join_key(left_key_pool.columns, oof_df.columns)

    left_norm = _normalize_key_frame(left_key_pool, join_key)
    left_norm["__row_pos__"] = np.arange(len(split_info.X), dtype="int64")

    mc_cols = [
        c
        for c in oof_df.columns
        if c.startswith("prob_") and c != BINARY_PROB_COL
    ]
    if not mc_cols:
        raise ValueError("`oof_df` no contiene columnas `prob_<Clase>` validadas.")

    if BINARY_PROB_COL not in oof_df.columns:
        if ontime_col not in oof_df.columns:
            raise ValueError(f"Falta '{BINARY_PROB_COL}' y '{ontime_col}' en `oof_df`.")
        oof_work = oof_df.copy()
        oof_work[BINARY_PROB_COL] = (1.0 - oof_work[ontime_col]).astype("float32")
    else:
        oof_work = oof_df

    right_norm = _normalize_key_frame(oof_work, join_key)
    extra_oof_cols = [*mc_cols, BINARY_PROB_COL] + (
        ["oof_fold"] if "oof_fold" in oof_work.columns else []
    )
    for col in extra_oof_cols:
        right_norm[col] = oof_work[col].to_numpy()

    merged = left_norm.merge(
        right_norm,
        on=list(join_key),
        how="inner",
        validate="one_to_one",
    )
    if merged.empty:
        raise ValueError(
            "La unión 1:1 entre `split_info` y `oof_probs` produjo 0 filas coincidentes."
        )

    # Preservar el orden exacto de `split_info`
    merged = merged.sort_values("__row_pos__", kind="mergesort").reset_index(drop=True)
    pos = merged["__row_pos__"].to_numpy(dtype="int64")

    if mode == "none":
        selected_probs: tuple[str, ...] = ()
    elif mode == "binary_only":
        selected_probs = (BINARY_PROB_COL,)
    else:
        selected_probs = tuple(mc_cols)

    base_X = split_info.X.iloc[pos].reset_index(drop=True)
    # Quitar cualquier prob_* previa antes de adjuntar las del modo elegido
    clean_cols = [c for c in base_X.columns if not c.startswith("prob_")]
    X_out = base_X.loc[:, clean_cols].copy()
    for p_col in selected_probs:
        X_out[p_col] = merged[p_col].to_numpy(dtype="float32")

    meta_out = split_info.meta.iloc[pos].reset_index(drop=True).copy()
    if "oof_fold" in merged.columns:
        meta_out["oof_fold"] = merged["oof_fold"].to_numpy()

    out_split = LoadedSplit(
        X=X_out,
        y=split_info.y.iloc[pos].reset_index(drop=True),
        keys=split_info.keys.iloc[pos].reset_index(drop=True),
        dates=split_info.dates.iloc[pos].reset_index(drop=True),
        meta=meta_out,
        feature_names=tuple(X_out.columns),
        prob_cols=selected_probs,
        ignored_columns=split_info.ignored_columns,
        quarantined_rows=split_info.quarantined_rows,
    )
    audit = {
        "mode": mode,
        "join_key": join_key,
        "input_rows": int(len(split_info.X)),
        "oof_rows": int(len(oof_work)),
        "matched_rows": int(len(pos)),
        "coverage_ratio": float(len(pos) / max(1, len(split_info.X))),
        "prob_cols": selected_probs,
    }
    return out_split, audit


def _active_splitter_for_oof(
    dates: pd.Series,
    splitter: ExpandingTemporalSplitter,
    *,
    require_all_blocks: bool = False,
) -> tuple[ExpandingTemporalSplitter, list[str]]:
    """
    Filtra bloques donde el universo con cobertura OOF tenga `n_train > 0` y `n_val > 0`
    (p. ej., si `oof_probs` arranca en `2024-04` según `PLAN_v2 §5.4`, `corte_1` cuyo
    `train_end = 2024-03-30` queda sin entrenamiento OOF y se reporta explícitamente).
    """
    norm = pd.to_datetime(dates).dt.normalize().to_numpy()
    kept: list[TemporalBlock] = []
    skipped: list[str] = []

    for blk in splitter.blocks:
        if blk.train_start is not None:
            tr = (norm >= blk.train_start.to_datetime64()) & (norm <= blk.train_end.to_datetime64())
        else:
            tr = norm <= blk.train_end.to_datetime64()
        va = (norm >= blk.val_start.to_datetime64()) & (norm <= blk.val_end.to_datetime64())
        if int(tr.sum()) > 0 and int(va.sum()) > 0:
            kept.append(blk)
        else:
            skipped.append(blk.name)

    if require_all_blocks and skipped:
        raise ValueError(
            f"Los cortes {skipped} quedaron sin cobertura OOF en entrenamiento o validación."
        )
    if not kept:
        raise ValueError("Ningún corte temporal tiene simultáneamente train y val con cobertura OOF.")

    active = ExpandingTemporalSplitter(
        dates=dates,
        blocks=kept,
        gap_days=splitter.gap_days,
        max_allowed_date=splitter.max_allowed_date,
    )
    return active, skipped


def compare_with_and_without_oof(
    model_builder: Callable[[tuple[str, ...]], BaseEstimator],
    split_info: LoadedSplit,
    oof_df: pd.DataFrame,
    splitter: ExpandingTemporalSplitter,
    *,
    modes: Sequence[ProbabilityMode] = ("none", "binary_only", "all_causes"),
    require_all_blocks: bool = False,
) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """
    Ejecuta el experimento central de `PLAN_v2 · I1`:
    evalúa el mismo regresor bajo `(1) none`, `(2) binary_only` y `(3) all_causes`
    sobre exactamente las mismas filas y cortes, devolviendo `(summary_df, per_block_df, deltas)`.
    """
    per_block_parts: list[pd.DataFrame] = []
    summary_rows: list[dict] = []
    active_splitter: ExpandingTemporalSplitter | None = None
    skipped_blocks: list[str] = []

    for mode in modes:
        mode_split, audit = attach_oof_probabilities(split_info, oof_df, mode=mode)
        if active_splitter is None:
            active_splitter, skipped_blocks = _active_splitter_for_oof(
                mode_split.dates, splitter, require_all_blocks=require_all_blocks
            )

        est = model_builder(mode_split.prob_cols)
        cv_res = evaluate_model_cv(f"reg_oof_{mode}", est, mode_split, active_splitter)
        pb = cv_res["per_block"].copy()
        pb.insert(1, "mode", mode)
        pb["n_prob_cols"] = len(mode_split.prob_cols)
        per_block_parts.append(pb)

        summary_rows.append(
            {
                "mode": mode,
                "n_prob_cols": len(mode_split.prob_cols),
                "prob_cols": ",".join(mode_split.prob_cols),
                "matched_rows": audit["matched_rows"],
                "val_rmse_mean": float(pb["val_rmse"].mean()),
                "val_rmse_std": float(pb["val_rmse"].std(ddof=0)),
                "val_median_ae_mean": float(pb["val_median_ae"].mean()),
                "val_median_ae_std": float(pb["val_median_ae"].std(ddof=0)),
                "val_mae_mean": float(pb["val_mae"].mean()),
                "val_r2_mean": float(pb["val_r2"].mean()),
                "fit_seconds_total": float(pb["fit_seconds"].sum()),
                "n_blocks": int(len(pb)),
            }
        )

    per_block_df = pd.concat(per_block_parts, ignore_index=True)
    summary_df = pd.DataFrame(summary_rows)

    deltas: dict = {"skipped_blocks": skipped_blocks}
    by_mode = {
        m: per_block_df.loc[per_block_df["mode"] == m].set_index("block")
        for m in modes
    }
    if "none" in by_mode and "binary_only" in by_mode:
        deltas["binary_vs_none_rmse"] = paired_block_comparison(
            by_mode["none"]["val_rmse"].to_dict(),
            by_mode["binary_only"]["val_rmse"].to_dict(),
            lower_is_better=True,
        )
        deltas["binary_vs_none_medae"] = paired_block_comparison(
            by_mode["none"]["val_median_ae"].to_dict(),
            by_mode["binary_only"]["val_median_ae"].to_dict(),
            lower_is_better=True,
        )
    if "none" in by_mode and "all_causes" in by_mode:
        deltas["all_causes_vs_none_rmse"] = paired_block_comparison(
            by_mode["none"]["val_rmse"].to_dict(),
            by_mode["all_causes"]["val_rmse"].to_dict(),
            lower_is_better=True,
        )
        deltas["all_causes_vs_none_medae"] = paired_block_comparison(
            by_mode["none"]["val_median_ae"].to_dict(),
            by_mode["all_causes"]["val_median_ae"].to_dict(),
            lower_is_better=True,
        )
    if "binary_only" in by_mode and "all_causes" in by_mode:
        deltas["all_causes_vs_binary_rmse"] = paired_block_comparison(
            by_mode["binary_only"]["val_rmse"].to_dict(),
            by_mode["all_causes"]["val_rmse"].to_dict(),
            lower_is_better=True,
        )
        deltas["all_causes_vs_binary_medae"] = paired_block_comparison(
            by_mode["binary_only"]["val_median_ae"].to_dict(),
            by_mode["all_causes"]["val_median_ae"].to_dict(),
            lower_is_better=True,
        )

    return summary_df, per_block_df, deltas
