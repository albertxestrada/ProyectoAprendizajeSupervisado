"""
Auditoria de P12 (particion temporal con separacion) sobre los datos reales.

Uso:
    python -m auditorias.audit_p12

Para cada corte de temporal_folds() cuenta los vuelos de la poblacion (salidas
desde hubs, D5) y los operados, y da la prevalencia de retraso (ArrDelay >= 15)
de entrenamiento y validacion. Del test solo cuenta filas: su prevalencia se
mide al final, una sola vez. Comprueba ademas, solo con el año de
entrenamiento, que un dia de pausa basta: que la etiqueta de un vuelo se conoce
antes del dia siguiente al de pausa (PLAN §6.2). Escribe
results/tables/p12_partition.csv y results/p12_audit.md.

Responsable: Juan Camilo Bolanos
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from config import CORE_HUBS, DATA_DIR, FINAL_TRAIN_END, RESULTS_DIR, SPLIT_GAP_DAYS, TABLES_DIR, TRAIN_START
from src.data.load import load_bts
from src.preprocessing import temporal_folds

log = logging.getLogger(__name__)

COLUMNS = ["FlightDate", "Origin", "CRSDepTime", "CRSElapsedTime", "ArrDelay", "Cancelled", "Diverted"]


def _stats(df: pd.DataFrame, with_outcomes: bool = True) -> dict:
    """Vuelos, operados y prevalencia. Sin resultados (test): solo vuelos programados,
    porque operados y prevalencia ya dependen de lo que paso en el test."""
    if not with_outcomes:
        return {"vuelos": len(df), "operados": np.nan, "prevalencia": np.nan}
    operated = df[df["Cancelled"].fillna(0).ne(1) & df["Diverted"].fillna(0).ne(1) & df["ArrDelay"].notna()]
    return {"vuelos": len(df), "operados": len(operated), "prevalencia": float(operated["ArrDelay"].ge(15).mean())}


def run(raiz: Path = DATA_DIR, tables_dir: Path = TABLES_DIR) -> dict:
    tables_dir.mkdir(parents=True, exist_ok=True)
    folds = temporal_folds()
    flights = load_bts(raiz=raiz, hubs=CORE_HUBS, columns=COLUMNS)
    d = flights["FlightDate"].dt.normalize()

    rows = []
    for _, f in folds.iterrows():
        train = flights[d.between(f["train_start"], f["train_end"])]
        evaluation = flights[d.between(f["eval_start"], f["eval_end"])]
        t, e = _stats(train), _stats(evaluation, with_outcomes=f["uso"] == "validacion")
        rows.append({
            "corte": f["corte"], "uso": f["uso"],
            "entrena_desde": f["train_start"].date(), "entrena_hasta": f["train_end"].date(),
            "evalua_desde": f["eval_start"].date(), "evalua_hasta": f["eval_end"].date(),
            "vuelos_entrena": t["vuelos"], "operados_entrena": t["operados"], "prevalencia_entrena": t["prevalencia"],
            "vuelos_evalua": e["vuelos"], "operados_evalua": e["operados"], "prevalencia_evalua": e["prevalencia"],
        })
    table = pd.DataFrame(rows)
    table.to_csv(tables_dir / "p12_partition.csv", index=False)

    # Pausa de cada corte: los dias entre su fin de entrenamiento y su inicio de evaluacion.
    gaps = {f["corte"]: (f["train_end"] + pd.Timedelta(days=1), f["eval_start"] - pd.Timedelta(days=1))
            for _, f in folds.iterrows()}
    gap_flights = {c: int(d.between(a, b).sum()) for c, (a, b) in gaps.items()}
    # ¿Basta un dia? Hora a la que se conoce la etiqueta, contada desde el inicio del dia local
    # de salida: salida programada + duracion programada + retraso de llegada. Solo entrenamiento.
    year = flights[d.between(pd.Timestamp(TRAIN_START), pd.Timestamp(FINAL_TRAIN_END))]
    year = year[year["ArrDelay"].notna()]
    dep_h = (year["CRSDepTime"] // 100) % 24 + (year["CRSDepTime"] % 100) / 60
    known_h = dep_h + (year["CRSElapsedTime"] + year["ArrDelay"]) / 60
    limit_h = 24 * (SPLIT_GAP_DAYS + 1)
    late = known_h >= limit_h
    summary = {
        "tabla": table,
        "vuelos_total": len(flights),
        "pausas": {c: (a.date(), b.date(), gap_flights[c]) for c, (a, b) in gaps.items()},
        "etiquetas_tardias": int(late.sum()),
        "vuelos_con_etiqueta": int(len(year)),
        "hora_max": float(known_h.max()),
        "limite_h": limit_h,
    }
    _write_markdown(summary, RESULTS_DIR / "p12_audit.md")
    return summary


def _write_markdown(s: dict, path: Path) -> None:
    t = s["tabla"]
    pausas = "; ".join(f"{c} {a}" + ("" if a == b else f" a {b}") + f" ({n:,} vuelos)"
                       for c, (a, b, n) in s["pausas"].items())
    pct =lambda v: "—" if pd.isna(v) else f"{100 * v:.1f} %"  # noqa: E731
    lines = "\n".join(
        f"| {r.corte} | {r.entrena_desde} → {r.entrena_hasta} | {r.vuelos_entrena:,} | {pct(r.prevalencia_entrena)} | "
        f"{r.evalua_desde} → {r.evalua_hasta} ({r.uso}) | {r.vuelos_evalua:,} | {pct(r.prevalencia_evalua)} |"
        for r in t.itertuples()
    )
    text = f"""# Auditoría P12 sobre los datos reales

Generado por `python -m auditorias.audit_p12` el {datetime.now():%Y-%m-%d}, con los CSV de `data/raw`.
Población: vuelos que salen de los 20 hubs (D5), {s['vuelos_total']:,} en los 24 meses. Prevalencia: proporción de
vuelos operados con `ArrDelay ≥ 15`. Fechas inclusivas, por día local de salida (`FlightDate`).

| Corte | Entrena | Vuelos | Prevalencia | Evalúa | Vuelos | Prevalencia |
|---|---|---|---|---|---|---|
{lines}

Del test solo se cuentan los vuelos programados: cuántos se operaron y cuántos se retrasaron son resultados del test,
y se miden una sola vez, al final (I2).

**Días de pausa:** en cada corte, el día anterior a su evaluación no entra ni en su entrenamiento ni en su
evaluación: {pausas}. Como los cortes crecen, ese día sí entra en el entrenamiento de los cortes siguientes.

**¿Basta un día de pausa?** En el año de entrenamiento, la etiqueta de un vuelo se conoce a la hora de salida
programada más la duración programada más el retraso de llegada. Con un día de pausa, tiene que conocerse antes de
{s['limite_h']} h desde el inicio de su día de salida. De {s['vuelos_con_etiqueta']:,} vuelos con etiqueta,
{s['etiquetas_tardias']:,} la tienen más tarde (máximo: {s['hora_max']:.1f} h).

Tabla en `results/tables/p12_partition.csv`.
"""
    path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    result = run()
    print(result["tabla"].to_string(index=False))
    print(f"Etiquetas que llegan tras la pausa: {result['etiquetas_tardias']:,}. Resumen en results/p12_audit.md")
