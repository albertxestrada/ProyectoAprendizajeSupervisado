"""
Calidad de datos (P14, D15): scorecard por lote y el informe de las ocho dimensiones.

Un lote es un mes. Cada regla es CRITICAL o WARNING; la decisión del lote:
    CUARENTENA  falla alguna CRITICAL: el mes no se congela.
    NOTIFICAR   solo fallan WARNING: se congela y se avisa en el informe.
    ACEPTAR     no falla ninguna.
Las reglas que miran resultados del vuelo (prevalencia, etiquetas) solo se
aplican a los meses de entrenamiento: en el test serían mirar el objetivo.

Las ocho dimensiones son las habituales (completitud, validez, unicidad,
consistencia, exactitud, actualidad, cobertura y representatividad). Falta
cotejarlas con el Playbook §1.4 del curso (pendiente de Emilio, D15).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from config import DEV_SPLIT, FLIGHT_KEY

# Etiquetas que no pueden tener vacíos en splits/: lo que no tiene etiqueta va a la cuarentena (D22).
LABELS_REQUIRED = ("ArrDelay", "binary_delay", "delay_label")
# Variables cuyo vacío es esperable y no es un problema de calidad: el destino
# fuera de los hubs (H5), la ventana de retrasos vacía (H7) y el viento de
# dirección variable, VRB (H10). Todas tienen su indicador.
EXPECTED_MISSING = ("_dest", "recent_delay_median", "recent_delay_rate", "drct_metar_origin")
IMPOSSIBLE_DURATION_H = 19.5
DECISIONS = ("ACEPTAR", "NOTIFICAR", "CUARENTENA")


@dataclass
class Batch:
    month: str
    split: str
    counts: dict
    rules: list = field(default_factory=list)
    metrics: dict = field(default_factory=dict)

    @property
    def decision(self) -> str:
        failed = {r["nivel"] for r in self.rules if not r["ok"]}
        return "CUARENTENA" if "CRITICAL" in failed else "NOTIFICAR" if "WARNING" in failed else "ACEPTAR"


def _rule(rules, rid, nivel, texto, valor, ok):
    rules.append({"id": rid, "nivel": nivel, "regla": texto, "valor": valor, "ok": bool(ok)})


def evaluate_batch(frame: pd.DataFrame, counts: dict, month: str, split: str, x_columns: list[str]) -> Batch:
    """Aplica las reglas a un mes ya construido (src.dataset.build_month)."""
    b = Batch(month, split, counts)
    n = max(len(frame), 1)
    exact = int(frame.duplicated().sum())
    conflicts = int(frame.duplicated(FLIGHT_KEY, keep=False).sum())
    label_gaps = {c: int(frame[c].isna().sum()) for c in LABELS_REQUIRED}
    n_gaps = sum(label_gaps.values())
    duration_h = (frame["CRSArr_utc"] - frame["CRSDep_utc"]).dt.total_seconds() / 3600
    impossible = int((duration_h > IMPOSSIBLE_DURATION_H).sum())
    cov_fc = counts["con_pronostico_origen"] / n
    cov_metar = counts["con_metar_origen"] / n
    missing = frame[x_columns].isna().mean()
    unexpected = missing[[not c.endswith(EXPECTED_MISSING) and c not in EXPECTED_MISSING for c in missing.index]]
    unexpected = unexpected[unexpected > 0.01]
    balance = counts["operados"] + counts["cancelados"] + counts["desviados"] == counts["vuelos_hub"]

    r = b.rules
    _rule(r, "C1", "CRITICAL", "Todo vuelo tiene zona horaria (P4)", counts["cuarentena_hora"], counts["cuarentena_hora"] == 0)
    _rule(r, "C2", "CRITICAL", "Operados + cancelados + desviados = vuelos de hubs (P5)", balance, balance)
    _rule(r, "C3", "CRITICAL", "Sin filas duplicadas exactas", exact, exact == 0)
    _rule(r, "C6", "CRITICAL", "Sin conflictos de clave: ningún FLIGHT_KEY repetido (D22)", conflicts, conflicts == 0)
    _rule(r, "C7", "CRITICAL", "Sin vacíos en ArrDelay, binary_delay ni delay_label: van a la cuarentena (D22)",
          ", ".join(f"{c} {v}" for c, v in label_gaps.items() if v) or "ninguno", n_gaps == 0)
    _rule(r, "C4", "CRITICAL", "Pronóstico en origen para ≥ 95 % de los vuelos (P8)", round(cov_fc, 4), cov_fc >= 0.95)
    _rule(r, "C5", "CRITICAL", "METAR en origen para ≥ 95 % de los vuelos (P9)", round(cov_metar, 4), cov_metar >= 0.95)
    _rule(r, "W1", "WARNING", "Pronóstico en origen para ≥ 99,5 %", round(cov_fc, 4), cov_fc >= 0.995)
    _rule(r, "W2", "WARNING", "METAR en origen para ≥ 99,5 %", round(cov_metar, 4), cov_metar >= 0.995)
    _rule(r, "W3", "WARNING", f"Sin duraciones programadas de más de {IMPOSSIBLE_DURATION_H} h (H9)", impossible, impossible == 0)
    _rule(r, "W4", "WARNING", "Meses vecinos disponibles para los bordes de P6 y P7",
          "anterior" * (not counts["vecino_anterior"]) + " siguiente" * (not counts["vecino_siguiente"]) or "ambos",
          counts["vecino_anterior"] and counts["vecino_siguiente"])
    _rule(r, "W5", "WARNING", "Ninguna variable de X fuera del destino con más del 1 % vacío",
          ", ".join(f"{c} {v:.1%}" for c, v in unexpected.items()) or "ninguna", unexpected.empty)

    # W7 cuenta filas sin etiqueta válida, no mira cuántos se retrasan: vale también en test.
    quarantined = counts["cuarentena_etiqueta"]
    _rule(r, "W7", "WARNING", "Vuelos en cuarentena de etiqueta ≤ 0,1 % de los operados (P5, D22)",
          f"{quarantined} de {counts['operados']:,}", quarantined <= 0.001 * counts["operados"])

    prevalence = None
    if split == DEV_SPLIT:
        operated = frame["binary_delay"].notna()
        prevalence = float(frame.loc[operated, "binary_delay"].astype(float).mean())
        _rule(r, "W6", "WARNING", "Prevalencia de retraso entre 10 % y 40 % (H12)", round(prevalence, 4), 0.10 <= prevalence <= 0.40)

    b.metrics = {
        "filas": len(frame), "duplicados": exact, "conflictos_clave": conflicts, "duraciones_imposibles": impossible,
        "cobertura_pronostico_origen": cov_fc, "cobertura_metar_origen": cov_metar,
        "cobertura_pronostico_destino": float(frame["temperature_2m_previous_day1_dest"].notna().mean()),
        "edad_metar_origen_p99": float(frame["metar_age_min_origin"].quantile(0.99)),
        "vacios": missing, "prevalencia": prevalence,
        "aerolineas": frame["Reporting_Airline"].nunique(), "destinos": frame["Dest"].nunique(),
    }
    return b


def scorecard(batches: list[Batch]) -> pd.DataFrame:
    """Una fila por lote y regla."""
    rows = [{"mes": b.month, "conjunto": b.split, "decision": b.decision, **rule} for b in batches for rule in b.rules]
    return pd.DataFrame(rows)


def write_report(batches: list[Batch], path: Path, run: dict) -> None:
    """results/quality_report.md: decisión por lote y las ocho dimensiones."""
    if not batches:
        raise ValueError("No hay lotes que informar")
    card = scorecard(batches)
    total = sum(b.metrics["filas"] for b in batches)
    w = lambda key: sum(b.metrics[key] * b.metrics["filas"] for b in batches) / max(total, 1)  # noqa: E731
    vacios = pd.concat([b.metrics["vacios"] * b.metrics["filas"] for b in batches], axis=1).sum(axis=1) / max(total, 1)
    dest_cols = [c for c in vacios.index if c.endswith("_dest")]
    other = vacios.drop(dest_cols).sort_values(ascending=False)
    train = [b for b in batches if b.split == DEV_SPLIT and b.metrics["prevalencia"] is not None]

    lote = "\n".join(
        f"| {b.month} | {b.split} | {b.metrics['filas']:,} | **{b.decision}** | "
        + (", ".join(f"{x['id']} ({x['valor']})" for x in b.rules if not x["ok"]) or "—") + " |"
        for b in batches)
    reglas = card.drop_duplicates("id")[["id", "nivel", "regla"]]
    reglas_md = "\n".join(f"| {r.id} | {r.nivel} | {r.regla} |" for r in reglas.itertuples())
    counts = pd.DataFrame([b.counts for b in batches]).sum(numeric_only=True)
    prev = ", ".join(f"{b.month} {100 * b.metrics['prevalencia']:.1f} %" for b in train) or "sin meses de entrenamiento"
    dirty = {True: ", **con cambios sin confirmar**: el commit no basta para reproducirlo",
             None: " (no se pudo comprobar si había cambios sin confirmar)"}.get(run.get("git_cambios_sin_confirmar"), "")

    text = f"""# Informe de calidad (P14)

