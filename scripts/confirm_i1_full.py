"""Confirm I1 on all OOF-covered development rows without loading test data."""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config import DEV_SPLIT, RESULTS_DIR, SPLITS_DIR
from scripts.confirm_regression_full import (
    _cgroup_memory_status,
    _check_memory_limit,
    _peak_rss_gib,
    _progress,
)
from src.oof import validate_oof
from src.regression.hierarchical import (
    BINARY_PROB_COL,
    attach_oof_probabilities,
    load_and_validate_oof,
)
from src.regression.io import list_split_parquets, load_split_parquet
from src.regression.metrics import core_regression_metrics
from src.regression.pipeline import build_regressor
from src.regression.schema import CLEAN_V2_SCHEMA
from src.regression.splits import OFFICIAL_BLOCKS

EXPECTED_OOF_SHA256 = (
    "2e33b0aaf1d3392a898e0b9de86f6b589273738a480f657011b7e8c0ba04fbfb"
)
BASELINE_PATH = (
    PROJECT_ROOT
    / "models/regression/best_regressor_no_oof_full_dev_2026-12-03.json"
)
OOF_METADATA_PATH = PROJECT_ROOT / "data/processed/oof_probs.meta.json"
# Donde lo deja el notebook 04 y lo busca el 06; otra ubicación se pasa con --oof-path.
DEFAULT_OOF_PATH = PROJECT_ROOT / "data" / "processed" / "oof_probs.parquet"


def _portable_path(path: Path) -> str:
    """Ruta para el contexto: relativa al repositorio, o solo el nombre si está fuera.

    La identidad del artefacto la fija su SHA-256; la ruta absoluta de una máquina
    no ayuda a reproducir y expone su estructura de carpetas.
    """
    try:
        return path.resolve().relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return path.name
TABLES_DIR = RESULTS_DIR / "tables"
MODE_COLUMNS = {
    "none": (),
    "binary_only": (BINARY_PROB_COL,),
    "all_causes": (
        "prob_OnTime",
        "prob_Delay_Carrier",
        "prob_Delay_Weather",
        "prob_Delay_NAS",
        "prob_Delay_LateAircraft",
    ),
}
MODES = tuple(MODE_COLUMNS)
# Pérdida del regresor. "l1" (mediana) es el contrato de I1 del 3-dic; "l2"
# (media condicional) alinea la pérdida con el RMSE, la métrica principal.
# Con "l2" solo cambia el objetivo; el resto de hiperparámetros es el mismo.
OBJECTIVES = {"l1": "regression_l1", "l2": "regression"}
OUTPUT_KINDS = {
    "summary": "csv",
    "per_block": "csv",
    "coverage": "csv",
    "paired": "csv",
    "context": "json",
}
MEMORY_RESERVE_GIB = 2.0
FIT_START_RESERVE_GIB = 4.0


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _available_memory_gib() -> float | None:
    try:
        lines = Path("/proc/meminfo").read_text(encoding="ascii").splitlines()
    except OSError:
        return None
    available = next(
        (line for line in lines if line.startswith("MemAvailable:")), None
    )
    if available is None:
        return None
    return float(available.split()[1]) / (1024**2)


def _guard_memory(limit_gib: float, phase: str, *, reserve_gib: float) -> None:
    peak = _check_memory_limit(limit_gib, phase)
    available = _available_memory_gib()
    if available is not None and available < reserve_gib:
        raise MemoryError(
            f"Memoria disponible {available:.2f} GiB por debajo de la reserva "
            f"de {reserve_gib:.2f} GiB durante {phase}; RSS máximo {peak:.2f} GiB."
        )


class _LightGBMMemoryGuard:
    order = 0
    before_iteration = False

    def __init__(self, limit_gib: float, block: str, mode: str) -> None:
        self.limit_gib = limit_gib
        self.block = block
        self.mode = mode

    def __call__(self, env) -> None:
        if env.iteration % 5 == 0:
            _guard_memory(
                self.limit_gib,
                f"{self.block}/{self.mode}, iteración {env.iteration + 1}",
                reserve_gib=MEMORY_RESERVE_GIB,
            )


