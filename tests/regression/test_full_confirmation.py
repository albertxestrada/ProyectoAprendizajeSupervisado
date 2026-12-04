import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from config import FEATURES_ALLOWED
from scripts.confirm_regression_full import (
    CANDIDATE_NAMES,
    _candidate,
    _candidate_selected,
    _check_memory_limit,
    _load_fold_data,
    _output_paths,
    _summarize,
)
from src.regression.io import validate_and_extract
from src.regression.pipeline import unwrap_estimator
from src.regression.schema import CLEAN_V2_SCHEMA
from src.regression.splits import TemporalBlock
from tests.regression.fakes import make_frozen_parquet_df


class FullConfirmationTests(unittest.TestCase):
    def test_memory_guard_aborts_at_the_limit(self):
        with patch("scripts.confirm_regression_full._peak_rss_gib", return_value=8.0):
            with self.assertRaisesRegex(MemoryError, "límite de 8.00 GiB"):
                _check_memory_limit(8.0, "test")

    def test_memory_guard_respects_cgroup_headroom(self):
        with (
            patch("scripts.confirm_regression_full._peak_rss_gib", return_value=2.0),
            patch(
                "scripts.confirm_regression_full._cgroup_memory_status",
                return_value=(4.75, 6.0),
            ),
        ):
            with self.assertRaisesRegex(MemoryError, "cgroup usa 4.75 de 6.00 GiB"):
                _check_memory_limit(8.0, "test")

    def test_fold_loader_keeps_only_train_and_validation_and_requests_development(self):
        frame = make_frozen_parquet_df(
            n_rows=12,
            seed=31,
            start_date="2024-03-01",
            freq="1D",
            include_expected_nans=True,
        )
        month = validate_and_extract(frame, schema=CLEAN_V2_SCHEMA)
        source_days = month.dates.dt.normalize()
        expected_train_dates = source_days.loc[
            source_days.between(pd.Timestamp("2024-03-01"), pd.Timestamp("2024-03-05"))
        ].reset_index(drop=True)
        expected_val_dates = source_days.loc[
            source_days.between(pd.Timestamp("2024-03-08"), pd.Timestamp("2024-03-12"))
        ].reset_index(drop=True)
        block = TemporalBlock(
            name="fold",
            train_start=pd.Timestamp("2024-03-01"),
            train_end=pd.Timestamp("2024-03-05"),
            val_start=pd.Timestamp("2024-03-08"),
            val_end=pd.Timestamp("2024-03-12"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            parquet = Path(tmp) / "desarrollo_2024-03.parquet"
            with (
                patch(
                    "scripts.confirm_regression_full.list_split_parquets",
                    return_value=[parquet],
                ) as list_files,
                patch(
                    "scripts.confirm_regression_full.load_split_parquet",
                    return_value=month,
                ),
                patch("scripts.confirm_regression_full._check_memory_limit"),
            ):
                with redirect_stdout(io.StringIO()):
                    fold = _load_fold_data(block, Path(tmp))

        list_files.assert_called_once()
        self.assertEqual(list_files.call_args.kwargs["split"], "desarrollo")
        pd.testing.assert_series_equal(fold.train_dates, expected_train_dates)
        pd.testing.assert_series_equal(fold.val_dates, expected_val_dates)
        self.assertEqual(len(fold.X_train), len(expected_train_dates))
        self.assertEqual(len(fold.X_val), len(expected_val_dates))

    def test_summary_requires_candidate_to_pass_both_anchors_on_each_block(self):
        rows = []
        for block in ("corte_1", "corte_2", "corte_3", "corte_4"):
            for model, rmse, medae in (
                ("train_mean", 50.0, 20.0),
                ("zero", 55.0, 14.0),
                ("lightgbm_l1", 49.0, 12.0),
            ):
                rows.append(
                    {
                        "model": model,
                        "block": block,
                        "n_train": 100,
                        "n_val": 20,
                        "val_rmse": rmse,
                        "val_median_ae": medae,
                        "val_mae": medae + 2,
                        "val_mean_error": -1.0,
                        "fit_seconds": 1.0,
                    }
                )

        summary = _summarize(pd.DataFrame(rows))
        candidate = summary.set_index("model").loc["lightgbm_l1"]
        self.assertTrue(candidate["dual_pass_all_blocks"])
        self.assertEqual(candidate["dual_pass_blocks"], 4)

        rows[-1]["val_median_ae"] = 15.0
        summary = _summarize(pd.DataFrame(rows))
        candidate = summary.set_index("model").loc["lightgbm_l1"]
        self.assertFalse(candidate["dual_pass_all_blocks"])
        self.assertEqual(candidate["dual_pass_blocks"], 3)


def _per_block_rows(candidate: str, candidate_medae: float) -> list[dict]:
    rows = []
    for block in ("corte_1", "corte_2", "corte_3", "corte_4"):
        for model, rmse, medae in (
            ("train_mean", 50.0, 20.0),
            ("zero", 55.0, 14.0),
            (candidate, 49.0, candidate_medae),
        ):
            rows.append(
                {
                    "model": model,
                    "block": block,
                    "n_train": 100,
                    "n_val": 20,
                    "val_rmse": rmse,
                    "val_median_ae": medae,
                    "val_mae": medae + 2,
                    "val_mean_error": -1.0,
                    "fit_seconds": 1.0,
                }
            )
    return rows


class ObjectiveOptionTests(unittest.TestCase):
    """D37: la confirmación full-dev admite L2 sin cambiar el contrato L1 del 3-dic."""

    FEATURES = tuple(sorted(FEATURES_ALLOWED))

    def test_l2_candidate_changes_only_the_objective(self):
        l1 = unwrap_estimator(_candidate(self.FEATURES, sparse=True)).get_params(deep=False)
        l2 = unwrap_estimator(
            _candidate(self.FEATURES, sparse=True, objective="l2")
        ).get_params(deep=False)
        self.assertEqual(l1["objective"], "regression_l1")
        self.assertEqual(l2["objective"], "regression")
        self.assertEqual(
            {k: v for k, v in l1.items() if k != "objective"},
            {k: v for k, v in l2.items() if k != "objective"},
        )

    def test_unknown_objective_is_rejected(self):
        with self.assertRaises(ValueError):
            _candidate(self.FEATURES, sparse=True, objective="huber")
        with self.assertRaises(ValueError):
            _output_paths("2026-12-04", "huber")

    def test_l1_output_names_are_unchanged(self):
        paths = _output_paths("2026-12-03", "l1")
        self.assertEqual(
            {kind: path.name for kind, path in paths.items()},
            {
                "summary": "r2_full_dev_confirmation_summary_2026-12-03.csv",
                "per_block": "r2_full_dev_confirmation_per_block_2026-12-03.csv",
                "r3": "r3_full_dev_delay_bins_2026-12-03.csv",
                "r4": "r4_full_dev_per_block_2026-12-03.csv",
                "top_errors": "r4_full_dev_top_errors_corte4_2026-12-03.csv",
                "context": "r2_r4_full_dev_context_2026-12-03.json",
                "model": "best_regressor_no_oof_full_dev_2026-12-03.joblib",
            },
        )
        self.assertEqual(paths["model"].parent.name, "regression")

    def test_l2_output_names_never_overwrite_l1(self):
        l1 = _output_paths("2026-12-04", "l1")
        l2 = _output_paths("2026-12-04", "l2")
        self.assertEqual(set(l1), set(l2))
        for kind in l1:
            self.assertNotEqual(l1[kind].name, l2[kind].name, kind)
            self.assertIn("full_dev_l2", l2[kind].name, kind)

    def test_summary_reports_the_rmse_rule_for_the_candidate(self):
        summary = _summarize(
            pd.DataFrame(_per_block_rows("lightgbm_l2", 16.0)),
            candidate=CANDIDATE_NAMES["l2"],
        )
        candidate = summary.set_index("model").loc["lightgbm_l2"]
        self.assertEqual(candidate["rmse_pass_blocks"], 4)
        self.assertTrue(candidate["rmse_pass_all_blocks"])
        self.assertEqual(candidate["dual_pass_blocks"], 0)
        self.assertFalse(candidate["dual_pass_all_blocks"])

    def test_selection_follows_the_rule_of_each_objective(self):
        l2_summary = _summarize(
            pd.DataFrame(_per_block_rows("lightgbm_l2", 16.0)), candidate="lightgbm_l2"
        )
        self.assertTrue(_candidate_selected(l2_summary, "l2"))
        l1_summary = _summarize(pd.DataFrame(_per_block_rows("lightgbm_l1", 16.0)))
        self.assertFalse(_candidate_selected(l1_summary, "l1"))


if __name__ == "__main__":
    unittest.main()
