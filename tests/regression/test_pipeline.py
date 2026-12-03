import unittest

import numpy as np
from scipy import sparse
from sklearn.base import BaseEstimator, RegressorMixin
from sklearn.compose import TransformedTargetRegressor
from sklearn.linear_model import Ridge

from src.pipeline import build_pipeline
from src.regression.io import validate_and_extract
from src.regression.pipeline import (
    build_regressor,
    get_transformed_feature_names,
    signed_expm1,
    signed_log1p,
    unwrap_estimator,
)
from src.regression.schema import RegressionSchema
from tests.regression.fakes import make_frozen_parquet_df


class _CapturingDummyEstimator(BaseEstimator, RegressorMixin):
    """Guarda exactamente la matriz `X` (y su dtype) que entrega el paso previo."""

    def fit(self, X, y):
        arr = np.asarray(X)
        self.seen_dtype_ = arr.dtype
        self.seen_X_ = arr.copy()
        self.mean_ = float(np.mean(y))
        return self

    def predict(self, X):
        return np.full(len(X), self.mean_, dtype="float64")


class _SparseCapturingEstimator(BaseEstimator, RegressorMixin):
    def fit(self, X, y):
        self.seen_sparse_ = sparse.issparse(X)
        self.mean_ = float(np.mean(y))
        return self

    def predict(self, X):
        return np.full(X.shape[0], self.mean_, dtype="float64")


class RegressionPipelineTests(unittest.TestCase):
    def test_signed_log1p_and_expm1_are_exact_inverses_across_signs_and_zero(self):
        values = np.array([-180.5, -15.0, -0.5, 0.0, 0.25, 15.0, 420.0])
        transformed = signed_log1p(values)
        recovered = signed_expm1(transformed)

        self.assertEqual(transformed[3], 0.0)
        self.assertTrue((transformed[:3] < 0).all())
        self.assertTrue((transformed[4:] > 0).all())
        np.testing.assert_allclose(recovered, values, rtol=1e-12, atol=1e-12)

    def test_build_regressor_delegates_100pct_to_official_p13_preprocessor_in_float32(self):
        split = validate_and_extract(make_frozen_parquet_df(n_rows=24, seed=11))

        for scale in (True, False):
            with self.subTest(scale=scale):
                official = build_pipeline(_CapturingDummyEstimator(), scale=scale)
                reg = build_regressor(_CapturingDummyEstimator(), scale=scale)

                official.fit(split.X, split.y)
                reg.fit(split.X, split.y)

                seen_official = official.named_steps["model"].seen_X_
                inner_reg = unwrap_estimator(reg)
                self.assertEqual(inner_reg.seen_dtype_, np.float32)
                self.assertTrue(np.isfinite(inner_reg.seen_X_).all())
                np.testing.assert_array_equal(inner_reg.seen_X_, seen_official)

    def test_build_regressor_can_preserve_sparse_p13_output(self):
        split = validate_and_extract(
            make_frozen_parquet_df(
                n_rows=80,
                seed=19,
                start_date="2024-02-01",
                freq="1D",
                include_expected_nans=True,
            )
        )
        model = build_regressor(
            _SparseCapturingEstimator(),
            feature_columns=split.feature_names,
            scale=False,
            sparse=True,
        )
        model.fit(split.X, split.y)
        self.assertTrue(unwrap_estimator(model).seen_sparse_)

    def test_oof_prob_columns_passthrough_stays_float32_and_preserves_values(self):
        df = make_frozen_parquet_df(n_rows=20, seed=9)
        df["prob_OnTime"] = np.linspace(0.2, 0.9, len(df))
        df["prob_delay_binary"] = 1.0 - df["prob_OnTime"]

        schema = RegressionSchema(include_prob_cols=True)
        split = validate_and_extract(df, schema=schema)
        self.assertEqual(split.prob_cols, ("prob_OnTime", "prob_delay_binary"))

        reg = build_regressor(
            _CapturingDummyEstimator(),
            prob_columns=split.prob_cols,
            scale=True,
        )
        reg.fit(split.X, split.y)
        inner = unwrap_estimator(reg)
        names = get_transformed_feature_names(reg)

        self.assertEqual(inner.seen_dtype_, np.float32)
        self.assertTrue(names[-2].endswith("prob_OnTime"))
        self.assertTrue(names[-1].endswith("prob_delay_binary"))
        np.testing.assert_allclose(
            inner.seen_X_[:, -2],
            df["prob_OnTime"].to_numpy(dtype=np.float32),
            rtol=1e-6,
        )

    def test_signed_log_target_wraps_pipeline_and_unwraps_cleanly(self):
        split = validate_and_extract(make_frozen_parquet_df(n_rows=24, seed=5))
        base = Ridge(alpha=1.0)

        wrapped = build_regressor(base, scale=True, signed_log_target=True)
        self.assertIsInstance(wrapped, TransformedTargetRegressor)

        wrapped.fit(split.X, split.y)
        preds = wrapped.predict(split.X)
        self.assertEqual(preds.shape, (24,))
        self.assertTrue(np.isfinite(preds).all())
        self.assertIsInstance(unwrap_estimator(wrapped), Ridge)
        self.assertGreater(len(get_transformed_feature_names(wrapped)), 100)


if __name__ == "__main__":
    unittest.main()
