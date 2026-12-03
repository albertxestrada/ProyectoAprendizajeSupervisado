# Informe de calidad (P14)

Generado por `python -m src.freeze` el 2026-12-03T11:00:46Z, sobre `data` (datos-v2),
meses 2024-02 a 2026-01. Commit `f00df2591f0e4d9f99b7fa7c5a3263e6285e6e1f`.
Contrato de datos v2.0. Controles y decisión por lote en `results/tables/p14_scorecard.csv`,
con el esquema del Playbook §1.5; registro de transformaciones en `results/decision_log.csv`;
manifiesto de ejecución en `results/run_manifest.json`.

## Decisión por lote

| Mes | Conjunto | Vuelos congelados | Decisión | Controles que fallan |
|---|---|---|---|---|
| 2024-02 | desarrollo | 259,945 | **NOTIFICAR** | W4 (1) |
| 2024-03 | desarrollo | 293,855 | **ACEPTAR** | — |
| 2024-04 | desarrollo | 291,281 | **ACEPTAR** | — |
| 2024-05 | desarrollo | 303,752 | **ACEPTAR** | — |
| 2024-06 | desarrollo | 300,269 | **ACEPTAR** | — |
| 2024-07 | desarrollo | 305,747 | **ACEPTAR** | — |
| 2024-08 | desarrollo | 305,313 | **ACEPTAR** | — |
| 2024-09 | desarrollo | 293,560 | **ACEPTAR** | — |
| 2024-10 | desarrollo | 308,634 | **ACEPTAR** | — |
| 2024-11 | desarrollo | 289,405 | **ACEPTAR** | — |
| 2024-12 | desarrollo | 295,890 | **ACEPTAR** | — |
| 2025-01 | desarrollo | 267,203 | **ACEPTAR** | — |
| 2025-02 | test | 252,576 | **ACEPTAR** | — |
| 2025-03 | test | 298,964 | **ACEPTAR** | — |
| 2025-04 | test | 291,324 | **ACEPTAR** | — |
| 2025-05 | test | 301,438 | **ACEPTAR** | — |
| 2025-06 | test | 299,446 | **ACEPTAR** | — |
| 2025-07 | test | 306,508 | **ACEPTAR** | — |
| 2025-08 | test | 298,569 | **ACEPTAR** | — |
| 2025-09 | test | 281,614 | **ACEPTAR** | — |
| 2025-10 | test | 303,350 | **ACEPTAR** | — |
| 2025-11 | test | 279,979 | **ACEPTAR** | — |
| 2025-12 | test | 288,736 | **ACEPTAR** | — |
| 2026-01 | test | 262,721 | **NOTIFICAR** | W1 (0.992536), W4 (1) |

| Control | Dimensión | Qué comprueba | Umbral | Severidad |
|---|---|---|---|---|
| C1 | Validez | Todo vuelo tiene zona horaria para pasar a UTC (P4) | `== 0.0` vuelos | CRITICAL |
| C2 | Consistencia | Operados + cancelados + desviados = vuelos de hubs (P5) | `== 1.0` booleano | CRITICAL |
| C3 | Unicidad | Sin filas duplicadas exactas | `== 0.0` filas | CRITICAL |
| C6 | Unicidad | Sin conflictos de clave: ningún FLIGHT_KEY repetido (Reporting_Airline, Flight_Number_Reporting_Airline, FlightDate, OriginAirportID, D22) | `== 0.0` filas | CRITICAL |
| C7 | Completitud | Sin vacíos en ArrDelay, binary_delay ni delay_label: van a la cuarentena (D22) | `== 0.0` valores | CRITICAL |
| C4 | Completitud | Pronóstico en origen (P8) | `>= 0.95` proporción | CRITICAL |
| C5 | Completitud | METAR en origen (P9) | `>= 0.95` proporción | CRITICAL |
| W1 | Completitud | Pronóstico en origen, nivel de aviso | `>= 0.995` proporción | WARNING |
| W2 | Completitud | METAR en origen, nivel de aviso | `>= 0.995` proporción | WARNING |
| W4 | Completitud | Meses vecinos para los bordes de P6 y P7 | `== 0.0` meses que faltan | WARNING |
| W5 | Completitud | Variables de X (fuera de los vacíos esperados) con más del 1 % vacío | `== 0.0` variables | WARNING |
| W3 | Consistencia | Ningún vuelo congelado con duración programada ≤ 0 o > 19.5 h: van a la cuarentena en P4 (H9, A09) | `== 0.0` vuelos | WARNING |
| W8 | Exactitud | Duración UTC = CRSElapsedTime publicado por BTS (referencia independiente, H6) | `>= 0.999` proporción | WARNING |
| W9 | Puntualidad | P99 de la antigüedad del METAR de origen en T_corte (SLA) | `<= 120.0` minutos | WARNING |
| W7 | Completitud | Vuelos en cuarentena de etiqueta: como mucho el 0,1 % de los operados (P5, D22) | `<= 259.0` vuelos | WARNING |
| W6 | Validez | Prevalencia de retraso en el rango plausible (H12) | `>= 0.1` proporción | WARNING |
| W10 | Validez | Prevalencia de retraso por debajo del máximo plausible (H12) | `<= 0.4` proporción | WARNING |

