# Auditoría técnica, de negocio y académica · Base y Preprocesamiento

**Fecha:** 2026-12-02  
**Alcance:** Fase Base (`B1–B9`), Fase 1 · Preprocesamiento (`P1–P14`), arquitectura de datos (`src/`, `config.py`, `data/`, `auditorias/`, `tests/`, `results/`) y documentación del repositorio (`docs/`, `README.md`, `data/data_contract.md`).  
**Fuentes de contraste:**
1. **Entendimiento del negocio (proyecto de referencia `entendimiento-aviacion`):** `decisiones.md`, `dominio/01`–`09`, `predicciones/prediccion-columnas-bts.md`, `predicciones/prediccion-series-clima.md` y `docs/revisiones-equipo/2026-11-27-revision-tecnica-v2.md`.
2. **Material oficial de clase (MUCSI · 520291 Aprendizaje Automático):** *Playbook y Árbol de Decisión Operativo: Preprocesamiento e Ingeniería de Datos* (`Playbook §§0–5`), `Sesión 01` (Recolección y calidad), `Sesión 02` (EDA y limpieza), `Sesión 03` (Transformación y feature engineering), `Sesión 04` (Diseño experimental, particionado y métricas), `Sesión 06`–`07` (Capacidad y optimización) y `Sesión 15` (Proyectos ML reproducibles).

---

## 1. Resumen ejecutivo

### 1.1 Lo que ya está bien construido (conservar)

El proyecto actual ha madurado mucho respecto a las revisiones iniciales y acierta en varios pilares críticos:

- **Prevención de fuga temporal en los cruces principales:** `FEATURES_ALLOWED` como lista blanca explícita en `config.py` (`P2`), ventana de retrasos recientes terminada en `T_corte` con `hubs=None` y retraso acumulado para no llegados/cancelados (`P6`), congestión programada sobre el horario completo con cancelados incluidos (`P7`), Open-Meteo `Previous Runs` con `_previous_day1` + reconstrucción exacta de `rain` (`H1`, `P8`), y METAR de IEM estrictamente anterior a `T_corte` (`allow_exact_matches=False`, `P9`).
- **Infraestructura de datos trazable:** `src/data/` con `capture`, `mount`, `check`, `curate` y `data/manifest.csv` con SHA-256 tanto para `raw` (64 archivos) como para `curated` (24 Parquet).
- **Partición cronológica alineada con negocio y S04:** 4 cortes expansivos (validación en abr, jul, oct-2024 y ene-2025), 1 día de pausa, test de 1 año completo (`2025-02` a `2026-01`) y candado `abrir_test=True` en `src/dataset.py:load_fold()` (`P12`, `P14`).
- **Separación de pruebas sintéticas y auditorías reales:** `tests/` sin dependencia de datos reales y `auditorias/` para evidencia sobre `datos-v2`.

### 1.2 Diagnóstico global de brechas

A pesar del buen avance en código, el proyecto **todavía no está 100 % listo para iniciar un modelado limpio y defendible** según el negocio y el *Playbook* de clase. Se han identificado **12 grupos de hallazgos** (6 críticos, 3 altos, 3 medios) más un **desfase documental severo** en `README.md`, `data/data_contract.md`, `docs/PLAN.md`, `docs/ESTADO.md`, `docs/FASE1_PREPROCESAMIENTO.md` y `results/experiment_log.md`.

| ID | Severidad | Área | Resumen del problema | Fuente vulnerada | Tareas afectadas |
|---|---|---|---|---|---|
| **A01** | **CRÍTICO** | Preprocesamiento / P5 / P14 | Filas con `label_quarantine=True` (`delay_label=NaN` / `ArrDelay=NaN`) están congeladas dentro de `splits/*.parquet` y no existe artefacto de cuarentena separado. | Playbook §0.1, §3.4 | P5, P14 |
| **A02** | **CRÍTICO** | Negocio / P10 / P14 | La población de 20 hubs rompe el criterio de equidad de Fase 0, convierte `faa_size_origin` en columna constante (= 3, varianza 0) y `faa_size` usa proxy por salidas calculado sobre todo 2024-02→2025-01 (fuga sutil en cortes 1–4 vs tabla oficial FAA de embarques). | `dominio/05`, `dominio/08`, `decisiones.md`, S01, S03/S04 | B3, P10, P14, Fase 0 |
| **A03** | **CRÍTICO** | Negocio / P8 / D4 | Viento a 250 hPa del mismo día (fuga temporal) sigue en `sources.py`, `config.py`, `feature_engineering.py` y `README.md` sin decisión cerrada; además no se explota el viento en superficie 10 m (`_previous_day1`) con `flight_bearing`. | `dominio/04`, Playbook §1.2 | P8, D4 |
| **A04** | **CRÍTICO** | Negocio / P4 / P14 | Clave oficial incumplida: `OriginAirportID` no se carga ni entra en `splits/*.parquet`, y el control `C3` de unicidad usa `(Origin, Dest, CRSDep_utc)`, ocultando posibles conflictos de clave. | `decisiones.md`, `dominio/03`, Playbook §1.1, §3.3 | P3, P4, P14 |
| **A05** | **CRÍTICO** | Preprocesamiento / P13 | `src/pipeline.py` aplica `StandardScaler` a colas pesadas, cíclicas (`sin/cos`) y ordinales; omite indicadores de imputación en `recent_delay_*` (25,9 % NA) y cielo; agrupa códigos WMO raros (`weather_code`) destruyendo señal de tormentas; genera matriz densa de 4,3 GB sin `drop="first"` ni probar `Frequency`/`TargetEncoder`; faltan `feature_manifest` y los 6 `final_checks`. | Playbook §3.2, §4.2, §4.3, §5.1–§5.3, S03, `dominio/04` | P13 |
| **A06** | **CRÍTICO** | Negocio / P3 / P9 | `load_iem()` no deduplica timestamps `valid` repetidos en IEM (donde coexiste una fila con medición y otra en `M` en el mismo minuto); `merge_asof` puede seleccionar la fila con `M`. | `dominio/04` (p. 382), Playbook §3.3 | P3, P9 |
| **A07** | **ALTO** | Calidad / P14 | Cotejo pendiente con `Playbook §1.4–1.5, §3.6, §5.2`: 6.ª dimensión mal nombrada (`Actualidad` vs `Puntualidad/SLA`), `Exactitud` confundida con validez, faltan cobertura por grupo y ratio de representatividad relativa (`0.0` en small/nonhub), `p14_scorecard.csv` sin columnas obligatorias, `W7` redondeado oculta casos, sin comprobación de idempotencia y `decision_log.csv` / `run_manifest.json` incompletos. | Playbook §1.4, §1.5, §3.6, §5.2, S01, S02 | P14 |
| **A08** | **ALTO** | Base / B2 / B5 / B6 / B8 | `B2` sin hacer (`package=false`, 16 `.py` + 1 notebook con `sys.path`, falta `tests/__init__.py`); bugs latentes en `sources.py` (`"K"+iata` rompe AK/HI/PR/GU y Open-Meteo corta en `DATA_END` perdiendo 2.235 vuelos de `2026-01`); `checks.py` no valida `curated`; dependencias muertas/prohibidas en `pyproject.toml`. | S15, `revision-tecnica-v2.md`, `PLAN.md` | B2, B5, B6, B8 |
| **A09** | **ALTO** | Preprocesamiento / P4–P7 / P12 | 4 vuelos operados con duración > 19,5 h (`W3`) entran en `test` sin cuarentena; bordes de `2024-02` (sin `2024-01`) y `2026-01`; `P12` no verifica los días frontera frente a los 32 vuelos > 48 h; auditorías P4–P7 hechas solo con 23 meses; muestra P4 sin firma humana; `Delay_Security` y empates de causa sin cerrar; `*_raw` y `rain_reconstructed` descartadas en los Parquet. | Playbook §0, §3.4, S04, `dominio/02` | P4, P5, P6, P7, P12 |
| **A10** | **MEDIO** | EDA / P11 | Faltan `02_eda_weather.ipynb` y `03_preprocessing.ipynb`; `01_eda_bts.ipynb` no aplica detectores IQR/MAD de outliers ni calcula representatividad relativa ni duplicados por `OriginAirportID`. | Playbook §2.2, §3.5, S01, S02 | P11, P13 |
| **A11** | **MEDIO** | Feature Engineering / P8–P10 | Alta colinealidad sin gestionar (`Distance`/`CRSElapsedTime` ρ=0,98; redundancias meteo); valores centinela artificiales (`ceiling_ft=30000`, `gust=sknt`) sin flags explícitos; `wxcodes` omite fenómenos severos (`SQ`, `FC`, `VA`); falta documentar supuestos de `p01i` y ventana P6. | Playbook §4.1, §4.6, `dominio/04`, `H16` | P6, P8, P9, P10 |
| **A12** | **MEDIO** | Base / Pruebas / E3 | `src/evaluation.py` vacío con contrato viejo (`AirTime`, `MAPE`, `Macro F1`); restos obsoletos y nombre confuso `LEAKAGE_COLUMNS` en `config.py`; `BTS_PRE_CUTOFF_COLUMNS` incluye `Flights` pero omite `OriginAirportID`; falta `.gitattributes` para ZIP (`E3`); falta test end-to-end de `build_month()` e idempotencia; `.git` roto por sync en Google Drive. | `revision-tecnica-v2.md`, Playbook §5.3, S15 | B1, B7, P2, E3 |

