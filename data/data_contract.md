# Data Contract — Anticipando el caos aéreo

**Versión 2.0** · 2-dic-2026 · coincide con `CONTRACT_VERSION = "2.0"` de `config.py`,
que `python -m src.freeze` escribe en `results/run_manifest.json`.

Este documento define qué datos usa el proyecto, cuándo están disponibles, cómo se
identifican, qué calidad se les exige y cómo se reproducen. La fuente autoritativa de
integridad es `data/manifest.csv`; sus rutas son relativas al directorio `data/`.

| Versión | Fecha | Cambios |
|---|---|---|
| 1.0 | 27-nov-2026 | Primera versión: BTS feb-2024 a dic-2025, 26 archivos. |
| 2.0 | 2-dic-2026 | Periodo hasta 2026-01-31; publicación `datos-v2` con 89 entradas (64 crudos y 25 curados); ficha de la Fase 0; controles de calidad con umbrales y acción (D22, D23); licencias de las cuatro fuentes; 250 hPa fuera (D16). |

## 1. Identidad

| Campo | Valor |
|---|---|
| **Proyecto** | Anticipando el caos aéreo mediante Machine Learning |
| **Unidad de observación** | Un vuelo nacional regular sin escala, programado en EE. UU. |
| **Clave de negocio** | `FLIGHT_KEY` = `Reporting_Airline`, `Flight_Number_Reporting_Airline`, `FlightDate`, `OriginAirportID` (`config.py`, D22). `OriginAirportID` y no `Origin`, porque BTS reutiliza los códigos IATA |
| **Momento de corte** | `T_corte` = `CRSDep_utc` − 4 h (`PREDICTION_HORIZON_H`) |
| **Periodo** | 2024-02-01 a 2026-01-31 (`DATA_START`, `DATA_END`) |
| **Desarrollo** | 2024-02-01 a 2025-01-31: cuatro cortes con validación en abr-2024, jul-2024, oct-2024 y ene-2025 y un día de pausa (`VALIDATION_MONTHS`, `SPLIT_GAP_DAYS`) |
| **Test** | 2025-02-01 a 2026-01-31 (`TEST_START`, `TEST_END`): se abre una sola vez, al final |
| **Población** | Vuelos con origen en los 20 Core Hubs (`CORE_HUBS`); destino en cualquiera de los 356 aeropuertos de BTS |
| **Publicación de datos** | `datos-v2`: `python -m src.data mount` (crudos) y `python -m src.data mount curated` (Parquet congelados) |
| **Responsable de datos** | Juan Camilo Bolaños Aldana |
| **Responsable del contrato** | Héctor Emilio González (P1) |
| **Archivo de integridad** | `data/manifest.csv` |

El periodo empieza en febrero de 2024 porque es el primer mes completo de
`_previous_day1` en Open-Meteo, que archiva desde el 19-ene-2024 a las 12:00 UTC.

## 2. Propósito y ficha de la Fase 0

El pasajero decide, antes de salir hacia el aeropuerto, si reajusta su recogida,
protege su conexión o revisa qué atención le corresponde según la causa. El modelo
solo puede usar lo que se conoce en `T_corte`.

