# Auditoría P12 sobre los datos reales

Generado por `python -m auditorias.audit_p12` el 2026-12-01, con los CSV de `data/raw`.
Población: vuelos que salen de los 20 hubs (D5), 7,098,968 en los 24 meses. Prevalencia: proporción de
vuelos operados con `ArrDelay ≥ 15`. Fechas inclusivas, por día local de salida (`FlightDate`).

| Corte | Entrena | Vuelos | Prevalencia | Evalúa | Vuelos | Prevalencia |
|---|---|---|---|---|---|---|
| corte_1 | 2024-02-01 → 2024-03-30 | 549,083 | 20.4 % | 2024-04-01 → 2024-04-30 (validacion) | 293,901 | 20.9 % |
| corte_2 | 2024-02-01 → 2024-06-29 | 1,457,588 | 23.7 % | 2024-07-01 → 2024-07-31 (validacion) | 316,967 | 32.4 % |
| corte_3 | 2024-02-01 → 2024-09-29 | 2,382,240 | 24.4 % | 2024-10-01 → 2024-10-31 (validacion) | 311,703 | 14.0 % |
| corte_4 | 2024-02-01 → 2024-12-30 | 3,285,867 | 22.4 % | 2025-01-01 → 2025-01-31 (validacion) | 274,999 | 19.6 % |
| final | 2024-02-01 → 2025-01-30 | 3,560,107 | 22.2 % | 2025-02-01 → 2026-01-31 (test) | 3,529,657 | — |

Del test solo se cuentan los vuelos programados: cuántos se operaron y cuántos se retrasaron son resultados del test,
y se miden una sola vez, al final (I2).

**Días de pausa:** en cada corte, el día anterior a su evaluación no entra ni en su entrenamiento ni en su
evaluación: corte_1 2024-03-31 (9,888 vuelos); corte_2 2024-06-30 (10,130 vuelos); corte_3 2024-09-30 (10,539 vuelos); corte_4 2024-12-31 (8,445 vuelos); final 2025-01-31 (9,204 vuelos). Como los cortes crecen, ese día sí entra en el entrenamiento de los cortes siguientes.

**¿Basta un día de pausa?** En el año de entrenamiento, la etiqueta de un vuelo se conoce a la hora de salida
programada más la duración programada más el retraso de llegada. Con un día de pausa, tiene que conocerse antes de
48 h desde el inicio de su día de salida. De 3,505,735 vuelos con etiqueta,
32 la tienen más tarde (máximo: 67.1 h).

Tabla en `results/tables/p12_partition.csv`.
