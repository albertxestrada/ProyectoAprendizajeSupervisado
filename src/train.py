"""
Entrenamiento final reproducible (I2, S15, S16).

Uso, desde la raíz:
    python -m src.train                          # reentrena con los 12 meses y escribe results/seleccion.json
    python -m src.train --muestra-por-mes 20000  # solo para probar el flujo: el notebook 07 no abre el test con esto

Lee la elección del equipo en results/eleccion.json, que se rellena a mano con lo
decidido SOLO en validación (los cuatro cortes de P12; el test no se ha abierto):

    {
      "clasificador": {"familia": "lightgbm", "params": {...todos los hiperparámetros...},
                       "opciones": {"sparse": true},
                       "fuente": "results/candidates/c3_winner.json"},
      "regresor": {"familia": "lightgbm", "params": {...}, "probabilidades": "none",
                   "opciones": {"signed_log_target": false},
                   "fuente": "results/candidates/reg_lightgbm_l1.json"}
    }

- familia del clasificador: lightgbm, random_forest o logistic (como en el notebook 04).
- familia del regresor: lightgbm, ridge o lasso (como en src.regression); "opciones" va
  tal cual a build_regressor (scale, sparse, drop_first, signed_log_target). En el
  clasificador, "opciones" va a build_pipeline (scale, sparse).
- probabilidades (I1): "none", "binary_only" o "all_causes". Con probabilidades, el
  regresor se entrena con las OOF de C7 (data/processed/oof_probs.parquet, abr-2024 a
  ene-2025) y en el test recibe las del clasificador final (D21).
- columnas: opcional en cada modelo; por defecto, sorted(FEATURES_ALLOWED). El orden importa:
  con colsample_bytree, LightGBM elige variables según su posición, así que otro orden da
  otro modelo. FEATURES_ALLOWED es un frozenset y su orden cambia en cada ejecución.

Escribe:
    models/classification/final_classifier.joblib
    models/regression/final_regressor.joblib
    results/seleccion.json   elección, fuentes de validación, git_commit, datos_sha256,
                             SHA-256 de los modelos, referencias de train y prediccion_control
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parent.parent))
from config import (CLASSIFICATION_LABELS, DEV_SPLIT, FEATURES_ALLOWED, FLIGHT_KEY, MODELS_DIR, PROCESSED_DIR,
                    RANDOM_STATE, REGRESSION_TARGET, RESULTS_DIR, SPLITS_DIR)
from src.dataset import load_frozen
from src.evaluation import ON_TIME, delay_probability
from src.freeze import _git_commit, _git_dirty, _rel, sha256
from src.preprocessing import temporal_folds

log = logging.getLogger(__name__)

ELECCION_PATH = RESULTS_DIR / "eleccion.json"
SELECCION_PATH = RESULTS_DIR / "seleccion.json"
OOF_PATH = PROCESSED_DIR / "oof_probs.parquet"
CLASSIFIER_PATH = MODELS_DIR / "classification" / "final_classifier.joblib"
REGRESSOR_PATH = MODELS_DIR / "regression" / "final_regressor.joblib"
CLASS_LABEL = "delay_label"
BINARY_PROB = "prob_delay_binary"    # el mismo nombre que src.regression.hierarchical
PROB_MODES = ("none", "binary_only", "all_causes")


# ---------------------------------------------------------------- construcción

def build_classifier(familia: str, params: dict, columns: list[str], opciones: dict | None = None):
    from src.pipeline import build_pipeline
    opciones = opciones or {}
    if familia == "lightgbm":
        from lightgbm import LGBMClassifier
        return build_pipeline(LGBMClassifier(**params), columns=columns, **{"scale": False, **opciones})
    if familia == "random_forest":
        from sklearn.ensemble import RandomForestClassifier
        return build_pipeline(RandomForestClassifier(**params), columns=columns, **{"scale": False, **opciones})
    if familia == "logistic":
        from sklearn.linear_model import LogisticRegression
        return build_pipeline(LogisticRegression(**params), columns=columns, **opciones)
    raise ValueError(f"familia de clasificador desconocida: {familia!r} (lightgbm, random_forest, logistic)")


def build_final_regressor(familia: str, params: dict, columns: list[str], prob_columns: list[str], opciones: dict):
    from src.regression.pipeline import build_regressor
    if familia == "lightgbm":
        from lightgbm import LGBMRegressor
        estimator, defaults = LGBMRegressor(**params), {"scale": False}
    elif familia in ("ridge", "lasso"):
        from sklearn.linear_model import Lasso, Ridge
        estimator, defaults = (Ridge if familia == "ridge" else Lasso)(**params), {"scale": True}
    else:
        raise ValueError(f"familia de regresor desconocida: {familia!r} (lightgbm, ridge, lasso)")
    return build_regressor(estimator, feature_columns=columns, prob_columns=prob_columns, **{**defaults, **opciones})


# ---------------------------------------------------------------- probabilidades

def class_probabilities(classifier, X: pd.DataFrame) -> pd.DataFrame:
    """prob_<clase> de cada clase y prob_delay_binary = 1 - P(OnTime), con los nombres de I1."""
    proba = classifier.predict_proba(X)
    classes = list(classifier.classes_)
    out = pd.DataFrame(proba.astype("float32"), columns=[f"prob_{c}" for c in classes], index=X.index)
    out[BINARY_PROB] = delay_probability(proba, classes).astype("float32")
    return out


def prob_columns_for(mode: str, classes: list[str]) -> list[str]:
    if mode not in PROB_MODES:
        raise ValueError(f"probabilidades debe ser uno de {PROB_MODES}, no {mode!r}")
    if mode == "none":
        return []
    if mode == "binary_only":
        return [BINARY_PROB]
    return [f"prob_{c}" for c in classes]


def _normalized_keys(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame[FLIGHT_KEY].copy()
    out["FlightDate"] = pd.to_datetime(out["FlightDate"]).dt.normalize()
    out["Reporting_Airline"] = out["Reporting_Airline"].astype(str)
    for c in ("Flight_Number_Reporting_Airline", "OriginAirportID"):
        out[c] = pd.to_numeric(out[c]).astype("int64")
    return out


def attach_oof(frame: pd.DataFrame, oof: pd.DataFrame) -> pd.DataFrame:
    """Vuelos de frame con probabilidad OOF (unión 1:1 por FLIGHT_KEY); los demás se quedan fuera."""
    oof = oof.reset_index(drop=True)
    probs = [c for c in oof.columns if c.startswith("prob_")]
    if BINARY_PROB not in probs:
        oof = oof.assign(**{BINARY_PROB: (1.0 - oof[f"prob_{ON_TIME}"]).astype("float32")})
        probs.append(BINARY_PROB)
    left = _normalized_keys(frame).assign(_pos=np.arange(len(frame)))
    right = pd.concat([_normalized_keys(oof), oof[probs].reset_index(drop=True)], axis=1)
    merged = left.merge(right, on=FLIGHT_KEY, how="inner", validate="one_to_one").sort_values("_pos")
    out = frame.iloc[merged["_pos"].to_numpy()].reset_index(drop=True)
    for c in probs:
        out[c] = merged[c].to_numpy(dtype="float32")
    return out


# ---------------------------------------------------------------- datos

def _sample(frame: pd.DataFrame, per_month: int | None) -> pd.DataFrame:
    if not per_month:
        return frame
    month = pd.to_datetime(frame["FlightDate"]).dt.to_period("M")
    return (frame.groupby(month, group_keys=False)
                 .apply(lambda g: g.sample(min(len(g), per_month), random_state=RANDOM_STATE))
                 .reset_index(drop=True))


def load_final_train(columns: list[str], per_month: int | None = None, splits_dir: Path = SPLITS_DIR) -> pd.DataFrame:
    """Los 12 meses de desarrollo del corte «final» (TRAIN_START a FINAL_TRAIN_END, sin la pausa)."""
    final = temporal_folds().set_index("corte").loc["final"]
    frame = load_frozen(DEV_SPLIT, columns=list(dict.fromkeys(["FlightDate", *columns])), splits_dir=splits_dir)
    dates = pd.to_datetime(frame["FlightDate"])
    frame = frame[(dates >= final["train_start"]) & (dates <= final["train_end"])].reset_index(drop=True)
    return _sample(frame, per_month)


def data_provenance(run_manifest: Path = RESULTS_DIR / "run_manifest.json", root: Path | None = None) -> dict:
    """SHA-256 de los Parquet de desarrollo según run_manifest.json, comprobados contra el disco."""
    root = Path(root) if root else Path(__file__).resolve().parent.parent
    run = json.loads(Path(run_manifest).read_text(encoding="utf-8"))
    files = {o["archivo"]: o["sha256"] for o in run["salidas"] if o.get("conjunto") == DEV_SPLIT}
    changed = [f for f, h in files.items() if sha256(root / f) != h]
    if changed:
        raise ValueError(f"Los Parquet de desarrollo no coinciden con run_manifest.json: {changed}. "
                         "Monta la capa curated (python -m src.data mount curated).")
    combined = hashlib.sha256("|".join(sorted(files.values())).encode()).hexdigest()
    return {"datos_sha256": combined, "data_version": run.get("data_version"),
            "congelacion_commit": run.get("git_commit"), "archivos": files}


# ---------------------------------------------------------------- control (S16)

def control_row(frame: pd.DataFrame) -> pd.DataFrame:
    """El primer vuelo por FLIGHT_KEY: siempre el mismo con los mismos datos."""
    order = _normalized_keys(frame).sort_values(FLIGHT_KEY).index[:1]
    return frame.loc[order].reset_index(drop=True)


def predict(classifier, regressor, frame: pd.DataFrame, cls_columns: list[str], reg_columns: list[str],
            prob_cols: list[str]) -> pd.DataFrame:
    """Probabilidades por clase, p_delay, causa más probable y minutos predichos."""
    probs = class_probabilities(classifier, frame[cls_columns])
    X_reg = pd.concat([frame[reg_columns].reset_index(drop=True), probs[prob_cols].reset_index(drop=True)], axis=1)
    out = probs.reset_index(drop=True)
    out["p_delay"] = out[BINARY_PROB]
    causes = [c for c in out.columns if c.startswith("prob_Delay_")]
    out["top_cause"] = out[causes].idxmax(axis=1).str.removeprefix("prob_")
    out["pred_arr_delay_min"] = regressor.predict(X_reg)
    return out


def control_prediction(classifier, regressor, row: pd.DataFrame, cls_columns, reg_columns, prob_cols) -> dict:
    p = predict(classifier, regressor, row, cls_columns, reg_columns, prob_cols).iloc[0]
    return {"p_delay": float(p["p_delay"]), "pred_arr_delay_min": float(p["pred_arr_delay_min"])}


# ---------------------------------------------------------------- propuesta de uso (I5)

def predict_flight(clave: dict, vuelos: pd.DataFrame, classifier, regressor, seleccion: dict,
                   cancelado: bool = False) -> dict:
    """
    Predicción de un vuelo a T_corte (4 h antes de la salida), lista para enviar como JSON (I5).

    Args:
        clave: los cuatro campos de FLIGHT_KEY.
        vuelos: vuelos con las variables de X tal como se conocen a T_corte, más CRSArr_utc y Dest.
        classifier, regressor, seleccion: los modelos finales y results/seleccion.json.
        cancelado: si el vuelo ya figura cancelado, no se predice [D Cancelados].

    Returns:
        dict con P(retraso), la causa más probable si hay retraso, los minutos estimados y la hora
        estimada de llegada (UTC y local del destino). Vacío, con un aviso, si no se puede predecir.
    """
    from config import AIRPORTS_REF_PATH
    from src.regression.diagnostics import _airport_timezone_map

    salida = {"clave": {k: (str(pd.Timestamp(v).date()) if k == "FlightDate" else str(v)) for k, v in clave.items()},
              "prediccion": None}
    if cancelado:
        return {**salida, "aviso": "El vuelo figura cancelado: no se predice el retraso."}
    wanted = _normalized_keys(pd.DataFrame([clave])).iloc[0]
    match = (_normalized_keys(vuelos) == wanted).all(axis=1)
    if match.sum() != 1:
        return {**salida, "aviso": "El vuelo no está entre los vuelos operados desde los 20 hubs."}
    row = vuelos.loc[match].reset_index(drop=True)
    p = predict(classifier, regressor, row, seleccion["columnas_clasificador"], seleccion["columnas_regresor"],
                seleccion["columnas_probabilidad"]).iloc[0]
    causas = {c.removeprefix("prob_"): float(p[c]) for c in p.index if c.startswith("prob_Delay_")}
    causa = max(causas, key=causas.get)
    minutos = float(p["pred_arr_delay_min"])
    llegada = pd.Timestamp(row["CRSArr_utc"].iloc[0])
    llegada = llegada.tz_localize("UTC") if llegada.tzinfo is None else llegada.tz_convert("UTC")
    estimada = llegada + pd.Timedelta(minutes=minutos)
    zona = _airport_timezone_map(str(AIRPORTS_REF_PATH)).get(str(row["Dest"].iloc[0]), "UTC")
    salida["prediccion"] = {
        "p_retraso": round(float(p["p_delay"]), 3),
        "causa_mas_probable": {"causa": causa,
                               "probabilidad_si_se_retrasa": round(causas[causa] / float(p["p_delay"]), 3)},
        "minutos_estimados": round(minutos, 1),
        "llegada_programada_utc": llegada.strftime("%Y-%m-%d %H:%M"),
        "llegada_estimada_utc": estimada.strftime("%Y-%m-%d %H:%M"),
        "llegada_estimada_local": f"{estimada.tz_convert(zona).strftime('%Y-%m-%d %H:%M')} ({zona})",
    }
    return salida


# ---------------------------------------------------------------- flujo

def _read_source(path: str | None) -> dict | None:
    if not path:
        return None
    p = Path(__file__).resolve().parent.parent / path
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"aviso": f"no existe {path}"}


def run(eleccion_path: Path = ELECCION_PATH, out_path: Path = SELECCION_PATH, per_month: int | None = None,
        classifier_path: Path = CLASSIFIER_PATH, regressor_path: Path = REGRESSOR_PATH, oof_path: Path = OOF_PATH,
        splits_dir: Path = SPLITS_DIR, run_manifest: Path = RESULTS_DIR / "run_manifest.json") -> dict:
    eleccion_path = Path(eleccion_path)
    if not eleccion_path.exists():
        raise FileNotFoundError(f"Falta {eleccion_path}: Alberto y Dylan la rellenan con lo elegido en validación "
                                "(formato en el docstring de src/train.py)")
    eleccion = json.loads(eleccion_path.read_text(encoding="utf-8"))
    cls_cfg, reg_cfg = eleccion["clasificador"], eleccion["regresor"]
    cls_columns = list(cls_cfg.get("columnas") or sorted(FEATURES_ALLOWED))
    reg_columns = list(reg_cfg.get("columnas") or sorted(FEATURES_ALLOWED))
    mode = reg_cfg.get("probabilidades", "none")
    commit, dirty = _git_commit(), _git_dirty()
    provenance = data_provenance(run_manifest)

    columns = list(dict.fromkeys([*FLIGHT_KEY, CLASS_LABEL, REGRESSION_TARGET, *cls_columns, *reg_columns]))
    train = load_final_train(columns, per_month, splits_dir)
    log.info("I2: %d vuelos de entrenamiento final", len(train))

    classifier = build_classifier(cls_cfg["familia"], cls_cfg.get("params", {}), cls_columns, cls_cfg.get("opciones"))
    classifier.fit(train[cls_columns], train[CLASS_LABEL])
    classes = list(classifier.classes_)
    if sorted(classes) != sorted(CLASSIFICATION_LABELS):
        raise ValueError(f"el clasificador final tiene clases {classes}, no las de D18")

    prob_cols = prob_columns_for(mode, classes)
    reg_train = train
    if prob_cols:
        from src.regression.hierarchical import load_and_validate_oof
        oof = load_and_validate_oof(oof_path)
        reg_train = attach_oof(train, oof)
        log.info("I2: %d vuelos con probabilidad OOF para el regresor", len(reg_train))
    regressor = build_final_regressor(reg_cfg["familia"], reg_cfg.get("params", {}), reg_columns, prob_cols,
                                      reg_cfg.get("opciones", {}))
    regressor.fit(reg_train[[*reg_columns, *prob_cols]], reg_train[REGRESSION_TARGET])

    for path, model in ((classifier_path, classifier), (regressor_path, regressor)):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(model, path)

    row = control_row(train)
    y_delay = train[CLASS_LABEL] != ON_TIME
    seleccion = {
        "creado_utc": pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git_commit": commit,
        "git_cambios_sin_confirmar": dirty,
        **{k: v for k, v in provenance.items() if k != "archivos"},
        "muestra_por_mes": per_month,
        "entrenamiento": {"corte": "final", "filas_clasificador": len(train), "filas_regresor": len(reg_train),
                          "desde": str(pd.to_datetime(train["FlightDate"]).min().date()),
                          "hasta": str(pd.to_datetime(train["FlightDate"]).max().date())},
        "eleccion": eleccion,
        "validacion": {"clasificador": _read_source(cls_cfg.get("fuente")),
                       "regresor": _read_source(reg_cfg.get("fuente"))},
        "clases": classes,
        "columnas_clasificador": cls_columns,
        "columnas_regresor": reg_columns,
        "columnas_probabilidad": prob_cols,
        # Referencias aprendidas en train, para comparar en el test sin reajustar nada.
        "referencias_train": {"prevalencia_retraso": float(y_delay.mean()),
                              "arr_delay_media": float(reg_train[REGRESSION_TARGET].mean())},
        "modelos": {"clasificador": {"ruta": _rel(classifier_path), "sha256": sha256(classifier_path)},
                    "regresor": {"ruta": _rel(regressor_path), "sha256": sha256(regressor_path)}},
        "prediccion_control": {"clave": {k: (str(v) if k == "FlightDate" else v.item() if hasattr(v, "item") else v)
                                         for k, v in row[FLIGHT_KEY].iloc[0].items()},
                               **control_prediction(classifier, regressor, row, cls_columns, reg_columns, prob_cols)},
    }
    Path(out_path).write_text(json.dumps(seleccion, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    log.info("I2: %s escrito", _rel(out_path))
    return seleccion


def verify_reload(seleccion: dict, splits_dir: Path = SPLITS_DIR, root: Path | None = None):
    """
    Recarga los modelos sin fit y comprueba hash y prediccion_control (S16).

    Returns:
        (clasificador, regresor) recargados. Falla si algo no coincide.
    """
    root = Path(root) if root else Path(__file__).resolve().parent.parent
    models = {}
    for name in ("clasificador", "regresor"):
        info = seleccion["modelos"][name]
        path = root / info["ruta"]
        if sha256(path) != info["sha256"]:
            raise ValueError(f"{info['ruta']} no es el modelo de seleccion.json (SHA-256 distinto)")
        models[name] = joblib.load(path)
    control = seleccion["prediccion_control"]
    key = control["clave"]
    month = str(pd.Timestamp(key["FlightDate"]).to_period("M"))
    cls_columns, reg_columns = seleccion["columnas_clasificador"], seleccion["columnas_regresor"]
    frame = load_frozen(DEV_SPLIT, [month], list(dict.fromkeys([*FLIGHT_KEY, *cls_columns, *reg_columns])),
                        splits_dir)
    keys = _normalized_keys(frame)
    target = _normalized_keys(pd.DataFrame([key]))
    match = (keys == target.iloc[0]).all(axis=1).to_numpy()
    if match.sum() != 1:
        raise ValueError(f"el vuelo de control {key} aparece {int(match.sum())} veces en {month}")
    got = control_prediction(models["clasificador"], models["regresor"], frame[match].reset_index(drop=True),
                             cls_columns, reg_columns, seleccion["columnas_probabilidad"])
    for k in ("p_delay", "pred_arr_delay_min"):
        if not np.isclose(got[k], control[k], rtol=1e-5, atol=1e-6):
            raise ValueError(f"prediccion_control no coincide en {k}: {got[k]} frente a {control[k]}")
    return models["clasificador"], models["regresor"]


def evaluate(frame: pd.DataFrame, classifier, regressor, seleccion: dict) -> tuple[pd.DataFrame, dict]:
    """
    Predicciones y métricas sobre un conjunto de evaluación con los modelos ya entrenados (sin fit).

    Las referencias (prior y media de ArrDelay) vienen de train, guardadas en seleccion.json.
    Returns:
        (predicciones por vuelo con clave y verdad, dict de métricas y tablas).
    """
    from src.evaluation import cause_metrics, classification_metrics, reliability_table
    from src.regression.metrics import core_regression_metrics, metrics_by_delay_bin

    classes = seleccion["clases"]
    pred = predict(classifier, regressor, frame, seleccion["columnas_clasificador"], seleccion["columnas_regresor"],
                   seleccion["columnas_probabilidad"])
    truth = frame[[*FLIGHT_KEY, "Origin", "Dest", CLASS_LABEL, REGRESSION_TARGET]].reset_index(drop=True)
    out = pd.concat([truth, pred], axis=1)
    y_delay = (out[CLASS_LABEL] != ON_TIME).to_numpy()
    ref = seleccion["referencias_train"]
    y, p = out[REGRESSION_TARGET].to_numpy(), out["pred_arr_delay_min"].to_numpy()
    metrics = {
        "clasificacion": classification_metrics(y_delay, out["p_delay"].to_numpy()),
        "clasificacion_prior_train": classification_metrics(y_delay, np.full(len(out), ref["prevalencia_retraso"])),
        "causas": cause_metrics(out[CLASS_LABEL].to_numpy(), out[[f"prob_{c}" for c in classes]].to_numpy(), classes),
        "fiabilidad": reliability_table(y_delay, out["p_delay"].to_numpy()),
        "regresion": core_regression_metrics(y, p),
        "regresion_media_train": core_regression_metrics(y, np.full(len(y), ref["arr_delay_media"])),
        "regresion_cero": core_regression_metrics(y, np.zeros(len(y))),
        "tramos": metrics_by_delay_bin(y, p),
    }
    return out, metrics


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Entrenamiento final del clasificador y el regresor (I2)")
    parser.add_argument("--eleccion", type=Path, default=ELECCION_PATH)
    parser.add_argument("--salida", type=Path, default=SELECCION_PATH)
    parser.add_argument("--muestra-por-mes", type=int, default=None,
                        help="solo para probar el flujo; el notebook 07 no abre el test con un modelo de muestra")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    s = run(args.eleccion, args.salida, args.muestra_por_mes)
    print(f"prediccion_control: {s['prediccion_control']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
