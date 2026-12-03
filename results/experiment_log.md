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

### R5 · Ronda controlada de mejoras (muestra idéntica; confirmación completa pendiente)

**2026-12-02 ·** `RANDOM_STATE=42`, 15.000 filas por lote mensual (180.000 vuelos en total), cuarentena excluida, mismos vuelos para todos los modelos y `15.000` vuelos de validación por corte. Los cuatro cortes usados por este checkout tienen un día de pausa. `dylan_branch` está 14 commits por delante y 16 por detrás de `origin/main`; la punta actual de `main` usa dos días de pausa, termina el train el 29-ene-2025, quita `faa_size_origin` y añade variables como `recent_delay_was_missing` y `weather_group`. Esta R5 no está alineada con ese contrato y no se presenta como resultado posterior al merge. `test_*.parquet` no se leyó.

| Modelo | Parámetros | RMSE medio ± σ | MedAE medio ± σ | MAE medio | R² medio | Mejora RMSE vs. `train_mean` | Mejora MedAE vs. `zero` | Regla dual |
|---|---|---:|---:|---:|---:|---:|---:|---|
| `train_mean` | Media de `y_train` | 52,25 ± 11,12 | 19,49 ± 2,20 | 27,53 | −0,029 | — | — | Ancla |
| `zero` | Constante `0` | 52,43 ± 12,28 | 14,00 ± 1,00 | 24,62 | −0,026 | — | — | Ancla |
| `ridge_tuned` | `alpha=100`, `scale=True` | 50,56 ± 10,57 | 16,32 ± 3,20 | 25,26 | +0,036 | 4/4 | 0/4 | No |
| `lightgbm_tuned` (L2) | `lr=0.03`, `leaves=95`, `min_child=100`, `subsample=0.8`, `colsample=0.7`, `L1=0.5`, `L2=15`, `n_estimators=300` | **50,35 ± 10,62** | 16,40 ± 2,80 | 25,45 | +0,044 | 4/4 | 0/4 | No |
| `lightgbm_l1` | `objective=regression_l1`, `lr=0.05`, `leaves=63`, `min_child=50`, `subsample=0.8`, `colsample=0.8`, `n_estimators=300` | 51,46 ± 11,43 | **11,33 ± 1,82** | **22,61** | +0,006 | 4/4 | 4/4 | **Sí, 4/4** |
| `lightgbm_huber_a09` | `objective=huber`, `alpha=0.9`; resto igual a L1 | 51,67 ± 11,54 | 15,35 ± 1,52 | 24,86 | −0,001 | 4/4 | 1/4 | No; descartado |

Métricas por corte (minutos; `n_train/n_val` idéntico entre modelos):

