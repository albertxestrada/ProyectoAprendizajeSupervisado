"""
Análisis de errores por grupos sobre el test ya evaluado (I3).

No ajusta nada ni vuelve a predecir: trabaja con data/processed/test_predictions.parquet,
que escribe el notebook 07 al abrir el test una sola vez, más columnas descriptivas
(hora, tamaño FAA, clima) leídas de los mismos Parquet congelados.

Un grupo sale «perjudicado» si su métrica es peor que la del resto de vuelos en esa
misma métrica (PLAN, I3). La diferencia aceptable no está fijada: se informa la
diferencia y se declara como limitación.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

SEASONS = {12: "invierno", 1: "invierno", 2: "invierno", 3: "primavera", 4: "primavera", 5: "primavera",
           6: "verano", 7: "verano", 8: "verano", 9: "otoño", 10: "otoño", 11: "otoño"}
WEATHER_FLAGS = ("wx_severe_metar", "wx_thunder_metar", "wx_snow_metar", "wx_freezing_metar")


def season(dates: pd.Series) -> pd.Series:
    return pd.to_datetime(dates).dt.month.map(SEASONS).rename("estacion")


def day_part(hour: pd.Series) -> pd.Series:
    """Franja de la hora local de salida: madrugada 0–5, mañana 6–11, tarde 12–17, noche 18–23."""
    return pd.cut(hour, bins=[-1, 5, 11, 17, 23], labels=["madrugada", "mañana", "tarde", "noche"]).astype(str)


def _binary_scores(y: np.ndarray, p: np.ndarray, threshold: float) -> dict:
    both = y.min() != y.max()
    pred = p >= threshold
    positives = y.sum()
    return {"prevalencia": float(y.mean()),
            "roc_auc": float(roc_auc_score(y, p)) if both else np.nan,
            "auc_pr": float(average_precision_score(y, p)) if both else np.nan,
            "recall_umbral": float((pred & (y == 1)).sum() / positives) if positives else np.nan}


def classification_by_group(y_delay, p_delay, groups, threshold: float, min_n: int = 1000) -> pd.DataFrame:
    """
    ROC, AUC-PR y recall al umbral por grupo, y las mismas métricas sobre el resto de vuelos.

    Las columnas delta_* son grupo − resto: negativas = el grupo sale peor.
    Los grupos con menos de min_n vuelos se omiten (métricas inestables).
    """
    y = np.asarray(y_delay).astype(int)
    p = np.asarray(p_delay, dtype=float)
    g = pd.Series(groups).reset_index(drop=True).astype("string").fillna("sin_dato").to_numpy()
    rows = []
    for key in pd.unique(g):
        mask = g == key
        n = int(mask.sum())
        if n < min_n:
            continue
        own, rest = _binary_scores(y[mask], p[mask], threshold), _binary_scores(y[~mask], p[~mask], threshold)
        rows.append({"grupo": str(key), "n": n, "cuota": n / len(y), **own,
                     **{f"delta_{k}": own[k] - rest[k] for k in ("roc_auc", "auc_pr", "recall_umbral")}})
    out = pd.DataFrame(rows).sort_values("grupo").reset_index(drop=True)
    out["peor_que_resto_roc"] = out["delta_roc_auc"] < 0
    return out


def regression_by_group(y_true, y_pred, groups, min_n: int = 1000) -> pd.DataFrame:
    """RMSE, MedAE y sesgo por grupo, con la diferencia frente al resto (positiva = el grupo sale peor)."""
    yt = np.asarray(y_true, dtype=float)
    yp = np.asarray(y_pred, dtype=float)
    g = pd.Series(groups).reset_index(drop=True).astype("string").fillna("sin_dato").to_numpy()
    err = yp - yt
    rows = []
    for key in pd.unique(g):
        mask = g == key
        n = int(mask.sum())
        if n < min_n:
            continue
        rmse, rest_rmse = np.sqrt(np.mean(err[mask] ** 2)), np.sqrt(np.mean(err[~mask] ** 2))
        medae, rest_medae = np.median(np.abs(err[mask])), np.median(np.abs(err[~mask]))
        rows.append({"grupo": str(key), "n": n, "cuota": n / len(yt), "retraso_medio": float(yt[mask].mean()),
                     "rmse": float(rmse), "median_ae": float(medae), "sesgo": float(err[mask].mean()),
                     "delta_rmse": float(rmse - rest_rmse), "delta_median_ae": float(medae - rest_medae)})
    out = pd.DataFrame(rows).sort_values("grupo").reset_index(drop=True)
    out["peor_que_resto_rmse"] = out["delta_rmse"] > 0
    return out


def error_category(row: pd.Series) -> str:
    """
    Primera lectura de un error grande: clima extremo, avión anterior, dato ausente,
    aerolínea, sistema de tráfico (NAS) u otro. Se revisa a mano en el notebook.
    """
    weather = any(bool(row.get(f"{flag}_{side}", False)) for flag in WEATHER_FLAGS for side in ("origin", "dest"))
    label = str(row.get("delay_label", ""))
    if label == "Delay_Weather" or weather:
        return "clima extremo"
    if label == "Delay_LateAircraft":
        return "avión anterior"
    if bool(row.get("recent_delay_was_missing", False)):
        return "dato ausente (sin historial reciente)"
    if label == "Delay_Carrier":
        return "aerolínea"
    if label == "Delay_NAS":
        return "sistema de tráfico (NAS)"
    return "otro"