| Elemento | Definición |
|---|---|
| **Decisión que apoya** | Reajustar la recogida, reprogramar o proteger la conexión, o revisar los compromisos de atención según la causa. |
| **Usuario** | Pasajero de un vuelo nacional sin escala en EE. UU. |
| **Alcance de población** | Vuelos nacionales sin escala de aerolíneas reportantes (14 CFR 234.2) con origen en los 20 Core Hubs (50,4 % de los vuelos nacionales); destinos en los 356 aeropuertos. **Limitación declarada (D17):** quedan fuera como origen los aeropuertos `medium`, `small` y `nonhub`, y las aerolíneas *commuter* y comunidades EAS que no reportan a BTS. |
| **Momento de corte** | `T − 4 h` respecto a `CRSDep_utc`: 2 h de llegada al aeropuerto más 2 h para actuar. Supuesto documentado, no norma. |
| **Unidad de observación** | Un vuelo nacional regular sin escala programado. |
| **Clave** | `FLIGHT_KEY` (§1). C6 comprueba que no se repite (§4). |
| **Clasificación** | (a) Probabilidad de retraso, `ArrDelay ≥ 15`. (b) Causa dominante: `Carrier` (con `Security` integrada, D18), `Weather`, `NAS` y `LateAircraft`, más `OnTime`. |
| **Regresión** | Minutos de retraso a la llegada con signo (`ArrDelay`). |
| **Conexión jerárquica** | Las probabilidades fuera de pliegue del clasificador entran en el regresor; se mide su aporte corte a corte (Δk, D21). |
| **Información prohibida** | Todo lo posterior a `T_corte`: tiempos reales (`DepTime`, `ArrTime`, `WheelsOff/On`), `AirTime`, `TaxiOut/In`, `ArrDelay*`, minutos por causa, `Cancelled`, `CancellationCode`, `Diverted`, `Tail_Number` y clima observado o pronosticado después del corte, incluido el viento a 250 hPa del mismo día (D16). |
| **Excluidos y cuarentena** | Cancelados y desviados no se modelan, pero cuentan en los retrasos recientes y la congestión (P6, P7) antes de filtrarlos. Van a `quarantine.parquet`, con clave y motivo, los vuelos sin zona horaria (P4) y los operados sin etiqueta válida (P5, D22). |

Las etiquetas (`ArrDelay`, `binary_delay`, `delay_label`) se construyen aparte y no
vuelven a `X`. Las variables modelables son solo las de la lista blanca
`FEATURES_ALLOWED` (§5).

> **Estado de D18.** Los Parquet congelados de `datos-v2` todavía traen
> `Delay_Security` como clase aparte (`CLASSIFICATION_LABELS`). Pasar a cinco clases
> exige volver a congelar; hasta entonces este contrato describe el destino, no los
> Parquet publicados.

## 3. Esquema

### BTS On-Time Performance

| Campo | Valor |
|---|---|
| **Proveedor** | Bureau of Transportation Statistics (BTS), U.S. DOT |
| **URL** | `https://transtats.bts.gov/PREZIP/` (tabla *Reporting Carrier*) |
| **Archivos** | `raw/bts/on_time_2024_02.csv` a `raw/bts/on_time_2026_01.csv` (24) |
| **Frecuencia** | Una extracción CSV por mes; BTS publica cada mes con 49–52 días de retraso |
| **Formato** | CSV separado por comas; 109 campos útiles y una columna vacía final |
| **Zona horaria** | Hora local del aeropuerto, `hhmm` (incluye `2400`); se pasa a UTC con la zona IANA de `data/reference/airports.csv` (P4) |
| **Fecha de extracción** | 2026-11-29, en `data/manifest.csv` |
| **Uso previsto** | Vuelo, ruta, horario programado, aerolínea y etiquetas de resultado |

Campos que se leen antes de quitar la fuga:
`FlightDate`, `Reporting_Airline`, `Flight_Number_Reporting_Airline`,
`Origin`, `OriginAirportID`, `Dest`, `CRSDepTime`, `CRSArrTime`,
`CRSElapsedTime`, `Distance`, `DepDelay`, `ArrDelay`, `ArrDelayMinutes`,
`ArrDel15`, `AirTime`, `Cancelled`, `CancellationCode`, `Diverted`,
`CarrierDelay`, `WeatherDelay`, `NASDelay`, `SecurityDelay`,
`LateAircraftDelay`, `Tail_Number`.

Los tiempos reales, la cancelación, la matrícula, las causas y las métricas
posteriores al vuelo solo sirven para construir etiquetas y las variables de
retrasos recientes (P6), siempre con hora anterior a `T_corte`.

### Open-Meteo Previous Runs

