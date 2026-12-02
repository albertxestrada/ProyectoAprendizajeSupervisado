import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd

from src.data import load as load_module
from src.data.load import load_bts, load_iem, load_open_meteo


def open_meteo_csv(rows: str) -> str:
    return (
        "latitude,longitude,elevation,utc_offset_seconds,timezone,timezone_abbreviation\n"
        "33.6268,-84.41876,302.0,0,GMT,GMT\n\n"
        "time,wind_speed_250hPa (km/h),wind_direction_250hPa (°)\n" + rows
    )


def iem_csv(rows: str) -> str:
    return (
        "#DEBUG: Format Typ    -> comma\n"
        "#DEBUG: Time Zone     -> UTC\n"
        "station,valid,skyc1,vsby\n" + rows
    )


class LoadTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.raiz = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, ruta: str, text: str) -> Path:
        path = self.raiz / "raw" / ruta
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_open_meteo_columns_airport_and_utc(self):
        self.write("open_meteo/open_meteo_MCO_2024-02_2025-12.csv",
                   open_meteo_csv("2024-02-01T01:00,90.0,300\n2024-02-01T00:00,101.6,317\n"))
        self.write("open_meteo/open_meteo_ATL_2024-02_2025-12.csv",
                   open_meteo_csv("2024-02-01T00:00,80.5,290\n"))
        df = load_open_meteo(raiz=self.raiz)
        self.assertEqual(list(df.columns),
                         ["timestamp_utc", "airport", "wind_speed_250hPa", "wind_direction_250hPa", "station"])
        self.assertEqual(list(df["airport"]), ["ATL", "MCO", "MCO"])
        self.assertEqual(list(df["station"]), list(df["airport"]))
        self.assertEqual(str(df["timestamp_utc"].dt.tz), "UTC")
        self.assertEqual(df["wind_speed_250hPa"].tolist(), [80.5, 101.6, 90.0])

    def test_open_meteo_drops_every_unit_and_keeps_the_run_suffix(self):
        self.write("open_meteo/open_meteo_ATL_2024-02_2025-12.csv", (
            "latitude,longitude\n33.6,-84.4\n\n"
            "time,temperature_2m_previous_day1 (°C),weather_code_previous_day1 (wmo code),"
            "lifted_index_previous_day1 (),rain_previous_day1 (mm),wind_speed_250hPa (km/h)\n"
            "2024-02-01T00:00,12.5,3,-1.2,NaN,80.5\n"))
        df = load_open_meteo(raiz=self.raiz)
        self.assertEqual(list(df.columns), [
            "timestamp_utc", "airport", "temperature_2m_previous_day1", "weather_code_previous_day1",
            "lifted_index_previous_day1", "rain_previous_day1", "wind_speed_250hPa", "station"])
        self.assertEqual(df["lifted_index_previous_day1"].iloc[0], -1.2)
        self.assertTrue(pd.isna(df["rain_previous_day1"].iloc[0]))

    def test_open_meteo_without_header_names_the_file(self):
        self.write("open_meteo/open_meteo_ATL_2024-02_2025-12.csv", "latitude,longitude\n33.6,-84.4\n")
        with self.assertRaises(ValueError) as ctx:
            load_open_meteo(raiz=self.raiz)
        self.assertIn("open_meteo_ATL_2024-02_2025-12.csv", str(ctx.exception))

    def test_iem_columns_missing_as_na_and_station_from_name(self):
        self.write("iem/iem_MCO_2024-02_2025-12.csv",
                   iem_csv("MCO,2024-02-01 00:53,FEW,10.00\nMCO,2024-02-01 01:53,M,M\n"))
        df = load_iem(raiz=self.raiz)
        self.assertEqual(list(df.columns), ["station_icao", "time", "skyc1", "vsby", "station"])
        self.assertEqual(df["station"].unique().tolist(), ["MCO"])
        self.assertEqual(str(df["time"].dt.tz), "UTC")
        self.assertEqual(df["vsby"].dtype, "float64")
        self.assertTrue(pd.isna(df["vsby"].iloc[1]))
        self.assertTrue(pd.isna(df["skyc1"].iloc[1]))
        self.assertEqual(df["skyc1"].iloc[0], "FEW")

    def test_iem_trace_is_a_small_number_and_text_fields_stay_text(self):
        metar = "KORD 010051Z 36012KT 2SM -SN BR OVC008 M02/M03 A2990 RMK AO2 P0000"
        self.write("iem/iem_ORD_2024-02_2025-12.csv", (
            "station,valid,p01i,ice_accretion_1hr,wxcodes,skyc1,metar\n"
            f"ORD,2024-02-01 00:51,T,T,-SN BR,VV ,{metar}\n"
            "ORD,2024-02-01 01:51,0.02,M,M,OVC,M\n"
            "ORD,2024-02-01 02:51,M,0.00,BR,CLR,M\n"))
        df = load_iem(raiz=self.raiz)
        self.assertEqual(df["p01i"].dtype, "float64")
        self.assertEqual(df["p01i"].iloc[0], 0.0001)
        self.assertEqual(df["p01i"].iloc[1], 0.02)
        self.assertTrue(pd.isna(df["p01i"].iloc[2]))
        self.assertEqual(df["ice_accretion_1hr"].tolist()[0], 0.0001)
        self.assertEqual(df["wxcodes"].iloc[0], "-SN BR")
        self.assertTrue(pd.isna(df["wxcodes"].iloc[1]))
        self.assertEqual(df["skyc1"].iloc[0], "VV ")
        self.assertEqual(df["metar"].iloc[0], metar)

    def test_bts_months_reads_only_the_matching_files(self):
        self.write("bts/on_time_2024_02.csv", "FlightDate,Origin\n2024-02-01,ATL\n")
        self.write("bts/on_time_2025_02.csv", "FlightDate,Origin\n2025-02-03,MCO\n")
        # Un "CSV" ilegible: si se llegara a leer, la carga fallaría.
        (self.raiz / "raw" / "bts" / "on_time_2024_03.csv").mkdir()
        df = load_bts(months=[2], raiz=self.raiz)
        self.assertEqual(df["Origin"].tolist(), ["ATL", "MCO"])
        self.assertTrue(pd.api.types.is_datetime64_any_dtype(df["FlightDate"]))

    def test_bts_start_end_filter_by_year_and_month(self):
        self.write("bts/on_time_2024_02.csv", "FlightDate,Origin,Dest\n2024-02-01,ATL,DFW\n")
        self.write("bts/on_time_2025_01.csv", "FlightDate,Origin,Dest\n2025-01-03,ATL,MCO\n")
        self.write("bts/on_time_2025_02.csv", "FlightDate,Origin,Dest\n2025-02-03,ATL,BOS\n")
        df = load_bts(start="2024-02-01", end="2025-01-31", raiz=self.raiz)
        self.assertEqual(df["Dest"].tolist(), ["DFW", "MCO"])
        self.assertEqual(list(df.attrs["hubs"]), ["2024-02", "2025-01"])
        only = load_bts(start="2025-02", raiz=self.raiz, columns=["Dest"])
        self.assertEqual(sorted(only.columns), ["Dest", "FlightDate", "Origin"])
        with self.assertRaises(FileNotFoundError):
            load_bts(start="2026-06", raiz=self.raiz)

    def test_bts_months_without_files_name_the_months(self):
        self.write("bts/on_time_2024_02.csv", "FlightDate,Origin\n2024-02-01,ATL\n")
        with self.assertRaises(FileNotFoundError) as ctx:
            load_bts(months=[7], raiz=self.raiz)
        self.assertIn("[7]", str(ctx.exception))

    def test_bts_drop_leakage_removes_post_flight_columns(self):
        self.write("bts/on_time_2024_02.csv", "FlightDate,Origin,DepDelay\n2024-02-01,ATL,5\n")
        df = load_bts(drop_leakage=True, raiz=self.raiz)
        self.assertEqual(list(df.columns), ["FlightDate", "Origin"])

    def test_bts_keeps_only_departures_from_hubs(self):
        self.write("bts/on_time_2024_02.csv", "FlightDate,Origin\n2024-02-01,ATL\n2024-02-01,ABQ\n")
        df = load_bts(raiz=self.raiz)
        self.assertEqual(df["Origin"].tolist(), ["ATL"])
        self.assertEqual(df.attrs["hubs"], {"2024-02": {"leidos": 2, "quedan": 1, "fuera": 1}})

    def test_bts_hubs_none_keeps_every_origin(self):
        self.write("bts/on_time_2024_02.csv", "FlightDate,Origin\n2024-02-01,ATL\n2024-02-01,ABQ\n")
        df = load_bts(raiz=self.raiz, hubs=None)
        self.assertEqual(df["Origin"].tolist(), ["ATL", "ABQ"])
        self.assertEqual(df.attrs["hubs"], {"2024-02": {"leidos": 2, "quedan": 2, "fuera": 0}})

    def test_bts_reading_in_small_chunks_loses_no_rows(self):
        self.write("bts/on_time_2024_02.csv",
                   "FlightDate,Origin\n2024-02-01,ATL\n2024-02-01,ABQ\n2024-02-02,MCO\n2024-02-02,ABQ\n")
        self.write("bts/on_time_2024_03.csv", "FlightDate,Origin\n2024-03-01,BOI\n2024-03-01,ORD\n")
        with mock.patch.object(load_module, "BTS_CHUNK_ROWS", 1):
            df = load_bts(raiz=self.raiz)
        self.assertEqual(df["Origin"].tolist(), ["ATL", "MCO", "ORD"])
        self.assertEqual(df.attrs["hubs"], {
            "2024-02": {"leidos": 4, "quedan": 2, "fuera": 2},
            "2024-03": {"leidos": 2, "quedan": 1, "fuera": 1},
        })

    def test_bts_logs_the_hub_totals_once(self):
        self.write("bts/on_time_2024_02.csv", "FlightDate,Origin\n2024-02-01,ATL\n2024-02-01,ABQ\n")
        self.write("bts/on_time_2024_03.csv", "FlightDate,Origin\n2024-03-01,ORD\n")
        with self.assertLogs("src.data.load", "INFO") as logs:
            load_bts(raiz=self.raiz)
        self.assertEqual(len(logs.records), 1)
        message = logs.records[0].getMessage()
        for pieza in ("2 meses", "leídos 3", "quedan 2", "fuera 1"):
            self.assertIn(pieza, message)

    def test_missing_files_point_to_mount(self):
        for load in (load_bts, load_open_meteo, load_iem):
            with self.subTest(load=load.__name__):
                with self.assertRaises(FileNotFoundError) as ctx:
                    load(raiz=self.raiz)
                self.assertIn("python -m src.data mount", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
