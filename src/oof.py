"""
Probabilidades fuera de pliegue del clasificador, para el regresor (C7, D21).

Cada mes `m` de abril de 2024 a enero de 2025 (los meses de validacion de los cuatro
cortes y los que hay entre ellos) se predice con un clasificador entrenado desde
TRAIN_START hasta el dia anterior a la pausa que precede a `m`: nunca con un modelo
que vio ese vuelo ni uno que vio su futuro. Febrero y marzo de 2024 no tienen
pasado con el que entrenar, asi que no reciben probabilidades (D21). El test no
aparece aqui: sus probabilidades las da el clasificador final, en I2.

Las funciones de abajo reparten los vuelos, comprueban las ventanas, guardan cada mes
en cuanto termina (se puede reanudar) y validan el resultado antes de escribirlo; el
modelo y sus hiperparametros los pone quien las llama con `fit_predict`, asi se prueban
sin datos.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parent.parent))
from config import CLASSIFICATION_LABELS, FLIGHT_KEY, SPLIT_GAP_DAYS, TRAIN_START, VALIDATION_MONTHS

DELIVERY_PATH = Path("data/processed/oof_probs.parquet")   # lo que lee Dylan; nunca se escribe con una muestra


def oof_windows() -> pd.DataFrame:
    """
    Las diez ventanas de D21: una fila por mes a predecir, de la primera a la ultima
    validacion de config.VALIDATION_MONTHS.

    Columnas: mes, train_start, train_end, eval_start, eval_end, oof_fold (ultimo mes
    con vuelos de entrenamiento) y corte_oficial (el mes es validacion de un corte).
    train_end = primer dia del mes menos (pausa + 1) dias, la misma regla que
    preprocessing.temporal_folds(), de modo que en los meses de validacion la ventana
    coincide con la del corte.
    """
    months = pd.period_range(VALIDATION_MONTHS[0], VALIDATION_MONTHS[-1], freq="M")
    official = {pd.Period(m, freq="M") for m in VALIDATION_MONTHS}
    rows = []
    for month in months:
        first = month.start_time.normalize()
        train_end = first - pd.Timedelta(days=SPLIT_GAP_DAYS + 1)
        rows.append({
            "mes": str(month),
            "train_start": pd.Timestamp(TRAIN_START),
            "train_end": train_end,
            "eval_start": first,
            "eval_end": month.end_time.normalize(),
            "oof_fold": str(pd.Period(train_end, freq="M")),
            "corte_oficial": month in official,
        })
    return pd.DataFrame(rows)


def check_window(train_dates, eval_dates, train_end: pd.Timestamp, eval_start: pd.Timestamp) -> None:
    """
    Falla si algun vuelo de entrenamiento cae despues de train_end o la evaluacion antes
    de eval_start, o si no queda la pausa entre los dos. Es la asercion de C7:
    «ningun vuelo se predijo con un modelo que lo vio».
    """
    train_dates = pd.to_datetime(pd.Series(train_dates)).dt.normalize()
    eval_dates = pd.to_datetime(pd.Series(eval_dates)).dt.normalize()
    if train_dates.empty or eval_dates.empty:
        raise AssertionError("ventana sin vuelos de entrenamiento o de evaluacion")
    if train_dates.max() > train_end:
        raise AssertionError(f"entrenamiento llega a {train_dates.max().date()}, despues de {train_end.date()}")
    if eval_dates.min() < eval_start:
        raise AssertionError(f"evaluacion empieza en {eval_dates.min().date()}, antes de {eval_start.date()}")
    if (eval_dates.min() - train_dates.max()).days <= SPLIT_GAP_DAYS:
        raise AssertionError("no queda la pausa entre el ultimo vuelo de entrenamiento y la evaluacion")


class OofValidationError(ValueError):
    """El resultado de C7 incumple alguna condicion de entrega; el mensaje las lista todas."""


def _atomic_write_bytes(path: Path, writer: Callable[[Path], None]) -> None:
    """Escribe en un archivo temporal vecino y lo mueve al final: nunca queda un archivo a medias."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    try:
        writer(tmp)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def _atomic_write_json(path: Path, payload: dict) -> None:
    _atomic_write_bytes(path, lambda tmp: tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str), encoding="utf-8"))


