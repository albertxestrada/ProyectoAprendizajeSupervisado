import contextlib
import hashlib
import io
import tempfile
import unittest
from pathlib import Path

import requests

from src.data.transfer import Job, run_jobs
from tests.data.fakes import FakeSession

URL = "https://example.org/datos.csv"
BODY = b"time,valor\n2024-02-01T00:00,1\n"


def digest(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


class FakeBar:
    """Barra de prueba: anota su nombre, su total y cuántos bytes avanzó."""

    def __init__(self, desc: str, total: int | None):
        self.desc, self.total, self.n = desc, total, 0

    def update(self, n: int) -> None:
        self.n += n

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class TransferTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.dest = self.tmp / "sub" / "datos.csv"
        self.sleeps = []

    def tearDown(self):
        self._tmp.cleanup()

    def run_with(self, jobs, responses, **kwargs):
        session = FakeSession(responses)
        summary = run_jobs(
            jobs, session_factory=lambda: session, sleep=self.sleeps.append, **kwargs
        )
        return summary, session

    def part_files(self):
        return list(self.tmp.rglob("*.part"))

    def test_success_renames_part(self):
        summary, _ = self.run_with([Job(URL, self.dest)], {URL: [(200, BODY)]})
        self.assertEqual(len(summary.ok), 1)
        self.assertEqual(self.dest.read_bytes(), BODY)
        self.assertEqual(self.part_files(), [])

    def test_retries_on_503_then_succeeds(self):
        summary, _ = self.run_with(
            [Job(URL, self.dest)], {URL: [(503, b""), (503, b""), (200, BODY)]}
        )
        self.assertEqual(len(summary.ok), 1)
        self.assertEqual(self.sleeps, [2.0, 4.0])

    def test_gives_up_after_retries(self):
        summary, session = self.run_with([Job(URL, self.dest)], {URL: [(503, b"")] * 5})
        self.assertEqual(len(summary.failed), 1)
        self.assertEqual(len(session.calls), 5)
        self.assertEqual(self.sleeps, [2.0, 4.0, 8.0, 16.0])
        self.assertFalse(self.dest.exists())
        self.assertEqual(self.part_files(), [])

    def test_retries_when_connection_drops_mid_download(self):
        cut = requests.exceptions.ChunkedEncodingError("conexión cortada")
        summary, _ = self.run_with([Job(URL, self.dest)], {URL: [(200, cut), (200, BODY)]})
        self.assertEqual(len(summary.ok), 1)
        self.assertEqual(self.dest.read_bytes(), BODY)
        self.assertEqual(self.sleeps, [2.0])
        self.assertEqual(self.part_files(), [])

    def test_404_fails_without_retry(self):
        summary, session = self.run_with([Job(URL, self.dest)], {URL: [(404, b"")]})
        self.assertEqual(len(summary.failed), 1)
        self.assertEqual(len(session.calls), 1)

    def test_hash_mismatch_leaves_no_file(self):
        job = Job(URL, self.dest, expected_bytes=len(BODY), expected_sha256="0" * 64)
        summary, _ = self.run_with([job], {URL: [(200, BODY)]})
        self.assertEqual(len(summary.failed), 1)
        self.assertFalse(self.dest.exists())
        self.assertEqual(self.part_files(), [])

    def test_validator_rejection_leaves_no_file(self):
        def reject(path):
            raise ValueError(f"{path.name}: sin datos")

        summary, _ = self.run_with([Job(URL, self.dest, validate=reject)], {URL: [(200, BODY)]})
        self.assertEqual(len(summary.failed), 1)
        self.assertIn("sin datos", summary.failed[0][1])
        self.assertFalse(self.dest.exists())
        self.assertEqual(self.part_files(), [])

    def test_unpack_writes_unpacked_bytes_and_checks_them(self):
        def reverse(src, dst):
            dst.write_bytes(src.read_bytes()[::-1])

        unpacked = BODY[::-1]
        seen = []
        job = Job(
            URL,
            self.dest,
            unpack=reverse,
            expected_bytes=len(unpacked),
            expected_sha256=digest(unpacked),
            validate=lambda path: seen.append(path.read_bytes()),
        )
        summary, _ = self.run_with([job], {URL: [(200, BODY)]})
        self.assertEqual(len(summary.ok), 1)
        self.assertEqual(self.dest.read_bytes(), unpacked)
        self.assertEqual(seen, [unpacked])
        self.assertEqual(self.part_files(), [])

    def test_unpack_error_fails_without_retry_and_leaves_nothing(self):
        def broken(src, dst):
            raise ValueError(f"{src.name}: no es un ZIP")

        summary, session = self.run_with([Job(URL, self.dest, unpack=broken)], {URL: [(200, BODY)]})
        self.assertEqual(len(summary.failed), 1)
        self.assertIn("no es un ZIP", summary.failed[0][1])
        self.assertEqual(len(session.calls), 1)
        self.assertFalse(self.dest.exists())
        self.assertEqual(self.part_files(), [])

    def test_stale_part_file_is_replaced(self):
        self.dest.parent.mkdir(parents=True)
        self.dest.with_name(self.dest.name + ".part").write_bytes(b"basura")
        summary, _ = self.run_with([Job(URL, self.dest)], {URL: [(200, BODY)]})
        self.assertEqual(len(summary.ok), 1)
        self.assertEqual(self.dest.read_bytes(), BODY)
        self.assertEqual(self.part_files(), [])

    def test_existing_valid_file_is_skipped(self):
        self.dest.parent.mkdir(parents=True)
        self.dest.write_bytes(BODY)
        job = Job(URL, self.dest, expected_bytes=len(BODY), expected_sha256=digest(BODY))
        summary, session = self.run_with([job], {URL: []})
        self.assertEqual(len(summary.skipped), 1)
        self.assertEqual(len(session.calls), 0)

    def test_existing_file_with_wrong_hash_is_downloaded_again(self):
        self.dest.parent.mkdir(parents=True)
        self.dest.write_bytes(b"viejo")
        job = Job(URL, self.dest, expected_bytes=len(BODY), expected_sha256=digest(BODY))
        summary, _ = self.run_with([job], {URL: [(200, BODY)]})
        self.assertEqual(len(summary.ok), 1)
        self.assertEqual(self.dest.read_bytes(), BODY)

    def test_exit_code_and_report_name_missing_file(self):
        urls = [f"https://example.org/{n}.csv" for n in range(3)]
        jobs = [Job(u, self.tmp / f"{n}.csv") for n, u in enumerate(urls)]
        responses = {urls[0]: [(200, BODY)], urls[1]: [(404, b"")], urls[2]: [(200, BODY)]}
        summary, _ = self.run_with(jobs, responses)
        self.assertEqual(summary.exit_code, 1)
        report = summary.report()
        self.assertIn("esperados 3 · descargados 2 · ya estaban 0 · fallidos 1", report)
        self.assertIn("FALTA", report)
        self.assertIn("1.csv", report)

    def test_parallel_runs_all_jobs(self):
        urls = [f"https://example.org/{n}.csv" for n in range(6)]
        jobs = [Job(u, self.tmp / f"{n}.csv") for n, u in enumerate(urls)]
        summary, _ = self.run_with(jobs, {u: [(200, BODY)] for u in urls}, workers=4)
        self.assertEqual(len(summary.ok), 6)
        self.assertEqual(summary.exit_code, 0)

    def run_with_bars(self, jobs, responses, **kwargs):
        bars = []

        def bar(desc, total):
            bars.append(FakeBar(desc, total))
            return bars[-1]

        self.run_with(jobs, responses, bar=bar, **kwargs)
        return {b.desc: (b.total, b.n) for b in bars}

    def test_progress_counts_checked_then_downloaded_bytes(self):
        nuevo = b"otro cuerpo, mas largo que el primero\n"
        self.dest.parent.mkdir(parents=True)
        self.dest.write_bytes(BODY)
        ya = Job(URL, self.dest, expected_bytes=len(BODY), expected_sha256=digest(BODY))
        falta = Job(URL + "?2", self.tmp / "nuevo.csv", expected_bytes=len(nuevo), expected_sha256=digest(nuevo))
        bars = self.run_with_bars([ya, falta], {URL + "?2": [(200, nuevo)]}, workers=2)
        self.assertEqual(bars, {"comprobando": (len(BODY), len(BODY)), "bajando": (len(nuevo), len(nuevo))})

    def test_progress_does_not_count_a_dropped_attempt(self):
        cut = requests.exceptions.ChunkedEncodingError("conexión cortada")
        job = Job(URL, self.dest, expected_bytes=len(BODY), expected_sha256=digest(BODY))
        bars = self.run_with_bars([job], {URL: [(200, cut), (200, BODY)]})
        self.assertEqual(bars["bajando"], (len(BODY), len(BODY)))

    def test_progress_total_is_unknown_without_expected_bytes(self):
        bars = self.run_with_bars([Job(URL, self.dest)], {URL: [(200, BODY)]})
        self.assertEqual(bars["bajando"], (None, len(BODY)))

    def test_default_bar_is_silent_when_stderr_is_not_a_terminal(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            summary, _ = self.run_with([Job(URL, self.dest)], {URL: [(200, BODY)]})
        self.assertEqual(len(summary.ok), 1)
        self.assertEqual(err.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
