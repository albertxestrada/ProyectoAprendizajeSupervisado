"""
Auditoria de P12 (particion temporal con separacion) sobre los datos reales.

Uso:
    python -m auditorias.audit_p12

Para cada corte de temporal_folds() cuenta los vuelos de la poblacion (salidas
desde hubs, D5) y los operados, y da la prevalencia de retraso (ArrDelay >= 15)
de entrenamiento y validacion. Del test solo cuenta filas: su prevalencia se
mide al final, una sola vez. Comprueba ademas, solo con el año de
entrenamiento, que un dia de pausa basta: que la etiqueta de un vuelo se conoce
antes del dia siguiente al de pausa (PLAN §6.2).

Control exacto de frontera (A09, PLAN_v2 P12): en cada corte, la ultima
etiqueta de entrenamiento (CRSArr_utc + ArrDelay, en UTC) tiene que conocerse
antes del primer T_corte_utc de su evaluacion. Si no, un vuelo de train usaria
un resultado que aun no existe cuando se predice el primer vuelo evaluado. Si
algun corte falla, la auditoria termina con error: hay que subir
SPLIT_GAP_DAYS o documentar el caso.

Escribe results/tables/p12_partition.csv, results/tables/p12_frontier.csv y
results/p12_audit.md.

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
from src.dataset import impossible_duration
from src.preprocessing import convert_crs_to_utc, temporal_folds

log = logging.getLogger(__name__)

COLUMNS = ["FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline", "Origin", "Dest",
           "CRSDepTime", "CRSArrTime", "CRSElapsedTime", "ArrDelay", "Cancelled", "Diverted"]


def frontier_check(flights: pd.DataFrame, folds: pd.DataFrame) -> pd.DataFrame:
    """
    Por corte: ¿se conoce toda etiqueta de entrenamiento antes del primer corte evaluado?

    Args:
        flights: FlightDate, CRSArr_utc, T_corte_utc y ArrDelay (vacio si el vuelo no
            tiene etiqueta: cancelado, desviado o sin dato). Opcionales, para
            identificar el vuelo: Reporting_Airline, Flight_Number_Reporting_Airline, Origin, Dest.
        folds: temporal_folds().

    Returns:
        Una fila por corte con la ultima etiqueta de train (hora UTC y vuelo), el
        primer T_corte_utc de la evaluacion, el margen en horas, cuantos vuelos de
        train cruzan la frontera y si cumple (margen > 0).
    """
    d = pd.to_datetime(flights["FlightDate"]).dt.normalize()
    known = flights["CRSArr_utc"] + pd.to_timedelta(pd.to_numeric(flights["ArrDelay"], errors="coerce"), unit="m")
    id_cols = [c for c in ("Reporting_Airline", "Flight_Number_Reporting_Airline", "FlightDate", "Origin", "Dest")
               if c in flights.columns]
    rows = []
    for _, f in folds.iterrows():
        train = d.between(f["train_start"], f["train_end"]) & known.notna()
        evaluation = d.between(f["eval_start"], f["eval_end"]) & flights["T_corte_utc"].notna()
        if not train.any() or not evaluation.any():
            continue
        last_idx = known[train].idxmax()
        last, first = known[last_idx], flights.loc[evaluation, "T_corte_utc"].min()
        who = flights.loc[last_idx, id_cols]
        rows.append({
            "corte": f["corte"],
            "ultima_etiqueta_train_utc": last,
            "vuelo_ultima_etiqueta": " ".join(
                str(int(who[c])) if isinstance(who[c], float) and float(who[c]).is_integer() else str(who[c])[:10]
                for c in id_cols),
            "primer_corte_evalua_utc": first,
            "margen_h": round((first - last) / pd.Timedelta(hours=1), 2),
            "vuelos_que_cruzan": int((known[train] >= first).sum()),
            "cumple": bool(last < first),
        })
    return pd.DataFrame(rows)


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
    # Frontera exacta en UTC (A09). Las etiquetas del test no se miran: en el corte final
    # solo se usa la hora programada del test (T_corte_utc), que se conoce al programar.
    timed = convert_crs_to_utc(flights, on_missing_timezone="quarantine")
    # Como en la congelación: sin los vuelos de duración imposible (D24), cuyo CRSArr_utc es un error de BTS.
    timed = timed[impossible_duration(timed).isna()]
    d = d.loc[timed.index]
    labelled = timed["Cancelled"].fillna(0).ne(1) & timed["Diverted"].fillna(0).ne(1)
    in_dev = d.between(pd.Timestamp(TRAIN_START), pd.Timestamp(FINAL_TRAIN_END))
    timed["ArrDelay"] = timed["ArrDelay"].where(labelled & in_dev)
    frontier = frontier_check(timed, folds)
    frontier.to_csv(tables_dir / "p12_frontier.csv", index=False)

    summary = {
        "tabla": table,
        "frontera": frontier,
        "vuelos_total": len(flights),
        "pausas": {c: (a.date(), b.date(), gap_flights[c]) for c, (a, b) in gaps.items()},
        "etiquetas_tardias": int(late.sum()),
        "vuelos_con_etiqueta": int(len(year)),
        "hora_max": float(known_h.max()),
        "limite_h": limit_h,
        "gap_days": SPLIT_GAP_DAYS,
    }
    _write_markdown(summary, RESULTS_DIR / "p12_audit.md")
    failed = frontier.loc[~frontier["cumple"], "corte"].tolist()
    if failed:
        raise AssertionError(f"P12: etiquetas de train posteriores al primer corte evaluado en {failed}: "
                             "subir SPLIT_GAP_DAYS en config.py o documentar el caso (results/p12_audit.md)")
    return summary


def _write_markdown(s: dict, path: Path) -> None:
    t = s["tabla"]
    pausas = "; ".join(f"{c} {a}" + ("" if a == b else f" a {b}") + f" ({n:,} vuelos)"
                       for c, (a, b, n) in s["pausas"].items())
    pct = lambda v: "—" if pd.isna(v) else f"{100 * v:.1f} %"  # noqa: E731
    frontier = "\n".join(
        f"| {r.corte} | {r.ultima_etiqueta_train_utc:%Y-%m-%d %H:%M} | {r.vuelo_ultima_etiqueta} | "
        f"{r.primer_corte_evalua_utc:%Y-%m-%d %H:%M} | {r.margen_h:.1f} h | {r.vuelos_que_cruzan} | "
        f"{'sí' if r.cumple else '**no**'} |"
        for r in s["frontera"].itertuples()
    )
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

**Días de pausa ({s['gap_days']}):** en cada corte, los días anteriores a su evaluación no entran ni en su
entrenamiento ni en su evaluación: {pausas}. Como los cortes crecen, esos días sí entran en el entrenamiento de los
cortes siguientes.

**¿Basta la pausa? (aproximación en hora local)** En el año de entrenamiento, la etiqueta de un vuelo se conoce a la
hora de salida programada más la duración programada más el retraso de llegada. Con {s['gap_days']} día(s) de pausa,
tiene que conocerse antes de
{s['limite_h']} h desde el inicio de su día de salida. De {s['vuelos_con_etiqueta']:,} vuelos con etiqueta,
{s['etiquetas_tardias']:,} la tienen más tarde (máximo: {s['hora_max']:.1f} h).

**Frontera exacta en UTC (A09).** En cada corte, la última etiqueta de entrenamiento
(`CRSArr_utc + ArrDelay`) tiene que conocerse antes del primer `T_corte_utc` de la evaluación. En el corte
final solo se usa la hora programada del test, no sus resultados.

| Corte | Última etiqueta de train (UTC) | Vuelo | Primer corte evaluado (UTC) | Margen | Vuelos que cruzan | Cumple |
|---|---|---|---|---|---|---|
{frontier}

Tablas en `results/tables/p12_partition.csv` y `results/tables/p12_frontier.csv`.
"""
    path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    result = run()
    print(result["tabla"].to_string(index=False))
    print(f"Etiquetas que llegan tras la pausa: {result['etiquetas_tardias']:,}. Resumen en results/p12_audit.md")
