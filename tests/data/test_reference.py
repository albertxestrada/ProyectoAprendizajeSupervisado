import unittest

import numpy as np
import pandas as pd

from config import CORE_HUBS
from src.data.reference import (airport_coords, build, faa_size_from_departures, load_airports,
                                match_ourairports)
from src.feature_engineering import add_airport_size, add_flight_bearing


def _ourairports():
    return pd.DataFrame([
        {"ident": "KATL", "iata_code": "ATL", "icao_code": "KATL", "latitude_deg": 33.6367, "longitude_deg": -84.4281},
        {"ident": "KABE", "iata_code": "ABE", "icao_code": "KABE", "latitude_deg": 40.6521, "longitude_deg": -75.4408},
        {"ident": "KPBI", "iata_code": "DJT", "icao_code": "KDJT", "latitude_deg": 26.6832, "longitude_deg": -80.0956},
    ])


class ReferenceBuildTests(unittest.TestCase):
    def test_match_by_iata_then_by_ident(self):
        m = match_ourairports(["ABE", "PBI", "XXX"], _ourairports())
        self.assertEqual(m.loc["ABE", "icao"], "KABE")
        self.assertEqual(m.loc["PBI", "icao"], "KPBI")      # renombrado DJT: se cruza por ident
        self.assertEqual(m.loc["PBI", "cruce"], "ident")
        self.assertEqual(m.loc["XXX", "cruce"], "sin cruce")

    def test_faa_thresholds(self):
        deps = pd.Series({"A": 1000, "B": 300, "C": 60, "D": 10, "E": 98630})
        size = faa_size_from_departures(deps)   # cuotas: 1 %, 0,3 %, 0,06 %, 0,01 %
        self.assertEqual(size.to_dict(), {"A": "large", "B": "medium", "C": "small", "D": "nonhub", "E": "large"})

    def test_build_fills_missing_and_keeps_hub_coordinates(self):
        ref = pd.DataFrame([
            {"iata": "ATL", "icao": "KATL", "timezone": "America/New_York", "lat": "33.6407", "lon": "-84.4277",
             "faa_size": None, "state": "GA", "city": "Atlanta, GA"},
            {"iata": "ABE", "icao": None, "timezone": "America/New_York", "lat": None, "lon": None,
             "faa_size": None, "state": "PA", "city": "Allentown, PA"},
        ])
        table, report = build(ref, _ourairports(), pd.Series({"ATL": 990, "ABE": 10}))
        atl, abe = table.set_index("iata").loc["ATL"], table.set_index("iata").loc["ABE"]
        self.assertEqual((atl["lat"], atl["lon"]), ("33.6407", "-84.4277"))
        self.assertAlmostEqual(abe["lat"], 40.6521)
        self.assertEqual(abe["icao"], "KABE")
        self.assertEqual((atl["faa_size"], abe["faa_size"]), ("large", "large"))
        self.assertEqual(report["sin_cruce"], [])


class AirportsTableTests(unittest.TestCase):
    """La tabla versionada: completa para los 356 aeropuertos (hecho cuando de B3)."""

    def test_every_airport_has_icao_coordinates_and_size(self):
        ref = load_airports()
        self.assertEqual(len(ref), 356)
        self.assertEqual(int(ref[["icao", "timezone", "lat", "lon", "faa_size"]].isna().sum().sum()), 0)
        self.assertTrue(ref["lat"].astype(float).between(-15, 72).all())
        self.assertTrue(set(ref.loc[list(CORE_HUBS), "faa_size"]) == {"large"})

    def test_hub_coordinates_are_the_ones_captured_in_datos_v2(self):
        self.assertEqual(airport_coords(["ATL"])["ATL"], (33.6407, -84.4277))
        with self.assertRaises(ValueError):
            airport_coords(["???"])


class RouteFeatureTests(unittest.TestCase):
    def test_bearing_and_size_exist_beyond_the_hubs(self):
        flights = pd.DataFrame({"Origin": ["ATL", "LGA"], "Dest": ["BNA", "ACY"]})
        out = add_airport_size(add_flight_bearing(flights))
        self.assertFalse(out["flight_bearing"].isna().any())
        self.assertEqual(out["faa_size_dest"].tolist(), [3.0, 0.0])   # BNA large, ACY nonhub
        self.assertNotIn("faa_size_origin", out.columns)              # D17

    def test_unknown_airport_is_nan(self):
        out = add_airport_size(add_flight_bearing(pd.DataFrame({"Origin": ["ATL"], "Dest": ["???"]})))
        self.assertTrue(np.isnan(out.loc[0, "flight_bearing"]))
        self.assertTrue(np.isnan(out.loc[0, "faa_size_dest"]))


if __name__ == "__main__":
    unittest.main()
