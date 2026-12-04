"""Confirmación de regresión sobre desarrollo completo, por cortes y sin cargar test."""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import resource
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
from sklearn.base import clone
from sklearn.dummy import DummyRegressor

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config import (
    DEV_SPLIT,
    FINAL_TRAIN_END,
    RANDOM_STATE,
    RESULTS_DIR,
    SPLIT_GAP_DAYS,
    SPLITS_DIR,
    TRAIN_START,
)
from src.regression.baselines import ConstantDelayRegressor
from src.regression.diagnostics import build_r4_slice_tables, top_worst_errors
from src.regression.io import LoadedSplit, list_split_parquets, load_split_parquet
from src.regression.metrics import core_regression_metrics, metrics_by_delay_bin
from src.regression.pipeline import build_regressor, unwrap_estimator
from src.regression.schema import CLEAN_V2_SCHEMA
from src.regression.splits import ExpandingTemporalSplitter

RUN_DATE = date.today().isoformat()
TABLES_DIR = RESULTS_DIR / "tables"
MEMORY_LIMIT_GIB = 8.0
CGROUP_MEMORY_RESERVE_GIB = 1.5
FEATURE_COUNT = 115
# Pérdida del LightGBM. L1 es el contrato del 3-dic (D36); L2, la regresión principal (D37).
OBJECTIVES = {"l1": "regression_l1", "l2": "regression"}
CANDIDATE_NAMES = {"l1": "lightgbm_l1", "l2": "lightgbm_l2"}
# Regla que decide si se guarda el modelo: D36 exigía las dos anclas; D37, solo RMSE.
SELECTION_RULES = {"l1": "dual", "l2": "rmse"}


def _check_objective(objective: str) -> None:
    if objective not in OBJECTIVES:
        raise ValueError(f"Objetivo desconocido: {objective!r}; usa uno de {sorted(OBJECTIVES)}.")


def _output_paths(run_date: str, objective: str) -> dict[str, Path]:
    """Rutas de salida; las de L1 son las del 3-dic, las de L2 llevan `full_dev_l2`."""
    _check_objective(objective)
    tag = "full_dev" if objective == "l1" else f"full_dev_{objective}"
    return {
        "summary": TABLES_DIR / f"r2_{tag}_confirmation_summary_{run_date}.csv",
        "per_block": TABLES_DIR / f"r2_{tag}_confirmation_per_block_{run_date}.csv",
        "r3": TABLES_DIR / f"r3_{tag}_delay_bins_{run_date}.csv",
        "r4": TABLES_DIR / f"r4_{tag}_per_block_{run_date}.csv",
        "top_errors": TABLES_DIR / f"r4_{tag}_top_errors_corte4_{run_date}.csv",
        "context": TABLES_DIR / f"r2_r4_{tag}_context_{run_date}.json",
        "model": PROJECT_ROOT / "models" / "regression" / f"best_regressor_no_oof_{tag}_{run_date}.joblib",
    }


@dataclass(frozen=True)
class FoldData:
    X_train: pd.DataFrame
    y_train: pd.Series
    train_dates: pd.Series
    X_val: pd.DataFrame
    y_val: pd.Series
    val_dates: pd.Series
    val_keys: pd.DataFrame
    val_meta: pd.DataFrame
    feature_names: tuple[str, ...]


def _peak_rss_gib() -> float:
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return float(rss / (1024**2))


def _progress(message: str) -> None:
    print(f"[full-dev] {message}", flush=True)


