"""
Transformaciones dentro de un Pipeline (P13, D14).

Todo lo que se aprende de los datos (medianas, medias y desviaciones, niveles
de cada categoria y cuales son raros) se ajusta solo con el entrenamiento de
cada corte, dentro de un ColumnTransformer:

    categorica  aerolinea, origen, destino y weather_code: OneHotEncoder; los
                niveles con menos de RARE_CATEGORY_MIN_FREQ de las filas de
                train van a «otros», y los que no vio en train tambien.
    numerica    mediana de train + StandardScaler (scale=False lo omite).
    binaria     indicadores 0/1: un vacio vale 0 (wx_* sin reporte: su
                _was_missing ya lo dice).
    circular    direcciones de viento en grados -> seno y coseno; vacio -> 0.
    indicadores 1 si falta el pronostico de origen o de destino (H5: el 58 %
                de los destinos no tiene clima), para que la mediana imputada
                no se confunda con un dato real.

build_pipeline(estimador) lo encadena con el modelo, asi cross_validate y
GridSearchCV con cv=cv_splits(...) reajustan las transformaciones en cada
corte. save_preprocessor / load_preprocessor guardan el ajustado con joblib.
"""

from __future__ import annotations

import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import MissingIndicator, SimpleImputer
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler
from sklearn.utils.validation import check_is_fitted

sys.path.append(str(Path(__file__).resolve().parent.parent))
from config import FEATURE_AVAILABILITY, FEATURES_ALLOWED, PREPROCESSOR_PATH, RARE_CATEGORY_MIN_FREQ

CATEGORICAL = ["Reporting_Airline", "Origin", "Dest"]
FORECAST_PROBES = {  # una columna por lado: si falta, falta todo el pronostico de ese lado
    "origin": "temperature_2m_previous_day1_origin",
    "dest": "temperature_2m_previous_day1_dest",
}
MISSING_CATEGORY = "sin_dato"


def feature_groups(columns=None) -> dict[str, list[str]]:
    """Rama del ColumnTransformer para cada variable de X. Falla si alguna no es de X."""
    columns = list(FEATURE_AVAILABILITY) if columns is None else list(columns)
    unknown = sorted(set(columns) - FEATURES_ALLOWED)
    if unknown:
        raise ValueError("Columnas fuera de FEATURES_ALLOWED: " + ", ".join(unknown))
    groups = {"categorica": [], "binaria": [], "circular": [], "numerica": []}
    for name in columns:
        if name in CATEGORICAL or name.startswith("weather_code"):
            groups["categorica"].append(name)
        elif name.endswith("_was_missing") or name.startswith("wx_") or name in ("is_weekend", "is_holiday_window"):
            groups["binaria"].append(name)
        elif "direction" in name or name.startswith("drct_"):
            groups["circular"].append(name)
        else:
            groups["numerica"].append(name)
    return groups


def _as_category_text(x):
    """Codigos como texto (weather_code 3.0 -> "3"); vacio -> MISSING_CATEGORY."""
    frame = pd.DataFrame(x).copy()
    for col in frame.columns:
        values = frame[col]
        numeric = pd.to_numeric(values, errors="coerce")
        text = values.astype("string")
        whole = numeric.notna() & (numeric == numeric.round())
        text = text.mask(whole, numeric[whole].astype("Int64").astype("string"))
        frame[col] = text.fillna(MISSING_CATEGORY).astype(object)
    return frame


def _to_float32(x):
    """float32 en todas las ramas: la mitad de memoria (el año de train no cabe en float64 en 8 GB)."""
    return np.asarray(x, dtype=np.float32)


def _sin_cos(x):
    radians = np.radians(np.asarray(x, dtype=np.float32))
    return np.hstack([np.sin(radians), np.cos(radians)]).astype(np.float32)


def _sin_cos_names(transformer, names):
    return np.array([f"{n}_sin" for n in names] + [f"{n}_cos" for n in names], dtype=object)


def build_preprocessor(columns=None, scale: bool = True, min_frequency: float = RARE_CATEGORY_MIN_FREQ) -> ColumnTransformer:
    """ColumnTransformer de P13 para las columnas de X (por defecto, toda la lista blanca)."""
    groups = feature_groups(columns)
    to_f32 = FunctionTransformer(_to_float32, feature_names_out="one-to-one")
    numeric_steps = [to_f32, SimpleImputer(strategy="median")] + ([StandardScaler()] if scale else [])
    branches = [
        ("categorica", make_pipeline(
            FunctionTransformer(_as_category_text, feature_names_out="one-to-one"),
            OneHotEncoder(handle_unknown="infrequent_if_exist", min_frequency=min_frequency,
                          sparse_output=False, dtype=np.float32),
        ), groups["categorica"]),
        ("numerica", make_pipeline(*numeric_steps), groups["numerica"]),
        ("binaria", make_pipeline(FunctionTransformer(_to_float32, feature_names_out="one-to-one"),
                                  SimpleImputer(strategy="constant", fill_value=0)), groups["binaria"]),
        ("circular", make_pipeline(
            FunctionTransformer(_sin_cos, feature_names_out=_sin_cos_names),
            SimpleImputer(strategy="constant", fill_value=0),
        ), groups["circular"]),
    ]
    probes = [c for c in FORECAST_PROBES.values() if c in (columns or FEATURE_AVAILABILITY)]
    if probes:
        branches.append(("pronostico_ausente", MissingIndicator(features="all"), probes))
    branches = [(name, step, cols) for name, step, cols in branches if cols]
    return ColumnTransformer(branches, remainder="drop", verbose_feature_names_out=True)


def build_pipeline(estimator, columns=None, scale: bool = True) -> Pipeline:
    """Preprocesado + modelo: en cada corte de cv_splits(), todo se reajusta con su train."""
    return Pipeline([("prep", build_preprocessor(columns, scale=scale)), ("model", estimator)])


def save_preprocessor(preprocessor, path: Path = PREPROCESSOR_PATH) -> Path:
    """Guarda un preprocesador ya ajustado. Falla si no lo esta."""
    check_is_fitted(preprocessor)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(preprocessor, path)
    return path


def load_preprocessor(path: Path = PREPROCESSOR_PATH):
    """Carga el preprocesador ajustado para transformar sin reajustar (hecho cuando de P13)."""
    preprocessor = joblib.load(Path(path))
    check_is_fitted(preprocessor)
    return preprocessor
