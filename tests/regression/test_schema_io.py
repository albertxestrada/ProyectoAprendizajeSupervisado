import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from src.regression.io import load_all_splits, load_split_parquet, validate_and_extract
from src.regression.schema import DEFAULT_SCHEMA, RegressionSchema, forbidden_post_cutoff_for
from tests.regression.fakes import make_clean_fe_df, make_clean_minimal_df, write_parquet


class SchemaAndIOTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_minimal_clean_parquet_loads_without_fe_columns(self):
        df = make_clean_minimal_df(n_rows=16)
        path = write_parquet(df, self.tmp_dir, "train.parquet")

        split = load_split_parquet(path)

        self.assertEqual(len(split.X), 16)
        self.assertEqual(len(split.y), 16)
        self.assertEqual(split.y.dtype, np.dtype("float64"))
        # La etiqueta de clasificación ni el target ni la fecha entran como predictoras X
        self.assertNotIn("ArrDelay", split.X.columns)
        self.assertNotIn("delay_label", split.X.columns)
        self.assertNotIn("FlightDate", split.X.columns)
        self.assertIn("delay_label", split.ignored_columns)
        # Las columnas limpias presentes sí se clasifican por familia
        self.assertIn("Distance", split.active_numeric)
        self.assertIn("skyc1", split.active_ordinal)
        self.assertIn("Reporting_Airline", split.active_categorical)
        # Las columnas de FE aún ausentes quedan registradas como opcionales faltantes
        self.assertIn("recent_delay_median", split.missing_optional)

    def test_fe_columns_are_automatically_incorporated_when_present(self):
        df = make_clean_fe_df(n_rows=12)
        split = validate_and_extract(df)

        for col in (
            "recent_delay_median",
            "recent_delay_rate15",
            "origin_hourly_departures",
            "headwind_component",
            "ceiling_ft",
            "hour_sin",
        ):
            self.assertIn(col, split.active_numeric)
            self.assertIn(col, split.X.columns)
        self.assertIn("faa_hub_size", split.active_categorical)
        self.assertNotIn("recent_delay_median", split.missing_optional)

    def test_post_cutoff_leakage_columns_raise_value_error(self):
        for leaked_col, leaked_val in (
            ("DepDelay", 25.0),
            ("AirTime", 110.0),
            ("CarrierDelay", 18.0),
            ("Tail_Number", "N123AA"),
            ("Div1Airport", "CLT"),
        ):
            with self.subTest(leaked_col=leaked_col):
                df = make_clean_minimal_df(n_rows=8)
                df[leaked_col] = leaked_val
                with self.assertRaisesRegex(ValueError, leaked_col):
                    validate_and_extract(df)

    def test_cancelled_flights_are_rejected_explicitly(self):
        df = make_clean_minimal_df(n_rows=8)
        df["Cancelled"] = [0, 0, 1, 0, 0, 0, 0, 0]
        with self.assertRaisesRegex(ValueError, "cancelad"):
            validate_and_extract(df)

    def test_missing_or_null_target_raises_value_error(self):
        df_no_target = make_clean_minimal_df(n_rows=6).drop(columns=["ArrDelay"])
        with self.assertRaisesRegex(ValueError, "ArrDelay"):
            validate_and_extract(df_no_target)

        df_null_target = make_clean_minimal_df(n_rows=6)
        df_null_target.loc[2, "ArrDelay"] = np.nan
        with self.assertRaisesRegex(ValueError, "nulos"):
            validate_and_extract(df_null_target)

    def test_duplicate_flight_keys_raise_value_error(self):
        df = make_clean_minimal_df(n_rows=6)
        df.loc[4, list(DEFAULT_SCHEMA.key_cols)] = df.loc[1, list(DEFAULT_SCHEMA.key_cols)].values
        with self.assertRaisesRegex(ValueError, "duplicad"):
            validate_and_extract(df)

    def test_strict_unknown_mode_rejects_unlisted_columns(self):
        df = make_clean_minimal_df(n_rows=6)
        df["mystery_feature"] = 123.0
        strict_schema = RegressionSchema(allow_unknown_clean_cols=False, reject_unknown_cols=True)
        with self.assertRaisesRegex(ValueError, "mystery_feature"):
            validate_and_extract(df, schema=strict_schema)

    def test_airtime_target_is_permitted_if_schema_switches_target(self):
        forbidden_arr = forbidden_post_cutoff_for("ArrDelay")
        forbidden_air = forbidden_post_cutoff_for("AirTime")
        self.assertIn("AirTime", forbidden_arr)
        self.assertNotIn("ArrDelay", forbidden_arr)
        self.assertNotIn("AirTime", forbidden_air)
        self.assertIn("ArrDelay", forbidden_air)

    def test_load_all_splits_keeps_test_excluded_by_default_and_checks_schema_consistency(self):
        train_df = make_clean_minimal_df(n_rows=10, seed=1)
        val_df = make_clean_minimal_df(n_rows=6, seed=2)
        test_df = make_clean_minimal_df(n_rows=6, seed=3)
        write_parquet(train_df, self.tmp_dir, "train.parquet")
        write_parquet(val_df, self.tmp_dir, "val.parquet")
        write_parquet(test_df, self.tmp_dir, "test.parquet")

        dev_splits = load_all_splits(self.tmp_dir)
        self.assertEqual(set(dev_splits.keys()), {"train", "val"})
        self.assertEqual(list(dev_splits["train"].X.columns), list(dev_splits["val"].X.columns))

        all_splits = load_all_splits(self.tmp_dir, include_test=True)
        self.assertEqual(set(all_splits.keys()), {"train", "val", "test"})


if __name__ == "__main__":
    unittest.main()
