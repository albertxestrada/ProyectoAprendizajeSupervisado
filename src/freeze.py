"""
Congelación de los datos preparados (P14, D15).

Uso, desde la raíz:
    python -m src.freeze                                   # los 24 meses, a data/processed/splits/
    python -m src.freeze --start 2024-03 --end 2024-03 --dest <carpeta> --informes <carpeta> \
        --cuarentena <carpeta>/quarantine.parquet                       # prueba, sin tocar lo congelado

Mes a mes: construye la tabla con src.dataset (P4–P10, con los meses vecinos),
la evalúa con src.quality, y si el lote no está en CUARENTENA la escribe en
{dest}/{desarrollo|test}_{AAAA-MM}.parquet. Los meses del año de desarrollo
(TRAIN_START a EDA_END: los cuatro cortes y el entrenamiento final) son
desarrollo; los de TEST_START a TEST_END, test. Se leen con src.dataset.load_frozen()
y load_fold().
Escribe además:
    data/processed/quarantine.parquet  vuelos retirados (sin hora UTC, sin etiqueta válida), con clave y motivo (D22)
    results/quality_report.md      decisión por lote, las ocho dimensiones del Playbook e idempotencia
    results/tables/p14_scorecard.csv   controles con el esquema del Playbook §1.5
    results/decision_log.csv       cada transformación: mes, step, policy, affected_rows, result
    results/run_manifest.json      contrato, versión de datos, commit, parámetros, entradas (crudos y
                                   referencia), salidas con SHA-256 y checks.idempotent
Desde ese momento, nadie toca los datos sin una fila nueva en el registro.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
import platform
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parent.parent))
import config
from config import IMPOSSIBLE_DURATION_H
from src.data.checks import missing_features
from src.data.load import IEM_TRACE_VALUE, load_iem, load_open_meteo
from src.data.manifest import read_manifest
from src.dataset import QUARANTINE_COLUMNS, build_month, load_month
from src.preprocessing import prepare_metar, reconstruct_rain
from src.quality import evaluate_batch, frame_signature, scorecard, utc_now, write_report

log = logging.getLogger(__name__)


def months_between(start: str, end: str) -> list[str]:
    return [str(p) for p in pd.period_range(start[:7], end[:7], freq="M")]


def split_of(month: str) -> str | None:
    """desarrollo si el mes cae en el año de desarrollo, test si en el test; None si en ninguno."""
    first = pd.Period(month, freq="M").start_time
    if pd.Timestamp(config.TRAIN_START) <= first <= pd.Timestamp(config.EDA_END):
        return config.DEV_SPLIT
    if pd.Timestamp(config.TEST_START) <= first <= pd.Timestamp(config.TEST_END):
        return config.TEST_SPLIT
    return None


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


ROOT = Path(__file__).resolve().parent.parent


def _git_commit() -> str | None:
    """Commit actual. Lee .git directamente, así no hace falta git en el PATH."""
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, cwd=ROOT)
        return out.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        pass
    git = ROOT / ".git"
    try:
        head = (git / "HEAD").read_text(encoding="utf-8").strip()
        if not head.startswith("ref:"):
            return head
        ref = head.split(" ", 1)[1]
        if (git / ref).exists():
            return (git / ref).read_text(encoding="utf-8").strip()
        for line in (git / "packed-refs").read_text(encoding="utf-8").splitlines():
            if line.endswith(" " + ref):
                return line.split(" ", 1)[0]
    except OSError:
        return None
    return None


def _git_dirty() -> bool | None:
    """True si hay cambios sin confirmar: entonces el commit no basta para reproducir la ejecución."""
    try:
        out = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], capture_output=True,
                             text=True, check=True, cwd=ROOT)
        return bool(out.stdout.strip())
    except (OSError, subprocess.CalledProcessError):
        return None


def _rel(path) -> str:
    """Ruta relativa a la raíz del proyecto si está dentro; si no, tal cual."""
    p = Path(path).resolve()
    try:
        return p.relative_to(ROOT).as_posix()
    except ValueError:
        return p.as_posix()


def _compact(frame: pd.DataFrame) -> pd.DataFrame:
    """float64 -> float32 en las variables: la mitad de disco y de memoria al leer."""
    out = frame.copy()
    floats = out.select_dtypes("float64").columns.difference(["ArrDelay"])
    out[floats] = out[floats].astype(np.float32)
    return out


DECISION_LOG_COLUMNS = ["mes", "step", "policy", "affected_rows", "result"]   # Playbook §5.2, más el mes
REMOVED = "excluidas"   # result de los pasos que quitan vuelos: cuadran con leídos - operados


def _decision_rows(month: str, c: dict, decision: str) -> list[dict]:
    """Una fila por paso que quita o cambia vuelos en el mes."""
    duracion = c.get("cuarentena_duracion", 0)
    clave = c.get("cuarentena_clave", 0)
    fuera_hubs = c["bts_leidos"] - c["cuarentena_hora"] - clave - duracion - c["vuelos_hub"]
    rows = [
        ("cuarentena horaria", "sin zona horaria para pasar a UTC (P4)", c["cuarentena_hora"],
         f"{REMOVED}: a quarantine.parquet con clave y motivo"),
        ("cuarentena de clave", "falta algún campo de FLIGHT_KEY en BTS: no se inventa un ID (P4, H30)", clave,
         f"{REMOVED}: a quarantine.parquet con clave y motivo"),
        ("cuarentena de duración", f"duración programada ≤ 0 o > {IMPOSSIBLE_DURATION_H} h: error de horario de BTS "
         "(P4, A09); tampoco entra en P6 ni P7", duracion, f"{REMOVED}: a quarantine.parquet con clave y motivo"),
        ("población", "el origen no es uno de los 20 hubs (D5, D17)", fuera_hubs,
         f"{REMOVED}; se usaron para P6 y P7"),
        ("cancelados", "sin llegada: fuera de clasificación y regresión (P5)", c["cancelados"],
         f"{REMOVED}; se usaron para P6 y P7"),
        ("desviados", "no llegan a su destino (P5)", c["desviados"], f"{REMOVED}; se usaron para P6 y P7"),
        ("cuarentena de etiqueta", "operado sin etiqueta válida (retraso sin causa o sin ArrDelay) (P5, D22)",
         c["cuarentena_etiqueta"], f"{REMOVED}: a quarantine.parquet con clave y motivo"),
        ("pronóstico tras el corte", "la corrida del destino es posterior a T_corte: ese lado a NaN (P8)",
         c.get("pronostico_anulado_tras_corte", 0), "fila conservada, pronóstico de destino vacío"),
    ]
    if decision == "CUARENTENA":
        rows.append(("lote", "falla un control CRITICAL (P14)", c["operados"] - c["cuarentena_etiqueta"],
                     f"{REMOVED}: el mes no se congela"))
    return [{"mes": month, "step": s, "policy": p, "affected_rows": int(n), "result": r} for s, p, n, r in rows]


def _global_rows(forecast: pd.DataFrame, iem: pd.DataFrame, metar: pd.DataFrame) -> list[dict]:
    """Transformaciones del clima, que valen para todo el periodo (mes «todos»)."""
    t = metar.attrs.get("metar_transformations", {})
    trace = int((pd.to_numeric(iem.get("p01i"), errors="coerce") == float(IEM_TRACE_VALUE)).sum()) \
        if "p01i" in iem.columns else 0
    rows = [
        ("lluvia reconstruida", "rain = precipitation − showers − snowfall × 10/7 en el hueco de H1 (P8)",
         int(forecast["rain_reconstructed"].sum()), "horas de pronóstico rellenadas y marcadas en rain_reconstructed"),
        ("METAR duplicados", "misma estación y minuto en IEM: se conserva el reporte más completo (A06, H19)",
         metar.attrs.get("metar_duplicates_dropped", 0), "reportes METAR quitados, no vuelos"),
        ("traza de lluvia", "T en p01i pasa a 0,0001: llovió menos de 0,01 pulgadas (D3)", trace,
         "reportes METAR con traza"),
        ("visibilidad al tope", f"vsby mayor de {config.VSBY_MAX_SM} millas pasa a {config.VSBY_MAX_SM} (D11)",
         t.get("vsby_clipped", 0), "reportes METAR recortados"),
        ("techo al tope", f"capa más baja por encima de {config.CEILING_UNLIMITED_FT} ft pasa al tope (D11)",
         t.get("ceiling_capped", 0), "reportes METAR recortados"),
        ("viento imposible", f"sknt a NaN si la racha es menor o pasa de {config.SKNT_MAX_WITHOUT_WX} kt sin fenómeno (D27, H23)",
         t.get("sknt_implausible", 0), "reportes METAR con sknt vacío"),
        ("racha sin informar", "gust vacío pasa al viento sostenido sknt (D11, H2)", t.get("gust_from_sknt", 0),
         "reportes METAR rellenados"),
    ]
    return [{"mes": "todos", "step": s, "policy": p, "affected_rows": int(n), "result": r} for s, p, n, r in rows]


def idempotency_checks(forecast: pd.DataFrame, rebuild) -> dict:
    """
    Playbook §5.3: repetir la preparación no cambia el resultado.

    - reconstruct_rain aplicada otra vez sobre su salida da la misma tabla.
    - rebuild() construye otra vez un mes desde los crudos; su firma tiene que
      coincidir con la de la primera vez (lo hace run() con el primer mes).
    """
    rain_ok = frame_signature(reconstruct_rain(forecast)) == frame_signature(forecast)
    month, first, second = rebuild()
    month_ok = first == second
    return {"idempotent": bool(rain_ok and month_ok), "reconstruct_rain": bool(rain_ok),
            "mes_reconstruido": month, "mes_misma_firma": bool(month_ok),
            "detalle": f"reconstruct_rain dos veces {'igual' if rain_ok else 'DISTINTA'}; "
                       f"{month} construido dos veces {'igual' if month_ok else 'DISTINTO'}"}


def _reference_files(raiz: Path) -> list[dict]:
    """Las tablas de referencia versionadas (data/reference/), con su SHA-256."""
    ref = Path(raiz) / "reference"
    return [{"ruta": p.relative_to(raiz).as_posix(), "sha256": sha256(p), "bytes": p.stat().st_size}
            for p in sorted(ref.glob("*")) if p.is_file() and not p.name.startswith(".")]


def run(start: str = config.DATA_START, end: str = config.DATA_END, raiz: Path = config.DATA_DIR,
        dest: Path = config.SPLITS_DIR, informes: Path = config.RESULTS_DIR,
        cuarentena: Path = config.QUARANTINE_PATH) -> dict:
    dest, informes, cuarentena = Path(dest), Path(informes), Path(cuarentena)
    dest.mkdir(parents=True, exist_ok=True)
    (informes / "tables").mkdir(parents=True, exist_ok=True)
    started = utc_now()
    # Al empezar, antes de escribir nada: las salidas que están en git (results/) no
    # deben contar como cambios del código que las produce.
    commit, dirty = _git_commit(), _git_dirty()

    forecast = reconstruct_rain(load_open_meteo(raiz))
    iem = load_iem(raiz)
    metar = prepare_metar(iem)
    available = months_between(config.DATA_START, config.DATA_END)
    wanted = [m for m in months_between(start, end) if split_of(m)]

    loaded: dict[str, tuple[pd.DataFrame, dict, pd.DataFrame]] = {}

    def get(month):
        if month not in available:
            return None
        if month not in loaded:
            loaded[month] = load_month(month, raiz)
        return loaded[month]

    batches, outputs, decisions, quarantine, signatures = [], [], [], [], {}
    for month in wanted:
        log.info("P14 %s", month)
        current, load_counts, time_quarantine = get(month)
        prev_month = str(pd.Period(month, freq="M") - 1)
        next_month = str(pd.Period(month, freq="M") + 1)
        previous, following = get(prev_month), get(next_month)
        frame, counts, label_quarantine = build_month(current, previous and previous[0], following and following[0],
                                                      forecast, metar)
        if not signatures:
            signatures = {"mes": month, "firma": frame_signature(frame),
                          "vecinos": (previous and previous[0], following and following[0])}
        counts = {**load_counts, **counts}
        x_cols = [c for c in config.FEATURE_AVAILABILITY]
        batch = evaluate_batch(frame, counts, month, split_of(month), x_cols,
                               population=current[["Origin", "Reporting_Airline"]])
        batches.append(batch)
        decisions += _decision_rows(month, counts, batch.decision)
        quarantine += [q.assign(mes=month, conjunto=batch.split) for q in (time_quarantine, label_quarantine) if len(q)]
        if batch.decision != "CUARENTENA":
            missing = missing_features(frame.columns)
            if missing:   # H32: nunca congelar un lote que no cumple la lista blanca
                raise ValueError(f"{month}: faltan variables de FEATURES_ALLOWED: {', '.join(missing)}")
            path = dest / f"{batch.split}_{month}.parquet"
            _compact(frame).to_parquet(path, index=False)
            outputs.append({"archivo": _rel(path), "mes": month, "conjunto": batch.split, "filas": len(frame),
                            "columnas": frame.shape[1], "decision": batch.decision, "sha256": sha256(path)})
        for old in [m for m in loaded if m < prev_month]:
            del loaded[old]

    def rebuild():
        month = signatures["mes"]
        current, _, _ = load_month(month, raiz)
        again, _, _ = build_month(current, *signatures["vecinos"], forecast, metar)
        return month, signatures["firma"], frame_signature(again)

    checks = idempotency_checks(forecast, rebuild) if signatures else {"idempotent": None}
    log.info("P14 idempotencia: %s", checks.get("detalle", "sin meses"))

    # La cuarentena se escribe siempre, aunque esté vacía: su ausencia no debe confundirse con «nada retirado».
    cuarentena.parent.mkdir(parents=True, exist_ok=True)
    q_cols = ["mes", "conjunto", *QUARANTINE_COLUMNS]
    q = pd.concat(quarantine, ignore_index=True)[q_cols] if quarantine else pd.DataFrame(columns=q_cols)
    q.to_parquet(cuarentena, index=False)
    outputs.append({"archivo": _rel(cuarentena), "mes": "todos", "conjunto": "cuarentena", "filas": len(q),
                    "columnas": q.shape[1], "decision": "—", "sha256": sha256(cuarentena)})

    card_path = informes / "tables" / "p14_scorecard.csv"
    scorecard(batches).to_csv(card_path, index=False)
    log_path = informes / "decision_log.csv"
    decisions = _global_rows(forecast, iem, metar) + decisions
    with open(log_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=DECISION_LOG_COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(decisions)

    manifest_rows = read_manifest(Path(raiz) / "manifest.csv") if (Path(raiz) / "manifest.csv").exists() else []
    versions = sorted({r.version for r in manifest_rows})
    import sklearn  # noqa: PLC0415
    run_info = {
        "created_utc": started,
        "finished_utc": utc_now(),
        "git_commit": commit,
        "git_cambios_sin_confirmar": dirty,
        "contract_version": config.CONTRACT_VERSION,
        "raiz": _rel(raiz),
        "data_version": ", ".join(versions) or "sin manifiesto",
        # Cada crudo con su origen y la consulta que lo produjo (Playbook §1.3, §5.2).
        "entradas": [{"ruta": r.ruta_local, "sha256": r.sha256, "bytes": r.bytes, "url_origen": r.url_origen,
                      "parametros": r.parametros, "fecha_extraccion": r.fecha_extraccion}
                     for r in manifest_rows if r.capa == "raw"],
        "referencia": _reference_files(raiz),
        "checks": checks,
        "parametros": {k: getattr(config, k) for k in (
            "DATA_START", "DATA_END", "TRAIN_START", "VALIDATION_MONTHS", "SPLIT_GAP_DAYS", "FINAL_TRAIN_END",
            "TEST_START", "TEST_END", "PREDICTION_HORIZON_H", "RECENT_DELAY_WINDOW_H", "FORECAST_LEAD_H",
            "METAR_TOLERANCE_H", "RARE_CATEGORY_MIN_FREQ")},
        "variables_x": list(config.FEATURE_AVAILABILITY),
        "entorno": {"python": platform.python_version(), "pandas": pd.__version__, "numpy": np.__version__,
                    "scikit-learn": sklearn.__version__},
        "salidas": outputs,
        "cuarentena": _rel(cuarentena),
        "scorecard": _rel(card_path),
        "decision_log": _rel(log_path),
        "manifest": _rel(informes / "run_manifest.json"),
    }
    (informes / "run_manifest.json").write_text(json.dumps(run_info, indent=2, ensure_ascii=False, default=str),
                                               encoding="utf-8")
    write_report(batches, informes / "quality_report.md", run_info)
    return {"lotes": batches, "salidas": outputs, "manifest": run_info}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Congela los datos preparados (P14)")
    parser.add_argument("--start", default=config.DATA_START)
    parser.add_argument("--end", default=config.DATA_END)
    parser.add_argument("--raiz", type=Path, default=config.DATA_DIR)
    parser.add_argument("--dest", type=Path, default=config.SPLITS_DIR)
    parser.add_argument("--informes", type=Path, default=config.RESULTS_DIR)
    parser.add_argument("--cuarentena", type=Path, default=config.QUARANTINE_PATH)
    args = parser.parse_args(argv)
    result = run(args.start, args.end, args.raiz, args.dest, args.informes, args.cuarentena)
    for b in result["lotes"]:
        print(f"{b.month} {b.split:5s} {b.metrics['filas']:>9,} {b.decision}")
    return 1 if any(b.decision == "CUARENTENA" for b in result["lotes"]) else 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    raise SystemExit(main())