def _cgroup_memory_status() -> tuple[float, float] | None:
    cgroup_file = Path("/proc/self/cgroup")
    try:
        memberships = cgroup_file.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None

    relative_path = next(
        (
            fields[2]
            for line in memberships
            if len(fields := line.split(":", 2)) == 3
            and fields[0] == "0"
            and not fields[1]
        ),
        None,
    )
    if relative_path is None:
        return None

    cgroup_root = Path("/sys/fs/cgroup")
    group = cgroup_root / relative_path.lstrip("/")
    candidates = []
    while group == cgroup_root or cgroup_root in group.parents:
        candidates.append(group)
        if group == cgroup_root:
            break
        group = group.parent

    limits = []
    for candidate in candidates:
        try:
            limit_text = (candidate / "memory.max").read_text(encoding="ascii").strip()
            current_text = (candidate / "memory.current").read_text(encoding="ascii").strip()
        except OSError:
            continue
        if limit_text == "max":
            continue
        limit_bytes = int(limit_text)
        current_bytes = int(current_text)
        if limit_bytes > 0:
            limits.append((current_bytes / (1024**3), limit_bytes / (1024**3)))
    return min(limits, key=lambda item: item[1]) if limits else None


def _check_memory_limit(limit_gib: float, phase: str) -> float:
    peak = _peak_rss_gib()
    if peak >= limit_gib:
        raise MemoryError(
            f"Pico RSS {peak:.2f} GiB alcanzó el límite de {limit_gib:.2f} GiB "
            f"después de {phase}; se aborta para proteger el presupuesto."
        )
    cgroup_status = _cgroup_memory_status()
    if cgroup_status is not None:
        current_gib, limit_cgroup_gib = cgroup_status
        available_gib = limit_cgroup_gib - current_gib
        if available_gib < CGROUP_MEMORY_RESERVE_GIB:
            raise MemoryError(
                f"El cgroup usa {current_gib:.2f} de {limit_cgroup_gib:.2f} GiB; "
                f"quedan {available_gib:.2f} GiB, menos que la reserva de "
                f"{CGROUP_MEMORY_RESERVE_GIB:.2f} GiB después de {phase}. "
                "Se aborta antes de alcanzar el límite del sistema."
            )
    return peak


def _load_fold_data(
    block,
    splits_dir: Path = SPLITS_DIR,
    memory_limit_gib: float = MEMORY_LIMIT_GIB,
) -> FoldData:
    train_x: list[pd.DataFrame] = []
    train_y: list[pd.Series] = []
    train_dates: list[pd.Series] = []
    val_x: list[pd.DataFrame] = []
    val_y: list[pd.Series] = []
    val_dates: list[pd.Series] = []
    val_keys: list[pd.DataFrame] = []
    val_meta: list[pd.DataFrame] = []
    feature_names: tuple[str, ...] | None = None

    files = list_split_parquets(
        splits_dir,
        split=DEV_SPLIT,
        start="2024-02",
        end=block.val_end.strftime("%Y-%m"),
    )
    if any(path.name.startswith("test_") for path in files):
        raise AssertionError("El runner full-dev no debe abrir archivos test.")
    for path in files:
        _check_memory_limit(memory_limit_gib, f"antes de cargar {path.name}")
        _progress(f"{block.name}: cargando {path.name}")
        month = load_split_parquet(path, schema=CLEAN_V2_SCHEMA)
        if feature_names is None:
            feature_names = month.feature_names
        elif month.feature_names != feature_names:
            raise ValueError(f"El esquema de features cambia en {path.name}.")

        days = month.dates.dt.normalize()
        train_mask = (days >= block.train_start) & (days <= block.train_end)
        val_mask = (days >= block.val_start) & (days <= block.val_end)
        if train_mask.any():
            train_x.append(month.X.loc[train_mask].reset_index(drop=True))
            train_y.append(month.y.loc[train_mask].reset_index(drop=True))
            train_dates.append(days.loc[train_mask].reset_index(drop=True))
        if val_mask.any():
            val_x.append(month.X.loc[val_mask].reset_index(drop=True))
            val_y.append(month.y.loc[val_mask].reset_index(drop=True))
            val_dates.append(days.loc[val_mask].reset_index(drop=True))
            val_keys.append(month.keys.loc[val_mask].reset_index(drop=True))
            val_meta.append(month.meta.loc[val_mask].reset_index(drop=True))
        del month, days, train_mask, val_mask
        gc.collect()
        _check_memory_limit(memory_limit_gib, f"carga de {path.name} para {block.name}")

    if not train_x or not val_x or feature_names is None:
        raise ValueError(f"El corte {block.name} quedó sin filas de train o validación.")

    X_train = pd.concat(train_x, ignore_index=True)
    del train_x
    gc.collect()
    _check_memory_limit(memory_limit_gib, f"concatenación de X_train para {block.name}")
    y_train = pd.concat(train_y, ignore_index=True)
    del train_y
    train_dates_all = pd.concat(train_dates, ignore_index=True)
    del train_dates
    X_val = pd.concat(val_x, ignore_index=True)
    del val_x
    gc.collect()
    _check_memory_limit(memory_limit_gib, f"concatenación de X_val para {block.name}")
    y_val = pd.concat(val_y, ignore_index=True)
    del val_y
    val_dates_all = pd.concat(val_dates, ignore_index=True)
    del val_dates
    keys_val_all = pd.concat(val_keys, ignore_index=True)
    del val_keys
    meta_val_all = pd.concat(val_meta, ignore_index=True)
    del val_meta
    fold = FoldData(
        X_train=X_train,
        y_train=y_train,
        train_dates=train_dates_all,
        X_val=X_val,
        y_val=y_val,
        val_dates=val_dates_all,
        val_keys=keys_val_all,
        val_meta=meta_val_all,
        feature_names=feature_names,
    )
    gc.collect()
    if len(fold.feature_names) != FEATURE_COUNT:
        raise AssertionError(
            f"Contrato inesperado: {len(fold.feature_names)} features; "
            f"se esperaban {FEATURE_COUNT}."
        )
    if fold.train_dates.max() > block.train_end or fold.val_dates.min() < block.val_start:
        raise AssertionError(f"Filas fuera de la ventana temporal del {block.name}.")
    if fold.val_keys.duplicated().any():
        raise ValueError(f"Claves duplicadas en validación del {block.name}.")
    return fold


