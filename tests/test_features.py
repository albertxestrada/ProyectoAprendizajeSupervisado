import re
import unittest

import pandas as pd

from config import (BTS_PRE_CUTOFF_COLUMNS, FEATURE_AVAILABILITY, FEATURE_SIDES,
                    FEATURES_ALLOWED, FORBIDDEN_COLUMNS, FORECAST_FEATURES, FORECAST_SUFFIX, LEAKAGE_COLUMNS,
                    METAR_DERIVED)
from src.data.load import select_features, validate_features
from src.feature_engineering import CONGESTION_FEATURES, RECENT_DELAY_FEATURES

# Etiquetas, resultados del vuelo y claves: nunca en X (config.FORBIDDEN_COLUMNS, Playbook §5.3).
NEVER_IN_X = FORBIDDEN_COLUMNS


class FeatureAllowlistTests(unittest.TestCase):
    def test_allowed_columns_pass(self):
        frame = pd.DataFrame({
            "Origin": ["ATL"],
            "Distance": [500],
            "hour_sin": [0.5],
            "hour_congestion_origin": [12],
            "temperature_2m_previous_day1_dest": [21.0],
        })
        self.assertIs(validate_features(frame), frame)

    def test_labels_keys_and_post_cutoff_columns_fail(self):
        for column in sorted(NEVER_IN_X):
            with self.subTest(column=column):
                with self.assertRaises(ValueError):
                    validate_features(pd.DataFrame({column: [1]}))

    def test_allowlist_has_nothing_that_must_stay_out(self):
        self.assertEqual(FEATURES_ALLOWED & NEVER_IN_X, set())

    def test_every_variable_states_its_availability(self):
        for name, when in FEATURE_AVAILABILITY.items():
            with self.subTest(name=name):
                self.assertTrue(when.strip())

    def test_allowlist_covers_what_the_code_produces(self):
        """Si una funcion cambia un nombre y la lista no, esta prueba falla."""
        produced = set(CONGESTION_FEATURES) | set(RECENT_DELAY_FEATURES)
        produced |= {f"{v}{FORECAST_SUFFIX}_{s}" for v in FORECAST_FEATURES for s in FEATURE_SIDES}
        produced |= {f"{v}_metar_{s}" for v in METAR_DERIVED for s in FEATURE_SIDES}
        produced |= {"flight_bearing", "faa_size_dest", "hour_sin", "hour_cos", "dow_sin", "dow_cos",
                     "is_weekend", "month_sin", "month_cos", "is_holiday_window"}
        self.assertEqual(produced - FEATURES_ALLOWED, set())

    def test_origin_size_is_out_with_twenty_hubs(self):
        """D17: con los 20 hubs, el tamaño FAA del origen es constante."""
        self.assertNotIn("faa_size_origin", FEATURES_ALLOWED)
        self.assertIn("faa_size_dest", FEATURES_ALLOWED)

    def test_weather_group_replaces_the_raw_code(self):
        """D19: en X entra el grupo WMO, no el codigo crudo (que se queda en los Parquet para auditar)."""
        for side in FEATURE_SIDES:
            self.assertIn(f"weather_group{FORECAST_SUFFIX}_{side}", FEATURES_ALLOWED)
            self.assertNotIn(f"weather_code{FORECAST_SUFFIX}_{side}", FEATURES_ALLOWED)

    def test_new_metar_variables_are_in(self):
        """D20: techo presente, exceso de racha y fenomenos severos, en los dos lados."""
        for name in ("has_ceiling", "gust_excess", "wx_severe"):
            for side in FEATURE_SIDES:
                self.assertIn(f"{name}_metar_{side}", FEATURES_ALLOWED)
        self.assertIn("recent_delay_was_missing", FEATURES_ALLOWED)

    def test_naming_convention(self):
        """snake_case sin unidades; si lleva lado, va al final."""
        bts_as_is = BTS_PRE_CUTOFF_COLUMNS & FEATURES_ALLOWED
        for name in FEATURES_ALLOWED - bts_as_is:
            with self.subTest(name=name):
                self.assertRegex(name, r"^[a-z0-9_]+$")
                self.assertIsNone(re.match(r"^(origin|dest)_", name))

    def test_bts_columns_in_x_are_known_before_the_cutoff(self):
        raw_bts = set(LEAKAGE_COLUMNS)
        for name in FEATURES_ALLOWED & raw_bts:
            with self.subTest(name=name):
                self.assertIn(name, BTS_PRE_CUTOFF_COLUMNS)


class SelectFeaturesTests(unittest.TestCase):
    def test_keeps_allowlist_in_order_and_drops_the_rest(self):
        frame = pd.DataFrame({name: [0] for name in FEATURE_AVAILABILITY})
        frame["ArrDelay"] = 5
        frame["T_corte_utc"] = pd.Timestamp("2024-07-01", tz="UTC")
        x = select_features(frame)
        self.assertEqual(list(x.columns), list(FEATURE_AVAILABILITY))

    def test_missing_variable_fails_unless_allowed(self):
        frame = pd.DataFrame({"Origin": ["ATL"], "Distance": [500]})
        with self.assertRaisesRegex(ValueError, "Faltan variables"):
            select_features(frame)
        self.assertEqual(list(select_features(frame, require_all=False).columns),
                         ["Origin", "Distance"])


if __name__ == "__main__":
    unittest.main()
