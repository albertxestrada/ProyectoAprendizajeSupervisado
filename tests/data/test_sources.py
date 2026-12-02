import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from src.data.manifest import asset_name, describe_file, params_text
from src.data.sources import (
    FUENTES,
    HUB_COORDS,
    IEM_VARIABLES,
    OPEN_METEO_HOURLY,
    SOURCE_SETTINGS,
    bts_job,
    bts_months,
    extract_first_csv,
    full_url,
    iem_job,
    jobs_for,
    open_meteo_job,
    period_tag,
    raw_row,
    validate_bts_csv,
    validate_iem_csv,
    validate_open_meteo_csv,
)

OPEN_METEO_SAMPLE = (
    "latitude,longitude,elevation,utc_offset_seconds,timezone,timezone_abbreviation\n"
    "33.6407,-84.4277,308.0,0,GMT,GMT\n"
    "\n"
    "time," + ",".join(f"{v} (u)" for v in OPEN_METEO_HOURLY) + "\n"
    "2024-02-01T00:00," + ",".join("1.0" for _ in OPEN_METEO_HOURLY) + "\n"
)
BTS_SAMPLE = (
    '"Year","Quarter","Month","DayofMonth","DayOfWeek","FlightDate","Reporting_Airline"\n'
    '2024,1,2,1,4,2024-02-01,"AA"\n'
)
IEM_HEADER = "station,valid," + ",".join(IEM_VARIABLES) + "\n"
IEM_SAMPLE = (
    "#DEBUG: Format Typ    -> comma\n"
    + IEM_HEADER
    + "MCO,2024-03-01 00:00," + ",".join("M" for _ in IEM_VARIABLES) + "\n"
)


