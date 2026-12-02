import unittest

import numpy as np
import pandas as pd

from config import FORECAST_LEAD_H, PREDICTION_HORIZON_H
from src.feature_engineering import add_headwind_component
from src.preprocessing import join_forecast, reconstruct_rain


def _forecast(airports, start="2024-07-01T10:00Z", hours=10):
    """Pronostico horario sintetico: el valor codifica aeropuerto y hora."""
    times = pd.date_range(start, periods=hours, freq="h", tz="UTC")
    rows = []
    for k, airport in enumerate(airports):
        for t in times:
            rows.append({
                "timestamp_utc": t,
                "airport": airport,
                "temperature_2m_previous_day1": 100 * k + t.hour,
                "wind_speed_250hPa": 999.0,
            })
    return pd.DataFrame(rows)


def _flights(rows):
    frame = pd.DataFrame(rows, columns=["Origin", "Dest", "CRSDep_utc", "CRSArr_utc"])
    for col in ("CRSDep_utc", "CRSArr_utc"):
        frame[col] = pd.to_datetime(frame[col], utc=True)
    return frame


class HeadwindSignTests(unittest.TestCase):
    """B7: convencion meteorologica, la direccion es desde donde sopla."""

    def _components(self, wind_from, bearing):
        frame = pd.DataFrame({
            "flight_bearing": [bearing],
            "wind_speed_10m_previous_day1": [100.0],
            "wind_direction_10m_previous_day1": [wind_from],
        })
        row = add_headwind_component(
            frame,
            wind_speed_col="wind_speed_10m_previous_day1",
            wind_dir_col="wind_direction_10m_previous_day1",
        ).loc[0]
        return row["headwind_component"], row["crosswind_component"]

    def test_wind_from_the_nose_is_positive_headwind(self):
        head, cross = self._components(wind_from=0, bearing=0)  # viento del norte, vuelo al norte
        self.assertAlmostEqual(head, 100.0)
        self.assertAlmostEqual(cross, 0.0)

    def test_wind_from_the_tail_is_negative(self):
        head, _ = self._components(wind_from=0, bearing=180)  # viento del norte, vuelo al sur
        self.assertAlmostEqual(head, -100.0)

    def test_crosswind_from_the_right_is_positive(self):
        head, cross = self._components(wind_from=90, bearing=0)  # viento del este, vuelo al norte
        self.assertAlmostEqual(head, 0.0, places=6)
        self.assertAlmostEqual(cross, 100.0)

    def test_angle_wraps_around_north(self):
        head, _ = self._components(wind_from=350, bearing=10)
        self.assertAlmostEqual(head, 100.0 * np.cos(np.radians(20)))


