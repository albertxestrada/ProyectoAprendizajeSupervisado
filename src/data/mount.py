"""
Descarga del equipo: los archivos de una publicación datos-vN de GitHub,
verificados contra los bytes y el SHA-256 del manifiesto.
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
