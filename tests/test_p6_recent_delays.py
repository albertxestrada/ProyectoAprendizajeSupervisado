import math
import unittest

import pandas as pd

from src.feature_engineering import apply_all_features, recent_delays

T = "2024-07-01T12:00Z"


def flights(rows):
    """rows: (aerolinea, origen, destino, llegada programada UTC, ArrDelay, Cancelled)."""
    frame = pd.DataFrame(
        rows,
        columns=["Reporting_Airline", "Origin", "Dest", "CRSArr_utc", "ArrDelay", "Cancelled"],
    )
    frame["CRSArr_utc"] = pd.to_datetime(frame["CRSArr_utc"], utc=True)
    # Todas las filas comparten corte; solo importa el de la fila objetivo (0).
    frame["T_corte_utc"] = pd.Timestamp(T)
    return frame


class P6RecentDelaysTests(unittest.TestCase):
    def test_window_uses_arrivals_to_origin_of_same_airline(self):
        frame = flights([
            ("AA", "ATL", "DFW", "2024-07-01T16:00Z", 0, 0),     # objetivo ATL->DFW
            ("AA", "ORD", "ATL", "2024-07-01T10:30Z", 30, 0),    # llega 11:00, en ventana
            ("AA", "MIA", "ATL", "2024-07-01T10:45Z", -10, 0),   # llega 10:35, en ventana
            ("AA", "ORD", "DFW", "2024-07-01T11:30Z", 90, 0),    # llega al destino: fuera
            ("DL", "ORD", "ATL", "2024-07-01T11:15Z", 90, 0),    # otra aerolinea: fuera
            ("AA", "ORD", "ATL", "2024-07-01T12:30Z", 90, 0),    # programado tras el corte
            ("AA", "ORD", "ATL", "2024-07-01T09:59Z", 90, 0),    # antes de la ventana
        ])
        result = recent_delays(frame)
        self.assertEqual(result.loc[0, "recent_flight_count"], 2)
        self.assertEqual(result.loc[0, "recent_delay_median"], 10.0)
        self.assertEqual(result.loc[0, "recent_delay_rate"], 0.5)

    def test_flight_not_arrived_at_cutoff_uses_accumulated_delay(self):
        frame = flights([
            ("AA", "ATL", "DFW", "2024-07-01T16:00Z", 0, 0),
            ("AA", "ORD", "ATL", "2024-07-01T11:30Z", 60, 0),   # llega 12:30 > corte
        ])
        result = recent_delays(frame)
        self.assertEqual(result.loc[0, "recent_flight_count"], 1)
        self.assertEqual(result.loc[0, "recent_delay_median"], 30.0)
        self.assertEqual(result.loc[0, "recent_delay_rate"], 1.0)

    def test_cancelled_and_diverted_count_as_not_arrived(self):
        frame = flights([
            ("AA", "ATL", "DFW", "2024-07-01T16:00Z", 0, 0),
            ("AA", "ORD", "ATL", "2024-07-01T11:00Z", None, 1),  # cancelado: 60 acumulados
            ("AA", "MIA", "ATL", "2024-07-01T11:50Z", None, 0),  # desviado: 10 acumulados
        ])
        frame["Diverted"] = [0, 0, 1]
        result = recent_delays(frame)
        self.assertEqual(result.loc[0, "recent_flight_count"], 2)
        self.assertEqual(result.loc[0, "recent_delay_median"], 35.0)
        self.assertEqual(result.loc[0, "recent_delay_rate"], 0.5)

    def test_no_history_is_nan_not_zero(self):
        frame = flights([("AA", "ATL", "DFW", "2024-07-01T16:00Z", 10, 0)])
        result = recent_delays(frame)
        self.assertEqual(result.loc[0, "recent_flight_count"], 0)
        self.assertTrue(math.isnan(result.loc[0, "recent_delay_median"]))
        self.assertTrue(math.isnan(result.loc[0, "recent_delay_rate"]))
        self.assertEqual(result.loc[0, "recent_delay_was_missing"], 1)   # D20

    def test_missing_flag_follows_the_window(self):
        """D20: el indicador vale 1 exactamente cuando la mediana queda vacia."""
        frame = flights([
            ("AA", "ATL", "DFW", "2024-07-01T16:00Z", 5, 0),     # objetivo con ventana
            ("AA", "ORD", "ATL", "2024-07-01T10:30Z", 20, 0),
        ])
        result = recent_delays(frame)
        self.assertEqual(result.loc[0, "recent_delay_was_missing"], 0)
        self.assertEqual(result.loc[1, "recent_delay_was_missing"], 1)   # ORD sin llegadas
        pd.testing.assert_series_equal(
            result["recent_delay_was_missing"].astype(bool),
            result["recent_delay_median"].isna(),
            check_names=False,
        )

    def test_nothing_after_cutoff_changes_the_feature(self):
        """«Hecho cuando» de P6: alterar lo que ocurre tras el corte no cambia nada."""
        base = flights([
            ("AA", "ATL", "DFW", "2024-07-01T16:00Z", 5, 0),     # objetivo
            ("AA", "ORD", "ATL", "2024-07-01T10:30Z", 20, 0),    # llego 10:50: conocido
            ("AA", "MIA", "ATL", "2024-07-01T11:40Z", 45, 0),    # llega 12:25: no conocido
            ("AA", "BOS", "ATL", "2024-07-01T11:10Z", None, 1),  # cancelado
            ("AA", "ORD", "ATL", "2024-07-01T12:20Z", 0, 0),     # programado tras el corte
        ])
        altered = base.copy()
        altered.loc[0, ["ArrDelay", "Cancelled"]] = [400, 1]       # destino del propio vuelo
        altered.loc[2, "ArrDelay"] = 500                           # sigue sin llegar en T
        altered.loc[3, ["ArrDelay", "Cancelled"]] = [300, 0]       # el cancelado llega tarde
        altered.loc[4, ["ArrDelay", "Cancelled"]] = [-30, 1]       # vuelo futuro
        cols = ["recent_flight_count", "recent_delay_median", "recent_delay_rate", "recent_delay_was_missing"]
        expected = recent_delays(base).loc[0, cols]
        got = recent_delays(altered).loc[0, cols]
        pd.testing.assert_series_equal(expected, got)
        # 20 conocido; 20 y 50 acumulados (12:00 - 11:40, 12:00 - 11:10)
        self.assertEqual(expected["recent_flight_count"], 3)
        self.assertEqual(expected["recent_delay_median"], 20.0)

    def test_arrivals_can_come_from_another_frame(self):
        """La ventana puede usar llegadas que no son objetivo (hubs=None, mes anterior)."""
        targets = flights([("AA", "ATL", "DFW", "2024-07-01T16:00Z", 0, 0)])
        targets["T_corte_utc"] = pd.Timestamp("2024-07-01T00:30Z")
        previous_month_tail = flights([
            ("AA", "SAV", "ATL", "2024-06-30T23:45Z", 25, 0),
        ])
        result = recent_delays(targets, arrivals=previous_month_tail)
        self.assertEqual(result.loc[0, "recent_flight_count"], 1)
        self.assertEqual(result.loc[0, "recent_delay_median"], 25.0)
        self.assertEqual(recent_delays(targets).loc[0, "recent_flight_count"], 0)

    def test_apply_all_features_includes_recent_delays(self):
        frame = flights([("AA", "ATL", "DFW", "2024-07-01T11:30Z", 10, 0)])
        frame["FlightDate"] = "2024-07-01"
        frame["CRSDepTime"] = 1200
        result = apply_all_features(frame)
        for col in ("recent_delay_median", "recent_delay_rate", "recent_flight_count", "recent_delay_was_missing"):
            self.assertIn(col, result.columns)


if __name__ == "__main__":
    unittest.main()