Generado por `python -m src.freeze` el {run['created_utc']}, sobre `{run['raiz']}` ({run['data_version']}),
meses {batches[0].month} a {batches[-1].month}. Commit `{run['git_commit'] or 'sin git'}`{dirty}.
Reglas y decisión por lote en `{run['scorecard']}`; manifiesto de ejecución en `{run['manifest']}`.

> Las ocho dimensiones son las habituales en calidad de datos; falta cotejarlas con el Playbook §1.4 (D15).

## Decisión por lote

| Mes | Conjunto | Vuelos congelados | Decisión | Reglas que fallan |
|---|---|---|---|---|
{lote}

| Regla | Nivel | Qué comprueba |
|---|---|---|
{reglas_md}

Un lote en CUARENTENA no se congela. NOTIFICAR se congela y queda aquí avisado.

## Las ocho dimensiones

1. **Completitud.** Fuera del destino, la variable con más vacíos es `{other.index[0]}`
   ({100 * other.iloc[0]:.2f} %); las de destino llegan al {100 * vacios[dest_cols].max():.1f} %, porque solo hay clima
   para los 20 hubs (H5). Los vacíos se imputan dentro del `Pipeline` con train y se marcan (D14).
2. **Validez.** Las horas pasan a UTC con la zona de cada aeropuerto (P4); visibilidad y techo se recortan a
   sus topes (D11). En cuarentena, fuera de `splits/` y con su clave y motivo en `{run.get('cuarentena', 'la tabla de cuarentena')}`:
   {int(counts.get('cuarentena_hora', 0)):,} vuelos sin zona horaria (P4) y {int(counts.get('cuarentena_etiqueta', 0)):,}
   operados sin etiqueta válida, por retraso sin minutos de causa o sin `ArrDelay` (P5, D22).
