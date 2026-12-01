"""
Limpieza, join temporal y encoding.
Usado por: notebooks/03_preprocessing.ipynb

Responsable: Juan Camilo Bolanos
"""

import logging
import pandas as pd
import numpy as np
from pathlib import Path
import sys
from zoneinfo import ZoneInfo


sys.path.append(str(Path(__file__).resolve().parent.parent))
from config import (
    AIRPORTS_REF_PATH,
    CLASSIFICATION_LABELS,
    FORECAST_LEAD_H,
    FORECAST_SUFFIX,
    PREDICTION_HORIZON_H,
    TRAIN_END,
    VAL_START,
    VAL_END,
    TEST_START,
    SPLITS_DIR,
)

log = logging.getLogger(__name__)


def load_airport_timezones(path: Path = AIRPORTS_REF_PATH) -> dict[str, str]:
    """
    Carga el mapeo IATA -> zona horaria IANA desde la tabla única de aeropuertos.
    """
    ref_path = Path(path)
    if not ref_path.is_file():
        raise FileNotFoundError(f"No se encuentra la referencia de aeropuertos: {ref_path}")
    ref = pd.read_csv(ref_path, usecols=["iata", "timezone"], dtype=str)
    mapping: dict[str, str] = {}
    for row in ref.itertuples(index=False):
        iata = str(row.iata).strip().upper() if pd.notna(row.iata) else ""
        tz = str(row.timezone).strip() if pd.notna(row.timezone) else ""
        if not iata or not tz:
            raise ValueError(f"Fila incompleta en {ref_path}: iata={row.iata!r}, timezone={row.timezone!r}")
        ZoneInfo(tz)
        mapping[iata] = tz
    return mapping


AIRPORT_TIMEZONES = load_airport_timezones()


def get_airport_timezone(iata: str, state: str | None = None) -> str | None:
    """Resuelve la zona IANA de un aeropuerto desde data/reference/airports.csv."""
    if pd.isna(iata):
        return None
    code = str(iata).strip().upper()
    return AIRPORT_TIMEZONES.get(code)


def validate_airport_timezones(
    df: pd.DataFrame,
    raise_on_missing: bool = True,
) -> dict[str, dict[str, int]]:
    """
    Comprueba cobertura de zonas horarias para Origin y Dest y registra filas sin zona.

    Returns:
        Diccionario {columna: {codigo_iata: num_filas}} para aeropuertos sin zona.
    """
    missing_counts: dict[str, dict[str, int]] = {}
    for airport_col in ("Origin", "Dest"):
        if airport_col not in df.columns:
            continue
        series = df[airport_col]
        valid_tz = series.map(lambda code: get_airport_timezone(code) is not None)
        missing_mask = ~valid_tz
        if missing_mask.any():
            counts = (
                series[missing_mask]
                .fillna("<NA>")
                .astype(str)
                .value_counts()
                .to_dict()
            )
            missing_counts[airport_col] = {str(k): int(v) for k, v in counts.items()}
            total_missing_rows = int(missing_mask.sum())
            log.warning(
                "Aeropuertos sin zona IANA en %s (%d filas): %s",
                airport_col,
                total_missing_rows,
                ", ".join(f"{k}={v}" for k, v in sorted(counts.items())),
            )

    if raise_on_missing and missing_counts:
        missing_codes = sorted({
            code for col_counts in missing_counts.values() for code in col_counts
        })
        raise ValueError(
            "Aeropuertos sin zona IANA: " + ", ".join(missing_codes)
        )
    return missing_counts


