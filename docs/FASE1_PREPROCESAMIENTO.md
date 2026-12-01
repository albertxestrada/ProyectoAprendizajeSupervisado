# Fase 1 - Preprocesamiento

Este documento resume el trabajo realizado en P1-P7 del plan de preparación
de datos. La meta común fue construir un pipeline trazable y evitar información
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

## P2 - Lista blanca de variables

P2 sustituyó la estrategia de excluir columnas problemáticas por una lista blanca.

La lista blanca está en [config.py](../config.py): `FEATURE_AVAILABILITY` da, para
cada una de las 107 variables de X (57 hasta P8 y 50 de P9), su momento de disponibilidad respecto a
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
- Los límites del split temporal pasan por el 1 de septiembre y el 1 de noviembre.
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
Sobre los 23 meses locales (13,5 M de vuelos) no hay aeropuertos sin zona, y
`CRSArr_utc − CRSDep_utc` coincide con `CRSElapsedTime` de BTS en el 99,993 %
de los vuelos (H6 en [DECISIONES.md](DECISIONES.md)). La muestra de 20 vuelos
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

El orden anterior también fija el empate. Los vuelos cancelados se ponen en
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

## Validación ejecutada

Se ejecutó la suite integrada de P2-P7 desde el entorno virtual del proyecto.

Resultado: 20 pruebas aprobadas.

Cobertura comprobada:

- lista blanca y columnas prohibidas;
- umbral de retraso;
- causas y desempates;
- cancelados en cuarentena;
- hora `2400`;
- conversiones UTC;
- aeropuertos sin zona;
- límites temporales;
- bearing;
- ventana de retrasos recientes;
- retraso acumulado de cancelados;
- congestión con cancelados incluidos.

## Archivos principales modificados

- [config.py](../config.py)
- [src/data/load.py](../src/data/load.py)
- [src/preprocessing.py](../src/preprocessing.py)
- [src/feature_engineering.py](../src/feature_engineering.py)
- [data/data_contract.md](../data/data_contract.md)
- [results/experiment_log.md](../results/experiment_log.md)
- [tests/test_features.py](../tests/test_features.py)
- [tests/test_p3_preprocessing.py](../tests/test_p3_preprocessing.py)
- [tests/test_p4_timezone.py](../tests/test_p4_timezone.py)
- [tests/test_p6_recent_delays.py](../tests/test_p6_recent_delays.py)
- [tests/test_p7_scheduled_congestion.py](../tests/test_p7_scheduled_congestion.py)

## Estado actual

P1-P7 tienen código y pruebas unitarias, pero no están cerrados: el estado
de cada uno, con lo que falta, está en [ESTADO.md](ESTADO.md). La siguiente fase del plan continúa con
P8-P9, clima pronosticado y clima observado, antes de entrar en P10-P12 y en
los notebooks de preprocesamiento.
