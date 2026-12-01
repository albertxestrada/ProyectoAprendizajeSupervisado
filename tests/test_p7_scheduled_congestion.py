import unittest

import pandas as pd

from src.feature_engineering import CONGESTION_FEATURES, add_scheduled_congestion, apply_all_features


def _flights(rows):
    frame = pd.DataFrame(rows, columns=["Origin", "Dest", "CRSDep_utc", "CRSArr_utc", "Cancelled"])
    for col in ("CRSDep_utc", "CRSArr_utc"):
        frame[col] = pd.to_datetime(frame[col], utc=True)
    return frame


# Vuelo objetivo: fila 0, ATL -> DFW, sale a las 12 h UTC y llega a las 14 h UTC.
SCHEDULE = _flights([
    ("ATL", "DFW", "2024-07-01T12:10Z", "2024-07-01T14:10Z", 0),  # 0 objetivo
    ("ATL", "BOS", "2024-07-01T12:40Z", "2024-07-01T15:40Z", 1),  # 1 sale de ATL a las 12, cancelado
    ("ATL", "MIA", "2024-07-01T13:10Z", "2024-07-01T15:10Z", 0),  # 2 sale de ATL a las 13
    ("DFW", "ATL", "2024-07-01T12:20Z", "2024-07-01T14:20Z", 0),  # 3 llega a ATL a las 14, sale de DFW a las 12
    ("BOS", "ATL", "2024-07-01T10:00Z", "2024-07-01T12:50Z", 0),  # 4 llega a ATL a las 12
    ("DFW", "MIA", "2024-07-01T14:30Z", "2024-07-01T17:30Z", 0),  # 5 sale de DFW a las 14
    ("LAX", "DFW", "2024-07-01T11:00Z", "2024-07-01T14:55Z", 0),  # 6 llega a DFW a las 14
    ("MIA", "ATL", "2024-07-01T12:00Z", "2024-07-01T14:40Z", 0),  # 7 llega a ATL a las 14
    ("DFW", "SEA", "2024-07-01T14:05Z", "2024-07-01T18:05Z", 0),  # 8 sale de DFW a las 14
])


class P7ScheduledCongestionTests(unittest.TestCase):
    def test_counts_each_airport_in_the_flight_hour(self):
        row = add_scheduled_congestion(SCHEDULE).loc[0]

        # Origen ATL a las 12 h: salidas 0 y 1; llegadas solo la 4 (3 y 7 llegan a las 14).
        self.assertEqual(row["scheduled_departures_hour_origin"], 2)
        self.assertEqual(row["scheduled_arrivals_hour_origin"], 1)
        self.assertEqual(row["hour_congestion_origin"], 3)
        # Destino DFW a las 14 h: llegadas 0 y 6; salidas 5 y 8 (la 3 sale a las 12).
        self.assertEqual(row["scheduled_arrivals_hour_dest"], 2)
        self.assertEqual(row["scheduled_departures_hour_dest"], 2)
        self.assertEqual(row["hour_congestion_dest"], 4)

    def test_cancelled_flights_count_and_filtering_afterwards_changes_nothing(self):
        full = add_scheduled_congestion(SCHEDULE)
        operated = SCHEDULE[SCHEDULE["Cancelled"] == 0]

        # Hecho cuando: contar con todo el horario y quitar cancelados despues
        # da lo mismo que contar los operados contra el horario completo.
        after = full[full["Cancelled"] == 0]
        direct = add_scheduled_congestion(operated, schedule=SCHEDULE)
        pd.testing.assert_frame_equal(after[CONGESTION_FEATURES], direct[CONGESTION_FEATURES])

        # Contar despues de filtrar usa la cancelacion: el vuelo 0 ve una salida menos.
        leaky = add_scheduled_congestion(operated)
        self.assertEqual(leaky.loc[0, "scheduled_departures_hour_origin"], 1)
        self.assertEqual(full.loc[0, "scheduled_departures_hour_origin"], 2)

    def test_schedule_filtered_after_targets_fails(self):
        operated = SCHEDULE[SCHEDULE["Cancelled"] == 0]
        with self.assertRaisesRegex(ValueError, "sin filtrar"):
            add_scheduled_congestion(SCHEDULE, schedule=operated)

    def test_hub_targets_count_flights_from_non_hubs(self):
        # Los vuelos objetivo son solo los que salen de hubs, pero el horario
        # tiene todos los origenes (hubs=None): la llegada desde LAX cuenta.
        targets = SCHEDULE[SCHEDULE["Origin"] != "LAX"]
        row = add_scheduled_congestion(targets, schedule=SCHEDULE).loc[0]
        self.assertEqual(row["scheduled_arrivals_hour_dest"], 2)
        self.assertEqual(add_scheduled_congestion(targets).loc[0, "scheduled_arrivals_hour_dest"], 1)

    def test_neighbouring_month_shares_the_utc_hour(self):
        # 31-ene 23:30 hora del Pacifico = 1-feb 07:30 UTC: va en el archivo de
        # enero, pero cae en la misma hora UTC que un vuelo de febrero.
        january = _flights([("LAX", "SFO", "2024-02-01T07:30Z", "2024-02-01T09:00Z", 0)])
        february = _flights([("LAX", "SEA", "2024-02-01T07:05Z", "2024-02-01T10:00Z", 0)])
        schedule = pd.concat([january, february], ignore_index=True)

        row = add_scheduled_congestion(february, schedule=schedule).loc[0]
        self.assertEqual(row["scheduled_departures_hour_origin"], 2)

    def test_missing_times_give_zero_without_failing(self):
        frame = SCHEDULE.copy()
        frame.loc[2, "CRSDep_utc"] = pd.NaT
        result = add_scheduled_congestion(frame)
        self.assertEqual(result.loc[2, "scheduled_departures_hour_origin"], 0)
        self.assertEqual(result.loc[0, "scheduled_departures_hour_origin"], 2)

    def test_cancelled_column_is_not_required(self):
        result = add_scheduled_congestion(SCHEDULE.drop(columns="Cancelled"))
        self.assertEqual(result.loc[0, "hour_congestion_origin"], 3)

    def test_apply_all_features_uses_the_unfiltered_schedule(self):
        operated = SCHEDULE[SCHEDULE["Cancelled"] == 0].assign(
            FlightDate="2024-07-01", CRSDepTime=1210)
        with self.assertLogs("src.feature_engineering", level="WARNING"):
            leaky = apply_all_features(operated)
        right = apply_all_features(operated, schedule=SCHEDULE)
        self.assertEqual(leaky.loc[0, "scheduled_departures_hour_origin"], 1)
        self.assertEqual(right.loc[0, "scheduled_departures_hour_origin"], 2)

    def test_missing_utc_columns_fail_explicitly(self):
        frame = pd.DataFrame({"Origin": ["ATL"], "Dest": ["DFW"]})
        with self.assertRaises(ValueError):
            add_scheduled_congestion(frame)


if __name__ == "__main__":
    unittest.main()