---

## 2. Hallazgos críticos (corregir antes de modelar)

### A01 · Filas en cuarentena dentro de los Parquet congelados y ausencia de artefacto de cuarentena

- **Dónde ocurre:** `src/dataset.py:96-119`, `src/freeze.py:173-176`, `src/quality.py:86-88`, `results/tables/p5_label_audit_by_month.csv`.
- **Qué está mal:**
  1. `separate_cancelled_operated()` retira cancelados y desviados, pero **no retira** los vuelos operados con `label_quarantine == True` (vuelos retrasados `>= 15` min sin minutos de causa, o vuelos operados con `ArrDelay` nulo).
  2. `results/tables/p5_label_audit_by_month.csv` confirma **17 vuelos operados en esa situación** en 23 meses (2 en `2024-07`, 2 en `2025-09` incluido 1 sin `ArrDelay`, 2 en `2025-10`, 11 en `2025-11`). Los que salen de los 20 hubs se escriben directamente dentro de `data/processed/splits/{desarrollo|test}_*.parquet` con `delay_label = NaN` y `cause_label = NaN` (y potencialmente `ArrDelay = NaN`).
  3. En `src/quality.py:86-88`, `W7` solo se ejecuta en `desarrollo` (no en `test`) y usa `round(no_cause, 5)`: con 1 o 2 vuelos entre ~300.000 (`0.0000033`), se redondea a **`0.0`**, ocultando su presencia.
  4. **Violación del Playbook (§0.1 y §3.4):** el Playbook exige que **[Cuarentena]** sea una salida explícita separada del **[Dataset limpio]** (*«Filas retiradas del consumo automático, con clave + motivo»*). Actualmente no se persiste ninguna tabla de cuarentena (`time_quarantine`, `label_quarantine`, duraciones imposibles) y `results/decision_log.csv` ni siquiera registra `sin_etiqueta_multiclase`.
  5. **Impacto inmediato en Fase 2/3:** si Alberto o Dylan pasan `load_fold()` directo a `fit(X, y)` sin filtrar manualmente `~df["label_quarantine"]`, scikit-learn/LightGBM fallará por `NaN` en `delay_label` o `ArrDelay`.
- **Cómo arreglarlo:**
  1. En `src/dataset.py:build_month()`, separar las filas con `label_quarantine == True` (motivos `missing_arr_delay` y `missing_delay_cause`) y las filas con `time_quarantine == True` (de `load_month`) hacia un DataFrame de cuarentena con `(clave, split, mes, quarantine_reason)` y guardar `data/processed/quarantine.parquet` (o `.csv`) desde `src/freeze.py`.
  2. Garantizar con aserción en `freeze.py` y `quality.py` (regla `CRITICAL`) que los Parquet de `splits/` tienen **0 nulos** en `ArrDelay`, `binary_delay` y `delay_label`.
  3. Añadir el conteo de filas aisladas por `label_quarantine` a `decision_log.csv` y reportar el conteo absoluto (no solo ratio redondeado a 5 decimales) en `W7`.

---

### A02 · Contradicción de población (20 hubs), `faa_size_origin` constante (= 3) y proxy ilegal/con fuga de `faa_size`

- **Dónde ocurre:** `config.py:300, 342-347`, `src/data/reference.py:44-48, 98-116`, `src/dataset.py:93`, `docs/PLAN.md §9 y §10.1`.
- **Qué está mal:**
  1. **Ruptura del criterio de equidad de negocio:** `decisiones.md` (*Grupos pequeños*) y `PLAN.md §9` fijan como criterio de éxito que *«los aeropuertos pequeños (FAA small hub y nonhub) no rinden peor que el resto»*. Pero `datos-v2` congela solo salidas desde los 20 `CORE_HUBS` (todos son `large`), dejando fuera **el 100 % de los aeropuertos `medium`, `small` y `nonhub` como origen** (316 aeropuertos, 35,1 % de los vuelos según `H14`). Además, `CORE_HUBS` ni siquiera son el Top-20 real de salidas (excluye LGA, DCA, SLC, BNA, que superan a FLL, MIA y PHL según `D5`).
  2. **Columna muerta en `X` (varianza cero):** dado que los 20 `CORE_HUBS` tienen `faa_size == "large"` (`3`), la variable `faa_size_origin` en `FEATURES_ALLOWED` (`config.py:300`) **vale `3.0` en el 100 % de los 6.980.095 vuelos congelados**. En `src/pipeline.py`, `StandardScaler` la convierte en una columna constante de ceros.
  3. **Proxy incorrecto frente a la ley 49 U.S.C. § 47102:** `dominio/05-clasificacion-faa-aeropuertos.md` demostró que la FAA clasifica por **embarques de pasajeros (*enplanements*)**, no por número de salidas de BTS (vuelos regionales pequeños inflan salidas sin igualar pasajeros), y ya documentó los Excel oficiales exactos de la FAA (`arp-cy2024-commercial-service-enplanements.xlsx` y `2025`, con `L=31, M=32, S=77, N=254, None=119` en 2024 vs `30/42/91/193` del proxy actual).
  4. **Fuga temporal sutil en cortes 1–4:** `src/data/reference.py:44-45` calcula `faa_size` con salidas de **`2024-02-01` a `2025-01-31`**, usando información futura (abr-2024 a ene-2025) dentro de una feature consumida por el entrenamiento de `corte_1` (feb–mar 2024), `corte_2` y `corte_3`. Como demuestra `dominio/05` (p. ej., `SBN` cambió de `N` en 2024 a `S` en 2025), la categoría cambia de año a año y la norma FAA usa siempre el **año natural anterior** (`CY 2023` para 2024).
- **Cómo arreglarlo:**
  1. **Decisión de alcance (cerrar `PLAN.md §10.1`):**
     - *Si se mantiene `datos-v2` (20 hubs):* declarar explícitamente en Fase 0 (`README.md`, `PLAN.md §9`, `data_contract.md`) que el alcance del modelo se acota a **salidas desde los 20 Core Hubs** (cumpliendo `S01` / `Playbook §1.4`: *"acotar y declarar el alcance del modelo"*), **retirar `faa_size_origin`** de `FEATURES_ALLOWED` (varianza 0) y reformular la evaluación de equidad (`I3`) sobre **`faa_size_dest`** (que sí contiene `nonhub`, `small`, `medium` y `large`), más comparativa entre los 20 hubs de origen, declarando como limitación la ausencia de aeropuertos pequeños en origen y comunidades EAS (`dominio/08`).
     - *Si se ejecuta `datos-v3`:* ampliar la captura de clima (p. ej. Top-50/60 destinos + muestra estratificada de aeropuertos `small`/`nonhub` o los 356 aeropuertos repartidos en 3–4 días de cuota Open-Meteo) y mantener `faa_size_origin`.
  2. **Fuente oficial FAA sin fuga:** descargar una vez los Excel oficiales de la FAA de **CY 2023** (vigente al inicio de 2024, cero fuga en cortes 1–4) —y opcionalmente CY 2024 para verificación— versionarlos en `data/reference/` con su SHA-256 en `data/manifest.csv`, y leer `Hub` (`L`/`M`/`S`/`N`/`None`) cruzando por `Locid` (verificando discrepancias `Locid` vs IATA de BTS como pide `dominio/05`).

---

### A03 · Viento a 250 hPa del mismo día (fuga temporal abierta en D4) y oportunidad desaprovechada con viento 10 m

- **Dónde ocurre:** `src/data/sources.py:56-59`, `config.py:358`, `src/feature_engineering.py:70-90, 422-423`, `README.md:37, 42, 343`, `results/experiment_log.md:15, 27`.
- **Qué está mal:**
  1. `OPEN_METEO_HOURLY` sigue descargando `wind_speed_250hPa` y `wind_direction_250hPa` **sin sufijo `_previous_day1`** (es decir, la corrida del mismo día = `_previous_day0`, **fuga temporal** según `dominio/04`).
  2. `dominio/04` (pp. 75–84 y 218–237) ya dejó claro el límite técnico de la fuente: `Previous Runs` **no soporta niveles de presión** (`Cannot initialize SurfacePressureAndHeightVariable`), y `Single Runs` solo archiva `ECMWF IFS` desde **marzo de 2024** (dejaría fuera febrero de 2024) y requiere descontar 4–6 h de latencia de publicación tras la inicialización (`&run=`).
  3. Aunque `join_forecast()` los excluye por defecto, `apply_all_features()` sigue teniendo un gancho activo para `wind_speed_250hPa`, `config.py` conserva `PRESSURE_LEVEL_HPA = 250`, y el `README.md` sigue prometiendo *jet stream / viento a 250 hPa / viento de cara*.
  4. Mientras tanto, el dataset **sí tiene** `wind_speed_10m_previous_day1_{origin,dest}` y `wind_direction_10m_previous_day1_{origin,dest}` (y `sknt`/`drct` en METAR), que son 100 % libres de fuga, pero `add_headwind_component()` no se usa con ellos (para pista/viento en superficie relativo al rumbo).
