"""C1/C5/C6: metricas de clasificacion de src/evaluation.py, con datos construidos a mano (B7)."""
import tempfile
import unittest
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import numpy as np
import pandas as pd

from src import evaluation as ev

CLASSES = ["Delay_Carrier", "Delay_LateAircraft", "Delay_NAS", "Delay_Weather", "OnTime"]  # orden de classes_


class FakeModel:
    """Imita un clasificador de scikit-learn: classes_ y predict_proba."""

    def __init__(self, proba, classes=CLASSES):
        self.classes_ = np.array(classes)
        self._proba = np.asarray(proba, dtype=float)

    def predict_proba(self, X):
        return self._proba


class DelayProbabilityTests(unittest.TestCase):
    def test_uses_the_ontime_column_by_name_not_by_position(self):
        proba = np.array([[0.1, 0.1, 0.1, 0.1, 0.6], [0.0, 0.0, 0.0, 0.0, 1.0]])
        np.testing.assert_allclose(ev.delay_probability(proba, CLASSES), [0.4, 0.0])
        shuffled = ["OnTime", "Delay_NAS", "Delay_Carrier", "Delay_Weather", "Delay_LateAircraft"]
        np.testing.assert_allclose(ev.delay_probability(proba[:, [4, 2, 0, 3, 1]], shuffled), [0.4, 0.0])

    def test_rejects_missing_class_or_wrong_shape(self):
        with self.assertRaises(ValueError):
            ev.delay_probability(np.ones((2, 2)), ["a", "b"])
        with self.assertRaises(ValueError):
            ev.delay_probability(np.ones((2, 3)), CLASSES)


class ClassificationMetricsTests(unittest.TestCase):
    def test_perfect_scores(self):
        m = ev.classification_metrics([0, 0, 1, 1], [0.0, 0.0, 1.0, 1.0])
        self.assertEqual(m["auc_pr"], 1.0)
        self.assertEqual(m["roc_auc"], 1.0)
        self.assertLess(m["brier"], 1e-9)
        self.assertEqual(m["prevalence"], 0.5)

    def test_prevalence_predictor_is_the_reference(self):
        y = np.array([1] * 20 + [0] * 80)
        m = ev.classification_metrics(y, np.full(100, 0.2))
        self.assertAlmostEqual(m["auc_pr"], m["prevalence"])
        self.assertAlmostEqual(m["log_loss"], m["log_loss_prior"], places=6)
        self.assertAlmostEqual(m["brier"], m["brier_prior"], places=9)
        self.assertAlmostEqual(m["auc_pr_lift"], 1.0)

    def test_a_better_ranking_beats_the_reference(self):
        rng = np.random.default_rng(0)
        y = (rng.random(2000) < 0.22).astype(int)
        p = np.clip(0.22 + 0.4 * (y - 0.22) + rng.normal(0, 0.15, 2000), 0.01, 0.99)
        m = ev.classification_metrics(y, p)
        self.assertGreater(m["auc_pr"], 2 * m["prevalence"])
        self.assertLess(m["log_loss"], m["log_loss_prior"])

    def test_needs_both_outcomes(self):
        with self.assertRaises(ValueError):
            ev.classification_metrics([0, 0, 0], [0.1, 0.2, 0.3])
        with self.assertRaises(ValueError):
            ev.classification_metrics([0, 1], [0.1])


class SummarizeCutsTests(unittest.TestCase):
    def test_mean_and_std_rows_follow_the_cuts(self):
        per_cut = {f"corte_{k}": {"auc_pr": v, "roc_auc": 0.7, "log_loss": 0.5, "brier": 0.15}
                   for k, v in enumerate([0.3, 0.4, 0.5, 0.6], start=1)}
        table = ev.summarize_cuts(per_cut)
        self.assertEqual(list(table.index), ["corte_1", "corte_2", "corte_3", "corte_4", "media", "desv"])
        self.assertAlmostEqual(table.loc["media", "auc_pr"], 0.45)
        self.assertAlmostEqual(table.loc["desv", "auc_pr"], np.std([0.3, 0.4, 0.5, 0.6], ddof=1))