| Campo | Valor |
|---|---|
| **Proveedor** | Open-Meteo |
| **API** | Previous Runs API |
| **Endpoint** | `https://previous-runs-api.open-meteo.com/v1/forecast` |
| **Variables** | 17 de superficie con sufijo `_previous_day1` (`OPEN_METEO_DAY1`, `config.py`). Los CSV de `datos-v2` traen además `wind_speed_250hPa` / `wind_direction_250hPa` del mismo día, que no se cruzan ni se capturan ya (D16) |
| **Modelo** | `best_match` (sin parámetro `models`) |
| **Granularidad** | Horaria |
| **Coordenadas** | Los 20 hubs (`HUB_COORDS`, `src/data/sources.py`) |
| **Zona horaria** | UTC |
| **Formato** | CSV, un archivo por hub: `raw/open_meteo/open_meteo_{IATA}_2024-02_2026-01.csv` (20) |
| **Fecha de extracción** | 2026-11-29, en `data/manifest.csv` |

La fuente es un **pronóstico archivado**: *Previous Runs* conserva corridas pasadas
del pronóstico. No es reanálisis ni observación.

**Qué corrida se usa y con qué antelación (P8).** `_previous_day1` es «el valor
predicho 24 horas antes de la hora válida» (`FORECAST_LEAD_H = 24`). `join_forecast()`
cruza el origen a la hora de salida programada y el destino a la de llegada,
redondeadas a la hora más cercana. Las dos son posteriores a `T_corte`, así que la
corrida usada se emitió al menos 24 − 4 − 0,5 = 19,5 h antes del corte; la función
falla si `FORECAST_LEAD_H` no supera al horizonte. `python -m auditorias.audit_p8`
lo comprueba vuelo a vuelo (`results/p8_audit.md`).

- Variables instantáneas a la hora indicada; `precipitation`, `rain`, `showers` y
  `snowfall` son la suma de la hora anterior; `wind_gusts_10m`, el máximo de la hora anterior.
- `rain_previous_day1` está vacía hasta el 6-dic-2024 (H1). `reconstruct_rain()` la
  rellena con `precipitation − showers − snowfall × 10/7` y marca esas horas en
  `rain_reconstructed`.
- El viento a 250 hPa no existe con `_previous_day1`, y el del mismo día es
  posterior a `T_corte`: D16 lo retira. *Single Runs* no cubre febrero de 2024.
- Destino fuera de los 20 hubs: sin pronóstico (NaN, vacío esperado); la fila se
  conserva (H5).
- En `X`, `weather_code` se sustituye por `weather_group` (`WMO_WEATHER_GROUPS`): siete
  grupos por significado, nunca por frecuencia (D19). El código crudo queda en los
  Parquet solo para auditar.

### IEM ASOS/METAR

| Campo | Valor |
|---|---|
| **Proveedor** | Iowa Environmental Mesonet (IEM), Iowa State University |
| **Endpoint** | `https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py` |
| **Estaciones** | Los 20 Core Hubs, con el ICAO de `data/reference/airports.csv` (B6) |
| **Variables** | Los 28 campos de `asos.py` (`IEM_VARIABLES`, `src/data/sources.py`); `report_type` 3 y 4 (METAR rutinario y SPECI, D3) |
| **Rango pedido** | `end` es exclusivo: se pide hasta `DATA_END` + 1 día (B6) |
| **Granularidad** | Un METAR por hora (mediana y P99 de 60 min entre reportes), más los SPECI |
| **Zona horaria** | UTC |
| **Formato** | CSV, un archivo por hub: `raw/iem/iem_{IATA}_2024-02_2026-01.csv` (20) |
| **Centinelas** | `M` es ausente (NA); la traza `T` vale 0,0001 (D3). En `gust`, `wxcodes` y `skyl*`, `M` suele significar «no ocurrió» (H2) |
| **Duplicados** | Puede haber dos filas en el mismo minuto y estación; `prepare_metar()` conserva la más completa (A06, H19) |
| **Fecha de extracción** | 2026-11-29, en `data/manifest.csv` |