- **Cómo arreglarlo:**
  1. **Cerrar formalmente `D4` en `docs/DECISIONES.md`:** descartar el viento a 250 hPa por indisponibilidad histórica sin fuga en febrero de 2024 y complejidad de `Single Runs`; retirarlo de `OPEN_METEO_HOURLY` (para `datos-v3`), de `config.py` (`PRESSURE_LEVEL_HPA`) y del `README.md` / `experiment_log.md`.
  2. Si se desea aprovechar `add_headwind_component()` (ya testeada en `tests/test_p8_forecast.py`), evaluar como hipótesis explícita (`Playbook §4.6`) proyectar el viento pronosticado a 10 m (`wind_speed_10m_previous_day1`, `wind_direction_10m_previous_day1`) sobre `flight_bearing`, o retirar `add_headwind_component()` si no aporta.

---

### A04 · Clave de negocio incumplida (`OriginAirportID` ausente) y control de unicidad `C3` permisivo

- **Dónde ocurre:** `src/dataset.py:41-47`, `src/quality.py:26, 57`, `config.py:233-237`.
- **Qué está mal:**
  1. `decisiones.md` (*Clave de una fila de BTS*), `PLAN.md §9` y `data_contract.md §1` fijaron la clave oficial en **`(Reporting_Airline, Flight_Number_Reporting_Airline, FlightDate, OriginAirportID)`**, descartando expresamente `Origin` porque los códigos IATA cambian y se reutilizan entre años (BTS: *«Use this field for airport analysis across a range of years»*).
  2. Sin embargo, `src/dataset.py:41-47` **ni siquiera carga `OriginAirportID`** (ni `DestAirportID`) en `BTS_COLUMNS` ni los incluye en `KEY_COLUMNS` de los Parquet congelados. Tampoco están en `BTS_PRE_CUTOFF_COLUMNS` (`config.py:233-237`).
  3. Peor aún: `src/quality.py:26` evalúa la regla `CRITICAL` `C3` de unicidad sobre `["FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline", "Origin", "Dest", "CRSDep_utc"]`. Añadir `Dest` y `CRSDep_utc` a la clave **impide detectar duplicados con conflicto** (dos filas con la misma clave oficial pero distinta hora programada o distinto destino), violando `Playbook §1.1 y §3.3` (*«Misma clave, valores en conflicto → Política de conflicto + dedup_audit»*). Además, si en `C7` (`oof_probs.parquet`) se une por la clave del vuelo (`PLAN.md C7`), las claves de `splits/` y del contrato no coinciden.
- **Cómo arreglarlo:**
  1. Añadir `OriginAirportID` (y opcionalmente `DestAirportID`) a `BTS_COLUMNS`, `KEY_COLUMNS` (`src/dataset.py`) y `BTS_PRE_CUTOFF_COLUMNS` (`config.py`).
  2. Definir en `config.py` una constante única `FLIGHT_KEY = ["Reporting_Airline", "Flight_Number_Reporting_Airline", "FlightDate", "OriginAirportID"]` y usarla en `src/quality.py` (`C3`), en `auditorias/` y en `C7` (`oof_probs.parquet`).
  3. En `src/quality.py`, comprobar **dos niveles** como estipula `Playbook §3.3`: (a) duplicados exactos (todas las columnas iguales) y (b) duplicados por `FLIGHT_KEY` (conflictos de clave). Si hubiera repeticiones legítimas (p. ej. mismo número de vuelo saliendo dos veces el mismo día desde el mismo aeropuerto a distinta hora `CRSDepTime`), **medirlo en los 24 meses**, documentarlo en `DECISIONES.md` y entonces actualizar la clave oficial en `PLAN.md §9` y `data_contract.md` (no cambiarla en silencio solo en `quality.py`).

---

### A05 · Debilidades graves en `src/pipeline.py` (P13) frente al *Playbook* (`§§3.2, 4.2, 4.3, 5.1–5.3`) y negocio

- **Dónde ocurre:** `src/pipeline.py:49-124`.
- **Qué está mal:**
  1. **`StandardScaler` aplicado indiscriminadamente a 72 variables heterogéneas (`src/pipeline.py:63-64, 99`):**
     - **Colas pesadas y outliers severos:** `Playbook §4.2 y §5.1` advierten que `StandardScaler` es altamente sensible a extremos ($\mu$ y $\sigma$ colapsan) y debe reservarse a variables simétricas, usando **`RobustScaler`** (y evaluando **`log1p` / `Yeo-Johnson`**) en variables con colas largas. Aquí variables fuertemente asimétricas (`precipitation`, `rain`, `showers`, `snowfall`, `p01i`, `cape`, `wind_gusts_10m`, `recent_delay_median`, `metar_age_min`, `ceiling_ft` con tope 30.000, `Distance`) pasan por `StandardScaler`.
     - **Cíclicas ya normalizadas re-escaladas:** `hour_sin`, `hour_cos`, `dow_sin`, `dow_cos`, `month_sin`, `month_cos` caen en `groups["numerica"]` y son estandarizadas con media/desviación, rompiendo su proyección en el círculo unitario $[-1, 1]$.
     - **Ordinales mezcladas como continuas sin justificar equidistancia:** `sky_cover_metar_*` (`0..5`) y `faa_size_*` (`0..3`) entran en `numerica` y reciben `StandardScaler` sin discutir el supuesto de equidistancia que señala `Playbook §4.3` (y `faa_size_origin` es constante = 3, ver A02).
  2. **Imputación sin indicadores en variables con ausencias estructurales masivas (`src/pipeline.py:99, 114-116`):**
     - `recent_delay_median` y `recent_delay_rate` están vacías en el **25,91 %** de los vuelos (ausencia tipo **"No aplicable"** — primeras salidas de madrugada sin llegadas previas, `H7`). `SimpleImputer(strategy="median")` sin `add_indicator=True` imputa `-9 min` y `0.09` a esos vuelos: en modelos lineales (Regresión Logística, Ridge, Lasso), "no hubo llegadas en madrugada" queda codificado como "los aviones llegaron 9 min adelantados", sin un indicador booleano explícito `recent_delay_was_missing` (incumple `Playbook §3.2 y §5.1`).
     - `ceiling_ft_metar_*` y `sky_cover_metar_*` pueden ser `NaN` incluso cuando el METAR existe (51 reportes sin informe de cielo en origen según `H10`, además del 59 % en destino) y no tienen indicador `_was_missing`.
  3. **Agrupación ciega de `weather_code` por frecuencia destruye señal meteorológica crítica (`src/pipeline.py:57, 103`):**
     - `weather_code_previous_day1_{origin,dest}` pasa por `OneHotEncoder(min_frequency=0.001)`. Códigos WMO raros pero **de máximo impacto en retrasos** —como tormentas (`95, 96, 97, 99`), nieve intensa (`75, 86`) o lluvia helada (`66, 67`)— tienen frecuencias < 0,1 % y quedan colapsados en la misma columna `_infrequent_sklearn` que códigos inofensivos!
  4. **Sobrecoste de RAM (`sparse_output=False`) y multicolinealidad en modelos lineales (`src/pipeline.py:104`, `ESTADO.md:134`):**
     - Convertir ~300 destinos + aerolíneas + `weather_code` en matriz densa `float32` produce 309 columnas (~4,3 GB para 12 meses), provocando el bloqueo de memoria en 8 GB reportado en `ESTADO.md:134`, cuando usar `sparse_output=True` (para lineales y LightGBM) o `Frequency Encoding` / `TargetEncoder` con cross-fitting (`Playbook §4.3 y §5.1`) para `Dest` reduciría el consumo de RAM drásticamente.
     - Además, `OneHotEncoder` no ofrece `drop="first"` (categoría de referencia) para la Regresión Lineal de `R2` (`PLAN.md §11 R2`).
  5. **Inconsistencia silenciosa en `handle_unknown="infrequent_if_exist"`:** en columnas sin categorías por debajo de `0.001` en train (p. ej. `Origin`, cuyos 20 hubs superan todos el 1 %), `sklearn` no crea categoría `infrequent` y codifica un nivel no visto como **vector todo ceros**, contradiciendo `D14` (*«los que train no vio van a «otros»»*).
  6. **Faltan artefactos obligatorios de `Playbook §0.1, §5.2 y §5.3`:** no existen **`feature_manifest.json`** ni los **6 controles ejecutables `final_checks`** (`point_in_time_correct`, `fitted_on_train`, `aligned_schema`, `finite_matrix`, `no_forbidden_columns`, `unknown_categories_supported`).
