# Experiment Log — Anticipando el Caos Aéreo

> Registro de todos los experimentos del proyecto. Cada fila documenta
> un run para garantizar reproducibilidad y facilitar la comparacion.

## Clasificacion (binaria «se retrasa» y causa; PLAN_v2 §9, D18)

> Cuatro cortes temporales (D13): corte_1 valida abril-2024, corte_2 julio, corte_3 octubre y corte_4 enero-2025.
> Principal: AUC-PR de la binaria `P(retraso) = 1 − P(OnTime)`; desempata el log-loss. Sin SMOTE ni `is_unbalance`.
> Corrida completa de `notebooks/04_classification.ipynb` (3-dic-2026, `SAMPLE_PER_MONTH = None`, `FAST_MODEL = False`, semilla 42, `RUN_FINAL = False`: el test sigue cerrado),
> sobre `feature/clasificacion-alberto` en `99a3526`, con los 24 Parquet de 115 variables. Cada celda lista los cuatro cortes en orden (1 / 2 / 3 / 4);
> ROC-AUC y Brier son la media de los cuatro cortes. El AUC-PR de un modelo sin información es la prevalencia de cada corte.

| # | Fecha | Modelo | Hiperparametros | Corte | Prevalencia | AUC-PR | ROC-AUC (media) | Log-loss | Brier (media) | Notas |
|---|---|---|---|---|---|---|---|---|---|---|
| C01 | 2026-12-03 | DummyClassifier(prior) | — | 1 / 2 / 3 / 4 | 0,2092 / 0,3239 / 0,1399 / 0,1958 | 0,2092 / 0,3239 / 0,1399 / 0,1958 | 0,5000 | 0,5130 / 0,6495 / 0,4380 / 0,4969 | 0,1704 | Referencia: AUC-PR = prevalencia |
| C02 | 2026-12-03 | Regla `recent_delay_median >= 15` | umbral 15, probabilidades de train | 1 / 2 / 3 / 4 | 0,2092 / 0,3239 / 0,1399 / 0,1958 | 0,2249 / 0,3486 / 0,1426 / 0,2205 | 0,5264 | 0,5089 / 0,6399 / 0,4333 / 0,4900 | 0,1679 | Baseline (C1): casi no mejora al prior |
| C03 | 2026-12-03 | LogisticRegression | C=1, max_iter=1000, escalado por defecto (D35) | 1 / 2 / 3 / 4 | 0,2092 / 0,3239 / 0,1399 / 0,1958 | 0,3909 / 0,5239 / 0,2218 / 0,3650 | 0,6699 | 0,5032 / 0,5801 / 0,3920 / 0,4674 | 0,1561 | Baseline (C1); 49 a 744 s por corte |
| C04 | 2026-12-03 | DecisionTree | max_depth=8, min_samples_leaf=100 | 1 / 2 / 3 / 4 | 0,2092 / 0,3239 / 0,1399 / 0,1958 | 0,3325 / 0,5171 / 0,1928 / 0,3431 | 0,6481 | 0,4898 / 0,5806 / 0,4062 / 0,4669 | 0,1560 | Candidato (C2) |
| C05 | 2026-12-03 | RandomForest | 150 árboles, max_depth=14, max_samples=0,3 | 1 / 2 / 3 / 4 | 0,2092 / 0,3239 / 0,1399 / 0,1958 | 0,3818 / 0,5417 / 0,2077 / 0,3854 | 0,6720 | 0,4800 / 0,5788 / 0,4022 / 0,4602 | 0,1540 | Candidato (C2) |
| C06 | 2026-12-03 | LightGBM | por defecto del cuaderno (400 árboles, 63 hojas, lr 0,08) | 1 / 2 / 3 / 4 | 0,2092 / 0,3239 / 0,1399 / 0,1958 | 0,4057 / 0,5481 / 0,2351 / 0,4081 | 0,6936 | 0,4713 / 0,5675 / 0,3881 / 0,4469 | 0,1497 | Candidato (C2) |
| C07 | 2026-12-03 | LightGBM afinado | `subsample=0,8, reg_lambda=10, num_leaves=127, n_estimators=200, min_child_samples=50, learning_rate=0,05, colsample_bytree=0,5` (`results/candidates/c3_best_params.json`; búsqueda en `results/tables/c3_search.csv`) | 1 / 2 / 3 / 4 | 0,2092 / 0,3239 / 0,1399 / 0,1958 | 0,4094 / 0,5542 / 0,2333 / 0,4083 | 0,6939 | 0,4689 / 0,5659 / 0,3889 / 0,4470 | 0,1495 | Búsqueda de 12 configuraciones sobre los cuatro cortes (C3, 48 ajustes) |

Resumen entre cortes (media ± desviación) y causa:

| Modelo | AUC-PR media ± desv | Log-loss media ± desv | AUC-PR macro por causa (corte 4) | Notas |
|---|---|---|---|---|
| C01 prior | 0,2172 ± 0,0772 | 0,5243 ± 0,0894 | — | |
| C02 regla ≥ 15 | 0,2341 ± 0,0851 | 0,5180 ± 0,0874 | — | |
| C03 logística | 0,3754 ± 0,1238 | 0,4857 ± 0,0782 | — | |
| C04 árbol | 0,3464 ± 0,1329 | 0,4859 ± 0,0723 | — | |
| C05 random forest | 0,3792 ± 0,1365 | 0,4803 ± 0,0735 | — | |
| C06 LightGBM | 0,3992 ± 0,1281 | 0,4685 ± 0,0747 | — | |
| C07 LightGBM afinado | 0,4013 ± 0,1313 | 0,4677 ± 0,0737 | 0,1404 (lift medio 3,86) | `results/tables/c6_cause_metrics.csv`, `c5_operating_points.csv` |

**Lectura (3-dic-2026).**

- **Orden de los modelos:** LightGBM > Random Forest ≈ logística > árbol > regla > prior, tanto en AUC-PR como en log-loss. La regla `recent_delay_median >= 15` apenas supera al prior (+0,017 de AUC-PR).
- **C3 frente al LightGBM por defecto:** +0,0021 de AUC-PR medio (corte 1 +0,0037, corte 2 +0,0061, corte 3 −0,0018, corte 4 +0,0002; gana en 3 de 4) y −0,0008 de log-loss (gana en 2 de 4). La desviación entre cortes es 0,13, así que la diferencia es un empate práctico: la búsqueda no aporta de forma apreciable.
- **Dependencia del mes:** la prevalencia y el AUC-PR cambian mucho entre cortes (octubre 0,14 y 0,23; julio 0,32 y 0,55). Por eso se informa la desviación y no solo la media.
- **Curva de aprendizaje (C4, corte 4):** con 0,32, 0,81, 1,61 y 3,23 millones de vuelos de entrenamiento, el AUC-PR de validación pasa de 0,3901 a 0,3998, 0,4039 y 0,4073, y la brecha con entrenamiento queda en 0,2457, 0,1260, 0,1475 y 0,1280. La validación casi se aplana al multiplicar por diez los datos: más vuelos del mismo periodo ayudarían poco; la brecha estable apunta a varianza y a señal limitada en estas variables.
- **Punto de operación (C5, corte 4, prevalencia 0,1958):** con precisión 0,5 el recall es 0,2748 (umbral 0,3297); con 0,6, 0,1682; con 0,7, 0,0796. Falta elegir el punto con el equipo.
- **Causa (C6, corte 4):** AUC-PR uno contra el resto de 0,1438 (Carrier), 0,1821 (LateAircraft), 0,1702 (NAS) y 0,0654 (Weather, prevalencia 0,0089, lift 7,3); macro 0,1404. El recall con argmax es muy bajo (0,0025 a 0,0576), esperable con clases raras y sin reponderar.

