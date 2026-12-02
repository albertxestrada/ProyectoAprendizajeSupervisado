# Auditoría P7 sobre los datos reales

Generado por `python -m auditorias.audit_p7` el 2026-12-02.
Datos: 24 meses de BTS (2024-02 a 2026-01). Objetivo: los
7,098,968 vuelos que salen de los 20 hubs. Horario con el que se cuenta, sumado
mes a mes (los bordes se repiten en dos meses): 15,839,558 vuelos programados
(todos los orígenes, 229,619 cancelados incluidos).

**Hecho cuando.** El conteo se hizo sobre el dataset sin filtrar y la aserción
de `add_scheduled_congestion()` pasó en todos los meses: cada vuelo objetivo
está en el horario y se cuenta a sí mismo.

| Atajo | Vuelos con algún conteo distinto |
|---|---|
| Contar después de quitar los cancelados (fuga) | 2,364,254 (33.30 %) |
| Contar sin los bordes de los meses vecinos | 35,066 (0.49 %) |

Contar solo con vuelos que salen de hubs (D5) baja la congestión media en
destino de 32.2 a 19.3 vuelos por hora.

**Tiempo de cálculo:** 7 s para los 24 meses.

### Distribución (muestra de vuelos de hubs)

| Variable | Media | P10 | Mediana | P90 | P99 |
|---|---|---|---|---|---|
| `scheduled_departures_hour_origin` | 37.5 | 15 | 32 | 68 | 89 |
| `scheduled_arrivals_hour_origin` | 31.2 | 9 | 26 | 63 | 87 |
| `hour_congestion_origin` | 68.7 | 31 | 59 | 121 | 159 |
| `scheduled_departures_hour_dest` | 14.6 | 0 | 9 | 37 | 73 |
| `scheduled_arrivals_hour_dest` | 17.6 | 2 | 12 | 40 | 80 |
| `hour_congestion_dest` | 32.2 | 3 | 22 | 76 | 139 |

Detalle por mes en `results/tables/p7_congestion_by_month.csv`.
