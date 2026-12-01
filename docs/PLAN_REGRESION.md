# Plan de implementación · Regresión (`R1–R4`, `I1`, `I4`)

Este documento detalla cómo implementar la parte de **Regresión** en tareas pequeñas, verificables y adaptables mientras el equipo cierra el preprocesamiento y la clasificación. Complementa [PLAN.md](PLAN.md) sin modificarlo; el avance real de cada tarea se refleja siempre en [ESTADO.md](ESTADO.md) y las decisiones o hallazgos en [DECISIONES.md](DECISIONES.md).

> **Límite estricto de responsabilidad:** Este plan **no implementa limpieza, cruces temporales ni ingeniería de características**. Estipula el **contrato exacto** que Regresión necesita recibir desde Preprocesamiento (`P1–P14`) y Clasificación (`C7`), y diseña `src/regression/` para funcionar hoy sobre Parquets limpios mínimos (sin ingeniería de características terminada) e incorporar automáticamente las nuevas variables cuando lleguen, sin reescribir código.

---

## 1. Reglas de ejecución del plan

1. **Tareas pequeñas y cerradas.** Cada tarea toca 1–2 módulos de `src/regression/` (o la sección de Dylan en [`src/evaluation.py`](../src/evaluation.py)) más su archivo de pruebas en `tests/regression/`.
2. **Ciclo TDD rápido y bajo consumo de memoria.** Primero se escriben pruebas unitarias sobre Parquets sintéticos en carpetas temporales (`< 2 s`, sin red y muy por debajo del tope de `8 GiB` de RAM); después se implementa lo mínimo para pasarlas.
3. **Trazabilidad obligatoria en cada tarea.** Ninguna tarea se da por terminada sin evaluar y actualizar en el mismo cambio:
   - [`docs/ESTADO.md`](ESTADO.md): estado (`◐` o `●`) y columna «Qué falta» de `R1–R4`, `I1`, `I4` (y hallazgos cerrados).
   - [`docs/DECISIONES.md`](DECISIONES.md): entrada nueva (`D…` si se fija un criterio técnico o de interfaz; `H…` si una corrida sobre datos reales revela un comportamiento empírico).
4. **Fronteras de equipo.** No se editan [`src/preprocessing.py`](../src/preprocessing.py), [`src/feature_engineering.py`](../src/feature_engineering.py) ni las secciones de Alberto y Héctor/Emilio en [`src/evaluation.py`](../src/evaluation.py). *(Nota para `E3`: incluir `docs/PLAN_REGRESION.md export-ignore` en `.gitattributes` junto a `PLAN.md` y `ESTADO.md`).*

---

## 2. Qué necesita Regresión desde Preprocesamiento y Clasificación

