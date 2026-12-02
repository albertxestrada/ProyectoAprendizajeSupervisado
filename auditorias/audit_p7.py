"""
Auditoria de P7 (congestion programada) sobre los CSV reales de BTS.

Uso:
    python -m auditorias.audit_p7

Mes a mes calcula add_scheduled_congestion() como lo pide el plan: el horario
es el dataset sin filtrar (todos los origenes con hubs=None, cancelados
incluidos) mas los vuelos de los meses vecinos que caen en las horas UTC del
borde. La aserción de la funcion exige que cada vuelo objetivo se cuente a si
mismo. Despues compara con dos atajos que introducen error: contar sin
cancelados (fuga) y contar solo con vuelos que salen de hubs (D5).
Escribe results/tables/p7_*.csv y results/p7_audit.md.

Responsable: Juan Camilo Bolanos
"""

from __future__ import annotations

import logging
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from config import CORE_HUBS, RAW_DIR, RESULTS_DIR, TABLES_DIR
from src.feature_engineering import CONGESTION_FEATURES, add_scheduled_congestion
from src.preprocessing import convert_crs_to_utc

log = logging.getLogger(__name__)

USECOLS = ["FlightDate", "Origin", "Dest", "CRSDepTime", "CRSArrTime", "Cancelled"]
# Un vuelo de BTS cae en el archivo de su fecha local de salida; su hora UTC
# puede estar hasta un dia antes o despues, y su llegada, un dia despues.
BORDER = pd.Timedelta(hours=36)


def _load_month(path: Path) -> pd.DataFrame:
    raw = pd.read_csv(path, usecols=USECOLS, low_memory=False)
    out = convert_crs_to_utc(raw, on_missing_timezone="quarantine")
    out = out.loc[~out["time_quarantine"], ["Origin", "Dest", "Cancelled", "CRSDep_utc", "CRSArr_utc"]]
    return out.reset_index(drop=True)


