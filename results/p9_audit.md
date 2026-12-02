# Auditoría P9 sobre los datos reales

Generado por `python -m auditorias.audit_p9` el 2026-12-02, con los CSV de `data/raw`.

## METAR de IEM

- **Cobertura:** 20 hubs, 406,792 reportes, de 2024-02-01 00:38 a 2026-01-31 23:56 UTC.
- **Duplicados (A06):** 36 reportes repiten estación y minuto; se conserva el más
  completo. En IEM hay 36 copias `MADISHF` (AUTO de MADIS); en `datos-v2` son justo las repetidas (H19).
- **Recortes:** 1 reportes con visibilidad mayor de 10 millas, y 596
  capas de nubes por encima de 30,000 ft. Quedan en el tope.
- **Cielo:** 49 reportes sin informe de cielo (techo vacío); el 44.6 % no tiene
  capa BKN, OVC ni VV (techo ilimitado).

## Cruce con los vuelos de hubs

7,098,968 vuelos que salen de los 20 hubs (24 meses de BTS). Para cada lado, el último
METAR estrictamente anterior a T_corte, como mucho 4 h antes.

| Medida | Vuelos |
|---|---|
| Con METAR en origen | 7,098,844 (100.00 %) |
| Con METAR en destino | 2,908,305 (40.97 %) |
| Con destino en un hub | 2,908,368 (40.97 %) |

**Hecho cuando:** `join_metar()` comprueba que todo reporte usado es anterior a T_corte;
pasó en los 24 meses.

**Antigüedad del reporte en origen:** mediana 27 min, P90 53 min,
P99 59 min, máximo 240 min.

### Ausencias en origen (`_was_missing`)

| Variable | Vuelos sin valor |
|---|---|
| `drct` | 3.72 % |
| `sknt` | 0.04 % |
| `p01i` | 0.01 % |
| `alti` | 0.01 % |
| `vsby` | 0.01 % |
| `dwpf` | 0.01 % |
| `relh` | 0.01 % |
| `tmpf` | 0.00 % |

### Señal (vuelos operados con METAR en origen)

| Condición en origen | Vuelos | Se retrasan si se da | Si no |
|---|---|---|---|
| Techo < 1.000 ft | 367,317 | 28.2 % | 22.8 % |
| Visibilidad < 3 millas | 187,551 | 36.5 % | 22.7 % |
| Tormenta (TS) | 49,696 | 58.5 % | 22.8 % |

Detalle por mes en `results/tables/p9_metar_join_by_month.csv`; señal en `results/tables/p9_signal.csv`.
