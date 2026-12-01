# Plan de implementación · Regresión (`R1–R4`, `I1`, `I4`)

Este documento detalla cómo implementar la parte de **Regresión** en tareas pequeñas, verificables y adaptables mientras el equipo cierra el preprocesamiento y la clasificación. Complementa [PLAN.md](PLAN.md) sin modificarlo; el avance real de cada tarea se refleja siempre en [ESTADO.md](ESTADO.md) y las decisiones o hallazgos en [DECISIONES.md](DECISIONES.md).

> **Límite estricto de responsabilidad:** Este plan **no implementa limpieza, cruces temporales, ingeniería de características ni transformación de variables (`X`)** (ni imputación, ni escalado, ni codificación ordinal/one-hot: todo eso pertenece a Preprocesamiento en `P1–P14`). Estipula el **contrato exacto** que Regresión necesita recibir en Parquet ya transformado desde Preprocesamiento y en `oof_probs.parquet` desde Clasificación (`C7`), y diseña `src/regression/` para consumir `X` directamente e incorporar de forma transparente las nuevas variables transformadas cuando se cierre la ingeniería de características.

---

## 1. Reglas de ejecución del plan

1. **Tareas pequeñas y cerradas.** Cada tarea toca 1–2 módulos de `src/regression/` (o la sección de Dylan en [`src/evaluation.py`](../src/evaluation.py)) más su archivo de pruebas en `tests/regression/`.
2. **Ciclo TDD rápido y bajo consumo de memoria.** Primero se escriben pruebas unitarias sobre Parquets ya transformados sintéticos en carpetas temporales (`< 2 s`, sin red y muy por debajo del tope de `8 GiB` de RAM); después se implementa lo mínimo para pasarlas.
3. **Trazabilidad obligatoria en cada tarea.** Ninguna tarea se da por terminada sin evaluar y actualizar en el mismo cambio:
   - [`docs/ESTADO.md`](ESTADO.md): estado (`◐` o `●`) y columna «Qué falta» de `R1–R4`, `I1`, `I4` (y hallazgos cerrados).
   - [`docs/DECISIONES.md`](DECISIONES.md): entrada nueva (`D…` si se fija un criterio técnico o de interfaz; `H…` si una corrida sobre datos reales revela un comportamiento empírico).
4. **Fronteras de equipo.** No se editan [`src/preprocessing.py`](../src/preprocessing.py), [`src/feature_engineering.py`](../src/feature_engineering.py) ni las secciones de Alberto y Héctor/Emilio en [`src/evaluation.py`](../src/evaluation.py). *(Nota para `E3`: incluir `docs/PLAN_REGRESION.md export-ignore` en `.gitattributes` junto a `PLAN.md` y `ESTADO.md`).*

---

## 2. Qué necesita Regresión desde Preprocesamiento y Clasificación

