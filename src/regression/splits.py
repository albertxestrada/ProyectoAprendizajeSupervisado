"""
Validación cruzada temporal por ventanas crecientes con separación (gap).

Implementa el esquema de PLAN.md (§6.2 y P12): cada bloque entrena únicamente
con el pasado anterior al corte menos al menos `gap_days` días calendario
completos de separación, evitando que ventanas recientes o vuelos nocturnos
crucen entre entrenamiento y validación, y protegiendo la exclusión de `test`.
"""

from dataclasses import dataclass
from typing import Iterator, Sequence

import numpy as np
import pandas as pd


def _normalize_day(ts: pd.Timestamp | str) -> pd.Timestamp:
    stamp = pd.Timestamp(ts)
    if stamp.tzinfo is not None:
        stamp = stamp.tz_convert("UTC").tz_localize(None)
    return stamp.normalize()


def _normalize_calendar_series(dates: pd.Series | Sequence) -> pd.Series:
    s = pd.to_datetime(pd.Series(dates).reset_index(drop=True), errors="raise")
    if s.isna().any():
        raise ValueError("La serie temporal contiene valores nulos (NaT).")
    if s.dt.tz is not None:
        s = s.dt.tz_convert("UTC").dt.tz_localize(None)
    return s.dt.normalize()


@dataclass(frozen=True)
class TemporalBlock:
    """Un bloque de validación temporal creciente con límites calendario inclusivos."""

    name: str
    train_end: pd.Timestamp
    val_start: pd.Timestamp
    val_end: pd.Timestamp

    def __post_init__(self) -> None:
        object.__setattr__(self, "train_end", _normalize_day(self.train_end))
        object.__setattr__(self, "val_start", _normalize_day(self.val_start))
        object.__setattr__(self, "val_end", _normalize_day(self.val_end))


# Cuatro bloques de PLAN.md (§6.2) sobre feb-2024..ago-2025 dejando 1 día calendario
# completo de colchón antes de cada ventana de validación (>= 24 h reales incluso de 23:59 a 00:00).
OFFICIAL_BLOCKS: tuple[TemporalBlock, ...] = (
    TemporalBlock(
        name="bloque_1",
        train_end=pd.Timestamp("2024-11-29"),
        val_start=pd.Timestamp("2024-12-01"),
        val_end=pd.Timestamp("2025-01-31"),
    ),
    TemporalBlock(
        name="bloque_2",
        train_end=pd.Timestamp("2025-01-30"),
        val_start=pd.Timestamp("2025-02-01"),
        val_end=pd.Timestamp("2025-03-31"),
    ),
    TemporalBlock(
        name="bloque_3",
        train_end=pd.Timestamp("2025-03-30"),
        val_start=pd.Timestamp("2025-04-01"),
        val_end=pd.Timestamp("2025-05-31"),
    ),
    TemporalBlock(
        name="bloque_4",
        train_end=pd.Timestamp("2025-05-30"),
        val_start=pd.Timestamp("2025-06-01"),
        val_end=pd.Timestamp("2025-08-31"),
    ),
)


def build_expanding_blocks(
    dates: pd.Series | Sequence,
    n_blocks: int = 4,
    gap_days: int = 1,
    min_train_fraction: float = 0.4,
) -> tuple[TemporalBlock, ...]:
    """Construye `n_blocks` ventanas crecientes contiguas en validación con `gap_days` de colchón."""
    if n_blocks < 1:
        raise ValueError(f"n_blocks debe ser >= 1; recibido {n_blocks}.")
    if gap_days < 0:
        raise ValueError(f"gap_days debe ser >= 0; recibido {gap_days}.")
    if not (0.0 < min_train_fraction < 1.0):
        raise ValueError(
            f"min_train_fraction debe estar en (0, 1); recibido {min_train_fraction}."
        )

    norm = _normalize_calendar_series(dates)
    if norm.empty:
        raise ValueError("No se pueden construir bloques sobre una serie de fechas vacía.")

    min_day = norm.min()
    max_day = norm.max()
    total_days = int((max_day - min_day).days) + 1
    warmup_days = max(1, int(round(total_days * min_train_fraction)))

    first_train_end = min_day + pd.Timedelta(days=warmup_days - 1)
    first_val_start = first_train_end + pd.Timedelta(days=gap_days + 1)
    val_span_days = int((max_day - first_val_start).days) + 1
    if val_span_days < n_blocks:
        raise ValueError(
            f"Rango temporal insuficiente ({total_days} días) para {n_blocks} bloques "
            f"con min_train_fraction={min_train_fraction} y gap_days={gap_days}."
        )

    edges = np.linspace(0, val_span_days, n_blocks + 1, dtype=int)
    blocks: list[TemporalBlock] = []
    for idx in range(n_blocks):
        v_start = first_val_start + pd.Timedelta(days=int(edges[idx]))
        v_end = first_val_start + pd.Timedelta(days=int(edges[idx + 1]) - 1)
        t_end = v_start - pd.Timedelta(days=gap_days + 1)
        blocks.append(
            TemporalBlock(
                name=f"bloque_{idx + 1}",
                train_end=t_end,
                val_start=v_start,
                val_end=v_end,
            )
        )
    return tuple(blocks)


