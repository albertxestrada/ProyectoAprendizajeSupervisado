"""
Baselines de regresión (PLAN.md · R1, S05):
  1. `zero`: constante 0 min («llega a su hora», referencia de MedAE en PLAN · R3).
  2. `train_median`: mediana de `ArrDelay` en `train` (óptimo in-sample para MAE).
  3. `train_mean`: media de `ArrDelay` en `train` (óptimo in-sample para RMSE, referencia en PLAN · R3).
  4. `recent_delay_rule`: predicción directa con `recent_delay_median` en minutos reales (P6),
     usando un valor de respaldo aprendido únicamente en `train` cuando la ventana de 2 h no
     tuvo llegadas previas (25,8 % de vuelos matinales según H7).

Ninguno transforma `X`: los tres primeros dependen solo de `y_train` (o `0.0`) y el cuarto
lee directamente la columna `recent_delay_median` ya calculada en minutos por Preprocesamiento.
"""

from typing import Literal

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, RegressorMixin
from sklearn.dummy import DummyRegressor
from sklearn.utils.validation import check_is_fitted

FallbackStrategy = Literal["train_median", "train_mean", "zero"]

# Predicciones escritas ANTES de medir (requisito explícito de PLAN.md · R1):
BASELINE_HYPOTHESES: dict[str, str] = {
    "zero": (
        "«Llega a su hora» (0 min): al concentrarse el ~78 % de vuelos cerca de 0 min "
        "(mediana -6 min, H15), competirá con `train_median` por el menor MedAE en el centro, "
        "pero sufrirá en RMSE ante la cola derecha."
    ),
    "train_median": (
        "Mediana de `train` (~-6 min): minimiza el error absoluto medio (MAE) entre constantes "
        "y ancla el centro (MedAE), pero subestima sistemáticamente la cola severa (peor RMSE que la media)."
    ),
    "train_mean": (
        "Media de `train` (~+7,7 min): minimiza el error cuadrático entre constantes y debe "
        "ganar en RMSE frente a `0` y `train_median` en los cuatro cortes, a costa de inflar MedAE en vuelos puntuales."
    ),
    "recent_delay_rule": (
        "Mediana de retrasos recientes en origen (`recent_delay_median`, P6): captura congestión "
        "arrastrada de la aerolínea, pero al ser ruidosa con pocos vuelos en la ventana puede "
        "aumentar la varianza cuadrática (RMSE) frente a `train_mean`."
    ),
}


class ConstantDelayRegressor(BaseEstimator, RegressorMixin):
    """Predice siempre `value` minutos (por defecto `0.0`: «llega a su hora»)."""

    def __init__(self, value: float = 0.0) -> None:
        self.value = value

    def fit(self, X, y=None) -> "ConstantDelayRegressor":
        if len(X) == 0:
            raise ValueError("No se puede ajustar ConstantDelayRegressor con X vacío.")
        if y is not None:
            y_arr = np.asarray(y, dtype="float64").ravel()
            if len(y_arr) != len(X):
                raise ValueError(
                    f"Longitudes distintas entre X ({len(X)}) e y ({len(y_arr)})."
                )
            if not np.isfinite(y_arr).all():
                raise ValueError("`y` contiene valores nulos o infinitos.")
        self.constant_ = float(self.value)
        self.n_features_in_ = (
            int(X.shape[1]) if hasattr(X, "shape") and len(X.shape) == 2 else 1
        )
        return self

    def predict(self, X) -> np.ndarray:
        check_is_fitted(self, "constant_")
        return np.full(len(X), self.constant_, dtype="float64")


class RecentDelayRuleRegressor(BaseEstimator, RegressorMixin):
    """
    Regla directa de R1: predice los minutos reales de `recent_delay_median` (P6) y,
    cuando la ventana de 2 h está vacía (`NaN`, H7), aplica un respaldo aprendido
    exclusivamente en el `train` del corte activo.
    """

    def __init__(
        self,
        column: str = "recent_delay_median",
        fallback: FallbackStrategy = "train_median",
    ) -> None:
        self.column = column
        self.fallback = fallback

    def _extract_column(self, X) -> np.ndarray:
        if not isinstance(X, pd.DataFrame):
            raise ValueError(
                "RecentDelayRuleRegressor requiere un `pandas.DataFrame` con nombres de columna."
            )
        if self.column not in X.columns:
            raise ValueError(
                f"Falta la columna '{self.column}' requerida para la regla de ventana reciente."
            )
        raw = pd.to_numeric(X[self.column], errors="coerce").to_numpy(dtype="float64")
        if np.isinf(np.nan_to_num(raw, nan=0.0)).any():
            raise ValueError(
                f"La columna '{self.column}' contiene valores infinitos (±inf)."
            )
        return raw

    def fit(self, X, y) -> "RecentDelayRuleRegressor":
        if self.fallback not in ("train_median", "train_mean", "zero"):
            raise ValueError(
                f"Estrategia `fallback` inválida '{self.fallback}'; "
                "usa 'train_median', 'train_mean' o 'zero'."
            )
        raw = self._extract_column(X)
        y_arr = np.asarray(y, dtype="float64").ravel()
        if len(y_arr) == 0 or len(y_arr) != len(raw):
            raise ValueError(
                f"Dimensiones inválidas entre X ({len(raw)}) e y ({len(y_arr)})."
            )
        if not np.isfinite(y_arr).all():
            raise ValueError("`y` contiene valores nulos o infinitos.")

        if self.fallback == "train_median":
            self.fallback_value_ = float(np.median(y_arr))
        elif self.fallback == "train_mean":
            self.fallback_value_ = float(np.mean(y_arr))
        else:
            self.fallback_value_ = 0.0

        self.train_missing_rate_ = float(np.isnan(raw).mean())
        self.n_features_in_ = int(X.shape[1])
        return self

    def predict(self, X) -> np.ndarray:
        check_is_fitted(self, "fallback_value_")
        raw = self._extract_column(X)
        return np.where(np.isnan(raw), self.fallback_value_, raw).astype("float64")


def build_baselines(
    *,
    recent_delay_col: str = "recent_delay_median",
    fallback: FallbackStrategy = "train_median",
) -> dict[str, BaseEstimator]:
    """Construye los cuatro baselines obligatorios de PLAN.md · R1."""
    return {
        "zero": ConstantDelayRegressor(value=0.0),
        "train_median": DummyRegressor(strategy="median"),
        "train_mean": DummyRegressor(strategy="mean"),
        "recent_delay_rule": RecentDelayRuleRegressor(
            column=recent_delay_col,
            fallback=fallback,
        ),
    }