**C7 · probabilidades fuera de pliegue (D21).** `data/processed/oof_probs.parquet`: 2.961.054 vuelos en los diez meses de abril de 2024 a enero de 2025, con cobertura igual al Parquet congelado en cada mes y `validate_oof` sin fallos (`oof_probs.meta.json`: `is_sample: false`, `full_coverage_checked: true`, semilla 42, LightGBM con los hiperparámetros de C07). SHA-256 del Parquet: `2e33b0aaf1d3392a898e0b9de86f6b589273738a480f657011b7e8c0ba04fbfb`. AUC-PR por mes (el de los cuatro meses oficiales coincide con el del corte): 0,4094 (abr), 0,5250 (may), 0,4777 (jun), 0,5542 (jul), 0,4938 (ago), 0,3273 (sep), 0,2333 (oct), 0,3710 (nov), 0,4009 (dic), 0,4083 (ene). Tiempos de entrenamiento: de 57 s (534.966 vuelos) a 201 s (3.229.093). El test no se abrió.

## Regresion (`ArrDelay` en minutos · 4 cortes estacionales P12, `test` intacto)

### Baselines `R1` sobre el 100 % de `desarrollo` (`3.514.855` vuelos limpios, `drop_quarantine=True`)

> **Histórico (2-dic):** esta tabla corresponde a la congelación y cortes anteriores. La revalidación con el release actual (115 features, pausa de dos días) está en «Revalidación 3-dic» más abajo; no mezclar ambas.

| # | Fecha | Modelo | Configuracion | corte_1 (abr-24) RMSE | corte_2 (jul-24) RMSE | corte_3 (oct-24) RMSE | corte_4 (ene-25) RMSE | RMSE medio ± σ | MedAE medio ± σ | MAE medio | R² medio | Tiempo (s) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| R1-01 | 2026-12-02 | `train_mean` | DummyRegressor(strategy='mean') | 47.76 | 72.18 | 41.29 | 54.49 | **53.93 ± 11.36** | 19.74 ± 2.13 | 28.02 | -0.029 | 0.09 |
| R1-02 | 2026-12-02 | `zero` | ConstantDelayRegressor(0.0) | 48.14 | 74.22 | 39.77 | 54.35 | 54.12 ± 12.63 | 14.00 ± 1.00 | 24.97 | -0.027 | 0.08 |
| R1-03 | 2026-12-02 | `train_median` | DummyRegressor(strategy='median') | 49.26 | 75.44 | 39.88 | 54.91 | 54.87 ± 13.00 | **12.25 ± 1.30** | **24.25** | -0.054 | 0.16 |
| R1-04 | 2026-12-02 | `recent_delay_rule` | `recent_delay_median` (P6) + respaldo `train_median` | 49.36 | 74.41 | 41.07 | 55.03 | 54.97 ± 12.12 | 12.75 ± 1.48 | 25.39 | -0.064 | 0.23 |

### Candidatos `R2` sobre muestra estratificada (`15.000`/mes = `180.000` vuelos, `src.pipeline.build_preprocessor` por corte)

> **Histórico (2-dic):** estos resultados usan el contrato anterior y no representan la corrida actual de R2. Véase «Revalidación 3-dic».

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

**Estado histórico (2-dic):** el lector estricto rechazaba una clave incompleta en `desarrollo_2024-08.parquet` y una extracción experimental terminó por `SIGKILL` antes de completar el modelo. P14 resolvió la clave al mandar ese vuelo a cuarentena (H30/H32). La revalidación actual de R1 leyó 3.514.854 filas limpias; no se ajustó un modelo final con desarrollo completo.

### Revalidación R1/R2 tras P14/D35 (2026-12-03)

**Expectativa:** verificar primero el artefacto publicado de desarrollo y evaluar R1 con todo el desarrollo; recontrastar los dos LightGBM candidatos de R5 en una muestra mensual fija de 15.000 vuelos, semilla 42, los cuatro cortes oficiales y las mismas filas por candidato. La decisión dual exige `RMSE < train_mean` y `MedAE < zero` en cada corte. No evaluar test ni utilizar probabilidades sintéticas.

**Procedencia y cobertura:** `datos-v2`, 12/12 Parquet de desarrollo con SHA-256 y tamaño coincidentes con `data/manifest.csv`, 115 features y 3.514.854 vuelos; lector estricto exitoso mes a mes. Huella agregada SHA-256 de los doce hashes del manifiesto: `b2803fa032798df7ab83cb15b27deb7b2d16d70436a560a28887e02638e7400b`. Código en `a6e5ad5ef9`; `RANDOM_STATE=42`, `SPLIT_GAP_DAYS=2`. Ningún `test_*.parquet` fue abierto.

**R1 — desarrollo completo, lectura acotada por mes:** se cargaron solo `FlightDate`, `ArrDelay`, `CRSElapsedTime`, `CRSDep_utc`, `CRSArr_utc` y `recent_delay_median`, evitando materializar las 115 columnas. `n_val` es el bloque de validación completo; el hueco entre entrenamiento y validación respeta los dos días configurados.

| Corte | Train/validación | Modelo | RMSE | MedAE | MAE | Sesgo |
|---|---:|---|---:|---:|---:|---:|
| 1 | 534.966 / 291.281 | `train_mean` | 51,13 | 16,17 | 24,68 | −1,34 |
| 1 | 534.966 / 291.281 | `train_median` | 52,62 | 11,00 | 22,39 | −12,51 |
| 1 | 534.966 / 291.281 | `zero` | 51,52 | 13,00 | 23,01 | −6,51 |
| 1 | 534.966 / 291.281 | `recent_delay_rule` | 52,78 | 12,00 | 23,92 | −12,68 |
| 2 | 1.430.148 / 305.747 | `train_mean` | 72,25 | 20,31 | 35,12 | −11,39 |
| 2 | 1.430.148 / 305.747 | `train_median` | 75,50 | 14,00 | 33,98 | −24,70 |
| 2 | 1.430.148 / 305.747 | `zero` | 74,28 | 15,00 | 33,75 | −20,70 |
| 2 | 1.430.148 / 305.747 | `recent_delay_rule` | 74,31 | 15,00 | 34,93 | −22,17 |
| 3 | 2.332.608 / 308.634 | `train_mean` | 41,03 | 21,44 | 24,77 | +11,47 |
| 3 | 2.332.608 / 308.634 | `train_median` | 39,51 | 11,00 | 17,58 | −2,97 |
| 3 | 2.332.608 / 308.634 | `zero` | 39,41 | 13,00 | 18,94 | +1,03 |
| 3 | 2.332.608 / 308.634 | `recent_delay_rule` | 40,85 | 11,00 | 18,61 | −7,26 |
| 4 | 3.229.093 / 267.203 | `train_mean` | 51,33 | 21,12 | 27,54 | +4,46 |
| 4 | 3.229.093 / 267.203 | `train_median` | 51,86 | 13,00 | 23,07 | −8,66 |
| 4 | 3.229.093 / 267.203 | `zero` | 51,26 | 15,00 | 24,17 | −3,66 |
| 4 | 3.229.093 / 267.203 | `recent_delay_rule` | 51,94 | 13,00 | 24,09 | −10,35 |

