"""
Evaluador común de modelos de regresión sobre los cortes temporales crecientes (P12).

Mide en cada corte:
  - Métrica principal: `RMSE` (`val_rmse`, sensible a la cola severa, D18).
  - Métrica secundaria: `MedAE` (`val_median_ae`, comportamiento robusto en el centro, D18).
  - Complementarias: `MAE`, `R²`, sesgo medio (`mean_error`), brecha `val_rmse - train_rmse`
    (para diagnóstico de capacidad en R4) y tiempos de ajuste/predicción.
"""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
from typing import Any, Mapping

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, clone

from config import RESULTS_DIR
from src.regression.io import LoadedSplit
from src.regression.metrics import core_regression_metrics, metrics_by_delay_bin
from src.regression.splits import ExpandingTemporalSplitter


def evaluate_model_cv(
    name: str,
    estimator: BaseEstimator,
    split_info: LoadedSplit,
    splitter: ExpandingTemporalSplitter,
    *,
    compute_bins: bool = False,
) -> dict:
    """
    Evalúa un estimador clonado corte a corte sobre `splitter`, liberando cada copia
    al terminar el pliegue para respetar el presupuesto de 8 GiB de RAM.
    """
    per_block_rows: list[dict] = []
    oof_true_parts: list[np.ndarray] = []
    oof_pred_parts: list[np.ndarray] = []

    for block, train_idx, val_idx in splitter.iter_named_splits(split_info.X):
        model = clone(estimator)
        X_train = split_info.X.iloc[train_idx]
        y_train = split_info.y.iloc[train_idx]
        X_val = split_info.X.iloc[val_idx]
        y_val = split_info.y.iloc[val_idx]

        t0 = time.perf_counter()
        model.fit(X_train, y_train)
        fit_sec = float(time.perf_counter() - t0)

        t1 = time.perf_counter()
        pred_val = np.asarray(model.predict(X_val), dtype="float64").ravel()
        pred_sec = float(time.perf_counter() - t1)
        pred_train = np.asarray(model.predict(X_train), dtype="float64").ravel()

        val_m = core_regression_metrics(y_val, pred_val)
        train_m = core_regression_metrics(y_train, pred_train)

        per_block_rows.append(
            {
                "model": name,
                "block": block.name,
                "n_train": int(len(train_idx)),
                "n_val": int(len(val_idx)),
                "val_rmse": val_m["rmse"],
                "val_median_ae": val_m["median_ae"],
                "val_mae": val_m["mae"],
                "val_r2": val_m["r2"],
                "val_mean_error": val_m["mean_error"],
                "train_rmse": train_m["rmse"],
                "train_median_ae": train_m["median_ae"],
                "train_mae": train_m["mae"],
                "rmse_gap": float(val_m["rmse"] - train_m["rmse"]),
                "fit_seconds": fit_sec,
                "predict_seconds": pred_sec,
            }
        )

        if compute_bins:
            oof_true_parts.append(y_val.to_numpy(dtype="float64"))
            oof_pred_parts.append(pred_val)

        del model

    per_block_df = pd.DataFrame(per_block_rows)
    out = {"per_block": per_block_df}
    if compute_bins and oof_true_parts:
        out["bins"] = metrics_by_delay_bin(
            np.concatenate(oof_true_parts),
            np.concatenate(oof_pred_parts),
        )
    return out