| Modelo | Corte | `n_train/n_val` | RMSE | MedAE | MAE | R² | Sesgo medio |
|---|---|---:|---:|---:|---:|---:|---:|
| `train_mean` | 1 | 29.495/15.000 | 47,43 | 15,72 | 23,91 | −0,001 | −1,29 |
| `train_mean` | 2 | 74.490/15.000 | 70,43 | 20,18 | 34,45 | −0,026 | −11,28 |
| `train_mean` | 3 | 119.471/15.000 | 40,51 | 21,11 | 24,49 | −0,081 | +11,10 |
| `train_mean` | 4 | 164.563/15.000 | 50,62 | 20,94 | 27,25 | −0,007 | +4,32 |
| `zero` | 1 | 29.495/15.000 | 47,79 | 13,00 | 22,45 | −0,016 | −6,00 |
| `zero` | 2 | 74.490/15.000 | 72,37 | 15,00 | 33,22 | −0,084 | −20,10 |
| `zero` | 3 | 119.471/15.000 | 38,98 | 13,00 | 18,85 | −0,001 | +0,99 |
| `zero` | 4 | 164.563/15.000 | 50,57 | 15,00 | 23,94 | −0,005 | −3,62 |
| `ridge_tuned` | 1 | 29.495/15.000 | 46,13 | 16,69 | 24,17 | +0,053 | +1,46 |
| `ridge_tuned` | 2 | 74.490/15.000 | 67,72 | 21,11 | 34,19 | +0,051 | −5,25 |
| `ridge_tuned` | 3 | 119.471/15.000 | 39,09 | 12,24 | 18,86 | −0,007 | −1,10 |
| `ridge_tuned` | 4 | 164.563/15.000 | 49,29 | 15,23 | 23,83 | +0,045 | −2,86 |
| `lightgbm_tuned` | 1 | 29.495/15.000 | 46,22 | 15,63 | 23,85 | +0,050 | +0,65 |
| `lightgbm_tuned` | 2 | 74.490/15.000 | 67,67 | 21,02 | 34,71 | +0,053 | −2,92 |
| `lightgbm_tuned` | 3 | 119.471/15.000 | 38,92 | 13,49 | 19,52 | +0,002 | +3,23 |
| `lightgbm_tuned` | 4 | 164.563/15.000 | 48,61 | 15,45 | 23,71 | +0,071 | −0,13 |
| `lightgbm_l1` | 1 | 29.495/15.000 | 47,15 | 10,71 | 20,94 | +0,011 | −9,94 |
| `lightgbm_l1` | 2 | 74.490/15.000 | 70,03 | 14,14 | 31,39 | −0,015 | −18,60 |
| `lightgbm_l1` | 3 | 119.471/15.000 | 38,97 | 9,10 | 16,56 | −0,000 | −5,73 |
| `lightgbm_l1` | 4 | 164.563/15.000 | 49,69 | 11,38 | 21,56 | +0,030 | −9,00 |
| `lightgbm_huber_a09` | 1 | 29.495/15.000 | 47,26 | 12,91 | 22,07 | +0,006 | −5,47 |
| `lightgbm_huber_a09` | 2 | 74.490/15.000 | 70,40 | 17,03 | 32,88 | −0,025 | −14,86 |
| `lightgbm_huber_a09` | 3 | 119.471/15.000 | 39,06 | 15,45 | 20,34 | −0,005 | +4,52 |
| `lightgbm_huber_a09` | 4 | 164.563/15.000 | 49,96 | 16,00 | 24,16 | +0,019 | −1,48 |

Pareadas $\Delta_k$ respecto a las anclas (`RMSE_modelo − RMSE_train_mean`; `MedAE_modelo − MedAE_zero`, negativo es mejor):

| Modelo | Corte 1 (RMSE / MedAE) | Corte 2 | Corte 3 | Corte 4 |
|---|---:|---:|---:|---:|
| `ridge_tuned` | −1,30 / +3,69 | −2,71 / +6,11 | −1,42 / −0,76 | −1,34 / +0,23 |
| `lightgbm_tuned` | −1,21 / +2,63 | −2,76 / +6,02 | −1,60 / +0,49 | −2,01 / +0,45 |
| `lightgbm_l1` | −0,28 / −2,29 | −0,40 / −0,86 | −1,54 / −3,90 | −0,94 / −3,62 |
| `lightgbm_huber_a09` | −0,17 / −0,09 | −0,03 / +2,03 | −1,46 / +2,45 | −0,66 / +1,00 |

**Diagnóstico y decisión provisional.** Julio (`corte_2`) es el bloque más difícil. L1 apenas mejora el RMSE de `train_mean` (70,03 vs. 70,43 min), pero sí reduce MedAE (14,14 vs. 15,00) y tiene sesgo medio de −18,60 min. El error medio baja a −91,41 min en retrasos de 60–180 min y −302,84 min en `>=180 min` (415 vuelos; RMSE de tramo 356,96 min): el regresor subestima la cola extrema. Por hora local, el sesgo alcanza −28,80 min a las 18 h y el RMSE máximo por hora es 105,08 min a las 22 h; por `faa_size_dest`, el RMSE va de 57,90 (nonhub, n=705) a 73,75 min (large, n=8.014), y CLT es el origen más difícil (124,99 min, n=932). Son señales descriptivas de concentración temporal/operativa, no evidencia suficiente para introducir una variable nueva; no se añadieron variables post-`T_corte`. Huber se descarta porque solo cumple ambas anclas en 1/4 cortes. L1 queda como **selección provisional de la muestra**, no como selección final.

Las tablas completas y reproducibles están en `results/tables/r5_controlled_summary.csv`, `r5_controlled_per_block.csv`, `r5_paired_deltas.csv` y `r5_corte_2_*.csv`. Los JSON de los cuatro candidatos R5 incluyen `git_commit` y `datos_sha256` del manifiesto actual, parámetros, métricas por corte y `prediccion_control` calculada con el ajuste final **de la muestra** sobre la primera fila de la misma muestra determinista: Ridge `−4,71`, LightGBM L2 `−4,02`, L1 `−11,84` y Huber `+1,82` min. Ese control no sustituye al del modelo final de desarrollo completo. Los registros R2 históricos no incluidos en R5 conservan su procedencia anterior y no se mezclan con esta comparación.

