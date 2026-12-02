"""
Diagnóstico de residuos por segmentos (`R4` / `I3`), curvas de capacidad cronológicas
(`R4` / `S06`) e interpretación de coeficientes e importancias (`I4` / `S05, S10`).

Alineado con `PLAN_v2.md`:
  - `R4`: residuos frente a predicción, hora local del día (usando zona IANA de
    `airports.csv`), mes y `faa_size_dest` (además de hub `Origin` y aerolínea),
    brecha train vs validación y curva de aprendizaje cronológica.
  - `I4`: coeficientes estandarizados en Ridge/Lasso (con conteo de ceros y nota
    explícita sobre colinealidad `A11`) e importancia por impureza y permutación
    en bosques/boosting (declarando que no implica causalidad).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import sys
import time
from typing import Sequence

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, clone
from sklearn.inspection import permutation_importance

if str(Path(__file__).resolve().parents[2]) not in sys.path:
    sys.path.append(str(Path(__file__).resolve().parents[2]))

from config import AIRPORTS_REF_PATH, RANDOM_STATE
from src.regression.io import LoadedSplit
from src.regression.metrics import _as_valid_pair, core_regression_metrics
from src.regression.pipeline import get_transformed_feature_names, unwrap_estimator
from src.regression.splits import TemporalBlock, _normalize_calendar_series

FAA_SIZE_LABELS: dict[int, str] = {
    0: "0_nonhub",
    1: "1_small",
    2: "2_medium",
    3: "3_large",
}

COLLINEARITY_NOTE_A11: str = (
    "Advertencia A11 (PLAN_v2 · I4 / S05): en el espacio completo de X coexisten variables "
    "físicamente colineales (Distance vs CRSElapsedTime rho=0.98, componentes de precipitación "
    "y pares pronóstico/METAR en origen). Los coeficientes reflejan asociación predictiva "
    "condicionada al escalado de train y nunca deben leerse como efectos causales aislados."
)

NON_CAUSAL_IMPORTANCE_NOTE: str = (
    "Advertencia S10 (PLAN_v2 · I4): las importancias por impureza o permutación miden "
    "contribución predictiva (y pueden repartirse entre predictores correlacionados); "
    "no implican relación causal."
)


@lru_cache(maxsize=4)
def _airport_timezone_map(airports_path: str) -> dict[str, str]:
    p = Path(airports_path)
    if not p.is_file():
        return {}
    ref = pd.read_csv(p, usecols=["iata", "timezone"])
    ref = ref.dropna(subset=["iata", "timezone"])
    return dict(zip(ref["iata"].astype(str), ref["timezone"].astype(str)))


def derive_local_departure_hour(
    dep_utc: pd.Series | Sequence,
    origin: pd.Series | Sequence,
    *,
    airports_path: Path = AIRPORTS_REF_PATH,
) -> pd.Series:
    """
    Convierte `CRSDep_utc` a la hora local (0..23) del aeropuerto de origen usando la
    zona IANA oficial de `data/reference/airports.csv` (vectorizado por código IATA).
    """
    utc_ser = pd.to_datetime(pd.Series(dep_utc).reset_index(drop=True), utc=True, errors="raise")
    orig_ser = pd.Series(origin).reset_index(drop=True).astype(str)
    if len(utc_ser) != len(orig_ser):
        raise ValueError(
            f"Longitudes distintas entre dep_utc ({len(utc_ser)}) y origin ({len(orig_ser)})."
        )

    tz_map = _airport_timezone_map(str(airports_path))
    hours = np.empty(len(utc_ser), dtype="int64")
    for iata, idx in orig_ser.groupby(orig_ser).groups.items():
        pos = np.asarray(idx, dtype="int64")
        tz_name = tz_map.get(str(iata))
        if tz_name:
            hours[pos] = utc_ser.iloc[pos].dt.tz_convert(tz_name).dt.hour.to_numpy(dtype="int64")
        else:
            hours[pos] = utc_ser.iloc[pos].dt.hour.to_numpy(dtype="int64")
    return pd.Series(hours, name="local_hour")


def residuals_by_group(
    y_true,
    y_pred,
    group_series: pd.Series | Sequence,
) -> pd.DataFrame:
    """
    Desglosa el error (`pred - real`) por nivel de `group_series`: soporte (`n`, `share`),
    `rmse` (principal), `median_ae` / MedAE (secundaria), `mae`, mediana del residuo,
    sesgo medio (`mean_error`) y percentil 90 de error absoluto (`p90_abs_error`).
    """
    yt, yp = _as_valid_pair(y_true, y_pred)
    grp = pd.Series(group_series).reset_index(drop=True)
    if len(grp) != yt.size:
        raise ValueError(
            f"Longitud de group_series ({len(grp)}) distinta de y_true ({yt.size})."
        )

    res = yp - yt
    abs_res = np.abs(res)
    work = pd.DataFrame(
        {
            "group": grp.astype("string").fillna("sin_dato"),
            "res": res,
            "sq": res**2,
            "abs_res": abs_res,
            "y_true": yt,
            "y_pred": yp,
        }
    )

    total = float(yt.size)
    rows: list[dict] = []
    for key, sub in work.groupby("group", sort=True, dropna=False):
        n = int(len(sub))
        rows.append(
            {
                "group": str(key),
                "n": n,
                "share": float(n / total),
                "rmse": float(np.sqrt(sub["sq"].mean())),
                "median_ae": float(sub["abs_res"].median()),
                "mae": float(sub["abs_res"].mean()),
                "median_residual": float(sub["res"].median()),
                "mean_error": float(sub["res"].mean()),
                "p90_abs_error": float(np.percentile(sub["abs_res"], 90)),
                "y_true_mean": float(sub["y_true"].mean()),
                "y_pred_mean": float(sub["y_pred"].mean()),
            }
        )
    return pd.DataFrame(rows)


def _prediction_bins(y_pred: np.ndarray) -> pd.Series:
    edges = [-np.inf, -5.0, 0.0, 5.0, 15.0, 45.0, np.inf]
    labels = ["<-5", "-5_0", "0_5", "5_15", "15_45", ">=45"]
    return pd.Series(
        pd.cut(y_pred, bins=edges, labels=labels, right=False).astype(str),
        name="pred_bin",
    )


def _format_faa_size(series: pd.Series) -> pd.Series:
    num = pd.to_numeric(series, errors="coerce")
    mapped = num.map(FAA_SIZE_LABELS)
    return mapped.fillna(series.astype("string")).fillna("sin_dato")


def build_r4_slice_tables(
    meta_df: pd.DataFrame,
    dates: pd.Series | Sequence,
    y_true,
    y_pred,
    *,
    dep_utc_col: str = "CRSDep_utc",
    origin_col: str = "Origin",
    dest_size_col: str = "faa_size_dest",
    airline_col: str = "Reporting_Airline",
) -> dict[str, pd.DataFrame]:
    """
    Construye las tablas de diagnóstico por grupo exigidas en `PLAN_v2 · R4` e `I3`:
      - `pred_bin`: frente a nivel de predicción (min)
      - `local_hour`: frente a hora local de salida en origen (00..23)
      - `month`: frente a mes calendario (AAAA-MM)
      - `faa_size_dest`: frente a tamaño FAA de destino (`0_nonhub`..`3_large`)
      - `origin_hub`: frente a hub de origen (`Origin`)
      - `airline`: frente a aerolínea (`Reporting_Airline`), si figura en `meta_df`
    """
    yt, yp = _as_valid_pair(y_true, y_pred)
    meta = meta_df.reset_index(drop=True)
    dt = pd.to_datetime(pd.Series(dates).reset_index(drop=True), errors="raise")

    tables: dict[str, pd.DataFrame] = {
        "pred_bin": residuals_by_group(yt, yp, _prediction_bins(yp)),
        "month": residuals_by_group(yt, yp, dt.dt.strftime("%Y-%m")),
    }

    if dep_utc_col in meta.columns and origin_col in meta.columns:
        loc_hr = derive_local_departure_hour(meta[dep_utc_col], meta[origin_col])
        tables["local_hour"] = residuals_by_group(
            yt, yp, loc_hr.map(lambda h: f"{int(h):02d}")
        )
    elif dep_utc_col in meta.columns:
        utc_hr = pd.to_datetime(meta[dep_utc_col], utc=True).dt.hour
        tables["local_hour"] = residuals_by_group(
            yt, yp, utc_hr.map(lambda h: f"{int(h):02d}")
        )

    if dest_size_col in meta.columns:
        tables["faa_size_dest"] = residuals_by_group(
            yt, yp, _format_faa_size(meta[dest_size_col])
        )
    if origin_col in meta.columns:
        tables["origin_hub"] = residuals_by_group(yt, yp, meta[origin_col])
    if airline_col in meta.columns:
        tables["airline"] = residuals_by_group(yt, yp, meta[airline_col])

    return tables


def plot_residuals_by_slice(
    meta_df: pd.DataFrame,
    y_true,
    y_pred,
    *,
    dates: pd.Series | Sequence | None = None,
    dep_utc_col: str = "CRSDep_utc",
    origin_col: str = "Origin",
    dest_size_col: str = "faa_size_dest",
    title: str = "Diagnóstico de residuos por segmento (R4 · RMSE vs MedAE)",
    save_path: Path | str | None = None,
    max_scatter_points: int = 15_000,
    seed: int = RANDOM_STATE,
):
    """
    Panel 2×2 de `PLAN_v2 · R4` sin llamar a `plt.show()` interno:
      (1) Residuo frente a predicción (submuestreado),
      (2) RMSE y MedAE por hora local de salida,
      (3) RMSE y MedAE por mes / estación,
      (4) RMSE y MedAE por `faa_size_dest`.
    """
    import matplotlib.pyplot as plt

    yt, yp = _as_valid_pair(y_true, y_pred)
    meta = meta_df.reset_index(drop=True)
    if dates is None:
        if "FlightDate" in meta.columns:
            dates = meta["FlightDate"]
        elif dep_utc_col in meta.columns:
            dates = pd.to_datetime(meta[dep_utc_col], utc=True).dt.tz_localize(None)
        else:
            dates = pd.date_range("2024-02-01", periods=yt.size, freq="min")

    tables = build_r4_slice_tables(
        meta,
        dates,
        yt,
        yp,
        dep_utc_col=dep_utc_col,
        origin_col=origin_col,
        dest_size_col=dest_size_col,
    )

    res_all = yp - yt
    if yt.size > max_scatter_points:
        rng = np.random.default_rng(seed)
        idx = rng.choice(yt.size, size=max_scatter_points, replace=False)
        yp_sub, res_sub = yp[idx], res_all[idx]
    else:
        yp_sub, res_sub = yp, res_all

    fig, axes = plt.subplots(2, 2, figsize=(13.5, 9.2))

    # (0, 0) Residuos frente a predicción
    ax0 = axes[0, 0]
    ax0.scatter(yp_sub, res_sub, alpha=0.22, s=9, edgecolors="none")
    ax0.axhline(0.0, color="crimson", linestyle="--", linewidth=1.3)
    ax0.set_xlabel("Predicción ArrDelay (min)")
    ax0.set_ylabel("Residuo: pred − real (min)")
    ax0.set_title("1. Residuo frente a predicción")
    ax0.grid(True, alpha=0.25)

    # (0, 1) Hora local del día
    ax1 = axes[0, 1]
    if "local_hour" in tables:
        hr_df = tables["local_hour"].sort_values("group")
        ax1.plot(hr_df["group"], hr_df["rmse"], marker="o", label="RMSE (cola)")
        ax1.plot(hr_df["group"], hr_df["median_ae"], marker="s", label="MedAE (centro)")
        ax1.tick_params(axis="x", rotation=45)
        ax1.legend(loc="best")
    ax1.set_xlabel("Hora local de salida en origen")
    ax1.set_ylabel("Error (min)")
    ax1.set_title("2. Error por hora local del día")
    ax1.grid(True, alpha=0.25)

    # (1, 0) Mes calendario
    ax2 = axes[1, 0]
    m_df = tables["month"].sort_values("group")
    x_m = np.arange(len(m_df))
    w = 0.38
    ax2.bar(x_m - w / 2, m_df["rmse"], width=w, label="RMSE")
    ax2.bar(x_m + w / 2, m_df["median_ae"], width=w, label="MedAE")
    ax2.set_xticks(x_m)
    ax2.set_xticklabels(m_df["group"], rotation=35, ha="right")
    ax2.set_ylabel("Error (min)")
    ax2.set_title("3. Error por mes / estación")
    ax2.legend(loc="best")
    ax2.grid(True, axis="y", alpha=0.25)

    # (1, 1) Tamaño FAA de destino
    ax3 = axes[1, 1]
    if "faa_size_dest" in tables:
        f_df = tables["faa_size_dest"].sort_values("group")
        x_f = np.arange(len(f_df))
        ax3.bar(x_f - w / 2, f_df["rmse"], width=w, label="RMSE")
        ax3.bar(x_f + w / 2, f_df["median_ae"], width=w, label="MedAE")
        ax3.set_xticks(x_f)
        ax3.set_xticklabels(f_df["group"], rotation=20)
        ax3.legend(loc="best")
    ax3.set_ylabel("Error (min)")
    ax3.set_title("4. Equidad en destino (`faa_size_dest`)")
    ax3.grid(True, axis="y", alpha=0.25)

    fig.suptitle(title, fontsize=13)
    fig.tight_layout()

    if save_path is not None:
        out = Path(save_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return fig


def chronological_learning_curve(
    estimator: BaseEstimator,
    split_info: LoadedSplit,
    block: TemporalBlock,
    *,
    fractions: Sequence[float] = (0.2, 0.4, 0.6, 0.8, 1.0),
) -> pd.DataFrame:
    """
    Curva de aprendizaje respetando estrictamente el orden temporal (`PLAN_v2 · R4 / S06`):
    para cada fracción toma el tramo más reciente del `train` del corte (o el prefijo
    cronológico creciente hasta `train_end`, de modo que todas las fracciones terminan en
    la misma frontera previa al `gap` de validación) y evalúa sobre el mismo `val` del corte.
    """
    if not fractions:
        raise ValueError("`fractions` no puede estar vacío.")
    for f in fractions:
        if not (0.0 < f <= 1.0):
            raise ValueError(f"Cada fracción debe estar en (0, 1]; recibido {f}.")

    norm_dates = _normalize_calendar_series(split_info.dates)
    dates_arr = norm_dates.to_numpy()
    if block.train_start is not None:
        train_mask = (dates_arr >= block.train_start.to_datetime64()) & (
            dates_arr <= block.train_end.to_datetime64()
        )
    else:
        train_mask = dates_arr <= block.train_end.to_datetime64()

    train_idx_all = np.flatnonzero(train_mask)
    val_idx = np.flatnonzero(
        (dates_arr >= block.val_start.to_datetime64())
        & (dates_arr <= block.val_end.to_datetime64())
    )
    if len(train_idx_all) < 2 or len(val_idx) == 0:
        raise ValueError(
            f"Corte '{block.name}' insuficiente para curva de aprendizaje "
            f"(n_train={len(train_idx_all)}, n_val={len(val_idx)})."
        )

    # Ordenar índices de train cronológicamente y tomar ventanas crecientes ancladas al presente
    order = np.argsort(dates_arr[train_idx_all], kind="mergesort")
    sorted_train_idx = train_idx_all[order]

    X_val = split_info.X.iloc[val_idx]
    y_val = split_info.y.iloc[val_idx]

    rows: list[dict] = []
    for frac in sorted(set(float(x) for x in fractions)):
        n_sub = max(2, int(round(len(sorted_train_idx) * frac)))
        # Ventana cronológica reciente de tamaño n_sub que culmina en train_end
        sub_idx = sorted_train_idx[-n_sub:]
        X_tr = split_info.X.iloc[sub_idx]
        y_tr = split_info.y.iloc[sub_idx]

        model = clone(estimator)
        t0 = time.perf_counter()
        model.fit(X_tr, y_tr)
        fit_sec = float(time.perf_counter() - t0)

        pred_tr = np.asarray(model.predict(X_tr), dtype="float64").ravel()
        pred_va = np.asarray(model.predict(X_val), dtype="float64").ravel()
        m_tr = core_regression_metrics(y_tr, pred_tr)
        m_va = core_regression_metrics(y_val, pred_va)

        rows.append(
            {
                "block": block.name,
                "fraction": frac,
                "n_train": int(len(sub_idx)),
                "n_val": int(len(val_idx)),
                "sub_train_start": norm_dates.iloc[sub_idx].min().date().isoformat(),
                "sub_train_end": norm_dates.iloc[sub_idx].max().date().isoformat(),
                "train_rmse": m_tr["rmse"],
                "val_rmse": m_va["rmse"],
                "rmse_gap": float(m_va["rmse"] - m_tr["rmse"]),
                "train_median_ae": m_tr["median_ae"],
                "val_median_ae": m_va["median_ae"],
                "fit_seconds": fit_sec,
            }
        )
        del model

    return pd.DataFrame(rows)


def plot_learning_curve(
    lc_df: pd.DataFrame,
    *,
    title: str = "Curva de aprendizaje cronológica (R4 · S06)",
    save_path: Path | str | None = None,
):
    """Dibuja `train` vs `val` en RMSE y MedAE en función de `n_train` sin `plt.show()`."""
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(12.0, 4.6))

    axes[0].plot(lc_df["n_train"], lc_df["train_rmse"], marker="o", label="Train RMSE")
    axes[0].plot(lc_df["n_train"], lc_df["val_rmse"], marker="s", label="Validación RMSE")
    axes[0].set_xlabel("Filas de entrenamiento (cronológicas)")
    axes[0].set_ylabel("RMSE (min)")
    axes[0].set_title("Capacidad en la cola (RMSE)")
    axes[0].legend(loc="best")
    axes[0].grid(True, alpha=0.25)

    axes[1].plot(lc_df["n_train"], lc_df["train_median_ae"], marker="o", label="Train MedAE")
    axes[1].plot(lc_df["n_train"], lc_df["val_median_ae"], marker="s", label="Validación MedAE")
    axes[1].set_xlabel("Filas de entrenamiento (cronológicas)")
    axes[1].set_ylabel("MedAE (min)")
    axes[1].set_title("Capacidad en el centro (MedAE)")
    axes[1].legend(loc="best")
    axes[1].grid(True, alpha=0.25)

    fig.suptitle(title)
    fig.tight_layout()

    if save_path is not None:
        out = Path(save_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return fig


def extract_linear_coefficients(
    fitted_model: BaseEstimator,
    *,
    top_n: int = 25,
    zero_tol: float = 1e-8,
) -> tuple[pd.DataFrame, dict]:
    """
    Extrae los `top_n` coeficientes de mayor magnitud (`.coef_`) cruzados con los nombres
    expandidos de `P13` y contabiliza cuántos predictores anuló `Lasso`/`ElasticNet` (`I4`).
    """
    est = unwrap_estimator(fitted_model)
    if not hasattr(est, "coef_"):
        raise ValueError(
            f"El estimador {type(est).__name__} no expone `.coef_` para interpretación lineal."
        )
    coefs = np.asarray(est.coef_, dtype="float64").ravel()
    names = get_transformed_feature_names(fitted_model)
    if len(names) != coefs.size:
        raise ValueError(
            f"Número de nombres transformados ({len(names)}) != coeficientes ({coefs.size})."
        )

    n_zero = int(np.sum(np.abs(coefs) <= zero_tol))
    full_df = (
        pd.DataFrame(
            {
                "feature": list(names),
                "coefficient": coefs,
                "abs_coefficient": np.abs(coefs),
                "is_zero": np.abs(coefs) <= zero_tol,
            }
        )
        .sort_values("abs_coefficient", ascending=False)
        .reset_index(drop=True)
    )
    meta = {
        "estimator": type(est).__name__,
        "intercept": float(np.ravel(getattr(est, "intercept_", 0.0))[0]),
        "n_total_features": int(coefs.size),
        "n_zero_coefs": n_zero,
        "n_nonzero_coefs": int(coefs.size - n_zero),
        "zero_fraction": float(n_zero / max(1, coefs.size)),
        "collinearity_warning": COLLINEARITY_NOTE_A11,
    }
    return full_df.head(top_n).reset_index(drop=True), meta


def extract_tree_importances(
    fitted_model: BaseEstimator,
    *,
    top_n: int = 25,
) -> pd.DataFrame:
    """
    Extrae las `top_n` importancias por impureza/ganancia (`.feature_importances_`) sobre
    las columnas transformadas por `P13` (`I4` / `S10`).
    """
    est = unwrap_estimator(fitted_model)
    if not hasattr(est, "feature_importances_"):
        raise ValueError(
            f"El estimador {type(est).__name__} no expone `.feature_importances_`."
        )
    raw_imp = np.asarray(est.feature_importances_, dtype="float64").ravel()
    names = get_transformed_feature_names(fitted_model)
    if len(names) != raw_imp.size:
        raise ValueError(
            f"Número de nombres transformados ({len(names)}) != importancias ({raw_imp.size})."
        )

    total = float(raw_imp.sum())
    norm_imp = raw_imp / total if total > 0.0 else np.zeros_like(raw_imp)
    df = (
        pd.DataFrame(
            {
                "feature": list(names),
                "importance": raw_imp,
                "importance_share": norm_imp,
            }
        )
        .sort_values("importance", ascending=False)
        .head(top_n)
        .reset_index(drop=True)
    )
    df.attrs["note"] = NON_CAUSAL_IMPORTANCE_NOTE
    return df


def compute_permutation_importances(
    fitted_model: BaseEstimator,
    X_eval: pd.DataFrame,
    y_eval: pd.Series | Sequence,
    *,
    n_repeats: int = 3,
    max_eval_rows: int = 15_000,
    top_n: int = 25,
    n_jobs: int = 1,
    seed: int = RANDOM_STATE,
) -> pd.DataFrame:
    """
    Importancia por permutación (`S10` / `PLAN_v2 · I4`) medida directamente en las
    variables originales de entrada de `X` como incremento de `RMSE` al permutar cada columna
    en validación (acotando `max_eval_rows` para respetar los 8 GiB de RAM).
    """
    y_ser = pd.Series(y_eval).reset_index(drop=True)
    X_df = X_eval.reset_index(drop=True)
    if len(X_df) > max_eval_rows:
        rng = np.random.default_rng(seed)
        pos = np.sort(rng.choice(len(X_df), size=max_eval_rows, replace=False))
        X_df = X_df.iloc[pos].reset_index(drop=True)
        y_ser = y_ser.iloc[pos].reset_index(drop=True)

    result = permutation_importance(
        fitted_model,
        X_df,
        y_ser,
        scoring="neg_root_mean_squared_error",
        n_repeats=n_repeats,
        random_state=seed,
        n_jobs=n_jobs,
    )
    # `neg_root_mean_squared_error`: score_orig - score_perm > 0 equivale a aumento en RMSE (min)
    df = (
        pd.DataFrame(
            {
                "feature": list(X_df.columns),
                "rmse_increase_mean": result.importances_mean.astype("float64"),
                "rmse_increase_std": result.importances_std.astype("float64"),
            }
        )
        .sort_values("rmse_increase_mean", ascending=False)
        .head(top_n)
        .reset_index(drop=True)
    )
    df.attrs["note"] = NON_CAUSAL_IMPORTANCE_NOTE
    return df


def top_worst_errors(
    split_info: LoadedSplit,
    eval_indices: Sequence[int] | np.ndarray,
    y_pred: Sequence[float] | np.ndarray,
    *,
    top_n: int = 10,
) -> pd.DataFrame:
    """
    Extrae los `top_n` vuelos con mayor error absoluto (`|pred - real|`) uniendo claves,
    metadatos operativos (`Origin`, `Dest`, `faa_size_dest`, `delay_label`, `recent_delay_median`)
    y magnitud del error para inspección manual (`PLAN_v2 · I3`).
    """
    idx = np.asarray(eval_indices, dtype="int64").ravel()
    yt = split_info.y.iloc[idx].to_numpy(dtype="float64")
    _, yp = _as_valid_pair(yt, y_pred)

    keys_sub = split_info.keys.iloc[idx].reset_index(drop=True)
    meta_cols = [
        c
        for c in (
            "Origin",
            "Dest",
            "Reporting_Airline",
            "faa_size_dest",
            "delay_label",
            "recent_delay_median",
            "recent_flight_count",
        )
        if c in split_info.meta.columns and c not in keys_sub.columns
    ]
    meta_sub = split_info.meta.iloc[idx][meta_cols].reset_index(drop=True)

    err = yp - yt
    out = pd.concat([keys_sub, meta_sub], axis=1)
    out["y_true_min"] = yt
    out["y_pred_min"] = yp
    out["residual_min"] = err
    out["abs_error"] = np.abs(err)
    return out.sort_values("abs_error", ascending=False).head(top_n).reset_index(drop=True)
