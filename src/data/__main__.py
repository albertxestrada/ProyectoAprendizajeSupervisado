"""Punto de entrada: `python -m src.data mount|capture|check` (ver src/data/__init__.py)."""

import argparse
import shutil
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))
from config import DATA_DIR
from src.data.capture import DEFAULT_STAGING, capture
from src.data.checks import check_complete, check_curated_schema
from src.data.curated import curated_rows
from src.data.manifest import CAPAS, read_manifest, write_manifest
from src.data.mount import DEFAULT_DESTINO, DEFAULT_MANIFEST, fetch_jobs, stale_files
from src.data.sources import FUENTES
from src.data.transfer import run_jobs


def mount(args) -> int:
    """Baja la capa pedida y verifica cada archivo; lo que ya cuadra no se baja.

    Si todo cuadra y la capa incluye raw, borra lo demás que haya en las carpetas
    de sus fuentes: así solo quedan los archivos de la versión.
    """
    try:
        rows = read_manifest(args.manifiesto)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    version = rows[0].version if rows else "(manifiesto vacío)"
    destino = args.destino.resolve()
    copia = destino / "manifest.csv"
    if copia != Path(args.manifiesto).resolve():
        # check --raiz busca el manifiesto junto a raw/.
        destino.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(args.manifiesto, copia)
    summary = run_jobs(fetch_jobs(rows, args.capa, destino), workers=4)
    print(summary.report())
    if summary.failed:
        print(f"Faltan {len(summary.failed)} archivos de {version}. "
              "Basta con volver a correr el mismo comando: solo baja lo que falta.")
        return summary.exit_code
    if args.capa in ("raw", "todo"):
        stale = stale_files(rows, destino)
        for path in stale:
            path.unlink()
            print(f"borrado {path}")
        if stale:
            print(f"borrados {len(stale)} archivos que {version} no trae")
    if args.capa in ("curated", "todo") and any(r.capa == "curated" for r in rows):
        problems = check_curated_schema(destino / "processed" / "splits")
        for p in problems:
            print(p)
        if problems:
            print(f"La capa curated de {version} no cumple FEATURES_ALLOWED: hay que volver a congelar (H32).")
            return 1
    return summary.exit_code


def capture_cmd(args) -> int:
    """Baja de las fuentes originales a la carpeta de trabajo y escribe su manifiesto."""
    return capture(args.fuente, args.destino.resolve(), args.version)


def check(args) -> int:
    """Lista los problemas de los crudos; sale con 1 si hay alguno."""
    raiz = args.raiz.resolve()
    problems = check_complete(raiz)
    for p in problems:
        print(p)
    if problems:
        print(f"{len(problems)} problemas en {raiz}")
        return 1
    print(f"completo: {raiz}")
    return 0


def curate(args) -> int:
    """Añade al manifiesto la capa curated con los Parquet de la última congelación."""
    try:
        old = read_manifest(args.manifiesto)
        version = old[0].version
        new = curated_rows(args.ejecucion, version)
    except (OSError, ValueError, IndexError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    write_manifest(args.manifiesto, [r for r in old if r.capa != "curated"] + new)
    print(f"{len(new)} archivos de la capa curated en {args.manifiesto} ({version}).")
    print(f"Súbelos como assets de la publicación {version}, con estos nombres:")
    for r in new:
        print(f"  {r.asset}  <-  data/{r.ruta_local}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m src.data",
                                     description="Montar, capturar y comprobar los datos del proyecto.")
    sub = parser.add_subparsers(dest="orden", required=True)

    m = sub.add_parser("mount", help="baja la publicación datos-vN, la verifica contra el manifiesto "
                                    "y borra de sus carpetas lo que esa versión no trae")
    m.add_argument("capa", nargs="?", choices=[*CAPAS, "todo"], default="raw",
                   help="capa a montar (por defecto: raw)")
    m.add_argument("--destino", type=Path, default=DEFAULT_DESTINO,
                   help="carpeta donde quedan las capas, como raw/ (por defecto: data/)")
    m.add_argument("--manifiesto", type=Path, default=DEFAULT_MANIFEST,
                   help="manifiesto de la versión (por defecto: data/manifest.csv)")
    m.set_defaults(run=mount)

    k = sub.add_parser("capture", help="baja los crudos de las fuentes originales y escribe su manifiesto")
    k.add_argument("fuente", nargs="?", choices=[*FUENTES, "todo"], default="todo",
                   help="fuente a capturar (por defecto: todo)")
    k.add_argument("--version", required=True, help="versión de la publicación, p. ej. datos-v2")
    k.add_argument("--destino", type=Path, default=DEFAULT_STAGING,
                   help="carpeta de trabajo con raw/ y manifest.csv (por defecto: data/_staging)")
    k.set_defaults(run=capture_cmd)

    c = sub.add_parser("check", help="comprueba que estén todos los crudos y cuadren con el manifiesto")
    c.add_argument("--raiz", type=Path, default=DATA_DIR,
                   help="carpeta con manifest.csv y raw/ (por defecto: data/)")
    c.set_defaults(run=check)

    u = sub.add_parser("curate", help="añade al manifiesto los Parquet congelados por P14 (capa curated)")
    u.add_argument("--ejecucion", type=Path, default=DATA_DIR.parent / "results" / "run_manifest.json",
                   help="manifiesto de ejecución de python -m src.freeze")
    u.add_argument("--manifiesto", type=Path, default=DEFAULT_MANIFEST)
    u.set_defaults(run=curate)

    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