def _canonical(payload: dict) -> dict:
    """Pasa por JSON para que lo guardado y lo recien calculado se comparen con los mismos tipos."""
    return json.loads(json.dumps(payload, sort_keys=True, default=str))


def _windows_records(windows: pd.DataFrame) -> list[dict]:
    out = windows.copy()
    for col in ("train_start", "train_end", "eval_start", "eval_end"):
        if col in out:
            out[col] = pd.to_datetime(out[col]).dt.strftime("%Y-%m-%d")
    return out.to_dict("records")


def oof_run(frame: pd.DataFrame, fit_predict: Callable[[pd.DataFrame, pd.DataFrame], np.ndarray],
            classes: list[str], date_col: str = "FlightDate", on_time: str = "OnTime",
            checkpoint_dir: str | Path | None = None, fingerprint: dict | None = None,
            ) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Probabilidades fuera de pliegue para cada mes de oof_windows(), con metadatos por ventana.

    Args:
        frame: vuelos del año de desarrollo con FLIGHT_KEY y date_col.
        fit_predict: funcion (entrenamiento, evaluacion) -> predict_proba de la evaluacion,
            con las columnas en el orden de `classes`. Entrena un modelo NUEVO en cada llamada.
        classes: nombres de las clases, en el orden de las columnas de fit_predict.
        checkpoint_dir: si se da, cada mes se guarda al terminar (`oof_<mes>.parquet`) y una
            nueva llamada con la misma huella retoma donde se quedo. Los meses guardados no se
            reentrenan, pero se vuelven a comprobar al validar el resultado completo.
        fingerprint: lo que define la corrida (hiperparametros, semilla, muestra...). Si el
            directorio ya tiene otra huella se falla: no se mezclan meses de corridas distintas.

    Returns:
        (resultado, ventanas). resultado = FLIGHT_KEY + p_<clase> por clase + p_delay
        (1 - p_OnTime) + oof_fold + oof_month; se une al regresor por FLIGHT_KEY, nunca por
        posicion. ventanas = una fila por mes con train_start/train_end/eval_start/eval_end,
        n_train, n_eval, segundos y si se reanudo desde disco.
    """
    dates = pd.to_datetime(frame[date_col]).dt.normalize()
    fp = _canonical({**(fingerprint or {}), "classes": list(classes), "n_rows": int(len(frame))})
    ckpt = Path(checkpoint_dir) if checkpoint_dir is not None else None
    manifest_path = ckpt / "manifest.json" if ckpt is not None else None
    done: dict[str, dict] = {}
    if ckpt is not None:
        ckpt.mkdir(parents=True, exist_ok=True)
        if manifest_path.exists():
            saved = json.loads(manifest_path.read_text(encoding="utf-8"))
            if saved.get("fingerprint") != fp:
                raise ValueError(
                    f"{ckpt} tiene una corrida con otra huella (hiperparametros, semilla, muestra o datos distintos). "
                    "Borra el directorio o usa otro: no se mezclan meses de corridas distintas.\n"
                    f"  guardada: {json.dumps(saved.get('fingerprint'), sort_keys=True)}\n  actual:   {json.dumps(fp, sort_keys=True)}")
            done = saved.get("months", {})
        else:
            _atomic_write_json(manifest_path, {"fingerprint": fp, "months": {}})

    parts, meta = [], []
    for w in oof_windows().itertuples():
        train = frame[dates.between(w.train_start, w.train_end)]
        evaluation = frame[dates.between(w.eval_start, w.eval_end)]
        check_window(train[date_col], evaluation[date_col], w.train_end, w.eval_start)
        info = {"mes": w.mes, "train_start": w.train_start, "train_end": w.train_end,
                "eval_start": w.eval_start, "eval_end": w.eval_end, "oof_fold": w.oof_fold,
                "n_train": int(len(train)), "n_eval": int(len(evaluation))}
        month_file = ckpt / f"oof_{w.mes}.parquet" if ckpt is not None else None
        if w.mes in done and month_file.exists():
            saved_info = done[w.mes]
            if (saved_info["n_train"], saved_info["n_eval"]) != (info["n_train"], info["n_eval"]):
                raise ValueError(f"{w.mes}: lo guardado tiene {saved_info['n_train']}/{saved_info['n_eval']} vuelos de entrenamiento/evaluacion "
                                 f"y los datos actuales {info['n_train']}/{info['n_eval']}; los datos cambiaron, empieza de cero.")
            part = pd.read_parquet(month_file)
            info.update(seconds=float(saved_info["seconds"]), resumed=True)
        else:
            start = time.perf_counter()
            proba = np.asarray(fit_predict(train, evaluation), dtype=float)
            if proba.shape != (len(evaluation), len(classes)):
                raise ValueError(f"{w.mes}: fit_predict devolvio {proba.shape}, se esperaba {(len(evaluation), len(classes))}")
            part = evaluation[FLIGHT_KEY].reset_index(drop=True)
            for j, name in enumerate(classes):
                part[f"p_{name}"] = proba[:, j]
            part["p_delay"] = 1.0 - part[f"p_{on_time}"]
            part["oof_fold"] = w.oof_fold
            part["oof_month"] = w.mes
            info.update(seconds=round(time.perf_counter() - start, 1), resumed=False)
            if ckpt is not None:
                _atomic_write_bytes(month_file, lambda tmp, part=part: part.to_parquet(tmp, index=False))
                done[w.mes] = {k: info[k] for k in ("n_train", "n_eval", "seconds")}
                _atomic_write_json(manifest_path, {"fingerprint": fp, "months": done})
        parts.append(part)
        meta.append(info)
    result = pd.concat(parts, ignore_index=True)
    if result.duplicated(FLIGHT_KEY).any():
        raise AssertionError("oof_probs tiene vuelos repetidos por FLIGHT_KEY")
    return result, pd.DataFrame(meta)


def oof_probabilities(frame: pd.DataFrame, fit_predict: Callable[[pd.DataFrame, pd.DataFrame], np.ndarray],
                      classes: list[str], date_col: str = "FlightDate", on_time: str = "OnTime",
                      **options) -> pd.DataFrame:
    """Como oof_run(), pero devuelve solo las probabilidades (sin los metadatos por ventana)."""
    return oof_run(frame, fit_predict, classes, date_col, on_time, **options)[0]


def validate_oof(oof: pd.DataFrame, classes: list[str] | None = None, windows: pd.DataFrame | None = None,
                 expected_counts: dict[str, int] | None = None, tol: float = 1e-3,
                 raise_on_error: bool = True) -> dict:
    """
    Comprueba las condiciones de entrega de oof_probs.parquet (C7) y devuelve un informe.

    Revisa, todas a la vez: FLIGHT_KEY completa y unica; exactamente las clases de D18;
    probabilidades finitas, en [0, 1] y con suma 1 (tol); p_delay = 1 - p_OnTime; los diez meses
    de abril de 2024 a enero de 2025 y ninguna fila fuera de ellos; cada vuelo en su oof_month y
    su oof_fold; y, si se dan, las ventanas (entrenamiento desde TRAIN_START, pausa respetada) y
    el numero de vuelos esperado por mes (el de los datos reales de desarrollo).

    Con raise_on_error=True lanza OofValidationError con todos los fallos; si no, devuelve el
    informe con ok=False y la lista en `failures`.
    """
    classes = list(classes if classes is not None else CLASSIFICATION_LABELS)
    failures: list[str] = []
    expected = oof_windows()
    prob_cols = [f"p_{c}" for c in classes]

    missing = [c for c in [*FLIGHT_KEY, *prob_cols, "p_delay", "oof_fold", "oof_month"] if c not in oof.columns]
    if missing:
        failures.append(f"faltan columnas: {missing}")
    extra = sorted(c for c in oof.columns if c.startswith("p_") and c not in prob_cols and c != "p_delay")
    if extra:
        failures.append(f"clases de mas: {extra}; se esperaban exactamente {classes} (D18)")
    if len(oof) == 0:
        failures.append("el resultado no tiene filas")
    report: dict = {"n_rows": int(len(oof)), "classes": classes}

    if not missing and len(oof):
        keys = oof[FLIGHT_KEY]
        if keys.isna().any().any():
            failures.append(f"FLIGHT_KEY con nulos: {keys.isna().sum()[keys.isna().sum() > 0].to_dict()}")
        n_dup = int(oof.duplicated(FLIGHT_KEY).sum())
        if n_dup:
            failures.append(f"{n_dup} vuelos repetidos por FLIGHT_KEY")

        proba = oof[prob_cols].to_numpy(dtype=float)
        if not np.isfinite(proba).all():
            failures.append(f"probabilidades no finitas (NaN o inf) en {int((~np.isfinite(proba)).any(axis=1).sum())} filas")
        else:
            if proba.min() < 0 or proba.max() > 1:
                failures.append(f"probabilidades fuera de [0, 1]: min {proba.min():.4g}, max {proba.max():.4g}")
            deviation = float(np.abs(proba.sum(axis=1) - 1).max())
            report["max_sum_deviation"] = deviation
            if deviation > tol:
                failures.append(f"las probabilidades no suman 1 (desviacion maxima {deviation:.3g} > {tol})")
        p_delay = oof["p_delay"].to_numpy(dtype=float)
        if not np.isfinite(p_delay).all():
            failures.append("p_delay no finito")
        elif np.isfinite(proba).all():
            gap = float(np.abs(p_delay - (1.0 - oof["p_OnTime"].to_numpy(dtype=float))).max())
            report["max_p_delay_gap"] = gap
            if gap > 1e-6:
                failures.append(f"p_delay no es 1 - p_OnTime (diferencia maxima {gap:.3g})")

        months = pd.Series(oof["oof_month"].astype(str))
        counts = months.value_counts().sort_index()
        report["rows_per_month"] = {m: int(n) for m, n in counts.items()}
        wanted = list(expected["mes"])
        absent = [m for m in wanted if m not in counts.index]
        unexpected = [m for m in counts.index if m not in wanted]
        if absent:
            failures.append(f"meses sin filas: {absent}")
        if unexpected:
            failures.append(f"meses que no deben tener probabilidades (D21): {unexpected}")
        if "FlightDate" in oof:
            flight_month = pd.to_datetime(oof["FlightDate"]).dt.to_period("M").astype(str)
            off = int((flight_month != months).sum())
            if off:
                failures.append(f"{off} vuelos con FlightDate fuera de su oof_month")
        fold_of = dict(zip(expected["mes"], expected["oof_fold"]))
        wrong_fold = int((oof["oof_fold"].astype(str) != months.map(fold_of)).sum())
        if wrong_fold:
            failures.append(f"{wrong_fold} filas con oof_fold distinto del de su ventana")
        if expected_counts is not None:
            for m in wanted:
                if m in counts.index and int(counts[m]) != int(expected_counts.get(m, -1)):
                    failures.append(f"{m}: {int(counts[m])} vuelos, los datos de desarrollo tienen {expected_counts.get(m)}")
            report["expected_counts"] = {m: int(expected_counts[m]) for m in wanted if m in expected_counts}

    if windows is not None:
        win = windows.set_index("mes")
        for w in expected.itertuples():
            if w.mes not in win.index:
                failures.append(f"{w.mes}: sin metadatos de ventana")
                continue
            row = win.loc[w.mes]
            if pd.Timestamp(row["train_start"]) != pd.Timestamp(TRAIN_START):
                failures.append(f"{w.mes}: el entrenamiento empieza en {pd.Timestamp(row['train_start']).date()}, no en {TRAIN_START}")
            if (pd.Timestamp(row["eval_start"]) - pd.Timestamp(row["train_end"])).days <= SPLIT_GAP_DAYS:
                failures.append(f"{w.mes}: no queda la pausa de {SPLIT_GAP_DAYS} dias entre train_end y eval_start")
            if pd.Timestamp(row["eval_start"]) != w.eval_start or pd.Timestamp(row["train_end"]) != w.train_end:
                failures.append(f"{w.mes}: la ventana no es la de oof_windows()")
    report["failures"] = failures
    report["ok"] = not failures
    if failures and raise_on_error:
        raise OofValidationError("oof_probs no cumple las condiciones de entrega:\n  - " + "\n  - ".join(failures))
    return report


def save_best_params(path: str | Path, params: dict, seed: int, model: str, extra: dict | None = None) -> None:
    """C3 deja aqui el ganador, para que C7 lo lea en vez de repetir la busqueda ni inventar valores."""
    _atomic_write_json(Path(path), {"model": model, "params": params, "seed": int(seed),
                                    "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **(extra or {})})


def load_best_params(path: str | Path) -> dict:
    """Lee lo que dejo C3. Si falta, falla con un mensaje claro: C7 nunca usa valores por defecto."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Falta {path}: corre C3 (busqueda de hiperparametros) antes que C7. "
                                "C7 no usa hiperparametros por defecto en silencio.")
    saved = json.loads(path.read_text(encoding="utf-8"))
    for key in ("model", "params", "seed"):
        if key not in saved:
            raise ValueError(f"{path} no tiene la clave '{key}'")
    return saved


