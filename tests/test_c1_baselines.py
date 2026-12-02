"""C1: la regla de un umbral con probabilidades (src/baselines.py), con datos construidos a mano (B7)."""
import unittest

import numpy as np
import pandas as pd

from src.baselines import ThresholdRuleClassifier


def _data():
    X = pd.DataFrame({"recent_delay_median": [20, 20, 20, 20, 5, 5, 5, 5, np.nan, np.nan]})
    y = np.array(["Delay_NAS", "Delay_NAS", "Delay_Carrier", "OnTime", "OnTime", "OnTime", "OnTime", "Delay_NAS",
                  "OnTime", "OnTime"])
    return X, y


class ThresholdRuleTests(unittest.TestCase):
    def test_probabilities_follow_the_rule_and_sum_to_one(self):
        X, y = _data()
        model = ThresholdRuleClassifier(smoothing=0.0).fit(X, y)
        proba = model.predict_proba(X)
        np.testing.assert_allclose(proba.sum(axis=1), 1.0)
        self.assertEqual(list(model.classes_), ["Delay_Carrier", "Delay_NAS", "OnTime"])
        on_time = proba[:, list(model.classes_).index("OnTime")]
        self.assertAlmostEqual(on_time[0], 1 - 3 / 4)       # regla cumplida: 3 de 4 retrasados
        self.assertAlmostEqual(on_time[4], 1 - 1 / 6)       # no cumplida (incluye los sin dato): 1 de 6
        self.assertAlmostEqual(on_time[8], on_time[4])      # NaN = regla no cumplida

    def test_delay_is_split_among_causes_by_training_frequency(self):
        X, y = _data()
        model = ThresholdRuleClassifier(smoothing=0.0).fit(X, y)
        proba = model.predict_proba(X)
        nas, carrier = list(model.classes_).index("Delay_NAS"), list(model.classes_).index("Delay_Carrier")
        self.assertAlmostEqual(proba[0, nas] / proba[0, carrier], 3.0)   # 3 NAS por 1 Carrier

    def test_ranks_flagged_flights_above_the_rest(self):
        from src.evaluation import classification_metrics, delay_probability
        X, y = _data()
        model = ThresholdRuleClassifier().fit(X, y)
        p = delay_probability(model.predict_proba(X), model.classes_)
        self.assertGreater(p[0], p[4])
        self.assertGreater(classification_metrics(y != "OnTime", p)["auc_pr"], (y != "OnTime").mean())

    def test_needs_ontime_in_training(self):
        with self.assertRaises(ValueError):
            ThresholdRuleClassifier().fit(pd.DataFrame({"recent_delay_median": [1, 2]}), np.array(["Delay_NAS", "Delay_NAS"]))


if __name__ == "__main__":
    unittest.main()
