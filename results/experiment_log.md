# Experiment Log — Anticipando el Caos Aéreo

> Registro de todos los experimentos del proyecto. Cada fila documenta
> un run para garantizar reproducibilidad y facilitar la comparacion.

## Clasificacion (binaria «se retrasa» y causa; PLAN_v2 §9, D18)

> Cuatro cortes temporales (D13): corte_1 valida abril-2024, corte_2 julio, corte_3 octubre y corte_4 enero-2025.
> Principal: AUC-PR de la binaria `P(retraso) = 1 − P(OnTime)`; desempata el log-loss. Sin SMOTE ni `is_unbalance`.
> Cada fila se llena con la corrida completa de `notebooks/04_classification.ipynb` (`SAMPLE_PER_MONTH = None`);
> la prevalencia de cada corte va en la columna de referencia, porque el AUC-PR de un modelo sin información es la prevalencia.
> Las filas siguen vacías hasta esa corrida: nada de lo de abajo es un resultado todavía.

| # | Fecha | Modelo | Hiperparametros | Corte | Prevalencia | AUC-PR | ROC-AUC | Log-loss | Brier | Notas |
|---|---|---|---|---|---|---|---|---|---|---|
| C01 | | DummyClassifier(prior) | — | 1 / 2 / 3 / 4 | | | | | | Referencia: AUC-PR = prevalencia |
| C02 | | Regla `recent_delay_median >= 15` | umbral 15, probabilidades de train | 1 / 2 / 3 / 4 | | | | | | Baseline (C1) |
| C03 | | LogisticRegression | C=1, max_iter=1000, `heavy_log1p=True` | 1 / 2 / 3 / 4 | | | | | | Baseline (C1) |
| C04 | | DecisionTree | max_depth=8, min_samples_leaf=100 | 1 / 2 / 3 / 4 | | | | | | Candidato (C2) |
| C05 | | RandomForest | 150 árboles, max_depth=14, max_samples=0,3 | 1 / 2 / 3 / 4 | | | | | | Candidato (C2) |
| C06 | | LightGBM | por defecto del cuaderno | 1 / 2 / 3 / 4 | | | | | | Candidato (C2) |
| C07 | | LightGBM afinado | `results/tables/c3_search.csv` | 1 / 2 / 3 / 4 | | | | | | Búsqueda sobre los cuatro cortes (C3) |

Resumen entre cortes (media ± desviación) y causa:

| Modelo | AUC-PR media ± desv | Log-loss media ± desv | AUC-PR macro por causa (corte 4) | Notas |
|---|---|---|---|---|
| C01–C07 | | | | `results/tables/c6_cause_metrics.csv`, `c5_operating_points.csv` |

## Regresion (AirTime en minutos)

| # | Fecha | Modelo | Hiperparametros | Features | MAE (val) | RMSE (val) | R² (val) | Notas |
|---|---|---|---|---|---|---|---|---|
| R01 | | LinearRegression | default | Distance only | | | | Baseline: Distance→AirTime (r≈0.97) |
| R02 | | RandomForest | n_estimators=100 | baseline | | | | |
| R03 | | XGBoost | default | baseline | | | | |
| R04 | | LightGBM | default | baseline | | | | |
| R05 | | Mejor R01-R04 | tuned | + classifier_proba | | | | Pipeline jerarquico |
| R06 | | Mejor R01-R04 | tuned | + jet stream | | | | Con headwind/tailwind |
| R07 | | Mejor R01-R04 | tuned | all features | | | | Feature engineering completo |

## Objetivos

| Tarea | Metrica | Objetivo |
|---|---|---|
| Clasificacion | Macro F1 | ≥ 0.55 |
| Regresion | MAE | ≤ 15 min |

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
| P11 | 2026-12-02 | EDA de vuelos: atípicos y representatividad (A10) | IQR (k = 1,5) y MAD (\|M\| > 3,5) marcan el 9,2 % y el 9,1 % de `ArrDelay`, por encima de ~50 min: el 42 % de los retrasos, así que no se recorta; el límite va de 33 a 83 min según el mes. 0 conflictos de `FLIGHT_KEY` en el año. Representatividad en destino de 0,84 (large) a 1,57 (nonhub); en origen 0 para los tamaños menores (H28) | `notebooks/01_eda_bts.ipynb` §1, §4 y §5b |
| P12 | 2026-12-01 | Partición temporal | La del PLAN (D13): 4 cortes que crecen, validación abr/jul/oct-2024 y ene-2025, test feb-2025 a ene-2026, 1 día de pausa (H17) | `config.py`; `src/preprocessing.py`; `tests/test_p12_partition.py`; `auditorias/audit_p12.py` |
| P13 | 2026-12-01 | Pipeline de preprocesado | `ColumnTransformer` con 5 ramas (D14); 109 variables pasan a 309 columnas float32 sin nulos; se reajusta en cada corte con `cv_splits()` | `src/pipeline.py`; `tests/test_p13_pipeline.py` |
| P14 | 2026-12-01 | Calidad y congelación (código) | Cadena por mes, scorecard (ACEPTAR/NOTIFICAR/CUARENTENA), informe de 8 dimensiones y manifiesto con SHA-256; probado con mar-2024 (ACEPTAR). Congelación de los 24 meses pendiente de `datos-v3` | `src/dataset.py`; `src/quality.py`; `src/freeze.py`; `tests/test_p14_quality.py` |

---

*Última actualización: 2026-12-01*
