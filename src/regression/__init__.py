"""Paquete de Regresión: validación de contrato, validación temporal, modelos y diagnóstico."""

from src.regression.io import LoadedSplit, load_all_splits, load_split_parquet, validate_and_extract
from src.regression.metrics import (
    DELAY_BINS,
    PRIMARY_METRIC,
    SECONDARY_METRIC,
    bootstrap_metric_ci,
    core_regression_metrics,
    metrics_by_delay_bin,
    paired_block_comparison,
)
from src.regression.schema import (
    DEFAULT_SCHEMA,
    FORBIDDEN_POST_CUTOFF,
    RegressionSchema,
    forbidden_post_cutoff_for,
)
from src.regression.splits import (
    OFFICIAL_BLOCKS,
    ExpandingTemporalSplitter,
    TemporalBlock,
    build_expanding_blocks,
    summarize_blocks,
)

__all__ = [
    "DEFAULT_SCHEMA",
    "DELAY_BINS",
    "ExpandingTemporalSplitter",
    "FORBIDDEN_POST_CUTOFF",
    "LoadedSplit",
    "OFFICIAL_BLOCKS",
    "PRIMARY_METRIC",
    "RegressionSchema",
    "SECONDARY_METRIC",
    "TemporalBlock",
    "bootstrap_metric_ci",
    "build_expanding_blocks",
    "core_regression_metrics",
    "forbidden_post_cutoff_for",
    "load_all_splits",
    "load_split_parquet",
    "metrics_by_delay_bin",
    "paired_block_comparison",
    "summarize_blocks",
    "validate_and_extract",
]
