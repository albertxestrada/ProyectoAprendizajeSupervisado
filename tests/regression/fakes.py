"""Constructores de Parquets sintéticos YA transformados por Preprocesamiento (P13/P14)."""

from pathlib import Path

import numpy as np
import pandas as pd


def make_transformed_minimal_df(n_rows: int = 24, seed: int = 42) -> pd.DataFrame:
    """
    Simula el Parquet entregado por Preprocesamiento ya limpio y con `X` ya
    transformada (numérica, escalada, codificada y sin nulos), aún sin FE.
    """
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2024-02-01", periods=n_rows, freq="3D")
    airlines = np.array(["DL", "AA", "UA", "WN"])
    origins = np.array(["ATL", "DFW", "ORD", "DEN", "LAX"])
    origin_ids = {"ATL": 10397, "DFW": 11298, "ORD": 13930, "DEN": 11292, "LAX": 12892}

    picked_origins = rng.choice(origins, size=n_rows)
    picked_airlines = rng.choice(airlines, size=n_rows)

    return pd.DataFrame(
        {
            # Clave única y referencia temporal
            "FlightDate": dates,
            "Reporting_Airline": picked_airlines,
            "Flight_Number_Reporting_Airline": np.arange(1000, 1000 + n_rows, dtype="int64"),
            "OriginAirportID": [origin_ids[o] for o in picked_origins],
            # Metadatos auxiliares opcionales conservados fuera de X (para clasificación y R4/I3)
            "Origin": picked_origins,
            "dep_hour_local": rng.choice([6, 9, 14, 18, 21], size=n_rows),
            "delay_label": rng.choice(["OnTime", "Delay_Carrier", "Delay_Weather"], size=n_rows),
            # Predictoras X YA transformadas (escaladas / ordinales / one-hot, finitas y sin nulos)
            "num__Distance": rng.normal(0.0, 1.0, size=n_rows).round(4),
            "num__CRSElapsedTime": rng.normal(0.0, 1.0, size=n_rows).round(4),
            "num__temperature_2m_previous_day1": rng.normal(0.0, 1.0, size=n_rows).round(4),
            "num__vsby": rng.normal(0.0, 1.0, size=n_rows).round(4),
            "ord__skyc1": rng.choice([0.0, 1.0, 2.0, 3.0, 4.0], size=n_rows),
            "cat__Origin_ATL": (picked_origins == "ATL").astype("float64"),
            "cat__Origin_DFW": (picked_origins == "DFW").astype("float64"),
            "cat__Reporting_Airline_DL": (picked_airlines == "DL").astype("float64"),
            # Objetivo de regresión en minutos reales con signo
            "ArrDelay": rng.normal(4.0, 28.0, size=n_rows).round(1),
        }
    )


def make_transformed_fe_df(n_rows: int = 24, seed: int = 42) -> pd.DataFrame:
    """Simula el Parquet transformado cuando Preprocesamiento ya añade Ingeniería de Características."""
    rng = np.random.default_rng(seed + 1)
    df = make_transformed_minimal_df(n_rows=n_rows, seed=seed)
    recent_raw = rng.normal(2.0, 12.0, size=n_rows).round(2)
    # Metadato en minutos reales para el baseline de regla directa (R1) y tamaño FAA (R4)
    df["recent_delay_median_raw"] = recent_raw
    df["faa_hub_size"] = rng.choice(["large_hub", "medium_hub"], size=n_rows)
    # Nuevas predictoras X ya transformadas por Preprocesamiento
    df["num__recent_delay_median"] = ((recent_raw - recent_raw.mean()) / (recent_raw.std() + 1e-6)).round(4)
    df["num__recent_delay_rate15"] = rng.normal(0.0, 1.0, size=n_rows).round(4)
    df["num__origin_hourly_departures"] = rng.normal(0.0, 1.0, size=n_rows).round(4)
    df["num__headwind_component"] = rng.normal(0.0, 1.0, size=n_rows).round(4)
    df["num__ceiling_ft"] = rng.normal(0.0, 1.0, size=n_rows).round(4)
    df["num__ceiling_ft_was_missing"] = rng.choice([0.0, 1.0], size=n_rows, p=[0.85, 0.15])
    df["num__hour_sin"] = rng.uniform(-1.0, 1.0, size=n_rows).round(4)
    df["num__hour_cos"] = rng.uniform(-1.0, 1.0, size=n_rows).round(4)
    df["num__is_holiday_window"] = rng.choice([0.0, 1.0], size=n_rows, p=[0.9, 0.1])
    return df


def write_parquet(df: pd.DataFrame, directory: Path, name: str = "train.parquet") -> Path:
    """Escribe un DataFrame sintético en Parquet dentro de un directorio temporal."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    df.to_parquet(path, index=False)
    return path
