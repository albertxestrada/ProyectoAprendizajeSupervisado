"""
Lectura y validación de splits Parquet para Regresión.

No transforma ni inventa variables de preprocesamiento: verifica el contrato
de entrada, rechaza cualquier fuga post-corte y separa (X, y, keys, dates)
tomando únicamente las variables permitidas presentes en el Parquet.
"""

from dataclasses import dataclass
from pathlib import Path
import sys

import numpy as np
import pandas as pd

if str(Path(__file__).resolve().parents[2]) not in sys.path:
    sys.path.append(str(Path(__file__).resolve().parents[2]))

from config import SPLITS_DIR
from src.regression.schema import (
    DEFAULT_SCHEMA,
    FORBIDDEN_PREFIXES,
    KNOWN_NON_FEATURE_COLS,
    RegressionSchema,
    forbidden_post_cutoff_for,
)


@dataclass(frozen=True)
class LoadedSplit:
    """Conjunto de datos validado y desacoplado en predictoras, objetivo y metadatos."""

    X: pd.DataFrame
    y: pd.Series
    keys: pd.DataFrame
    dates: pd.Series
    active_numeric: tuple[str, ...]
    active_ordinal: tuple[str, ...]
    active_categorical: tuple[str, ...]
    active_prob: tuple[str, ...]
    missing_optional: tuple[str, ...]
    ignored_columns: tuple[str, ...]


def validate_and_extract(
    df: pd.DataFrame,
    schema: RegressionSchema = DEFAULT_SCHEMA,
) -> LoadedSplit:
    """Valida las invariantes del contrato y extrae (X, y, keys, dates)."""
    if df.empty:
        raise ValueError("El DataFrame de entrada está vacío.")

    if "Cancelled" in df.columns:
        cancelled_vals = pd.to_numeric(df["Cancelled"], errors="coerce").fillna(0)
        if (cancelled_vals == 1).any():
            raise ValueError(
                "El Parquet contiene vuelos cancelados (Cancelled == 1); "
                "deben excluirse en preprocesamiento tras calcular P6 y P7."
            )

    forbidden = forbidden_post_cutoff_for(schema.target)
    leaked = [
        col
        for col in df.columns
        if col in forbidden or col.startswith(FORBIDDEN_PREFIXES)
    ]
    if leaked:
        raise ValueError(
            f"Columnas prohibidas post-corte detectadas en la entrada: {sorted(leaked)}"
        )

    if schema.target not in df.columns:
        raise ValueError(
            f"Falta la columna objetivo '{schema.target}' en el Parquet recibido."
        )
    y_numeric = pd.to_numeric(df[schema.target], errors="coerce")
    if (
        df[schema.target].isna().any()
        or y_numeric.isna().any()
        or not np.isfinite(y_numeric.to_numpy(dtype="float64")).all()
    ):
        raise ValueError(
            f"La columna objetivo '{schema.target}' contiene valores nulos o no finitos."
        )
    y = y_numeric.astype("float64").reset_index(drop=True)
    y.name = schema.target

    if schema.date_col not in df.columns:
        raise ValueError(
            f"Falta la columna temporal '{schema.date_col}' en el Parquet recibido."
        )
    dates = pd.to_datetime(df[schema.date_col], errors="raise").reset_index(drop=True)
    if dates.isna().any():
        raise ValueError(
            f"La columna temporal '{schema.date_col}' contiene valores nulos (NaT)."
        )

    missing_keys = [k for k in schema.key_cols if k not in df.columns]
    if missing_keys:
        raise ValueError(
            f"Faltan columnas de la clave única de vuelo: {missing_keys}"
        )
    keys = df.loc[:, list(schema.key_cols)].copy().reset_index(drop=True)
    if keys.isna().any().any():
        raise ValueError("La clave única de vuelo contiene valores nulos.")
    dup_count = int(keys.duplicated().sum())
    if dup_count > 0:
        raise ValueError(
            f"Se encontraron {dup_count} filas con clave de vuelo duplicada en el mismo split."
        )

    present = set(df.columns)
    active_numeric = [
        c for c in schema.allowed_numeric if c in present and c != schema.target
    ]
    active_ordinal = [
        c for c in schema.allowed_ordinal if c in present and c != schema.target
    ]
    active_categorical = [
        c for c in schema.allowed_categorical if c in present and c != schema.target
    ]
    active_prob = [
        c
        for c in df.columns
        if schema.include_prob_cols and c.startswith(schema.prob_prefix)
    ]

    accounted = (
        set(active_numeric)
        | set(active_ordinal)
        | set(active_categorical)
        | set(active_prob)
        | {schema.target, schema.date_col}
        | set(schema.key_cols)
    )
    unlisted = [c for c in df.columns if c not in accounted]
    truly_unknown = [
        c
        for c in unlisted
        if c not in KNOWN_NON_FEATURE_COLS and not c.startswith(schema.prob_prefix)
    ]

    if schema.reject_unknown_cols and truly_unknown:
        raise ValueError(
            f"Columnas fuera de la lista blanca detectadas: {sorted(truly_unknown)}"
        )

    if schema.allow_unknown_clean_cols and truly_unknown:
        for col in truly_unknown:
            if pd.api.types.is_numeric_dtype(df[col]) or pd.api.types.is_bool_dtype(df[col]):
                active_numeric.append(col)
            else:
                active_categorical.append(col)

    feature_cols = list(
        dict.fromkeys((*active_numeric, *active_ordinal, *active_categorical, *active_prob))
    )
    if not feature_cols:
        raise ValueError(
            "Ninguna columna predictora de la lista blanca está presente en el Parquet."
        )

    feature_set = set(feature_cols)
    ignored_columns = tuple(
        c for c in df.columns if c not in feature_set and c != schema.target
    )

    declared_optional = tuple(
        dict.fromkeys(
            (
                *schema.allowed_numeric,
                *schema.allowed_ordinal.keys(),
                *schema.allowed_categorical,
            )
        )
    )
    missing_optional = tuple(
        c for c in declared_optional if c not in feature_set and c != schema.target
    )

    X = df.loc[:, feature_cols].copy().reset_index(drop=True)

    return LoadedSplit(
        X=X,
        y=y,
        keys=keys,
        dates=dates,
        active_numeric=tuple(active_numeric),
        active_ordinal=tuple(active_ordinal),
        active_categorical=tuple(active_categorical),
        active_prob=tuple(active_prob),
        missing_optional=missing_optional,
        ignored_columns=ignored_columns,
    )


