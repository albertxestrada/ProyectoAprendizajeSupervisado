# Auditoría P4 y P5 sobre los datos reales

Generado por `python -m auditorias.audit_p4_p5` el 2026-12-02.
Datos: 24 meses de BTS en `data/raw/bts/` (2024-02 a 2026-01), 14,077,412 vuelos.
Tablas en `results/tables/p4_*.csv` y `results/tables/p5_*.csv`.

## P4 · Horas UTC

| Comprobación | Resultado |
|---|---|
| Filas con aeropuerto sin zona IANA | 0 (ninguno) |
| Filas en cuarentena temporal (cualquier motivo) | 0 (0.000 %) |
| `CRSArr_utc − CRSDep_utc` = `CRSElapsedTime` de BTS | 14,076,506 de 14,077,409; discrepan 903 (0.006 %) |
| Duración programada imposible (≤ 0 o > 19.5 h, D24) | 86 (0.001 %); van a la cuarentena de duración al congelar |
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
| Operados (no cancelados) | 13,872,975 |
| Cancelados (fuera de etiqueta) | 204,437 |
| Desviados (cuarentena) | 36,391 |
| Sin `ArrDelay` (cuarentena) | 1 |
| Retraso ≥ 15 sin minutos de causa (cuarentena) | 16 |
| Con etiqueta válida | 13,836,567 |

Cuadre: válidas + desviados + sin `ArrDelay` + sin causa = 13,872,975;
operados = 13,872,975. Cuadra.

Códigos de cancelación entre vuelos operados: ninguno.

### Frecuencias por clase

Cinco clases (D18). Fusionadas antes de contar: Delay_Security → Delay_Carrier: 6,244 vuelos.

| Clase | Vuelos | % |
|---|---|---|
| Delay_Carrier | 913,451 | 6.60 % |
| Delay_LateAircraft | 1,150,186 | 8.31 % |
| Delay_NAS | 785,691 | 5.68 % |
| Delay_Weather | 116,325 | 0.84 % |
| OnTime | 10,870,914 | 78.57 % |

### Empates de causa (A09)

Entre los 2,965,653 retrasos con causa, 19,769 (0.667 %) tienen
dos o más causas con el mismo máximo de minutos. En 19,743 (0.666 %)
las causas empatadas son de clases distintas tras la fusión de D18, así que la
clase la decide el orden de desempate (Carrier, Weather, NAS, Security,
LateAircraft) y no los datos.