- **Cómo arreglarlo:**
  1. Separar en `feature_groups()` las ramas correctamente:
     - `num_simetricas`: `SimpleImputer(strategy="median")` + `StandardScaler` (ej. temperaturas, presión `alti`/`pressure_msl`, humedad).
     - `num_colas_pesadas`: `SimpleImputer(strategy="median", add_indicator=True)` + `RobustScaler` (y experimentar `log1p` en no negativas como precipitación/cape/snowfall/p01i y `Yeo-Johnson` en `recent_delay_median` comparando en validación, `Playbook §4.2`).
     - `ciclicas_ya_proyectadas`: `hour_sin/cos`, `dow_sin/cos`, `month_sin/cos` → **passthrough** (sin re-escalar!).
     - `ordinales`: `sky_cover_metar_*`, `faa_size_dest` → `SimpleImputer(strategy="median", add_indicator=True)` (con nota de supuesto de equidistancia, o `OneHotEncoder` para modelos lineales).
     - `circular`: direcciones de viento → `_sin_cos` + imputar 0 (manteniendo `drct_metar_*_was_missing`).
     - `binaria`: indicadores 0/1 + `wx_*` + añadir indicador explícito `recent_delay_was_missing` (o `has_recent_flights`).
  2. **Agrupar `weather_code` por familias semánticas WMO** (`dominio/04` líneas 170–177) como transformación determinista en P8/P10: `clear_cloudy (0–3)`, `fog (45,48)`, `drizzle (51–57)`, `rain (61–67)`, `snow (71–77)`, `showers (80–82)`, `snow_showers (85–86)`, `thunderstorm (95–99)`, `missing`. Así ningún código de tormenta se pierde por baja frecuencia y se reducen columnas innecesarias.
  3. Soportar `sparse_output=True` (para lineales/LightGBM) y `drop_first=True` opcional para OLS (`LinearRegression`), y evaluar `TargetEncoder()` (con cross-fitting nativo de sklearn 1.7 dentro del `Pipeline`, `Playbook §5.1`) o `Frequency Encoding` para `Dest` en validación.
  4. Añadir `build_feature_manifest()` y `run_final_checks(X_train, X_val, feature_manifest, forbidden_cols)` en `src/pipeline.py`, guardando `results/feature_manifest.json` al ajustar `preprocessor.joblib` y fallando si cualquiera de los 6 controles es `False`.

---

### A06 · `load_iem()` no deduplica timestamps `valid` repetidos en IEM ASOS

- **Dónde ocurre:** `src/data/load.py:164-189`, `src/preprocessing.py:480-534, 565-586`.
- **Qué está mal:**
  - En `dominio/04-open-meteo-e-iem-asos.md` (línea 382), las pruebas reales sobre IEM demostraron que **`valid` no es única por estación**: *«`valid` no es única: 00:10 aparece dos veces, una con `tmpf` 67.00 y otra en `M`»* (por ejemplo, cuando coexisten un METAR rutinario y un SPECI o un reporte corregido en el mismo minuto).
  - `load_iem()` y `prepare_metar()` no deduplican `(station, metar_time)`. Cuando `join_metar()` ejecuta `pd.merge_asof(..., direction="backward")`, si hay dos filas con idéntico `metar_time`, toma la última según el orden del CSV, pudiendo escoger la fila llena de `M` (nulos) y descartar la medición válida.
- **Cómo arreglarlo:**
  1. En `prepare_metar()` (o `load_iem()`), auditar y deduplicar por `(station, metar_time)` con una política explícita y documentada (`Playbook §3.3`): conservar la fila con **mayor número de campos no nulos** (o coalescer valores no nulos entre duplicados del mismo minuto, prefiriendo el reporte más completo/SPECI), registrando el conteo en `attrs["metar_dedup_audit"]` y en `decision_log.csv`.
  2. Añadir una prueba unitaria en `tests/test_p9_metar.py` con dos reportes en el mismo minuto (uno completo y otro con `M`) verificando que se conserva el dato válido.

---

## 3. Hallazgos altos (calidad del Playbook, Base del repo y fronteras temporales)

### A07 · Cotejo de P14 (`src/quality.py` y `quality_report.md`) frente al *Playbook* (`§§1.4, 1.5, 3.6, 5.2`)

Tanto `src/quality.py:12-13` como `results/quality_report.md:7` dejan explícitamente pendiente cotejar las 8 dimensiones con el *Playbook §1.4*. Este es el resultado exacto del cotejo:

| # | Dimensión del Playbook §1.4 | Definición de clase | Estado actual en `src/quality.py` | Brecha / Qué corregir |
|---|---|---|---|---|
| 1 | **Completitud** | Valores presentes / esperados por columna, fila y segmento | Reporta solo máximo global fuera de destino (`recent_delay_rate` 25,91 %) y en destino (60,5 %). | Separar "no aplicable" (ventana vacía, destino fuera de hubs) de fallos de captura reales; reportar tabla por fuente y por mes. |
| 2 | **Unicidad** | Filas con clave repetida / totales (umbral 0 %) | Usa clave ampliada `(FlightDate, Airline, FlightNum, Origin, Dest, CRSDep_utc)`. | Usar `FLIGHT_KEY` oficial con `OriginAirportID` y distinguir duplicados exactos vs conflictos de clave (ver **A04**). |
| 3 | **Consistencia** | Reglas entre campos (`delivered >= shipped`) | Solo comprueba balance `operados + cancelados + desviados == vuelos_hub`. | Añadir consistencia entre campos de horario (`CRSArr_utc > CRSDep_utc`, `CRSElapsedTime > 0`, `|duracion_utc - CRSElapsedTime| <= tol`, vuelos > 19,5 h que hoy están mal puestos en Exactitud). |
| 4 | **Validez** | Cumplimiento de dominio, tipo, formato y rango | Reporta `cuarentena_hora` y recortes de `vsby`/`ceiling_ft` sin cuantificar cuántos recortes hubo por lote. | Cuantificar por lote los recortes/valores fuera de rango (`vsby > 10`, `skyl > 30000`, `CRSElapsedTime <= 0`, `ArrDelay` ausente en operados). |
| 5 | **Exactitud** | Contraste con la realidad mediante **referencia externa o auditoría manual** | **Confundida:** reporta los 4 vuelos > 19,5 h (eso es consistencia/validez). | Sustituir por evidencia externa real: (a) concordancia `CRSArr_utc − CRSDep_utc` vs `CRSElapsedTime` (99,993 %, `H6`), (b) auditoría manual firmada de `p4_utc_sample_20.csv` (20/20), y (c) contraste `rain` reconstruida vs observada (residuo 0,0000 mm, `H9`). |
| 6 | **Puntualidad** (*freshness*) | ¿Llega a tiempo para la decisión? Retraso frente a un SLA (por lote) | **Mal nombrada** como «Actualidad» y mezclada con *point-in-time*; sin SLA explícito. | Renombrar a **Puntualidad**, definir SLA operativo para `metar_age_min` (ej. P99 ≤ 120 min, actual 59 min) y documentar explícitamente la latencia real de publicación de BTS (~49–52 días según `dominio/01`) y de publicación de corridas Open-Meteo (4–6 h, `dominio/04`) para el ciclo de vida (`I6`). |
| 7 | **Cobertura** *(transversal ML)* | Observados / esperados **por grupo de población** | Solo mide cobertura de clima (99,97 % origen, 41 % destino). | Medir cobertura poblacional por grupos: 20/356 aeropuertos origen (5,6 % aeropuertos, 50,4 % vuelos), cobertura de aerolíneas reportantes (vs 14 CFR 234.2) y exclusión de aerolíneas *commuter* / comunidades EAS (`dominio/08`). |
| 8 | **Representatividad** *(transversal ML)* | Ratio `% en muestra / % en población` por grupo (`S01`) | Solo menciona el porcentaje total de hubs (50,4 %) y prevalencia mensual. | Calcular la tabla explícita de **representación relativa** por tamaño FAA (`large`: 100 % / 50,5 % ≈ **1,98**; `medium`: **0,0**; `small`: **0,0**; `nonhub`: **0,0** en origen) y por estación/mes. |

