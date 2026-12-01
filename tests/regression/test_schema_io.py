import tempfile
import unittest
from pathlib import Path

import numpy as np

from src.regression.io import load_all_splits, load_split_parquet, validate_and_extract
from src.regression.schema import DEFAULT_SCHEMA, RegressionSchema, forbidden_post_cutoff_for
from tests.regression.fakes import make_transformed_fe_df, make_transformed_minimal_df, write_parquet


class SchemaAndIOTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_transformed_minimal_parquet_loads_ready_to_model_x_and_separates_meta(self):
        df = make_transformed_minimal_df(n_rows=16)
        path = write_parquet(df, self.tmp_dir, "train.parquet")

        split = load_split_parquet(path)

        self.assertEqual(len(split.X), 16)
        self.assertEqual(len(split.y), 16)
        self.assertTrue(np.isfinite(split.X.to_numpy()).all())
        # Ninguna clave, etiqueta de clasificación ni metadato en texto entra en X
        for non_feat in ("ArrDelay", "delay_label", "FlightDate", "Origin", "Reporting_Airline"):
            self.assertNotIn(non_feat, split.X.columns)
        self.assertIn("delay_label", split.meta.columns)
        self.assertIn("dep_hour_local", split.meta.columns)
        self.assertIn("num__Distance", split.feature_names)
        self.assertIn("cat__Origin_ATL", split.feature_names)

    def test_new_transformed_fe_columns_enter_x_automatically(self):
        df = make_transformed_fe_df(n_rows=12)
        split = validate_and_extract(df)

        for col in (
            "num__recent_delay_median",
            "num__origin_hourly_departures",
            "num__headwind_component",
            "num__ceiling_ft_was_missing",
            "num__hour_sin",
        ):
            self.assertIn(col, split.X.columns)
        # Los metadatos crudos auxiliares se conservan en split.meta, no en X
        self.assertIn("recent_delay_median_raw", split.meta.columns)
        self.assertIn("faa_hub_size", split.meta.columns)
        self.assertNotIn("faa_hub_size", split.X.columns)

    def test_unencoded_text_or_unimputed_nulls_in_x_raise_value_error(self):
        df_text = make_transformed_minimal_df(n_rows=8)
        df_text["unencoded_weather_text"] = "BROKEN_CLOUDS"
        with self.assertRaisesRegex(ValueError, "codificadas|numéricas"):
            validate_and_extract(df_text)

        df_null = make_transformed_minimal_df(n_rows=8)
        df_null.loc[3, "num__vsby"] = np.nan
        with self.assertRaisesRegex(ValueError, "imputadas|nulos"):
            validate_and_extract(df_null)

    def test_post_cutoff_leakage_columns_and_encoded_prefixes_raise_value_error(self):
        for leaked_col, leaked_val in (
            ("DepDelay", 25.0),
            ("AirTime", 110.0),
            ("CarrierDelay", 18.0),
            ("Tail_Number", "N123AA"),
            ("Div1Airport", "CLT"),
            ("CancellationCode_A", 1.0),
        ):
            with self.subTest(leaked_col=leaked_col):
                df = make_transformed_minimal_df(n_rows=8)
                df[leaked_col] = leaked_val
                with self.assertRaisesRegex(ValueError, leaked_col):
                    validate_and_extract(df)

    def test_cancelled_flights_are_rejected_explicitly(self):
        df = make_transformed_minimal_df(n_rows=8)
        df["Cancelled"] = [0, 0, 1, 0, 0, 0, 0, 0]
        with self.assertRaisesRegex(ValueError, "cancelad"):
            validate_and_extract(df)

    def test_missing_or_null_target_raises_value_error(self):
        df_no_target = make_transformed_minimal_df(n_rows=6).drop(columns=["ArrDelay"])
        with self.assertRaisesRegex(ValueError, "ArrDelay"):
            validate_and_extract(df_no_target)

        df_null_target = make_transformed_minimal_df(n_rows=6)
        df_null_target.loc[2, "ArrDelay"] = np.nan
        with self.assertRaisesRegex(ValueError, "nulos"):
            validate_and_extract(df_null_target)

    def test_duplicate_flight_keys_raise_value_error(self):
        df = make_transformed_minimal_df(n_rows=6)
        df.loc[4, list(DEFAULT_SCHEMA.key_cols)] = df.loc[1, list(DEFAULT_SCHEMA.key_cols)].values
        with self.assertRaisesRegex(ValueError, "duplicad"):
            validate_and_extract(df)

    def test_explicit_allowed_features_whitelist_rejects_unlisted_column(self):
        df = make_transformed_minimal_df(n_rows=6)
        df["unexpected_col"] = 1.0
        schema = RegressionSchema(allowed_features=("num__Distance", "num__CRSElapsedTime"))
        with self.assertRaisesRegex(ValueError, "unexpected_col"):
            validate_and_extract(df, schema=schema)

    def test_airtime_target_is_permitted_if_schema_switches_target(self):
        forbidden_arr = forbidden_post_cutoff_for("ArrDelay")
        forbidden_air = forbidden_post_cutoff_for("AirTime")
        self.assertIn("AirTime", forbidden_arr)
        self.assertNotIn("ArrDelay", forbidden_arr)
        self.assertNotIn("AirTime", forbidden_air)
        self.assertIn("ArrDelay", forbidden_air)

    def test_load_all_splits_keeps_test_excluded_by_default_and_checks_schema_consistency(self):
        train_df = make_transformed_minimal_df(n_rows=10, seed=1)
        val_df = make_transformed_minimal_df(n_rows=6, seed=2)
        test_df = make_transformed_minimal_df(n_rows=6, seed=3)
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
