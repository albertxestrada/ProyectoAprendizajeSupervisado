# Auditoría P12 sobre los datos reales

Generado por `python -m auditorias.audit_p12` el 2026-12-02, con los CSV de `data/raw`.
Población: vuelos que salen de los 20 hubs (D5), 7,098,968 en los 24 meses. Prevalencia: proporción de
vuelos operados con `ArrDelay ≥ 15`. Fechas inclusivas, por día local de salida (`FlightDate`).

| Corte | Entrena | Vuelos | Prevalencia | Evalúa | Vuelos | Prevalencia |
|---|---|---|---|---|---|---|
| corte_1 | 2024-02-01 → 2024-03-29 | 540,069 | 20.4 % | 2024-04-01 → 2024-04-30 (validacion) | 293,901 | 20.9 % |
| corte_2 | 2024-02-01 → 2024-06-28 | 1,448,026 | 23.6 % | 2024-07-01 → 2024-07-31 (validacion) | 316,967 | 32.4 % |
| corte_3 | 2024-02-01 → 2024-09-28 | 2,371,561 | 24.4 % | 2024-10-01 → 2024-10-31 (validacion) | 311,703 | 14.0 % |
| corte_4 | 2024-02-01 → 2024-12-29 | 3,275,627 | 22.4 % | 2025-01-01 → 2025-01-31 (validacion) | 274,999 | 19.6 % |
| final | 2024-02-01 → 2025-01-29 | 3,550,813 | 22.2 % | 2025-02-01 → 2026-01-31 (test) | 3,529,657 | — |

Del test solo se cuentan los vuelos programados: cuántos se operaron y cuántos se retrasaron son resultados del test,
y se miden una sola vez, al final (I2).

**Días de pausa (2):** en cada corte, los días anteriores a su evaluación no entran ni en su
entrenamiento ni en su evaluación: corte_1 2024-03-30 a 2024-03-31 (18,902 vuelos); corte_2 2024-06-29 a 2024-06-30 (19,692 vuelos); corte_3 2024-09-29 a 2024-09-30 (21,218 vuelos); corte_4 2024-12-30 a 2024-12-31 (18,685 vuelos); final 2025-01-30 a 2025-01-31 (18,498 vuelos). Como los cortes crecen, esos días sí entran en el entrenamiento de los
cortes siguientes.

**¿Basta la pausa? (aproximación en hora local)** En el año de entrenamiento, la etiqueta de un vuelo se conoce a la
hora de salida programada más la duración programada más el retraso de llegada. Con 2 día(s) de pausa,
tiene que conocerse antes de
72 h desde el inicio de su día de salida. De 3,496,667 vuelos con etiqueta,
0 la tienen más tarde (máximo: 67.1 h).

**Frontera exacta en UTC (A09).** En cada corte, la última etiqueta de entrenamiento
(`CRSArr_utc + ArrDelay`) tiene que conocerse antes del primer `T_corte_utc` de la evaluación. En el corte
final solo se usa la hora programada del test, no sus resultados.

| Corte | Última etiqueta de train (UTC) | Vuelo | Primer corte evaluado (UTC) | Margen | Vuelos que cruzan | Cumple |
|---|---|---|---|---|---|---|
| corte_1 | 2024-03-30 21:39 | G4 262 2024-03-29 DEN AVL | 2024-04-01 02:18 | 28.6 h | 0 | sí |
| corte_2 | 2024-06-29 23:04 | AA 10 2024-06-28 LAX JFK | 2024-07-01 00:29 | 25.4 h | 0 | sí |
| corte_3 | 2024-09-29 22:30 | AA 276 2024-09-28 SFO JFK | 2024-10-01 02:20 | 27.8 h | 0 | sí |
| corte_4 | 2024-12-30 23:36 | AA 1923 2024-12-29 DFW JAC | 2025-01-01 03:28 | 27.9 h | 0 | sí |
| final | 2025-01-31 00:21 | AA 2420 2025-01-28 IAH DFW | 2025-02-01 03:45 | 27.4 h | 0 | sí |

Tablas en `results/tables/p12_partition.csv` y `results/tables/p12_frontier.csv`.