CRITICAL que falla: CUARENTENA: el lote no se congela. WARNING que falla: NOTIFICAR: se congela y se avisa en el informe.

## Las ocho dimensiones (Playbook §1.4)

1. **Completitud** (C4, C5, C7, W1, W2, W4, W5, W7). Etiquetas vacías en lo congelado:
   ArrDelay 0, binary_delay 0, delay_label 0. En cuarentena, fuera de `splits/` y con su clave
   y motivo en `data/processed/quarantine.parquet`: 11
   operados sin etiqueta válida, por retraso sin minutos de causa o sin `ArrDelay` (P5, D22). Fuera del destino, la variable con más vacíos
   es `recent_delay_median` (25.91 %); las de destino llegan al 60.5 %
   porque solo hay clima para los 20 hubs (H5): es «no aplicable», no un fallo de captura. Los vacíos se imputan
   dentro del `Pipeline` con train y se marcan (D14).
2. **Unicidad** (C3, C6). En dos niveles (Playbook §3.3, D22): 0
   filas duplicadas exactas y 0 filas en conflicto de clave en lo
   congelado, con la clave de negocio (Reporting_Airline, Flight_Number_Reporting_Airline, FlightDate, OriginAirportID). Entre todos los vuelos de hubs, cancelados
   incluidos, hay 2 filas con la clave repetida (H20).
3. **Consistencia** (C2, W3). En cada lote, operados + cancelados + desviados = vuelos de hubs. Fuera del problema:
   99,732 cancelados y 19,119 desviados.
   86 vuelos (todos los orígenes) con duración programada ≤ 0 o mayor de
   19.5 h, errores de horario de BTS (H9), van a la cuarentena en P4 y no entran en P6 ni P7 (A09);
   en lo congelado quedan 0.
4. **Validez** (C1, W6, W10). 0 vuelos sin zona horaria, en la cuarentena
   (P4). Visibilidad y
   techo se recortan a sus topes (D11): los recortes se cuentan en el registro de transformaciones.
   Prevalencia por mes de desarrollo: 2024-02 17.3 %, 2024-03 23.0 %, 2024-04 20.9 %, 2024-05 28.8 %, 2024-06 27.7 %, 2024-07 32.4 %, 2024-08 26.3 %, 2024-09 16.9 %, 2024-10 14.0 %, 2024-11 15.9 %, 2024-12 21.7 %, 2025-01 19.6 %.
5. **Exactitud** (W8). Contraste con una referencia independiente: la duración calculada en UTC coincide con
   `CRSElapsedTime`, que BTS publica y la conversión no usa, en el 99.997 % de los
   vuelos (tolerancia 1 min). La muestra manual de 20 vuelos (P4) está en
   `results/tables/p4_utc_sample_20.csv`, y la lluvia reconstruida reproduce la observada con residuo 0 (H9).
6. **Puntualidad** (W9). En T_corte, el METAR de origen tiene como mucho
   59 min en el P99 (SLA: 120 min).
   El pronóstico se emitió al menos 19,5 h antes del corte (P8). En operación, BTS publica cada mes con unos
   49–52 días de retraso: sirve para entrenar, no para predecir en vivo (I6).
7. **Cobertura**. Pronóstico en origen para el 99.97 % de los vuelos y METAR
   para el 100.00 %; en destino, pronóstico para el
   41.0 %. Aerolíneas: 15 de 15 que reportan a BTS.
   Por grupo de población, en la tabla de abajo.
8. **Representatividad**. Representación relativa = % en lo congelado / % en BTS, por tamaño FAA del origen (S01).
   La población congelada son las salidas desde los 20 hubs (D5, D17): 7,098,941 de
   14,077,412 vuelos leídos. Proporción congelada por mes: 2024-02 50%, 2024-03 50%, 2024-04 50%, 2024-05 50%, 2024-06 49%, 2024-07 48%, 2024-08 49%, 2024-09 50%, 2024-10 50%, 2024-11 50%, 2024-12 50%, 2025-01 50%, 2025-02 50%, 2025-03 50%, 2025-04 50%, 2025-05 50%, 2025-06 49%, 2025-07 49%, 2025-08 50%, 2025-09 50%, 2025-10 50%, 2025-11 49%, 2025-12 50%, 2026-01 48%.

| Tamaño FAA del origen | Vuelos en BTS | Congelados | Aeropuertos en BTS | Con vuelos congelados | Cobertura | Representación |
|---|---|---|---|---|---|---|
| large | 9,125,416 | 6,980,079 | 30 | 20 | 76.5% | 1.54 |
| medium | 2,963,759 | 0 | 42 | 0 | 0.0% | 0.00 |
| small | 1,561,239 | 0 | 91 | 0 | 0.0% | 0.00 |
| nonhub | 426,911 | 0 | 193 | 0 | 0.0% | 0.00 |

Un 0 en representación quiere decir que el grupo no está: el modelo no dice nada de esos orígenes, y la equidad
se mide por el tamaño del destino (I3).

## Idempotencia (Playbook §5.3)

¿Repetir la preparación da la misma tabla? **sí**: reconstruct_rain dos veces igual; 2024-02 construido dos veces igual
