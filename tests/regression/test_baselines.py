import unittest

import numpy as np
import pandas as pd

from config import SPLITS_DIR
from src.regression.baselines import (
    BASELINE_HYPOTHESES,
    ConstantDelayRegressor,
    RecentDelayRuleRegressor,
    build_baselines,
)
from src.regression.evaluate import evaluate_models_cv
from src.regression.io import load_frozen_split, validate_and_extract
from src.regression.metrics import core_regression_metrics
from src.regression.splits import ExpandingTemporalSplitter
from tests.regression.fakes import make_frozen_parquet_df


class RegressionBaselinesTests(unittest.TestCase):
    def test_constant_mean_minimizes_rmse_and_median_minimizes_mae_in_sample(self):
        # Distribución asimétrica con mayoría de adelantos leves y cola derecha severa (como ArrDelay en H15)
        y = pd.Series([-8.0, -6.0, -5.0, -4.0, -3.0, -2.0, 0.0, 5.0, 35.0, 190.0])
        X = pd.DataFrame({"recent_delay_median": np.zeros(len(y), dtype="float32")})

        baselines = build_baselines()
        scores: dict[str, dict] = {}
        for name in ("zero", "train_median", "train_mean"):
            est = baselines[name]
            est.fit(X, y)
            preds = est.predict(X)
            scores[name] = core_regression_metrics(y, preds)

        # La media minimiza el error cuadrático (RMSE) entre constantes
        self.assertLess(scores["train_mean"]["rmse"], scores["zero"]["rmse"])
        self.assertLess(scores["train_mean"]["rmse"], scores["train_median"]["rmse"])
        # La mediana minimiza el error absoluto medio (MAE) entre constantes
        self.assertLessEqual(scores["train_median"]["mae"], scores["train_mean"]["mae"])
        self.assertLessEqual(scores["train_median"]["mae"], scores["zero"]["mae"])
        # Hipótesis previas declaradas explícitamente antes de medir (PLAN · R1)
        self.assertEqual(set(BASELINE_HYPOTHESES.keys()), set(baselines.keys()))

    def test_recent_delay_rule_uses_raw_minutes_and_imputes_empty_windows_from_train_only(self):
        X_train = pd.DataFrame(
            {"recent_delay_median": pd.Series([np.nan, 10.0, -4.0, 22.0], dtype="float32")}
        )
        y_train = pd.Series([-6.0, -4.0, -2.0, 20.0])  # mediana de train = -3.0

        X_val = pd.DataFrame(
            {"recent_delay_median": pd.Series([15.5, np.nan, -7.0], dtype="float32")}
        )

        rule = RecentDelayRuleRegressor(column="recent_delay_median", fallback="train_median")
        rule.fit(X_train, y_train)
        preds = rule.predict(X_val)

        self.assertAlmostEqual(rule.fallback_value_, -3.0)
        self.assertAlmostEqual(rule.train_missing_rate_, 0.25)
        np.testing.assert_allclose(preds, np.array([15.5, -3.0, -7.0]), rtol=1e-6)

        # Si falta la columna requerida, falla en voz alta
        with self.assertRaisesRegex(ValueError, "recent_delay_median"):
            rule.predict(pd.DataFrame({"otra": [1.0, 2.0]}))

    def test_constant_regressor_returns_exact_value_and_validates_fitted_state(self):
        est = ConstantDelayRegressor(value=0.0)
        X = pd.DataFrame({"a": [1.0, 2.0, 3.0]})
        with self.assertRaises(Exception):
            est.predict(X)
        est.fit(X, pd.Series([10.0, -5.0, 0.0]))
        np.testing.assert_array_equal(est.predict(X), np.zeros(3, dtype="float64"))

    def test_evaluate_models_cv_runs_all_four_baselines_across_blocks_and_sorts_by_rmse(self):
        df = make_frozen_parquet_df(
            n_rows=120,
            seed=21,
            start_date="2024-02-01",
            freq="3D",
            include_expected_nans=True,
        )
        split_info = validate_and_extract(df)
        splitter = ExpandingTemporalSplitter(dates=split_info.dates, n_blocks=3, gap_days=1)

        baselines = build_baselines()
        summary_df, per_block_df = evaluate_models_cv(baselines, split_info, splitter)

        self.assertEqual(len(summary_df), 4)
        self.assertEqual(len(per_block_df), 4 * 3)
        # Ordenado ascendentemente por val_rmse_mean (métrica principal D18)
        rmse_vals = summary_df["val_rmse_mean"].to_numpy()
        self.assertTrue(np.all(np.diff(rmse_vals) >= -1e-12))

        for col in (
            "model",
            "val_rmse_mean",
            "val_rmse_std",
            "val_median_ae_mean",
            "val_median_ae_std",
            "val_mae_mean",
            "val_r2_mean",
            "val_mean_error_mean",
            "rmse_gap_mean",
            "beats_mean_on_rmse_all_blocks",
            "beats_zero_on_medae_all_blocks",
            "fit_seconds_total",
        ):
            self.assertIn(col, summary_df.columns)
        self.assertTrue(np.isfinite(per_block_df["val_rmse"].to_numpy()).all())
        self.assertTrue(np.isfinite(per_block_df["val_median_ae"].to_numpy()).all())

    @unittest.skipUnless(
        (SPLITS_DIR / "desarrollo_2025-01.parquet").is_file()
        or (SPLITS_DIR / "train_2025-01.parquet").is_file(),
        "Parquets congelados de P14 no montados localmente.",
    )
    def test_real_curated_splits_official_four_cuts_baselines_smoke(self):
        split_info = load_frozen_split(
            SPLITS_DIR,
            split="desarrollo",
            max_rows_per_month=250,
            drop_quarantine=True,
            seed=42,
        )
        splitter = ExpandingTemporalSplitter.from_official(split_info.dates)
        summary_df, per_block_df = evaluate_models_cv(build_baselines(), split_info, splitter)

        self.assertEqual(len(summary_df), 4)
        self.assertEqual(len(per_block_df), 16)
        self.assertEqual(
            sorted(per_block_df["block"].unique().tolist()),
            ["corte_1", "corte_2", "corte_3", "corte_4"],
        )
        # Entre constantes en los 4 cortes reales, train_mean debe superar a zero en RMSE medio
        by_model = summary_df.set_index("model")
        self.assertLess(
            by_model.loc["train_mean", "val_rmse_mean"],
            by_model.loc["zero", "val_rmse_mean"],
        )


if __name__ == "__main__":
    unittest.main()
