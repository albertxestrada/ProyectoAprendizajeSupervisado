"""
Calidad de datos (P14, D15, D22, D23): scorecard por lote y el informe de las ocho dimensiones.

Un lote es un mes. Cada control sigue el esquema del Playbook §1.5:
    control, dimension, observed, operator, threshold, unit, severity, status, on_failure
La decisión del lote sale de los controles que fallan:
    CUARENTENA  falla alguno CRITICAL: el mes no se congela.
    NOTIFICAR   solo fallan WARNING: se congela y se avisa en el informe.
    ACEPTAR     no falla ninguno.
Los controles que miran el valor de la etiqueta (prevalencia) solo se aplican
al año de desarrollo: en el test serían mirar el objetivo. Que la etiqueta no
esté vacía (C7) y cuántos vuelos van a la cuarentena de etiqueta (W7) sí se
miran en los dos: es integridad, no el valor (D22).

Las ocho dimensiones son las del Playbook §1.4: completitud, unicidad,
consistencia, validez, exactitud, puntualidad, cobertura y representatividad.
Cobertura y representatividad se miden por grupo (tamaño FAA del origen,
aerolínea y mes) frente a la población de BTS, no solo como un total.
"""

from __future__ import annotations

import hashlib
import operator as op
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from config import DEV_SPLIT, FLIGHT_KEY, IMPOSSIBLE_DURATION_H

# Etiquetas que no pueden tener vacíos en splits/: lo que no tiene etiqueta va a la cuarentena (D22).
LABELS_REQUIRED = ("ArrDelay", "binary_delay", "delay_label")
# Variables cuyo vacío es esperable y no es un problema de calidad: el destino
# fuera de los hubs (H5), la ventana de retrasos vacía (H7) y el viento de
# dirección variable, VRB (H10). Todas tienen su indicador.
EXPECTED_MISSING = ("_dest", "recent_delay_median", "recent_delay_rate", "drct_metar_origin")
ELAPSED_TOLERANCE_MIN = 1          # CRSElapsedTime es entero en minutos
METAR_AGE_SLA_MIN = 120            # Puntualidad: P99 de la antigüedad del METAR en origen
DIMENSIONS = ("Completitud", "Unicidad", "Consistencia", "Validez", "Exactitud", "Puntualidad", "Cobertura",
              "Representatividad")
DECISIONS = ("ACEPTAR", "NOTIFICAR", "CUARENTENA")
SCORECARD_COLUMNS = ["control", "dimension", "observed", "operator", "threshold", "unit", "severity", "status",
                     "on_failure"]
ON_FAILURE = {"CRITICAL": "CUARENTENA: el lote no se congela",
              "WARNING": "NOTIFICAR: se congela y se avisa en el informe"}
OPERATORS = {"==": op.eq, "<=": op.le, ">=": op.ge}
FAA_SIZES = ("large", "medium", "small", "nonhub")


@dataclass
class Batch:
    month: str
    split: str
    counts: dict
    rules: list = field(default_factory=list)
    metrics: dict = field(default_factory=dict)

    @property
    def decision(self) -> str:
        failed = {r["severity"] for r in self.rules if r["status"] == "FAIL"}
        return "CUARENTENA" if "CRITICAL" in failed else "NOTIFICAR" if "WARNING" in failed else "ACEPTAR"


def _control(rules, control, dimension, description, observed, operator, threshold, unit, severity, detail=""):
    """Añade un control con el esquema del Playbook §1.5; status sale de comparar observed con threshold."""
    if dimension not in DIMENSIONS:
        raise ValueError(f"Dimensión desconocida: {dimension}")
    status = "PASS" if OPERATORS[operator](observed, threshold) else "FAIL"
    rules.append({"control": control, "dimension": dimension, "observed": observed, "operator": operator,
                  "threshold": threshold, "unit": unit, "severity": severity, "status": status,
                  "on_failure": ON_FAILURE[severity], "description": description, "detail": detail})


