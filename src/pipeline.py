"""
Transformaciones dentro de un Pipeline (P13, D14, D25).

Todo lo que se aprende de los datos (medianas, escalas, niveles de cada
categoria y cuales son raros) se ajusta solo con el entrenamiento de cada
corte, dentro de un ColumnTransformer con una rama por tipo de variable:

    categorica       aerolinea, origen y destino: one-hot; los niveles con
                     menos de RARE_CATEGORY_MIN_FREQ de train y los que train
                     no vio van a «otros», que existe siempre.
    clima_categorica weather_code / weather_group: one-hot sin agrupar por
                     frecuencia (los codigos de tormenta son raros y son los
                     que mas retrasan, H26, D19); un vacio es «sin_dato».
    num_simetrica    mediana de train + StandardScaler.
    num_cola_pesada  sign(x)·log1p(|x|) + mediana de train + RobustScaler
                     (mediana e IQR): conteos, precipitacion, viento,
                     distancias y retrasos, con colas largas o muchos ceros
                     (H15, H23). El log1p va por defecto cuando se escala
                     (D35): con IQR 0 (techo, vsby, p01i) el RobustScaler no
                     divide, y sin log1p el techo salia en pies, hasta 25.000,
                     y rompia los modelos lineales. Con scale=False (arboles)
                     no se aplica; heavy_log1p=True/False lo fuerza.
    ordinal          sky_cover (0-5) y faa_size_dest (0-3): mediana de train,
                     sin escalar, con indicador si faltaba. Supone niveles
                     equidistantes; un modelo lineal puede preferir one-hot.
    ciclica          hora, dia y mes ya en seno y coseno: pasan sin tocar.
    binaria          indicadores 0/1 (wx_*, has_ceiling, *_was_missing): un vacio vale 0.
    circular         direcciones de viento en grados -> seno y coseno; vacio -> 0.
    pronostico_ausente 1 si falta el pronostico de origen o de destino (H5).

scale=False quita los escaladores (arboles). sparse=True devuelve una matriz
dispersa (scipy CSR). drop_reference=True quita en cada categoria el nivel mas
frecuente de train, para la regresion lineal sin regularizar.

build_pipeline(estimador) lo encadena con el modelo, asi cross_validate y
GridSearchCV con cv=cv_splits(...) reajustan todo en cada corte.
run_final_checks() aplica los seis controles del Playbook §5.3, y
build_feature_manifest() describe lo que entra y lo que sale.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from scipy import sparse as sp
from sklearn.base import BaseEstimator, TransformerMixin, clone
from sklearn.compose import ColumnTransformer
from sklearn.impute import MissingIndicator, SimpleImputer
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import FunctionTransformer, RobustScaler, StandardScaler
from sklearn.utils.validation import check_is_fitted

sys.path.append(str(Path(__file__).resolve().parent.parent))
from config import (FEATURE_AVAILABILITY, FEATURE_MANIFEST_PATH, FEATURES_ALLOWED, FORBIDDEN_COLUMNS,
                    PREPROCESSOR_PATH, RARE_CATEGORY_MIN_FREQ)

CATEGORICAL = ["Reporting_Airline", "Origin", "Dest"]
WEATHER_CATEGORY_PREFIXES = ("weather_code", "weather_group")
CYCLIC = ("hour_sin", "hour_cos", "dow_sin", "dow_cos", "month_sin", "month_cos")
BINARY = ("is_weekend", "is_holiday_window")
BINARY_PREFIXES = ("wx_", "has_")   # fenomenos del METAR y has_ceiling (D20)
ORDINAL_PREFIXES = ("sky_cover_metar_", "faa_size_")
# Colas largas o muchos ceros. Precipitacion y nieve: casi siempre 0 (H21, H22);
# vsby y p01i tienen IQR 0 (H23); techo tope de 30.000 ft (D11); racha y viento
# con cola a la derecha; retrasos y antiguedad del METAR, cola larga (H15, H7);
# conteos de congestion y distancias, asimetricos.
HEAVY_TAILED_PREFIXES = (
    "precipitation", "rain_", "showers", "snowfall", "cape", "wind_speed_10m", "wind_gusts_10m",
    "p01i", "vsby", "ceiling_ft", "gust_", "sknt_", "recent_delay_median", "recent_flight_count",
    "metar_age_min", "scheduled_", "hour_congestion", "Distance", "CRSElapsedTime",
)
FORECAST_PROBES = {  # una columna por lado: si falta, falta todo el pronostico de ese lado
    "origin": "temperature_2m_previous_day1_origin",
    "dest": "temperature_2m_previous_day1_dest",
}
MISSING_CATEGORY = "sin_dato"
OTHER_CATEGORY = "otros"
BRANCHES = ("categorica", "clima_categorica", "num_simetrica", "num_cola_pesada", "ordinal", "ciclica",
            "binaria", "circular")


def _branch_of(name: str) -> str:
    if name in CATEGORICAL:
        return "categorica"
    if name.startswith(WEATHER_CATEGORY_PREFIXES):
        return "clima_categorica"
    if name.endswith("_was_missing") or name.startswith(BINARY_PREFIXES) or name in BINARY:
        return "binaria"
    if name in CYCLIC:
        return "ciclica"
    if "direction" in name or name.startswith("drct_"):
        return "circular"
    if name.startswith(ORDINAL_PREFIXES):
        return "ordinal"
    if name.startswith(HEAVY_TAILED_PREFIXES):
        return "num_cola_pesada"
    return "num_simetrica"


def feature_groups(columns=None) -> dict[str, list[str]]:
    """Rama del ColumnTransformer para cada variable de X. Falla si alguna no es de X."""
    columns = list(FEATURE_AVAILABILITY) if columns is None else list(columns)
    unknown = sorted(set(columns) - FEATURES_ALLOWED)
    if unknown:
        raise ValueError("Columnas fuera de FEATURES_ALLOWED: " + ", ".join(unknown))
    groups = {b: [] for b in BRANCHES}
    for name in columns:
        groups[_branch_of(name)].append(name)
    return groups


def _as_category_text(x) -> pd.DataFrame:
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


class RareLevelOneHot(TransformerMixin, BaseEstimator):
    """
    One-hot con una columna «otros» que existe siempre (D25).

    En fit guarda, por columna, los niveles con al menos min_frequency de las
    filas de train. En transform, todo lo demas (raro en train o no visto) va a
    «otros». Con OneHotEncoder(handle_unknown="infrequent_if_exist") un nivel
    no visto salia como un vector de ceros si train no tenia niveles raros
    (A05); aqui no puede pasar.

    drop_reference=True quita el nivel mas frecuente de train de cada columna
    (categoria de referencia para la regresion lineal sin regularizar).
    """

    def __init__(self, min_frequency: float = 0.0, sparse_output: bool = False, drop_reference: bool = False):
        self.min_frequency = min_frequency
        self.sparse_output = sparse_output
        self.drop_reference = drop_reference

    def fit(self, X, y=None):
        frame = _as_category_text(X)
        self.feature_names_in_ = np.asarray([str(c) for c in frame.columns], dtype=object)
        self.n_features_in_ = frame.shape[1]
        self.categories_, self.reference_ = [], []
        for col in frame.columns:
            freq = frame[col].value_counts(normalize=True)
            kept = sorted(str(v) for v in freq.index[freq >= self.min_frequency])
            self.categories_.append(np.array([*kept, OTHER_CATEGORY], dtype=object))
            mode = str(freq.idxmax()) if len(freq) else OTHER_CATEGORY
            self.reference_.append((mode if mode in kept else OTHER_CATEGORY) if self.drop_reference else None)
        return self

    def _kept_columns(self, j: int) -> np.ndarray:
        cats = self.categories_[j]
        return np.flatnonzero(cats != self.reference_[j]) if self.drop_reference else np.arange(len(cats))

    def transform(self, X):
        check_is_fitted(self, "categories_")
        frame = _as_category_text(X)
        n = len(frame)
        rows = np.arange(n)
        blocks = []
        for j, col in enumerate(frame.columns):
            cats = self.categories_[j]
            codes = pd.Categorical(frame[col], categories=cats[:-1]).codes.astype(np.int64)
            codes[codes < 0] = len(cats) - 1                      # raro o no visto -> otros
            onehot = sp.csr_matrix((np.ones(n, dtype=np.float32), (rows, codes)), shape=(n, len(cats)))
            blocks.append(onehot[:, self._kept_columns(j)])
        out = sp.hstack(blocks, format="csr", dtype=np.float32) if blocks else sp.csr_matrix((n, 0), dtype=np.float32)
        return out if self.sparse_output else out.toarray()

    def get_feature_names_out(self, input_features=None):
        check_is_fitted(self, "categories_")
        names = []
        for j, col in enumerate(self.feature_names_in_):
            cats = self.categories_[j][self._kept_columns(j)]
            names += [f"{col}_{c}" for c in cats]
        return np.asarray(names, dtype=object)


def _to_float32(x):
    """float32 en todas las ramas: la mitad de memoria (el año de train no cabe en float64 en 8 GB)."""
    return np.asarray(x, dtype=np.float32)


def _signed_log1p(x):
    x = np.asarray(x, dtype=np.float32)
    return (np.sign(x) * np.log1p(np.abs(x))).astype(np.float32)


def _sin_cos(x):
    radians = np.radians(np.asarray(x, dtype=np.float32))
    return np.hstack([np.sin(radians), np.cos(radians)]).astype(np.float32)


def _sin_cos_names(transformer, names):
    return np.array([f"{n}_sin" for n in names] + [f"{n}_cos" for n in names], dtype=object)


def build_preprocessor(columns=None, scale: bool = True, min_frequency: float = RARE_CATEGORY_MIN_FREQ,
                       sparse: bool = False, drop_reference: bool = False,
                       heavy_log1p: bool | None = None) -> ColumnTransformer:
    """
    ColumnTransformer de P13 para las columnas de X (por defecto, toda la lista blanca).

    Args:
        scale: escalar las numericas (False para arboles).
        min_frequency: fraccion minima de train para que un nivel de aerolinea,
            origen o destino tenga columna propia.
        sparse: salida scipy CSR (lineales y LightGBM) en lugar de densa.
        drop_reference: quitar el nivel de referencia de cada categoria (OLS).
        heavy_log1p: sign(x)·log1p(|x|) en la rama de colas pesadas, antes del escalado.
            None (por defecto) lo aplica si scale=True y no si scale=False (D35):
            los lineales lo necesitan y los arboles quedan como estaban.
    """
    if heavy_log1p is None:
        heavy_log1p = scale
    groups = feature_groups(columns)
    f32 = lambda: FunctionTransformer(_to_float32, feature_names_out="one-to-one")  # noqa: E731
    heavy_steps = [f32()]
    if heavy_log1p:
        heavy_steps.append(FunctionTransformer(_signed_log1p, feature_names_out="one-to-one"))
    heavy_steps.append(SimpleImputer(strategy="median"))
    if scale:
        heavy_steps.append(RobustScaler())
    branches = [
        ("categorica", RareLevelOneHot(min_frequency, sparse, drop_reference), groups["categorica"]),
        ("clima_categorica", RareLevelOneHot(0.0, sparse, drop_reference), groups["clima_categorica"]),
        ("num_simetrica", make_pipeline(f32(), SimpleImputer(strategy="median"),
                                        *([StandardScaler()] if scale else [])), groups["num_simetrica"]),
        ("num_cola_pesada", make_pipeline(*heavy_steps), groups["num_cola_pesada"]),
        ("ordinal", make_pipeline(f32(), SimpleImputer(strategy="median", add_indicator=True)), groups["ordinal"]),
        ("ciclica", f32(), groups["ciclica"]),
        ("binaria", make_pipeline(f32(), SimpleImputer(strategy="constant", fill_value=0)), groups["binaria"]),
        ("circular", make_pipeline(FunctionTransformer(_sin_cos, feature_names_out=_sin_cos_names),
                                   SimpleImputer(strategy="constant", fill_value=0)), groups["circular"]),
    ]
    present = set(groups_columns(groups))
    probes = [c for c in FORECAST_PROBES.values() if c in present]
    if probes:
        branches.append(("pronostico_ausente", MissingIndicator(features="all"), probes))
    branches = [(name, step, cols) for name, step, cols in branches if cols]
    return ColumnTransformer(branches, remainder="drop", verbose_feature_names_out=True,
                             sparse_threshold=1.0 if sparse else 0.0)


def groups_columns(groups: dict[str, list[str]]) -> list[str]:
    return [c for cols in groups.values() for c in cols]


def build_pipeline(estimator, columns=None, **options) -> Pipeline:
    """Preprocesado + modelo: en cada corte de cv_splits(), todo se reajusta con su train."""
    return Pipeline([("prep", build_preprocessor(columns, **options)), ("model", estimator)])


# --------------------------------------------------------------------------
# Controles finales (Playbook §5.3) y manifiesto de variables (Playbook §5.2)
# --------------------------------------------------------------------------

def _finite(matrix) -> bool:
    values = matrix.data if sp.issparse(matrix) else np.asarray(matrix)
    return bool(np.isfinite(values).all())


def _same(a, b) -> bool:
    if sp.issparse(a) or sp.issparse(b):
        a, b = sp.csr_matrix(a), sp.csr_matrix(b)
        return a.shape == b.shape and (a != b).nnz == 0
    return np.array_equal(np.asarray(a), np.asarray(b), equal_nan=True)


def run_final_checks(preprocessor: ColumnTransformer, X_train: pd.DataFrame, X_val: pd.DataFrame,
                     raise_on_fail: bool = True, probe_rows: int = 5_000) -> dict:
    """
    Los seis controles del Playbook §5.3 sobre un preprocesador ya ajustado.

    point_in_time_correct   toda variable de X declara su disponibilidad antes de
                            T_corte (FEATURE_AVAILABILITY) y ningun METAR usado es
                            posterior al corte (metar_age_min > 0). La prueba
                            completa sobre datos reales esta en las auditorias P6-P9.
    fitted_on_train         una copia reajustada con X_train transforma igual las
                            primeras probe_rows filas de X_val: lo aprendido
                            (medianas, escalas, niveles) sale de ese train y de
                            nada mas. Reajusta una vez: con el año de train, un minuto.
    aligned_schema          train y validacion traen las columnas con que se
                            ajusto, en el mismo orden, y la salida tiene tantas
                            columnas como nombres.
    finite_matrix           la salida de train y de validacion no tiene NaN ni infinitos.
    no_forbidden_columns    ninguna columna de X esta en FORBIDDEN_COLUMNS y todas
                            estan en FEATURES_ALLOWED.
    unknown_categories_supported  un nivel nunca visto en cada categoria no
                            falla y va a «otros».

    Returns:
        {"checks": {nombre: bool}, "detail": {nombre: texto}}. Con
        raise_on_fail, AssertionError si alguno es False.
    """
    check_is_fitted(preprocessor)
    checks, detail = {}, {}
    expected = list(preprocessor.feature_names_in_)
    names_out = preprocessor.get_feature_names_out()

    cols = set(X_train.columns) | set(X_val.columns)
    forbidden = sorted(cols & FORBIDDEN_COLUMNS)
    outside = sorted(cols - FEATURES_ALLOWED)
    checks["no_forbidden_columns"] = not forbidden and not outside
    detail["no_forbidden_columns"] = f"prohibidas: {forbidden or 'ninguna'}; fuera de la lista: {outside or 'ninguna'}"

    ages = [c for c in X_val.columns if c.startswith("metar_age_min")]
    bad_age = int(sum((pd.concat([X_train[c], X_val[c]]) <= 0).sum() for c in ages))
    undeclared = sorted(set(expected) - set(FEATURE_AVAILABILITY))
    checks["point_in_time_correct"] = bad_age == 0 and not undeclared
    detail["point_in_time_correct"] = (f"METAR no anteriores al corte: {bad_age}; "
                                       f"sin disponibilidad declarada: {undeclared or 'ninguna'}")

    aligned = list(X_train.columns) == expected and list(X_val.columns) == expected
    out_train = preprocessor.transform(X_train) if aligned else None
    out_val = preprocessor.transform(X_val) if aligned else None
    widths_ok = aligned and out_train.shape[1] == out_val.shape[1] == len(names_out)
    checks["aligned_schema"] = bool(widths_ok)
    detail["aligned_schema"] = f"{len(expected)} columnas de entrada, {len(names_out)} de salida"

    checks["finite_matrix"] = bool(aligned and _finite(out_train) and _finite(out_val))
    detail["finite_matrix"] = "train y validacion sin NaN ni infinitos" if checks["finite_matrix"] else "hay no finitos"

    if aligned:
        probe = X_val.head(probe_rows)
        refit = clone(preprocessor).fit(X_train)
        checks["fitted_on_train"] = _same(refit.transform(probe), preprocessor.transform(probe))
        detail["fitted_on_train"] = (f"una copia reajustada con las {len(X_train):,} filas de train da la misma "
                                     f"salida en {len(probe):,} filas de validacion")
    else:
        checks["fitted_on_train"] = False
        detail["fitted_on_train"] = "no se comprueba: el esquema no coincide"

    unknown_ok, tried = aligned, []
    if aligned:
        for name, step, columns in preprocessor.transformers_:
            if not isinstance(step, RareLevelOneHot):
                continue
            row = X_val.head(1).copy()
            row[columns] = "__nivel_nunca_visto__"
            out = pd.DataFrame(sp.csr_matrix(preprocessor.transform(row)).toarray(), columns=names_out)
            for j, col in enumerate(step.feature_names_in_):
                other = f"{name}__{col}_{OTHER_CATEGORY}"
                own = [c for c in out.columns if c.startswith(f"{name}__{col}_")]
                ok = out.loc[0, other] == 1.0 if other in out.columns else out.loc[0, own].sum() == 0
                unknown_ok &= bool(ok)
                tried.append(col)
    checks["unknown_categories_supported"] = bool(unknown_ok)
    detail["unknown_categories_supported"] = f"probado en: {', '.join(tried) or 'ninguna categoria'}"

    order = ["point_in_time_correct", "fitted_on_train", "aligned_schema", "finite_matrix",
             "no_forbidden_columns", "unknown_categories_supported"]
    result = {"checks": {k: bool(checks[k]) for k in order}, "detail": {k: detail[k] for k in order}}
    failed = [k for k in order if not checks[k]]
    if failed and raise_on_fail:
        raise AssertionError("final_checks fallan: " + "; ".join(f"{k} ({detail[k]})" for k in failed))
    return result


def build_feature_manifest(preprocessor: ColumnTransformer, X_train: pd.DataFrame | None = None,
                           checks: dict | None = None, **context) -> dict:
    """
    Qué entra y qué sale del preprocesador ajustado (Playbook §5.2).

    Por variable de entrada: rama, pasos y su disponibilidad respecto a T_corte.
    Por rama: columnas de salida. Para cada categoria, los niveles aprendidos.
    context se copia tal cual (por ejemplo corte, fechas de train o git_commit).
    """
    check_is_fitted(preprocessor)
    inputs, branches, categories = {}, [], {}
    names_out = list(preprocessor.get_feature_names_out())
    for name, step, columns in preprocessor.transformers_:
        if name == "remainder":
            continue
        parts = [s for _, s in step.steps] if isinstance(step, Pipeline) else [step]
        steps = [type(s).__name__ for s in parts]
        outputs = [n for n in names_out if n.startswith(f"{name}__")]
        branches.append({"rama": name, "pasos": steps, "entradas": len(columns), "salidas": len(outputs)})
        for col in columns:   # una variable puede alimentar dos ramas (la sonda de pronostico_ausente)
            entry = inputs.setdefault(col, {"variable": col, "ramas": [],
                                            "disponibilidad": FEATURE_AVAILABILITY.get(col, "")})
            entry["ramas"].append(name)
        if isinstance(step, RareLevelOneHot):
            for j, col in enumerate(step.feature_names_in_):
                categories[col] = {"niveles": [str(c) for c in step.categories_[j]],
                                   "referencia_quitada": step.reference_[j]}
    return {
        "creado_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sklearn": sklearn.__version__,
        "filas_train": None if X_train is None else int(len(X_train)),
        "entradas": list(inputs.values()),
        "ramas": branches,
        "salidas": names_out,
        "n_salidas": len(names_out),
        "categorias": categories,
        "final_checks": checks,
        **context,
    }


def save_feature_manifest(manifest: dict, path: Path = FEATURE_MANIFEST_PATH) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return path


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
