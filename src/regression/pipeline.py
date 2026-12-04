"""
Conexión de los estimadores de Regresión con `src.pipeline.build_preprocessor` (P13)
y transformación opcional sobre el objetivo `y` (R3).

Este módulo NO implementa ninguna transformación, imputación, escalado ni
codificación propia sobre `X`: delega el 100 % del preprocesamiento de `X` al
`ColumnTransformer` oficial de Preprocesamiento (`src/pipeline.py`, D14), añadiendo
únicamente:
  - el paso directo en `float32` de las columnas `prob_*` fuera de pliegue en `I1`
    (que ya llegan en [0, 1] desde `oof_probs.parquet` y no pertenecen a `FEATURES_ALLOWED`), y
  - la envoltura opcional `sign(y) * ln(1 + |y|)` sobre la etiqueta `ArrDelay` (`R3`).
"""

from pathlib import Path
import sys
from typing import Sequence

import numpy as np
from sklearn.base import BaseEstimator, clone
from sklearn.compose import ColumnTransformer, TransformedTargetRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder

if str(Path(__file__).resolve().parents[2]) not in sys.path:
    sys.path.append(str(Path(__file__).resolve().parents[2]))

from config import FEATURE_AVAILABILITY
from src.pipeline import _to_float32, build_preprocessor


def signed_log1p(y) -> np.ndarray:
    """Comprime la cola larga preservando el signo y el cero: sign(y) * ln(1 + |y|)."""
    arr = np.asarray(y, dtype="float64")
    return np.sign(arr) * np.log1p(np.abs(arr))


def signed_expm1(z) -> np.ndarray:
    """Inversa exacta de `signed_log1p` para volver a minutos reales."""
    arr = np.asarray(z, dtype="float64")
    return np.sign(arr) * np.expm1(np.abs(arr))


def _enable_ohe_drop_first(preprocessor: ColumnTransformer) -> ColumnTransformer:
    """Activa `drop='first'` en los pasos `OneHotEncoder` de un `ColumnTransformer` clonado (PLAN_v2 · R2)."""
    cloned = clone(preprocessor)
    new_transformers = []
    for name, trans, cols in cloned.transformers:
        if isinstance(trans, Pipeline):
            steps = []
            for step_name, step_obj in trans.steps:
                if isinstance(step_obj, OneHotEncoder):
                    step_copy = clone(step_obj)
                    step_copy.set_params(drop="first")
                    steps.append((step_name, step_copy))
                else:
                    steps.append((step_name, step_obj))
            new_transformers.append((name, Pipeline(steps), cols))
        elif isinstance(trans, OneHotEncoder):
            step_copy = clone(trans)
            step_copy.set_params(drop="first")
            new_transformers.append((name, step_copy, cols))
        else:
            new_transformers.append((name, trans, cols))
    cloned.transformers = new_transformers
    return cloned


def build_regressor(
    estimator: BaseEstimator,
    *,
    feature_columns: Sequence[str] | None = None,
    prob_columns: Sequence[str] = (),
    scale: bool = True,
    sparse: bool = False,
    drop_first: bool = False,
    use_preprocessor: bool = True,
    signed_log_target: bool = False,
) -> BaseEstimator:
    """
    Construye el `Pipeline` de regresión reutilizando `src.pipeline.build_preprocessor`
    (P13 / D14: `scale=True` para modelos lineales, `scale=False` para árboles/boosting).

    - Si `prob_columns` contiene probabilidades fuera de pliegue (`I1`), se concatenan en
      `float32` junto a la salida de `build_preprocessor` sin alterar sus valores.
    - Si `sparse=True`, el preprocesador P13 conserva salida dispersa cuando sea posible
      para reducir la memoria durante ajustes de gran escala.
    - Si `use_preprocessor=False`, clona directamente el estimador sin `ColumnTransformer`
      (útil para baselines constantes/de regla en `R1` o pruebas sobre matrices numéricas).
    - Si `signed_log_target=True`, envuelve el objetivo `y` con `signed_log1p`/`signed_expm1`.
    """
    reg = clone(estimator)
    if use_preprocessor:
        base_cols = (
            list(FEATURE_AVAILABILITY)
            if feature_columns is None
            else list(feature_columns)
        )
        base_prep = build_preprocessor(
            columns=base_cols,
            scale=scale,
            sparse=sparse,
        )
        if drop_first:
            base_prep = _enable_ohe_drop_first(base_prep)
        probs = list(prob_columns)
        if probs:
            prob_passthrough = FunctionTransformer(
                _to_float32, feature_names_out="one-to-one"
            )
            prep = ColumnTransformer(
                [
                    ("features", base_prep, base_cols),
                    ("oof_probs", prob_passthrough, probs),
                ],
                remainder="drop",
                verbose_feature_names_out=True,
            )
        else:
            prep = base_prep
        model: BaseEstimator = Pipeline([("prep", prep), ("model", reg)])
    else:
        model = reg

    if signed_log_target:
        return TransformedTargetRegressor(
            regressor=model,
            func=signed_log1p,
            inverse_func=signed_expm1,
            check_inverse=True,
        )
    return model


def unwrap_pipeline(model: BaseEstimator) -> BaseEstimator:
    """Desenvuelve `TransformedTargetRegressor` (o envoltorio equivalente) y devuelve el `Pipeline`."""
    if isinstance(model, TransformedTargetRegressor):
        inner = getattr(model, "regressor_", None)
        return inner if inner is not None else model.regressor
    if hasattr(model, "pipeline_"):
        return model.pipeline_
    return model


def unwrap_estimator(model: BaseEstimator) -> BaseEstimator:
    """Devuelve el estimador final (`named_steps['model']`) tras desenvolver `Pipeline` y/o target."""
    inner = unwrap_pipeline(model)
    if isinstance(inner, Pipeline) and "model" in inner.named_steps:
        return inner.named_steps["model"]
    return inner


def get_transformed_feature_names(model: BaseEstimator) -> tuple[str, ...]:
    """Devuelve los nombres de las columnas expandidas por `prep` (P13 + `prob_*` si aplica)."""
    inner = unwrap_pipeline(model)
    if not isinstance(inner, Pipeline) or "prep" not in inner.named_steps:
        raise ValueError(
            "El modelo no contiene el paso 'prep' de `src.pipeline.build_preprocessor`."
        )
    return tuple(str(n) for n in inner.named_steps["prep"].get_feature_names_out())
