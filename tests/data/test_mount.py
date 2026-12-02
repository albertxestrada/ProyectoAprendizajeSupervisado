import unittest
from pathlib import Path

import config
from src.data.manifest import ManifestRow
from src.data.mount import DEFAULT_DESTINO, DEFAULT_MANIFEST, fetch_jobs, release_url


def row(capa: str, ruta: str, fuente: str = "bts", nbytes: int = 10, sha: str = "a" * 64) -> ManifestRow:
    return ManifestRow(
        version="datos-v1",
        capa=capa,
        fuente=fuente,
        asset=f"{capa}.{Path(ruta).name}",
        ruta_local=ruta,
        bytes=nbytes,
        sha256=sha,
        url_origen="",
        parametros="{}",
        fecha_extraccion="2026-11-20T10:00:00+00:00",
    )


ROWS = [
    row("raw", "raw/bts/on_time_2024_02.csv"),
    row("raw", "raw/iem/iem_ATL_2024-02_2025-12.csv", fuente="iem"),
    row("curated", "curated/bts_2024-02.parquet", nbytes=1234, sha="b" * 64),
]


class FetchTest(unittest.TestCase):
    def test_release_url(self):
        self.assertEqual(
            release_url("datos-v1", "raw.on_time_2024_02.csv"),
            "https://github.com/albertxestrada/ProyectoAprendizajeSupervisado/releases/download/datos-v1/raw.on_time_2024_02.csv",
        )

    def test_fetch_jobs_filters_layer(self):
        destino = Path("/tmp/destino")
        self.assertEqual(len(fetch_jobs(ROWS, "curated", destino)), 1)
        self.assertEqual(len(fetch_jobs(ROWS, "raw", destino)), 2)
        self.assertEqual(len(fetch_jobs(ROWS, "todo", destino)), 3)

    def test_fetch_jobs_rejects_unknown_layer(self):
        with self.assertRaises(ValueError):
            fetch_jobs(ROWS, "curado", Path("/tmp/destino"))

    def test_fetch_jobs_carry_expected_hash(self):
        destino = Path("/tmp/destino")
        [job] = fetch_jobs(ROWS, "curated", destino)
        self.assertEqual(job.dest, destino / "curated/bts_2024-02.parquet")
        self.assertEqual(job.expected_sha256, "b" * 64)
        self.assertEqual(job.expected_bytes, 1234)
        self.assertEqual(job.url, release_url("datos-v1", "curated.bts_2024-02.parquet"))
        self.assertEqual(job.fuente, "bts")

    def test_default_paths_are_absolute_under_project_data(self):
        self.assertTrue(DEFAULT_DESTINO.is_absolute())
        self.assertEqual(DEFAULT_DESTINO, config.DATA_DIR)
        self.assertEqual(DEFAULT_MANIFEST, config.DATA_DIR / "manifest.csv")


if __name__ == "__main__":
    unittest.main()