Pareadas por corte para `recent_delay_rule`: `ΔRMSE` frente a `train_mean` = `+1,65`, `+2,06`, `−0,18`, `+0,61`; `ΔMedAE` frente a `zero` = `−1`, `0`, `−2`, `−2` min. **No pasa la regla dual**: no mejora RMSE en tres cortes y empata MedAE en el segundo.

**R2 — muestra común de 180.000 filas (15.000 por mes):** ambos LightGBM y las referencias se evaluaron sobre exactamente la misma muestra y cortes. L2 usa `objective=regression`, `n_estimators=300`, `learning_rate=0.03`, `num_leaves=95`, `min_child_samples=100`, `subsample=0.8`, `subsample_freq=1`, `colsample_bytree=0.7`, `reg_alpha=0.5`, `reg_lambda=15`, `n_jobs=2`, `random_state=42`. L1 usa `objective=regression_l1`, `n_estimators=300`, `learning_rate=0.05`, `num_leaves=63`, `min_child_samples=50`, `subsample=0.8`, `subsample_freq=1`, `colsample_bytree=0.8`, `reg_alpha=0`, `reg_lambda=0`, `n_jobs=2`, `random_state=42`.

| Corte | Modelo | n train / n val | RMSE | ΔRMSE vs `train_mean` | MedAE | ΔMedAE vs `zero` | MAE | Sesgo |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | LightGBM L1 | 29.054 / 15.000 | 49,41 | −0,36 | 10,79 | −2,21 | 21,24 | −9,95 |
| 2 | LightGBM L1 | 74.062 / 15.000 | 64,61 | −0,59 | 13,93 | −1,07 | 30,70 | −18,13 |
| 3 | LightGBM L1 | 118.913 / 15.000 | 45,82 | −1,17 | 9,44 | −3,56 | 17,10 | −5,81 |
| 4 | LightGBM L1 | 164.019 / 15.000 | 49,58 | −0,92 | 11,69 | −3,31 | 21,68 | −8,79 |
| 1 | LightGBM L2 | 29.054 / 15.000 | 48,59 | −1,19 | 15,14 | +2,14 | 23,77 | −0,40 |
| 2 | LightGBM L2 | 74.062 / 15.000 | 61,99 | −3,21 | 20,72 | +5,72 | 33,38 | −3,23 |
| 3 | LightGBM L2 | 118.913 / 15.000 | 45,51 | −1,47 | 13,18 | +0,18 | 19,58 | +1,96 |
| 4 | LightGBM L2 | 164.019 / 15.000 | 48,71 | −1,79 | 15,48 | +0,48 | 23,81 | −0,23 |

Medias de muestra: L1 RMSE `52,36`, MedAE `11,46`, MAE `22,68`, sesgo `−10,67` min; L2 RMSE `51,20`, MedAE `16,13`, MAE `25,14`, sesgo `−0,47` min. **Decisión:** L1 pasa la regla dual en 4/4 de esta muestra; L2 mejora RMSE en 4/4, pero falla MedAE en los cuatro. El sesgo negativo de L1, especialmente en julio, requiere diagnóstico R3/R4; no se atribuye causalidad ni se declara modelo final.

Las tablas de la primera comprobación L1/L2 están en `results/tables/r1_full_recheck_2026-12-03.csv`, `r2_sample_recheck_summary_2026-12-03.csv` y `r2_sample_recheck_per_block_2026-12-03.csv`.

### Revalidación ampliada R2–R4 sobre la misma muestra (2026-12-03)

**Expectativa:** comparar todas las familias candidatas activas y las cuatro referencias en idénticos vuelos/cortes; aplicar la regla dual por corte y diagnosticar R3/R4 solo con una variante elegible. No confundir la muestra con la confirmación de desarrollo completo ni usar información no disponible en `T_corte`.

**Diseño y cobertura:** el runner [`scripts/revalidate_regression.py`](../scripts/revalidate_regression.py) carga únicamente `split="desarrollo"` de `2024-02` a `2025-01`, excluye cuarentena, fija 15.000 filas estratificadas por mes con semilla 42 (180.000 en total), usa las 115 variables actuales y los cuatro cortes oficiales con pausa de dos días. Todos los modelos tienen `n_val=15.000` por corte y los mismos `n_train` (29.054, 74.062, 118.913 y 164.019). `src.regression.evaluate.evaluate_model_cv` elimina cada copia tras el corte y el runner fuerza recolección entre modelos; R4 también recolecta entre cortes. Los candidatos usan `src.pipeline.build_preprocessor` (P13), con escalado en los modelos lineales; las referencias R1 se evalúan directamente. No se leyó `test_*.parquet` ni se consumieron probabilidades de clasificación.

**Diagnóstico R2:** se compararon 15 variantes: los candidatos supervisados usan el preprocesador P13 y sus parámetros exactos están registrados en la columna `params` del CSV; las cuatro referencias se evalúan directamente. Solo `lightgbm_l1` cumple la regla dual en los cuatro cortes; la variante con menor RMSE medio (`lightgbm_tuned`) falla MedAE en 4/4.

| Modelo | RMSE medio | MedAE medio | MAE medio | Sesgo medio | Cortes con regla dual |
|---|---:|---:|---:|---:|---:|
| `lightgbm_tuned` | **51,20** | 16,13 | 25,14 | −0,47 | 0/4 |
| `lightgbm` (L2 base) | 51,40 | 16,16 | 25,38 | −0,44 | 0/4 |
| `random_forest` | 51,43 | 17,46 | 25,66 | +0,26 | 0/4 |
| `lasso` | 51,56 | 16,92 | 25,53 | −1,26 | 2/4 |
| `elastic_net` | 51,56 | 16,77 | 25,42 | −1,43 | 2/4 |
| `ridge` | 51,59 | 16,91 | 25,67 | −1,25 | 2/4 |
| `linear` | 51,62 | 16,91 | 25,66 | −1,30 | 2/4 |
| `linear_ols_pruned` | 51,63 | 16,83 | 25,65 | −1,30 | 2/4 |
| `lightgbm_l1` | 52,36 | **11,46** | **22,68** | −10,67 | **4/4** |
| `decision_tree` | 52,49 | 16,43 | 26,52 | +0,14 | 0/4 |
| `lightgbm_signed_log` | 52,74 | 13,23 | 23,77 | −7,80 | 3/4 |
| `train_mean` | 53,11 | 19,41 | 27,54 | +0,52 | ancla |
| `zero` | 53,41 | 14,00 | 24,73 | −7,19 | ancla |
| `train_median` | 54,18 | 12,25 | 24,00 | −11,94 | 1/4 |
| `recent_delay_rule` | 54,21 | 12,88 | 25,10 | −12,82 | 1/4 |