def load_split_parquet(
    path: Path,
    schema: RegressionSchema = DEFAULT_SCHEMA,
) -> LoadedSplit:
    """Lee un archivo Parquet de split y valida su contrato de regresión."""
    parquet_path = Path(path)
    if not parquet_path.is_file():
        raise FileNotFoundError(
            f"No existe el archivo Parquet de split en '{parquet_path}'."
        )
    df = pd.read_parquet(parquet_path)
    return validate_and_extract(df, schema=schema)


def load_all_splits(
    splits_dir: Path = SPLITS_DIR,
    schema: RegressionSchema = DEFAULT_SCHEMA,
    *,
    include_test: bool = False,
) -> dict[str, LoadedSplit]:
    """Carga train y val (y test solo si include_test=True, para proteger I2)."""
    base_dir = Path(splits_dir)
    names = ("train", "val", "test") if include_test else ("train", "val")
    loaded: dict[str, LoadedSplit] = {}
    for name in names:
        loaded[name] = load_split_parquet(base_dir / f"{name}.parquet", schema=schema)

    ref_cols = list(loaded["train"].X.columns)
    for name, split in loaded.items():
        if list(split.X.columns) != ref_cols:
            raise ValueError(
                f"Las columnas predictoras activas de '{name}' ({list(split.X.columns)}) "
                f"no coinciden con las de 'train' ({ref_cols})."
            )
    return loaded
