"""
Cargadores de los CSV crudos de data/raw, tal como los deja la captura.

Es la única vía de carga del proyecto (sustituye a src/data_loading.py). Lee el
formato crudo de cada fuente: un CSV por mes en BTS y uno por hub en Open-Meteo
e IEM. Columnas clave:
- Open-Meteo: timestamp_utc, airport y station; variables sin unidad, con el
  sufijo _previous_day1 (P8). Es lo que espera preprocessing.join_forecast().
- IEM: time, station (IATA) y station_icao. «M» es NA y la traza «T» vale
  0,0001 (D3), no NA.
El aeropuerto sale del nombre del archivo. Si faltan los archivos, se traen
con: python -m src.data mount. Para usar otra copia, raiz= (por ejemplo
DATA_DIR / "_publicacion").
"""

import logging
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))
from config import BTS_PRE_CUTOFF_COLUMNS, CORE_HUBS, DATA_DIR, FEATURE_AVAILABILITY, FEATURES_ALLOWED

log = logging.getLogger(__name__)

MOUNT_HINT = "para traerlos: python -m src.data mount"
IEM_KEYS = ("time", "station", "station_icao")
# IEM marca la falta con "M" y la traza (lluvia o hielo inapreciables) con "T";
# la traza vale 0,0001, el mismo número que IEM da cuando se le pide numérico.
IEM_MISSING = "M"
IEM_TRACE = "T"
IEM_TRACE_VALUE = "0.0001"
UNIT_SUFFIX = re.compile(r" \([^)]*\)$")
NUMERIC_SHARE = 0.9
# BTS se lee y se filtra por trozos: un mes entero no llega a memoria antes de quitar lo que sobra.
BTS_CHUNK_ROWS = 250_000


def _files(raiz: Path, fuente: str, pattern: str) -> list[Path]:
    folder = Path(raiz) / "raw" / fuente
    files = sorted(p for p in folder.glob(pattern) if p.is_file())
    if not files:
        raise FileNotFoundError(f"No hay CSV de {fuente} en {folder}; {MOUNT_HINT}")
    return files


def _iata(path: Path, prefix: str) -> str:
    """open_meteo_MCO_2024-02_2025-12.csv -> MCO"""
    return path.name.removeprefix(prefix).split("_")[0]


def _month(path: Path) -> str:
    """on_time_2024_02.csv -> 2024-02"""
    _, _, year, month = path.stem.split("_")
    return f"{year}-{month}"


def validate_features(df: pd.DataFrame) -> pd.DataFrame:
    """Comprueba que todas las columnas de X pertenecen a FEATURES_ALLOWED (P2)."""
    unexpected = sorted(set(df.columns) - FEATURES_ALLOWED)
    if unexpected:
        raise ValueError("Columnas fuera de FEATURES_ALLOWED: " + ", ".join(unexpected))
    return df


def select_features(df: pd.DataFrame, require_all: bool = True) -> pd.DataFrame:
    """X a partir del frame enriquecido: las columnas de la lista blanca, en su orden.

    Con require_all=True falla si falta alguna, para que un paso olvidado del
    flujo (P6, P7, P8...) no deje X con menos variables sin avisar.
    """
    wanted = list(FEATURE_AVAILABILITY)
    missing = [c for c in wanted if c not in df.columns]
    if missing and require_all:
        raise ValueError("Faltan variables de FEATURES_ALLOWED: " + ", ".join(missing))
    return validate_features(df[[c for c in wanted if c in df.columns]])


