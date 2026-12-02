"""
Tabla única de aeropuertos (B3): data/reference/airports.csv.

Uso, desde la raíz:
    python -m src.data.reference                  # descarga OurAirports y reescribe la tabla
    python -m src.data.reference --ourairports F  # con un airports.csv de OurAirports ya bajado

Columnas: iata, icao, timezone, lat, lon, faa_size, state, city.
- timezone, state y city: los que ya tiene la tabla (P4); no se tocan.
- icao, lat, lon: de OurAirports (dominio público). Se cruza por iata_code y,
  si no aparece, por el identificador «K» + IATA (PBI figura hoy como DJT, pero
  su identificador sigue siendo KPBI). El ICAO es ese identificador.
  Los 20 hubs conservan sus coordenadas: con ellas se capturó Open-Meteo en
  datos-v2 y cambiarlas cambiaría la consulta del manifiesto.
- faa_size: categoría FAA (large, medium, small, nonhub) con los umbrales de
  49 U.S.C. § 47102 (1 %, 0,25 % y 0,05 % del total), aplicados a la cuota de
  salidas en BTS del primer año de datos (FAA_SIZE_START a FAA_SIZE_END). Es un
  sustituto de los embarques oficiales, que la FAA no deja descargar de forma
  automática (D12). Ese año cae dentro de train: no mira el periodo de prueba.

load_airports() lee la tabla; la usan la captura, preprocessing y
feature_engineering. Nadie más define coordenadas.
"""

from __future__ import annotations

import argparse
import hashlib
import logging
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

import pandas as pd
import requests

sys.path.append(str(Path(__file__).resolve().parents[2]))
from config import AIRPORTS_REF_PATH, CORE_HUBS, DATA_DIR, RAW_DIR

log = logging.getLogger(__name__)

OURAIRPORTS_URL = "https://davidmegginson.github.io/ourairports-data/airports.csv"
FAA_SIZE_START = "2024-02-01"
FAA_SIZE_END = "2025-01-31"
# 49 U.S.C. § 47102: cuota mínima del total nacional para cada categoría.
FAA_SIZE_THRESHOLDS = [("large", 0.01), ("medium", 0.0025), ("small", 0.0005), ("nonhub", 0.0)]
FAA_SIZE_ORDINAL = {"nonhub": 0, "small": 1, "medium": 2, "large": 3}
COLUMNS = ["iata", "icao", "timezone", "lat", "lon", "faa_size", "state", "city"]


@lru_cache(maxsize=4)
def _read(path: str) -> pd.DataFrame:
    return pd.read_csv(path, dtype={"iata": str, "icao": str, "timezone": str, "faa_size": str,
                                    "state": str, "city": str}, keep_default_na=False, na_values=[""])