class ScorerTests(unittest.TestCase):
    def test_average_precision_scorer_scores_the_binary_delay(self):
        y = np.array(["OnTime", "OnTime", "Delay_NAS", "Delay_Weather"])
        proba = np.array([[0, 0, 0.1, 0, 0.9], [0, 0, 0.2, 0, 0.8], [0, 0, 0.7, 0, 0.3], [0, 0, 0, 0.9, 0.1]])
        self.assertEqual(ev.delay_average_precision_scorer(FakeModel(proba), None, y), 1.0)
        self.assertLess(ev.delay_average_precision_scorer(FakeModel(proba[::-1]), None, y), 1.0)

    def test_neg_log_loss_is_higher_for_better_probabilities(self):
        y = np.array(["OnTime", "Delay_NAS"])
        good = FakeModel([[0, 0, 0.1, 0, 0.9], [0, 0, 0.8, 0, 0.2]])
        bad = FakeModel([[0, 0, 0.8, 0, 0.2], [0, 0, 0.1, 0, 0.9]])
        self.assertGreater(ev.delay_neg_log_loss_scorer(good, None, y), ev.delay_neg_log_loss_scorer(bad, None, y))


class OperatingPointsTests(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(1)
        self.y = (rng.random(5000) < 0.25).astype(int)
        self.p = np.clip(0.25 + 0.5 * (self.y - 0.25) + rng.normal(0, 0.2, 5000), 0.001, 0.999)

    def test_each_point_reaches_its_target_precision_with_maximum_recall(self):
        points = ev.operating_points(self.y, self.p, precisions=(0.4, 0.5))
        for _, r in points.iterrows():
            self.assertGreaterEqual(r["precision"], r["precision_objetivo"])
            marked = self.p >= r["umbral"]
            self.assertAlmostEqual(r["tasa_predicha"], marked.mean())
            self.assertAlmostEqual(r["recall"], (marked & (self.y == 1)).sum() / self.y.sum())
        self.assertGreaterEqual(points.loc[0, "recall"], points.loc[1, "recall"])   # menos precision, mas recall

    def test_unreachable_precision_is_nan(self):
        self.assertTrue(ev.operating_points([0, 1, 0, 1], [0.5, 0.5, 0.5, 0.5], precisions=(0.9,)).isna().loc[0, "umbral"])


class ReliabilityTests(unittest.TestCase):
    def test_calibrated_probabilities_match_observed_frequency(self):
        rng = np.random.default_rng(2)
        p = rng.random(40000)
        y = (rng.random(40000) < p).astype(int)
        table = ev.reliability_table(y, p, n_bins=10)
        self.assertEqual(len(table), 10)
        self.assertLess((table["p_media"] - table["fraccion_real"]).abs().max(), 0.03)
        self.assertEqual(int(table["n"].sum()), 40000)

    def test_overconfident_probabilities_show_a_gap(self):
        rng = np.random.default_rng(3)
        p = rng.random(40000)
        y = (rng.random(40000) < 0.5 * p).astype(int)
        table = ev.reliability_table(y, p)
        self.assertGreater((table["p_media"] - table["fraccion_real"]).max(), 0.2)


class CauseTests(unittest.TestCase):
    def setUp(self):
        self.y = np.array(["OnTime"] * 6 + ["Delay_NAS"] * 2 + ["Delay_Weather"] * 2)
        proba = np.zeros((10, 5))
        proba[:6, 4] = 1.0     # OnTime
        proba[6:8, 2] = 1.0    # NAS bien
        proba[8:, 2] = 0.6     # Weather: confundido con NAS
        proba[8:, 3] = 0.4
        proba[8:, 4] = 0.0
        self.proba = proba

    def test_one_vs_rest_average_precision_and_macro(self):
        table = ev.cause_metrics(self.y, self.proba, CLASSES)
        self.assertEqual(table.loc["Delay_NAS", "soporte"], 2)
        self.assertEqual(table.loc["Delay_Carrier", "soporte"], 0)
        self.assertTrue(np.isnan(table.loc["Delay_Carrier", "auc_pr"]))     # sin soporte: NaN y fuera de la media
        self.assertEqual(table.loc["Delay_Weather", "auc_pr"], 1.0)         # su probabilidad si ordena bien
        macro = table.loc["media macro", "auc_pr"]
        self.assertAlmostEqual(macro, table.drop(index="media macro")["auc_pr"].mean())

    def test_confusion_among_causes_only_counts_delayed_flights(self):
        table = ev.cause_confusion(self.y, self.proba, CLASSES, normalize=False)
        self.assertNotIn("OnTime", table.index)
        self.assertEqual(int(table.to_numpy().sum()), 4)                    # 4 retrasados, los 6 puntuales no cuentan
        self.assertEqual(table.loc["Delay_Weather", "Delay_NAS"], 2)        # Weather se predijo como NAS
        normalized = ev.cause_confusion(self.y, self.proba, CLASSES)
        self.assertAlmostEqual(normalized.loc["Delay_NAS"].sum(), 1.0)


class CausePrecisionRecallTests(unittest.TestCase):
    def test_precision_and_recall_use_the_most_probable_class(self):
        y = np.array(["OnTime"] * 6 + ["Delay_NAS"] * 2 + ["Delay_Weather"] * 2)
        proba = np.zeros((10, 5))
        proba[:6, 4] = 1.0
        proba[6:8, 2] = 1.0
        proba[8:, 2] = 0.6
        proba[8:, 3] = 0.4
        table = ev.cause_metrics(y, proba, CLASSES)
        self.assertAlmostEqual(table.loc["Delay_NAS", "recall"], 1.0)
        self.assertAlmostEqual(table.loc["Delay_NAS", "precision"], 0.5)      # 4 marcados como NAS, 2 de ellos lo son
        self.assertAlmostEqual(table.loc["Delay_Weather", "recall"], 0.0)
        self.assertTrue(np.isnan(table.loc["Delay_Carrier", "precision"]))   # nunca se predice y no hay soporte: NaN, fuera de la media
        self.assertAlmostEqual(table.loc["media macro", "recall"], table.drop(index="media macro")["recall"].mean())


class PairedDifferenceTests(unittest.TestCase):
    def test_delta_per_cut_with_mean_and_wins(self):
        a = {f"corte_{k}": {"auc_pr": v} for k, v in enumerate([0.50, 0.40, 0.45, 0.30], start=1)}
        b = {f"corte_{k}": {"auc_pr": v} for k, v in enumerate([0.45, 0.42, 0.40, 0.25], start=1)}
        table = ev.paired_cut_difference(a, b)
        np.testing.assert_allclose(table.loc[[f"corte_{k}" for k in range(1, 5)], "delta"], [0.05, -0.02, 0.05, 0.05])
        self.assertAlmostEqual(table.loc["media", "delta"], 0.0325)
        self.assertEqual(table.loc["cortes_gana_A", "delta"], 3)

    def test_rejects_different_cuts(self):
        with self.assertRaises(ValueError):
            ev.paired_cut_difference({"corte_1": {"auc_pr": 1.0}}, {"corte_2": {"auc_pr": 1.0}})


class FigureTests(unittest.TestCase):
    """Las figuras se devuelven (sin plt.show) y se guardan si hay ruta."""

    def test_plots_return_figures_and_save(self):
        rng = np.random.default_rng(4)
        y = (rng.random(500) < 0.25).astype(int)
        p = np.clip(0.25 + 0.4 * (y - 0.25) + rng.normal(0, 0.15, 500), 0.01, 0.99)
        points = ev.operating_points(y, p)
        table = ev.cause_metrics(np.where(y == 1, "Delay_NAS", "OnTime"), np.column_stack(
            [np.zeros(500), np.zeros(500), p, np.zeros(500), 1 - p]), CLASSES)
        with tempfile.TemporaryDirectory() as tmp:
            figures = [
                ev.plot_pr_curve(y, p, points, save_path=Path(tmp) / "pr.png"),
                ev.plot_reliability({"modelo": ev.reliability_table(y, p)}, save_path=Path(tmp) / "fiab.png"),
                ev.plot_per_class_auc_pr(table, save_path=Path(tmp) / "causa.png"),
                ev.plot_confusion_matrix(pd.DataFrame([[0.7, 0.3], [0.2, 0.8]], index=["a", "b"], columns=["a", "b"]),
                                         save_path=Path(tmp) / "cm.png"),
            ]
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["causa.png", "cm.png", "fiab.png", "pr.png"])
        import matplotlib.pyplot as plt
        for fig in figures:
            self.assertIsNotNone(fig.axes)
            plt.close(fig)


if __name__ == "__main__":
    unittest.main()