def _parse_hhmm(series: pd.Series) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Parsea y valida horas HHMM (0..2400 con minutos < 60 y 2400 exacto)."""
    hhmm = pd.to_numeric(series, errors="coerce")
    is_int = hhmm.notna() & np.isfinite(hhmm) & ((hhmm % 1) == 0)
    hours = pd.Series(pd.NA, index=series.index, dtype="Int64")
    minutes = pd.Series(pd.NA, index=series.index, dtype="Int64")
    hours.loc[is_int] = (hhmm.loc[is_int] // 100).astype("Int64")
    minutes.loc[is_int] = (hhmm.loc[is_int] % 100).astype("Int64")
    valid = (
        is_int
        & (hhmm >= 0)
        & (hhmm <= 2400)
        & (minutes < 60)
        & ~((hours == 24) & (minutes > 0))
    )
    hours = hours.where(valid, pd.NA)
    minutes = minutes.where(valid, pd.NA)
    return hours, minutes, valid.fillna(False)


def _localize_series_to_utc(
    local_dt: pd.Series,
    iata_col: pd.Series,
    valid_mask: pd.Series,
) -> pd.Series:
    """Localiza timestamps ingenuos por aeropuerto y los convierte a UTC."""
    utc = pd.Series(pd.NaT, index=local_dt.index, dtype="datetime64[ns, UTC]")
    if not valid_mask.any():
        return utc
    subset = iata_col[valid_mask]
    for iata, idx in subset.groupby(subset, sort=False).groups.items():
        tz = get_airport_timezone(iata)
        if tz is None:
            continue
        loc = local_dt.loc[idx].dt.tz_localize(
            tz, ambiguous=False, nonexistent="shift_forward"
        )
        utc.loc[idx] = loc.dt.tz_convert("UTC")
    return utc


def convert_crs_to_utc(
    df: pd.DataFrame,
    horizon_hours: int | float = PREDICTION_HORIZON_H,
    on_missing_timezone: str = "raise",
) -> pd.DataFrame:
    """
    Convierte CRSDepTime y CRSArrTime (hora local HHMM) a UTC conservando las
    columnas originales bajo el patrón campo_raw / campo_utc y calcula T_corte_utc.

    Args:
        df: DataFrame con columnas FlightDate, CRSDepTime, Origin (y opcionalmente CRSArrTime, Dest).
        horizon_hours: Horizonte de predicción en horas (por defecto config.PREDICTION_HORIZON_H).
        on_missing_timezone: 'raise' para lanzar ValueError o 'quarantine' para marcar filas sin zona.

    Returns:
        DataFrame con columnas *_raw, *_utc, T_corte_utc y auditoría de cuarentena temporal.
    """
    if on_missing_timezone not in {"raise", "quarantine"}:
        raise ValueError(f"on_missing_timezone inválido: {on_missing_timezone!r}")

    required = {"FlightDate", "CRSDepTime", "Origin"}
    missing_cols = sorted(required - set(df.columns))
    if missing_cols:
        raise ValueError("Faltan columnas requeridas: " + ", ".join(missing_cols))

    out = df.copy()
    out["CRSDep_raw"] = out["CRSDepTime"]

    missing_tz_counts = validate_airport_timezones(
        out, raise_on_missing=(on_missing_timezone == "raise")
    )

    flight_date = pd.to_datetime(out["FlightDate"], errors="coerce").dt.normalize()
    valid_date = flight_date.notna()

    dep_hours, dep_minutes, dep_hhmm_valid = _parse_hhmm(out["CRSDepTime"])
    origin_tz_valid = out["Origin"].map(lambda c: get_airport_timezone(c) is not None)
    dep_valid = valid_date & dep_hhmm_valid & origin_tz_valid

    dep_2400 = dep_valid & (dep_hours == 24)
    dep_base_date = flight_date + pd.to_timedelta(dep_2400.astype(int), unit="D")
    dep_hours_adj = dep_hours.where(~dep_2400, 0)
    dep_local = (
        dep_base_date
        + pd.to_timedelta(dep_hours_adj.astype("float64"), unit="h")
        + pd.to_timedelta(dep_minutes.astype("float64"), unit="m")
    )
    dep_utc = _localize_series_to_utc(dep_local, out["Origin"], dep_valid)

    out["CRSDep_utc"] = dep_utc
    out["T_corte_utc"] = dep_utc - pd.Timedelta(hours=horizon_hours)

    arr_hhmm_valid = pd.Series(True, index=out.index)
    dest_tz_valid = (
        out["Dest"].map(lambda c: get_airport_timezone(c) is not None)
        if "Dest" in out.columns
        else pd.Series(True, index=out.index)
    )
    arr_utc_ok = pd.Series(True, index=out.index)

    if "CRSArrTime" in out.columns:
        if "Dest" not in out.columns:
            raise ValueError("Falta columna 'Dest' para convertir CRSArrTime a UTC")
        out["CRSArr_raw"] = out["CRSArrTime"]
        arr_hours, arr_minutes, arr_hhmm_valid = _parse_hhmm(out["CRSArrTime"])
        arr_valid = valid_date & arr_hhmm_valid & dest_tz_valid

        arr_2400 = arr_valid & (arr_hours == 24)
        arr_base_date = flight_date + pd.to_timedelta(arr_2400.astype(int), unit="D")
        arr_hours_adj = arr_hours.where(~arr_2400, 0)
        arr_time_offset = (
            pd.to_timedelta(arr_hours_adj.astype("float64"), unit="h")
            + pd.to_timedelta(arr_minutes.astype("float64"), unit="m")
        )
        arr_local_same = arr_base_date + arr_time_offset
        arr_utc = _localize_series_to_utc(arr_local_same, out["Dest"], arr_valid)

        # Vuelos nocturnos que cruzan la medianoche local respecto a la salida UTC
        pair_valid = arr_valid & dep_utc.notna() & arr_utc.notna()
        overnight = pair_valid & (arr_utc <= dep_utc)
        if overnight.any():
            arr_local_next = (arr_base_date + pd.Timedelta(days=1)) + arr_time_offset
            arr_utc.loc[overnight] = _localize_series_to_utc(
                arr_local_next, out["Dest"], overnight
            ).loc[overnight]

        # Cruce hacia el este de la línea internacional de fecha (p. ej. GUM -> HNL)
        pair_valid = arr_valid & dep_utc.notna() & arr_utc.notna()
        dateline = pair_valid & ((arr_utc - dep_utc) >= pd.Timedelta(hours=24))
        if dateline.any():
            arr_local_prev = (arr_base_date - pd.Timedelta(days=1)) + arr_time_offset
            arr_utc.loc[dateline] = _localize_series_to_utc(
                arr_local_prev, out["Dest"], dateline
            ).loc[dateline]

        out["CRSArr_utc"] = arr_utc
        arr_utc_ok = arr_utc.notna()

    invalid_date = ~valid_date
    invalid_dep = valid_date & ~dep_hhmm_valid
    invalid_arr = valid_date & ~arr_hhmm_valid
    missing_tz = ~(origin_tz_valid & dest_tz_valid)
    invalid_utc = (~invalid_date & ~invalid_dep & ~invalid_arr & ~missing_tz) & (
        dep_utc.isna() | ~arr_utc_ok
    )

    quarantine = invalid_date | invalid_dep | invalid_arr | missing_tz | invalid_utc
    reason = pd.Series(pd.NA, index=out.index, dtype="object")
    reason.loc[invalid_utc] = "invalid_utc_conversion"
    reason.loc[missing_tz] = "missing_airport_timezone"
    reason.loc[invalid_arr] = "invalid_crs_arr_time"
    reason.loc[invalid_dep] = "invalid_crs_dep_time"
    reason.loc[invalid_date] = "invalid_flight_date"

    out["time_quarantine"] = quarantine
    out["time_quarantine_reason"] = reason

    missing_airports = sorted({
        code for col_counts in missing_tz_counts.values() for code in col_counts
    })
    audit = {
        "total_rows": int(len(out)),
        "valid_rows": int((~quarantine).sum()),
        "quarantined_rows": int(quarantine.sum()),
        "invalid_flight_date_rows": int(invalid_date.sum()),
        "invalid_dep_time_rows": int(invalid_dep.sum()),
        "invalid_arr_time_rows": int(invalid_arr.sum()),
        "missing_origin_tz_rows": int((~origin_tz_valid).sum()),
        "missing_dest_tz_rows": int((~dest_tz_valid).sum()),
        "invalid_utc_rows": int(invalid_utc.sum()),
        "missing_airports": missing_airports,
    }
    out.attrs["time_audit"] = audit

    if audit["quarantined_rows"] > 0:
        log.warning(
            "Cuarentena temporal P4: %d/%d filas inválidas o sin zona (%s)",
            audit["quarantined_rows"],
            audit["total_rows"],
            {k: v for k, v in audit.items() if k.endswith("_rows") and v > 0 and k not in {"total_rows", "valid_rows", "quarantined_rows"}},
        )
    else:
        log.info("Conversión UTC P4 completada: %d/%d filas válidas", audit["valid_rows"], audit["total_rows"])

    return out


def build_classification_label(df: pd.DataFrame) -> pd.DataFrame:
    """
    Construye las etiquetas binarias y multiclase operadas.

    Logica:
    - Binaria: 1 si ArrDelay >= 15; 0 si ArrDelay < 15; NA si el vuelo fue
      cancelado, desviado o no tiene ArrDelay (no hay llegada que etiquetar).
    - Los cancelados, desviados y sin ArrDelay quedan en cuarentena y no
      reciben delay_label.
    - Si hay retraso, la causa es la columna con mas minutos.
    - El desempate usa el orden Carrier, Weather, NAS, Security, LateAircraft.
    - Si el retraso no tiene causa positiva, queda en cuarentena para la
      multiclase (la binaria sigue valiendo 1).

    La auditoria (``attrs["label_audit"]``) comprueba que
    clases validas + desviados + sin ArrDelay + sin causa = vuelos operados.

    IMPORTANTE: Ejecutar ANTES de eliminar columnas de leakage,
    porque necesita ArrDelay, CarrierDelay, etc. para construir la etiqueta.

    Args:
        df: DataFrame con columnas de demora originales de BTS.

    Returns:
        DataFrame con 'binary_delay', 'is_delayed' (alias), 'cause_label',
        'delay_label', 'label_quarantine' y 'quarantine_reason'.
    """
    needed_cols = {"ArrDelay", "CarrierDelay",
                   "WeatherDelay", "NASDelay", "SecurityDelay", "LateAircraftDelay"}
    missing = sorted(needed_cols - set(df.columns))
    if missing:
        raise ValueError(f"Faltan columnas requeridas: {missing}")

    out = df.copy()
    cause_columns = [
        "CarrierDelay",
        "WeatherDelay",
        "NASDelay",
        "SecurityDelay",
        "LateAircraftDelay",
    ]
    caused = out[cause_columns].fillna(0).clip(lower=0)
    cause_max = caused.max(axis=1)
    dominant = caused.idxmax(axis=1).map({
        "CarrierDelay": "Delay_Carrier",
        "WeatherDelay": "Delay_Weather",
        "NASDelay": "Delay_NAS",
        "SecurityDelay": "Delay_Security",
        "LateAircraftDelay": "Delay_LateAircraft"
    })
    arr_delay = pd.to_numeric(out["ArrDelay"], errors="coerce")
    cancelled = (
        out["Cancelled"].fillna(0).astype(float).eq(1)
        if "Cancelled" in out.columns
        else pd.Series(False, index=out.index)
    )
    diverted = (
        out["Diverted"].fillna(0).astype(float).eq(1)
        if "Diverted" in out.columns
        else pd.Series(False, index=out.index)
    )
    no_arrival = cancelled | diverted | arr_delay.isna()
    missing_arr_delay = arr_delay.isna() & ~cancelled & ~diverted
    delayed = arr_delay.ge(15) & ~no_arrival
    ontime = arr_delay.lt(15) & ~no_arrival

    binary = pd.Series(pd.NA, index=out.index, dtype="Int8")
    binary.loc[delayed] = 1
    binary.loc[ontime] = 0
    out["binary_delay"] = binary
    out["is_delayed"] = binary.copy()

    missing_cause = delayed & cause_max.eq(0)
    quarantined = no_arrival | missing_cause

    out["cause_label"] = dominant.where(delayed & ~missing_cause)
    out["delay_label"] = pd.Series(pd.NA, index=out.index, dtype="object")
    out.loc[ontime, "delay_label"] = "OnTime"
    valid_delayed = delayed & ~missing_cause
    out.loc[valid_delayed, "delay_label"] = dominant[valid_delayed]
    out["label_quarantine"] = quarantined
    # Orden de menor a mayor prioridad: cancelado gana a desviado.
    out["quarantine_reason"] = pd.Series(pd.NA, index=out.index, dtype="object")
    out.loc[missing_cause, "quarantine_reason"] = "missing_delay_cause"
    out.loc[missing_arr_delay, "quarantine_reason"] = "missing_arr_delay"
    out.loc[diverted, "quarantine_reason"] = "diverted"
    out.loc[cancelled, "quarantine_reason"] = "cancelled"

    assert set(out.loc[~out["label_quarantine"], "delay_label"].dropna()) <= set(
        CLASSIFICATION_LABELS
    )

    operated = ~cancelled
    diverted_operated = diverted & ~cancelled
    class_counts = out.loc[~quarantined, "delay_label"].value_counts(dropna=False)
    reconciled_total = (
        int(class_counts.sum())
        + int(diverted_operated.sum())
        + int(missing_arr_delay.sum())
        + int(missing_cause.sum())
    )
    if reconciled_total != int(operated.sum()):
        raise AssertionError(
            "P5: clases + desviados + sin ArrDelay + sin causa "
            f"({reconciled_total}) != vuelos operados ({int(operated.sum())})"
        )
    cancellation_codes = {}
    if "CancellationCode" in out.columns:
        cancellation_codes = (
            out.loc[operated, "CancellationCode"]
            .dropna()
            .astype(str)
            .str.strip()
            .str.upper()
            .value_counts()
            .sort_index()
            .to_dict()
        )
    out.attrs["label_audit"] = {
        "total_rows": int(len(out)),
        "operated_rows": int(operated.sum()),
        "cancelled_rows": int(cancelled.sum()),
        "diverted_rows": int(diverted_operated.sum()),
        "missing_arr_delay_rows": int(missing_arr_delay.sum()),
        "missing_cause_rows": int(missing_cause.sum()),
        "quarantined_rows": int(quarantined.sum()),
        "valid_label_rows": int((~quarantined).sum()),
        "class_frequencies": {
            str(k): int(v) for k, v in class_counts.sort_index().items()
        },
        "operated_reconciled": True,
        "operated_cancellation_codes": cancellation_codes,
    }
    return out


def separate_cancelled_operated(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Separa vuelos cancelados (solo clasificacion) de operados (ambas tareas).

    No depende de AirTime (columna de fuga que la lista blanca descarta).
    Los desviados no van a ninguna de las dos salidas, pero se cuentan:
    ``df_operated.attrs["separation_audit"]`` registra cuantas filas hay en
    cada grupo y comprueba que operados + cancelados + desviados = total.

    Returns:
        (df_operated, df_cancelled)
    """
    if "Cancelled" not in df.columns:
        raise ValueError("Falta columna requerida: Cancelled")
    cancelled_mask = df["Cancelled"].fillna(0).astype(float) == 1
    diverted_mask = (
        (df["Diverted"].fillna(0).astype(float) == 1) & ~cancelled_mask
        if "Diverted" in df.columns
        else pd.Series(False, index=df.index)
    )
    operated_mask = ~cancelled_mask & ~diverted_mask

    audit = {
        "total_rows": int(len(df)),
        "operated_rows": int(operated_mask.sum()),
        "cancelled_rows": int(cancelled_mask.sum()),
        "diverted_rows": int(diverted_mask.sum()),
    }
    if audit["operated_rows"] + audit["cancelled_rows"] + audit["diverted_rows"] != audit["total_rows"]:
        raise AssertionError(f"Separacion P5 no cuadra: {audit}")
    if audit["diverted_rows"]:
        log.info("Separacion P5: %d desviados fuera de operados y cancelados", audit["diverted_rows"])

    operated = df[operated_mask].copy()
    cancelled = df[cancelled_mask].copy()
    operated.attrs["separation_audit"] = audit
    cancelled.attrs["separation_audit"] = audit
    return operated, cancelled


