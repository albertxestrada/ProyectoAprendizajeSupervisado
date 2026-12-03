# Plan de acción v2 · Anticipando el caos aéreo

Proyecto de Aprendizaje Automático (520291, MUCSI · Universidad de Deusto).  
**Versión 2 (2026-12-02):** sustituye y actualiza `docs/PLAN.md` incorporando todos los hallazgos de [AUDITORIA_BASE_Y_PREPROCESAMIENTO.md](AUDITORIA_BASE_Y_PREPROCESAMIENTO.md), el entendimiento del dominio de aviación (`entendimiento-aviacion`: `decisiones.md`, `dominio/01–09`) y el temario completo de clase (*Playbook de Preprocesamiento §§0–5*, `S01–S16`).

> **Separación de documentos:** este plan fija *qué* hacer, *por qué*, *en qué orden* y *cuándo está terminado*. El progreso vivo tarea por tarea vive solo en [ESTADO.md](ESTADO.md); las decisiones cerradas y hallazgos medidos, en [DECISIONES.md](DECISIONES.md); el detalle de las brechas corregidas por esta v2, en [AUDITORIA_BASE_Y_PREPROCESAMIENTO.md](AUDITORIA_BASE_Y_PREPROCESAMIENTO.md); y la base normativa y de dominio del negocio, en [ENTENDIMIENTO_NEGOCIO.md](ENTENDIMIENTO_NEGOCIO.md).

---

## Índice

