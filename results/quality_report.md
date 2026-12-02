# Informe de calidad (P14)

Generado por `python -m src.freeze` el 2026-12-02T08:05:17Z, sobre `data` (datos-v2),
meses 2024-02 a 2026-01. Commit `5599bdf217a9ae9bdb6181686924c3d4f034b28c`.
Reglas y decisión por lote en `results/tables/p14_scorecard.csv`; manifiesto de ejecución en `results/run_manifest.json`.

> Las ocho dimensiones son las habituales en calidad de datos; falta cotejarlas con el Playbook §1.4 (D15).

## Decisión por lote

| Mes | Conjunto | Vuelos operados | Decisión | Reglas que fallan |
|---|---|---|---|---|
| 2024-02 | desarrollo | 259,945 | **NOTIFICAR** | W4 (anterior) |
| 2024-03 | desarrollo | 293,855 | **ACEPTAR** | — |
| 2024-04 | desarrollo | 291,281 | **ACEPTAR** | — |
| 2024-05 | desarrollo | 303,752 | **ACEPTAR** | — |
| 2024-06 | desarrollo | 300,269 | **ACEPTAR** | — |
| 2024-07 | desarrollo | 305,748 | **ACEPTAR** | — |
| 2024-08 | desarrollo | 305,314 | **ACEPTAR** | — |
| 2024-09 | desarrollo | 293,560 | **ACEPTAR** | — |
| 2024-10 | desarrollo | 308,634 | **ACEPTAR** | — |
| 2024-11 | desarrollo | 289,405 | **ACEPTAR** | — |
| 2024-12 | desarrollo | 295,890 | **ACEPTAR** | — |
| 2025-01 | desarrollo | 267,203 | **ACEPTAR** | — |
| 2025-02 | test | 252,576 | **ACEPTAR** | — |
| 2025-03 | test | 298,965 | **NOTIFICAR** | W3 (1) |
| 2025-04 | test | 291,324 | **ACEPTAR** | — |
| 2025-05 | test | 301,438 | **ACEPTAR** | — |
| 2025-06 | test | 299,446 | **ACEPTAR** | — |
| 2025-07 | test | 306,508 | **ACEPTAR** | — |
| 2025-08 | test | 298,570 | **NOTIFICAR** | W3 (1) |
| 2025-09 | test | 281,616 | **ACEPTAR** | — |
| 2025-10 | test | 303,351 | **ACEPTAR** | — |
| 2025-11 | test | 279,987 | **NOTIFICAR** | W3 (1) |
| 2025-12 | test | 288,736 | **ACEPTAR** | — |
| 2026-01 | test | 262,722 | **NOTIFICAR** | W1 (0.9925), W3 (1), W4 ( siguiente) |

| Regla | Nivel | Qué comprueba |
|---|---|---|
| C1 | CRITICAL | Todo vuelo tiene zona horaria (P4) |
| C2 | CRITICAL | Operados + cancelados + desviados = vuelos de hubs (P5) |
| C3 | CRITICAL | Sin vuelos duplicados por clave |
| C4 | CRITICAL | Pronóstico en origen para ≥ 95 % de los vuelos (P8) |
| C5 | CRITICAL | METAR en origen para ≥ 95 % de los vuelos (P9) |
| W1 | WARNING | Pronóstico en origen para ≥ 99,5 % |
| W2 | WARNING | METAR en origen para ≥ 99,5 % |
| W3 | WARNING | Sin duraciones programadas de más de 19.5 h (H9) |
| W4 | WARNING | Meses vecinos disponibles para los bordes de P6 y P7 |
| W5 | WARNING | Ninguna variable de X fuera del destino con más del 1 % vacío |
| W6 | WARNING | Prevalencia de retraso entre 10 % y 40 % (H12) |
| W7 | WARNING | Vuelos retrasados sin causa ≤ 0,1 % de los operados (P5) |

Un lote en CUARENTENA no se congela. NOTIFICAR se congela y queda aquí avisado.

## Las ocho dimensiones

1. **Completitud.** Fuera del destino, la variable con más vacíos es `recent_delay_rate`
   (25.91 %); las de destino llegan al 60.5 %, porque solo hay clima
   para los 20 hubs (H5). Los vacíos se imputan dentro del `Pipeline` con train y se marcan (D14).
2. **Validez.** Las horas pasan a UTC con la zona de cada aeropuerto (P4); visibilidad y techo se recortan a
   sus topes (D11). 0 vuelos sin zona horaria.
3. **Unicidad.** 0 vuelos duplicados por clave
   (FlightDate, Reporting_Airline, Flight_Number_Reporting_Airline, Origin, Dest, CRSDep_utc).
4. **Consistencia.** En cada lote, operados + cancelados + desviados = vuelos de hubs (regla C2).
   Fuera del problema: 99,735 cancelados y 19,138 desviados.
5. **Exactitud.** 4 vuelos con más de
   19.5 h programadas: errores de horario de BTS (H9).
6. **Actualidad.** Nada posterior a T_corte: pronóstico predicho 24 h antes (P8), METAR estrictamente anterior
   al corte (P9; P99 de antigüedad en origen: 59 min) y
   ventana de retrasos que termina en el corte (P6). Las pruebas lo comprueban.
7. **Cobertura.** Pronóstico en origen para el 99.97 % de los vuelos y METAR
   para el 100.00 %; en destino, pronóstico para el
   41.0 %.
8. **Representatividad.** La población son las salidas desde los 20 hubs (D5): 7,098,968 vuelos de
   14,077,412 leídos (50.4 %). Los
   aeropuertos medianos y pequeños quedan fuera (H14). Prevalencia por mes de entrenamiento: 2024-02 17.3 %, 2024-03 23.0 %, 2024-04 20.9 %, 2024-05 28.8 %, 2024-06 27.7 %, 2024-07 32.4 %, 2024-08 26.3 %, 2024-09 16.9 %, 2024-10 14.0 %, 2024-11 15.9 %, 2024-12 21.7 %, 2025-01 19.6 %.
