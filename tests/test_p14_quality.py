import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from config import FEATURE_AVAILABILITY
from src.freeze import _compact, _decision_rows, months_between, split_of
from src.quality import evaluate_batch, scorecard, write_report

X_COLS = list(FEATURE_AVAILABILITY)


def _frame(n=200):
    rng = np.random.default_rng(0)
    frame = pd.DataFrame({c: rng.normal(size=n) for c in X_COLS})
    frame["Reporting_Airline"], frame["Origin"], frame["Dest"] = "DL", "ATL", "BOS"
    frame["FlightDate"] = pd.Timestamp("2024-03-01")
    frame["Flight_Number_Reporting_Airline"] = np.arange(n)
    frame["CRSDep_utc"] = pd.Timestamp("2024-03-01T12:00Z") + pd.to_timedelta(np.arange(n), unit="min")
    frame["CRSArr_utc"] = frame["CRSDep_utc"] + pd.Timedelta(hours=2)
    frame["binary_delay"] = pd.array(rng.random(n) < 0.2, dtype="Int8")
    return frame


def _counts(n=200, **over):
    c = {"bts_leidos": 400, "cuarentena_hora": 0, "vuelos_hub": n + 5, "cancelados": 4, "desviados": 1,
         "operados": n, "sin_etiqueta_multiclase": 0, "pronostico_anulado_tras_corte": 0,
         "con_metar_origen": n, "con_pronostico_origen": n, "vecino_anterior": True, "vecino_siguiente": True}
    c.update(over)
    return c


class ScorecardTests(unittest.TestCase):
    def test_clean_batch_is_accepted(self):
        b = evaluate_batch(_frame(), _counts(), "2024-03", "train", X_COLS)
        self.assertEqual(b.decision, "ACEPTAR", [r for r in b.rules if not r["ok"]])

    def test_duplicates_or_missing_timezone_quarantine_the_batch(self):
        dup = pd.concat([_frame(), _frame().head(1)], ignore_index=True)
        self.assertEqual(evaluate_batch(dup, _counts(), "2024-03", "train", X_COLS).decision, "CUARENTENA")
        self.assertEqual(evaluate_batch(_frame(), _counts(cuarentena_hora=3), "2024-03", "train", X_COLS).decision,
                         "CUARENTENA")

    def test_low_coverage_notifies_or_quarantines(self):
        self.assertEqual(evaluate_batch(_frame(), _counts(con_metar_origen=198), "2024-03", "train", X_COLS).decision,
                         "NOTIFICAR")
        self.assertEqual(evaluate_batch(_frame(), _counts(con_metar_origen=150), "2024-03", "train", X_COLS).decision,
                         "CUARENTENA")

    def test_expected_missing_values_do_not_warn(self):
        frame = _frame()
        frame["temperature_2m_previous_day1_dest"] = np.nan   # destino fuera de los hubs (H5)
        frame["recent_delay_median"] = np.nan                  # ventana vacía (H7)
        self.assertEqual(evaluate_batch(frame, _counts(), "2024-03", "train", X_COLS).decision, "ACEPTAR")
        frame["tmpf_metar_origin"] = np.nan
        self.assertEqual(evaluate_batch(frame, _counts(), "2024-03", "train", X_COLS).decision, "NOTIFICAR")

    def test_outcome_rules_are_not_applied_to_test(self):
        b = evaluate_batch(_frame(), _counts(), "2025-03", "test", X_COLS)
        self.assertNotIn("W6", {r["id"] for r in b.rules})
        self.assertIsNone(b.metrics["prevalencia"])

    def test_report_and_scorecard(self):
        batches = [evaluate_batch(_frame(), _counts(), "2024-03", "train", X_COLS),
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


class FreezeHelpersTests(unittest.TestCase):
    def test_each_month_goes_to_its_split(self):
        self.assertEqual(split_of("2024-02"), "train")
        self.assertEqual(split_of("2025-01"), "train")
        self.assertEqual(split_of("2025-02"), "test")
        self.assertEqual(split_of("2026-01"), "test")
        self.assertIsNone(split_of("2026-02"))
        self.assertEqual(len(months_between("2024-02-01", "2026-01-31")), 24)

    def test_decision_log_accounts_for_every_row(self):
        c = _counts()
        rows = _decision_rows("2024-03", c, "ACEPTAR")
        removed = sum(r["filas_quitadas"] for r in rows)
        self.assertEqual(c["bts_leidos"] - removed, c["operados"])
        self.assertIn("lote", {r["paso"] for r in _decision_rows("2024-03", c, "CUARENTENA")})

    def test_compact_keeps_target_precision(self):
        frame = pd.DataFrame({"ArrDelay": [1.5], "tmpf_metar_origin": [70.25]})
        out = _compact(frame)
        self.assertEqual(out["ArrDelay"].dtype, np.float64)
        self.assertEqual(out["tmpf_metar_origin"].dtype, np.float32)


if __name__ == "__main__":
    unittest.main()
