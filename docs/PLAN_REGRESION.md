# Plan de implementación · Regresión (`R1–R4`, `I1`, `I4`)

> **Documento de trabajo, cerrado el 4-dic-2026.** Las referencias a `D28`–`D33` de este plan apuntan a decisiones que existieron en `DECISIONES.md` hasta el 2-dic (`850d9d9`) y se retiraron el 3-dic (`89d3964`), al rehacer la regresión con el contrato de 115 variables y dos días de pausa. Las decisiones vigentes de regresión son `D35`–`D37`, con los hallazgos `H33`–`H35`. Donde este plan y `DECISIONES.md` no coincidan, manda `DECISIONES.md`.

Este documento detalla cómo implementar la parte de **Regresión** en tareas pequeñas y verificables sobre los artefactos congelados de Fase 1 (`P2–P14`) y las probabilidades fuera de pliegue de Clasificación (`C7`). Complementa [PLAN_v2.md](PLAN_v2.md) y [PLAN.md](PLAN.md) sin modificarlos; el avance real de cada tarea se refleja siempre en [ESTADO.md](ESTADO.md) y las decisiones o hallazgos en [DECISIONES.md](DECISIONES.md).

> **Límite estricto de responsabilidad:** Este plan **no implementa limpieza, cruces temporales, ingeniería de características ni transformación propia de variables (`X`)** (todo ello ya está implementado en Preprocesamiento: `src/preprocessing.py`, `src/feature_engineering.py`, `src/dataset.py` y `src/pipeline.py`). Regresión consume directamente los 24 Parquets mensuales congelados de `P14` (`python -m src.data mount curated`) y delega el 100 % del preprocesamiento por pliegue al `ColumnTransformer` oficial de [`src/pipeline.py`](../src/pipeline.py) (`P13` / `D14`).

---

## 1. Reglas de ejecución del plan

1. **Tareas pequeñas y cerradas.** Cada tarea toca 1–2 módulos de `src/regression/` (o la sección de Dylan en [`src/evaluation.py`](../src/evaluation.py)) más su archivo de pruebas en `tests/regression/`.
2. **Ciclo TDD rápido y bajo consumo de memoria.** Primero se escriben pruebas unitarias sobre lotes sintéticos de 119 columnas en carpetas temporales (`< 2 s`, sin depender de archivos montados conforme a `B7`); después se implementa lo mínimo para pasarlas y se valida una muestra acotada sobre los Parquets reales montados sin superar el tope de `8 GiB` de RAM.
3. **Trazabilidad obligatoria en cada tarea.** Ninguna tarea se da por terminada sin evaluar y actualizar en el mismo cambio:
   - [`docs/ESTADO.md`](ESTADO.md): estado (`◐` o `●`) y columna «Qué falta» de `R1–R4`, `I1`, `I4` (y hallazgos cerrados).
   - [`docs/DECISIONES.md`](DECISIONES.md): entrada nueva (`D…` si se fija un criterio técnico o de interfaz; `H…` si una corrida sobre datos reales revela un comportamiento empírico).
4. **Fronteras de equipo.** No se editan [`src/preprocessing.py`](../src/preprocessing.py), [`src/feature_engineering.py`](../src/feature_engineering.py), [`src/pipeline.py`](../src/pipeline.py), [`src/dataset.py`](../src/dataset.py), [`src/quality.py`](../src/quality.py), [`src/freeze.py`](../src/freeze.py) ni las secciones de Alberto y Héctor/Emilio en [`src/evaluation.py`](../src/evaluation.py). *(Nota para `E3`: incluir `docs/PLAN_REGRESION.md export-ignore` en `.gitattributes` junto a `PLAN.md` y `ESTADO.md`).*

---

## 2. Contrato real entregado por Preprocesamiento (`P2–P14`) y Clasificación (`C7`)

### 2.1 Lotes Parquet congelados y `Pipeline` por corte (`D10`, `D13`, `D14`, `D15`, `D22`, `D28`, `D31`)

Con la Fase 1 cerrada y montada mediante `python -m src.data mount curated`, Regresión opera sobre las siguientes entregas verificadas:

| Elemento | Entrega real de Preprocesamiento | Cómo lo consume Regresión |
|---|---|---|
| **24 lotes mensuales congelados (`P14` / `D15`)** | `data/processed/splits/desarrollo_2024-02.parquet` .. `desarrollo_2025-01.parquet` (`3.514.856` vuelos operados de hubs; `3.514.855` limpios tras aislar `label_quarantine` según `PLAN_v2 · A01`) y `test_2025-02.parquet` .. `test_2026-01.parquet` (`3.465.239` vuelos operados; `397 MB` en total). No existe un archivo `val.parquet` separado. | `load_frozen_split(..., split="desarrollo", drop_quarantine=True)` carga únicamente los 12 meses de desarrollo; `test_*.parquet` queda bloqueado por defecto hasta `I2`. |
| **119 columnas exactas por lote (`P2` / `D10`)** | `109` variables de `X` (`config.FEATURE_AVAILABILITY` / `FEATURES_ALLOWED`, en `float32`, enteros y texto) + `10` columnas de clave, tiempos UTC y etiquetas (`FlightDate`, `Flight_Number_Reporting_Airline`, `CRSDep_utc`, `CRSArr_utc`, `T_corte_utc`, `binary_delay`, `delay_label`, `cause_label`, `label_quarantine`, `ArrDelay`). | `schema.py` e `io.py` exigen las `109` columnas de `FEATURES_ALLOWED`, preservan sus tipos `float32` sin inflar la RAM y rechazan cualquier columna post-$T_{\text{corte}}$, vuelo cancelado o desviado. |
| **Transformación de `X` dentro de cada pliegue (`P13` / `D14`)** | En `splits/*.parquet`, `X` conserva a propósito los `NaN` pre-imputación (`_dest` sin clima en el 58 %, `recent_delay_median` vacía en el 25,8 % de vuelos matinales, `drct_metar_*` con viento `VRB`) y las categorías en texto (`Reporting_Airline`, `Origin`, `Dest`), para no filtrar estadísticos entre cortes. [`src/pipeline.py`](../src/pipeline.py) (`build_preprocessor`) los convierte dentro de cada corte en **`309` columnas `float32` sin nulos** (`scale=True` en lineales, `scale=False` en árboles). | `src/regression/pipeline.py` (`build_regressor`) delega el 100 % de la transformación de `X` en `src.pipeline.build_preprocessor`. *(En `LinearRegression` sin penalización, `lstsq` resuelve por pseudoinversa SVD la colinealidad del one-hot sin `drop`; `Ridge`/`Lasso`/`ElasticNet` fijan coeficientes únicos).* |
| **Clave de negocio (`config.FLIGHT_KEY`, `D22`) y respaldo de 6 columnas** | `("Reporting_Airline", "Flight_Number_Reporting_Airline", "FlightDate", "OriginAirportID")` (`0` conflictos en los 24 lotes según `H20`, con respaldo automático a las 6 columnas de `src.quality.KEY` si un lote antiguo carece de `OriginAirportID`). | `io.py` verifica unicidad estricta en el split cargado y `hierarchical.py` la usa para el cruce 1:1 con `oof_probs.parquet` en `I1`. |
| **Partición estacional creciente (`P12` / `D13`)** | `src.preprocessing.temporal_folds()` y `cv_splits()`: 4 cortes desde `2024-02-01` que validan `2024-04`, `2024-07`, `2024-10` y `2025-01` con `2` días de pausa previo, y entrenamiento final hasta `2025-01-29` antes del año de `test` (`2025-02-01`..`2026-01-31`). | `OFFICIAL_BLOCKS` en `splits.py` se deriva directamente de `temporal_folds()` y coincide índice a índice con `cv_splits(dates)`. |
| **Unidades reales para `R1` y `R4` (`P6`, `P10`, `D12`)** | Al llegar `X` pre-escalada, `recent_delay_median` ya viene en **minutos reales** (`H7`), `Origin`/`Dest` en código IATA, `faa_size_origin`/`faa_size_dest` en ordinal `0..3` (`D12`; `3` para los 20 hubs de origen según `H14`) y `CRSDep_utc` en UTC. | `io.py` las proyecta en `LoadedSplit.meta` para evaluar directamente la regla en minutos de `R1` y los desgloses de residuos de `R4`/`I3`. |
| **Presupuesto de memoria (`8 GiB` de RAM, `ESTADO.md`)** | La matriz expandida a `309` columnas ocupa `~363 MB/mes` en `float32` (`~4,3 GB` los 12 meses de desarrollo). | `load_frozen_split` ofrece submuestreo estratificado determinista por mes (`max_rows_per_month` / `sample_frac`, `RANDOM_STATE = 42`) antes de concatenar. |

### 2.2 Requisitos desde Clasificación (`C7` $\rightarrow$ `I1`)

Para la comparación con y sin probabilidades en `I1`, Regresión necesita que `data/processed/oof_probs.parquet` cumpla:

- **Clave de negocio `FLIGHT_KEY` (`D22`):** `Reporting_Airline`, `Flight_Number_Reporting_Airline`, `FlightDate`, `OriginAirportID` (o clave de 6 columnas en respaldo), sin filas duplicadas.
- **Cobertura temporal alineada con `P12` y `D21`:** predicciones fuera de pliegue mes a mes expansivas desde `abr-2024` hasta `ene-2025` (por lo que $\Delta_k$ en `I1` se evalúa de forma pareada sobre `corte_2`, `corte_3` y `corte_4` según `D21` y `D32`), y en `I2` predicciones sobre `test` con el clasificador reentrenado hasta `FINAL_TRAIN_END` (`2025-01-29`).
- **Columnas de probabilidad:** numéricas en $[0, 1]$ (`prob_<clase>`, para las 5 clases de `D18` al fusionar `Delay_Security` con `Delay_Carrier`, o 6 clases en respaldo, sumando $1 \pm 10^{-3}$), incluyendo `prob_OnTime` o `p_delay`. `build_regressor(..., prob_columns=...)` las concatena en `float32` junto a la salida de `src.pipeline.build_preprocessor` sin alterar sus valores.

