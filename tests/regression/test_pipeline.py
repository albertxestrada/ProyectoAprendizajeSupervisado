import unittest

import numpy as np
from sklearn.base import BaseEstimator, RegressorMixin
from sklearn.compose import TransformedTargetRegressor
from sklearn.linear_model import Ridge

from src.regression.io import validate_and_extract
from src.regression.pipeline import (
    build_regressor,
    signed_expm1,
    signed_log1p,
    unwrap_estimator,
)
from tests.regression.fakes import make_transformed_fe_df


class _CapturingDummyEstimator(BaseEstimator, RegressorMixin):
    """Guarda exactamente la matriz `X` recibida en `fit` para comprobar que no se altera."""

    def fit(self, X, y):
        self.seen_X_ = np.asarray(X, dtype="float64").copy()
        self.mean_ = float(np.mean(y))
        return self

    def predict(self, X):
        return np.full(len(X), self.mean_, dtype="float64")


class RegressionTargetWrapperTests(unittest.TestCase):
    def test_signed_log1p_and_expm1_are_exact_inverses_across_signs_and_zero(self):
        values = np.array([-180.5, -15.0, -0.5, 0.0, 0.25, 15.0, 420.0])
        transformed = signed_log1p(values)
        recovered = signed_expm1(transformed)

        self.assertEqual(transformed[3], 0.0)
        self.assertTrue((transformed[:3] < 0).all())
        self.assertTrue((transformed[4:] > 0).all())
        np.testing.assert_allclose(recovered, values, rtol=1e-12, atol=1e-12)

    def test_build_regressor_passes_pretransformed_x_completely_untouched(self):
        split = validate_and_extract(make_transformed_fe_df(n_rows=18, seed=11))

        for use_log in (False, True):
            with self.subTest(signed_log_target=use_log):
                reg = build_regressor(_CapturingDummyEstimator(), signed_log_target=use_log)
                reg.fit(split.X, split.y)
                inner = unwrap_estimator(reg)
                np.testing.assert_array_equal(inner.seen_X_, split.X.to_numpy())

    def test_signed_log_target_wraps_estimator_and_returns_predictions_in_minutes(self):
        split = validate_and_extract(make_transformed_fe_df(n_rows=20, seed=5))
        base = Ridge(alpha=1.0)

        direct = build_regressor(base, signed_log_target=False)
        wrapped = build_regressor(base, signed_log_target=True)

        self.assertIsInstance(direct, Ridge)
        self.assertIsNot(direct, base)
        self.assertIsInstance(wrapped, TransformedTargetRegressor)

        direct.fit(split.X, split.y)
        wrapped.fit(split.X, split.y)

        preds_direct = direct.predict(split.X)
        preds_wrapped = wrapped.predict(split.X)
        self.assertEqual(preds_direct.shape, (20,))
        self.assertEqual(preds_wrapped.shape, (20,))
        self.assertTrue(np.isfinite(preds_wrapped).all())
        self.assertIsInstance(unwrap_estimator(wrapped), Ridge)


if __name__ == "__main__":
    unittest.main()
