"""
Fuentes de datos crudos: qué se descarga, de dónde, con qué parámetros,
a qué ruta y cómo se reconoce una respuesta sin datos.

Tres fuentes oficiales:
- BTS: puntualidad de vuelos (On-Time Performance), un ZIP mensual del que
  se guarda solo el CSV, igual que data/raw/download_data.py.
- Open-Meteo (previous runs): por aeropuerto y hora, el pronóstico de superficie
  emitido la víspera (_previous_day1) y el viento a 250 hPa del mismo día, en CSV.
- IEM ASOS: reportes METAR oficiales (report_type 3 y 4) por aeropuerto, con
  todos los campos que ofrece asos.py.
"""

import csv
import shutil
import sys
import zipfile
from datetime import date, timedelta
from pathlib import Path

import requests

sys.path.append(str(Path(__file__).resolve().parents[2]))
from config import CORE_HUBS, DATA_END, DATA_START, PRESSURE_LEVEL_HPA
from src.data.manifest import ManifestRow, asset_name, describe_file, params_text
from src.data.transfer import CHUNK_SIZE, Job

# Coordenadas de los 20 Core Hubs (lat, lon)
HUB_COORDS = {
    "ATL": (33.6407, -84.4277),
    "DFW": (32.8998, -97.0403),
    "DEN": (39.8561, -104.6737),
    "ORD": (41.9742, -87.9073),
    "LAX": (33.9425, -118.4081),
    "CLT": (35.2140, -80.9431),
    "MCO": (28.4312, -81.3081),
    "LAS": (36.0840, -115.1537),
    "PHX": (33.4373, -112.0078),
    "MIA": (25.7959, -80.2870),
    "SEA": (47.4502, -122.3088),
    "IAH": (29.9902, -95.3368),
    "JFK": (40.6413, -73.7781),
    "EWR": (40.6895, -74.1745),
    "SFO": (37.6213, -122.3790),
    "MSP": (44.8848, -93.2223),
    "BOS": (42.3656, -71.0096),
    "DTW": (42.2124, -83.3534),
    "FLL": (26.0742, -80.1506),
    "PHL": (39.8744, -75.2424),
}

BTS_URL = (
    "https://transtats.bts.gov/PREZIP/"
    "On_Time_Reporting_Carrier_On_Time_Performance_1987_present_{y}_{m}.zip"
)
OPEN_METEO_URL = "https://previous-runs-api.open-meteo.com/v1/forecast"
IEM_URL = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
IEM_REPORT_TYPES = [3, 4]  # 3 = METAR rutinario, 4 = SPECI
# Los 28 campos de asos.py, en su orden. Lista explícita y no data=all, para que
# la consulta guardada en el manifiesto no cambie si IEM añade campos.
IEM_VARIABLES = [
    "tmpf", "dwpf", "relh", "drct", "sknt", "p01i", "alti", "mslp", "vsby", "gust",
    "skyc1", "skyc2", "skyc3", "skyc4", "skyl1", "skyl2", "skyl3", "skyl4",
    "wxcodes", "ice_accretion_1hr", "ice_accretion_3hr", "ice_accretion_6hr",
    "peak_wind_gust", "peak_wind_drct", "peak_wind_time", "feel", "metar", "snowdepth",
]
# Superficie del pronóstico emitido la víspera (_previous_day1): lo que se sabía
# antes del vuelo. Fuera quedan siete variables que con previous_day1 vienen
# vacías en todo el periodo con cualquier modelo (sondeo del 2026-11-28):
# snow_depth, cloud_cover_low/mid/high, visibility, convective_inhibition y
# freezing_level_height. rain solo trae datos desde 2025.
OPEN_METEO_DAY1 = [
    "temperature_2m", "relative_humidity_2m", "dew_point_2m", "apparent_temperature",
    "precipitation", "rain", "showers", "snowfall", "weather_code", "pressure_msl",
    "surface_pressure", "cloud_cover", "wind_speed_10m", "wind_direction_10m",
    "wind_gusts_10m", "cape", "lifted_index",
]
# Los niveles de presión no existen con previous_day1: el viento a 250 hPa es el
# del mismo día, igual que en download_data.py. Según P8 es fuga; decide el equipo.
OPEN_METEO_HOURLY = [f"{v}_previous_day1" for v in OPEN_METEO_DAY1] + [
    f"wind_speed_{PRESSURE_LEVEL_HPA}hPa",
    f"wind_direction_{PRESSURE_LEVEL_HPA}hPa",
]

