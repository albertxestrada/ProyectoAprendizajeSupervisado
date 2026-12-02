import unittest

import pandas as pd

from config import CLASSIFICATION_LABELS
from src.feature_engineering import compute_bearing
from src.preprocessing import (
    build_classification_label,
    convert_crs_to_utc,
    separate_cancelled_operated,
)


class P3PreprocessingTests(unittest.TestCase):
    def test_2400_uses_next_day_in_utc(self):
        frame = pd.DataFrame({
            "FlightDate": ["2024-07-01"],
            "CRSDepTime": [2400],
            "Origin": ["ATL"],
        })
        result = convert_crs_to_utc(frame)
        expected = pd.Timestamp("2024-07-02T04:00:00Z")
        self.assertEqual(result.loc[0, "CRSDep_utc"], expected)
        self.assertEqual(
            result.loc[0, "T_corte_utc"],
            expected - pd.Timedelta(hours=4),
        )
        for alias in ("dep_datetime_utc", "arr_datetime_utc",
                      "prediction_time_utc", "pred_datetime_utc"):
            self.assertNotIn(alias, result.columns)

    def test_delay_threshold_is_inclusive(self):
        frame = pd.DataFrame({
            "Cancelled": [0],
            "CancellationCode": [None],
            "ArrDelay": [15],
            "CarrierDelay": [0],
            "WeatherDelay": [0],
            "NASDelay": [15],
            "SecurityDelay": [0],
            "LateAircraftDelay": [0],
        })
        result = build_classification_label(frame)
        self.assertEqual(result.loc[0, "delay_label"], "Delay_NAS")

    def test_missing_cause_does_not_invent_security(self):
        frame = pd.DataFrame({
            "Cancelled": [0],
            "CancellationCode": [None],
            "ArrDelay": [20],
            "CarrierDelay": [0],
            "WeatherDelay": [0],
            "NASDelay": [0],
            "SecurityDelay": [0],
            "LateAircraftDelay": [0],
        })
        result = build_classification_label(frame)
        self.assertTrue(pd.isna(result.loc[0, "delay_label"]))
        self.assertTrue(result.loc[0, "label_quarantine"])
        self.assertEqual(result.loc[0, "quarantine_reason"], "missing_delay_cause")

    def test_cancelled_flights_are_quarantined(self):
        frame = pd.DataFrame({
            "Cancelled": [1],
            "CancellationCode": ["A"],
            "ArrDelay": [None],
            "CarrierDelay": [0],
            "WeatherDelay": [0],
            "NASDelay": [0],
            "SecurityDelay": [0],
            "LateAircraftDelay": [0],
        })
        result = build_classification_label(frame)
        self.assertTrue(result.loc[0, "label_quarantine"])
        self.assertEqual(result.loc[0, "quarantine_reason"], "cancelled")
        self.assertTrue(pd.isna(result.loc[0, "delay_label"]))

    def test_diverted_flight_is_quarantined_not_ontime(self):
        frame = pd.DataFrame({
            "Diverted": [1],
            "Cancelled": [0],
            "ArrDelay": [None],
            "CarrierDelay": [0],
            "WeatherDelay": [0],
            "NASDelay": [0],
            "SecurityDelay": [0],
            "LateAircraftDelay": [0],
        })
        result = build_classification_label(frame)
        self.assertTrue(result.loc[0, "label_quarantine"])
        self.assertEqual(result.loc[0, "quarantine_reason"], "diverted")
        self.assertTrue(pd.isna(result.loc[0, "delay_label"]))

    def test_missing_arrival_delay_is_quarantined_not_ontime(self):
        frame = pd.DataFrame({
            "Diverted": [0],
            "Cancelled": [0],
            "ArrDelay": [None],
            "CarrierDelay": [0],
            "WeatherDelay": [0],
            "NASDelay": [0],
            "SecurityDelay": [0],
            "LateAircraftDelay": [0],
        })
        result = build_classification_label(frame)
        self.assertTrue(result.loc[0, "label_quarantine"])
        self.assertEqual(result.loc[0, "quarantine_reason"], "missing_arr_delay")
        self.assertTrue(pd.isna(result.loc[0, "delay_label"]))

    def test_operated_cancellation_code_d_is_reported_in_audit(self):
        frame = pd.DataFrame({
            "Cancelled": [0],
            "CancellationCode": ["D"],
            "Diverted": [0],
            "ArrDelay": [20],
            "CarrierDelay": [0],
            "WeatherDelay": [0],
            "NASDelay": [20],
            "SecurityDelay": [0],
            "LateAircraftDelay": [0],
        })
        result = build_classification_label(frame)
        self.assertEqual(result.loc[0, "delay_label"], "Delay_NAS")
        self.assertEqual(
            result.attrs["label_audit"]["operated_cancellation_codes"],
            {"D": 1},
        )

    def test_cause_tie_uses_fixed_order(self):
        frame = pd.DataFrame({
            "ArrDelay": [20],
            "CarrierDelay": [10],
            "WeatherDelay": [10],
            "NASDelay": [10],
            "SecurityDelay": [10],
            "LateAircraftDelay": [10],
        })
        result = build_classification_label(frame)
        self.assertEqual(result.loc[0, "delay_label"], "Delay_Carrier")
        self.assertEqual(result.loc[0, "cause_label_original"], "Delay_Carrier")

    def test_security_is_merged_into_carrier(self):
        """D18: cinco clases; la causa original queda para auditar."""
        self.assertNotIn("Delay_Security", CLASSIFICATION_LABELS)
        self.assertEqual(len(CLASSIFICATION_LABELS), 5)
        frame = pd.DataFrame({
            "ArrDelay": [40, 40, 5],
            "CarrierDelay": [0, 0, 0],
            "WeatherDelay": [0, 0, 0],
            "NASDelay": [10, 30, 0],
            "SecurityDelay": [30, 10, 0],
            "LateAircraftDelay": [0, 0, 0],
        })
        result = build_classification_label(frame)
        self.assertEqual(result["delay_label"].tolist(), ["Delay_Carrier", "Delay_NAS", "OnTime"])
        self.assertEqual(result.loc[0, "cause_label"], "Delay_Carrier")
        self.assertEqual(result.loc[0, "cause_label_original"], "Delay_Security")
        self.assertTrue(pd.isna(result.loc[2, "cause_label_original"]))
        audit = result.attrs["label_audit"]
        self.assertEqual(audit["merged_rows"], {"Delay_Security->Delay_Carrier": 1})
        self.assertEqual(audit["class_frequencies"], {"Delay_Carrier": 1, "Delay_NAS": 1, "OnTime": 1})

    def test_cause_ties_ignore_merged_classes(self):
        """A09: un empate Carrier = Security no cuenta como empate de clase."""
        from auditorias.audit_p4_p5 import cause_ties

        frame = pd.DataFrame({
            "ArrDelay": [40, 40, 40, 40, 5],
            "CarrierDelay": [20, 20, 0, 40, 0],
            "WeatherDelay": [20, 0, 40, 0, 0],
            "NASDelay": [0, 0, 0, 0, 0],
            "SecurityDelay": [0, 20, 0, 0, 0],
            "LateAircraftDelay": [0, 0, 0, 0, 0],
        })
        ties = cause_ties(build_classification_label(frame))
        self.assertEqual(ties, {"causa_valida_rows": 4, "empate_causa_rows": 2, "empate_clase_rows": 1})

    def test_binary_delay_is_na_without_arrival(self):
        frame = pd.DataFrame({
            "Cancelled": [1, 0, 0, 0, 0],
            "Diverted": [0, 1, 0, 0, 0],
            "ArrDelay": [None, None, None, 3, 20],
            "CarrierDelay": [0, 0, 0, 0, 0],
            "WeatherDelay": [0, 0, 0, 0, 0],
            "NASDelay": [0, 0, 0, 0, 0],
            "SecurityDelay": [0, 0, 0, 0, 0],
            "LateAircraftDelay": [0, 0, 0, 0, 0],
        })
        result = build_classification_label(frame)
        self.assertTrue(result["binary_delay"].iloc[:3].isna().all())
        self.assertEqual(result.loc[3, "binary_delay"], 0)
        # Sin causa: cuarentena multiclase, pero la binaria se conoce.
        self.assertEqual(result.loc[4, "binary_delay"], 1)
        self.assertEqual(result.loc[4, "quarantine_reason"], "missing_delay_cause")

    def test_cancelled_and_diverted_reason_is_cancelled(self):
        frame = pd.DataFrame({
            "Cancelled": [1],
            "Diverted": [1],
            "ArrDelay": [None],
            "CarrierDelay": [0],
            "WeatherDelay": [0],
            "NASDelay": [0],
            "SecurityDelay": [0],
            "LateAircraftDelay": [0],
        })
        result = build_classification_label(frame)
        self.assertEqual(result.loc[0, "quarantine_reason"], "cancelled")

    def test_class_counts_reconcile_with_operated_flights(self):
        frame = pd.DataFrame({
            "Cancelled": [1, 0, 0, 0, 0, 0, 0],
            "Diverted": [0, 1, 0, 0, 0, 0, 0],
            "ArrDelay": [None, None, None, 30, -5, 40, 15],
            "CarrierDelay": [0, 0, 0, 0, 0, 30, 0],
            "WeatherDelay": [0, 0, 0, 0, 0, 10, 0],
            "NASDelay": [0, 0, 0, 0, 0, 0, 15],
            "SecurityDelay": [0, 0, 0, 0, 0, 0, 0],
            "LateAircraftDelay": [0, 0, 0, 0, 0, 0, 0],
        })
        audit = build_classification_label(frame).attrs["label_audit"]
        self.assertEqual(audit["operated_rows"], 6)
        self.assertEqual(audit["diverted_rows"], 1)
        self.assertEqual(audit["missing_arr_delay_rows"], 1)
        self.assertEqual(audit["missing_cause_rows"], 1)
        self.assertEqual(
            audit["class_frequencies"],
            {"Delay_Carrier": 1, "Delay_NAS": 1, "OnTime": 1},
        )
        self.assertEqual(
            sum(audit["class_frequencies"].values())
            + audit["diverted_rows"]
            + audit["missing_arr_delay_rows"]
            + audit["missing_cause_rows"],
            audit["operated_rows"],
        )

    def test_separate_cancelled_operated_without_airtime_counts_diverted(self):
        frame = pd.DataFrame({
            "Cancelled": [0, 1, 0, 0],
            "Diverted": [0, 0, 1, 0],
        })
        operated, cancelled = separate_cancelled_operated(frame)
        self.assertEqual(len(operated), 2)
        self.assertEqual(len(cancelled), 1)
        self.assertEqual(
            operated.attrs["separation_audit"],
            {"total_rows": 4, "operated_rows": 2, "cancelled_rows": 1, "diverted_rows": 1},
        )

    def test_bearing_uses_correct_atan2_arguments(self):
        north = compute_bearing(0.0, 0.0, 1.0, 0.0)
        east = compute_bearing(0.0, 0.0, 0.0, 1.0)
        self.assertAlmostEqual(north, 0.0, places=5)
        self.assertAlmostEqual(east, 90.0, places=5)


if __name__ == "__main__":
    unittest.main()
