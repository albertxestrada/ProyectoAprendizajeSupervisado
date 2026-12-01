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

La nueva constante `FEATURES_ALLOWED` está en [config.py](../config.py).
La validación `validate_features()` se añadió a [src/data_loading.py](../src/data_loading.py).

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

- [src/data_loading.py](../src/data_loading.py)
- [src/preprocessing.py](../src/preprocessing.py)
- [src/feature_engineering.py](../src/feature_engineering.py)

Las pruebas están en [tests/test_p3_preprocessing.py](../tests/test_p3_preprocessing.py).

## P4 - Horas en UTC

P4 convirtió horarios locales de salida y llegada a UTC.

Cambios realizados:

- Se sustituyó el mapeo limitado a 20 hubs por resolución por estado.
- Se añadieron excepciones IATA para aeropuertos y territorios especiales.
- Se añadió la validación `validate_airport_timezones()`.
- Se creó `T_corte_utc = dep_datetime_utc - 4 h`.
- Se mantienen `dep_datetime_utc`, `arr_datetime_utc`,
  `prediction_time_utc` y `pred_datetime_utc`.
- Un aeropuerto sin zona IANA genera `ValueError`.

La hora `2400` ya se convierte al día siguiente antes de localización y UTC.
Las llegadas también se desplazan al día siguiente cuando su hora programada
es anterior a la hora de salida.

Las pruebas están en [tests/test_p4_timezone.py](../tests/test_p4_timezone.py).

## P5 - Etiquetas

P5 separó claramente las etiquetas binarias, de causa y de regresión.

La función `build_classification_label()` ahora produce:

- `binary_delay`: 1 si `ArrDelay >= 15`, 0 en caso contrario.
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

El objetivo de regresión pasó de `AirTime` a `ArrDelay`, con signo.

## P6 - Ventana de retrasos recientes

P6 creó `recent_delays()` en [src/feature_engineering.py](../src/feature_engineering.py).

Para cada vuelo calcula sobre la misma aerolínea y aeropuerto de origen:

- `recent_delay_median`: mediana de retrasos.
- `recent_delay_rate`: proporción con retraso ≥15 minutos.
- `recent_flight_count`: número de vuelos considerados.

La ventana contiene únicamente llegadas programadas desde dos horas antes del
corte hasta el propio corte.

Comportamiento especial:

- Se excluye el vuelo objetivo.
- Se excluyen vuelos futuros.
- Se excluyen aerolíneas distintas.
- Los cancelados usan el retraso acumulado:
  `T_corte_utc - llegada_programada`.
- No se usa la hora real de llegada.

Las pruebas están en [tests/test_p6_recent_delays.py](../tests/test_p6_recent_delays.py).

## P7 - Congestión programada

P7 creó `add_scheduled_congestion()` en [src/feature_engineering.py](../src/feature_engineering.py).

Cuenta, por hora UTC:

- salidas programadas en el aeropuerto de origen;
- llegadas programadas en el aeropuerto de origen;
- salidas programadas en el aeropuerto de destino;
- llegadas programadas en el aeropuerto de destino;
- congestión combinada de origen y destino.

El conteo se hace sobre todas las filas disponibles, incluidas las canceladas.
Cancelar o retirar filas antes de calcular esta feature introduciría fuga.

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
- [src/data_loading.py](../src/data_loading.py)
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

P1-P7 están implementados y comprobados. La siguiente fase del plan continúa con
P8-P9, clima pronosticado y clima observado, antes de entrar en P10-P12 y en
los notebooks de preprocesamiento.
