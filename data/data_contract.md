# Data Contract — Anticipando el caos aéreo

Este documento define qué datos usa el proyecto, cuándo están disponibles, cómo se
identifican y cómo se reproducen. La fuente autoritativa de integridad es
`data/manifest.csv`; sus rutas son relativas al directorio `data/`.

## 1. Identidad

| Campo | Valor |
|---|---|
| **Proyecto** | Anticipando el caos aéreo mediante Machine Learning |
| **Unidad de observación** | Un vuelo nacional sin escala, programado en EE. UU. |
| **Clave propuesta** | `Reporting_Airline`, `Flight_Number_Reporting_Airline`, `FlightDate`, `OriginAirportID` |
| **Momento de corte** | T−4 h respecto a `CRSDepTime` en UTC |
| **Periodo disponible** | 2024-02-01 a 2025-12-31 |
| **Responsable de datos** | Juan Camilo Bolaños Aldana |
| **Objetivo inmediato** | Preprocesamiento auditable y protección frente a fuga temporal |
| **Archivo de integridad** | `data/manifest.csv` |

El periodo real disponible comienza en febrero de 2024. La documentación anterior
que incluía enero de 2024 no corresponde a una extracción presente en el repositorio.

## 2. Propósito

El pasajero decide antes de acudir al aeropuerto si modifica su recogida, conexión
o agenda. El corte es T−4 h: el modelo no puede usar información conocida
posteriormente, incluidos tiempos reales, cancelación efectiva, matrícula real,
tiempos en pista, causas en minutos o datos meteorológicos observados después del corte.

Las variables de destino se construyen separadamente y no pueden regresar a `X`:
`ArrDelay`, `ArrDelayMinutes`, `ArrDel15`, causas de demora, cancelación y columnas
operativas reales.

## 3. Esquema

### BTS On-Time Performance

| Campo | Valor |
|---|---|
| **Proveedor** | Bureau of Transportation Statistics (BTS) |
| **URL** | https://transtats.bts.gov/PREZIP/ |
| **Archivos** | `raw/bts/on_time_2024_02.csv` a `raw/bts/on_time_2025_12.csv` |
| **Frecuencia** | Una extracción CSV por mes |
| **Formato** | CSV separado por comas |
| **Zona horaria** | Horas locales originales; normalizar a UTC en preprocesamiento |
| **Fecha/hora de extracción** | Incluidas por cada archivo en `data/manifest.csv` |
| **Uso previsto** | Vuelo, ruta, horario programado, aerolínea y etiquetas de resultado |

Campos esperados de entrada antes de quitar fuga:
`FlightDate`, `Reporting_Airline`, `Flight_Number_Reporting_Airline`,
`Origin`, `OriginAirportID`, `Dest`, `CRSDepTime`, `CRSArrTime`,
`CRSElapsedTime`, `Distance`, `DepDelay`, `ArrDelay`, `ArrDelayMinutes`,
`ArrDel15`, `AirTime`, `Cancelled`, `CancellationCode`, `Diverted`,
`CarrierDelay`, `WeatherDelay`, `NASDelay`, `SecurityDelay`,
`LateAircraftDelay`, `Tail_Number`.

Los tiempos reales, cancelación efectiva, matrícula real, causas y métricas
posteriores al vuelo son etiquetas o variables prohibidas. Se usan únicamente
después de construir las etiquetas y antes de eliminar las columnas del dataset
de modelado.

### Open-Meteo Previous Runs

