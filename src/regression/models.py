"""
Catálogo de modelos candidatos de Regresión (PLAN.md · R2, S05, S06, S09–S11)
y parada temprana cronológica interna para Gradient Boosting.

Todas las familias consumen `X` a través de `src.regression.pipeline.build_regressor`,
que delega el 100 % del preprocesamiento por corte en `src.pipeline.build_preprocessor`
(P13 / D14):
  - Modelos lineales (`linear`, `ridge`, `lasso`, `elastic_net`): `scale=True`.
  - Árboles y ensambles (`decision_tree`, `random_forest`, `lightgbm`, `lightgbm_l1`,
    y `xgboost` opcional): `scale=False`.
"""

from pathlib import Path
import inspect
import sys
from typing import Sequence

import lightgbm as lgb
from lightgbm import LGBMRegressor
import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, RegressorMixin, clone
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import ElasticNet, Lasso, LinearRegression, Ridge
from sklearn.pipeline import Pipeline
from sklearn.tree import DecisionTreeRegressor
from sklearn.utils.validation import check_is_fitted

if str(Path(__file__).resolve().parents[2]) not in sys.path:
    sys.path.append(str(Path(__file__).resolve().parents[2]))

from config import RANDOM_STATE, SPLIT_GAP_DAYS
from src.regression.pipeline import build_regressor, signed_expm1, signed_log1p
from src.regression.schema import collinearity_safe_features
from src.regression.splits import _normalize_calendar_series

# Exclusiones motivadas de PLAN.md · R2:
EXCLUDED_CANDIDATES: dict[str, str] = {
    "svr": (
        "Descartado por coste cuadrático/cúbico O(n²–n³) en memoria y tiempo de kernel: "
        "con 0,55M–3,29M vuelos por corte de P12 no escala dentro del límite de 8 GiB de RAM "
        "(PLAN.md · R2, S09)."
    ),
}


class _SignedLogPipelineWrapper(BaseEstimator, RegressorMixin):
    """Envuelve un `Pipeline` ya ajustado sobre `signed_log1p(y)` para predecir en minutos."""

    def __init__(self, pipeline: Pipeline) -> None:
        self.pipeline = pipeline
        self.pipeline_ = pipeline

    def fit(self, X, y):
        self.pipeline_ = clone(self.pipeline)
        self.pipeline_.fit(X, signed_log1p(y))
        return self

    def predict(self, X) -> np.ndarray:
        check_is_fitted(self, "pipeline_")
        pred_log = self.pipeline_.predict(X)
        return signed_expm1(pred_log)


def build_ols_collinearity_safe_regressor(
    *,
    feature_columns: Sequence[str] | None = None,
    prob_columns: Sequence[str] = (),
    signed_log_target: bool = False,
) -> BaseEstimator:
    """
    Construye la variante de Regresión Lineal OLS exigida en `PLAN_v2 · R2 / A11`:
    `drop_first=True` en categorías y subconjunto libre de colinealidad estructural/exacta.
    """
    safe_cols = collinearity_safe_features(feature_columns)
    return build_regressor(
        LinearRegression(),
        feature_columns=safe_cols,
        prob_columns=prob_columns,
        scale=True,
        drop_first=True,
        signed_log_target=signed_log_target,
    )


