import unittest

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

from src.regression.io import validate_and_extract
from src.regression.models import (
    EXCLUDED_CANDIDATES,
    build_candidate_models,
    chronological_internal_split,
    fit_boosting_with_chronological_early_stopping,
)
from src.regression.pipeline import build_regressor, get_transformed_feature_names, unwrap_estimator, unwrap_pipeline
from src.regression.splits import ExpandingTemporalSplitter
from src.regression.tuning import DEFAULT_SEARCH_SPACES, tune_candidate_cv
from tests.regression.fakes import make_frozen_parquet_df


class RegressionModelsAndTuningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.df = make_frozen_parquet_df(
            n_rows=96,
            seed=17,
            start_date="2024-02-01",
            freq="2D",
            include_expected_nans=True,
        )
        cls.split_info = validate_and_extract(cls.df)
        cls.splitter = ExpandingTemporalSplitter(
            dates=cls.split_info.dates, n_blocks=3, gap_days=1
        )

    def test_candidate_catalog_covers_all_r2_families_and_respects_scale_flag(self):
        candidates = build_candidate_models(n_jobs=1)
        expected = {
            "linear",
            "ridge",
            "lasso",
            "elastic_net",
            "decision_tree",
            "random_forest",
            "lightgbm",
            "lightgbm_l1",
        }
        self.assertEqual(set(candidates.keys()), expected)
        self.assertIn("svr", EXCLUDED_CANDIDATES)

        with_xgb = build_candidate_models(include_optional_xgb=True, n_jobs=1)
        self.assertIn("xgboost", with_xgb)

        # Modelos lineales llevan StandardScaler en la rama numérica; árboles/boosting no (D14)
        for name in ("linear", "ridge", "lasso", "elastic_net"):
            pipe = unwrap_pipeline(candidates[name])
            branches = {n: t for n, t, _ in pipe.named_steps["prep"].transformers}
            step_types = [type(s) for _, s in branches["num_simetrica"].steps]
            self.assertIn(StandardScaler, step_types, msg=f"{name} debe llevar StandardScaler")

        for name in ("decision_tree", "random_forest", "lightgbm", "lightgbm_l1"):
            pipe = unwrap_pipeline(candidates[name])
            branches = {n: t for n, t, _ in pipe.named_steps["prep"].transformers}
            step_types = [type(s) for _, s in branches["num_simetrica"].steps]
            self.assertNotIn(StandardScaler, step_types, msg=f"{name} no debe llevar StandardScaler")

    def test_all_candidate_families_fit_and_predict_finite_minutes(self):
        candidates = build_candidate_models(include_optional_xgb=True, n_jobs=1)
        X_tr = self.split_info.X.iloc[:64]
        y_tr = self.split_info.y.iloc[:64]
        X_va = self.split_info.X.iloc[64:]

        for name, model in candidates.items():
            with self.subTest(model=name):
                model.fit(X_tr, y_tr)
                preds = model.predict(X_va)
                self.assertEqual(preds.shape, (len(X_va),))
                self.assertTrue(np.isfinite(preds).all())

    def test_chronological_early_stopping_enforces_gap_and_never_touches_outer_val(self):
        [(train_idx, val_idx)] = list(
            ExpandingTemporalSplitter(
                dates=self.split_info.dates, n_blocks=1, gap_days=1, min_train_fraction=0.75
            ).split(self.split_info.X)
        )
        X_train = self.split_info.X.iloc[train_idx]
        y_train = self.split_info.y.iloc[train_idx]
        train_dates = self.split_info.dates.iloc[train_idx]
        X_outer_val = self.split_info.X.iloc[val_idx]

        it_idx, iv_idx = chronological_internal_split(train_dates, val_fraction=0.2, gap_days=1)
        self.assertEqual(len(set(it_idx) & set(iv_idx)), 0)
        it_max = train_dates.iloc[it_idx].max()
        iv_min = train_dates.iloc[iv_idx].min()
        self.assertGreaterEqual((iv_min - it_max).days - 1, 1)

        base_lgbm = LGBMRegressor(
            n_estimators=80,
            learning_rate=0.08,
            num_leaves=15,
            min_child_samples=5,
            n_jobs=1,
            random_state=42,
            verbose=-1,
        )
        for use_log in (False, True):
            with self.subTest(signed_log_target=use_log):
                fitted, audit = fit_boosting_with_chronological_early_stopping(
                    base_lgbm,
                    X_train,
                    y_train,
                    train_dates,
                    signed_log_target=use_log,
                    val_fraction=0.2,
                    gap_days=1,
                    stopping_rounds=10,
                )
                self.assertGreaterEqual(audit["inner_gap_days"], 1)
                self.assertGreaterEqual(audit["best_iteration"], 1)
                self.assertFalse(audit["outer_val_touched"])
                preds = fitted.predict(X_outer_val)
                self.assertEqual(preds.shape, (len(X_outer_val),))
                self.assertTrue(np.isfinite(preds).all())
                self.assertIsInstance(unwrap_estimator(fitted), LGBMRegressor)
                self.assertGreater(len(get_transformed_feature_names(fitted)), 100)

    def test_tune_candidate_cv_is_deterministic_deduplicates_grid_and_computes_top2_deltas(self):
        def ridge_factory(params: dict):
            return build_regressor(Ridge(**params), scale=True)

        space = {"alpha": [0.01, 0.1, 1.0, 10.0]}
        res1 = tune_candidate_cv(
            "ridge",
            ridge_factory,
            space,
            self.split_info,
            self.splitter,
            n_iter=10,  # mayor que el tamaño de la rejilla (4): no debe repetir configs
            seed=42,
        )
        res2 = tune_candidate_cv(
            "ridge",
            ridge_factory,
            space,
            self.split_info,
            self.splitter,
            n_iter=10,
            seed=42,
        )

        self.assertEqual(len(res1.leaderboard), 4)
        self.assertEqual(res1.best_params, res2.best_params)
        np.testing.assert_allclose(
            res1.leaderboard["val_rmse_mean"].to_numpy(),
            res2.leaderboard["val_rmse_mean"].to_numpy(),
            rtol=1e-12,
        )
        # Ordenado por RMSE medio ascendente
        rmse_col = res1.leaderboard["val_rmse_mean"].to_numpy()
        self.assertTrue(np.all(np.diff(rmse_col) >= -1e-12))
        # Comparación corte a corte Δk entre el mejor y el segundo mejor (C3 / S07)
        self.assertIsNotNone(res1.top2_rmse_comparison)
        self.assertIsNotNone(res1.top2_medae_comparison)
        self.assertLessEqual(res1.top2_rmse_comparison["mean_delta"], 1e-12)
        self.assertIn("ridge", DEFAULT_SEARCH_SPACES)
        self.assertIn("lightgbm", DEFAULT_SEARCH_SPACES)


    def test_ols_collinearity_safe_and_candidate_json_export(self):
        import json
        import tempfile
        from pathlib import Path
        from src.regression.models import build_ols_collinearity_safe_regressor
        from src.regression.schema import COLLINEAR_DROP_FOR_OLS
        from src.regression.tuning import save_candidate_record

        ols = build_ols_collinearity_safe_regressor()
        ols.fit(self.split_info.X, self.split_info.y)
        preds = ols.predict(self.split_info.X)
        self.assertTrue(np.isfinite(preds).all())
        names = get_transformed_feature_names(ols)
        for dropped in COLLINEAR_DROP_FOR_OLS:
            self.assertFalse(any(dropped in n for n in names), msg=f"{dropped} debería haberse podado")

        def ridge_factory(params: dict):
            return build_regressor(Ridge(**params), scale=True)

        res = tune_candidate_cv("ridge", ridge_factory, {"alpha": [0.1, 1.0]}, self.split_info, self.splitter, n_iter=2)
        with tempfile.TemporaryDirectory() as tmp:
            best_id = str(res.leaderboard.loc[0, "config_id"])
            pb = res.per_block.loc[res.per_block["config_id"] == best_id]
            out_json = save_candidate_record(
                "ridge",
                family="Ridge",
                params=res.best_params,
                per_block_df=pb,
                candidates_dir=Path(tmp),
                control_prediction=float(preds[0]),
            )
            payload = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(payload["model_name"], "ridge")
            self.assertEqual(payload["summary"]["n_blocks"], 3)
            self.assertIsNotNone(payload["prediccion_control"])


if __name__ == "__main__":
    unittest.main()
