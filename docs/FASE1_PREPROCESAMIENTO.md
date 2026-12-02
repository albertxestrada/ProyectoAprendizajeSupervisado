# Fase 1 - Preprocesamiento

Este documento resume el trabajo realizado en P1-P14 del plan de preparación
de datos, hasta la congelación de los datos con los que empieza la fase 2. La meta común fue construir un pipeline trazable y evitar información
disponible después del momento de predicción, fijado en T-4 horas respecto a la
salida programada.

## Objetivo de la fase

La Fase 1 establece cómo se identifican las fuentes, qué variables pueden formar
parte de `X`, cómo se crean las etiquetas, cómo se normalizan las horas y qué
features temporales pueden calcularse sin fuga.

Las comprobaciones principales se realizaron con el entorno virtual del proyecto
mediante `unittest`.

## P1 - Contrato de datos y trazabilidad

P1 completó la documentación del origen y integridad de los datos.

Cambios realizados:

- Se reemplazó el contrato incompleto por [data/data_contract.md](../data/data_contract.md).
- Se documentaron BTS, Open-Meteo Previous Runs e IEM ASOS/METAR.
- Se definió T-4 h como momento de corte.
- Open-Meteo se describió como pronóstico archivado, no como reanálisis.
- Se confirmó el periodo real disponible: febrero de 2024 a diciembre de 2025.
- Se añadió una sección de identidad, propósito, esquema, calidad, servicio y evolución.
- Se registró el cierre de P1 en [results/experiment_log.md](../results/experiment_log.md).

También se verificó que las 26 entradas de [data/manifest.csv](../data/manifest.csv)
existieran y que su tamaño y SHA-256 coincidieran con los archivos crudos.

Después llegó la publicación `datos-v2`, que es la que usa todo lo demás: 64
crudos de feb-2024 a ene-2026 (24 meses de BTS y un archivo de Open-Meteo y otro
de IEM por hub). Se monta con `python -m src.data mount` y se verifica con
`python -m src.data check` (ver el [README](../README.md)).

## P2 - Lista blanca de variables

P2 sustituyó la estrategia de excluir columnas problemáticas por una lista blanca.

La lista blanca está en [config.py](../config.py): `FEATURE_AVAILABILITY` da, para
cada una de las 109 variables de X (57 hasta P8, 50 de P9 y 2 de tamaño FAA de P10), su momento de disponibilidad respecto a
T_corte, y `FEATURES_ALLOWED` es el conjunto de sus nombres. Las columnas crudas de
BTS que se conocen antes del corte están aparte, en `BTS_PRE_CUTOFF_COLUMNS`: las usa
`load_bts(drop_leakage=True)`, pero no son X. `validate_features()` y
`select_features()` están en [src/data/load.py](../src/data/load.py).

Convención de nombres (D10): snake_case sin unidades, con el lado al final
(`{variable}_{fuente}_{lado}`, lado `origin` o `dest`). Las columnas de BTS que
entran tal cual conservan su nombre. Claves, horas y etiquetas nunca están en X.
Con un mes real (mar-2025), `select_features()` dio 298.965 vuelos × 57 variables, antes de añadir P9.

Ventajas:

- Una columna nueva no permitida no puede entrar silenciosamente en `X`.
- Variables posteriores al vuelo quedan fuera por diseño.
- Las columnas operativas no se usan como features.

Variables expresamente excluidas:

- `AirTime`
- `ArrDelay`
- `ArrDelayMinutes`
- `ArrDel15`
- `Cancelled`
- `CancellationCode`
- `Tail_Number`
- causas de retraso BTS
- tiempos reales de salida y llegada

Las pruebas están en [tests/test_features.py](../tests/test_features.py).

## P3 - Corrección de carga y transformación

P3 corrigió problemas de carga y transformación detectados en el plan.

Principales cambios:

- `load_bts()` carga los datos crudos antes de construir las etiquetas.
- `load_bts()` puede aplicar una selección por allowlist sin usar una lista negra.
- `load_open_meteo()` normaliza `timestamp_utc` y `station`.
- `load_iem()` normaliza `valid`, `M` y `T` como datos ausentes.
- El umbral de retraso pasó a `ArrDelay >= 15`.
- Los límites del split temporal pasaban por el 1 de septiembre y el 1 de noviembre;
  P12 sustituyó esa partición por la del PLAN.
