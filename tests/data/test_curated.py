import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from src.data.curated import curated_rows
from src.data.mount import fetch_jobs


def _setup(tmp: Path, dirty=False, sha=None, version="datos-v2"):
    data = tmp / "data"
    parquet = data / "processed" / "splits" / "desarrollo_2024-02.parquet"
    parquet.parent.mkdir(parents=True)
    parquet.write_bytes(b"PAR1 fake")
    run = {"created_utc": "2026-12-01T00:00:00Z", "git_commit": "abc123", "git_cambios_sin_confirmar": dirty,
           "data_version": version,
           "salidas": [{"archivo": "data/processed/splits/desarrollo_2024-02.parquet", "mes": "2024-02",
                        "conjunto": "desarrollo", "filas": 3, "decision": "ACEPTAR",
                        "sha256": sha or hashlib.sha256(b"PAR1 fake").hexdigest()}]}
    path = tmp / "run_manifest.json"
    path.write_text(json.dumps(run), encoding="utf-8")
    return path, data


class CuratedRowsTests(unittest.TestCase):
    def test_rows_land_where_the_code_reads_them(self):
        with tempfile.TemporaryDirectory() as t:
            run, data = _setup(Path(t))
            (r,) = curated_rows(run, "datos-v2", root=Path(t), data_dir=data)
            self.assertEqual((r.capa, r.version, r.ruta_local), ("curated", "datos-v2",
                                                                 "processed/splits/desarrollo_2024-02.parquet"))
            self.assertEqual(r.asset, "curated.desarrollo_2024-02.parquet")
            self.assertEqual(json.loads(r.parametros)["git_commit"], "abc123")
            (job,) = fetch_jobs([r], "curated", data)
            self.assertEqual(job.dest, data / "processed" / "splits" / "desarrollo_2024-02.parquet")

    def test_refuses_an_irreproducible_or_changed_freeze(self):
        with tempfile.TemporaryDirectory() as t:
            for kwargs in ({"dirty": True}, {"dirty": None}, {"sha": "0" * 64}, {"version": "datos-v1"}):
                with self.subTest(**kwargs), tempfile.TemporaryDirectory() as t:
                    run, data = _setup(Path(t), **kwargs)
                    with self.assertRaises(ValueError):
                        curated_rows(run, "datos-v2", root=Path(t), data_dir=data)


if __name__ == "__main__":
    unittest.main()