def zip_bytes(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        for name, content in members.items():
            zf.writestr(name, content)
    return buffer.getvalue()


class SourcesTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def rel(self, job):
        return job.dest.relative_to(self.root).as_posix()

    def test_period_tag(self):
        self.assertEqual(period_tag("2024-02-01", "2025-12-31"), "2024-02_2025-12")

    def test_bts_months(self):
        m = bts_months()
        self.assertEqual((len(m), m[0], m[-1]), (24, (2024, 2), (2026, 1)))

    def test_bts_job(self):
        j = bts_job(2024, 2, self.root)
        self.assertEqual(
            j.url,
            "https://transtats.bts.gov/PREZIP/"
            "On_Time_Reporting_Carrier_On_Time_Performance_1987_present_2024_2.zip",
        )
        self.assertEqual(self.rel(j), "raw/bts/on_time_2024_02.csv")
        self.assertEqual(j.fuente, "bts")
        self.assertIs(j.unpack, extract_first_csv)
        self.assertIs(j.validate, validate_bts_csv)

    def test_extract_first_csv_copies_member_bytes(self):
        member = b'"FlightDate"\r\n2024-02-01,\xc3\xb1\r\n'
        zipped = self.root / "descarga.zip"
        zipped.write_bytes(zip_bytes({"readme.html": b"<html></html>", "a.CSV": member, "b.csv": b"otro\n"}))
        out = self.root / "on_time.csv"
        extract_first_csv(zipped, out)
        self.assertEqual(out.read_bytes(), member)

    def test_extract_first_csv_rejects_bad_zips(self):
        html = self.root / "html.zip"
        html.write_text("<html><body>Not found</body></html>", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "html.zip"):
            extract_first_csv(html, self.root / "a.csv")
        no_csv = self.root / "sin_csv.zip"
        no_csv.write_bytes(zip_bytes({"readme.html": b"<html></html>"}))
        with self.assertRaisesRegex(ValueError, "sin_csv.zip"):
            extract_first_csv(no_csv, self.root / "b.csv")

    def test_open_meteo_params(self):
        j = open_meteo_job("ATL", self.root)
        lat, lon = HUB_COORDS["ATL"]
        self.assertEqual(
            j.params,
            {
                "latitude": lat,
                "longitude": lon,
                "start_date": "2024-02-01",
                "end_date": "2026-02-01",  # un día más que DATA_END (B6, H9)
                "hourly": ",".join(OPEN_METEO_HOURLY),
                "timezone": "UTC",
                "format": "csv",
            },
        )
        self.assertEqual(j.url, "https://previous-runs-api.open-meteo.com/v1/forecast")
        self.assertEqual(self.rel(j), "raw/open_meteo/open_meteo_ATL_2024-02_2026-01.csv")
        self.assertEqual(j.fuente, "open_meteo")

    def test_open_meteo_hourly_is_day1_surface_only(self):
        # Sin las siete que vienen vacías con previous_day1 en todo el periodo
        # (snow_depth, cloud_cover_low/mid/high, visibility, convective_inhibition,
        # freezing_level_height). Sin viento a 250 hPa: con previous_day1 no existe
        # y el del mismo día es fuga (D16).
        day1 = [
            "temperature_2m", "relative_humidity_2m", "dew_point_2m", "apparent_temperature",
            "precipitation", "rain", "showers", "snowfall", "weather_code", "pressure_msl",
            "surface_pressure", "cloud_cover", "wind_speed_10m", "wind_direction_10m",
            "wind_gusts_10m", "cape", "lifted_index",
        ]
        self.assertEqual(
            OPEN_METEO_HOURLY,
            [f"{v}_previous_day1" for v in day1],
        )

    def test_open_meteo_pace_fits_the_free_limits(self):
        # Peso de Open-Meteo: max(1, variables/10) × max(1, días/14) por llamada.
        j = open_meteo_job("ATL", self.root)
        days = 732  # 2024-02-01 a 2026-02-01, con el día de más (B6)
        weight = max(1, len(j.params["hourly"].split(",")) / 10) * max(1, days / 14)
        settings = SOURCE_SETTINGS["open_meteo"]
        self.assertEqual(settings["workers"], 1)
        self.assertLessEqual(60 / settings["pause"] * weight, 600)  # por minuto
        self.assertLessEqual(len(jobs_for("open_meteo", self.root)) * weight, 5000)  # por hora

    def test_iem_asks_for_every_asos_field(self):
        self.assertEqual(
            IEM_VARIABLES,
            [
                "tmpf", "dwpf", "relh", "drct", "sknt", "p01i", "alti", "mslp", "vsby", "gust",
                "skyc1", "skyc2", "skyc3", "skyc4", "skyl1", "skyl2", "skyl3", "skyl4",
                "wxcodes", "ice_accretion_1hr", "ice_accretion_3hr", "ice_accretion_6hr",
                "peak_wind_gust", "peak_wind_drct", "peak_wind_time", "feel", "metar", "snowdepth",
            ],
        )

    def test_iem_params(self):
        j = iem_job("MCO", self.root)
        self.assertEqual(
            j.params,
            {
                "station": "KMCO",
                "data": IEM_VARIABLES,
                "year1": 2024,
                "month1": 2,
                "day1": 1,
                "year2": 2026,
                "month2": 2,
                "day2": 1,
                "tz": "UTC",
                "format": "comma",
                "latlon": "no",
                "elev": "no",
                "missing": "M",
                "trace": "T",
                "report_type": [3, 4],
            },
        )
        self.assertEqual(j.url, "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py")
        self.assertEqual(self.rel(j), "raw/iem/iem_MCO_2024-02_2026-01.csv")
        self.assertEqual(j.fuente, "iem")

    def test_iem_station_is_the_icao_of_the_reference_table(self):
        # B6: «K» + IATA falla fuera del territorio continental y donde el ICAO no repite el IATA.
        cases = {"ANC": "PANC", "HNL": "PHNL", "SJU": "TJSJ", "GUM": "PGUM", "AZA": "KIWA", "ATL": "KATL"}
        for iata, icao in cases.items():
            with self.subTest(iata=iata):
                self.assertEqual(iem_job(iata, self.root).params["station"], icao)
                self.assertEqual(self.rel(iem_job(iata, self.root)), f"raw/iem/iem_{iata}_2024-02_2026-01.csv")

    def test_unknown_airport_fails_loudly(self):
        with self.assertRaisesRegex(ValueError, "XXX"):
            iem_job("XXX", self.root)

    def test_open_meteo_outside_the_hubs_uses_the_reference_coordinates(self):
        lat, lon = open_meteo_job("ANC", self.root).params["latitude"], open_meteo_job("ANC", self.root).params["longitude"]
        self.assertAlmostEqual(lat, 61.179004)
        self.assertAlmostEqual(lon, -149.992561)

    def test_full_url_repeats_list_params(self):
        url = full_url(iem_job("MCO", self.root))
        self.assertTrue(url.startswith("https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?"))
        self.assertIn("data=tmpf&data=dwpf&data=relh", url)
        self.assertEqual(url.count("data="), len(IEM_VARIABLES))
        self.assertIn("report_type=3&report_type=4", url)
        self.assertEqual(full_url(bts_job(2024, 2, self.root)), bts_job(2024, 2, self.root).url)

    def test_validators_accept_samples(self):
        om = self.root / "om.csv"
        om.write_text(OPEN_METEO_SAMPLE, encoding="utf-8")
        validate_open_meteo_csv(om)

        iem = self.root / "iem.csv"
        iem.write_text(IEM_SAMPLE, encoding="utf-8")
        validate_iem_csv(iem)

        bts = self.root / "bts.csv"
        bts.write_text(BTS_SAMPLE, encoding="utf-8")
        validate_bts_csv(bts)

    def test_validators_reject_bodies_without_data(self):
        om = self.root / "om_error.csv"
        om.write_text('{"error":true,"reason":"Parameter not supported"}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "om_error.csv"):
            validate_open_meteo_csv(om)

        iem = self.root / "iem_vacio.csv"
        iem.write_text("#DEBUG: Format Typ    -> comma\n" + IEM_HEADER, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "iem_vacio.csv"):
            validate_iem_csv(iem)

        bts = self.root / "bts_cabecera.csv"
        bts.write_text(BTS_SAMPLE.splitlines()[0] + "\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "bts_cabecera.csv"):
            validate_bts_csv(bts)
        otro = self.root / "bts_otro.csv"
        otro.write_text("x,y\n1,2\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "bts_otro.csv"):
            validate_bts_csv(otro)

    def test_validators_reject_headers_missing_requested_fields(self):
        # IEM ignora en silencio un campo que no conoce: la cabecera lo delata.
        iem = self.root / "iem_corto.csv"
        iem.write_text("station,valid,skyc1,vsby\nMCO,2024-03-01 00:00,BKN,10.00\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "iem_corto.csv.*tmpf"):
            validate_iem_csv(iem)

        om = self.root / "om_corto.csv"
        om.write_text(OPEN_METEO_SAMPLE.replace(f",{OPEN_METEO_HOURLY[0]} (u)", ""), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, f"om_corto.csv.*{OPEN_METEO_HOURLY[0]}"):
            validate_open_meteo_csv(om)

    def test_all_expected_assets_are_unique(self):
        jobs = [j for f in FUENTES for j in jobs_for(f, self.root)]
        names = {asset_name("raw", self.rel(j)) for j in jobs}
        self.assertEqual((len(jobs), len(names)), (64, 64))

    def test_raw_row(self):
        job = bts_job(2024, 2, self.root)
        job.dest.parent.mkdir(parents=True)
        job.dest.write_text(BTS_SAMPLE, encoding="utf-8")
        row = raw_row(job, self.root, "datos-v1", "2026-11-27T10:00:00Z")
        size, sha = describe_file(job.dest)
        self.assertEqual(row.asset, "raw.on_time_2024_02.csv")
        self.assertEqual(row.capa, "raw")
        self.assertEqual(row.fuente, "bts")
        self.assertEqual(row.ruta_local, "raw/bts/on_time_2024_02.csv")
        self.assertEqual((row.bytes, row.sha256), (size, sha))
        self.assertEqual(row.parametros, params_text(job.params or {}))
        self.assertEqual(row.url_origen, full_url(job))
        self.assertEqual((row.version, row.fecha_extraccion), ("datos-v1", "2026-11-27T10:00:00Z"))


if __name__ == "__main__":
    unittest.main()