- La hora `2400` se interpreta como las 00:00 del día siguiente.
- Se corrigió el cálculo de bearing mediante el orden correcto de `arctan2`.
- Las clases operadas quedaron en seis categorías: puntual, carrier, weather,
  NAS, security y late aircraft.

Los cambios están en:

- [src/data/load.py](../src/data/load.py) (antes en `src/data_loading.py`, retirado)
- [src/preprocessing.py](../src/preprocessing.py)
- [src/feature_engineering.py](../src/feature_engineering.py)

Las pruebas están en [tests/test_p3_preprocessing.py](../tests/test_p3_preprocessing.py).

## P4 - Horas en UTC

P4 convirtió horarios locales de salida y llegada a UTC.

Cambios realizados:

- Se sustituyó el mapeo limitado a 20 hubs por la tabla única
  [data/reference/airports.csv](../data/reference/airports.csv), con los 356
  aeropuertos de BTS y su zona IANA (`load_airport_timezones()`).
- Se añadió la validación `validate_airport_timezones()`.
- Se conservan la hora local y la UTC con el patrón `campo_raw` / `campo_utc`:
  `CRSDep_raw`, `CRSDep_utc`, `CRSArr_raw`, `CRSArr_utc`.
- Se creó `T_corte_utc = CRSDep_utc - PREDICTION_HORIZON_H`, con el horizonte
  (4 h) leído de [config.py](../config.py).
- Se retiraron los alias `dep_datetime_utc`, `arr_datetime_utc`,
  `prediction_time_utc` y `pred_datetime_utc`; P6, P7 y el cruce de clima
  usan `CRSDep_utc`, `CRSArr_utc` y `T_corte_utc`.
- Un aeropuerto sin zona IANA genera `ValueError` por defecto; con
  `on_missing_timezone="quarantine"` la fila queda en cuarentena.
- Las fechas u horas inválidas y los aeropuertos sin zona se marcan en
  `time_quarantine` / `time_quarantine_reason` y se cuentan en
  `attrs["time_audit"]`, en vez de dejarse en `NaT`.
- En la hora repetida del cambio de horario de noviembre se toma la hora
  estándar (`ambiguous=False`); la hora inexistente de marzo se desplaza hacia
  delante (D7 en [DECISIONES.md](DECISIONES.md)).

La hora `2400` ya se convierte al día siguiente antes de localización y UTC.
Las llegadas también se desplazan al día siguiente cuando su hora programada
es anterior a la hora de salida.

También se resuelven los vuelos que cruzan la línea internacional de fecha.

Las pruebas están en [tests/test_p4_timezone.py](../tests/test_p4_timezone.py).

La auditoría sobre los datos reales se corre con `python -m auditorias.audit_p4_p5`
y deja el resumen en [results/p4_p5_audit.md](../results/p4_p5_audit.md).
Sobre los 24 meses (14,1 M de vuelos) no hay aeropuertos sin zona,
`CRSArr_utc − CRSDep_utc` coincide con `CRSElapsedTime` de BTS en el 99,994 %
de los vuelos y 86 tienen una duración imposible (D24) (H6 en
[DECISIONES.md](DECISIONES.md)). La muestra de 20 vuelos
está en `results/tables/p4_utc_sample_20.csv`, pendiente de firma.

## P5 - Etiquetas

P5 separó claramente las etiquetas binarias, de causa y de regresión.

La función `build_classification_label()` ahora produce:

- `binary_delay`: 1 si `ArrDelay >= 15`, 0 si `ArrDelay < 15` y nulo si el
  vuelo fue cancelado, desviado o no tiene `ArrDelay`. `is_delayed` es un alias.
- `delay_label`: clase operada o valor nulo si la fila está en cuarentena.
- `cause_label`: causa dominante.
- `label_quarantine`: indica si la fila no puede utilizarse como etiqueta.
- `quarantine_reason`: explica la cuarentena.