def _faa_size(origins: pd.Series) -> pd.Series:
    from src.data.reference import load_airports  # noqa: PLC0415 (solo al evaluar)
    return origins.map(load_airports()["faa_size"]).fillna("sin_tamaño")


def evaluate_batch(frame: pd.DataFrame, counts: dict, month: str, split: str, x_columns: list[str],
                   population: pd.DataFrame | None = None) -> Batch:
    """
    Aplica los controles a un mes ya construido (src.dataset.build_month).

    Args:
        population: vuelos programados del mes en BTS, de todos los orígenes
            (Origin y Reporting_Airline), para cobertura y representatividad por grupo.
            Sin ella, esas tablas quedan vacías.
    """
    b = Batch(month, split, counts)
    n = max(len(frame), 1)
    exact_dup = int(frame.duplicated().sum())
    # Filas que comparten FLIGHT_KEY con otra, como src.dataset.key_conflicts (H20).
    key_conflicts = int(frame.duplicated(FLIGHT_KEY, keep=False).sum())
    target_nulls = {t: int(frame[t].isna().sum()) for t in LABELS_REQUIRED}
    duration_min = (frame["CRSArr_utc"] - frame["CRSDep_utc"]).dt.total_seconds() / 60
    impossible = int(((duration_min <= 0) | (duration_min > IMPOSSIBLE_DURATION_H * 60)).sum())
    elapsed = pd.to_numeric(frame["CRSElapsedTime"], errors="coerce")
    agree = float(((duration_min - elapsed).abs() <= ELAPSED_TOLERANCE_MIN).mean())
    cov_fc = counts["con_pronostico_origen"] / n
    cov_metar = counts["con_metar_origen"] / n
    age_p99 = float(frame["metar_age_min_origin"].quantile(0.99))
    missing = frame[x_columns].isna().mean()
    unexpected = missing[[not c.endswith(EXPECTED_MISSING) and c not in EXPECTED_MISSING for c in missing.index]]
    unexpected = unexpected[unexpected > 0.01]
    balance = counts["operados"] + counts["cancelados"] + counts["desviados"] == counts["vuelos_hub"]
    no_neighbor = [name for name, ok in (("anterior", counts["vecino_anterior"]),
                                         ("siguiente", counts["vecino_siguiente"])) if not ok]

    r = b.rules
    _control(r, "C1", "Validez", "Todo vuelo tiene zona horaria para pasar a UTC (P4)",
             int(counts["cuarentena_hora"]), "==", 0, "vuelos", "CRITICAL")
    _control(r, "C2", "Consistencia", "Operados + cancelados + desviados = vuelos de hubs (P5)",
             int(balance), "==", 1, "booleano", "CRITICAL")
    _control(r, "C3", "Unicidad", "Sin filas duplicadas exactas", exact_dup, "==", 0, "filas", "CRITICAL")
    _control(r, "C6", "Unicidad", f"Sin conflictos de clave: ningún FLIGHT_KEY repetido ({', '.join(FLIGHT_KEY)}, D22)",
             key_conflicts, "==", 0, "filas", "CRITICAL")
    _control(r, "C7", "Completitud", "Sin vacíos en ArrDelay, binary_delay ni delay_label: van a la cuarentena (D22)",
             sum(target_nulls.values()), "==", 0, "valores", "CRITICAL",
             ", ".join(f"{t} {v}" for t, v in target_nulls.items() if v))
    _control(r, "C4", "Completitud", "Pronóstico en origen (P8)", round(cov_fc, 6), ">=", 0.95, "proporción", "CRITICAL")
    _control(r, "C5", "Completitud", "METAR en origen (P9)", round(cov_metar, 6), ">=", 0.95, "proporción", "CRITICAL")
    _control(r, "W1", "Completitud", "Pronóstico en origen, nivel de aviso", round(cov_fc, 6), ">=", 0.995,
             "proporción", "WARNING")
    _control(r, "W2", "Completitud", "METAR en origen, nivel de aviso", round(cov_metar, 6), ">=", 0.995,
             "proporción", "WARNING")
    _control(r, "W4", "Completitud", "Meses vecinos para los bordes de P6 y P7", len(no_neighbor), "==", 0,
             "meses que faltan", "WARNING", ", ".join(no_neighbor))
    _control(r, "W5", "Completitud", "Variables de X (fuera de los vacíos esperados) con más del 1 % vacío",
             len(unexpected), "==", 0, "variables", "WARNING", ", ".join(f"{c} {v:.1%}" for c, v in unexpected.items()))
    # Guarda: P4 ya manda estas filas a la cuarentena (A09); si alguna llega aquí, algo se saltó ese paso.
    _control(r, "W3", "Consistencia", f"Ningún vuelo congelado con duración programada ≤ 0 o > {IMPOSSIBLE_DURATION_H} h: "
             "van a la cuarentena en P4 (H9, A09)", impossible, "==", 0, "vuelos", "WARNING",
             f"{int(counts.get('cuarentena_duracion', 0))} en la cuarentena de duración")
    _control(r, "W8", "Exactitud", "Duración UTC = CRSElapsedTime publicado por BTS (referencia independiente, H6)",
             round(agree, 6), ">=", 0.999, "proporción", "WARNING")
    _control(r, "W9", "Puntualidad", "P99 de la antigüedad del METAR de origen en T_corte (SLA)",
             round(age_p99, 1), "<=", METAR_AGE_SLA_MIN, "minutos", "WARNING")
    # W7 cuenta filas sin etiqueta válida, no mira cuántos se retrasan: vale también en test (D22).
    quarantined = int(counts["cuarentena_etiqueta"])
    _control(r, "W7", "Completitud", "Vuelos en cuarentena de etiqueta: como mucho el 0,1 % de los operados (P5, D22)",
             quarantined, "<=", int(0.001 * counts["operados"]), "vuelos", "WARNING",
             f"{quarantined} de {counts['operados']:,}")

    prevalence = None
    if split == DEV_SPLIT:
        operated = frame["binary_delay"].notna()
        prevalence = float(frame.loc[operated, "binary_delay"].astype(float).mean())
        _control(r, "W6", "Validez", "Prevalencia de retraso en el rango plausible (H12)", round(prevalence, 4),
                 ">=", 0.10, "proporción", "WARNING")
        _control(r, "W10", "Validez", "Prevalencia de retraso por debajo del máximo plausible (H12)",
                 round(prevalence, 4), "<=", 0.40, "proporción", "WARNING")

    groups = {}
    if population is not None:
        groups = {
            "faa_poblacion": _faa_size(population["Origin"]).value_counts().to_dict(),
            "faa_muestra": _faa_size(frame["Origin"]).value_counts().to_dict(),
            "origenes_poblacion": population.groupby(_faa_size(population["Origin"]))["Origin"].agg(set).to_dict(),
            "origenes_muestra": frame.groupby(_faa_size(frame["Origin"]))["Origin"].agg(set).to_dict(),
            "aerolineas_poblacion": int(population["Reporting_Airline"].nunique()),
            "vuelos_poblacion": len(population),
        }
    b.metrics = {
        "filas": len(frame), "duplicados_exactos": exact_dup, "conflictos_clave": key_conflicts,
        "objetivos_vacios": target_nulls, "duraciones_imposibles": impossible, "concordancia_duracion": agree,
        "cobertura_pronostico_origen": cov_fc, "cobertura_metar_origen": cov_metar,
        "cobertura_pronostico_destino": float(frame["temperature_2m_previous_day1_dest"].notna().mean()),
        "edad_metar_origen_p99": age_p99, "vacios": missing, "prevalencia": prevalence,
        "aerolineas": frame["Reporting_Airline"].nunique(), "destinos": frame["Dest"].nunique(), **groups,
    }
    return b