**Qué observación se usa (P9).** `join_metar()` toma, en origen y en destino, el último
reporte **estrictamente anterior** a `T_corte` (no el de la hora de llegada), como mucho
4 h antes (`METAR_TOLERANCE_H`), y falla si alguno usado no lo es. Variables (D11):
`tmpf`, `dwpf`, `relh`, `sknt`, `drct`, `alti` (no `mslp`, H3), `vsby` (recortada a 10
millas) y `p01i`, cada una con su indicador `_was_missing`; además `gust` (sin racha
informada, el viento sostenido), `ceiling_ft` (capa más baja BKN/OVC/VV; sin ella,
30.000 ft), `sky_cover` (ordinal CLR…VV), cinco indicadores de fenómenos sacados de
`wxcodes` y `metar_age_min`. D20 añade `has_ceiling_metar_*` (1 con capa BKN/OVC/VV),
`gust_excess_metar_*` (`gust − sknt`) y un sexto indicador, `wx_severe` (SQ o FC).
Con viento imposible (racha menor que el sostenido, o `sknt` de más de 60 kt sin
fenómeno en `wxcodes`), `sknt` queda vacío y su `_was_missing` vale 1 (D27; 3 reportes en
24 meses, H23).

### Referencia de aeropuertos

`data/reference/airports.csv` (versionada en git): IATA, ICAO, zona horaria IANA,
latitud, longitud, tamaño FAA, estado y ciudad de los 356 aeropuertos de BTS. La
genera `python -m src.data.reference` y es la única fuente de coordenadas y zonas
horarias del código (B3).

- **ICAO y coordenadas:** OurAirports, versión del 1-dic-2026 (D12). Los 20 hubs
  conservan las coordenadas con las que se capturó `datos-v2`.
- **Tamaño FAA:** hoy aplica los umbrales de 49 U.S.C. § 47102 a la cuota de salidas
  en BTS de feb-2024 a ene-2025 (D12). Es un proxy con fuga en los cortes 1–4 (A02):
  B3 lo sustituye por la tabla oficial de embarques de la FAA de **CY 2023**, vigente
  al empezar 2024. Mientras tanto, `faa_size_origin` sale de `X` (D17), porque con 20
  hubs es constante, y `faa_size_dest` se usa solo para el análisis por grupos.
- Los archivos de `data/reference/` aún no están en `data/manifest.csv` (B8); su
  SHA-256 va en `results/run_manifest.json`.

## 4. Calidad

Cada mes es un lote. `src/quality.py` evalúa los controles con el esquema del
Playbook §1.5 y escribe `results/tables/p14_scorecard.csv` con las columnas
`control, dimension, observed, operator, threshold, unit, severity, status, on_failure`.

**Acción por lote** (Playbook §1.6):

| Decisión | Cuándo | Qué pasa |
|---|---|---|
| **ACEPTAR** | No falla ningún control | Se congela |
| **NOTIFICAR** | Solo fallan controles WARNING | Se congela y se avisa en `results/quality_report.md` |
| **CUARENTENA** | Falla algún control CRITICAL | El lote no se congela |

**Controles** (umbrales de `src/quality.py`):

