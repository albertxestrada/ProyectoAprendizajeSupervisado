"""
Manifiesto de datos: una fila por archivo publicado en datos-vN.

Cada fila dice de dónde salió el archivo, con qué parámetros, cuánto pesa
y su SHA-256, para poder verificar cualquier copia local.
"""

import csv
import hashlib
import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Iterable

COLUMNS = (
    "version",
    "capa",
    "fuente",
    "asset",
    "ruta_local",
    "bytes",
    "sha256",
    "url_origen",
    "parametros",
    "fecha_extraccion",
)
CAPAS = ("raw", "curated")


@dataclass(frozen=True)
class ManifestRow:
    version: str
    capa: str
    fuente: str
    asset: str
    ruta_local: str
    bytes: int
    sha256: str
    url_origen: str
    parametros: str
    fecha_extraccion: str


def asset_name(capa: str, ruta_local: str) -> str:
    """Nombre del asset en la publicación: capa + nombre del archivo."""
    return f"{capa}.{Path(ruta_local).name}"


def params_text(params: dict) -> str:
    """JSON estable: mismas claves, mismo texto."""
    return json.dumps(params, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


HASH_CHUNK = 1024 * 1024


def sha256_of(path: Path, on_bytes: Callable[[int], None] | None = None) -> str:
    """SHA-256 leído por trozos; on_bytes recibe cuántos bytes lleva cada trozo."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(HASH_CHUNK):
            h.update(chunk)
            if on_bytes is not None:
                on_bytes(len(chunk))
    return h.hexdigest()


def describe_file(path: Path) -> tuple[int, str]:
    """(bytes, sha256) de un archivo."""
    return Path(path).stat().st_size, sha256_of(path)


def verify_file(
    path: Path,
    expected_bytes: int,
    expected_sha256: str,
    on_bytes: Callable[[int], None] | None = None,
) -> bool:
    """True si el archivo existe con el tamaño y el hash esperados."""
    path = Path(path)
    if not path.is_file() or path.stat().st_size != expected_bytes:
        return False
    return sha256_of(path, on_bytes) == expected_sha256


def read_manifest(path: Path) -> list[ManifestRow]:
    """Lee y valida el manifiesto; ValueError si no es coherente."""
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if tuple(reader.fieldnames or ()) != COLUMNS:
            raise ValueError(f"{path}: cabecera {reader.fieldnames}, se esperaba {list(COLUMNS)}")
        rows = [ManifestRow(**{**rec, "bytes": int(rec["bytes"])}) for rec in reader]

    assets = [r.asset for r in rows]
    repeated = sorted({a for a in assets if assets.count(a) > 1})
    if repeated:
        raise ValueError(f"{path}: asset repetido {repeated}")
    versions = sorted({r.version for r in rows})
    if len(versions) > 1:
        raise ValueError(f"{path}: mezcla versiones {versions}")
    bad_layers = sorted({r.capa for r in rows} - set(CAPAS))
    if bad_layers:
        raise ValueError(f"{path}: capa no válida {bad_layers}")
    return rows


def write_manifest(path: Path, rows: Iterable[ManifestRow]) -> None:
    """Escribe el manifiesto ordenado por (capa, ruta_local), vía .part."""
    path = Path(path)
    part = path.with_name(path.name + ".part")
    ordered = sorted(rows, key=lambda r: (r.capa, r.ruta_local))
    with open(part, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        for row in ordered:
            writer.writerow(asdict(row))
    os.replace(part, path)


def merge_rows(old: list[ManifestRow], new: list[ManifestRow]) -> list[ManifestRow]:
    """Une por asset; si se repite, gana la fila de new."""
    merged = {r.asset: r for r in old}
    merged.update({r.asset: r for r in new})
    return list(merged.values())
