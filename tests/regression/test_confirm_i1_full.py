import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor

from scripts.confirm_i1_full import (
    DEFAULT_OOF_PATH,
    MODE_COLUMNS,
    PROJECT_ROOT,
    _estimator_params_for,
    _fit_and_score,
    _output_paths,
    _portable_path,
)
from src.regression.io import validate_and_extract
from src.regression.pipeline import build_regressor
from tests.regression.fakes import make_frozen_parquet_df


class ConfirmI1FullTests(unittest.TestCase):
    def test_pipeline_routes_lightgbm_callbacks_to_model_step(self):
        split = validate_and_extract(
            make_frozen_parquet_df(n_rows=80, seed=41, include_expected_nans=True)
        )
        X = split.X.copy()
        X["prob_delay_binary"] = np.linspace(0.1, 0.9, len(X), dtype="float32")

        class NoOpCallback:
            order = 0
            before_iteration = False

            def __call__(self, env):
                return None

        model = build_regressor(
            LGBMRegressor(n_estimators=1, n_jobs=2, verbose=-1),
            feature_columns=split.feature_names,
            prob_columns=("prob_delay_binary",),
            scale=False,
            sparse=True,
        )
        model.fit(
            X,
            split.y.to_numpy(),
            model__callbacks=[NoOpCallback()],
        )

        predictions = model.predict(X.iloc[:5])
        self.assertEqual(predictions.shape, (5,))
        self.assertTrue(np.isfinite(predictions).all())

    def test_modes_share_rows_and_report_paired_metrics_and_dual_rule(self):
        train = pd.DataFrame(
            {
                "feature": [0.0, 1.0, 2.0, 3.0],
                "prob_OnTime": [0.8, 0.7, 0.6, 0.5],
                "prob_Delay_Carrier": [0.1, 0.2, 0.2, 0.3],
                "prob_Delay_Weather": [0.02, 0.02, 0.02, 0.02],
                "prob_Delay_NAS": [0.03, 0.03, 0.03, 0.03],
                "prob_Delay_LateAircraft": [0.05, 0.05, 0.1, 0.1],
                "prob_delay_binary": [0.2, 0.3, 0.4, 0.5],
            }
        )
        val = train.iloc[:3].copy()
        y_train = pd.Series([1.0, 3.0, 1.0, 3.0])
        y_val = pd.Series([0.0, 2.0, 4.0])
        expected_predictions = {
            (): np.array([1.0, 1.0, 1.0]),
            MODE_COLUMNS["binary_only"]: np.array([0.0, 2.0, 4.0]),
            MODE_COLUMNS["all_causes"]: np.array([0.5, 2.0, 3.5]),
        }
        seen_train = []
        seen_val = []
        seen_callbacks = []

        class FakeModel:
            def __init__(self, predictions):
                self.predictions = predictions

            def fit(self, X, y, *, model__callbacks):
                seen_train.append((X.copy(), np.asarray(y).copy()))
                seen_callbacks.append(model__callbacks)
                return self

            def predict(self, X):
                seen_val.append(X.copy())
                return self.predictions

        def fake_builder(estimator, *, prob_columns, **kwargs):
            return FakeModel(expected_predictions[tuple(prob_columns)])

        with (
            patch("scripts.confirm_i1_full.build_regressor", side_effect=fake_builder),
            patch("scripts.confirm_i1_full._guard_memory"),
        ):
            rows, paired = _fit_and_score(
                "corte_2",
                train,
                y_train,
                val,
                y_val,
                ("feature",),
                {"objective": "regression_l1", "n_estimators": 1},
                8.0,
            )

        self.assertEqual(len(seen_train), 3)
        self.assertEqual(len(seen_val), 3)
        self.assertEqual(len(seen_callbacks), 3)
        self.assertTrue(all(len(callbacks) == 1 for callbacks in seen_callbacks))
        for X_seen, y_seen in seen_train[1:]:
            pd.testing.assert_frame_equal(X_seen, seen_train[0][0])
            np.testing.assert_array_equal(y_seen, seen_train[0][1])
        for X_seen in seen_val[1:]:
            pd.testing.assert_frame_equal(X_seen, seen_val[0])

        by_model = {row["model"]: row for row in rows}
        self.assertTrue(by_model["binary_only"]["dual_pass"])
        self.assertTrue(by_model["all_causes"]["dual_pass"])
        self.assertFalse(by_model["none"]["dual_pass"])
        self.assertEqual(by_model["all_causes"]["n_val"], 3)
        all_vs_binary = next(
            row for row in paired if row["comparison"] == "all_causes_vs_binary_only"
        )
        self.assertEqual(all_vs_binary["n_val"], 3)
        self.assertGreater(all_vs_binary["delta_rmse"], 0)


class ObjectiveOptionTests(unittest.TestCase):
    BASE = {
        "objective": "regression_l1",
        "n_estimators": 300,
        "random_state": 42,
        "n_jobs": 2,
        "learning_rate": 0.05,
    }

    def test_l1_keeps_baseline_params(self):
        self.assertEqual(_estimator_params_for("l1", self.BASE), self.BASE)

    def test_l2_changes_only_the_objective(self):
        params = _estimator_params_for("l2", self.BASE)
        self.assertEqual(params["objective"], "regression")
        self.assertEqual(
            {k: v for k, v in params.items() if k != "objective"},
            {k: v for k, v in self.BASE.items() if k != "objective"},
        )
        self.assertEqual(self.BASE["objective"], "regression_l1")

    def test_unknown_objective_is_rejected(self):
        with self.assertRaises(ValueError):
            _estimator_params_for("huber", self.BASE)

    def test_l1_output_names_are_unchanged(self):
        paths = _output_paths("2026-12-04_090000", "l1")
        self.assertEqual(
            paths["per_block"].name, "i1_oof_full_per_block_2026-12-04_090000.csv"
        )
        self.assertEqual(
            paths["context"].name, "i1_oof_full_context_2026-12-04_090000.json"
        )

    def test_l2_output_names_do_not_match_l1_glob(self):
        paths = _output_paths("2026-12-04_090000", "l2")
        self.assertEqual(set(paths), {"summary", "per_block", "coverage", "paired", "context"})
        for kind, path in paths.items():
            self.assertTrue(path.name.startswith("i1_oof_full_l2_"), path.name)
            self.assertFalse(path.name.startswith(f"i1_oof_full_{kind}_"), path.name)


class OofPathTests(unittest.TestCase):
    """El OOF se busca donde lo dejan el notebook 04 y el 06, y su ruta se registra portable."""

    def test_default_oof_path_is_the_one_notebooks_use(self):
        self.assertEqual(
            DEFAULT_OOF_PATH, PROJECT_ROOT / "data" / "processed" / "oof_probs.parquet"
        )

    def test_paths_inside_the_repository_are_recorded_relative(self):
        self.assertEqual(
            _portable_path(PROJECT_ROOT / "data" / "processed" / "oof_probs.parquet"),
            "data/processed/oof_probs.parquet",
        )

    def test_paths_outside_the_repository_keep_only_the_file_name(self):
        outside = Path("/home/alguien/Descargas/oof_probs.parquet")
        self.assertEqual(_portable_path(outside), "oof_probs.parquet")


if __name__ == "__main__":
    unittest.main()
