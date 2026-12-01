"""
Contrato de entrada para la fase de Regresión.

Preprocesamiento (P1–P14) entrega los splits en Parquet ya limpios y con todas
las variables predictoras `X` ya transformadas (imputadas, codificadas y
escaladas). Este módulo estipula las invariantes que `io.py` verifica en la
frontera: ausencia total de columnas post-corte (T - 4 h), separación de claves
y metadatos auxiliares, y que `X` sea 100 % numérica y sin nulos.
"""

from dataclasses import dataclass
from pathlib import Path
import sys

if str(Path(__file__).resolve().parents[2]) not in sys.path:
    sys.path.append(str(Path(__file__).resolve().parents[2]))

from config import LEAKAGE_COLUMNS, REGRESSION_TARGET

# Columnas post-corte adicionales a config.LEAKAGE_COLUMNS identificadas en PLAN.md (P2)
EXTRA_FORBIDDEN_POST_CUTOFF: frozenset[str] = frozenset(
    {
        "AirTime",
        "Cancelled",
        "CancellationCode",
        "Tail_Number",
        "FirstDepTime",
        "TotalAddGTime",
        "LongestAddGTime",
        "DivReachedDest",
        "DivActualElapsedTime",
        "DivArrDelay",
        "DivDistance",
    }
)

# Prefijos que delatan fuga aunque una columna prohibida hubiera sido codificada en one-hot
FORBIDDEN_PREFIXES: tuple[str, ...] = (
    "Div1",
    "Div2",
    "Div3",
    "Div4",
    "Div5",
    "DepDelay_",
    "DepTime_",
    "ArrTime_",
    "ArrDelay_",
    "AirTime_",
    "Cancelled_",
    "CancellationCode_",
    "Diverted_",
    "Tail_Number_",
    "CarrierDelay_",
    "WeatherDelay_",
    "NASDelay_",
    "SecurityDelay_",
    "LateAircraftDelay_",
)

# Columnas no predictoras que pueden convivir legítimamente en `splits/*.parquet`:
# etiquetas de clasificación (04_classification), marcas temporales de auditoría
# y metadatos sin escalar/codificar para desgloses de R1 (regla en minutos) y R4/I3 (grupos).
KNOWN_METADATA_COLS: frozenset[str] = frozenset(
    {
        "delay_label",
        "retraso",
        "is_delayed",
        "dep_datetime_utc",
        "pred_datetime_utc",
        "prediction_time_utc",
        "T_corte_utc",
        "arr_datetime_utc",
        "Origin",
        "Dest",
        "Reporting_Airline",
        "OriginCityName",
        "DestCityName",
        "OriginState",
        "DestState",
        "OriginStateName",
        "DestStateName",
        "faa_hub_size",
        "origin_faa_size",
        "dest_faa_size",
        "dep_hour_local",
        "CRSDepTime_raw",
        "recent_delay_median_raw",
    }
)

DEFAULT_KEY_COLS: tuple[str, ...] = (
    "Reporting_Airline",
    "Flight_Number_Reporting_Airline",
    "FlightDate",
    "OriginAirportID",
)


def forbidden_post_cutoff_for(target: str = REGRESSION_TARGET) -> frozenset[str]:
    """Columnas prohibidas por fuga post-T_corte para el target activo."""
    return (frozenset(LEAKAGE_COLUMNS) | EXTRA_FORBIDDEN_POST_CUTOFF) - {target}


FORBIDDEN_POST_CUTOFF: frozenset[str] = forbidden_post_cutoff_for(REGRESSION_TARGET)


@dataclass(frozen=True)
class RegressionSchema:
    """
    Contrato declarativo de los splits en Parquet ya transformados por Preprocesamiento.

    Si `allowed_features` es `None`, admite toda columna numérica transformada que no sea
    clave, fecha, objetivo, metadato auxiliar ni columna post-corte (absorbiendo
    automáticamente one-hot y nuevas variables de ingeniería de características).
    Cuando `P2` congele `config.FEATURES_ALLOWED` post-transformación, puede fijarse
    en `allowed_features`.
    """

    target: str = REGRESSION_TARGET
    date_col: str = "FlightDate"
    key_cols: tuple[str, ...] = DEFAULT_KEY_COLS
    metadata_cols: frozenset[str] = KNOWN_METADATA_COLS
    allowed_features: tuple[str, ...] | None = None
    prob_prefix: str = "prob_"
    include_prob_cols: bool = False


DEFAULT_SCHEMA = RegressionSchema()
