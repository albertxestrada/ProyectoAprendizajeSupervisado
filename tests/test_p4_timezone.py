import unittest
from zoneinfo import ZoneInfo

import pandas as pd

from config import AIRPORTS_REF_PATH, PREDICTION_HORIZON_H
from src.preprocessing import (
    AIRPORT_TIMEZONES,
    convert_crs_to_utc,
    get_airport_timezone,
    load_airport_timezones,
)


class P4TimezoneTests(unittest.TestCase):
    def test_four_hour_cutoff_is_in_utc_and_keeps_raw_columns(self):
        frame = pd.DataFrame({
            "FlightDate": ["2024-07-01"],
            "CRSDepTime": [1200],
            "Origin": ["ATL"],
            "OriginState": ["GA"],
            "CRSArrTime": [1500],
            "Dest": ["DFW"],
            "DestState": ["TX"],
        })
        result = convert_crs_to_utc(frame)
        self.assertEqual(result.loc[0, "CRSDepTime"], 1200)
        self.assertEqual(result.loc[0, "CRSDep_raw"], 1200)
        self.assertEqual(result.loc[0, "CRSArrTime"], 1500)
        self.assertEqual(result.loc[0, "CRSArr_raw"], 1500)
        self.assertEqual(
            result.loc[0, "CRSDep_utc"],
            pd.Timestamp("2024-07-01T16:00:00Z"),
        )
        self.assertEqual(
            result.loc[0, "CRSDep_utc"],
            result.loc[0, "CRSDep_utc"],
        )
        self.assertEqual(
            result.loc[0, "CRSArr_utc"],
            pd.Timestamp("2024-07-01T20:00:00Z"),
        )
        self.assertEqual(
            result.loc[0, "T_corte_utc"],
            result.loc[0, "CRSDep_utc"] - pd.Timedelta(hours=PREDICTION_HORIZON_H),
        )
        self.assertFalse(bool(result.loc[0, "time_quarantine"]))
        self.assertEqual(result.attrs["time_audit"]["valid_rows"], 1)

    def test_2400_moves_departure_to_next_day(self):
        frame = pd.DataFrame({
            "FlightDate": ["2024-07-01"],
            "CRSDepTime": [2400],
            "Origin": ["DEN"],
            "OriginState": ["CO"],
            "CRSArrTime": [230],
            "Dest": ["ORD"],
            "DestState": ["IL"],
        })
        result = convert_crs_to_utc(frame)
        self.assertEqual(
            result.loc[0, "CRSDep_utc"],
            pd.Timestamp("2024-07-02T06:00:00Z"),
        )
        self.assertEqual(
            result.loc[0, "CRSArr_utc"],
            pd.Timestamp("2024-07-02T07:30:00Z"),
        )

    def test_east_to_west_and_dateline_arrivals_preserve_elapsed_time(self):
        frame = pd.DataFrame({
            "FlightDate": ["2024-07-01", "2024-07-31"],
            "CRSDepTime": [1000, 655],
            "Origin": ["ATL", "GUM"],
            "CRSArrTime": [950, 1810],
            "Dest": ["BHM", "HNL"],
        })
        result = convert_crs_to_utc(frame)
        self.assertEqual(
            result.loc[0, "CRSArr_utc"] - result.loc[0, "CRSDep_utc"],
            pd.Timedelta(minutes=50),
        )
        self.assertEqual(
            result.loc[1, "CRSArr_utc"] - result.loc[1, "CRSDep_utc"],
            pd.Timedelta(minutes=435),
        )

    def test_multizone_states_and_territories_use_airports_csv(self):
        expected = {
            "ATL": "America/New_York",
            "DFW": "America/Chicago",
            "DEN": "America/Denver",
            "LAX": "America/Los_Angeles",
            "PHX": "America/Phoenix",
            "ECP": "America/Chicago",
            "PNS": "America/Chicago",
            "VPS": "America/Chicago",
            "TYS": "America/New_York",
            "CHA": "America/New_York",
            "TRI": "America/New_York",
            "EVV": "America/Chicago",
            "IMT": "America/Menominee",
            "DIK": "America/Denver",
            "RAP": "America/Denver",
            "BFF": "America/Denver",
            "LWS": "America/Los_Angeles",
            "ADK": "America/Adak",
            "GUM": "Pacific/Guam",
            "SPN": "Pacific/Saipan",
            "PPG": "Pacific/Pago_Pago",
        }
        for iata, tz in expected.items():
            with self.subTest(iata=iata):
                self.assertEqual(get_airport_timezone(iata), tz)
        self.assertIsNone(get_airport_timezone("XXX", "FL"))

    def test_airports_reference_is_complete_and_valid(self):
        mapping = load_airport_timezones(AIRPORTS_REF_PATH)
        self.assertGreaterEqual(len(mapping), 356)
        self.assertEqual(mapping, AIRPORT_TIMEZONES)
        for tz in mapping.values():
            ZoneInfo(tz)

    def test_missing_airport_timezone_is_rejected_by_default(self):
        frame = pd.DataFrame({
            "FlightDate": ["2024-07-01"],
            "CRSDepTime": [1200],
            "Origin": ["XXX"],
            "OriginState": ["ZZ"],
        })
        with self.assertRaises(ValueError):
            convert_crs_to_utc(frame)

    def test_invalid_times_and_missing_timezone_quarantine_and_audit(self):
        frame = pd.DataFrame({
            "FlightDate": ["2024-07-01", "bad-date", "2024-07-01", "2024-07-01", "2024-07-01"],
            "CRSDepTime": [1200, 1200, 1265, 1200, 1200],
            "Origin": ["ATL", "ATL", "ATL", "ATL", "XXX"],
            "CRSArrTime": [1300, 1300, 1300, 2500, 1300],
            "Dest": ["DFW", "DFW", "DFW", "DFW", "DFW"],
        })
        with self.assertLogs("src.preprocessing", level="WARNING"):
            result = convert_crs_to_utc(frame, on_missing_timezone="quarantine")

        self.assertEqual(
            result["time_quarantine"].tolist(),
            [False, True, True, True, True],
        )
        self.assertTrue(pd.isna(result.loc[0, "time_quarantine_reason"]))
        self.assertEqual(result.loc[1, "time_quarantine_reason"], "invalid_flight_date")
        self.assertEqual(result.loc[2, "time_quarantine_reason"], "invalid_crs_dep_time")
        self.assertEqual(result.loc[3, "time_quarantine_reason"], "invalid_crs_arr_time")
        self.assertEqual(result.loc[4, "time_quarantine_reason"], "missing_airport_timezone")

        audit = result.attrs["time_audit"]
        self.assertEqual(audit["total_rows"], 5)
        self.assertEqual(audit["valid_rows"], 1)
        self.assertEqual(audit["quarantined_rows"], 4)
        self.assertEqual(audit["missing_airports"], ["XXX"])


if __name__ == "__main__":
    unittest.main()