| Campo | Valor |
|---|---|
| **Proveedor** | Open-Meteo |
| **API** | Previous Runs API |
| **Endpoint** | `https://previous-runs-api.open-meteo.com/v1/forecast` |
| **Variables** | 17 de superficie con sufijo `_previous_day1` (lista en `OPEN_METEO_DAY1`, `config.py`). Los CSV de `datos-v2` traen además `wind_speed_250hPa` / `wind_direction_250hPa` del mismo día, que ya no se capturan (D16) |
| **Modelo** | `best_match` (sin parámetro `models`) |
| **Granularidad** | Horaria |
| **Coordenadas** | Los 20 hubs (`HUB_COORDS`, `src/data/sources.py`) |
| **Zona horaria** | UTC |
| **Formato** | CSV, un archivo por hub: `raw/open_meteo/open_meteo_{IATA}_2024-02_2026-01.csv` |
| **Fecha/hora de extracción** | Incluidas en `data/manifest.csv` |

La fuente se denomina **pronóstico archivado**. `Previous Runs` conserva ejecuciones
pasadas del pronóstico: no debe describirse como reanálisis ni como observación
meteorológica posterior al vuelo.

**Qué corrida se usa y con qué antelación (P8).** Según la documentación de
Open-Meteo, `_previous_day1` es «el valor predicho 24 horas antes de la hora
válida» (`FORECAST_LEAD_H = 24` en `config.py`). `join_forecast()` cruza el origen a
la hora de salida programada y el destino a la hora de llegada programada,
redondeadas a la hora más cercana. Las dos son posteriores a T_corte = salida − 4 h,
así que la corrida usada se emitió al menos 24 − 4 − 0,5 = 19,5 h antes del corte
(la función falla si `FORECAST_LEAD_H` no supera al horizonte). La auditoría
`python -m auditorias.audit_p8` lo comprueba vuelo a vuelo (`results/p8_audit.md`).

- Variables instantáneas a la hora indicada; `precipitation`, `rain`, `showers` y
  `snowfall` son la suma de la hora anterior; `wind_gusts_10m`, el máximo de la hora anterior.
- `rain_previous_day1` está vacía hasta el 6-dic-2024 (H1). `reconstruct_rain()` la
  rellena con `precipitation − showers − snowfall × 10/7` y marca esas horas en
  `rain_reconstructed`.
- El viento a 250 hPa no existe con `_previous_day1`, y el del mismo día es
  posterior a T_corte. **D16 lo retira**: no se cruza, no entra en X y las capturas
  nuevas no lo piden. *Single Runs* se descartó porque no cubre febrero de 2024.
- Destino fuera de los 20 hubs: sin pronóstico (NaN), no se borra la fila (H5).

### IEM ASOS/METAR

| Campo | Valor |
|---|---|
| **Proveedor** | Iowa Environmental Mesonet (IEM) |
| **Endpoint** | `https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py` |
| **Estaciones** | 20 aeropuertos Core Hub FAA |
| **Variables** | Los 28 campos de `asos.py` (`IEM_VARIABLES`, `src/data/sources.py`); `report_type` 3 y 4 (METAR rutinario y SPECI, D3) |
| **Granularidad** | Un METAR por hora (mediana y P99 de 60 min entre reportes), más los SPECI |
| **Zona horaria** | UTC |
| **Formato** | CSV, un archivo por hub: `raw/iem/iem_{IATA}_2024-02_2026-01.csv` |
| **Centinelas** | `M` es ausente (NA); la traza `T` vale 0,0001 (D3). En `gust`, `wxcodes` y `skyl*`, `M` suele significar «no ocurrió» (H2) |
| **Fecha/hora de extracción** | Incluida en `data/manifest.csv` |

**Qué observación se usa (P9).** `join_metar()` toma, en origen y en destino, el último
reporte **estrictamente anterior** a T_corte (no el de la hora de llegada), como mucho
4 h antes (`METAR_TOLERANCE_H`), y falla si alguno usado no lo es. Variables (D11):
`tmpf`, `dwpf`, `relh`, `sknt`, `drct`, `alti` (no `mslp`, H3), `vsby` (recortada a 10
millas) y `p01i`, cada una con su indicador `_was_missing`; además `gust` (sin racha
informada, el viento sostenido), `ceiling_ft` (capa más baja BKN/OVC/VV; sin ella,
30.000 ft), `sky_cover` (ordinal CLR…VV), cinco indicadores de fenómenos sacados de
`wxcodes` y `metar_age_min`.