La causa dominante es la columna BTS con más minutos entre:

1. `CarrierDelay`
2. `WeatherDelay`
3. `NASDelay`
4. `SecurityDelay`
5. `LateAircraftDelay`

El orden anterior también fija el empate. Hay empate en el 0,67 % de los
retrasos con causa, y en casi todos las causas empatadas son de clases
distintas (H6). Los vuelos cancelados se ponen en
cuarentena. Los vuelos retrasados sin causa positiva también se ponen en
cuarentena en vez de inventar una causa.

Los vuelos desviados y con `ArrDelay` ausente se ponen en cuarentena, no
como puntuales. Si un vuelo está cancelado y desviado a la vez, el motivo es
`cancelled`. `label_audit` registra el total válido y en cuarentena,
frecuencia por clase y códigos de cancelación presentes entre vuelos operados,
y falla si clases válidas + desviados + sin `ArrDelay` + sin causa no suman
los vuelos operados (el «hecho cuando» del plan).

`separate_cancelled_operated()` ya no depende de `AirTime`, que la lista
blanca descarta. Los desviados no van ni a operados ni a cancelados, pero se
cuentan en `attrs["separation_audit"]`.

El objetivo de regresión pasó de `AirTime` a `ArrDelay`, con signo.

Sobre los datos reales (misma auditoría) la suma cuadra con los 13.354.607
vuelos operados, no hay código D entre ellos y solo 16 retrasos no tienen
minutos de causa. La tabla de frecuencias para la memoria está en
`results/tables/p5_label_frequencies.csv`.

## P6 - Ventana de retrasos recientes

P6 creó `recent_delays()` en [src/feature_engineering.py](../src/feature_engineering.py).

Para cada vuelo toma los vuelos de su misma aerolínea que tenían programado
llegar a su aeropuerto de **origen** en `[T_corte − 2 h, T_corte)` (la ventana
está en `config.RECENT_DELAY_WINDOW_H`) y calcula:

- `recent_delay_median`: mediana de retrasos.
- `recent_delay_rate`: proporción con retraso ≥15 minutos.
- `recent_flight_count`: número de vuelos considerados.

Ningún dato posterior al corte entra:

- La hora real de llegada se reconstruye como `CRSArr_utc + ArrDelay`.
- Si el vuelo ya había llegado en el corte, aporta su `ArrDelay`.
- Si no había llegado, o está cancelado o desviado, aporta el retraso
  acumulado `T_corte_utc − CRSArr_utc`, nunca su hora real.
- Sin vuelos en la ventana, `recent_flight_count = 0` y las otras dos quedan
  en NaN (se imputan en P13).

La función recibe por separado los vuelos objetivo y las llegadas
(`arrivals=`). Las llegadas deben ser todos los vuelos del mes con
`hubs=None`, cancelados incluidos, y la cola del mes anterior (D8 en
[DECISIONES.md](DECISIONES.md)).

La versión anterior tenía dos errores: miraba las llegadas al **destino** del
vuelo y usaba el `ArrDelay` final de vuelos que aterrizaban después del corte.

Sobre los datos reales (`python -m auditorias.audit_p6`, H7): el 25,8 % de los vuelos
de hubs tiene la ventana vacía, sobre todo las primeras salidas del día. Con
mediana ≥ 15 min se retrasa el 41,0 % de los vuelos, frente al 24,6 %.

Las pruebas están en [tests/test_p6_recent_delays.py](../tests/test_p6_recent_delays.py).

## P7 - Congestión programada

P7 creó `add_scheduled_congestion()` en [src/feature_engineering.py](../src/feature_engineering.py).

Cuenta vuelos programados por aeropuerto y hora UTC:

- en el origen, en la hora de salida programada del vuelo: salidas, llegadas y su suma (`hour_congestion_origin`);
- en el destino, en la hora de llegada programada del vuelo: llegadas, salidas y su suma (`hour_congestion_dest`).