class JoinForecastTests(unittest.TestCase):
    def setUp(self):
        self.forecast = _forecast(["ATL", "DFW"])  # k: ATL=0, DFW=1

    def test_origin_at_departure_hour_and_dest_at_arrival_hour(self):
        flights = _flights([("ATL", "DFW", "2024-07-01T12:10Z", "2024-07-01T14:10Z")])
        row = join_forecast(flights, self.forecast).loc[0]
        self.assertEqual(row["temperature_2m_previous_day1_origin"], 12)
        self.assertEqual(row["temperature_2m_previous_day1_dest"], 114)

    def test_rounds_to_nearest_hour_half_up(self):
        flights = _flights([
            ("ATL", "DFW", "2024-07-01T12:29Z", "2024-07-01T14:30Z"),
        ])
        row = join_forecast(flights, self.forecast).loc[0]
        self.assertEqual(row["temperature_2m_previous_day1_origin"], 12)
        self.assertEqual(row["temperature_2m_previous_day1_dest"], 115)

    def test_airport_without_forecast_is_nan_and_no_row_is_dropped(self):
        flights = _flights([
            ("ATL", "BNA", "2024-07-01T12:10Z", "2024-07-01T13:10Z"),
            ("ATL", "DFW", "2024-07-02T12:10Z", "2024-07-02T14:10Z"),  # fuera del periodo
        ])
        result = join_forecast(flights, self.forecast)
        self.assertEqual(len(result), 2)
        self.assertEqual(result.loc[0, "temperature_2m_previous_day1_origin"], 12)
        self.assertTrue(np.isnan(result.loc[0, "temperature_2m_previous_day1_dest"]))
        self.assertTrue(result.loc[1, ["temperature_2m_previous_day1_origin",
                                       "temperature_2m_previous_day1_dest"]].isna().all())

    def test_same_day_250hpa_is_not_joined_by_default(self):
        flights = _flights([("ATL", "DFW", "2024-07-01T12:10Z", "2024-07-01T14:10Z")])
        result = join_forecast(flights, self.forecast)
        self.assertFalse(any("250hPa" in c for c in result.columns))

    def test_forecast_run_is_issued_before_the_cutoff(self):
        """Hecho cuando: la corrida usada es anterior a T_corte en origen y en destino."""
        flights = _flights([
            ("ATL", "DFW", "2024-07-01T12:31Z", "2024-07-01T12:59Z"),
            ("DFW", "ATL", "2024-07-01T14:00Z", "2024-07-01T16:45Z"),
        ])
        cutoff = flights["CRSDep_utc"] - pd.Timedelta(hours=PREDICTION_HORIZON_H)
        for col in ("CRSDep_utc", "CRSArr_utc"):
            valid = (flights[col] + pd.Timedelta(minutes=30)).dt.floor("h")
            issued = valid - pd.Timedelta(hours=FORECAST_LEAD_H)
            self.assertTrue((issued < cutoff).all())

    def test_dest_run_after_cutoff_is_nulled_not_dropped(self):
        # Llegada 21 h despues de la salida: la corrida del destino (llegada - 24 h)
        # es posterior a T_corte (salida - 4 h). Ese lado queda en NaN.
        forecast = _forecast(["ATL", "DFW"], start="2024-07-01T00:00Z", hours=48)
        flights = _flights([
            ("ATL", "DFW", "2024-07-01T02:00Z", "2024-07-01T23:00Z"),
            ("ATL", "DFW", "2024-07-01T12:10Z", "2024-07-01T14:10Z"),
        ])
        result = join_forecast(flights, forecast)
        self.assertEqual(len(result), 2)
        self.assertEqual(result.loc[0, "temperature_2m_previous_day1_origin"], 2)
        self.assertTrue(np.isnan(result.loc[0, "temperature_2m_previous_day1_dest"]))
        self.assertEqual(result.loc[1, "temperature_2m_previous_day1_dest"], 114)
        self.assertEqual(result.attrs["forecast_after_cutoff"], {"origin": 0, "dest": 1})

    def test_lead_not_longer_than_horizon_fails(self):
        flights = _flights([("ATL", "DFW", "2024-07-01T12:10Z", "2024-07-01T14:10Z")])
        with self.assertRaisesRegex(ValueError, "fuga"):
            join_forecast(flights, self.forecast, lead_hours=4, horizon_hours=4)

    def test_duplicated_forecast_hours_fail(self):
        flights = _flights([("ATL", "DFW", "2024-07-01T12:10Z", "2024-07-01T14:10Z")])
        doubled = pd.concat([self.forecast, self.forecast.head(1)])
        with self.assertRaises(ValueError):
            join_forecast(flights, doubled)


class ReconstructRainTests(unittest.TestCase):
    def test_fills_only_the_gap_with_the_identity(self):
        frame = pd.DataFrame({
            "precipitation_previous_day1": [1.0, 2.0, 0.5, 0.0],
            "rain_previous_day1": [np.nan, np.nan, np.nan, 0.3],
            "showers_previous_day1": [0.2, 0.0, 0.0, 0.0],
            "snowfall_previous_day1": [0.0, 0.7, 0.7, 0.0],
        })
        out = reconstruct_rain(frame)
        np.testing.assert_allclose(out["rain_previous_day1"], [0.8, 1.0, 0.0, 0.3])
        self.assertEqual(out["rain_reconstructed"].tolist(), [1, 1, 1, 0])

    def test_is_idempotent_and_keeps_the_flag(self):
        # Playbook §5.3 (A07): la segunda pasada ya no ve hueco, pero no puede borrar la marca.
        from src.quality import frame_signature
        frame = pd.DataFrame({
            "precipitation_previous_day1": [1.0, 0.0],
            "rain_previous_day1": [np.nan, 0.0],
            "showers_previous_day1": [0.0, 0.0],
            "snowfall_previous_day1": [0.0, 0.0],
        })
        once = reconstruct_rain(frame)
        twice = reconstruct_rain(once)
        self.assertEqual(twice["rain_reconstructed"].tolist(), [1, 0])
        self.assertEqual(frame_signature(once), frame_signature(twice))

    def test_missing_columns_fail(self):
        with self.assertRaises(ValueError):
            reconstruct_rain(pd.DataFrame({"rain_previous_day1": [np.nan]}))


if __name__ == "__main__":
    unittest.main()