1. [Qué cambia en el Plan v2](#1-qué-cambia-en-el-plan-v2)
2. [Principios inviolables](#2-principios-inviolables)
3. [Mapa del sistema y flujo real](#3-mapa-del-sistema-y-flujo-real)
4. [Fase 0 · Formulación de negocio y criterios de éxito](#4-fase-0--formulación-de-negocio-y-criterios-de-éxito)
5. [Decisiones a cerrar antes de modelar](#5-decisiones-a-cerrar-antes-de-modelar)
6. [Quién hace qué y entregas entre fases](#6-quién-hace-qué-y-entregas-entre-fases)
7. [Siguientes pasos: hoja de ruta ejecutable](#7-siguientes-pasos-hoja-de-ruta-ejecutable)
8. [Detalle de tareas · Base y cierre de Preprocesamiento (Fases B y 1)](#8-detalle-de-tareas--base-y-cierre-de-preprocesamiento-fases-b-y-1)
9. [Detalle de tareas · Modelado: Clasificación y Regresión (Fases 2 y 3)](#9-detalle-de-tareas--modelado-clasificación-y-regresión-fases-2-y-3)
10. [Detalle de tareas · Integración, Evaluación Final y Entrega (Fases 4 y 5)](#10-detalle-de-tareas--integración-evaluación-final-y-entrega-fases-4-y-5)
11. [Estructura objetivo del repositorio](#11-estructura-objetivo-del-repositorio)
12. [Plan de sincronización documental](#12-plan-de-sincronización-documental)
13. [Prioridades si falta tiempo](#13-prioridades-si-falta-tiempo)
14. [Mapa de la rúbrica y técnicas fuera del temario](#14-mapa-de-la-rúbrica-y-técnicas-fuera-del-temario)
15. [Riesgos principales y mitigación](#15-riesgos-principales-y-mitigación)

---

## 1. Qué cambia en el Plan v2

| Eje | Qué tenía el Plan v1 / repo actual | Qué corrige el Plan v2 | Referencia |
|---|---|---|---|
| **Cuarentena y targets limpios** | `label_quarantine=True` (17 vuelos con `delay_label=NaN` o `ArrDelay=NaN`) y 4 vuelos con duración > 19,5 h entran en `splits/*.parquet`. No hay fichero de cuarentena. | Se exporta `data/processed/quarantine.parquet` (clave + motivo) y se exige con regla `CRITICAL` **0 nulos** en `ArrDelay`, `binary_delay` y `delay_label` dentro de `splits/`. | `[A01]`, `[A09]`, `[Playbook §0.1, §3.4]` |
| **Población, equidad y `faa_size`** | Fase 0 exige equidad en aeropuertos pequeños en origen, incompatible con 20 hubs; `faa_size_origin` es constante (= 3) en `X`; `faa_size` se calcula con salidas de todo el año de desarrollo (fuga en cortes 1–4). | Se sustituye el proxy de salidas por la **tabla oficial FAA de embarques CY 2023** (sin fuga). Si se congela `datos-v2` (20 hubs), se retira `faa_size_origin` de `X`, se acota el alcance en Fase 0 y la equidad se evalúa por `faa_size_dest` + entre hubs; si se hace `datos-v3`, se amplía a más aeropuertos. | `[A02]`, `[dominio/05]`, `[dominio/08]`, `[S01]` |
| **Clave de negocio y unicidad** | `OriginAirportID` no se carga ni entra en `splits/`; `C3` verifica unicidad con `(Origin, Dest, CRSDep_utc)`, ocultando conflictos. | Se incorpora `OriginAirportID` en `FLIGHT_KEY`, `BTS_COLUMNS` y `splits/`; `C3` audita duplicados exactos y conflictos de clave por separado. | `[A04]`, `[D Clave]`, `[Playbook §1.1, §3.3]` |
| **Clima: 250 hPa e IEM duplicados** | 250 hPa del mismo día (fuga) sigue en `sources.py` y `README.md`; `load_iem()` no deduplica timestamps `valid` repetidos (donde coexiste medición y `M`). | Se cierra `D4` retirando 250 hPa (opcional: probar viento 10 m `_previous_day1` proyectado sobre `flight_bearing`); `prepare_metar()` deduplica `(station, metar_time)` conservando el reporte más completo. | `[A03]`, `[A06]`, `[dominio/04]` |
| **Pipeline `P13` (`src/pipeline.py`)** | `StandardScaler` en 72 variables (colas pesadas, cíclicas `sin/cos` y ordinales); sin indicador para 25,9 % de ventanas P6 vacías; `min_frequency` colapsa códigos WMO de tormentas; matriz densa de 4,3 GB; sin `feature_manifest` ni `final_checks`. | Ramas separadas (`StandardScaler` solo en simétricas, `RobustScaler` + indicadores en colas pesadas, passthrough en cíclicas, ordinales explícitas), agrupación semántica WMO de `weather_code`, `sparse_output=True`, soporte `drop_first` para OLS, `results/feature_manifest.json` y los **6 `final_checks`**. | `[A05]`, `[A11]`, `[Playbook §§3.2, 4.2, 4.3, 5.1–5.3]` |
| **Calidad `P14` (`src/quality.py`)** | 8 dimensiones sin cotejar con el Playbook (`Actualidad`, `Exactitud` confundida con validez, sin ratio de representatividad); Scorecard sin 5 columnas obligatorias; `W7` redondeado oculta casos; sin test de idempotencia. | Alineación exacta con `Playbook §1.4–1.5`: **Puntualidad** (SLA), **Exactitud** (evidencia externa/muestra firmada), **Cobertura** por grupo, **Representatividad relativa** (`% muestra / % población`), Scorecard de 9 columnas, `decision_log.csv` completo, `run_manifest.json` con `contract_version` y hash de `airports.csv`/FAA, y test de **idempotencia**. | `[A07]`, `[Playbook §§1.4, 1.5, 3.6, 5.2, 5.3]` |
| **Ingeniería reproducible (`B2`, `S15–S16`)** | `B2` pendiente (16 `.py` con `sys.path`, sin `tests/__init__.py`); bugs en `sources.py` (`"K"+iata`, `end_date` Open-Meteo); `evaluation.py` vacío con contrato viejo; entrenamiento solo planteado en notebooks. | Cierre real de `B2` y `B5` (`pip check`, quitar dependencias muertas), arreglos en `sources.py` y `checks.py`, `src/evaluation.py` alineado con AUC-PR/RMSE/MedAE, scripts reproducibles desde terminal (`src/train.py`, `seleccion.json` con `prediccion_control`) y contrato estricto en `predict_flight()`. | `[A08]`, `[A12]`, `[S15]`, `[S16]` |
| **Sincronización documental** | `README.md`, `data_contract.md`, `experiment_log.md`, `FASE1_PREPROCESAMIENTO.md` y `ESTADO.md` tienen contradicciones graves (`AirTime`, 8 clases, `SMOTE`, `T` como NA, 26 archivos). | Plan explícito de actualización (§12) antes de fusionar a `main` (`B9`). | `[A12]`, `[Auditoría §5]` |

**Convenciones de citas:** `[S01]`–`[S16]` sesiones de clase · `[Playbook §x.y]` guía operativa de preprocesamiento · `[D ...]` decisión en `entendimiento-aviacion/decisiones.md` o `docs/DECISIONES.md` · `[dominio/NN]` investigación de dominio · `[A01]`–`[A12]` hallazgos de `AUDITORIA_BASE_Y_PREPROCESAMIENTO.md` · `[Enunciado]` requisitos oficiales.

---

## 2. Principios inviolables

Si una tarea, notebook o PR rompe cualquiera de estas siete reglas, **no se fusiona**:

1. **Nada posterior a `T_corte` (`T − 4 h`).** Toda variable de `X`, cruce y agregación debe existir estrictamente antes de `CRSDep_utc − 4 h` `[Playbook §1.2]`, `[D T_corte]`.
2. **Lista blanca estricta, nunca lista negra.** Solo entran en `X` las columnas declaradas en `FEATURES_ALLOWED` (`config.py`) con su disponibilidad documentada en `FEATURE_AVAILABILITY`, y verificadas por `no_forbidden_columns` `[Playbook §4.7, §5.3]`, `[S03]`.
3. **Expectativa → Diagnóstico → Tratamiento + Evidencia.** Nada se limpia, imputa o transforma "por receta": el contrato fija la expectativa, el EDA la diagnostica (solo en `desarrollo`) y cada decisión deja rastro en `decision_log.csv` y `DECISIONES.md` `[Playbook §0]`, `[S02]`.
4. **Todo lo aprendido de los datos se ajusta solo con train (de cada corte).** Imputación, escalado, frecuencias raras, codificación y selección de hiperparámetros viven dentro de un `Pipeline` reajustado en cada fold de `cv_splits()` `[Playbook §0, §4.7]`, `[S03]`, `[S04]`, `[S06]`.
5. **Cuarentena fuera del dataset limpio.** Ninguna fila con target nulo, horario inválido/imposible o clave conflictiva entra en los Parquet de modelado; se aísla en `quarantine.parquet` con clave y motivo `[Playbook §0.1, §3.4]`, `[A01]`.
6. **El regresor recibe probabilidades estrictamente fuera de pliegue y cronológicas.** Ningún vuelo recibe `predict_proba` de un clasificador que lo haya visto o que haya visto su futuro `[S11]`.
7. **El test (`2025-02` a `2026-01`) se abre una sola vez, al final.** Protegido por `load_fold("final", abrir_test=True)` cuando modelos, preprocesado y umbrales ya están fijados `[S04]`, `[S07]`.

---

## 3. Mapa del sistema y flujo real

### 3.1 Arquitectura completa (Base → Preprocesamiento → Modelado → Evaluación)

```mermaid
%%{init: {'theme':'neutral'}}%%
flowchart LR
    subgraph FUENTES["Fuentes verificadas (B8)"]
        BTS["BTS On-Time<br>2024-02 a 2026-01"]
        OM["Open-Meteo Previous Runs<br>pronóstico _previous_day1"]
        IEM["IEM ASOS/METAR<br>report_type 3 y 4"]
        REF["Referencia (B3)<br>OurAirports + FAA CY23"]
    end

    subgraph PRE["Fase 1 · Preprocesamiento limpio (P1–P14)"]
        LOAD["Carga unificada<br>src/data/load.py"]
        UTC["P4 · Horas UTC + T_corte<br>clave con OriginAirportID"]
        LAB["P5 · Etiquetas operadas<br>ArrDelay y causa dominante"]
        WIN["P6 y P7 · Ventana 2h<br>y congestión (hubs=None)"]
        FILTER["Aislamiento<br>hubs, cancelados, desviados,<br>cuarentena P4/P5/W3"]
        WX["P8 y P9 · Clima sin fuga<br>rain reconstruida + METAR dedup"]
        FE["P10 · Calendario, ruta<br>WMO semántico y FAA CY23"]
        FRZ["P14 · Calidad (8 dim, 9 cols)<br>idempotencia + splits + quarantine"]
    end

    subgraph PIPE["P13 · Pipeline y verificación"]
        CT["ColumnTransformer por tipo<br>Standard/Robust/Passthrough/Sparse"]
        FC["feature_manifest.json<br>+ 6 final_checks"]
    end

    subgraph CLS["Fase 2 · Clasificación (C1–C7)"]
        CM["Baselines + Candidatos<br>4 cortes · AUC-PR + Log-loss"]
        CAL["Calibración + 3 puntos PR<br>+ Causa macro OVR"]
        OOF["C7 · oof_probs.parquet<br>estrictamente OOF cronológico"]
    end

    subgraph REG["Fase 3 · Regresión (R1–R4)"]
        RM["Baselines + Candidatos<br>4 cortes · RMSE + MedAE + tramos"]
    end

    subgraph INT["Fase 4 · Integración y Uso (I1–I7)"]
        I1["I1 · Con vs Sin OOF<br>comparación pareada Δk"]
        TST["I2 · Reentreno 12 meses<br>Test único + seleccion.json"]
        ERR["I3–I4 · Errores por grupo<br>equidad e interpretación"]
        USE["I5 · predict_flight()<br>contrato estricto"]
    end

    BTS & OM & IEM & REF --> LOAD --> UTC --> LAB --> WIN --> FILTER --> WX --> FE --> FRZ
    FRZ --> CT --> FC
    FC --> CM --> CAL --> OOF --> I1
    FC --> RM --> I1
    I1 --> TST --> ERR --> USE
```

### 3.2 Flujo detallado de Preprocesamiento (`src/dataset.py` + `src/freeze.py` + `03_preprocessing.ipynb`)

A diferencia del Plan v1, aquí quedan visibles **todos** los puntos donde salen filas y el destino de cada salida (`splits/` vs `quarantine.parquet` vs `decision_log.csv`):

```mermaid
%%{init: {'theme':'neutral'}}%%
flowchart TD
    A["1 · Cargar BTS mes + bordes vecinos<br>hubs=None, drop_leakage=False, con OriginAirportID"]
    B["2 · P4 · Horas UTC + T_corte = CRSDep_utc − 4 h<br>conservar CRSDep_raw / CRSArr_raw"]
    Q1{"¿Cuarentena horaria<br>o duración imposible<br>(<=0 o >19.5 h)?"}
    C["3 · P5 · Etiquetas binaria, causa y ArrDelay<br>antes de filtrar columnas"]
    D["4 · P6 Ventana retrasos 2h + P7 Congestión horaria<br>sobre TODO el horario sin filtrar (cancelados incluidos)"]
    F1{"¿Origen fuera de población<br>(20 hubs en datos-v2)?"}
    F2{"¿Cancelado o desviado?"}
    Q2{"¿label_quarantine?<br>(sin ArrDelay o sin causa)"}
    E["5 · P8 Pronóstico (_previous_day1, rain reconstruida)<br>+ P9 METAR deduplicado (< T_corte)"]
    G["6 · P10 Calendario, ruta, WMO semántico,<br>FAA CY23, has_ceiling, gust_excess"]
    H["7 · Lista blanca FEATURES_ALLOWED<br>+ claves (FLIGHT_KEY) + targets limpios"]
    I["8 · P14 Scorecard 9 cols + 8 dimensiones Playbook<br>+ chequeo idempotencia"]
    J["9 · Congelar Parquet (desarrollo / test)<br>+ quarantine.parquet + decision_log + run_manifest"]
    K["10 · P12/P13 En cada corte (cv_splits):<br>ColumnTransformer + feature_manifest + 6 final_checks"]

    QUAR[("data/processed/quarantine.parquet<br>clave + motivo + mes")]
    LOG[("results/decision_log.csv<br>conteo de filas y política")]

    A --> B --> Q1
    Q1 -- sí --> QUAR
    Q1 -- no --> C --> D --> F1
    F1 -- sí --> LOG
    F1 -- no --> F2
    F2 -- sí --> LOG
    F2 -- no --> Q2
    Q2 -- sí --> QUAR
    Q2 -- no --> E --> G --> H --> I --> J --> K
```

### 3.3 Partición temporal (`P12`, `D13`)

Periodo total: `2024-02-01` a `2026-01-31` (24 meses). El año de **desarrollo** (`2024-02` a `2025-01`) contiene los 4 cortes expansivos y el reentrenamiento final; el año de **test** (`2025-02` a `2026-01`) queda bloqueado desde antes del EDA.

```mermaid
%%{init: {'theme':'neutral'}}%%
gantt
    title Partición cronológica con pausa verificada (P12 · S04)
    dateFormat YYYY-MM-DD
    axisFormat %b %y
    section Corte 1
    Entrena (feb–30 mar) :c1t, 2024-02-01, 2024-03-30
    Valida abr-2024      :active, c1v, 2024-04-01, 2024-04-30
    section Corte 2
    Entrena (feb–29 jun) :c2t, 2024-02-01, 2024-06-29
    Valida jul-2024      :active, c2v, 2024-07-01, 2024-07-31
    section Corte 3
    Entrena (feb–29 sep) :c3t, 2024-02-01, 2024-09-29
    Valida oct-2024      :active, c3v, 2024-10-01, 2024-10-31
    section Corte 4
    Entrena (feb–30 dic) :c4t, 2024-02-01, 2024-12-30
    Valida ene-2025      :active, c4v, 2025-01-01, 2025-01-31
    section Modelo final
    Entrena 12 meses     :ft, 2024-02-01, 2025-01-29
    Test único (12 meses):crit, te, 2025-02-01, 2026-01-31
```

> **Control añadido en v2 (`A09`):** `audit_p12.py` debe verificar explícitamente sobre los 5 días frontera (`30-mar`, `29-jun`, `29-sep`, `30-dic`, `30-ene`) que ningún vuelo de entrenamiento aterriza después del inicio (`T_corte_utc`) del mes de evaluación. Si algún vuelo de los 32 extremos (> 48 h) cae en un día frontera, se sube `SPLIT_GAP_DAYS` a `2` en `config.py`.

---

## 4. Fase 0 · Formulación de negocio y criterios de éxito

Esta ficha (`Playbook §1.1`) debe figurar de forma idéntica en `README.md`, `data/data_contract.md` y la sección 1 de la memoria (`E1`).

| Elemento | Definición oficial v2 | Fuente |
|---|---|---|
| **Decisión que apoya** | El pasajero decide, antes de salir hacia el aeropuerto, si reajusta su recogida, reprograma/protege su conexión o revisa qué compromisos de atención le corresponden según la causa. | `[D T_corte]`, `[dominio/06]`, `[dominio/09]` |
| **Usuario** | Pasajero de un vuelo nacional sin escala en EE. UU. | `[D Población]`, `[dominio/08]` |
| **Alcance de población** | **En `datos-v2` (operativo actual):** vuelos nacionales sin escala de aerolíneas reportantes (14 CFR 234.2) con **origen en los 20 Core Hubs** (50,4 % de vuelos nacionales); destinos en los 356 aeropuertos. **Limitación declarada:** excluye aeropuertos `medium`, `small` y `nonhub` como origen y aerolíneas *commuter* / comunidades EAS no reportantes (salvo ampliación a `datos-v3`). | `[D5]`, `[H14]`, `[dominio/08]`, `[A02]` |
| **Momento de corte (`T_corte`)** | `T − 4 h` respecto a `CRSDep_utc` (2 h recomendadas de llegada al aeropuerto + 2 h de margen para actuar). Supuesto provisional documentado. | `[D T_corte]`, `[dominio/07]` |
| **Unidad de observación** | Un vuelo nacional regular sin escala programado. | `[D Clave]`, `[14 CFR 234.2]` |
| **Clave oficial (`FLIGHT_KEY`)** | `Reporting_Airline`, `Flight_Number_Reporting_Airline`, `FlightDate`, `OriginAirportID` (confirmando en `audit_p4_p5` si existe algún doble vuelo diario que requiera añadir `CRSDepTime`). | `[D Clave]`, `[A04]` |
| **Tarea de clasificación** | (a) Probabilidad binaria de retraso `ArrDelay >= 15` (`P(retraso) = 1 − P(OnTime)`), y (b) causa dominante entre las causas operadas (`Carrier`, `Weather`, `NAS`, `LateAircraft` [+ `Security` según §5.2]). | `[Enunciado]`, `[dominio/02]` |
| **Tarea de regresión** | Minutos de retraso a la llegada con signo (`ArrDelay`): conserva los adelantos y permite calcular la hora estimada de llegada. | `[D Regresión]` |
| **Conexión jerárquica** | Las probabilidades fuera de pliegue del clasificador entran como features adicionales del regresor; se evalúa su aporte pareado corte a corte ($\Delta_k$). | `[Enunciado]`, `[S11]` |
| **Información prohibida** | Todo evento posterior a `T_corte`: tiempos reales (`DepTime`, `ArrTime`, `WheelsOff/On`), `AirTime`, `TaxiOut/In`, `ArrDelay*`, minutos por causa, `Cancelled`, `CancellationCode`, `Diverted`, `Tail_Number` (matrícula real operada) y clima posterior al corte (incluido 250 hPa del mismo día). | `[Playbook §1.2]`, `[dominio/02]`, `[A03]` |
| **Vuelos excluidos / cuarentena** | **Cancelados y desviados:** fuera de entrenamiento/evaluación (otro problema), pero **incluidos** en P6 y P7 antes de filtrarlos. **Cuarentena:** filas sin zona horaria, con duración imposible (`<= 0` o `> 19,5 h`) o sin etiqueta válida (`ArrDelay` o causa ausente) se exportan a `quarantine.parquet`. | `[D Cancelados]`, `[A01]`, `[A09]` |

### Criterios de éxito fijados antes de evaluar `[S04]`

1. **Clasificación (binaria):** superar en **AUC-PR** al `DummyClassifier(strategy="prior")` y a la regla simple (`recent_delay_median >= 15`) en los **4 cortes**, con log-loss inferior a la referencia de prevalencia y calibración comprobada (diagrama de fiabilidad + Brier).
2. **Clasificación (causas):** reportar AUC-PR uno-contra-el-resto por causa y su media **macro** + soporte real; declarar explícitamente cualquier clase con baja aprendibilidad.
3. **Regresión (`ArrDelay`):** superar en **RMSE** (métrica principal) a la media de train y en **MedAE** (secundaria) a la constante `0` en los **4 cortes**, reportando además desglose por tramos (`<0`, `0–15`, `15–60`, `60–180`, `>180` min).
4. **Integración jerárquica (`I1`):** cuantificar $\Delta_k = \text{métrica}_{\text{con OOF}} - \text{métrica}_{\text{sin OOF}}$ en los 4 cortes (tanto con las 6/5 probabilidades como con `P(retraso)` sola). El resultado es válido aunque $\Delta_k \approx 0$ si está bien analizado.
5. **Equidad por grupos (`I3`):** evaluar ROC (clasificación) y RMSE/MedAE (regresión) por `faa_size_dest` (`large`, `medium`, `small`, `nonhub`), por hub de origen, por aerolínea, por estación/mes y por franja horaria. Si se mantiene `datos-v2`, se declara explícitamente en limitaciones la cobertura `0,0` de `medium`/`small`/`nonhub` en origen (`[S01]`, `[A02]`).

---

## 5. Decisiones a cerrar antes de modelar

Estas **5 decisiones** deben cerrarse formalmente en `docs/DECISIONES.md` (`D16–D21`) al inicio de la **Oleada 1**. Cada una incluye la opción recomendada para no frenar el calendario:

| # | Decisión abierta | Opción recomendada (plan base) | Alternativa (si hay tiempo/acuerdo) | Impacto directo |
|---|---|---|---|---|
| **5.1** (`§10.1`, `D17`) | **Población: ¿`datos-v2` (20 hubs) o `datos-v3` (ampliada)?** | **Quedarse con `datos-v2` (20 hubs) para arrancar Fase 2 ya**, retirar `faa_size_origin` de `X` (varianza 0), acotar alcance en Fase 0 y evaluar equidad por `faa_size_dest`. | Ejecutar `datos-v3` (Top-50/60 + muestra `small`/`nonhub`, 3–4 días de cuota Open-Meteo, arreglando `"K"+iata` y `end_date + 1d` en `sources.py`). | Define si recongelamos hoy en 15 min o esperamos 3–4 días de captura. |
| **5.2** (`§10.3`, `D18`) | **Clase `Delay_Security` (0,2 % de retrasos, ~160/mes en `H13`)** | **Fusionar `Delay_Security` dentro de `Delay_Carrier`** (fusión de nivel raro `[S03]`, quedando **5 clases operadas**: `OnTime`, `Delay_Carrier`, `Delay_Weather`, `Delay_NAS`, `Delay_LateAircraft`) y documentarlo en `D18`. | Mantener 6 clases y aceptar en `C6` que `Delay_Security` tendrá soporte mínimo y rendimiento cercano a 0. | Cambia el número de columnas de `oof_probs.parquet` (5 vs 6) y la macro-media de `C6`. |
| **5.3** (`D4`, `D16`) | **Viento a 250 hPa (fuga del mismo día)** | **Retirarlo definitivamente** de `OPEN_METEO_HOURLY`, `config.py` y `README.md` (`dominio/04`: `Previous Runs` no tiene niveles de presión y `Single Runs` falta en feb-2024). Opcional: probar `headwind_10m` / `crosswind_10m` con viento en superficie `_previous_day1`. | Pedir 250 hPa a `Single Runs` (ECMWF IFS), perdiendo febrero 2024 y recalculando cortes. | Elimina el último rastro de fuga en la captura y en el README. |
| **5.4** (`§10.5`, `D21`) | **Cobertura de `oof_probs.parquet` en `C7`** | **Opción 2 (expansiva mensual desde abril-2024):** predecir cada mes `m` de `2024-04` a `2025-01` usando un clasificador entrenado con todos los meses anteriores a `m` menos 1 día de pausa (10 meses con OOF reales, ~3,0 M vuelos para entrenar `I1`, manteniendo evaluación estricta en los 4 cortes oficiales). | **Opción 1:** generar OOF solo en los 4 meses de validación (`abr`, `jul`, `oct`, `ene`), dejando muy pocos meses de entrenamiento para `I1` en los cortes tempranos. | Garantiza suficiente historial para entrenar el regresor jerárquico `I1` sin fuga. |
| **5.5** (`S15–S16`) | **Tracking de experimentos: ¿MLflow o registro ligero en Git?** | **Registro ligero estructurado** (`results/experiment_log.md` + `results/candidates/*.json` con `git_commit`, `datos_sha256`, métricas por corte y `prediccion_control`, inspirados en `S16`), sin levantar servidor SQLite/MLflow obligatorio para el profesor. | Añadir MLflow local (`tracking/mlflow.db`) siguiendo `S16` literalmente. | Menor fricción al evaluar el ZIP del profesor manteniendo 100 % de la trazabilidad de `S15–S16`. |

---

## 6. Quién hace qué y entregas entre fases

```mermaid
%%{init: {'theme':'neutral'}}%%
flowchart LR
    CA["Camilo<br>P4–P7, P10, P12–P13<br>01_eda_bts + 03_preprocessing"]
    EM1["Emilio<br>B1, P1, P8–P9, P14<br>02_eda_weather + contrato"]
    DY1["Dylan<br>B5, B7, R1–R4, I1<br>05_regression + comparativa I1"]
    AL["Alberto<br>B2, C1–C7, evaluation(cls)<br>04_classification + oof_probs"]
    SP[("Datos congelados v2<br>splits/ + quarantine.parquet<br>feature_manifest.json<br>preprocessor.joblib")]
    OP[("oof_probs.parquet<br>clave FLIGHT_KEY + probs")]
    EM2["Emilio<br>I2–I7, E1, E3<br>06, 07, predict_flight, memoria"]

    CA & EM1 & AL & DY1 --> SP
    SP --> AL --> OP --> DY1
    SP --> DY1
    AL & DY1 --> EM2
```

| Persona | Cierre de Base y Fase 1 (Oleadas 1–2) | Fases 2–5 (Modelado, Integración y Entrega) |
|---|---|---|
| **Camilo** | `A01` (cuarentena en `dataset.py`), `A02` (tabla FAA CY23 + `faa_size_origin`), `A04` (`OriginAirportID` en `FLIGHT_KEY`), `A05` (rediseño `src/pipeline.py` + `feature_manifest` + 6 `final_checks`), `A09` (auditorías 24 meses + frontera P12), `01_eda_bts` (IQR/MAD) y `03_preprocessing.ipynb`. | Apoyo en `I6` (ciclo de vida de datos) y sección de Datos/Diseño experimental en memoria (`E1`). |
| **Emilio** | `A03` (cierre `D4` 250 hPa), `A06` (dedup IEM), `A07` (cotejo Playbook en `src/quality.py`: 8 dim, Scorecard 9 cols, idempotencia, `decision_log`, `run_manifest`), `P1` (`data_contract.md` v2.0), `02_eda_weather.ipynb`, `B1`/`B9` (`.gitignore`, `.gitattributes`, fusión rama). | `I2` (test único), `I3` (errores y equidad por grupo en `07_error_analysis`), `I5` (`predict_flight()`), `I6`–`I7`, `E1` (coordinación memoria), `E3` (ZIP). |
| **Alberto** | `B2` (`pyproject.toml` paquete editable, `tests/__init__.py`, quitar 17 `sys.path`), `B9` (rebase limpio de `feature/clasificacion-alberto`), funciones de clasificación en `src/evaluation.py` (AUC-PR, ROC, log-loss, Brier, calibración). | `C1–C7` (`04_classification.ipynb`, `oof_probs.parquet` sin SMOTE ni `is_unbalance`), `I4` (interpretación clasificación), sección Clasificación en `E1`. |
| **Dylan** | `B5` (limpiar dependencias muertas en `pyproject.toml`, `uv lock`, `requirements.txt`, `pip check`), `B7` (tests end-to-end `build_month`, idempotencia y `final_checks`), limpieza de `config.py`, funciones de regresión en `src/evaluation.py` (RMSE, MedAE, tramos, $\Delta_k$). | `R1–R4` (`05_regression.ipynb`), `I1` (regresor con vs sin `oof_probs` en `06_hierarchical_pipeline.ipynb`), `I4` (interpretación regresión), sección Regresión + Integración en `E1`. |
| **Todos** | Revisión de PRs (ejecutando `python -m unittest`), firma humana de `p4_utc_sample_20.csv` y cierre de decisiones `D16–D21`. | `E2` (defensa: 10 diapositivas, 10 min, todos dominan todas las secciones). |

---

## 7. Siguientes pasos: hoja de ruta ejecutable

Orden estricto para pasar del estado actual al sistema entrenado, evaluado y listo para entregar:

### Oleada 1 · Bloqueantes de Base y Preprocesamiento (antes de entrenar ningún modelo)

1. **Sanear entorno git local y cerrar `B2` + `B5`:**
   - Trabajar los clones locales **fuera de carpetas sincronizadas por Google Drive** (evita corrupción del `.git` y garantiza `git_commit` válido en `run_manifest.json`).
   - Configurar `[build-system]` en `pyproject.toml`, quitar `package = false`, declarar `src` y `config`, crear `tests/__init__.py`, borrar los 17 `sys.path.append/insert`.
   - Limpiar dependencias muertas en `pyproject.toml` (`imbalanced-learn`, `openmeteo-requests`, `pytz`), regenerar `uv.lock` y `requirements.txt`, y verificar `python -m pip check` y `python -m unittest` desde la raíz.
2. **Cerrar decisiones `D16–D21`** (§5) en `docs/DECISIONES.md` y limpiar constantes obsoletas de `config.py` (`TARGET_MAE`, `TARGET_MACRO_F1`, `PRESSURE_LEVEL_HPA`, renombrar `LEAKAGE_COLUMNS` → `RAW_SCHEMA_INVENTORY` y crear `FORBIDDEN_COLUMNS` + `FLIGHT_KEY`).
3. **Corregir bugs críticos de datos (`A01`, `A02`, `A04`, `A06`, `A09`):**
   - `OriginAirportID` en `BTS_COLUMNS`, `KEY_COLUMNS` y `FLIGHT_KEY`; validar unicidad real (exactos vs conflictos).
   - Deduplicación determinista por `(station, metar_time)` en `prepare_metar()`.
   - Tabla oficial FAA CY 2023 en `data/reference/` (con SHA-256 en `manifest.csv`) para `faa_size`; retirar `faa_size_origin` de `FEATURES_ALLOWED` si seguimos con 20 hubs.
   - Exportar `time_quarantine`, `label_quarantine` y duraciones imposibles (`<= 0` o `> 19,5 h`) a `data/processed/quarantine.parquet` y exigir **0 nulos** en los targets de `splits/*.parquet`.
   - Añadir `has_ceiling_metar_{side}`, `gust_excess_metar_{side}`, `SQ`/`FC` en `METAR_WX_GROUPS` y agrupación semántica WMO de `weather_code`.
4. **Rehacer `src/pipeline.py` (`P13`, `A05`):**
   - Ramas diferenciadas: `num_simetricas` (`StandardScaler`), `num_colas_pesadas` (`RobustScaler` + `add_indicator=True`), `ciclicas` (passthrough), `ordinales`, `circular`, `binaria` (con `recent_delay_was_missing`), `categorica` (`sparse_output=True`, `drop_first` opcional para OLS).
   - Implementar `build_feature_manifest()` y `run_final_checks()` (los 6 controles del `Playbook §5.3`).

### Oleada 2 · Cierre académico del Playbook, recongelación y fusión a `main` (`B9`)

5. **Alinear `src/quality.py` y `src/freeze.py` con `Playbook §§1.4, 1.5, 3.6, 5.2` (`A07`):**
   - 8 dimensiones exactas (`Puntualidad` con SLA, `Exactitud` con evidencia externa, `Cobertura` por grupo, `Representatividad relativa` `% muestra / % población`).
   - Scorecard de 9 columnas (`control, dimension, observed, operator, threshold, unit, severity, status, on_failure`) y conteo entero en `W7`.
   - `decision_log.csv` con esquema `step, policy, affected_rows, result` cubriendo reconstrucciones, deduplicaciones y cuarentena.
   - `run_manifest.json` con `contract_version`, hash de `airports.csv`/FAA y `checks.idempotent = True`.
   - Añadir tests en `tests/test_end_to_end_dataset.py` (flujo `build_month`, cuarentena, idempotencia y 6 `final_checks`) y añadir `P9` a `tests/test_features.py`.
6. **Completar auditorías sobre 24 meses y notebooks de Fase 1 (`A09`, `A10`):**
   - Re-ejecutar `audit_p4_p5`, `audit_p6`, `audit_p7` y `audit_p12` (con aserción en los 5 días frontera) sobre los **24 meses completos**; firmar manualmente `results/tables/p4_utc_sample_20.csv`.
   - Añadir IQR/MAD y representatividad relativa a `01_eda_bts.ipynb`; crear y ejecutar `02_eda_weather.ipynb` y `03_preprocessing.ipynb` (dejando `models/preprocessor.joblib` y `results/feature_manifest.json`).
7. **Recongelar, sincronizar documentos y fusionar (`B9`):**
   - Implementar firmas definitivas de `src/evaluation.py` y crear `.gitattributes`.
   - Actualizar los 6 documentos desfasados (§12).
   - Hacer commit limpio, ejecutar `python -m src.freeze` + `python -m src.data curate`, subir capa `curated` a la Release, verificar con `python -m src.data check --capa todo`, y fusionar ramas en `main` (`B9`).

### Oleada 3 · Modelado paralelo (Clasificación y Regresión)

8. **Clasificación (`C1–C7`, Alberto) y Regresión (`R1–R4`, Dylan) en paralelo** sobre los Parquet congelados v2:
   - Mismos 4 cortes (`load_fold("corte_k")` / `cv_splits()`), mismo `build_pipeline()` reajustado en cada corte, sin tocar `test`.
   - Cada experimento deja fila en `results/experiment_log.md` (con los 4 cortes, media, desviación y tiempo) y JSON candidato en `results/candidates/` (`S16`).
   - Alberto entrega `data/processed/oof_probs.parquet` validado por `FLIGHT_KEY` y sin fuga temporal (`C7`).

### Oleada 4 · Integración, Test único, Análisis de Errores y Entrega

9. **Integración jerárquica (`I1`, Dylan + Emilio):** comparar el mejor regresor **sin OOF**, **con `P(retraso)`** y **con todas las probabilidades OOF** mediante diferencia pareada $\Delta_k$ en los 4 cortes (`06_hierarchical_pipeline.ipynb`).
10. **Selección final y Test único (`I2`, Emilio + Alberto + Dylan):** reentrenar clasificador y regresor elegidos sobre los 12 meses (`2024-02-01` → `2025-01-29`), fijar `results/seleccion.json` (con `git_commit`, `datos_sha256` y `prediccion_control`, `[S16]`), abrir `load_fold("final", abrir_test=True)` **una única vez** y registrar métricas finales.
11. **Análisis de errores, equidad, interpretación y uso (`I3–I7`):** `07_error_analysis.ipynb` (grupos FAA destino, hub origen, aerolínea, mes, hora + 10 peores errores a mano), interpretación (`I4`), función `predict_flight()` con validación estricta de contrato (`I5`, `[S16]`), ciclo de vida (`I6`) y prueba de reproducción limpia desde `README.md` (`I7`).
12. **Memoria, defensa y ZIP (`E1–E3`):** redactar memoria (16 págs. de contenido), diapositivas (10 slides / 10 min) y empaquetar con `git archive --format=zip -o entrega.zip main`.

*(Opcional si sobra margen antes de la Oleada 3: ejecutar captura `datos-v3` corrigiendo `"K"+iata` → `icao`, Open-Meteo `end_date + 1 día`, `on_time_2024_01.csv` como borde auxiliar y ampliación de aeropuertos).*

---

## 8. Detalle de tareas · Base y cierre de Preprocesamiento (Fases B y 1)

Solo se detallan aquí las tareas con cambios, correcciones o pendientes respecto al estado actual; las ya cerradas (`B8` base) se amplían en lo puntual.

### Fase B · Base del repositorio

| ID | Qué debe quedar hecho en v2 | Hecho cuando |
|---|---|---|
| **B1** | `.gitignore` unificado (de `main`/`camilo_branch`), añadir excepciones controladas para `results/tables/` de modelado y `results/candidates/*.json` (o `seleccion.json`), y crear **`.gitattributes`** (`export-ignore` para docs internos). | `git status` limpio tras tests y notebooks; `git archive` excluye docs de coordinación. |
| **B2** | `[build-system]` en `pyproject.toml` sin `package = false`; paquetes `src` y `config` instalables en editable (`uv sync` / `pip install -e .`); `tests/__init__.py`; **0 ocurrencias de `sys.path`** en `src/`, `tests/` y `notebooks/`. | `python -m unittest` desde la raíz descubre y pasa todas las pruebas; `01_eda_bts` importa `src` y `config` sin `sys.path`. |
| **B3** | `data/reference/airports.csv` integra **tabla oficial FAA CY 2023** (`arp-cy2023-commercial-service-enplanements.xlsx` versionado en `data/reference/` con SHA-256 en `manifest.csv`) en lugar del proxy por salidas de 2024 (`A02`). Verificar cruce `Locid` vs IATA de BTS. | `airports.csv` tiene `faa_size` oficial CY 2023 para los 356 aeropuertos y `manifest.csv` registra sus hashes. |
| **B4** | Limpieza de `config.py` (`A12`): añadir `FLIGHT_KEY`, `FORBIDDEN_COLUMNS`, renombrar `LEAKAGE_COLUMNS` → `RAW_SCHEMA_INVENTORY`, retirar `TARGET_MAE`, `TARGET_MACRO_F1`, `PRESSURE_LEVEL_HPA` y depurar `BTS_PRE_CUTOFF_COLUMNS` (quitar `Flights` y nombres de ciudad; añadir `OriginAirportID`, `DestAirportID`, `Flight_Number_Reporting_Airline`). | Cero constantes muertas en `config.py`; toda clave y lista blanca sale de una sola fuente. |
| **B5** | Retirar dependencias muertas (`imbalanced-learn`, `openmeteo-requests`, `pytz`) de `pyproject.toml`, revisar techo `scikit-learn<1.8` al quitar `multi_class`, regenerar `uv.lock` y `requirements.txt`, y ejecutar `python -m pip check` `[S15]`. | Un entorno nuevo (uv o pip) pasa `pip check`, `unittest` y `03_preprocessing`. |
| **B6** | Corregir `src/data/sources.py` (`A03`, `A08`): retirar 250 hPa de `OPEN_METEO_HOURLY` (`D4`), usar `icao` desde `load_airports()` en `iem_job` (no `"K"+iata`), y pedir `DATA_END + 1 día` en `open_meteo_job`. | Tests de `tests/data/test_sources.py` cubren aeropuertos de Alaska/Hawái/PR (`PANC`, `PHNL`, `TJSJ`) y fecha final `+1 día`. |
| **B7** | Añadir tests unitarios faltantes (`A06`, `A07`, `A12`): (a) deduplicación de `valid` en IEM, (b) `build_month()` end-to-end con cuarentena de `label_quarantine` y duraciones > 19,5 h, (c) idempotencia de limpieza, (d) 6 `final_checks`, (e) cobertura de P9 en `tests/test_features.py`. | `python -m unittest` pasa al 100 % sin datos reales y con cobertura de cada regla crítica. |
| **B8** | Extender `src/data/checks.py` para validar `--capa raw|curated|todo` y registrar `data/reference/` (FAA CY 2023 + OurAirports) en `manifest.csv`. | `python -m src.data check --capa todo` valida crudos, referencia y Parquet curados. |
| **B9** | Fusionar a `main` en orden: (1) rama de correcciones Base + Fase 1 v2, (2) rebase limpio de `feature/clasificacion-alberto` (solo `evaluation.py` actualizado y `04_classification` refactorizado), (3) cierre de `emilio_branch`. | `main` limpio, sin ramas divergentes, pasando `unittest`. |

### Fase 1 · Preprocesamiento (ajustes v2 sobre P1–P14)

| ID | Ajustes obligatorios en v2 | Hecho cuando |
|---|---|---|
| **P1** | Reescribir `data/data_contract.md` a **v2.0** (§12.3): periodo `2024-02` a `2026-01`, 88 entradas del manifiesto, tabla formal de controles `CRITICAL`/`WARNING` con umbrales y `on_failure`, ficha Fase 0, licencias/límites reales de las 4 fuentes (incl. FAA/OurAirports) y cierre coherente con `ESTADO.md`. | Contrato v2.0 sin contradicciones con `manifest.csv` ni `quality.py`. |
| **P2** | Ajustar `FEATURES_ALLOWED` según `D16–D20`: quitar `faa_size_origin` (si se mantiene 20 hubs), sustituir `weather_code_previous_day1_*` crudo por `weather_group_previous_day1_*` (WMO semántico), añadir `recent_delay_was_missing`, `has_ceiling_metar_*` y `gust_excess_metar_*` (y `headwind_10m`/`crosswind_10m` solo si se aprueba). Validar contra `FORBIDDEN_COLUMNS`. | `tests/test_features.py` cubre P6–P10 completos y `FEATURES_ALLOWED ∩ FORBIDDEN_COLUMNS == ∅`. |
| **P3** | Deprecar o advertir en `load_bts(months=...)` (mezcla años/test); asegurar deduplicación segura en `load_iem`/`prepare_metar` (`A06`). | Tests pasan y `03_preprocessing.ipynb` corre de principio a fin. |
| **P4** | Incluir `OriginAirportID` en `dataset.py`; aislar en cuarentena vuelos con `CRSElapsedTime <= 0` o `(CRSArr_utc − CRSDep_utc) > 19,5 h` (`A09`); re-ejecutar `audit_p4_p5` sobre **24 meses**; firmar `revisado_por` en las 20 filas de `p4_utc_sample_20.csv`. | 24 meses auditados, 0 vuelos imposibles en `splits/` y muestra firmada. |
| **P5** | Cerrar `Delay_Security` (`§5.2`, `D18`); medir % de empates entre causas múltiples en `audit_p4_p5`; **extraer `label_quarantine == True` fuera de `splits/`** hacia `quarantine.parquet` (`A01`). | 0 `NaN` en `ArrDelay`, `binary_delay` y `delay_label` en los 24 Parquet de `splits/`. |
| **P6–P7** | Re-ejecutar `audit_p6` y `audit_p7` sobre **24 meses**; documentar supuesto de vuelos retrasados previos a `T_corte − 2 h` en `D8`; añadir indicador `recent_delay_was_missing` para ventanas vacías (25,9 %). | Auditorías de 24 meses en `results/` y 0 fugas demostradas por test. |
| **P8** | Cerrar `D4` (sin 250 hPa); añadir agrupación semántica WMO de `weather_code` (`dominio/04`) en `preprocessing.py`; documentar `rain_reconstructed` en `decision_log.csv`. | 0 referencias activas a 250 hPa; 0 pronósticos tras el corte; WMO semántico probado. |
| **P9** | Deduplicar `(station, metar_time)` en `prepare_metar()` conservando reporte más completo (`A06`); añadir `has_ceiling_metar_*`, `gust_excess_metar_*` y `SQ`/`FC` en `METAR_WX_GROUPS`; documentar naturaleza acumulada de `p01i` (`dominio/04`). | Test de duplicado IEM pasa; `audit_p9` actualizada sobre 24 meses. |
| **P10** | Usar `faa_size` de FAA CY 2023 (`B3`); añadir opcionalmente ratio `scheduled_speed_mph = Distance / (CRSElapsedTime / 60)` (`Playbook §4.6`, con resguardo de denominador > 0) para mitigar colinealidad `Distance` vs `CRSElapsedTime` ($\rho=0,98$) en modelos lineales. | Sin nulos en rumbo ni `faa_size_dest`; variables documentadas en `FEATURE_AVAILABILITY`. |
| **P11** | Completar `01_eda_bts.ipynb` (detectores IQR y MAD sobre `ArrDelay`, unicidad por `OriginAirportID`, tabla de representatividad relativa FAA) y crear/ejecutar **`02_eda_weather.ipynb`** (perfilado de Open-Meteo e IEM, outliers, cobertura por estación/mes, trazas `T=0.0001`, colinealidad clima). Todo solo sobre `EDA_START`–`EDA_END` con aserción anti-test. | Ambos notebooks ejecutados con salidas y hallazgos en `DECISIONES.md`. |
| **P12** | Añadir a `audit_p12.py` verificación exacta de los 5 días frontera (`max(actual_arr_utc en train) < min(T_corte_utc en eval)`) y ajustar `SPLIT_GAP_DAYS` si algún vuelo de los 32 > 48 h cruza la frontera (`A09`). | Aserción de no-cruce aprobada en los 5 cortes y tabla lista para `E1`. |
| **P13** | Rediseñar `src/pipeline.py` (`A05`): ramas `num_simetricas` (`StandardScaler`), `num_colas_pesadas` (`RobustScaler` + `add_indicator=True`), `ciclicas` (passthrough), `ordinales`, `circular`, `binaria`, `categorica` (`sparse_output=True`, `drop_first` opcional, evaluar `TargetEncoder` con cross-fitting / `FrequencyEncoder` para `Dest`). Emitir **`results/feature_manifest.json`** y ejecutar los **6 `final_checks`** del `Playbook §5.3`. Ajustar y guardar `models/preprocessor.joblib` en `03_preprocessing.ipynb`. | Los 6 `final_checks` devuelven `True`; matriz en memoria < 1,5 GB (sparse) o manejable en 8 GB; `03_preprocessing.ipynb` ejecutado. |
| **P14** | Actualizar `src/quality.py` y `src/freeze.py` (`A01`, `A04`, `A07`): (1) 8 dimensiones alineadas al `Playbook §1.4` (`Puntualidad`, `Exactitud` externa, `Cobertura` por grupo, `Representatividad relativa`), (2) Scorecard de 9 columnas + `C6` (0 nulos en targets de `splits/`), (3) `quarantine.parquet`, (4) `decision_log.csv` con esquema `Playbook §5.2`, (5) `run_manifest.json` con `contract_version` y hash de `airports.csv`/FAA, (6) comprobación de **idempotencia** (`Playbook §5.3`). Recongelar los 24 meses sobre commit limpio. | 24 Parquet sin nulos en targets, `quarantine.parquet`, `quality_report.md`, `p14_scorecard.csv` (9 cols), `decision_log.csv`, `run_manifest.json` e `idempotent: true`. |

---

## 9. Detalle de tareas · Modelado: Clasificación y Regresión (Fases 2 y 3)

Todas las tareas de modelado consumen **exclusivamente** los Parquet congelados de `P14` vía `load_fold()` / `load_frozen()` + `cv_splits()`, nunca los CSV crudos. La lógica reutilizable (entrenamiento reproducible, evaluación y métricas) vive en `src/` (`src/evaluation.py`, `src/train.py` siguiendo `[S15]`), y los cuadernos (`04` y `05`) muestran resultados, gráficos y análisis.

### Fase 2 · Clasificación (`04_classification.ipynb` · Alberto)

**Diseño:** clasificador multiclase sobre las clases operadas (`5` si se fusiona `Security` con `Carrier`, o `6`). De sus probabilidades sale la binaria del pasajero: $P(\text{retraso}) = 1 - P(\text{OnTime})$. **Prohibido SMOTE y submuestreo** como estrategia principal (distorsionan las probabilidades calibradas que reciben el pasajero y el regresor `[PLAN §14]`); usar `class_weight="balanced"` (en LightGBM multiclase, nunca `is_unbalance`).

| ID | Qué hacer | Métricas / Evidencia | Hecho cuando |
|---|---|---|---|
| **C1 · Baselines** `[S05]` | 1. Implementar funciones de clasificación en `src/evaluation.py` (AUC-PR, AUC-ROC, log-loss, Brier, fiabilidad, AUC-PR OVR por causa + macro, matriz de confusión normalizada, sin `plt.show()` interno).<br>2. Evaluar 3 baselines en los 4 cortes: `DummyClassifier(strategy="prior")`, regla simple (`recent_delay_median >= 15`), y `LogisticRegression` multinomial (sin `multi_class=`, con `build_pipeline(scale=True, sparse=True)` y `class_weight="balanced"`). | Tabla por corte (`corte_1`..`corte_4`) de AUC-PR, ROC, Log-loss y Brier + prevalencia real de cada corte. | Los 3 baselines registrados en `results/experiment_log.md` con sus 4 cortes. |
| **C2 · Modelos candidatos** `[S08–S11]` | Evaluar sobre los mismos 4 cortes: Árbol de decisión (`S09`), Random Forest (`S10`), HistGradientBoosting / LightGBM (`S11`, con parada temprana interna cronológica `[S06]`). Opcionales (recortables): Naive Bayes / KNN (`S08`). Comparar también `OneHotEncoder(sparse)` vs `TargetEncoder(cross-fitting)` para `Dest` en validación. | Fila por candidato en `experiment_log.md`: AUC-PR por corte, media, desviación, log-loss y tiempo. | Al menos 3 familias distintas comparadas con el mismo protocolo sin fugas. |
| **C3 · Optimización de hiperparámetros** `[S07]` | Búsqueda aleatoria o *Successive Halving* con escala logarítmica para regularización y *learning rate*, usando `cv=cv_splits(...)`. Criterio: **AUC-PR binaria** (desempate: **log-loss**). Comparar los 2 mejores candidatos **corte a corte ($\Delta_k$)**, no solo en promedio. | Tabla de magnitud, estabilidad ($\Delta_k$) y coste de cómputo de los finalistas + JSON candidato en `results/candidates/`. | Ganador seleccionado con evidencia corte a corte sin tocar `test`. |
| **C4 · Diagnóstico de capacidad** `[S06]` | Medir brecha train vs validación por modelo y trazar curva de aprendizaje con fracciones crecientes de train (respetando orden temporal) para el mejor clasificador. | Figura de curva de aprendizaje + diagnóstico (sesgo vs varianza, ¿ayudaría `datos-v3`?). | Figura e interpretación en `04_classification.ipynb`. |
| **C5 · Calibración y puntos de operación** `[S04]` | Diagrama de fiabilidad, Brier y log-loss en los 4 meses de validación. Si está descalibrado (p. ej. por `class_weight="balanced"`), probar calibración isotónica/Platt sobre pliegues de validación (**fuera del temario: justificarla**) o entrenar variante sin pesos para comparar probabilidades calibradas. Mostrar 3 puntos de operación sobre curva PR (p. ej. precisión 0,50 / 0,60 / 0,70 con su recall) y comprobar que la tasa predicha acompaña a la prevalencia (20–30 %). | Curva PR con 3 puntos de operación + diagrama de fiabilidad antes/después. | Figuras guardadas en `results/figures/` y umbrales fijados antes del test. |
| **C6 · Evaluación por causa** `[S04]` | AUC-PR uno-contra-el-resto por causa y su media **macro**; matriz de confusión entre causas **solo en vuelos retrasados** con soporte real por clase. | Tabla por causa con soporte, AUC-PR, precisión y recall. | Clases fuertes y débiles declaradas explícitamente. |
| **C7 · Probabilidades fuera de pliegue (`oof_probs.parquet`)** `[S11]` | Generar probabilidades estrictamente cronológicas fuera de pliegue según `§5.4` (Opción 2 recomendada: cada mes `2024-04`..`2025-01` predicho por un clasificador entrenado con todo lo anterior menos `SPLIT_GAP_DAYS`). Guardar `data/processed/oof_probs.parquet` con `FLIGHT_KEY`, las probabilidades por clase + `p_delay`, y la columna `oof_fold`. | Aserción automatizada: 0 vuelos predichos con un modelo entrenado con su fecha o su futuro; unión estricta por `FLIGHT_KEY` (nunca por posición). | `oof_probs.parquet` generado, verificado y listo para `I1`. |

### Fase 3 · Regresión (`05_regression.ipynb` · Dylan)

**Diseño:** predecir `ArrDelay` en minutos con signo (`REGRESSION_TARGET`). Métrica principal: **RMSE** (penaliza errores graves que cuestan conexiones y dinero al pasajero `[D Métrica principal de la regresión]`). Métrica secundaria: **MedAE** (dónde cae el error típico sin dejarse dominar por la cola). `MAE` y `R²` solo como descriptivas; **prohibido MAPE** (`ArrDelay` es 0 o negativo en > 60 % de vuelos `[S04]`).

| ID | Qué hacer | Métricas / Evidencia | Hecho cuando |
|---|---|---|---|
| **R1 · Baselines** `[S05]` | 1. Implementar funciones de regresión en `src/evaluation.py` (`rmse`, `medae`, `mae`, `r2`, tabla por tramos de `ArrDelay`, comparación pareada $\Delta_k$, residuos).<br>2. Evaluar 4 baselines en los 4 cortes: constante `0`, mediana de train, media de train, y regla simple (`recent_delay_median` con respaldo 0). Verificar la predicción previa escrita en `decisiones.md`: `0` gana en MedAE y la media de train en RMSE. | Tabla de 4 baselines × 4 cortes (RMSE, MedAE, MAE, R²). | Baselines registrados en `experiment_log.md` y predicción previa contrastada. |
| **R2 · Modelos candidatos y colinealidad** `[S05, S06, S09–S11]` | Evaluar sobre los mismos 4 cortes: Regresión lineal (con `drop_first=True` y control de colinealidad `A11`), Ridge / Lasso / Elastic Net (`S06`, con escalado `RobustScaler`/`StandardScaler`), Árbol de regresión (`S09`), Random Forest (`S10`), HistGradientBoosting / LightGBM (`S11`, parada temprana cronológica). Opcional: comparar objetivo original vs `signo(y)·log1p(|y|)` volviendo a minutos para medir (marcar como fuera del temario `[PLAN §14]`). | Fila por modelo en `experiment_log.md` con RMSE y MedAE por corte, media, desviación y tiempo + búsqueda aleatoria/halving `[S07]`. | Candidatos comparados corte a corte ($\Delta_k$) y mejor regresor sin OOF fijado. |
| **R3 · Métricas por tramos y cola larga** `[S04]` | Evaluar RMSE y MedAE en 5 tramos de `ArrDelay` real: `adelantado (<0)`, `0–15`, `15–60`, `60–180` y `>180 min`. Analizar dónde aporta cada familia y cuánto domina el 1,38 % de vuelos > 3 h (`H15`). | Tabla de error por tramos para los mejores modelos en `05_regression.ipynb`. | Tabla guardada en `results/tables/` e interpretada. |
| **R4 · Residuos y diagnóstico de capacidad** `[S05, S06]` | Gráficos de residuos frente a predicción, frente a hora local del día, frente a mes y frente a `faa_size_dest`; brecha train vs validación; curva de aprendizaje del mejor regresor. | Figuras de residuos y curva de aprendizaje en `results/figures/`. | Cada patrón visible (sesgo en cola, heteroscedasticidad horaria) tiene interpretación escrita. |

---

## 10. Detalle de tareas · Integración, Evaluación Final y Entrega (Fases 4 y 5)

### Fase 4 · Integración, Evaluación y Operación (`06_hierarchical_pipeline.ipynb`, `07_error_analysis.ipynb`)

| ID | Responsable | Qué hacer | Hecho cuando |
|---|---|---|---|
| **I1 · Regresor con y sin probabilidades OOF** *(nunca se recorta)* | Dylan, Emilio | Entrenar el mismo regresor y misma búsqueda con 3 configuraciones sobre el mismo universo de filas (`2024-04`..`2025-01` con OOF de `C7`, unido por `FLIGHT_KEY`): (1) **Sin probabilidades**, (2) **Solo `P(retraso)`**, (3) **Todas las probabilidades por causa**. Medir diferencia pareada $\Delta_k$ en RMSE y MedAE en los 4 cortes `[S07]`. | Tabla de $\Delta_k$ por corte y conclusión defendible (aunque $\Delta_k \approx 0$). |
| **I2 · Selección final y Test único** `[S07, S15, S16]` | Emilio, Alberto, Dylan | 1. Elegir configuración ganadora (clasificador + regresor con o sin OOF) usando **solo** validación.<br>2. Extraer el flujo de entrenamiento reproducible a `src/train.py` (`python -m src.train`) `[S15]`.<br>3. Reentrenar clasificador y regresor finales con los 12 meses (`2024-02-01` → `2025-01-29`).<br>4. Generar `results/seleccion.json` con `git_commit`, `datos_sha256` (de `run_manifest.json`), métricas CV por corte, rutas de modelos y **`prediccion_control`** verificable al recargar (`np.isclose`, `[S16]`).<br>5. Abrir `load_fold("final", abrir_test=True)` **una sola vez**, generar probabilidades del test con el clasificador final y evaluar clasificación + regresión + tramos. | Resultado único de test en `results/experiment_log.md` + `results/seleccion.json` con verificación de recarga sin `fit`. |
| **I3 · Análisis de errores y equidad por grupos** `[D Grupos, S01]` | Emilio, Alberto, Dylan | Evaluar en `07_error_analysis.ipynb`: ROC y recall (al umbral de demo) en clasificación, y RMSE/MedAE en regresión, desglosados por **`faa_size_dest`** (`large`, `medium`, `small`, `nonhub`), hub de origen, aerolínea, estación/mes y hora del día. Inspeccionar manualmente los **10 peores errores** del test y clasificarlos (tormenta extrema, dato ausente, rotación previa, etc.). Declarar limitación de cobertura en origen (`A02`) y ausencia de umbral formal de brecha aceptable. | Tablas de grupo + análisis cualitativo de los 10 peores casos en `07_error_analysis.ipynb`. |
| **I4 · Interpretación** `[S05, S10]` | Alberto, Dylan, Emilio | Coeficientes estandarizados de Logística y Ridge/Lasso (`S05`, advirtiendo colinealidad `A11`); importancia por impureza/permutación en bosques/boosting (`S10`, declarando que no implica causalidad). SHAP solo si el equipo sabe defenderlo (fuera del temario). | Figuras e interpretación coherente con negocio (`LateAircraft`, hora, tormentas, congestión). |
| **I5 · Propuesta de uso (`predict_flight`)** `[S16]` | Emilio, Dylan | Implementar `predict_flight(flight_record)` (y opcionalmente endpoint FastAPI/Pydantic si sobra tiempo) con **contrato estricto** inspirado en `S16`: valida tipos, rechaza columnas prohibidas (`extra="forbid"`) y valores no finitos (`allow_inf_nan=False`), carga modelos guardados sin reentrenar comprobando `prediccion_control`, y devuelve JSON con `p_delay`, `top_cause`, `predicted_arr_delay_min`, `estimated_arrival_utc` y `model_commit`. Si el vuelo figura cancelado, devuelve aviso y predicción vacía `[D Cancelados]`. | Ejecutado sobre 3 vuelos reales del test (puntual, retrasado severo, destino `small`/`nonhub`) + test unitario del contrato. |
| **I6 · Ciclo de vida** `[Rúbrica 5 %]` | Emilio, Camilo | Sección de 1 página en la memoria: operación a `T − 4 h` (qué fuentes existen en vivo vs BTS que tarda **49–52 días** según `dominio/01`, qué fuente operativa sustituiría a BTS para P6 en producción según `dominio/07`), monitorización (deriva de variables, prevalencia real vs predicha, calibración mensual), reentrenamiento mensual con pausa real de publicación, disparadores de alerta y riesgos (cuotas Open-Meteo, cambios de códigos IATA, mala interpretación de probabilidades por el pasajero). | Sección redactada y revisada por Camilo y Emilio. |
| **I7 · Reproducibilidad integral** `[S15, Enunciado]` | Emilio, Todos | Semillas fijas, entorno limpio (`pyproject.toml` + `uv.lock` + `requirements.txt` + `pip check`), datos verificables (`manifest.csv` + Release `datos-v2`), `run_manifest.json` + `feature_manifest.json` + `seleccion.json`, todos los notebooks `01`–`07` ejecutados de arriba abajo con salidas guardadas, y prueba en carpeta limpia siguiendo `README.md`. | Otra persona del equipo reproduce en carpeta limpia desde `README.md` y obtiene las mismas métricas. |

### Fase 5 · Entrega (`E1–E3`)

| ID | Responsable | Qué hacer | Hecho cuando |
|---|---|---|---|
| **E1 · Memoria** | Emilio (coord.) + cada responsable su sección | 16 páginas de contenido (20 en total). Incluir: Ficha Fase 0, trazabilidad y 8 dimensiones del Playbook, cambio de objetivo (`AirTime` → `ArrDelay`) y descarte de `Cancel_*`, justificación en 1 frase de todo lo «fuera del temario», tabla de cortes `P12`, resultados por corte y test único, comparación $\Delta_k$ (`I1`), equidad y limitaciones (`A02`, `dominio/08`), uso y ciclo de vida. | `docs/memoria.pdf` revisada por los 4 integrantes. |
| **E2 · Defensa** | Todos | 10 diapositivas, 10 minutos: problema y `T_corte`; datos y prevención de fugas; calidad y pipeline; partición cronológica; clasificación y calibración; regresión y tramos; integración jerárquica ($\Delta_k$); errores por grupo y limitaciones; uso y ciclo de vida; conclusiones. Todos pueden defender cualquier diapositiva. | `docs/defensa.pdf` ensayada en tiempo. |
| **E3 · ZIP** | Emilio | Generar con `git archive --format=zip -o entrega.zip main` (sin `.venv`, `__pycache__`, crudos ni docs internos gracias a `.gitattributes`), adjuntando enlace a Release de datos y `data/manifest.csv`. | ZIP descomprimido y verificado en carpeta limpia. |

---

## 11. Estructura objetivo del repositorio

```text
ProyectoAprendizajeSupervisado/
├── .gitattributes                         B1/E3 · excluye docs de coordinación del ZIP
├── .gitignore                             B1 · crudos, parquet, modelos pesados, cachés
├── .python-version                        B5 · 3.12
├── pyproject.toml                         B2/B5 · paquete instalable (src + config) + deps limpias
├── uv.lock                                B5 · versiones exactas
├── requirements.txt                       B5 · exportado desde uv.lock
├── README.md                              Fase 0 + guía de reproducción actualizada
├── config.py                              B4 · FLIGHT_KEY, FEATURES_ALLOWED, FORBIDDEN_COLUMNS, fechas
├── data/
│   ├── data_contract.md                   P1 · v2.0 (6 bloques + umbrales Scorecard + licencias)
│   ├── manifest.csv                       B8 · SHA-256 de raw (64), reference y curated (24)
│   ├── reference/
│   │   ├── airports.csv                   B3 · 356 aeropuertos (OurAirports + FAA CY 2023)
│   │   └── faa_cy2023_enplanements.xlsx   B3 · fuente oficial FAA versionada
│   ├── raw/                               fuera de git (`python -m src.data mount`)
│   │   ├── bts/  iem/  open_meteo/
│   └── processed/                         fuera de git (`mount curated` o `python -m src.freeze`)
│       ├── splits/                        P14 · desarrollo_*.parquet y test_*.parquet (0 NaN en targets)
│       ├── quarantine.parquet             P14/A01 · filas aisladas con clave + motivo
│       └── oof_probs.parquet              C7 · probabilidades OOF por FLIGHT_KEY
├── notebooks/
│   ├── 01_eda_bts.ipynb                   P11 · EDA vuelos (solo desarrollo) + IQR/MAD + representatividad
│   ├── 02_eda_weather.ipynb               P11 · EDA clima Open-Meteo e IEM (solo desarrollo)
│   ├── 03_preprocessing.ipynb             P1–P14 · flujo completo, preprocessor.joblib y feature_manifest
│   ├── 04_classification.ipynb            C1–C7 · baselines, candidatos, calibración, causas, OOF
│   ├── 05_regression.ipynb                R1–R4 · baselines, candidatos, tramos, residuos
│   ├── 06_hierarchical_pipeline.ipynb     I1–I2 · con vs sin OOF (Δk) y test único
│   └── 07_error_analysis.ipynb            I3–I5 · equidad por grupos, top-10 errores, predict_flight
├── src/
│   ├── __init__.py
│   ├── data/                              B6/B8 · capture, mount, checks (--capa), curated, load, manifest, reference, sources, transfer
│   ├── preprocessing.py                   P4/P5/P8/P9/P12 · UTC, etiquetas, pronóstico+WMO, METAR dedup, splits
│   ├── feature_engineering.py             P6/P7/P10 · recent_delays, congestion, calendario, ruta, FAA
│   ├── dataset.py                         P14 · cadena mensual P4–P10 + separación de cuarentena + load_fold/load_frozen
│   ├── pipeline.py                        P13 · ColumnTransformer por tipo + feature_manifest + 6 final_checks
│   ├── quality.py                         P14 · Scorecard 9 cols + 8 dimensiones Playbook + idempotencia
│   ├── freeze.py                          P14 · CLI `python -m src.freeze`
│   ├── evaluation.py                      C1/R1/I1 · métricas clasificación, regresión, tramos, Δk, figuras
│   ├── train.py                           I2/S15 · entrenamiento reproducible desde terminal + seleccion.json
│   ├── predict.py                         I5/S16 · predict_flight() con validación estricta y prediccion_control
│   └── utils.py                           semillas, temporizador, sha256
├── auditorias/                            informes sobre los 24 meses reales (`python -m auditorias.audit_pX`)
├── models/                                pesados fuera de git (Release)
│   ├── preprocessor.joblib                P13 · ajustado en entrenamiento final
│   ├── classification/
│   └── regression/
├── results/
│   ├── experiment_log.md                  registro estructurado por corte (sin 8 clases/AirTime/SMOTE)
│   ├── decision_log.csv                   P14 · step, policy, affected_rows, result
│   ├── quality_report.md                  P14 · 8 dimensiones Playbook + idempotencia
│   ├── run_manifest.json                  P14 · commit, contract_version, SHA-256 entradas/salidas
│   ├── feature_manifest.json              P13 · horizonte, target, políticas, columnas entrada/salida, 6 final_checks
│   ├── seleccion.json                     I2/S16 · configuración ganadora, commit, datos_sha256, prediccion_control
│   ├── candidates/                        C3/R2 · resúmenes JSON de modelos candidatos
│   ├── figures/
│   └── tables/                            p4..p14 + tablas de modelado y equidad
├── tests/
│   ├── __init__.py                        B2 · descubrimiento automático con `python -m unittest`
│   ├── data/                              pruebas unitarias de src/data (incl. AK/HI/PR y --capa)
│   ├── test_features.py                   P2 · allowlist, FORBIDDEN_COLUMNS, P6–P10
│   ├── test_p3_preprocessing.py .. test_p14_quality.py
│   └── test_end_to_end_dataset.py         B7 · build_month, cuarentena, idempotencia, 6 final_checks, predict_flight
└── docs/
    ├── PLAN_v2.md                         este plan (fuera del ZIP vía .gitattributes)
    ├── ESTADO.md                          estado vivo (fuera del ZIP)
    ├── DECISIONES.md                      decisiones D1–D21 y hallazgos H1–H18+
    ├── ENTENDIMIENTO_NEGOCIO.md           base normativa y de dominio (BTS, DOT, FAA, Open-Meteo, IEM)
    ├── AUDITORIA_BASE_Y_PREPROCESAMIENTO.md (fuera del ZIP)
    ├── memoria.pdf                        E1
    └── defensa.pdf                        E2
```

---

## 12. Plan de sincronización documental

Antes de cerrar la Oleada 2 y fusionar `B9`, deben actualizarse estos **6 archivos** para eliminar contradicciones internas:

1. **`README.md`:** reemplazar todas las menciones a `AirTime`, `MAE ≤ 15`, 8 clases (`Cancel_*`), `Macro F1 ≥ 0.55`, `Tail_Number` y `250 hPa`; insertar la ficha de Fase 0 (§4); corregir el árbol de archivos, el estado de `03_preprocessing`/`freeze.py` y el recuento de vuelos.
2. **`data/data_contract.md`:** subir a **v2.0**, periodo hasta `2026-01-31`, 88 entradas del manifiesto, umbrales y acciones del Scorecard (`Playbook §1.5–1.6`), licencias reales de las 4 fuentes (incl. FAA CY 2023 y OurAirports) y eliminar la sección obsoleta `Cierre P1`.
3. **`docs/ESTADO.md`:** reconciliar el conteo de pruebas (193 vs 195), corregir `B2` (16 `.py` + 1 notebook), pasar `P2` a `◐` hasta fusionar en `main`, actualizar hallazgo de `on_time_2026_01.csv` y añadir el seguimiento de `A01–A12` (y enlazar a `PLAN_v2.md`).
4. **`docs/FASE1_PREPROCESAMIENTO.md`:** corregir `dic-2025` → `ene-2026`, `26 entradas` → `88 entradas`, **corregir el error de línea 84** (`T` en IEM vale `0,0001`, no ausente) y reflejar el rediseño de `P13` y `P14`.
5. **`results/experiment_log.md`:** sustituir las tablas obsoletas de 8 clases / SMOTE / `is_unbalance` / `AirTime` / sep–oct 2024 por las tablas reales de 4 cortes (`AUC-PR`, `ROC`, `Log-loss`, `Brier` para clasificación; `RMSE`, `MedAE`, tramos y $\Delta_k$ para regresión).
6. **`docs/DECISIONES.md`:** añadir `D16`–`D21` cerrando las decisiones de §5 y los nuevos hallazgos de 24 meses (`H19+`: empates de causas, verificación de días frontera P12, deduplicación IEM y resultados de `02_eda_weather`).

---

## 13. Prioridades si falta tiempo

Orden de recorte (de lo primero que se suelta a lo último):

1. Ampliación `datos-v3` (se queda `datos-v2` con limitación de 20 hubs explícitamente declarada en Fase 0 y memoria).
2. Modelos opcionales (`KNN`, `Naive Bayes`, `SVR`), `headwind_10m`, variante `signo·log1p` y API FastAPI (basta `predict_flight()` en Python + tests de contrato).
3. Búsqueda extensa de hiperparámetros en boosting (usar valores sólidos por defecto + parada temprana cronológica).
4. Recalibración isotónica/Platt si ya hay buena calibración natural (medir fiabilidad + Brier siempre).
5. **Nunca se recorta:**
   - Correcciones críticas de datos (`A01` cuarentena fuera de `splits/`, `A02` `faa_size_origin` + FAA CY23, `A04` `FLIGHT_KEY`, `A05` `pipeline.py` + `feature_manifest` + 6 `final_checks`, `A06` dedup IEM);
   - Cierre de `B2` (`unittest` limpio sin `sys.path`);
   - Cotejo de `P14` con el Playbook (8 dimensiones + Scorecard + idempotencia);
   - Comparación pareada $\Delta_k$ con y sin `oof_probs` (`I1`);
   - Test único (`I2`) y análisis de errores por grupos (`I3`).

---

## 14. Mapa de la rúbrica y técnicas fuera del temario

### 14.1 Rúbrica

| Criterio | Peso | Tareas v2 que lo sostienen |
|---|---|---|
| Alineación y utilidad | 8 % | Fase 0 (§4), `I5` (`predict_flight`), `E1` |
| Datos y preprocesamiento (incl. prevención de fugas) | 9 % | `P1–P14` + `A01–A09` + 6 `final_checks` + idempotencia |
| Soluciones predictivas: comparación, optimización y selección razonada | 9 % | `C1–C3`, `R1–R2`, `I1–I2` ($\Delta_k$ corte a corte) |
| Diseño experimental y evaluación | 9 % | `P12` (fronteras verificadas), `C4–C6`, `R3–R4`, `I3` (equidad) |
| Ingeniería, reproducibilidad y ciclo de vida | 5 % | `B1–B9`, `C7`, `src/train.py`, `seleccion.json`, `I6–I7`, `E3` (`S15–S16`) |
| Calidad de la memoria y entrega técnica | 5 % | `E1`, `E3`, sincronización documental (§12) |
| Defensa | 5 % | `E2` |

### 14.2 Técnicas fuera del temario (justificar en 1 frase si se usan)

| Técnica | Estado en v2 | Política |
|---|---|---|
| SMOTE / submuestreo | **Descartada** | No usar como principal: distorsiona las probabilidades calibradas; usar `class_weight="balanced"`. |
| Ventana de retrasos recientes (`P6`) | **Usada** | Adaptación causal (sin centrar) de Rebollo y Balakrishnan (ICRAT 2012) + UC Berkeley MIDS (2025); citar en `E1`. |
| Calibración isotónica / Platt (`C5`) | **Condicional** | Medir siempre calibración (`S04`); corregir solo si el diagrama de fiabilidad muestra sesgo severo y justificar la técnica. |
| `signo(y)·log1p(|y|)` (`R2`) | **Opcional** | `log1p` sí está en `S03`/`Playbook §4.2`; justificar la extensión con signo por adelantos negativos. |
| SHAP (`I4`) | **Opcional** | Bastan coeficientes (`S05`) e importancia (`S10`); usar SHAP solo si todos saben explicarlo en defensa. |
| MLflow / FastAPI (`S15–S16`) | **En temario (`S16`), opcional aquí** | Tomamos sus principios (CLI reproducible `src/train.py`, `seleccion.json` con `prediccion_control`, contrato estricto en `predict_flight()`); el servidor MLflow/FastAPI queda opcional para no complicar la evaluación del ZIP. |

---

## 15. Riesgos principales y mitigación

| Riesgo | Señal de alerta | Mitigación en v2 | Vigila |
|---|---|---|---|
| **Targets con `NaN` o vuelos imposibles al entrenar** | `ValueError` en `.fit()` o RMSE disparado por un vuelo de 23 h | Cuarentena exportada (`quarantine.parquet`) + regla `CRITICAL` de 0 nulos en targets (`A01`, `A09`). | Camilo / Emilio |
| **Fuga que sobrevive** | AUC-PR > 0,90 o caída drástica entre cortes | `FEATURES_ALLOWED`, `FORBIDDEN_COLUMNS`, 6 `final_checks` y verificación de los 5 días frontera en `audit_p12`. | Alberto / Camilo |
| **Explosión de RAM (> 8 GB) en entrenamiento** | OOM al cargar 12 meses transformados | `sparse_output=True` en `OneHotEncoder`, agrupación semántica WMO, evaluar `TargetEncoder` para `Dest` y, si aún excede, muestreo estratificado por mes (`§10.1`) documentado. | Camilo / Dylan |
| **Corrupción de `.git` por Google Drive** | `fatal: gitfile does not point to a valid repository` o `git_commit: null` | Mantener el clon de trabajo en ruta local fuera de Google Drive y usar GitHub como sincronización del equipo (`A12`). | Todos |
| **Probabilidades OOF sin aporte ($\Delta_k \approx 0$)** | Regresor con OOF empata al regresor sin OOF | Resultado científicamente válido: reportar $\Delta_k$, explicar redundancia con `P6`/clima y elegir por parsimonia (`Playbook §4.1`). | Dylan |
| **Desajuste entre `datos-v2` y criterio de equidad** | Evaluador pregunta por aeropuertos pequeños en origen | Declarar desde Fase 0 el alcance en 20 hubs, mostrar tabla de representatividad relativa (`0,0` en origen) y evaluar equidad en `faa_size_dest` (`A02`). | Emilio |
| **Descalibración por `class_weight="balanced"`** | Tasa predicha muy superior a la prevalencia (20–30 %) | Verificar diagrama de fiabilidad y log-loss en `C5`; comparar modelo ponderado vs sin pesos calibrado antes de generar `oof_probs.parquet`. | Alberto |
