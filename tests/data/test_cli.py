import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.data.__main__ import main
from src.data.manifest import write_manifest
from src.data.sources import FUENTES, bts_job, iem_job, jobs_for, raw_row
from src.data.transfer import Summary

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

    def leftover(self, ruta: str) -> Path:
        path = self.root / ruta
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"de otra version")
        return path

    def test_mount_deletes_capture_files_the_version_does_not_ship(self):
        write_manifest(self.manifest, [self.put(iem_job("ATL", self.root), b"ya descargado")])
        sobra = self.leftover("raw/iem/iem_ATL_2024-02_2025-12.csv")
        code, out, _ = self.mount()
        self.assertEqual(code, 0)
        self.assertFalse(sobra.exists(), "mount dejó un archivo que datos-v1 no trae")
        self.assertIn(str(sobra), out)
        self.assertIn("borrados 1 archivos que datos-v1 no trae", out)

    def test_mount_deletes_every_other_file_in_the_source_folder(self):
        write_manifest(self.manifest, [self.put(iem_job("ATL", self.root), b"ya descargado")])
        ajenos = [self.leftover(r) for r in ("raw/iem/asos_metar_2024.csv",
                                             "raw/iem/iem_SFO_2024-02_2026-01 copy.csv",
                                             "raw/iem/iem_ATL_2024-02_2026-01.csv.part",
                                             "raw/iem/viejo/nota.txt")]
        code, out, _ = self.mount()
        self.assertEqual(code, 0)
        self.assertEqual([p for p in ajenos if p.exists()], [])
        self.assertIn("borrados 4 archivos que datos-v1 no trae", out)

    def test_mount_keeps_gitkeep_and_whatever_is_outside_the_version_folders(self):
        write_manifest(self.manifest, [self.put(iem_job("ATL", self.root), b"ya descargado")])
        quedan = [self.leftover(r) for r in ("raw/iem/.gitkeep",
                                             "raw/download_data.py",
                                             "raw/open_meteo/wind_250hPa_2024.csv",
                                             "curated/vuelos.parquet")]
        code, out, _ = self.mount()
        self.assertEqual(code, 0)
        self.assertEqual([p for p in quedan if not p.exists()], [])
        self.assertNotIn("borrados", out)

    def test_mount_deletes_nothing_if_a_download_failed(self):
        job = iem_job("ATL", self.root)
        write_manifest(self.manifest, [self.put(job, b"ya descargado")])
        sobra = self.leftover("raw/iem/iem_ATL_2024-02_2025-12.csv")
        fallo = Summary(expected=1, failed=[(job, "HTTP 503")])
        with mock.patch("src.data.__main__.run_jobs", return_value=fallo):
            code, out, _ = self.mount()
        self.assertEqual(code, 1)
        self.assertTrue(sobra.exists(), "mount borró con una descarga fallida")
        self.assertNotIn("borrados", out)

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
