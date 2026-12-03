"""Revalidación reproducible de R2–R4 sobre desarrollo (nunca carga test)."""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
from sklearn.base import clone

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config import DEV_SPLIT, PROCESSED_DIR, RANDOM_STATE, RESULTS_DIR, SPLITS_DIR, SPLIT_GAP_DAYS
from src.regression.baselines import build_baselines
from src.regression.diagnostics import (
    build_r4_slice_tables,
    chronological_learning_curve,
    top_worst_errors,
)
from src.regression.evaluate import evaluate_model_cv
from src.regression.io import load_frozen_split
from src.regression.metrics import core_regression_metrics, metrics_by_delay_bin
from src.regression.models import build_candidate_models
from src.regression.pipeline import build_regressor, unwrap_estimator
from src.regression.splits import ExpandingTemporalSplitter


SAMPLE_PER_MONTH = 15_000
RUN_DATE = date.today().isoformat()
TABLES_DIR = RESULTS_DIR / "tables"


def _params_json(name: str, estimator) -> str:
    params = unwrap_estimator(estimator).get_params(deep=False)
    if name in {"train_mean", "train_median", "zero", "recent_delay_rule"}:
        preprocessing = "direct_baseline"
    else:
        preprocessing = {
            "builder": "src.pipeline.build_preprocessor (P13)",
            "scale": name in {"linear", "ridge", "lasso", "elastic_net", "linear_ols_pruned"},
        }
    return json.dumps(
        {
            "estimator": params,
            "target_transform": "sign_log1p" if name.endswith("_signed_log") else "none",
            "preprocessing": preprocessing,
        },
        default=str,
        sort_keys=True,
    )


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


def _build_models(feature_columns: tuple[str, ...]) -> dict:
    models = build_baselines()
    candidates = build_candidate_models(
        feature_columns=feature_columns,
        include_ols_pruned=True,
        n_jobs=2,
        seed=RANDOM_STATE,
    )
    models.update(candidates)

    signed_log = build_candidate_models(
        feature_columns=feature_columns,
        signed_log_target=True,
        n_jobs=2,
        seed=RANDOM_STATE,
    )
    models["lightgbm_signed_log"] = signed_log["lightgbm"]
    models["lightgbm_tuned"] = build_regressor(
        LGBMRegressor(
            objective="regression",
            n_estimators=300,
            learning_rate=0.03,
            num_leaves=95,
            min_child_samples=100,
            subsample=0.8,
            subsample_freq=1,
            colsample_bytree=0.7,
            reg_alpha=0.5,
            reg_lambda=15,
            n_jobs=2,
            random_state=RANDOM_STATE,
            verbose=-1,
        ),
        feature_columns=feature_columns,
        scale=False,
    )
    return models


def _paired_summary(per_block: pd.DataFrame, models: dict) -> pd.DataFrame:
    counts = per_block.groupby("block")[["n_train", "n_val"]].nunique()
    if not (counts == 1).all().all():
        raise AssertionError("Los modelos R2 no comparten las mismas filas por corte.")

    indexed = per_block.set_index(["model", "block"])
    rmse_anchor = indexed.loc["train_mean", "val_rmse"]
    medae_anchor = indexed.loc["zero", "val_median_ae"]
    rows = []
    for model_name, estimator in models.items():
        block = indexed.loc[model_name].copy()
        block["delta_rmse_vs_train_mean"] = (
            block["val_rmse"] - rmse_anchor.reindex(block.index)
        )
        block["delta_medae_vs_zero"] = (
            block["val_median_ae"] - medae_anchor.reindex(block.index)
        )
        passed = (
            (block["delta_rmse_vs_train_mean"] < 0)
            & (block["delta_medae_vs_zero"] < 0)
        )
        rows.append(
            {
                "model": model_name,
                "params": _params_json(model_name, estimator),
                "n_blocks": len(block),
                "val_rmse_mean": block["val_rmse"].mean(),
                "val_rmse_std": block["val_rmse"].std(ddof=0),
                "val_median_ae_mean": block["val_median_ae"].mean(),
                "val_median_ae_std": block["val_median_ae"].std(ddof=0),
                "val_mae_mean": block["val_mae"].mean(),
                "val_mean_error_mean": block["val_mean_error"].mean(),
                "dual_pass_blocks": int(passed.sum()),
                "dual_pass_all_blocks": bool(passed.all()),
                "fit_seconds_total": block["fit_seconds"].sum(),
            }
        )
        per_block.loc[per_block["model"] == model_name, "delta_rmse_vs_train_mean"] = (
            block["delta_rmse_vs_train_mean"].to_numpy()
        )
        per_block.loc[per_block["model"] == model_name, "delta_medae_vs_zero"] = (
            block["delta_medae_vs_zero"].to_numpy()
        )
        per_block.loc[per_block["model"] == model_name, "dual_pass"] = passed.to_numpy()
    return pd.DataFrame(rows).sort_values(
        ["val_rmse_mean", "val_median_ae_mean"]
    ).reset_index(drop=True)


