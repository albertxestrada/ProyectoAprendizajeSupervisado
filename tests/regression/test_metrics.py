import math
import tempfile
import unittest
from pathlib import Path

import matplotlib
matplotlib.use("Agg")

import numpy as np

from src.evaluation import plot_predicted_vs_actual, plot_residuals, regression_metrics
from src.regression.metrics import (
    DELAY_BINS,
    PRIMARY_METRIC,
    SECONDARY_METRIC,
    bootstrap_metric_ci,
    metrics_by_delay_bin,
    paired_block_comparison,
)


class RegressionMetricsTests(unittest.TestCase):
    def test_primary_and_secondary_metric_hierarchy_and_key_order(self):
        self.assertEqual(PRIMARY_METRIC, "rmse")
        self.assertEqual(SECONDARY_METRIC, "median_ae")

        y_true = np.array([-10.0, 0.0, 20.0, 30.0])
        y_pred = np.array([-6.0, 4.0, 16.0, 34.0])
        m = regression_metrics(y_true, y_pred)

        keys = list(m.keys())
        self.assertEqual(keys[:2], ["rmse", "median_ae"])
        self.assertAlmostEqual(m["rmse"], 4.0, places=6)
        self.assertAlmostEqual(m["median_ae"], 4.0, places=6)
        self.assertAlmostEqual(m["mae"], 4.0, places=6)
        self.assertAlmostEqual(m["mean_error"], 2.0, places=6)
        self.assertGreater(m["r2"], 0.9)
        self.assertTrue(math.isnan(m["mape"]))
        self.assertTrue(m["meets_target"])

    def test_rmse_detects_extreme_outlier_while_medae_tracks_the_center(self):
        # 9 vuelos en el centro con error de 2 min y 1 caso atípico severo con error de 200 min
        y_true = np.array([0.0] * 9 + [200.0])
        y_pred = np.array([2.0] * 9 + [0.0])

        m = regression_metrics(y_true, y_pred)

        # MedAE refleja fielmente el centro (error típico de 2 min)
        self.assertAlmostEqual(m["median_ae"], 2.0, places=6)
        # RMSE salta por encima de 63 min al penalizar cuadráticamente el caso atípico
        self.assertGreater(m["rmse"], 63.0)
        self.assertGreater(m["rmse"], m["mae"])

    def test_regression_metrics_computes_mape_only_when_strictly_positive(self):
        y_true = np.array([100.0, 200.0])
        y_pred = np.array([110.0, 180.0])
        m = regression_metrics(y_true, y_pred)
        self.assertAlmostEqual(m["mape"], 10.0, places=6)

    def test_metrics_by_delay_bin_covers_all_five_r3_bins_and_preserves_total_count(self):
        y_true = np.array([-5.0, 0.0, 14.9, 15.0, 60.0, 180.0, 240.0])
        y_pred = np.array([0.0, 2.0, 10.9, 25.0, 50.0, 150.0, 200.0])

        df_bins = metrics_by_delay_bin(y_true, y_pred)

        self.assertEqual(len(df_bins), len(DELAY_BINS))
        self.assertEqual(int(df_bins["n"].sum()), len(y_true))
        self.assertAlmostEqual(float(df_bins["share"].sum()), 1.0, places=6)
        # Columnas de error encabezadas por rmse y median_ae
        self.assertEqual(list(df_bins.columns[5:8]), ["rmse", "median_ae", "mae"])

        by_name = df_bins.set_index("bin")
        self.assertEqual(int(by_name.loc["<0_early", "n"]), 1)
        self.assertEqual(int(by_name.loc["0_15_ontime", "n"]), 2)
        self.assertEqual(int(by_name.loc["15_60_moderate", "n"]), 1)
        self.assertEqual(int(by_name.loc["60_180_severe", "n"]), 1)
        self.assertEqual(int(by_name.loc["180_plus_extreme", "n"]), 2)
        self.assertAlmostEqual(
            float(by_name.loc["180_plus_extreme", "rmse"]),
            math.sqrt((30.0**2 + 40.0**2) / 2.0),
            places=6,
        )
        self.assertAlmostEqual(float(by_name.loc["180_plus_extreme", "median_ae"]), 35.0, places=6)
        self.assertAlmostEqual(float(by_name.loc["180_plus_extreme", "mean_error"]), -35.0, places=6)

    def test_metrics_by_delay_bin_keeps_empty_bins_with_nan_metrics(self):
        y_true = np.array([2.0, 5.0, 8.0])
        y_pred = np.array([3.0, 5.0, 7.0])
        df_bins = metrics_by_delay_bin(y_true, y_pred).set_index("bin")
        self.assertEqual(int(df_bins.loc["180_plus_extreme", "n"]), 0)
        self.assertTrue(math.isnan(float(df_bins.loc["180_plus_extreme", "rmse"])))
        self.assertTrue(math.isnan(float(df_bins.loc["180_plus_extreme", "median_ae"])))

    def test_paired_block_comparison_computes_deltas_and_majority_flag(self):
        ref = {"bloque_1": 34.0, "bloque_2": 36.5, "bloque_3": 31.0, "bloque_4": 38.0}
        new = {"bloque_1": 32.8, "bloque_2": 35.9, "bloque_3": 31.4, "bloque_4": 36.1}

        comp = paired_block_comparison(ref, new)

        self.assertEqual(comp["n_blocks"], 4)
        self.assertEqual(comp["n_improved"], 3)
        self.assertTrue(comp["improved_majority"])
        self.assertAlmostEqual(comp["per_block_delta"]["bloque_1"], -1.2, places=6)
        self.assertAlmostEqual(comp["per_block_delta"]["bloque_3"], 0.4, places=6)
        self.assertLess(comp["mean_delta"], 0.0)

        with self.assertRaisesRegex(ValueError, "bloques"):
            paired_block_comparison({"bloque_1": 30.0}, {"bloque_2": 29.5})

    def test_bootstrap_metric_ci_supports_rmse_and_medae(self):
        rng = np.random.default_rng(123)
        y_true = rng.normal(5.0, 20.0, size=250)
        y_pred = y_true + rng.normal(0.0, 8.0, size=250)
        m = regression_metrics(y_true, y_pred)

        rmse_lo, rmse_hi = bootstrap_metric_ci(y_true, y_pred, metric="rmse", n_boot=300, seed=42)
        med_lo, med_hi = bootstrap_metric_ci(y_true, y_pred, metric="median_ae", n_boot=300, seed=42)

        self.assertLess(rmse_lo, m["rmse"])
        self.assertGreater(rmse_hi, m["rmse"])
        self.assertLessEqual(med_lo, m["median_ae"])
        self.assertGreaterEqual(med_hi, m["median_ae"])

    def test_evaluation_plots_render_and_save_without_error(self):
        rng = np.random.default_rng(99)
        y_true = rng.normal(10.0, 35.0, size=150)
        y_pred = 0.7 * y_true + rng.normal(0.0, 10.0, size=150)

        with tempfile.TemporaryDirectory() as tmp:
            pred_path = Path(tmp) / "figs" / "pred_vs_actual.png"
            res_path = Path(tmp) / "figs" / "residuals.png"

            fig1 = plot_predicted_vs_actual(y_true, y_pred, save_path=pred_path)
            fig2 = plot_residuals(y_true, y_pred, save_path=res_path)

            self.assertTrue(pred_path.is_file())
            self.assertGreater(pred_path.stat().st_size, 0)
            self.assertTrue(res_path.is_file())
            self.assertGreater(res_path.stat().st_size, 0)
            self.assertEqual(len(fig1.axes), 1)
            self.assertEqual(len(fig2.axes), 2)


if __name__ == "__main__":
    unittest.main()
