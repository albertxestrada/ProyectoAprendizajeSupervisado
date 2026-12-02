# Auditoría P4 y P5 sobre los datos reales

Generado por `python -m auditorias.audit_p4_p5` el 2026-12-01.
Datos: 23 meses de BTS en `data/raw/bts/` (2024-02 a 2025-12), 13,533,409 vuelos.
Tablas en `results/tables/p4_*.csv` y `results/tables/p5_*.csv`.

## P4 · Horas UTC

| Comprobación | Resultado |
|---|---|
| Filas con aeropuerto sin zona IANA | 0 (ninguno) |
| Filas en cuarentena temporal (cualquier motivo) | 0 (0.000 %) |
| `CRSArr_utc − CRSDep_utc` = `CRSElapsedTime` de BTS | 13,532,514 de 13,533,406; discrepan 892 (0.007 %) |
| Muestra de 20: salida UTC igual a la de `datetime` + `zoneinfo` | 20 de 20 |
| Muestra de 20: duración UTC igual a `CRSElapsedTime` | 20 de 20 |

`CRSElapsedTime` lo publica BTS y no se usa en la conversión, así que es una
comprobación independiente de las zonas horarias de origen y destino.
Las discrepancias están en `p4_elapsed_mismatches.csv`.

La muestra (`p4_utc_sample_20.csv`) cubre: alaska, aleatorio, arizona_sin_dst, cruza_medianoche, dia_cambio_hora, hawaii, salida_2400, territorio.
Falta que una persona la revise y rellene `revisado_por`.

## P5 · Etiquetas

| Grupo | Vuelos |
|---|---|
| Operados (no cancelados) | 13,354,607 |
| Cancelados (fuera de etiqueta) | 178,802 |
| Desviados (cuarentena) | 35,245 |
| Sin `ArrDelay` (cuarentena) | 1 |
| Retraso ≥ 15 sin minutos de causa (cuarentena) | 16 |
| Con etiqueta válida | 13,319,345 |

Cuadre: válidas + desviados + sin `ArrDelay` + sin causa = 13,354,607;
operados = 13,354,607. Cuadra.

Códigos de cancelación entre vuelos operados: ninguno.

### Frecuencias por clase

| Clase | Vuelos | % |
|---|---|---|
| Delay_Carrier | 871,160 | 6.54 % |
| Delay_LateAircraft | 1,112,386 | 8.35 % |
| Delay_NAS | 758,041 | 5.69 % |
| Delay_Security | 6,049 | 0.05 % |
| Delay_Weather | 110,542 | 0.83 % |
| OnTime | 10,461,167 | 78.54 % |
