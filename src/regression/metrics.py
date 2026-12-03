"""
Métricas de regresión, desglose por tramos de cola larga (R3) y comparación
pareada por bloques temporales (R2, I1).

Jerarquía de métricas en Regresión (D18):
  - Principal: `rmse` (sensible a casos atípicos y colas severas de retraso).
  - Secundaria: `median_ae` / MedAE (comportamiento robusto en el centro).
  - Complementarias: `mae`, `r2` y `mean_error` (sesgo); `mape = NaN` si y <= 0.
"""

from pathlib import Path
import sys
from typing import Literal, Mapping

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, median_absolute_error, r2_score

if str(Path(__file__).resolve().parents[2]) not in sys.path:
    sys.path.append(str(Path(__file__).resolve().parents[2]))

import config as _config
from config import RANDOM_STATE

_DEFAULT_TARGET_MAE: float = float(getattr(_config, "TARGET_MAE", 15.0))

PRIMARY_METRIC: str = "rmse"
SECONDARY_METRIC: str = "median_ae"
BootstrapMetricName = Literal["rmse", "median_ae", "mae"]

# Cinco tramos disjuntos y exhaustivos de R3 (PLAN.md):
# (-inf, 0), [0, 15), [15, 60), [60, 180), [180, +inf)
DELAY_BINS: tuple[tuple[str, float, float], ...] = (
    ("<0_early", -np.inf, 0.0),
    ("0_15_ontime", 0.0, 15.0),
    ("15_60_moderate", 15.0, 60.0),
    ("60_180_severe", 60.0, 180.0),
    ("180_plus_extreme", 180.0, np.inf),
)


def _as_valid_pair(y_true, y_pred) -> tuple[np.ndarray, np.ndarray]:
    yt = np.asarray(y_true, dtype="float64").ravel()
    yp = np.asarray(y_pred, dtype="float64").ravel()
    if yt.shape != yp.shape:
        raise ValueError(
            f"Dimensiones incompatibles entre y_true {yt.shape} e y_pred {yp.shape}."
        )
    if yt.size == 0:
        raise ValueError("y_true e y_pred no pueden estar vacíos.")
    if not (np.isfinite(yt).all() and np.isfinite(yp).all()):
        raise ValueError("y_true e y_pred deben contener únicamente valores finitos.")
    return yt, yp


def core_regression_metrics(
    y_true,
    y_pred,
    *,
    target_mae: float = _DEFAULT_TARGET_MAE,
) -> dict:
    """
    Calcula las métricas de regresión encabezadas por RMSE (principal, atípicos)
    y MedAE (`median_ae`, secundaria, centro), seguidas de MAE, R² y sesgo medio.

    Según PLAN.md (R3 / S04), MAPE no aplica cuando el objetivo toma valores <= 0
    (como `ArrDelay`), devolviendo `np.nan` en ese caso.
    """
    yt, yp = _as_valid_pair(y_true, y_pred)
    rmse = float(np.sqrt(mean_squared_error(yt, yp)))
    median_ae = float(median_absolute_error(yt, yp))
    mae = float(mean_absolute_error(yt, yp))
    r2 = float(r2_score(yt, yp)) if yt.size >= 2 else float("nan")
    mean_error = float(np.mean(yp - yt))

    if (yt <= 0.0).any():
        mape = float("nan")
    else:
        mape = float(np.mean(np.abs((yt - yp) / yt)) * 100.0)

    return {
        "rmse": rmse,
        "median_ae": median_ae,
        "mae": mae,
        "r2": r2,
        "mean_error": mean_error,
        "mape": mape,
        "meets_target": bool(mae <= target_mae),
    }


