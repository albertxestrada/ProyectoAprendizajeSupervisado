# Auditoría P8 sobre los datos reales

Generado por `python -m auditorias.audit_p8` el 2026-12-01, con los CSV de `data/_publicacion`.

## Pronóstico archivado

- **Cobertura:** 20 hubs, 350,880 horas, de 2024-02-01 00:00 a 2026-01-31 23:00 UTC.
  Horas repetidas: 0. Horas que faltan dentro del periodo: 0.
- **Corrida:** 17 variables `_previous_day1`, el valor predicho 24 h antes de la hora válida.
  Fuera de `rain`, tienen 0 nulos.
- **Lluvia (H1):** 148,680 horas vacías, hasta el 2024-12-06 17:00 UTC;
  mismo corte en todos los hubs: sí. En las horas con dato,
  `|precipitation − showers − snowfall × 10/7 − rain|` tiene P99 0.0000 mm y máximo
  0.0000 mm. `reconstruct_rain()` rellena el hueco con esa identidad.
- **250 hPa (D4):** columnas `wind_direction_250hPa`, `wind_speed_250hPa`; con `_previous_day1`:
  ninguna. Son del mismo día y `join_forecast()` no las cruza por defecto.

## Cruce con los vuelos de hubs

7,098,968 vuelos que salen de los 20 hubs (24 meses de BTS).

| Medida | Vuelos |
|---|---|
| Con pronóstico en origen, a la hora de salida | 7,096,733 (99.97 %) |
| Con pronóstico en destino, a la hora de llegada | 2,906,984 (40.95 %) |
| Con destino en un hub | 2,908,368 (40.97 %) |
| Lados anulados porque su corrida era posterior a T_corte | 5 |
| Pronósticos usados con corrida posterior a T_corte | 0 |

**Sin fuga:** de los pronósticos cruzados, el de corrida más tardía se emitió
0.5 h antes de T_corte (T_corte = salida − 4 h).
Los anulados son vuelos con más de ~20 h programadas entre salida y llegada.

Detalle por mes en `results/tables/p8_forecast_join_by_month.csv`.