def _candidate(feature_names: tuple[str, ...], *, sparse: bool, objective: str = "l1"):
    _check_objective(objective)
    return build_regressor(
        LGBMRegressor(
            objective=OBJECTIVES[objective],
            n_estimators=300,
            learning_rate=0.05,
            num_leaves=63,
            min_child_samples=50,
            subsample=0.8,
            subsample_freq=1,
            colsample_bytree=0.8,
            reg_alpha=0.0,
            reg_lambda=0.0,
            n_jobs=2,
            random_state=RANDOM_STATE,
            verbose=-1,
        ),
        feature_columns=feature_names,
        scale=False,
        sparse=sparse,
    )


def _metrics_row(model_name: str, block_name: str, y_train, y_val, pred_train, pred_val, fit_sec: float):
    train_metrics = core_regression_metrics(y_train, pred_train)
    val_metrics = core_regression_metrics(y_val, pred_val)
    return {
        "model": model_name,
        "block": block_name,
        "n_train": int(len(y_train)),
        "n_val": int(len(y_val)),
        **{f"val_{key}": value for key, value in val_metrics.items()},
        "train_rmse": train_metrics["rmse"],
        "train_median_ae": train_metrics["median_ae"],
        "train_mae": train_metrics["mae"],
        "rmse_gap": float(val_metrics["rmse"] - train_metrics["rmse"]),
        "fit_seconds": fit_sec,
    }