class ExpandingTemporalSplitter:
    """Divisor temporal creciente compatible con scikit-learn (`split`, `get_n_splits`)."""

    def __init__(
        self,
        dates: pd.Series | Sequence,
        blocks: Sequence[TemporalBlock] | None = None,
        *,
        n_blocks: int = 4,
        gap_days: int = 1,
        min_train_fraction: float = 0.4,
        max_allowed_date: pd.Timestamp | str | None = None,
    ) -> None:
        if gap_days < 0:
            raise ValueError(f"gap_days debe ser >= 0; recibido {gap_days}.")

        self._norm_dates = _normalize_calendar_series(dates)
        self.gap_days = int(gap_days)
        self.max_allowed_date = (
            _normalize_day(max_allowed_date) if max_allowed_date is not None else None
        )

        if self.max_allowed_date is not None and (self._norm_dates > self.max_allowed_date).any():
            found_max = self._norm_dates.max().date().isoformat()
            limit_str = self.max_allowed_date.date().isoformat()
            raise ValueError(
                f"Se detectaron fechas ({found_max}) posteriores a la fecha máxima permitida "
                f"({limit_str}); posible contaminación con el conjunto de test."
            )

        resolved_blocks = (
            tuple(blocks)
            if blocks is not None
            else build_expanding_blocks(
                self._norm_dates,
                n_blocks=n_blocks,
                gap_days=self.gap_days,
                min_train_fraction=min_train_fraction,
            )
        )
        if not resolved_blocks:
            raise ValueError("La lista de bloques temporales no puede estar vacía.")

        for block in resolved_blocks:
            if block.val_end < block.val_start:
                raise ValueError(
                    f"El bloque '{block.name}' tiene val_end < val_start "
                    f"({block.val_end.date()} < {block.val_start.date()})."
                )
            calendar_gap = int((block.val_start - block.train_end).days) - 1
            if calendar_gap < self.gap_days:
                raise ValueError(
                    f"El bloque '{block.name}' deja {calendar_gap} días de separación, "
                    f"menor que gap_days={self.gap_days}."
                )

        self.blocks: tuple[TemporalBlock, ...] = resolved_blocks

    def get_n_splits(self, X=None, y=None, groups=None) -> int:
        return len(self.blocks)

    def iter_named_splits(
        self, X=None
    ) -> Iterator[tuple[TemporalBlock, np.ndarray, np.ndarray]]:
        if X is not None and len(X) != len(self._norm_dates):
            raise ValueError(
                f"Longitud de X ({len(X)}) no coincide con dates ({len(self._norm_dates)})."
            )

        dates_arr = self._norm_dates.to_numpy()
        for block in self.blocks:
            train_idx = np.flatnonzero(dates_arr <= block.train_end.to_datetime64())
            val_idx = np.flatnonzero(
                (dates_arr >= block.val_start.to_datetime64())
                & (dates_arr <= block.val_end.to_datetime64())
            )
            if len(train_idx) == 0 or len(val_idx) == 0:
                raise ValueError(
                    f"El bloque '{block.name}' quedó vacío "
                    f"(n_train={len(train_idx)}, n_val={len(val_idx)})."
                )
            actual_gap = (
                int(
                    (
                        self._norm_dates.iloc[val_idx].min()
                        - self._norm_dates.iloc[train_idx].max()
                    ).days
                )
                - 1
            )
            if actual_gap < self.gap_days:
                raise AssertionError(
                    f"Violación de separación temporal en '{block.name}': "
                    f"gap real {actual_gap} < {self.gap_days}."
                )
            yield block, train_idx, val_idx

    def split(self, X=None, y=None, groups=None) -> Iterator[tuple[np.ndarray, np.ndarray]]:
        for _, train_idx, val_idx in self.iter_named_splits(X):
            yield train_idx, val_idx


def summarize_blocks(
    dates: pd.Series | Sequence,
    y: pd.Series | Sequence,
    splitter: ExpandingTemporalSplitter,
) -> pd.DataFrame:
    """Tabla resumen de cobertura temporal y distribución del objetivo por bloque."""
    norm_dates = _normalize_calendar_series(dates)
    y_ser = pd.Series(y, dtype="float64").reset_index(drop=True)
    if len(norm_dates) != len(y_ser):
        raise ValueError(
            f"Longitudes distintas entre dates ({len(norm_dates)}) e y ({len(y_ser)})."
        )

    rows: list[dict] = []
    for block, train_idx, val_idx in splitter.iter_named_splits():
        train_dates = norm_dates.iloc[train_idx]
        val_dates = norm_dates.iloc[val_idx]
        y_val = y_ser.iloc[val_idx]
        rows.append(
            {
                "block": block.name,
                "train_start": train_dates.min().date().isoformat(),
                "train_end": train_dates.max().date().isoformat(),
                "val_start": val_dates.min().date().isoformat(),
                "val_end": val_dates.max().date().isoformat(),
                "gap_days_actual": int((val_dates.min() - train_dates.max()).days) - 1,
                "n_train": int(len(train_idx)),
                "n_val": int(len(val_idx)),
                "y_val_mean": float(y_val.mean()),
                "y_val_median": float(y_val.median()),
                "y_val_p90": float(np.percentile(y_val, 90)),
                "pct_delayed_15": float((y_val >= 15.0).mean()),
            }
        )
    return pd.DataFrame(rows)