El conteo se hace con `schedule=`, el dataset sin filtrar: cancelados
incluidos, todos los orígenes (`hubs=None`) y los bordes de los meses vecinos.
Quitar los cancelados antes de contar introduciría fuga. La función lanza
`ValueError` si algún vuelo objetivo no se cuenta a sí mismo, que es la señal
de que el horario se filtró de más. El proxy diario `add_hub_congestion()` se
retiró. `python -m auditorias.audit_p7` lo mide sobre los datos reales
(`results/p7_audit.md`).

Las pruebas están en [tests/test_p7_scheduled_congestion.py](../tests/test_p7_scheduled_congestion.py).

Sobre los datos reales (H8): quitar los cancelados antes de contar cambiaría
algún conteo en el 33,1 % de los vuelos, y olvidar los bordes de los meses
vecinos, en el 0,5 %.

## P8 - Clima: pronóstico archivado

P8 cruza el pronóstico de Open-Meteo Previous Runs con cada vuelo
(`join_forecast()` en [src/preprocessing.py](../src/preprocessing.py)).

- Se usa la corrida `_previous_day1`: el valor predicho 24 h antes de la hora
  válida (`FORECAST_LEAD_H`).
- El origen se cruza a la hora de salida programada y el destino a la de llegada,
  redondeando a la hora más cercana.
- Si la corrida de un lado es posterior a T_corte, ese lado queda vacío y se
  cuenta en `attrs["forecast_after_cutoff"]`. Solo pasa con horarios imposibles
  de BTS (H9).
- `reconstruct_rain()` rellena la lluvia que falta hasta el 6-dic-2024 con
  `precipitation − showers − snowfall × 10/7` y lo marca en `rain_reconstructed`
  (H1). En las horas con dato, la fórmula reproduce `rain` exactamente.
- El viento a 250 hPa solo existe del mismo día y no se cruza: D4 sigue abierta
  (decide Emilio).

Resultado (`python -m auditorias.audit_p8`, H9): ningún pronóstico usado es
posterior al corte; el 99,97 % de los vuelos tiene pronóstico en origen y el
40,95 % en destino, porque solo hay clima para los 20 hubs (H5).

Con P8 se retiraron `data/raw/download_data.py` y `src/data_loading.py`: la
descarga y la carga van solo por [src/data/](../src/data/) (D9).

Las pruebas están en [tests/test_p8_forecast.py](../tests/test_p8_forecast.py).

## P9 - Clima observado

P9 cruza los METAR de IEM con cada vuelo (D11).

- `prepare_metar()` saca de cada reporte ocho variables continuas (`tmpf`,
  `dwpf`, `relh`, `sknt`, `drct`, `alti`, `vsby`, `p01i`), la racha (`gust`,
  que sin racha vale el viento sostenido), el techo (`ceiling_ft`, tope
  30.000 ft), la cobertura de cielo ordinal (`sky_cover`) y cinco indicadores de
  fenómenos (`wx_*`).
- `join_metar()` toma, en origen y en destino, el último reporte
  **estrictamente anterior** a T_corte, como mucho 4 h antes. Añade los
  indicadores `_was_missing` y la antigüedad `metar_age_min`, y falla si algún
  reporte usado no es anterior al corte.

Resultado (`python -m auditorias.audit_p9`, H10): METAR en origen para el
100 % de los vuelos de hubs (faltan 124) y en destino para el 40,97 %; mediana
de antigüedad de 27 min. Con tormenta en origen se retrasa el 58,5 % de los
vuelos, frente al 22,8 % sin ella.

Las pruebas están en [tests/test_p9_metar.py](../tests/test_p9_metar.py).

Las auditorías no son pruebas: leen los datos reales y dejan evidencia en
`results/`. Por eso viven en su propia carpeta, [auditorias/](../auditorias/), y se
lanzan con `python -m auditorias.audit_pX`.

## P10 - Calendario y ruta

- Hora, día de la semana y mes en forma cíclica, festivos, distancia y rumbo.
- La tabla [data/reference/airports.csv](../data/reference/airports.csv) se completó
  para los 356 aeropuertos con ICAO y coordenadas de OurAirports
  (`python -m src.data.reference`, D12). Con ella el rumbo ya no tiene nulos (antes,
  el 58 %).