def build_candidate_models(
    *,
    feature_columns: Sequence[str] | None = None,
    prob_columns: Sequence[str] = (),
    include_optional_xgb: bool = False,
    include_ols_pruned: bool = False,
    signed_log_target: bool = False,
    n_jobs: int = 2,
    seed: int = RANDOM_STATE,
) -> dict[str, BaseEstimator]:
    """
    Instancia las familias candidatas de `PLAN.md · R2` listas para evaluarse sobre
    los 4 cortes temporales de `P12`, acotando `n_jobs` y profundidad para respetar
    los `8 GiB` de RAM.
    """
    common = {
        "feature_columns": feature_columns,
        "prob_columns": prob_columns,
        "signed_log_target": signed_log_target,
    }
    models: dict[str, BaseEstimator] = {
        "linear": build_regressor(
            LinearRegression(),
            scale=True,
            **common,
        ),
        "ridge": build_regressor(
            Ridge(alpha=1.0),
            scale=True,
            **common,
        ),
        "lasso": build_regressor(
            Lasso(
                alpha=0.1,
                max_iter=800,
                tol=1e-3,
                selection="random",
                random_state=seed,
            ),
            scale=True,
            **common,
        ),
        "elastic_net": build_regressor(
            ElasticNet(
                alpha=0.1,
                l1_ratio=0.5,
                max_iter=800,
                tol=1e-3,
                selection="random",
                random_state=seed,
            ),
            scale=True,
            **common,
        ),
        "decision_tree": build_regressor(
            DecisionTreeRegressor(
                max_depth=12,
                min_samples_leaf=50,
                random_state=seed,
            ),
            scale=False,
            **common,
        ),
        "random_forest": build_regressor(
            RandomForestRegressor(
                n_estimators=100,
                max_depth=16,
                min_samples_leaf=50,
                max_features="sqrt",
                n_jobs=n_jobs,
                random_state=seed,
            ),
            scale=False,
            **common,
        ),
        "lightgbm": build_regressor(
            LGBMRegressor(
                objective="regression",
                n_estimators=300,
                learning_rate=0.05,
                num_leaves=63,
                min_child_samples=50,
                subsample=0.8,
                subsample_freq=1,
                colsample_bytree=0.8,
                n_jobs=n_jobs,
                random_state=seed,
                verbose=-1,
            ),
            scale=False,
            **common,
        ),
        "lightgbm_l1": build_regressor(
            LGBMRegressor(
                objective="regression_l1",
                n_estimators=300,
                learning_rate=0.05,
                num_leaves=63,
                min_child_samples=50,
                subsample=0.8,
                subsample_freq=1,
                colsample_bytree=0.8,
                n_jobs=n_jobs,
                random_state=seed,
                verbose=-1,
            ),
            scale=False,
            **common,
        ),
    }

    if include_ols_pruned:
        models["linear_ols_pruned"] = build_ols_collinearity_safe_regressor(
            feature_columns=feature_columns,
            prob_columns=prob_columns,
            signed_log_target=signed_log_target,
        )

    if include_optional_xgb:
        from xgboost import XGBRegressor

        models["xgboost"] = build_regressor(
            XGBRegressor(
                objective="reg:squarederror",
                tree_method="hist",
                n_estimators=250,
                learning_rate=0.05,
                max_depth=8,
                subsample=0.8,
                colsample_bytree=0.8,
                n_jobs=n_jobs,
                random_state=seed,
                verbosity=0,
            ),
            scale=False,
            **common,
        )

    return models