def temporal_join_weather(
    flights: pd.DataFrame,
    weather: pd.DataFrame,
    weather_time_col: str = "time",
    weather_station_col: str = "station",
    window_hours: int = 4,
    direction: str = "backward",
    flight_time_col: str = "T_corte_utc",
    suffix: str = "",
) -> pd.DataFrame:
    """
    Join temporal entre vuelos y datos meteorologicos usando pd.merge_asof.
    Para cada vuelo, busca la observacion meteorologica mas cercana
    dentro de la ventana temporal especificada.

    Args:
        flights: DataFrame con 'T_corte_utc' (o flight_time_col) y 'Origin'.
        weather: DataFrame con timestamp UTC y codigo de estacion.
        window_hours: tamano de la ventana de busqueda (default 4h = antes del vuelo).
        direction: 'backward' (solo datos previos al vuelo).

    Returns:
        DataFrame de vuelos enriquecido con columnas meteorologicas.
    """
    left = flights.dropna(subset=[flight_time_col]).copy()
    right = weather.copy()

    left[flight_time_col] = left[flight_time_col].astype("datetime64[ns, UTC]")
    right[weather_time_col] = right[weather_time_col].astype("datetime64[ns, UTC]")
    left = left.sort_values(flight_time_col)
    right = right.sort_values(weather_time_col)
    if suffix:
        right = right.rename(columns={c: f"{c}{suffix}" for c in right.columns
                                      if c not in (weather_time_col, weather_station_col)})

    merged = pd.merge_asof(
        left, right,
        left_on=flight_time_col,
        right_on=weather_time_col,
        left_by="Origin",
        right_by=weather_station_col,
        direction=direction,
        tolerance=pd.Timedelta(hours=window_hours)
    )
    return merged.drop(columns=[weather_time_col], errors="ignore")


