import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from config import DEV_SPLIT, FEATURE_AVAILABILITY, FLIGHT_KEY
from src.dataset import QUARANTINE_COLUMNS, _quarantine_rows, key_conflicts, load_fold, load_frozen
from src.freeze import _compact, _decision_rows, months_between, split_of
from src.quality import evaluate_batch, scorecard, write_report

X_COLS = list(FEATURE_AVAILABILITY)


def _frame(n=200):
    rng = np.random.default_rng(0)
    frame = pd.DataFrame({c: rng.normal(size=n) for c in X_COLS})
    frame["Reporting_Airline"], frame["Origin"], frame["Dest"] = "DL", "ATL", "BOS"
    frame["FlightDate"] = pd.Timestamp("2024-03-01")
    frame["Flight_Number_Reporting_Airline"] = np.arange(n)
    frame["OriginAirportID"] = 10397
    frame["CRSDep_utc"] = pd.Timestamp("2024-03-01T12:00Z") + pd.to_timedelta(np.arange(n), unit="min")
    frame["CRSArr_utc"] = frame["CRSDep_utc"] + pd.Timedelta(hours=2)
    frame["binary_delay"] = pd.array(rng.random(n) < 0.2, dtype="Int8")
    frame["ArrDelay"] = np.where(frame["binary_delay"] == 1, 30.0, -5.0)
    frame["delay_label"] = np.where(frame["binary_delay"] == 1, "carrier", "on_time")
    return frame


def _counts(n=200, **over):
    c = {"bts_leidos": 400, "cuarentena_hora": 0, "vuelos_hub": n + 5, "cancelados": 4, "desviados": 1,
         "operados": n, "cuarentena_etiqueta": 0, "conflictos_clave_hubs": 0, "pronostico_anulado_tras_corte": 0,
         "con_metar_origen": n, "con_pronostico_origen": n, "vecino_anterior": True, "vecino_siguiente": True}
    c.update(over)
    return c