Para L1, las diferencias pareadas por corte (`modelo − ancla`) son `ΔRMSE` = `−0,36`, `−0,59`, `−1,17`, `−0,92` min frente a `train_mean`, y `ΔMedAE` = `−2,21`, `−1,07`, `−3,56`, `−3,31` min frente a `zero`. El L2 afinado reduce RMSE en todos los cortes (−1,19, −3,21, −1,47, −1,79), pero empeora MedAE en todos (+2,14, +5,72, +0,18, +0,48). Por tanto, no sustituye a L1 bajo la regla dual del proyecto.

**Diagnóstico R3 — tramos de retraso real:** en el conjunto de validaciones, el 1,375 % de vuelos con retraso `>=180 min` aporta el 66,46 % del MSE de L1; al sumar `60–180 min` (6,305 % de vuelos), ambos tramos aportan el 89,22 % del MSE. La contribución extrema es consistente entre cortes (63,70–71,53 %), aunque el soporte varía:

| Corte | n `>=180` | % validación | RMSE `>=180` | Sesgo `>=180` | % MSE `>=180` | % MSE conjunto `>=60` |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 153 | 1,02 % | 390,51 | −328,37 | 63,70 % | 88,07 % |
| 2 | 425 | 2,83 % | 314,52 | −278,19 | 67,13 % | 91,86 % |
| 3 | 86 | 0,57 % | 511,76 | −417,65 | 71,53 % | 87,77 % |
| 4 | 161 | 1,07 % | 382,01 | −319,51 | 63,73 % | 87,11 % |

**Diagnóstico R4 — segmentos y capacidad:** L1 mantiene sesgo medio negativo en los cuatro cortes, con mayor magnitud en julio. En corte 2 la hora local 23 muestra RMSE 97,41 min y sesgo −27,83 min (`n=216`); en corte 4 el RMSE por hora llega a 71,92 min a las 22 (`n=363`). Entre hubs con al menos 100 observaciones, IAH en corte 4 tiene RMSE 97,82 (`n=521`), CLT en corte 2 84,13 (`n=906`) y MSP en corte 3 86,74 (`n=503`). Los grupos de tamaño FAA cambian por corte y algunos tienen poco soporte, por lo que son descripciones, no fundamento causal para añadir variables. En enero, el mayor error muestreado es un retraso real de 1.729 min predicho como −6,11 min.

Curva cronológica en corte 4:

| Fracción de train | n train | RMSE train | RMSE validación | Brecha val−train | MedAE validación |
|---:|---:|---:|---:|---:|---:|
| 0,2 | 32.804 | 45,96 | 49,43 | +3,47 | 12,19 |
| 0,4 | 65.608 | 47,10 | 49,34 | +2,24 | 12,15 |
| 0,6 | 98.411 | 51,52 | 49,32 | −2,21 | 12,05 |
| 0,8 | 131.215 | 52,28 | 49,38 | −2,90 | 11,92 |
| 1,0 | 164.019 | 51,66 | 49,62 | −2,05 | 11,62 |

**Decisión provisional de la evaluación muestral:** L1 se mantuvo como candidato, no como regresor final. Esta conclusión se actualizó con la confirmación full-dev documentada más abajo: L1 supera ambas referencias en los cuatro cortes, pero sigue siendo provisional hasta I1. C7 completó la generación de OOF; I1 continúa pendiente de recibir el Parquet fuera de git. No hay conclusión sobre la contribución ni estabilidad de las probabilidades en regresión.

Las tablas reproducibles son `r2_full_candidates_sample_summary_2026-12-03.csv`, `r2_full_candidates_sample_per_block_2026-12-03.csv`, `r3_delay_bins_recheck_2026-12-03.csv`, `r3_lightgbm_l1_bins_by_block_2026-12-03.csv` y los artefactos `r4_recheck_*_2026-12-03.csv` en `results/tables/`. El contexto de corrida está en `r2_r4_recheck_context_2026-12-03.json`.

### Preparación de confirmación full-dev (2026-12-03)

- La carga conjunta de los datos de desarrollo terminó con código 137 antes de entrenar; no generó resultados ni métricas. No se interpreta como fallo del modelo.
- Se preparó `scripts/confirm_regression_full.py` para procesar cada corte por separado, con comparación L1 frente a `train_mean` y `zero`, diagnósticos R3/R4 y control de memoria. Ahora informa el avance en consola y guarda un checkpoint de estado y métricas por corte; el JSON indica `status=running` si la ejecución se interrumpe. El modo muestral predeterminado del ejecutor existente no cambia.
- En una comprobación acotada de preprocesamiento (20.000 filas de un lote de desarrollo), la salida dispersa tuvo 283 columnas codificadas, densidad 0,2687 y ocupó 11,7 MiB; la salida densa equivalente ocupó 21,6 MiB. Es una medición de muestra, no sustituye la confirmación completa ni demuestra el pico máximo de memoria.
- **Ejecuciones parciales anteriores:** varias invocaciones se interrumpieron durante la carga de `corte_2` o el ajuste de `corte_3`; una lanzó `MemoryError` al alcanzar el guard de RSS de 8 GiB. No produjeron una confirmación completa. Los checkpoints parciales se conservaron como evidencia; los resultados válidos y completos son los de la sección siguiente.
- **Presupuesto de memoria:** el runner detecta el límite cgroup y reserva preventivamente 1,5 GiB. La ejecución completa posterior usó cgroup y guard RSS de 12 GiB; alcanzó 11,46 GiB y terminó los cuatro cortes. No se usaron probabilidades sintéticas ni se leyeron archivos `test_*.parquet`.

### Confirmación R2–R4 de L1 sobre desarrollo completo (2026-12-03)

**Ejecución completada** con `--full-confirmation --no-save-model --memory-limit-gib 12.0`, en un cgroup con `MemoryMax=12G`. El contexto declara `status=completed`, `candidate_dual_pass_all_blocks=true`, `test_parquets_read=false`, `oof_probs_read=false`; se verificó el hash de los 12 Parquet de desarrollo (`datos-v2`, 3.514.854 filas limpias), 115 features y pausa de dos días. El pico RSS fue 11,46 GiB; el ajuste de L1 en los cuatro cortes duró 468,55 s en total.

| Corte | Train / validación | RMSE L1 | RMSE `train_mean` | Δ RMSE | MedAE L1 | MedAE `zero` | Δ MedAE | Regla dual |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| corte_1 | 534.966 / 291.281 | 50,734 | 51,130 | −0,396 | 10,459 | 13,000 | −2,541 | Pasa |
| corte_2 | 1.430.148 / 305.747 | 71,570 | 72,246 | −0,676 | 13,801 | 15,000 | −1,199 | Pasa |
| corte_3 | 2.332.608 / 308.634 | 39,374 | 41,032 | −1,658 | 9,201 | 13,000 | −3,799 | Pasa |
| corte_4 | 3.229.093 / 267.203 | 50,294 | 51,328 | −1,034 | 11,393 | 15,000 | −3,607 | Pasa |

**Resultado:** L1 supera ambas referencias en 4/4 cortes. Mejora el RMSE relativo a `train_mean` entre 0,77 % y 4,04 %, y MedAE relativo a `zero` entre 7,99 % y 29,22 %. El promedio no ponderado por corte es RMSE 52,993 (σ 11,651), MedAE 11,213, MAE 22,769 y sesgo firmado −11,305 min. Ponderando las 1.172.865 filas de validación, RMSE es 54,394 frente a 55,255 de `train_mean`, MAE 22,809 y sesgo −11,369 min. El sesgo negativo medio no es representativo del centro: la mediana del residuo por mes/corte oscila entre −1,11 y +1,12 min, lo que apunta a que la cola extrema explica gran parte del promedio.