def _border(frame: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    """Vuelos de un mes vecino cuya salida o llegada cae en [start, end]."""
    keep = frame["CRSDep_utc"].between(start, end) | frame["CRSArr_utc"].between(start, end)
    return frame[keep]


def run(bts_dir: Path = RAW_DIR / "bts", tables_dir: Path = TABLES_DIR) -> dict:
    files = sorted(bts_dir.glob("on_time_*.csv"))
    if not files:
        raise FileNotFoundError(f"No hay CSV de BTS en {bts_dir}")
    tables_dir.mkdir(parents=True, exist_ok=True)
    hubs = set(CORE_HUBS)

    rows, samples = [], []
    seconds = 0.0
    previous, current = None, _load_month(files[0])
    for i, path in enumerate(files):
        month = path.stem.replace("on_time_", "").replace("_", "-")
        log.info("P7 %s", month)
        following = _load_month(files[i + 1]) if i + 1 < len(files) else None

        first = min(current["CRSDep_utc"].min(), current["CRSArr_utc"].min())
        last = max(current["CRSDep_utc"].max(), current["CRSArr_utc"].max())
        parts = [current]
        if previous is not None:
            parts.insert(0, _border(previous, first - BORDER, first + BORDER))
        if following is not None:
            parts.append(_border(following, last - BORDER, last + BORDER))
        schedule = pd.concat(parts, ignore_index=True)

        targets = current[current["Origin"].isin(hubs)]
        started = time.perf_counter()
        full = add_scheduled_congestion(targets, schedule=schedule)  # aserción incluida
        seconds += time.perf_counter() - started

        cancelled = schedule["Cancelled"].fillna(0).eq(1)
        operated = full["Cancelled"].fillna(0).ne(1)
        no_cancel = add_scheduled_congestion(targets[operated], schedule=schedule[~cancelled])
        hub_only = add_scheduled_congestion(targets, schedule=schedule[schedule["Origin"].isin(hubs)])
        month_only = add_scheduled_congestion(targets, schedule=current)

        f_op = full.loc[operated]
        rows.append({
            "mes": month,
            "vuelos_hub": len(full),
            "horario": len(schedule),
            "cancelados_en_horario": int(cancelled.sum()),
            "origen_media": round(full["hour_congestion_origin"].mean(), 3),
            "destino_media": round(full["hour_congestion_dest"].mean(), 3),
            "difieren_sin_cancelados": int(
                (f_op[CONGESTION_FEATURES] != no_cancel[CONGESTION_FEATURES]).any(axis=1).sum()
            ),
            "destino_media_solo_hubs": round(hub_only["hour_congestion_dest"].mean(), 3),
            "difieren_sin_meses_vecinos": int(
                (full[CONGESTION_FEATURES] != month_only[CONGESTION_FEATURES]).any(axis=1).sum()
            ),
        })
        samples.append(full[CONGESTION_FEATURES].sample(n=min(20_000, len(full)), random_state=0))
        previous, current = current, following

    by_month = pd.DataFrame(rows)
    by_month.to_csv(tables_dir / "p7_congestion_by_month.csv", index=False)
    describe = pd.concat(samples).describe(percentiles=[0.1, 0.5, 0.9, 0.99]).T.round(2)
    describe.to_csv(tables_dir / "p7_congestion_describe.csv")

    w = by_month["vuelos_hub"]
    summary = {
        "meses": len(files),
        "primer_mes": by_month["mes"].iloc[0],
        "ultimo_mes": by_month["mes"].iloc[-1],
        "vuelos_hub": int(w.sum()),
        "horario": int(by_month["horario"].sum()),
        "cancelados": int(by_month["cancelados_en_horario"].sum()),
        "difieren_sin_cancelados": int(by_month["difieren_sin_cancelados"].sum()),
        "difieren_sin_meses_vecinos": int(by_month["difieren_sin_meses_vecinos"].sum()),
        "destino_media": float(np.average(by_month["destino_media"], weights=w)),
        "destino_media_solo_hubs": float(np.average(by_month["destino_media_solo_hubs"], weights=w)),
        "segundos": seconds,
        "describe": describe,
    }
    _write_markdown(summary, RESULTS_DIR / "p7_audit.md")
    return summary


def _write_markdown(s: dict, path: Path) -> None:
    pct = lambda n: f"{100 * n / s['vuelos_hub']:.2f} %"  # noqa: E731
    desc_lines = "\n".join(
        f"| `{name}` | {r['mean']:.1f} | {r['10%']:.0f} | {r['50%']:.0f} | {r['90%']:.0f} | {r['99%']:.0f} |"
        for name, r in s["describe"].iterrows()
    )
    text = f"""# Auditoría P7 sobre los datos reales

Generado por `python -m auditorias.audit_p7` el {datetime.now():%Y-%m-%d}.
Datos: {s['meses']} meses de BTS ({s['primer_mes']} a {s['ultimo_mes']}). Objetivo: los
{s['vuelos_hub']:,} vuelos que salen de los 20 hubs. Horario con el que se cuenta, sumado
mes a mes (los bordes se repiten en dos meses): {s['horario']:,} vuelos programados
(todos los orígenes, {s['cancelados']:,} cancelados incluidos).

**Hecho cuando.** El conteo se hizo sobre el dataset sin filtrar y la aserción
de `add_scheduled_congestion()` pasó en todos los meses: cada vuelo objetivo
está en el horario y se cuenta a sí mismo.

| Atajo | Vuelos con algún conteo distinto |
|---|---|
| Contar después de quitar los cancelados (fuga) | {s['difieren_sin_cancelados']:,} ({pct(s['difieren_sin_cancelados'])}) |
| Contar sin los bordes de los meses vecinos | {s['difieren_sin_meses_vecinos']:,} ({pct(s['difieren_sin_meses_vecinos'])}) |

Contar solo con vuelos que salen de hubs (D5) baja la congestión media en
destino de {s['destino_media']:.1f} a {s['destino_media_solo_hubs']:.1f} vuelos por hora.

**Tiempo de cálculo:** {s['segundos']:.0f} s para los {s['meses']} meses.

### Distribución (muestra de vuelos de hubs)

| Variable | Media | P10 | Mediana | P90 | P99 |
|---|---|---|---|---|---|
{desc_lines}

Detalle por mes en `results/tables/p7_congestion_by_month.csv`.
"""
    path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    result = run()
    print(f"Listo: {result['vuelos_hub']:,} vuelos. Resumen en results/p7_audit.md")
