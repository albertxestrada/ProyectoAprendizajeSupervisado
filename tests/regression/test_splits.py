import unittest

import numpy as np
import pandas as pd

from src.preprocessing import cv_splits
from src.regression.splits import (
    DEV_MAX_DATE,
    FINAL_TRAIN_CUTOFF,
    OFFICIAL_BLOCKS,
    ExpandingTemporalSplitter,
    TemporalBlock,
    build_expanding_blocks,
    final_train_indices,
    summarize_blocks,
)


class ExpandingSplitsTests(unittest.TestCase):
    def test_official_blocks_match_preprocessing_cv_splits_index_for_index(self):
        dates = pd.Series(pd.date_range("2024-02-01", "2025-01-31", freq="1D"))
        X = pd.DataFrame({"Distance": np.linspace(200.0, 2000.0, len(dates))})
        splitter = ExpandingTemporalSplitter.from_official(dates)
        expected_folds = cv_splits(dates)

        self.assertEqual(splitter.get_n_splits(), 4)
        self.assertEqual([b.name for b in OFFICIAL_BLOCKS], ["corte_1", "corte_2", "corte_3", "corte_4"])

        prev_train_len = 0
        for (block, train_idx, val_idx), (exp_train, exp_val) in zip(
            splitter.iter_named_splits(X), expected_folds, strict=True
        ):
            np.testing.assert_array_equal(train_idx, exp_train)
            np.testing.assert_array_equal(val_idx, exp_val)
            self.assertGreater(len(train_idx), prev_train_len)
            prev_train_len = len(train_idx)
            self.assertEqual(len(set(train_idx) & set(val_idx)), 0)
            # El día de pausa exacto antes de cada mes estacional no cae ni en train ni en val
            buffer_day = block.train_end + pd.Timedelta(days=1)
            used_dates = set(dates.iloc[train_idx]) | set(dates.iloc[val_idx])
            self.assertNotIn(buffer_day, used_dates)

    def test_final_train_indices_exclude_jan_31_pause_day_before_test(self):
        dates = pd.Series(pd.date_range("2024-02-01", "2025-01-31", freq="1D"))
        idx = final_train_indices(dates)
        self.assertEqual(dates.iloc[idx].max(), FINAL_TRAIN_CUTOFF)
        self.assertEqual(FINAL_TRAIN_CUTOFF, pd.Timestamp("2025-01-30"))
        self.assertEqual(DEV_MAX_DATE, pd.Timestamp("2025-01-31"))
        self.assertNotIn(pd.Timestamp("2025-01-31"), set(dates.iloc[idx]))

    def test_auto_expanding_blocks_work_on_short_date_range_and_unsorted_rows(self):
        rng = np.random.default_rng(7)
        raw_dates = pd.Series(pd.date_range("2024-02-01", "2024-05-31", freq="1D"))
        perm = rng.permutation(len(raw_dates))
        shuffled_dates = raw_dates.iloc[perm].reset_index(drop=True)
        X = pd.DataFrame({"Distance": rng.uniform(300, 1500, size=len(shuffled_dates))})

        blocks = build_expanding_blocks(shuffled_dates, n_blocks=3, gap_days=2, min_train_fraction=0.4)
        self.assertEqual(len(blocks), 3)

        splitter = ExpandingTemporalSplitter(dates=shuffled_dates, blocks=blocks, gap_days=2)
        folds = list(splitter.split(X))
        self.assertEqual(len(folds), 3)
        for train_idx, val_idx in folds:
            train_max = shuffled_dates.iloc[train_idx].max()
            val_min = shuffled_dates.iloc[val_idx].min()
            self.assertGreaterEqual((val_min - train_max).days - 1, 2)

    def test_utc_timezone_aware_timestamps_preserve_at_least_24h_gap(self):
        timestamps = pd.Series(
            pd.to_datetime(
                [
                    "2024-03-29 10:00:00Z",
                    "2024-03-30 23:55:00Z",
                    "2024-03-31 12:00:00Z",  # día de pausa antes de abr-2024
                    "2024-04-01 00:05:00Z",
                    "2024-04-15 18:30:00Z",
                ],
                utc=True,
            )
        )
        block = TemporalBlock(
            name="corte_1",
            train_end=pd.Timestamp("2024-03-30"),
            val_start=pd.Timestamp("2024-04-01"),
            val_end=pd.Timestamp("2024-04-30"),
        )
        splitter = ExpandingTemporalSplitter(dates=timestamps, blocks=(block,), gap_days=1)
        [(train_idx, val_idx)] = list(splitter.split(pd.DataFrame({"x": range(5)})))

        self.assertEqual(train_idx.tolist(), [0, 1])
        self.assertEqual(val_idx.tolist(), [3, 4])
        real_gap = timestamps.iloc[val_idx].min() - timestamps.iloc[train_idx].max()
        self.assertGreaterEqual(real_gap, pd.Timedelta(hours=24))

    def test_invalid_gap_or_empty_fold_or_test_contamination_raises_value_error(self):
        dates = pd.Series(pd.date_range("2024-02-01", "2024-03-31", freq="1D"))
        bad_gap_block = TemporalBlock(
            name="sin_colchon",
            train_end=pd.Timestamp("2024-02-28"),
            val_start=pd.Timestamp("2024-02-29"),
            val_end=pd.Timestamp("2024-03-15"),
        )
        with self.assertRaisesRegex(ValueError, "separaci|gap"):
            ExpandingTemporalSplitter(dates=dates, blocks=(bad_gap_block,), gap_days=1)

        empty_val_block = TemporalBlock(
            name="fuera_de_rango",
            train_end=pd.Timestamp("2024-03-15"),
            val_start=pd.Timestamp("2024-07-01"),
            val_end=pd.Timestamp("2024-07-31"),
        )
        splitter = ExpandingTemporalSplitter(dates=dates, blocks=(empty_val_block,), gap_days=1)
        with self.assertRaisesRegex(ValueError, "vací"):
            list(splitter.split(pd.DataFrame({"x": range(len(dates))})))

        contaminated = pd.Series(pd.date_range("2024-02-01", "2025-02-15", freq="10D"))
        with self.assertRaisesRegex(ValueError, "test|posterior|permitid"):
            ExpandingTemporalSplitter.from_official(contaminated)

    def test_summarize_blocks_reports_counts_and_delay_quantiles(self):
        dates = pd.Series(pd.date_range("2024-02-01", "2024-05-31", freq="2D"))
        y = pd.Series(np.linspace(-10.0, 50.0, len(dates)))
        splitter = ExpandingTemporalSplitter(dates=dates, n_blocks=3, gap_days=1)

        summary = summarize_blocks(dates, y, splitter)
        self.assertEqual(len(summary), 3)
        for col in (
            "block",
            "train_start",
            "train_end",
            "val_start",
            "val_end",
            "gap_days_actual",
            "n_train",
            "n_val",
            "y_val_mean",
            "y_val_median",
            "y_val_p90",
            "pct_delayed_15",
        ):
            self.assertIn(col, summary.columns)
        self.assertTrue((summary["gap_days_actual"] >= 1).all())


if __name__ == "__main__":
    unittest.main()