def scorecard(batches: list[Batch]) -> pd.DataFrame:
    """Una fila por lote y control: mes, conjunto, decisión, las 9 columnas del Playbook y el detalle."""
    rows = [{"mes": b.month, "conjunto": b.split, "decision": b.decision, **rule} for b in batches for rule in b.rules]
    return pd.DataFrame(rows, columns=["mes", "conjunto", "decision", *SCORECARD_COLUMNS, "description", "detail"])


def frame_signature(frame: pd.DataFrame) -> str:
    """SHA-256 estable del contenido, columnas y tipos: misma tabla, misma firma (Playbook §5.3)."""
    h = hashlib.sha256()
    h.update(repr([(c, str(t)) for c, t in frame.dtypes.items()]).encode())
    h.update(pd.util.hash_pandas_object(frame, index=True).to_numpy().tobytes())
    return h.hexdigest()


def group_tables(batches: list[Batch]) -> pd.DataFrame:
    """
    Cobertura y representatividad relativa por tamaño FAA del origen (S01).

    representación = % de la muestra / % de la población. 1 es proporcional;
    0, que el grupo no está. La población son los vuelos programados de todos los
    orígenes de BTS; la muestra, los operados que se congelan.
    """
    with_groups = [b for b in batches if "faa_poblacion" in b.metrics]
    if not with_groups:
        return pd.DataFrame()
    sum_dicts = lambda key: pd.DataFrame([b.metrics[key] for b in with_groups]).sum()  # noqa: E731
    pop, sample = sum_dicts("faa_poblacion"), sum_dicts("faa_muestra")
    # Aeropuertos distintos en todo el periodo: la unión de los de cada mes.
    def distinct(key):
        union: dict[str, set] = {}
        for b in with_groups:
            for size, airports in b.metrics[key].items():
                union.setdefault(size, set()).update(airports)
        return pd.Series({size: len(a) for size, a in union.items()}, dtype="int64")
    ap_pop, ap_sample = distinct("origenes_poblacion"), distinct("origenes_muestra")
    sizes = [s for s in (*FAA_SIZES, *sorted(set(pop.index) - set(FAA_SIZES)))]
    table = pd.DataFrame(index=sizes)
    table["vuelos_poblacion"] = pop.reindex(sizes).fillna(0).astype(int)
    table["vuelos_muestra"] = sample.reindex(sizes).fillna(0).astype(int)
    table["aeropuertos_poblacion"] = ap_pop.reindex(sizes).fillna(0).astype(int)
    table["aeropuertos_muestra"] = ap_sample.reindex(sizes).fillna(0).astype(int)
    table["cobertura_vuelos"] = table["vuelos_muestra"] / table["vuelos_poblacion"].where(table["vuelos_poblacion"] > 0)
    share_pop = table["vuelos_poblacion"] / table["vuelos_poblacion"].sum()
    share_sample = table["vuelos_muestra"] / max(table["vuelos_muestra"].sum(), 1)
    table["representacion"] = share_sample / share_pop.where(share_pop > 0)
    return table[table["vuelos_poblacion"] > 0]


