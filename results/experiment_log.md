# Experiment Log — Anticipando el Caos Aéreo

> Registro de todos los experimentos del proyecto. Cada fila documenta
> un run para garantizar reproducibilidad y facilitar la comparacion.

## Clasificacion (8 clases de retraso)

| # | Fecha | Modelo | Hiperparametros | Balanceo | Features | Macro F1 (val) | Accuracy (val) | Notas |
|---|---|---|---|---|---|---|---|---|
| C01 | | LogisticRegression | default | class_weight='balanced' | baseline | | | Baseline clasificacion |
| C02 | | RandomForest | n_estimators=100 | class_weight='balanced' | baseline | | | |
| C03 | | XGBoost | default | scale_pos_weight | baseline | | | |
| C04 | | LightGBM | default | is_unbalance=True | baseline | | | |
| C05 | | Mejor C01-C04 | tuned | SMOTE | + weather | | | Con features meteorologicas |
| C06 | | Mejor C01-C04 | tuned | SMOTE | + jet stream | | | Con headwind/tailwind |
| C07 | | Mejor C01-C04 | tuned | SMOTE | all features | | | Feature engineering completo |

## Regresion (`ArrDelay` en minutos · 4 cortes estacionales P12, `test` intacto)

### Baselines `R1` sobre el 100 % de `desarrollo` (`3.514.855` vuelos limpios, `drop_quarantine=True`)

| # | Fecha | Modelo | Configuracion | corte_1 (abr-24) RMSE | corte_2 (jul-24) RMSE | corte_3 (oct-24) RMSE | corte_4 (ene-25) RMSE | RMSE medio ± σ | MedAE medio ± σ | MAE medio | R² medio | Tiempo (s) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| R1-01 | 2026-12-02 | `train_mean` | DummyRegressor(strategy='mean') | 47.76 | 72.18 | 41.29 | 54.49 | **53.93 ± 11.36** | 19.74 ± 2.13 | 28.02 | -0.029 | 0.09 |
| R1-02 | 2026-12-02 | `zero` | ConstantDelayRegressor(0.0) | 48.14 | 74.22 | 39.77 | 54.35 | 54.12 ± 12.63 | 14.00 ± 1.00 | 24.97 | -0.027 | 0.08 |
| R1-03 | 2026-12-02 | `train_median` | DummyRegressor(strategy='median') | 49.26 | 75.44 | 39.88 | 54.91 | 54.87 ± 13.00 | **12.25 ± 1.30** | **24.25** | -0.054 | 0.16 |
| R1-04 | 2026-12-02 | `recent_delay_rule` | `recent_delay_median` (P6) + respaldo `train_median` | 49.36 | 74.41 | 41.07 | 55.03 | 54.97 ± 12.12 | 12.75 ± 1.48 | 25.39 | -0.064 | 0.23 |

### Candidatos `R2` sobre muestra estratificada (`15.000`/mes = `180.000` vuelos, `src.pipeline.build_preprocessor` por corte)