---

## 3. Arquitectura objetivo de `src/regression/`

```mermaid
flowchart LR
    PQ["splits/{train|test}_AAAA-MM.parquet<br>(P14 · 109 vars de X + claves + ArrDelay)"] --> IO["schema.py + io.py<br>Contrato P2, guardia anti-fuga,<br>muestreo mensual y (X, y, keys, meta)"]
    OOF["oof_probs.parquet<br>(entregado por C7)"] --> HIER["hierarchical.py<br>Unión 1:1 por clave de 6 cols"]
    IO --> SPL["splits.py<br>corte_1..corte_4 (P12 / cv_splits)"]
    HIER --> SPL
    SPL --> WRAP["pipeline.py<br>Delega X a src.pipeline.build_preprocessor<br>(+ pasarela prob_* en float32 + sign·log1p en y)"]
    WRAP --> MOD["baselines.py · models.py · tuning.py<br>R1 y R2"]
    MOD --> DIAG["evaluation.py · metrics.py · diagnostics.py<br>R3, R4 e I4"]
```

Estructura de archivos:

```text
src/
├── evaluation.py                  # Completadas las 3 funciones de regresión de Dylan
└── regression/
    ├── __init__.py                # API pública del paquete de regresión
    ├── schema.py                  # Contrato P2 (109 vars), clave de 6 cols y guardia anti-fuga
    ├── io.py                      # Lectura por lotes mensuales, muestreo estratificado y validación
    ├── splits.py                  # Cortes estacionales de P12 (paridad 1:1 con cv_splits)
    ├── metrics.py                 # RMSE (principal), MedAE (secundaria), tramos R3, Δk y bootstrap
    ├── pipeline.py                # Delegación a src.pipeline.build_preprocessor + opción sign·log1p(y)
    ├── baselines.py               # R1: 0, mediana, media y regla recent_delay_median (con fallback H7)
    ├── evaluate.py                # Evaluador común de modelos sobre los 4 cortes de P12
    ├── models.py                  # R2: Lineal, Ridge, Lasso, ElasticNet, Árbol, Bosque, LightGBM
    ├── tuning.py                  # Búsqueda hiperparamétrica reproducible y parada temprana interna
    ├── diagnostics.py             # R4 e I4: residuos por grupo (meta), capacidad, coefs/importancias
    └── hierarchical.py            # I1: unión OOF por clave de 6 cols y comparativa pareada Δk
tests/
└── regression/
    ├── __init__.py
    ├── fakes.py                   # Lotes sintéticos de 119 columnas compatibles con P14
    ├── test_schema_io.py
    ├── test_splits.py
    ├── test_metrics.py
    ├── test_pipeline.py
    ├── test_baselines.py
    ├── test_models.py
    ├── test_diagnostics.py
    └── test_hierarchical.py
notebooks/
└── 05_regression.ipynb            # Cuaderno reproducible de R1–R4 e I4 (la comparativa I1 va en el 06)
```

---

## 4. Secuencia de tareas pequeñas

### Task 1 · Tarea 1: Contrato de Parquet congelado, guardia anti-fuga y carga mensual (`schema.py`, `io.py`)

**Archivos:** `src/regression/__init__.py`, `src/regression/schema.py`, `src/regression/io.py`, `tests/regression/__init__.py`, `tests/regression/fakes.py`, `tests/regression/test_schema_io.py`.

**Interfaces (alineadas con `P2` y `P14` en `D28` y `D31`):**
- Consume: `config.FEATURE_AVAILABILITY`, `config.REGRESSION_TARGET`, `config.SPLITS_DIR`, `config.RANDOM_STATE`.
- Produce:
  - `DEFAULT_ALLOWED_FEATURES` (`109` variables de `P2`), `DEFAULT_KEY_COLS` (6 columnas de `src.quality.KEY`), `FORBIDDEN_POST_CUTOFF` y `FORBIDDEN_PREFIXES`.
  - `RegressionSchema` y `LoadedSplit` (`X` en tipos compactos `float32`/enteros/texto, `y`, `keys`, `dates`, `meta` con proyecciones para `R1` y `R4`, `feature_names`, `prob_cols`, `ignored_columns`).
  - `validate_and_extract`, `load_split_parquet`, `list_split_parquets`, `sample_month_stratified`, `load_frozen_split` y `load_all_splits(..., include_test=False)`.

