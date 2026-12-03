import tempfile
import unittest
from pathlib import Path

import pandas as pd

from config import FEATURES_ALLOWED
from src.data.checks import check_complete, check_curated_schema, missing_features
from src.data.manifest import write_manifest
from src.data.sources import FUENTES, bts_job, jobs_for, raw_row


class CheckCompleteTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def put(self, job, data: bytes):
        job.dest.parent.mkdir(parents=True, exist_ok=True)
        job.dest.write_bytes(data)
        return raw_row(job, self.root, "datos-v1", "2026-11-20T10:00:00+00:00")

    def test_full_raw_set_is_complete(self):
        rows = [
            self.put(job, f"{job.fuente} {job.dest.name}".encode())
            for f in FUENTES
            for job in jobs_for(f, self.root)
        ]
        write_manifest(self.root / "manifest.csv", rows)
        self.assertEqual(len(rows), 64)
        self.assertEqual(check_complete(self.root), [])

    def test_check_complete_reports_missing_and_empty(self):
        write_manifest(self.root / "manifest.csv", [])
        empty = bts_job(2024, 3, self.root)
        empty.dest.parent.mkdir(parents=True)
        empty.dest.write_bytes(b"")
        problems = check_complete(self.root)
        self.assertIn("falta raw/bts/on_time_2024_02.csv", problems)
        self.assertIn("vacío raw/bts/on_time_2024_03.csv", problems)

    def test_check_complete_reports_mismatch_and_missing_row(self):
        job = bts_job(2024, 2, self.root)
        row = self.put(job, b"csv original")
        write_manifest(self.root / "manifest.csv", [row])
        job.dest.write_bytes(b"csv cambiado")
        self.put(bts_job(2024, 3, self.root), b"csv sin fila")
        problems = check_complete(self.root)
        self.assertIn("no coincide raw/bts/on_time_2024_02.csv", problems)
        self.assertIn("sin fila raw/bts/on_time_2024_03.csv", problems)

    def test_missing_manifest_is_a_problem(self):
        self.assertIn("falta manifest.csv", check_complete(self.root))


class CheckCuratedSchemaTest(unittest.TestCase):
    """H32: un Parquet congelado antes de ampliar FEATURES_ALLOWED tiene que detectarse."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.splits = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def put(self, name, columns):
        pd.DataFrame({c: [0.0] for c in columns}).to_parquet(self.splits / name, index=False)

    def test_complete_parquets_pass(self):
        self.put("desarrollo_2024-02.parquet", [*FEATURES_ALLOWED, "ArrDelay", "FlightDate"])
        self.put("test_2025-02.parquet", FEATURES_ALLOWED)
        self.assertEqual(check_curated_schema(self.splits), [])

    def test_missing_variable_is_reported_by_name(self):
        self.put("desarrollo_2024-02.parquet", FEATURES_ALLOWED)
        self.put("test_2025-02.parquet", sorted(FEATURES_ALLOWED - {"recent_delay_was_missing"}))
        problems = check_curated_schema(self.splits)
        self.assertEqual(len(problems), 1)
        self.assertIn("test_2025-02.parquet", problems[0])
        self.assertIn("recent_delay_was_missing", problems[0])

    def test_empty_folder_is_a_problem(self):
        self.assertEqual(len(check_curated_schema(self.splits)), 1)

    def test_missing_features_is_sorted(self):
        self.assertEqual(missing_features(["a"], {"c", "a", "b"}), ["b", "c"])


if __name__ == "__main__":
    unittest.main()