**R3, cola de retrasos reales:** los retrasos >180 min forman 0,55–2,86 % de cada corte, pero concentran 60,5–73,0 % del MSE. Los tramos 60–180 y >180 min juntos aportan 83,6–93,5 %. En >180 min, el error medio (`pred − real`) va de −304 a −350 min; en las llegadas anticipadas (`y < 0`) va de +6,4 a +10,7 min. El modelo comprime ambos extremos hacia el centro, con daño cuadrático dominado por la cola positiva. Esto explica por qué la mejora de MedAE, que refleja el centro, es más marcada que la de RMSE en los cortes 1–2.

**R4, heterogeneidad:** julio es el corte de mayor RMSE (71,57), pero `train_mean` también alcanza 72,25: L1 mejora solo 0,94 % en ese corte. En hora local, 19–22 h tienen RMSE consistentemente alto; combinando sus cuatro tablas, cada hora tiene entre 36.946 y 73.008 filas y RMSE aproximado de 63–68 min. El efecto no se convierte en regla operativa: puede reflejar mezcla de rutas, compañías y operaciones nocturnas. FAA size no tiene un orden monotónico estable (destinos `3_large` son peores en cortes 1–2, `0_nonhub` en 3–4). Con soporte agregado ≥10.000, F9 tiene RMSE 72,34 (n=42.378), AA 70,77 (n=219.129) y OH 70,72 (n=28.661); no se ajusta por compañía sobre los mismos cortes.

Diez peores errores del corte 4 tienen retraso real entre 1.326 y 3.296 min y predicciones entre −14 y +33 min. **Seguimiento de calidad:** antes de plantear winsorización, filtrado o cambio de objetivo, cotejar esos vuelos con el dato de origen BTS y mantener la decisión H28 de no recortar retrasos hasta disponer de evidencia de errores de fuente.

**Acción derivada:** fijar el LightGBM L1 confirmado y el artefacto recargable como baseline sin OOF para I1; no recalibrar globalmente ni retocar segmentos/objetivo a partir de las mismas validaciones. Comparar I1 en las filas OOF comunes, revisar si las probabilidades ayudan en los tramos >60 min y mantener el desglose de colas en los informes. La confirmación no incluye bootstrap/intervalos de incertidumbre y solo contiene cuatro cortes temporales; no interpretar diferencias pequeñas como una garantía de mejora futura.

La evaluación de cuatro cortes se ejecutó primero con `--no-save-model`. Después se repitió sin esa opción, con cgroup y guard RSS de 12 GiB. El contexto final registra un pico RSS de 11,29 GiB y el artefacto provisional `models/regression/best_regressor_no_oof_full_dev_2026-12-03.joblib`. Se ajustó sobre 3.496.665 filas (2024-02-01 a 2025-01-29), con 115 features, salida dispersa y semilla 42; tiempo de ajuste 232,69 s. Se verificó guardar/recargar: `prediccion_control` y `reload_prediction` coinciden exactamente (`−11,3710501992` min). El JSON lateral registra `provisional=true`, `selection_is_final=false`, hash combinado de datos `678cf87c9970d8dadd3001d49a3eb93a1d13c136777bcd873997ff7d96ff2bef` y hash del manifiesto `5a9f0b1d5839dfabd49e51beb79d253281af753eee853169dcd2a8605cc4b71d`. El modelo queda como candidato provisional: la elección final todavía espera I1 con OOF real.

Artefactos: `r2_r4_full_dev_context_2026-12-03.json`, `r2_full_dev_confirmation_summary_2026-12-03.csv`, `r2_full_dev_confirmation_per_block_2026-12-03.csv`, `r3_full_dev_delay_bins_2026-12-03.csv` y `r4_full_dev_*_2026-12-03.csv`.

### I1 · Regresión con probabilidades OOF (2026-12-03)

**Expectativa y ejecución:** comparar el baseline provisional `lightgbm_l1` sin OOF con `none`, `binary_only` y `all_causes`, manteniendo las mismas filas enlazadas, parámetros L1, semilla 42 y cortes temporales activos. Se usaron 15.000 filas deterministas por mes como máximo (180.000 de desarrollo); las 150.000 filas de abril de 2024 a enero de 2025 se enlazaron 1:1 y se evaluaron en las tres variantes. El corte 1 queda explícitamente inactivo porque no hay entrenamiento OOF antes de abril; se evaluaron los cortes 2–4.

**Validación y procedencia:** el archivo original permaneció fuera del repositorio, en una carpeta local de descargas; SHA-256 `2e33b0aaf1d3392a898e0b9de86f6b589273738a480f657011b7e8c0ba04fbfb`, coincidente con el registrado para C7. El esquema contiene la clave C7 de cuatro columnas, cinco `p_<clase>`, `p_delay`, `oof_fold` y `oof_month`. `validate_oof` y `load_and_validate_oof` pasan: 2.961.054 filas, diez meses y suma máxima desviada `4,44e-16`; `p_delay` coincide exactamente con `1 - p_OnTime`. El cruce completo contra los Parquet limpios de desarrollo encuentra las 2.961.054 claves, sin filas solo en un lado. La metadata C7 registra commit `99a3526402e7a82aed7e1390ef877c7c94ba8caa` y `uncommitted_changes=true`: el hash identifica el artefacto publicado, pero el estado del productor limita la trazabilidad a ese artefacto y no a una corrida reproducible desde un árbol limpio.

El muestreo contiene meses sin OOF anteriores a abril, por lo que la cobertura de entrenamiento enlazada es menor que la muestra de entrenamiento total; la validación sí tiene cobertura completa:

| Corte | Train muestreado → OOF enlazado | Cobertura train | Validación OOF / muestreada | Cobertura validación |
|---|---:|---:|---:|---:|
| corte_2 | 74.062 → 44.062 | 59,5 % | 15.000 / 15.000 | 100 % |
| corte_3 | 118.913 → 88.913 | 74,8 % | 15.000 / 15.000 | 100 % |
| corte_4 | 164.019 → 134.019 | 81,7 % | 15.000 / 15.000 | 100 % |

Se usaron 115 features y los parámetros del artefacto L1 provisional confirmado en desarrollo completo (`models/regression/best_regressor_no_oof_full_dev_2026-12-03.json`), comprobados antes del ajuste. Cada variante se volvió a ajustar por corte sobre el mismo subconjunto enlazado; los baselines `train_mean` y `zero` se evaluaron sobre esas mismas filas.

