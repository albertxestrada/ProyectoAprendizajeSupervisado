"""Paquete de Regresión: validación de contrato, validación temporal, modelos y diagnóstico."""

from src.regression.io import LoadedSplit, load_all_splits, load_split_parquet, validate_and_extract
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
    "ExpandingTemporalSplitter",
    "FORBIDDEN_POST_CUTOFF",
    "LoadedSplit",
    "OFFICIAL_BLOCKS",
    "RegressionSchema",
    "TemporalBlock",
    "build_expanding_blocks",
    "forbidden_post_cutoff_for",
    "load_all_splits",
    "load_split_parquet",
    "summarize_blocks",
    "validate_and_extract",
]
