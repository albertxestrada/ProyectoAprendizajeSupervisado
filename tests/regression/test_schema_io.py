import tempfile
import unittest
from pathlib import Path

import numpy as np
from sklearn.linear_model import Ridge

from config import FEATURES_ALLOWED, SPLITS_DIR
from src.regression.io import (
    list_split_parquets,
    load_all_splits,
    load_frozen_split,
    load_split_parquet,
    sample_month_stratified,
    validate_and_extract,
)
from src.regression.pipeline import build_regressor
from src.regression.schema import (
    DEFAULT_ALLOWED_FEATURES,
    DEFAULT_KEY_COLS,
    DEFAULT_SCHEMA,
    RegressionSchema,
    forbidden_post_cutoff_for,
)
from tests.regression.fakes import make_frozen_parquet_df, write_parquet


class SchemaAndIOTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_frozen_parquet_contract_preserves_109_features_and_separates_keys_and_meta(self):
        df = make_frozen_parquet_df(n_rows=18)
        path = write_parquet(df, self.tmp_dir, "train_2024-03.parquet")

        split = load_split_parquet(path)

        self.assertEqual(len(split.X), 18)
        self.assertEqual(len(split.y), 18)
        self.assertEqual(tuple(split.X.columns), DEFAULT_ALLOWED_FEATURES)
        self.assertEqual(len(split.X.columns), len(FEATURES_ALLOWED))
        self.assertEqual(tuple(split.keys.columns), DEFAULT_KEY_COLS)
        # Ninguna etiqueta ni marca UTC entra en X
        for non_feat in ("ArrDelay", "delay_label", "binary_delay", "FlightDate", "CRSDep_utc", "T_corte_utc"):
            self.assertNotIn(non_feat, split.X.columns)
        # Metadatos y proyecciones crudas para R1/R4 disponibles en split.meta
        for meta_col in ("delay_label", "CRSDep_utc", "Origin", "faa_size_origin", "recent_delay_median"):
            self.assertIn(meta_col, split.meta.columns)
        # Los dtypes float32 se preservan sin inflarse a float64
        self.assertEqual(split.X["Distance"].dtype, np.float32)

    def test_missing_allowed_feature_or_unknown_column_raises_value_error(self):
        df_missing = make_frozen_parquet_df(n_rows=10).drop(columns=["recent_delay_median"])
        with self.assertRaisesRegex(ValueError, "recent_delay_median"):
            validate_and_extract(df_missing)

        df_extra = make_frozen_parquet_df(n_rows=10)
        df_extra["unexpected_col"] = 1.0
        with self.assertRaisesRegex(ValueError, "unexpected_col"):
            validate_and_extract(df_extra)

    def test_unexpected_text_in_numeric_feature_or_infinite_values_raise_value_error(self):
        df_text = make_frozen_parquet_df(n_rows=8)
        df_text["Distance"] = "MIL_MILLAS"
        with self.assertRaisesRegex(ValueError, "Distance"):
            validate_and_extract(df_text)

        df_inf = make_frozen_parquet_df(n_rows=8)
        df_inf.loc[2, "Distance"] = np.inf
        with self.assertRaisesRegex(ValueError, "infinit"):
            validate_and_extract(df_inf)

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
                df = make_frozen_parquet_df(n_rows=8)
                df[leaked_col] = leaked_val
                with self.assertRaisesRegex(ValueError, leaked_col):
                    validate_and_extract(df)

    def test_cancelled_or_diverted_flights_are_rejected_explicitly(self):
        df_canc = make_frozen_parquet_df(n_rows=8)
        df_canc["Cancelled"] = [0, 0, 1, 0, 0, 0, 0, 0]
        with self.assertRaisesRegex(ValueError, "cancelad"):
            validate_and_extract(df_canc)

        df_div = make_frozen_parquet_df(n_rows=8)
        df_div["Diverted"] = [0, 1, 0, 0, 0, 0, 0, 0]
        with self.assertRaisesRegex(ValueError, "desviad"):
            validate_and_extract(df_div)

    def test_missing_or_null_target_and_duplicate_keys_raise_value_error(self):
        df_no_target = make_frozen_parquet_df(n_rows=6).drop(columns=["ArrDelay"])
        with self.assertRaisesRegex(ValueError, "ArrDelay"):
            validate_and_extract(df_no_target)

        df_null_target = make_frozen_parquet_df(n_rows=6)
        df_null_target.loc[2, "ArrDelay"] = np.nan
        with self.assertRaisesRegex(ValueError, "nulos"):
            validate_and_extract(df_null_target)

        df_dup = make_frozen_parquet_df(n_rows=6)
        df_dup.loc[4, list(DEFAULT_SCHEMA.key_cols)] = df_dup.loc[1, list(DEFAULT_SCHEMA.key_cols)].values
        with self.assertRaisesRegex(ValueError, "duplicad"):
            validate_and_extract(df_dup)

    def test_airtime_target_is_permitted_if_schema_switches_target(self):
        forbidden_arr = forbidden_post_cutoff_for("ArrDelay")
        forbidden_air = forbidden_post_cutoff_for("AirTime")
        self.assertIn("AirTime", forbidden_arr)
        self.assertNotIn("ArrDelay", forbidden_arr)
        self.assertNotIn("AirTime", forbidden_air)
        self.assertIn("ArrDelay", forbidden_air)

    def test_monthly_batches_loader_filters_dates_samples_stratified_and_excludes_test(self):
        m1 = make_frozen_parquet_df(n_rows=20, seed=1, start_date="2024-02-01")
        m2 = make_frozen_parquet_df(n_rows=20, seed=2, start_date="2024-03-01")
        t1 = make_frozen_parquet_df(n_rows=14, seed=3, start_date="2025-02-01")
        write_parquet(m1, self.tmp_dir, "train_2024-02.parquet")
        write_parquet(m2, self.tmp_dir, "train_2024-03.parquet")
        write_parquet(t1, self.tmp_dir, "test_2025-02.parquet")

        self.assertEqual(len(list_split_parquets(self.tmp_dir, "train")), 2)
        self.assertEqual(len(list_split_parquets(self.tmp_dir, "train", start="2024-03")), 1)

        sampled = sample_month_stratified(m1, max_rows=10, seed=42)
        self.assertEqual(len(sampled), 10)

        dev_only = load_all_splits(self.tmp_dir, max_rows_per_month=8)
        self.assertEqual(set(dev_only.keys()), {"train"})
        self.assertEqual(len(dev_only["train"].X), 16)

        with_test = load_all_splits(self.tmp_dir, include_test=True, max_rows_per_month=8)
        self.assertEqual(set(with_test.keys()), {"train", "test"})
        self.assertEqual(len(with_test["test"].X), 8)

    @unittest.skipUnless(
        (SPLITS_DIR / "desarrollo_2024-03.parquet").is_file()
        or (SPLITS_DIR / "train_2024-03.parquet").is_file(),
        "Parquets congelados de P14 no montados localmente (`python -m src.data mount curated`).",
    )
    def test_real_mounted_curated_parquet_smoke_end_to_end_with_p13_preprocessor(self):
        split = load_frozen_split(
            SPLITS_DIR,
            split="desarrollo",
            start="2024-03",
            end="2024-03",
            max_rows_per_month=400,
            drop_quarantine=True,
            seed=42,
        )
        self.assertEqual(len(split.X), 400)
        self.assertEqual(tuple(split.X.columns), DEFAULT_ALLOWED_FEATURES)
        model = build_regressor(Ridge(alpha=1.0), scale=True)
        model.fit(split.X.iloc[:300], split.y.iloc[:300])
        preds = model.predict(split.X.iloc[300:])
        self.assertEqual(preds.shape, (100,))
        self.assertTrue(np.isfinite(preds).all())

    def test_isolate_quarantine_and_desarrollo_prefix_resolution(self):
        from src.regression.io import isolate_quarantine_rows

        df = make_frozen_parquet_df(n_rows=16, seed=7, start_date="2024-02-01")
        df.loc[3, "ArrDelay"] = np.nan
        df.loc[5, "CRSArr_utc"] = df.loc[5, "CRSDep_utc"] + np.timedelta64(22, "h")
        clean_df, quar_df, counts = isolate_quarantine_rows(df)
        self.assertEqual(counts["rows_quarantined"], 3)
        self.assertEqual(len(clean_df), 13)
        self.assertEqual(len(quar_df), 3)

        write_parquet(make_frozen_parquet_df(n_rows=12, seed=8, start_date="2024-02-01"), self.tmp_dir, "desarrollo_2024-02.parquet")
        self.assertEqual(len(list_split_parquets(self.tmp_dir, "desarrollo")), 1)
        self.assertEqual(len(list_split_parquets(self.tmp_dir, "train")), 1)
        loaded = load_frozen_split(self.tmp_dir, split="desarrollo", drop_quarantine=True)
        self.assertEqual(len(loaded.X), 11)

    def test_d22_flight_key_with_origin_airport_id_and_without_label_quarantine(self):
        from config import FLIGHT_KEY

        df_d22 = make_frozen_parquet_df(n_rows=10, seed=11, start_date="2024-04-01").drop(
            columns=["label_quarantine"]
        )
        df_d22["OriginAirportID"] = 10397
        df_d22["DestAirportID"] = 11298
        extracted = validate_and_extract(df_d22)
        self.assertEqual(tuple(extracted.keys.columns), tuple(FLIGHT_KEY))
        self.assertEqual(tuple(extracted.X.columns), DEFAULT_ALLOWED_FEATURES)


if __name__ == "__main__":
    unittest.main()
