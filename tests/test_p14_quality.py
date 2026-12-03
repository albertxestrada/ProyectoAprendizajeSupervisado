import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from config import DEV_SPLIT, FEATURE_AVAILABILITY, FLIGHT_KEY
from src.dataset import (QUARANTINE_COLUMNS, _quarantine_rows, _split_p4_quarantine, impossible_duration,
                         key_conflicts, load_fold, load_frozen)
from src.freeze import REMOVED, _compact, _decision_rows, idempotency_checks, months_between, split_of
from src.quality import (DIMENSIONS, SCORECARD_COLUMNS, evaluate_batch, frame_signature, group_tables, scorecard,
                         write_report)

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
    frame["CRSElapsedTime"] = 120.0
    frame["metar_age_min_origin"] = 30.0
    frame["binary_delay"] = pd.array(rng.random(n) < 0.2, dtype="Int8")
    frame["delay_label"] = np.where(frame["binary_delay"] == 1, "Delay_NAS", "OnTime")
    frame["ArrDelay"] = np.where(frame["binary_delay"] == 1, 30.0, -5.0)
    return frame


def _failed(batch):
    return {r["control"] for r in batch.rules if r["status"] == "FAIL"}


def _counts(n=200, **over):
    c = {"bts_leidos": 400, "cuarentena_hora": 0, "vuelos_hub": n + 5, "cancelados": 4, "desviados": 1,
         "operados": n, "cuarentena_etiqueta": 0, "conflictos_clave_hubs": 0, "pronostico_anulado_tras_corte": 0,
         "con_metar_origen": n, "con_pronostico_origen": n, "vecino_anterior": True, "vecino_siguiente": True}
    c.update(over)
    return c


