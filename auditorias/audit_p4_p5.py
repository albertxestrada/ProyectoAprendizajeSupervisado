"""
Auditoria de P4 (horas UTC) y P5 (etiquetas) sobre los CSV reales de BTS.

Uso:
    python -m auditorias.audit_p4_p5

Lee data/raw/bts/on_time_*.csv mes a mes (solo las columnas necesarias) y
escribe en results/tables/:

- p4_time_audit_by_month.csv: filas validas, en cuarentena, aeropuertos sin
  zona y discrepancias entre CRSArr_utc - CRSDep_utc y CRSElapsedTime de BTS.
- p4_elapsed_mismatches.csv: vuelos donde esa comprobacion independiente falla.
- p4_utc_sample_20.csv: muestra de 20 vuelos para revision manual, con casos
  dificiles (2400, nocturnos, Hawai, Alaska, Arizona, territorios y dias de
  cambio de hora) y una segunda conversion hecha con datetime + zoneinfo.
- p5_label_audit_by_month.csv: conteos de label_audit por mes.
- p5_label_frequencies.csv: tabla de frecuencias por clase para la memoria.

Y un resumen legible en results/p4_p5_audit.md.

Responsable: Juan Camilo Bolanos
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from config import CAUSE_MERGES, IMPOSSIBLE_DURATION_H, RANDOM_STATE, RAW_DIR, RESULTS_DIR, TABLES_DIR
from src.dataset import impossible_duration
from src.preprocessing import (
    build_classification_label,
    convert_crs_to_utc,
    get_airport_timezone,
)

log = logging.getLogger(__name__)

BTS_DIR = RAW_DIR / "bts"
USECOLS = [
    "FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline",
    "Origin", "OriginState", "Dest", "DestState",
    "CRSDepTime", "CRSArrTime", "CRSElapsedTime",
    "Cancelled", "CancellationCode", "Diverted", "ArrDelay",
    "CarrierDelay", "WeatherDelay", "NASDelay", "SecurityDelay", "LateAircraftDelay",
]
DST_DAYS = {"2024-03-10", "2024-11-03", "2025-03-09", "2025-11-02"}
SPECIAL_AIRPORTS = {
    "hawaii": {"HNL", "OGG", "KOA", "LIH", "ITO"},
    "alaska": {"ANC", "FAI", "JNU", "KTN", "SIT"},
    "arizona_sin_dst": {"PHX", "TUS", "FLG", "YUM", "AZA"},
    "territorio": {"SJU", "BQN", "PSE", "STT", "STX", "GUM", "SPN", "PPG"},
}
SAMPLE_SIZE = 20
CAUSE_CLASSES = {
    "CarrierDelay": "Delay_Carrier", "WeatherDelay": "Delay_Weather", "NASDelay": "Delay_NAS",
    "SecurityDelay": "Delay_Security", "LateAircraftDelay": "Delay_LateAircraft",
}


def cause_ties(labelled: pd.DataFrame) -> dict:
    """Empates de causa entre retrasos con etiqueta multiclase válida (A09).

    - empate_causa_rows: dos o más causas comparten el máximo de minutos.
    - empate_clase_rows: además, las causas empatadas caen en clases distintas
      después de CAUSE_MERGES (un empate Carrier = Security ya no importa).
      Son los vuelos cuya clase decide el orden de desempate y no los datos.
    """
    valid = labelled["cause_label"].notna()
    causes = labelled.loc[valid, list(CAUSE_CLASSES)].fillna(0).clip(lower=0)
    at_max = causes.eq(causes.max(axis=1), axis=0)
    tied = at_max.sum(axis=1).ge(2)
    classes = pd.DataFrame({
        col: at_max[col].map({True: CAUSE_MERGES.get(cls, cls), False: None})
        for col, cls in CAUSE_CLASSES.items()
    })
    distinct = classes[tied].nunique(axis=1)
    return {
        "causa_valida_rows": int(valid.sum()),
        "empate_causa_rows": int(tied.sum()),
        "empate_clase_rows": int(distinct.ge(2).sum()),
    }


def _independent_utc(date: str, hhmm: int, iata: str) -> pd.Timestamp | None:
    """Segunda conversion local -> UTC con la biblioteca estandar.

    Replica las reglas de P4: 2400 pasa al dia siguiente y, en la hora repetida
    de noviembre, se toma la hora estandar (fold=1).
    """
    tz_name = get_airport_timezone(iata)
    if tz_name is None or pd.isna(hhmm):
        return None
    hhmm = int(hhmm)
    base = datetime.fromisoformat(str(date)[:10])
    hours, minutes = divmod(hhmm, 100)
    local = base.replace(hour=0, minute=0) + pd.Timedelta(hours=hours, minutes=minutes).to_pytimedelta()
    tz = ZoneInfo(tz_name)
    first = local.replace(tzinfo=tz, fold=0)
    second = local.replace(tzinfo=tz, fold=1)
    chosen = second if first.utcoffset() != second.utcoffset() else first
    return pd.Timestamp(chosen.astimezone(timezone.utc))


def _sample_candidates(df: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Elige hasta 2 candidatos por categoria dificil dentro de un mes."""
    valid = df[~df["time_quarantine"]]
    dep = pd.to_numeric(valid["CRSDepTime"], errors="coerce")
    arr = pd.to_numeric(valid["CRSArrTime"], errors="coerce")
    masks = {
        "salida_2400": dep.eq(2400),
        "cruza_medianoche": arr < dep,
        "dia_cambio_hora": valid["FlightDate"].astype(str).str[:10].isin(DST_DAYS),
    }
    for name, codes in SPECIAL_AIRPORTS.items():
        masks[name] = valid["Origin"].isin(codes) | valid["Dest"].isin(codes)
    picks = []
    for name, mask in masks.items():
        pool = valid[mask.fillna(False)]
        if len(pool):
            idx = rng.choice(pool.index.to_numpy(), size=min(2, len(pool)), replace=False)
            picks.append(pool.loc[idx].assign(categoria=name))
    if len(valid):
        idx = rng.choice(valid.index.to_numpy(), size=min(2, len(valid)), replace=False)
        picks.append(valid.loc[idx].assign(categoria="aleatorio"))
    return pd.concat(picks) if picks else pd.DataFrame()