def _summarize(per_block: pd.DataFrame, candidate: str = "lightgbm_l1") -> pd.DataFrame:
    counts = per_block.groupby("block")[["n_train", "n_val"]].nunique()
    if not (counts == 1).all().all():
        raise AssertionError("Los tres modelos no comparten las mismas filas por corte.")
    indexed = per_block.set_index(["model", "block"])
    rmse_anchor = indexed.loc["train_mean", "val_rmse"]
    medae_anchor = indexed.loc["zero", "val_median_ae"]
    rows = []
    for name in (candidate, "train_mean", "zero"):
        block = indexed.loc[name].copy()
        block["delta_rmse_vs_train_mean"] = (
            block["val_rmse"] - rmse_anchor.reindex(block.index)
        )
        block["delta_medae_vs_zero"] = (
            block["val_median_ae"] - medae_anchor.reindex(block.index)
        )
        rmse_passed = block["delta_rmse_vs_train_mean"] < 0
        passed = rmse_passed & (block["delta_medae_vs_zero"] < 0)
        per_block.loc[per_block["model"] == name, "delta_rmse_vs_train_mean"] = (
            block["delta_rmse_vs_train_mean"].to_numpy()
        )
        per_block.loc[per_block["model"] == name, "delta_medae_vs_zero"] = (
            block["delta_medae_vs_zero"].to_numpy()
        )
        per_block.loc[per_block["model"] == name, "dual_pass"] = passed.to_numpy()
        rows.append(
            {
                "model": name,
                "n_blocks": len(block),
                "val_rmse_mean": float(block["val_rmse"].mean()),
                "val_rmse_std": float(block["val_rmse"].std(ddof=0)),
                "val_median_ae_mean": float(block["val_median_ae"].mean()),
                "val_median_ae_std": float(block["val_median_ae"].std(ddof=0)),
                "val_mae_mean": float(block["val_mae"].mean()),
                "val_mean_error_mean": float(block["val_mean_error"].mean()),
                "dual_pass_blocks": int(passed.sum()),
                "dual_pass_all_blocks": bool(passed.all()),
                "rmse_pass_blocks": int(rmse_passed.sum()),
                "rmse_pass_all_blocks": bool(rmse_passed.all()),
                "fit_seconds_total": float(block["fit_seconds"].sum()),
            }
        )
    return pd.DataFrame(rows)


def _candidate_selected(summary: pd.DataFrame, objective: str) -> bool:
    """Aplica la regla de cada pérdida: dual para L1 (D36), solo RMSE para L2 (D37)."""
    _check_objective(objective)
    column = {"dual": "dual_pass_all_blocks", "rmse": "rmse_pass_all_blocks"}[
        SELECTION_RULES[objective]
    ]
    row = summary.loc[summary["model"] == CANDIDATE_NAMES[objective]]
    if len(row) != 1:
        raise AssertionError(f"El resumen no tiene una fila única para {CANDIDATE_NAMES[objective]}.")
    return bool(row[column].iloc[0])


def _data_provenance() -> dict:
    manifest_path = RESULTS_DIR / "run_manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Falta el manifiesto de datos: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    dev_entries = sorted(
        (
            item.get("archivo") or item.get("ruta"),
            item["sha256"],
        )
        for item in manifest.get("salidas", [])
        if item.get("conjunto") in ("desarrollo", "train") and item.get("sha256")
    )
    if len(dev_entries) != 12:
        raise ValueError(f"El manifiesto debe incluir 12 Parquet de desarrollo; hay {len(dev_entries)}.")
    for relative_path, expected_sha in dev_entries:
        file_path = PROJECT_ROOT / relative_path
        if not file_path.is_file():
            raise FileNotFoundError(f"Falta el Parquet de desarrollo del manifiesto: {relative_path}")
        digest = hashlib.sha256()
        with file_path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != expected_sha:
            raise ValueError(f"El hash de desarrollo no coincide con el manifiesto: {relative_path}")
    combined = hashlib.sha256(
        "|".join(f"{path}:{checksum}" for path, checksum in dev_entries).encode("utf-8")
    ).hexdigest()
    return {
        "data_version": manifest.get("data_version"),
        "contract_version": manifest.get("contract_version"),
        "datos_sha256": combined,
        "run_manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "development_parquets": len(dev_entries),
    }


def _git_commit() -> str | None:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short=10", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.strip()