- [x] **Implementación, pruebas unitarias y prueba de humo sobre `train_2024-03.parquet` montado con `mount curated`.**
- [x] **Documentación:** `D24` y actualización `D28`/`D31` en [`docs/DECISIONES.md`](DECISIONES.md) + [`docs/ESTADO.md`](ESTADO.md).

---

### Task 2 · Tarea 2: Ventanas temporales crecientes sincronizadas con `P12` (`splits.py`)

**Archivos:** `src/regression/splits.py`, `tests/regression/test_splits.py`.

**Interfaces (alineadas con `P12` / `D13` en `D28`):**
- Consume: `src.preprocessing.temporal_folds`, `config.{TRAIN_START, SPLIT_GAP_DAYS, FINAL_TRAIN_END, TEST_START}`.
- Produce:
  - `TemporalBlock`, `OFFICIAL_BLOCKS` (`corte_1`..`corte_4`: validaciones en `2024-04`, `2024-07`, `2024-10`, `2025-01` con `2` días de pausa), `DEV_MAX_DATE` (`2025-01-31`), `FINAL_TRAIN_CUTOFF` (`2025-01-29`), `final_train_indices`, `build_expanding_blocks`, `ExpandingTemporalSplitter` (`from_official`) y `summarize_blocks`.

- [x] **Implementación y pruebas de paridad índice a índice con `src.preprocessing.cv_splits`.**
- [x] **Documentación:** `D25` y `D28` en [`docs/DECISIONES.md`](DECISIONES.md) + [`docs/ESTADO.md`](ESTADO.md).

---

### Task 3 · Tarea 3: Métricas, tramos de cola larga y comparación pareada (`R3`)

**Archivos:** [`src/evaluation.py`](../src/evaluation.py) (solo líneas de regresión de Dylan), `src/regression/metrics.py`, `tests/regression/test_metrics.py`.

**Interfaces:**
- Consume: `config.TARGET_MAE`, `config.RANDOM_STATE`.
- Produce:
  - `PRIMARY_METRIC = "rmse"`, `SECONDARY_METRIC = "median_ae"`, `DELAY_BINS`.
  - `regression_metrics`, `plot_predicted_vs_actual` y `plot_residuals` en `src/evaluation.py`.
  - `metrics_by_delay_bin`, `paired_block_comparison` y `bootstrap_metric_ci` en `src/regression/metrics.py`.

- [x] **Implementación y pruebas unitarias completadas.**
- [x] **Documentación:** `D26` en [`docs/DECISIONES.md`](DECISIONES.md) + [`docs/ESTADO.md`](ESTADO.md) (`R3` en `◐`).

---

### Task 4 · Tarea 4: Conexión con `src.pipeline.build_preprocessor` (`P13`) y variante `sign·log1p` sobre `y` (`R3`)

**Archivos:** `src/regression/pipeline.py`, `tests/regression/test_pipeline.py`.

**Interfaces (alineadas con `P13` / `D14` en `D28`):**
- Consume: `src.pipeline.build_preprocessor`, `src.pipeline._to_float32`, `TransformedTargetRegressor`.
- Produce:
  - `signed_log1p(y)` y `signed_expm1(z)` ($\text{sign}(y)\cdot\ln(1 + |y|)$ e inversa exacta a minutos para `R3`).
  - `build_regressor(estimator, *, feature_columns=None, prob_columns=(), scale=True, use_preprocessor=True, signed_log_target=False)` — delega el 100 % del preprocesamiento de `X` en `src.pipeline.build_preprocessor` (`float32` por corte), concatena `prob_columns` en `float32` cuando se usa en `I1`, y envuelve opcionalmente `y` con `TransformedTargetRegressor`.
  - `unwrap_pipeline`, `unwrap_estimator` y `get_transformed_feature_names` para `I4`.

- [x] **Implementación y pruebas de equivalencia bit a bit con `src.pipeline.build_pipeline` (`27` pruebas totales en `1,28 s`).**
- [x] **Documentación:** `D27` y `D28` en [`docs/DECISIONES.md`](DECISIONES.md) + [`docs/ESTADO.md`](ESTADO.md).
- [x] **Commit (cierre Tarea 4 + alineación con Fase 1):** `feat: alinear contrato, cortes y pipeline de regresion con preprocesamiento P12-P14`.

---

### Task 5 · Tarea 5: Baselines de regresión y evaluador en los cuatro cortes (`R1`)

**Archivos:** crear `src/regression/baselines.py`, `src/regression/evaluate.py`, `tests/regression/test_baselines.py`.