def load_airports(path: Path = AIRPORTS_REF_PATH) -> pd.DataFrame:
    """La tabla de aeropuertos, indexada por IATA."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"No se encuentra la referencia de aeropuertos: {path}")
    return _read(str(path.resolve())).set_index("iata", drop=False)


def airport_coords(iatas=None, path: Path = AIRPORTS_REF_PATH) -> dict[str, tuple[float, float]]:
    """{IATA: (lat, lon)} de la tabla; por defecto, todos los que tienen coordenadas."""
    ref = load_airports(path).dropna(subset=["lat", "lon"])
    if iatas is not None:
        missing = sorted(set(iatas) - set(ref.index))
        if missing:
            raise ValueError("Aeropuertos sin coordenadas en airports.csv: " + ", ".join(missing))
        ref = ref.loc[list(iatas)]
    return {k: (float(r.lat), float(r.lon)) for k, r in ref.iterrows()}


def airport_icao(iatas, path: Path = AIRPORTS_REF_PATH) -> dict[str, str]:
    """{IATA: ICAO} de la tabla. Falla si alguno no está o no tiene ICAO.

    No se deduce como «K» + IATA: no vale fuera del territorio continental
    (ANC → PANC, HNL → PHNL, SJU → TJSJ) ni en aeropuertos cuyo ICAO no repite
    el IATA (AZA → KIWA, CLD → KCRQ).
    """
    ref = load_airports(path)
    iatas = list(iatas)
    missing = sorted(i for i in set(iatas) if i not in ref.index or pd.isna(ref.at[i, "icao"]))
    if missing:
        raise ValueError("Aeropuertos sin ICAO en airports.csv: " + ", ".join(missing))
    return {i: str(ref.at[i, "icao"]) for i in iatas}


def match_ourairports(iatas: list[str], ourairports: pd.DataFrame) -> pd.DataFrame:
    """icao, lat y lon de OurAirports para cada IATA: por iata_code o por ident «K»+IATA."""
    oa = ourairports
    by_iata = oa.dropna(subset=["iata_code"]).drop_duplicates("iata_code").set_index("iata_code")
    by_ident = oa.drop_duplicates("ident").set_index("ident")
    rows = []
    for iata in iatas:
        if iata in by_iata.index:
            r, how = by_iata.loc[iata], "iata_code"
            icao = r["icao_code"] if pd.notna(r["icao_code"]) else r["ident"]
        elif f"K{iata}" in by_ident.index:
            r, how = by_ident.loc[f"K{iata}"], "ident"
            icao = f"K{iata}"
        else:
            rows.append({"iata": iata, "icao": pd.NA, "lat": float("nan"), "lon": float("nan"), "cruce": "sin cruce"})
            continue
        rows.append({"iata": iata, "icao": icao, "lat": float(r["latitude_deg"]),
                     "lon": float(r["longitude_deg"]), "cruce": how})
    return pd.DataFrame(rows).set_index("iata")


def faa_size_from_departures(departures: pd.Series) -> pd.Series:
    """Categoría FAA por cuota del total de salidas (umbrales de 49 U.S.C. § 47102)."""
    share = departures / departures.sum()
    size = pd.Series("nonhub", index=departures.index, dtype=object)
    for name, threshold in reversed(FAA_SIZE_THRESHOLDS[:-1]):
        size[share >= threshold] = name
    return size


def bts_departures(bts_dir: Path = RAW_DIR / "bts", start: str = FAA_SIZE_START,
                   end: str = FAA_SIZE_END) -> pd.Series:
    """Salidas programadas por aeropuerto de origen entre start y end (todos los orígenes)."""
    first, last = start[:7], end[:7]
    files = [p for p in sorted(Path(bts_dir).glob("on_time_*.csv"))
             if first <= p.stem.replace("on_time_", "").replace("_", "-") <= last]
    if not files:
        raise FileNotFoundError(f"No hay CSV de BTS entre {first} y {last} en {bts_dir}")
    counts = pd.concat([pd.read_csv(p, usecols=["Origin"])["Origin"].value_counts() for p in files], axis=1)
    return counts.sum(axis=1).astype("int64")


def build(ref: pd.DataFrame, ourairports: pd.DataFrame, departures: pd.Series) -> tuple[pd.DataFrame, dict]:
    """Completa icao, lat, lon y faa_size. Los hubs conservan sus coordenadas."""
    out = ref.copy().set_index("iata", drop=False)
    matched = match_ourairports(list(out.index), ourairports)
    hubs = out.index.isin(CORE_HUBS)
    for col in ("icao", "lat", "lon"):
        keep = hubs & out[col].notna()
        out[col] = out[col].where(keep, matched[col])
    out["faa_size"] = faa_size_from_departures(departures).reindex(out.index).fillna("nonhub")
    report = {
        "aeropuertos": len(out),
        "por_iata_code": int((matched["cruce"] == "iata_code").sum()),
        "por_ident": sorted(matched.index[matched["cruce"] == "ident"]),
        "sin_cruce": sorted(matched.index[matched["cruce"] == "sin cruce"]),
        "faa_size": out["faa_size"].value_counts().to_dict(),
    }
    return out.reset_index(drop=True)[COLUMNS], report


def _download(dest: Path) -> Path:
    resp = requests.get(OURAIRPORTS_URL, timeout=120)
    resp.raise_for_status()
    dest.write_bytes(resp.content)
    return dest


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Completa data/reference/airports.csv (B3)")
    parser.add_argument("--ourairports", type=Path, help="airports.csv de OurAirports ya descargado")
    parser.add_argument("--raiz", type=Path, default=DATA_DIR, help="raíz con raw/bts")
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as tmp:
        src = args.ourairports or _download(Path(tmp) / "ourairports.csv")
        sha = hashlib.sha256(Path(src).read_bytes()).hexdigest()
        oa = pd.read_csv(src, keep_default_na=False, na_values=[""], low_memory=False)
    ref = pd.read_csv(AIRPORTS_REF_PATH, dtype=str, keep_default_na=False, na_values=[""])
    table, report = build(ref, oa, bts_departures(Path(args.raiz) / "raw" / "bts"))
    if report["sin_cruce"]:
        print(f"error: sin coordenadas en OurAirports: {report['sin_cruce']}", file=sys.stderr)
        return 1
    table.to_csv(AIRPORTS_REF_PATH, index=False)
    _read.cache_clear()
    print(f"OurAirports {OURAIRPORTS_URL} sha256 {sha}")
    print(report)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    raise SystemExit(main())