def chronological_internal_split(
    dates: pd.Series | Sequence,
    *,
    val_fraction: float = 0.15,
    gap_days: int = SPLIT_GAP_DAYS,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Divide el propio `train` de un corte en `(inner_train_idx, inner_val_idx)` reservando
    el tramo cronológico final como validación interna con al menos `gap_days` días
    calendario completos de pausa, sin consultar nunca la validación externa del corte.
    """
    if not (0.05 <= val_fraction <= 0.5):
        raise ValueError(
            f"val_fraction debe estar en [0.05, 0.5]; recibido {val_fraction}."
        )
    if gap_days < 1:
        raise ValueError(
            f"gap_days debe ser >= 1 para parada temprana sin cruce temporal; recibido {gap_days}."
        )

    norm = _normalize_calendar_series(dates)
    if norm.empty:
        raise ValueError("`dates` no puede estar vacío.")

    min_day = norm.min()
    max_day = norm.max()
    total_days = int((max_day - min_day).days) + 1
    val_days = max(1, int(round(total_days * val_fraction)))

    inner_val_start = max_day - pd.Timedelta(days=val_days - 1)
    inner_train_end = inner_val_start - pd.Timedelta(days=gap_days + 1)
    if inner_train_end < min_day:
        raise ValueError(
            f"Rango de fechas insuficiente ({total_days} días) para parada temprana interna "
            f"con val_fraction={val_fraction} y gap_days={gap_days}."
        )

    dates_arr = norm.to_numpy()
    it_idx = np.flatnonzero(dates_arr <= inner_train_end.to_datetime64())
    iv_idx = np.flatnonzero(dates_arr >= inner_val_start.to_datetime64())
    if len(it_idx) == 0 or len(iv_idx) == 0:
        raise ValueError(
            f"Partición interna vacía (n_inner_train={len(it_idx)}, n_inner_val={len(iv_idx)})."
        )

    actual_gap = int((norm.iloc[iv_idx].min() - norm.iloc[it_idx].max()).days) - 1
    if actual_gap < gap_days:
        raise AssertionError(
            f"Separación interna insuficiente: gap real {actual_gap} < {gap_days}."
        )
    return it_idx, iv_idx


def fit_boosting_with_chronological_early_stopping(
    booster: BaseEstimator,
    X_train: pd.DataFrame,
    y_train: pd.Series | Sequence,
    train_dates: pd.Series | Sequence,
    *,
    feature_columns: Sequence[str] | None = None,
    prob_columns: Sequence[str] = (),
    signed_log_target: bool = False,
    val_fraction: float = 0.15,
    gap_days: int = SPLIT_GAP_DAYS,
    stopping_rounds: int = 30,
) -> tuple[BaseEstimator, dict]:
    """
    Ajusta un modelo de Gradient Boosting (LightGBM o XGBoost) con parada temprana
    sobre una partición cronológica interna de `X_train` (PLAN.md · R2 / S06):
      1. Separa `inner_train` e `inner_val` dentro de `train_dates` con `gap_days >= 1`.
      2. Ajusta `src.pipeline.build_preprocessor(scale=False)` SOLO con `inner_train`.
      3. Ejecuta parada temprana sobre `inner_val` sin mirar jamás `val_idx` del corte externo.
    """
    if stopping_rounds < 1:
        raise ValueError(f"stopping_rounds debe ser >= 1; recibido {stopping_rounds}.")
    if len(X_train) != len(y_train) or len(X_train) != len(train_dates):
        raise ValueError(
            "X_train, y_train y train_dates deben tener exactamente la misma longitud."
        )

    norm_dates = _normalize_calendar_series(train_dates)
    it_idx, iv_idx = chronological_internal_split(
        norm_dates, val_fraction=val_fraction, gap_days=gap_days
    )

    template_pipe = build_regressor(
        booster,
        feature_columns=feature_columns,
        prob_columns=prob_columns,
        scale=False,
        signed_log_target=False,
    )
    prep = clone(template_pipe.named_steps["prep"])
    fitted_booster = clone(booster)

    X_it_raw = X_train.iloc[it_idx]
    X_iv_raw = X_train.iloc[iv_idx]
    y_arr = np.asarray(y_train, dtype="float64").ravel()
    y_it = y_arr[it_idx]
    y_iv = y_arr[iv_idx]

    X_it = prep.fit_transform(X_it_raw, y_it)
    X_iv = prep.transform(X_iv_raw)

    z_it = signed_log1p(y_it) if signed_log_target else y_it
    z_iv = signed_log1p(y_iv) if signed_log_target else y_iv

    if isinstance(fitted_booster, LGBMRegressor):
        fit_params = inspect.signature(fitted_booster.fit).parameters
        eval_kwargs = (
            {"eval_X": X_iv, "eval_y": z_iv}
            if "eval_X" in fit_params
            else {"eval_set": [(X_iv, z_iv)]}
        )
        fitted_booster.fit(
            X_it,
            z_it,
            callbacks=[lgb.early_stopping(stopping_rounds=stopping_rounds, verbose=False)],
            **eval_kwargs,
        )
    else:
        fitted_booster.set_params(early_stopping_rounds=stopping_rounds)
        fitted_booster.fit(
            X_it,
            z_it,
            eval_set=[(X_iv, z_iv)],
            verbose=False,
        )

    best_iter = (
        getattr(fitted_booster, "best_iteration_", None)
        or getattr(fitted_booster, "best_iteration", None)
        or getattr(fitted_booster, "n_estimators", 1)
    )

    fitted_pipe = Pipeline([("prep", prep), ("model", fitted_booster)])
    final_model: BaseEstimator = (
        _SignedLogPipelineWrapper(fitted_pipe) if signed_log_target else fitted_pipe
    )

    it_dates = norm_dates.iloc[it_idx]
    iv_dates = norm_dates.iloc[iv_idx]
    audit = {
        "n_inner_train": int(len(it_idx)),
        "n_inner_val": int(len(iv_idx)),
        "inner_train_end": it_dates.max().date().isoformat(),
        "inner_val_start": iv_dates.min().date().isoformat(),
        "inner_gap_days": int((iv_dates.min() - it_dates.max()).days) - 1,
        "best_iteration": int(best_iter),
        "outer_val_touched": False,
    }
    return final_model, audit
