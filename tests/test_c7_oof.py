"""C7 (D21): ventanas y probabilidades fuera de pliegue de src/oof.py, con vuelos construidos a mano (B7)."""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from config import FLIGHT_KEY, SPLIT_GAP_DAYS
from src.oof import (DELIVERY_PATH, OofValidationError, check_window, load_best_params, oof_probabilities, oof_run,
                     oof_windows, save_best_params, validate_oof, write_oof)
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


def _proba(train, evaluation):
    proba = np.full((len(evaluation), len(CLASSES)), 0.1)
    proba[:, 4] = 0.6          # OnTime
    return proba


def _counts(frame):
    return frame[frame["FlightDate"].between("2024-04-01", "2025-01-31")]["FlightDate"].dt.to_period("M").astype(str).value_counts().to_dict()


class ValidateOofTests(unittest.TestCase):
    def setUp(self):
        self.frame = _flights()
        self.oof, self.windows = oof_run(self.frame, _proba, CLASSES)

    def check(self, oof, **kwargs):
        return validate_oof(oof, classes=CLASSES, windows=kwargs.pop("windows", self.windows), raise_on_error=False, **kwargs)

    def assertFails(self, oof, text, **kwargs):
        report = self.check(oof, **kwargs)
        self.assertFalse(report["ok"])
        self.assertTrue(any(text in f for f in report["failures"]), report["failures"])

    def test_a_valid_result_passes_with_real_counts(self):
        report = self.check(self.oof, expected_counts=_counts(self.frame))
        self.assertTrue(report["ok"], report["failures"])
        self.assertEqual(sum(report["rows_per_month"].values()), len(self.oof))

    def test_duplicated_or_null_keys(self):
        self.assertFails(pd.concat([self.oof, self.oof.iloc[:1]], ignore_index=True), "repetidos")
        broken = self.oof.copy()
        broken.loc[0, "Flight_Number_Reporting_Airline"] = np.nan
        self.assertFails(broken, "nulos")

    def test_wrong_set_of_classes(self):
        self.assertFails(self.oof.assign(p_Delay_Security=0.0), "clases de mas")
        self.assertFails(self.oof.drop(columns="p_Delay_NAS"), "faltan columnas")

    def test_probabilities_must_be_finite_in_range_and_sum_one(self):
        nan = self.oof.copy(); nan.loc[3, "p_Delay_NAS"] = np.nan
        self.assertFails(nan, "no finitas")
        out = self.oof.copy(); out.loc[3, "p_Delay_NAS"] = 1.5
        self.assertFails(out, "fuera de [0, 1]")
        off = self.oof.copy(); off["p_OnTime"] = 0.5
        self.assertFails(off, "no suman 1")

    def test_p_delay_must_be_one_minus_p_ontime(self):
        self.assertFails(self.oof.assign(p_delay=0.9), "p_delay no es 1 - p_OnTime")

    def test_months_february_march_and_missing_months(self):
        self.assertFails(self.oof[self.oof["oof_month"] != "2024-07"], "meses sin filas")
        feb = self.oof.iloc[:1].copy(); feb["oof_month"] = "2024-02"; feb["FlightDate"] = pd.Timestamp("2024-02-10")
        feb["Flight_Number_Reporting_Airline"] = -1
        self.assertFails(pd.concat([self.oof, feb], ignore_index=True), "no deben tener probabilidades")

    def test_flight_outside_its_month_or_fold(self):
        moved = self.oof.copy(); moved.loc[0, "FlightDate"] = pd.Timestamp("2024-09-01")
        self.assertFails(moved, "fuera de su oof_month")
        self.assertFails(self.oof.assign(oof_fold="2024-03"), "oof_fold distinto")

    def test_real_counts_per_month_must_match(self):
        counts = _counts(self.frame); counts["2024-05"] += 1
        self.assertFails(self.oof, "2024-05", expected_counts=counts)

    def test_windows_must_start_at_train_start_and_keep_the_pause(self):
        late = self.windows.copy(); late.loc[0, "train_start"] = pd.Timestamp("2024-03-01")
        self.assertFails(self.oof, "no en 2024-02-01", windows=late)
        close = self.windows.copy(); close.loc[2, "train_end"] = close.loc[2, "eval_start"] - pd.Timedelta(days=SPLIT_GAP_DAYS)
        self.assertFails(self.oof, "no queda la pausa", windows=close)

    def test_raises_with_every_failure_listed(self):
        broken = self.oof.assign(p_delay=0.9, oof_fold="2024-03")
        with self.assertRaises(OofValidationError) as ctx:
            validate_oof(broken, classes=CLASSES)
        self.assertIn("p_delay", str(ctx.exception))
        self.assertIn("oof_fold", str(ctx.exception))


