"""
La cadena de preparación completa (P4–P10) para un mes: de BTS y el clima a
una tabla con claves, etiquetas y las variables de X.

Orden, el del PLAN §6.1:
  1. BTS del mes con todos los orígenes (hubs=None) y los bordes de los meses
     vecinos: la cola del anterior para P6 y los bordes de los dos para P7.
  2. Horas UTC y T_corte (P4); los vuelos sin zona, sin clave completa (H30) y
     los de duración programada imposible (≤ 0 o > 19,5 h, A09), van a
     cuarentena y se cuentan. Así no
     entran tampoco en la ventana de P6 ni en el conteo de P7.
  3. Etiquetas (P5), antes de quitar nada.
  4. Retrasos recientes (P6) y congestión programada (P7) sobre el dataset sin
     filtrar; después se quedan los vuelos que salen de hubs (D5).
  5. Fuera cancelados y desviados, contados (P5).
  6. Pronóstico (P8) y METAR (P9) en origen y destino; calendario, ruta y tamaño (P10).
  7. Se conservan las claves, las etiquetas y X = select_features() (P2, D10).
  8. Los vuelos con label_quarantine (retraso sin causa, sin ArrDelay) salen a la
     tabla de cuarentena, con su clave y su motivo (D22): no van a splits/.

Cada paso que quita filas deja su cuenta en el diccionario de conteos, que P14
lleva al registro y al informe de calidad. La clave de un vuelo es FLIGHT_KEY
(con OriginAirportID), y viaja en los Parquet y en la cuarentena.

Lectura de lo congelado (P14): load_frozen() lee los Parquet de un conjunto y
load_fold() da directamente (entrenamiento, evaluación) de un corte de P12.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import pandas as pd

sys.path.append(str(Path(__file__).resolve().parent.parent))
from config import (CORE_HUBS, DATA_DIR, DEV_SPLIT, EDA_END, FEATURE_SIDES, FLIGHT_KEY, FORECAST_SUFFIX,
                    IMPOSSIBLE_DURATION_H,
                    PREDICTION_HORIZON_H, RECENT_DELAY_WINDOW_H, SPLITS_DIR, TEST_END, TEST_SPLIT, TEST_START,
                    TRAIN_START)
from src.data.load import load_bts, select_features
from src.feature_engineering import add_scheduled_congestion, apply_all_features, recent_delays
from src.preprocessing import (build_classification_label, convert_crs_to_utc, join_forecast, join_metar,
                               separate_cancelled_operated, split_fold, temporal_folds)

log = logging.getLogger(__name__)

BTS_COLUMNS = [
    "FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline", "Origin", "OriginAirportID",
    "Dest", "DestAirportID", "CRSDepTime", "CRSArrTime", "CRSElapsedTime", "Distance", "ArrDelay",
    "Cancelled", "Diverted", "CarrierDelay", "WeatherDelay", "NASDelay", "SecurityDelay", "LateAircraftDelay",
]
# Clave de negocio primero; después lo que identifica el vuelo para leerlo y cruzarlo.
KEY_COLUMNS = [*FLIGHT_KEY, "Origin", "Dest", "DestAirportID", "CRSDep_utc", "CRSArr_utc", "T_corte_utc"]
LABEL_COLUMNS = ["binary_delay", "delay_label", "cause_label", "cause_label_original", "ArrDelay"]
# Columnas que viajan en los Parquet para auditar, nunca en X: el weather_code
# crudo, del que sale weather_group (D19), para poder rehacer H26 y comprobar el grupo.
AUDIT_COLUMNS = [f"weather_code{FORECAST_SUFFIX}_{side}" for side in FEATURE_SIDES]
# Una fila por vuelo retirado: clave, mes, conjunto (lo pone freeze), paso y motivo.
QUARANTINE_COLUMNS = [*FLIGHT_KEY, "Origin", "Dest", "CRSDepTime", "paso", "motivo"]


def key_conflicts(frame: pd.DataFrame) -> int:
    """Filas que comparten FLIGHT_KEY con otra fila (conflictos de clave, Playbook §3.3)."""
    return int(frame.duplicated(FLIGHT_KEY, keep=False).sum())


def _quarantine_rows(frame: pd.DataFrame, paso: str, motivo: pd.Series | str) -> pd.DataFrame:
    out = frame.reindex(columns=[*FLIGHT_KEY, "Origin", "Dest", "CRSDepTime"]).copy()
    out["paso"], out["motivo"] = paso, motivo
    return out.reset_index(drop=True)[QUARANTINE_COLUMNS]
# Bordes de los meses vecinos: P7 necesita las horas UTC que comparten dos archivos
# de BTS (hasta 36 h), y P6 la cola del mes anterior (corte - ventana - un dia).
BORDER = pd.Timedelta(hours=36)
P6_LOOKBACK = pd.Timedelta(hours=PREDICTION_HORIZON_H + RECENT_DELAY_WINDOW_H + 24)


def impossible_duration(timed: pd.DataFrame, max_hours: float = IMPOSSIBLE_DURATION_H) -> pd.Series:
    """
    Motivo de cuarentena por duración programada imposible (A09, H9), o NA si es válida.

    - "duracion_no_positiva": CRSArr_utc <= CRSDep_utc, o CRSElapsedTime <= 0.
    - "duracion_mayor_{max_hours}h": CRSArr_utc − CRSDep_utc > max_hours.
    Son errores de horario de BTS. Un vuelo sin horas UTC no se evalúa aquí: ya
    está en la cuarentena horaria.
    """
    duration_h = (timed["CRSArr_utc"] - timed["CRSDep_utc"]).dt.total_seconds() / 3600
    elapsed = pd.to_numeric(timed["CRSElapsedTime"], errors="coerce") if "CRSElapsedTime" in timed else None
    non_positive = duration_h.le(0)
    if elapsed is not None:
        non_positive |= elapsed.le(0)
    too_long = duration_h.gt(max_hours)
    reason = pd.Series(pd.NA, index=timed.index, dtype="object")
    reason[too_long] = f"duracion_mayor_{max_hours:g}h"
    reason[non_positive] = "duracion_no_positiva"
    return reason


def load_month(month: str, raiz: Path = DATA_DIR) -> tuple[pd.DataFrame, dict, pd.DataFrame]:
    """
    BTS de un mes, todos los orígenes, con horas UTC (P4).

    Salen a la cuarentena, con clave y motivo, los vuelos sin hora UTC válida
    (paso «P4 hora UTC») y los de duración programada imposible («P4 duración»).

    Returns:
        (vuelos con hora UTC, conteos, cuarentena de P4 con clave y motivo).
    """
    raw = load_bts(start=month, end=month, hubs=None, columns=BTS_COLUMNS, raiz=raiz)
    timed = convert_crs_to_utc(raw, on_missing_timezone="quarantine")
    return _split_p4_quarantine(timed, len(raw))


def _split_p4_quarantine(timed: pd.DataFrame, read: int) -> tuple[pd.DataFrame, dict, pd.DataFrame]:
    """Separa las dos cuarentenas de P4 de los vuelos válidos y las cuenta por separado."""
    bad_time = timed["time_quarantine"].fillna(False).astype(bool)
    # H30: BTS trae algún vuelo sin parte de la clave; no se inventa un ID, va a la cuarentena.
    bad_key = timed[FLIGHT_KEY].isna().any(axis=1) & ~bad_time
    duration_reason = impossible_duration(timed).where(~bad_time & ~bad_key)
    bad_duration = duration_reason.notna()
    counts = {"bts_leidos": read, "cuarentena_hora": int(bad_time.sum()),
              "cuarentena_clave": int(bad_key.sum()), "cuarentena_duracion": int(bad_duration.sum())}
    quarantined = pd.concat([
        _quarantine_rows(timed.loc[bad_time], "P4 hora UTC", timed.loc[bad_time, "time_quarantine_reason"]),
        _quarantine_rows(timed.loc[bad_key], "P4 clave", "clave_incompleta"),
        _quarantine_rows(timed.loc[bad_duration], "P4 duración", duration_reason[bad_duration]),
    ], ignore_index=True)
    if counts["cuarentena_duracion"]:
        log.info("P4: %d vuelos con duración programada imposible, a la cuarentena", counts["cuarentena_duracion"])
    return timed.loc[~bad_time & ~bad_key & ~bad_duration].reset_index(drop=True), counts, quarantined


def _border(frame: pd.DataFrame | None, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame | None:
    if frame is None:
        return None
    keep = frame["CRSDep_utc"].between(start, end) | frame["CRSArr_utc"].between(start, end)
    return frame[keep]


def build_month(current: pd.DataFrame, previous: pd.DataFrame | None, following: pd.DataFrame | None,
                forecast: pd.DataFrame, metar: pd.DataFrame) -> tuple[pd.DataFrame, dict, pd.DataFrame]:
    """
    Pasos 3–8 para un mes ya cargado con load_month().

    Args:
        current, previous, following: el mes y sus vecinos (None en los extremos).
        forecast: reconstruct_rain(load_open_meteo()); metar: prepare_metar(load_iem()).

    Returns:
        (vuelos operados de los hubs con claves + etiquetas + X, sin ninguno en
        cuarentena; conteos de filas por paso; cuarentena de etiquetas con clave y motivo).
    """
    first = min(current["CRSDep_utc"].min(), current["CRSArr_utc"].min())
    last = max(current["CRSDep_utc"].max(), current["CRSArr_utc"].max())
    labelled = build_classification_label(current)

    arrivals = current if previous is None else pd.concat(
        [previous[previous["CRSArr_utc"] >= current["T_corte_utc"].min() - P6_LOOKBACK], current], ignore_index=True)
    schedule = pd.concat([p for p in (_border(previous, first - BORDER, first + BORDER), current,
                                      _border(following, last - BORDER, last + BORDER)) if p is not None],
                         ignore_index=True)

    hubs = labelled[labelled["Origin"].isin(CORE_HUBS)]
    conflicts_hubs = key_conflicts(hubs)   # antes de quitar nada: cancelados incluidos (H20)
    hubs = recent_delays(hubs, arrivals=arrivals)
    hubs = add_scheduled_congestion(hubs, schedule=schedule)
    operated, cancelled = separate_cancelled_operated(hubs)
    audit = operated.attrs["separation_audit"]

    operated = join_forecast(operated, forecast)
    forecast_late = operated.attrs.get("forecast_after_cutoff", {})
    operated = join_metar(operated, metar)
    metar_coverage = operated.attrs.get("metar_coverage", {})
    operated = apply_all_features(operated, schedule=schedule, arrivals=arrivals)

    in_quarantine = operated["label_quarantine"].fillna(False).astype(bool)
    quarantined = _quarantine_rows(operated[in_quarantine], "P5 etiqueta", operated.loc[in_quarantine, "quarantine_reason"])
    operated = operated[~in_quarantine]

    x = select_features(operated)
    extra = [c for c in KEY_COLUMNS + LABEL_COLUMNS + AUDIT_COLUMNS
             if c not in x.columns]   # Origin, Dest y aerolínea ya están en X
    out = pd.concat([operated[extra].reset_index(drop=True), x.reset_index(drop=True)], axis=1)
    counts = {
        "vuelos_hub": audit["total_rows"],
        "cancelados": audit["cancelled_rows"],
        "desviados": audit["diverted_rows"],
        "operados": audit["operated_rows"],
        "cuarentena_etiqueta": int(in_quarantine.sum()),
        "conflictos_clave_hubs": conflicts_hubs,
        "pronostico_anulado_tras_corte": int(sum(forecast_late.values())),
        "con_metar_origen": int(metar_coverage.get("origin", 0)),
        "con_pronostico_origen": int(out["temperature_2m_previous_day1_origin"].notna().sum()),
        "vecino_anterior": previous is not None,
        "vecino_siguiente": following is not None,
    }
    return out, counts, quarantined


SPLIT_PERIODS = {DEV_SPLIT: (TRAIN_START, EDA_END), TEST_SPLIT: (TEST_START, TEST_END)}


def _months(start, end) -> list[str]:
    return [str(p) for p in pd.period_range(str(start)[:7], str(end)[:7], freq="M")]


def load_frozen(conjunto: str = DEV_SPLIT, months: list[str] | None = None, columns: list[str] | None = None,
                splits_dir: Path = SPLITS_DIR) -> pd.DataFrame:
    """
    Los Parquet congelados de un conjunto (P14), unidos en orden de mes.

    Args:
        conjunto: "desarrollo" (el año de los cuatro cortes) o "test".
        months: meses AAAA-MM a leer; por defecto, todos los del conjunto.
        columns: columnas a leer; por defecto, todas (claves, etiquetas y X).

    Falla si falta algún mes: un mes ausente cambiaría los cortes sin avisar.
    El año de desarrollo incluye validación y días de pausa: para entrenar,
    pasarlo por split_fold() o cv_splits(), o usar load_fold().
    """
    if conjunto not in SPLIT_PERIODS:
        raise ValueError(f"Conjunto desconocido: {conjunto!r}; existen {list(SPLIT_PERIODS)}")
    expected = _months(*SPLIT_PERIODS[conjunto])
    months = expected if months is None else list(months)
    outside = sorted(set(months) - set(expected))
    if outside:
        raise ValueError(f"{outside} no pertenecen a {conjunto} ({expected[0]} a {expected[-1]})")
    paths = [Path(splits_dir) / f"{conjunto}_{m}.parquet" for m in months]
    missing = [p.name for p in paths if not p.is_file()]
    if missing:
        raise FileNotFoundError(f"Faltan {missing} en {splits_dir}: bájalos con `python -m src.data mount curated` "
                                "o genéralos con `python -m src.freeze`")
    return pd.concat([pd.read_parquet(p, columns=columns) for p in paths], ignore_index=True)


def load_fold(corte: str, columns: list[str] | None = None, abrir_test: bool = False,
              splits_dir: Path = SPLITS_DIR) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    (entrenamiento, evaluación) de un corte de P12, leyendo solo los meses que necesita.

    corte_1 a corte_4 evalúan en su mes de validación; "final" entrena con el año
    de desarrollo y evalúa en el test, que se mide una sola vez: hay que pedirlo
    con abrir_test=True. Los días de pausa quedan fuera (split_fold).
    """
    folds = temporal_folds().set_index("corte")
    if corte not in folds.index:
        raise ValueError(f"Corte desconocido: {corte}; existen {list(folds.index)}")
    if columns is not None and "FlightDate" not in columns:
        columns = ["FlightDate", *columns]
    f = folds.loc[corte]
    if f["uso"] == "test":
        if not abrir_test:
            raise PermissionError("El test se mide una sola vez, al final (PLAN §6.2): usa abrir_test=True "
                                  "solo para la evaluación final")
        frame = pd.concat([load_frozen(DEV_SPLIT, columns=columns, splits_dir=splits_dir),
                           load_frozen(TEST_SPLIT, columns=columns, splits_dir=splits_dir)], ignore_index=True)
    else:
        frame = load_frozen(DEV_SPLIT, _months(f["train_start"], f["eval_end"]), columns, splits_dir)
    return split_fold(frame, corte)
