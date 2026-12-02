"""
Captura de los crudos desde las fuentes originales, con su manifiesto.

Baja cada archivo de BTS, Open-Meteo e IEM a una carpeta de trabajo
(data/_staging por defecto) y anota en su manifest.csv de dónde salió,
con qué parámetros, cuánto pesa y su SHA-256. Lo que ya está no se vuelve
a bajar: si algo falla, basta con repetir el mismo comando.
"""

import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

sys.path.append(str(Path(__file__).resolve().parents[2]))
from config import DATA_DIR
from src.data.manifest import ManifestRow, asset_name, merge_rows, read_manifest, write_manifest
from src.data.sources import FUENTES, SOURCE_SETTINGS, jobs_for, raw_row
from src.data.transfer import run_jobs

DEFAULT_STAGING = DATA_DIR / "_staging"
DATE_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def capture(
    fuente: str,
    destino: Path,
    version: str,
    *,
    session_factory=requests.Session,
    sleep=time.sleep,
    now=_utc_now,
) -> int:
    """Captura una fuente (o 'todo') en destino; 0 si está todo, 1 si falta algo, 2 si la versión no cuadra."""
    destino = Path(destino)
    manifest = destino / "manifest.csv"
    rows: list[ManifestRow] = []
    if manifest.exists():
        try:
            rows = read_manifest(manifest)
        except (OSError, ValueError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        if rows and rows[0].version != version:
            print(f"error: {manifest} es de {rows[0].version}, no de {version}; "
                  "una versión nueva va en otra carpeta", file=sys.stderr)
            return 2

    fuentes = FUENTES if fuente == "todo" else (fuente,)
    faltan = 0
    for f in fuentes:
        print(f"[{f}]")
        summary = run_jobs(jobs_for(f, destino), session_factory=session_factory,
                           sleep=sleep, **SOURCE_SETTINGS[f])
        print(summary.report())
        fecha = now().strftime(DATE_FORMAT)
        known = {r.asset for r in rows}
        new = [raw_row(job, destino, version, fecha) for job in summary.ok]
        new += [raw_row(job, destino, version, fecha) for job in summary.skipped
                if asset_name("raw", job.dest.name) not in known]
        rows = merge_rows(rows, new)
        destino.mkdir(parents=True, exist_ok=True)
        write_manifest(manifest, rows)
        faltan += len(summary.failed)

    if faltan:
        print(f"Faltan {faltan} archivos de {version}. Para retomar, el mismo comando: "
              f"python -m src.data capture {fuente} --version {version} --destino {destino}")
        return 1
    print(f"Captura completa. Siguiente paso: python -m src.data check --raiz {destino}")
    return 0

