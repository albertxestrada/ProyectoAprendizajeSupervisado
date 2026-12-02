"""
Auditoria de P6 (ventana de retrasos recientes) sobre los CSV reales de BTS.

Uso:
    python -m auditorias.audit_p6

Mes a mes calcula recent_delays() como lo pide el plan: llegadas de todos los
origenes (hubs=None), cancelados incluidos y la cola del mes anterior. Despues
compara con lo que saldria si solo se hubieran cargado vuelos que salen de los
hubs (D5). Escribe results/tables/p6_*.csv y results/p6_audit.md.

Responsable: Juan Camilo Bolanos
"""

from __future__ import annotations

import logging
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from config import CORE_HUBS, PREDICTION_HORIZON_H, RAW_DIR, RECENT_DELAY_WINDOW_H, RESULTS_DIR, TABLES_DIR
from src.feature_engineering import recent_delays
from src.preprocessing import convert_crs_to_utc

log = logging.getLogger(__name__)

USECOLS = [
    "FlightDate", "Reporting_Airline", "Origin", "Dest",
    "CRSDepTime", "CRSArrTime", "ArrDelay", "Cancelled", "Diverted",
]
FEATURES = ["recent_flight_count", "recent_delay_median", "recent_delay_rate"]


def _load_month(path: Path) -> pd.DataFrame:
    raw = pd.read_csv(path, usecols=USECOLS, low_memory=False)
    out = convert_crs_to_utc(raw, on_missing_timezone="quarantine")
    return out.loc[~out["time_quarantine"], USECOLS + ["CRSDep_utc", "CRSArr_utc", "T_corte_utc"]]


def run(bts_dir: Path = RAW_DIR / "bts", tables_dir: Path = TABLES_DIR) -> dict:
    files = sorted(bts_dir.glob("on_time_*.csv"))
    if not files:
        raise FileNotFoundError(f"No hay CSV de BTS en {bts_dir}")
    tables_dir.mkdir(parents=True, exist_ok=True)
    hubs = set(CORE_HUBS)
    lookback = pd.Timedelta(hours=PREDICTION_HORIZON_H + RECENT_DELAY_WINDOW_H + 24)

    rows, samples = [], []
    previous = None
    seconds = 0.0
    for path in files:
        month = path.stem.replace("on_time_", "").replace("_", "-")
        log.info("P6 %s", month)
        current = _load_month(path)
        arrivals = current
        if previous is not None:
            first_cutoff = current["T_corte_utc"].min()
            tail = previous[previous["CRSArr_utc"] >= first_cutoff - lookback]
            arrivals = pd.concat([tail, current], ignore_index=True)

        targets = current[current["Origin"].isin(hubs)]
        started = time.perf_counter()
        full = recent_delays(targets, arrivals=arrivals)
        seconds += time.perf_counter() - started
        hub_only = recent_delays(targets, arrivals=arrivals[arrivals["Origin"].isin(hubs)])

        operated = full["Cancelled"].fillna(0).ne(1) & full["Diverted"].fillna(0).ne(1)
        delayed = pd.to_numeric(full["ArrDelay"], errors="coerce").ge(15)
        has = full["recent_flight_count"] > 0
        rows.append({
            "mes": month,
            "vuelos_hub": len(full),
            "llegadas_usadas": len(arrivals),
            "sin_ventana": int((~has).sum()),
            "media_vuelos_ventana": round(full["recent_flight_count"].mean(), 3),
            "media_vuelos_ventana_solo_hubs": round(hub_only["recent_flight_count"].mean(), 3),
            "sin_ventana_solo_hubs": int((hub_only["recent_flight_count"] == 0).sum()),
            "tasa_retraso_si_mediana_ge15": round(delayed[operated & has & (full["recent_delay_median"] >= 15)].mean(), 4),
            "tasa_retraso_si_mediana_lt15": round(delayed[operated & has & (full["recent_delay_median"] < 15)].mean(), 4),
        })
        samples.append(full.loc[has, FEATURES].sample(n=min(20_000, int(has.sum())), random_state=0))
        previous = current

    by_month = pd.DataFrame(rows)
    by_month.to_csv(tables_dir / "p6_recent_delays_by_month.csv", index=False)
    sample = pd.concat(samples)
    describe = sample.describe(percentiles=[0.1, 0.25, 0.5, 0.75, 0.9, 0.99]).T.round(3)
    describe.to_csv(tables_dir / "p6_recent_delays_describe.csv")

    total = int(by_month["vuelos_hub"].sum())
    summary = {
        "meses": len(files),
        "primer_mes": by_month["mes"].iloc[0],
        "ultimo_mes": by_month["mes"].iloc[-1],
        "vuelos_hub": total,
        "sin_ventana": int(by_month["sin_ventana"].sum()),
        "sin_ventana_solo_hubs": int(by_month["sin_ventana_solo_hubs"].sum()),
        "media": float(np.average(by_month["media_vuelos_ventana"], weights=by_month["vuelos_hub"])),
        "media_solo_hubs": float(np.average(by_month["media_vuelos_ventana_solo_hubs"], weights=by_month["vuelos_hub"])),
        "tasa_ge15": float(np.average(by_month["tasa_retraso_si_mediana_ge15"], weights=by_month["vuelos_hub"])),
        "tasa_lt15": float(np.average(by_month["tasa_retraso_si_mediana_lt15"], weights=by_month["vuelos_hub"])),
        "segundos": seconds,
        "describe": describe,
    }
    _write_markdown(summary, RESULTS_DIR / "p6_audit.md")
    return summary