def _build_sample(candidates: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Una muestra de 20 que cubre cada categoria al menos una vez."""
    chosen = []
    for _, group in candidates.groupby("categoria", sort=True):
        chosen.append(group.index[rng.integers(len(group))])
    rest = candidates.index.difference(pd.Index(chosen))
    need = max(SAMPLE_SIZE - len(chosen), 0)
    if need and len(rest):
        chosen.extend(rng.choice(rest.to_numpy(), size=min(need, len(rest)), replace=False))
    sample = candidates.loc[chosen[:SAMPLE_SIZE]].copy()

    sample["Origin_tz"] = sample["Origin"].map(get_airport_timezone)
    sample["Dest_tz"] = sample["Dest"].map(get_airport_timezone)
    sample["CRSDep_utc_stdlib"] = pd.to_datetime([
        _independent_utc(d, t, o) for d, t, o in zip(sample["FlightDate"], sample["CRSDepTime"], sample["Origin"])
    ], utc=True).values
    sample["CRSDep_utc_stdlib"] = sample["CRSDep_utc_stdlib"].dt.tz_localize("UTC")
    sample["dep_coincide"] = sample["CRSDep_utc_stdlib"].eq(sample["CRSDep_utc"])
    sample["duracion_utc_min"] = (sample["CRSArr_utc"] - sample["CRSDep_utc"]).dt.total_seconds() / 60
    sample["duracion_coincide"] = sample["duracion_utc_min"].eq(sample["CRSElapsedTime"])
    sample["revisado_por"] = ""
    sample["comentario"] = ""
    cols = [
        "categoria", "FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline",
        "Origin", "OriginState", "Origin_tz", "Dest", "DestState", "Dest_tz",
        "CRSDepTime", "CRSArrTime", "CRSElapsedTime",
        "CRSDep_utc", "CRSDep_utc_stdlib", "dep_coincide",
        "CRSArr_utc", "T_corte_utc", "duracion_utc_min", "duracion_coincide",
        "revisado_por", "comentario",
    ]
    return sample[cols].sort_values(["categoria", "FlightDate"]).reset_index(drop=True)


def run(bts_dir: Path = BTS_DIR, tables_dir: Path = TABLES_DIR) -> dict:
    files = sorted(bts_dir.glob("on_time_*.csv"))
    if not files:
        raise FileNotFoundError(f"No hay CSV de BTS en {bts_dir}")
    tables_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(RANDOM_STATE)

    time_rows, label_rows, mismatches, candidates = [], [], [], []
    class_totals: dict[str, int] = {}
    codes_totals: dict[str, int] = {}

    for path in files:
        month = path.stem.replace("on_time_", "").replace("_", "-")
        log.info("Auditando %s", path.name)
        raw = pd.read_csv(path, usecols=USECOLS, low_memory=False)

        timed = convert_crs_to_utc(raw, on_missing_timezone="quarantine")
        t_audit = timed.attrs["time_audit"]
        ok = ~timed["time_quarantine"] & timed["CRSElapsedTime"].notna()
        duration = (timed.loc[ok, "CRSArr_utc"] - timed.loc[ok, "CRSDep_utc"]).dt.total_seconds() / 60
        bad = duration.ne(timed.loc[ok, "CRSElapsedTime"])
        bad_rows = timed.loc[ok].loc[bad].assign(duracion_utc_min=duration[bad], mes=month)
        mismatches.append(bad_rows)
        time_rows.append({
            "mes": month,
            **{k: v for k, v in t_audit.items() if k != "missing_airports"},
            "missing_airports": " ".join(t_audit["missing_airports"]),
            "elapsed_checked_rows": int(ok.sum()),
            "elapsed_mismatch_rows": int(bad.sum()),
            "duracion_imposible_rows": int(
                impossible_duration(timed.loc[~timed["time_quarantine"]]).notna().sum()
            ),
        })
        candidates.append(_sample_candidates(timed, rng))

        labelled = build_classification_label(raw)
        l_audit = labelled.attrs["label_audit"]
        label_rows.append({
            "mes": month,
            **{k: v for k, v in l_audit.items()
               if k not in {"class_frequencies", "operated_cancellation_codes", "merged_rows"}},
            **{f"clase_{k}": v for k, v in l_audit["class_frequencies"].items()},
            **{f"fusion_{k}": v for k, v in l_audit["merged_rows"].items()},
            **cause_ties(labelled),
            "codigos_cancelacion_operados": " ".join(
                f"{k}={v}" for k, v in l_audit["operated_cancellation_codes"].items()
            ),
        })
        for k, v in l_audit["class_frequencies"].items():
            class_totals[k] = class_totals.get(k, 0) + v
        for k, v in l_audit["operated_cancellation_codes"].items():
            codes_totals[k] = codes_totals.get(k, 0) + v

    time_df = pd.DataFrame(time_rows)
    label_df = pd.DataFrame(label_rows).fillna(0)
    mismatch_cols = ["mes", "FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline",
                     "Origin", "Dest", "CRSDepTime", "CRSArrTime", "CRSElapsedTime",
                     "CRSDep_utc", "CRSArr_utc", "duracion_utc_min"]
    mismatch_df = pd.concat(mismatches)[mismatch_cols] if mismatches else pd.DataFrame(columns=mismatch_cols)
    sample_df = _build_sample(pd.concat(candidates), rng)

    freq = pd.Series(class_totals, name="vuelos").sort_index().to_frame()
    freq["porcentaje"] = (100 * freq["vuelos"] / freq["vuelos"].sum()).round(2)
    freq.index.name = "clase"

    time_df.to_csv(tables_dir / "p4_time_audit_by_month.csv", index=False)
    mismatch_df.to_csv(tables_dir / "p4_elapsed_mismatches.csv", index=False)
    sample_df.to_csv(tables_dir / "p4_utc_sample_20.csv", index=False)
    label_df.to_csv(tables_dir / "p5_label_audit_by_month.csv", index=False)
    freq.to_csv(tables_dir / "p5_label_frequencies.csv")

    summary = {
        "meses": len(files),
        "primer_mes": time_df["mes"].iloc[0],
        "ultimo_mes": time_df["mes"].iloc[-1],
        "vuelos": int(time_df["total_rows"].sum()),
        "time_quarantined": int(time_df["quarantined_rows"].sum()),
        "missing_tz_rows": int(time_df["missing_origin_tz_rows"].sum() + time_df["missing_dest_tz_rows"].sum()),
        "missing_airports": sorted({a for s in time_df["missing_airports"] for a in s.split() if a}),
        "elapsed_checked": int(time_df["elapsed_checked_rows"].sum()),
        "elapsed_mismatch": int(time_df["elapsed_mismatch_rows"].sum()),
        "impossible": int(time_df["duracion_imposible_rows"].sum()),
        "cause_valid": int(label_df["causa_valida_rows"].sum()),
        "ties": int(label_df["empate_causa_rows"].sum()),
        "class_ties": int(label_df["empate_clase_rows"].sum()),
        "sample_dep_ok": int(sample_df["dep_coincide"].sum()),
        "sample_dur_ok": int(sample_df["duracion_coincide"].sum()),
        "sample_categories": sorted(sample_df["categoria"].unique()),
        "operated": int(label_df["operated_rows"].sum()),
        "cancelled": int(label_df["cancelled_rows"].sum()),
        "diverted": int(label_df["diverted_rows"].sum()),
        "missing_arr_delay": int(label_df["missing_arr_delay_rows"].sum()),
        "missing_cause": int(label_df["missing_cause_rows"].sum()),
        "valid_labels": int(label_df["valid_label_rows"].sum()),
        "codes_operated": codes_totals,
        "merged": {c.removeprefix("fusion_"): int(label_df[c].sum())
                   for c in label_df.columns if c.startswith("fusion_")},
        "freq": freq,
    }
    _write_markdown(summary, RESULTS_DIR / "p4_p5_audit.md")
    return summary


def _write_markdown(s: dict, path: Path) -> None:
    pct = lambda n, d: f"{100 * n / d:.3f} %" if d else "n/a"  # noqa: E731
    reconciled = s["valid_labels"] + s["diverted"] + s["missing_arr_delay"] + s["missing_cause"]
    freq_lines = "\n".join(
        f"| {c} | {int(r.vuelos):,} | {r.porcentaje:.2f} % |" for c, r in s["freq"].iterrows()
    )
    codes = ", ".join(f"{k}={v}" for k, v in s["codes_operated"].items()) or "ninguno"
    merged = ", ".join(f"{k.replace('->', ' → ')}: {v:,} vuelos" for k, v in s["merged"].items()) or "ninguna"
    text = f"""# Auditoría P4 y P5 sobre los datos reales

Generado por `python -m auditorias.audit_p4_p5` el {datetime.now():%Y-%m-%d}.
Datos: {s['meses']} meses de BTS en `data/raw/bts/` ({s['primer_mes']} a {s['ultimo_mes']}), {s['vuelos']:,} vuelos.
Tablas en `results/tables/p4_*.csv` y `results/tables/p5_*.csv`.

## P4 · Horas UTC

| Comprobación | Resultado |
|---|---|
| Filas con aeropuerto sin zona IANA | {s['missing_tz_rows']:,} ({', '.join(s['missing_airports']) or 'ninguno'}) |
| Filas en cuarentena temporal (cualquier motivo) | {s['time_quarantined']:,} ({pct(s['time_quarantined'], s['vuelos'])}) |
| `CRSArr_utc − CRSDep_utc` = `CRSElapsedTime` de BTS | {s['elapsed_checked'] - s['elapsed_mismatch']:,} de {s['elapsed_checked']:,}; discrepan {s['elapsed_mismatch']:,} ({pct(s['elapsed_mismatch'], s['elapsed_checked'])}) |
| Duración programada imposible (≤ 0 o > {IMPOSSIBLE_DURATION_H:g} h, D24) | {s['impossible']:,} ({pct(s['impossible'], s['vuelos'])}); van a la cuarentena de duración al congelar |
| Muestra de 20: salida UTC igual a la de `datetime` + `zoneinfo` | {s['sample_dep_ok']} de 20 |
| Muestra de 20: duración UTC igual a `CRSElapsedTime` | {s['sample_dur_ok']} de 20 |

`CRSElapsedTime` lo publica BTS y no se usa en la conversión, así que es una
comprobación independiente de las zonas horarias de origen y destino.
Las discrepancias están en `p4_elapsed_mismatches.csv`.

La muestra (`p4_utc_sample_20.csv`) cubre: {', '.join(s['sample_categories'])}.
Falta que una persona la revise y rellene `revisado_por`.

## P5 · Etiquetas

| Grupo | Vuelos |
|---|---|
| Operados (no cancelados) | {s['operated']:,} |
| Cancelados (fuera de etiqueta) | {s['cancelled']:,} |
| Desviados (cuarentena) | {s['diverted']:,} |
| Sin `ArrDelay` (cuarentena) | {s['missing_arr_delay']:,} |
| Retraso ≥ 15 sin minutos de causa (cuarentena) | {s['missing_cause']:,} |
| Con etiqueta válida | {s['valid_labels']:,} |

Cuadre: válidas + desviados + sin `ArrDelay` + sin causa = {reconciled:,};
operados = {s['operated']:,}. {'Cuadra.' if reconciled == s['operated'] else '**No cuadra.**'}

Códigos de cancelación entre vuelos operados: {codes}.

### Frecuencias por clase

Cinco clases (D18). Fusionadas antes de contar: {merged}.

| Clase | Vuelos | % |
|---|---|---|
{freq_lines}

### Empates de causa (A09)

Entre los {s['cause_valid']:,} retrasos con causa, {s['ties']:,} ({pct(s['ties'], s['cause_valid'])}) tienen
dos o más causas con el mismo máximo de minutos. En {s['class_ties']:,} ({pct(s['class_ties'], s['cause_valid'])})
las causas empatadas son de clases distintas tras la fusión de D18, así que la
clase la decide el orden de desempate (Carrier, Weather, NAS, Security,
LateAircraft) y no los datos.
"""
    path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    result = run()
    print(f"Listo: {result['vuelos']:,} vuelos auditados. Resumen en results/p4_p5_audit.md")