**Otras 4 brechas de P14 frente al Playbook:**
1. **Esquema del Scorecard (`results/tables/p14_scorecard.csv`):** el Playbook §1.5 exige `control, dimension, observed, operator, threshold, unit, severity, status, on_failure`. Hoy faltan `dimension`, `operator`, `threshold`, `unit` y `on_failure`.
2. **Idempotencia no verificada (`Playbook §0.1, §3.6, §5.2, §5.3`):** falta `assert_cleaning_idempotency()` con firma estable y el campo `"checks": {"idempotent": true}` en `quality_report.md` y `run_manifest.json`.
3. **`results/decision_log.csv` incompleto:** solo anota 4 filas de eliminación por mes; no usa el esquema del Playbook (`step, policy, affected_rows, result`) ni registra `reconstruct_rain` (148.680 h), `gust → sknt`, `ceiling_ft → 30000`, recorte `vsby`, `T → 0.0001`, `pronostico_anulado_tras_corte`, ni filas enviadas a cuarentena por `label_quarantine`.
4. **`results/run_manifest.json` incompleto:** faltan `contract_version` (p. ej. `"v2.0"`), el hash SHA-256 de `data/reference/airports.csv` y de OurAirports en `entradas`, y el resumen/referencia a `api_request_metadata` (`Playbook §1.3 y §5.2`).

---

### A08 · Base del repositorio (`B2`, `B5`, `B6`, `B8`) y alineación con Sesión 15

- **Dónde ocurre:** `pyproject.toml`, `src/**/*.py`, `tests/`, `src/data/sources.py`, `src/data/checks.py`, `notebooks/01_eda_bts.ipynb`.
- **Qué está mal:**
  1. **`B2` sigue pendiente (bloquea reproducibilidad de S15):**
     - `pyproject.toml:32` tiene `package = false` y no tiene `[build-system]`.
     - Hay **16 archivos `.py`** con `sys.path.append(...)` (9 en `src/data/` y 7 en `src/`) más `sys.path.insert` en `notebooks/01_eda_bts.ipynb` (más de los 11 reportados en `ESTADO.md`).
     - Falta `tests/__init__.py`: `python -m unittest` desde la raíz ejecuta **0 pruebas**.
  2. **Dos bugs en `src/data/sources.py` (`B6`):**
     - **Línea 126 (`iem_job`):** `"station": "K" + iata` funciona solo en los 48 estados contiguos (CONUS). Si se amplía a más aeropuertos (`datos-v3`), **falla en Alaska (`PANC`), Hawái (`PHNL`), Puerto Rico (`TJSJ`), Guam (`PGUM`) e Islas Vírgenes (`TIST`)**. La columna `icao` ya existe para los 356 aeropuertos en `data/reference/airports.csv` (`B3`) y debe usarse directamente.
     - **Línea 108 (`open_meteo_job`):** pide `"end_date": DATA_END` (`2026-01-31`). Como los vuelos nocturnos del 31-ene-2026 en EE. UU. despegan/aterrizan en la madrugada del `2026-02-01 UTC`, provoca que **2.235 vuelos de enero de 2026 queden sin pronóstico de origen** (`W1` en `quality_report.md`, 99,25 %). Basta pedir `end_date = DATA_END + 1 día` (igual que ya hace `iem_job` en línea 121).
  3. **`src/data/checks.py` incompleto (`B8`):** `check_complete()` solo verifica los 64 archivos de la capa `raw`, pero ignora los 24 Parquet de la capa `curated` ya registrados en `data/manifest.csv`.
  4. **Dependencias en `pyproject.toml` (`B5`, `S15`):**
     - `imbalanced-learn>=0.12` (para SMOTE, prohibido como técnica principal en `PLAN.md §14`), `openmeteo-requests>=1.2` (no usada en ningún archivo; `sources.py` usa `requests`) y `pytz>=2024.1` (no usada; `preprocessing.py` usa `zoneinfo` de Python 3.12) son dependencias muertas/inconsistentes.
     - El techo `scikit-learn<1.8` solo existe por `LogisticRegression(multi_class=...)` del notebook 04 antiguo (obsoleto según `PLAN.md C1`).
     - Conviene dejar explícito (en `DECISIONES.md` o `PLAN.md`) si el proyecto adopta **MLflow** (visto en `Sesión 15` y `Sesión 16`) o mantiene el registro ligero con `results/experiment_log.md` + `run_manifest.json` para no añadir complejidad innecesaria, y verificar `python -m pip check` tras limpiar dependencias (`S15 §6`).
- **Cómo arreglarlo:**
  1. Cerrar `B2`: añadir `[build-system]` (`setuptools` o `hatchling`) en `pyproject.toml`, eliminar `package = false`, declarar paquetes `src` y `config`, crear `tests/__init__.py`, borrar los 17 `sys.path.append/insert`, limpiar las 3 dependencias muertas de `pyproject.toml`, correr `uv lock` + `uv export --locked --format requirements-txt --no-hashes -o requirements.txt` y validar `python -m unittest` y `python -m pip check`.
  2. Corregir `sources.py` para leer `icao` desde `load_airports()` en `iem_job` y usar `DATA_END + 1 día` en `open_meteo_job` (aplicable a `datos-v3`).
  3. Extender `src/data/checks.py` con soporte `--capa raw|curated|todo`.

---

### A09 · Fronteras temporales, anomalías de BTS, auditorías de 23 meses y conservación de `*_raw`

- **Dónde ocurre:** `src/dataset.py`, `src/preprocessing.py`, `auditorias/audit_p4_p5.py`, `audit_p6.py`, `audit_p7.py`, `audit_p12.py`, `results/tables/p4_utc_sample_20.csv`.
- **Qué está mal:**
  1. **Vuelos con duración programada imposible (> 19,5 h) dentro del `test` congelado (`H9`, `W3`, `quality_report.md:66`):** 4 vuelos operados en `2025-03`, `2025-08`, `2025-11` y `2026-01` tienen errores de horario de BTS (en `2025-08` el margen del pronóstico bajó hasta `0.5 h` en `p8_forecast_join_by_month.csv`). Según `Playbook §3.4`, violan una regla entre campos (`CRSElapsedTime <= 0` o `CRSArr_utc − CRSDep_utc > 19,5 h` en vuelos domésticos) y deben ir a **cuarentena** antes de `P5–P7` (hoy entran en entrenamiento/evaluación y en P6/P7).
  2. **Bordes sin mes vecino (`W4` en `2024-02` y `2026-01`):** `2024-02` no tiene `on_time_2024_01.csv` (así que el 1-feb-2024 tiene P6 y P7 incompletos — ¡y BTS `2024-01` SÍ existe en TranStats; solo Open-Meteo faltaba antes del 25-ene-2024!). Usarlo solo como archivo auxiliar de borde para P6/P7 eliminaría el `NOTIFICAR` de `2024-02`.
  3. **Validación incompleta de la pausa de 1 día en `P12` (`results/p12_audit.md:21-24`):** `audit_p12.py` descubrió 32 vuelos en el año de desarrollo cuya etiqueta se conoce más allá de 48 h (hasta 67,1 h), pero no comprueba con aserción si alguno cae en los días frontera de los cortes (`2024-03-30`, `2024-06-29`, `2024-09-29`, `2024-12-30`, `2025-01-30`). Además, `split_fold()` corta por `FlightDate` local y no comprueba `max(actual_arr_utc en train) < min(T_corte_utc en val)`.
  4. **Auditorías P4, P5, P6 y P7 desfasadas (23 meses):** se generaron sin `on_time_2026_01.csv` (que ya está en `data/raw/bts/`). Las cifras de la memoria deben salir de los 24 meses completos.
  5. **Muestra de 20 vuelos de P4 sin revisión humana firmada:** `results/tables/p4_utc_sample_20.csv` tiene `revisado_por` vacío en las 20 filas (incumple el «hecho cuando» de `PLAN.md P4`).
  6. **Decisión pendiente sobre `Delay_Security` y empates de causa (`P5`, `H13`, `dominio/02`):** `Delay_Security` es solo el 0,2 % de los retrasos (1.921 vuelos en desarrollo, ~160/mes) y `H13` recomendó fusionarla con `Delay_Carrier`, pero los Parquet congelados siguen con 6 clases sin cerrar `§10.3`. Además, BTS permite causas múltiples prorrateadas (`14 CFR 234.4(j)`), pero no se ha medido en cuántos vuelos hay empate exacto entre dos causas ni el efecto del orden de desempate (`Carrier` primero).
  7. **Pérdida del patrón `*_raw` y de `rain_reconstructed` al congelar (`Playbook §0`):** `convert_crs_to_utc()` genera `CRSDep_raw` y `CRSArr_raw` y `reconstruct_rain()` genera `rain_reconstructed`, pero `src/dataset.py:106-107` descarta las tres antes de guardar los Parquet congelados.