- Tamaño FAA de origen y destino (`faa_size_origin`, `faa_size_dest`, ordinal 0–3),
  con los umbrales de la ley aplicados a las salidas de BTS de feb-2024 a ene-2025,
  porque la web de la FAA no permite descargas automáticas: 30 large, 42 medium,
  91 small y 193 nonhub.
- Agrupar los niveles raros de aerolínea, origen y destino se hace en P13, dentro
  del `Pipeline`.

Las pruebas están en [tests/test_features.py](../tests/test_features.py) y
[tests/data/test_reference.py](../tests/data/test_reference.py).

## P11 - EDA guiado por preguntas

[notebooks/01_eda_bts.ipynb](../notebooks/01_eda_bts.ipynb) responde seis
preguntas con los vuelos de feb-2024 a ene-2025, que es entrenamiento; una
aserción lo comprueba. Hallazgos (H11–H16 en [DECISIONES.md](DECISIONES.md)):

- los ausentes de BTS son estructurales: nada que imputar en lo que se conoce antes del corte;
- la prevalencia de retraso es del 22,2 %, pero va del 14,0 % (oct) al 32,4 % (jul);
- Security es el 0,2 % de los retrasos: se recomienda fusionarla con Carrier;
- los 20 hubs dejan fuera todos los aeropuertos medium, small y nonhub;
- `ArrDelay` tiene mediana −6 min y cola hasta 56 h: no se recorta;
- la hora de salida es la numérica que más pesa.

Falta `02_eda_weather`, a cargo de Emilio.

## P12 - Partición temporal

La partición del PLAN (D13):

| Corte | Entrena | Valida |
|---|---|---|
| 1 | 1-feb → 29-mar-2024 | abr-2024 |
| 2 | 1-feb → 28-jun-2024 | jul-2024 |
| 3 | 1-feb → 28-sep-2024 | oct-2024 |
| 4 | 1-feb → 29-dic-2024 | ene-2025 |
| Final | 1-feb-2024 → 29-ene-2025 | test: 1-feb-2025 → 31-ene-2026 |

Hay dos días de pausa antes de cada evaluación (D26), para que ninguna etiqueta de
entrenamiento se conozca después del primer momento de predicción del periodo evaluado.
Con uno, un vuelo del corte 2 lo incumplía; `audit_p12` lo comprueba en UTC (H27). Las fechas están en
[config.py](../config.py). `temporal_folds()` deriva los cortes y falla si algo
se solapa; `split_fold()` parte un corte y `cv_splits()` da los índices para el
`cv=` de scikit-learn. Filas y prevalencia de cada corte en H17
(`python -m auditorias.audit_p12`); del test solo se cuentan los vuelos.

Las pruebas están en [tests/test_p12_partition.py](../tests/test_p12_partition.py).

## P13 - Transformaciones en un `Pipeline`

[src/pipeline.py](../src/pipeline.py) (D14). `build_preprocessor()` es un
`ColumnTransformer` con cinco ramas, y `build_pipeline(modelo)` lo encadena con
el modelo para que todo se ajuste solo con el train de cada corte:

- **Categórica** (aerolínea, origen, destino, `weather_code`): one-hot; los
  niveles con menos del 0,1 % de train y los no vistos van a «otros».
- **Numérica**: mediana de train y escalado (`scale=False` lo omite para árboles).
- **Binaria**: un vacío vale 0.
- **Circular** (direcciones de viento): seno y coseno.
- **Indicadores** de pronóstico ausente en origen y en destino.

Salida: 109 variables pasan a 309 columnas `float32` sin nulos.
`save_preprocessor()` y `load_preprocessor()` guardan el ajustado en
`models/preprocessor.joblib`.

Las pruebas están en [tests/test_p13_pipeline.py](../tests/test_p13_pipeline.py),
entre ellas una que comprueba que nada se aprende de validación.

## P14 - Calidad y congelación

`python -m src.freeze` construye cada mes con la cadena P4–P10
([src/dataset.py](../src/dataset.py), con los meses vecinos), lo evalúa
([src/quality.py](../src/quality.py)) y, si no queda en cuarentena, lo escribe en
`data/processed/splits/{desarrollo|test}_AAAA-MM.parquet` (D15). El año de
desarrollo no se parte en archivos por corte: `load_fold("corte_k")` lee los
meses que necesita y los parte con `split_fold()`, sin los días de pausa, y
`load_frozen()` lee un conjunto entero para `cv_splits()`. El test solo se abre
con `load_fold("final", abrir_test=True)`.