def _git_state() -> dict:
    def run(*args):
        try:
            return subprocess.run(["git", *args], capture_output=True, text=True, timeout=10,
                                  cwd=Path(__file__).resolve().parent.parent).stdout.strip() or None
        except (OSError, subprocess.SubprocessError):
            return None
    return {"commit": run("rev-parse", "HEAD"), "branch": run("rev-parse", "--abbrev-ref", "HEAD"),
            "uncommitted_changes": bool(run("status", "--porcelain"))}


def _library_versions() -> dict:
    versions = {"python": sys.version.split()[0]}
    for name in ("numpy", "pandas", "pyarrow", "sklearn", "lightgbm", "scipy"):
        try:
            versions[name] = __import__(name).__version__
        except Exception:      # no instalada: no se anota
            continue
    return versions


def write_oof(oof: pd.DataFrame, path: str | Path, windows: pd.DataFrame, best_params: dict, seed: int,
              sample_per_month: int | None = None, expected_counts: dict[str, int] | None = None,
              classes: list[str] | None = None, extra: dict | None = None) -> dict:
    """
    Valida y escribe oof_probs.parquet con su `<nombre>.meta.json` al lado.

    Se niega a escribir en DELIVERY_PATH si la corrida uso una muestra (sample_per_month no es
    None): una muestra nunca es la entrega. La validacion va primero; si falla no se escribe
    nada. Parquet y metadatos se escriben de forma atomica. Devuelve los metadatos.
    """
    path = Path(path)
    if sample_per_month is not None and path.resolve() == DELIVERY_PATH.resolve():
        raise ValueError(f"No se escribe {DELIVERY_PATH} con una muestra (SAMPLE_PER_MONTH={sample_per_month}): "
                         "la entrega es solo la corrida completa. Usa otra ruta para las pruebas.")
    report = validate_oof(oof, classes=classes, windows=windows, expected_counts=expected_counts)
    meta = {
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "is_sample": sample_per_month is not None,
        "sample_per_month": sample_per_month,
        "full_coverage_checked": expected_counts is not None,
        "best_params": best_params, "seed": int(seed),
        "split_gap_days": SPLIT_GAP_DAYS, "train_start": TRAIN_START,
        "git": _git_state(), "versions": _library_versions(),
        "n_rows": int(len(oof)), "rows_per_month": report["rows_per_month"],
        "windows": _windows_records(windows), "validation": report,
        **(extra or {}),
    }
    _atomic_write_bytes(path, lambda tmp: oof.to_parquet(tmp, index=False))
    _atomic_write_json(path.with_name(path.stem + ".meta.json"), meta)
    return meta
