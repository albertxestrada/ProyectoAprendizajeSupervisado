import tempfile
import unittest
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Lasso, Ridge

from src.regression.diagnostics import (
    FAA_SIZE_LABELS,
    build_r4_slice_tables,
    chronological_learning_curve,
    compute_permutation_importances,
    derive_local_departure_hour,
    extract_linear_coefficients,
    extract_tree_importances,
    plot_learning_curve,
    plot_residuals_by_slice,
    residuals_by_group,
    top_worst_errors,
)
from src.regression.io import validate_and_extract
from src.regression.pipeline import build_regressor
from src.regression.splits import ExpandingTemporalSplitter
from tests.regression.fakes import make_frozen_parquet_df


class RegressionDiagnosticsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.df = make_frozen_parquet_df(
            n_rows=100,
            seed=31,
            start_date="2024-02-01",
            freq="2D",
            include_expected_nans=True,
        )
        cls.split_info = validate_and_extract(cls.df)
        cls.splitter = ExpandingTemporalSplitter(
            dates=cls.split_info.dates, n_blocks=2, gap_days=1
        )

    def test_residuals_by_group_computes_rmse_medae_bias_and_support(self):
        y_true = np.array([-5.0, 0.0, 10.0, 120.0, -4.0, 2.0])
        y_pred = np.array([-3.0, 1.0, 8.0, 20.0, -2.0, 0.0])
        grp = pd.Series(["large", "large", "large", "small", "small", "small"], name="faa_size_dest")

        out = residuals_by_group(y_true, y_pred, grp)
        self.assertEqual(int(out["n"].sum()), 6)
        self.assertAlmostEqual(float(out["share"].sum()), 1.0)
        by_g = out.set_index("group")
        # El caso extremo (120 vs 20) cae en 'small': mayor RMSE pero MedAE contenida
        self.assertGreater(by_g.loc["small", "rmse"], by_g.loc["large", "rmse"])
        self.assertIn("median_ae", out.columns)
        self.assertIn("median_residual", out.columns)
        self.assertIn("mean_error", out.columns)

    def test_derive_local_departure_hour_uses_iana_timezone_per_airport(self):
        dep_utc = pd.Series(
            pd.to_datetime(["2024-07-15 14:30:00Z", "2024-07-15 14:30:00Z"])
        )
        origins = pd.Series(["ATL", "LAX"])  # EDT (UTC-4 -> 10h) vs PDT (UTC-7 -> 7h)
        hours = derive_local_departure_hour(dep_utc, origins)
        self.assertEqual(list(hours.astype(int)), [10, 7])

    def test_build_r4_slice_tables_and_plot_residuals_by_slice_save_cleanly(self):
        y_true = self.split_info.y.to_numpy()
        y_pred = y_true * 0.4 + 1.5

        tables = build_r4_slice_tables(
            self.split_info.meta,
            self.split_info.dates,
            y_true,
            y_pred,
        )
        for required_slice in ("pred_bin", "local_hour", "month", "faa_size_dest", "origin_hub"):
            self.assertIn(required_slice, tables)
            self.assertGreater(len(tables[required_slice]), 0)
            self.assertEqual(int(tables[required_slice]["n"].sum()), len(y_true))

        self.assertEqual(set(FAA_SIZE_LABELS.keys()), {0, 1, 2, 3})

        with tempfile.TemporaryDirectory() as tmp:
            fig_path = Path(tmp) / "r4_slices.png"
            fig = plot_residuals_by_slice(
                self.split_info.meta,
                y_true,
                y_pred,
                dates=self.split_info.dates,
                save_path=fig_path,
            )
            self.assertIsNotNone(fig)
            self.assertTrue(fig_path.is_file())
            self.assertGreater(fig_path.stat().st_size, 1000)

    def test_chronological_learning_curve_preserves_order_and_computes_gaps(self):
        block = self.splitter.blocks[-1]
        model = build_regressor(Ridge(alpha=1.0), scale=True)
        lc = chronological_learning_curve(
            model,
            self.split_info,
            block,
            fractions=(0.4, 0.7, 1.0),
        )
        self.assertEqual(len(lc), 3)
        self.assertTrue((lc["n_train"].diff().dropna() > 0).all())
        for col in ("train_rmse", "val_rmse", "train_median_ae", "val_median_ae", "rmse_gap"):
            self.assertIn(col, lc.columns)
            self.assertTrue(np.isfinite(lc[col].to_numpy()).all())

        with tempfile.TemporaryDirectory() as tmp:
            lc_fig = Path(tmp) / "learning_curve.png"
            plot_learning_curve(lc, save_path=lc_fig)
            self.assertTrue(lc_fig.is_file())

    def test_extract_linear_coefficients_and_tree_and_permutation_importances(self):
        X_tr = self.split_info.X.iloc[:70]
        y_tr = self.split_info.y.iloc[:70]
        X_va = self.split_info.X.iloc[70:]
        y_va = self.split_info.y.iloc[70:]

        lasso = build_regressor(Lasso(alpha=1.0, max_iter=2000, random_state=42), scale=True)
        lasso.fit(X_tr, y_tr)
        coef_df, lasso_meta = extract_linear_coefficients(lasso, top_n=15)
        self.assertLessEqual(len(coef_df), 15)
        self.assertGreater(lasso_meta["n_zero_coefs"], 0)
        self.assertIn("collinearity_warning", lasso_meta)

        rf = build_regressor(
            RandomForestRegressor(n_estimators=20, max_depth=6, random_state=42, n_jobs=1),
            scale=False,
        )
        rf.fit(X_tr, y_tr)
        imp_df = extract_tree_importances(rf, top_n=12)
        self.assertLessEqual(len(imp_df), 12)
        self.assertTrue((imp_df["importance"] >= 0.0).all())

        perm_df = compute_permutation_importances(
            rf, X_va, y_va, n_repeats=2, top_n=10, seed=42
        )
        self.assertLessEqual(len(perm_df), 10)
        self.assertIn("rmse_increase_mean", perm_df.columns)

        worst = top_worst_errors(self.split_info, np.arange(70, 100), rf.predict(X_va), top_n=5)
        self.assertEqual(len(worst), 5)
        self.assertTrue((worst["abs_error"].diff().dropna() <= 0).all())


if __name__ == "__main__":
    unittest.main()
