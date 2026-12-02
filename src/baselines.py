"""
Referencias simples de clasificacion (C1): una regla de un solo umbral que da probabilidades.

La regla de PLAN_v2 §9 C1 («recent_delay_median >= 15») marca el vuelo como probable
retraso si el retraso mediano reciente de su origen llega a 15 minutos. Una regla dura no da
probabilidades (su log-loss seria infinito), asi que aqui se estima, con el entrenamiento,
P(retraso | regla cumplida) y P(retraso | regla no cumplida) y se reparte el retraso entre las
causas segun su frecuencia en los vuelos retrasados de entrenamiento. Es la referencia que un
modelo con mas variables debe superar.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, ClassifierMixin

ON_TIME = "OnTime"


class ThresholdRuleClassifier(BaseEstimator, ClassifierMixin):
    """Clasificador de una regla `X[column] >= threshold` con probabilidades estimadas en train."""

    def __init__(self, column: str = "recent_delay_median", threshold: float = 15.0, on_time: str = ON_TIME,
                 smoothing: float = 1.0):
        self.column = column
        self.threshold = threshold
        self.on_time = on_time
        self.smoothing = smoothing

    def _flag(self, X) -> np.ndarray:
        values = pd.to_numeric(pd.Series(np.asarray(X[self.column])), errors="coerce")
        return (values >= self.threshold).to_numpy()      # sin dato (NaN): la regla no se cumple

    def fit(self, X, y):
        y = np.asarray(y)
        if self.on_time not in set(y):
            raise ValueError(f"{self.on_time!r} no aparece en y")
        flag, delayed = self._flag(X), y != self.on_time
        k = self.smoothing
        prior = delayed.mean()
        self.p_delay_ = {True: (delayed[flag].sum() + k * prior) / (flag.sum() + k) if flag.any() or k else prior,
                         False: (delayed[~flag].sum() + k * prior) / ((~flag).sum() + k) if (~flag).any() or k else prior}
        self.classes_ = np.array(sorted(set(y)))
        causes = [c for c in self.classes_ if c != self.on_time]
        counts = np.array([(y == c).sum() for c in causes], dtype=float)
        self.cause_share_ = counts / counts.sum() if counts.sum() else np.full(len(causes), 1 / max(len(causes), 1))
        self.causes_ = causes
        return self

    def predict_proba(self, X) -> np.ndarray:
        flag = self._flag(X)
        p_delay = np.where(flag, self.p_delay_[True], self.p_delay_[False])
        proba = np.zeros((len(flag), len(self.classes_)))
        for j, c in enumerate(self.classes_):
            if c == self.on_time:
                proba[:, j] = 1.0 - p_delay
            else:
                proba[:, j] = p_delay * self.cause_share_[self.causes_.index(c)]
        return proba

    def predict(self, X) -> np.ndarray:
        return self.classes_[np.argmax(self.predict_proba(X), axis=1)]