def _fit_final_model(
    estimator,
    *,
    sparse: bool,
    memory_limit_gib: float,
    model_path: Path,
    model_name: str = "lightgbm_l1",
    selection_rule: str = "dual",
) -> dict:
    _progress("Ajustando modelo provisional con todo el periodo de entrenamiento")
    x_parts: list[pd.DataFrame] = []
    y_parts: list[pd.Series] = []
    date_parts: list[pd.Series] = []
    for path in list_split_parquets(
        SPLITS_DIR, split=DEV_SPLIT, start="2024-02", end="2025-01"
    ):
        _check_memory_limit(memory_limit_gib, f"antes de cargar {path.name} para modelo provisional")
        month = load_split_parquet(path, schema=CLEAN_V2_SCHEMA)
        day = month.dates.dt.normalize()
        mask = day <= pd.Timestamp(FINAL_TRAIN_END)
        if mask.any():
            x_parts.append(month.X.loc[mask].reset_index(drop=True))
            y_parts.append(month.y.loc[mask].reset_index(drop=True))
            date_parts.append(day.loc[mask].reset_index(drop=True))
        del month, day, mask
        gc.collect()
        _check_memory_limit(memory_limit_gib, f"carga de {path.name} para modelo provisional")

    X_train = pd.concat(x_parts, ignore_index=True)
    del x_parts
    gc.collect()
    _check_memory_limit(memory_limit_gib, "concatenación de X_train provisional")
    y_train = pd.concat(y_parts, ignore_index=True)
    del y_parts
    dates = pd.concat(date_parts, ignore_index=True)
    del date_parts
    gc.collect()
    if (
        dates.empty
        or dates.min() < pd.Timestamp(TRAIN_START)
        or dates.max() > pd.Timestamp(FINAL_TRAIN_END)
    ):
        raise AssertionError("El entrenamiento final rebasa las fechas oficiales permitidas.")

    final_estimator = clone(estimator)
    _check_memory_limit(memory_limit_gib, "datos listos para ajuste provisional")
    start = time.perf_counter()
    final_estimator.fit(X_train, y_train)
    fit_seconds = float(time.perf_counter() - start)
    _check_memory_limit(memory_limit_gib, "ajuste del modelo provisional")

    control_x = X_train.iloc[[0]].copy()
    expected_prediction = float(final_estimator.predict(control_x)[0])
    metadata_path = model_path.with_suffix(".json")
    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(final_estimator, model_path)
    reloaded = joblib.load(model_path)
    actual_prediction = float(reloaded.predict(control_x)[0])
    if not np.isclose(expected_prediction, actual_prediction, rtol=0.0, atol=1e-12):
        raise AssertionError("El modelo recargado no reproduce prediccion_control.")
    provenance = _data_provenance()
    metadata = {
        "model": model_name,
        "artifact": model_path.name,
        "created_date": RUN_DATE,
        "provisional": True,
        "selection_is_final": False,
        "selection_rule": selection_rule,
        "training_split": DEV_SPLIT,
        "training_start": "2024-02-01",
        "training_end": FINAL_TRAIN_END,
        "n_train": int(len(X_train)),
        "n_features": int(X_train.shape[1]),
        "sparse_preprocessing": sparse,
        "random_state": RANDOM_STATE,
        "estimator_params": unwrap_estimator(final_estimator).get_params(deep=False),
        "fit_seconds": fit_seconds,
        "git_commit": _git_commit(),
        "prediccion_control": expected_prediction,
        "reload_prediction": actual_prediction,
        **provenance,
    }
    metadata_path.write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    del reloaded, final_estimator, X_train, y_train, control_x
    gc.collect()
    return {"model_path": str(model_path.relative_to(PROJECT_ROOT)), **metadata}