SNOW_CM_TO_MM = 10 / 7  # Open-Meteo: 7 cm de nieve equivalen a 10 mm de agua


def reconstruct_rain(forecast: pd.DataFrame, suffix: str = FORECAST_SUFFIX) -> pd.DataFrame:
    """
    Rellena el hueco de rain_previous_day1 (H1: vacia hasta el 6-dic-2024).

    En las horas con dato se cumple rain = precipitation - showers - snowfall * 10/7
    (residuo < 0,01 mm). Las tres estan completas, asi que la lluvia del hueco se
    reconstruye con esa identidad, no se imputa. Los valores negativos por
    redondeo se llevan a 0. rain_reconstructed marca las horas reconstruidas.
    """
    rain, precip = f"rain{suffix}", f"precipitation{suffix}"
    showers, snow = f"showers{suffix}", f"snowfall{suffix}"
    missing = sorted({rain, precip, showers, snow} - set(forecast.columns))
    if missing:
        raise ValueError("Faltan columnas requeridas: " + ", ".join(missing))

    out = forecast.copy()
    rebuilt = (out[precip] - out[showers] - out[snow] * SNOW_CM_TO_MM).clip(lower=0).round(2)
    gap = out[rain].isna() & rebuilt.notna()
    out["rain_reconstructed"] = gap.astype(int)
    out.loc[gap, rain] = rebuilt[gap]
    log.info("P8: rain%s reconstruida en %d de %d horas", suffix, int(gap.sum()), len(out))
    return out


