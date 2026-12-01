"""
Capa `curated` de la publicación: los Parquet congelados por P14 (D15).

`python -m src.data curate` lee results/run_manifest.json y añade a
data/manifest.csv una fila por Parquet, con capa `curated` y la misma versión
que los crudos. Después se suben los archivos como assets de esa publicación,
y cualquiera los baja y verifica con `python -m src.data mount curated`.

Solo registra una congelación reproducible: hecha sobre un commit y sin cambios
sin confirmar.
"""

import json
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))
from config import DATA_DIR
from src.data.manifest import ManifestRow, asset_name, describe_file, params_text

ROOT = DATA_DIR.parent
FUENTE = "p14"
ORIGEN = "python -m src.freeze"


def curated_rows(run_manifest: Path, version: str, root: Path = ROOT, data_dir: Path = DATA_DIR) -> list[ManifestRow]:
    """Una fila por Parquet de la congelación; ValueError si no es reproducible o no cuadra."""
    run = json.loads(Path(run_manifest).read_text(encoding="utf-8"))
    if not run.get("git_commit"):
        raise ValueError("la congelación no tiene commit")
    if run.get("git_cambios_sin_confirmar") is not False:
        raise ValueError("la congelación se hizo con cambios sin confirmar (o sin poder comprobarlo): "
                         "haz commit y repite python -m src.freeze")
    if version not in run.get("data_version", ""):
        raise ValueError(f"la congelación es de {run.get('data_version')!r}, el manifiesto de {version!r}")

    rows = []
    for out in run["salidas"]:
        path = (Path(root) / out["archivo"]).resolve()
        ruta_local = path.relative_to(Path(data_dir).resolve()).as_posix()
        size, sha = describe_file(path)
        if sha != out["sha256"]:
            raise ValueError(f"{ruta_local} cambió desde la congelación")
        rows.append(ManifestRow(
            version=version, capa="curated", fuente=FUENTE, asset=asset_name("curated", ruta_local),
            ruta_local=ruta_local, bytes=size, sha256=sha, url_origen=ORIGEN,
            parametros=params_text({"git_commit": run["git_commit"], "mes": out["mes"], "conjunto": out["conjunto"],
                                    "filas": out["filas"], "decision": out["decision"]}),
            fecha_extraccion=run["created_utc"]))
    return rows
