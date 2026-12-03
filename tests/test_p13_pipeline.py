import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import sparse as sp
from sklearn.dummy import DummyClassifier
from sklearn.exceptions import NotFittedError
from sklearn.model_selection import cross_validate

from config import FEATURE_AVAILABILITY
from src.pipeline import (RareLevelOneHot, build_feature_manifest, build_pipeline, build_preprocessor,
                          feature_groups, load_preprocessor, run_final_checks, save_feature_manifest,
                          save_preprocessor)
from src.preprocessing import cv_splits

def _frame(n=400, seed=0):
    """X sintetica con todas las variables de la lista blanca."""
    rng = np.random.default_rng(seed)
    groups = feature_groups()
    data = {}
    for col in groups["num_simetrica"] + groups["num_cola_pesada"]:
        data[col] = rng.normal(10, 3, n)
    for col in groups["ordinal"]:
        data[col] = rng.integers(0, 4, n).astype(float)
    for col in groups["ciclica"]:
        data[col] = np.sin(rng.uniform(0, 2 * np.pi, n))
    for col in groups["binaria"]:
        data[col] = rng.integers(0, 2, n).astype(float)
    for col in groups["circular"]:
        data[col] = rng.uniform(0, 360, n)
    data["Reporting_Airline"] = rng.choice(["AA", "DL", "UA", "WN"], n)
    data["Origin"] = rng.choice(["ATL", "DFW", "ORD"], n)
    data["Dest"] = rng.choice(["BNA", "LGA", "SAN"], n)
    data["weather_group_previous_day1_origin"] = rng.choice(["despejado_nubes", "lluvia", "niebla"], n)
    data["weather_group_previous_day1_dest"] = rng.choice(["despejado_nubes", "lluvia", "niebla"], n)
    frame = pd.DataFrame(data)[list(FEATURE_AVAILABILITY)]
    for col in [c for c in frame.columns if c.startswith("metar_age_min")]:
        frame[col] = rng.uniform(1, 60, n)    # siempre antes del corte
    return frame


def _out(prep, frame):
    m = prep.transform(frame)
    return pd.DataFrame(m.toarray() if sp.issparse(m) else m, columns=prep.get_feature_names_out())


class FeatureGroupsTests(unittest.TestCase):
    def test_every_variable_in_exactly_one_branch(self):
        groups = feature_groups()
        assigned = [c for cols in groups.values() for c in cols]
        self.assertEqual(sorted(assigned), sorted(FEATURE_AVAILABILITY))
        self.assertEqual(len(assigned), len(set(assigned)))
        self.assertEqual(len(groups["circular"]), 4)
        self.assertEqual(groups["categorica"], ["Reporting_Airline", "Origin", "Dest"])
        self.assertEqual(len(groups["clima_categorica"]), 2)

    def test_branches_follow_the_variable_type(self):
        """A05: cíclicas sin re-escalar, ordinales aparte y colas pesadas con RobustScaler."""
        groups = feature_groups()
        self.assertEqual(sorted(groups["ciclica"]),
                         sorted(["hour_sin", "hour_cos", "dow_sin", "dow_cos", "month_sin", "month_cos"]))
        self.assertEqual(sorted(groups["ordinal"]), sorted(["sky_cover_metar_origin", "sky_cover_metar_dest",
                                                             "faa_size_dest"]))
        for heavy in ("precipitation_previous_day1_origin", "p01i_metar_origin", "vsby_metar_dest",
                      "recent_delay_median", "Distance", "hour_congestion_origin", "ceiling_ft_metar_origin"):
            self.assertIn(heavy, groups["num_cola_pesada"])
        for sym in ("temperature_2m_previous_day1_origin", "alti_metar_origin", "recent_delay_rate"):
            self.assertIn(sym, groups["num_simetrica"])
        self.assertIn("recent_delay_was_missing", groups["binaria"])
        for binary in ("has_ceiling_metar_origin", "wx_severe_metar_dest"):          # D20
            self.assertIn(binary, groups["binaria"])
        self.assertIn("gust_excess_metar_origin", groups["num_cola_pesada"])
        self.assertEqual(sorted(groups["clima_categorica"]),
                         ["weather_group_previous_day1_dest", "weather_group_previous_day1_origin"])

    def test_column_outside_the_allowlist_fails(self):
        with self.assertRaises(ValueError):
            feature_groups(["Origin", "ArrDelay"])


