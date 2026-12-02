import unittest
from unittest import mock

import pandas as pd

import config
from src import preprocessing
from src.preprocessing import cv_splits, split_fold, temporal_folds


def _days(start, end):
    return pd.DataFrame({"FlightDate": pd.date_range(start, end, freq="D")})


class TemporalFoldsTests(unittest.TestCase):
    """B7/P12: la prueba de particion usa las fechas de config.py."""

    def test_dates_follow_the_plan(self):
        f = temporal_folds().set_index("corte")
        self.assertEqual(list(f.index), ["corte_1", "corte_2", "corte_3", "corte_4", "final"])
        expected = {
            "corte_1": ("2024-03-30", "2024-04-01", "2024-04-30"),
            "corte_2": ("2024-06-29", "2024-07-01", "2024-07-31"),
            "corte_3": ("2024-09-29", "2024-10-01", "2024-10-31"),
            "corte_4": ("2024-12-30", "2025-01-01", "2025-01-31"),
            "final": ("2025-01-30", "2025-02-01", "2026-01-31"),
        }
        for corte, (train_end, eval_start, eval_end) in expected.items():
            with self.subTest(corte=corte):
                row = f.loc[corte]
                self.assertEqual(row["train_start"], pd.Timestamp(config.TRAIN_START))
                self.assertEqual(row["train_end"], pd.Timestamp(train_end))
                self.assertEqual(row["eval_start"], pd.Timestamp(eval_start))
                self.assertEqual(row["eval_end"], pd.Timestamp(eval_end))

    def test_one_gap_day_before_each_evaluation(self):
        for _, row in temporal_folds().iterrows():
            with self.subTest(corte=row["corte"]):
                self.assertEqual((row["eval_start"] - row["train_end"]).days, config.SPLIT_GAP_DAYS + 1)

    def test_overlapping_configuration_fails(self):
        with mock.patch.object(preprocessing, "FINAL_TRAIN_END", "2025-01-31"):
            with self.assertRaisesRegex(ValueError, "pausa antes del test"):
                temporal_folds()
        with mock.patch.object(preprocessing, "TEST_START", "2025-01-15"):
            with self.assertRaisesRegex(ValueError, "test empieza antes"):
                temporal_folds()


class SplitFoldTests(unittest.TestCase):
    def setUp(self):
        self.df = _days("2024-02-01", "2026-01-31")

    def test_boundaries_and_gap_days(self):
        train, val = split_fold(self.df, "corte_1")
        self.assertEqual(train["FlightDate"].min(), pd.Timestamp("2024-02-01"))
        self.assertEqual(train["FlightDate"].max(), pd.Timestamp("2024-03-30"))
        self.assertEqual((val["FlightDate"].min(), val["FlightDate"].max()),
                         (pd.Timestamp("2024-04-01"), pd.Timestamp("2024-04-30")))
        used = set(train["FlightDate"]) | set(val["FlightDate"])
        self.assertNotIn(pd.Timestamp("2024-03-31"), used)   # dia de pausa

    def test_final_model_and_test_never_touch(self):
        train, test = split_fold(self.df, "final")
        self.assertEqual(len(train), 365)                     # feb-2024 a 30-ene-2025 (2024 bisiesto)
        self.assertEqual(len(test), 365)
        self.assertLess(train["FlightDate"].max(), test["FlightDate"].min() - pd.Timedelta(days=1))

    def test_validation_never_sees_the_test_period(self):
        test_start = pd.Timestamp(config.TEST_START)
        for corte in ("corte_1", "corte_2", "corte_3", "corte_4"):
            train, val = split_fold(self.df, corte)
            with self.subTest(corte=corte):
                self.assertLess(train["FlightDate"].max(), test_start)
                self.assertLess(val["FlightDate"].max(), test_start)

    def test_unknown_fold_fails(self):
        with self.assertRaises(ValueError):
            split_fold(self.df, "corte_9")

    def test_local_flight_date_with_time_is_split_by_day(self):
        df = pd.DataFrame({"FlightDate": ["2024-03-30 23:59", "2024-03-31 08:00", "2024-04-01 00:30"]})
        train, val = split_fold(df, "corte_1")
        self.assertEqual((len(train), len(val)), (1, 1))


class CvSplitsTests(unittest.TestCase):
    def test_positional_indices_for_sklearn(self):
        dates = _days("2024-02-01", "2026-01-31")["FlightDate"].sample(frac=1, random_state=0)
        splits = cv_splits(dates)
        self.assertEqual(len(splits), 4)
        d = dates.reset_index(drop=True)
        test_start = pd.Timestamp(config.TEST_START)
        for train_idx, val_idx in splits:
            self.assertTrue(set(train_idx).isdisjoint(val_idx))
            self.assertLess(d.iloc[train_idx].max(), d.iloc[val_idx].min())
            self.assertLess(d.iloc[val_idx].max(), test_start)
        sizes = [len(t) for t, _ in splits]
        self.assertEqual(sizes, sorted(sizes))                # los cortes crecen


if __name__ == "__main__":
    unittest.main()
