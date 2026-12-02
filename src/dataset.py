"""
La cadena de preparación completa (P4–P10) para un mes: de BTS y el clima a
una tabla con claves, etiquetas y las variables de X.

Orden, el del PLAN §6.1:
  1. BTS del mes con todos los orígenes (hubs=None) y los bordes de los meses
     vecinos: la cola del anterior para P6 y los bordes de los dos para P7.
  2. Horas UTC y T_corte (P4); los vuelos sin zona van a cuarentena y se cuentan.
  3. Etiquetas (P5), antes de quitar nada.
  4. Retrasos recientes (P6) y congestión programada (P7) sobre el dataset sin
     filtrar; después se quedan los vuelos que salen de hubs (D5).
  5. Fuera cancelados y desviados, contados (P5).
  6. Pronóstico (P8) y METAR (P9) en origen y destino; calendario, ruta y tamaño (P10).
  7. Se conservan las claves, las etiquetas y X = select_features() (P2, D10).

Cada paso que quita filas deja su cuenta en el diccionario de conteos, que P14
lleva al registro y al informe de calidad.

Lectura de lo congelado (P14): load_frozen() lee los Parquet de un conjunto y
load_fold() da directamente (entrenamiento, evaluación) de un corte de P12.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import pandas as pd

sys.path.append(str(Path(__file__).resolve().parent.parent))
from config import (CORE_HUBS, DATA_DIR, DEV_SPLIT, EDA_END, PREDICTION_HORIZON_H, RECENT_DELAY_WINDOW_H,
                    SPLITS_DIR, TEST_END, TEST_SPLIT, TEST_START, TRAIN_START)
from src.data.load import load_bts, select_features
from src.feature_engineering import add_scheduled_congestion, apply_all_features, recent_delays
from src.preprocessing import (build_classification_label, convert_crs_to_utc, join_forecast, join_metar,
                               separate_cancelled_operated, split_fold, temporal_folds)

log = logging.getLogger(__name__)

BTS_COLUMNS = [
    "FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline", "Origin", "Dest",
    "CRSDepTime", "CRSArrTime", "CRSElapsedTime", "Distance", "ArrDelay", "Cancelled", "Diverted",
    "CarrierDelay", "WeatherDelay", "NASDelay", "SecurityDelay", "LateAircraftDelay",
]
KEY_COLUMNS = ["FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline", "Origin", "Dest",
               "CRSDep_utc", "CRSArr_utc", "T_corte_utc"]
LABEL_COLUMNS = ["binary_delay", "delay_label", "cause_label", "label_quarantine", "ArrDelay"]
# Bordes de los meses vecinos: P7 necesita las horas UTC que comparten dos archivos
# de BTS (hasta 36 h), y P6 la cola del mes anterior (corte - ventana - un dia).
BORDER = pd.Timedelta(hours=36)
P6_LOOKBACK = pd.Timedelta(hours=PREDICTION_HORIZON_H + RECENT_DELAY_WINDOW_H + 24)


def load_month(month: str, raiz: Path = DATA_DIR) -> tuple[pd.DataFrame, dict]:
    """BTS de un mes, todos los orígenes, con horas UTC (P4). Devuelve los vuelos y sus conteos."""
    raw = load_bts(start=month, end=month, hubs=None, columns=BTS_COLUMNS, raiz=raiz)
    timed = convert_crs_to_utc(raw, on_missing_timezone="quarantine")
    quarantine = timed["time_quarantine"].fillna(False).astype(bool)
    counts = {"bts_leidos": len(raw), "cuarentena_hora": int(quarantine.sum())}
    return timed.loc[~quarantine].reset_index(drop=True), counts


def _border(frame: pd.DataFrame | None, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame | None:
    if frame is None:
        return None
    keep = frame["CRSDep_utc"].between(start, end) | frame["CRSArr_utc"].between(start, end)
    return frame[keep]


def build_month(current: pd.DataFrame, previous: pd.DataFrame | None, following: pd.DataFrame | None,
                forecast: pd.DataFrame, metar: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """
    Pasos 3–7 para un mes ya cargado con load_month().

    Args:
        current, previous, following: el mes y sus vecinos (None en los extremos).
        forecast: reconstruct_rain(load_open_meteo()); metar: prepare_metar(load_iem()).

    Returns:
        (vuelos operados de los hubs con claves + etiquetas + X, conteos de filas por paso).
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
    hubs = recent_delays(hubs, arrivals=arrivals)
    hubs = add_scheduled_congestion(hubs, schedule=schedule)
    operated, cancelled = separate_cancelled_operated(hubs)
    audit = operated.attrs["separation_audit"]

    operated = join_forecast(operated, forecast)
    forecast_late = operated.attrs.get("forecast_after_cutoff", {})
    operated = join_metar(operated, metar)
    metar_coverage = operated.attrs.get("metar_coverage", {})
    operated = apply_all_features(operated, schedule=schedule, arrivals=arrivals)

    x = select_features(operated)
    extra = [c for c in KEY_COLUMNS + LABEL_COLUMNS if c not in x.columns]   # Origin, Dest y aerolínea ya están en X
    out = pd.concat([operated[extra].reset_index(drop=True), x.reset_index(drop=True)], axis=1)
    counts = {
        "vuelos_hub": audit["total_rows"],
        "cancelados": audit["cancelled_rows"],
        "desviados": audit["diverted_rows"],
        "operados": audit["operated_rows"],
        "sin_etiqueta_multiclase": int(out["label_quarantine"].sum()),
        "pronostico_anulado_tras_corte": int(sum(forecast_late.values())),
        "con_metar_origen": int(metar_coverage.get("origin", 0)),
        "con_pronostico_origen": int(out["temperature_2m_previous_day1_origin"].notna().sum()),
        "vecino_anterior": previous is not None,
        "vecino_siguiente": following is not None,
    }
    return out, counts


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