- **Lote = mes.** Reglas CRITICAL (zona horaria, balance de operados, cancelados
  y desviados, duplicados, cobertura de clima en origen ≥ 95 %) y WARNING
  (cobertura < 99,5 %, duraciones imposibles, meses vecinos, vacíos inesperados,
  prevalencia y retrasos sin causa; estas dos, solo en train). La decisión es
  ACEPTAR, NOTIFICAR o CUARENTENA.
- **Informes:** `results/quality_report.md` (las ocho dimensiones de calidad),
  `results/tables/p14_scorecard.csv`, `results/decision_log.csv` y
  `results/run_manifest.json` (commit, versión de datos, parámetros, entorno y
  SHA-256 de entradas y salidas).

Resultado con `datos-v2` y los 20 hubs (H18): 24 Parquet (12 de desarrollo y 12 de
test, 397 MB) con 6.980.095 vuelos operados; 19 ACEPTAR, 5 NOTIFICAR esperados y
ninguno en cuarentena. Los Parquet no van en git: cada uno los regenera con el
comando y los comprueba con el manifiesto (pasos en el [README](../README.md)).

El clima de destino solo existe para los 20 hubs, así que falta en el 58 % de
los vuelos. Se congela así para no frenar la fase 2; el `Pipeline` lo imputa y lo
marca. Ampliar la captura (`datos-v3`) queda como ajuste posterior, con una nueva
congelación.

Las pruebas están en [tests/test_p14_quality.py](../tests/test_p14_quality.py).

## Validación ejecutada

193 pruebas en 19 archivos de [tests/](../tests/), todas aprobadas. Ninguna
necesita datos reales. Mientras B2 siga pendiente se lanzan archivo por archivo
(ver el [README](../README.md)).

Cobertura comprobada:

- lista blanca, columnas prohibidas y convención de nombres;
- umbral de retraso, causas y desempates, cancelados en cuarentena;
- hora `2400`, conversiones UTC y aeropuertos sin zona;
- rumbo y tamaño FAA;
- ventana de retrasos recientes y retraso acumulado de cancelados;
- congestión con cancelados incluidos;
- ningún pronóstico ni METAR posterior al corte;
- partición sin solapes y con día de pausa;
- preprocesado ajustado solo con train;
- reglas de calidad y registro de decisiones.

Además, las auditorías de [auditorias/](../auditorias/) comprobaron lo mismo sobre
los datos reales (H6–H10, H17).

## Archivos principales

- [config.py](../config.py)
- [src/data/](../src/data/): descarga, montaje, carga y tabla de aeropuertos
- [src/preprocessing.py](../src/preprocessing.py)
- [src/feature_engineering.py](../src/feature_engineering.py)
- [src/pipeline.py](../src/pipeline.py)
- [src/dataset.py](../src/dataset.py), [src/quality.py](../src/quality.py) y [src/freeze.py](../src/freeze.py)
- [data/data_contract.md](../data/data_contract.md) y [data/reference/airports.csv](../data/reference/airports.csv)
- [auditorias/](../auditorias/) y [tests/](../tests/)
- [notebooks/01_eda_bts.ipynb](../notebooks/01_eda_bts.ipynb)
- [docs/DECISIONES.md](DECISIONES.md) (D9–D15, H1–H18) y [results/experiment_log.md](../results/experiment_log.md)

## Estado actual

P1-P14 tienen código y pruebas, y los datos están congelados, pero casi
ninguno está cerrado: el estado de cada uno, con lo que falta, está en
[ESTADO.md](ESTADO.md). Lo principal que queda:

- hacer commit, repetir la congelación y fusionar `camilo_branch` a `main` (B9);
- el notebook 03, que recorre la preparación de principio a fin;
- `02_eda_weather` y el viento a 250 hPa (D4), a cargo de Emilio;
- firmar la muestra de horas UTC de P4.
