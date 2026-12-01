"""Paquete de Regresión: validación de contrato, validación temporal, modelos y diagnóstico."""

from src.regression.io import LoadedSplit, load_all_splits, load_split_parquet, validate_and_extract
from src.regression.schema import (
    DEFAULT_SCHEMA,
    FORBIDDEN_POST_CUTOFF,
    RegressionSchema,
    forbidden_post_cutoff_for,
)

__all__ = [
    "DEFAULT_SCHEMA",
    "FORBIDDEN_POST_CUTOFF",
    "LoadedSplit",
    "RegressionSchema",
    "forbidden_post_cutoff_for",
    "load_all_splits",
    "load_split_parquet",
    "validate_and_extract",
]