def _atomic_json(path: Path, payload: dict) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _save_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    temporary = path.with_suffix(path.suffix + ".tmp")
    pd.DataFrame(rows).to_csv(temporary, index=False)
    temporary.replace(path)


def _model_params() -> dict:
    metadata = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    if (
        metadata.get("model") != "lightgbm_l1"
        or metadata.get("provisional") is not True
        or metadata.get("selection_is_final") is not False
        or metadata.get("n_features") != 115
        or metadata.get("training_split") != "desarrollo"
    ):
        raise ValueError(f"El baseline provisional no cumple el contrato: {BASELINE_PATH}")
    params = metadata["estimator_params"]
    if (
        params.get("objective") != "regression_l1"
        or params.get("n_estimators") != 300
        or params.get("random_state") != 42
        or params.get("n_jobs") != 2
    ):
        raise ValueError("Los parámetros del baseline no coinciden con el protocolo I1.")
    return metadata


def _estimator_params_for(objective: str, base_params: dict) -> dict:
    """Copia los parámetros del baseline cambiando solo la pérdida."""
    if objective not in OBJECTIVES:
        raise ValueError(
            f"Objetivo desconocido: {objective!r}; usa uno de {sorted(OBJECTIVES)}."
        )
    params = dict(base_params)
    params["objective"] = OBJECTIVES[objective]
    return params


def _output_paths(run_id: str, objective: str) -> dict[str, Path]:
    """Rutas de salida; las de L2 no coinciden con el patrón de las de L1."""
    prefix = "i1_oof_full" if objective == "l1" else f"i1_oof_full_{objective}"
    return {
        kind: TABLES_DIR / f"{prefix}_{kind}_{run_id}.{extension}"
        for kind, extension in OUTPUT_KINDS.items()
    }


