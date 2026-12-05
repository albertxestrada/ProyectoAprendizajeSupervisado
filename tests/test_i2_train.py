import unittest

import numpy as np
import pandas as pd

from config import FLIGHT_KEY
from src.train import BINARY_PROB, attach_oof, class_probabilities, control_row, prob_columns_for


def _flights(n=4):
    return pd.DataFrame({"Reporting_Airline": ["DL"] * n, "Flight_Number_Reporting_Airline": list(range(1, n + 1)),
                         "FlightDate": pd.Timestamp("2024-05-01"), "OriginAirportID": 10397, "x": range(n)})


class _FixedClassifier:
    classes_ = np.array(["Delay_NAS", "OnTime"])

    def predict_proba(self, X):
        return np.tile([0.3, 0.7], (len(X), 1))


class ProbabilityTests(unittest.TestCase):
    def test_prob_columns_per_mode(self):
        classes = ["Delay_NAS", "OnTime"]
        self.assertEqual(prob_columns_for("none", classes), [])
        self.assertEqual(prob_columns_for("binary_only", classes), [BINARY_PROB])
        self.assertEqual(prob_columns_for("all_causes", classes), ["prob_Delay_NAS", "prob_OnTime"])
        with self.assertRaises(ValueError):
            prob_columns_for("todas", classes)

    def test_class_probabilities_use_i1_names(self):
        out = class_probabilities(_FixedClassifier(), _flights(2))
        self.assertEqual(list(out.columns), ["prob_Delay_NAS", "prob_OnTime", BINARY_PROB])
        np.testing.assert_allclose(out[BINARY_PROB], [0.3, 0.3], rtol=1e-6)


class AttachOofTests(unittest.TestCase):
    def test_one_to_one_join_keeps_order_and_drops_uncovered(self):
        frame = _flights(4)
        oof = frame.iloc[[2, 0]][FLIGHT_KEY].copy()
        oof["FlightDate"] = oof["FlightDate"].astype(str)            # otro tipo de fecha: se normaliza
        oof["Flight_Number_Reporting_Airline"] = oof["Flight_Number_Reporting_Airline"].astype(float)
        oof["prob_OnTime"], oof["prob_Delay_NAS"] = [0.9, 0.6], [0.1, 0.4]
        out = attach_oof(frame, oof)
        self.assertEqual(out["x"].tolist(), [0, 2])                   # orden de frame, sin los no cubiertos
        np.testing.assert_allclose(out[BINARY_PROB], [0.4, 0.1], rtol=1e-6)

    def test_duplicate_oof_key_fails(self):
        frame = _flights(2)
        oof = pd.concat([frame[FLIGHT_KEY].head(1)] * 2).assign(prob_OnTime=0.5)
        with self.assertRaises(pd.errors.MergeError):
            attach_oof(frame, oof)


class ControlRowTests(unittest.TestCase):
    def test_control_row_does_not_depend_on_order(self):
        frame = _flights(4)
        self.assertEqual(control_row(frame)["x"].item(), control_row(frame.iloc[::-1])["x"].item())


if __name__ == "__main__":
    unittest.main()