class ScorecardTests(unittest.TestCase):
    def test_clean_batch_is_accepted(self):
        b = evaluate_batch(_frame(), _counts(), "2024-03", DEV_SPLIT, X_COLS)
        self.assertEqual(b.decision, "ACEPTAR", [r for r in b.rules if not r["ok"]])

    def test_duplicates_or_missing_timezone_quarantine_the_batch(self):
        dup = pd.concat([_frame(), _frame().head(1)], ignore_index=True)
        self.assertEqual(evaluate_batch(dup, _counts(), "2024-03", DEV_SPLIT, X_COLS).decision, "CUARENTENA")
        self.assertEqual(evaluate_batch(_frame(), _counts(cuarentena_hora=3), "2024-03", DEV_SPLIT, X_COLS).decision,
                         "CUARENTENA")

    def test_key_conflict_is_caught_even_if_rows_differ(self):
        """A04: misma clave de negocio, otro destino. Con la clave ampliada de antes pasaba."""
        frame = _frame()
        clash = frame.head(1).assign(Dest="LAS")
        b = evaluate_batch(pd.concat([frame, clash], ignore_index=True), _counts(), "2024-03", DEV_SPLIT, X_COLS)
        failed = {r["id"]: r["valor"] for r in b.rules if not r["ok"]}
        self.assertEqual(failed, {"C6": 2})   # no es duplicado exacto (C3), sí conflicto de clave (C6)
        self.assertEqual(b.decision, "CUARENTENA")

    def test_missing_labels_quarantine_the_batch(self):
        """A01: ninguna fila sin etiqueta puede quedar en splits/."""
        frame = _frame()
        frame.loc[3, "delay_label"] = None
        b = evaluate_batch(frame, _counts(), "2024-03", DEV_SPLIT, X_COLS)
        self.assertEqual(b.decision, "CUARENTENA")
        self.assertEqual([r["valor"] for r in b.rules if r["id"] == "C7"], ["delay_label 1"])

    def test_label_quarantine_count_is_absolute_and_applies_to_test(self):
        """A01: 1 entre 300.000 no se redondea a 0, y el conteo vale también en test."""
        b = evaluate_batch(_frame(), _counts(cuarentena_etiqueta=1, operados=300_000), "2025-11", "test", X_COLS)
        (w7,) = [r for r in b.rules if r["id"] == "W7"]
        self.assertEqual((w7["valor"], w7["ok"]), ("1 de 300,000", True))
        b = evaluate_batch(_frame(), _counts(cuarentena_etiqueta=11), "2025-11", "test", X_COLS)
        self.assertEqual(b.decision, "NOTIFICAR")   # 11 de 200 supera el 0,1 %

    def test_low_coverage_notifies_or_quarantines(self):
        self.assertEqual(evaluate_batch(_frame(), _counts(con_metar_origen=198), "2024-03", DEV_SPLIT, X_COLS).decision,
                         "NOTIFICAR")
        self.assertEqual(evaluate_batch(_frame(), _counts(con_metar_origen=150), "2024-03", DEV_SPLIT, X_COLS).decision,
                         "CUARENTENA")

    def test_expected_missing_values_do_not_warn(self):
        frame = _frame()
        frame["temperature_2m_previous_day1_dest"] = np.nan   # destino fuera de los hubs (H5)
        frame["recent_delay_median"] = np.nan                  # ventana vacía (H7)
        self.assertEqual(evaluate_batch(frame, _counts(), "2024-03", DEV_SPLIT, X_COLS).decision, "ACEPTAR")
        frame["tmpf_metar_origin"] = np.nan
        self.assertEqual(evaluate_batch(frame, _counts(), "2024-03", DEV_SPLIT, X_COLS).decision, "NOTIFICAR")

    def test_outcome_rules_are_not_applied_to_test(self):
        b = evaluate_batch(_frame(), _counts(), "2025-03", "test", X_COLS)
        self.assertNotIn("W6", {r["id"] for r in b.rules})
        self.assertIsNone(b.metrics["prevalencia"])

    def test_report_and_scorecard(self):
        batches = [evaluate_batch(_frame(), _counts(), "2024-03", DEV_SPLIT, X_COLS),
                   evaluate_batch(_frame(), _counts(cuarentena_hora=1), "2025-03", "test", X_COLS)]
        card = scorecard(batches)
        self.assertEqual(set(card["decision"]), {"ACEPTAR", "CUARENTENA"})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "quality_report.md"
            write_report(batches, path, {"created_utc": "x", "raiz": "data", "data_version": "datos-v2",
                                         "git_commit": "abc", "scorecard": "s.csv", "manifest": "m.json"})
            text = path.read_text(encoding="utf-8")
            self.assertIn("**CUARENTENA**", text)
            self.assertIn("8. **Representatividad.**", text)
            self.assertIn("OriginAirportID", text)