def _prepare_fold(
    block,
    oof_df: pd.DataFrame,
    memory_limit_gib: float,
) -> tuple[pd.DataFrame, pd.Series, pd.DataFrame, pd.Series, dict]:
    train_X: list[pd.DataFrame] = []
    train_y: list[pd.Series] = []
    val_X: list[pd.DataFrame] = []
    val_y: list[pd.Series] = []
    feature_names: tuple[str, ...] | None = None
    eligible_train = matched_train = eligible_val = matched_val = 0
    coverage_by_month: list[dict] = []

    files = list_split_parquets(
        SPLITS_DIR,
        split=DEV_SPLIT,
        start=block.train_start.strftime("%Y-%m"),
        end=block.val_end.strftime("%Y-%m"),
    )
    if any(path.name.startswith("test_") for path in files):
        raise AssertionError("El selector de desarrollo devolvió un Parquet de test.")

    for path in files:
        month_name = path.stem[-7:]
        _guard_memory(
            memory_limit_gib,
            f"antes de cargar {path.name}",
            reserve_gib=MEMORY_RESERVE_GIB,
        )
        _progress(f"{block.name}: cargando solo desarrollo/{path.name}")
        month = load_split_parquet(path, schema=CLEAN_V2_SCHEMA)
        if feature_names is None:
            feature_names = tuple(month.feature_names)
        elif feature_names != tuple(month.feature_names):
            raise ValueError(f"El esquema de features cambia en {path.name}.")
        if len(feature_names) != 115:
            raise ValueError(
                f"Se esperaban 115 features en {path.name}; hay {len(feature_names)}."
            )

        dates = pd.to_datetime(month.dates).dt.normalize()
        train_mask = (dates >= block.train_start) & (dates <= block.train_end)
        val_mask = (dates >= block.val_start) & (dates <= block.val_end)
        eligible_train += int(train_mask.sum())
        eligible_val += int(val_mask.sum())

        month_oof = oof_df.loc[oof_df["oof_month"] == month_name]
        if month_oof.empty:
            if train_mask.any() or val_mask.any():
                coverage_by_month.append(
                    {
                        "month": month_name,
                        "development_rows": int(len(month.X)),
                        "oof_rows": 0,
                        "matched_rows": 0,
                    }
                )
            del month, month_oof
            gc.collect()
            continue

        linked, audit = attach_oof_probabilities(
            month, month_oof, mode="all_causes"
        )
        if audit["matched_rows"] != len(month.X) or len(month_oof) != len(month.X):
            raise ValueError(
                f"{month_name}: cobertura no exacta "
                f"(desarrollo={len(month.X)}, OOF={len(month_oof)}, "
                f"unión={audit['matched_rows']})."
            )
        linked.X[BINARY_PROB_COL] = (
            1.0 - linked.X["prob_OnTime"]
        ).astype("float32")
        linked_dates = pd.to_datetime(linked.dates).dt.normalize()
        linked_train_mask = (linked_dates >= block.train_start) & (
            linked_dates <= block.train_end
        )
        linked_val_mask = (linked_dates >= block.val_start) & (
            linked_dates <= block.val_end
        )
        matched_train += int(linked_train_mask.sum())
        matched_val += int(linked_val_mask.sum())
        coverage_by_month.append(
            {
                "month": month_name,
                "development_rows": int(len(month.X)),
                "oof_rows": int(len(month_oof)),
                "matched_rows": int(audit["matched_rows"]),
            }
        )
        if linked_train_mask.any():
            train_X.append(
                linked.X.loc[linked_train_mask].reset_index(drop=True)
            )
            train_y.append(linked.y.loc[linked_train_mask].reset_index(drop=True))
        if linked_val_mask.any():
            val_X.append(linked.X.loc[linked_val_mask].reset_index(drop=True))
            val_y.append(linked.y.loc[linked_val_mask].reset_index(drop=True))

        del month, month_oof, linked
        gc.collect()
        _guard_memory(
            memory_limit_gib,
            f"después de procesar {path.name}",
            reserve_gib=MEMORY_RESERVE_GIB,
        )

    if not train_X or not val_X:
        raise ValueError(f"{block.name}: el corte no tiene train y validación OOF.")
    X_train = pd.concat(train_X, ignore_index=True, copy=False)
    y_train = pd.concat(train_y, ignore_index=True, copy=False)
    X_val = pd.concat(val_X, ignore_index=True, copy=False)
    y_val = pd.concat(val_y, ignore_index=True, copy=False)
    del train_X, train_y, val_X, val_y
    gc.collect()
    if len(X_train) != len(y_train) or len(X_val) != len(y_val):
        raise AssertionError("X e y quedaron desalineados tras concatenar los meses.")
    if matched_train != len(X_train) or matched_val != len(X_val):
        raise AssertionError("Los conteos de cobertura no coinciden con las filas retenidas.")
    return X_train, y_train, X_val, y_val, {
        "block": block.name,
        "eligible_train_rows": eligible_train,
        "matched_train_rows": matched_train,
        "train_coverage": matched_train / max(1, eligible_train),
        "eligible_val_rows": eligible_val,
        "matched_val_rows": matched_val,
        "val_coverage": matched_val / max(1, eligible_val),
        "coverage_by_month": coverage_by_month,
    }