def evaluate_models_cv(
    models: Mapping[str, BaseEstimator],
    split_info: LoadedSplit,
    splitter: ExpandingTemporalSplitter,
    *,
    rmse_anchor: str = "train_mean",
    medae_anchor: str = "zero",
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Evalúa un diccionario `{nombre: estimador}` sobre exactamente los mismos cortes
    temporales y devuelve `(summary_df, per_block_df)` ordenados por `val_rmse_mean`
    (principal) y `val_median_ae_mean` (secundaria).
    """
    if not models:
        raise ValueError("El diccionario `models` no puede estar vacío.")

    block_frames: list[pd.DataFrame] = []
    for name, est in models.items():
        res = evaluate_model_cv(name, est, split_info, splitter, compute_bins=False)
        block_frames.append(res["per_block"])

    per_block_df = pd.concat(block_frames, ignore_index=True)

    rmse_ref: pd.Series | None = None
    if rmse_anchor in models:
        rmse_ref = (
            per_block_df.loc[per_block_df["model"] == rmse_anchor]
            .set_index("block")["val_rmse"]
        )

    medae_ref: pd.Series | None = None
    if medae_anchor in models:
        medae_ref = (
            per_block_df.loc[per_block_df["model"] == medae_anchor]
            .set_index("block")["val_median_ae"]
        )

    summary_rows: list[dict] = []
    for name in models:
        sub = per_block_df.loc[per_block_df["model"] == name].set_index("block")
        beats_rmse = (
            bool((sub["val_rmse"] < rmse_ref.reindex(sub.index)).all())
            if rmse_ref is not None and name != rmse_anchor
            else False
        )
        beats_medae = (
            bool((sub["val_median_ae"] < medae_ref.reindex(sub.index)).all())
            if medae_ref is not None and name != medae_anchor
            else False
        )
        summary_rows.append(
            {
                "model": name,
                "val_rmse_mean": float(sub["val_rmse"].mean()),
                "val_rmse_std": float(sub["val_rmse"].std(ddof=0)),
                "val_median_ae_mean": float(sub["val_median_ae"].mean()),
                "val_median_ae_std": float(sub["val_median_ae"].std(ddof=0)),
                "val_mae_mean": float(sub["val_mae"].mean()),
                "val_r2_mean": float(sub["val_r2"].mean()),
                "val_mean_error_mean": float(sub["val_mean_error"].mean()),
                "train_rmse_mean": float(sub["train_rmse"].mean()),
                "rmse_gap_mean": float(sub["rmse_gap"].mean()),
                "beats_mean_on_rmse_all_blocks": beats_rmse,
                "beats_zero_on_medae_all_blocks": beats_medae,
                "fit_seconds_total": float(sub["fit_seconds"].sum()),
                "n_blocks": int(len(sub)),
            }
        )

    summary_df = (
        pd.DataFrame(summary_rows)
        .sort_values(["val_rmse_mean", "val_median_ae_mean"], ascending=[True, True])
        .reset_index(drop=True)
    )
    return summary_df, per_block_df


def _read_manifest_provenance(run_manifest_path: Path) -> dict[str, Any]:
    """Extrae `git_commit`, `data_version` y hash agregado de `desarrollo_*.parquet` desde `run_manifest.json`."""
    if not run_manifest_path.is_file():
        return {"git_commit": None, "data_version": None, "datos_sha256": None}
    payload = json.loads(run_manifest_path.read_text(encoding="utf-8"))
    salidas = payload.get("salidas", [])
    dev_hashes = sorted(
        str(item.get("sha256", ""))
        for item in salidas
        if item.get("conjunto") in ("desarrollo", "train") and item.get("sha256")
    )
    combined_sha = (
        hashlib.sha256("|".join(dev_hashes).encode("utf-8")).hexdigest()
        if dev_hashes
        else None
    )
    return {
        "git_commit": payload.get("git_commit"),
        "data_version": payload.get("data_version"),
        "datos_sha256": combined_sha,
    }


def save_candidate_record(
    model_name: str,
    *,
    per_block_df: pd.DataFrame,
    family: str | None = None,
    params: Mapping[str, Any] | None = None,
    notes: str = "",
    control_prediction: float | None = None,
    candidates_dir: Path | None = None,
    run_manifest_path: Path | None = None,
) -> Path:
    """
    Persiste un resumen JSON estructurado en `results/candidates/<model_name>.json`
    conforme a `PLAN_v2.md` (§5.5, §7.8, S15–S16).
    """
    out_dir = Path(candidates_dir) if candidates_dir is not None else (RESULTS_DIR / "candidates")
    manifest_file = (
        Path(run_manifest_path)
        if run_manifest_path is not None
        else (RESULTS_DIR / "run_manifest.json")
    )
    sub = per_block_df.copy()
    if "model" in sub.columns and (sub["model"] == model_name).any():
        sub = sub.loc[sub["model"] == model_name].copy()
    if sub.empty:
        raise ValueError(f"No hay filas para el modelo '{model_name}' en `per_block_df`.")

    prov = _read_manifest_provenance(manifest_file)
    record = {
        "task": "regression",
        "target": "ArrDelay",
        "model": model_name,
        "model_name": model_name,
        "family": family or model_name,
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git_commit": prov["git_commit"],
        "data_version": prov["data_version"],
        "datos_sha256": prov["datos_sha256"],
        "params": dict(params or {}),
        "summary": {
            "val_rmse_mean": float(sub["val_rmse"].mean()),
            "val_rmse_std": float(sub["val_rmse"].std(ddof=0)),
            "val_median_ae_mean": float(sub["val_median_ae"].mean()),
            "val_median_ae_std": float(sub["val_median_ae"].std(ddof=0)),
            "val_mae_mean": float(sub["val_mae"].mean()),
            "val_r2_mean": float(sub["val_r2"].mean()),
            "val_mean_error_mean": float(sub["val_mean_error"].mean()),
            "train_rmse_mean": float(sub["train_rmse"].mean()),
            "rmse_gap_mean": float(sub["rmse_gap"].mean()),
            "fit_seconds_total": float(sub["fit_seconds"].sum()),
            "n_blocks": int(len(sub)),
        },
        "per_block": sub.to_dict(orient="records"),
        "prediccion_control": (
            float(control_prediction) if control_prediction is not None else None
        ),
        "notes": notes,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_name = "".join(ch if (ch.isalnum() or ch in ("-", "_")) else "_" for ch in model_name)
    out_path = out_dir / f"reg_{safe_name}.json"
    out_path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return out_path
