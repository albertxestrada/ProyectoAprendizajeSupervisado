"""
Metricas, visualizaciones y comparacion de modelos.
Usado por: notebooks/04_classification.ipynb, notebooks/05_regression.ipynb

Responsables:
    - Funciones de clasificacion: Alberto Estrada (C1-C3, C5, C6; PLAN_v2 §9)
    - Funciones de regresion: Dylan Cantillo
    - model_comparison_table / save_comparison_table: Hector Gonzalez

Contrato de clasificacion (PLAN_v2 §4 y §9, DECISIONES D18 y §10.4):
    - La metrica que elige modelo es el AUC-PR de la binaria «se retrasa»
      (P(retraso) = 1 - P(OnTime)); desempata el log-loss. ROC compara grupos.
    - Calibracion: Brier, log-loss y diagrama de fiabilidad.
    - Causa: AUC-PR uno contra el resto por clase retrasada, y su media macro.
    - F1 y accuracy no son criterio (exigen un umbral fijo): no hay funciones
      que los usen para elegir. Ninguna funcion llama a plt.show(): devuelven
      la figura y el cuaderno decide.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import (average_precision_score, brier_score_loss, confusion_matrix, log_loss,
                             precision_recall_curve, roc_auc_score)

sys.path.append(str(Path(__file__).resolve().parent.parent))
import config as _config
from config import CLASSIFICATION_LABELS, RESULTS_DIR, TARGET_MAE

TARGET_MACRO_F1 = getattr(_config, "TARGET_MACRO_F1", 0.55)
ON_TIME = "OnTime"
BLUE, ORANGE, INK2 = "#257de0", "#f47230", "#666666"


# ============================================================================
# Metricas de Clasificacion — Alberto
# ============================================================================

def delay_probability(proba, classes, on_time: str = ON_TIME) -> np.ndarray:
    """
    P(retraso) = 1 - P(OnTime) a partir de predict_proba y classes_.

    Las columnas de predict_proba siguen el orden de classes_ (alfabetico en
    scikit-learn), no el de config.CLASSIFICATION_LABELS: por eso se busca la
    columna de OnTime por nombre.
    """
    classes = list(classes)
    if on_time not in classes:
        raise ValueError(f"{on_time!r} no esta en las clases {classes}")
    proba = np.asarray(proba, dtype=float)
    if proba.ndim != 2 or proba.shape[1] != len(classes):
        raise ValueError(f"proba tiene forma {proba.shape} y hay {len(classes)} clases")
    return np.clip(1.0 - proba[:, classes.index(on_time)], 0.0, 1.0)


def classification_metrics(y_delay, p_delay) -> dict:
    """
    Metricas de la binaria «se retrasa» (ArrDelay >= 15) con sus referencias de prevalencia.

    Args:
        y_delay: 0/1 (binary_delay) o booleano.
        p_delay: probabilidad de retraso, en [0, 1].

    Returns:
        dict con n, prevalence, auc_pr (principal), auc_pr_lift (auc_pr / prevalencia),
        roc_auc, log_loss (desempate), brier y las referencias del clasificador que
        siempre dice la prevalencia: log_loss_prior y brier_prior. Un modelo util
        supera auc_pr > prevalence y log_loss < log_loss_prior.
    """
    y = np.asarray(y_delay).astype(int)
    p = np.clip(np.asarray(p_delay, dtype=float), 1e-15, 1 - 1e-15)
    if y.shape != p.shape:
        raise ValueError(f"y_delay {y.shape} y p_delay {p.shape} no coinciden")
    if y.min() == y.max():
        raise ValueError("Hace falta al menos un vuelo retrasado y uno puntual para medir AUC-PR y ROC")
    prevalence = float(y.mean())
    auc_pr = float(average_precision_score(y, p))
    return {
        "n": int(len(y)),
        "prevalence": prevalence,
        "auc_pr": auc_pr,
        "auc_pr_lift": auc_pr / prevalence,
        "roc_auc": float(roc_auc_score(y, p)),
        "log_loss": float(log_loss(y, p, labels=[0, 1])),
        "log_loss_prior": float(log_loss(y, np.full(len(y), prevalence), labels=[0, 1])),
        "brier": float(brier_score_loss(y, p)),
        "brier_prior": prevalence * (1 - prevalence),
    }


def summarize_cuts(per_cut: dict, columns=("auc_pr", "roc_auc", "log_loss", "brier")) -> pd.DataFrame:
    """
    Una fila por corte y, debajo, la media y la desviacion (ddof=1) entre cortes.

    Args:
        per_cut: {"corte_1": classification_metrics(...), ...}.
    La desviacion importa tanto como la media: «no elegir por un promedio que
    esconde un corte malo» (PLAN §9, C3).
    """
    table = pd.DataFrame(per_cut).T[list(columns)].astype(float)
    return pd.concat([table, table.agg(["mean", "std"]).rename(index={"mean": "media", "std": "desv"})])


def paired_cut_difference(per_cut_a: dict, per_cut_b: dict, metric: str = "auc_pr") -> pd.DataFrame:
    """
    Delta_k = metrica(A) - metrica(B) en cada corte (C3: comparar finalistas corte a corte, no solo en promedio).

    Args:
        per_cut_a, per_cut_b: {"corte_1": classification_metrics(...), ...} con los mismos cortes.
        metric: columna a comparar; en log_loss y brier menor es mejor, asi que Delta < 0 favorece a A.

    Returns:
        Una fila por corte con a, b y delta, y debajo la media, la desviacion y cuantos cortes gana A
        (delta > 0 para metricas donde mayor es mejor).
    """
    if list(per_cut_a) != list(per_cut_b):
        raise ValueError(f"Los cortes no coinciden: {list(per_cut_a)} frente a {list(per_cut_b)}")
    table = pd.DataFrame({"a": {k: v[metric] for k, v in per_cut_a.items()},
                          "b": {k: v[metric] for k, v in per_cut_b.items()}}).astype(float)
    table["delta"] = table["a"] - table["b"]
    summary = pd.DataFrame({"a": table["a"].mean(), "b": table["b"].mean(), "delta": table["delta"].mean()}, index=["media"])
    spread = pd.DataFrame({"a": table["a"].std(), "b": table["b"].std(), "delta": table["delta"].std()}, index=["desv"])
    wins = pd.DataFrame({"a": np.nan, "b": np.nan, "delta": float((table["delta"] > 0).sum())}, index=["cortes_gana_A"])
    return pd.concat([table, summary, spread, wins])


def delay_average_precision_scorer(estimator, X, y) -> float:
    """
    Scorer para cv= / RandomizedSearchCV con un clasificador multiclase: AUC-PR de
    la binaria «se retrasa». `y` son las etiquetas multiclase (OnTime y causas).
    """
    p = delay_probability(estimator.predict_proba(X), estimator.classes_)
    return float(average_precision_score(np.asarray(y) != ON_TIME, p))


def delay_neg_log_loss_scorer(estimator, X, y) -> float:
    """Menos el log-loss de la binaria: mayor es mejor, para usarlo como scorer de desempate."""
    p = np.clip(delay_probability(estimator.predict_proba(X), estimator.classes_), 1e-15, 1 - 1e-15)
    return float(-log_loss(np.asarray(y) != ON_TIME, p, labels=[False, True]))


def operating_points(y_delay, p_delay, precisions=(0.5, 0.6, 0.7)) -> pd.DataFrame:
    """
    Puntos de operacion sobre la curva PR (C5): para cada precision objetivo, el umbral
    mas bajo que la alcanza (el de mayor recall), con su recall y la tasa de vuelos
    marcados como retrasados. Esa tasa debe acompañar a la prevalencia real (20-30 %).
    Si la precision objetivo no se alcanza, la fila queda en NaN.
    """
    y = np.asarray(y_delay).astype(int)
    p = np.asarray(p_delay, dtype=float)
    precision, recall, thresholds = precision_recall_curve(y, p)
    rows = []
    for target in precisions:
        ok = np.flatnonzero(precision[:-1] >= target)
        if ok.size == 0:
            rows.append({"precision_objetivo": target, "umbral": np.nan, "precision": np.nan,
                         "recall": np.nan, "tasa_predicha": np.nan})
            continue
        i = ok[0]   # umbral mas bajo con esa precision: recall maximo
        rows.append({"precision_objetivo": target, "umbral": float(thresholds[i]), "precision": float(precision[i]),
                     "recall": float(recall[i]), "tasa_predicha": float((p >= thresholds[i]).mean())})
    return pd.DataFrame(rows)


def reliability_table(y_delay, p_delay, n_bins: int = 10) -> pd.DataFrame:
    """
    Tabla del diagrama de fiabilidad: por cuantiles de la probabilidad, la media predicha y
    la fraccion real de retrasados. Bien calibrado = las dos columnas coinciden.
    """
    frame = pd.DataFrame({"y": np.asarray(y_delay).astype(int), "p": np.asarray(p_delay, dtype=float)})
    frame["bin"] = pd.qcut(frame["p"], q=n_bins, labels=False, duplicates="drop")
    out = frame.groupby("bin").agg(p_media=("p", "mean"), fraccion_real=("y", "mean"), n=("y", "size"))
    return out.reset_index(drop=True)


def cause_metrics(y_true, proba, classes, on_time: str = ON_TIME) -> pd.DataFrame:
    """
    C6: AUC-PR uno contra el resto por cada causa de retraso, con su soporte, y la media macro.

    Cada causa se mide contra todos los demas vuelos (puntuales y de otras causas). La
    media macro no deja que las clases grandes tapen a las pequeñas; una causa sin
    soporte queda en NaN y no entra en la media. Precision y recall usan como causa predicha la
    clase de mayor probabilidad (a un umbral implicito): son informativos, no criterio de eleccion.

    Args:
        y_true: etiquetas multiclase (OnTime y causas).
        proba: predict_proba, columnas en el orden de `classes`.
    """
    y = np.asarray(y_true)
    proba = np.asarray(proba, dtype=float)
    classes = list(classes)
    predicted = np.array(classes)[np.argmax(proba, axis=1)]   # clase de mayor probabilidad, OnTime incluida
    rows = []
    for j, cause in enumerate(classes):
        if cause == on_time:
            continue
        positive = y == cause
        support = int(positive.sum())
        prevalence = support / len(y)
        ap = float(average_precision_score(positive, proba[:, j])) if 0 < support < len(y) else np.nan
        marked = predicted == cause
        rows.append({"clase": cause, "soporte": support, "prevalencia": prevalence, "auc_pr": ap,
                     "lift": ap / prevalence if support else np.nan,
                     "precision": float((marked & positive).sum() / marked.sum()) if marked.any() else np.nan,
                     "recall": float((marked & positive).sum() / support) if support else np.nan})
    table = pd.DataFrame(rows).set_index("clase")
    macro = table[["auc_pr", "lift", "precision", "recall"]].mean()
    table.loc["media macro"] = [table["soporte"].sum(), np.nan, macro["auc_pr"], macro["lift"], macro["precision"], macro["recall"]]
    return table


def cause_confusion(y_true, proba, classes, on_time: str = ON_TIME, normalize: bool = True) -> pd.DataFrame:
    """
    Matriz de confusion entre causas, SOLO en vuelos realmente retrasados (C6): la causa
    predicha es la de mayor probabilidad entre las causas (sin contar OnTime).
    Con normalize=True cada fila suma 1 (recall por causa).
    """
    y = np.asarray(y_true)
    classes = list(classes)
    causes = [c for c in classes if c != on_time]
    columns = [classes.index(c) for c in causes]
    delayed = y != on_time
    predicted = np.array(causes)[np.argmax(np.asarray(proba, dtype=float)[delayed][:, columns], axis=1)]
    table = pd.DataFrame(confusion_matrix(y[delayed], predicted, labels=causes), index=causes, columns=causes)
    if normalize:
        table = table.div(table.sum(axis=1).replace(0, np.nan), axis=0)
    return table


def _finish(fig, save_path):
    fig.tight_layout()
    if save_path:
        Path(save_path).parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(save_path, dpi=150, bbox_inches="tight")
    return fig


def plot_confusion_matrix(table: pd.DataFrame, title: str = "Matriz de confusion entre causas",
                          save_path=None, percent: bool = True):
    """Mapa de calor de una matriz de confusion (por ejemplo, la de cause_confusion). Devuelve la figura."""
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(6.2, 5))
    values = table.to_numpy(dtype=float)
    image = ax.imshow(values, cmap="Blues", vmin=0, vmax=np.nanmax(values) if np.isfinite(values).any() else 1)
    ax.set_xticks(range(len(table.columns)), table.columns, rotation=40, ha="right")
    ax.set_yticks(range(len(table.index)), table.index)
    ax.set_xlabel("Causa predicha")
    ax.set_ylabel("Causa real")
    ax.set_title(title)
    ax.grid(False)
    top = np.nanmax(values) if np.isfinite(values).any() else 1
    for (i, j), v in np.ndenumerate(values):
        if np.isfinite(v):
            ax.text(j, i, f"{v:.0%}" if percent else f"{v:,.0f}", ha="center", va="center",
                    color="white" if v > top / 2 else "black", fontsize=9)
    fig.colorbar(image, ax=ax, fraction=0.046)
    return _finish(fig, save_path)


def plot_per_class_auc_pr(table: pd.DataFrame, title: str = "AUC-PR por causa (uno contra el resto)", save_path=None):
    """Barras del AUC-PR por causa (salida de cause_metrics) frente a su prevalencia, que es el piso."""
    import matplotlib.pyplot as plt

    causes = table.drop(index="media macro", errors="ignore")
    x = np.arange(len(causes))
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    ax.bar(x - 0.2, causes["auc_pr"], width=0.4, color=BLUE, label="AUC-PR")
    ax.bar(x + 0.2, causes["prevalencia"], width=0.4, color=INK2, alpha=0.55, label="Prevalencia (piso)")
    for xi, v in zip(x - 0.2, causes["auc_pr"]):
        if np.isfinite(v):
            ax.text(xi, v + 0.005, f"{v:.3f}", ha="center", va="bottom", fontsize=8.5)
    if "media macro" in table.index:
        ax.axhline(table.loc["media macro", "auc_pr"], color=ORANGE, linestyle="--",
                   label=f"Media macro = {table.loc['media macro', 'auc_pr']:.3f}")
    ax.set_xticks(x, causes.index, rotation=25, ha="right")
    ax.set_ylabel("AUC-PR")
    ax.set_title(title)
    ax.legend()
    return _finish(fig, save_path)


def plot_pr_curve(y_delay, p_delay, points: pd.DataFrame | None = None,
                  title: str = "Curva precision-recall de la binaria", save_path=None):
    """Curva PR con la prevalencia como piso y, si se pasan, los puntos de operacion de operating_points()."""
    import matplotlib.pyplot as plt

    y = np.asarray(y_delay).astype(int)
    precision, recall, _ = precision_recall_curve(y, np.asarray(p_delay, dtype=float))
    fig, ax = plt.subplots(figsize=(6, 4.6))
    ax.plot(recall, precision, color=BLUE, label=f"AUC-PR = {average_precision_score(y, p_delay):.3f}")
    ax.axhline(y.mean(), color=INK2, linestyle="--", label=f"Prevalencia = {y.mean():.3f}")
    if points is not None:
        for _, r in points.dropna().iterrows():
            ax.scatter(r["recall"], r["precision"], color=ORANGE, zorder=3)
            ax.annotate(f"P={r['precision']:.2f}\nR={r['recall']:.2f}", (r["recall"], r["precision"]),
                        textcoords="offset points", xytext=(6, 6), fontsize=8.5)
    ax.set_xlabel("Recall")
    ax.set_ylabel("Precision")
    ax.set_title(title)
    ax.set_xlim(0, 1.02)
    ax.set_ylim(0, 1.02)
    ax.legend()
    return _finish(fig, save_path)


def plot_reliability(tables: dict, title: str = "Diagrama de fiabilidad", save_path=None):
    """Una linea por modelo (tablas de reliability_table) frente a la diagonal de la calibracion perfecta."""
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(5.6, 5))
    top = max(float(t[["p_media", "fraccion_real"]].to_numpy().max()) for t in tables.values())
    ax.plot([0, top], [0, top], color=INK2, linestyle="--", label="Calibracion perfecta")
    for (name, t), color in zip(tables.items(), [BLUE, ORANGE, "#2a9d8f", "#7a5195"]):
        ax.plot(t["p_media"], t["fraccion_real"], marker="o", color=color, label=name)
    ax.set_xlabel("Probabilidad media predicha")
    ax.set_ylabel("Fraccion real de retrasados")
    ax.set_title(title)
    ax.legend()
    return _finish(fig, save_path)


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