class RareLevelOneHotTests(unittest.TestCase):
    def test_unseen_level_goes_to_other_even_without_rare_levels(self):
        """A05.5: con OneHotEncoder, un nivel no visto salía como ceros si train no tenía raros."""
        enc = RareLevelOneHot(min_frequency=0.001).fit(pd.DataFrame({"Origin": ["ATL", "DFW"] * 50}))
        out = pd.DataFrame(enc.transform(pd.DataFrame({"Origin": ["GUM"]})), columns=enc.get_feature_names_out())
        self.assertEqual(out.loc[0].to_dict(), {"Origin_ATL": 0.0, "Origin_DFW": 0.0, "Origin_otros": 1.0})

    def test_rare_levels_are_grouped_and_reference_can_be_dropped(self):
        train = pd.DataFrame({"Dest": ["BNA"] * 60 + ["LGA"] * 39 + ["ACY"]})
        enc = RareLevelOneHot(min_frequency=0.02).fit(train)
        self.assertEqual(list(enc.get_feature_names_out()), ["Dest_BNA", "Dest_LGA", "Dest_otros"])
        dropped = RareLevelOneHot(min_frequency=0.02, drop_reference=True).fit(train)
        self.assertEqual(list(dropped.get_feature_names_out()), ["Dest_LGA", "Dest_otros"])   # BNA, la moda
        self.assertEqual(dropped.transform(pd.DataFrame({"Dest": ["BNA"]})).sum(), 0.0)

    def test_sparse_output(self):
        enc = RareLevelOneHot(sparse_output=True).fit(pd.DataFrame({"a": ["x", "y"]}))
        out = enc.transform(pd.DataFrame({"a": ["x", "z"]}))
        self.assertTrue(sp.issparse(out))
        self.assertEqual(out.toarray().tolist(), [[1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])


class PreprocessorTests(unittest.TestCase):
    def setUp(self):
        self.train, self.val = _frame(seed=0), _frame(seed=1)
        self.train.loc[:39, "temperature_2m_previous_day1_dest"] = np.nan   # sin pronostico de destino
        self.train.loc[:9, "weather_group_previous_day1_dest"] = np.nan
        self.train.loc[:4, "sky_cover_metar_dest"] = np.nan                 # sin informe de cielo
        self.train.loc[0, "Dest"] = "ACY"                                     # nivel raro en train
        self.val.loc[0, "Dest"] = "GUM"                                       # nivel que train no vio
        self.prep = build_preprocessor().fit(self.train)

    def test_output_has_no_missing_values(self):
        for frame in (self.train, self.val):
            out = self.prep.transform(frame)
            self.assertFalse(np.isnan(out).any())
            self.assertEqual(out.shape[1], len(self.prep.get_feature_names_out()))
            self.assertEqual(out.dtype, np.float32)

    def test_statistics_come_only_from_train(self):
        """Hecho cuando de P13: cambiar validacion no cambia nada de lo aprendido."""
        before = self.prep.transform(self.train)
        altered = self.val.copy()
        altered[feature_groups()["num_simetrica"]] = 1e6
        self.prep.transform(altered)
        np.testing.assert_array_equal(before, self.prep.transform(self.train))
        median = self.prep.named_transformers_["num_simetrica"][1].statistics_
        expected = self.train[feature_groups()["num_simetrica"]].median().to_numpy()
        np.testing.assert_allclose(median, expected, rtol=1e-5)

    def test_cyclic_pass_unchanged_and_heavy_use_robust_scaling(self):
        out = _out(self.prep, self.val)
        np.testing.assert_allclose(out["ciclica__hour_sin"], self.val["hour_sin"], rtol=1e-6)
        heavy = self.prep.named_transformers_["num_cola_pesada"]
        self.assertEqual(type(heavy[-1]).__name__, "RobustScaler")
        log = lambda s: np.sign(s) * np.log1p(np.abs(s))   # noqa: E731  (D35: log1p por defecto al escalar)
        col = log(self.train["Distance"])
        expected = (log(self.val["Distance"]) - col.median()) / (col.quantile(0.75) - col.quantile(0.25))
        np.testing.assert_allclose(out["num_cola_pesada__Distance"], expected, rtol=1e-3, atol=1e-4)

    def test_ordinal_keeps_its_scale_and_flags_missing(self):
        out = _out(self.prep, self.train)
        self.assertEqual(set(out["ordinal__faa_size_dest"].unique()) - {0.0, 1.0, 2.0, 3.0}, set())
        flag = "ordinal__missingindicator_sky_cover_metar_dest"
        self.assertEqual(out[flag].iloc[:5].tolist(), [1.0] * 5)
        self.assertEqual(out[flag].iloc[5:].sum(), 0)

    def test_rare_and_unseen_levels_go_to_other(self):
        # ACY es 1 de 400 filas (0,25 %): rara con un umbral del 1 %, no con el de config (0,1 %).
        self.assertIn("categorica__Dest_ACY", self.prep.get_feature_names_out())
        prep = build_preprocessor(min_frequency=0.01).fit(self.train)
        names = list(prep.get_feature_names_out())
        self.assertNotIn("categorica__Dest_ACY", names)
        out = _out(prep, self.val.head(1))
        self.assertEqual(out.loc[0, "categorica__Dest_otros"], 1.0)   # GUM, no vista

    def test_weather_groups_are_not_grouped_by_frequency(self):
        """D19/H26: un grupo raro (tormenta) conserva su columna aunque sea < 0,1 %."""
        train = self.train.copy()
        train.loc[0, "weather_group_previous_day1_origin"] = "tormenta"   # 1 de 400
        names = build_preprocessor(min_frequency=0.01).fit(train).get_feature_names_out()
        self.assertIn("clima_categorica__weather_group_previous_day1_origin_tormenta", names)
        self.assertIn("clima_categorica__weather_group_previous_day1_dest_sin_dato", names)

    def test_missing_forecast_gets_an_indicator(self):
        out = _out(self.prep, self.train)
        flag = "pronostico_ausente__missingindicator_temperature_2m_previous_day1_dest"
        self.assertEqual(out[flag].iloc[:40].tolist(), [1.0] * 40)
        self.assertEqual(out[flag].iloc[40:].sum(), 0)

    def test_directions_are_circular(self):
        a, b = self.val.head(1).copy(), self.val.head(1).copy()
        a["drct_metar_origin"], b["drct_metar_origin"] = 0.0, 360.0
        names = list(self.prep.get_feature_names_out())
        cols = [names.index("circular__drct_metar_origin_sin"), names.index("circular__drct_metar_origin_cos")]
        np.testing.assert_allclose(self.prep.transform(a)[0, cols], self.prep.transform(b)[0, cols], atol=1e-6)

    def test_sparse_and_dense_give_the_same_matrix(self):
        prep = build_preprocessor(sparse=True).fit(self.train)
        out = prep.transform(self.val)
        self.assertTrue(sp.issparse(out))
        self.assertEqual(out.dtype, np.float32)
        np.testing.assert_array_equal(out.toarray(), self.prep.transform(self.val))

    def test_drop_reference_removes_one_level_per_category(self):
        full = self.prep.get_feature_names_out()
        dropped = build_preprocessor(drop_reference=True).fit(self.train).get_feature_names_out()
        self.assertEqual(len(full) - len(dropped), 5)   # aerolinea, origen, destino y 2 weather_group

    def test_scale_false_and_log1p_options(self):
        """D35: sin escalar (árboles) no hay log1p por defecto; heavy_log1p lo fuerza."""
        raw = _out(build_preprocessor(scale=False).fit(self.train), self.val)
        np.testing.assert_allclose(raw["num_cola_pesada__Distance"], self.val["Distance"], rtol=1e-6)
        logged = _out(build_preprocessor(scale=False, heavy_log1p=True).fit(self.train), self.val)
        np.testing.assert_allclose(logged["num_cola_pesada__Distance"], np.log1p(self.val["Distance"]), rtol=1e-5)

    def test_heavy_column_with_zero_iqr_stays_bounded_by_default(self):
        """D35: techo casi siempre al tope (IQR 0) con valores bajos de miles de pies. El RobustScaler
        no lo divide; sin log1p salía en pies y la logística no convergía."""
        rng = np.random.default_rng(3)
        train, val = self.train.copy(), self.val.copy()
        for frame in (train, val):
            ceiling = np.full(len(frame), 30000.0)
            low = rng.random(len(frame)) < 0.1
            ceiling[low] = rng.uniform(200, 25000, low.sum())
            frame["ceiling_ft_metar_dest"] = ceiling
            frame["p01i_metar_origin"] = np.where(rng.random(len(frame)) < 0.05, 2.5, 0.0)
        out = _out(build_preprocessor().fit(train), val)
        numeric = out.filter(regex="^num_")
        self.assertLess(float(numeric.abs().to_numpy().max()), 50)
        unlogged = _out(build_preprocessor(heavy_log1p=False).fit(train), val)
        self.assertGreater(float(unlogged["num_cola_pesada__ceiling_ft_metar_dest"].abs().max()), 1000)

    def test_save_and_load_without_refitting(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = save_preprocessor(self.prep, Path(tmp) / "prep.joblib")
            loaded = load_preprocessor(path)
            np.testing.assert_array_equal(loaded.transform(self.val), self.prep.transform(self.val))
            with self.assertRaises(NotFittedError):
                save_preprocessor(build_preprocessor(), Path(tmp) / "nofit.joblib")


class FinalChecksTests(unittest.TestCase):
    def setUp(self):
        self.train, self.val = _frame(seed=0), _frame(seed=1)
        self.prep = build_preprocessor().fit(self.train)

    def test_all_six_pass_on_a_clean_fit(self):
        result = run_final_checks(self.prep, self.train, self.val)
        self.assertEqual(list(result["checks"]), ["point_in_time_correct", "fitted_on_train", "aligned_schema",
                                                  "finite_matrix", "no_forbidden_columns",
                                                  "unknown_categories_supported"])
        self.assertTrue(all(result["checks"].values()), result["detail"])

    def test_fitted_on_validation_is_caught(self):
        leaked = build_preprocessor().fit(pd.concat([self.train, self.val.assign(Distance=1e6)]))
        result = run_final_checks(leaked, self.train, self.val, raise_on_fail=False)
        self.assertFalse(result["checks"]["fitted_on_train"])
        with self.assertRaises(AssertionError):
            run_final_checks(leaked, self.train, self.val)

    def test_forbidden_or_misaligned_columns_fail(self):
        val = self.val.assign(ArrDelay=5.0)
        result = run_final_checks(self.prep, self.train, val, raise_on_fail=False)
        self.assertFalse(result["checks"]["no_forbidden_columns"])
        self.assertFalse(result["checks"]["aligned_schema"])

    def test_metar_after_cutoff_fails_point_in_time(self):
        val = self.val.copy()
        val.loc[3, "metar_age_min_origin"] = 0.0
        self.assertFalse(run_final_checks(self.prep, self.train, val, raise_on_fail=False)
                         ["checks"]["point_in_time_correct"])

    def test_non_finite_output_fails(self):
        val = self.val.copy()
        val.loc[0, "hour_sin"] = np.inf     # la rama cíclica pasa sin tocar
        self.assertFalse(run_final_checks(self.prep, self.train, val, raise_on_fail=False)["checks"]["finite_matrix"])

    def test_feature_manifest(self):
        checks = run_final_checks(self.prep, self.train, self.val)
        manifest = build_feature_manifest(self.prep, self.train, checks, corte="corte_1")
        self.assertEqual(manifest["n_salidas"], len(self.prep.get_feature_names_out()))
        self.assertEqual(len(manifest["entradas"]), len(FEATURE_AVAILABILITY))
        self.assertTrue(all(e["disponibilidad"] for e in manifest["entradas"]))
        self.assertIn("otros", manifest["categorias"]["Dest"]["niveles"])
        self.assertEqual(manifest["corte"], "corte_1")
        with tempfile.TemporaryDirectory() as tmp:
            path = save_feature_manifest(manifest, Path(tmp) / "feature_manifest.json")
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["filas_train"], 400)


class PipelineCvTests(unittest.TestCase):
    def test_each_fold_refits_on_its_own_train(self):
        dates = pd.Series(pd.date_range("2024-02-01", "2025-01-31", freq="D"))
        x = _frame(n=len(dates), seed=2)
        x["temperature_2m_previous_day1_origin"] = np.arange(len(dates), dtype=float)   # crece: la mediana cambia
        y = (np.arange(len(dates)) % 3 == 0).astype(int)
        res = cross_validate(build_pipeline(DummyClassifier()), x, y, cv=cv_splits(dates), return_estimator=True)
        self.assertEqual(len(res["estimator"]), 4)
        col = feature_groups()["num_simetrica"].index("temperature_2m_previous_day1_origin")
        medians = [est.named_steps["prep"].named_transformers_["num_simetrica"][1].statistics_[col]
                   for est in res["estimator"]]
        self.assertEqual(medians, sorted(medians))
        self.assertEqual(len(set(medians)), 4)

    def test_pipeline_passes_options(self):
        pipe = build_pipeline(DummyClassifier(), sparse=True, scale=False)
        self.assertEqual(pipe.named_steps["prep"].sparse_threshold, 1.0)


if __name__ == "__main__":
    unittest.main()