3. **Unicidad.** En dos niveles (D22): {sum(b.metrics['duplicados'] for b in batches):,} filas duplicadas exactas y
   {sum(b.metrics['conflictos_clave'] for b in batches):,} conflictos de clave en lo congelado, con la clave de negocio
   ({', '.join(FLIGHT_KEY)}). Entre todos los vuelos de hubs, cancelados incluidos, hay
   {int(counts.get('conflictos_clave_hubs', 0)):,} filas con la clave repetida (H20).
4. **Consistencia.** En cada lote, operados + cancelados + desviados = vuelos de hubs (regla C2).
   Fuera del problema: {int(counts['cancelados']):,} cancelados y {int(counts['desviados']):,} desviados.
5. **Exactitud.** {sum(b.metrics['duraciones_imposibles'] for b in batches):,} vuelos con más de
   {IMPOSSIBLE_DURATION_H} h programadas: errores de horario de BTS (H9).
6. **Actualidad.** Nada posterior a T_corte: pronóstico predicho 24 h antes (P8), METAR estrictamente anterior
   al corte (P9; P99 de antigüedad en origen: {max(b.metrics['edad_metar_origen_p99'] for b in batches):.0f} min) y
   ventana de retrasos que termina en el corte (P6). Las pruebas lo comprueban.
7. **Cobertura.** Pronóstico en origen para el {100 * w('cobertura_pronostico_origen'):.2f} % de los vuelos y METAR
   para el {100 * w('cobertura_metar_origen'):.2f} %; en destino, pronóstico para el
   {100 * w('cobertura_pronostico_destino'):.1f} %.
8. **Representatividad.** La población son las salidas desde los 20 hubs (D5): {int(counts['vuelos_hub']):,} vuelos de
   {int(counts['bts_leidos']):,} leídos ({100 * counts['vuelos_hub'] / max(counts['bts_leidos'], 1):.1f} %). Los
   aeropuertos medianos y pequeños quedan fuera (H14). Prevalencia por mes de entrenamiento: {prev}.
"""
    Path(path).write_text(text, encoding="utf-8")


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