def _run_r2(split_info, splitter, models: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    block_frames = []
    for name, estimator in models.items():
        result = evaluate_model_cv(name, estimator, split_info, splitter)
        block_frames.append(result["per_block"])
        del result
        gc.collect()

    per_block = pd.concat(block_frames, ignore_index=True)
    summary = _paired_summary(per_block, models)
    suffix = RUN_DATE
    summary.to_csv(TABLES_DIR / f"r2_full_candidates_sample_summary_{suffix}.csv", index=False)
    per_block.to_csv(TABLES_DIR / f"r2_full_candidates_sample_per_block_{suffix}.csv", index=False)
    return summary, per_block


def _run_r3(split_info, splitter, models: dict, selected_model: str) -> pd.DataFrame:
    model_names = ["train_mean", "zero", selected_model]
    if "lightgbm_tuned" in models and selected_model != "lightgbm_tuned":
        model_names.append("lightgbm_tuned")

    rows = []
    for name in model_names:
        result = evaluate_model_cv(
            name, models[name], split_info, splitter, compute_bins=True
        )
        bins = result["bins"].copy()
        bins.insert(0, "model", name)
        bins["mse_contribution_share"] = (
            bins["n"] * bins["rmse"] ** 2
        ) / (bins["n"] * bins["rmse"] ** 2).sum()
        rows.append(bins)
        del result
        gc.collect()

    output = pd.concat(rows, ignore_index=True)
    output.to_csv(TABLES_DIR / f"r3_delay_bins_recheck_{RUN_DATE}.csv", index=False)
    return output


def _run_r4(
    split_info, splitter, estimator, model_name: str
) -> dict[str, pd.DataFrame]:
    per_block_metrics = []
    residual_tables: dict[str, list[pd.DataFrame]] = {}
    bins_by_block = []
    corte4_indices = None
    corte4_predictions = None

    for block, train_idx, val_idx in splitter.iter_named_splits(split_info.X):
        model = clone(estimator)
        model.fit(split_info.X.iloc[train_idx], split_info.y.iloc[train_idx])
        pred = np.asarray(model.predict(split_info.X.iloc[val_idx]), dtype="float64").ravel()
        metric = core_regression_metrics(split_info.y.iloc[val_idx], pred)
        per_block_metrics.append(
            {
                "block": block.name,
                "n_train": len(train_idx),
                "n_val": len(val_idx),
                **{f"val_{key}": value for key, value in metric.items()},
            }
        )
        bins = metrics_by_delay_bin(split_info.y.iloc[val_idx], pred)
        bins["model"] = model_name
        bins["block"] = block.name
        bins["mse_contribution_share"] = (
            bins["n"] * bins["rmse"] ** 2
        ) / (bins["n"] * bins["rmse"] ** 2).sum()
        bins_by_block.append(bins)
        tables = build_r4_slice_tables(
            split_info.meta.iloc[val_idx].reset_index(drop=True),
            split_info.dates.iloc[val_idx].reset_index(drop=True),
            split_info.y.iloc[val_idx],
            pred,
        )
        for kind, table in tables.items():
            residual_tables.setdefault(kind, []).append(
                table.assign(block=block.name)
            )
        if block.name == "corte_4":
            corte4_indices = val_idx
            corte4_predictions = pred
        del model
        gc.collect()

    if corte4_indices is None or corte4_predictions is None:
        raise AssertionError("No se encontró corte_4 para los diagnósticos R4.")

    output = {"per_block": pd.DataFrame(per_block_metrics)}
    output["bins_by_block"] = pd.concat(bins_by_block, ignore_index=True)
    for kind, frames in residual_tables.items():
        output[kind] = pd.concat(frames, ignore_index=True)
    output["learning_curve"] = chronological_learning_curve(
        estimator, split_info, splitter.blocks[-1]
    )
    output["worst_errors_corte4"] = top_worst_errors(
        split_info, corte4_indices, corte4_predictions, top_n=10
    )

    suffix = RUN_DATE
    output["per_block"].to_csv(TABLES_DIR / f"r4_recheck_per_block_{suffix}.csv", index=False)
    output["learning_curve"].to_csv(TABLES_DIR / f"r4_recheck_learning_curve_{suffix}.csv", index=False)
    output["bins_by_block"].to_csv(
        TABLES_DIR / f"r3_{model_name}_bins_by_block_{suffix}.csv", index=False
    )
    output["worst_errors_corte4"].to_csv(
        TABLES_DIR / f"r4_recheck_top_errors_corte4_{suffix}.csv", index=False
    )
    for kind, table in output.items():
        if kind in {"per_block", "learning_curve", "worst_errors_corte4", "bins_by_block"}:
            continue
        table.to_csv(TABLES_DIR / f"r4_recheck_{kind}_{suffix}.csv", index=False)
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--diagnostics-only",
        action="store_true",
        help="Recalcula R3/R4 con el modelo dual elegible de la tabla R2 ya generada.",
    )
    mode.add_argument(
        "--full-confirmation",
        action="store_true",
        help="Confirma LightGBM L1 contra train_mean/zero en desarrollo completo, por corte.",
    )
    parser.add_argument("--dense", action="store_true", help="En full-dev, desactiva la salida dispersa.")
    parser.add_argument(
        "--memory-limit-gib",
        type=float,
        default=8.0,
        help="En full-dev, límite RSS máximo (GiB), por defecto 8.",
    )
    parser.add_argument(
        "--no-save-model",
        action="store_true",
        help="En full-dev, no ajusta ni guarda el modelo provisional final.",
    )
    args = parser.parse_args()
    if args.full_confirmation:
        from scripts.confirm_regression_full import run_full_confirmation

        if args.memory_limit_gib <= 0:
            parser.error("--memory-limit-gib debe ser mayor que cero.")
        run_full_confirmation(
            sparse=not args.dense,
            memory_limit_gib=args.memory_limit_gib,
            save_model=not args.no_save_model,
        )
        return
    if args.dense or args.no_save_model or args.memory_limit_gib != 8.0:
        parser.error("--dense, --memory-limit-gib y --no-save-model solo aplican con --full-confirmation.")
    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    split_info = load_frozen_split(
        SPLITS_DIR,
        split=DEV_SPLIT,
        start="2024-02",
        end="2025-01",
        max_rows_per_month=SAMPLE_PER_MONTH,
        drop_quarantine=True,
        seed=RANDOM_STATE,
    )
    if len(split_info.X) == 0 or len(split_info.feature_names) != 115:
        raise AssertionError(
            f"Contrato inesperado: n={len(split_info.X)}, "
            f"features={len(split_info.feature_names)} (esperadas 115)."
        )
    if split_info.dates.max() > pd.Timestamp("2025-01-31"):
        raise AssertionError("La muestra incluye fechas posteriores al desarrollo permitido.")

    splitter = ExpandingTemporalSplitter.from_official(split_info.dates)
    if len(splitter.blocks) != 4 or splitter.gap_days != SPLIT_GAP_DAYS:
        raise AssertionError("Los cortes o la pausa activa no coinciden con P12.")
    models = _build_models(split_info.feature_names)

    if args.diagnostics_only:
        summary_path = TABLES_DIR / f"r2_full_candidates_sample_summary_{RUN_DATE}.csv"
        if not summary_path.is_file():
            raise FileNotFoundError(
                f"Falta la tabla R2 requerida para los diagnósticos: {summary_path}"
            )
        summary = pd.read_csv(summary_path)
        summary["params"] = summary["model"].map(
            lambda name: _params_json(name, models[name])
        )
        summary.to_csv(summary_path, index=False)
    else:
        summary, _ = _run_r2(split_info, splitter, models)

    eligible = summary.loc[summary["dual_pass_all_blocks"]]
    selected_name = (
        str(eligible.sort_values(["val_rmse_mean", "val_median_ae_mean"]).iloc[0]["model"])
        if not eligible.empty
        else str(summary.sort_values(["val_rmse_mean", "val_median_ae_mean"]).iloc[0]["model"])
    )

    r3 = _run_r3(split_info, splitter, models, selected_name)
    r4 = _run_r4(split_info, splitter, models[selected_name], selected_name)

    monthly_counts = (
        split_info.dates.dt.to_period("M").value_counts().sort_index().astype(int).to_dict()
    )
    context = {
        "run_date": RUN_DATE,
        "git_commit": _git_commit(),
        "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "data_split": DEV_SPLIT,
        "test_parquets_read": False,
        "oof_probs_present": (PROCESSED_DIR / "oof_probs.parquet").is_file(),
        "sample_rows": int(len(split_info.X)),
        "sample_per_month_cap": SAMPLE_PER_MONTH,
        "sample_seed": RANDOM_STATE,
        "monthly_sample_counts": {str(k): v for k, v in monthly_counts.items()},
        "n_features": len(split_info.feature_names),
        "gap_days": splitter.gap_days,
        "active_blocks": [block.name for block in splitter.blocks],
        "selected_for_diagnostics": selected_name,
        "selection_is_final": False,
        "r3_rows": len(r3),
        "r4_metrics_rows": len(r4["per_block"]),
    }
    (TABLES_DIR / f"r2_r4_recheck_context_{RUN_DATE}.json").write_text(
        json.dumps(context, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    print("R2–R4 revalidación; solo desarrollo, muestra común estratificada")
    print(json.dumps(context, indent=2, ensure_ascii=False))
    print("\nR2 resumen pareado (ordenado por RMSE y MedAE):")
    print(summary.to_string(index=False))
    print("\nR3 bins:")
    print(r3.to_string(index=False))
    print("\nR4 por corte:")
    print(r4["per_block"].to_string(index=False))
    print("\nCurva de aprendizaje R4 (corte_4):")
    print(r4["learning_curve"].to_string(index=False))


if __name__ == "__main__":
    main()
