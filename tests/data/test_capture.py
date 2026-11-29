import contextlib
import io
import tempfile
import unittest
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from src.data.capture import capture
from src.data.manifest import read_manifest, write_manifest
from src.data.sources import (
    BTS_URL, IEM_URL, IEM_VARIABLES, OPEN_METEO_HOURLY, OPEN_METEO_URL, bts_months, jobs_for, raw_row,
)
from tests.data.fakes import FakeSession
from tests.data.test_cli import run_cli

VERSION = "datos-v1"
FECHA_VIEJA = "2026-11-20T10:00:00Z"
AHORA = datetime(2026, 11, 28, 9, 30, tzinfo=timezone.utc)
FECHA_NUEVA = "2026-11-28T09:30:00Z"

# Cabeceras con todas las variables que se piden: el validador rechaza las que falten.
OM_BODY = (
    "latitude,longitude\n33.6,-84.4\n\n"
    "time," + ",".join(f"{v} (u)" for v in OPEN_METEO_HOURLY) + "\n"
    "2024-02-01T00:00," + ",".join("1.0" for _ in OPEN_METEO_HOURLY) + "\n"
).encode()
IEM_BODY = (
    "#DEBUG: Format Typ -> comma\n"
    "station,valid," + ",".join(IEM_VARIABLES) + "\n"
    "MCO,2024-02-01 00:53," + ",".join("M" for _ in IEM_VARIABLES) + "\n"
).encode()


def bts_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("On_Time.csv", "Year,FlightDate\n2024,2024-02-01\n")
    return buf.getvalue()


class CaptureTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "staging"
        self.manifest = self.root / "manifest.csv"

    def tearDown(self):
        self._tmp.cleanup()

    def run_capture(self, fuente, responses, version=VERSION):
        session = FakeSession(responses)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = capture(fuente, self.root, version, session_factory=lambda: session,
                           sleep=lambda s: None, now=lambda: AHORA)
        return code, out.getvalue(), err.getvalue(), session

    def put(self, job, fecha=FECHA_VIEJA):
        job.dest.parent.mkdir(parents=True, exist_ok=True)
        job.dest.write_bytes(OM_BODY)
        return raw_row(job, self.root, VERSION, fecha)

    def test_downloads_write_rows_with_version_and_utc_date(self):
        code, _, _, _ = self.run_capture("open_meteo", {OPEN_METEO_URL: [(200, OM_BODY)] * 20})
        self.assertEqual(code, 0)
        rows = read_manifest(self.manifest)
        self.assertEqual(len(rows), 20)
        self.assertEqual({(r.version, r.capa, r.fuente, r.fecha_extraccion) for r in rows},
                         {(VERSION, "raw", "open_meteo", FECHA_NUEVA)})

    def test_only_requested_source_is_downloaded(self):
        _, _, _, session = self.run_capture("open_meteo", {OPEN_METEO_URL: [(200, OM_BODY)] * 20})
        self.assertEqual({c["url"] for c in session.calls}, {OPEN_METEO_URL})
        self.assertEqual(sorted(p.name for p in (self.root / "raw").iterdir()), ["open_meteo"])

    def test_todo_captures_the_three_sources(self):
        responses = {BTS_URL.format(y=y, m=m): [(200, bts_zip())] for y, m in bts_months()}
        responses[OPEN_METEO_URL] = [(200, OM_BODY)] * 20
        responses[IEM_URL] = [(200, IEM_BODY)] * 20
        code, _, _, _ = self.run_capture("todo", responses)
        self.assertEqual(code, 0)
        rows = read_manifest(self.manifest)
        self.assertEqual(len(rows), 64)
        self.assertEqual({r.fuente for r in rows}, {"bts", "open_meteo", "iem"})

    def test_other_version_in_destino_exits_2_without_downloading(self):
        first = jobs_for("open_meteo", self.root)[0]
        write_manifest(self.manifest, [self.put(first)])
        code, _, err, session = self.run_capture("open_meteo", {OPEN_METEO_URL: []}, version="datos-v2")
        self.assertEqual(code, 2)
        self.assertEqual(session.calls, [])
        self.assertIn("datos-v1", err)
        self.assertIn("datos-v2", err)

    def test_resume_keeps_the_row_of_a_file_already_there(self):
        first = jobs_for("open_meteo", self.root)[0]
        write_manifest(self.manifest, [self.put(first)])
        code, _, _, session = self.run_capture("open_meteo", {OPEN_METEO_URL: [(200, OM_BODY)] * 19})
        self.assertEqual(code, 0)
        self.assertEqual(len(session.calls), 19)
        rows = {r.ruta_local: r for r in read_manifest(self.manifest)}
        self.assertEqual(len(rows), 20)
        self.assertEqual(rows[first.dest.relative_to(self.root).as_posix()].fecha_extraccion, FECHA_VIEJA)

    def test_file_already_there_without_row_gets_a_new_row(self):
        first = jobs_for("open_meteo", self.root)[0]
        self.put(first)
        code, _, _, session = self.run_capture("open_meteo", {OPEN_METEO_URL: [(200, OM_BODY)] * 19})
        self.assertEqual(code, 0)
        self.assertEqual(len(session.calls), 19)
        rows = {r.ruta_local: r for r in read_manifest(self.manifest)}
        self.assertEqual(rows[first.dest.relative_to(self.root).as_posix()].fecha_extraccion, FECHA_NUEVA)

    def test_failure_exits_1_and_names_the_command_to_resume(self):
        failed = jobs_for("open_meteo", self.root)[0].dest
        responses = {OPEN_METEO_URL: [(404, b"")] + [(200, OM_BODY)] * 19}
        code, out, _, _ = self.run_capture("open_meteo", responses)
        self.assertEqual(code, 1)
        self.assertEqual(len(read_manifest(self.manifest)), 19)
        self.assertIn(f"python -m src.data capture open_meteo --version {VERSION} --destino {self.root}", out)
        self.assertEqual(out.count(str(failed)), 1)

    def test_success_points_to_check(self):
        _, out, _, _ = self.run_capture("open_meteo", {OPEN_METEO_URL: [(200, OM_BODY)] * 20})
        self.assertIn(f"python -m src.data check --raiz {self.root}", out)

    def test_interrupt_keeps_rows_of_finished_sources(self):
        responses = {BTS_URL.format(y=y, m=m): [(200, bts_zip())] for y, m in bts_months()}
        responses[OPEN_METEO_URL] = [(200, OM_BODY)] * 20
        responses[IEM_URL] = [(200, KeyboardInterrupt())]
        with self.assertRaises(KeyboardInterrupt):
            self.run_capture("todo", responses)
        rows = read_manifest(self.manifest)
        self.assertEqual({r.fuente for r in rows}, {"bts", "open_meteo"})
        self.assertEqual(len(rows), 44)


class CaptureCliTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_version_is_required(self):
        with self.assertRaises(SystemExit) as ctx:
            run_cli(["capture", "--destino", str(self.root)])
        self.assertEqual(ctx.exception.code, 2)

    def test_cli_passes_source_version_and_destino(self):
        job = jobs_for("iem", self.root)[0]
        job.dest.parent.mkdir(parents=True)
        job.dest.write_bytes(IEM_BODY)
        write_manifest(self.root / "manifest.csv", [raw_row(job, self.root, "datos-v1", FECHA_VIEJA)])
        code, _, err = run_cli(["capture", "iem", "--version", "datos-v2", "--destino", str(self.root)])
        self.assertEqual(code, 2)
        self.assertIn("datos-v2", err)


if __name__ == "__main__":
    unittest.main()