| Corte | Variante | Train / val | RMSE | MedAE | MAE | Sesgo medio (`pred − real`) |
|---|---|---:|---:|---:|---:|---:|
| corte_2 | `none` | 44.062 / 15.000 | 64,628 | 14,028 | 30,725 | −18,119 |
| corte_2 | `binary_only` | 44.062 / 15.000 | 64,503 | 13,871 | 30,686 | −18,071 |
| corte_2 | `all_causes` | 44.062 / 15.000 | 64,427 | 13,872 | 30,614 | −17,922 |
| corte_3 | `none` | 88.913 / 15.000 | 45,783 | 9,336 | 17,092 | −5,932 |
| corte_3 | `binary_only` | 88.913 / 15.000 | 46,081 | 8,884 | 16,977 | −7,620 |
| corte_3 | `all_causes` | 88.913 / 15.000 | 46,058 | 8,806 | 16,940 | −7,731 |
| corte_4 | `none` | 134.019 / 15.000 | 49,407 | 11,908 | 21,761 | −8,005 |
| corte_4 | `binary_only` | 134.019 / 15.000 | 48,836 | 12,088 | 21,687 | −6,543 |
| corte_4 | `all_causes` | 134.019 / 15.000 | 48,756 | 12,292 | 21,776 | −6,032 |

**Diferencias pareadas (variante nueva − referencia, min):**

| Contraste | ΔRMSE cortes 2 / 3 / 4 (media) | ΔMedAE cortes 2 / 3 / 4 (media) |
|---|---:|---:|
| `binary_only` − `none` | −0,125 / +0,297 / −0,571 (−0,133) | −0,157 / −0,452 / +0,179 (−0,143) |
| `all_causes` − `none` | −0,200 / +0,275 / −0,651 (−0,192) | −0,156 / −0,531 / +0,383 (−0,101) |
| `all_causes` − `binary_only` | −0,076 / −0,022 / −0,080 (−0,059) | +0,001 / −0,078 / +0,204 (+0,042) |

Las tres variantes superan `train_mean` en RMSE y `zero` en MedAE en los **3/3 cortes activos**. Esto no equivale al criterio de cuatro cortes del proyecto: corte 1 no es evaluable con el diseño OOF. Frente a `none`, las mejoras medias de `binary_only` y `all_causes` son pequeñas y no consistentes por corte; `all_causes` mejora el RMSE frente a `binary_only` en los tres cortes, pero empeora su MedAE medio. **Conclusión:** no se elige una variante con probabilidades ni se declara un modelo final; se conserva `none` como referencia más simple mientras se completa la selección conforme al protocolo. No se ajustó el objetivo ni los segmentos con estas validaciones y no se abrió ningún `test_*.parquet`.

Artefactos reproducibles: `notebooks/06_hierarchical_pipeline.ipynb` (ruta externa mediante `I1_OOF_PATH`), `results/tables/i1_oof_summary_2026-12-03.csv`, `i1_oof_per_block_2026-12-03.csv`, `i1_oof_coverage_2026-12-03.csv`, `i1_oof_dual_rule_2026-12-03.csv` e `i1_oof_context_2026-12-03.json`.

### I1 · Confirmación full-dev con probabilidades OOF (2026-12-03)

**Protocolo y ejecución.** `scripts/confirm_i1_full.py` comparó el LightGBM L1 provisional con `none`, `binary_only` y `all_causes`, más las anclas `train_mean` y `zero`, sobre el universo común enlazado por clave 1:1. Se usaron los parámetros confirmados del baseline (115 features, semilla 42) y los tres cortes con entrenamiento OOF disponible; corte 1 queda excluido porque no hay OOF de febrero-marzo. Se entrenó solo con filas enlazadas; por ello los `n_train` y las anclas corresponden al subconjunto con cobertura, y no al train completo del baseline provisional.

El artefacto externo conservó el SHA-256 C7 `2e33b0aaf1d3392a898e0b9de86f6b589273738a480f657011b7e8c0ba04fbfb`. `validate_oof` informó 2.961.054 filas y cero fallos; la desviación máxima de suma fue `4,44e-16` y `p_delay` coincidió con `1 - p_OnTime`. Todas las validaciones tuvieron cobertura OOF completa. El productor mantiene `uncommitted_changes=true` en metadata, limitación de procedencia ya señalada.

| Corte | Train elegible → enlazado | Cobertura train | Validación enlazada | Cobertura val |
|---|---:|---:|---:|---:|
| corte_2 | 1.430.148 → 876.348 | 61,28 % | 305.747 | 100 % |
| corte_3 | 2.332.608 → 1.778.808 | 76,26 % | 308.634 | 100 % |
| corte_4 | 3.229.093 → 2.675.293 | 82,85 % | 267.203 | 100 % |

Métricas por corte (minutos). `ΔRMSE/ΔMedAE` son respecto a `train_mean`/`zero`, respectivamente; negativos son mejores. Las tres variantes y las dos anclas se midieron sobre las mismas filas por corte.

| Corte | Variante | Train / val | RMSE | MedAE | MAE | Sesgo (`pred − real`) | ΔRMSE / ΔMedAE anclas |
|---|---|---:|---:|---:|---:|---:|---:|
| 2 | `train_mean` | 876.348 / 305.747 | 71,873 | 22,020 | 35,876 | −8,718 | — |
| 2 | `zero` | 876.348 / 305.747 | 74,284 | 15,000 | 33,749 | −20,698 | — |
| 2 | `none` | 876.348 / 305.747 | 71,359 | 13,995 | 31,551 | −18,519 | −0,514 / −1,005 |
| 2 | `binary_only` | 876.348 / 305.747 | 71,529 | 13,666 | 31,526 | −19,221 | −0,344 / −1,334 |
| 2 | `all_causes` | 876.348 / 305.747 | 71,471 | 13,736 | 31,531 | −19,029 | −0,402 / −1,264 |
| 3 | `train_mean` | 1.778.808 / 308.634 | 41,530 | 23,111 | 25,902 | +13,137 | — |
| 3 | `zero` | 1.778.808 / 308.634 | 39,411 | 13,000 | 18,937 | +1,026 | — |
| 3 | `none` | 1.778.808 / 308.634 | 39,196 | 9,358 | 16,602 | −5,117 | −2,335 / −3,642 |
| 3 | `binary_only` | 1.778.808 / 308.634 | 39,629 | 8,670 | 16,428 | −7,685 | −1,901 / −4,330 |
| 3 | `all_causes` | 1.778.808 / 308.634 | 39,660 | 8,674 | 16,455 | −7,781 | −1,871 / −4,326 |
| 4 | `train_mean` | 2.675.293 / 267.203 | 51,387 | 21,750 | 27,865 | +5,091 | — |
| 4 | `zero` | 2.675.293 / 267.203 | 51,265 | 15,000 | 24,170 | −3,659 | — |
| 4 | `none` | 2.675.293 / 267.203 | 50,172 | 11,557 | 21,690 | −8,480 | −1,215 / −3,443 |
| 4 | `binary_only` | 2.675.293 / 267.203 | 49,680 | 11,927 | 21,715 | −6,864 | −1,707 / −3,073 |
| 4 | `all_causes` | 2.675.293 / 267.203 | 49,696 | 11,948 | 21,754 | −6,886 | −1,691 / −3,052 |

Media simple ± desviación poblacional entre cortes (no ponderada por número de vuelos):

| Variante | RMSE | MedAE | MAE | Sesgo medio |
|---|---:|---:|---:|---:|
| `none` | 53,575 ± 13,349 | 11,636 ± 1,894 | 23,281 | −10,705 |
| `binary_only` | 53,613 ± 13,317 | 11,421 ± 2,071 | 23,223 | −11,257 |
| `all_causes` | 53,609 ± 13,278 | 11,453 ± 2,096 | 23,246 | −11,232 |

