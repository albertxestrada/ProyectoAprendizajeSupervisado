import hashlib
import tempfile
import unittest
from pathlib import Path

from src.data.manifest import (
    COLUMNS,
    ManifestRow,
    asset_name,
    merge_rows,
    params_text,
    read_manifest,
    verify_file,
    write_manifest,
)


def make_row(capa="raw", ruta_local="raw/bts/on_time_2024_02.csv", version="datos-v1", **overrides):
    values = {
        "version": version,
        "capa": capa,
        "fuente": "bts",
        "asset": asset_name(capa, ruta_local),
        "ruta_local": ruta_local,
        "bytes": 10,
        "sha256": "0" * 64,
        "url_origen": "https://example.org/x.zip",
        "parametros": params_text({}),
        "fecha_extraccion": "2026-11-27",
    }
    values.update(overrides)
    return ManifestRow(**values)


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_asset_name_prefixes_layer(self):
        self.assertEqual(asset_name("raw", "raw/bts/on_time_2024_02.csv"), "raw.on_time_2024_02.csv")
        self.assertEqual(
            asset_name("curated", "curated/bts_2024-02.parquet"), "curated.bts_2024-02.parquet"
        )

    def test_params_text_is_stable(self):
        self.assertEqual(params_text({"b": 1, "a": [3, 4]}), '{"a":[3,4],"b":1}')

    def test_round_trip_and_header(self):
        rows = [
            make_row(),
            make_row(
                ruta_local="raw/open_meteo/open_meteo_ATL_2024-02_2025-12.csv",
                fuente="open_meteo",
                parametros=params_text({"hourly": "wind_speed_250hPa", "dirección": "°"}),
            ),
        ]
        path = self.tmp / "manifest.csv"
        write_manifest(path, rows)
        self.assertEqual(path.read_text(encoding="utf-8").splitlines()[0], ",".join(COLUMNS))
        self.assertEqual(set(read_manifest(path)), set(rows))
        self.assertFalse(path.with_name(path.name + ".part").exists())

    def test_rows_are_sorted_by_layer_and_path(self):
        rows = [
            make_row(ruta_local="raw/bts/on_time_2024_03.csv"),
            make_row(capa="curated", ruta_local="curated/bts_2024-03.parquet"),
            make_row(ruta_local="raw/bts/on_time_2024_02.csv"),
            make_row(capa="curated", ruta_local="curated/bts_2024-02.parquet"),
        ]
        path = self.tmp / "manifest.csv"
        write_manifest(path, rows)
        self.assertEqual(
            [(r.capa, r.ruta_local) for r in read_manifest(path)],
            [
                ("curated", "curated/bts_2024-02.parquet"),
                ("curated", "curated/bts_2024-03.parquet"),
                ("raw", "raw/bts/on_time_2024_02.csv"),
                ("raw", "raw/bts/on_time_2024_03.csv"),
            ],
        )

    def test_duplicate_asset_is_rejected(self):
        path = self.tmp / "manifest.csv"
        write_manifest(path, [make_row(), make_row(sha256="1" * 64)])
        with self.assertRaises(ValueError):
            read_manifest(path)

    def test_mixed_versions_are_rejected(self):
        path = self.tmp / "manifest.csv"
        write_manifest(
            path,
            [make_row(), make_row(ruta_local="raw/bts/on_time_2024_03.csv", version="datos-v2")],
        )
        with self.assertRaises(ValueError):
            read_manifest(path)

    def test_verify_file(self):
        path = self.tmp / "datos.bin"
        content = b"0123456789"
        path.write_bytes(content)
        digest = hashlib.sha256(content).hexdigest()
        self.assertTrue(verify_file(path, len(content), digest))
        path.write_bytes(b"0123456780")
        self.assertFalse(verify_file(path, len(content), digest))
        path.write_bytes(content + b"!")
        self.assertFalse(verify_file(path, len(content), digest))

    def test_merge_rows_new_wins(self):
        keep = make_row(ruta_local="raw/bts/on_time_2024_03.csv")
        old_same = make_row(sha256="1" * 64)
        new_same = make_row(sha256="2" * 64)
        merged = merge_rows([keep, old_same], [new_same])
        self.assertEqual(set(merged), {keep, new_same})
        self.assertEqual(len(merged), 2)


if __name__ == "__main__":
    unittest.main()
