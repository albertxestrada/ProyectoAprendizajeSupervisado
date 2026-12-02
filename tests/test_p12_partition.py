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
        expected = {   # dos dias de pausa (D26)
            "corte_1": ("2024-03-29", "2024-04-01", "2024-04-30"),
            "corte_2": ("2024-06-28", "2024-07-01", "2024-07-31"),
            "corte_3": ("2024-09-28", "2024-10-01", "2024-10-31"),
            "corte_4": ("2024-12-29", "2025-01-01", "2025-01-31"),
            "final": ("2025-01-29", "2025-02-01", "2026-01-31"),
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
        self.assertEqual(train["FlightDate"].max(), pd.Timestamp("2024-03-29"))
        self.assertEqual((val["FlightDate"].min(), val["FlightDate"].max()),
                         (pd.Timestamp("2024-04-01"), pd.Timestamp("2024-04-30")))
        used = set(train["FlightDate"]) | set(val["FlightDate"])
        self.assertNotIn(pd.Timestamp("2024-03-30"), used)   # dias de pausa
        self.assertNotIn(pd.Timestamp("2024-03-31"), used)

    def test_final_model_and_test_never_touch(self):
        train, test = split_fold(self.df, "final")
        self.assertEqual(len(train), 364)                     # feb-2024 a 29-ene-2025 (2024 bisiesto)
        self.assertEqual(len(test), 365)
        self.assertLess(train["FlightDate"].max(),
                        test["FlightDate"].min() - pd.Timedelta(days=config.SPLIT_GAP_DAYS))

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
        df = pd.DataFrame({"FlightDate": ["2024-03-29 23:59", "2024-03-31 08:00", "2024-04-01 00:30"]})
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


class FrontierCheckTests(unittest.TestCase):
    """A09: la ultima etiqueta de train se conoce antes del primer corte evaluado."""

    # Folds explicitos con un dia de pausa: la prueba no depende de SPLIT_GAP_DAYS.
    FOLDS = pd.DataFrame([{"corte": "corte_1", "train_start": pd.Timestamp("2024-02-01"),
                           "train_end": pd.Timestamp("2024-03-30"), "eval_start": pd.Timestamp("2024-04-01"),
                           "eval_end": pd.Timestamp("2024-04-30"), "uso": "validacion"}])

    def _flights(self, last_delay_min):
        # train hasta el 30-mar-2024, pausa el 31, valida abril.
        rows = [
            # ultimo dia de train: sale 23:00 UTC, llega 02:00 del 31, con last_delay_min de retraso
            ("2024-03-30", "2024-03-30T23:00Z", "2024-03-31T02:00Z", last_delay_min),
            ("2024-03-15", "2024-03-15T12:00Z", "2024-03-15T14:00Z", 10.0),
            ("2024-03-30", "2024-03-30T20:00Z", "2024-03-30T22:00Z", None),   # cancelado: sin etiqueta
            # primer vuelo de validacion: sale 1-abr 06:00 UTC, corte a las 02:00
            ("2024-04-01", "2024-04-01T06:00Z", "2024-04-01T08:00Z", 0.0),
        ]
        frame = pd.DataFrame(rows, columns=["FlightDate", "CRSDep_utc", "CRSArr_utc", "ArrDelay"])
        frame["FlightDate"] = pd.to_datetime(frame["FlightDate"])
        for col in ("CRSDep_utc", "CRSArr_utc"):
            frame[col] = pd.to_datetime(frame[col], utc=True)
        frame["T_corte_utc"] = frame["CRSDep_utc"] - pd.Timedelta(hours=4)
        return frame

    def test_label_known_before_first_cutoff_passes(self):
        from auditorias.audit_p12 import frontier_check
        out = frontier_check(self._flights(60.0), self.FOLDS).set_index("corte")
        row = out.loc["corte_1"]
        self.assertTrue(row["cumple"])
        self.assertEqual(row["ultima_etiqueta_train_utc"], pd.Timestamp("2024-03-31T03:00Z"))
        self.assertEqual(row["primer_corte_evalua_utc"], pd.Timestamp("2024-04-01T02:00Z"))
        self.assertEqual((row["margen_h"], row["vuelos_que_cruzan"]), (23.0, 0))

    def test_late_label_crossing_the_frontier_fails(self):
        from auditorias.audit_p12 import frontier_check
        # 25 h de retraso: aterriza el 1-abr a las 03:00, despues del primer corte (02:00).
        row = frontier_check(self._flights(25 * 60.0), self.FOLDS).set_index("corte").loc["corte_1"]
        self.assertFalse(row["cumple"])
        self.assertEqual((row["margen_h"], row["vuelos_que_cruzan"]), (-1.0, 1))


if __name__ == "__main__":
    unittest.main()
