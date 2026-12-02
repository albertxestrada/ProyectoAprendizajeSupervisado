"""
Auditoria de P9 (clima observado, IEM ASOS/METAR) sobre los datos reales.

Uso:
    python -m auditorias.audit_p9

Prepara los METAR de los 20 hubs y los cruza mes a mes con los vuelos que salen
de hubs, en origen y en destino, con el ultimo reporte estrictamente anterior a
T_corte. join_metar() falla si algun reporte usado no es anterior al corte
(hecho cuando de P9). Mide cobertura, antiguedad, ausencias, valores recortados
y la senal de techo, visibilidad y tormenta. Escribe results/tables/p9_*.csv y
results/p9_audit.md.

Responsable: Juan Camilo Bolanos
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from config import (CEILING_UNLIMITED_FT, CORE_HUBS, DATA_DIR, METAR_CONTINUOUS,
                    METAR_TOLERANCE_H, RESULTS_DIR, TABLES_DIR, VSBY_MAX_SM)
from src.data.load import load_iem
from src.preprocessing import convert_crs_to_utc, join_metar, prepare_metar

log = logging.getLogger(__name__)

USECOLS = ["FlightDate", "Origin", "Dest", "CRSDepTime", "CRSArrTime", "ArrDelay", "Cancelled", "Diverted"]


def _iem_checks(iem: pd.DataFrame, metar: pd.DataFrame) -> dict:
    heights = pd.concat([pd.to_numeric(iem[f"skyl{i}"], errors="coerce") for i in range(1, 5)])
    return {
        "reportes": len(iem),
        "duplicados": metar.attrs.get("metar_duplicates_dropped", 0),
        "madis": int(iem["metar"].astype("string").str.contains("MADISHF", regex=False).sum())
                 if "metar" in iem.columns else 0,
        "hubs": iem["station"].nunique(),
        "inicio": iem["time"].min(),
        "fin": iem["time"].max(),
        "vsby_recortada": int((pd.to_numeric(iem["vsby"], errors="coerce") > VSBY_MAX_SM).sum()),
        "capas_sobre_tope": int((heights > CEILING_UNLIMITED_FT).sum()),
        "sin_cielo": int(metar["sky_cover"].isna().sum()),
        "techo_ilimitado": float((metar["ceiling_ft"] == CEILING_UNLIMITED_FT).mean()),
    }


def run(raiz: Path = DATA_DIR, tables_dir: Path = TABLES_DIR) -> dict:
    tables_dir.mkdir(parents=True, exist_ok=True)
    iem = load_iem(raiz)
    metar = prepare_metar(iem)
    summary = {"iem": _iem_checks(iem, metar)}
    hubs = set(CORE_HUBS)

    rows, ages, missing, signal = [], [], [], []
    for path in sorted((Path(raiz) / "raw" / "bts").glob("on_time_*.csv")):
        month = path.stem.replace("on_time_", "").replace("_", "-")
        log.info("P9 %s", month)
        raw = pd.read_csv(path, usecols=USECOLS, low_memory=False)
        raw = raw[raw["Origin"].isin(hubs)]
        flights = convert_crs_to_utc(raw, on_missing_timezone="quarantine")
        flights = flights.loc[~flights["time_quarantine"]].reset_index(drop=True)
        joined = join_metar(flights, metar)   # aserción del hecho cuando incluida
        cov = joined.attrs["metar_coverage"]
        rows.append({
            "mes": month,
            "vuelos_hub": len(joined),
            "con_origen": cov["origin"],
            "con_destino": cov["dest"],
            "destino_hub": int(joined["Dest"].isin(hubs).sum()),
        })
        ages.append(joined["metar_age_min_origin"].dropna())
        missing.append(joined[[f"{c}_metar_origin_was_missing" for c in METAR_CONTINUOUS]].sum())
        operated = joined["Cancelled"].fillna(0).ne(1) & joined["Diverted"].fillna(0).ne(1)
        op = joined[operated & joined["metar_age_min_origin"].notna()]
        signal.append(pd.DataFrame({
            "retraso": pd.to_numeric(op["ArrDelay"], errors="coerce").ge(15),
            "techo_bajo": op["ceiling_ft_metar_origin"] < 1000,
            "visib_baja": op["vsby_metar_origin"] < 3,
            "tormenta": op["wx_thunder_metar_origin"] == 1,
        }))

    by_month = pd.DataFrame(rows)
    by_month.to_csv(tables_dir / "p9_metar_join_by_month.csv", index=False)
    age = pd.concat(ages)
    miss = pd.concat(missing, axis=1).sum(axis=1)
    sig = pd.concat(signal, ignore_index=True)
    total = int(by_month["vuelos_hub"].sum())
    effects = {}
    for name in ("techo_bajo", "visib_baja", "tormenta"):
        flag = sig[name]
        effects[name] = (int(flag.sum()), float(sig.loc[flag, "retraso"].mean()), float(sig.loc[~flag, "retraso"].mean()))
    pd.DataFrame(effects, index=["vuelos", "tasa_si", "tasa_no"]).T.to_csv(tables_dir / "p9_signal.csv")
    summary.update({
        "meses": len(by_month),
        "vuelos_hub": total,
        "con_origen": int(by_month["con_origen"].sum()),
        "con_destino": int(by_month["con_destino"].sum()),
        "destino_hub": int(by_month["destino_hub"].sum()),
        "edad": age.describe(percentiles=[0.5, 0.9, 0.99]),
        "ausentes": (miss / total).sort_values(ascending=False),
        "senal": effects,
    })
    _write_markdown(summary, RESULTS_DIR / "p9_audit.md")
    return summary


def _write_markdown(s: dict, path: Path) -> None:
    i = s["iem"]
    pct = lambda n, d: f"{100 * n / d:.2f} %"  # noqa: E731
    e = s["edad"]
    miss = "\n".join(f"| `{c.removesuffix('_metar_origin_was_missing')}` | {100 * v:.2f} % |"
                     for c, v in s["ausentes"].items())
    names = {"techo_bajo": "Techo < 1.000 ft", "visib_baja": "Visibilidad < 3 millas", "tormenta": "Tormenta (TS)"}
    sig = "\n".join(f"| {names[k]} | {n:,} | {100 * si:.1f} % | {100 * no:.1f} % |"
                    for k, (n, si, no) in s["senal"].items())
    text = f"""# Auditoría P9 sobre los datos reales

