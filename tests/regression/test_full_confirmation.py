import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from scripts.confirm_regression_full import (
    _check_memory_limit,
    _load_fold_data,
    _summarize,
)
from src.regression.io import validate_and_extract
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


if __name__ == "__main__":
    unittest.main()
