"""
Auditoria de P8 (pronostico archivado de Open-Meteo) sobre los datos reales.

Uso:
    python -m auditorias.audit_p8                       # data (datos-v2 montado)
    python -m auditorias.audit_p8 --raiz data/otra      # otra raiz con raw/open_meteo y raw/bts

Comprueba sobre los CSV reales:
- que el pronostico no tiene horas repetidas ni huecos por hub;
- H1: el hueco de rain_previous_day1 y la identidad que lo reconstruye;
- que no hay columnas de 250 hPa con _previous_day1 (por eso D16 las retira);
- el cruce con los vuelos de hubs: cobertura en origen y destino, y que la
  corrida usada (hora valida - FORECAST_LEAD_H) es anterior a T_corte.
Escribe results/tables/p8_*.csv y results/p8_audit.md.

Responsable: Juan Camilo Bolanos
"""

from __future__ import annotations

import argparse
import logging
from datetime import datetime
from pathlib import Path

import pandas as pd

from config import (CORE_HUBS, DATA_DIR, FORECAST_LEAD_H, FORECAST_SUFFIX,
                    PREDICTION_HORIZON_H, RESULTS_DIR, TABLES_DIR)
from src.data.load import load_open_meteo
from src.preprocessing import SNOW_CM_TO_MM, convert_crs_to_utc, join_forecast, reconstruct_rain

log = logging.getLogger(__name__)

USECOLS = ["FlightDate", "Origin", "Dest", "CRSDepTime", "CRSArrTime"]


def _forecast_checks(fc: pd.DataFrame) -> dict:
    rain, precip = f"rain{FORECAST_SUFFIX}", f"precipitation{FORECAST_SUFFIX}"
    showers, snow = f"showers{FORECAST_SUFFIX}", f"snowfall{FORECAST_SUFFIX}"
    per_hub = fc.groupby("airport")["timestamp_utc"].agg(["min", "max", "count"])
    expected = ((per_hub["max"] - per_hub["min"]) / pd.Timedelta(hours=1) + 1).astype(int)
    gap = fc[rain].isna()
    has = ~gap
    residual = (fc.loc[has, precip] - fc.loc[has, showers] - fc.loc[has, snow] * SNOW_CM_TO_MM
                - fc.loc[has, rain]).abs()
    day1 = [c for c in fc.columns if c.endswith(FORECAST_SUFFIX)]
    nulls = fc[day1].isna().sum()
    return {
        "hubs": fc["airport"].nunique(),
        "horas": len(fc),
        "inicio": fc["timestamp_utc"].min(),
        "fin": fc["timestamp_utc"].max(),
        "repetidas": int(fc.duplicated(["airport", "timestamp_utc"]).sum()),
        "huecos": int((expected - per_hub["count"]).sum()),
        "variables_day1": len(day1),
        "nulos_fuera_de_rain": int(nulls.drop(rain).sum()),
        "rain_hueco": int(gap.sum()),
        "rain_hueco_fin": fc.loc[gap, "timestamp_utc"].max(),
        "rain_hueco_hubs_iguales": bool(fc.loc[gap].groupby("airport")["timestamp_utc"].max().nunique() == 1),
        "rain_residuo_p99": float(residual.quantile(0.99)),
        "rain_residuo_max": float(residual.max()),
        "columnas_250hPa": sorted(c for c in fc.columns if "250hPa" in c),
        "250hPa_day1": [c for c in fc.columns if "250hPa" in c and c.endswith(FORECAST_SUFFIX)],
    }


def _join_checks(fc: pd.DataFrame, bts_dir: Path) -> tuple[dict, pd.DataFrame]:
    hubs = set(CORE_HUBS)
    rows = []
    for path in sorted(bts_dir.glob("on_time_*.csv")):
        month = path.stem.replace("on_time_", "").replace("_", "-")
        log.info("P8 %s", month)
        raw = pd.read_csv(path, usecols=USECOLS, low_memory=False)
        raw = raw[raw["Origin"].isin(hubs)]
        flights = convert_crs_to_utc(raw, on_missing_timezone="quarantine")
        flights = flights.loc[~flights["time_quarantine"]]
        joined = join_forecast(flights, fc)
        origin = joined[f"temperature_2m{FORECAST_SUFFIX}_origin"].notna()
        dest = joined[f"temperature_2m{FORECAST_SUFFIX}_dest"].notna()
        # Comprobacion independiente: corrida emitida (hora valida - lead) frente
        # a T_corte, solo en los lados que de verdad recibieron pronostico.
        lead = pd.Timedelta(hours=FORECAST_LEAD_H)
        margins = []
        for used, col in ((origin, "CRSDep_utc"), (dest, "CRSArr_utc")):
            issued = (joined.loc[used, col] + pd.Timedelta(minutes=30)).dt.floor("h") - lead
            margins.append((joined.loc[used, "T_corte_utc"] - issued) / pd.Timedelta(hours=1))
        margin = pd.concat(margins)
        rows.append({
            "mes": month,
            "vuelos_hub": len(joined),
            "con_origen": int(origin.sum()),
            "con_destino": int(dest.sum()),
            "destino_hub": int(joined["Dest"].isin(hubs).sum()),
            "anulados_tras_corte": joined.attrs["forecast_after_cutoff"]["dest"]
            + joined.attrs["forecast_after_cutoff"]["origin"],
            "usados_tras_corte": int((margin <= 0).sum()),
            "margen_min_h": round(float(margin.min()), 2),
        })
    by_month = pd.DataFrame(rows)
    total = int(by_month["vuelos_hub"].sum())
    return {
        "meses": len(by_month),
        "vuelos_hub": total,
        "con_origen": int(by_month["con_origen"].sum()),
        "con_destino": int(by_month["con_destino"].sum()),
        "destino_hub": int(by_month["destino_hub"].sum()),
        "anulados_tras_corte": int(by_month["anulados_tras_corte"].sum()),
        "usados_tras_corte": int(by_month["usados_tras_corte"].sum()),
        "margen_min_h": float(by_month["margen_min_h"].min()),
    }, by_month


