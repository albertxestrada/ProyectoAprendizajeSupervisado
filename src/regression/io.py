"""
Lectura, muestreo mensual controlado y validación de los lotes Parquet congelados
(`data/processed/splits/{train|test}_AAAA-MM.parquet`, P14 / D15).

No imputa, no escala ni codifica variables: conserva `X` en sus tipos compactos
(`float32`/enteros/categorías) tal como la espera `src.pipeline.build_preprocessor`
(P13 / D14), bloquea cualquier fuga post-corte y separa `(X, y, keys, dates, meta)`.
"""

from dataclasses import dataclass
from pathlib import Path
import sys

import numpy as np
import pandas as pd

if str(Path(__file__).resolve().parents[2]) not in sys.path:
    sys.path.append(str(Path(__file__).resolve().parents[2]))

from config import RANDOM_STATE, SPLITS_DIR
from src.regression.schema import (
    CATEGORICAL_FEATURES,
    DEFAULT_SCHEMA,
    FORBIDDEN_PREFIXES,
    RegressionSchema,
    forbidden_post_cutoff_for,
)

MOUNT_CURATED_HINT = "para traerlos: python -m src.data mount curated"


@dataclass(frozen=True)
class LoadedSplit:
    """Split validado con `X` lista para `src.pipeline.build_preprocessor` y metadatos separados."""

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
    """Valida un DataFrame procedente de Parquet congelado y separa `(X, y, keys, dates, meta)`."""
    if df.empty:
        raise ValueError("El DataFrame de entrada está vacío.")

    if "Cancelled" in df.columns:
        cancelled_vals = pd.to_numeric(df["Cancelled"], errors="coerce").fillna(0)
        if (cancelled_vals == 1).any():
            raise ValueError(
                "El Parquet contiene vuelos cancelados (Cancelled == 1); "
                "deben excluirse en preprocesamiento tras calcular P6 y P7."
            )

    if "Diverted" in df.columns:
        diverted_vals = pd.to_numeric(df["Diverted"], errors="coerce").fillna(0)
        if (diverted_vals == 1).any():
            raise ValueError(
                "El Parquet contiene vuelos desviados (Diverted == 1); "
                "deben excluirse de los vuelos operados en P5/P14."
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

    prob_cols = tuple(
        c
        for c in df.columns
        if schema.include_prob_cols and c.startswith(schema.prob_prefix)
    )

    if schema.allowed_features is not None:
        allowed_set = set(schema.allowed_features)
        # Algunas columnas de `key_cols` (`Origin`, `Dest`, `Reporting_Airline`) pertenecen
        # simultáneamente a `X` (`FEATURES_ALLOWED`); solo son no-predictoras las demás.
        reserved_non_features = (
            {schema.target, schema.date_col}
            | set(schema.key_cols)
            | set(schema.metadata_cols)
        ) - allowed_set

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

        if schema.require_all_features:
            missing_features = [
                c
                for c in schema.allowed_features
                if c != schema.target and c not in df.columns
            ]
            if missing_features:
                raise ValueError(
                    f"Faltan variables de `allowed_features` en el Parquet: {missing_features}"
                )

        base_feature_cols = [
            c for c in schema.allowed_features if c in df.columns and c != schema.target
        ]
    else:
        reserved_non_features = (
            {schema.target, schema.date_col}
            | set(schema.key_cols)
            | set(schema.metadata_cols)
        )
        base_feature_cols = [
            c
            for c in df.columns
            if c not in reserved_non_features and not c.startswith(schema.prob_prefix)
        ]

    feature_cols = list(dict.fromkeys((*base_feature_cols, *prob_cols)))
    if not feature_cols:
        raise ValueError(
            "No se encontraron columnas predictoras en el Parquet recibido."
        )

    # Todas las predictoras salvo las categóricas declaradas en P13 deben ser numéricas/bool,
    # y ninguna columna numérica puede contener ±inf (los NaN esperados los imputa P13 por corte).
    unexpected_text = [
        c
        for c in feature_cols
        if c not in CATEGORICAL_FEATURES
        and not (
            pd.api.types.is_numeric_dtype(df[c]) or pd.api.types.is_bool_dtype(df[c])
        )
    ]
    if unexpected_text:
        raise ValueError(
            f"Columnas no categóricas recibidas con tipo texto/objeto inesperado: "
            f"{sorted(unexpected_text)}"
        )

    inf_cols: list[str] = []
    for col in feature_cols:
        if pd.api.types.is_numeric_dtype(df[col]) and not pd.api.types.is_bool_dtype(df[col]):
            arr = df[col].to_numpy(dtype="float64", na_value=0.0)
            if np.isinf(arr).any():
                inf_cols.append(col)
    if inf_cols:
        raise ValueError(
            f"Columnas predictoras con valores infinitos (±inf): {sorted(inf_cols)}"
        )

    # Conservar dtypes compactos originales (`float32`, enteros, texto) sin duplicar RAM
    X = df.loc[:, feature_cols].copy().reset_index(drop=True)

    meta_candidates = set(schema.metadata_cols) | set(schema.slice_cols)
    meta_cols = [c for c in df.columns if c in meta_candidates and c != schema.target]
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
    """Lee un único archivo Parquet de split y valida su contrato."""
    parquet_path = Path(path)
    if not parquet_path.is_file():
        raise FileNotFoundError(
            f"No existe el archivo Parquet de split en '{parquet_path}'; {MOUNT_CURATED_HINT}"
        )
    df = pd.read_parquet(parquet_path)
    return validate_and_extract(df, schema=schema)


def _parquet_month(path: Path, split: str) -> str:
    return path.stem.removeprefix(f"{split}_")


def list_split_parquets(
    splits_dir: Path = SPLITS_DIR,
    split: str = "train",
    *,
    start: str | None = None,
    end: str | None = None,
) -> list[Path]:
    """
    Lista los lotes congelados `{split}_AAAA-MM.parquet` ordenados cronológicamente.

    Por defecto `split='train'` para no tocar nunca `test_*.parquet` fuera de `I2`.
    """
    if split not in ("train", "test"):
        raise ValueError(f"split debe ser 'train' o 'test'; recibido '{split}'.")

    base_dir = Path(splits_dir)
    files = sorted(
        p for p in base_dir.glob(f"{split}_*.parquet") if p.is_file()
    )
    if not files:
        raise FileNotFoundError(
            f"No hay archivos '{split}_*.parquet' en '{base_dir}'; {MOUNT_CURATED_HINT}"
        )

    if start is not None or end is not None:
        first = (start or "0000-00")[:7]
        last = (end or "9999-99")[:7]
        files = [f for f in files if first <= _parquet_month(f, split) <= last]
        if not files:
            raise FileNotFoundError(
                f"No hay archivos '{split}_*.parquet' entre {first} y {last} en '{base_dir}'."
            )
    return files


def sample_month_stratified(
    df: pd.DataFrame,
    *,
    max_rows: int | None = None,
    sample_frac: float | None = None,
    stratify_col: str = "delay_label",
    seed: int = RANDOM_STATE,
) -> pd.DataFrame:
    """
    Submuestreo determinista dentro de un mes (PLAN §10.1, tope de 8 GiB de RAM),
    preservando la proporción de `delay_label` (incluidos `NaN` de cuarentena) y
    el orden de aparición dentro del lote.
    """
    if max_rows is not None and max_rows < 1:
        raise ValueError(f"max_rows debe ser >= 1; recibido {max_rows}.")
    if sample_frac is not None and not (0.0 < sample_frac <= 1.0):
        raise ValueError(f"sample_frac debe estar en (0, 1]; recibido {sample_frac}.")

    n_total = len(df)
    target_n = n_total
    if sample_frac is not None:
        target_n = min(target_n, max(1, int(round(n_total * sample_frac))))
    if max_rows is not None:
        target_n = min(target_n, int(max_rows))

    if target_n >= n_total:
        return df.reset_index(drop=True)

    rng = np.random.default_rng(seed)
    if stratify_col not in df.columns:
        chosen = np.sort(rng.choice(n_total, size=target_n, replace=False))
        return df.iloc[chosen].reset_index(drop=True)

    strata = df[stratify_col].astype("string").fillna("__QUARANTINE_NA__").to_numpy()
    unique_labels, inverse = np.unique(strata, return_inverse=True)
    counts = np.bincount(inverse)
    exact = counts * (target_n / n_total)
    quota = np.floor(exact).astype(int)
    # Garantizar al menos 1 fila para estratos presentes si cabe en `target_n`
    remainder = target_n - int(quota.sum())
    if remainder > 0:
        order = np.argsort(-(exact - quota))
        for idx in order[:remainder]:
            if quota[idx] < counts[idx]:
                quota[idx] += 1

    picked_parts: list[np.ndarray] = []
    for grp_id in range(len(unique_labels)):
        k = int(quota[grp_id])
        if k <= 0:
            continue
        grp_positions = np.flatnonzero(inverse == grp_id)
        picked_parts.append(rng.choice(grp_positions, size=k, replace=False))

    chosen = np.sort(np.concatenate(picked_parts))
    return df.iloc[chosen].reset_index(drop=True)


def load_frozen_split(
    splits_dir: Path = SPLITS_DIR,
    split: str = "train",
    *,
    start: str | None = None,
    end: str | None = None,
    max_rows_per_month: int | None = None,
    sample_frac: float | None = None,
    seed: int = RANDOM_STATE,
    schema: RegressionSchema = DEFAULT_SCHEMA,
) -> LoadedSplit:
    """
    Carga y concatena los lotes mensuales `{split}_AAAA-MM.parquet` de P14,
    aplicando opcionalmente submuestreo estratificado mes a mes antes de unir
    para respetar el límite de 8 GiB de RAM.
    """
    files = list_split_parquets(splits_dir, split=split, start=start, end=end)
    parts: list[pd.DataFrame] = []
    ref_columns: list[str] | None = None

    for idx, file_path in enumerate(files):
        month_df = pd.read_parquet(file_path)
        cols = list(month_df.columns)
        if ref_columns is None:
            ref_columns = cols
        elif cols != ref_columns:
            raise ValueError(
                f"Esquema distinto en '{file_path.name}': sus columnas no coinciden "
                f"con '{files[0].name}'."
            )
        if max_rows_per_month is not None or sample_frac is not None:
            month_df = sample_month_stratified(
                month_df,
                max_rows=max_rows_per_month,
                sample_frac=sample_frac,
                seed=seed + idx,
            )
        parts.append(month_df)

    combined = pd.concat(parts, ignore_index=True)
    return validate_and_extract(combined, schema=schema)


def load_all_splits(
    splits_dir: Path = SPLITS_DIR,
    schema: RegressionSchema = DEFAULT_SCHEMA,
    *,
    include_test: bool = False,
    max_rows_per_month: int | None = None,
    sample_frac: float | None = None,
    seed: int = RANDOM_STATE,
) -> dict[str, LoadedSplit]:
    """
    Carga el conjunto congelado de entrenamiento (`train_*.parquet`, sobre el que
    `OFFICIAL_BLOCKS` define los 4 cortes de validación) y mantiene `test_*.parquet`
    excluido salvo `include_test=True` (reservado a `I2`).
    """
    names = ("train", "test") if include_test else ("train",)
    loaded: dict[str, LoadedSplit] = {}
    for offset, name in enumerate(names):
        loaded[name] = load_frozen_split(
            splits_dir=splits_dir,
            split=name,
            max_rows_per_month=max_rows_per_month,
            sample_frac=sample_frac,
            seed=seed + offset * 100,
            schema=schema,
        )

    ref_cols = list(loaded["train"].X.columns)
    for name, split_obj in loaded.items():
        if list(split_obj.X.columns) != ref_cols:
            raise ValueError(
                f"Las columnas predictoras de '{name}' ({list(split_obj.X.columns)}) "
                f"no coinciden con las de 'train' ({ref_cols})."
            )
    return loaded
