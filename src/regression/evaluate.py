"""
Evaluador común de modelos de regresión sobre los cortes temporales crecientes (P12).

Mide en cada corte:
  - Métrica principal: `RMSE` (`val_rmse`, sensible a la cola severa, D18).
  - Métrica secundaria: `MedAE` (`val_median_ae`, comportamiento robusto en el centro, D18).
  - Complementarias: `MAE`, `R²`, sesgo medio (`mean_error`), brecha `val_rmse - train_rmse`
    (para diagnóstico de capacidad en R4) y tiempos de ajuste/predicción.
"""

import time
from typing import Mapping

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, clone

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