class ScorecardTests(unittest.TestCase):
    def test_clean_batch_is_accepted(self):
        b = evaluate_batch(_frame(), _counts(), "2024-03", DEV_SPLIT, X_COLS)
        self.assertEqual(b.decision, "ACEPTAR", _failed(b))

    def test_scorecard_follows_the_playbook_schema(self):
        card = scorecard([evaluate_batch(_frame(), _counts(), "2024-03", DEV_SPLIT, X_COLS)])
        self.assertTrue(set(SCORECARD_COLUMNS) <= set(card.columns))
        self.assertTrue(set(card["dimension"]) <= set(DIMENSIONS))
        self.assertEqual(set(card["status"]), {"PASS"})
        self.assertFalse(card[SCORECARD_COLUMNS].isna().any().any())

    def test_missing_labels_quarantine_the_batch(self):
        """A01: ninguna fila sin etiqueta puede quedar en splits/, tampoco en test."""
        frame = _frame()
        frame.loc[3, "delay_label"] = None
        b = evaluate_batch(frame, _counts(), "2025-03", "test", X_COLS)
        self.assertEqual((b.decision, _failed(b)), ("CUARENTENA", {"C7"}))
        (c7,) = [r for r in b.rules if r["control"] == "C7"]
        self.assertEqual((c7["observed"], c7["detail"]), (1, "delay_label 1"))

    def test_key_conflict_is_caught_even_if_rows_differ(self):
        """A04: misma clave de negocio, otro destino. No es duplicado exacto (C3), sí conflicto de clave (C6)."""
        frame = _frame()
        clash = frame.head(1).assign(Dest="LAS")
        b = evaluate_batch(pd.concat([frame, clash], ignore_index=True), _counts(), "2024-03", DEV_SPLIT, X_COLS)
        self.assertEqual(_failed(b), {"C6"})
        (c6,) = [r for r in b.rules if r["control"] == "C6"]
        self.assertEqual(c6["observed"], 2)
        self.assertEqual(b.decision, "CUARENTENA")

    def test_exact_duplicate_is_also_a_key_conflict(self):
        exact = pd.concat([_frame(), _frame().head(1)], ignore_index=True)
        self.assertEqual(_failed(evaluate_batch(exact, _counts(), "2024-03", DEV_SPLIT, X_COLS)), {"C3", "C6"})

    def test_external_accuracy_and_timeliness_warn(self):
        frame = _frame()
        frame.loc[:1, "CRSElapsedTime"] = 60.0       # 2 de 200 no cuadran con BTS: 99 %
        frame.loc[:9, "metar_age_min_origin"] = 200.0
        self.assertEqual(_failed(evaluate_batch(frame, _counts(), "2024-03", DEV_SPLIT, X_COLS)), {"W8", "W9"})

    def test_label_quarantine_count_is_absolute_and_applies_to_test(self):
        """A01: 1 entre 300.000 no se redondea a 0, y el conteo vale también en test."""
        b = evaluate_batch(_frame(), _counts(cuarentena_etiqueta=1, operados=300_000), "2025-11", "test", X_COLS)
        (w7,) = [r for r in b.rules if r["control"] == "W7"]
        self.assertEqual((w7["observed"], w7["threshold"], w7["status"], w7["detail"]), (1, 300, "PASS", "1 de 300,000"))
        b = evaluate_batch(_frame(), _counts(cuarentena_etiqueta=1), "2025-11", "test", X_COLS)
        self.assertEqual((_failed(b), b.decision), ({"W7"}, "NOTIFICAR"))   # 1 de 200 supera el 0,1 %

    def test_duplicates_or_missing_timezone_quarantine_the_batch(self):
        dup = pd.concat([_frame(), _frame().head(1)], ignore_index=True)
        self.assertEqual(evaluate_batch(dup, _counts(), "2024-03", DEV_SPLIT, X_COLS).decision, "CUARENTENA")
        self.assertEqual(evaluate_batch(_frame(), _counts(cuarentena_hora=3), "2024-03", DEV_SPLIT, X_COLS).decision,
                         "CUARENTENA")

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
        controls = {r["control"] for r in b.rules}
        self.assertFalse({"W6", "W10"} & controls)
        self.assertIn("W7", controls)   # cuenta filas sin etiqueta, no su valor (D22)
        self.assertIsNone(b.metrics["prevalencia"])

    def test_report_and_scorecard(self):
        batches = [evaluate_batch(_frame(), _counts(), "2024-03", DEV_SPLIT, X_COLS),
                   evaluate_batch(_frame(), _counts(cuarentena_hora=1), "2025-03", "test", X_COLS)]
        card = scorecard(batches)
        self.assertEqual(set(card["decision"]), {"ACEPTAR", "CUARENTENA"})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "quality_report.md"
            write_report(batches, path, {"created_utc": "x", "raiz": "data", "data_version": "datos-v2",
                                         "git_commit": "abc", "scorecard": "s.csv", "manifest": "m.json",
                                         "contract_version": "2.0", "checks": {"idempotent": True, "detalle": "ok"}})
            text = path.read_text(encoding="utf-8")
            self.assertIn("**CUARENTENA**", text)
            for i, dim in enumerate(DIMENSIONS, 1):
                self.assertIn(f"{i}. **{dim}**", text)
            self.assertIn("## Idempotencia", text)
            self.assertIn("OriginAirportID", text)

    def test_relative_representation_by_faa_size(self):
        # Población: 3 vuelos desde ATL (large) y 1 desde ABI (nonhub); congelados, solo los de ATL.
        population = pd.DataFrame({"Origin": ["ATL", "ATL", "ATL", "ABI"], "Reporting_Airline": ["DL"] * 4})
        b = evaluate_batch(_frame(), _counts(), "2024-03", DEV_SPLIT, X_COLS, population=population)
        table = group_tables([b])
        self.assertAlmostEqual(table.loc["large", "representacion"], 1 / 0.75)
        self.assertEqual(table.loc["nonhub", "representacion"], 0.0)
        self.assertEqual(table.loc["nonhub", "aeropuertos_muestra"], 0)

    def test_signature_is_stable_and_sensitive(self):
        frame = _frame()
        self.assertEqual(frame_signature(frame), frame_signature(frame.copy()))
        changed = frame.copy()
        changed.loc[0, "ArrDelay"] = 1.0
        self.assertNotEqual(frame_signature(frame), frame_signature(changed))
        self.assertNotEqual(frame_signature(frame), frame_signature(frame.astype({"ArrDelay": "float32"})))

    def test_idempotency_checks(self):
        forecast = pd.DataFrame({"precipitation_previous_day1": [1.0], "rain_previous_day1": [1.0],
                                 "showers_previous_day1": [0.0], "snowfall_previous_day1": [0.0],
                                 "rain_reconstructed": [0]})
        self.assertTrue(idempotency_checks(forecast, lambda: ("2024-03", "a", "a"))["idempotent"])
        self.assertFalse(idempotency_checks(forecast, lambda: ("2024-03", "a", "b"))["idempotent"])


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
        self.assertEqual(set(rows[0]), {"mes", "step", "policy", "affected_rows", "result"})
        removed = lambda rows: sum(r["affected_rows"] for r in rows if r["result"].startswith(REMOVED))  # noqa: E731
        self.assertEqual(c["bts_leidos"] - removed(rows), c["operados"] - 2)   # lo que queda es lo congelado
        self.assertIn("cuarentena de etiqueta", {r["step"] for r in rows})
        rows = _decision_rows("2024-03", c, "CUARENTENA")
        self.assertEqual(removed(rows), c["bts_leidos"])   # el lote entero sale

    def test_decision_log_accounts_for_duration_quarantine(self):
        """A09: la cuarentena de duración sale antes de la población y el cuadre se mantiene."""
        c = _counts(cuarentena_duracion=3, cuarentena_etiqueta=1)
        rows = _decision_rows("2024-03", c, "ACEPTAR")
        removed = sum(r["affected_rows"] for r in rows if r["result"].startswith(REMOVED))
        self.assertEqual(c["bts_leidos"] - removed, c["operados"] - 1)
        (dur,) = [r for r in rows if r["step"] == "cuarentena de duración"]
        self.assertEqual(dur["affected_rows"], 3)
        (pop,) = [r for r in rows if r["step"] == "población"]
        self.assertEqual(pop["affected_rows"], 400 - 3 - c["vuelos_hub"])

    def test_duration_quarantine_does_not_fail_c1(self):
        """C1 cuenta solo la zona horaria: la cuarentena de duración no tumba el mes."""
        b = evaluate_batch(_frame(), _counts(cuarentena_duracion=2), "2024-03", DEV_SPLIT, X_COLS)
        self.assertEqual(b.decision, "ACEPTAR", _failed(b))
        (w3,) = [r for r in b.rules if r["control"] == "W3"]
        self.assertEqual(w3["detail"], "2 en la cuarentena de duración")

    def test_impossible_duration_rule(self):
        dep = pd.Timestamp("2024-03-01T12:00Z")
        timed = pd.DataFrame({
            "CRSDep_utc": [dep] * 5,
            "CRSArr_utc": [dep + pd.Timedelta(hours=h) for h in (2, 19.5, 20, 0, 3)],
            "CRSElapsedTime": [120, 1170, 1200, 0, -5],
        })
        reason = impossible_duration(timed)
        self.assertTrue(reason.iloc[:2].isna().all())   # 19,5 h justas aún valen
        self.assertEqual(reason.iloc[2:].tolist(),
                         ["duracion_mayor_19.5h", "duracion_no_positiva", "duracion_no_positiva"])

    def test_p4_quarantine_separates_time_and_duration(self):
        dep = pd.Timestamp("2024-03-01T12:00Z")
        timed = pd.DataFrame({
            "Reporting_Airline": ["DL"] * 3, "Flight_Number_Reporting_Airline": [1, 2, 3],
            "FlightDate": pd.Timestamp("2024-03-01"), "OriginAirportID": 10397,
            "Origin": "ATL", "Dest": "BOS", "CRSDepTime": 700,
            "CRSDep_utc": [dep, dep, pd.NaT],
            "CRSArr_utc": [dep + pd.Timedelta(hours=2), dep + pd.Timedelta(hours=30), pd.NaT],
            "CRSElapsedTime": [120, 1800, 120],
            "time_quarantine": [False, False, True],
            "time_quarantine_reason": [None, None, "missing_airport_timezone"],
        })
        kept, counts, q = _split_p4_quarantine(timed, read=3)
        self.assertEqual(kept["Flight_Number_Reporting_Airline"].tolist(), [1])
        self.assertEqual((counts["cuarentena_hora"], counts["cuarentena_duracion"]), (1, 1))
        self.assertEqual(list(q.columns), QUARANTINE_COLUMNS)
        self.assertEqual(sorted(zip(q["paso"], q["motivo"])),
                         [("P4 duración", "duracion_mayor_19.5h"), ("P4 hora UTC", "missing_airport_timezone")])

    def test_p4_quarantine_takes_incomplete_keys(self):
        """H30: un vuelo sin Flight_Number va a la cuarentena con su motivo, sin inventar el ID."""
        dep = pd.Timestamp("2024-08-25T12:00Z")
        timed = pd.DataFrame({
            "Reporting_Airline": ["F9", "F9"], "Flight_Number_Reporting_Airline": [1.0, np.nan],
            "FlightDate": pd.Timestamp("2024-08-25"), "OriginAirportID": 13303,
            "Origin": "MIA", "Dest": "ATL", "CRSDepTime": 700,
            "CRSDep_utc": [dep, dep], "CRSArr_utc": [dep + pd.Timedelta(hours=2)] * 2,
            "CRSElapsedTime": [120, 120],
            "time_quarantine": [False, False], "time_quarantine_reason": [None, None],
        })
        kept, counts, q = _split_p4_quarantine(timed, read=2)
        self.assertEqual(kept["Flight_Number_Reporting_Airline"].tolist(), [1.0])
        self.assertEqual(counts["cuarentena_clave"], 1)
        self.assertEqual(q[["paso", "motivo"]].values.tolist(), [["P4 clave", "clave_incompleta"]])

    def test_decision_log_accounts_for_key_quarantine(self):
        c = _counts(cuarentena_clave=1, cuarentena_etiqueta=1)
        rows = _decision_rows("2024-08", c, "ACEPTAR")
        removed = sum(r["affected_rows"] for r in rows if r["result"].startswith(REMOVED))
        self.assertEqual(c["bts_leidos"] - removed, c["operados"] - 1)
        (key,) = [r for r in rows if r["step"] == "cuarentena de clave"]
        self.assertEqual(key["affected_rows"], 1)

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
                         (pd.Timestamp("2024-02-01"), pd.Timestamp("2024-03-29")))
        self.assertEqual((val["FlightDate"].min(), val["FlightDate"].max()),
                         (pd.Timestamp("2024-04-01"), pd.Timestamp("2024-04-30")))
        used = set(train["FlightDate"]) | set(val["FlightDate"])
        self.assertFalse({pd.Timestamp("2024-03-30"), pd.Timestamp("2024-03-31")} & used)   # pausa (D26)

    def test_test_set_needs_explicit_opening(self):
        with self.assertRaises(PermissionError):
            load_fold("final", splits_dir=self.dir)
        train, test = load_fold("final", abrir_test=True, splits_dir=self.dir)
        self.assertEqual(train["FlightDate"].max(), pd.Timestamp("2025-01-29"))
        self.assertEqual((test["FlightDate"].min(), len(test)), (pd.Timestamp("2025-02-01"), 365))


if __name__ == "__main__":
    unittest.main()
