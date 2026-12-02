"""
Búsqueda hiperparamétrica reproducible sobre los cortes temporales crecientes
de P12 (PLAN.md · R2 y C3, S07).

Cada configuración se evalúa en exactamente los mismos cortes (`corte_1`..`corte_4`)
reajustando `src.pipeline.build_preprocessor` dentro de cada corte, seleccionando por
`RMSE` medio (principal, atípicos) con desempate en `MedAE` medio (secundaria, centro)
y comparando corte a corte (`Δk`) las dos mejores configuraciones (S07).
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from itertools import product
import json
import math
from pathlib import Path
import sys
import time
from typing import Any, Callable, Mapping, Sequence

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator

if str(Path(__file__).resolve().parents[2]) not in sys.path:
    sys.path.append(str(Path(__file__).resolve().parents[2]))

from config import RANDOM_STATE
from src.regression.evaluate import evaluate_model_cv, save_candidate_record
from src.regression.io import LoadedSplit
from src.regression.metrics import paired_block_comparison
from src.regression.splits import ExpandingTemporalSplitter

# Espacios de búsqueda con escalas logarítmicas para regularización y tasas (PLAN · C3 / S07)
DEFAULT_SEARCH_SPACES: dict[str, dict[str, list]] = {
    "ridge": {
        "alpha": [1e-2, 1e-1, 1.0, 10.0, 100.0, 1000.0],
    },
    "lasso": {
        "alpha": [1e-3, 1e-2, 5e-2, 1e-1, 5e-1, 1.0],
    },
    "elastic_net": {
        "alpha": [1e-3, 1e-2, 1e-1, 1.0],
        "l1_ratio": [0.2, 0.5, 0.8],
    },
    "decision_tree": {
        "max_depth": [6, 10, 14, 18],
        "min_samples_leaf": [20, 50, 100, 250],
    },
    "random_forest": {
        "n_estimators": [80, 150],
        "max_depth": [12, 16, 20],
        "min_samples_leaf": [25, 50, 100],
        "max_features": ["sqrt", 0.3],
    },
    "lightgbm": {
        "learning_rate": [0.02, 0.05, 0.1],
        "num_leaves": [31, 63, 127],
        "min_child_samples": [30, 60, 120],
        "subsample": [0.7, 0.85],
        "colsample_bytree": [0.7, 0.85],
        "reg_alpha": [0.0, 0.1, 1.0],
        "reg_lambda": [0.0, 1.0, 10.0],
    },
    "lightgbm_l1": {
        "learning_rate": [0.02, 0.05, 0.1],
        "num_leaves": [31, 63, 127],
        "min_child_samples": [30, 60, 120],
        "subsample": [0.7, 0.85],
        "colsample_bytree": [0.7, 0.85],
        "reg_alpha": [0.0, 0.1, 1.0],
        "reg_lambda": [0.0, 1.0, 10.0],
    },
}


@dataclass(frozen=True)
class TuningResult:
    """Resultado completo de la búsqueda hiperparamétrica temporal de una familia."""

    model_name: str
    best_params: dict
    best_estimator: BaseEstimator
    leaderboard: pd.DataFrame
    per_block: pd.DataFrame
    top2_rmse_comparison: dict | None
    top2_medae_comparison: dict | None
    total_seconds: float


def sample_param_configs(
    param_distributions: Mapping[str, Sequence],
    *,
    n_iter: int = 10,
    seed: int = RANDOM_STATE,
) -> list[dict]:
    """
    Muestrea hasta `n_iter` configuraciones únicas de forma determinista con `seed`.
    Si el producto cartesiano completo tiene `<= n_iter` puntos, los evalúa todos sin repetir.
    """
    if not param_distributions:
        raise ValueError("`param_distributions` no puede estar vacío.")
    if n_iter < 1:
        raise ValueError(f"n_iter debe ser >= 1; recibido {n_iter}.")

    keys = list(param_distributions.keys())
    values_list = [list(param_distributions[k]) for k in keys]
    if any(len(v) == 0 for v in values_list):
        raise ValueError("Todas las listas de hiperparámetros deben tener al menos un valor.")

    total_combos = math.prod(len(v) for v in values_list)
    if total_combos <= n_iter:
        return [dict(zip(keys, combo)) for combo in product(*values_list)]

    rng = np.random.default_rng(seed)
    seen: set[tuple] = set()
    configs: list[dict] = []
    max_draws = n_iter * 50
    draws = 0
    while len(configs) < n_iter and draws < max_draws:
        draws += 1
        idxs = tuple(int(rng.integers(0, len(v))) for v in values_list)
        if idxs in seen:
            continue
        seen.add(idxs)
        configs.append({keys[i]: values_list[i][idxs[i]] for i in range(len(keys))})
    return configs


def tune_candidate_cv(
    name: str,
    estimator_factory: Callable[[dict], BaseEstimator],
    param_distributions: Mapping[str, Sequence],
    split_info: LoadedSplit,
    splitter: ExpandingTemporalSplitter,
    *,
    n_iter: int = 10,
    seed: int = RANDOM_STATE,
) -> TuningResult:
    """
    Ejecuta búsqueda hiperparamétrica sobre los cortes de `splitter`, seleccionando por
    `val_rmse_mean` (principal) y `val_median_ae_mean` (secundaria), y calcula la
    comparación pareada `Δk` entre la mejor y la segunda mejor configuración (S07).
    """
    t_start = time.perf_counter()
    configs = sample_param_configs(param_distributions, n_iter=n_iter, seed=seed)

    leaderboard_rows: list[dict] = []
    block_frames: list[pd.DataFrame] = []
    params_by_id: dict[str, dict] = {}

    for idx, params in enumerate(configs):
        cfg_id = f"{name}__cfg_{idx:02d}"
        params_by_id[cfg_id] = dict(params)
        est = estimator_factory(dict(params))
        cv_out = evaluate_model_cv(cfg_id, est, split_info, splitter, compute_bins=False)
        pb = cv_out["per_block"].copy()
        pb.insert(1, "config_id", cfg_id)
        pb["model"] = name
        block_frames.append(pb)

        leaderboard_rows.append(
            {
                "config_id": cfg_id,
                "model": name,
                "params": dict(params),
                "val_rmse_mean": float(pb["val_rmse"].mean()),
                "val_rmse_std": float(pb["val_rmse"].std(ddof=0)),
                "val_median_ae_mean": float(pb["val_median_ae"].mean()),
                "val_median_ae_std": float(pb["val_median_ae"].std(ddof=0)),
                "val_mae_mean": float(pb["val_mae"].mean()),
                "val_r2_mean": float(pb["val_r2"].mean()),
                "rmse_gap_mean": float(pb["rmse_gap"].mean()),
                "fit_seconds_total": float(pb["fit_seconds"].sum()),
                "n_blocks": int(len(pb)),
            }
        )

    leaderboard = (
        pd.DataFrame(leaderboard_rows)
        .sort_values(["val_rmse_mean", "val_median_ae_mean"], ascending=[True, True])
        .reset_index(drop=True)
    )
    leaderboard.insert(0, "rank", np.arange(1, len(leaderboard) + 1, dtype="int64"))
    per_block = pd.concat(block_frames, ignore_index=True)

    best_cfg_id = str(leaderboard.loc[0, "config_id"])
    best_params = params_by_id[best_cfg_id]
    best_estimator = estimator_factory(dict(best_params))

    top2_rmse: dict | None = None
    top2_medae: dict | None = None
    if len(leaderboard) >= 2:
        runner_up_id = str(leaderboard.loc[1, "config_id"])
        best_pb = per_block.loc[per_block["config_id"] == best_cfg_id].set_index("block")
        second_pb = per_block.loc[per_block["config_id"] == runner_up_id].set_index("block")
        top2_rmse = paired_block_comparison(
            second_pb["val_rmse"].to_dict(),
            best_pb["val_rmse"].to_dict(),
            lower_is_better=True,
        )
        top2_medae = paired_block_comparison(
            second_pb["val_median_ae"].to_dict(),
            best_pb["val_median_ae"].to_dict(),
            lower_is_better=True,
        )

    total_sec = float(time.perf_counter() - t_start)
    return TuningResult(
        model_name=name,
        best_params=best_params,
        best_estimator=best_estimator,
        leaderboard=leaderboard,
        per_block=per_block,
        top2_rmse_comparison=top2_rmse,
        top2_medae_comparison=top2_medae,
        total_seconds=total_sec,
    )
