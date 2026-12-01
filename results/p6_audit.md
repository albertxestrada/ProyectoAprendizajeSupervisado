# Auditoría P6 sobre los datos reales

Generado por `python -m auditorias.audit_p6` el 2026-12-01.
Datos: 23 meses de BTS (2024-02 a 2025-12). Objetivo: los
6,822,786 vuelos que salen de los 20 hubs. Ventana: llegadas de la misma
aerolínea al origen en [T_corte − 2 h, T_corte), con todas las llegadas
(todos los orígenes, cancelados incluidos y la cola del mes anterior).

| Medida | Todas las llegadas | Solo llegadas desde hubs (D5) |
|---|---|---|
| Vuelos sin ningún vuelo en la ventana | 1,758,235 (25.77 %) | 2,622,245 (38.43 %) |
| Vuelos en la ventana, media | 13.92 | 4.24 |

Cargar solo los vuelos que salen de hubs deja fuera las llegadas desde
aeropuertos pequeños: la ventana se queda con 31 % de los vuelos.
Por eso P6 se calcula con `hubs=None` y el filtro va después.

**Señal:** entre vuelos operados con ventana, se retrasan el 41.0 % cuando la
mediana de la ventana es ≥ 15 min y el 24.6 % cuando es < 15 min.

**Tiempo de cálculo:** 104 s para los 23 meses.

### Distribución (muestra de vuelos con ventana)

| Variable | Media | P10 | Mediana | P90 | P99 |
|---|---|---|---|---|---|
| `recent_flight_count` | 18.76 | 2.00 | 12.00 | 46.00 | 91.00 |
| `recent_delay_median` | -5.66 | -19.00 | -9.00 | 10.00 | 60.00 |
| `recent_delay_rate` | 0.16 | 0.00 | 0.09 | 0.43 | 1.00 |

Detalle por mes en `results/tables/p6_recent_delays_by_month.csv`.
