"""Constructores de Parquets limpios sintéticos para probar src.regression."""

from pathlib import Path

import numpy as np
import pandas as pd


def make_clean_minimal_df(n_rows: int = 24, seed: int = 42) -> pd.DataFrame:
    """Simula el Parquet limpio mínimo entregado por Preprocesamiento (aún sin FE)."""
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2024-02-01", periods=n_rows, freq="3D")
    airlines = np.array(["DL", "AA", "UA", "WN"])
    origins = np.array(["ATL", "DFW", "ORD", "DEN", "LAX"])
    dests = np.array(["JFK", "MIA", "SEA", "BOS", "SFO"])
    origin_ids = {"ATL": 10397, "DFW": 11298, "ORD": 13930, "DEN": 11292, "LAX": 12892}

    picked_origins = rng.choice(origins, size=n_rows)
    return pd.DataFrame(
        {
            "FlightDate": dates,
            "Reporting_Airline": rng.choice(airlines, size=n_rows),
            "Flight_Number_Reporting_Airline": np.arange(1000, 1000 + n_rows, dtype="int64"),
            "OriginAirportID": [origin_ids[o] for o in picked_origins],
            "Origin": picked_origins,
            "Dest": rng.choice(dests, size=n_rows),
            "CRSDepTime": rng.choice([600, 930, 1415, 1845, 2155], size=n_rows),
            "CRSArrTime": rng.choice([815, 1145, 1630, 2100, 2350], size=n_rows),
            "CRSElapsedTime": rng.uniform(75.0, 320.0, size=n_rows).round(1),
            "Distance": rng.uniform(250.0, 2400.0, size=n_rows).round(1),
            "temperature_2m_previous_day1": rng.normal(16.0, 8.0, size=n_rows).round(2),
            "vsby": rng.uniform(2.0, 10.0, size=n_rows).round(2),
            "skyc1": rng.choice(["CLR", "FEW", "SCT", "BKN", "OVC"], size=n_rows),
            # Etiqueta de clasificación compartida en splits/*.parquet (no debe entrar en X)
            "delay_label": rng.choice(["OnTime", "Delay_Carrier", "Delay_Weather"], size=n_rows),
            "ArrDelay": rng.normal(4.0, 28.0, size=n_rows).round(1),
        }
    )


def make_clean_fe_df(n_rows: int = 24, seed: int = 42) -> pd.DataFrame:
    """Simula el Parquet limpio cuando Preprocesamiento ya incluye Ingeniería de Características."""
    rng = np.random.default_rng(seed + 1)
    df = make_clean_minimal_df(n_rows=n_rows, seed=seed)
    df["recent_delay_median"] = rng.normal(2.0, 12.0, size=n_rows).round(2)
    df["recent_delay_rate15"] = rng.uniform(0.0, 0.6, size=n_rows).round(3)
    df["recent_flight_count"] = rng.integers(3, 45, size=n_rows)
    df["origin_hourly_departures"] = rng.integers(10, 80, size=n_rows)
    df["headwind_component"] = rng.normal(0.0, 25.0, size=n_rows).round(2)
    df["ceiling_ft"] = rng.choice([1200.0, 3500.0, 8000.0, np.nan], size=n_rows)
    df["hour_sin"] = np.sin(2 * np.pi * (df["CRSDepTime"] // 100) / 24.0)
    df["hour_cos"] = np.cos(2 * np.pi * (df["CRSDepTime"] // 100) / 24.0)
    df["is_holiday_window"] = rng.choice([0, 1], size=n_rows, p=[0.9, 0.1])
    df["faa_hub_size"] = rng.choice(["large_hub", "medium_hub"], size=n_rows)
    return df


def write_parquet(df: pd.DataFrame, directory: Path, name: str = "train.parquet") -> Path:
    """Escribe un DataFrame sintético en Parquet dentro de un directorio temporal."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    df.to_parquet(path, index=False)
    return path
