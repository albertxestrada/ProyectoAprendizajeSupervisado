"""
Features derivadas: viento, ciclicas, congestion, festivos.
Usado por: notebooks/03_preprocessing.ipynb

Responsable: Juan Camilo Bolanos
"""

import logging
import pandas as pd
import numpy as np
from pathlib import Path
import sys

sys.path.append(str(Path(__file__).resolve().parent.parent))
from config import CORE_HUBS, RECENT_DELAY_WINDOW_H
from src.data.reference import FAA_SIZE_ORDINAL, airport_coords, load_airports

log = logging.getLogger(__name__)


def compute_bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Calcula el bearing (rumbo) en grados desde (lat1, lon1) a (lat2, lon2).
    Resultado en [0, 360).
    """
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dl = np.radians(lon2) - np.radians(lon1)
    x = np.sin(dl) * np.cos(p2)
    y = np.cos(p1) * np.sin(p2) - np.sin(p1) * np.cos(p2) * np.cos(dl)
    bearing = np.arctan2(x, y)
    return np.degrees(bearing) % 360


def add_flight_bearing(df: pd.DataFrame) -> pd.DataFrame:
    """
    Calcula el bearing (rumbo) de cada vuelo basado en origen y destino.
    Las coordenadas salen de data/reference/airports.csv (B3), que las tiene
    para los 356 aeropuertos. NaN solo si un aeropuerto no esta en la tabla.

    Returns:
        DataFrame con nueva columna 'flight_bearing' (grados).
    """
    coords = airport_coords()
    lat = {k: v[0] for k, v in coords.items()}
    lon = {k: v[1] for k, v in coords.items()}
    out = df.copy()
    o_lat, o_lon = out["Origin"].map(lat), out["Origin"].map(lon)
    d_lat, d_lon = out["Dest"].map(lat), out["Dest"].map(lon)
    out["flight_bearing"] = compute_bearing(o_lat, o_lon, d_lat, d_lon)
    return out


def add_airport_size(df: pd.DataFrame) -> pd.DataFrame:
    """
    Tamaño FAA del destino (P10), ordinal: nonhub 0, small 1, medium 2, large 3.

    Sale de airports.csv (faa_size, D12): categoria fija, calculada con el
    primer año de datos, dentro de train. NaN si el aeropuerto no esta en la tabla.
    El del origen no se calcula (D17): con los 20 hubs de datos-v2 es siempre
    large. Si la poblacion se amplia (datos-v3), vuelve aqui y a FEATURE_AVAILABILITY.

    Returns:
        DataFrame con 'faa_size_dest'.
    """
    size = load_airports()["faa_size"].map(FAA_SIZE_ORDINAL)
    out = df.copy()
    out["faa_size_dest"] = out["Dest"].map(size).astype("float64")
    return out


def add_headwind_component(
    df: pd.DataFrame,
    *,
    wind_speed_col: str,
    wind_dir_col: str,
) -> pd.DataFrame:
    """
    Calcula la componente de viento en cara/cola (headwind/tailwind)
    respecto al rumbo del vuelo, con las columnas de viento que se indiquen.

    No hay columnas por defecto: el viento a 250 hPa es del mismo dia y es
    fuga (D16). El candidato es el viento a 10 m _previous_day1 (D20).

    Positivo = headwind (en contra), Negativo = tailwind (a favor).

    Returns:
        DataFrame con 'headwind_component' y 'crosswind_component'.
    """
    if "flight_bearing" not in df.columns:
        df = add_flight_bearing(df)
    out = df.copy()
    rel = np.radians(out[wind_dir_col] - out["flight_bearing"])
    out["headwind_component"] = out[wind_speed_col] * np.cos(rel)
    out["crosswind_component"] = out[wind_speed_col] * np.sin(rel)
    return out


def add_cyclical_time(df: pd.DataFrame, time_col: str = "CRSDepTime") -> pd.DataFrame:
    """
    Convierte la hora de salida en features ciclicas (sin/cos).
    Captura la periodicidad: 23:00 esta cerca de 01:00.

    Returns:
        DataFrame con 'hour_sin', 'hour_cos'.
    """
    out = df.copy()
    hhmm = pd.to_numeric(out[time_col], errors="coerce")
    hour = ((hhmm // 100) % 24) + (hhmm % 100) / 60
    out["hour_sin"] = np.sin(2 * np.pi * hour / 24)
    out["hour_cos"] = np.cos(2 * np.pi * hour / 24)
    return out


def add_day_of_week(df: pd.DataFrame, date_col: str = "FlightDate") -> pd.DataFrame:
    """
    Agrega dia de la semana como features ciclicas + is_weekend.

    Returns:
        DataFrame con 'dow_sin', 'dow_cos', 'is_weekend'.
    """
    out = df.copy()
    dow = pd.to_datetime(out[date_col]).dt.dayofweek
    out["dow_sin"] = np.sin(2 * np.pi * dow / 7)
    out["dow_cos"] = np.cos(2 * np.pi * dow / 7)
    out["is_weekend"] = (dow >= 5).astype(int)
    return out


def add_month_cyclical(df: pd.DataFrame, date_col: str = "FlightDate") -> pd.DataFrame:
    """
    Agrega mes como features ciclicas (estacionalidad).

    Returns:
        DataFrame con 'month_sin', 'month_cos'.
    """
    out = df.copy()
    month = pd.to_datetime(out[date_col]).dt.month
    out["month_sin"] = np.sin(2 * np.pi * month / 12)
    out["month_cos"] = np.cos(2 * np.pi * month / 12)
    return out


def add_holiday_flag(df: pd.DataFrame, date_col: str = "FlightDate") -> pd.DataFrame:
    """
    Marca si el vuelo cae en un dia festivo federal de EE.UU. o en su ventana (+/- 1 dia).

    Festivos federales 2024:
        New Year, MLK Day, Presidents Day, Memorial Day, Juneteenth,
        Independence Day, Labor Day, Columbus Day, Veterans Day,
        Thanksgiving, Christmas.

    Returns:
        DataFrame con 'is_holiday_window'.
    """
    from pandas.tseries.holiday import USFederalHolidayCalendar
    out = df.copy()
    dates = pd.to_datetime(out[date_col]).dt.normalize()
    holidays = USFederalHolidayCalendar().holidays(
        start=dates.min() - pd.Timedelta(days=2), end=dates.max() + pd.Timedelta(days=2))
    window = set()
    for holiday in holidays:
        window.update([holiday - pd.Timedelta(days=1), holiday, holiday + pd.Timedelta(days=1)])
    out["is_holiday_window"] = dates.isin(window).astype(int)
    return out


CONGESTION_FEATURES = [
    "scheduled_departures_hour_origin",
    "scheduled_arrivals_hour_origin",
    "hour_congestion_origin",
    "scheduled_departures_hour_dest",
    "scheduled_arrivals_hour_dest",
    "hour_congestion_dest",
]


def _utc_hour(frame: pd.DataFrame, col: str) -> pd.Series:
    return pd.to_datetime(frame[col], utc=True, errors="coerce").dt.floor("h")


def _hourly_counts(airport: pd.Series, hour: pd.Series) -> pd.Series:
    """Numero de vuelos programados por (aeropuerto, hora UTC)."""
    keys = pd.DataFrame({"airport": airport.to_numpy(), "hour": hour})
    return keys.groupby(["airport", "hour"]).size()


def _lookup(counts: pd.Series, airport: pd.Series, hour: pd.Series) -> np.ndarray:
    index = pd.MultiIndex.from_arrays([airport.to_numpy(), hour], names=["airport", "hour"])
    return counts.reindex(index, fill_value=0).to_numpy(dtype="int64")


def add_scheduled_congestion(
    df: pd.DataFrame,
    schedule: pd.DataFrame | None = None,
    departure_col: str = "CRSDep_utc",
    arrival_col: str = "CRSArr_utc",
) -> pd.DataFrame:
    """
    Congestion programada (P7): vuelos programados en el aeropuerto en la hora UTC del vuelo.

    - Origen, en la hora de salida programada del vuelo: salidas desde el
      origen + llegadas al origen en esa hora.
    - Destino, en la hora de llegada programada del vuelo: llegadas al
      destino + salidas desde el destino en esa hora.

    El horario programado se conoce antes del corte, asi que no hay fuga si se
    cuenta con TODOS los vuelos programados. Contar despues de quitar los
    cancelados usaria la cancelacion, que es posterior al corte.

    Args:
        df: vuelos objetivo, con Origin, Dest y las dos horas UTC.
        schedule: horario con el que se cuenta. Por defecto, df. Debe ser el
            dataset sin filtrar: cancelados incluidos, todos los origenes
            (hubs=None) y los meses vecinos, porque una hora UTC del borde del
            mes mezcla vuelos de dos archivos de BTS.

    Raises:
        ValueError: si faltan columnas, o si algun vuelo objetivo no esta en
            schedule (no se cuenta a si mismo). Eso indica que schedule se
            filtro despues que df, por ejemplo quitando los cancelados.

    Returns:
        df con las columnas de CONGESTION_FEATURES (enteros, el propio vuelo incluido).
    """
    schedule = df if schedule is None else schedule
    required = {"Origin", "Dest", departure_col, arrival_col}
    missing = sorted(required - set(df.columns))
    missing += sorted(required - set(schedule.columns) - set(missing))
    if missing:
        raise ValueError("Faltan columnas requeridas: " + ", ".join(missing))

    departures = _hourly_counts(schedule["Origin"], _utc_hour(schedule, departure_col))
    arrivals = _hourly_counts(schedule["Dest"], _utc_hour(schedule, arrival_col))
    dep_hour = _utc_hour(df, departure_col)
    arr_hour = _utc_hour(df, arrival_col)

    out = df.copy()
    out["scheduled_departures_hour_origin"] = _lookup(departures, df["Origin"], dep_hour)
    out["scheduled_arrivals_hour_origin"] = _lookup(arrivals, df["Origin"], dep_hour)
    out["scheduled_arrivals_hour_dest"] = _lookup(arrivals, df["Dest"], arr_hour)
    out["scheduled_departures_hour_dest"] = _lookup(departures, df["Dest"], arr_hour)
    out["hour_congestion_origin"] = (
        out["scheduled_departures_hour_origin"] + out["scheduled_arrivals_hour_origin"]
    )
    out["hour_congestion_dest"] = (
        out["scheduled_arrivals_hour_dest"] + out["scheduled_departures_hour_dest"]
    )

    # Aserción del «hecho cuando»: cada vuelo objetivo debe contarse a si mismo.
    # Si no, schedule perdio filas que df conserva (cancelados, no hubs...).
    timed = dep_hour.notna().to_numpy() & arr_hour.notna().to_numpy()
    absent = timed & (
        (out["scheduled_departures_hour_origin"].to_numpy() < 1)
        | (out["scheduled_arrivals_hour_dest"].to_numpy() < 1)
    )
    if absent.any():
        raise ValueError(
            f"{int(absent.sum())} vuelos objetivo no estan en schedule: la congestion "
            "debe contarse sobre el dataset sin filtrar (cancelados incluidos, hubs=None)."
        )
    return out


RECENT_DELAY_FEATURES = ["recent_delay_median", "recent_delay_rate", "recent_flight_count",
                         "recent_delay_was_missing"]

_NS_PER_MIN = 60_000_000_000
_NOT_ARRIVED = np.iinfo("int64").max


def _arrivals_index(
    arrivals: pd.DataFrame,
    scheduled_arrival_col: str,
) -> dict[tuple, tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """Agrupa llegadas por (aerolinea, aeropuerto de llegada), ordenadas por hora programada.

    Para cada grupo devuelve (llegada programada ns, llegada real ns, ArrDelay).
    La llegada real se reconstruye como CRSArr_utc + ArrDelay (definicion de
    BTS). Cancelados, desviados y vuelos sin ArrDelay no tienen llegada real:
    se marcan con _NOT_ARRIVED y cuentan siempre como no llegados.
    """
    sched = pd.to_datetime(arrivals[scheduled_arrival_col], utc=True, errors="coerce")
    delay = pd.to_numeric(arrivals["ArrDelay"], errors="coerce")
    no_arrival = delay.isna()
    for flag in ("Cancelled", "Diverted"):
        if flag in arrivals.columns:
            no_arrival |= arrivals[flag].fillna(0).astype(float).eq(1)

    frame = pd.DataFrame({
        "airline": arrivals["Reporting_Airline"].to_numpy(),
        "airport": arrivals["Dest"].to_numpy(),
        "sched": sched.to_numpy(dtype="datetime64[ns]").astype("int64"),
        "delay": delay.where(~no_arrival).to_numpy(dtype="float64"),
    })
    frame = frame[sched.notna().to_numpy()]
    frame["actual"] = np.where(
        np.isnan(frame["delay"]),
        _NOT_ARRIVED,
        frame["sched"] + np.round(np.nan_to_num(frame["delay"]) * _NS_PER_MIN).astype("int64"),
    )
    frame = frame.sort_values(["airline", "airport", "sched"], kind="stable")

    index = {}
    for key, group in frame.groupby(["airline", "airport"], sort=False):
        index[key] = (
            group["sched"].to_numpy(),
            group["actual"].to_numpy(),
            group["delay"].to_numpy(),
        )
    return index


def recent_delays(
    df: pd.DataFrame,
    window_hours: float = RECENT_DELAY_WINDOW_H,
    cutoff_col: str = "T_corte_utc",
    scheduled_arrival_col: str = "CRSArr_utc",
    arrivals: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """
    Retrasos recientes de la aerolinea en el aeropuerto de ORIGEN del vuelo (P6).

    Para un vuelo con aerolinea A, origen O y corte T, la ventana son los
    vuelos de A que tenian programado llegar a O en [T - window_hours, T).
    Ningun dato posterior a T entra:

    - Si el vuelo de la ventana ya habia llegado en T (CRSArr_utc + ArrDelay
      <= T), aporta su ArrDelay.
    - Si no habia llegado (llega despues de T, cancelado, desviado o sin
      ArrDelay), aporta el retraso acumulado hasta el corte:
      T - llegada programada, nunca su hora real de llegada.

    Args:
        df: vuelos objetivo, con Reporting_Airline, Origin y cutoff_col.
        arrivals: llegadas con las que se construye la ventana (Reporting_Airline,
            Dest, scheduled_arrival_col, ArrDelay y, si existen, Cancelled y
            Diverted). Por defecto, df. Debe incluir cancelados, todos los
            origenes (hubs=None) y las ultimas horas del mes anterior; si no,
            la ventana cuenta de menos.

    Returns:
        df con recent_delay_median, recent_delay_rate (proporcion >= 15 min) y
        recent_flight_count. Sin vuelos en la ventana: count 0 y mediana y
        proporcion NaN (no 0, que significaria «todos a tiempo»), y
        recent_delay_was_missing = 1 (D20). P13 imputa la mediana con train; el
        indicador evita que un modelo lea ese valor imputado como un dato real.
    """
    arrivals = df if arrivals is None else arrivals
    missing = sorted({"Reporting_Airline", "Origin", cutoff_col} - set(df.columns))
    missing += sorted(
        {"Reporting_Airline", "Dest", scheduled_arrival_col, "ArrDelay"} - set(arrivals.columns)
    )
    if missing:
        raise ValueError("Faltan columnas requeridas: " + ", ".join(missing))

    index = _arrivals_index(arrivals, scheduled_arrival_col)
    window_ns = int(pd.Timedelta(hours=window_hours).value)

    n = len(df)
    medians = np.full(n, np.nan)
    rates = np.full(n, np.nan)
    counts = np.zeros(n, dtype="int64")

    cutoff = pd.to_datetime(df[cutoff_col], utc=True, errors="coerce")
    targets = pd.DataFrame({
        "airline": df["Reporting_Airline"].to_numpy(),
        "airport": df["Origin"].to_numpy(),
        "cutoff": cutoff.to_numpy(dtype="datetime64[ns]").astype("int64"),
        "pos": np.arange(n),
    })[cutoff.notna().to_numpy()]

    for key, group in targets.groupby(["airline", "airport"], sort=False):
        if key not in index:
            continue
        sched, actual, delay = index[key]
        cut = group["cutoff"].to_numpy()
        starts = np.searchsorted(sched, cut - window_ns, side="left")
        ends = np.searchsorted(sched, cut, side="left")
        for pos, t, s, e in zip(group["pos"].to_numpy(), cut, starts, ends):
            if s >= e:
                continue
            arrived = actual[s:e] <= t
            values = np.where(arrived, delay[s:e], (t - sched[s:e]) / _NS_PER_MIN)
            counts[pos] = e - s
            medians[pos] = np.median(values)
            rates[pos] = np.mean(values >= 15)

    out = df.copy()
    out["recent_delay_median"] = medians
    out["recent_delay_rate"] = rates
    out["recent_flight_count"] = counts
    out["recent_delay_was_missing"] = (counts == 0).astype("int64")
    return out


def apply_all_features(
    df: pd.DataFrame,
    schedule: pd.DataFrame | None = None,
    arrivals: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """
    Aplica toda la ingenieria de caracteristicas en orden.

    Orden sugerido:
        1. add_flight_bearing y add_airport_size (P10)
        2. add_cyclical_time
        3. add_day_of_week
        4. add_month_cyclical
        5. add_holiday_flag
        6. add_scheduled_congestion (P7), si no viene ya calculada
        7. recent_delays (P6), si no viene ya calculada

    add_headwind_component no se aplica aqui: necesita columnas de viento
    explicitas (D16) y el viento a 10 m es una variable opcional de D20.

    P6 y P7 deben calcularse sobre el dataset sin filtrar (hubs=None,
    cancelados incluidos, meses vecinos). Lo mejor es calcularlas antes de
    quitar los cancelados; si no, hay que pasar ese dataset aqui en schedule=
    (P7) y arrivals= (P6). Sin ellos se cuentan sobre df, y si df ya esta
    filtrado los conteos salen de menos y usan la cancelacion (fuga): solo
    vale para pruebas pequeñas, y se avisa en el registro.

    Args:
        df: DataFrame con vuelos ya mergeados con datos meteorologicos.
        schedule: horario sin filtrar para P7 (ver add_scheduled_congestion).
        arrivals: llegadas sin filtrar para P6 (ver recent_delays).

    Returns:
        DataFrame enriquecido con todas las features derivadas.
    """
    out = add_flight_bearing(df)
    out = add_airport_size(out)
    out = add_cyclical_time(out)
    out = add_day_of_week(out)
    out = add_month_cyclical(out)
    out = add_holiday_flag(out)
    if "hour_congestion_origin" not in out.columns and {
        "Origin", "Dest", "CRSDep_utc", "CRSArr_utc"
    } <= set(out.columns):
        if schedule is None:
            log.warning("P7 calculada sobre df sin schedule=: si df ya no tiene cancelados "
                        "o solo trae hubs, la congestion sale de menos y es fuga.")
        out = add_scheduled_congestion(out, schedule=schedule)
    if "recent_flight_count" not in out.columns and {
        "Reporting_Airline", "Origin", "Dest", "T_corte_utc", "CRSArr_utc", "ArrDelay"
    } <= set(out.columns):
        if arrivals is None:
            log.warning("P6 calculada sobre df sin arrivals=: si df ya no tiene cancelados "
                        "o solo trae hubs, la ventana pierde llegadas.")
        out = recent_delays(out, arrivals=arrivals)
    return out