| # | Fecha | Modelo | Hiperparametros clave | corte_1 RMSE | corte_2 RMSE | corte_3 RMSE | corte_4 RMSE | RMSE medio ± σ | MedAE medio ± σ | MAE medio | R² medio | Tiempo fit (s) | Candidato JSON |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| R2-00a | 2026-12-02 | `train_mean` (ancla RMSE) | media de `y_train` | 47.43 | 70.43 | 40.51 | 50.62 | 52.25 ± 11.12 | 19.49 ± 2.20 | 27.53 | -0.029 | 0.00 | — |
| R2-00b | 2026-12-02 | `zero` (ancla MedAE) | constante `0.0` | 47.79 | 72.37 | 38.98 | 50.57 | 52.43 ± 12.28 | 14.00 ± 1.00 | 24.62 | -0.026 | 0.00 | — |
| R2-01 | 2026-12-02 | `linear` | OLS SVD (316 cols, `scale=True`) | 46.20 | 67.78 | 39.10 | 49.33 | 50.60 ± 10.59 | 16.33 ± 3.22 | 25.32 | +0.034 | 7.24 | — |
| R2-02 | 2026-12-02 | `linear_ols_pruned` | `drop_first=True` + poda colinealidad `A11` | 46.29 | 67.75 | 39.16 | 49.33 | 50.63 ± 10.55 | 16.16 ± 3.11 | 25.29 | +0.033 | 8.80 | — |
| R2-03 | 2026-12-02 | `ridge_tuned` | `alpha=100.0`, `scale=True` | 46.13 | 67.72 | 39.09 | 49.29 | 50.56 ± 10.57 | 16.32 ± 3.20 | 25.26 | +0.036 | 6.31 | `results/candidates/reg_ridge_tuned.json` |
| R2-04 | 2026-12-02 | `lasso` | `alpha=0.1` (anula 245/316 cols = 77.5 %) | 46.34 | 67.73 | 39.05 | 49.43 | 50.64 ± 10.56 | 16.84 ± 3.48 | 25.55 | +0.033 | 19.59 | — |
| R2-05 | 2026-12-02 | `elastic_net` | `alpha=0.1, l1_ratio=0.5` | 46.28 | 67.77 | 39.03 | 49.44 | 50.63 ± 10.59 | 16.48 ± 3.39 | 25.33 | +0.033 | 19.19 | — |
| R2-06 | 2026-12-02 | `decision_tree` | `max_depth=12, min_samples_leaf=50` | 48.14 | 69.30 | 40.05 | 49.67 | 51.79 ± 10.75 | 16.62 ± 2.46 | 26.68 | -0.013 | 24.34 | — |
| R2-07 | 2026-12-02 | `random_forest` | `n_estimators=100, max_depth=16, min_samples_leaf=50` | 46.25 | 67.94 | 39.03 | 49.09 | 50.58 ± 10.67 | 17.43 ± 2.68 | 25.71 | +0.036 | 18.58 | `results/candidates/reg_random_forest.json` |
| R2-08 | 2026-12-02 | `lightgbm_early_stop` | L2 + parada temprana interna (`gap_days=1`, `rounds=35`) | 46.19 | **67.44** | 39.59 | 48.98 | 50.55 ± 10.33 | 17.20 ± 2.87 | 25.83 | +0.034 | 17.11 | `results/candidates/reg_lightgbm_early_stop.json` |
| R2-09 | 2026-12-02 | **`lightgbm_tuned` (Ganador RMSE)** | `lr=0.03, leaves=95, min_child=100, sub=0.8, col=0.7, l1=0.5, l2=15` | **46.17** | 67.66 | **38.95** | **48.59** | **50.35 ± 10.61** | 16.39 ± 2.86 | 25.44 | **+0.044** | 45.43 | `results/candidates/reg_lightgbm_tuned.json` |
| R2-10 | 2026-12-02 | **`lightgbm_l1` (Ganador Pareto)** | `objective='regression_l1', n_estimators=300, leaves=63` | 47.21 | 69.92 | 38.96 | 49.65 | 51.43 ± 11.38 | **11.36 ± 1.79** | **22.61** | +0.007 | 28.58 | `results/candidates/reg_lightgbm_l1.json` |
| R2-11 | 2026-12-02 | `lightgbm_signed_log` | `TransformedTargetRegressor(sign·log1p)` | 47.31 | 71.19 | 38.72 | 49.87 | 51.77 ± 11.95 | 13.07 ± 1.26 | 23.66 | -0.002 | 28.04 | `results/candidates/reg_lightgbm_signed_log.json` |

## Objetivos (`PLAN_v2.md` §4)

| Tarea | Metrica principal | Criterio relativo de exito |
|---|---|---|
| Clasificacion | AUC-PR + Log-loss | Superar a `DummyClassifier(prior)` y `recent_delay_median >= 15` en los 4 cortes |
| Regresion | **RMSE** (principal) y **MedAE** (secundaria) | Superar a `train_mean` en RMSE y a `0` en MedAE en los 4 cortes (`MAPE` prohibida) |

## Instrucciones

1. Llenar cada fila al completar un experimento
2. Registrar hiperparametros exactos (o referir al notebook)
3. Reportar metricas sobre **validation set** (sep-oct 2024)
4. El **test set** (nov-dic 2024) se usa SOLO para la evaluacion final
5. Guardar figuras en `results/figures/` y tablas en `results/tables/`

## Trazabilidad de preprocesamiento