Contrastes pareados por corte (variante nueva − referencia, min):

| Contraste | ΔRMSE cortes 2 / 3 / 4 (media simple) | ΔMedAE cortes 2 / 3 / 4 (media simple) | ΔMAE cortes 2 / 3 / 4 |
|---|---:|---:|---:|
| `binary_only` − `none` | +0,170 / +0,433 / −0,492 (+0,037) | −0,329 / −0,688 / +0,371 (−0,215) | −0,025 / −0,175 / +0,024 |
| `all_causes` − `none` | +0,112 / +0,464 / −0,476 (+0,033) | −0,259 / −0,684 / +0,391 (−0,184) | −0,021 / −0,148 / +0,063 |
| `all_causes` − `binary_only` | −0,058 / +0,031 / +0,016 (−0,004) | +0,070 / +0,005 / +0,021 (+0,032) | +0,004 / +0,027 / +0,039 |

**Conclusión.** `none`, `binary_only` y `all_causes` superan a `train_mean` en RMSE y a `zero` en MedAE en los **3/3 cortes activos**. Sin embargo, contra `none` ambas variantes con probabilidades empeoran RMSE en julio y octubre y lo mejoran en enero; el MedAE mejora en los dos primeros cortes y empeora en el tercero. Sus mejoras macro de MedAE (~0,18–0,22 min) son pequeñas, mientras el RMSE macro es ligeramente peor. `all_causes` tampoco mejora consistentemente a `binary_only` y tiene peor MedAE en los tres cortes. Por tanto, no hay evidencia de una mejora robusta de añadir OOF ni base para seleccionar una variante final; `none` se conserva como referencia más sencilla, no como selección final. Solo hay tres cortes activos, no se puede afirmar cumplimiento del criterio de cuatro cortes; no se ajustó el objetivo ni los segmentos con estas validaciones.

La corrida terminó `completed`, con pico RSS de 10,79 GiB; el contexto registra `test_parquets_read=false`. No se leyó ningún Parquet de test ni se modificó el OOF original. Hubo dos intentos previos abortados (uno por memoria local y otro por el argumento de callbacks de sklearn); el runner se corrigió y las 56 pruebas de regresión pasaron antes de esta ejecución exitosa.

Artefactos: `results/tables/i1_oof_full_summary_2026-12-03_231854.csv`, `i1_oof_full_per_block_2026-12-03_231854.csv`, `i1_oof_full_paired_2026-12-03_231854.csv`, `i1_oof_full_coverage_2026-12-03_231854.csv` e `i1_oof_full_context_2026-12-03_231854.json`. Los contextos de intentos fallidos se conservan con sus propios timestamps.

### I1 · Confirmación full-dev con pérdida cuadrática L2 (2026-12-04)

**Protocolo y ejecución.** Mismo protocolo que la entrada anterior (mismo OOF con SHA-256 C7, mismas filas enlazadas, cortes 2–4, 115 features, semilla 42 y mismos hiperparámetros), con un único cambio: `scripts/confirm_i1_full.py --objective l2` usa `objective="regression"` (media condicional) en lugar de `regression_l1` (mediana). Las anclas `train_mean` y `zero` coinciden con las de la entrada anterior. La corrida terminó `completed`, con pico RSS de 10,30 GiB y `test_parquets_read=false`. Propuesta de selección asociada: D37.

Métricas por corte (minutos). `ΔRMSE/ΔMedAE` son respecto a `train_mean`/`zero`; negativos son mejores.

| Corte | Variante | RMSE | MedAE | MAE | Sesgo (`pred − real`) | R² | ΔRMSE / ΔMedAE anclas |
|---|---|---:|---:|---:|---:|---:|---:|
| 2 | `none` | 68,798 | 20,980 | 34,534 | −3,255 | +0,0700 | −3,075 / +5,980 |
| 2 | `binary_only` | 68,702 | 20,579 | 34,207 | −3,655 | +0,0726 | −3,170 / +5,579 |
| 2 | `all_causes` | 68,743 | 20,626 | 34,343 | −3,324 | +0,0715 | −3,130 / +5,626 |
| 3 | `none` | 39,182 | 13,923 | 19,684 | +3,691 | +0,0109 | −2,348 / +0,923 |
| 3 | `binary_only` | 38,863 | 11,590 | 17,958 | −0,141 | +0,0270 | −2,667 / −1,410 |
| 3 | `all_causes` | 38,879 | 11,484 | 17,885 | −0,345 | +0,0261 | −2,651 / −1,516 |
| 4 | `none` | 49,261 | 15,925 | 24,142 | +0,912 | +0,0719 | −2,125 / +0,925 |
| 4 | `binary_only` | 49,187 | 16,736 | 24,777 | +3,001 | +0,0747 | −2,200 / +1,736 |
| 4 | `all_causes` | 49,319 | 17,414 | 25,324 | +4,126 | +0,0697 | −2,068 / +2,414 |

Media simple ± desviación poblacional entre cortes (no ponderada por número de vuelos):

| Variante | RMSE | MedAE | MAE | Sesgo medio | R² medio |
|---|---:|---:|---:|---:|---:|
| `none` | 52,414 ± 12,294 | 16,942 ± 2,969 | 26,120 | +0,449 | +0,051 |
| `binary_only` | 52,251 ± 12,373 | 16,302 ± 3,683 | 25,647 | −0,265 | +0,058 |
| `all_causes` | 52,314 ± 12,374 | 16,508 ± 3,786 | 25,851 | +0,153 | +0,056 |

Contrastes pareados por corte (variante nueva − referencia, min):

| Contraste | ΔRMSE cortes 2 / 3 / 4 (media simple) | ΔMedAE cortes 2 / 3 / 4 (media simple) | ΔMAE cortes 2 / 3 / 4 (media simple) |
|---|---:|---:|---:|
| `binary_only` − `none` | −0,096 / −0,319 / −0,075 (−0,163) | −0,400 / −2,333 / +0,811 (−0,640) | −0,326 / −1,727 / +0,635 (−0,473) |
| `all_causes` − `none` | −0,055 / −0,303 / +0,057 (−0,100) | −0,354 / −2,438 / +1,489 (−0,434) | −0,191 / −1,799 / +1,182 (−0,269) |
| `all_causes` − `binary_only` | +0,040 / +0,016 / +0,132 (+0,063) | +0,046 / −0,106 / +0,678 (+0,206) | +0,135 / −0,073 / +0,547 (+0,203) |

**Conclusión.** Frente a L1 (entrada anterior), `none` con L2 baja el RMSE medio de 53,575 a 52,414, sube el R² medio de 0,016 a 0,051 y lleva el sesgo medio de −10,705 a +0,449 min; a cambio, el MedAE medio sube de 11,636 a 16,942 y `none` no bate a `zero` en MedAE en ningún corte. Supera a `train_mean` en RMSE en los tres cortes y a `zero` también, aunque en el corte 3 por solo 0,229 min. Con L2, `binary_only` mejora el RMSE de `none` en los tres cortes y `all_causes` en dos; ambas mejoras son pequeñas (menos de medio punto porcentual) y `all_causes` queda por detrás de `binary_only` en los tres cortes. No se declara modelo final: la selección es la propuesta D37, que el equipo aceptó el mismo 4-dic, después de esta corrida. No se abrió ningún `test_*.parquet` ni se modificó el OOF original.