FUENTES = ("bts", "open_meteo", "iem")
# Ritmo por fuente: BTS aguanta varias descargas a la vez; IEM pide ~1 por segundo.
# Open-Meteo gratis admite 600 llamadas por minuto y 5000 por hora, y cada
# aeropuerto pesa max(1, variables/10) × max(1, días/14) ≈ 1,9 × 50 ≈ 95:
# con 12 s entre llamadas son unas 475 por minuto.
SOURCE_SETTINGS = {
    "bts": {"workers": 4, "pause": 0.0},
    "open_meteo": {"workers": 1, "pause": 12.0},
    "iem": {"workers": 1, "pause": 1.0},
}


def period_tag(start: str = DATA_START, end: str = DATA_END) -> str:
    """'2024-02-01', '2025-12-31' -> '2024-02_2025-12'."""
    return f"{start[:7]}_{end[:7]}"


def bts_months(start: str = DATA_START, end: str = DATA_END) -> list[tuple[int, int]]:
    """Meses (año, mes) entre start y end, ambos incluidos."""
    year, month = int(start[:4]), int(start[5:7])
    last = (int(end[:4]), int(end[5:7]))
    months = []
    while (year, month) <= last:
        months.append((year, month))
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months


def bts_job(year: int, month: int, root: Path) -> Job:
    return Job(
        url=BTS_URL.format(y=year, m=month),
        dest=Path(root) / "raw" / "bts" / f"on_time_{year}_{month:02d}.csv",
        fuente="bts",
        validate=validate_bts_csv,
        unpack=extract_first_csv,
    )


def open_meteo_job(iata: str, root: Path) -> Job:
    lat, lon = HUB_COORDS[iata]
    return Job(
        url=OPEN_METEO_URL,
        dest=Path(root) / "raw" / "open_meteo" / f"open_meteo_{iata}_{period_tag()}.csv",
        params={
            "latitude": lat,
            "longitude": lon,
            "start_date": DATA_START,
            "end_date": DATA_END,
            "hourly": ",".join(OPEN_METEO_HOURLY),
            "timezone": "UTC",
            "format": "csv",
        },
        fuente="open_meteo",
        validate=validate_open_meteo_csv,
    )


def iem_job(iata: str, root: Path) -> Job:
    start = date.fromisoformat(DATA_START)
    # IEM trata la fecha final como exclusiva: un día después de DATA_END.
    end = date.fromisoformat(DATA_END) + timedelta(days=1)
    return Job(
        url=IEM_URL,
        dest=Path(root) / "raw" / "iem" / f"iem_{iata}_{period_tag()}.csv",
        params={
            "station": "K" + iata,
            "data": IEM_VARIABLES,
            "year1": start.year,
            "month1": start.month,
            "day1": start.day,
            "year2": end.year,
            "month2": end.month,
            "day2": end.day,
            "tz": "UTC",
            "format": "comma",
            "latlon": "no",
            "elev": "no",
            "missing": "M",
            "trace": "T",
            "report_type": IEM_REPORT_TYPES,
        },
        fuente="iem",
        validate=validate_iem_csv,
    )