- **Cómo arreglarlo:**
  1. Aislar en cuarentena los vuelos con `CRSElapsedTime <= 0` o `(CRSArr_utc - CRSDep_utc) > 19.5 h` (regla de consistencia `Playbook §3.4`).
  2. Re-ejecutar `audit_p4_p5`, `audit_p6`, `audit_p7` sobre los 24 meses y firmar manualmente `results/tables/p4_utc_sample_20.csv` (`revisado_por`).
  3. Añadir en `audit_p12.py` la verificación exacta sobre los 5 días frontera: `max(CRSArr_utc + ArrDelay en train) < min(T_corte_utc en eval)`; si algún vuelo la viola, subir `SPLIT_GAP_DAYS = 2` o documentar el caso exacto.
  4. Medir % de empates de causa en `audit_p4_p5.py` y cerrar formalmente `§10.3` (fusionar `Delay_Security` → `Delay_Carrier` o mantenerla declarando que no se aprende).
  5. Conservar `CRSDep_raw` / `CRSArr_raw` (y si procede `rain_reconstructed`) en los metadatos de los Parquet o documentar explícitamente en `D15` que su trazabilidad reside en los CSV crudos versionados con SHA-256.

---

## 4. Hallazgos medios (EDA, ingeniería de variables, pruebas e higiene técnica)

### A10 · Brechas en EDA (`P11`) y ausencia del cuaderno integrador (`03_preprocessing.ipynb`)

- **Dónde ocurre:** `notebooks/01_eda_bts.ipynb`, ausencia de `02_eda_weather.ipynb` y `03_preprocessing.ipynb`.
- **Qué está mal:**
  1. **No existe `notebooks/02_eda_weather.ipynb`** (Emilio): no hay análisis exploratorio visual ni numérico de Open-Meteo ni IEM (distribuciones, asimetrías, outliers de `cape`/`gust`/`alti`/`skyl1`, cobertura por estación y mes, coherencia entre pronóstico `_previous_day1` y METAR observado en origen, ni verificación del efecto de `T = 0.0001` en `p01i`). Ese diagnóstico es justamente el insumo que el *Playbook §0* (*Expectativa → Diagnóstico → Tratamiento*) exige antes de elegir `RobustScaler` vs `StandardScaler` o `log1p` en `P13`.
  2. **No existe `notebooks/03_preprocessing.ipynb`**: el «hecho cuando» de `P3` y `P13` exige un notebook ejecutable de principio a fin que recorra la preparación, ajuste `models/preprocessor.joblib` sobre el entrenamiento final y emita el `feature_manifest`.
  3. En `notebooks/01_eda_bts.ipynb`:
     - Falta aplicar los detectores de outliers del *Playbook §2.2 y §3.5* (**IQR** y **MAD / score modificado `|M_i| > 3.5`**) sobre `ArrDelay` (global y por grupo: mes/aerolínea/hub) para documentar la decisión de *conservar sin recortar* (`keep_and_flag`).
     - Falta comprobar duplicados sobre la clave oficial `OriginAirportID` y mostrar la tabla de **representatividad relativa** (`% muestra / % población`) por tamaño FAA.
- **Cómo arreglarlo:** Crear y ejecutar `02_eda_weather.ipynb` (solo sobre `EDA_START`–`EDA_END` con aserción anti-test, igual que `01_eda_bts.ipynb`) y `03_preprocessing.ipynb`, y completar las 2 celdas faltantes (IQR/MAD + representatividad relativa) en `01_eda_bts.ipynb`.

---

### A11 · Colinealidad, centinelas sintéticos y detalles de dominio en features (`P6–P10`)

- **Dónde ocurre:** `config.py:253-319`, `src/preprocessing.py:514-533`, `src/feature_engineering.py`.
- **Qué está mal:**
  1. **Colinealidad severa sin documentar ni controlar para modelos lineales:**
     - `Distance` y `CRSElapsedTime` tienen $\rho = 0,98$ (`H16`).
     - En Open-Meteo entran simultáneamente `temperature_2m` + `apparent_temperature` + `dew_point_2m` + `relative_humidity_2m`, `pressure_msl` + `surface_pressure`, y la identidad lineal exacta `precipitation = rain + showers + snowfall * 10/7` (`H1`!).
     - En origen coexisten las 17 variables de pronóstico `_previous_day1_origin` y las 25 de METAR observado `_metar_origin` (mismas magnitudes físicas).
     - En árboles/boosting es manejable, pero en **Regresión Lineal (`R2`)** y en la **interpretación de coeficientes (`I4`)** genera multicolinealidad exacta/extrema (coeficientes inestables e ininterpretables).
  2. **Centinelas sintéticos sin indicador dedicado en P9 (`D11`):**
     - `ceiling_ft = 30000` (cuando no hay capa BKN/OVC/VV, el 44,6 % de los reportes) y `gust = sknt` (cuando no hay racha) son valores convencionales que distorsionan modelos lineales (como admite la propia `D11`). Añadir `has_ceiling_metar_{side}` y `has_gust_metar_{side}` (o `gust_excess = gust - sknt`) evita la confusión y aporta una señal físicamente más limpia (`gust_excess >= 0` mide exactamente la intensidad de la ráfaga sobre el viento sostenido).
  3. **Fenómenos severos ausentes en `METAR_WX_GROUPS` (`config.py:267-273`):** `SQ` (turbonada/squall), `FC` (embudo/tornado) y `VA` (ceniza volcánica) no se capturan en ninguno de los 5 grupos `wx_*`. Además, `wx.str.contains("|".join(codes))` debería documentar su vocabulario exacto y añadir `SQ`/`FC` a un grupo de viento/tormenta o `wx_severe`.
  4. **Supuestos de dominio sin anotar en `DECISIONES.md`:**
     - En `P6` (`D8`), los vuelos cuya llegada programada fue **anterior a `T_corte − 2 h`** pero siguen sin aterrizar en `T_corte` quedan fuera de la ventana; conviene declararlo explícitamente como supuesto de diseño.
     - En `P9` (`D3`/`D11`), `p01i` de IEM es un **acumulado desde el último reinicio horario** (`dominio/04` líneas 332–342), no estrictamente una ventana móvil de 60 min; y `T = 0.0001` introduce una magnitud convencional que conviene acompañar de un análisis en `02_eda_weather.ipynb` o indicador de traza si afecta a modelos lineales.
- **Cómo arreglarlo:**
  1. Mantener el conjunto completo para modelos regularizados/árboles, y en `R2` (Regresión Lineal) o `src/pipeline.py` definir un subconjunto sin colinealidad exacta (eliminando `precipitation` si van sus componentes, `apparent_temperature`, `surface_pressure` y probando `CRSElapsedTime` vs `Distance` o la **velocidad programada / colchón `CRSElapsedTime / Distance`** como ratio interpretable del *Playbook §4.6*!).
  2. Reemplazar o complementar `gust` con `gust_excess_metar_{side} = gust - sknt` y añadir `has_ceiling_metar_{side}`.
  3. Incluir `SQ` (y `FC`) en `METAR_WX_GROUPS` y documentar los supuestos de `p01i` y de la ventana `P6` en `DECISIONES.md`.

---

### A12 · Deuda técnica en `config.py`, `src/evaluation.py`, pruebas, `.gitattributes` y git

- **Dónde ocurre:** `config.py`, `src/evaluation.py`, `src/data/load.py`, `tests/`, raíz del repositorio.
- **Qué está mal:**
  1. **`config.py` conserva restos del diseño antiguo:** `TARGET_MAE = 15`, `TARGET_MACRO_F1 = 0.55`, `PRESSURE_LEVEL_HPA = 250`, comentarios de 2024 y `CancellationCode`, y `LEAKAGE_COLUMNS` que en realidad contiene **159 columnas crudas (incluidas las NO FUGA)** — un nombre engañoso que confunde a cualquier revisor.
  2. **`BTS_PRE_CUTOFF_COLUMNS` (`config.py:233-237`):** incluye `"Flights"` (siempre 1, irrelevante según `prediccion-columnas-bts.md`) y nombres redundantes de ciudad/estado, pero omite `"OriginAirportID"`, `"DestAirportID"` y `"Flight_Number_Reporting_Airline"`.
  3. **`load_bts(months=...)` (`src/data/load.py:100-105`):** filtrar por `months=[2]` devuelve febrero de 2024 **y** febrero de 2025 (mezclando desarrollo y test). Conviene emitir un `log.warning` o deprecar `months=` en favor de `start=`/`end=`.
  4. **`src/evaluation.py`:** sigue siendo un archivo de plantillas `NotImplementedError` diseñado para el problema descartado (`AirTime`, `MAPE`, `Macro F1`, `TARGET_MAE`).
  5. **Cobertura de pruebas (`B7`):**
     - `tests/test_features.py:55-61` no incluye las 50 variables de P9 en `test_allowlist_covers_what_the_code_produces()`.
     - No existe test unitario **end-to-end de `src.dataset.build_month()`** (encadenando P4–P10 + cuarentena sobre un lote sintético completo), ni test de **idempotencia** (`Playbook §5.3`), ni de los **6 `final_checks`**.
     - `PLAN.md P2` nombra `tests/test_leakage.py`, pero el archivo real se llama `tests/test_features.py`.
  6. **Falta `.gitattributes`** (exigido en `PLAN.md §8.2` y `E3`) para excluir `docs/PLAN.md`, `docs/ESTADO.md`, `docs/FASE1_PREPROCESAMIENTO.md` y esta auditoría del ZIP de entrega (`git archive`).
  7. **Docstrings con nombres de responsables** (`src/preprocessing.py`, `src/feature_engineering.py`, `src/evaluation.py`, `src/utils.py`): `revision-tecnica-v2.md §2` recomendó retirarlos porque la asignación vive en `PLAN.md`.
  8. **Estado de `.git` en el directorio local:** en la copia actual bajo `GoogleDrive/`, `.git` es un gitfile que no apunta a un repositorio válido (`fatal: gitfile does not point to a valid repository`), lo que impide comprobar commits/estado y rompe `_git_commit()` / `_git_dirty()` en `src/freeze.py` (que depende de `.git` para registrar el commit en `run_manifest.json` y habilitar `python -m src.data curate`). **Evitar trabajar con repositorios git activos dentro de carpetas sincronizadas por Google Drive** (clonar en una ruta local fuera de Google Drive).
