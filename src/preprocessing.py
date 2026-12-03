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
    CAUSE_MERGES,
    CEILING_COVERS,
    CEILING_UNLIMITED_FT,
    CLASSIFICATION_LABELS,
    METAR_CONTINUOUS,
    METAR_DERIVED,
    METAR_TOLERANCE_H,
    METAR_WX_GROUPS,
    SKY_COVER_ORDINAL,
    SKNT_MAX_WITHOUT_WX,
    VSBY_MAX_SM,
    FORECAST_LEAD_H,
    FORECAST_SUFFIX,
    PREDICTION_HORIZON_H,
    FINAL_TRAIN_END,
    SPLIT_GAP_DAYS,
    TEST_END,
    TEST_START,
    TRAIN_START,
    VALIDATION_MONTHS,
    WMO_WEATHER_GROUPS,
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
    - Despues del desempate, CAUSE_MERGES fusiona las clases raras (D18):
      Security pasa a Carrier. cause_label y delay_label llevan la clase del
      modelo; cause_label_original, la causa dominante sin fusionar, para
      auditarla. Ninguna de las tres entra en X.

    La auditoria (``attrs["label_audit"]``) comprueba que
    clases validas + desviados + sin ArrDelay + sin causa = vuelos operados.

    IMPORTANTE: Ejecutar ANTES de eliminar columnas de leakage,
    porque necesita ArrDelay, CarrierDelay, etc. para construir la etiqueta.

    Args:
        df: DataFrame con columnas de demora originales de BTS.

    Returns:
        DataFrame con 'binary_delay', 'is_delayed' (alias), 'cause_label',
        'cause_label_original', 'delay_label', 'label_quarantine' y
        'quarantine_reason'.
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
    dominant_original = caused.idxmax(axis=1).map({
        "CarrierDelay": "Delay_Carrier",
        "WeatherDelay": "Delay_Weather",
        "NASDelay": "Delay_NAS",
        "SecurityDelay": "Delay_Security",
        "LateAircraftDelay": "Delay_LateAircraft"
    })
    dominant = dominant_original.replace(CAUSE_MERGES)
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
    out["cause_label_original"] = dominant_original.where(delayed & ~missing_cause)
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
        # D18: cuantos vuelos validos cambian de clase al fusionar.
        "merged_rows": {
            f"{src}->{dst}": int((out.loc[~quarantined, "cause_label_original"] == src).sum())
            for src, dst in CAUSE_MERGES.items()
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


def prepare_metar(iem: pd.DataFrame) -> pd.DataFrame:
    """
    De los METAR de IEM (src.data.load.load_iem) a las variables de P9, por reporte.

    - Continuas (METAR_CONTINUOUS): tal cual, con vsby recortada a 10 millas.
      «M» ya es NA; la traza de p01i vale 0,0001 (D3).
    - gust: si no se informa, el viento sostenido sknt. En el METAR la racha
      solo aparece cuando la hay (H2); imputarla con la media inventaria rachas.
    - gust_excess = gust - sknt (D20): 0 sin racha informada; aisla la racha.
    - ceiling_ft: altura de la capa mas baja BKN, OVC o VV. Sin ninguna,
      CEILING_UNLIMITED_FT (techo ilimitado), y nunca mas que eso.
    - has_ceiling (D20): 1 si hay alguna capa BKN, OVC o VV, 0 si no. Separa
      «no hay techo» de una altura real, que el tope de ceiling_ft confunde.
    - sky_cover: ordinal CLR/FEW/SCT/BKN/OVC/VV = 0..5, el maximo de las 4 capas.
    - wx_*: 1 si wxcodes contiene algun codigo del grupo (METAR_WX_GROUPS). Un
      wxcodes vacio significa que no hubo fenomeno (H2): 0, no NA.
    Sin informe de cielo (skyc1 vacio), ceiling_ft, has_ceiling y sky_cover quedan en NA.
    - Viento imposible (D27, H23): sknt pasa a NA si la racha informada es menor
      que el viento sostenido, o si sknt supera SKNT_MAX_WITHOUT_WX sin ningun
      fenomeno en wxcodes. Se hace antes de rellenar gust, asi que la racha no
      hereda el valor erroneo: si se informo, se conserva; si no, queda en NA, y
      gust_excess tambien. join_metar() marca sknt_metar_*_was_missing = 1.
    - Duplicados (A06, H19): si una estacion tiene dos reportes en el mismo
      minuto, se conserva el que tiene mas campos informados; con empate, el
      primero del CSV. join_metar() usa merge_asof, que con dos filas a la misma
      hora toma la ultima, y podia quedarse con la copia incompleta. El numero
      de reportes quitados queda en out.attrs["metar_duplicates_dropped"].

    Returns:
        station, metar_time y las columnas de METAR_CONTINUOUS + METAR_DERIVED,
        con un solo reporte por (station, metar_time).
    """
    layers = range(1, 5)
    required = {"station", "time", "gust", "wxcodes", *METAR_CONTINUOUS,
                *[f"skyc{i}" for i in layers], *[f"skyl{i}" for i in layers]}
    missing = sorted(required - set(iem.columns))
    if missing:
        raise ValueError("Faltan columnas requeridas: " + ", ".join(missing))

    out = pd.DataFrame({
        "station": iem["station"].to_numpy(),
        "metar_time": pd.to_datetime(iem["time"], utc=True).to_numpy(),
    })
    out["metar_time"] = pd.to_datetime(out["metar_time"], utc=True)
    for col in METAR_CONTINUOUS:
        out[col] = pd.to_numeric(iem[col], errors="coerce").to_numpy(dtype="float64")
    vsby_clipped = int((out["vsby"] > VSBY_MAX_SM).sum())
    out["vsby"] = out["vsby"].clip(upper=VSBY_MAX_SM)

    gust = pd.to_numeric(iem["gust"], errors="coerce").to_numpy(dtype="float64")
    sknt = out["sknt"].to_numpy()
    no_wx = iem["wxcodes"].astype("string").str.strip().fillna("").eq("").to_numpy()
    with np.errstate(invalid="ignore"):
        impossible_wind = (gust < sknt) | ((sknt > SKNT_MAX_WITHOUT_WX) & no_wx)
    sknt_implausible = int(impossible_wind.sum())
    out.loc[impossible_wind, "sknt"] = np.nan
    gust_from_sknt = int((np.isnan(gust) & out["sknt"].notna().to_numpy()).sum())
    out["gust"] = np.where(np.isnan(gust), out["sknt"], gust)
    out["gust_excess"] = out["gust"] - out["sknt"]

    covers = [iem[f"skyc{i}"].astype("string").str.strip() for i in layers]
    heights = [pd.to_numeric(iem[f"skyl{i}"], errors="coerce").to_numpy(dtype="float64") for i in layers]
    ordinal = np.column_stack([c.map(SKY_COVER_ORDINAL).astype("float64").to_numpy() for c in covers])
    reported = ~np.isnan(ordinal).all(axis=1)
    out["sky_cover"] = np.where(reported, np.nanmax(np.where(np.isnan(ordinal), -1, ordinal), axis=1), np.nan)
    ceiling_layers = np.column_stack([
        np.where(c.isin(CEILING_COVERS).fillna(False).to_numpy(), h, np.nan) for c, h in zip(covers, heights)
    ])
    has_ceiling = ~np.isnan(ceiling_layers).all(axis=1)
    lowest = np.nanmin(np.where(has_ceiling[:, None], ceiling_layers, np.inf), axis=1)
    ceiling = np.where(has_ceiling, np.minimum(lowest, CEILING_UNLIMITED_FT), CEILING_UNLIMITED_FT)
    ceiling_capped = int((reported & has_ceiling & (lowest > CEILING_UNLIMITED_FT)).sum())
    out["ceiling_ft"] = np.where(reported, ceiling, np.nan)
    out["has_ceiling"] = np.where(reported, has_ceiling.astype("float64"), np.nan)

    wx = iem["wxcodes"].astype("string").fillna("")
    for group, codes in METAR_WX_GROUPS.items():
        out[f"wx_{group}"] = wx.str.contains("|".join(codes), regex=True).astype("int64").to_numpy()

    completeness = iem[sorted(required - {"station", "time"})].notna().sum(axis=1).to_numpy()
    out = out.assign(_completeness=completeness).sort_values(
        ["metar_time", "station", "_completeness"], ascending=[True, True, False], kind="stable")
    duplicated = out.duplicated(["station", "metar_time"])
    out = out.loc[~duplicated].drop(columns="_completeness").reset_index(drop=True)
    out.attrs["metar_duplicates_dropped"] = int(duplicated.sum())
    # Para el registro de transformaciones (P14, A07); cuentan reportes de IEM, antes de deduplicar.
    out.attrs["metar_transformations"] = {"vsby_clipped": vsby_clipped, "ceiling_capped": ceiling_capped,
                                          "gust_from_sknt": gust_from_sknt,
                                          "sknt_implausible": sknt_implausible}
    return out


def join_metar(
    flights: pd.DataFrame,
    metar: pd.DataFrame,
    tolerance_hours: float = METAR_TOLERANCE_H,
    cutoff_col: str = "T_corte_utc",
) -> pd.DataFrame:
    """
    Cruza el clima observado (P9) con cada vuelo, en origen y en destino.

    Para cada lado toma el ultimo METAR de su aeropuerto estrictamente anterior
    a T_corte (no el de la hora de llegada: a las T-4 h todavia no existe),
    como mucho tolerance_hours antes. Columnas {variable}_metar_{lado} (D10):
    - continuas, cada una con {variable}_metar_{lado}_was_missing (1 si no hay
      valor, tambien cuando no hay reporte en la tolerancia);
    - las derivadas de METAR_DERIVED: gust, gust_excess, ceiling_ft,
      has_ceiling, sky_cover y wx_* (NA si no hay reporte);
    - metar_age_min_{lado}: minutos entre el reporte y T_corte.

    Hecho cuando de P9: falla si algun reporte usado no es anterior a T_corte.
    No borra filas: un vuelo sin T_corte, o de un aeropuerto sin IEM (fuera de
    los 20 hubs, H5), queda sin clima observado. out.attrs["metar_coverage"]
    cuenta cuantos vuelos tienen reporte en cada lado.
    """
    required = {"Origin", "Dest", cutoff_col}
    missing = sorted(required - set(flights.columns))
    missing += sorted({"station", "metar_time", *METAR_CONTINUOUS, *METAR_DERIVED} - set(metar.columns))
    if missing:
        raise ValueError("Faltan columnas requeridas: " + ", ".join(missing))

    values = [*METAR_CONTINUOUS, *METAR_DERIVED]
    right = metar[["station", "metar_time", *values]].copy()
    right["metar_time"] = pd.to_datetime(right["metar_time"], utc=True).astype("datetime64[ns, UTC]")
    right["station"] = right["station"].astype(str)
    right = right.sort_values("metar_time", kind="stable")

    cutoff = pd.to_datetime(flights[cutoff_col], utc=True, errors="coerce").astype("datetime64[ns, UTC]")
    has_cutoff = cutoff.notna().to_numpy()
    out = flights.copy()
    coverage = {}
    for side, airport_col in (("origin", "Origin"), ("dest", "Dest")):
        left = pd.DataFrame({
            "_pos": np.arange(len(flights))[has_cutoff],
            "station": flights[airport_col].astype(str).to_numpy()[has_cutoff],
            "_cut": cutoff.to_numpy()[has_cutoff],
        })
        left["_cut"] = pd.to_datetime(left["_cut"], utc=True).astype("datetime64[ns, UTC]")
        left = left.sort_values("_cut", kind="stable")
        merged = pd.merge_asof(
            left, right, left_on="_cut", right_on="metar_time", by="station",
            direction="backward", allow_exact_matches=False,
            tolerance=pd.Timedelta(hours=tolerance_hours),
        )
        late = merged["metar_time"].notna() & (merged["metar_time"] >= merged["_cut"])
        if late.any():
            raise AssertionError(f"P9: {int(late.sum())} reportes usados no son anteriores a T_corte")
        merged = merged.set_index("_pos").reindex(np.arange(len(flights)))

        block = {}
        for col in METAR_CONTINUOUS:
            block[f"{col}_metar_{side}"] = merged[col].to_numpy()
            block[f"{col}_metar_{side}_was_missing"] = merged[col].isna().astype("int64").to_numpy()
        for col in METAR_DERIVED:
            block[f"{col}_metar_{side}"] = merged[col].to_numpy()
        block[f"metar_age_min_{side}"] = (
            (merged["_cut"] - merged["metar_time"]) / pd.Timedelta(minutes=1)
        ).to_numpy()
        out = pd.concat([out, pd.DataFrame(block, index=out.index)], axis=1)
        coverage[side] = int(merged["metar_time"].notna().sum())
        log.info("P9: METAR en %s para %d de %d vuelos", side, coverage[side], len(out))
    out.attrs["metar_coverage"] = coverage
    return out


SNOW_CM_TO_MM = 10 / 7  # Open-Meteo: 7 cm de nieve equivalen a 10 mm de agua


def reconstruct_rain(forecast: pd.DataFrame, suffix: str = FORECAST_SUFFIX) -> pd.DataFrame:
    """
    Rellena el hueco de rain_previous_day1 (H1: vacia hasta el 6-dic-2024).

    En las horas con dato se cumple rain = precipitation - showers - snowfall * 10/7
    (residuo < 0,01 mm). Las tres estan completas, asi que la lluvia del hueco se
    reconstruye con esa identidad, no se imputa. Los valores negativos por
    redondeo se llevan a 0. rain_reconstructed marca las horas reconstruidas.

    Es idempotente (Playbook §5.3): aplicada dos veces da la misma tabla. Si la
    entrada ya trae rain_reconstructed, esas horas siguen marcadas.
    """
    rain, precip = f"rain{suffix}", f"precipitation{suffix}"
    showers, snow = f"showers{suffix}", f"snowfall{suffix}"
    missing = sorted({rain, precip, showers, snow} - set(forecast.columns))
    if missing:
        raise ValueError("Faltan columnas requeridas: " + ", ".join(missing))

    out = forecast.copy()
    rebuilt = (out[precip] - out[showers] - out[snow] * SNOW_CM_TO_MM).clip(lower=0).round(2)
    gap = out[rain].isna() & rebuilt.notna()
    before = out["rain_reconstructed"].fillna(0).astype(bool) if "rain_reconstructed" in out.columns else False
    out["rain_reconstructed"] = (gap | before).astype(int)
    out.loc[gap, rain] = rebuilt[gap]
    log.info("P8: rain%s reconstruida en %d de %d horas", suffix, int(gap.sum()), len(out))
    return out


_WMO_GROUP_OF_CODE = {code: group for group, codes in WMO_WEATHER_GROUPS.items() for code in codes}


def weather_group(codes: pd.Series) -> pd.Series:
    """
    Grupo WMO de cada weather_code de Open-Meteo (D19): despejado_nubes, niebla,
    llovizna, engelante, lluvia, nieve o tormenta (WMO_WEATHER_GROUPS).

    Agrupa por significado, no por frecuencia: es una regla fija que no aprende
    de los datos, asi que puede ir antes de la particion. Un vacio queda NaN (el
    pipeline lo codifica como «sin_dato»). Un codigo que no esta en la tabla
    hace fallar la funcion: o la fuente cambio o el dato esta mal.
    """
    numeric = pd.to_numeric(codes, errors="coerce")
    present = numeric.notna()
    whole = numeric[present].round()
    unknown = sorted(set(numeric[present][(whole != numeric[present]) | ~whole.isin(list(_WMO_GROUP_OF_CODE))]))
    if unknown:
        raise ValueError(f"weather_code fuera de la tabla WMO de D19: {unknown}")
    out = pd.Series(np.nan, index=codes.index, dtype="object")
    out[present] = whole.astype(int).map(_WMO_GROUP_OF_CODE)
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
            _previous_day1. El viento a 250 hPa del mismo dia queda fuera:
            es posterior a T_corte (D16).

    Si se cruza weather_code, añade ademas weather_group{suffix}_{lado} (D19).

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
        code_col = f"weather_code{FORECAST_SUFFIX}_{side}"
        if code_col in values.columns:   # D19: el grupo va a X; el codigo, solo a auditoria
            values[f"weather_group{FORECAST_SUFFIX}_{side}"] = weather_group(values[code_col])
        after_cutoff[side] = int(late.sum())
        out = pd.concat([out, values], axis=1)
        log.info("P8: pronostico en %s para %d de %d vuelos (%d anulados por corrida tras el corte)",
                 side, int(values.notna().any(axis=1).sum()), len(out), after_cutoff[side])
    out.attrs["forecast_after_cutoff"] = after_cutoff
    return out


def temporal_folds() -> pd.DataFrame:
    """
    Fechas de la particion de P12 (PLAN §6.2, D13), derivadas de config.py.

    Cuatro cortes que crecen: todos entrenan desde TRAIN_START hasta el dia
    anterior a la pausa, y validan un mes completo (VALIDATION_MONTHS). Despues,
    el modelo final entrena de TRAIN_START a FINAL_TRAIN_END y el test va de
    TEST_START a TEST_END, tras otra pausa. Comprueba que nada se solape.

    Returns:
        Una fila por conjunto: corte, train_start, train_end, eval_start,
        eval_end y uso ("validacion" o "test"). Fechas inclusivas, en dia local
        de salida (FlightDate).
    """
    gap = pd.Timedelta(days=SPLIT_GAP_DAYS)
    start = pd.Timestamp(TRAIN_START)
    rows = []
    for i, month in enumerate(VALIDATION_MONTHS, start=1):
        period = pd.Period(month, freq="M")
        val_start, val_end = period.start_time.normalize(), period.end_time.normalize()
        rows.append({"corte": f"corte_{i}", "train_start": start, "train_end": val_start - gap - pd.Timedelta(days=1),
                     "eval_start": val_start, "eval_end": val_end, "uso": "validacion"})
    rows.append({"corte": "final", "train_start": start, "train_end": pd.Timestamp(FINAL_TRAIN_END),
                 "eval_start": pd.Timestamp(TEST_START), "eval_end": pd.Timestamp(TEST_END), "uso": "test"})
    folds = pd.DataFrame(rows)

    last_val = folds.loc[folds["uso"] == "validacion", "eval_end"].max()
    problems = []
    if (folds["train_end"] >= folds["eval_start"] - gap).any():
        problems.append("algun entrenamiento no deja la pausa antes de su evaluacion")
    if not folds.loc[folds["uso"] == "validacion", "eval_start"].is_monotonic_increasing:
        problems.append("los meses de validacion no estan en orden")
    if pd.Timestamp(TEST_START) <= last_val:
        problems.append("el test empieza antes de que termine la ultima validacion")
    if pd.Timestamp(FINAL_TRAIN_END) >= pd.Timestamp(TEST_START) - gap:
        problems.append("el modelo final no deja la pausa antes del test")
    if problems:
        raise ValueError("Particion P12 invalida: " + "; ".join(problems))
    return folds


def split_fold(df: pd.DataFrame, corte: str, date_col: str = "FlightDate") -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    (entrenamiento, evaluacion) de un corte de temporal_folds(): "corte_1" a
    "corte_4" evaluan en validacion; "final" evalua en test. Los dias de pausa
    no estan en ninguno de los dos.
    """
    folds = temporal_folds().set_index("corte")
    if corte not in folds.index:
        raise ValueError(f"Corte desconocido: {corte}; existen {list(folds.index)}")
    f = folds.loc[corte]
    d = pd.to_datetime(df[date_col]).dt.normalize()
    train = df[d.between(f["train_start"], f["train_end"])]
    evaluation = df[d.between(f["eval_start"], f["eval_end"])]
    return train.copy(), evaluation.copy()


def cv_splits(dates: pd.Series) -> list[tuple[np.ndarray, np.ndarray]]:
    """
    Los cuatro cortes de validacion como indices posicionales, para el cv= de
    GridSearchCV / cross_validate. dates es FlightDate de las filas de X en el
    mismo orden. El test no aparece: queda fuera de toda busqueda.
    """
    d = pd.to_datetime(pd.Series(dates).reset_index(drop=True)).dt.normalize()
    out = []
    for _, f in temporal_folds().query("uso == 'validacion'").iterrows():
        train = np.flatnonzero(d.between(f["train_start"], f["train_end"]).to_numpy())
        val = np.flatnonzero(d.between(f["eval_start"], f["eval_end"]).to_numpy())
        out.append((train, val))
    return out
