"""
Contrato de entrada para la fase de Regresión, alineado con P2, P13 y P14
(D10, D14, D15 y D20).

Preprocesamiento entrega en `data/processed/splits/{train|test}_AAAA-MM.parquet`
los vuelos operados de los hubs ya limpios y con las 109 variables de `X`
(`config.FEATURES_ALLOWED`, pre-`ColumnTransformer` en `float32`/enteros/texto)
junto a claves y etiquetas, mientras que `src.pipeline.build_preprocessor` (P13)
aplica las transformaciones aprendidas solo en `train` dentro de cada corte.
Este módulo declara las invariantes de frontera que `io.py` verifica: ausencia
de columnas post-corte (T - 4 h), unicidad de la clave de vuelo, pertenencia a
`FEATURES_ALLOWED` y proyección limpia de metadatos auxiliares.
"""

from dataclasses import dataclass
from pathlib import Path
import sys

if str(Path(__file__).resolve().parents[2]) not in sys.path:
    sys.path.append(str(Path(__file__).resolve().parents[2]))

from config import FEATURE_AVAILABILITY, REGRESSION_TARGET

# Lista blanca oficial ordenada de X (P2 / D10: 109 variables pre-ColumnTransformer)
DEFAULT_ALLOWED_FEATURES: tuple[str, ...] = tuple(FEATURE_AVAILABILITY)

# Variables de X que llegan como texto o código categórico antes de P13 (`src/pipeline.py`)
CATEGORICAL_FEATURES: frozenset[str] = frozenset(
    {
        "Reporting_Airline",
        "Origin",
        "Dest",
        "weather_code_previous_day1_origin",
        "weather_code_previous_day1_dest",
    }
)

# Columnas genuinamente posteriores a T_corte (nota: `config.LEAKAGE_COLUMNS` es un
# inventario crudo de 159 columnas que incluye también columnas válidas como FlightDate
# u Origin, por lo que aquí se enumeran exclusivamente resultados post-corte).
RAW_POST_CUTOFF_COLUMNS: frozenset[str] = frozenset(
    {
        "DepTime",
        "DepDelay",
        "DepDelayMinutes",
        "DepDel15",
        "DepartureDelayGroups",
        "TaxiOut",
        "WheelsOff",
        "WheelsOn",
        "TaxiIn",
        "ArrTime",
        "ArrDelay",
        "ArrDelayMinutes",
        "ArrDel15",
        "ArrivalDelayGroups",
        "Cancelled",
        "CancellationCode",
        "Diverted",
        "ActualElapsedTime",
        "AirTime",
        "CarrierDelay",
        "WeatherDelay",
        "NASDelay",
        "SecurityDelay",
        "LateAircraftDelay",
        "Tail_Number",
        "FirstDepTime",
        "TotalAddGTime",
        "LongestAddGTime",
        "DivAirportLandings",
        "DivReachedDest",
        "DivActualElapsedTime",
        "DivArrDelay",
        "DivDistance",
    }
)

# Prefijos que delatan fuga aunque una variable post-corte hubiera sido expandida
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

# Clave única oficial verificada en P14 (`src.quality.KEY`, 0 duplicados en los 24 lotes)
DEFAULT_KEY_COLS: tuple[str, ...] = (
    "FlightDate",
    "Reporting_Airline",
    "Flight_Number_Reporting_Airline",
    "Origin",
    "Dest",
    "CRSDep_utc",
)

# Columnas no predictoras que conviven legítimamente en `splits/{train|test}_AAAA-MM.parquet`
KNOWN_METADATA_COLS: frozenset[str] = frozenset(
    {
        "FlightDate",
        "Flight_Number_Reporting_Airline",
        "CRSDep_utc",
        "CRSArr_utc",
        "T_corte_utc",
        "dep_datetime_utc",
        "pred_datetime_utc",
        "prediction_time_utc",
        "arr_datetime_utc",
        "binary_delay",
        "is_delayed",
        "delay_label",
        "cause_label",
        "label_quarantine",
        "quarantine_reason",
        "OriginAirportID",
        "OriginCityName",
        "DestCityName",
        "OriginState",
        "DestState",
        "OriginStateName",
        "DestStateName",
    }
)

# Columnas de X en unidades originales que se proyectan también en `LoadedSplit.meta`
# para la regla directa en minutos de R1 (`recent_delay_median`) y los cortes de R4/I3.
SLICE_PROJECTION_COLS: tuple[str, ...] = (
    "Origin",
    "Dest",
    "Reporting_Airline",
    "faa_size_origin",
    "faa_size_dest",
    "recent_delay_median",
    "recent_delay_rate",
    "recent_flight_count",
)


def forbidden_post_cutoff_for(target: str = REGRESSION_TARGET) -> frozenset[str]:
    """Columnas prohibidas por fuga post-T_corte para el target activo."""
    return RAW_POST_CUTOFF_COLUMNS - {target}


FORBIDDEN_POST_CUTOFF: frozenset[str] = forbidden_post_cutoff_for(REGRESSION_TARGET)


@dataclass(frozen=True)
class RegressionSchema:
    """
    Contrato declarativo de los lotes Parquet congelados en P14 (`D15`).

    Por defecto valida contra las 109 variables de `config.FEATURES_ALLOWED` (`P2`)
    y exige que estén todas presentes (`require_all_features=True`), igual que
    `src.data.load.select_features(require_all=True)`.
    """

    target: str = REGRESSION_TARGET
    date_col: str = "FlightDate"
    key_cols: tuple[str, ...] = DEFAULT_KEY_COLS
    metadata_cols: frozenset[str] = KNOWN_METADATA_COLS
    slice_cols: tuple[str, ...] = SLICE_PROJECTION_COLS
    allowed_features: tuple[str, ...] | None = DEFAULT_ALLOWED_FEATURES
    require_all_features: bool = True
    prob_prefix: str = "prob_"
    include_prob_cols: bool = False


DEFAULT_SCHEMA = RegressionSchema()
