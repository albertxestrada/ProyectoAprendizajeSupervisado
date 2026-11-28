"""
Comprobación de los crudos ya descargados: `check_complete` mira que estén los
63 archivos, que no estén vacíos, que tengan fila en el manifiesto y que
cuadren con ella en bytes y SHA-256.
"""

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))
from src.data.manifest import read_manifest, verify_file
from src.data.sources import FUENTES, jobs_for


def expected_paths(root: Path) -> list[str]:
    """Las 63 rutas relativas de los crudos."""
    return [job.dest.relative_to(root).as_posix() for f in FUENTES for job in jobs_for(f, root)]


def check_complete(root: Path) -> list[str]:
    """Problemas encontrados, uno por línea; lista vacía si todo está."""
    root = Path(root)
    problems = []
    try:
        rows = {r.ruta_local: r for r in read_manifest(root / "manifest.csv")}
    except FileNotFoundError:
        problems.append("falta manifest.csv")
        rows = None
    except (OSError, ValueError) as exc:
        problems.append(f"manifiesto inválido: {exc}")
        rows = None

    for ruta in expected_paths(root):
        path = root / ruta
        if not path.is_file():
            problems.append(f"falta {ruta}")
            continue
        if path.stat().st_size == 0:
            problems.append(f"vacío {ruta}")
            continue
        if rows is not None:
            row = rows.get(ruta)
            if row is None:
                problems.append(f"sin fila {ruta}")
            elif not verify_file(path, row.bytes, row.sha256):
                problems.append(f"no coincide {ruta}")
    return problems