| Control | Dimensión | Qué comprueba | Umbral | Severidad |
|---|---|---|---|---|
| C1 | Validez | Vuelos sin zona horaria para pasar a UTC (P4) | `== 0` vuelos | CRITICAL |
| C2 | Consistencia | Operados + cancelados + desviados = vuelos de hubs (P5) | `== 1` (cierto) | CRITICAL |
| C3 | Unicidad | Filas duplicadas exactas | `== 0` filas | CRITICAL |
| C4 | Completitud | Proporción con pronóstico en origen (P8) | `>= 0.95` | CRITICAL |
| C5 | Completitud | Proporción con METAR en origen (P9) | `>= 0.95` | CRITICAL |
| C6 | Unicidad | Filas que repiten `FLIGHT_KEY` (D22) | `== 0` filas | CRITICAL |
| C7 | Completitud | Vacíos en `ArrDelay`, `binary_delay`, `delay_label` (D22) | `== 0` valores | CRITICAL |
| W1 | Completitud | Pronóstico en origen, nivel de aviso | `>= 0.995` | WARNING |
| W2 | Completitud | METAR en origen, nivel de aviso | `>= 0.995` | WARNING |
| W3 | Consistencia | Duración programada ≤ 0 o > 19,5 h (H9) | `== 0` vuelos | WARNING |
| W4 | Completitud | Meses vecinos para los bordes de P6 y P7 | `== 0` meses que faltan | WARNING |
| W5 | Completitud | Variables de `X` con más del 1 % vacío, fuera de los vacíos esperados | `== 0` variables | WARNING |
| W6 | Validez | Prevalencia de retraso, mínimo plausible (H12; solo desarrollo) | `>= 0.10` | WARNING |
| W7 | Completitud | Vuelos en cuarentena de etiqueta (P5, D22) | `<=` 0,1 % de los operados | WARNING |
| W8 | Exactitud | Duración UTC = `CRSElapsedTime` de BTS, tolerancia 1 min (H6) | `>= 0.999` | WARNING |
| W9 | Puntualidad | P99 de la antigüedad del METAR de origen en `T_corte` | `<= 120` min | WARNING |
| W10 | Validez | Prevalencia de retraso, máximo plausible (H12; solo desarrollo) | `<= 0.40` | WARNING |

- **Vacíos esperados:** clima de destino fuera de los hubs (`*_dest`, H5), ventana de
  retrasos recientes vacía (`recent_delay_median`, `recent_delay_rate`, H7) y viento
  variable (`drct_metar_origin`, H10). Todos llevan indicador; W5 no los cuenta.
- **W6 y W10 solo en desarrollo:** mirar la prevalencia del test sería mirar el
  objetivo. C7 y W7 sí se aplican en los dos: comprueban integridad, no el valor.
- **Cobertura y representatividad** (Playbook §1.4) no son controles con umbral: el
  informe las mide por tamaño FAA del origen, aerolínea y mes frente a la población
  de BTS. Con 20 hubs, `medium`, `small` y `nonhub` salen con representación 0 (D17).
- **Resultado vigente** (`773dfc0`, 2-dic-2026): 24 lotes, 19 ACEPTAR y 5 NOTIFICAR
  (W4 en feb-2024 y ene-2026, los bordes del periodo; W3 en mar-, ago- y nov-2025 y ene-2026; W1 en ene-2026); 6.980.084
  vuelos congelados y 11 en cuarentena.

Reglas de carga:

- Los SHA-256 se calculan con `src/utils.file_sha256()`; `python -m src.data check`
  los compara con el manifiesto.
- Se comprueba que existan los archivos antes de concatenar BTS, IEM u Open-Meteo.
- Los cancelados y desviados se mantienen para P6 y P7 y se excluyen después de
  construir las etiquetas.
- Los cargadores (`src/data/load.py`) normalizan nombres y tipos de forma explícita.
- Toda hora de la fuente se conserva junto a su hora UTC normalizada.
- `python -m src.freeze` es idempotente: construye el primer mes dos veces y compara
  las firmas (`checks.idempotent` en `run_manifest.json`).

## 5. Servicio

**Inventario** (`data/manifest.csv`, publicación `datos-v2`, 89 entradas):

| Capa | Fuente | Entradas | Ruta local |
|---|---|---|---|
| `raw` | BTS | 24 | `raw/bts/on_time_AAAA_MM.csv` |
| `raw` | Open-Meteo | 20 | `raw/open_meteo/open_meteo_{IATA}_2024-02_2026-01.csv` |
| `raw` | IEM | 20 | `raw/iem/iem_{IATA}_2024-02_2026-01.csv` |
| `curated` | P14 | 24 | `processed/splits/{desarrollo\|test}_AAAA-MM.parquet` |
| `curated` | P14 | 1 | `processed/quarantine.parquet` |

Cada fila guarda versión, capa, fuente, asset, ruta, bytes, SHA-256, URL de origen,
parámetros de la consulta y fecha UTC de extracción.

- `python -m src.data capture` reproduce la descarga de las tres fuentes y escribe
  el manifiesto; `python -m src.data mount [curated]` trae la publicación y verifica
  los SHA-256. La carga es `src/data/load.py` (D9); los Parquet se leen con
  `src.dataset.load_frozen()` y `load_fold()`.
