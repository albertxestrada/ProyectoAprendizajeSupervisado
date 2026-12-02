"""C7 (D21): ventanas y probabilidades fuera de pliegue de src/oof.py, con vuelos construidos a mano (B7)."""
import unittest

import numpy as np
import pandas as pd

from config import FLIGHT_KEY, SPLIT_GAP_DAYS
from src.oof import check_window, oof_probabilities, oof_windows
from src.preprocessing import temporal_folds

CLASSES = ["Delay_Carrier", "Delay_LateAircraft", "Delay_NAS", "Delay_Weather", "OnTime"]


def _flights(start="2024-02-01", end="2025-01-31", per_day=2):
    days = pd.date_range(start, end, freq="D").repeat(per_day)
    n = len(days)
    return pd.DataFrame({
        "Reporting_Airline": "AA", "Flight_Number_Reporting_Airline": np.arange(n), "FlightDate": days,
        "OriginAirportID": 10397,
    })


class WindowTests(unittest.TestCase):
    def test_ten_months_from_april_2024_to_january_2025(self):
        w = oof_windows()
        self.assertEqual(list(w["mes"]), [str(p) for p in pd.period_range("2024-04", "2025-01", freq="M")])
        self.assertEqual(len(w), 10)

    def test_official_months_use_the_window_of_their_cut(self):
        w = oof_windows().set_index("mes")
        folds = temporal_folds().query("uso == 'validacion'")
        for f in folds.itertuples():
            month = str(f.eval_start.to_period("M"))
            with self.subTest(corte=f.corte):
                self.assertTrue(w.loc[month, "corte_oficial"])
                self.assertEqual(w.loc[month, "train_end"], f.train_end)
                self.assertEqual(w.loc[month, "eval_start"], f.eval_start)
                self.assertEqual(w.loc[month, "eval_end"], f.eval_end)
        self.assertEqual(int(w["corte_oficial"].sum()), 4)

    def test_training_grows_and_always_leaves_the_pause_days(self):
        w = oof_windows()
        self.assertTrue(w["train_end"].is_monotonic_increasing)
        self.assertTrue(((w["eval_start"] - w["train_end"]).dt.days == SPLIT_GAP_DAYS + 1).all())   # SPLIT_GAP_DAYS dias de pausa entre los dos
        self.assertTrue((w["train_start"] == pd.Timestamp("2024-02-01")).all())


class CheckWindowTests(unittest.TestCase):
    def test_accepts_a_valid_window(self):
        check_window(pd.Series(pd.date_range("2024-02-01", "2024-03-29")), pd.Series(pd.date_range("2024-04-01", "2024-04-30")),
                     pd.Timestamp("2024-03-29"), pd.Timestamp("2024-04-01"))

    def test_rejects_training_that_reaches_the_pause_or_the_future(self):
        evaluation = pd.Series(pd.date_range("2024-04-01", "2024-04-30"))
        with self.assertRaises(AssertionError):    # entrena hasta el 31-mar: sin dia de pausa
            check_window(pd.Series(pd.date_range("2024-02-01", "2024-03-31")), evaluation,
                         pd.Timestamp("2024-03-31"), pd.Timestamp("2024-04-01"))
        with self.assertRaises(AssertionError):    # entrena con abril
            check_window(pd.Series(pd.date_range("2024-02-01", "2024-04-10")), evaluation,
                         pd.Timestamp("2024-03-30"), pd.Timestamp("2024-04-01"))
        with self.assertRaises(AssertionError):    # evalua antes de su mes
            check_window(pd.Series(pd.date_range("2024-02-01", "2024-03-30")), pd.Series(pd.date_range("2024-03-15", "2024-04-30")),
                         pd.Timestamp("2024-03-30"), pd.Timestamp("2024-04-01"))


class OofProbabilitiesTests(unittest.TestCase):
    def setUp(self):
        self.frame = _flights()
        self.calls = []

        def fit_predict(train, evaluation):
            self.calls.append((train["FlightDate"].min(), train["FlightDate"].max(),
                               evaluation["FlightDate"].min(), evaluation["FlightDate"].max()))
            proba = np.full((len(evaluation), len(CLASSES)), 0.1)
            proba[:, 4] = 0.6          # OnTime
            return proba

        self.result = oof_probabilities(self.frame, fit_predict, CLASSES)

    def test_each_month_is_predicted_by_a_model_trained_only_on_the_past(self):
        self.assertEqual(len(self.calls), 10)
        for train_min, train_max, eval_min, eval_max in self.calls:
            self.assertEqual(train_min, pd.Timestamp("2024-02-01"))
            self.assertGreater((eval_min - train_max).days, 1)
            self.assertLess(train_max, eval_min)

    def test_covers_april_to_january_without_february_and_march(self):
        dates = self.result["FlightDate"]
        self.assertEqual(dates.min(), pd.Timestamp("2024-04-01"))
        self.assertEqual(dates.max(), pd.Timestamp("2025-01-31"))
        expected = int(self.frame["FlightDate"].between("2024-04-01", "2025-01-31").sum())
        self.assertEqual(len(self.result), expected)
        self.assertFalse(self.result.duplicated(FLIGHT_KEY).any())

    def test_columns_and_p_delay(self):
        self.assertEqual(list(self.result.columns),
                         [*FLIGHT_KEY, *[f"p_{c}" for c in CLASSES], "p_delay", "oof_fold", "oof_month"])
        np.testing.assert_allclose(self.result["p_delay"], 0.4)
        np.testing.assert_allclose(self.result[[f"p_{c}" for c in CLASSES]].sum(axis=1), 1.0)
        self.assertEqual(self.result.loc[self.result["oof_month"] == "2024-04", "oof_fold"].iloc[0], "2024-03")

    def test_wrong_shape_from_fit_predict_fails(self):
        with self.assertRaises(ValueError):
            oof_probabilities(self.frame, lambda t, e: np.zeros((len(e), 3)), CLASSES)

    def test_a_month_without_past_cannot_be_predicted(self):
        late = _flights(start="2024-04-01", end="2025-01-31")      # sin febrero ni marzo: abril no tiene pasado con que entrenar
        with self.assertRaises(AssertionError):
            oof_probabilities(late, lambda t, e: np.full((len(e), 5), 0.2), CLASSES)


if __name__ == "__main__":
    unittest.main()