def _fit_and_score(
    block_name: str,
    X_train: pd.DataFrame,
    y_train: pd.Series,
    X_val: pd.DataFrame,
    y_val: pd.Series,
    feature_names: tuple[str, ...],
    params: dict,
    memory_limit_gib: float,
) -> tuple[list[dict], list[dict]]:
    y_train_values = y_train.to_numpy(dtype="float64")
    y_val_values = y_val.to_numpy(dtype="float64")
    baseline_predictions = {
        "train_mean": np.full(len(y_val), y_train_values.mean(), dtype="float64"),
        "zero": np.zeros(len(y_val), dtype="float64"),
    }
    records: list[dict] = []
    for name, predictions in baseline_predictions.items():
        records.append(
            {
                "model": name,
                "block": block_name,
                "n_train": len(y_train),
                "n_val": len(y_val),
                **{
                    f"val_{key}": value
                    for key, value in core_regression_metrics(
                        y_val_values, predictions
                    ).items()
                },
                "fit_seconds": 0.0,
            }
        )

    for mode in MODES:
        _guard_memory(
            memory_limit_gib,
            f"antes de ajustar {block_name}/{mode}",
            reserve_gib=FIT_START_RESERVE_GIB,
        )
        model = build_regressor(
            LGBMRegressor(**params),
            feature_columns=feature_names,
            prob_columns=MODE_COLUMNS[mode],
            scale=False,
            sparse=True,
        )
        started = time.monotonic()
        model.fit(
            X_train,
            y_train_values,
            model__callbacks=[
                _LightGBMMemoryGuard(memory_limit_gib, block_name, mode)
            ],
        )
        fit_seconds = time.monotonic() - started
        predictions = model.predict(X_val)
        _guard_memory(
            memory_limit_gib,
            f"después de predecir {block_name}/{mode}",
            reserve_gib=MEMORY_RESERVE_GIB,
        )
        records.append(
            {
                "model": mode,
                "block": block_name,
                "n_train": len(y_train),
                "n_val": len(y_val),
                **{
                    f"val_{key}": value
                    for key, value in core_regression_metrics(
                        y_val_values, predictions
                    ).items()
                },
                "fit_seconds": fit_seconds,
            }
        )
        del model, predictions
        gc.collect()

    indexed = {row["model"]: row for row in records}
    none = indexed["none"]
    train_mean = indexed["train_mean"]
    zero = indexed["zero"]
    for row in records:
        row["delta_rmse_vs_none"] = row["val_rmse"] - none["val_rmse"]
        row["delta_medae_vs_none"] = (
            row["val_median_ae"] - none["val_median_ae"]
        )
        row["delta_rmse_vs_train_mean"] = (
            row["val_rmse"] - train_mean["val_rmse"]
        )
        row["delta_medae_vs_zero"] = (
            row["val_median_ae"] - zero["val_median_ae"]
        )
        row["dual_pass"] = (
            row["delta_rmse_vs_train_mean"] < 0
            and row["delta_medae_vs_zero"] < 0
        )

    paired: list[dict] = []
    pairs = (
        ("binary_only", "none"),
        ("all_causes", "none"),
        ("all_causes", "binary_only"),
        ("none", "train_mean"),
        ("none", "zero"),
        ("binary_only", "train_mean"),
        ("binary_only", "zero"),
        ("all_causes", "train_mean"),
        ("all_causes", "zero"),
    )
    for first, second in pairs:
        left, right = indexed[first], indexed[second]
        paired.append(
            {
                "block": block_name,
                "comparison": f"{first}_vs_{second}",
                "n_val": len(y_val),
                "delta_rmse": left["val_rmse"] - right["val_rmse"],
                "delta_medae": (
                    left["val_median_ae"] - right["val_median_ae"]
                ),
                "delta_mae": left["val_mae"] - right["val_mae"],
                "negative_is_better": True,
            }
        )
    return records, paired