**Confirmación de desarrollo completo pendiente.** El lector estricto rechaza un vuelo de `desarrollo_2024-08.parquet` con `Flight_Number_Reporting_Airline` nulo (25-ago-2024, F9, MIA→ATL; `ArrDelay=-5`, `OnTime`), aunque las etiquetas no sean nulas. Una extracción experimental que sustituyó solo la clave técnica de validación por un ID de fila llegó a 4,839 GiB de RSS observado y terminó por `SIGKILL` en el entorno compartido antes de completar la carga; no se obtuvieron métricas completas ni se guardó un modelo final. La anomalía no se descartó silenciosamente. Véase H30 y el bloqueo registrado en `docs/ESTADO.md`.

### I1 · Regresión con probabilidades OOF (bloqueado; sin métricas)

**Expectativa:** comprobar si `P(retraso)` o las probabilidades por causa aportan señal adicional frente al mejor regresor sin OOF. El contraste previsto usa la misma muestra enlazada 1:1, los mismos cortes activos y semilla; informa cobertura, parámetros, RMSE, MedAE, MAE, sesgo y Δ pareadas por corte, y exige superar `train_mean` en RMSE y `zero` en MedAE en cada corte.

**Diagnóstico:** en esta revisión de `dylan_branch`, `data/processed/oof_probs.parquet` no existe y el notebook 04 no tiene una corrida completa guardada. El productor C7 escribe `p_<clase>`; se adaptó y probó el cargador I1 para normalizar ese formato a `prob_<clase>`. Los 12 lotes de desarrollo montados no cumplen el contrato activo: falta `recent_delay_was_missing`, sobra la histórica `faa_size_origin` y agosto contiene una clave nula. R1 (desarrollo completo) y R2/R5 (muestra de 180.000 filas) son universos distintos; además, los resultados muestreados preceden a la pausa de dos días y al contrato actual. No se pueden reutilizar como contraste I1. Las pruebas dirigidas de I1/C7 pasan (15/15); la suite de regresión pasa 47/49 y sus dos errores son las comprobaciones smoke contra esos Parquet incompatibles.

**Decisión:** experimento **no ejecutado**. No se generaron predicciones ni se simularon probabilidades. P14 debe reconciliar y volver a publicar desarrollo sin falsificar claves; después Alberto podrá generar OOF real con C7 y se reanudará I1 desde `notebooks/05_regression.ipynb`. No hay conclusión sobre la utilidad de la clasificación para la regresión ni selección final.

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
| P11 | 2026-12-02 | EDA de vuelos: atípicos y representatividad (A10) | IQR (k = 1,5) y MAD (\|M\| > 3,5) marcan el 9,2 % y el 9,1 % de `ArrDelay`, por encima de ~50 min: el 42 % de los retrasos, así que no se recorta; el límite va de 33 a 83 min según el mes. 0 conflictos de `FLIGHT_KEY` en el año. Representatividad en destino de 0,84 (large) a 1,57 (nonhub); en origen 0 para los tamaños menores (H28) | `notebooks/01_eda_bts.ipynb` §1, §4 y §5b |
| P12 | 2026-12-01 | Partición temporal | La del PLAN (D13): 4 cortes que crecen, validación abr/jul/oct-2024 y ene-2025, test feb-2025 a ene-2026, 1 día de pausa (H17) | `config.py`; `src/preprocessing.py`; `tests/test_p12_partition.py`; `auditorias/audit_p12.py` |
| P13 | 2026-12-01 | Pipeline de preprocesado | `ColumnTransformer` con 5 ramas (D14); 109 variables pasan a 309 columnas float32 sin nulos; se reajusta en cada corte con `cv_splits()` | `src/pipeline.py`; `tests/test_p13_pipeline.py` |
| P14 | 2026-12-01 | Calidad y congelación (código) | Cadena por mes, scorecard (ACEPTAR/NOTIFICAR/CUARENTENA), informe de 8 dimensiones y manifiesto con SHA-256; probado con mar-2024 (ACEPTAR). Congelación de los 24 meses pendiente de `datos-v3` | `src/dataset.py`; `src/quality.py`; `src/freeze.py`; `tests/test_p14_quality.py` |

---

*Última actualización: 2026-12-02*
