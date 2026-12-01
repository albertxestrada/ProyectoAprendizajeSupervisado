# Decisiones y hallazgos

Este documento recoge dos cosas: lo que ya se decidió y lo que se descubrió sobre los datos, cada una con su evidencia. Las entradas se añaden y no se borran. Si una decisión cambia, se añade una entrada nueva que la reemplaza, y la vieja queda marcada como «Reemplazada por …».

| Documento | Qué guarda | Cuándo sale algo |
|---|---|---|
| [PLAN.md · Decisiones abiertas](PLAN.md#10-decisiones-abiertas) | Lo que falta decidir | Al decidirse pasa aquí |
| [ESTADO.md · Hallazgos abiertos](ESTADO.md#hallazgos-abiertos) | Problemas por arreglar | Al arreglarse |
| Este documento | Lo decidido y cómo son los datos | Nunca: se reemplaza con otra entrada |

Las cifras salen de la captura `datos-v2` del 29-nov-2026, de feb-2024 a ene-2026. Los scripts que las miden todavía no están en el repositorio.

---

## Decisiones

### D1 · La publicación lleva los CSV crudos; el Parquet llega tras la limpieza

**2026-11-28 · decide Dylan**

- **Qué:** la publicación `datos-vN` lleva los CSV tal como los entrega cada fuente. El Parquet llegará con la capa curada, después del análisis exploratorio, la limpieza y la ingeniería de variables.
- **Por qué:** pasar a Parquet ya es transformar los datos. El crudo tiene que poder compararse con la fuente mediante los hashes del manifiesto.
- **Coste si es un error:** cargar 6,5 GB de CSV es más lento, y ese coste se paga en cada montaje.

### D2 · La captura nueva vive en `src/data/`; los scripts de antes no se tocan

**2026-11-28 · decide Dylan**

- **Qué:** la captura, el montaje, la comprobación y la carga están en `src/data/`, y sus pruebas en `tests/data/`. `src/data_loading.py` y `data/raw/download_data.py` siguen igual. `data/` guarda datos, no scripts.
- **Por qué:** las dos vías conviven mientras el equipo valida la nueva.
- **Coste si es un error:** hay dos formas de descargar que pueden divergir. Falta acordar con el equipo cómo conviven en `data/raw`.

### D3 · IEM: 28 campos, reportes rutinarios y especiales, trazas como 0,0001

**2026-11-28 · rama de captura de Dylan; puede revisarse en [P9](PLAN.md#p9--clima-observado-iem-asosmetar)**

- **Qué:** se piden los 28 campos por nombre, `report_type` 3 y 4 (METAR rutinario y SPECI especial) y `trace=T`. Al cargar, `T` se convierte en 0,0001 y `M` en NA.
- **Por qué:**
  - Con solo el reporte rutinario, MCO perdía meses enteros. Con 3 y 4 tiene entre 750 y 950 reportes al mes en los 24 meses.
  - `T` significa que llovió, pero menos de 0,01 pulgadas. Si se convierte en NA, se confunde «llovió poco» con «no se midió». En `p01i` hay 29.571 trazas, entre 258 (LAS) y 3.662 (DTW) por hub.
- **Diferencia con lo anterior:** `src/data_loading.py` convierte `T` en NA, así que los dos cargadores no dan lo mismo en `p01i`.
- **Coste si es un error:** 0,0001 es una cantidad convencional, no medida. Un modelo que use `p01i` como variable continua ve una lluvia mínima que nadie midió.

### D4 · Open-Meteo: pronóstico emitido la víspera

**2026-11-28 · decide Dylan; el viento a 250 hPa queda abierto en [P8](PLAN.md#p8--clima-pronóstico-archivado-open-meteo)**

- **Qué:** se piden 17 variables de superficie con el sufijo `_previous_day1`, que es el pronóstico emitido el día anterior. Se añade además el viento a 250 hPa del mismo día, por paridad con `download_data.py`.
- **Por qué:**
  - El pronóstico de la víspera es lo que se sabe al programar el vuelo, así que no adelanta información del futuro.
  - En el sondeo del 28-nov, los niveles de presión no existen con `previous_day1` en ningún modelo. Por eso el viento a 250 hPa solo puede ser del mismo día.
  - Siete variables vienen vacías en todo el periodo, con cualquier modelo, y se excluyen: `snow_depth`, `cloud_cover_low`, `cloud_cover_mid`, `cloud_cover_high`, `visibility`, `convective_inhibition` y `freezing_level_height`.
- **Abierto:** según P8, el viento a 250 hPa del mismo día adelanta información del futuro. Emilio decide si se quita o se cambia de fuente.
- **Coste si es un error:** si se queda, el modelo aprende con una información que no tendría al predecir.

### D5 · Los vuelos se cargan solo si salen de un hub

**2026-11-28 · decide Dylan; el criterio de la lista queda abierto en [PLAN.md · 10.1](PLAN.md#101-población-y-periodo)**

- **Qué:** `load_bts` se queda con los vuelos cuyo `Origin` está en `config.CORE_HUBS`. Son 7.098.968 salidas de 14,1 millones, unos 7,1 millones. Los CSV crudos no cambian: el filtro se aplica al leer, por trozos de 250.000 filas. Con `hubs=None` se cargan todos los orígenes.
- **Por qué:**
  - El clima solo existe para los 20 hubs (H5). Un vuelo que sale de otro aeropuerto no tiene clima de origen.
  - Con los dos febreros (`months=[2]`), el pico de memoria baja de 2,9 a 2,3 GiB, y el DataFrame, de 1,6 a 0,8 GiB.
  - Leer por trozos da lo mismo que leer el archivo entero: comprobado en los 23 archivos de `datos-v1`, mes a mes, en filas, columnas y tipos.
- **Cómo se comprueba:** `df.attrs["hubs"]` guarda, por mes, cuántas filas se leyeron, cuántas quedan y cuántas salen. Cada carga deja un solo mensaje de registro con los totales.
- **Límite:** los 24 meses juntos siguen sin caber en 8 GB, ni con el filtro. Conviene cargar por meses con `months=`.
- **Abierto:** la lista no son los 20 aeropuertos con más salidas. LGA, DCA y SLC tienen más que FLL, MIA y PHL, que sí están. Cambiarla lo decide el autor de `config.py`.
- **Sombra:** el modelo no dice nada de los aeropuertos pequeños.
- **Coste si es un error:** si el equipo quiere la población completa, basta `hubs=None`, pero esos vuelos no tienen clima de origen. Si cambia la lista, cambian los conteos de esta entrada y hay que capturar el clima de los hubs nuevos.

### D6 · Regresión consume Parquet limpio mediante contrato y lista blanca por familias

**2026-12-01 · decide Dylan; plan detallado en [PLAN_REGRESION.md](PLAN_REGRESION.md)**

- **Qué:** el paquete `src/regression/` no implementa limpieza, cruces temporales ni ingeniería de características. Exige recibir `splits/*.parquet` ya limpios desde preprocesamiento y valida la frontera en `src/regression/schema.py` e `io.py` con una lista blanca declarativa por familias (`numeric`, `ordinal`, `categorical` y `prob_*`) y un guardia explícito (`FORBIDDEN_POST_CUTOFF`) que rechaza cualquier variable posterior a $T - 4\text{ h}$. `load_all_splits` carga solo `train` y `val` por defecto para proteger el uso único de `test`.
- **Por qué:**
  - Preprocesamiento entregará primero datos limpios en Parquet mientras se completa la ingeniería de características (`P6–P10`). Tomar la intersección entre las columnas presentes y la lista blanca permite probar los modelos desde el primer Parquet limpio e incorporar automáticamente las variables nuevas cuando lleguen, sin reescribir código ni duplicar transformaciones de compañeros.
  - Como `splits/*.parquet` es compartido con clasificación (`04_classification`), columnas como `delay_label` pueden venir legítimamente en el archivo: el extractor las ignora y las excluye de `X`, pero falla en voz alta si entran crudos de fuga (`DepDelay`, `AirTime`, `CarrierDelay`, `Cancelled`, `Tail_Number`, `Div1*..Div5*`).
- **Cómo se comprueba:** 9 pruebas unitarias en `tests/regression/test_schema_io.py` sobre Parquets sintéticos con y sin ingeniería de características.
- **Coste si es un error:** si preprocesamiento bautiza una variable nueva con un nombre no contemplado en `DEFAULT_SCHEMA`, quedará fuera de `X` (registrada en `LoadedSplit.ignored_columns`) hasta añadir su nombre a la lista blanca o sincronizarla con `config.FEATURES_ALLOWED` (`P2`).

### D7 · Las ventanas crecientes de regresión dejan días calendario completos de colchón

**2026-12-01 · decide Dylan; alineado con [PLAN.md · 6.2](PLAN.md#62-partición-temporal) y [P12](PLAN.md#p12--partición-temporal-con-separación)**

- **Qué:** `ExpandingTemporalSplitter` (`src/regression/splits.py`) exige al menos `gap_days = 1` día calendario completo vacío entre `train_end` y `val_start` en cada bloque (por ejemplo, en `OFFICIAL_BLOCKS` el bloque 1 entrena hasta el `2024-11-29`, excluye el `2024-11-30` y valida del `2024-12-01` al `2025-01-31`), manteniendo las ventanas de validación contiguas entre sí y rechazando cualquier fecha posterior a `max_allowed_date` cuando se fija la frontera de desarrollo. Si el Parquet provisional cubre un periodo más corto, `build_expanding_blocks` reparte automáticamente el tramo tras el calentamiento inicial con el mismo colchón.
- **Por qué:**
  - Con `FlightDate` a medianoche, dos días consecutivos (`Nov 30` y `Dec 1`) parecen distar `1 day`, pero un vuelo a las `23:55` y otro a las `00:05` están a diez minutos y sus ventanas de retrasos recientes (`2 h` antes de $T - 4\text{ h}$) se cruzan. Dejar un día calendario completo garantiza más de `24 h` reales de separación incluso con marcas horarias UTC.
  - Al mantener contiguas las ventanas de validación $[v_{\text{start}, k}, v_{\text{end}, k}]$ y retroceder solo `train_end` un día antes de cada $v_{\text{start}, k}$, no se pierde ningún vuelo poscalentamiento al cruzar con `oof_probs.parquet` en `C7`/`I1`.
- **Cómo se comprueba:** 6 pruebas en `tests/regression/test_splits.py` sobre `OFFICIAL_BLOCKS`, rangos cortos desordenados, marcas `UTC` en borde de medianoche y bloqueo de fechas de `test`.
- **Coste si es un error:** en cada bloque el entrenamiento prescinde de las filas del día colchón previo a `val_start` (~0,2 % de un año y medio), pérdida despreciable frente a la garantía anti-fuga.

### D8 · RMSE como métrica principal (casos atípicos), MedAE como secundaria (centro) y exclusión de MAPE

**2026-12-01 · decide Dylan; ajusta el criterio de selección respecto a [PLAN.md · R3](PLAN.md#r3--métricas-y-cola-larga) e [I1](PLAN.md#i1--regresor-con-y-sin-probabilidades)**

- **Qué:** en `src/regression/metrics.py` y `src/evaluation.py` se establece `PRIMARY_METRIC = "rmse"` y `SECONDARY_METRIC = "median_ae"` (MedAE), seguidas de `mae`, `r2` y `mean_error` como reporte complementario, dejando `mape = NaN` siempre que exista algún valor real $\le 0$. `metrics_by_delay_bin` desglosa esas mismas métricas en cinco tramos semiabiertos disjuntos $(-\infty, 0)$, $[0, 15)$, $[15, 60)$, $[60, 180)$ y $[180, +\infty)$, `paired_block_comparison` mide $\Delta_k$ bloque a bloque y `bootstrap_metric_ci` calcula intervalos para `rmse`, `median_ae` o `mae`.
- **Por qué:**
  - En un problema dominado en un ~75–80 % por vuelos puntuales, optimizar solo `MAE` incentiva predicciones conservadoras pegadas a `0` que ignoran las grandes disrupciones. **RMSE** castiga cuadráticamente los casos atípicos de la cola —el caos aéreo que más perjudica al pasajero y donde más pueden aportar las probabilidades de causa de `I1`—, mientras que **MedAE** vigila de forma robusta el error típico en el centro sin contaminarse por valores extremos.
  - `ArrDelay` vale cero o es negativo en vuelos puntuales o adelantados: dividir por $|y|$ en `MAPE` explota ([S04]). Se conserva la clave con `NaN` y solo se calcula si todos los valores son estrictamente positivos.
  - Con intervalos semiabiertos $[a, b)$, el corte en `15.0` coincide con `ArrDel15` de BTS y la suma de los cinco tramos cuadra con el total; submuestrear los gráficos a `20.000` puntos e iterar el *bootstrap* vector a vector protege el límite de `8 GiB` de RAM.
- **Cómo se comprueba:** 8 pruebas en `tests/regression/test_metrics.py`, incluyendo un caso sintético con 9 vuelos centrales y 1 atípico severo que verifica cómo `MedAE` retiene el centro (`2 min`) mientras `RMSE` captura la cola (`> 63 min`).
- **Coste si es un error:** `RMSE` es más sensible a retrasos extremos aislados (p. ej. averías de muchas horas impredecibles a $T - 4\text{ h}$); leerlo siempre en pareja con `MedAE` y con la tabla de 5 tramos evita elegir un modelo inestable por un único valor extremo.

### D8 · RMSE como métrica principal (casos atípicos), MedAE como secundaria (centro) y exclusión de MAPE

**2026-12-01 · decide Dylan; ajusta el criterio de selección respecto a [PLAN.md · R3](PLAN.md#r3--métricas-y-cola-larga) e [I1](PLAN.md#i1--regresor-con-y-sin-probabilidades)**

- **Qué:** en `src/regression/metrics.py` y `src/evaluation.py` se establece `PRIMARY_METRIC = "rmse"` y `SECONDARY_METRIC = "median_ae"` (MedAE), seguidas de `mae`, `r2` y `mean_error` como reporte complementario, dejando `mape = NaN` siempre que exista algún valor real $\le 0$. `metrics_by_delay_bin` desglosa esas mismas métricas en cinco tramos semiabiertos disjuntos $(-\infty, 0)$, $[0, 15)$, $[15, 60)$, $[60, 180)$ y $[180, +\infty)$, `paired_block_comparison` mide $\Delta_k$ bloque a bloque y `bootstrap_metric_ci` calcula intervalos para `rmse`, `median_ae` o `mae`.
- **Por qué:**
  - En un problema dominado en un ~75–80 % por vuelos puntuales, optimizar solo `MAE` incentiva predicciones conservadoras pegadas a `0` que ignoran las grandes disrupciones. **RMSE** castiga cuadráticamente los casos atípicos de la cola —el caos aéreo que más perjudica al pasajero y donde más pueden aportar las probabilidades de causa de `I1`—, mientras que **MedAE** vigila de forma robusta el error típico en el centro sin contaminarse por valores extremos.
  - `ArrDelay` vale cero o es negativo en vuelos puntuales o adelantados: dividir por $|y|$ en `MAPE` explota ([S04]). Se conserva la clave con `NaN` y solo se calcula si todos los valores son estrictamente positivos.
  - Con intervalos semiabiertos $[a, b)$, el corte en `15.0` coincide con `ArrDel15` de BTS y la suma de los cinco tramos cuadra con el total; submuestrear los gráficos a `20.000` puntos e iterar el *bootstrap* vector a vector protege el límite de `8 GiB` de RAM.
- **Cómo se comprueba:** 8 pruebas en `tests/regression/test_metrics.py`, incluyendo un caso sintético con 9 vuelos centrales y 1 atípico severo que verifica cómo `MedAE` retiene el centro (`2 min`) mientras `RMSE` captura la cola (`> 63 min`).
- **Coste si es un error:** `RMSE` es más sensible a retrasos extremos aislados (p. ej. averías de muchas horas impredecibles a $T - 4\text{ h}$); leerlo siempre en pareja con `MedAE` y con la tabla de 5 tramos evita elegir un modelo inestable por un único valor extremo.

---

## Hallazgos

### H1 · La lluvia de la víspera falta diez meses de 2024, y se puede reconstruir

**2026-11-28**

- **Qué se vio:** `rain_previous_day1` está vacía del 2024-02-01 00:00 al 2024-12-06 17:00 UTC. Son 7.434 horas, el 42 % del periodo, con el mismo corte en los 20 hubs. Las demás variables de Open-Meteo no tienen nulos.
- **Por qué pasa:** la fuente no archivó esa variable antes del 6-dic-2024. Como el corte es idéntico en todos los hubs, no es un fallo de un aeropuerto.
- **Cómo se recupera:** en las horas con dato se cumple que `rain = precipitation − showers − snowfall × 10/7`, con un residuo menor de 0,01 mm en todos los hubs. La nieve viene en centímetros, y 7 cm equivalen a 10 mm de agua. Las tres variables están completas, así que la lluvia del hueco se reconstruye sin imputar.
- **Decisión:** la columna se conserva en crudo.
- **Riesgo:** si el análisis exploratorio la imputa sin leer esta entrada, se inventa diez meses de lluvia.

### H2 · En IEM, «M» no siempre significa que el dato falte

**2026-11-28**

- **Viento y fenómenos:** en `gust`, `peak_wind_gust`, `peak_wind_drct`, `peak_wind_time` y `wxcodes`, una «M» suele significar «no ocurrió». El METAR solo los informa cuando suceden. Imputarlos con la media inventa ráfagas y tormentas.
- **Nubes:** `skyl1` falta cuando el cielo está despejado, porque no hay capa que medir.
- **Campos casi vacíos:** `ice_accretion_1hr`, `ice_accretion_3hr`, `ice_accretion_6hr` y `snowdepth` vienen vacíos en más del 98 % de los reportes.

### H3 · La presión fiable es `alti`, no `mslp`

**2026-11-28**

- **Qué se vio:** `mslp` falta en el 15 % de los reportes, y hasta en el 39 % en MCO, el 23 % en DTW y el 21 % en PHL. `alti` está completa.
- **Qué implica:** las dos miden presión, así que para el análisis exploratorio la referencia es `alti`.

### H4 · Los huecos de IEM son cortos y casi siempre nocturnos

**2026-11-28**

- **Cuántos:** hay 16 huecos de más de 3 horas, repartidos en 11 hubs. Los otros 9 hubs no tienen ninguno.
- **El mayor:** MIA, el 2025-06-03, de 01:53 a 08:53 UTC. Son 7 horas, de noche en Miami.
- **Un corte de la fuente:** el 2025-09-24, de 01:53 a 05:53 UTC más o menos, faltan reportes a la vez en 7 hubs. Coinciden en la hora, así que el corte es de la fuente y no de los aeropuertos.

### H5 · El clima cubre 20 aeropuertos y los vuelos, 356

**2026-11-28 · la decisión está abierta en [PLAN.md · 10.1](PLAN.md#101-población-y-periodo)**

- **Qué se vio:** BTS trae 14,1 millones de vuelos con origen en 356 aeropuertos. Open-Meteo e IEM solo cubren los 20 hubs de `config.CORE_HUBS`.
- **Cuánto cubre hoy:**
  - Un hub es el origen del 50 % de los vuelos.
  - El 80 % de los vuelos toca un hub en el origen o en el destino.
  - El 21 % los toca en los dos.
  - Los aeropuertos más grandes fuera de los hubs son LGA (297.000 salidas), DCA (283.000), SLC (230.000) y BNA (206.000).
- **Qué costaría ampliarlo:**
  - En Open-Meteo, unas 34.000 unidades de cuota frente a unas 10.000 diarias gratis, es decir, de 3 a 4 días de captura.
  - En IEM, un mapa de IATA a ICAO para todos los aeropuertos, el `airports.csv` de B3.
  - Los husos horarios de [P4](PLAN.md#p4--horas-en-utc-para-todos-los-aeropuertos) para los 356 aeropuertos.
