"""
Cargadores de los CSV crudos de data/raw, tal como los deja la captura.

Usan las mismas columnas clave que src/data_loading.py (timestamp_utc, airport
y station; time, station y station_icao en IEM), pero leen el formato crudo de
cada fuente: un CSV por mes en BTS y uno por hub en Open-Meteo e IEM. Una
diferencia a propósito: la traza «T» de IEM vale aquí 0,0001, no NA.
El aeropuerto sale del nombre del archivo. Si faltan los archivos, se traen
con: python -m src.data mount
"""

import logging
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))
from config import CORE_HUBS, DATA_DIR, LEAKAGE_COLUMNS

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


def load_bts(months=None, drop_leakage: bool = False, raiz: Path = DATA_DIR,
             hubs=CORE_HUBS) -> pd.DataFrame:
    """Vuelos de BTS que salen de hubs (hubs=None: todos); months filtra por mes del año (1-12)
    sin leer los demás archivos.

    df.attrs["hubs"] guarda, por mes, cuántas filas se leyeron, cuántas quedan y cuántas salen.
    """
    files = _files(raiz, "bts", "on_time_*.csv")
    if months is not None:
        wanted = {int(m) for m in months}
        files = [f for f in files if int(f.stem.rsplit("_", 1)[1]) in wanted]
        if not files:
            raise FileNotFoundError(
                f"No hay CSV de bts para los meses {sorted(wanted)} en {Path(raiz) / 'raw' / 'bts'}; {MOUNT_HINT}")
    parts, counts = [], {}
    for f in files:
        leidos = quedan = 0
        for chunk in pd.read_csv(f, low_memory=False, chunksize=BTS_CHUNK_ROWS):
            kept = chunk if hubs is None else chunk[chunk["Origin"].isin(hubs)]
            leidos += len(chunk)
            quedan += len(kept)
            parts.append(kept)
        counts[_month(f)] = {"leidos": leidos, "quedan": quedan, "fuera": leidos - quedan}
    df = pd.concat(parts, ignore_index=True)
    df["FlightDate"] = pd.to_datetime(df["FlightDate"], format="%Y-%m-%d")
    if drop_leakage:
        df = df.drop(columns=[c for c in LEAKAGE_COLUMNS if c in df.columns])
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
    """Pronóstico de superficie de la víspera y viento a 250 hPa, por hub y hora, en UTC."""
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
