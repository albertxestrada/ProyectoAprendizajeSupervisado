"""
Probabilidades fuera de pliegue del clasificador, para el regresor (C7, D21).

Cada mes `m` de abril de 2024 a enero de 2025 (los meses de validacion de los cuatro
cortes y los que hay entre ellos) se predice con un clasificador entrenado desde
TRAIN_START hasta el dia anterior a la pausa que precede a `m`: nunca con un modelo
que vio ese vuelo ni uno que vio su futuro. Febrero y marzo de 2024 no tienen
pasado con el que entrenar, asi que no reciben probabilidades (D21). El test no
aparece aqui: sus probabilidades las da el clasificador final, en I2.

Esta funcion solo reparte los vuelos y comprueba las ventanas; el modelo y sus
hiperparametros los pone quien la llama con `fit_predict`, asi se prueba sin datos.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parent.parent))
from config import FLIGHT_KEY, SPLIT_GAP_DAYS, TRAIN_START, VALIDATION_MONTHS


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


def oof_probabilities(frame: pd.DataFrame, fit_predict: Callable[[pd.DataFrame, pd.DataFrame], np.ndarray],
                      classes: list[str], date_col: str = "FlightDate", on_time: str = "OnTime") -> pd.DataFrame:
    """
    Probabilidades fuera de pliegue para cada mes de oof_windows().

    Args:
        frame: vuelos del año de desarrollo con FLIGHT_KEY y date_col.
        fit_predict: funcion (entrenamiento, evaluacion) -> predict_proba de la evaluacion,
            con las columnas en el orden de `classes`. Entrena un modelo NUEVO en cada llamada.
        classes: nombres de las clases, en el orden de las columnas de fit_predict.

    Returns:
        FLIGHT_KEY + p_<clase> por clase + p_delay (1 - p_OnTime) + oof_fold + oof_month.
        Se une al regresor por FLIGHT_KEY, nunca por posicion.
    """
    dates = pd.to_datetime(frame[date_col]).dt.normalize()
    out = []
    for w in oof_windows().itertuples():
        train = frame[dates.between(w.train_start, w.train_end)]
        evaluation = frame[dates.between(w.eval_start, w.eval_end)]
        check_window(train[date_col], evaluation[date_col], w.train_end, w.eval_start)
        proba = np.asarray(fit_predict(train, evaluation), dtype=float)
        if proba.shape != (len(evaluation), len(classes)):
            raise ValueError(f"{w.mes}: fit_predict devolvio {proba.shape}, se esperaba {(len(evaluation), len(classes))}")
        part = evaluation[FLIGHT_KEY].reset_index(drop=True)
        for j, name in enumerate(classes):
            part[f"p_{name}"] = proba[:, j]
        part["p_delay"] = 1.0 - part[f"p_{on_time}"]
        part["oof_fold"] = w.oof_fold
        part["oof_month"] = w.mes
        out.append(part)
    result = pd.concat(out, ignore_index=True)
    if result.duplicated(FLIGHT_KEY).any():
        raise AssertionError("oof_probs tiene vuelos repetidos por FLIGHT_KEY")
    return result