- Cada congelación registra en `results/run_manifest.json`: commit, versión del
  contrato, rutas, tamaños y SHA-256 de entradas y salidas, parámetros de partición,
  fecha UTC y comprobaciones; y en `results/decision_log.csv` cada transformación con
  `step, policy, affected_rows, result` (Playbook §5.2).
- Las variables modelables se validan contra `FEATURES_ALLOWED` (`config.py`) con
  `validate_features()` (`src/data/load.py`) antes de modelar. `FEATURE_AVAILABILITY`
  da el momento de disponibilidad de cada una, y los nombres siguen D10.

## 6. Evolución

- Una fuente o archivo nuevo actualiza `data/manifest.csv` y este contrato.
- Si cambia el periodo, la población, el momento de corte, las etiquetas o un umbral
  de calidad, sube la versión del contrato y `CONTRACT_VERSION` a la vez, y se
  conserva el manifiesto anterior. Un umbral nuevo lleva entrada en `docs/DECISIONES.md`.
- Los cambios de esquema requieren un diagnóstico de compatibilidad y una prueba.
- Los datos crudos no se sobrescriben: una extracción nueva recibe otra publicación
  (`datos-vN`), filas nuevas en el manifiesto y su fecha UTC.
- Ampliar el periodo o la población (`datos-v3`) solo si la disponibilidad de cada
  fuente respeta `T_corte`.
- Cambios previstos que no suben la versión, porque ya están decididos: cinco clases
  (D18), grupos WMO (D19), variables de D20 y tabla FAA CY 2023 (B3). D18, D19 y D20
  ya están en el código; los Parquet de `datos-v2` las recogen al congelar otra vez.

## 7. Licencias y términos de uso

| Fuente | Titular | Licencia o términos | Límites y obligaciones |
|---|---|---|---|
| BTS On-Time Performance | U.S. DOT, Bureau of Transportation Statistics | Obra del gobierno federal de EE. UU.: dominio público (17 U.S.C. § 105) | Sin límites publicados; citar BTS como fuente |
| Open-Meteo Previous Runs | Open-Meteo | Datos bajo CC BY 4.0; la API gratuita es solo para uso no comercial | Atribución obligatoria («Weather data by Open-Meteo.com»); < 10.000 peticiones/día, 5.000/h, 600/min y 300.000/mes |
| IEM ASOS/METAR | Iowa Environmental Mesonet, Iowa State University | Sin licencia explícita; datos de libre acceso. Los METAR los generan NWS y FAA (dominio público) | Citar IEM; 1 petición por segundo y por IP; como mucho 1.000 estación-años por petición |
| Referencia: OurAirports | OurAirports (David Megginson) | Dominio público | Ninguna |
| Referencia: FAA CY 2023 (B3) | Federal Aviation Administration | Obra del gobierno federal de EE. UU.: dominio público | Citar la FAA (*Passenger Boarding Data*, CY 2023) |

El proyecto es académico y no comercial, compatible con todas. Antes de
redistribuir los datos fuera de ese entorno hay que revisar los términos vigentes.
`datos-v2` redistribuye los crudos de Open-Meteo con la atribución anterior.

## Anexo · 20 Core Hubs

| IATA | Zona IANA |
|---|---|
| ATL | America/New_York |
| DFW | America/Chicago |
| DEN | America/Denver |
| ORD | America/Chicago |
| LAX | America/Los_Angeles |
| CLT | America/New_York |
| MCO | America/New_York |
| LAS | America/Los_Angeles |
| PHX | America/Phoenix |
| MIA | America/New_York |
| SEA | America/Los_Angeles |
| IAH | America/Chicago |
| JFK | America/New_York |
| EWR | America/New_York |
| SFO | America/Los_Angeles |
| MSP | America/Chicago |
| BOS | America/New_York |
| DTW | America/New_York |
| FLL | America/New_York |
| PHL | America/New_York |