- **Cómo arreglarlo:**
  1. Limpiar `config.py`: renombrar `LEAKAGE_COLUMNS` → `RAW_SCHEMA_INVENTORY`, crear `FORBIDDEN_COLUMNS` (solo las verdaderas columnas prohibidas para `final_checks`), eliminar `TARGET_MAE`, `TARGET_MACRO_F1`, `PRESSURE_LEVEL_HPA`, corregir comentarios y depurar `BTS_PRE_CUTOFF_COLUMNS`.
  2. Actualizar `src/evaluation.py` con las firmas definitivas acordadas en `PLAN.md` (`C1–C7`, `R1–R4`, `I1–I3`): AUC-PR, AUC-ROC, log-loss, Brier, calibración, RMSE, MedAE, error por tramos de `ArrDelay` y comparación pareada $\Delta_k$ por corte (sin `MAPE` ni `AirTime`).
  3. Añadir `tests/test_end_to_end_dataset.py` (test de `build_month`, cuarentena, idempotencia y `final_checks`), incluir P9 en `tests/test_features.py` y crear `.gitattributes`.
  4. Clonar/trabajar el repo fuera de Google Drive para que `git` y `src/freeze.py` operen sin corrupción de `.git`.

---

## 5. Actualizaciones necesarias en `PLAN.md` y otros documentos

El repositorio presenta **contradicciones graves entre documentos** que confundirían al profesor y a los propios miembros del equipo al arrancar las Fases 2 y 3. A continuación se detalla qué cambiar en cada archivo:

### 5.1 `docs/PLAN.md`

| Sección | Problema actual | Actualización recomendada |
|---|---|---|
| **§6.1 Flujo de Preprocesamiento** | Dice que el rombo `¿Cancelado?` es *«el único punto donde se pierden filas a propósito»*. | Actualizar el diagrama Mermaid y el texto para reflejar las 4 salidas reales: cuarentena horaria/duración (P4), filtro de población/hubs tras P6–P7 (D5), cancelados + desviados (P5) y cuarentena de etiquetas (P5), más la exportación a `quarantine.parquet`. |
| **§8.2 Estructura objetivo** | No incluye `src/dataset.py`, `src/quality.py`, `src/freeze.py`, `src/pipeline.py`, `data/processed/quarantine.parquet` ni `results/feature_manifest.json`. Nombra `tests/test_leakage.py` en lugar de `tests/test_features.py`. | Sincronizar el árbol con la arquitectura real implementada en Fase 1 y añadir `feature_manifest.json`, `quarantine.parquet` y `src/train.py` (si se sigue S15). |
| **§9 Fase 0 · Formulación** | El criterio de equidad exige evaluar aeropuertos *small* y *nonhub* en origen (imposible con 20 hubs de `datos-v2`) y el «hecho cuando» dice que la ficha está en `README.md` y `data_contract.md` (no está en `README.md`). | Alinear el criterio de equidad con la decisión final de §10.1 (en `datos-v2`: equidad por `faa_size_dest` + entre hubs de origen + limitación declarada; en `datos-v3`: origen + destino) y copiar la ficha a `README.md`. |
| **§10.1, §10.3, §10.4, §10.5 Decisiones abiertas** | §10.3 aún describe *«Versión actual: ocho clases con Cancel_*»* (ya son 6 en `config.py`); §10.4 aún menciona `TARGET_MACRO_F1` como versión actual; §10.1 (20 hubs vs todos), §10.3 (`Delay_Security`) y §10.5 (`C7` Opción 1 vs 2) siguen sin cerrar. | Actualizar el estado real de §10.3 y §10.4, y **cerrar explícitamente** §10.1, §10.3 (`Security` → `Carrier` o mantener) y §10.5 antes de iniciar C1/C7/R1. |
| **§11 P13 y P14** | P13 no exige `RobustScaler` para colas, `weather_code` semántico, `feature_manifest` ni los 6 `final_checks`; P14 no especifica las 9 columnas del Scorecard, el test de idempotencia ni la tabla de representatividad relativa (`S01`). | Incorporar esos requisitos del *Playbook §§1.4, 1.5, 3.6, 4.2, 4.3, 5.2, 5.3* en el «Qué» y el «Hecho cuando» de P13 y P14. |
| **§11 I7 / B5 / §14 Fuera del temario** | No refleja la **Sesión 15** (proyecto reproducible ejecutable desde terminal, `pip check`, decisión sobre MLflow de S15/S16). | Añadir referencia a `[S15]` en B2/B5/I7 y una nota sobre MLflow (adoptarlo o justificar por qué el tracking ligero con `run_manifest.json` + `experiment_log.md` basta). |
| **§11 E3 (`.gitattributes`)** | Solo menciona excluir `PLAN.md` y `ESTADO.md`. | Incluir también `docs/FASE1_PREPROCESAMIENTO.md` y `docs/AUDITORIA_BASE_Y_PREPROCESAMIENTO.md` (y decidir si `docs/DECISIONES.md` entra como anexo o queda fuera). |

### 5.2 `README.md` (desfase más grave del repositorio)

- **Subtítulo (línea 3), Equipo (línea 23), Arquitectura (líneas 36–46), Cuadernos (línea 248) y Tareas predictivas (líneas 355–385):** eliminar TODAS las referencias a **`AirTime` ("tiempo en el aire")**, **`MAE ≤ 15 min`**, **8 clases con `Cancel_*`**, **`Macro F1 ≥ 0,55`**, **`matrícula` (`Tail_Number`)** y **`viento a 250 hPa` / `viento de cara`**. Sustituir por `ArrDelay` (RMSE + MedAE), 6 clases operadas (o 5 si se fusiona Security) con AUC-PR + ROC + log-loss, y ventana de retrasos recientes (`P6`).
- **Añadir la ficha de Fase 0 · Formulación** (`PLAN.md §9`).
- **Corregir contradicciones internas:** quitar la frase *«Hasta que exista `03_preprocessing`, nada las encadena todavía»* (línea 266), actualizar el árbol de estructura (`notebooks/` ya tiene `01_eda_bts.ipynb`; `tests/` tiene 19 archivos, no `test_data_feature_engineering.py`), actualizar el recuento de filas en §Datos (6.980.095 operados de `H18`), y actualizar el límite de `scikit-learn<1.8` una vez se limpie `multi_class`.

### 5.3 `data/data_contract.md`

- Actualizar **§1 Identidad:** añadir `version: 2.0`, `estado: activo`, corregir periodo a `2024-02-01 a 2026-01-31` (24 meses), y verificar coherencia de la clave con `src/dataset.py`.
- Actualizar **§3 Esquema:** BTS hasta `on_time_2026_01.csv`; retirar 250 hPa tras cerrar `D4`; añadir la tabla oficial de la FAA / OurAirports con su procedencia, licencia y SHA-256; registrar términos y límites reales de cada fuente (`dominio/04`: Open-Meteo CC BY 4.0 / 10k req/día; IEM 1 req/s, sin QC; BTS dominio público).
- Actualizar **§4 Calidad:** reemplazar *«26 archivos»* por **88 filas en `data/manifest.csv` (64 raw + 24 curated)**; incorporar la tabla oficial de controles `CRITICAL`/`WARNING` con umbrales y acciones `on_failure` (`Playbook §1.5–1.6`); incluir `T = 0.0001` y quitar la frase obsoleta *«sujetas a cuarentena hasta P4»*.
- Retirar o actualizar la sección `## Cierre P1` del 27-nov-2026 (hoy contradice `ESTADO.md`).

### 5.4 `docs/ESTADO.md`

