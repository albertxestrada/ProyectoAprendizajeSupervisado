"""Constructores sintéticos de lotes Parquet congelados compatibles al 100 % con P14 (D15)."""

from pathlib import Path
import sys

import numpy as np
import pandas as pd

if str(Path(__file__).resolve().parents[2]) not in sys.path:
    sys.path.append(str(Path(__file__).resolve().parents[2]))

from config import FEATURE_AVAILABILITY
from src.pipeline import feature_groups


def make_frozen_parquet_df(
    n_rows: int = 24,
    seed: int = 42,
    *,
    start_date: str = "2024-03-01",
    freq: str = "1D",
    include_expected_nans: bool = True,
) -> pd.DataFrame:
    """
    Construye un DataFrame sintético con las 119 columnas exactas de los lotes
    `{train|test}_AAAA-MM.parquet` de P14 (10 claves/etiquetas + 109 variables
    de `config.FEATURE_AVAILABILITY`), incluyendo `NaN` esperados en `_dest`,
    `recent_delay_median` y `drct_metar_origin` que `src.pipeline.build_preprocessor`
    imputa por corte.
    """
    rng = np.random.default_rng(seed)
    dates = pd.date_range(start_date, periods=n_rows, freq=freq)
    dep_utc = pd.to_datetime(dates, utc=True) + pd.to_timedelta(
        rng.integers(360, 1320, size=n_rows), unit="m"
    )
    elapsed_min = rng.integers(70, 320, size=n_rows)
    arr_utc = dep_utc + pd.to_timedelta(elapsed_min, unit="m")
    cutoff_utc = dep_utc - pd.Timedelta(hours=4)

    airlines = np.array(["DL", "AA", "UA", "WN"])
    origins = np.array(["ATL", "DFW", "ORD", "DEN", "LAX"])
    dests = np.array(["MCO", "JFK", "BNA", "SEA", "TPA"])

    picked_airlines = rng.choice(airlines, size=n_rows)
    picked_origins = rng.choice(origins, size=n_rows)
    picked_dests = rng.choice(dests, size=n_rows)
    arr_delay = rng.normal(4.0, 28.0, size=n_rows).round(1)

    binary = pd.Series((arr_delay >= 15.0).astype("int8"), dtype="Int8")
    causes = np.array(
        ["Delay_Carrier", "Delay_Weather", "Delay_NAS", "Delay_LateAircraft"],
        dtype=object,
    )
    picked_causes = rng.choice(causes, size=n_rows)
    delay_label = np.where(arr_delay >= 15.0, picked_causes, "OnTime").astype(object)
    cause_label = np.where(arr_delay >= 15.0, picked_causes, pd.NA)
    quarantine = np.zeros(n_rows, dtype=bool)
    if n_rows >= 4:
        # Simular una fila con retraso sin causa desglosada (cuarentena multiclase)
        quarantine[0] = True
        delay_label[0] = None
        cause_label[0] = None

    data: dict[str, object] = {
        "FlightDate": pd.to_datetime(dates.date),
        "Flight_Number_Reporting_Airline": np.arange(1000, 1000 + n_rows, dtype="int64"),
        "CRSDep_utc": dep_utc,
        "CRSArr_utc": arr_utc,
        "T_corte_utc": cutoff_utc,
        "binary_delay": binary,
        "delay_label": pd.Series(delay_label, dtype="object"),
        "cause_label": pd.Series(cause_label, dtype="object"),
        "label_quarantine": quarantine,
        "ArrDelay": arr_delay.astype("float64"),
    }

    groups = feature_groups(list(FEATURE_AVAILABILITY))
    cat_set = set(groups["categorica"])
    bin_set = set(groups["binaria"])
    circ_set = set(groups["circular"])

    for col in FEATURE_AVAILABILITY:
        if col == "Reporting_Airline":
            data[col] = pd.Series(picked_airlines, dtype="object")
        elif col == "Origin":
            data[col] = pd.Series(picked_origins, dtype="object")
        elif col == "Dest":
            data[col] = pd.Series(picked_dests, dtype="object")
        elif col in cat_set:
            # Códigos WMO como float32 con algún vacío si es destino
            wmo = rng.choice([0.0, 1.0, 3.0, 61.0, 95.0], size=n_rows).astype("float32")
            if include_expected_nans and col.endswith("_dest") and n_rows >= 3:
                wmo[::3] = np.nan
            data[col] = wmo
        elif col in bin_set:
            vals = rng.choice([0, 1], size=n_rows, p=[0.85, 0.15])
            if col in ("is_weekend", "is_holiday_window") or col.startswith("wx_") or col.endswith("_was_missing"):
                data[col] = vals.astype("int64")
            else:
                data[col] = vals.astype("float32")
        elif col in circ_set:
            angles = rng.uniform(0.0, 360.0, size=n_rows).astype("float32")
            if include_expected_nans and (col.endswith("_dest") or col == "drct_metar_origin") and n_rows >= 4:
                angles[1::4] = np.nan
            data[col] = angles
        elif col in ("faa_size_origin", "faa_size_dest"):
            sizes = rng.choice([0, 1, 2, 3], size=n_rows).astype("int64")
            if col == "faa_size_origin":
                sizes[:] = 3  # los 20 hubs son tamaño large (3)
            data[col] = sizes
        elif col == "CRSElapsedTime":
            data[col] = elapsed_min.astype("float32")
        elif col == "Distance":
            data[col] = rng.uniform(250.0, 2400.0, size=n_rows).round(0).astype("float32")
        elif col == "recent_flight_count":
            counts = rng.integers(0, 25, size=n_rows).astype("float32")
            if include_expected_nans and n_rows >= 4:
                counts[0] = 0.0
            data[col] = counts
        elif col in ("recent_delay_median", "recent_delay_rate"):
            vals = (
                rng.normal(2.0, 12.0, size=n_rows).astype("float32")
                if col == "recent_delay_median"
                else rng.uniform(0.0, 0.6, size=n_rows).astype("float32")
            )
            if include_expected_nans and n_rows >= 4:
                vals[0] = np.nan
            data[col] = vals
        else:
            vals = rng.normal(10.0, 5.0, size=n_rows).astype("float32")
            if include_expected_nans and col.endswith("_dest") and n_rows >= 3:
                vals[::3] = np.nan
            data[col] = vals

    return pd.DataFrame(data)


def write_parquet(df: pd.DataFrame, directory: Path, name: str = "train_2024-03.parquet") -> Path:
    """Escribe un DataFrame sintético en Parquet dentro de un directorio temporal."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    df.to_parquet(path, index=False)
    return path