Para que Regresión funcione sin acoplamientos frágiles ni fugas de información ([PLAN.md · Cinco principios](PLAN.md#2-cinco-principios)), estas son las entregas y garantías que espera de las fases previas.

### 2.1 Requisitos obligatorios del Parquet limpio (`P1–P5`, `P12`, `P14`)

Son las condiciones mínimas para ejecutar el regresor sobre datos reales (mientras no estén en `data/processed/splits/`, `tests/regression/fakes.py` las simula con Parquets sintéticos idénticos):

| Requisito | Qué espera recibir Regresión | Por qué es imprescindible |
|---|---|---|
| **Archivos de entrada** | `train.parquet`, `val.parquet` y `test.parquet` en `data/processed/splits/` (o ruta parametrizable), con el mismo esquema de columnas en los tres. | Garantiza evaluación reproducible y que `test.parquet` permanezca intacto hasta `I2` (Principio 5). |
| **Población filtrada y limpia** | Solo vuelos operados dentro del alcance definido: **sin vuelos cancelados** (`Cancelled == 1` ya excluido tras calcular `P6`/`P7`) y con criterio cerrado sobre desviados (`P5`). Centinelas de texto (`"M"`, `"T"`) ya traducidos a `NA` o valor numérico según contrato. | El tiempo de retraso a la llegada no existe en vuelos cancelados; Regresión no filtra ni reinterpreta crudos. |
| **Clave única de vuelo** | Columnas identificadoras presentes y **sin duplicados dentro de cada split** (según [PLAN.md §9](PLAN.md#9-fase-0--formulación): `Reporting_Airline`, `Flight_Number_Reporting_Airline`, `FlightDate`, `OriginAirportID`, o la tupla equivalente fijada en `P1` como `FlightDate`, `Reporting_Airline`, `Origin`, `CRSDepTime` si no hubiera `Flight_Number`). | Es la única vía segura para cruzar `oof_probs.parquet` en `I1` sin depender nunca del orden de filas (`C7`). |
| **Referencia temporal limpia** | `FlightDate` (`datetime64[ns]`) y/o marca UTC (`dep_datetime_utc` o `T_corte_utc` de `P4`), ordenables cronológicamente y respetando la separación temporal entre `train`, `val` y `test` (`P12`). | Permite construir dentro de `train` los bloques crecientes con separación (`gap >= 1 día`) y auditar que no haya solapamiento temporal. |
| **Variable objetivo (`target`)** | Columna `ArrDelay` (`float64`, minutos con signo, **sin nulos** en los splits entregados), conforme a [`config.py`](../config.py). *(Si el equipo decidiera volver a `AirTime` o `AirTime - CRSElapsedTime` en §10.2, basta con que venga limpia y sin nulos).* | Un regresor supervisado no puede imputar su propia etiqueta; las filas sin objetivo deben resolverse o cuarentenarse en `P5`/`P14`. |
| **Cero columnas post-$T_{\text{corte}}$ (`P2`)** | Ninguna variable posterior a $T - 4\text{ h}$ en las predictoras: fuera `DepTime`, `DepDelay`, `DepDelayMinutes`, `DepDel15`, `DepartureDelayGroups`, `TaxiOut`, `WheelsOff`, `WheelsOn`, `TaxiIn`, `ArrTime`, `ArrDelayMinutes`, `ArrDel15`, `ArrivalDelayGroups`, `ActualElapsedTime`, `AirTime` *(salvo si fuera el target)*, `CarrierDelay`, `WeatherDelay`, `NASDelay`, `SecurityDelay`, `LateAircraftDelay`, `Cancelled`, `CancellationCode`, `Diverted`, `DivAirportLandings`, `Tail_Number`. | Previene fuga temporal (Principios 1 y 2). Regresión verificará esto con una **lista blanca y guardia explícito**, fallando en voz alta si aparece alguna. |

### 2.2 Requisitos de Ingeniería de Características (`P6–P10`) · Entrada progresiva

Dado que Preprocesamiento entregará primero los datos en Parquet ya limpios y transformados mientras se completa la ingeniería de características, **Regresión no exige que todas las features estén desde el primer día**, pero estipula qué desbloquea cada una cuando llegue al Parquet:

| Entrega de FE (Preprocesamiento) | Columnas esperadas (nombres exactos a fijar en `P2`/`config.py`) | Qué pasa en Regresión **antes** de que lleguen | Qué se activa automáticamente **cuando lleguen** |
|---|---|---|---|
| **Base limpia de vuelo y clima (`P3–P4`, `P8–P9`)** | Numéricas limpias (`Distance`, `CRSElapsedTime`, variables de Open-Meteo `previous_day1`, variables numéricas de IEM anteriores a $T_{\text{corte}}$) y categóricas (`Reporting_Airline`, `Origin`, `Dest`, `skyc1`). | **Ya permite correr `R1`, `R2`, `R3`, `R4` e `I4`** de principio a fin sobre las columnas limpias disponibles. | Se mantienen como base y se combinan con las variables derivadas. |
| **Ventana de retrasos recientes (`P6`)** | Mediana de retrasos recientes en las 2 h previas a $T_{\text{corte}}$, proporción $\ge 15$ min y conteo de vuelos (p. ej. `recent_delay_median`, `recent_delay_rate15`, `recent_flight_count`). | El 4.º baseline de `R1` (*regla simple: mediana de ventana reciente*) se marca como `omitido (pendiente de P6)` sin romper la ejecución; los otros 3 baselines (`0`, mediana, media) corren normal. | Se activa el 4.º baseline de `R1` y las tres variables entran como predictoras clave en `R2`. |
| **Congestión horaria (`P7`)** | Salidas y llegadas programadas en la hora del vuelo calculadas antes de quitar cancelados. | El modelo entrena sin variable de congestión (o con la que exista en el Parquet). | Entra automáticamente en la familia numérica permitida. |
| **Derivadas de clima y ruta (`P8–P10`)** | Rumbo, `headwind_component` (con signo corregido `+V·cos(dir − rumbo)`), `crosswind_component`, techo de nubes en pies (`skyl1` con `BKN/OVC`), antigüedad del METAR, banderas `_was_missing`, codificación cíclica (`hour_sin/cos`, `dow_sin/cos`, `month_sin/cos`) y `is_holiday_window`. | El regresor opera con las variables limpias crudas presentes en el Parquet. | Entran automáticamente en las familias numérica/binaria de la lista blanca sin tocar `models.py` ni `tuning.py`. |
| **Tamaño FAA del aeropuerto (`B3`, `P10`)** | Categoría FAA del origen/destino (*large hub*, *medium hub*, *small hub*, *nonhub*). | En `R4` los residuos se desglosan provisionalmente por aeropuerto (`Origin`) y hora disponible. | Se activa el diagnóstico de residuos y equidad por tamaño FAA (`R4` e `I3`). |

### 2.3 Coordinación sobre transformaciones aprendidas en `train` (`P13`)

Según [PLAN.md · P13](PLAN.md#p13--transformaciones-dentro-de-un-pipeline), imputación, escalado y codificación deben ajustarse solo con `train` y **recalcularse dentro de cada bloque durante la validación cruzada** ([S06]). Para no bloquearnos ni duplicar trabajo cuando `P13` esté listo, `src/regression/pipeline.py` admitirá dos modos:

1. **Modo por defecto (Parquet limpio tabular sin codificar/escalar):** Preprocesamiento entrega el Parquet limpio con dtypes correctos (`float`, `int`, `string`/`category`, `bool`). `src/regression/pipeline.py` construye un `ColumnTransformer` sin estado global que, **dentro de cada `fit` de cada pliegue**, aplica imputación + indicador de nulo + escalado (para modelos lineales) y codificación ordinal/one-hot con agrupación de niveles raros (`min_frequency`).
2. **Modo inyectado (cuando `P13` entregue `preprocessing.build_pipeline()`):** Se le pasa a Regresión el constructor de `ColumnTransformer` de `P13` (sin ajustar, para que se ajuste limpio en cada bloque de CV, o `passthrough` si ya viniera numérico en una prueba puntual), manteniendo intacto todo el resto de `src/regression/`.

### 2.4 Requisitos desde Clasificación (`C7` $\rightarrow$ `I1`)

Para la comparación con y sin probabilidades en `I1`, Regresión necesita que `data/processed/oof_probs.parquet` cumpla:

- **Clave exacta:** Las mismas columnas de clave única que `splits/*.parquet`, sin filas duplicadas.
- **Cobertura temporal explícita:**
  - En `train`: predicciones generadas estrictamente con bloques anteriores al bloque $k$ ([PLAN.md §6.3](PLAN.md#63-clasificación-y-probabilidades-fuera-de-pliegue)). Las filas del bloque inicial de calentamiento (que no tienen predicción OOF) bien no aparecen en `oof_probs.parquet`, bien vienen con `NaN` explícito en las probabilidades.
  - En `val`: predicciones del clasificador entrenado con todo `train`.
  - En `test` (solo para `I2`): predicciones del clasificador reentrenado con `train + val`.
- **Columnas de probabilidad:** Una columna por clase activa (`prob_<clase>`, sean 6 u 8 clases según §10.3), valores en $[0, 1]$ que sumen $1 \pm 10^{-4}$ por fila, incluyendo `prob_OnTime` (o equivalente «sin retraso») para poder calcular de forma exacta $P(\text{retraso}) = 1 - P(\text{OnTime})$ en la tercera variante de `I1`.

---

## 3. Arquitectura objetivo de `src/regression/`

```mermaid
flowchart LR
    PQ["splits/*.parquet<br>(entregado por P14)"] --> IO["schema.py + io.py<br>Contrato y guardia anti-fuga"]
    OOF["oof_probs.parquet<br>(entregado por C7)"] --> HIER["hierarchical.py<br>Unión 1:1 por clave"]
    IO --> SPL["splits.py<br>Ventanas crecientes + gap"]
    HIER --> SPL
    SPL --> PIPE["pipeline.py<br>ColumnTransformer por pliegue<br>(o constructor de P13)"]
    PIPE --> MOD["baselines.py · models.py · tuning.py<br>R1 y R2"]
    MOD --> DIAG["evaluation.py · metrics.py · diagnostics.py<br>R3, R4 e I4"]
```

Estructura de archivos a crear de forma incremental:

```text
src/
├── evaluation.py                  # Completar solo las 3 funciones de regresión de Dylan
└── regression/
    ├── __init__.py                # API pública del paquete de regresión
    ├── schema.py                  # Contrato de entrada, familias permitidas y guardia anti-fuga
    ├── io.py                      # Lectura validada de Parquet y separación (X, y, keys, dates)
    ├── splits.py                  # Validación cruzada temporal creciente con separación (gap >= 1d)
    ├── metrics.py                 # Tramos de cola larga (R3), Δk por bloque y bootstrap
    ├── pipeline.py                # ColumnTransformer dinámico por pliegue + opción sign·log1p
    ├── baselines.py               # R1: 0, mediana, media, regla ventana reciente (si existe P6), lineal 1D
    ├── models.py                  # R2: Lineal, Ridge, Lasso, ElasticNet, Árbol, Bosque, LightGBM
    ├── tuning.py                  # Evaluación CV y búsqueda hiperparamétrica sobre los mismos bloques
    ├── diagnostics.py             # R4 e I4: residuos por grupo, curvas de capacidad, coeficientes/importancias
    └── hierarchical.py            # I1: unión OOF por clave y comparativa pareada (sin / binaria / multiclase)
tests/
└── regression/
    ├── __init__.py
    ├── fakes.py                   # Parquets limpios sintéticos (con/sin FE) y oof_probs sintéticos
    ├── test_schema_io.py
    ├── test_splits.py
    ├── test_metrics.py
    ├── test_pipeline.py
    ├── test_baselines.py
    ├── test_models.py
    ├── test_diagnostics.py
    └── test_hierarchical.py
notebooks/
└── 05_regression.ipynb            # Cuaderno reproducible (código + análisis Markdown por paso)
```

---

## 4. Secuencia de tareas pequeñas

### Task 1 · Tarea 1: Contrato de Parquet, lista blanca flexible y lectura validada

**Archivos:** crear `src/regression/__init__.py`, `src/regression/schema.py`, `src/regression/io.py`, `tests/regression/__init__.py`, `tests/regression/fakes.py`, `tests/regression/test_schema_io.py`.

**Interfaces:**
- Consume: `config.REGRESSION_TARGET`, `config.SPLITS_DIR`, `config.LEAKAGE_COLUMNS`.
- Produce:
  - `FORBIDDEN_POST_CUTOFF: frozenset[str]` (unión de `LEAKAGE_COLUMNS` + `{"AirTime", "Cancelled", "CancellationCode", "Tail_Number"}` menos el `target` activo).
  - `@dataclass(frozen=True) class RegressionSchema`: `target: str`, `date_col: str`, `key_cols: tuple[str, ...]`, `allowed_numeric: tuple[str, ...]`, `allowed_ordinal: dict[str, tuple[str, ...]]`, `allowed_categorical: tuple[str, ...]`, `prob_prefix: str = "prob_"`, `allow_unknown_clean_cols: bool = False`.
  - `@dataclass(frozen=True) class LoadedSplit`: `X: pd.DataFrame`, `y: pd.Series`, `keys: pd.DataFrame`, `dates: pd.Series`, `active_numeric: tuple[str, ...]`, `active_ordinal: tuple[str, ...]`, `active_categorical: tuple[str, ...]`, `missing_optional: tuple[str, ...]`.
  - `validate_and_extract(df: pd.DataFrame, schema: RegressionSchema = DEFAULT_SCHEMA) -> LoadedSplit` — lanza `ValueError` claro si falta `target`, si `target` tiene nulos, si entra `Cancelled == 1`, si hay claves duplicadas o si aparece cualquier columna de `FORBIDDEN_POST_CUTOFF`.
  - `load_split_parquet(path: Path, schema: RegressionSchema = DEFAULT_SCHEMA) -> LoadedSplit`.

- [x] **Paso 1:** escribir en `fakes.py` constructores de Parquets limpios mínimos (sin FE) y enriquecidos (con FE), y en `test_schema_io.py` pruebas que fallen para: carga mínima válida, incorporación automática de columnas nuevas de FE permitidas, rechazo de `DepDelay`/`AirTime`/`Tail_Number`, rechazo de nulos en `ArrDelay` y rechazo de claves duplicadas.
- [x] **Paso 2:** correr `uv run python -m unittest tests.regression.test_schema_io -v` y comprobar el fallo esperado.
- [x] **Paso 3:** implementar `schema.py` e `io.py`.
- [x] **Paso 4:** comprobar que `test_schema_io` pasa en `< 1 s`.
- [x] **Paso 5 (Documentación):**
  - Actualizar [`docs/DECISIONES.md`](DECISIONES.md) registrando la decisión de frontera: Regresión valida el contrato sobre Parquet limpio mediante lista blanca extensible por familias y guardia anti-fuga, sin reimplementar preprocesamiento ni FE.
  - Actualizar [`docs/ESTADO.md`](ESTADO.md) reflejando en la sección de Regresión que el contrato de entrada y guardia anti-fuga están creados y probados en `src/regression/`.
- [x] **Paso 6 (Commit sugerido):** `feat: contrato de entrada parquet y guardia anti-fuga para regresion`.

---

### Task 2 · Tarea 2: Ventanas temporales crecientes con separación (`splits.py`)

**Archivos:** crear `src/regression/splits.py`, `tests/regression/test_splits.py`.

**Interfaces:**
- Consume: `dates: pd.Series` (`LoadedSplit.dates`).
- Produce:
  - `@dataclass(frozen=True) class TemporalBlock`: `name: str`, `train_end: pd.Timestamp`, `val_start: pd.Timestamp`, `val_end: pd.Timestamp`.
  - `OFFICIAL_BLOCKS: tuple[TemporalBlock, ...]` (los 4 bloques crecientes de [PLAN.md §6.2](PLAN.md#62-partición-temporal), ajustados con `gap_days >= 1`).
  - `build_expanding_blocks(dates: pd.Series, n_blocks: int = 4, gap_days: int = 1, min_train_fraction: float = 0.4) -> tuple[TemporalBlock, ...]` (generador automático cuando el Parquet recibido cubra un rango distinto durante pruebas).
  - `class ExpandingTemporalSplitter`: compatible con `split(X, y=None, groups=None)` y `get_n_splits()` de `scikit-learn`, que verifica en cada pliegue `max(dates[train_idx]) + Timedelta(days=gap_days) <= min(dates[val_idx])`.
  - `summarize_blocks(dates: pd.Series, y: pd.Series, splitter: ExpandingTemporalSplitter) -> pd.DataFrame` (fechas, tamaño de train/val, media, mediana y P90 de `y` por bloque).

- [x] **Paso 1:** escribir pruebas en `test_splits.py` verificando: orden cronológico estricto, cumplimiento exacto de `gap_days >= 1` sin filas de frontera filtradas al otro lado, cobertura tanto con `OFFICIAL_BLOCKS` como con rangos cortos de pocos meses, y error si un bloque queda vacío.
- [x] **Paso 2:** correr `uv run python -m unittest tests.regression.test_splits -v` (FAIL).
- [x] **Paso 3:** implementar `src/regression/splits.py`.
- [x] **Paso 4:** pasar las pruebas.
- [x] **Paso 5 (Documentación):**
  - Actualizar [`docs/DECISIONES.md`](DECISIONES.md) fijando el protocolo de ventanas crecientes con separación mínima de 1 día para todos los experimentos de regresión e integración (`R1`, `R2`, `I1`).
  - Actualizar [`docs/ESTADO.md`](ESTADO.md) anotando el divisor temporal listo para `R1–R2`.
- [x] **Paso 6 (Commit sugerido):** `feat: ventanas temporales crecientes con separacion para regresion`.

---

### Task 3 · Tarea 3: Métricas, tramos de cola larga y comparación pareada (`R3`)

**Archivos:** modificar [`src/evaluation.py`](../src/evaluation.py) (solo líneas de regresión de Dylan) y crear `src/regression/metrics.py`, `tests/regression/test_metrics.py`.

**Interfaces:**
- Consume: `config.TARGET_MAE`.
- Produce:
  - En `src/evaluation.py`:
    - `regression_metrics(y_true, y_pred) -> dict` encabezado por **`rmse` (métrica principal: detección y penalización de casos atípicos)** y **`median_ae` / MedAE (métrica secundaria: centro robusto)**, seguidos de `mae`, `r2`, `mean_error` (sesgo $\text{pred} - \text{real}$), `mape` (`np.nan` si $(y_{\text{true}} \le 0).\text{any}()$, acorde a [PLAN.md · R3](PLAN.md#r3--métricas-y-cola-larga)) y `meets_target`.
    - `plot_predicted_vs_actual(y_true, y_pred, title=..., save_path=None)` (título neutro respecto al target, submuestreo/alpha seguro para millones de filas y línea $y = x$).
    - `plot_residuals(y_true, y_pred, title=..., save_path=None)` (histograma de residuos + dispersión frente al valor real con referencia en 0).
  - En `src/regression/metrics.py`:
    - `PRIMARY_METRIC = "rmse"`, `SECONDARY_METRIC = "median_ae"`.
    - `DELAY_BINS`: `("<0_early", -inf, 0)`, `("0_15_ontime", 0, 15)`, `("15_60_moderate", 15, 60)`, `("60_180_severe", 60, 180)`, `("180_plus_extreme", 180, inf)`.
    - `metrics_by_delay_bin(y_true, y_pred) -> pd.DataFrame` (soporte, proporción, RMSE, MedAE, MAE y sesgo medio por tramo).
    - `paired_block_comparison(scores_ref: Mapping[str, float], scores_new: Mapping[str, float]) -> dict` ($\Delta_k = \text{score}_{\text{new}, k} - \text{score}_{\text{ref}, k}$ por bloque, media, desviación estándar y número de bloques donde mejora).
    - `bootstrap_metric_ci(y_true, y_pred, *, metric="rmse", n_boot: int = 500, seed: int = 42) -> tuple[float, float]` (soporta `"rmse"`, `"median_ae"` y `"mae"`).

- [x] **Paso 1:** escribir `test_metrics.py` comprobando jerarquía `rmse` (atípicos) + `median_ae` (centro), `mape = nan` cuando hay ceros o adelantos negativos, conteos y errores por cada uno de los 5 tramos de `R3`, cálculo de $\Delta_k$ por bloque y guardado de las dos figuras en `tempfile` (con backend `Agg`).
- [x] **Paso 2:** correr `uv run python -m unittest tests.regression.test_metrics -v` (FAIL).
- [x] **Paso 3:** implementar las funciones en `src/evaluation.py` y `src/regression/metrics.py`.
- [x] **Paso 4:** pasar las pruebas unitarias.
- [x] **Paso 5 (Documentación):**
  - Actualizar [`docs/ESTADO.md`](ESTADO.md): `R3` pasa a `◐` y actualizar el hallazgo abierto `C1, R3` de `src/evaluation.py` indicando que la mitad de regresión ya está implementada.
  - Actualizar [`docs/DECISIONES.md`](DECISIONES.md) (`D8`) documentando la elección de **RMSE** como métrica principal (casos atípicos), **MedAE** como secundaria (centro), la exclusión de MAPE sobre `ArrDelay` y los 5 tramos de cola larga.
- [ ] **Paso 6 (Commit sugerido):** `feat: metricas de regresion (RMSE principal, MedAE secundaria), tramos y comparacion por bloques`.

---

### Task 4 · Tarea 4: `Pipeline` tabular adaptable por pliegue y variante `sign·log1p`

**Archivos:** crear `src/regression/pipeline.py`, `tests/regression/test_pipeline.py`.

**Interfaces:**
- Consume: `LoadedSplit` / `RegressionSchema` (Task 1), `config.RANDOM_STATE`.
- Produce:
  - `signed_log1p(y: np.ndarray) -> np.ndarray` y `signed_expm1(z: np.ndarray) -> np.ndarray` ($\text{sign}(y)\cdot\ln(1 + |y|)$ e inversa exacta para `R3`).
  - `build_feature_preprocessor(numeric_cols, ordinal_spec, categorical_cols, *, scale_numeric: bool = True, drop_first: bool = False, min_frequency: float | int = 0.005) -> ColumnTransformer` — usa `SimpleImputer(strategy="median", add_indicator=True)` (+ `StandardScaler` si `scale_numeric`), `OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1)` y `OneHotEncoder(handle_unknown="infrequent_if_exist", min_frequency=min_frequency, drop="first" if drop_first else None)`.
  - `build_regression_pipeline(estimator, split_info: LoadedSplit, *, custom_preprocessor=None, scale_numeric: bool = True, drop_first: bool = False, signed_log_target: bool = False)` — si `custom_preprocessor` se recibe desde `P13`, lo clona y lo usa; si no, construye `build_feature_preprocessor` sobre las columnas activas presentes hoy en el Parquet. Si `signed_log_target=True`, envuelve en `TransformedTargetRegressor`.

- [ ] **Paso 1:** escribir `test_pipeline.py` comprobando: (1) inversibilidad exacta de `signed_log1p`/`signed_expm1` en negativos, cero y cola positiva; (2) categorías no vistas o infrecuentes en `val` no fallan al predecir; (3) ningún estadístico de `val` contamina el imputador/escalador ajustado en `train`; (4) compatibilidad con un `custom_preprocessor` externo simulando `P13` y con subconjuntos sin FE vs. con FE.
- [ ] **Paso 2:** correr `uv run python -m unittest tests.regression.test_pipeline -v` (FAIL).
- [ ] **Paso 3:** implementar `src/regression/pipeline.py`.
- [ ] **Paso 4:** pasar las pruebas.
- [ ] **Paso 5 (Documentación):**
  - Actualizar [`docs/DECISIONES.md`](DECISIONES.md) registrando cómo convive el `ColumnTransformer` por pliegue con la futura entrega de `P13` y el diseño de `sign(y)·log1p(|y|)`.
  - Actualizar [`docs/ESTADO.md`](ESTADO.md) dejando constancia en la sección de Regresión.
- [ ] **Paso 6 (Commit sugerido):** `feat: pipeline tabular sin fuga y transformacion opcional sign-log1p`.

---

### Task 5 · Tarea 5: Baselines de regresión y evaluador en bloques (`R1`)

**Archivos:** crear `src/regression/baselines.py`, `src/regression/evaluate.py`, `tests/regression/test_baselines.py`.

**Interfaces:**
- Consume: Tasks 1–4.
- Produce:
  - `class ConstantDelayRegressor(BaseEstimator, RegressorMixin)` (`value: float = 0.0` para «llega a su hora»).
  - `class ColumnRuleRegressor(BaseEstimator, RegressorMixin)` (`column: str = "recent_delay_median"`, `fallback_strategy: str = "zero"` — predice directamente el valor de la columna de `P6`, imputando eventuales nulos con la mediana aprendida en `train`).
  - `build_baselines(split_info: LoadedSplit, *, recent_delay_col: str = "recent_delay_median") -> tuple[dict[str, BaseEstimator], list[str]]` — devuelve los baselines ejecutables sobre las columnas presentes (`zero`, `train_median`, `train_mean`, `distance_linear` si existe `Distance`, y `recent_delay_rule` si existe `recent_delay_col`) más la lista de avisos de baselines omitidos por columnas aún pendientes de FE (`P6`).
  - `evaluate_models_cv(models: Mapping[str, BaseEstimator], split_info: LoadedSplit, splitter: ExpandingTemporalSplitter) -> tuple[pd.DataFrame, pd.DataFrame]` — devuelve `(summary_df, per_block_df)` ordenados por **RMSE** (principal) y reportando **MedAE** (`median_ae`, secundaria), MAE, $R^2$, brecha `train_rmse - val_rmse` y segundos por bloque.

- [ ] **Paso 1:** escribir `test_baselines.py` verificando: (1) los 4 baselines corren y producen métricas por bloque cuando `recent_delay_median` está en el Parquet; (2) si `recent_delay_median` aún no existe (Parquet limpio sin FE), corren los demás y se devuelve el aviso explícito de dependencia con `P6` sin lanzar excepción; (3) `train_mean` alcanza el menor **RMSE** in-sample entre constantes y `train_median` alcanza el menor error absoluto central (**MAE / MedAE**).
- [ ] **Paso 2:** correr `uv run python -m unittest tests.regression.test_baselines -v` (FAIL).
- [ ] **Paso 3:** implementar `baselines.py` y `evaluate.py`.
- [ ] **Paso 4:** pasar las pruebas.
- [ ] **Paso 5 (Documentación):**
  - Actualizar [`docs/ESTADO.md`](ESTADO.md): `R1` pasa a `◐` («Baselines implementados y probados en `src/regression/baselines.py`; pendiente ejecutar sobre splits congelados de `P14` y con `P6`»).
  - Actualizar [`docs/DECISIONES.md`](DECISIONES.md) documentando el comportamiento ante ausencia temporal de la ventana de retrasos recientes (`P6`).
- [ ] **Paso 6 (Commit sugerido):** `model: baselines de regresion R1 y evaluacion por bloques temporales`.

---

### Task 6 · Tarea 6: Modelos candidatos y búsqueda temporal (`R2`)

**Archivos:** crear `src/regression/models.py`, `src/regression/tuning.py`, `tests/regression/test_models.py`.

**Interfaces:**
- Consume: Tasks 1–5, `config.RANDOM_STATE`.
- Produce:
  - `build_candidate_models(split_info: LoadedSplit, *, include_optional_xgb: bool = False, signed_log_target: bool = False, n_jobs: int = 2) -> dict[str, BaseEstimator]` — construye los pipelines de [PLAN.md · R2](PLAN.md#r2--modelos):
    - `linear` (`LinearRegression` con `drop_first=True`),
    - `ridge`, `lasso`, `elastic_net` (con escalado),
    - `decision_tree` (`DecisionTreeRegressor`),
    - `random_forest` (`RandomForestRegressor`, `n_jobs` acotado para respetar los `8 GiB` de RAM),
    - `lightgbm` (`LGBMRegressor`, `objective="regression"` L2 alineado con **RMSE** como métrica principal y variante `regression_l1` para contrastar el centro / **MedAE**).
  - `fit_boosting_with_chronological_early_stopping(...)` — dentro de cada bloque de entrenamiento separa el último tramo cronológico interno (p. ej. 10–15 % final de ese `train_idx`, con `gap_days >= 1`) para parada temprana sin tocar `val_idx` ([PLAN.md · R2 / S06](PLAN.md#r2--modelos)).
  - `tune_candidate_cv(name, pipeline_factory, param_distributions, split_info, splitter, n_iter=10, seed=42) -> TuningResult` — búsqueda aleatoria reproducible sobre exactamente los mismos bloques temporales, eligiendo por **RMSE** medio (con **MedAE** como criterio secundario de control del centro) y reportando estabilidad entre bloques ($\sigma_{\text{RMSE}}$), diferencias $\Delta_k$ entre los dos mejores candidatos y tiempo total.

- [ ] **Paso 1:** escribir `test_models.py` verificando sobre un Parquet sintético pequeño que todas las familias de `R2` entrenan, predicen sin fuga, que la parada temprana interna de LightGBM nunca consulta índices de `val_idx`, y que `tune_candidate_cv` es determinista con `RANDOM_STATE = 42`.
- [ ] **Paso 2:** correr `uv run python -m unittest tests.regression.test_models -v` (FAIL).
- [ ] **Paso 3:** implementar `models.py` y `tuning.py`.
- [ ] **Paso 4:** pasar las pruebas en `< 4 s`.
- [ ] **Paso 5 (Documentación):**
  - Actualizar [`docs/ESTADO.md`](ESTADO.md): `R2` pasa a `◐` («Catálogo de modelos y búsqueda temporal con parada temprana sin fuga implementados; falta ejecutar sobre splits congelados»).
  - Actualizar [`docs/DECISIONES.md`](DECISIONES.md) registrando el contraste L2 vs. L1 en LightGBM bajo el par `RMSE` (atípicos) + `MedAE` (centro), el descarte por defecto de `SVR` si no escala y el protocolo de parada temprana interna cronológica.
- [ ] **Paso 6 (Commit sugerido):** `model: catalogo de modelos R2 y busqueda temporal con parada temprana`.

---

### Task 7 · Tarea 7: Diagnóstico de residuos, capacidad e interpretación (`R4` e `I4`)

**Archivos:** crear `src/regression/diagnostics.py`, `tests/regression/test_diagnostics.py`.

**Interfaces:**
- Consume: Tasks 1–6.
- Produce:
  - `residuals_by_group(y_true, y_pred, group_series: pd.Series) -> pd.DataFrame` (RMSE, MedAE, MAE, mediana del residuo, sesgo medio y soporte por categoría: hora del día, aeropuerto o tamaño FAA cuando exista la columna de `B3`/`P10`).
  - `plot_residuals_by_slice(df_meta: pd.DataFrame, y_true, y_pred, *, hour_col="CRSDepTime", size_col="faa_hub_size", fallback_airport_col="Origin", save_path=None)` — si `size_col` aún no está en el Parquet, grafica automáticamente los principales aeropuertos de `fallback_airport_col` anotando el fallback en el subtítulo.
  - `chronological_learning_curve(pipeline_factory, split_info: LoadedSplit, val_split: LoadedSplit, fractions=(0.2, 0.4, 0.6, 0.8, 1.0)) -> pd.DataFrame` — entrena con fracciones cronológicas crecientes y mide brecha `train` vs. `val` en **RMSE** y **MedAE** (`R4`).
  - `extract_linear_coefficients(fitted_pipeline, top_n: int = 25) -> pd.DataFrame` (coeficientes de `Ridge`/`Lasso` y conteo de variables anuladas exactamente a `0` por `Lasso`, `I4`).
  - `extract_tree_importances(fitted_pipeline, top_n: int = 25) -> pd.DataFrame` (importancia por reducción de impureza en bosque/boosting, `I4`).

- [ ] **Paso 1:** escribir `test_diagnostics.py` comprobando: desglose de residuos con y sin columna `faa_hub_size`, generación de curva de aprendizaje cronológica, extracción de nombres de columnas tras `ColumnTransformer` en `Ridge`/`Lasso` (verificando detección de coeficientes nulos en `Lasso`) y en `RandomForestRegressor`.
- [ ] **Paso 2:** correr `uv run python -m unittest tests.regression.test_diagnostics -v` (FAIL).
- [ ] **Paso 3:** implementar `diagnostics.py`.
- [ ] **Paso 4:** pasar las pruebas.
- [ ] **Paso 5 (Documentación):**
  - Actualizar [`docs/ESTADO.md`](ESTADO.md): `R4` e `I4` (parte de regresión) pasan a `◐` («Funciones diagnósticas y de interpretación listas y probadas; falta volcar figuras e interpretación con datos congelados en `05_regression`»).
  - Actualizar [`docs/DECISIONES.md`](DECISIONES.md) documentando el fallback por aeropuerto hasta recibir el tamaño FAA de `B3`/`P10` y los límites interpretativos de impureza frente a coeficientes regularizados.
- [ ] **Paso 6 (Commit sugerido):** `feat: diagnostico de residuos, curvas de capacidad e interpretacion R4-I4`.

---

### Task 8 · Tarea 8: Integración de probabilidades fuera de pliegue (`I1`)

**Archivos:** crear `src/regression/hierarchical.py`, `tests/regression/test_hierarchical.py`.

**Interfaces:**
- Consume: Tasks 1–6 y archivo `oof_probs.parquet` (`C7`).
- Produce:
  - `ProbabilityMode = Literal["none", "binary_only", "all_causes"]`.
  - `load_and_validate_oof(oof_path: Path, key_cols: Sequence[str], *, ontime_col: str = "prob_OnTime", sum_tol: float = 1e-3) -> pd.DataFrame` — verifica clave sin duplicados, valores en $[0, 1]$, suma de probabilidades $\approx 1$ en filas con cobertura OOF y calcula `prob_delay_binary = 1.0 - df[ontime_col]`. Funciona igual con 6 o con 8 clases.
  - `attach_oof_probabilities(split_info: LoadedSplit, oof_df: pd.DataFrame, mode: ProbabilityMode) -> tuple[LoadedSplit, dict]` — une por `key_cols` (`validate="one_to_one"`), recorta de forma trazable las filas del periodo inicial sin cobertura OOF y devuelve cuántas filas quedaron dentro y cuántas corresponden al calentamiento inicial.
  - `compare_with_and_without_oof(model_builder, split_info: LoadedSplit, oof_df: pd.DataFrame, splitter: ExpandingTemporalSplitter) -> pd.DataFrame` — evalúa sobre **exactamente las mismas filas y bloques con cobertura OOF** las tres variantes de [PLAN.md · I1](PLAN.md#i1--regresor-con-y-sin-probabilidades) (`none`, `binary_only`, `all_causes`) devolviendo $\Delta_k$ bloque a bloque en **RMSE** (atípicos) y **MedAE** (centro), media, dispersión y bloques ganados; opcionalmente añade `none_full_train` para medir si perder el bloque inicial compensa o penaliza.

- [ ] **Paso 1:** escribir en `fakes.py` un generador de `oof_probs.parquet` sintético (de 6 y de 8 clases, con bloque inicial en `NaN`/ausente) y en `test_hierarchical.py` pruebas para: unión exacta por clave aunque el orden de filas esté barajado, fallo ante claves duplicadas o probabilidades que no sumen 1, alineación idéntica de muestras entre las 3 variantes y tabla $\Delta_k$ completa.
- [ ] **Paso 2:** correr `uv run python -m unittest tests.regression.test_hierarchical -v` (FAIL).
- [ ] **Paso 3:** implementar `hierarchical.py`.
- [ ] **Paso 4:** pasar las pruebas.
- [ ] **Paso 5 (Documentación):**
  - Actualizar [`docs/ESTADO.md`](ESTADO.md): `I1` pasa a `◐` («Comparador pareado con y sin probabilidades OOF implementado y probado con mocks de 6 y 8 clases; pendiente de `oof_probs.parquet` real de `C7` y splits de `P14`»).
  - Actualizar [`docs/DECISIONES.md`](DECISIONES.md) registrando la regla de alineación justa sobre el subconjunto post-calentamiento para que $\Delta_k$ mida únicamente el aporte de las probabilidades y no un cambio de tamaño muestral.
- [ ] **Paso 6 (Commit sugerido):** `feat: acoplamiento de probabilidades OOF y comparacion pareada por bloque I1`.

---

### Task 9 · Tarea 9: Cuaderno `05_regression.ipynb` y ejecución cuando lleguen los Parquets

**Archivos:** crear `notebooks/05_regression.ipynb` (y volcar salidas a `results/tables/`, `results/figures/` y [`results/experiment_log.md`](../results/experiment_log.md) cuando estén los splits).

**Estructura narrativa obligatoria del cuaderno** (cada celda de código seguida de su celda Markdown con *expectativa $\rightarrow$ diagnóstico $\rightarrow$ decisión*):
1. **Inspección del contrato recibido:** verificación de `splits/train.parquet` y `val.parquet` (`test.parquet` ni siquiera se carga en `05_regression.ipynb`), columnas presentes vs. pendientes de FE, resumen de bloques temporales y distribución/cola de `ArrDelay`.
2. **`R1` · Baselines:** fijación escrita del criterio de éxito antes de medir y tabla por bloques (`0`, mediana, media y ventana reciente cuando esté `P6`).
3. **`R2` · Modelos candidatos y optimización:** comparación de familias en los mismos bloques, selección razonada por **RMSE** (controlando **MedAE** en el centro y estabilidad $\Delta_k$), y contraste de la variante opcional `sign(y)·log1p(|y|)`.
4. **`R3` · Cola larga y métricas por tramos:** análisis detallado en los 5 tramos de retraso real.
5. **`R4` · Residuos y capacidad:** gráficos de residuos (predicción, hora, tamaño FAA / aeropuerto) y curva de aprendizaje cronológica.
6. **`I4` · Interpretación:** coeficientes regularizados (`Ridge`/`Lasso`) e importancias en árboles, explicando qué variables aportan y cuáles descarta `Lasso`.
7. **Puente hacia `06_hierarchical_pipeline.ipynb` (`I1`):** carga de `oof_probs.parquet` (si ya está disponible) o verificación en seco, dejando los mejores hiperparámetros y artefactos serializados en `models/regression/`.

- [ ] **Paso 1:** construir `notebooks/05_regression.ipynb` consumiendo únicamente funciones de `src/regression/` y `src/evaluation.py` (cero lógica duplicada en celdas y cero `sys.path` si `B2` ya está cerrado; si no, bloque mínimo aislado en la primera celda).
- [ ] **Paso 2:** probar ejecución limpia de principio a fin (`jupyter nbconvert --to notebook --execute`) primero sobre el primer Parquet limpio que entregue Preprocesamiento (aunque aún falte parte de FE) y repetir la corrida definitiva cuando se congelen `P14` y `C7`.
- [ ] **Paso 3:** registrar todos los experimentos en [`results/experiment_log.md`](../results/experiment_log.md) (actualizando su cabecera de `AirTime` a `ArrDelay` si el equipo confirma §10.2).
- [ ] **Paso 4 (Documentación de cierre):**
  - Actualizar [`docs/ESTADO.md`](ESTADO.md): `R1`, `R2`, `R3`, `R4` e `I4` (regresión) pasan a `●` tras correr sobre los splits congelados de `P14`.
  - Actualizar [`docs/DECISIONES.md`](DECISIONES.md) con los hallazgos empíricos finales (`H…`): mejora real sobre mediana y constante 0, tramos donde se concentra el error, variables retenidas por `Lasso` y resultado $\Delta_k$ de `I1`.
- [ ] **Paso 5 (Commit sugerido):** `exp: cuaderno 05_regression ejecutado y registro de experimentos`.