- Corregir contradicción interna: dice **193 pruebas** en línea 7 y **195 pruebas** en línea 15 (verificar el número exacto al ejecutar `unittest`).
- Corregir el conteo de `sys.path.append` en `B2`: son **16 `.py` + 1 notebook**, no 11 `.py`.
- Corregir el estado de **`P2`**: está marcado `● Hecho`, pero según la leyenda (`●` = ya en `main`) y la línea 5 (todo sigue en `camilo_branch`), debe figurar en `◐` hasta fusionar `B9`.
- Actualizar el hallazgo de `P4, P5`: `on_time_2026_01.csv` **ya está en `data/raw/bts/`**; solo falta re-ejecutar las auditorías P4–P7 sobre los 24 meses.
- Añadir a la tabla de **Hallazgos abiertos** los nuevos hallazgos críticos de esta auditoría (`A01`–`A07`).

### 5.5 `docs/FASE1_PREPROCESAMIENTO.md`

- Corregir errores fácticos:
  - Línea 27: cambiar *«diciembre de 2025»* por **enero de 2026**.
  - Línea 31: cambiar *«26 entradas»* por **88 entradas (64 raw + 24 curated)**.
  - **Línea 84 (error grave):** dice que `load_iem()` normaliza `T` *«como datos ausentes»* — corregir a **`0.0001` (`D3`)**, que es lo que realmente hace `src/data/load.py`.
  - Línea 442: actualizar el estado de congelación (ya ejecutada limpiamente el `2026-12-02` en commit `5599bdf`, aunque requerirá recongelación tras corregir `A01`, `A02`, `A04`, `A06` y `A09`).

### 5.6 `results/experiment_log.md`

- Reescribir las tablas superiores (líneas 6–43): eliminar `8 clases`, `SMOTE`, `is_unbalance=True`, `AirTime`, `MAE ≤ 15 min`, `Macro F1 ≥ 0.55`, `val sep-oct 2024` y `test nov-dic 2024`. Sustituir por las tablas reales del `PLAN.md`:
  - **Clasificación (6 o 5 clases):** columnas por corte (`corte_1`..`corte_4`) de `AUC-PR` (binaria), `AUC-ROC`, `Log-loss`, `Brier`, `AUC-PR macro (causas)` y tiempo de entrenamiento.
  - **Regresión (`ArrDelay` con signo):** columnas por corte de `RMSE` (principal), `MedAE` (secundaria), `MAE` y `R²` descriptivos, más versión `con` y `sin` `oof_probs` ($\Delta_k$ por corte).
- Actualizar la línea 62 (*«Congelación pendiente de `datos-v3`»*) al estado real.

### 5.7 `docs/DECISIONES.md`

Añadir nuevas entradas numeradas (`D16` en adelante) para cerrar formalmente:
- **D16:** Cierre de `D4` (retirada definitiva de 250 hPa y decisión sobre viento en superficie 10 m).
- **D17:** Cierre de `§10.1` (alcance de población: 20 hubs en `datos-v2` con limitación declarada y `faa_size_origin` fuera de `X`, o plan de `datos-v3`) y adopción de la tabla oficial FAA de embarques CY 2023.
- **D18:** Cierre de `§10.3` (`Delay_Security`: fusión con `Delay_Carrier` o mantenimiento documentado) y auditoría de empates de causa.
- **D19:** Política de cuarentena exportada (`quarantine.parquet`) incluyendo `label_quarantine` y duraciones imposibles (`> 19,5 h`), y política de deduplicación de `valid` en IEM.
- **D20:** Revisión de `P13` (`RobustScaler` para colas, passthrough para cíclicas, agrupación semántica WMO de `weather_code`, `sparse_output`, indicador de ventana vacía P6, `feature_manifest` y 6 `final_checks`).
- **D21:** Cierre de `§10.5` (Opción 1 vs Opción 2 para `oof_probs.parquet` en `C7`).

---

## 6. Hoja de ruta priorizada para dejar los datos 100 % listos para modelado

### Oleada 1 · Bloqueantes inmediatos (antes de entrenar ningún modelo en C o R)

1. **Sanear entorno git y cerrar `B2` + `B5`:** trabajar el repo fuera de Google Drive; configurar `[build-system]` en `pyproject.toml`, quitar `package = false`, crear `tests/__init__.py`, eliminar los 17 `sys.path.append/insert`, limpiar dependencias muertas (`imbalanced-learn`, `openmeteo-requests`, `pytz`), regenerar `uv.lock` y `requirements.txt`, y confirmar `python -m unittest` y `python -m pip check`.
2. **Cerrar decisiones abiertas (`D16`–`D19`, `D21`):** 250 hPa (`D4`), población 20 hubs vs `datos-v3` (`§10.1`), `Delay_Security` (`§10.3`) y estrategia `C7` (`§10.5`).
3. **Corregir bugs de datos y fuga sutil (`A01`, `A02`, `A04`, `A06`, `A09`):**
   - Incorporar `OriginAirportID` en `BTS_COLUMNS`, `KEY_COLUMNS` y `FLIGHT_KEY`; validar unicidad real.
   - Deduplicar `(station, metar_time)` en `prepare_metar()` priorizando reportes completos.
   - Sustituir el proxy de `faa_size` por la tabla oficial FAA CY 2023 y retirar `faa_size_origin` de `X` si la población sigue siendo 20 hubs.
   - Extraer `label_quarantine`, `time_quarantine` y duraciones imposibles (`> 19,5 h` o `CRSElapsedTime <= 0`) a `data/processed/quarantine.parquet`, garantizando **0 nulos** en todos los targets de `splits/*.parquet`.
   - Comprobar con aserción en `audit_p12.py` que ningún vuelo de los días frontera (`30-mar`, `29-jun`, `29-sep`, `30-dic`, `30-ene`) aterriza después del inicio de evaluación.
4. **Rehacer `src/pipeline.py` (`A05`):** separar ramas (`num_simetricas` con `StandardScaler`, `num_colas_pesadas` con `RobustScaler` + `add_indicator=True`, `ciclicas` en passthrough, `ordinales` explícitas), agrupar `weather_code` por familias semánticas WMO, añadir indicador de ventana P6 vacía y `has_ceiling`/`gust_excess`, habilitar `sparse_output=True`, e implementar `feature_manifest.json` + los **6 `final_checks`** del *Playbook §5.3*.

### Oleada 2 · Cierre académico del Playbook, auditorías y documentación (antes de recongelar y fusionar `B9`)

5. **Alinear `src/quality.py` y `src/freeze.py` con el Playbook (`A07`):** corregir las 8 dimensiones (`Puntualidad`, `Exactitud` externa, `Cobertura` por grupo, `Representatividad relativa`), completar las 9 columnas del Scorecard, quitar el redondeo que oculta `W7`, enriquecer `decision_log.csv` y `run_manifest.json` (`contract_version`, hash de `airports.csv`/FAA), y añadir comprobación y test de **idempotencia** (`Playbook §3.6 y §5.3`).
6. **Completar auditorías y notebooks de Fase 1 (`A09`, `A10`, `A12`):**
   - Re-ejecutar `audit_p4_p5`, `audit_p6`, `audit_p7` sobre los **24 meses completos** y firmar `results/tables/p4_utc_sample_20.csv`.
   - Crear y ejecutar `notebooks/02_eda_weather.ipynb` y `notebooks/03_preprocessing.ipynb` (que genera/valida `models/preprocessor.joblib` y `results/feature_manifest.json`), y añadir IQR/MAD + representatividad a `01_eda_bts.ipynb`.
   - Añadir test end-to-end de `build_month()`, actualizar `config.py` y `src/evaluation.py`, y crear `.gitattributes`.
7. **Recongelar `splits/` y actualizar toda la documentación (`§5`):** ejecutar `python -m src.freeze` sobre commit limpio, actualizar `README.md`, `data/data_contract.md`, `docs/PLAN.md`, `docs/ESTADO.md`, `docs/FASE1_PREPROCESAMIENTO.md`, `docs/DECISIONES.md` y `results/experiment_log.md`, publicar la capa `curated` actualizada (`python -m src.data curate`) y fusionar ramas (`B9`).

### Oleada 3 · Mejora opcional de cobertura (`datos-v3`, solo si hay margen de calendario)

8. **Ampliación de cobertura climática (`datos-v3`):** corregir `sources.py` (`icao` desde `airports.csv` en `iem_job` y `DATA_END + 1 día` en `open_meteo_job`), bajar `on_time_2024_01.csv` como mes auxiliar de borde P6/P7, retirar `250hPa` de `OPEN_METEO_HOURLY` y ampliar la captura a más aeropuertos (p. ej. Top-50/60 + muestra estratificada de `small`/`nonhub` o los 356 aeropuertos) para habilitar el análisis de equidad completo en origen y reducir el 59 % de destinos sin clima.
