"""
Descarga del equipo: los archivos de una publicación datos-vN de GitHub,
verificados contra los bytes y el SHA-256 del manifiesto. Lo demás que haya
en las carpetas de sus fuentes sobra y se borra.
"""

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))
from config import DATA_DIR
from src.data.manifest import CAPAS, ManifestRow
from src.data.transfer import Job

RELEASE_REPO = "albertxestrada/ProyectoAprendizajeSupervisado"
DEFAULT_DESTINO = DATA_DIR
DEFAULT_MANIFEST = DATA_DIR / "manifest.csv"


def release_url(version: str, asset: str) -> str:
    return f"https://github.com/{RELEASE_REPO}/releases/download/{version}/{asset}"


def fetch_jobs(rows: list[ManifestRow], capa: str, destino: Path) -> list[Job]:
    """Un trabajo por fila de la capa pedida (`raw`, `curated` o `todo`)."""
    if capa not in (*CAPAS, "todo"):
        raise ValueError(f"capa desconocida {capa!r}: se espera raw, curated o todo")
    return [
        Job(
            url=release_url(r.version, r.asset),
            dest=Path(destino) / r.ruta_local,
            fuente=r.fuente,
            expected_bytes=r.bytes,
            expected_sha256=r.sha256,
        )
        for r in rows
        if capa == "todo" or r.capa == capa
    ]


KEEP_NAMES = {".gitkeep"}  # git sigue las carpetas vacías por este archivo


def stale_files(rows: list[ManifestRow], destino: Path) -> list[Path]:
    """Archivos de las carpetas raw/<fuente> de la versión que su manifiesto no trae.

    Solo mira las fuentes que el manifiesto nombra: uno vacío no borra nada, y
    raw/ (donde vive download_data.py) y las demás capas no se tocan.
    """
    raw = [r for r in rows if r.capa == "raw"]
    keep = {Path(destino) / r.ruta_local for r in raw}
    stale = []
    for fuente in sorted({r.fuente for r in raw}):
        carpeta = Path(destino) / "raw" / fuente
        stale += sorted(p for p in carpeta.rglob("*")
                        if p.is_file() and p.name not in KEEP_NAMES and p not in keep)
    return stale
