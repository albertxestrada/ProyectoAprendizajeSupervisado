"""
Lectura y validación de splits Parquet ya transformados para Regresión.

No imputa, no escala ni codifica variables: exige que Preprocesamiento (P13/P14)
entregue `X` ya numérica y sin nulos, bloquea cualquier fuga post-corte y separa
`(X, y, keys, dates, meta)`.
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
    RegressionSchema,
    forbidden_post_cutoff_for,
)


@dataclass(frozen=True)
class LoadedSplit:
    """Split validado con `X` lista para modelar (numérica y sin nulos) y metadatos separados."""

    X: pd.DataFrame
    y: pd.Series
    keys: pd.DataFrame
    dates: pd.Series
    meta: pd.DataFrame
    feature_names: tuple[str, ...]
    prob_cols: tuple[str, ...]
    ignored_columns: tuple[str, ...]


def validate_and_extract(
    df: pd.DataFrame,
    schema: RegressionSchema = DEFAULT_SCHEMA,
) -> LoadedSplit:
    """Valida el Parquet transformado y separa `(X, y, keys, dates, meta)`."""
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

    reserved_non_features = (
        {schema.target, schema.date_col}
        | set(schema.key_cols)
        | set(schema.metadata_cols)
    )

    prob_cols = tuple(
        c
        for c in df.columns
        if schema.include_prob_cols and c.startswith(schema.prob_prefix)
    )

    if schema.allowed_features is not None:
        allowed_set = set(schema.allowed_features)
        unknown = [
            c
            for c in df.columns
            if c not in reserved_non_features
            and not c.startswith(schema.prob_prefix)
            and c not in allowed_set
        ]
        if unknown:
            raise ValueError(
                f"Columnas fuera de `allowed_features` detectadas: {sorted(unknown)}"
            )
        base_feature_cols = [
            c for c in schema.allowed_features if c in df.columns and c != schema.target
        ]
    else:
        base_feature_cols = [
            c
            for c in df.columns
            if c not in reserved_non_features and not c.startswith(schema.prob_prefix)
        ]

    feature_cols = list(dict.fromkeys((*base_feature_cols, *prob_cols)))
    if not feature_cols:
        raise ValueError(
            "No se encontraron columnas predictoras transformadas en el Parquet."
        )

    # Verificar que Preprocesamiento entregó todas las predictoras ya numéricas y sin nulos
    non_numeric = [
        c
        for c in feature_cols
        if not (
            pd.api.types.is_numeric_dtype(df[c]) or pd.api.types.is_bool_dtype(df[c])
        )
    ]
    if non_numeric:
        raise ValueError(
            f"Las columnas predictoras deben llegar ya codificadas/numéricas desde "
            f"preprocesamiento; recibidas sin transformar: {sorted(non_numeric)}"
        )

    X = df.loc[:, feature_cols].astype("float64").reset_index(drop=True)
    null_or_inf_cols = [
        c for c in X.columns if not np.isfinite(X[c].to_numpy()).all()
    ]
    if null_or_inf_cols:
        raise ValueError(
            f"Las columnas predictoras deben llegar ya imputadas y finitas desde "
            f"preprocesamiento; nulos/infinitos en: {sorted(null_or_inf_cols)}"
        )

    meta_cols = [c for c in df.columns if c in schema.metadata_cols]
    meta = df.loc[:, meta_cols].copy().reset_index(drop=True)

    feature_set = set(feature_cols)
    ignored_columns = tuple(
        c for c in df.columns if c not in feature_set and c != schema.target
    )

    return LoadedSplit(
        X=X,
        y=y,
        keys=keys,
        dates=dates,
        meta=meta,
        feature_names=tuple(feature_cols),
        prob_cols=prob_cols,
        ignored_columns=ignored_columns,
    )


def load_split_parquet(
    path: Path,
    schema: RegressionSchema = DEFAULT_SCHEMA,
) -> LoadedSplit:
    """Lee un archivo Parquet de split transformado y valida su contrato."""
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
                f"Las columnas predictoras de '{name}' ({list(split.X.columns)}) "
                f"no coinciden con las de 'train' ({ref_cols})."
            )
    return loaded