### Referencia de aeropuertos

`data/reference/airports.csv` (versionada en git): IATA, ICAO, zona horaria IANA,
latitud, longitud, tamaño FAA, estado y ciudad de los 356 aeropuertos de BTS. La
genera `python -m src.data.reference`. ICAO y coordenadas vienen de OurAirports
(dominio público); el tamaño FAA aplica los umbrales de 49 U.S.C. § 47102 a la cuota
de salidas en BTS de feb-2024 a ene-2025 (D12). Es la única fuente de coordenadas y
zonas horarias del código (B3).

## 4. Calidad

- Los hashes SHA-256 se calculan con `src/utils.file_sha256()`.
- Los tamaños y hashes de los 26 archivos inventariados coinciden con el manifiesto.
- Se debe comprobar la existencia de archivos antes de concatenar BTS, IEM u Open-Meteo.
- Los vuelos cancelados se mantienen temporalmente para calcular retrasos recientes
  y se excluyen después de la construcción de las etiquetas.
- Los CSV meteorológicos pueden contener distintos esquemas de columnas; las cargas
  deben normalizar nombres y tipos de forma explícita.
- El valor `M` de IEM se trata como dato ausente, no como cadena.
- Toda hora fuente debe conservarse junto con su hora UTC normalizada.
- Las muestras sin zona horaria válida quedan sujetas a cuarentena hasta P4.

## 5. Servicio

- El repositorio entrega los datos crudos en `data/raw/` para reproducir el
  preprocesamiento local.
- `python -m src.data capture` reproduce la descarga de las tres fuentes (BTS por
  `PREZIP`, Open-Meteo e IEM) y escribe el manifiesto; `python -m src.data mount`
  trae la publicación `datos-vN`. La carga es `src/data/load.py` (D9).
- Cada ejecución que use datos crudos debe registrar:
  - versión o commit del código;
  - rutas de entrada;
  - parámetros de partición;
  - tamaño y SHA-256;
  - fecha UTC de ejecución;
  - outputs generados.
- Las variables modelables se validan frente a la lista blanca `FEATURES_ALLOWED`
  de `config.py`. `FEATURE_AVAILABILITY` da el momento de disponibilidad de cada
  una, y los nombres siguen la convención de D10 (`docs/DECISIONES.md`).
- `FEATURES_ALLOWED` sustituye la exclusión por listas negras de fuga. Un DataFrame
  de características pasa la comprobación `validate_features()` (`src/data/load.py`)
  antes de modelar.

## 6. Evolución

- Una nueva fuente o archivo debe actualizar `data/manifest.csv` y este contrato.
- Si cambia el periodo, la población o el momento de corte, se debe versionar el
  contrato y conservar el manifiesto anterior.
- Los cambios de esquema requieren un diagnóstico de compatibilidad y una prueba
  en P2-P4.
- Los datos crudos no se sobrescriben: una extracción nueva recibe otra copia,
  una fila nueva en el manifiesto y una fecha UTC registrada.
- Los periodos meteorológicos e históricos deben ampliar o cambiar solo cuando su
  disponibilidad respete T−4 h.

## Política de acceso y términos de uso

Los datos proceden de proveedores públicos. Antes de redistribuirlos fuera del
entorno académico, se deben revisar las condiciones vigentes de BTS, Open-Meteo
e IEM. Este contrato registra sus endpoints, pero no constituye una licencia
explícita del proveedor.

## 20 Core Hubs actuales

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

## Cierre P1

- Estado: completado.
- Evidencia: todas las rutas y hashes del manifiesto se verificaron contra
  `data/raw/` el 2026-11-27.
- Pendiente deliberado para P2-P6: lista blanca, correcciones de carga,
  UTC por aeropuerto, etiquetas y ventana temporal.