class FreezeHelpersTests(unittest.TestCase):
    def test_each_month_goes_to_its_split(self):
        self.assertEqual(split_of("2024-02"), "desarrollo")
        self.assertEqual(split_of("2025-01"), "desarrollo")
        self.assertEqual(split_of("2025-02"), "test")
        self.assertEqual(split_of("2026-01"), "test")
        self.assertIsNone(split_of("2026-02"))
        self.assertEqual(len(months_between("2024-02-01", "2026-01-31")), 24)

    def test_decision_log_accounts_for_every_row(self):
        c = _counts(cuarentena_etiqueta=2)
        rows = _decision_rows("2024-03", c, "ACEPTAR")
        removed = sum(r["filas_quitadas"] for r in rows)
        self.assertEqual(c["bts_leidos"] - removed, c["operados"] - 2)   # lo que queda es lo congelado
        self.assertIn("cuarentena de etiqueta", {r["paso"] for r in rows})
        rows = _decision_rows("2024-03", c, "CUARENTENA")
        self.assertEqual(sum(r["filas_quitadas"] for r in rows), c["bts_leidos"])   # el lote entero sale

    def test_quarantine_rows_keep_key_and_reason(self):
        flights = pd.DataFrame({"Reporting_Airline": ["F9", "F9", "DL"], "Flight_Number_Reporting_Airline": [3237] * 3,
                                "FlightDate": pd.Timestamp("2026-01-04"), "OriginAirportID": 12478,
                                "Origin": "JFK", "Dest": ["CVG", "LAS", "ATL"], "CRSDepTime": 659, "otra": 1})
        self.assertEqual(key_conflicts(flights), 2)   # F9 3237 a CVG y a LAS: H20
        q = _quarantine_rows(flights.head(1), "P5 etiqueta", "missing_delay_cause")
        self.assertEqual(list(q.columns), QUARANTINE_COLUMNS)
        self.assertEqual(q.loc[0, ["paso", "motivo"]].tolist(), ["P5 etiqueta", "missing_delay_cause"])
        self.assertTrue(set(FLIGHT_KEY) <= set(q.columns))

    def test_compact_keeps_target_precision(self):
        frame = pd.DataFrame({"ArrDelay": [1.5], "tmpf_metar_origin": [70.25]})
        out = _compact(frame)
        self.assertEqual(out["ArrDelay"].dtype, np.float64)
        self.assertEqual(out["tmpf_metar_origin"].dtype, np.float32)


class LoadFrozenTests(unittest.TestCase):
    """Parquet de juguete: un vuelo por día, con su fecha, en cada mes de los dos conjuntos."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        for conjunto, start, end in (("desarrollo", "2024-02-01", "2025-01-31"), ("test", "2025-02-01", "2026-01-31")):
            days = pd.date_range(start, end, freq="D")
            frame = pd.DataFrame({"FlightDate": days, "x": np.arange(len(days), dtype=np.float32)})
            for month, part in frame.groupby(frame["FlightDate"].dt.strftime("%Y-%m")):
                part.to_parquet(self.dir / f"{conjunto}_{month}.parquet", index=False)

    def tearDown(self):
        self.tmp.cleanup()

    def test_reads_a_whole_split_in_month_order(self):
        dev = load_frozen("desarrollo", splits_dir=self.dir)
        self.assertEqual(len(dev), 366)   # feb-2024 a ene-2025, con el 29 de febrero
        self.assertTrue(dev["FlightDate"].is_monotonic_increasing)
        self.assertEqual(list(load_frozen("test", months=["2025-03"], columns=["x"], splits_dir=self.dir).columns),
                         ["x"])

    def test_missing_or_foreign_months_fail(self):
        (self.dir / "desarrollo_2024-07.parquet").unlink()
        with self.assertRaises(FileNotFoundError):
            load_frozen("desarrollo", splits_dir=self.dir)
        with self.assertRaises(ValueError):
            load_frozen("desarrollo", months=["2025-03"], splits_dir=self.dir)
        with self.assertRaises(ValueError):
            load_frozen("train", splits_dir=self.dir)

    def test_fold_matches_the_plan_and_skips_the_gap_day(self):
        train, val = load_fold("corte_1", columns=["x"], splits_dir=self.dir)
        self.assertEqual((train["FlightDate"].min(), train["FlightDate"].max()),
                         (pd.Timestamp("2024-02-01"), pd.Timestamp("2024-03-30")))
        self.assertEqual((val["FlightDate"].min(), val["FlightDate"].max()),
                         (pd.Timestamp("2024-04-01"), pd.Timestamp("2024-04-30")))
        self.assertNotIn(pd.Timestamp("2024-03-31"), set(train["FlightDate"]) | set(val["FlightDate"]))

    def test_test_set_needs_explicit_opening(self):
        with self.assertRaises(PermissionError):
            load_fold("final", splits_dir=self.dir)
        train, test = load_fold("final", abrir_test=True, splits_dir=self.dir)
        self.assertEqual(train["FlightDate"].max(), pd.Timestamp("2025-01-30"))
        self.assertEqual((test["FlightDate"].min(), len(test)), (pd.Timestamp("2025-02-01"), 365))


if __name__ == "__main__":
    unittest.main()