def run(raiz: Path = DATA_DIR, tables_dir: Path = TABLES_DIR) -> dict:
    tables_dir.mkdir(parents=True, exist_ok=True)
    fc = load_open_meteo(raiz)
    summary = {"raiz": raiz, **_forecast_checks(fc)}
    fc = reconstruct_rain(fc)
    join, by_month = _join_checks(fc, Path(raiz) / "raw" / "bts")
    summary.update(join)
    by_month.to_csv(tables_dir / "p8_forecast_join_by_month.csv", index=False)
    _write_markdown(summary, RESULTS_DIR / "p8_audit.md")
    return summary


def _write_markdown(s: dict, path: Path) -> None:
    pct = lambda n, d: f"{100 * n / d:.2f} %"  # noqa: E731
    try:
        raiz = Path(s["raiz"]).resolve().relative_to(DATA_DIR.parent).as_posix()
    except ValueError:
        raiz = Path(s["raiz"]).as_posix()
    text = f"""# Auditoría P8 sobre los datos reales

Generado por `python -m auditorias.audit_p8` el {datetime.now():%Y-%m-%d}, con los CSV de `{raiz}`.

## Pronóstico archivado

- **Cobertura:** {s['hubs']} hubs, {s['horas']:,} horas, de {s['inicio']:%Y-%m-%d %H:%M} a {s['fin']:%Y-%m-%d %H:%M} UTC.
  Horas repetidas: {s['repetidas']}. Horas que faltan dentro del periodo: {s['huecos']}.
- **Corrida:** {s['variables_day1']} variables `{FORECAST_SUFFIX}`, el valor predicho {FORECAST_LEAD_H} h antes de la hora válida.
  Fuera de `rain`, tienen {s['nulos_fuera_de_rain']} nulos.
- **Lluvia (H1):** {s['rain_hueco']:,} horas vacías, hasta el {s['rain_hueco_fin']:%Y-%m-%d %H:%M} UTC;
  mismo corte en todos los hubs: {'sí' if s['rain_hueco_hubs_iguales'] else 'no'}. En las horas con dato,
  `|precipitation − showers − snowfall × 10/7 − rain|` tiene P99 {s['rain_residuo_p99']:.4f} mm y máximo
  {s['rain_residuo_max']:.4f} mm. `reconstruct_rain()` rellena el hueco con esa identidad.
- **250 hPa (D16):** columnas {', '.join(f'`{c}`' for c in s['columnas_250hPa']) or 'ninguna'}; con `{FORECAST_SUFFIX}`:
  {', '.join(s['250hPa_day1']) or 'ninguna'}. Son del mismo día: D16 las retira de la captura y `join_forecast()` no las cruza.

## Cruce con los vuelos de hubs

{s['vuelos_hub']:,} vuelos que salen de los 20 hubs ({s['meses']} meses de BTS).

| Medida | Vuelos |
|---|---|
| Con pronóstico en origen, a la hora de salida | {s['con_origen']:,} ({pct(s['con_origen'], s['vuelos_hub'])}) |
| Con pronóstico en destino, a la hora de llegada | {s['con_destino']:,} ({pct(s['con_destino'], s['vuelos_hub'])}) |
| Con destino en un hub | {s['destino_hub']:,} ({pct(s['destino_hub'], s['vuelos_hub'])}) |
| Lados anulados porque su corrida era posterior a T_corte | {s['anulados_tras_corte']:,} |
| Pronósticos usados con corrida posterior a T_corte | {s['usados_tras_corte']:,} |

**Sin fuga:** de los pronósticos cruzados, el de corrida más tardía se emitió
{s['margen_min_h']:.1f} h antes de T_corte (T_corte = salida − {PREDICTION_HORIZON_H} h).
Los anulados son vuelos con más de ~20 h programadas entre salida y llegada.

Detalle por mes en `results/tables/p8_forecast_join_by_month.csv`.
"""
    path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--raiz", type=Path, default=DATA_DIR)
    result = run(parser.parse_args().raiz)
    print(f"Listo: {result['vuelos_hub']:,} vuelos. Resumen en results/p8_audit.md")