**Interfaces:**
- Consume: Tasks 1–4 (`LoadedSplit`, `ExpandingTemporalSplitter`, `core_regression_metrics`).
- Produce:
  - `class ConstantDelayRegressor(BaseEstimator, RegressorMixin)` (`value: float = 0.0` para «llega a su hora»).
  - `class RecentDelayRuleRegressor(BaseEstimator, RegressorMixin)` — predice directamente los minutos reales de `recent_delay_median` (`P6`) y, en el ~25,8 % de vuelos sin llegadas previas en la ventana de 2 h (`recent_delay_median` en `NaN`, `H7`), recurre a un valor de respaldo aprendido solo en `train` (`fallback="train_median"` o `"zero"`), sin tocar `src.pipeline.build_preprocessor`.
  - `build_baselines(*, recent_delay_col: str = "recent_delay_median") -> dict[str, BaseEstimator]` — devuelve los cuatro baselines de [PLAN.md · R1](PLAN.md#r1--baselines): `zero` (`0 min`), `train_median` (ancla natural de **MedAE** / **MAE**), `train_mean` (ancla natural de **RMSE**) y `recent_delay_rule` (`recent_delay_median` en minutos con respaldo en ventanas vacías).
  - `evaluate_models_cv(models, split_info: LoadedSplit, splitter: ExpandingTemporalSplitter) -> tuple[pd.DataFrame, pd.DataFrame]` — evalúa cada modelo sobre `corte_1`..`corte_4` devolviendo `(summary_df, per_block_df)` ordenados por **RMSE** (principal) y reportando **MedAE** (`median_ae`, secundaria), MAE, $R^2$, sesgo medio, brecha `train_rmse - val_rmse` y segundos por corte.

- [x] **Paso 1:** escribir `test_baselines.py` verificando: (1) los 4 baselines corren sobre un lote con `NaN` en `recent_delay_median` (`H7`) sin fugas ni errores; (2) `train_mean` minimiza **RMSE** in-sample entre constantes y `train_median` minimiza el error absoluto central (**MedAE / MAE**); (3) `evaluate_models_cv` respeta los 4 cortes y ordena por `val_rmse_mean`.
- [x] **Paso 2:** verificar fallo inicial en `unittest`.
- [x] **Paso 3:** implementar `baselines.py` y `evaluate.py`.
- [x] **Paso 4:** pasar las pruebas unitarias y verificar una corrida rápida sobre `train_*.parquet` muestreado (`32` pruebas en `4,89 s`).
- [x] **Paso 5 (Documentación):**
  - Actualizar [`docs/ESTADO.md`](ESTADO.md): `R1` pasa a `◐`.
  - Actualizar [`docs/DECISIONES.md`](DECISIONES.md) (`D29`) documentando el tratamiento de ventanas vacías (`H7`) en la regla `recent_delay_median` de `R1` y las anclas relativas de `R3`.
- [x] **Paso 6 (Commit):** `model: baselines de regresion R1 y evaluacion en los cuatro cortes temporales`.

---

### Task 6 · Tarea 6: Modelos candidatos y búsqueda temporal (`R2`)

**Archivos:** crear `src/regression/models.py`, `src/regression/tuning.py`, `tests/regression/test_models.py`.

**Interfaces:**
- Consume: Tasks 1–5 (`LoadedSplit`, `build_regressor`, `ExpandingTemporalSplitter`), `config.RANDOM_STATE`.
- Produce:
  - `build_candidate_models(*, feature_columns=None, prob_columns=(), include_optional_xgb: bool = False, signed_log_target: bool = False, n_jobs: int = 2) -> dict[str, BaseEstimator]` — envuelve con `build_regressor` todas las familias de [PLAN.md · R2](PLAN.md#r2--modelos) delegando `X` a `src.pipeline.build_preprocessor`:
    - con `scale=True`: `linear` (`LinearRegression`), `ridge` (`Ridge`), `lasso` (`Lasso`), `elastic_net` (`ElasticNet`);
    - con `scale=False`: `decision_tree` (`DecisionTreeRegressor`), `random_forest` (`RandomForestRegressor`, `n_jobs` acotado para `8 GiB` de RAM), `lightgbm` (`LGBMRegressor` L2 alineado con **RMSE** y variante `lightgbm_l1` para contrastar el centro / **MedAE**).
  - `fit_boosting_with_chronological_early_stopping(...)` — dentro del `train` de cada corte separa el tramo cronológico final interno (con `gap_days >= 1`) ajustando `build_preprocessor(scale=False)` solo con el sub-entrenamiento interno para parada temprana sin mirar nunca `val_idx` ([PLAN.md · R2 / S06](PLAN.md#r2--modelos)).
  - `tune_candidate_cv(name, estimator_factory, param_distributions, split_info, splitter, n_iter=10, seed=42) -> TuningResult` — búsqueda aleatoria reproducible sobre `corte_1`..`corte_4`, seleccionando por **RMSE** medio (con **MedAE** como control secundario del centro) y reportando $\sigma_{\text{RMSE}}$, diferencias pareadas $\Delta_k$ entre los dos mejores candidatos y tiempo total.

- [x] **Paso 1:** escribir `test_models.py` verificando sobre un lote sintético de 119 columnas que todas las familias de `R2` entrenan vía `src.pipeline.build_preprocessor`, que la parada temprana interna de LightGBM nunca toca `val_idx`, y que `tune_candidate_cv` es determinista con `RANDOM_STATE = 42`.
- [x] **Paso 2:** verificar fallo inicial en `unittest`.
- [x] **Paso 3:** implementar `models.py` y `tuning.py`.
- [x] **Paso 4:** pasar las pruebas (`36` pruebas en `6,56 s`, cero avisos).
- [x] **Paso 5 (Documentación):**
  - Actualizar [`docs/ESTADO.md`](ESTADO.md): `R2` pasa a `◐`.
  - Actualizar [`docs/DECISIONES.md`](DECISIONES.md) (`D30`) registrando el contraste L2 vs. L1 en LightGBM bajo `RMSE + MedAE`, el descarte motivado de `SVR` sobre millones de filas y la parada temprana interna cronológica.
- [ ] **Paso 6 (Commit sugerido):** `model: catalogo de modelos R2 y busqueda temporal con parada temprana`.

---

### Task 7 · Tarea 7: Diagnóstico de residuos, capacidad e interpretación (`R4` e `I4`)

**Archivos:** crear `src/regression/diagnostics.py`, `tests/regression/test_diagnostics.py`.

**Interfaces:**
- Consume: Tasks 1–6 (`LoadedSplit.meta`, `unwrap_estimator`, `get_transformed_feature_names`).
- Produce:
  - `residuals_by_group(y_true, y_pred, group_series: pd.Series) -> pd.DataFrame` (RMSE, MedAE, MAE, mediana del residuo, sesgo medio y soporte por categoría leída desde `split_info.meta`: franja horaria de `CRSDep_utc`, hub de origen `Origin` y tamaño FAA de destino `faa_size_dest` —teniendo en cuenta `H14`, donde los 20 orígenes son tamaño `3` pero los destinos cubren `0..3`).
  - `plot_residuals_by_slice(meta_df: pd.DataFrame, y_true, y_pred, *, dep_utc_col="CRSDep_utc", origin_col="Origin", dest_size_col="faa_size_dest", save_path=None)`.
  - `chronological_learning_curve(estimator, split_info: LoadedSplit, block: TemporalBlock, fractions=(0.2, 0.4, 0.6, 0.8, 1.0)) -> pd.DataFrame` — entrena con fracciones cronológicas crecientes del `train` de un corte oficial y mide brecha `train` vs. `val` en **RMSE** y **MedAE** (`R4`, cuantificando también el efecto del tamaño muestral bajo el tope de `8 GiB`).
  - `extract_linear_coefficients(fitted_model, top_n: int = 25) -> pd.DataFrame` — cruza `.coef_` con `get_transformed_feature_names(fitted_model)` (`309` columnas de `P13`) y cuenta cuántas variables anula exactamente a `0` `Lasso` (`I4`).
  - `extract_tree_importances(fitted_model, top_n: int = 25) -> pd.DataFrame` — cruza `.feature_importances_` con `get_transformed_feature_names(fitted_model)` (`I4`).

- [x] **Paso 1:** escribir `test_diagnostics.py` comprobando desgloses de residuos sobre `LoadedSplit.meta` (incluida hora local IANA desde `airports.csv`), curva de aprendizaje cronológica, extracción de coeficientes en `Ridge`/`Lasso` (con conteo de ceros y nota `A11`) e importancias por impureza y permutación.
- [x] **Paso 2:** verificar fallo inicial en `unittest`.
- [x] **Paso 3:** implementar `diagnostics.py`.
- [x] **Paso 4:** pasar las pruebas (`5` pruebas en `test_diagnostics.py`).
- [x] **Paso 5 (Documentación):**
  - Actualizar [`docs/ESTADO.md`](ESTADO.md): `R4` e `I4` (parte de regresión) pasan a `◐`.
  - Actualizar [`docs/DECISIONES.md`](DECISIONES.md) (`D31`, `H29`) documentando los cortes de `R4` ante `H14`/`D17`/`A02` y la lectura de coeficientes/importancias sobre las `316` columnas de `P13`.
- [ ] **Paso 6 (Commit sugerido):** `feat: diagnostico de residuos, curvas de capacidad e interpretacion R4-I4`.

---

### Task 8 · Tarea 8: Integración de probabilidades fuera de pliegue (`I1`)

**Archivos:** crear `src/regression/hierarchical.py`, `tests/regression/test_hierarchical.py`.

**Interfaces:**
- Consume: Tasks 1–6 y archivo `oof_probs.parquet` (`C7`).
- Produce:
  - `ProbabilityMode = Literal["none", "binary_only", "all_causes"]`.
  - `load_and_validate_oof(oof_path: Path, key_cols: Sequence[str] | None = None, *, ontime_col: str = "prob_OnTime", sum_tol: float = 2e-3) -> pd.DataFrame` — resuelve clave (`FLIGHT_KEY` de `PLAN_v2` o 6 columnas de `datos-v2`), verifica ausencia de duplicados, valores en $[0, 1]$, suma $\approx 1$ (5 o 6 clases operadas según `D18`) y añade `prob_delay_binary = 1.0 - df[ontime_col]`.
  - `attach_oof_probabilities(split_info: LoadedSplit, oof_df: pd.DataFrame, mode: ProbabilityMode) -> tuple[LoadedSplit, dict]` — une 1:1 por clave resuelta (`validate="one_to_one"`), añade las columnas `prob_*` seleccionadas y filtra de forma idéntica al subconjunto con cobertura OOF válida.
  - `compare_with_and_without_oof(model_builder, split_info: LoadedSplit, oof_df: pd.DataFrame, splitter: ExpandingTemporalSplitter) -> tuple[pd.DataFrame, pd.DataFrame, dict]` — evalúa sobre **exactamente las mismas filas y cortes activos** las tres variantes de `PLAN_v2 · I1` (`none`, `binary_only`, `all_causes`) pasando `prob_columns` en `float32` a `build_regressor`, y devuelve $\Delta_k$ corte a corte en **RMSE** y **MedAE**.

- [x] **Paso 1:** añadir en `fakes.py` `make_synthetic_oof_df` (5 y 6 clases) y en `test_hierarchical.py` pruebas para unión 1:1 con filas desordenadas, rechazo de claves duplicadas o sumas inválidas, alineación exacta de muestras y tabla $\Delta_k$.
- [x] **Paso 2:** verificar fallo inicial en `unittest`.
- [x] **Paso 3:** implementar `hierarchical.py`.
- [x] **Paso 4:** pasar las pruebas (`47` pruebas totales en `tests/regression/`, cero avisos).
- [x] **Paso 5 (Documentación):**
  - Actualizar [`docs/ESTADO.md`](ESTADO.md): `I1` pasa a `◐` (código y pruebas listos, a la espera de `oof_probs.parquet` de `C7`).
  - Actualizar [`docs/DECISIONES.md`](DECISIONES.md) (`D32`) registrando la alineación exacta sobre los cortes con cobertura OOF (`cortes 2, 3 y 4` según `D21`).
- [ ] **Paso 6 (Commit sugerido):** `feat: acoplamiento de probabilidades OOF y comparacion pareada por corte I1`.

---

### Task 9 · Tarea 9: Cuaderno `05_regression.ipynb` y parte de comparación en `06_hierarchical_pipeline.ipynb`

**Archivos:** crear `notebooks/05_regression.ipynb` (y la sección de comparación con/sin probabilidades de `notebooks/06_hierarchical_pipeline.ipynb`, conforme al reparto de [PLAN_v2.md §6](PLAN_v2.md#6-quién-hace-qué-y-entregas-entre-fases)).

**Estructura narrativa obligatoria de `05_regression.ipynb`** (cada celda de código seguida de su celda Markdown con *expectativa $\rightarrow$ diagnóstico $\rightarrow$ decisión*):
1. **Verificación de los 12 lotes de desarrollo (`P14`) y los 4 cortes estacionales (`P12`):** carga con `load_frozen_split(..., split="desarrollo", drop_quarantine=True)` (`test_*.parquet` intacto), resumen de `corte_1`..`corte_4` (`abr`, `jul`, `oct-2024`, `ene-2025`) y asimetría/cola de `ArrDelay` (`H15`).
2. **`R1` · Baselines:** criterio de éxito fijado antes de medir y evaluación en los 4 cortes sobre los `3,51 M` vuelos (`0`, mediana, media y `recent_delay_median` con respaldos para el 25,9 % de ventanas vacías de `H7`).
3. **`R2` · Modelos candidatos y optimización:** comparación de familias usando `src.pipeline.build_preprocessor` (`scale=True` lineales, `scale=False` árboles), poda `linear_ols_pruned` (`drop_first=True`, `A11`), selección por **RMSE** controlando **MedAE** y estabilidad $\Delta_k$, y contraste de `lightgbm_l1` y `sign(y)·log1p(|y|)`.
4. **`R3` · Cola larga y métricas por tramos:** análisis en los 5 tramos de retraso real y fracción de `MSE` aportada (`H27`).
5. **`R4` · Residuos y capacidad:** gráficos de residuos (predicción, hora local IANA desde `airports.csv`, mes, `faa_size_dest` y hub de origen `Origin`), top-10 peores errores y curva de aprendizaje cronológica (`H28`, `H29`).
6. **`I4` · Interpretación:** coeficientes de `Ridge`/`Lasso` (con `77,5 %` de ceros) e importancias por impureza y permutación en `LightGBM`, verificando `prediccion_control` del modelo guardado para `06_hierarchical_pipeline.ipynb` (`I1`–`I2`).
7. **Ronda experimental de mejoras (hipótesis por comprobar, no asumidas):**
   - **Comparación controlada:** contrastar `ridge_tuned`, `lightgbm_tuned` L2 y `lightgbm_l1` con los mismos vuelos, semilla y cortes oficiales, incluyendo `train_mean` y `zero` como referencias. No comparar directamente los baselines R1 sobre los `3,51 M` vuelos con los candidatos R2 evaluados en la muestra estratificada de `180.000`.
   - **Diagnóstico dirigido:** desglosar residuos por corte, mes, tramo de retraso real, hora local, origen y tamaño FAA del destino; investigar especialmente los cortes con mayor RMSE. Probar nuevas variables solo si el diagnóstico lo justifica y si estaban disponibles en `T_corte`.
   - **Probabilidades OOF:** cuando `C7` entregue `oof_probs.parquet`, comparar `none`, `binary_only` y `all_causes` sobre exactamente las mismas filas y cortes activos, registrando $\Delta_k$ pareados para RMSE y MedAE.
   - **Decisión:** informar RMSE, MedAE, MAE, $R^2$, sesgo y resultados por corte. En los candidatos directos, aplicar el criterio del proyecto (superar a `train_mean` en RMSE y a `zero` en MedAE en los cuatro cortes). Para I1, comparar contra `none` en los mismos cortes con cobertura OOF. No adoptar una variante por anticipado: si no mejora de forma consistente la métrica principal o empeora de forma relevante la secundaria, conservar el modelo más sencillo y registrar el resultado negativo.
   - **Confirmación:** tras seleccionar una variante, repetir la evaluación con el desarrollo completo; mantener `test` intacto hasta la evaluación final única.

- [x] **Paso 1:** construir `notebooks/05_regression.ipynb` y ejecutarlo de principio a fin sobre `data/processed/splits/desarrollo_*.parquet`, registrando cada corrida en [`results/experiment_log.md`](../results/experiment_log.md) y `results/candidates/*.json`.
- [x] **Paso 2:** integrar y ejecutar `I1` en `notebooks/06_hierarchical_pipeline.ipynb` con el OOF real de `C7`, validado por SHA-256, metadata y claves completas; comparar las tres variantes en los cortes activos y registrar métricas/Δ en `results/tables/i1_oof_*_2026-12-03.*`. La conclusión no es una selección final: el corte 1 no tiene entrenamiento OOF y las mejoras frente a `none` no son consistentes.
- [x] **Paso 3 (Documentación de cierre Fase 3):** actualizar [`docs/ESTADO.md`](ESTADO.md) y [`docs/DECISIONES.md`](DECISIONES.md) con las decisiones (`D31`–`D32`) y hallazgos empíricos (`H27`–`H29`).
- [x] **Paso 4:** ejecutar la ronda experimental del punto 7, comparar sobre muestras y cortes idénticos, y registrar parámetros, semilla, cobertura, métricas por corte y $\Delta_k$ en [`results/experiment_log.md`](../results/experiment_log.md) y `results/candidates/*.json`. R5 usa 180.000 vuelos, `RANDOM_STATE=42`, 15.000 por mes y los mismos cuatro cortes del checkout; `lightgbm_l1` cumple la regla dual en 4/4. Las métricas por segmento, los candidatos y los controles de ajuste final de muestra están registrados.
- [x] **Paso 5:** actualizar las decisiones y conclusiones solo con las mejoras observadas; documentar también las variantes que no mejoren. `D33` deja L1 como selección provisional y descarta Huber; H30 documenta la clave de negocio incompleta.
- [x] **Paso 7.5 (confirmación en desarrollo completo):** comparar L1 con `train_mean` y `zero` sobre los `3.514.854` vuelos limpios actuales, en los cuatro cortes activos (115 features, pausa de dos días); no leer `test_*.parquet`; guardar y recargar el regresor provisional en `models/regression/`, con `git_commit`, `datos_sha256` del manifiesto y `prediccion_control` verificable. **Estado:** R2–R4 se completó en desarrollo completo; L1 pasa la regla dual 4/4 y su metadata registra `selection_is_final=false`. I1 se ejecutó luego sobre 150.000 filas enlazadas, cortes 2–4; no hay selección final porque el corte 1 carece de entrenamiento OOF y las diferencias frente a `none` no son consistentes.
- [x] **Paso 7.6 (confirmación I1 full-dev):** corrida reproducible completada en `2026-12-03_231854` con `scripts/confirm_i1_full.py`, en los tres cortes activos y sin leer test. Las tres variantes pasan la regla dual 3/3; ninguna mejora consistentemente frente a `none` y corte 1 no tiene entrenamiento OOF, por lo que no se declara selección final. Métricas, diferencias pareadas y cobertura en `results/tables/i1_oof_full_*_2026-12-03_231854.*`; contexto registra pico RSS 10,79 GiB y `test_parquets_read=false`. Dos intentos previos fallaron (memoria local y callbacks no enrutados); corregido `model__callbacks` y verificado con 56 pruebas de regresión.
- [ ] **Paso 6 (Commit sugerido):** `exp: cuaderno 05_regression ejecutado sobre parquets congelados de P14`.