Artefactos: `results/tables/i1_oof_full_l2_summary_2026-12-04_085929.csv`, `i1_oof_full_l2_per_block_2026-12-04_085929.csv`, `i1_oof_full_l2_paired_2026-12-04_085929.csv`, `i1_oof_full_l2_coverage_2026-12-04_085929.csv` e `i1_oof_full_l2_context_2026-12-04_085929.json`. Lectura conjunta L1/L2 en `notebooks/06_hierarchical_pipeline.ipynb`.

**Nota de procedencia (4-dic).** En `i1_oof_full_context_2026-12-03_231854.json` y en `i1_oof_full_l2_context_2026-12-04_085929.json`, el campo `oof_path` se normalizó a `oof_probs.parquet`. Las dos corridas leyeron el OOF desde una carpeta local fuera del repositorio; su identidad la fija `oof_sha256`, que no cambia. Se retiraron tres archivos de dos intentos fallidos del 3-dic (`i1_oof_full_context_…_230817.json`, `…_231629.json` e `i1_oof_full_coverage_…_231629.csv`), con `status: failed` y que nada leía. Desde esta fecha, `scripts/confirm_i1_full.py` busca el OOF en `data/processed/oof_probs.parquet`, como los notebooks 04 y 06, y registra rutas relativas al repositorio.

### Confirmación R2–R4 de L2 sobre desarrollo completo (2026-12-04)

**Protocolo y ejecución.** Mismo protocolo que la confirmación de L1 del 3-dic, con un único cambio: `scripts/confirm_regression_full.py --objective l2` usa `objective="regression"` (media condicional). Corrió desde el commit `dc48154`, en un cgroup con `MemoryMax=14G` y guardia RSS de 12 GiB. El contexto declara `status=completed`, `selection_rule=rmse`, `candidate_selected=true`, `test_parquets_read=false` y `oof_probs_read=false`. Usa los mismos 12 Parquet de desarrollo (hash `678cf87c…`), 115 features y dos días de pausa. Pico RSS de 11,55 GiB; el ajuste de L2 en los cuatro cortes duró 360,61 s. Las anclas `train_mean` y `zero` coinciden con las de L1. La regla de selección (D37) se fijó antes de esta corrida.

| Corte | Train / validación | RMSE L2 | RMSE `train_mean` | Δ RMSE | MedAE L2 | MedAE `zero` | Δ MedAE | Regla D37 |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| corte_1 | 534.966 / 291.281 | 49,510 | 51,130 | −1,619 | 14,349 | 13,000 | +1,349 | Pasa |
| corte_2 | 1.430.148 / 305.747 | 68,767 | 72,246 | −3,479 | 21,311 | 15,000 | +6,311 | Pasa |
| corte_3 | 2.332.608 / 308.634 | 39,236 | 41,032 | −1,796 | 13,027 | 13,000 | +0,027 | Pasa |
| corte_4 | 3.229.093 / 267.203 | 49,340 | 51,328 | −1,988 | 15,204 | 15,000 | +0,204 | Pasa |

**Resultado:**
- **Frente a las constantes.** L2 supera a `train_mean` en RMSE en 4/4 cortes, entre un 3,17 % y un 4,82 %. También supera a la mejor constante en los cuatro; en el corte 3, por 0,175 min frente a `zero`. No bate a `zero` en MedAE en ningún corte: regla dual 0/4.
- **Media simple entre cortes.** RMSE 51,713 (σ 10,689), MedAE 15,973, MAE 25,213, sesgo −0,613 min y R² 0,052.
- **Frente a L1.** RMSE −2,14 % de media por corte (−1,280 min en la media), MedAE +4,760 y MAE +2,444. El sesgo pasa de −11,305 a −0,613 min y el R², de 0,011 a 0,052.
- **Ponderando las 1.172.865 filas de validación.** RMSE 52,927, frente a 55,255 de `train_mean` y 54,394 de L1.

**R3, cola de retrasos reales.** Los retrasos de más de 180 min (0,55–2,86 % de cada corte) concentran el 58,1–71,5 % del MSE, frente al 60,5–73,0 % con L1. Con los de 60–180 min, el 77,5–86,5 %. En la cola de más de 180 min, el error medio va de −283 a −339 min. El precio de L2 está en las llegadas anticipadas (`y < 0`, el 61 % de los vuelos): su error medio sube a +14,3 a +25,1 min, frente a +6,4 a +10,7 con L1. Es lo que hace subir el MedAE.

**R4, heterogeneidad.** L2 baja el RMSE en los cuatro meses, en los cuatro tamaños FAA de destino y en las cinco aerolíneas de mayor error con soporte de al menos 10.000 vuelos. Por tamaño FAA, el sesgo pasa de entre −10 y −13 min (L1) a entre −1,4 y −0,3. Las horas de 19 a 22 h siguen siendo las peores, con un RMSE de 61–66 min. Los diez peores errores del corte 4 tienen un retraso real de entre 1.334 y 3.282 min y predicciones de entre −6 y +48 min. Sigue vigente el seguimiento de calidad de la entrada de L1 (H28).

**Modelo provisional.** `models/regression/best_regressor_no_oof_full_dev_l2_2026-12-04.joblib`, ignorado por git, y su JSON lateral, versionado:
- se ajustó sobre 3.496.665 filas (2024-02-01 a 2025-01-29) en 174,30 s;
- guardar y recargar dan la misma predicción de control (−1,9145716722 min);
- `provisional=true`, `selection_is_final=false`, `selection_rule=rmse`.

**Acción derivada.**
- L2 es el regresor principal que se presenta (D37); L1 queda como segunda lectura, la del MedAE.
- No se recalibra ni se ajusta por grupo con estas validaciones.
- El test sigue cerrado hasta tener el clasificador final (I2).
- Son cuatro cortes sin intervalos: la ventaja de 0,175 min en el corte 3 no es una garantía.

Artefactos: `r2_r4_full_dev_l2_context_2026-12-04.json`, `r2_full_dev_l2_confirmation_summary_2026-12-04.csv`, `r2_full_dev_l2_confirmation_per_block_2026-12-04.csv`, `r3_full_dev_l2_delay_bins_2026-12-04.csv` y `r4_full_dev_l2_*_2026-12-04.csv`. Lectura conjunta de L1 y L2 en `notebooks/05_regression.ipynb`.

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
| P12/P13/P14 | 2026-12-03 | Contrato activo y revalidación R1–R4 | Se usaron 115 features y dos días de pausa; los 12 lotes de desarrollo coinciden con el manifiesto (3.514.854 filas limpias). R1 se midió completo; R2–R4, en muestra común de 180.000; no se abrió test | `config.py`; `src/regression/splits.py`; `results/tables/r1_full_recheck_2026-12-03.csv`; `r2_r4_recheck_context_2026-12-03.json` |

---

*Última actualización: 2026-12-03*

## Test único (I2)

| Fecha | Commit | Datos | Filas | AUC-PR | ROC | Log-loss | RMSE | MedAE |
|---|---|---|---:|---:|---:|---:|---:|---:|
| 2026-12-04T18:46:35Z | `39c6759b48` | `b2803fa03279` | 3,465,225 | 0.4715 | 0.7170 | 0.4939 | 54.92 | 16.34 |
