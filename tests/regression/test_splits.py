import unittest

import numpy as np
import pandas as pd

from src.regression.splits import (
    OFFICIAL_BLOCKS,
    ExpandingTemporalSplitter,
    TemporalBlock,
    build_expanding_blocks,
    summarize_blocks,
)


class ExpandingSplitsTests(unittest.TestCase):
    def test_official_blocks_cover_plan_period_with_full_buffer_day(self):
        dates = pd.Series(pd.date_range("2024-02-01", "2025-08-31", freq="1D"))
        X = pd.DataFrame({"Distance": np.linspace(200.0, 2000.0, len(dates))})
        splitter = ExpandingTemporalSplitter(dates=dates, blocks=OFFICIAL_BLOCKS, gap_days=1)

        self.assertEqual(splitter.get_n_splits(), 4)
        prev_train_len = 0
        for block, train_idx, val_idx in splitter.iter_named_splits(X):
            self.assertGreater(len(train_idx), prev_train_len)
            prev_train_len = len(train_idx)
            self.assertGreater(len(val_idx), 0)
            # Ningún índice compartido
            self.assertEqual(len(set(train_idx) & set(val_idx)), 0)
            # Al menos 1 día calendario completo vacío entre train y val
            train_max = dates.iloc[train_idx].max()
            val_min = dates.iloc[val_idx].min()
            self.assertGreaterEqual((val_min - train_max).days - 1, 1)
            self.assertLessEqual(train_max + pd.Timedelta(days=1), val_min)
            # El día colchón exacto (p. ej. 2024-11-30 en bloque_1) no cae ni en train ni en val
            buffer_day = block.train_end + pd.Timedelta(days=1)
            used_dates = set(dates.iloc[train_idx]) | set(dates.iloc[val_idx])
            self.assertNotIn(buffer_day, used_dates)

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
        # Incluso con vuelo a las 23:55 del último día de train y 00:05 del primer día de val,
        # dejar 1 día calendario completo garantiza > 24 h reales de separación.
        timestamps = pd.Series(
            pd.to_datetime(
                [
                    "2024-11-28 10:00:00Z",
                    "2024-11-29 23:55:00Z",
                    "2024-11-30 12:00:00Z",  # día colchón
                    "2024-12-01 00:05:00Z",
                    "2025-01-15 18:30:00Z",
                ],
                utc=True,
            )
        )
        block = TemporalBlock(
            name="b1",
            train_end=pd.Timestamp("2024-11-29"),
            val_start=pd.Timestamp("2024-12-01"),
            val_end=pd.Timestamp("2025-01-31"),
        )
        splitter = ExpandingTemporalSplitter(dates=timestamps, blocks=(block,), gap_days=1)
        [(train_idx, val_idx)] = list(splitter.split(pd.DataFrame({"x": range(5)})))

        self.assertEqual(train_idx.tolist(), [0, 1])
        self.assertEqual(val_idx.tolist(), [3, 4])
        real_gap = timestamps.iloc[val_idx].min() - timestamps.iloc[train_idx].max()
        self.assertGreaterEqual(real_gap, pd.Timedelta(hours=24))

    def test_invalid_gap_or_empty_fold_raises_value_error(self):
        dates = pd.Series(pd.date_range("2024-02-01", "2024-03-31", freq="1D"))
        bad_gap_block = TemporalBlock(
            name="sin_colchon",
            train_end=pd.Timestamp("2024-02-28"),
            val_start=pd.Timestamp("2024-02-29"),
            val_end=pd.Timestamp("2024-03-15"),
        )
        with self.assertRaisesRegex(ValueError, "gap"):
            ExpandingTemporalSplitter(dates=dates, blocks=(bad_gap_block,), gap_days=1)

        empty_val_block = TemporalBlock(
            name="fuera_de_rango",
            train_end=pd.Timestamp("2024-03-15"),
            val_start=pd.Timestamp("2025-06-01"),
            val_end=pd.Timestamp("2025-06-30"),
        )
        splitter = ExpandingTemporalSplitter(dates=dates, blocks=(empty_val_block,), gap_days=1)
        with self.assertRaisesRegex(ValueError, "vací"):
            list(splitter.split(pd.DataFrame({"x": range(len(dates))})))

    def test_max_allowed_date_guard_rejects_test_rows_in_cv(self):
        dates = pd.Series(pd.date_range("2025-08-01", "2025-11-15", freq="15D"))
        with self.assertRaisesRegex(ValueError, "test|posterior|permitid"):
            ExpandingTemporalSplitter(
                dates=dates,
                n_blocks=2,
                gap_days=1,
                max_allowed_date=pd.Timestamp("2025-10-31"),
            )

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