def _write_markdown(s: dict, path: Path) -> None:
    pct = lambda n: f"{100 * n / s['vuelos_hub']:.2f} %"  # noqa: E731
    desc = s["describe"]
    desc_lines = "\n".join(
        f"| `{name}` | {r['mean']:.2f} | {r['10%']:.2f} | {r['50%']:.2f} | {r['90%']:.2f} | {r['99%']:.2f} |"
        for name, r in desc.iterrows()
    )
    text = f"""# Auditoría P6 sobre los datos reales

Generado por `python -m auditorias.audit_p6` el {datetime.now():%Y-%m-%d}.
Datos: {s['meses']} meses de BTS ({s['primer_mes']} a {s['ultimo_mes']}). Objetivo: los
{s['vuelos_hub']:,} vuelos que salen de los 20 hubs. Ventana: llegadas de la misma
aerolínea al origen en [T_corte − {RECENT_DELAY_WINDOW_H} h, T_corte), con todas las llegadas
(todos los orígenes, cancelados incluidos y la cola del mes anterior).

| Medida | Todas las llegadas | Solo llegadas desde hubs (D5) |
|---|---|---|
| Vuelos sin ningún vuelo en la ventana | {s['sin_ventana']:,} ({pct(s['sin_ventana'])}) | {s['sin_ventana_solo_hubs']:,} ({pct(s['sin_ventana_solo_hubs'])}) |
| Vuelos en la ventana, media | {s['media']:.2f} | {s['media_solo_hubs']:.2f} |

Cargar solo los vuelos que salen de hubs deja fuera las llegadas desde
aeropuertos pequeños: la ventana se queda con {100 * s['media_solo_hubs'] / s['media']:.0f} % de los vuelos.
Por eso P6 se calcula con `hubs=None` y el filtro va después.

**Señal:** entre vuelos operados con ventana, se retrasan el {100 * s['tasa_ge15']:.1f} % cuando la
mediana de la ventana es ≥ 15 min y el {100 * s['tasa_lt15']:.1f} % cuando es < 15 min.

**Tiempo de cálculo:** {s['segundos']:.0f} s para los {s['meses']} meses.

### Distribución (muestra de vuelos con ventana)

| Variable | Media | P10 | Mediana | P90 | P99 |
|---|---|---|---|---|---|
{desc_lines}

Detalle por mes en `results/tables/p6_recent_delays_by_month.csv`.
"""
    path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    result = run()
    print(f"Listo: {result['vuelos_hub']:,} vuelos. Resumen en results/p6_audit.md")