Para que Regresión funcione sin duplicar pasos ni sufrir fugas de información ([PLAN.md · Cinco principios](PLAN.md#2-cinco-principios)), estas son las entregas y garantías que espera recibir de las fases previas.

### 2.1 Requisitos obligatorios del Parquet transformado (`P1–P5`, `P12–P14`)

Son las condiciones mínimas que deben cumplir `train.parquet`, `val.parquet` y `test.parquet` en `data/processed/splits/`:

| Requisito | Qué espera recibir Regresión | Por qué es imprescindible |
|---|---|---|
| **Archivos y esquema idéntico** | `train.parquet`, `val.parquet` y `test.parquet` en `data/processed/splits/` con exactamente las mismas columnas en los tres conjuntos. | Garantiza evaluación reproducible y que `test.parquet` permanezca intacto hasta `I2` (Principio 5). |
| **Predictoras `X` ya transformadas (`P13`)** | Todas las columnas predictoras `X` llegan **numéricas (`float`/`int`/`bool`), finitas y sin nulos (`NaN`)**: imputación (incluyendo el hueco `H1`), escalado (ajustado solo en `train`, necesario para `Ridge`/`Lasso`/`ElasticNet`) y codificación ordinal (`skyc1`) y one-hot con agrupación de niveles raros (`P10`) **ya aplicados en Preprocesamiento**. *(Para que `LinearRegression` sin regularización no sufra colinealidad exacta en `R2`, conviene que el one-hot de `P13` descarte categoría de referencia o se documente).* | Regresión **no** re-escala, **no** imputa ni re-codifica `X`; cualquier texto o nulo en `X` lanza `ValueError` en la frontera. |
| **Población filtrada** | Solo vuelos operados: **sin vuelos cancelados** (`Cancelled == 1` excluido después de calcular `P6`/`P7`) y con criterio cerrado sobre desviados (`P5`). | `ArrDelay` no existe en vuelos cancelados; Regresión no filtra crudos. |
| **Clave única de vuelo** | Columnas identificadoras presentes y **sin duplicados por split**: `Reporting_Airline`, `Flight_Number_Reporting_Airline`, `FlightDate`, `OriginAirportID` ([PLAN.md §9](PLAN.md#9-fase-0--formulación)) o la tupla equivalente acordada en `P1`. | Permite cruzar `oof_probs.parquet` en `I1` 1:1 por clave, nunca por posición (`C7`). |
| **Referencia temporal limpia** | `FlightDate` (`datetime64[ns]`) y/o marca UTC (`dep_datetime_utc` / `T_corte_utc` de `P4`), ordenables cronológicamente y respetando la separación temporal entre `train`, `val` y `test` (`P12`). | Permite construir dentro de `train` las ventanas crecientes con `gap_days >= 1` y auditar ausencia de solapamiento. |
| **Variable objetivo (`target`)** | `ArrDelay` en **minutos reales con signo** (`float64`, sin nulos ni escalado), conforme a [`config.py`](../config.py). | Las métricas (`RMSE`, `MedAE`, `MAE`), los baselines (`0`, mediana, media) y los 5 tramos de `R3` se miden en minutos reales. |
| **Cero columnas post-$T_{\text{corte}}$ (`P2`)** | Ninguna columna posterior a $T - 4\text{ h}$ ni sus derivados one-hot (`DepTime`, `DepDelay`, `TaxiOut`, `WheelsOff`, `WheelsOn`, `TaxiIn`, `ArrTime`, `ArrDelayMinutes`, `ArrDel15`, `ActualElapsedTime`, `AirTime` salvo si fuera el target, `*Delay` por causa, `Cancelled`, `CancellationCode*`, `Diverted*`, `Tail_Number*`, `Div1*..Div5*`). | Previene fuga temporal (Principios 1 y 2). `io.py` falla en voz alta si detecta cualquiera. |

### 2.2 Metadatos auxiliares y entrada progresiva de Ingeniería de Características (`P6–P10`)

Como las predictoras `X` vienen escaladas/codificadas y la ingeniería de características se cerrará progresivamente, Regresión estipula qué columnas entran automáticamente en `X` y qué metadatos sin escalar conviene conservar fuera de `X` (`LoadedSplit.meta`):

| Elemento entregado por Preprocesamiento | Cómo debe llegar en el Parquet | Qué pasa en Regresión **antes** de que exista | Qué se activa automáticamente **cuando llegue** |
|---|---|---|---|
| **Base transformada de vuelo y clima (`P3–P4`, `P8–P9`, `P13`)** | Columnas numéricas ya escaladas/codificadas (distancia, duración programada, clima `previous_day1`, METAR pre-corte, one-hot de aerolínea/origen/destino, ordinal `skyc1`). | Permite ejecutar ya `R1` (salvo ventana reciente), `R2`, `R3`, `R4` e `I4`. | Se mantienen en `X` junto a las nuevas columnas transformadas de FE. |
| **Ventana de retrasos recientes (`P6`)** | Sus variables transformadas en `X` **más** una columna auxiliar en minutos reales sin escalar (`recent_delay_median_raw` en metadatos) para evaluar directamente la regla en minutos de `R1` (y `>= 15` en `C1`). | El 4.º baseline de `R1` se reporta como `omitido (pendiente de P6)` sin romper la corrida. | Se activa el 4.º baseline en minutos reales (`R1`) y las variables transformadas entran solas en `X` (`R2`). |
| **Derivadas de congestión, clima y calendario (`P7–P10`)** | Columnas numéricas ya transformadas (congestión horaria pre-cancelados, `headwind_component` con signo `+V·cos(dir − rumbo)`, techo `skyl1`, antigüedad METAR, banderas `_was_missing`, seno/coseno de hora-día-mes, festivos). | El regresor entrena con las columnas transformadas ya presentes. | Entran automáticamente en `X` al ser numéricas y finitas, sin tocar ningún módulo de `src/regression/`. |
| **Columnas de corte para diagnóstico (`B3`, `P10`, `R4`, `I3`)** | Metadatos auxiliares fuera de `X`: hora local de salida (`dep_hour_local` o `CRSDepTime_raw`) y tamaño FAA (`faa_hub_size`, o `Origin` mientras llega `B3`). | `R4` agrupa residuos por `Origin` y hora disponible si aún falta `faa_hub_size`. | Se activa el desglose de residuos por tamaño FAA (`R4` e `I3`). |

### 2.3 Requisitos desde Clasificación (`C7` $\rightarrow$ `I1`)

Para la comparación con y sin probabilidades en `I1`, Regresión necesita que `data/processed/oof_probs.parquet` cumpla:

- **Clave exacta:** Las mismas columnas de clave única que `splits/*.parquet`, sin filas duplicadas.
- **Cobertura temporal explícita:** En `train`, predicciones generadas solo con bloques anteriores al bloque $k$ ([PLAN.md §6.3](PLAN.md#63-clasificación-y-probabilidades-fuera-de-pliegue)), dejando ausente o en `NaN` el bloque inicial de calentamiento; en `val`, clasificador entrenado con todo `train`; en `test` (`I2`), clasificador reentrenado con `train + val`.
- **Columnas de probabilidad:** Numéricas en $[0, 1]$ (`prob_<clase>`, 6 u 8 clases según §10.3, sumando $1 \pm 10^{-3}$), incluyendo `prob_OnTime` para obtener $P(\text{retraso}) = 1 - P(\text{OnTime})$. Al estar ya en $[0, 1]$, se concatenan directamente a `X` sin transformación adicional.

---

## 3. Arquitectura objetivo de `src/regression/`

```mermaid
flowchart LR
    PQ["splits/*.parquet<br>(X ya transformada por P13/P14)"] --> IO["schema.py + io.py<br>Contrato, guardia anti-fuga<br>y separación (X, y, keys, meta)"]
    OOF["oof_probs.parquet<br>(entregado por C7)"] --> HIER["hierarchical.py<br>Unión 1:1 por clave"]
    IO --> SPL["splits.py<br>Ventanas crecientes + gap"]
    HIER --> SPL
    SPL --> WRAP["pipeline.py<br>X directa al estimador<br>(+ opción sign·log1p sobre y)"]
    WRAP --> MOD["baselines.py · models.py · tuning.py<br>R1 y R2"]
    MOD --> DIAG["evaluation.py · metrics.py · diagnostics.py<br>R3, R4 e I4"]
```

Estructura de archivos:

```text
src/
├── evaluation.py                  # Completar solo las 3 funciones de regresión de Dylan
└── regression/
    ├── __init__.py                # API pública del paquete de regresión
    ├── schema.py                  # Contrato del Parquet transformado, metadatos y guardia anti-fuga
    ├── io.py                      # Lectura validada: verifica X numérica/sin nulos y separa metadatos
    ├── splits.py                  # Validación cruzada temporal creciente con separación (gap >= 1d)
    ├── metrics.py                 # RMSE (principal), MedAE (secundaria), tramos R3, Δk y bootstrap
    ├── pipeline.py                # Envoltura limpia del regresor (X intacta; opción sign·log1p sobre y)
    ├── baselines.py               # R1: 0, mediana, media, regla ventana reciente (si existe P6)
    ├── models.py                  # R2: Lineal, Ridge, Lasso, ElasticNet, Árbol, Bosque, LightGBM
    ├── tuning.py                  # Evaluación CV y búsqueda hiperparamétrica sobre los mismos bloques
    ├── diagnostics.py             # R4 e I4: residuos por grupo (vía meta), capacidad, coefs/importancias
    └── hierarchical.py            # I1: unión OOF por clave y comparativa pareada (sin / binaria / multiclase)
tests/
└── regression/
    ├── __init__.py
    ├── fakes.py                   # Parquets sintéticos YA transformados (con/sin FE) y oof_probs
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

### Task 1 · Tarea 1: Contrato de Parquet transformado, guardia anti-fuga y lectura validada

**Archivos:** crear `src/regression/__init__.py`, `src/regression/schema.py`, `src/regression/io.py`, `tests/regression/__init__.py`, `tests/regression/fakes.py`, `tests/regression/test_schema_io.py`.

**Interfaces:**
- Consume: `config.REGRESSION_TARGET`, `config.SPLITS_DIR`, `config.LEAKAGE_COLUMNS`.
- Produce:
  - `FORBIDDEN_POST_CUTOFF` y `FORBIDDEN_PREFIXES` (bloquea crudos y derivados one-hot de variables post-$T_{\text{corte}}$).
  - `@dataclass(frozen=True) class RegressionSchema`: `target`, `date_col`, `key_cols`, `metadata_cols`, `allowed_features: tuple[str, ...] | None = None`, `prob_prefix = "prob_"`, `include_prob_cols = False`.
  - `@dataclass(frozen=True) class LoadedSplit`: `X` (`float64`, finita y sin nulos), `y`, `keys`, `dates`, `meta`, `feature_names`, `prob_cols`, `ignored_columns`.
  - `validate_and_extract(df, schema)` — falla en voz alta si entran cancelados, columnas de fuga, claves duplicadas, `target` nulo o cualquier predictora en `X` sin codificar (texto) o sin imputar (`NaN`/`inf`).
  - `load_split_parquet` y `load_all_splits(..., include_test=False)`.

- [x] **Paso 1:** constructores de Parquets ya transformados (sin y con FE) en `fakes.py` y pruebas en `test_schema_io.py`.
- [x] **Paso 2:** verificar fallo inicial en `unittest`.
- [x] **Paso 3:** implementar `schema.py` e `io.py`.
- [x] **Paso 4:** pasar `test_schema_io` en `< 1 s`.
- [x] **Paso 5 (Documentación):** actualizar [`docs/DECISIONES.md`](DECISIONES.md) (`D6` / `D9`) y [`docs/ESTADO.md`](ESTADO.md).
- [x] **Paso 6 (Commit):** `feat: contrato de entrada parquet y guardia anti-fuga para regresion`.

---

### Task 2 · Tarea 2: Ventanas temporales crecientes con separación (`splits.py`)

**Archivos:** crear `src/regression/splits.py`, `tests/regression/test_splits.py`.

**Interfaces:**
- Consume: `dates: pd.Series` (`LoadedSplit.dates`).
- Produce:
  - `TemporalBlock`, `OFFICIAL_BLOCKS` (4 bloques sobre `feb-2024..ago-2025` con 1 día calendario completo de colchón), `build_expanding_blocks`, `ExpandingTemporalSplitter` y `summarize_blocks`.

- [x] **Paso 1:** pruebas en `test_splits.py` (bloques oficiales, rangos cortos desordenados, marcas `UTC` en medianoche y guardia contra fechas de `test`).
- [x] **Paso 2:** verificar fallo inicial en `unittest`.
- [x] **Paso 3:** implementar `src/regression/splits.py`.
- [x] **Paso 4:** pasar las pruebas.
- [x] **Paso 5 (Documentación):** actualizar [`docs/DECISIONES.md`](DECISIONES.md) (`D7`) y [`docs/ESTADO.md`](ESTADO.md).
- [x] **Paso 6 (Commit):** `feat: ventanas temporales crecientes con separacion para regresion`.

---

### Task 3 · Tarea 3: Métricas, tramos de cola larga y comparación pareada (`R3`)

**Archivos:** modificar [`src/evaluation.py`](../src/evaluation.py) (solo líneas de regresión de Dylan) y crear `src/regression/metrics.py`, `tests/regression/test_metrics.py`.

**Interfaces:**
- Consume: `config.TARGET_MAE`.
- Produce:
  - `PRIMARY_METRIC = "rmse"`, `SECONDARY_METRIC = "median_ae"`, `DELAY_BINS`.
  - `regression_metrics`, `plot_predicted_vs_actual` y `plot_residuals` en `src/evaluation.py`.
  - `metrics_by_delay_bin`, `paired_block_comparison` y `bootstrap_metric_ci` en `src/regression/metrics.py`.

- [x] **Paso 1:** escribir `test_metrics.py` comprobando jerarquía `rmse` (atípicos) + `median_ae` (centro), `mape = nan` con valores $\le 0$, 5 tramos de `R3`, $\Delta_k$ y guardado de figuras.
- [x] **Paso 2:** verificar fallo inicial en `unittest`.
- [x] **Paso 3:** implementar en `src/evaluation.py` y `src/regression/metrics.py`.
- [x] **Paso 4:** pasar las pruebas unitarias.
- [x] **Paso 5 (Documentación):** actualizar [`docs/ESTADO.md`](ESTADO.md) (`R3` en `◐`) y [`docs/DECISIONES.md`](DECISIONES.md) (`D8`).
- [x] **Paso 6 (Commit):** `feat: metricas de regresion (RMSE principal, MedAE secundaria), tramos y comparacion por bloques`.

---

### Task 4 · Tarea 4: Envoltura limpia del regresor (`X` intacta) y variante opcional `sign·log1p` sobre `y` (`R3`)

**Archivos:** crear `src/regression/pipeline.py`, `tests/regression/test_pipeline.py` y alinear `schema.py`/`io.py` para exigir `X` ya transformada desde Preprocesamiento.

**Interfaces:**
- Consume: `sklearn.base.clone`, `TransformedTargetRegressor`.
- Produce:
  - `signed_log1p(y)` y `signed_expm1(z)` ($\text{sign}(y)\cdot\ln(1 + |y|)$ e inversa exacta a minutos para `R3`).
  - `build_regressor(estimator, *, signed_log_target: bool = False)` — clona el estimador recibiendo `X` **exactamente tal como llega del Parquet transformado** (cero transformaciones sobre `X`); si `signed_log_target=True`, envuelve únicamente la etiqueta `y` en `TransformedTargetRegressor`.
  - `unwrap_estimator(model)` — devuelve el estimador interior ajustado para inspección en `I4`.

- [x] **Paso 1:** escribir `test_pipeline.py` comprobando: (1) inversibilidad exacta de `signed_log1p`/`signed_expm1` en negativos, cero y cola positiva; (2) que `X` llega idéntica bit a bit al estimador sin re-escalarse ni alterarse; (3) que `io.py` rechaza predictoras con texto sin codificar o nulos sin imputar.
- [x] **Paso 2:** verificar fallo inicial.
- [x] **Paso 3:** implementar `src/regression/pipeline.py` sin ninguna transformación de características.
- [x] **Paso 4:** pasar la suite (`27` pruebas).
- [x] **Paso 5 (Documentación):**
  - Actualizar [`docs/DECISIONES.md`](DECISIONES.md) (`D9`, reemplazando el alcance de `D6` respecto a tipos crudos) dejando sentado que toda transformación de `X` viene hecha desde Preprocesamiento (`P13`/`P14`) y que Regresión solo ofrece la transformación opcional del objetivo `y` (`R3`).
  - Actualizar [`docs/ESTADO.md`](ESTADO.md) dejando constancia en la sección de Regresión.
- [ ] **Paso 6 (Commit sugerido):** `feat: exigir X pretransformada en regresion y envoltorio opcional sign-log1p del target`.

---

### Task 5 · Tarea 5: Baselines de regresión y evaluador en bloques (`R1`)

**Archivos:** crear `src/regression/baselines.py`, `src/regression/evaluate.py`, `tests/regression/test_baselines.py`.

**Interfaces:**
- Consume: Tasks 1–4 (`LoadedSplit`, `ExpandingTemporalSplitter`, `core_regression_metrics`).
- Produce:
  - `class ConstantDelayRegressor(BaseEstimator, RegressorMixin)` (`value: float = 0.0` para «llega a su hora»).
  - `class ColumnRuleRegressor(BaseEstimator, RegressorMixin)` — predice directamente los minutos de una columna ya calculada por `P6` (buscando primero `recent_delay_median_raw` en minutos reales y, si se pasa en `X` sin escalar, la columna indicada).
  - `build_baselines(split_info: LoadedSplit, *, recent_delay_col: str = "recent_delay_median_raw") -> tuple[dict[str, BaseEstimator], list[str]]` — devuelve los baselines ejecutables (`zero`, `train_median` ancla de **MedAE**, `train_mean` ancla de **RMSE**, y `recent_delay_rule` si ya llegó la entrega de `P6` en minutos) más avisos explícitos si `P6` aún no está presente en el Parquet.
  - `evaluate_models_cv(models, split_info: LoadedSplit, splitter: ExpandingTemporalSplitter) -> tuple[pd.DataFrame, pd.DataFrame]` — evalúa directamente `model.fit(X_train, y_train)` sobre cada bloque (o pasando la serie auxiliar a `ColumnRuleRegressor`) devolviendo `(summary_df, per_block_df)` ordenados por **RMSE** (principal) y reportando **MedAE** (`median_ae`, secundaria), MAE, $R^2$, brecha `train_rmse - val_rmse` y segundos por bloque.

- [ ] **Paso 1:** escribir `test_baselines.py` verificando: (1) los 4 baselines corren cuando la columna en minutos de `P6` está presente; (2) si aún falta `P6` en el Parquet, corren los otros 3 y se emite aviso explícito sin excepción; (3) `train_mean` minimiza **RMSE** in-sample entre constantes y `train_median` minimiza el error absoluto central (**MedAE / MAE**).
- [ ] **Paso 2:** correr `uv run python -m unittest tests.regression.test_baselines -v` (FAIL).
- [ ] **Paso 3:** implementar `baselines.py` y `evaluate.py` sin ninguna transformación sobre `X`.
- [ ] **Paso 4:** pasar las pruebas.
- [ ] **Paso 5 (Documentación):**
  - Actualizar [`docs/ESTADO.md`](ESTADO.md): `R1` pasa a `◐` («Baselines implementados y probados; pendiente ejecutar sobre splits congelados de `P14` y con `P6`»).
  - Actualizar [`docs/DECISIONES.md`](DECISIONES.md) documentando el requisito de recibir `recent_delay_median_raw` en minutos para la regla directa de `R1` y la degradación limpia mientras falte `P6`.
- [ ] **Paso 6 (Commit sugerido):** `model: baselines de regresion R1 y evaluacion por bloques temporales`.

---

### Task 6 · Tarea 6: Modelos candidatos y búsqueda temporal (`R2`)

**Archivos:** crear `src/regression/models.py`, `src/regression/tuning.py`, `tests/regression/test_models.py`.

**Interfaces:**
- Consume: Tasks 1–5 (`LoadedSplit` con `X` ya transformada, `build_regressor`, `ExpandingTemporalSplitter`), `config.RANDOM_STATE`.
- Produce:
  - `build_candidate_models(*, include_optional_xgb: bool = False, signed_log_target: bool = False, n_jobs: int = 2) -> dict[str, BaseEstimator]` — instancia directamente los regresores puros de [PLAN.md · R2](PLAN.md#r2--modelos) sobre `X` ya transformada:
    - `linear` (`LinearRegression()`),
    - `ridge`, `lasso`, `elastic_net` (`Ridge`, `Lasso`, `ElasticNet`),
    - `decision_tree` (`DecisionTreeRegressor`),
    - `random_forest` (`RandomForestRegressor`, `n_jobs` acotado para respetar `8 GiB` de RAM),
    - `lightgbm` (`LGBMRegressor`, `objective="regression"` L2 alineado con **RMSE** y variante `regression_l1` para contrastar el centro / **MedAE**).
  - `fit_boosting_with_chronological_early_stopping(...)` — dentro de cada bloque de entrenamiento separa el tramo cronológico final interno (con `gap_days >= 1`) para parada temprana sin consultar nunca `val_idx` ([PLAN.md · R2 / S06](PLAN.md#r2--modelos)).
  - `tune_candidate_cv(name, estimator_factory, param_distributions, split_info, splitter, n_iter=10, seed=42) -> TuningResult` — búsqueda aleatoria reproducible sobre exactamente los mismos bloques temporales, seleccionando por **RMSE** medio (con **MedAE** como control secundario del centro) y reportando estabilidad ($\sigma_{\text{RMSE}}$), diferencias $\Delta_k$ entre los dos mejores candidatos y tiempo total.

- [ ] **Paso 1:** escribir `test_models.py` verificando sobre un Parquet transformado sintético que todas las familias de `R2` entrenan directamente sobre `X`, que la parada temprana interna de LightGBM nunca toca `val_idx`, y que `tune_candidate_cv` es determinista con `RANDOM_STATE = 42`.
- [ ] **Paso 2:** correr `uv run python -m unittest tests.regression.test_models -v` (FAIL).
- [ ] **Paso 3:** implementar `models.py` y `tuning.py`.
- [ ] **Paso 4:** pasar las pruebas en `< 4 s`.
- [ ] **Paso 5 (Documentación):**
  - Actualizar [`docs/ESTADO.md`](ESTADO.md): `R2` pasa a `◐`.
  - Actualizar [`docs/DECISIONES.md`](DECISIONES.md) registrando el contraste L2 vs. L1 en LightGBM bajo `RMSE + MedAE`, el descarte por defecto de `SVR` si no escala y la parada temprana interna cronológica.
- [ ] **Paso 6 (Commit sugerido):** `model: catalogo de modelos R2 y busqueda temporal con parada temprana`.

---

### Task 7 · Tarea 7: Diagnóstico de residuos, capacidad e interpretación (`R4` e `I4`)

**Archivos:** crear `src/regression/diagnostics.py`, `tests/regression/test_diagnostics.py`.

**Interfaces:**
- Consume: Tasks 1–6 (`LoadedSplit.meta`, `LoadedSplit.feature_names`, `unwrap_estimator`).
- Produce:
  - `residuals_by_group(y_true, y_pred, group_series: pd.Series) -> pd.DataFrame` (RMSE, MedAE, MAE, mediana del residuo, sesgo medio y soporte por categoría leída desde `split_info.meta`: hora del día, aeropuerto o tamaño FAA cuando llegue `B3`/`P10`).
  - `plot_residuals_by_slice(meta_df: pd.DataFrame, y_true, y_pred, *, hour_col="dep_hour_local", size_col="faa_hub_size", fallback_airport_col="Origin", save_path=None)` — usa directamente las columnas auxiliares de `meta_df`, con fallback limpio a `Origin` si `faa_hub_size` aún no está en el Parquet.
  - `chronological_learning_curve(estimator, split_info: LoadedSplit, val_split: LoadedSplit, fractions=(0.2, 0.4, 0.6, 0.8, 1.0)) -> pd.DataFrame` — entrena con fracciones cronológicas crecientes de `train` y mide brecha `train` vs. `val` en **RMSE** y **MedAE** (`R4`).
  - `extract_linear_coefficients(fitted_model, feature_names: Sequence[str], top_n: int = 25) -> pd.DataFrame` — lee `.coef_` directamente frente a `feature_names` y cuenta cuántas variables anula exactamente a `0` `Lasso` (`I4`).
  - `extract_tree_importances(fitted_model, feature_names: Sequence[str], top_n: int = 25) -> pd.DataFrame` — lee `.feature_importances_` directamente frente a `feature_names` (`I4`).

- [ ] **Paso 1:** escribir `test_diagnostics.py` comprobando: desglose de residuos con y sin `faa_hub_size` en `meta`, curva de aprendizaje cronológica, extracción directa de coeficientes en `Ridge`/`Lasso` (incluyendo conteo de ceros en `Lasso`) e importancias en `RandomForestRegressor`.
- [ ] **Paso 2:** correr `uv run python -m unittest tests.regression.test_diagnostics -v` (FAIL).
- [ ] **Paso 3:** implementar `diagnostics.py`.
- [ ] **Paso 4:** pasar las pruebas.
- [ ] **Paso 5 (Documentación):**
  - Actualizar [`docs/ESTADO.md`](ESTADO.md): `R4` e `I4` (parte de regresión) pasan a `◐`.
  - Actualizar [`docs/DECISIONES.md`](DECISIONES.md) documentando el uso de `LoadedSplit.meta` para los cortes de `R4` y los límites interpretativos de impureza frente a coeficientes regularizados.
- [ ] **Paso 6 (Commit sugerido):** `feat: diagnostico de residuos, curvas de capacidad e interpretacion R4-I4`.

---

### Task 8 · Tarea 8: Integración de probabilidades fuera de pliegue (`I1`)

**Archivos:** crear `src/regression/hierarchical.py`, `tests/regression/test_hierarchical.py`.

**Interfaces:**
- Consume: Tasks 1–6 y archivo `oof_probs.parquet` (`C7`).
- Produce:
  - `ProbabilityMode = Literal["none", "binary_only", "all_causes"]`.
  - `load_and_validate_oof(oof_path: Path, key_cols: Sequence[str], *, ontime_col: str = "prob_OnTime", sum_tol: float = 1e-3) -> pd.DataFrame` — verifica clave sin duplicados, valores en $[0, 1]$, suma $\approx 1$ en filas con cobertura OOF y añade `prob_delay_binary = 1.0 - df[ontime_col]` (compatible con 6 u 8 clases).
  - `attach_oof_probabilities(split_info: LoadedSplit, oof_df: pd.DataFrame, mode: ProbabilityMode) -> tuple[LoadedSplit, dict]` — une por `key_cols` (`validate="one_to_one"`), concatena directamente las probabilidades elegidas a `X` y recorta de forma idéntica el bloque inicial sin cobertura OOF.
  - `compare_with_and_without_oof(model_builder, split_info: LoadedSplit, oof_df: pd.DataFrame, splitter: ExpandingTemporalSplitter) -> pd.DataFrame` — evalúa sobre **exactamente las mismas filas y bloques con cobertura OOF** las tres variantes de [PLAN.md · I1](PLAN.md#i1--regresor-con-y-sin-probabilidades) (`none`, `binary_only`, `all_causes`) devolviendo $\Delta_k$ bloque a bloque en **RMSE** (atípicos) y **MedAE** (centro), media, dispersión y bloques ganados.

- [ ] **Paso 1:** escribir en `fakes.py` un generador de `oof_probs.parquet` sintético (6 y 8 clases, con calentamiento inicial en `NaN`/ausente) y en `test_hierarchical.py` pruebas para unión 1:1 por clave con filas desordenadas, rechazo de claves duplicadas o sumas inválidas, alineación exacta de muestras y tabla $\Delta_k$.
- [ ] **Paso 2:** correr `uv run python -m unittest tests.regression.test_hierarchical -v` (FAIL).
- [ ] **Paso 3:** implementar `hierarchical.py`.
- [ ] **Paso 4:** pasar las pruebas.
- [ ] **Paso 5 (Documentación):**
  - Actualizar [`docs/ESTADO.md`](ESTADO.md): `I1` pasa a `◐`.
  - Actualizar [`docs/DECISIONES.md`](DECISIONES.md) registrando la regla de alineación sobre el subconjunto poscalentamiento para que $\Delta_k$ mida únicamente el aporte de las probabilidades.
- [ ] **Paso 6 (Commit sugerido):** `feat: acoplamiento de probabilidades OOF y comparacion pareada por bloque I1`.

---

### Task 9 · Tarea 9: Cuaderno `05_regression.ipynb` y parte de comparación en `06_hierarchical_pipeline.ipynb`

**Archivos:** crear `notebooks/05_regression.ipynb` (y la sección de comparación con/sin probabilidades de `notebooks/06_hierarchical_pipeline.ipynb`, conforme al reparto de [PLAN.md §4.2](PLAN.md#42-reparto-por-persona)).

**Estructura narrativa obligatoria de `05_regression.ipynb`** (cada celda de código seguida de su celda Markdown con *expectativa $\rightarrow$ diagnóstico $\rightarrow$ decisión*):
1. **Verificación del contrato recibido:** carga de `splits/train.parquet` y `val.parquet` (`test.parquet` no se toca), comprobación de `X` ya transformada, resumen de bloques temporales y distribución/cola de `ArrDelay`.
2. **`R1` · Baselines:** criterio de éxito fijado antes de medir y evaluación por bloques (`0`, mediana, media y regla de ventana reciente cuando llegue `P6`).
3. **`R2` · Modelos candidatos y optimización:** comparación de familias sobre los mismos bloques, selección por **RMSE** controlando **MedAE** y estabilidad $\Delta_k$, y contraste de `sign(y)·log1p(|y|)`.
4. **`R3` · Cola larga y métricas por tramos:** análisis en los 5 tramos de retraso real.
5. **`R4` · Residuos y capacidad:** gráficos de residuos (predicción, hora, tamaño FAA / aeropuerto vía `meta`) y curva de aprendizaje cronológica.
6. **`I4` · Interpretación:** coeficientes de `Ridge`/`Lasso` e importancias en árboles, guardando el regresor seleccionado en `models/regression/` para `06_hierarchical_pipeline.ipynb` (`I1`–`I2`).

- [ ] **Paso 1:** construir `notebooks/05_regression.ipynb` (y dejar lista la sección `I1` para `06_hierarchical_pipeline.ipynb`) llamando únicamente a funciones de `src/regression/` y `src/evaluation.py`.
- [ ] **Paso 2:** ejecutar de principio a fin cuando estén disponibles los splits transformados de Preprocesamiento (`P14`) y `oof_probs.parquet` (`C7`), registrando cada corrida en [`results/experiment_log.md`](../results/experiment_log.md).
- [ ] **Paso 3 (Documentación de cierre):** actualizar [`docs/ESTADO.md`](ESTADO.md) (`R1–R4`, `I1`, `I4` a `●`) y [`docs/DECISIONES.md`](DECISIONES.md) con los hallazgos empíricos finales (`H…`).
- [ ] **Paso 4 (Commit sugerido):** `exp: cuaderno 05_regression y comparativa I1 de regresion`.
