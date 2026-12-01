"""
Envoltura de estimadores de regresión y transformación opcional sobre el objetivo `y`.

No realiza ninguna transformación, imputación, escalado ni codificación sobre `X`
(responsabilidad íntegra de Preprocesamiento en P13/P14). Únicamente permite
envolver cualquier regresor con la variante `sign(y) * ln(1 + |y|)` sobre la
etiqueta y devolver predicciones en minutos reales (PLAN.md · R3).
"""

import numpy as np
from sklearn.base import BaseEstimator, clone
from sklearn.compose import TransformedTargetRegressor


def signed_log1p(y) -> np.ndarray:
    """Comprime la cola larga preservando el signo y el cero: sign(y) * ln(1 + |y|)."""
    arr = np.asarray(y, dtype="float64")
    return np.sign(arr) * np.log1p(np.abs(arr))


def signed_expm1(z) -> np.ndarray:
    """Inversa exacta de `signed_log1p` para volver a minutos reales."""
    arr = np.asarray(z, dtype="float64")
    return np.sign(arr) * np.expm1(np.abs(arr))


def build_regressor(
    estimator: BaseEstimator,
    *,
    signed_log_target: bool = False,
) -> BaseEstimator:
    """
    Clona el estimador para recibir `X` directamente tal como llega del Parquet
    transformado; si `signed_log_target=True`, envuelve la etiqueta `y` con `signed_log1p`.
    """
    reg = clone(estimator)
    if signed_log_target:
        return TransformedTargetRegressor(
            regressor=reg,
            func=signed_log1p,
            inverse_func=signed_expm1,
            check_inverse=True,
        )
    return reg


def unwrap_estimator(model: BaseEstimator) -> BaseEstimator:
    """Devuelve el estimador interior tanto si lleva `TransformedTargetRegressor` como si no."""
    if isinstance(model, TransformedTargetRegressor):
        inner = getattr(model, "regressor_", None)
        return inner if inner is not None else model.regressor
    return model