def run_full_confirmation(
    *,
    sparse: bool = True,
    memory_limit_gib: float = MEMORY_LIMIT_GIB,
    save_model: bool = True,
    objective: str = "l1",
) -> dict:
    _check_objective(objective)
    candidate_name = CANDIDATE_NAMES[objective]
    label = f"LightGBM {objective.upper()}"
    paths = _output_paths(RUN_DATE, objective)
    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    _progress(
        f"Iniciando confirmación de {label}; solo desarrollo, cuatro cortes, sin OOF ni test"
    )
    cgroup_status = _cgroup_memory_status()
    if cgroup_status is not None:
        current_gib, limit_cgroup_gib = cgroup_status
        _progress(
            f"Memoria cgroup: {current_gib:.2f}/{limit_cgroup_gib:.2f} GiB; "
            f"reserva preventiva {CGROUP_MEMORY_RESERVE_GIB:.2f} GiB"
        )
    _check_memory_limit(memory_limit_gib, "inicio de la ejecución")
    _progress("Indexando fechas de los Parquet de desarrollo")
    split_dates = []
    for path in list_split_parquets(
        SPLITS_DIR, split=DEV_SPLIT, start="2024-02", end="2025-01"
    ):
        _check_memory_limit(memory_limit_gib, f"antes de indexar {path.name}")
        _progress(f"Indexando {path.name}")
        month = load_split_parquet(path, schema=CLEAN_V2_SCHEMA)
        split_dates.append(month.dates)
        del month
        gc.collect()
    dates = pd.concat(split_dates, ignore_index=True)
    development_rows = len(dates)
    del split_dates
    splitter = ExpandingTemporalSplitter.from_official(dates)
    del dates
    gc.collect()
    if len(splitter.blocks) != 4 or splitter.gap_days != SPLIT_GAP_DAYS:
        raise AssertionError("Los cortes o la pausa activa no coinciden con P12.")

    all_rows: list[dict] = []
    r3_frames: list[pd.DataFrame] = []
    r4_frames: dict[str, list[pd.DataFrame]] = {}
    worst_errors = None
    candidate_template = None
    peak_gib = _peak_rss_gib()
    summary_path = paths["summary"]
    per_block_path = paths["per_block"]
    r3_path = paths["r3"]
    r4_path = paths["r4"]
    context_path = paths["context"]
    completed_blocks: list[str] = []

    def save_progress(status: str, current_block: str | None, phase: str) -> None:
        progress = {
            "status": status,
            "phase": phase,
            "run_date": RUN_DATE,
            "objective": objective,
            "data_split": DEV_SPLIT,
            "test_parquets_read": False,
            "oof_probs_read": False,
            "development_rows": development_rows,
            "n_features": FEATURE_COUNT,
            "gap_days": splitter.gap_days,
            "active_blocks": [item.name for item in splitter.blocks],
            "completed_blocks": completed_blocks.copy(),
            "current_block": current_block,
            "peak_rss_gib": _peak_rss_gib(),
            "memory_limit_gib": memory_limit_gib,
            "cgroup_memory": _cgroup_memory_status(),
        }
        context_path.write_text(
            json.dumps(progress, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        if all_rows:
            pd.DataFrame(all_rows).to_csv(per_block_path, index=False)

    for block in splitter.blocks:
        _progress(f"{block.name}: cargando datos")
        save_progress("running", block.name, "loading_fold")
        fold = _load_fold_data(
            block, memory_limit_gib=memory_limit_gib
        )
        _check_memory_limit(memory_limit_gib, f"carga completa de {block.name}")
        _progress(
            f"{block.name}: {len(fold.X_train):,} filas train, "
            f"{len(fold.X_val):,} validación; RSS máx. {_peak_rss_gib():.2f} GiB"
        )
        candidate_template = _candidate(fold.feature_names, sparse=sparse, objective=objective)
        models = {
            "train_mean": DummyRegressor(strategy="mean"),
            "zero": ConstantDelayRegressor(value=0.0),
        }
        for name, estimator in models.items():
            estimator.fit(fold.X_train, fold.y_train)
            pred_train = estimator.predict(fold.X_train)
            pred_val = estimator.predict(fold.X_val)
            all_rows.append(
                _metrics_row(name, block.name, fold.y_train, fold.y_val, pred_train, pred_val, 0.0)
            )
            del pred_train, pred_val

        model = clone(candidate_template)
        save_progress("running", block.name, "fitting_candidate")
        _progress(f"{block.name}: ajustando {label}")
        start = time.perf_counter()
        model.fit(fold.X_train, fold.y_train)
        _check_memory_limit(memory_limit_gib, f"ajuste de LightGBM para {block.name}")
        fit_seconds = float(time.perf_counter() - start)
        pred_train = np.asarray(model.predict(fold.X_train), dtype="float64").ravel()
        pred_val = np.asarray(model.predict(fold.X_val), dtype="float64").ravel()
        _check_memory_limit(memory_limit_gib, f"predicciones de LightGBM para {block.name}")
        all_rows.append(
            _metrics_row(
                candidate_name,
                block.name,
                fold.y_train,
                fold.y_val,
                pred_train,
                pred_val,
                fit_seconds,
            )
        )
        candidate_row = all_rows[-1]
        train_mean_row = next(
            row for row in all_rows
            if row["block"] == block.name and row["model"] == "train_mean"
        )
        zero_row = next(
            row for row in all_rows
            if row["block"] == block.name and row["model"] == "zero"
        )
        _progress(
            f"{block.name}: RMSE {objective.upper()}={candidate_row['val_rmse']:.3f} "
            f"(train_mean={train_mean_row['val_rmse']:.3f}); "
            f"MedAE {objective.upper()}={candidate_row['val_median_ae']:.3f} "
            f"(zero={zero_row['val_median_ae']:.3f}); "
            f"RSS máx. {_peak_rss_gib():.2f} GiB"
        )

        bins = metrics_by_delay_bin(fold.y_val, pred_val)
        bins["model"] = candidate_name
        bins["block"] = block.name
        contribution = bins["n"] * bins["rmse"] ** 2
        bins["mse_contribution_share"] = contribution / contribution.sum()
        r3_frames.append(bins)

        slices = build_r4_slice_tables(
            fold.val_meta,
            fold.val_dates,
            fold.y_val,
            pred_val,
        )
        for name, frame in slices.items():
            r4_frames.setdefault(name, []).append(frame.assign(block=block.name))
        if block.name == "corte_4":
            val_split = LoadedSplit(
                X=fold.X_val,
                y=fold.y_val,
                keys=fold.val_keys,
                dates=fold.val_dates,
                meta=fold.val_meta,
                feature_names=fold.feature_names,
                prob_cols=(),
                ignored_columns=(),
            )
            worst_errors = top_worst_errors(
                val_split, np.arange(len(fold.y_val)), pred_val, top_n=10
            )

        del model, pred_train, pred_val, bins, slices, fold, models
        gc.collect()
        peak_gib = max(peak_gib, _check_memory_limit(memory_limit_gib, block.name))
        completed_blocks.append(block.name)
        save_progress("running", None, "fold_completed")
        _progress(f"{block.name}: métricas y checkpoint guardados")

    per_block = pd.DataFrame(all_rows)
    summary = _summarize(per_block, candidate=candidate_name)
    candidate_row = summary.loc[summary["model"] == candidate_name].iloc[0]
    candidate_pass = bool(candidate_row["dual_pass_all_blocks"])
    candidate_selected = _candidate_selected(summary, objective)
    r3 = pd.concat(r3_frames, ignore_index=True)
    r4 = {name: pd.concat(parts, ignore_index=True) for name, parts in r4_frames.items()}

    summary.to_csv(summary_path, index=False)
    per_block.to_csv(per_block_path, index=False)
    r3.to_csv(r3_path, index=False)
    r4["per_block"] = per_block.loc[per_block["model"] == candidate_name].copy()
    r4["per_block"].to_csv(r4_path, index=False)
    if worst_errors is not None:
        worst_errors.to_csv(paths["top_errors"], index=False)
    r4_prefix = paths["r4"].name.removesuffix(f"per_block_{RUN_DATE}.csv")
    for name, frame in r4.items():
        if name != "per_block":
            frame.to_csv(TABLES_DIR / f"{r4_prefix}{name}_{RUN_DATE}.csv", index=False)

    artifact = None
    if candidate_selected and save_model:
        if candidate_template is None:
            raise AssertionError(f"No se construyó el candidato {label}.")
        save_progress("running", None, "fitting_provisional_model")
        artifact = _fit_final_model(
            candidate_template,
            sparse=sparse,
            memory_limit_gib=memory_limit_gib,
            model_path=paths["model"],
            model_name=candidate_name,
            selection_rule=SELECTION_RULES[objective],
        )
        peak_gib = max(peak_gib, _check_memory_limit(memory_limit_gib, "persistencia provisional"))

    provenance = _data_provenance()
    context = {
        "status": "completed",
        "run_date": RUN_DATE,
        "git_commit": _git_commit(),
        "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "data_split": DEV_SPLIT,
        "test_parquets_read": False,
        "oof_probs_read": False,
        "development_rows": development_rows,
        "n_features": FEATURE_COUNT,
        "gap_days": splitter.gap_days,
        "active_blocks": [block.name for block in splitter.blocks],
        "objective": objective,
        "estimator_objective": OBJECTIVES[objective],
        "candidate": candidate_name,
        "candidate_dual_pass_all_blocks": candidate_pass,
        "candidate_rmse_pass_all_blocks": bool(candidate_row["rmse_pass_all_blocks"]),
        "selection_rule": SELECTION_RULES[objective],
        "candidate_selected": candidate_selected,
        "selection_is_final": False,
        "sparse_preprocessing": sparse,
        "peak_rss_gib": peak_gib,
        "memory_limit_gib": memory_limit_gib,
        "rows_by_block": (
            per_block.loc[per_block["model"] == candidate_name, ["block", "n_train", "n_val"]]
            .to_dict(orient="records")
        ),
        "summary_csv": str(summary_path.relative_to(PROJECT_ROOT)),
        "per_block_csv": str(per_block_path.relative_to(PROJECT_ROOT)),
        "r3_csv": str(r3_path.relative_to(PROJECT_ROOT)),
        "r4_csv": str(r4_path.relative_to(PROJECT_ROOT)),
        "provisional_model": artifact,
        **provenance,
    }
    context_path.write_text(
        json.dumps(context, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    _progress(
        f"Confirmación de {label} completada: RMSE frente a train_mean "
        f"{int(candidate_row['rmse_pass_blocks'])}/4; regla dual "
        f"{int(candidate_row['dual_pass_blocks'])}/4; contexto: {context_path.name}"
    )
    print(json.dumps(context, indent=2, ensure_ascii=False))
    print(summary.to_string(index=False))
    return context


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dense", action="store_true", help="Usa salida densa en lugar de la dispersa.")
    parser.add_argument(
        "--memory-limit-gib",
        type=float,
        default=MEMORY_LIMIT_GIB,
        help="Límite RSS máximo (GiB), por defecto 8.",
    )
    parser.add_argument(
        "--no-save-model",
        action="store_true",
        help="Solo evalúa los cuatro cortes; no ajusta el candidato final provisional.",
    )
    parser.add_argument(
        "--objective",
        choices=sorted(OBJECTIVES),
        default="l1",
        help=(
            "Pérdida del LightGBM: l1 (mediana, contrato D36 del 3-dic, regla dual) o "
            "l2 (media condicional, regresión principal según D37, regla RMSE). Las "
            "salidas l2 llevan `full_dev_l2` en el nombre."
        ),
    )
    args = parser.parse_args()
    if args.memory_limit_gib <= 0:
        parser.error("--memory-limit-gib debe ser mayor que cero.")
    run_full_confirmation(
        sparse=not args.dense,
        memory_limit_gib=args.memory_limit_gib,
        save_model=not args.no_save_model,
        objective=args.objective,
    )


if __name__ == "__main__":
    main()
