import re
import unittest

import pandas as pd

from config import (BTS_PRE_CUTOFF_COLUMNS, FEATURE_AVAILABILITY, FEATURE_SIDES,
                    FEATURES_ALLOWED, FORECAST_SUFFIX, LEAKAGE_COLUMNS, OPEN_METEO_DAY1)
from src.data.load import select_features, validate_features
from src.feature_engineering import CONGESTION_FEATURES, RECENT_DELAY_FEATURES

# Etiquetas, resultados del vuelo y claves: nunca en X.
NEVER_IN_X = {
    # resultados y etiquetas
    "AirTime", "ArrDelay", "ArrDelayMinutes", "ArrDel15", "DepDelay", "DepTime", "ArrTime",
    "CarrierDelay", "WeatherDelay", "NASDelay", "SecurityDelay", "LateAircraftDelay",
    "Cancelled", "CancellationCode", "Diverted", "Tail_Number",
    "binary_delay", "is_delayed", "cause_label", "delay_label",
    "label_quarantine", "quarantine_reason", "time_quarantine", "time_quarantine_reason",
    # claves y horas, solo para cruces y particion
    "FlightDate", "CRSDepTime", "CRSArrTime", "CRSDep_raw", "CRSArr_raw",
    "CRSDep_utc", "CRSArr_utc", "T_corte_utc", "timestamp_utc", "airport", "station",
    "station_icao", "time", "valid", "metar",
    # D16: viento a 250 hPa del mismo dia, fuga
    "wind_speed_250hPa", "wind_direction_250hPa",
    "wind_speed_250hPa_origin", "wind_direction_250hPa_origin",
    "headwind_component", "crosswind_component",
}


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
        produced |= {f"{v}{FORECAST_SUFFIX}_{s}" for v in OPEN_METEO_DAY1 for s in FEATURE_SIDES}
        produced |= {"flight_bearing", "faa_size_origin", "faa_size_dest", "hour_sin", "hour_cos", "dow_sin", "dow_cos",
                     "is_weekend", "month_sin", "month_cos", "is_holiday_window"}
        self.assertEqual(produced - FEATURES_ALLOWED, set())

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