def load_bts(months=None, drop_leakage: bool = False, raiz: Path = DATA_DIR,
             hubs=CORE_HUBS, start: str | None = None, end: str | None = None,
             columns: list[str] | None = None) -> pd.DataFrame:
    """Vuelos de BTS que salen de hubs (hubs=None: todos), sin leer los archivos que sobran.

    - start / end ('AAAA-MM' o 'AAAA-MM-DD'): meses del periodo, ambos incluidos.
      Es el filtro para partir por tiempo (EDA, P12).
    - months: meses del año (1-12) de todos los años; months=[2] trae los dos febreros.
    - columns: solo esas columnas (Origin se lee siempre para el filtro de hubs).

    drop_leakage=False (por defecto) conserva todo para construir etiquetas, ventana
    de retrasos (P6) y congestión (P7). drop_leakage=True deja solo las columnas
    crudas del horario publicado (config.BTS_PRE_CUTOFF_COLUMNS). No es X: la
    lista blanca de X es FEATURES_ALLOWED y se aplica con select_features().

    df.attrs["hubs"] guarda, por mes, cuántas filas se leyeron, cuántas quedan y cuántas salen.
    """
    files = _files(raiz, "bts", "on_time_*.csv")
    folder = Path(raiz) / "raw" / "bts"
    if months is not None:
        wanted = {int(m) for m in months}
        files = [f for f in files if int(f.stem.rsplit("_", 1)[1]) in wanted]
        if not files:
            raise FileNotFoundError(
                f"No hay CSV de bts para los meses {sorted(wanted)} en {folder}; {MOUNT_HINT}")
    if start is not None or end is not None:
        first, last = (start or "0000-00")[:7], (end or "9999-99")[:7]
        files = [f for f in files if first <= _month(f) <= last]
        if not files:
            raise FileNotFoundError(f"No hay CSV de bts entre {first} y {last} en {folder}; {MOUNT_HINT}")
    usecols = None if columns is None else list(dict.fromkeys([*columns, "Origin", "FlightDate"]))
    parts, counts = [], {}
    for f in files:
        leidos = quedan = 0
        for chunk in pd.read_csv(f, low_memory=False, chunksize=BTS_CHUNK_ROWS, usecols=usecols):
            kept = chunk if hubs is None else chunk[chunk["Origin"].isin(hubs)]
            leidos += len(chunk)
            quedan += len(kept)
            parts.append(kept)
        counts[_month(f)] = {"leidos": leidos, "quedan": quedan, "fuera": leidos - quedan}
    df = pd.concat(parts, ignore_index=True)
    df["FlightDate"] = pd.to_datetime(df["FlightDate"], format="%Y-%m-%d")
    if drop_leakage:
        df = df[[c for c in df.columns if c in BTS_PRE_CUTOFF_COLUMNS]]
    df = df.reset_index(drop=True)
    df.attrs["hubs"] = counts
    leidos = sum(c["leidos"] for c in counts.values())
    quedan = sum(c["quedan"] for c in counts.values())
    origen = "todos los orígenes" if hubs is None else f"salidas desde {len(hubs)} hubs"
    log.info("BTS, %s: %d meses, leídos %d, quedan %d, fuera %d",
             origen, len(counts), leidos, quedan, leidos - quedan)
    return df


def _header_line(path: Path, prefix: str) -> int:
    with path.open(encoding="utf-8") as fh:
        for n, line in enumerate(fh):
            if line.startswith(prefix):
                return n
    raise ValueError(f"{path}: no aparece la cabecera «{prefix}…»; ¿es un crudo de Open-Meteo?")


def _read_open_meteo(path: Path) -> pd.DataFrame:
    """Quita la unidad entre paréntesis de cada columna; el sufijo _previous_day1 se queda."""
    df = pd.read_csv(path, skiprows=_header_line(path, "time,"))
    df = df.rename(columns=lambda name: UNIT_SUFFIX.sub("", name))
    df = df.rename(columns={"time": "timestamp_utc"})
    df["timestamp_utc"] = pd.to_datetime(df["timestamp_utc"], format="%Y-%m-%dT%H:%M", utc=True)
    df.insert(1, "airport", _iata(path, "open_meteo_"))
    return df


def load_open_meteo(raiz: Path = DATA_DIR) -> pd.DataFrame:
    """Pronóstico archivado (P8) por hub y hora UTC: variables _previous_day1 (predichas
    24 h antes de la hora válida). Los CSV de datos-v2 traen además el viento a
    250 hPa del mismo día: es fuga (D16) y join_forecast() no lo cruza. rain_previous_day1 se deja en crudo, con su hueco
    hasta el 6-dic-2024: lo rellena preprocessing.reconstruct_rain() (H1)."""
    files = _files(raiz, "open_meteo", "open_meteo_*.csv")
    df = pd.concat((_read_open_meteo(f) for f in files), ignore_index=True)
    df["station"] = df["airport"]
    return df.sort_values(["airport", "timestamp_utc"]).reset_index(drop=True)


def _read_iem(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, comment="#")
    df = df.rename(columns={"station": "station_icao", "valid": "time"})
    df["time"] = pd.to_datetime(df["time"], format="%Y-%m-%d %H:%M", utc=True)
    df["station"] = _iata(path, "iem_")
    return df


def _clean_iem_column(col: pd.Series) -> pd.Series:
    """M pasa a NA y T a 0,0001; numérica si lo es al menos el 90 % de lo no nulo."""
    clean = col.replace({IEM_MISSING: pd.NA, IEM_TRACE: IEM_TRACE_VALUE})
    numeric = pd.to_numeric(clean, errors="coerce")
    present = clean.notna().sum()
    if present and numeric.notna().sum() >= NUMERIC_SHARE * present:
        return numeric.astype("float64")
    return clean


def load_iem(raiz: Path = DATA_DIR) -> pd.DataFrame:
    """METAR de IEM por hub con todos los campos de asos.py, en UTC; el texto queda como texto."""
    files = _files(raiz, "iem", "iem_*.csv")
    df = pd.concat((_read_iem(f) for f in files), ignore_index=True)
    for name in df.columns.difference(IEM_KEYS):
        if pd.api.types.is_object_dtype(df[name]) or pd.api.types.is_string_dtype(df[name]):
            df[name] = _clean_iem_column(df[name])
    return df.sort_values(["station", "time"]).reset_index(drop=True)