def write_report(batches: list[Batch], path: Path, run: dict) -> None:
    """results/quality_report.md: decisión por lote, las ocho dimensiones del Playbook y la idempotencia."""
    if not batches:
        raise ValueError("No hay lotes que informar")
    card = scorecard(batches)
    total = sum(b.metrics["filas"] for b in batches)
    w = lambda key: sum(b.metrics[key] * b.metrics["filas"] for b in batches) / max(total, 1)  # noqa: E731
    vacios = pd.concat([b.metrics["vacios"] * b.metrics["filas"] for b in batches], axis=1).sum(axis=1) / max(total, 1)
    dest_cols = [c for c in vacios.index if c.endswith("_dest")]
    other = vacios.drop(dest_cols).sort_values(ascending=False)
    dev = [b for b in batches if b.split == DEV_SPLIT and b.metrics["prevalencia"] is not None]
    counts = pd.DataFrame([b.counts for b in batches]).sum(numeric_only=True)
    target_nulls = pd.DataFrame([b.metrics["objetivos_vacios"] for b in batches]).sum()
    groups = group_tables(batches)
    checks = run.get("checks", {})

    lote = "\n".join(
        f"| {b.month} | {b.split} | {b.metrics['filas']:,} | **{b.decision}** | "
        + (", ".join(f"{x['control']} ({x['observed']})" for x in b.rules if x["status"] == "FAIL") or "—") + " |"
        for b in batches)
    controls = card.drop_duplicates("control")
    controls_md = "\n".join(
        f"| {r.control} | {r.dimension} | {r.description} | `{r.operator} {r.threshold}` {r.unit} | {r.severity} |"
        for r in controls.itertuples())
    prev = ", ".join(f"{b.month} {100 * b.metrics['prevalencia']:.1f} %" for b in dev) or "sin meses de desarrollo"
    dirty = {True: ", **con cambios sin confirmar**: el commit no basta para reproducirlo",
             None: " (no se pudo comprobar si había cambios sin confirmar)"}.get(run.get("git_cambios_sin_confirmar"), "")
    if groups.empty:
        groups_md = "Sin población de referencia en esta ejecución."
    else:
        groups_md = "| Tamaño FAA del origen | Vuelos en BTS | Congelados | Aeropuertos en BTS | Con vuelos congelados | Cobertura | Representación |\n|---|---|---|---|---|---|---|\n" + "\n".join(
            f"| {s} | {int(g.vuelos_poblacion):,} | {int(g.vuelos_muestra):,} | {int(g.aeropuertos_poblacion)} | "
            f"{int(g.aeropuertos_muestra)} | {g.cobertura_vuelos:.1%} | {g.representacion:.2f} |"
            for s, g in groups.iterrows())
    airlines_pop = max((b.metrics.get("aerolineas_poblacion", 0) for b in batches), default=0)
    airlines = max(b.metrics["aerolineas"] for b in batches)
    months_md = ", ".join(f"{b.month} {b.metrics['filas'] / b.metrics['vuelos_poblacion']:.0%}"
                          for b in batches if b.metrics.get("vuelos_poblacion"))
    idem = checks.get("idempotent")
    idem_md = ("no se comprobó en esta ejecución" if idem is None else
               f"**{'sí' if idem else 'NO'}**: {checks.get('detalle', '')}")

    text = f"""# Informe de calidad (P14)

Generado por `python -m src.freeze` el {run['created_utc']}, sobre `{run['raiz']}` ({run['data_version']}),
meses {batches[0].month} a {batches[-1].month}. Commit `{run['git_commit'] or 'sin git'}`{dirty}.
Contrato de datos v{run.get('contract_version', '?')}. Controles y decisión por lote en `{run['scorecard']}`,
con el esquema del Playbook §1.5; registro de transformaciones en `{run.get('decision_log', 'decision_log.csv')}`;
manifiesto de ejecución en `{run['manifest']}`.

## Decisión por lote

| Mes | Conjunto | Vuelos congelados | Decisión | Controles que fallan |
|---|---|---|---|---|
{lote}

| Control | Dimensión | Qué comprueba | Umbral | Severidad |
|---|---|---|---|---|
{controls_md}

CRITICAL que falla: {ON_FAILURE['CRITICAL']}. WARNING que falla: {ON_FAILURE['WARNING']}.

## Las ocho dimensiones (Playbook §1.4)

1. **Completitud** (C4, C5, C7, W1, W2, W4, W5, W7). Etiquetas vacías en lo congelado:
   {', '.join(f'{t} {int(v):,}' for t, v in target_nulls.items())}. En cuarentena, fuera de `splits/` y con su clave
   y motivo en `{run.get('cuarentena', 'la tabla de cuarentena')}`: {int(counts.get('cuarentena_etiqueta', 0)):,}
   operados sin etiqueta válida, por retraso sin minutos de causa o sin `ArrDelay` (P5, D22). Fuera del destino, la variable con más vacíos
   es `{other.index[0]}` ({100 * other.iloc[0]:.2f} %); las de destino llegan al {100 * vacios[dest_cols].max():.1f} %
   porque solo hay clima para los 20 hubs (H5): es «no aplicable», no un fallo de captura. Los vacíos se imputan
   dentro del `Pipeline` con train y se marcan (D14).
2. **Unicidad** (C3, C6). En dos niveles (Playbook §3.3, D22): {sum(b.metrics['duplicados_exactos'] for b in batches):,}
   filas duplicadas exactas y {sum(b.metrics['conflictos_clave'] for b in batches):,} filas en conflicto de clave en lo
   congelado, con la clave de negocio ({', '.join(FLIGHT_KEY)}). Entre todos los vuelos de hubs, cancelados
   incluidos, hay {int(counts.get('conflictos_clave_hubs', 0)):,} filas con la clave repetida (H20).
3. **Consistencia** (C2, W3). En cada lote, operados + cancelados + desviados = vuelos de hubs. Fuera del problema:
   {int(counts['cancelados']):,} cancelados y {int(counts['desviados']):,} desviados.
   {int(counts.get('cuarentena_duracion', 0)):,} vuelos (todos los orígenes) con duración programada ≤ 0 o mayor de
   {IMPOSSIBLE_DURATION_H} h, errores de horario de BTS (H9), van a la cuarentena en P4 y no entran en P6 ni P7 (A09);
   en lo congelado quedan {sum(b.metrics['duraciones_imposibles'] for b in batches):,}.
4. **Validez** (C1, W6, W10). {int(counts.get('cuarentena_hora', 0)):,} vuelos sin zona horaria, en la cuarentena
   (P4). Visibilidad y
   techo se recortan a sus topes (D11): los recortes se cuentan en el registro de transformaciones.
   Prevalencia por mes de desarrollo: {prev}.
5. **Exactitud** (W8). Contraste con una referencia independiente: la duración calculada en UTC coincide con
   `CRSElapsedTime`, que BTS publica y la conversión no usa, en el {100 * w('concordancia_duracion'):.3f} % de los
   vuelos (tolerancia {ELAPSED_TOLERANCE_MIN} min). La muestra manual de 20 vuelos (P4) está en
   `results/tables/p4_utc_sample_20.csv`, y la lluvia reconstruida reproduce la observada con residuo 0 (H9).
6. **Puntualidad** (W9). En T_corte, el METAR de origen tiene como mucho
   {max(b.metrics['edad_metar_origen_p99'] for b in batches):.0f} min en el P99 (SLA: {METAR_AGE_SLA_MIN} min).
   El pronóstico se emitió al menos 19,5 h antes del corte (P8). En operación, BTS publica cada mes con unos
   49–52 días de retraso: sirve para entrenar, no para predecir en vivo (I6).
7. **Cobertura**. Pronóstico en origen para el {100 * w('cobertura_pronostico_origen'):.2f} % de los vuelos y METAR
   para el {100 * w('cobertura_metar_origen'):.2f} %; en destino, pronóstico para el
   {100 * w('cobertura_pronostico_destino'):.1f} %. Aerolíneas: {airlines} de {airlines_pop} que reportan a BTS.
   Por grupo de población, en la tabla de abajo.
8. **Representatividad**. Representación relativa = % en lo congelado / % en BTS, por tamaño FAA del origen (S01).
   La población congelada son las salidas desde los 20 hubs (D5, D17): {int(counts['vuelos_hub']):,} de
   {int(counts['bts_leidos']):,} vuelos leídos. Proporción congelada por mes: {months_md or '—'}.

{groups_md}

Un 0 en representación quiere decir que el grupo no está: el modelo no dice nada de esos orígenes, y la equidad
se mide por el tamaño del destino (I3).

## Idempotencia (Playbook §5.3)

¿Repetir la preparación da la misma tabla? {idem_md}
"""
    Path(path).write_text(text, encoding="utf-8")


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