| # | Fecha | Fase | Cambio | Evidencia |
|---|---|---|---|---|
| P1 | 2026-11-27 | Contrato y trazabilidad | Contrato actualizado, periodo real documentado y Open-Meteo corregido como pronóstico archivado | `data/data_contract.md`; `data/manifest.csv`; 26 hashes y tamaños verificados |
| P2 | 2026-11-27 | Lista blanca de variables | Se añadió `FEATURES_ALLOWED` y `validate_features()`; las variables operativas y objetivos quedan fuera de `X` | `config.py`; `src/data_loading.py`; `tests/test_features.py` |
| P3 | 2026-11-27 | Carga y transformación | Corregidas UTC 2400, etiqueta >=15, límites temporales, carga meteorológica/IEM y bearing | `src/data_loading.py`; `src/preprocessing.py`; `src/feature_engineering.py`; `tests/test_p3_preprocessing.py` |
| P4 | 2026-11-27 | Horas UTC | Conversión por zona IANA de origen y destino, T_corte UTC y cuarentena de aeropuertos sin zona | `src/preprocessing.py`; `tests/test_p4_timezone.py` |
| P5 | 2026-11-27 | Etiquetas | ArrDelay >=15, causa dominante con desempate fijo, cuarentena de cancelados y causas ausentes, regresión con ArrDelay | `config.py`; `src/preprocessing.py`; pruebas P3/P5 |
| P6 | 2026-11-27 | Ventana de retrasos recientes | Mediana, tasa ≥15 y conteo por aerolínea/aeropuerto en 2 h antes del corte; cancelados con retraso acumulado | `src/feature_engineering.py`; `tests/test_p6_recent_delays.py` |
| P7 | 2026-11-27 | Congestión programada | Conteos UTC por hora de salidas y llegadas programadas en origen/destino, incluyendo cancelados | `src/feature_engineering.py`; `config.py`; `tests/test_p7_scheduled_congestion.py` |
| P8 | 2026-12-01 | Pronóstico archivado | Cruce de `_previous_day1` en origen (salida) y destino (llegada); lluvia reconstruida (H1); 0 corridas tras el corte (H9) | `src/preprocessing.py`; `tests/test_p8_forecast.py`; `auditorias/audit_p8.py` |
| P9 | 2026-12-01 | Clima observado | Último METAR antes de T_corte en origen y destino, 25 variables por lado (D11); 100 % con METAR en origen (H10) | `src/preprocessing.py`; `tests/test_p9_metar.py`; `auditorias/audit_p9.py` |
| B3, P10 | 2026-12-01 | Aeropuertos, calendario y ruta | `airports.csv` completa para 356 aeropuertos (D12); rumbo para todos y tamaño FAA en X | `src/data/reference.py`; `src/feature_engineering.py`; `tests/data/test_reference.py` |
| P11 | 2026-12-01 | EDA de vuelos | Ventana feb-2024–ene-2025: prevalencia 22,2 % (14,0–32,4 % por mes), Security 0,2 % de los retrasos, ArrDelay con cola hasta 56 h, retraso del 8 % al 31 % según la hora (H11–H16) | `notebooks/01_eda_bts.ipynb`; `src/data/load.py` (`start`/`end`) |
| P11 | 2026-12-02 | EDA de clima | Ventana feb-2024–ene-2025: Open-Meteo completo salvo `rain` y con `showers` = 0; METAR sin huecos de más de 4 h y con trazas en el 47 % de la precipitación; dos vientos imposibles; el pronóstico acierta la temperatura (MAE 1,7 °C) y solo el 13 % de las tormentas; nieve, tormenta y engelante en origen llevan el retraso del 22 % al 48–64 % (H21–H26) | `notebooks/02_eda_weather.ipynb` |
| P12 | 2026-12-01 | Partición temporal | La del PLAN (D13): 4 cortes que crecen, validación abr/jul/oct-2024 y ene-2025, test feb-2025 a ene-2026, 1 día de pausa (H17) | `config.py`; `src/preprocessing.py`; `tests/test_p12_partition.py`; `auditorias/audit_p12.py` |
| P13 | 2026-12-01 | Pipeline de preprocesado | `ColumnTransformer` con 5 ramas (D14); 109 variables pasan a 309 columnas float32 sin nulos; se reajusta en cada corte con `cv_splits()` | `src/pipeline.py`; `tests/test_p13_pipeline.py` |
| P14 | 2026-12-01 | Calidad y congelación (código) | Cadena por mes, scorecard (ACEPTAR/NOTIFICAR/CUARENTENA), informe de 8 dimensiones y manifiesto con SHA-256; probado con mar-2024 (ACEPTAR). Congelación de los 24 meses pendiente de `datos-v3` | `src/dataset.py`; `src/quality.py`; `src/freeze.py`; `tests/test_p14_quality.py` |

---

*Última actualización: 2026-12-02*