def _nearest_hour(times: pd.Series) -> pd.Series:
    """Hora en punto mas cercana; las y media van a la hora siguiente."""
    return (pd.to_datetime(times, utc=True, errors="coerce") + pd.Timedelta(minutes=30)).dt.floor("h")


def join_forecast(
    flights: pd.DataFrame,
    forecast: pd.DataFrame,
    columns: list[str] | None = None,
    lead_hours: float = FORECAST_LEAD_H,
    horizon_hours: float = PREDICTION_HORIZON_H,
) -> pd.DataFrame:
    """
    Cruza el pronostico archivado de Open-Meteo con cada vuelo (P8).

    - Origen, a la hora de salida programada (CRSDep_utc): columnas *_origin.
    - Destino, a la hora de llegada programada (CRSArr_utc): columnas *_dest.

    Cada hora se redondea a la hora en punto mas cercana. Las variables
    instantaneas son las de esa hora; las de precipitacion son la suma de la
    hora anterior.

    Sin fuga: el valor _previous_day1 de la hora H se predijo lead_hours antes
    de H, y debe ser anterior a T_corte = salida - horizon_hours. En origen se
    cumple siempre que lead_hours supere a horizon_hours (+ 30 min del
    redondeo), y la funcion lo exige. En destino depende de la duracion: si
    llegada - lead_hours >= T_corte (vuelos programados de mas de ~20 h, que
    en BTS son errores de horario), ese lado queda en NaN y se cuenta en
    out.attrs["forecast_after_cutoff"].

    Args:
        flights: vuelos con Origin, Dest, CRSDep_utc y CRSArr_utc.
        forecast: salida de src.data.load.load_open_meteo (airport, timestamp_utc).
        columns: variables a cruzar. Por defecto, las que terminan en
            _previous_day1. El viento a 250 hPa del mismo dia queda fuera
            mientras D4 siga abierta.

    Returns:
        flights con las columnas cruzadas. Un aeropuerto sin pronostico (fuera
        de los 20 hubs, H5) o una hora fuera del periodo dejan NaN; no se
        borra ninguna fila.
    """
    if lead_hours <= horizon_hours + 0.5:
        raise ValueError(
            f"La corrida ({lead_hours} h antes) no es anterior al corte ({horizon_hours} h antes "
            "de la salida): el pronostico seria fuga."
        )
    required = {"Origin", "Dest", "CRSDep_utc", "CRSArr_utc"}
    missing = sorted(required - set(flights.columns))
    missing += sorted({"airport", "timestamp_utc"} - set(forecast.columns))
    if missing:
        raise ValueError("Faltan columnas requeridas: " + ", ".join(missing))
    if columns is None:
        columns = [c for c in forecast.columns if c.endswith(FORECAST_SUFFIX)]
    if forecast.duplicated(["airport", "timestamp_utc"]).any():
        raise ValueError("El pronostico tiene horas repetidas por aeropuerto")

    table = forecast[["airport", "timestamp_utc", *columns]].copy()
    table["timestamp_utc"] = pd.to_datetime(table["timestamp_utc"], utc=True)
    table = table.set_index(["airport", "timestamp_utc"])

    out = flights.copy()
    cutoff = (pd.to_datetime(out["CRSDep_utc"], utc=True, errors="coerce")
              - pd.Timedelta(hours=horizon_hours)).to_numpy()
    after_cutoff = {}
    for side, airport_col, time_col in (("origin", "Origin", "CRSDep_utc"),
                                        ("dest", "Dest", "CRSArr_utc")):
        valid = _nearest_hour(out[time_col])
        key = pd.MultiIndex.from_arrays(
            [out[airport_col].to_numpy(), valid],
            names=["airport", "timestamp_utc"],
        )
        values = table.reindex(key)
        values.columns = [f"{c}_{side}" for c in columns]
        values.index = out.index
        late = (valid - pd.Timedelta(hours=lead_hours)).to_numpy() >= cutoff
        late &= values.notna().any(axis=1).to_numpy()
        values.loc[late] = np.nan
        after_cutoff[side] = int(late.sum())
        out = pd.concat([out, values], axis=1)
        log.info("P8: pronostico en %s para %d de %d vuelos (%d anulados por corrida tras el corte)",
                 side, int(values.notna().any(axis=1).sum()), len(out), after_cutoff[side])
    out.attrs["forecast_after_cutoff"] = after_cutoff
    return out


def split_temporal(
    df: pd.DataFrame,
    date_col: str = "FlightDate",
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Separacion cronologica train/val/test.
    Fechas definidas en config.py:
        Train: ene-ago 2024, Val: sep-oct 2024, Test: nov-dic 2024

    Returns:
        (train, val, test)
    """
    d = pd.to_datetime(df[date_col])
    train = df[d <= pd.Timestamp(TRAIN_END)]
    val = df[(d >= pd.Timestamp(VAL_START)) & (d <= pd.Timestamp(VAL_END))]
    test = df[d >= pd.Timestamp(TEST_START)]
    return train.copy(), val.copy(), test.copy()


def save_splits(train: pd.DataFrame, val: pd.DataFrame, test: pd.DataFrame) -> None:
    """Guarda los splits en parquet dentro de data/processed/splits/."""
    SPLITS_DIR.mkdir(parents=True, exist_ok=True)
    for name, part in [("train", train), ("val", val), ("test", test)]:
        part.to_parquet(SPLITS_DIR / f"{name}.parquet", index=False)
