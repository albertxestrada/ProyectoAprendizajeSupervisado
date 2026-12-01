"""
Contrato de entrada y lista blanca extensible para la fase de Regresión.

Estipula qué columnas puede consumir el regresor en T_corte (T - 4 h) y qué
columnas post-corte están estrictamente prohibidas para evitar fugas.
"""

from dataclasses import dataclass, field
from pathlib import Path
import sys
from typing import Mapping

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
FORBIDDEN_PREFIXES: tuple[str, ...] = ("Div1", "Div2", "Div3", "Div4", "Div5")

# Metadatos o etiquetas de clasificación que pueden convivir en splits/*.parquet
# pero nunca entran como predictoras X en regresión.
KNOWN_NON_FEATURE_COLS: frozenset[str] = frozenset(
    {
        "delay_label",
        "retraso",
        "is_delayed",
        "dep_datetime_utc",
        "pred_datetime_utc",
        "prediction_time_utc",
        "T_corte_utc",
        "arr_datetime_utc",
        "OriginCityName",
        "DestCityName",
        "OriginStateName",
        "DestStateName",
    }
)

SKYC_ORDER: tuple[str, ...] = ("CLR", "SKC", "FEW", "SCT", "BKN", "OVC", "VV")
DEFAULT_KEY_COLS: tuple[str, ...] = (
    "Reporting_Airline",
    "Flight_Number_Reporting_Airline",
    "FlightDate",
    "OriginAirportID",
)


def _expand_weather_variants(base_cols: tuple[str, ...], *, include_missing_flags: bool = False) -> tuple[str, ...]:
    suffixes = ("", "_orig", "_origin", "_dest", "_destination")
    expanded: list[str] = []
    for col in base_cols:
        for sfx in suffixes:
            name = f"{col}{sfx}"
            expanded.append(name)
            if include_missing_flags:
                expanded.append(f"{name}_was_missing")
    return tuple(dict.fromkeys(expanded))


_BASE_FLIGHT_NUMERIC: tuple[str, ...] = (
    "Distance",
    "CRSElapsedTime",
    "CRSDepTime",
    "CRSArrTime",
    # Calendario y ruta (P10)
    "flight_bearing",
    "hour_sin",
    "hour_cos",
    "dow_sin",
    "dow_cos",
    "month_sin",
    "month_cos",
    "is_weekend",
    "is_holiday_window",
    # Ventana de retrasos recientes (P6)
    "recent_delay_median",
    "recent_delay_rate15",
    "recent_flight_count",
    # Congestión programada (P7)
    "origin_daily_flights",
    "origin_hourly_departures",
    "origin_hourly_arrivals",
    "dest_hourly_departures",
    "dest_hourly_arrivals",
    "scheduled_departures_hour",
    "scheduled_arrivals_hour",
    # Viento relativo en ruta (P8)
    "headwind_component",
    "crosswind_component",
)

_OPEN_METEO_NUMERIC: tuple[str, ...] = _expand_weather_variants(
    (
        "temperature_2m_previous_day1",
        "relative_humidity_2m_previous_day1",
        "dew_point_2m_previous_day1",
        "apparent_temperature_previous_day1",
        "precipitation_previous_day1",
        "rain_previous_day1",
        "showers_previous_day1",
        "snowfall_previous_day1",
        "pressure_msl_previous_day1",
        "surface_pressure_previous_day1",
        "cloud_cover_previous_day1",
        "wind_speed_10m_previous_day1",
        "wind_direction_10m_previous_day1",
        "wind_gusts_10m_previous_day1",
        "cape_previous_day1",
        "lifted_index_previous_day1",
    )
)

_IEM_NUMERIC: tuple[str, ...] = _expand_weather_variants(
    (
        "tmpf",
        "dwpf",
        "relh",
        "drct",
        "sknt",
        "p01i",
        "alti",
        "mslp",
        "vsby",
        "gust",
        "skyl1",
        "skyl2",
        "skyl3",
        "skyl4",
        "feel",
        "snowdepth",
        "ceiling_ft",
        "cloud_ceiling_ft",
        "metar_age_min",
        "obs_age_minutes",
    ),
    include_missing_flags=True,
)

DEFAULT_ALLOWED_NUMERIC: tuple[str, ...] = tuple(
    dict.fromkeys((*_BASE_FLIGHT_NUMERIC, *_OPEN_METEO_NUMERIC, *_IEM_NUMERIC))
)

DEFAULT_ALLOWED_ORDINAL: Mapping[str, tuple[str, ...]] = {
    name: SKYC_ORDER
    for name in _expand_weather_variants(("skyc1", "skyc2", "skyc3", "skyc4"))
}

DEFAULT_ALLOWED_CATEGORICAL: tuple[str, ...] = tuple(
    dict.fromkeys(
        (
            "Reporting_Airline",
            "Marketing_Airline_Network",
            "Origin",
            "Dest",
            "OriginState",
            "DestState",
            "DepTimeBlk",
            "ArrTimeBlk",
            "DistanceGroup",
            "faa_hub_size",
            "origin_faa_size",
            "dest_faa_size",
            *_expand_weather_variants(("weather_code_previous_day1", "wxcodes")),
        )
    )
)


def forbidden_post_cutoff_for(target: str = REGRESSION_TARGET) -> frozenset[str]:
    """Columnas prohibidas por fuga post-T_corte para el target activo."""
    return (frozenset(LEAKAGE_COLUMNS) | EXTRA_FORBIDDEN_POST_CUTOFF) - {target}


FORBIDDEN_POST_CUTOFF: frozenset[str] = forbidden_post_cutoff_for(REGRESSION_TARGET)


@dataclass(frozen=True)
class RegressionSchema:
    """Contrato declarativo de entrada para los splits en Parquet de regresión."""

    target: str = REGRESSION_TARGET
    date_col: str = "FlightDate"
    key_cols: tuple[str, ...] = DEFAULT_KEY_COLS
    allowed_numeric: tuple[str, ...] = DEFAULT_ALLOWED_NUMERIC
    allowed_ordinal: Mapping[str, tuple[str, ...]] = field(
        default_factory=lambda: dict(DEFAULT_ALLOWED_ORDINAL)
    )
    allowed_categorical: tuple[str, ...] = DEFAULT_ALLOWED_CATEGORICAL
    prob_prefix: str = "prob_"
    include_prob_cols: bool = False
    allow_unknown_clean_cols: bool = False
    reject_unknown_cols: bool = False


DEFAULT_SCHEMA = RegressionSchema()
