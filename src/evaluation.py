"""
Metricas, visualizaciones y comparacion de modelos.
Usado por: notebooks/04_classification.ipynb, notebooks/05_regression.ipynb

Responsables:
    - Funciones de clasificacion: Alberto Estrada
    - Funciones de regresion: Dylan Cantillo
    - model_comparison_table / save_comparison_table: Hector Gonzalez
"""

import pandas as pd
import numpy as np
from pathlib import Path
import sys

sys.path.append(str(Path(__file__).resolve().parent.parent))
import config as _config
from config import CLASSIFICATION_LABELS, RESULTS_DIR

TARGET_MAE = getattr(_config, "TARGET_MAE", 15.0)
TARGET_MACRO_F1 = getattr(_config, "TARGET_MACRO_F1", 0.55)


# ============================================================================
# Metricas de Clasificacion — Alberto
# ============================================================================

def classification_metrics(y_true, y_pred, labels=CLASSIFICATION_LABELS) -> dict:
    """
    Calcula metricas de clasificacion principales.

    Returns:
        dict con accuracy, macro_f1, weighted_f1, per_class_report, meets_target.

    TODO (Alberto):
        - Usar sklearn: accuracy_score, f1_score, classification_report
        - meets_target = macro_f1 >= TARGET_MACRO_F1
    """
    raise NotImplementedError("Pendiente: Alberto")


def plot_confusion_matrix(y_true, y_pred, labels=CLASSIFICATION_LABELS,
                          title="Confusion Matrix", save_path=None,
                          normalize=True):
    """
    Genera y guarda la matriz de confusion.
    Si normalize=True, muestra porcentajes por fila (recall por clase).

    TODO (Alberto):
        - Usar sklearn.metrics.confusion_matrix + seaborn.heatmap
        - Guardar figura si save_path no es None
    """
    raise NotImplementedError("Pendiente: Alberto")


def plot_per_class_f1(y_true, y_pred, labels=CLASSIFICATION_LABELS,
                      title="F1-Score por Clase", save_path=None):
    """
    Grafico de barras con F1 por cada clase de retraso.
    Incluir linea horizontal del TARGET_MACRO_F1 como referencia.

    TODO (Alberto):
        - classification_report con output_dict=True
        - Grafico de barras + axhline del target
    """
    raise NotImplementedError("Pendiente: Alberto")


# ============================================================================
# Metricas de Regresion — Dylan
# ============================================================================

def regression_metrics(y_true, y_pred) -> dict:
    """
    Calcula metricas de regresion encabezadas por RMSE (principal, sensible a
    casos atipicos) y MedAE / median_ae (secundaria, robusta en el centro),
    seguidas de MAE, R² y sesgo medio. MAPE queda en NaN si hay valores <= 0.

    Returns:
        dict con rmse, median_ae, mae, r2, mean_error, mape, meets_target.
    """
    from src.regression.metrics import core_regression_metrics
    import config as _cfg

    return core_regression_metrics(y_true, y_pred, target_mae=getattr(_cfg, "TARGET_MAE", None))


def _subsample_pair(y_true, y_pred, max_points: int, seed: int = 42):
    yt = np.asarray(y_true, dtype="float64").ravel()
    yp = np.asarray(y_pred, dtype="float64").ravel()
    if yt.size > max_points:
        rng = np.random.default_rng(seed)
        idx = rng.choice(yt.size, size=max_points, replace=False)
        return yt[idx], yp[idx]
    return yt, yp


def plot_predicted_vs_actual(y_true, y_pred, title="Predicción vs Valor Real (minutos)",
                             save_path=None, max_points: int = 20_000):
    """
    Scatter plot de prediccion vs real con linea de identidad (perfecto).
    Submuestrea de forma determinista si hay mas de `max_points` puntos.
    """
    import matplotlib.pyplot as plt
    from src.regression.metrics import _as_valid_pair

    yt_all, yp_all = _as_valid_pair(y_true, y_pred)
    yt, yp = _subsample_pair(yt_all, yp_all, max_points=max_points)

    fig, ax = plt.subplots(figsize=(6.5, 6.0))
    ax.scatter(yt, yp, alpha=0.25, s=10, edgecolors="none", label="Vuelos (muestra)")
    lo = float(min(yt.min(), yp.min()))
    hi = float(max(yt.max(), yp.max()))
    ax.plot([lo, hi], [lo, hi], "r--", linewidth=1.5, label="Identidad (y = x)")
    ax.set_xlabel("Valor real (min)")
    ax.set_ylabel("Predicción (min)")
    ax.set_title(title)
    ax.legend(loc="best")
    ax.grid(True, alpha=0.25)
    fig.tight_layout()

    if save_path is not None:
        out_path = Path(save_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(out_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return fig


def plot_residuals(y_true, y_pred, title="Distribución de Residuos (pred − real)",
                   save_path=None, max_points: int = 20_000):
    """
    Histograma de residuos + scatter residuos vs valor real.
    """
    import matplotlib.pyplot as plt
    from src.regression.metrics import _as_valid_pair

    yt_all, yp_all = _as_valid_pair(y_true, y_pred)
    residuals_all = yp_all - yt_all
    yt, res = _subsample_pair(yt_all, residuals_all, max_points=max_points)

    fig, axes = plt.subplots(1, 2, figsize=(12.0, 4.8))

    axes[0].hist(residuals_all, bins=50, alpha=0.8, edgecolor="white")
    axes[0].axvline(0.0, color="red", linestyle="--", linewidth=1.4)
    axes[0].set_xlabel("Residuo: predicción − real (min)")
    axes[0].set_ylabel("Frecuencia")
    axes[0].set_title("Histograma de residuos")
    axes[0].grid(True, alpha=0.25)

    axes[1].scatter(yt, res, alpha=0.25, s=10, edgecolors="none")
    axes[1].axhline(0.0, color="red", linestyle="--", linewidth=1.4)
    axes[1].set_xlabel("Valor real (min)")
    axes[1].set_ylabel("Residuo: predicción − real (min)")
    axes[1].set_title("Residuo frente a valor real")
    axes[1].grid(True, alpha=0.25)

    fig.suptitle(title)
    fig.tight_layout()

    if save_path is not None:
        out_path = Path(save_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(out_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return fig


# ============================================================================
# Comparacion de Modelos — Hector
# ============================================================================

def model_comparison_table(results: dict, task: str = "classification") -> pd.DataFrame:
    """
    Genera tabla comparativa de modelos.

    Args:
        results: dict {nombre_modelo: dict_metricas}
        task: 'classification' o 'regression'

    Returns:
        DataFrame ordenado por metrica principal (macro_f1 desc o mae asc).

    TODO (Hector):
        - Crear DataFrame a partir del dict
        - Ordenar segun la tarea
    """
    raise NotImplementedError("Pendiente: Hector")


def save_comparison_table(df: pd.DataFrame, save_path: str):
    """
    Guarda tabla comparativa en CSV y Markdown.

    TODO (Hector):
        - df.to_csv() y df.to_markdown()
        - Crear directorio padre si no existe
    """
    raise NotImplementedError("Pendiente: Hector")
