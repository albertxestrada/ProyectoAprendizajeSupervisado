import unittest

import numpy as np
import pandas as pd

from src.error_analysis import classification_by_group, day_part, error_category, regression_by_group, season


class GroupMetricsTests(unittest.TestCase):
    def test_classification_delta_is_group_minus_rest(self):
        y = np.array([0, 1] * 4)
        p = np.array([0.1, 0.9, 0.2, 0.8, 0.9, 0.1, 0.8, 0.2])    # grupo a perfecto, grupo b al revés
        g = ["a"] * 4 + ["b"] * 4
        out = classification_by_group(y, p, g, threshold=0.5, min_n=1).set_index("grupo")
        self.assertAlmostEqual(out.loc["a", "roc_auc"], 1.0)
        self.assertAlmostEqual(out.loc["b", "delta_roc_auc"], -1.0)
        self.assertTrue(out.loc["b", "peor_que_resto_roc"])
        self.assertAlmostEqual(out.loc["a", "recall_umbral"], 1.0)

    def test_regression_small_groups_are_skipped(self):
        out = regression_by_group([0, 0, 0, 10], [0, 0, 0, 0], ["a", "a", "a", "b"], min_n=2)
        self.assertEqual(out["grupo"].tolist(), ["a"])
        self.assertAlmostEqual(out.loc[0, "delta_rmse"], -10.0)


class LabelTests(unittest.TestCase):
    def test_season_and_day_part(self):
        self.assertEqual(season(pd.Series(["2025-01-15", "2025-07-01"])).tolist(), ["invierno", "verano"])
        self.assertEqual(day_part(pd.Series([0, 6, 12, 23])).tolist(), ["madrugada", "mañana", "tarde", "noche"])

    def test_weather_flag_wins_over_cause(self):
        row = pd.Series({"delay_label": "Delay_Carrier", "wx_snow_metar_dest": 1})
        self.assertEqual(error_category(row), "clima extremo")
        self.assertEqual(error_category(pd.Series({"delay_label": "Delay_NAS"})), "sistema de tráfico (NAS)")


if __name__ == "__main__":
    unittest.main()
