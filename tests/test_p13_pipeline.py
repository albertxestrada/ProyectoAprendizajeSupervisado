import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.exceptions import NotFittedError
from sklearn.model_selection import cross_validate

from config import FEATURE_AVAILABILITY
from src.pipeline import (build_pipeline, build_preprocessor, feature_groups, load_preprocessor,
                          save_preprocessor)
from src.preprocessing import cv_splits


def _frame(n=400, seed=0):
    """X sintetica con las 109 variables de la lista blanca."""
    rng = np.random.default_rng(seed)
    groups = feature_groups()
    data = {}
    for col in groups["numerica"]:
        data[col] = rng.normal(10, 3, n)
    for col in groups["binaria"]:
        data[col] = rng.integers(0, 2, n).astype(float)
    for col in groups["circular"]:
        data[col] = rng.uniform(0, 360, n)
    data["Reporting_Airline"] = rng.choice(["AA", "DL", "UA", "WN"], n)
    data["Origin"] = rng.choice(["ATL", "DFW", "ORD"], n)
    data["Dest"] = rng.choice(["BNA", "LGA", "SAN"], n)
    data["weather_code_previous_day1_origin"] = rng.choice([0.0, 3.0, 61.0], n)
    data["weather_code_previous_day1_dest"] = rng.choice([0.0, 3.0, 61.0], n)
    return pd.DataFrame(data)[list(FEATURE_AVAILABILITY)]


class FeatureGroupsTests(unittest.TestCase):
    def test_every_variable_in_exactly_one_branch(self):
        groups = feature_groups()
        assigned = [c for cols in groups.values() for c in cols]
        self.assertEqual(sorted(assigned), sorted(FEATURE_AVAILABILITY))
        self.assertEqual(len(assigned), len(set(assigned)))
        self.assertEqual(len(groups["circular"]), 4)
        self.assertEqual(len(groups["categorica"]), 5)

    def test_column_outside_the_allowlist_fails(self):
        with self.assertRaises(ValueError):
            feature_groups(["Origin", "ArrDelay"])


class PreprocessorTests(unittest.TestCase):
    def setUp(self):
        self.train, self.val = _frame(seed=0), _frame(seed=1)
        self.train.loc[:39, "temperature_2m_previous_day1_dest"] = np.nan   # sin pronostico de destino
        self.train.loc[:9, "weather_code_previous_day1_dest"] = np.nan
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
        altered[feature_groups()["numerica"]] = 1e6
        self.prep.transform(altered)
        np.testing.assert_array_equal(before, self.prep.transform(self.train))
        median = self.prep.named_transformers_["numerica"][1].statistics_
        expected = self.train[feature_groups()["numerica"]].median().to_numpy()
        np.testing.assert_allclose(median, expected, rtol=1e-5)

    def test_rare_and_unseen_levels_go_to_other(self):
        # ACY es 1 de 400 filas (0,25 %): rara con un umbral del 1 %, no con el de config (0,1 %).
        self.assertIn("categorica__Dest_ACY", self.prep.get_feature_names_out())
        prep = build_preprocessor(min_frequency=0.01).fit(self.train)
        names = list(prep.get_feature_names_out())
        self.assertNotIn("categorica__Dest_ACY", names)
        self.assertIn("categorica__Dest_infrequent_sklearn", names)
        out = pd.DataFrame(prep.transform(self.val.head(1)), columns=names)
        self.assertEqual(out.loc[0, "categorica__Dest_infrequent_sklearn"], 1.0)

    def test_missing_weather_code_is_its_own_category(self):
        self.assertIn("categorica__weather_code_previous_day1_dest_sin_dato", self.prep.get_feature_names_out())
        self.assertIn("categorica__weather_code_previous_day1_origin_61", self.prep.get_feature_names_out())

    def test_missing_forecast_gets_an_indicator(self):
        names = list(self.prep.get_feature_names_out())
        out = pd.DataFrame(self.prep.transform(self.train), columns=names)
        flag = "pronostico_ausente__missingindicator_temperature_2m_previous_day1_dest"
        self.assertEqual(out[flag].iloc[:40].tolist(), [1.0] * 40)
        self.assertEqual(out[flag].iloc[40:].sum(), 0)

    def test_directions_are_circular(self):
        a, b = self.val.head(1).copy(), self.val.head(1).copy()
        a["drct_metar_origin"], b["drct_metar_origin"] = 0.0, 360.0
        names = list(self.prep.get_feature_names_out())
        cols = [names.index("circular__drct_metar_origin_sin"), names.index("circular__drct_metar_origin_cos")]
        np.testing.assert_allclose(self.prep.transform(a)[0, cols], self.prep.transform(b)[0, cols], atol=1e-6)  # float32

    def test_save_and_load_without_refitting(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = save_preprocessor(self.prep, Path(tmp) / "prep.joblib")
            loaded = load_preprocessor(path)
            np.testing.assert_array_equal(loaded.transform(self.val), self.prep.transform(self.val))
            with self.assertRaises(NotFittedError):
                save_preprocessor(build_preprocessor(), Path(tmp) / "nofit.joblib")


class PipelineCvTests(unittest.TestCase):
    def test_each_fold_refits_on_its_own_train(self):
        dates = pd.Series(pd.date_range("2024-02-01", "2025-01-31", freq="D"))
        x = _frame(n=len(dates), seed=2)
        x["Distance"] = np.arange(len(dates), dtype=float)   # crece con el tiempo: la mediana cambia por corte
        y = (np.arange(len(dates)) % 3 == 0).astype(int)
        res = cross_validate(build_pipeline(DummyClassifier()), x, y, cv=cv_splits(dates), return_estimator=True)
        self.assertEqual(len(res["estimator"]), 4)
        col = feature_groups()["numerica"].index("Distance")
        medians = [est.named_steps["prep"].named_transformers_["numerica"][1].statistics_[col] for est in res["estimator"]]
        self.assertEqual(medians, sorted(medians))
        self.assertEqual(len(set(medians)), 4)


if __name__ == "__main__":
    unittest.main()