class ResumeTests(unittest.TestCase):
    def setUp(self):
        self.frame = _flights()
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "ckpt"
        self.trained = []

    def tearDown(self):
        self.tmp.cleanup()

    def fit(self, train, evaluation):
        self.trained.append(evaluation["FlightDate"].min().strftime("%Y-%m"))
        return _proba(train, evaluation)

    def test_windows_metadata(self):
        _, windows = oof_run(self.frame, self.fit, CLASSES)
        self.assertEqual(list(windows["mes"]), list(oof_windows()["mes"]))
        self.assertTrue((windows["n_train"] > 0).all())
        self.assertEqual(int(windows["n_eval"].sum()), len(self.frame[self.frame["FlightDate"] >= "2024-04-01"]))
        self.assertFalse(windows["resumed"].any())

    def test_resume_skips_finished_months_and_gives_the_same_result(self):
        fp = {"params": {"a": 1}, "seed": 42}
        calls = {"n": 0}

        def fails_on_july(train, evaluation):
            if evaluation["FlightDate"].min().strftime("%Y-%m") == "2024-07":
                raise RuntimeError("memoria agotada")
            calls["n"] += 1
            return _proba(train, evaluation)

        with self.assertRaises(RuntimeError):
            oof_run(self.frame, fails_on_july, CLASSES, checkpoint_dir=self.dir, fingerprint=fp)
        self.assertEqual(sorted(p.name for p in self.dir.glob("oof_*.parquet")), ["oof_2024-04.parquet", "oof_2024-05.parquet", "oof_2024-06.parquet"])
        result, windows = oof_run(self.frame, self.fit, CLASSES, checkpoint_dir=self.dir, fingerprint=fp)
        self.assertEqual(self.trained, [f"2024-{m:02d}" for m in range(7, 13)] + ["2025-01"])
        self.assertEqual(list(windows["resumed"]), [True] * 3 + [False] * 7)
        reference = oof_probabilities(self.frame, _proba, CLASSES)
        pd.testing.assert_frame_equal(result, reference)
        self.assertTrue(validate_oof(result, classes=CLASSES, windows=windows)["ok"])

    def test_other_parameters_or_seed_cannot_mix_with_a_previous_run(self):
        oof_run(self.frame, self.fit, CLASSES, checkpoint_dir=self.dir, fingerprint={"params": {"a": 1}, "seed": 42})
        with self.assertRaisesRegex(ValueError, "otra huella"):
            oof_run(self.frame, self.fit, CLASSES, checkpoint_dir=self.dir, fingerprint={"params": {"a": 2}, "seed": 42})
        with self.assertRaisesRegex(ValueError, "otra huella"):
            oof_run(self.frame, self.fit, CLASSES, checkpoint_dir=self.dir, fingerprint={"params": {"a": 1}, "seed": 7})

    def test_a_sample_cannot_resume_a_full_run(self):
        oof_run(self.frame, self.fit, CLASSES, checkpoint_dir=self.dir, fingerprint={"seed": 42})
        with self.assertRaisesRegex(ValueError, "otra huella"):
            oof_run(self.frame.iloc[::2], self.fit, CLASSES, checkpoint_dir=self.dir, fingerprint={"seed": 42})


class WriteOofTests(unittest.TestCase):
    def setUp(self):
        self.frame = _flights()
        self.oof, self.windows = oof_run(self.frame, _proba, CLASSES)
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "oof_probs.parquet"

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, **kwargs):
        args = dict(oof=self.oof, path=self.path, windows=self.windows, best_params={"num_leaves": 31}, seed=42, classes=CLASSES)
        args.update(kwargs)
        return write_oof(**args)

    def test_writes_parquet_and_metadata(self):
        meta = self.write(expected_counts=_counts(self.frame))
        pd.testing.assert_frame_equal(pd.read_parquet(self.path), self.oof)
        saved = json.loads((Path(self.tmp.name) / "oof_probs.meta.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["best_params"], {"num_leaves": 31})
        self.assertEqual((saved["seed"], saved["is_sample"], saved["n_rows"]), (42, False, len(self.oof)))
        self.assertTrue(saved["full_coverage_checked"])
        self.assertEqual(len(saved["windows"]), 10)
        self.assertTrue(saved["validation"]["ok"])
        self.assertIn("pandas", saved["versions"])
        self.assertEqual(meta["n_rows"], saved["n_rows"])
        self.assertFalse(list(Path(self.tmp.name).glob("*.part")))

    def test_invalid_result_writes_nothing(self):
        with self.assertRaises(OofValidationError):
            self.write(oof=self.oof.assign(p_delay=0.9))
        self.assertEqual(list(Path(self.tmp.name).iterdir()), [])

    def test_a_sample_never_goes_to_the_delivery_path(self):
        with self.assertRaisesRegex(ValueError, "muestra"):
            self.write(path=DELIVERY_PATH, sample_per_month=1000)
        self.assertEqual(self.write(sample_per_month=1000)["is_sample"], True)     # a otra ruta si se puede


class BestParamsTests(unittest.TestCase):
    def test_roundtrip_and_missing_file_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c3_best_params.json"
            with self.assertRaisesRegex(FileNotFoundError, "C3"):
                load_best_params(path)
            save_best_params(path, {"num_leaves": 63}, seed=42, model="lightgbm")
            saved = load_best_params(path)
            self.assertEqual((saved["model"], saved["params"], saved["seed"]), ("lightgbm", {"num_leaves": 63}, 42))
            path.write_text("{}", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_best_params(path)


if __name__ == "__main__":
    unittest.main()