Generado por `python -m auditorias.audit_p9` el {datetime.now():%Y-%m-%d}, con los CSV de `data/raw`.

## METAR de IEM

- **Cobertura:** {i['hubs']} hubs, {i['reportes']:,} reportes, de {i['inicio']:%Y-%m-%d %H:%M} a {i['fin']:%Y-%m-%d %H:%M} UTC.
- **Duplicados (A06):** {i['duplicados']} reportes repiten estación y minuto; se conserva el más
  completo. En IEM hay {i['madis']} copias `MADISHF` (AUTO de MADIS); en `datos-v2` son justo las repetidas (H19).
- **Recortes:** {i['vsby_recortada']} reportes con visibilidad mayor de {VSBY_MAX_SM} millas, y {i['capas_sobre_tope']}
  capas de nubes por encima de {CEILING_UNLIMITED_FT:,} ft. Quedan en el tope.
- **Cielo:** {i['sin_cielo']} reportes sin informe de cielo (techo vacío); el {100 * i['techo_ilimitado']:.1f} % no tiene
  capa BKN, OVC ni VV (techo ilimitado).

## Cruce con los vuelos de hubs

{s['vuelos_hub']:,} vuelos que salen de los 20 hubs ({s['meses']} meses de BTS). Para cada lado, el último
METAR estrictamente anterior a T_corte, como mucho {METAR_TOLERANCE_H} h antes.

| Medida | Vuelos |
|---|---|
| Con METAR en origen | {s['con_origen']:,} ({pct(s['con_origen'], s['vuelos_hub'])}) |
| Con METAR en destino | {s['con_destino']:,} ({pct(s['con_destino'], s['vuelos_hub'])}) |
| Con destino en un hub | {s['destino_hub']:,} ({pct(s['destino_hub'], s['vuelos_hub'])}) |

**Hecho cuando:** `join_metar()` comprueba que todo reporte usado es anterior a T_corte;
pasó en los {s['meses']} meses.

**Antigüedad del reporte en origen:** mediana {e['50%']:.0f} min, P90 {e['90%']:.0f} min,
P99 {e['99%']:.0f} min, máximo {e['max']:.0f} min.

### Ausencias en origen (`_was_missing`)

| Variable | Vuelos sin valor |
|---|---|
{miss}

### Señal (vuelos operados con METAR en origen)

| Condición en origen | Vuelos | Se retrasan si se da | Si no |
|---|---|---|---|
{sig}

Detalle por mes en `results/tables/p9_metar_join_by_month.csv`; señal en `results/tables/p9_signal.csv`.
"""
    path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    result = run()
    print(f"Listo: {result['vuelos_hub']:,} vuelos. Resumen en results/p9_audit.md")