def run_confirmation(
    oof_path: Path,
    memory_limit_gib: float = 12.0,
    objective: str = "l1",
) -> dict:
    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    run_id = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    paths = _output_paths(run_id, objective)
    summary_path = paths["summary"]
    per_block_path = paths["per_block"]
    coverage_path = paths["coverage"]
    paired_path = paths["paired"]
    context_path = paths["context"]

    params_meta = _model_params()
    estimator_params = _estimator_params_for(
        objective, params_meta["estimator_params"]
    )
    if not oof_path.is_file():
        raise FileNotFoundError(f"No existe el Parquet OOF: {oof_path}")
    actual_sha = _sha256(oof_path)
    if actual_sha != EXPECTED_OOF_SHA256:
        raise ValueError(
            "El SHA-256 del OOF no coincide con C7: "
            f"{actual_sha} != {EXPECTED_OOF_SHA256}."
        )
    oof_meta = json.loads(OOF_METADATA_PATH.read_text(encoding="utf-8"))
    if (
        oof_meta.get("is_sample") is not False
        or oof_meta.get("full_coverage_checked") is not True
        or oof_meta.get("validation", {}).get("ok") is not True
    ):
        raise ValueError("Los metadatos de C7 no acreditan una cobertura completa válida.")

    active_blocks = [block for block in OFFICIAL_BLOCKS if block.name in {
        "corte_2",
        "corte_3",
        "corte_4",
    }]
    if len(active_blocks) != 3:
        raise AssertionError("I1 debe usar los cortes oficiales 2, 3 y 4.")
    context = {
        "status": "validating_oof",
        "phase": "oof_preflight",
        "run_id": run_id,
        "data_split": DEV_SPLIT,
        "test_parquets_read": False,
        "oof_path": _portable_path(oof_path),
        "oof_sha256": actual_sha,
        "oof_producer_git": oof_meta.get("git"),
        "oof_validation": None,
        "baseline_metadata": str(BASELINE_PATH.relative_to(PROJECT_ROOT)),
        "baseline_model": params_meta["model"],
        "baseline_is_provisional": params_meta["provisional"],
        "baseline_estimator_params": params_meta["estimator_params"],
        "objective": objective,
        "estimator_params": estimator_params,
        "n_features": params_meta["n_features"],
        "active_blocks": [block.name for block in active_blocks],
        "skipped_blocks": ["corte_1"],
        "memory_limit_gib": memory_limit_gib,
        "memory_reserve_gib": MEMORY_RESERVE_GIB,
        "cgroup_memory_at_start": _cgroup_memory_status(),
        "peak_rss_gib": _peak_rss_gib(),
        "completed_blocks": [],
        "result_files": {
            "summary": str(summary_path.relative_to(PROJECT_ROOT)),
            "per_block": str(per_block_path.relative_to(PROJECT_ROOT)),
            "coverage": str(coverage_path.relative_to(PROJECT_ROOT)),
            "paired": str(paired_path.relative_to(PROJECT_ROOT)),
            "context": str(context_path.relative_to(PROJECT_ROOT)),
        },
    }
    all_records: list[dict] = []
    all_paired: list[dict] = []
    coverage_rows: list[dict] = []

    def checkpoint(status: str, phase: str, current_block: str | None = None) -> None:
        context.update(
            {
                "status": status,
                "phase": phase,
                "current_block": current_block,
                "peak_rss_gib": _peak_rss_gib(),
                "cgroup_memory": _cgroup_memory_status(),
            }
        )
        _atomic_json(context_path, context)
        _save_csv(per_block_path, all_records)
        _save_csv(paired_path, all_paired)
        _save_csv(coverage_path, coverage_rows)

    checkpoint("running", "oof_preflight")
    try:
        cgroup_status = _cgroup_memory_status()
        if cgroup_status is not None and cgroup_status[1] < memory_limit_gib:
            raise MemoryError(
                f"El límite efectivo del cgroup es {cgroup_status[1]:.2f} GiB, "
                f"inferior al presupuesto solicitado de {memory_limit_gib:.2f} GiB; "
                "se aborta antes de leer OOF o Parquets de desarrollo."
            )
        _guard_memory(
            memory_limit_gib,
            "preflight inicial",
            reserve_gib=MEMORY_RESERVE_GIB,
        )
        _progress("Validando hash, metadatos y ventanas OOF; solo se leerá desarrollo.")
        raw_oof = pd.read_parquet(oof_path)
        report = validate_oof(
            raw_oof,
            windows=pd.DataFrame(oof_meta["windows"]),
            expected_counts=oof_meta["validation"]["expected_counts"],
        )
        if report.get("ok") is not True:
            raise ValueError(f"validate_oof rechazó el archivo: {report['failures']}")
        if report["n_rows"] != oof_meta["n_rows"]:
            raise ValueError("El número de filas OOF no coincide con sus metadatos.")
        context["oof_validation"] = report
        del raw_oof
        gc.collect()
        oof_df = load_and_validate_oof(oof_path)
        _guard_memory(
            memory_limit_gib,
            "validación y normalización de OOF",
            reserve_gib=MEMORY_RESERVE_GIB,
        )
        context["status"] = "running"
        context["phase"] = "loading_development"
        checkpoint("running", "loading_development")

        expected_months = oof_meta["validation"]["rows_per_month"]
        actual_months = oof_df["oof_month"].value_counts().to_dict()
        if actual_months != expected_months:
            raise ValueError("La cobertura mensual cargada no coincide con C7.")
        for block in active_blocks:
            _progress(f"{block.name}: preparando el universo común de filas enlazadas.")
            checkpoint("running", "loading_fold", block.name)
            X_train, y_train, X_val, y_val, coverage = _prepare_fold(
                block, oof_df, memory_limit_gib
            )
            coverage_rows.append(coverage)
            _guard_memory(
                memory_limit_gib,
                f"carga completa de {block.name}",
                reserve_gib=FIT_START_RESERVE_GIB,
            )
            feature_names = tuple(
                column
                for column in X_train.columns
                if not column.startswith("prob_")
            )
            if len(feature_names) != params_meta["n_features"]:
                raise ValueError(
                    f"{block.name}: hay {len(feature_names)} features base, "
                    f"esperadas {params_meta['n_features']}."
                )
            _progress(
                f"{block.name}: {coverage['matched_train_rows']:,}/"
                f"{coverage['eligible_train_rows']:,} train OOF; "
                f"{coverage['matched_val_rows']:,}/"
                f"{coverage['eligible_val_rows']:,} validación; "
                f"RSS máx. {_peak_rss_gib():.2f} GiB."
            )
            records, paired = _fit_and_score(
                block.name,
                X_train,
                y_train,
                X_val,
                y_val,
                feature_names,
                estimator_params,
                memory_limit_gib,
            )
            all_records.extend(records)
            all_paired.extend(paired)
            context["completed_blocks"].append(block.name)
            _save_csv(per_block_path, all_records)
            _save_csv(paired_path, all_paired)
            _save_csv(coverage_path, coverage_rows)
            del X_train, y_train, X_val, y_val
            gc.collect()
            _guard_memory(
                memory_limit_gib,
                f"finalización de {block.name}",
                reserve_gib=MEMORY_RESERVE_GIB,
            )
            checkpoint("running", "block_completed", block.name)

        if len(all_records) != len(active_blocks) * (len(MODES) + 2):
            raise AssertionError("Faltan resultados para algún modo o ancla.")
        summaries = []
        for name in (*MODES, "train_mean", "zero"):
            selected = pd.DataFrame(
                [row for row in all_records if row["model"] == name]
            )
            passed = int(selected["dual_pass"].sum())
            summaries.append(
                {
                    "model": name,
                    "n_blocks": len(selected),
                    "rmse_mean": selected["val_rmse"].mean(),
                    "rmse_std": selected["val_rmse"].std(ddof=0),
                    "medae_mean": selected["val_median_ae"].mean(),
                    "medae_std": selected["val_median_ae"].std(ddof=0),
                    "mae_mean": selected["val_mae"].mean(),
                    "bias_mean": selected["val_mean_error"].mean(),
                    "dual_pass_blocks": passed,
                    "dual_pass_all_blocks": passed == len(active_blocks),
                    "fit_seconds_total": selected["fit_seconds"].sum(),
                }
            )
        _save_csv(summary_path, summaries)
        context["status"] = "completed"
        context["phase"] = "complete"
        context["selection_is_final"] = False
        context["dual_rule_by_model"] = {
            row["model"]: {
                "passes": row["dual_pass_blocks"],
                "of": row["n_blocks"],
                "all_active_blocks": row["dual_pass_all_blocks"],
            }
            for row in summaries
        }
        checkpoint("completed", "complete")
        _progress(f"I1 terminado; resumen reproducible: {summary_path.name}")
        return context
    except Exception as exc:
        context["failure"] = f"{type(exc).__name__}: {exc}"
        checkpoint("failed", context.get("phase", "unknown"), context.get("current_block"))
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--oof-path",
        type=Path,
        default=DEFAULT_OOF_PATH,
        help="Parquet OOF de C7; por defecto, data/processed/oof_probs.parquet.",
    )
    parser.add_argument(
        "--memory-limit-gib",
        type=float,
        default=12.0,
        help=(
            "Límite preventivo de RSS. El baseline full-dev previo alcanzó "
            "11.29 GiB; el guard aborta si el cgroup no soporta el presupuesto."
        ),
    )
    parser.add_argument(
        "--objective",
        choices=sorted(OBJECTIVES),
        default="l1",
        help=(
            "Pérdida del regresor: l1 (mediana, contrato I1 del 3-dic) o l2 "
            "(media condicional, alineada con el RMSE). Las salidas l2 llevan "
            "el prefijo i1_oof_full_l2_."
        ),
    )
    args = parser.parse_args()
    if args.memory_limit_gib <= 0:
        parser.error("--memory-limit-gib debe ser positivo.")
    run_confirmation(
        args.oof_path.expanduser().resolve(),
        args.memory_limit_gib,
        args.objective,
    )


if __name__ == "__main__":
    main()