def jobs_for(fuente: str, root: Path) -> list[Job]:
    """Todos los trabajos de una fuente, en orden estable."""
    if fuente == "bts":
        return [bts_job(y, m, root) for y, m in bts_months()]
    if fuente == "open_meteo":
        return [open_meteo_job(iata, root) for iata in CORE_HUBS]
    if fuente == "iem":
        return [iem_job(iata, root) for iata in CORE_HUBS]
    raise ValueError(f"fuente desconocida: {fuente}")


def full_url(job: Job) -> str:
    """URL con su consulta, tal como la envía requests."""
    return requests.Request("GET", job.url, params=job.params).prepare().url


def raw_row(job: Job, root: Path, version: str, fecha: str) -> ManifestRow:
    """Fila del manifiesto para un archivo crudo ya descargado."""
    ruta = job.dest.relative_to(root).as_posix()
    size, sha = describe_file(job.dest)
    return ManifestRow(
        version=version,
        capa="raw",
        fuente=job.fuente,
        asset=asset_name("raw", ruta),
        ruta_local=ruta,
        bytes=size,
        sha256=sha,
        url_origen=full_url(job),
        parametros=params_text(job.params or {}),
        fecha_extraccion=fecha,
    )


def _data_lines(path: Path, skip_comments: bool = False) -> list[str]:
    with open(path, encoding="utf-8", errors="replace") as f:
        lines = [line.rstrip("\r\n") for line in f]
    if skip_comments:
        lines = [line for line in lines if not line.startswith("#")]
    return lines


def extract_first_csv(src: Path, dst: Path) -> None:
    """Copia a dst, byte a byte, el primer .csv del ZIP de BTS (como download_data.py)."""
    src = Path(src)
    if not zipfile.is_zipfile(src):
        raise ValueError(f"{src.name}: no es un ZIP")
    with zipfile.ZipFile(src) as zf:
        csv_names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
        if not csv_names:
            raise ValueError(f"{src.name}: el ZIP no trae ningún .csv")
        with zf.open(csv_names[0]) as fin, open(dst, "wb") as fout:
            shutil.copyfileobj(fin, fout, CHUNK_SIZE)


def validate_bts_csv(path: Path) -> None:
    """Cabecera con FlightDate y al menos una fila; solo lee el principio del archivo."""
    path = Path(path)
    with open(path, encoding="utf-8", errors="replace", newline="") as f:
        header = next(csv.reader([f.readline()]), [])
        first = f.readline().strip()
    if "FlightDate" not in header:
        raise ValueError(f"{path.name}: la cabecera no trae FlightDate")
    if not first:
        raise ValueError(f"{path.name}: sin filas de datos")


def _require_fields(path: Path, header: str, wanted: list[str]) -> None:
    """Falla nombrando el archivo y las variables pedidas que no trae la cabecera."""
    present = {name.split(" (")[0] for name in next(csv.reader([header]))}
    missing = [name for name in wanted if name not in present]
    if missing:
        raise ValueError(f"{path.name}: la cabecera no trae {', '.join(missing)}")


def validate_open_meteo_csv(path: Path) -> None:
    """Cabecera 'time,...' con todas las variables pedidas y al menos una fila después."""
    path = Path(path)
    lines = _data_lines(path)
    for i, line in enumerate(lines):
        if line.startswith("time,"):
            if any(rest.strip() for rest in lines[i + 1 :]):
                _require_fields(path, line, OPEN_METEO_HOURLY)
                return
            break
    raise ValueError(f"{path.name}: sin datos de Open-Meteo")


def validate_iem_csv(path: Path) -> None:
    """Sin las líneas '#', cabecera 'station,valid,...' con todos los campos pedidos, y filas."""
    path = Path(path)
    lines = [line for line in _data_lines(path, skip_comments=True) if line.strip()]
    if not lines or not lines[0].startswith("station,valid") or len(lines) < 2:
        raise ValueError(f"{path.name}: sin datos de IEM")
    _require_fields(path, lines[0], IEM_VARIABLES)
