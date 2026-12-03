"""
Comprobaciones de los datos ya descargados.

- `check_complete` mira que estén los 64 crudos, que no estén vacíos, que
  tengan fila en el manifiesto y que cuadren con ella en bytes y SHA-256.
- `check_curated_schema` mira que cada Parquet congelado traiga todas las
  columnas de `FEATURES_ALLOWED` (H32: una congelación anterior a un cambio de
  la lista blanca hace fallar `load_fold()` en todas las máquinas).
"""

import sys
from pathlib import Path

import pyarrow.parquet as pq

sys.path.append(str(Path(__file__).resolve().parents[2]))
from config import FEATURES_ALLOWED
from src.data.manifest import read_manifest, verify_file
from src.data.sources import FUENTES, jobs_for


def expected_paths(root: Path) -> list[str]:
    """Las 64 rutas relativas de los crudos."""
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


def missing_features(columns, allowed=FEATURES_ALLOWED) -> list[str]:
    """Variables de la lista blanca que no están en columns, ordenadas."""
    return sorted(set(allowed) - set(columns))


def check_curated_schema(splits_dir: Path, allowed=FEATURES_ALLOWED) -> list[str]:
    """Un problema por Parquet de splits_dir al que le falta alguna variable; lista vacía si todos cuadran.

    Solo lee el esquema, no las filas: sirve también para los test_*.parquet sin abrirlos.
    """
    files = sorted(Path(splits_dir).glob("*.parquet"))
    if not files:
        return [f"no hay Parquet en {splits_dir}"]
    problems = []
    for path in files:
        missing = missing_features(pq.read_schema(path).names, allowed)
        if missing:
            problems.append(f"faltan {len(missing)} variables en {path.name}: {', '.join(missing)}")
    return problems
