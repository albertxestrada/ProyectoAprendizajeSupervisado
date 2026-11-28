import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from src.data.__main__ import main
from src.data.manifest import write_manifest
from src.data.sources import FUENTES, bts_job, jobs_for, raw_row

FECHA = "2026-11-20T10:00:00+00:00"


def run_cli(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class CliTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.manifest = self.root / "manifest.csv"

    def tearDown(self):
        self._tmp.cleanup()

    def put(self, job, data: bytes):
        job.dest.parent.mkdir(parents=True, exist_ok=True)
        job.dest.write_bytes(data)
        return raw_row(job, self.root, "datos-v1", FECHA)

    def mount(self, *extra: str):
        return run_cli(["mount", *extra, "--destino", str(self.root), "--manifiesto", str(self.manifest)])

    def test_mount_default_layer_is_raw(self):
        write_manifest(self.manifest, [self.put(bts_job(2024, 2, self.root), b"ya descargado")])
        code, out, _ = self.mount()
        self.assertEqual(code, 0)
        self.assertIn("esperados 1 ", out)
        self.assertIn("ya estaban 1 ", out)

    def test_mount_curated_selects_only_that_layer(self):
        write_manifest(self.manifest, [self.put(bts_job(2024, 2, self.root), b"ya descargado")])
        code, out, _ = self.mount("curated")
        self.assertEqual(code, 0)
        self.assertIn("esperados 0 ", out)

    def test_mount_elsewhere_leaves_the_manifest_for_check(self):
        destino = self.root / "aparte"
        job = bts_job(2024, 2, destino)
        job.dest.parent.mkdir(parents=True, exist_ok=True)
        job.dest.write_bytes(b"ya descargado")
        write_manifest(self.manifest, [raw_row(job, destino, "datos-v1", FECHA)])
        code, _, _ = run_cli(["mount", "--destino", str(destino), "--manifiesto", str(self.manifest)])
        self.assertEqual(code, 0)
        copia = destino / "manifest.csv"
        self.assertTrue(copia.is_file(), "mount no dejó manifest.csv en el destino")
        self.assertEqual(copia.read_bytes(), self.manifest.read_bytes())

    def test_mount_without_manifest_fails(self):
        code, _, err = self.mount()
        self.assertEqual(code, 1)
        self.assertIn("error:", err)

    def test_check_reports_problems(self):
        code, out, _ = run_cli(["check", "--raiz", str(self.root)])
        self.assertEqual(code, 1)
        self.assertIn("falta manifest.csv", out)
        self.assertIn(f"problemas en {self.root.resolve()}", out)

    def test_check_complete_set(self):
        rows = [self.put(job, job.dest.name.encode()) for f in FUENTES for job in jobs_for(f, self.root)]
        write_manifest(self.manifest, rows)
        code, out, _ = run_cli(["check", "--raiz", str(self.root)])
        self.assertEqual(code, 0)
        self.assertIn(f"completo: {self.root.resolve()}", out)


if __name__ == "__main__":
    unittest.main()
