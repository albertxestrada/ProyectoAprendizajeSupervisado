import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

from src.regression.hierarchical import (
    attach_oof_probabilities,
    compare_with_and_without_oof,
    load_and_validate_oof,
)
from src.regression.io import validate_and_extract
from src.regression.pipeline import build_regressor
from src.regression.splits import ExpandingTemporalSplitter
from tests.regression.fakes import make_frozen_parquet_df, make_synthetic_oof_df, write_parquet


class RegressionHierarchicalTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.df = make_frozen_parquet_df(
            n_rows=120,
            seed=55,
            start_date="2024-03-01",
            freq="2D",
            include_expected_nans=True,
        )
        self.split_info = validate_and_extract(self.df)

    def tearDown(self):
        self._tmp.cleanup()

    def test_load_and_validate_oof_supports_5_and_6_classes_and_computes_binary_prob(self):
        for n_cls in (5, 6):
            with self.subTest(n_classes=n_cls):
                oof_raw = make_synthetic_oof_df(self.df, n_classes=n_cls, shuffle=True, seed=10 + n_cls)
                oof_path = write_parquet(oof_raw, self.tmp_dir, f"oof_{n_cls}.parquet")

                oof_clean = load_and_validate_oof(oof_path)
                self.assertEqual(len(oof_clean), len(self.df))
                self.assertIn("prob_delay_binary", oof_clean.columns)
                np.testing.assert_allclose(
                    oof_clean["prob_delay_binary"].to_numpy(),
                    1.0 - oof_clean["prob_OnTime"].to_numpy(),
                    atol=1e-5,
                )

    def test_load_and_validate_oof_accepts_classification_c7_column_names(self):
        oof_c7 = make_synthetic_oof_df(self.df, n_classes=5, shuffle=True, seed=27)
        oof_c7 = oof_c7.rename(
            columns={
                col: f"p_{col.removeprefix('prob_')}"
                for col in oof_c7.columns
                if col.startswith("prob_")
            }
        )
        oof_c7["oof_month"] = pd.to_datetime(oof_c7["FlightDate"]).dt.strftime("%Y-%m")
        path = write_parquet(oof_c7, self.tmp_dir, "oof_c7_format.parquet")

        clean = load_and_validate_oof(path)

        self.assertIn("prob_OnTime", clean.columns)
        self.assertIn("prob_Delay_Carrier", clean.columns)
        self.assertIn("prob_delay_binary", clean.columns)
        self.assertIn("oof_fold", clean.columns)
        self.assertIn("oof_month", clean.columns)
        np.testing.assert_allclose(
            clean["prob_delay_binary"],
            1.0 - clean["prob_OnTime"],
            atol=2e-3,
        )

    def test_load_and_validate_oof_rejects_duplicates_out_of_bounds_and_bad_sums(self):
        oof_dup = make_synthetic_oof_df(self.df, n_classes=5, shuffle=False)
        oof_dup.iloc[3] = oof_dup.iloc[0]
        p_dup = write_parquet(oof_dup, self.tmp_dir, "oof_dup.parquet")
        with self.assertRaisesRegex(ValueError, "duplicad"):
            load_and_validate_oof(p_dup)

        oof_oob = make_synthetic_oof_df(self.df, n_classes=5, shuffle=False)
        oof_oob.loc[2, "prob_OnTime"] = 1.35
        p_oob = write_parquet(oof_oob, self.tmp_dir, "oof_oob.parquet")
        with self.assertRaisesRegex(ValueError, "rango"):
            load_and_validate_oof(p_oob)

        oof_sum = make_synthetic_oof_df(self.df, n_classes=5, shuffle=False)
        oof_sum.loc[4, "prob_Delay_Carrier"] = 0.85  # rompe suma = 1
        p_sum = write_parquet(oof_sum, self.tmp_dir, "oof_sum.parquet")
        with self.assertRaisesRegex(ValueError, "suman"):
            load_and_validate_oof(p_sum)

    def test_attach_oof_joins_1_to_1_by_key_even_when_shuffled_or_subset(self):
        # Subconjunto (desde fila 20 en adelante, simulando cobertura OOF parcial desde abr-2024) y desordenado
        oof_sub = make_synthetic_oof_df(self.df.iloc[20:].reset_index(drop=True), n_classes=5, shuffle=True, seed=99)
        p_sub = write_parquet(oof_sub, self.tmp_dir, "oof_sub.parquet")
        oof_df = load_and_validate_oof(p_sub)

        s_none, audit_none = attach_oof_probabilities(self.split_info, oof_df, mode="none")
        s_bin, audit_bin = attach_oof_probabilities(self.split_info, oof_df, mode="binary_only")
        s_all, audit_all = attach_oof_probabilities(self.split_info, oof_df, mode="all_causes")

        # Exactamente las mismas 100 filas y orden en los tres modos (PLAN_v2 · I1)
        self.assertEqual(len(s_none.X), 100)
        self.assertEqual(len(s_bin.X), 100)
        self.assertEqual(len(s_all.X), 100)
        np.testing.assert_array_equal(s_none.y.to_numpy(), s_bin.y.to_numpy())
        np.testing.assert_array_equal(s_none.y.to_numpy(), s_all.y.to_numpy())
        self.assertEqual(s_none.prob_cols, ())
        self.assertEqual(s_bin.prob_cols, ("prob_delay_binary",))
        self.assertEqual(len(s_all.prob_cols), 5)
        self.assertEqual(audit_all["matched_rows"], 100)

    def test_compare_with_and_without_oof_computes_paired_deltas_across_modes(self):
        # Inyectar señal real en las probabilidades para verificar flujo end-to-end con P13
        oof_raw = make_synthetic_oof_df(self.df, n_classes=5, shuffle=True, seed=7)
        p_oof = write_parquet(oof_raw, self.tmp_dir, "oof_ok.parquet")
        oof_df = load_and_validate_oof(p_oof)

        splitter = ExpandingTemporalSplitter(dates=self.split_info.dates, n_blocks=3, gap_days=1)

        def ridge_builder(prob_cols: tuple[str, ...]):
            return build_regressor(Ridge(alpha=1.0), prob_columns=prob_cols, scale=True)

        summary_df, per_block_df, deltas = compare_with_and_without_oof(
            ridge_builder,
            self.split_info,
            oof_df,
            splitter,
        )
        self.assertEqual(set(summary_df["mode"]), {"none", "binary_only", "all_causes"})
        self.assertEqual(len(per_block_df), 3 * 3)
        self.assertIn("binary_vs_none_rmse", deltas)
        self.assertIn("all_causes_vs_none_rmse", deltas)
        self.assertIn("all_causes_vs_none_medae", deltas)
        self.assertIn("all_causes_vs_binary_medae", deltas)
        self.assertEqual(deltas["all_causes_vs_none_rmse"]["n_blocks"], 3)


if __name__ == "__main__":
    unittest.main()