def metrics_by_delay_bin(
    y_true,
    y_pred,
    bins: tuple[tuple[str, float, float], ...] = DELAY_BINS,
) -> pd.DataFrame:
    """Evalúa soporte, proporción, RMSE, MedAE, MAE y sesgo en cada tramo de retraso real."""
    yt, yp = _as_valid_pair(y_true, y_pred)
    total = yt.size
    rows: list[dict] = []

    for label, low, high in bins:
        mask = (yt >= low) & (yt < high)
        n = int(mask.sum())
        if n == 0:
            rows.append(
                {
                    "bin": label,
                    "low": low,
                    "high": high,
                    "n": 0,
                    "share": 0.0,
                    "rmse": float("nan"),
                    "median_ae": float("nan"),
                    "mae": float("nan"),
                    "mean_error": float("nan"),
                }
            )
            continue

        yt_b = yt[mask]
        yp_b = yp[mask]
        diff = yp_b - yt_b
        rows.append(
            {
                "bin": label,
                "low": low,
                "high": high,
                "n": n,
                "share": float(n / total),
                "rmse": float(np.sqrt(np.mean(diff**2))),
                "median_ae": float(np.median(np.abs(diff))),
                "mae": float(np.mean(np.abs(diff))),
                "mean_error": float(np.mean(diff)),
            }
        )

    return pd.DataFrame(rows)


def paired_block_comparison(
    scores_ref: Mapping[str, float],
    scores_new: Mapping[str, float],
    *,
    lower_is_better: bool = True,
) -> dict:
    """
    Comparación pareada bloque a bloque: Delta_k = score_new[k] - score_ref[k].

    Con métricas de error como RMSE o MedAE (`lower_is_better=True`), Delta_k < 0
    indica mejora del candidato nuevo sobre la referencia en el bloque k.
    """
    if not scores_ref or not scores_new:
        raise ValueError("Los diccionarios de bloques no pueden estar vacíos.")
    if set(scores_ref.keys()) != set(scores_new.keys()):
        raise ValueError(
            f"Los bloques comparados no coinciden: {sorted(scores_ref)} vs {sorted(scores_new)}."
        )

    deltas = {
        block: float(scores_new[block] - scores_ref[block])
        for block in scores_ref
    }
    vals = np.array(list(deltas.values()), dtype="float64")
    n_blocks = int(vals.size)
    n_improved = (
        int(np.sum(vals < 0.0)) if lower_is_better else int(np.sum(vals > 0.0))
    )

    return {
        "per_block_delta": deltas,
        "mean_delta": float(np.mean(vals)),
        "std_delta": float(np.std(vals, ddof=0)),
        "n_blocks": n_blocks,
        "n_improved": n_improved,
        "improved_majority": bool(n_improved > (n_blocks / 2.0)),
    }


def bootstrap_metric_ci(
    y_true,
    y_pred,
    *,
    metric: BootstrapMetricName = PRIMARY_METRIC,
    n_boot: int = 500,
    ci: float = 0.95,
    seed: int = RANDOM_STATE,
) -> tuple[float, float]:
    """
    Intervalo de confianza bootstrap para `rmse` (por defecto), `median_ae` o `mae`,
    iterando vector a vector sin duplicar toda la matriz en RAM.
    """
    if metric not in ("rmse", "median_ae", "mae"):
        raise ValueError(
            f"Métrica bootstrap no soportada '{metric}'; usa 'rmse', 'median_ae' o 'mae'."
        )
    if n_boot < 10:
        raise ValueError(f"n_boot debe ser >= 10; recibido {n_boot}.")
    if not (0.0 < ci < 1.0):
        raise ValueError(f"ci debe estar en (0, 1); recibido {ci}.")

    yt, yp = _as_valid_pair(y_true, y_pred)
    diff = yp - yt
    sq_err = diff**2
    abs_err = np.abs(diff)
    n = yt.size
    rng = np.random.default_rng(seed)

    boot_vals = np.empty(n_boot, dtype="float64")
    for i in range(n_boot):
        sample_idx = rng.integers(0, n, size=n)
        if metric == "rmse":
            boot_vals[i] = float(np.sqrt(sq_err[sample_idx].mean()))
        elif metric == "median_ae":
            boot_vals[i] = float(np.median(abs_err[sample_idx]))
        else:
            boot_vals[i] = float(abs_err[sample_idx].mean())

    alpha = (1.0 - ci) / 2.0
    low, high = np.quantile(boot_vals, [alpha, 1.0 - alpha])
    return float(low), float(high)
