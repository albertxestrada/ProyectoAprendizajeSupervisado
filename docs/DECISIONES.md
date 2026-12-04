# Decisiones y hallazgos

Este documento recoge dos cosas: lo que ya se decidió y lo que se descubrió sobre los datos, cada una con su evidencia. Las entradas se añaden y no se borran. Si una decisión cambia, se añade una entrada nueva que la reemplaza, y la vieja queda marcada como «Reemplazada por …».

| Documento | Qué guarda | Cuándo sale algo |
|---|---|---|
| [PLAN.md · Decisiones abiertas](PLAN.md#10-decisiones-abiertas) | Lo que falta decidir | Al decidirse pasa aquí |
| [ESTADO.md · Hallazgos abiertos](ESTADO.md#hallazgos-abiertos) | Problemas por arreglar | Al arreglarse |
| Este documento | Lo decidido y cómo son los datos | Nunca: se reemplaza con otra entrada |

Las cifras salen de la captura `datos-v2` del 29-nov-2026, de feb-2024 a ene-2026. H6 a H10 se reproducen con `python -m auditorias.audit_p4_p5`, `audit_p6`, `audit_p7`, `audit_p8` y `audit_p9`; los hallazgos anteriores, todavía no.

---

## Decisiones

### D1 · La publicación lleva los CSV crudos; el Parquet llega tras la limpieza

**2026-11-28 · decide Dylan**

- **Qué:** la publicación `datos-vN` lleva los CSV tal como los entrega cada fuente. El Parquet llegará con la capa curada, después del análisis exploratorio, la limpieza y la ingeniería de variables.
- **Por qué:** pasar a Parquet ya es transformar los datos. El crudo tiene que poder compararse con la fuente mediante los hashes del manifiesto.
- **Coste si es un error:** cargar 6,5 GB de CSV es más lento, y ese coste se paga en cada montaje.

### D2 · La captura nueva vive en `src/data/`; los scripts de antes no se tocan

**2026-11-28 · decide Dylan · Reemplazada por [D9](#d9--una-sola-vía-de-descarga-y-carga-srcdata)**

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

**2026-11-28 · decide Dylan; el viento a 250 hPa se cierra en [D16](#d16--fuera-el-viento-a-250-hpa-cierra-lo-abierto-en-d4)**

- **Qué:** se piden 17 variables de superficie con el sufijo `_previous_day1`, que es el pronóstico emitido el día anterior. Se añade además el viento a 250 hPa del mismo día, por paridad con `download_data.py`.
- **Por qué:**
  - El pronóstico de la víspera es lo que se sabe al programar el vuelo, así que no adelanta información del futuro.
  - En el sondeo del 28-nov, los niveles de presión no existen con `previous_day1` en ningún modelo. Por eso el viento a 250 hPa solo puede ser del mismo día.
  - Siete variables vienen vacías en todo el periodo, con cualquier modelo, y se excluyen: `snow_depth`, `cloud_cover_low`, `cloud_cover_mid`, `cloud_cover_high`, `visibility`, `convective_inhibition` y `freezing_level_height`.
- **Abierto:** según P8, el viento a 250 hPa del mismo día adelanta información del futuro. Emilio decide si se quita o se cambia de fuente. **Cerrado en D16:** se quita.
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

### D6 · `LEAKAGE_COLUMNS` documenta el esquema crudo, no selecciona predictores

**2026-12-01 · revisión del proyecto**

- **Qué:** `config.LEAKAGE_COLUMNS` reúne los 159 nombres únicos de columna de los CSV crudos publicados: BTS, IEM y Open-Meteo. Cada entrada anota su significado, riesgo temporal respecto a T−4 h y redundancias semánticas, con una recomendación de qué representación conservar.
- **Criterio temporal:** `FUGA` indica un resultado posterior al corte; `NO FUGA`, información disponible antes del corte; `CONDICIONAL`, una observación o corrida que solo se puede usar después de comprobar su marca de tiempo o emisión.
- **Redundancia:** las notas identifican solapamientos por definición, no duplicados demostrados ni correlaciones medidas. Las correlaciones se comprueban solo con train antes de eliminar variables.
- **Uso en el modelo:** esta lista es un inventario para auditar el esquema. La selección de predictores sigue la lista blanca `FEATURES_ALLOWED` de P2; estar en `LEAKAGE_COLUMNS` no basta para decidir inclusión o exclusión.
- **Consecuencia para la carga:** `load_bts(drop_leakage=True)` elimina las columnas de BTS que coinciden con esta lista. Como el inventario ahora incluye todo el encabezado BTS, usar `drop_leakage=False` para conservar los datos al construir etiquetas y preparar el conjunto de variables.
- **Implementado en P2:** `drop_leakage=True` ya no elimina por el inventario negro completo. Los dos cargadores BTS conservan únicamente las columnas presentes en `FEATURES_ALLOWED`, preservando el orden original del archivo y dejando fuera objetivos y resultados operativos.

### D7 · Horas UTC: zona de `airports.csv` y regla fija en el cambio de hora

**2026-12-01 · decide Camilo, en [P4](PLAN.md#p4--horas-en-utc-para-todos-los-aeropuertos)**

- **Qué:** `convert_crs_to_utc` localiza cada hora programada con la zona IANA del aeropuerto que da `data/reference/airports.csv`. En la hora que se repite al volver al horario de invierno (noviembre) toma la hora estándar (`ambiguous=False`, la segunda vez que el reloj marca esa hora). Una hora que no existe al adelantar el reloj (marzo) se desplaza hacia delante (`nonexistent="shift_forward"`).
- **Nombres:** solo quedan `CRSDep_raw` / `CRSDep_utc`, `CRSArr_raw` / `CRSArr_utc` y `T_corte_utc`. Los alias `dep_datetime_utc`, `arr_datetime_utc`, `prediction_time_utc` y `pred_datetime_utc` se retiraron.
- **Por qué:** BTS da la hora local sin decir si es la primera o la segunda vez que el reloj la marca, así que hace falta una regla fija y conocida. Con cualquiera de las dos el error máximo es de una hora y solo en esa franja; lo importante es que sea siempre la misma.
- **Cuántos vuelos afecta:** solo los programados entre la 1:00 y la 1:59 locales de los dos domingos de noviembre, y entre las 2:00 y las 2:59 de los dos de marzo.
- **Coste si es un error:** esos vuelos tienen una hora de diferencia en `CRSDep_utc` y en `T_corte_utc`, y el cruce con el clima puede tomar la observación de una hora antes o después.

### D8 · Ventana de retrasos: llegada real reconstruida y NaN si está vacía

**2026-12-01 · decide Camilo, en [P6](PLAN.md#p6--ventana-de-retrasos-recientes)**

- **Qué:** para un vuelo con aerolínea A, origen O y corte T, la ventana son los vuelos de A con llegada programada a O en [T − 2 h, T). Cada uno aporta su `ArrDelay` si había aterrizado en T, y si no, `T − CRSArr_utc`. La hora de aterrizaje se reconstruye como `CRSArr_utc + ArrDelay`, que es la definición de `ArrDelay` en BTS. Cancelados, desviados y vuelos sin `ArrDelay` cuentan siempre como no llegados.
- **Ventana vacía:** `recent_flight_count = 0`, y la mediana y la proporción quedan en NaN. Se imputan en el `Pipeline` (P13), solo con train.
- **Llegadas:** la función recibe por separado los vuelos objetivo y las llegadas (`arrivals=`). Las llegadas son todos los vuelos del mes con `hubs=None`, cancelados incluidos, más la cola del mes anterior.
- **Por qué:**
  - La versión anterior usaba el `ArrDelay` final de cualquier vuelo no cancelado, aunque aterrizara después del corte. Era fuga: BTS no trae una columna de hora real en UTC, y el filtro por `arr_actual_utc` nunca se activaba.
  - Con 0 en lugar de NaN, «no había vuelos» se confundía con «todos llegaron a su hora».
  - Con la carga por hubs (D5), la ventana solo ve el 31 % de las llegadas (H7).
- **Coste si es un error:** si `ArrDelay` tuviera errores, la hora reconstruida también; afecta solo a si un vuelo cuenta como llegado o como acumulado.

### D9 · Una sola vía de descarga y carga: `src/data/`

**2026-12-01 · decide Camilo, al cerrar [P8](PLAN.md#p8--clima-pronóstico-archivado-open-meteo); reemplaza a D2**

- **Qué:** se retiran `data/raw/download_data.py` y `src/data_loading.py`. Se descarga con `python -m src.data capture` o se monta con `mount`, y se carga con `src/data/load.py`. `validate_features()` pasa a `src/data/load.py`, y `load_bts(drop_leakage=True)` la aplica.
- **Por qué:**
  - Las dos vías ya divergían. `download_data.py` pedía el viento del mismo día, tragaba errores con `except Exception` y había perdido el arreglo `ca4814b` (imports y fechas). `src/data_loading.py` no leía el formato de `datos-v2` y convertía la traza `T` en NA, en contra de D3.
  - `join_forecast()` (P8) espera las columnas de `src/data/load.py`: `timestamp_utc` y `airport`.
  - Con un solo cargador, `ca4814b` deja de bloquear la fusión de `camilo_branch` (B9).
- **Coste si es un error:** quien tenga en `data/raw` el formato anterior (`wind_250hPa_2024.csv`, `asos_metar_2024.csv`) ya no puede leerlo; tiene que montar `datos-v2`.

### D10 · Convención de nombres y lista blanca de X

**2026-12-01 · decide Camilo, en [P2](PLAN.md#p2--lista-blanca-de-variables); cambia en parte D6 y D9**

- **Qué:** `FEATURES_ALLOWED` lista las variables de X tal como salen del flujo, no las columnas crudas. `FEATURE_AVAILABILITY` (`config.py`) da, para cada una, su momento de disponibilidad respecto a T_corte. Son 57: 5 de BTS tal cual (`Reporting_Airline`, `Origin`, `Dest`, `CRSElapsedTime`, `Distance`), 9 de calendario y ruta, 3 de P6, 6 de P7 y 34 de P8.
- **Nombres:** snake_case sin unidades, con el lado al final: `{variable}_{fuente}_{lado}`, con lado `origin` o `dest` y fuente `previous_day1` (P8) o `metar` (P9). Los indicadores de ausencia son `{columna}_was_missing`. Las columnas de BTS que entran tal cual conservan su nombre crudo. P7 se renombró para seguirla (`hour_congestion_origin`, antes `origin_hour_congestion`).
- **Fuera de X:** claves y horas (`FlightDate`, `CRSDepTime`, `CRSDep_utc`, `T_corte_utc`, `timestamp_utc`, `station`…), etiquetas, nombres de ciudad y estado (redundantes con `Origin`/`Dest`) y `Flights` (siempre 1). El viento a 250 hPa y el viento de cara quedan fuera mientras D4 siga abierta.
- **Carga:** `load_bts(drop_leakage=True)` deja las columnas crudas del horario publicado (`BTS_PRE_CUTOFF_COLUMNS`), que no son X. Sustituye lo dicho en D6 («conservan las columnas de `FEATURES_ALLOWED`») y en D9 («`load_bts(drop_leakage=True)` la aplica»).
- **Cómo se comprueba:** `select_features()` saca X en el orden de la lista y falla si falta una variable. `tests/test_features.py` comprueba que la lista cubre lo que produce el código, que ninguna clave ni etiqueta está en ella, que cada variable declara su disponibilidad y que los nombres siguen la convención. Con mar-2025 real: 298.965 vuelos × 57 variables.
- **Coste si es un error:** una variable nueva no entra en X hasta que se añade a `FEATURE_AVAILABILITY` con su momento de disponibilidad. Es a propósito, pero hay que recordarlo en P9 y P10.

### D11 · Clima observado: qué reporte y qué variables

**2026-12-01 · decide Camilo, en [P9](PLAN.md#p9--clima-observado-iem-asosmetar) (responsable Emilio: puede revisarlo)**

- **Qué reporte:** en origen y en destino, el último METAR **estrictamente anterior** a T_corte, como mucho 4 h antes (`METAR_TOLERANCE_H`). En destino también se usa el del corte, no el de la hora de llegada, porque a las T−4 h ese reporte aún no existe. Un reporte justo a la hora del corte no se usa: tarda unos minutos en difundirse.
- **Variables por lado** (25, nombres según D10):
  - `tmpf`, `dwpf`, `relh`, `sknt`, `drct`, `alti`, `vsby` y `p01i`, cada una con su `_was_missing`. Va `alti` y no `mslp` (H3). `vsby` se recorta a 10 millas, el máximo que informa un METAR.
  - `gust`: si no se informa, el viento sostenido. En el METAR la racha solo aparece cuando la hay (H2).
  - `ceiling_ft`: la capa más baja BKN, OVC o VV; sin ninguna, 30.000 ft (techo ilimitado), que es también el tope. Sustituye a `skyc1` como techo, que era un error del contrato.
  - `sky_cover`: ordinal CLR/FEW/SCT/BKN/OVC/VV = 0…5, el máximo de las cuatro capas.
  - `wx_thunder`, `wx_rain`, `wx_snow`, `wx_freezing` y `wx_obscuration`, sacados de `wxcodes`. Si está vacío, es 0: no hubo fenómeno (H2).
  - `metar_age_min`: minutos entre el reporte y el corte.
- **Fuera:** `mslp` (H3), `feel` (derivada de otras), el texto `metar`, los campos de hielo y `snowdepth` (vacíos en más del 99 %), y `peak_wind_*` (redundantes con `gust`). `skyc2`–`skyc4` y `skyl*` quedan resumidos en `ceiling_ft` y `sky_cover`.
- **Sin reporte en la tolerancia, o aeropuerto sin IEM:** las variables quedan vacías y los `_was_missing` en 1. La fila no se borra; P13 imputa con train.
- **Coste si es un error:** el tope de 30.000 ft y el «sin racha = viento sostenido» son convenciones. Un modelo lineal puede leer el tope como una altura real.

### D12 · Tabla de aeropuertos: OurAirports y tamaño FAA por salidas

**2026-12-01 · decide Camilo, en [B3](PLAN.md#b3--una-sola-fuente-de-aeropuertos) y [P10](PLAN.md#p10--variables-de-calendario-y-ruta)**

- **Qué:** `python -m src.data.reference` completa `data/reference/airports.csv` para los 356 aeropuertos de BTS.
  - ICAO y coordenadas: de [OurAirports](https://davidmegginson.github.io/ourairports-data/airports.csv), de dominio público, versión del 1-dic-2026 (SHA-256 `e58eba02…3af923`). Se cruza por código IATA (355 aeropuertos) y, si no aparece, por el identificador «K» + IATA. Solo PBI necesita ese segundo cruce: OurAirports ya lo lista como DJT, pero su identificador sigue siendo `KPBI`.
  - Los 20 hubs conservan sus coordenadas, que difieren como mucho 0,006° de OurAirports: con ellas se capturó `datos-v2`, y cambiarlas alteraría las consultas del manifiesto.
  - Zona horaria, estado y ciudad no se tocan (P4).
- **Tamaño FAA:** los umbrales de 49 U.S.C. § 47102 (large ≥ 1 %, medium 0,25–1 %, small 0,05–0,25 %, nonhub < 0,05 % del total), aplicados a la cuota de **salidas en BTS de feb-2024 a ene-2025**. Salen 30 large (los 20 hubs más AUS, BNA, BWI, DAL, DCA, LGA, MDW, SAN, SLC y TPA), 42 medium, 91 small y 193 nonhub.
- **Por qué no la tabla oficial:** la FAA clasifica por embarques, pero su web rechaza las descargas automáticas (HTTP 403), así que no sería reproducible. Las salidas de BTS son un sustituto. Usar el primer año, que está dentro de train en las dos propuestas de P12, evita mirar el periodo de prueba.
- **En X:** `faa_size_origin` y `faa_size_dest`, ordinal nonhub 0, small 1, medium 2, large 3.
- **Coste si es un error:** salidas y embarques no son lo mismo (aviones de distinto tamaño, vuelos internacionales), así que algún aeropuerto puede caer en la categoría vecina. Si el equipo baja la tabla oficial a mano, basta con sustituir `faa_size` en la tabla.

### D13 · Partición: cuatro cortes que crecen y un año de test

**2026-12-01 · decide Camilo, en [P12](PLAN.md#p12--partición-temporal-con-separación) · Reemplazada en parte por [D26](#d26--dos-días-de-pausa-entre-entrenamiento-y-evaluación): la pausa pasa a dos días**

- **Qué:** la partición del PLAN (§6.2). Cuatro cortes que entrenan desde el 1-feb-2024 y validan abril, julio y octubre de 2024 y enero de 2025. El modelo final entrena del 1-feb-2024 al 30-ene-2025, y el test va del 1-feb-2025 al 31-ene-2026. Hay un día de pausa antes de cada validación y antes del test.
- **Descartada:** un solo corte, con entrenamiento de feb-2024 a ago-2025, validación sep–oct 2025 y test nov–dic 2025. Figuraba en el ESTADO como «las fechas del plan», pero no lo eran.
- **Por qué:**
  - La prevalencia cambia del 14 % al 32 % según el mes (H12). Validar en las cuatro estaciones elige modelos y umbrales que sirven todo el año. La opción descartada validaba en sep–oct, los meses más tranquilos, y medía solo nov–dic.
  - El test de un año completo incluye verano e invierno, lo que importa en un proyecto centrado en el clima.
  - El EDA y el tamaño FAA ya usan justo el año de entrenamiento.
- **Código:** las fechas están en `config.py`. `temporal_folds()` deriva las de cada corte y falla si algo se solapa; `split_fold()` parte un corte y `cv_splits()` da los índices para el `cv=` de scikit-learn.
- **Coste si es un error:** el modelo final solo ve 12 de los 24 meses, y el test llega hasta 12 meses después del último dato de entrenamiento, más que en la operación real, donde se reentrenaría cada mes (I6).

### D14 · Preprocesado: cinco ramas ajustadas solo con train

**2026-12-01 · decide Camilo, en [P13](PLAN.md#p13--transformaciones-dentro-de-un-pipeline); revisan Alberto y Dylan, que lo usan en C y R · Reemplazada en parte por [D25](#d25--preprocesado-por-tipo-de-variable-otros-garantizado-y-seis-controles-finales): ramas, codificador y controles**

- **Qué:** `src/pipeline.py`. `build_preprocessor()` es un `ColumnTransformer` con una rama por tipo de variable (`feature_groups()`), y `build_pipeline(modelo)` lo encadena con el modelo, así que con `cv=cv_splits(...)` todo se reajusta en cada corte.
  - **Categórica** (aerolínea, origen, destino y `weather_code`): `OneHotEncoder`. Los niveles con menos del 0,1 % de las filas de train (`RARE_CATEGORY_MIN_FREQ`) y los que train no vio van a «otros» (P10). `weather_code` es un código WMO: se trata como categoría, y su vacío es la categoría `sin_dato`.
  - **Numérica** (72): mediana de train y `StandardScaler`; `scale=False` lo omite para los árboles.
  - **Binaria** (28): un vacío vale 0. En `wx_*` significa que no hubo reporte, y su `_was_missing` ya lo marca.
  - **Circular** (4 direcciones de viento): seno y coseno, para que 359° y 1° queden juntos; un vacío vale 0.
  - **Indicadores** (2): falta el pronóstico de origen o de destino. Sin ellos, el 58 % de destinos sin clima quedaría con la mediana como si fuera un dato.
- **Salida:** 309 columnas en `float32`, sin nulos. Con `float64`, el año de entrenamiento no cabría en 8 GB.
- **Guardado:** `save_preprocessor()` / `load_preprocessor()` con joblib, en `models/preprocessor.joblib`; la carga comprueba que ya está ajustado.
- **Coste si es un error:** el umbral de niveles raros es una elección. Con 0,1 %, en mar-2024 quedan 137 de 298 destinos. Si C o R ven que «otros» se lleva demasiada señal, se baja.

### D15 · Calidad por lote mensual y congelación en Parquet

**2026-12-01 · decide Camilo con el equipo, en [P14](PLAN.md#p14--calidad-y-congelación-de-datos) (responsable Emilio: coteja las dimensiones con el Playbook)**

- **Qué:** `python -m src.freeze` recorre los meses. Para cada uno construye la tabla con la cadena P4–P10 (`src/dataset.py`, con los meses vecinos que piden P6 y P7), la evalúa y, si no queda en cuarentena, escribe `data/processed/splits/{desarrollo|test}_{AAAA-MM}.parquet` con claves, etiquetas y las variables de X en `float32`.
- **Por qué `desarrollo` y no `train`:** ese año contiene los cuatro cortes, con sus meses de validación y sus días de pausa. Llamarlo `train` invitaba a entrenar con él entero. Los cortes no se guardan aparte, porque duplicarían los datos unas cinco veces. `src.dataset.load_fold()` los saca por fecha con `split_fold()`, y el test solo se abre con `abrir_test=True` (cambio del 2-dic-2026).
- **Lote = mes.** Cinco reglas CRITICAL (zona horaria, balance de operados, cancelados y desviados, duplicados, y pronóstico y METAR en origen para al menos el 95 %) y siete WARNING (cobertura por debajo del 99,5 %, duraciones imposibles, meses vecinos que faltan, vacíos inesperados en X, prevalencia fuera de 10–40 % y retrasos sin causa). CUARENTENA si falla una CRITICAL, NOTIFICAR si solo fallan WARNING, ACEPTAR si no falla ninguna. Las reglas que miran resultados del vuelo solo se aplican a train.
- **Salidas:** `results/quality_report.md` (decisión por lote y ocho dimensiones), `results/tables/p14_scorecard.csv`, `results/decision_log.csv` (filas que quita cada paso, mes a mes) y `results/run_manifest.json` (commit, versión de datos, parámetros, entorno, y SHA-256 de entradas y salidas).
- **Ocho dimensiones:** completitud, validez, unicidad, consistencia, exactitud, actualidad, cobertura y representatividad. Son las habituales; falta cotejarlas con el Playbook §1.4, que no está en el repositorio.
- **Cuándo:** se congela ya con `datos-v2` y el clima de los 20 hubs, para que la fase 2 empiece (decisión del equipo del 1-dic-2026). Ampliar la captura a más aeropuertos (`datos-v3`) queda como ajuste posterior: si se hace, se vuelve a congelar con el mismo comando, y el manifiesto de ejecución distingue una congelación de la otra.
- **Coste si es un error:** si una regla CRITICAL es demasiado estricta, deja fuera un mes entero. El informe lo muestra, y el umbral se cambia en `src/quality.py` con una fila nueva en el registro.

> **D16 a D21 están decididas** (2-dic-2026), con la opción recomendada. Salen de [PLAN_v2 §5](PLAN_v2.md#5-decisiones-a-cerrar-antes-de-modelar) y de la [auditoría](AUDITORIA_BASE_Y_PREPROCESAMIENTO.md). Cada una dice qué cambia en el código; lo que falta aplicar figura en [ESTADO.md](ESTADO.md).

### D16 · Fuera el viento a 250 hPa; cierra lo abierto en D4

**2026-12-02 · decide el equipo, a propuesta de Emilio, en [P8](PLAN_v2.md#fase-1--preprocesamiento-ajustes-v2-sobre-p1p14) ([A03](AUDITORIA_BASE_Y_PREPROCESAMIENTO.md#a03--viento-a-250-hpa-del-mismo-día-fuga-temporal-abierta-en-d4-y-oportunidad-desaprovechada-con-viento-10-m))**

- **Qué:** el viento a 250 hPa deja de capturarse y de mencionarse como variable. Sale de `OPEN_METEO_HOURLY` y de la docstring de `src/data/sources.py`, de `PRESSURE_LEVEL_HPA` en `config.py` y del README (diagrama y tabla de fuentes). `add_headwind_component()` deja de suponer 250 hPa por defecto: pide las columnas de viento de forma explícita.
- **Qué se queda:** las dos entradas de `LEAKAGE_COLUMNS` (`wind_speed_250hPa`, `wind_direction_250hPa`). Ese inventario describe el esquema crudo publicado (D6), y los CSV de `datos-v2` sí traen esas columnas. Su nota pasa de `CONDICIONAL` a `FUGA`.
- **Por qué:**
  - Con `_previous_day1` no existen niveles de presión en ningún modelo (D4, H9). Lo único que hay es el valor del mismo día, y ese valor se conoce después de T_corte.
  - La alternativa, *Single Runs* (ECMWF IFS), no cubre febrero de 2024: habría que mover el inicio del periodo y rehacer los cortes de D13.
  - Hoy `join_forecast()` ya no lo cruza, así que quitarlo no cambia X ni los Parquet congelados. Solo borra la fuga de la captura y del README.
- **Aplicada:** `OPEN_METEO_HOURLY` queda con las 17 variables `_previous_day1`; `PRESSURE_LEVEL_HPA` desaparece de `config.py`; `add_headwind_component()` pide las columnas por nombre y `apply_all_features()` ya no la llama. La captura nueva pesa unas 89 unidades por aeropuerto en Open-Meteo, frente a 95. `datos-v2` no cambia: `check` compara bytes y SHA-256, no la consulta, y sus CSV siguen trayendo las dos columnas.
- **Coste si es un error:** se pierde el viento de crucero, que puede alargar o acortar vuelos largos de este a oeste. Lo cubre en parte el viento en superficie de D20.

### D17 · Población: se queda `datos-v2` con los 20 hubs, y el alcance se declara

**2026-12-02 · decide el equipo, a propuesta de Emilio, en [§5.1](PLAN_v2.md#5-decisiones-a-cerrar-antes-de-modelar) ([A02](AUDITORIA_BASE_Y_PREPROCESAMIENTO.md#a02--contradicción-de-población-20-hubs-faa_size_origin-constante--3-y-proxy-ilegalcon-fuga-de-faa_size)); cierra lo abierto en D5 y H5**

- **Qué:** la fase 2 empieza con `datos-v2`: vuelos que salen de los 20 hubs de `CORE_HUBS` hacia los 356 destinos. `faa_size_origin` sale de `FEATURES_ALLOWED`. La ficha de la Fase 0 (README, contrato y memoria) dice expresamente que el modelo no cubre los aeropuertos medium, small ni nonhub como origen.
- **Equidad:** I3 se mide por `faa_size_dest` (large, medium, small, nonhub), por hub de origen, por aerolínea, por mes y por franja horaria. La tabla de representatividad relativa (muestra frente a población) se publica aunque dé 0 en origen para los tres tamaños menores.
- **Por qué:**
  - Con 20 hubs, `faa_size_origin` vale 3 en todas las filas (H14): una columna sin varianza no aporta nada al modelo.
  - Ampliar la captura (`datos-v3`) costaría 3–4 días de cuota de Open-Meteo (H5), además de arreglar `sources.py` y congelar de nuevo. Mientras tanto C y R seguirían parados.
  - La Fase 0 del PLAN v1 prometía equidad para los aeropuertos pequeños de origen. Con esta población no se puede medir, y es mejor declararlo que dar una cifra vacía.
- **Aplicada en el código (2-dic, Camilo):** `faa_size_origin` sale de `FEATURE_AVAILABILITY` y, por tanto, de `FEATURES_ALLOWED`: X pasa de 109 a 108 variables. `add_airport_size()` solo calcula `faa_size_dest`. Una prueba en `tests/test_features.py` fija que el origen no está en la lista. Los Parquet congelados todavía traen la columna: sale al congelar otra vez (P14). Si se pasa a `datos-v3`, vuelve en esas dos líneas.
- **Relacionado, pero aparte:** el tamaño FAA se calcula hoy con las salidas del año de desarrollo (D12). Pasar a la tabla oficial de embarques FAA CY 2023 es B3 (Camilo) y no depende de esta decisión.
- **Coste si es un error:** si el profesor exige equidad para orígenes pequeños, no hay forma de medirla sin `datos-v3`. Hacerla después significa congelar otra vez y repetir C y R. El código ya lo admite (`hubs=None`, `python -m src.freeze`), pero gasta tiempo de calendario.

### D18 · `Delay_Security` se fusiona con `Delay_Carrier`: cinco clases

**2026-12-02 · decide el equipo, a propuesta de Emilio, en [§5.2](PLAN_v2.md#5-decisiones-a-cerrar-antes-de-modelar), [P5](PLAN_v2.md#fase-1--preprocesamiento-ajustes-v2-sobre-p1p14) y C6; cierra lo abierto en H6 y H13**

- **Qué:** el clasificador trabaja con cinco clases: `OnTime`, `Delay_Carrier`, `Delay_Weather`, `Delay_NAS` y `Delay_LateAircraft`. Un vuelo cuya causa dominante sea `SecurityDelay` se etiqueta como `Delay_Carrier`. El desempate de P5 no cambia. Cambian `CLASSIFICATION_LABELS` en `config.py` y el mapeo de `src/preprocessing.py`, y la clase original queda en una columna aparte para poder auditarla.
- **Por qué:**
  - Security es el 0,2 % de los retrasos: 1.921 vuelos en el año de desarrollo, unos 160 al mes (H13), y el 0,05 % de las etiquetas válidas (6.244 vuelos en 24 meses, H6). Hay meses de validación con tan pocos casos que su AUC-PR por clase sería ruido.
  - Fusionar niveles raros está en el temario [S03]. Se elige Carrier, como propone el plan, porque es la única de las cuatro que no es el tiempo, el sistema aéreo ni el avión anterior, y Security tampoco es ninguna de ellas.
  - Con cinco columnas, `oof_probs.parquet` y la media macro de C6 no arrastran una clase que nunca se aprende.
- **Aplicada en el código (2-dic, Camilo):** `CLASSIFICATION_LABELS` tiene cinco clases y `CAUSE_MERGES = {"Delay_Security": "Delay_Carrier"}` (`config.py`). `build_classification_label()` fusiona después del desempate: `cause_label` y `delay_label` llevan la clase del modelo, y `cause_label_original` la causa con las seis categorías. Esa columna viaja en los Parquet (`LABEL_COLUMNS`), nunca en X. `label_audit["merged_rows"]` cuenta los vuelos que cambian de clase, y `audit_p4_p5` lo saca por mes (`fusion_*`) y en el resumen. Hay una prueba en `tests/test_p3_preprocessing.py`. Los Parquet congelados siguen con seis clases hasta congelar otra vez (P14).
- **Coste si es un error:** las causas de seguridad (evacuar la terminal, volver a embarcar, colas de control de más de 29 minutos) no dependen de la aerolínea. Para el pasajero, «Carrier» sugiere que la aerolínea le debe algo. En ese 0,2 % la etiqueta le daría una expectativa falsa. Se declara en la memoria; si el equipo lo prefiere, la alternativa es mantener seis clases e informar en C6 de que Security no se aprende.

### D19 · `weather_code` se agrupa por significado WMO, no por frecuencia

**2026-12-02 · decide el equipo, a propuesta de Emilio, en [P8](PLAN_v2.md#fase-1--preprocesamiento-ajustes-v2-sobre-p1p14) y [P13](PLAN_v2.md#fase-1--preprocesamiento-ajustes-v2-sobre-p1p14) ([A05](AUDITORIA_BASE_Y_PREPROCESAMIENTO.md#a05--debilidades-graves-en-srcpipelinepy-p13-frente-al-playbook-32-42-43-5153-y-negocio)); cambia en parte D14**

- **Qué:** `weather_code_previous_day1_{lado}` se sustituye en X por `weather_group_previous_day1_{lado}`, que agrupa los códigos WMO que usa Open-Meteo:

  | Grupo | Códigos WMO |
  |---|---|
  | `despejado_nubes` | 0, 1, 2, 3 |
  | `niebla` | 45, 48 |
  | `llovizna` | 51, 53, 55 |
  | `engelante` | 56, 57, 66, 67 |
  | `lluvia` | 61, 63, 65, 80, 81, 82 |
  | `nieve` | 71, 73, 75, 77, 85, 86 |
  | `tormenta` | 95, 96, 99 |
  | `sin_dato` | vacío |

- **Por qué:** con `OneHotEncoder(min_frequency=0,1 %)` (D14), los códigos de tormenta (95–99), que son raros, acaban en «otros» junto con cualquier código poco frecuente. Así se pierde justo la señal que más retrasa: con tormenta en origen se retrasa el 58,5 % de los vuelos, frente al 22,8 % (H10). La agrupación es una regla fija y no aprende nada de los datos, así que puede ir antes de la partición. Separar la precipitación engelante tiene sentido porque obliga a deshelar los aviones.
- **Coste si es un error:** se pierde la intensidad dentro de cada grupo (lluvia débil frente a fuerte). La conserva en parte el `precipitation_previous_day1` continuo.
- **Aplicada en el código (2-dic, Emilio):** la tabla está en `WMO_WEATHER_GROUPS` (`config.py`) y la aplica `weather_group()` (`src/preprocessing.py`), que `join_forecast()` llama en cada lado después de anular las corridas posteriores al corte. Un código que no esté en la tabla hace fallar la función; un vacío queda NaN, y el pipeline lo codifica como `sin_dato` en la rama `clima_categorica`. En `FEATURE_AVAILABILITY`, `weather_group_previous_day1_{lado}` ocupa el sitio de `weather_code_previous_day1_{lado}` (`FORECAST_FEATURES`). El código crudo viaja en los Parquet como columna de auditoría (`AUDIT_COLUMNS` en `src/dataset.py`, como `cause_label_original` en D18), nunca en X: así se puede rehacer H26 y comprobar el grupo. Con jul-2024 real, los 13 códigos presentes caen cada uno en su grupo, y el preprocesado pasa de 337 a 279 columnas con los seis controles finales en verdadero. Pruebas en `tests/test_p8_forecast.py` (tabla, cruce, vacío y código desconocido), `tests/test_features.py` y `tests/test_p13_pipeline.py`. Los Parquet lo tendrán al congelar otra vez.

### D20 · Variables nuevas en la lista blanca

**2026-12-02 · decide el equipo, a propuesta de Emilio, en [P2](PLAN_v2.md#fase-1--preprocesamiento-ajustes-v2-sobre-p1p14), P6, P9 y P13; cambia en parte D10 y D11**

- **Qué entra en `FEATURES_ALLOWED`** (cada una con su disponibilidad en `FEATURE_AVAILABILITY`):
  - `recent_delay_was_missing`: 1 si la ventana de P6 está vacía. Es el 25,8 % de los vuelos (H7), y sin el indicador la mediana imputada se confunde con un dato real.
  - `has_ceiling_metar_{lado}`: 1 si hay capa BKN, OVC o VV. El 44,6 % de los reportes no la tiene (H10), y el tope de 30.000 ft de D11 lo lee un modelo lineal como una altura real.
  - `gust_excess_metar_{lado}` = `gust − sknt`. Como `gust` se rellena con `sknt` cuando no hay racha (D11), la diferencia aísla la racha de verdad.
  - En `METAR_WX_GROUPS`: `SQ` (turbonada) y `FC` (tromba o nube embudo), en un grupo nuevo `wx_severe`.
- **Aplicado en el código (2-dic, Camilo): `recent_delay_was_missing`.** Lo calcula `recent_delays()` como `recent_flight_count == 0`, la misma condición que deja la mediana y la proporción en NaN. Está en `FEATURE_AVAILABILITY` y en `RECENT_DELAY_FEATURES`, y el pipeline lo manda a la rama binaria por su sufijo. Dos pruebas en `tests/test_p6_recent_delays.py`: el indicador coincide con la mediana vacía y no cambia si se altera lo que pasa tras el corte. Los Parquet lo tendrán al congelar otra vez. **Pendiente (P9, Emilio):** `has_ceiling_metar_*`, `gust_excess_metar_*` y `wx_severe`.
- **Aplicado en el código (2-dic, Emilio): el resto.** `prepare_metar()` calcula `gust_excess = gust − sknt` (0 sin racha informada) y `has_ceiling` (1 con capa BKN, OVC o VV; NA sin informe de cielo, como `ceiling_ft`), y `METAR_WX_GROUPS` tiene el grupo `severe` con `SQ` y `FC`. Las tres están en `METAR_DERIVED`, así que `join_metar()` las cruza en origen y destino y entran en `FEATURE_AVAILABILITY` con la disponibilidad de P9. En el pipeline, `has_ceiling` y `wx_severe` van a la rama binaria y `gust_excess` a la de cola pesada. X pasa de 109 a 115 variables (con D19). Sobre los 24 meses de IEM: 100 reportes con SQ o FC, el 55,9 % con techo y el 16,0 % con racha informada; dos reportes dan `gust_excess` negativo, los dos de H23. Pruebas en `tests/test_p9_metar.py`, `tests/test_features.py` y `tests/test_p13_pipeline.py`. Los Parquet las tendrán al congelar otra vez.
- **Opcional, se mide antes de quedarse:** `headwind_10m_{lado}` y `crosswind_10m_{lado}`, con el viento en superficie `_previous_day1` proyectado sobre `flight_bearing` (reutiliza `add_headwind_component()`). Solo entra si mejora en los cuatro cortes.
- **Por qué:** cada variable corrige una convención de D8 o D11 que un modelo puede malinterpretar, y todas existen antes de T_corte.
- **Comprobación:** `tests/test_features.py` cubre las nuevas, y `FEATURES_ALLOWED ∩ FORBIDDEN_COLUMNS` queda vacío.
- **Coste si es un error:** más columnas (unas 8), todas baratas. Ninguna añade información posterior al corte.

### D21 · Probabilidades fuera de pliegue: mes a mes y expansivas desde abril de 2024

**2026-12-02 · decide el equipo, a propuesta de Emilio, en [§5.4](PLAN_v2.md#5-decisiones-a-cerrar-antes-de-modelar), C7 e I1**

- **Qué:** cada mes `m` de abr-2024 a ene-2025 se predice con un clasificador entrenado desde el 1-feb-2024 hasta el día anterior al último de `m − 1`. Es la misma pausa de `SPLIT_GAP_DAYS` que en D13. Son 10 entrenamientos con los hiperparámetros ya fijados en C3, sin búsqueda nueva en cada mes. En abril, julio, octubre y enero el modelo coincide con el del corte oficial. `oof_probs.parquet` guarda `FLIGHT_KEY`, una probabilidad por clase, `p_delay` y `oof_fold` (el mes con el que se entrenó).
- **Test:** sus probabilidades las da el clasificador final entrenado con los 12 meses.
- **Consecuencia para I1:** feb y mar de 2024 no tienen probabilidades, porque no hay pasado con el que entrenar. Por eso el corte 1 (que entrena con feb–mar y valida abril) no puede entrenar un regresor con probabilidades. **Δk se mide en los cortes 2, 3 y 4.** En los tres, las configuraciones sin y con probabilidades usan las mismas filas (abr-2024 en adelante), para que la diferencia sea pareada.
- **Por qué no la opción 1** (solo los cuatro meses de validación): el regresor del corte 2 aprendería con un solo mes (abril), y el del corte 4 con tres. Con la opción 2 aprende con 3, 6 y 9 meses, más parecido al modelo final.
- **Coste si es un error:** 10 entrenamientos del clasificador en lugar de 4. Además, el plan habla de cuatro cortes en I1 y aquí son tres; hay que decirlo así en la memoria, porque el corte 1 no se puede salvar sin usar el futuro.

### D22 · Cuarentena aparte y clave de negocio con `OriginAirportID`

**2026-12-02 · decide Camilo, en [A01](AUDITORIA_BASE_Y_PREPROCESAMIENTO.md#a01--filas-en-cuarentena-dentro-de-los-parquet-congelados-y-ausencia-de-artefacto-de-cuarentena) y [A04](AUDITORIA_BASE_Y_PREPROCESAMIENTO.md#a04--clave-de-negocio-incumplida-originairportid-ausente-y-control-de-unicidad-c3-permisivo) de la auditoría de Emilio; P5 y P14**

- **Cuarentena (A01):** los vuelos operados con `label_quarantine` (retrasados sin minutos de causa, u operados sin `ArrDelay`) ya no van a `splits/`. Van a `data/processed/quarantine.parquet`, junto con los que no tienen zona horaria (P4). Cada fila lleva `FLIGHT_KEY`, origen, destino, hora programada, mes, conjunto, paso (`P4 hora UTC` o `P5 etiqueta`) y motivo. La tabla se escribe siempre, aunque esté vacía, y se publica en la capa `curated` con su SHA-256.
- **Etiquetas sin vacíos:** la regla CRITICAL **C7** exige 0 vacíos en `ArrDelay`, `binary_delay` y `delay_label` en cada lote congelado. La columna `label_quarantine` deja de estar en los Parquet: lo que queda ya es limpio, y `load_fold()` se puede pasar a `fit()` sin filtrar.
- **W7:** cuenta los vuelos en cuarentena de etiqueta en número absoluto («7 de 279.987»), en lugar de una proporción redondeada que daba 0,0. Se aplica también al test, porque cuenta filas sin etiqueta válida, no cuántas se retrasan. La prevalencia (W6) sigue siendo solo de desarrollo. `decision_log.csv` tiene una fila «cuarentena de etiqueta» por mes.
- **Clave (A04):** `FLIGHT_KEY = (Reporting_Airline, Flight_Number_Reporting_Airline, FlightDate, OriginAirportID)` en `config.py`, la del PLAN §9 y del contrato. `OriginAirportID` y `DestAirportID` se cargan, viajan en los Parquet y en la cuarentena, y están en `BTS_PRE_CUTOFF_COLUMNS` (que tampoco tenía `Flight_Number_Reporting_Airline`). C7 de clasificación une `oof_probs.parquet` por esta clave.
- **Unicidad en dos niveles** (Playbook §3.3): **C3** exige 0 filas duplicadas exactas; **C6**, 0 conflictos de clave (filas que comparten `FLIGHT_KEY`). La clave anterior de C3 añadía `Dest` y `CRSDep_utc`, y con eso no veía un mismo vuelo con dos destinos. El informe cuenta además los conflictos entre todos los vuelos de hubs, cancelados incluidos (H20).
- **Coste si es un error:** si BTS repitiera la clave de forma legítima, por ejemplo un mismo número de vuelo saliendo dos veces el mismo día del mismo aeropuerto, C6 dejaría fuera el mes entero. Hoy no pasa en lo congelado (H20). Si pasara, se decide el criterio y se cambia la clave en el PLAN y en el contrato, no solo en el código.
- **Clave incompleta (H30, 3-dic, Emilio):** un vuelo al que BTS no le da algún campo de `FLIGHT_KEY` va a la cuarentena en P4 (`paso` = «P4 clave», `motivo` = `clave_incompleta`), sin inventar un ID; queda contado en `decision_log` («cuarentena de clave»). En los 24 meses es uno: F9 MIA→ATL del 25-ago-2024, sin `Flight_Number_Reporting_Airline`.

### D23 · Calidad alineada con el Playbook: ocho dimensiones, scorecard e idempotencia

**2026-12-02 · decide Emilio, responsable de [P14](PLAN_v2.md#fase-1--preprocesamiento-ajustes-v2-sobre-p1p14) ([A07](AUDITORIA_BASE_Y_PREPROCESAMIENTO.md#a07--cotejo-de-p14-srcqualitypy-y-quality_reportmd-frente-al-playbook-14-15-36-52)); completa D15 y mantiene los controles de D22 · revisa el equipo en el PR**

- **Scorecard** (`results/tables/p14_scorecard.csv`): una fila por mes y control con las nueve columnas del Playbook §1.5 (`control, dimension, observed, operator, threshold, unit, severity, status, on_failure`), más `mes`, `conjunto`, `decision`, `description` y `detail`. `observed` es siempre un número; el detalle legible va aparte (por ejemplo, «1 de 279.987» en W7).
- **Dimensiones** (Playbook §1.4), con el control que mide cada una. Los números C3, C6, C7 y W7 son los de D22:

  | Dimensión | Controles | Qué cambia respecto a D15 |
  |---|---|---|
  | Completitud | C4, C5, W1, W2 (clima en origen), C7 (etiquetas), W4 (meses vecinos), W5 (vacíos en X), W7 (cuarentena de etiqueta) | C7 y W7 como en D22. El informe distingue el vacío «no aplicable» (clima de destino fuera de los hubs) del fallo de captura. |
  | Unicidad | C3 (duplicados exactos), C6 (conflictos de `FLIGHT_KEY`) | Como en D22. El informe añade los conflictos entre todos los vuelos de hubs (H20). |
  | Consistencia | C2 (balance de operados), W3 (duración ≤ 0 o > 19,5 h) | La duración imposible estaba en Exactitud, pero es una regla entre campos. Ahora cuenta también la duración ≤ 0. |
  | Validez | C1 (zona horaria), W6 y W10 (prevalencia entre 10 % y 40 %) | Los recortes de visibilidad y techo se cuentan en el registro de transformaciones. |
  | Exactitud | W8: la duración en UTC coincide con `CRSElapsedTime` (tolerancia 1 min) en al menos el 99,9 % | Es un contraste con una referencia independiente: BTS publica la duración y la conversión no la usa (H6). Antes se llamaba Exactitud a la duración imposible. |
  | Puntualidad | W9: P99 de la antigüedad del METAR de origen en T_corte ≤ 120 min | Sustituye a «Actualidad», que mezclaba la puntualidad con la ausencia de fuga. El informe añade la latencia de publicación de BTS (49–52 días) para I6. |
  | Cobertura | Tabla por tamaño FAA del origen (vuelos y aeropuertos de BTS frente a los congelados) y aerolíneas | Antes solo era la cobertura del clima. |
  | Representatividad | Representación relativa = % en lo congelado / % en BTS, por tamaño FAA del origen y por mes (S01) | Antes era un único porcentaje. Con los 20 hubs, medium, small y nonhub salen en 0 (D17). |

- **Registro de transformaciones** (`results/decision_log.csv`): esquema del Playbook §5.2 (`step, policy, affected_rows, result`) más `mes`. Además de los vuelos que salen cada mes (las dos cuarentenas, población, cancelados y desviados), registra los pronósticos de destino anulados tras el corte y, con mes «todos», la lluvia reconstruida, los METAR duplicados, las trazas y los recortes de visibilidad, techo y racha. Las filas cuyo `result` empieza por «excluidas» cuadran con leídos − congelados.
- **Idempotencia** (Playbook §5.3): `python -m src.freeze` construye el primer mes dos veces y compara las firmas (`frame_signature`: SHA-256 del contenido, columnas y tipos), y aplica `reconstruct_rain()` dos veces sobre el pronóstico. Al hacerlo apareció un error: la segunda pasada ponía `rain_reconstructed` a 0 en todas las horas. Ya está corregido y tiene prueba. El resultado va a `run_manifest.json` (`checks.idempotent`) y al informe.
- **Manifiesto de ejecución:** añade `contract_version` (`config.CONTRACT_VERSION`, «2.0», que el contrato tiene que alcanzar en P1), la URL, la consulta y la fecha de extracción de cada crudo, y el SHA-256 de cada archivo de `data/reference/`.
- **No cambia los datos:** solo cambian los controles, el informe, el registro y el manifiesto. Los Parquet y `quarantine.parquet` salen con los mismos SHA-256 que la congelación de D22.
- **Coste si es un error:** los umbrales nuevos (99,9 % en W8, 120 min en W9) son elecciones. Si avisan demasiado, se cambian en `src/quality.py` con una entrada nueva aquí.


### D24 · Duración programada imposible: a la cuarentena en P4

**2026-12-02 · decide Camilo, en [A09](AUDITORIA_BASE_Y_PREPROCESAMIENTO.md#a09--fronteras-temporales-anomalías-de-bts-auditorías-de-23-meses-y-conservación-de-_raw) y P4; cambia en parte D22 y D23 (W3)**

- **Qué:** un vuelo con `CRSArr_utc − CRSDep_utc` mayor de 19,5 h (`IMPOSSIBLE_DURATION_H`, ahora en `config.py`), o con duración ≤ 0 (en UTC o en `CRSElapsedTime`), sale a `quarantine.parquet` en `load_month()`, justo después de pasar a UTC. Paso «P4 duración» y motivo `duracion_mayor_19.5h` o `duracion_no_positiva`. Se aplica a todos los orígenes, no solo a los hubs.
- **Por qué antes de P5–P7:** son errores de horario de BTS (H9). Antes solo avisaba W3, y esos vuelos seguían en `splits/` (4 en el test) y en la ventana de P6 y el conteo de P7 de otros vuelos. Como `load_month()` también carga los meses vecinos, al quitarlos ahí no entran en ningún sitio.
- **Cuentas:** van en `cuarentena_duracion`, aparte de `cuarentena_hora`, porque C1 (zona horaria) es CRITICAL y tumbaría el mes entero. `decision_log.csv` tiene una fila «cuarentena de duración» por mes, y el cuadre leídos − excluidos = congelados se mantiene. W3 queda como guarda: cuenta los que lleguen a lo congelado (deben ser 0) y su detalle dice cuántos fueron a la cuarentena.
- **Comprobado con datos reales:** 2025-08, 1 vuelo (YX 5841 BOS→EWR, más de 19,5 h); 2024-03, 2 (OO 3215 ASE→AUS, más de 19,5 h, y WN 336 LAS→RNO, duración no positiva). Cuatro pruebas en `tests/test_p14_quality.py`.
- **Coste si es un error:** 19,5 h viene del margen de P8, no de la física: un vuelo nacional real dura como mucho unas 12 h, así que no hay riesgo de quitar uno bueno. Cambia los Parquet: hace falta congelar otra vez.

### D25 · Preprocesado por tipo de variable, «otros» garantizado y seis controles finales

**2026-12-02 · decide Camilo, en P13 ([A05](AUDITORIA_BASE_Y_PREPROCESAMIENTO.md#a05--debilidades-graves-en-srcpipelinepy-p13-frente-al-playbook-32-42-43-5153-y-negocio)); reemplaza en parte D14 · revisan Alberto y Dylan, que lo usan en C y R**

- **Ramas** (`src/pipeline.py`, `feature_groups()`), con las 109 variables actuales:

  | Rama | Variables | Transformación |
  |---|---|---|
  | `categorica` | 3: aerolínea, origen, destino | one-hot; niveles con < 0,1 % de train y no vistos → «otros» |
  | `clima_categorica` | 2: `weather_code` (y `weather_group` cuando llegue D19) | one-hot sin agrupar por frecuencia; vacío → `sin_dato` |
  | `num_simetrica` | 26: temperaturas, humedad, presión, nubes, `lifted_index`, `recent_delay_rate` | mediana + `StandardScaler` |
  | `num_cola_pesada` | 36: precipitación, nieve, `cape`, viento y racha, `p01i`, `vsby`, techo, retrasos y conteos de P6, antigüedad del METAR, congestión, `Distance`, `CRSElapsedTime` | `sign·log1p` (por defecto al escalar, D35) + mediana + `RobustScaler` |
  | `ordinal` | 3: `sky_cover_metar_*`, `faa_size_dest` | mediana sin escalar + indicador de vacío |
  | `ciclica` | 6: hora, día y mes en seno y coseno | pasan sin tocar |
  | `binaria` | 29 | vacío → 0 |
  | `circular` | 4 direcciones de viento | seno y coseno; vacío → 0 |
  | `pronostico_ausente` | sondas de origen y destino | indicador |

- **Por qué:** `StandardScaler` usa media y desviación, que una cola larga arrastra (Playbook §4.2); `RobustScaler` usa mediana e IQR. En `vsby` y `p01i` el IQR vale 0 (H23): sklearn deja entonces la escala en 1, y la variable solo se centra. Las cíclicas ya están en [−1, 1], y escalarlas rompía el círculo. Las ordinales se dejan en su escala para que se lean como niveles. La lista de colas pesadas sale de H7, H15, H21–H23 y D11, no de medir la asimetría en cada ajuste: así no depende del corte.
- **«otros» garantizado:** el codificador propio `RareLevelOneHot` sustituye a `OneHotEncoder`. Con `handle_unknown="infrequent_if_exist"`, un nivel no visto salía como un vector de ceros si train no tenía niveles raros (A05.5), por ejemplo en `Origin` con los 20 hubs. Ahora la columna «otros» existe siempre.
- **`weather_code` sin agrupar por frecuencia:** en el corte 1, los códigos 95 y 96 (tormenta) tienen columna propia; con `min_frequency` caían en «otros» (H26). Hasta que llegue D19 son 48 columnas.
- **Opciones:** `scale=False` (árboles), `sparse=True` (matriz CSR para lineales y LightGBM), `drop_reference=True` (quita el nivel más frecuente de cada categoría, para la regresión lineal sin regularizar), `heavy_log1p=True` (comparar en validación). `build_pipeline(modelo, **opciones)` las pasa.
- **Controles finales** (Playbook §5.3): `run_final_checks(prep, X_train, X_val)` devuelve los seis (`point_in_time_correct`, `fitted_on_train`, `aligned_schema`, `finite_matrix`, `no_forbidden_columns`, `unknown_categories_supported`) y falla si alguno es falso. `fitted_on_train` reajusta una copia con train y exige la misma salida en validación. `FORBIDDEN_COLUMNS` está ahora en `config.py`. `build_feature_manifest()` y `save_feature_manifest()` escriben `results/feature_manifest.json`: variables de entrada con rama y disponibilidad, pasos por rama, salidas, niveles aprendidos y el resultado de los controles.
- **Medido con el corte 1 real** (Parquet de `datos-v2`, 543.949 filas de train y 291.281 de validación, antes de recongelar): 337 columnas, sin vacíos ni infinitos, los seis controles en verdadero (9 s). Ocupa 1.348 MB por millón de filas en denso y 568 MB en disperso (−58 %). El año de train ocupa unos 4,8 GB en denso y unos 2,0 GB en disperso.
- **Fuera de esta decisión:** `TargetEncoder` o la codificación por frecuencia de `Dest` se comparan en C2, con `cv_splits()`.
- **Coste si es un error:** la frontera entre simétrica y cola pesada es una lista fija; si una variable cae en la rama equivocada, el escalado es peor pero no hay fuga. Cambiarla es una línea en `HEAVY_TAILED_PREFIXES`. El año en disperso (≈ 2 GB) sigue por encima del 1,5 GB del «hecho cuando» de PLAN_v2 P13; D19 lo bajará un poco, y el resto lo resuelve el muestreo por mes de C y R.

### D26 · Dos días de pausa entre entrenamiento y evaluación

**2026-12-02 · decide el equipo, a propuesta de Camilo, en P12 ([A09](AUDITORIA_BASE_Y_PREPROCESAMIENTO.md#a09--fronteras-temporales-anomalías-de-bts-auditorías-de-23-meses-y-conservación-de-_raw), PLAN_v2 §3.3); reemplaza en parte D13 · cambia las fechas que usan C y R**

- **Qué:** `SPLIT_GAP_DAYS = 2` y `FINAL_TRAIN_END = 2025-01-29` en `config.py`. Los cortes entrenan hasta el 29-mar, 28-jun, 28-sep y 29-dic de 2024; el modelo final, hasta el 29-ene-2025. Los meses de validación y el test no cambian.
- **Por qué:** el control exacto de frontera de `audit_p12` (H27) encontró que, con un día, el corte 2 no cumplía. AA 751 del 29-jun-2024 (PHX→CMH) aterrizó el 1-jul a las 03:49 UTC, 3,3 h después del primer `T_corte_utc` de julio (00:29). Un modelo de ese corte habría aprendido de un resultado que todavía no existía al predecir el primer vuelo de julio. El corte 4 tenía solo 0,8 h de margen. PLAN_v2 §3.3 ya preveía subir la pausa en ese caso.
- **Alternativas descartadas:** quitar de train solo los vuelos que cruzan (purga), que mantenía las fechas pero hacía que `split_fold()` dependiera de `ArrDelay`; y documentar el caso sin cambiar nada (es 1 vuelo de 1,46 M).
- **Coste:** cada corte pierde un día de entrenamiento, entre 9.000 y 10.000 vuelos (el 0,3–1,7 %). A cambio, los cinco cortes tienen entre 25 y 29 h de margen (H27). Los Parquet congelados no cambian: `load_fold()` y `cv_splits()` parten por fecha al leer. D21 (OOF mensual) usa la misma `SPLIT_GAP_DAYS`, así que hereda los dos días.

### D27 · Viento imposible en el METAR: `sknt` a vacío

**2026-12-02 · decide Emilio, en P9, a partir de [H23](#h23--dos-metar-con-viento-imposible-iqr-y-mad-no-sirven-para-visibilidad-ni-precipitación)**

- **Qué:** `prepare_metar()` deja `sknt` en NA si la racha informada es menor que el viento sostenido, o si `sknt` pasa de `SKNT_MAX_WITHOUT_WX` = 60 kt sin ningún fenómeno en `wxcodes`. Se aplica antes de rellenar `gust`: si la racha se informó, se conserva; si no, queda en NA, y `gust_excess` también. `join_metar()` marca entonces `sknt_metar_*_was_missing` = 1. El número de reportes afectados queda en `metar_transformations["sknt_implausible"]` y en el registro de transformaciones de `freeze` («viento imposible»).
- **Medido en los 24 meses de IEM:** 3 reportes, los de H23: LAS 23-ago-2024 18:56 (116 kt, racha 25), MCO 9-oct-2024 21:53 (39 kt, racha 27; error de IEM al decodificar `06018G27KT`) y MCO 21-oct-2024 04:46 (69 kt sin racha ni fenómeno).
- **Por qué:** son errores de reporte o de decodificación, no viento. Ni IQR ni MAD los separan de la cola real (H23), y una regla física sí. Con un fenómeno en `wxcodes` (tormenta, turbonada) se respeta el valor alto, porque puede ser real.
- **Alternativas descartadas:** recortar `sknt` a 60 kt (inventa un viento fuerte que no hubo) y corregir el valor desde el texto del METAR (solo arregla uno de los tres y exige parsear el texto).
- **Comprobación:** cuatro pruebas en `tests/test_p9_metar.py`, que cubren los dos casos, el límite de 60 kt, el viento alto con fenómeno y el indicador `_was_missing` del cruce.
- **Coste si es un error:** 3 reportes de unos 350.000, y 2 vuelos de desarrollo. Los Parquet lo recogen al congelar otra vez.

### D34 · Clima de destino: se queda en los 20 hubs y se declara como limitación

**2026-12-03 · decide el equipo (Camilo y Emilio), en P13 y la captura, a partir de H5 · opción B de `ESTADO.md`**

- **Qué:** `datos-v2` sigue con el clima de los 20 hubs. El 58 % de los vuelos no tiene clima de destino (H5); el `Pipeline` lo imputa con la mediana de entrenamiento y lo marca con su indicador (D14). No se abre `datos-v3`.
- **Por qué:** ampliar la captura obliga a congelar otra vez y a repetir todas las corridas de C y R. Con la congelación del 3-dic recién publicada (H32), el equipo prefiere cerrar el contrato de datos y que Alberto y Dylan corran sobre datos estables.
- **Alternativa descartada:** opción A, `datos-v3` con unos 50 destinos elegidos por frecuencia (el 80 % de los vuelos tendría clima, H5). Es la mejora de datos con más efecto posible; queda como trabajo futuro.
- **Coste:** las variables `*_dest` del clima aportan menos señal de la que podrían. Se explica en la memoria como limitación, junto con la mejora propuesta.

### D35 · Colas pesadas: `sign·log1p` por defecto antes del `RobustScaler`

**2026-12-03 · decide Camilo, en P13; cambia en parte D25 · a partir del hallazgo «P13, C1» de `ESTADO.md` (Alberto)**

- **Qué:** en `build_preprocessor()`, `heavy_log1p` pasa de `False` a `None`, que significa «igual que `scale`». Con `scale=True` (lineales) la rama `num_cola_pesada` aplica `sign(x)·log1p(|x|)` antes de la mediana y el `RobustScaler`; con `scale=False` (árboles, LightGBM) no cambia nada. `heavy_log1p=True/False` lo sigue forzando.
- **Por qué:** cuando una columna tiene IQR 0, el `RobustScaler` no la divide. `ceiling_ft_metar_dest` está casi siempre en el tope de 30.000 ft (D11), así que salía en pies, hasta 30.000, y una logística no convergía y quedaba por debajo de lo que da con las variables en escala. Con `log1p` el mayor valor absoluto transformado baja a unos 10.
- **Medido** (logística, `C=1`, `max_iter=300`, matriz dispersa, 300.000 vuelos de entrenamiento por corte al azar y validación completa, `binary_delay`):

  | Corte | Prevalencia | ROC antes → D35 | AUC-PR antes → D35 | Converge antes / D35 | Máx. abs. antes → D35 |
  |---|---|---|---|---|---|
  | 1 | 0,209 | 0,617 → 0,680 | 0,317 → 0,388 | no / sí | 24.900 → 9,3 |
  | 2 | 0,324 | 0,650 → 0,694 | 0,464 → 0,520 | no / sí | 24.900 → 8,4 |
  | 3 | 0,140 | 0,572 → 0,634 | 0,176 → 0,220 | no / sí | 30.000 → 10,3 |
  | 4 | 0,196 | 0,615 → 0,663 | 0,306 → 0,366 | no / sí | 30.000 → 10,3 |

  Con `scale=False`, la matriz del corte 1 es idéntica con y sin el cambio, así que LightGBM, el árbol y Random Forest no cambian.
- **Alternativas descartadas:** `log1p` seguido de `StandardScaler` (la cola sigue mandando en la desviación) y un escalado que use la desviación cuando el IQR es 0 (arregla el techo pero no el resto de colas largas). Las dos son más código para el mismo efecto medido.
- **Comprobación:** `test_heavy_column_with_zero_iqr_stays_bounded_by_default` en `tests/test_p13_pipeline.py` (techo con IQR 0 y lluvia casi siempre 0: ninguna numérica pasa de 50 por defecto, y sin `log1p` el techo pasa de 1.000).
- **Coste si es un error:** cambia la escala de las 36 variables de colas pesadas en los lineales (logística de C1, Ridge y Lasso de R1): los coeficientes se leen en log. Quien ya pasaba `heavy_log1p=True` (notebook 04) obtiene lo mismo que antes.

### D36 · L1 supera la confirmación de regresión sobre desarrollo completo

**2026-12-03 · confirmación de candidato; la selección se decidió en D37**

- **Qué:** se confirmó LightGBM L1 en los cuatro cortes temporales oficiales sobre desarrollo completo, con 115 features y preprocesamiento disperso. Debe superar `train_mean` en RMSE y `zero` en MedAE en cada corte.
- **Medido** (`datos-v2`, 3.514.854 filas limpias; pausa de dos días; `n_estimators=300`, `num_leaves=63`, `learning_rate=0,05`; salida dispersa; semilla 42):

  | Corte | Train / validación | RMSE L1 / `train_mean` | MedAE L1 / `zero` | Regla dual |
  |---|---:|---:|---:|---|
  | 1 | 534.966 / 291.281 | 50,734 / 51,130 | 10,459 / 13,000 | Pasa |
  | 2 | 1.430.148 / 305.747 | 71,570 / 72,246 | 13,801 / 15,000 | Pasa |
  | 3 | 2.332.608 / 308.634 | 39,374 / 41,032 | 9,201 / 13,000 | Pasa |
  | 4 | 3.229.093 / 267.203 | 50,294 / 51,328 | 11,393 / 15,000 | Pasa |

  L1 pasa 4/4. Las mejoras de RMSE frente a `train_mean` son 0,77 %, 0,94 %, 4,04 % y 2,01 % por corte; las de MedAE frente a `zero`, 19,55 %, 7,99 %, 29,22 % y 24,05 %. El promedio no ponderado de los cuatro cortes es RMSE 52,993 (σ 11,651), MedAE 11,213 y MAE 22,769 min; al ponderar las 1.172.865 filas de validación, RMSE es 54,394 frente a 55,255 de `train_mean`, MAE 22,809 y sesgo medio −11,369 min. El signo negativo no describe por sí solo el error típico: la mediana del residuo mensual queda entre −1,11 y +1,12 min, mientras el promedio firmado va de −5,95 a −19,16 min.
- **Diagnóstico R3 de la cola:** retrasos reales >180 min representan 0,55–2,86 % de cada validación, pero aportan 60,5–73,0 % del MSE; incluyendo 60–180 min, ambos tramos explican 83,6–93,5 %. El error medio en >180 min es de −304 a −350 min (`predicción − real`), patrón coherente con fuerte subestimación de casos extremos. En contraste, vuelos con llegada anticipada (`y < 0`) tienen error medio positivo de +6,4 a +10,7 min: el ajuste hacia el centro aparece en ambos extremos, pero la cola de retrasos domina el sesgo y RMSE.
- **Diagnóstico R4:** julio es el corte de mayor RMSE absoluto (71,57), pero `train_mean` también sube a 72,25; la ventaja relativa de L1 es solo 0,94 %. Los grupos de salida local 19–22 h muestran RMSE alto de forma consistente, con RMSE combinado aproximado de 63–68 min y soporte de 36.946–73.008 filas por hora; esto es una asociación descriptiva, no evidencia de que la hora cause el error. Por tamaño FAA de destino no hay gradiente monotónico estable: `3_large` lidera el RMSE en cortes 1–2, mientras `0_nonhub` lo hace en 3–4. Entre aerolíneas con soporte agregado ≥10.000, F9 (n=42.378; RMSE 72,34), AA (219.129; 70,77) y OH (28.661; 70,72) tienen RMSE alto; mezcla de retrasos, rutas y temporada puede explicarlo, por lo que no se justifica un ajuste específico por grupo con estos mismos cortes.
- **Acción y límites:** conservar LightGBM L1 y sus parámetros como baseline sin OOF para I1; no aplicar corrección global de sesgo, recorte del target ni ajuste por hora/aerolínea a partir de estos mismos cortes. R4 incluye diez errores absolutos de corte 4 entre 1.326 y 3.296 min; se deben contrastar con el origen BTS antes de considerar cualquier tratamiento de datos. El artefacto provisional se guardó y recargó; la predicción de control `−11,3710502` min se reprodujo exactamente. Metadata: `provisional=true`, `selection_is_final=false`, 3.496.665 filas de entrenamiento, 115 features y hashes de procedencia. L1 queda elegible para I1, no como regresor final; la selección final espera OOF real y no se abrió test.

### D37 · La regresión principal se elige por RMSE frente a la media

**2026-12-04 · propuesta en `dylan_branch` y aceptada por el equipo el mismo día; sin abrir `test_*.parquet`**

- **Qué:** el regresor principal se elige por el criterio que el plan ya declara principal: superar a `train_mean` en RMSE en cada corte. MedAE frente a `zero` se sigue informando, pero deja de descartar candidatos. Con ese criterio, el candidato es LightGBM con pérdida cuadrática (L2, `objective="regression"`), con los mismos hiperparámetros que D36. LightGBM L1 se conserva como segunda lectura, la del «vuelo típico» (MedAE).
- **Por qué:** el RMSE es la métrica principal (`PLAN_v2.md`, criterio de éxito 3): los errores grandes son los que cuestan conexiones, y el RMSE les da más peso (S04, diapositiva 12). El predictor que minimiza el error cuadrático es la media condicional; el que minimiza el error absoluto es la mediana. Esto es estadística general, no está en las diapositivas; lo más cercano es el boosting con pérdida cuadrática, que ajusta el residuo (S11, diapositiva 7). La regla dual exige las dos cosas a la vez a un solo modelo. Con un objetivo sesgado (más del 60 % de vuelos llega a su hora o antes y la cola pasa de 1.000 min), un modelo de media difícilmente bate a `zero` en MedAE: L2 falló en los cuatro cortes de la muestra (H33). Por eso solo L1 pasó (H33, H34): la métrica secundaria terminó decidiendo. L1 predice cerca de la mediana, deja un sesgo de −11 min y subestima en unos 300 min los retrasos de más de 180 min (D36, R3), que son los que pesan en el RMSE.
- **Predicción registrada antes de la corrida** (4-dic, 09:00): con L2, `all_causes` bajará el RMSE frente a `none` en al menos 2 de 3 cortes, con mejora pequeña (< 2 %), y el MedAE de L2 empeorará frente a L1.
- **Medido** (I1 sobre desarrollo completo, cortes 2–4, OOF de C7 con SHA-256 `2e33b0aa…`, 115 features, mismos hiperparámetros; L1 = corrida `2026-12-03_231854`, L2 = corrida `2026-12-04_085929`, pico 10,30 GiB; RMSE en minutos):

  | Corte | `train_mean` | `zero` | L1 `none` | L2 `none` | L2 `binary_only` | L2 `all_causes` | MedAE L1 / L2 `none` |
  |---|---:|---:|---:|---:|---:|---:|---:|
  | 2 | 71,873 | 74,284 | 71,359 | 68,798 | 68,702 | 68,743 | 13,995 / 20,980 |
  | 3 | 41,530 | 39,411 | 39,196 | 39,182 | 38,863 | 38,879 | 9,358 / 13,923 |
  | 4 | 51,387 | 51,265 | 50,172 | 49,261 | 49,187 | 49,319 | 11,557 / 15,925 |
  | Media ± desv. | 54,930 ± 12,638 | 54,987 ± 14,478 | 53,575 ± 13,349 | 52,414 ± 12,294 | 52,251 ± 12,373 | 52,314 ± 12,374 | 11,636 / 16,942 |

  Desviación poblacional entre cortes, como D36 y `results/experiment_log.md`. En el corte 3, `zero` tiene menos RMSE que `train_mean`: la media del entrenamiento se desplaza de un mes a otro y su R² es negativo en los tres cortes. Batir a `train_mean` es, por tanto, el umbral mínimo; la lectura honesta compara también con la mejor de las dos constantes.

  Con L2, el modelo sin probabilidades baja el RMSE frente a L1 en los tres cortes (media −2,2 %), aunque en el corte 3 solo por 0,01 min. Frente a `train_mean` lo baja entre 4,1 y 5,7 % por corte, y supera también a la mejor constante en los tres, aunque en el corte 3 solo por 0,23 min frente a `zero`. El R² medio pasa de 0,016 a 0,051 y el sesgo medio, de −10,7 a +0,4 min. A cambio, el MedAE sube de 11,6 a 16,9 min y el MAE de 23,3 a 26,1: L2 `none` no bate a `zero` en MedAE en ningún corte y no pasa la regla dual. Con L2, las probabilidades mejoran el RMSE con signo estable pero poco tamaño: `binary_only` en los tres cortes (−0,31 % en media) y `all_causes` en dos de tres (−0,19 %); las causas quedan por detrás de la binaria en los tres cortes. La predicción se cumplió en sus tres partes. La ganancia principal viene de alinear la pérdida con la métrica, no de las probabilidades.

  El hallazgo de muestra de H35 (`all_causes` mejor que `binary_only` en RMSE en los tres cortes) no se sostiene en desarrollo completo: con L1 el signo es mixto (−0,058 / +0,031 / +0,016) y con L2 `all_causes` queda por detrás en los tres cortes.
  **Confirmación sin probabilidades** (R2–R4 sobre desarrollo completo, cuatro cortes, `scripts/confirm_regression_full.py --objective l2`, commit `dc48154`, pico 11,55 GiB; RMSE en minutos):

  | Corte | `train_mean` | `zero` | L1 | L2 | MedAE L1 / L2 |
  |---|---:|---:|---:|---:|---:|
  | 1 | 51,130 | 51,525 | 50,734 | 49,510 | 10,459 / 14,349 |
  | 2 | 72,246 | 74,284 | 71,570 | 68,767 | 13,801 / 21,311 |
  | 3 | 41,032 | 39,411 | 39,374 | 39,236 | 9,201 / 13,027 |
  | 4 | 51,328 | 51,265 | 50,294 | 49,340 | 11,393 / 15,204 |
  | Media ± desv. | 53,934 ± 11,362 | 54,121 ± 12,628 | 52,993 ± 11,651 | 51,713 ± 10,689 | 11,213 / 15,973 |

  L2 cumple la regla en los cuatro cortes. Frente a `train_mean`, baja el RMSE entre un 3,2 y un 4,8 %. También supera a la mejor constante en los cuatro, aunque en el corte 3 solo por 0,18 min frente a `zero`. Frente a L1, el RMSE baja un 2,1 % de media por corte. A cambio, el MedAE sube de 11,2 a 16,0 min y no bate a `zero` en ningún corte. El modelo provisional quedó guardado (`best_regressor_no_oof_full_dev_l2_2026-12-04`, `selection_is_final: false`). Detalle en `results/experiment_log.md`.
- **Cifra única en la memoria:** media de los cortes ± desviación, como `cross_val_score` en clase. La ponderada por vuelo (54,39 en D36) aparece una sola vez y explicada, para que no haya dos cifras del mismo modelo sin contexto. La variante de I1 que se presenta es `binary_only`, con su mejora dicha como pequeña.
- **Alternativas descartadas:** mantener la regla dual (subordina la métrica principal a la secundaria); corregir el sesgo de L1 sumando una constante (se ajustaría con los mismos cortes que lo evalúan, lo que D36 ya descarta); un modelo en dos partes, primero si hay retraso y luego cuánto (no cabe antes de la entrega: queda como trabajo futuro).
- **Riesgo:** cambiar la regla después de ver resultados parece mover la portería. La incoherencia entre la regla y la métrica principal existe desde que se fijó; se reportan los dos modelos, el cambio queda fechado aquí, la predicción se registró antes de la corrida y el test sigue sin abrir.
- **Coste si es un error:** ninguno sobre lo ya medido. Las tablas de L1 (D36, H35 y la corrida completa del 3-dic) siguen válidas; solo cambia cuál se presenta como principal. Volver atrás es elegir L1 otra vez. Las filas R2 e I1 de `docs/ESTADO.md` ya lo recogen.
- **Comprobación:** `scripts/confirm_i1_full.py --objective l2` (nuevo; por defecto sigue en `l1`) y `ObjectiveOptionTests` en `tests/regression/test_confirm_i1_full.py`. Tablas en `results/tables/i1_oof_full_l2_*`; lectura sin reentrenar en `notebooks/06_hierarchical_pipeline.ipynb`, sección «Confirmación sobre desarrollo completo». Sin probabilidades: `scripts/confirm_regression_full.py --objective l2` y `ObjectiveOptionTests` en `tests/regression/test_full_confirmation.py`; tablas `*_full_dev_l2_*` y lectura en `notebooks/05_regression.ipynb`.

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

### H6 · Horas UTC y etiquetas sobre los 24 meses

**2026-12-02 · `python -m auditorias.audit_p4_p5` (sustituye la versión del 2026-12-01 con 23 meses); detalle en [results/p4_p5_audit.md](../results/p4_p5_audit.md)**

- **Datos:** los 24 CSV de BTS en `data/raw/bts/`, de feb-2024 a ene-2026: 14.077.412 vuelos.
- **Zonas:** ningún vuelo tiene origen o destino sin zona, y ninguno entra en la cuarentena temporal.
- **Comprobación independiente:** BTS publica `CRSElapsedTime`, la duración programada, que la conversión no usa. `CRSArr_utc − CRSDep_utc` coincide con ella en 14.076.506 de 14.077.409 vuelos. Los 903 que no coinciden (0,006 %; 11 son de ene-2026) están en `results/tables/p4_elapsed_mismatches.csv`. Una cuarta parte difiere en exactamente 60 minutos y se concentra en las vísperas del cambio de hora de marzo (53 el 9-mar-2024, 38 el 8-mar-2025). Revisados a mano, la conversión respeta la zona de cada aeropuerto; el desfase está en el dato de BTS. El resto son diferencias sueltas, sobre todo en julio de 2024.
- **Duraciones imposibles (D24):** 86 vuelos (0,001 %) tienen una duración programada ≤ 0 o > 19,5 h. Al congelar van a la cuarentena de duración.
- **Muestra de 20 vuelos:** `results/tables/p4_utc_sample_20.csv` incluye salidas a las 2400, vuelos que cruzan la medianoche, Hawái, Alaska, Arizona (sin cambio de hora), territorios y un día de cambio de hora. Los 20 coinciden con una segunda conversión hecha con `datetime` + `zoneinfo` y con `CRSElapsedTime`. Falta que alguien la revise y firme `revisado_por`.
- **Etiquetas:** de 13.872.975 vuelos operados, 13.836.567 tienen etiqueta válida. Quedan en cuarentena 36.391 desviados, 1 sin `ArrDelay` y 16 con retraso pero sin minutos de causa. La suma cuadra con los operados. Los cancelados son 204.437.
- **Código D:** no aparece ningún código de cancelación entre los vuelos operados.
- **Clases válidas (cinco, D18):** OnTime 78,57 %, LateAircraft 8,31 %, Carrier 6,60 %, NAS 5,68 %, Weather 0,84 %. En Carrier están los 6.244 vuelos con Security como causa dominante. Tabla en `results/tables/p5_label_frequencies.csv`.
- **Empates de causa (A09):** de los 2.965.653 retrasos con causa, 19.769 (0,67 %) tienen dos o más causas empatadas en el máximo de minutos. En 19.743 de ellos las causas empatadas son de clases distintas, así que la clase la decide el orden de desempate de P5 y no los datos. Es poco, pero no es despreciable: la clase de esos vuelos es arbitraria. Por mes, en `p5_label_audit_by_month.csv` (`empate_causa_rows`, `empate_clase_rows`).

### H7 · La ventana de retrasos sobre los vuelos de hubs

**2026-12-02 · `python -m auditorias.audit_p6` (sustituye la versión del 2026-12-01 con 23 meses); detalle en [results/p6_audit.md](../results/p6_audit.md)**

- **Datos:** los 7.098.968 vuelos que salen de los 20 hubs en los 24 meses, de feb-2024 a ene-2026. Las llegadas vienen de todos los orígenes, con cancelados y la cola del mes anterior. El cálculo tarda 107 s.
- **Ventanas vacías:** el 25,84 % de los vuelos no tiene ninguna llegada de su aerolínea en la ventana; para ellos `recent_delay_was_missing` vale 1 (D20). En julio de 2024, el 78 % de esos vuelos sale antes de las 10:00 locales, frente al 27 % del total: son las primeras salidas, con el corte de madrugada.
- **Efecto de cargar solo hubs (D5):** si las llegadas se limitan a vuelos que salen de hubs, la media de vuelos en la ventana baja de 13,9 a 4,2 (el 31 %) y las ventanas vacías suben al 38,5 %.
- **Señal:** entre vuelos operados con ventana, se retrasan el 41,3 % cuando la mediana es ≥ 15 min y el 24,5 % cuando es menor.
- **Distribución:** la mediana de la ventana va de −19 (P10) a 10 min (P90), con P99 en 61. La ventana tiene 12 vuelos de mediana y 91 en el P99.
- **Sin cambios por ene-2026:** todas las cifras se mueven menos de 0,5 puntos respecto a los 23 meses.

### H8 · La congestión programada sobre los vuelos de hubs

**2026-12-02 · `python -m auditorias.audit_p7` (sustituye la versión del 2026-12-01 con 23 meses); detalle en [results/p7_audit.md](../results/p7_audit.md)**

- **Datos:** los 7.098.968 vuelos que salen de los 20 hubs en los 24 meses, de feb-2024 a ene-2026. El horario de cada mes tiene todos los orígenes, los cancelados y los bordes de los meses vecinos. La aserción de `add_scheduled_congestion()` pasó en todos los meses. El cálculo tarda 7 s.
- **Fuga por cancelados:** contar después de quitar los cancelados cambia algún conteo en el 33,3 % de los vuelos.
- **Bordes del mes:** sin los vuelos de los meses vecinos cambia el 0,49 %, sobre todo en las horas UTC del primer y el último día.
- **Efecto de cargar solo hubs (D5):** la congestión media en destino baja de 32,2 a 19,3 vuelos por hora.
- **Distribución:** en origen, 59 vuelos por hora de mediana y 159 en el P99; en destino, 22 y 139.

### H9 · El pronóstico archivado sobre los vuelos de hubs

**2026-12-01 · `python -m auditorias.audit_p8` sobre `data/_publicacion` (datos-v2); detalle en [results/p8_audit.md](../results/p8_audit.md)**

- **Pronóstico:** 20 hubs × 17.544 horas (feb-2024 a ene-2026), sin horas repetidas ni huecos. Las 17 variables `_previous_day1` no tienen nulos, salvo `rain`.
- **Qué corrida es:** según la documentación de Open-Meteo, `_previous_day1` es «el valor predicho 24 horas antes de la hora válida». Cruzado a la hora de salida en origen y a la de llegada en destino, la corrida es anterior a T_corte en todos los pronósticos usados.
- **H1 confirmado:** `rain` vacía en 148.680 horas, hasta el 2024-12-06 17:00 UTC, con el mismo corte en los 20 hubs. En las horas con dato, `precipitation − showers − snowfall × 10/7` reproduce `rain` con residuo 0,0000 mm. `reconstruct_rain()` rellena el hueco y lo marca.
- **250 hPa:** solo existen las columnas del mismo día; ninguna con `_previous_day1`. Confirma D4, que sigue abierta: `join_forecast()` no las cruza.
- **Cobertura:** el 99,97 % de los 7.098.968 vuelos de hubs tiene pronóstico en origen. Los 2.235 que faltan salen después de las 23:30 UTC del 31-ene-2026, fuera del periodo descargado. En destino, el 40,95 %: solo hay pronóstico para los hubs (H5).
- **Horarios imposibles en BTS:** 23 vuelos de hubs tienen más de 19,5 h entre salida y llegada programadas, casi todos de WN en julio de 2024, con `CRSArrTime` igual o anterior a `CRSDepTime` (o `CRSElapsedTime` negativo). En 5 de ellos, la corrida del destino caería después del corte; `join_forecast()` anula ese lado.

### H10 · El clima observado sobre los vuelos de hubs

**2026-12-01 · `python -m auditorias.audit_p9` sobre `data/raw` (datos-v2, 24 meses); detalle en [results/p9_audit.md](../results/p9_audit.md)**

- **IEM:** 406.792 reportes de los 20 hubs, de feb-2024 a ene-2026, uno por hora (mediana y P99 de 60 min entre reportes). 1 visibilidad mayor de 10 millas y 596 capas por encima de 30.000 ft (hasta 235.000), recortadas al tope. 51 reportes sin informe de cielo. El 44,6 % no tiene capa BKN, OVC ni VV.
- **Cruce:** de 7.098.968 vuelos de hubs, el 100,00 % tiene METAR en origen (faltan 124) y el 40,97 % en destino, prácticamente todos los que van a un hub. Ningún reporte usado es posterior a T_corte.
- **Antigüedad en origen:** mediana de 27 min, P90 de 53 y P99 de 59. El máximo, 240 min, es el tope de la tolerancia: son los huecos de H4.
- **Ausencias en origen:** `drct` falta en el 3,72 % de los vuelos (viento de dirección variable, `VRB`); los demás campos, en menos del 0,05 %.
- **Señal, en vuelos operados:** con tormenta en origen se retrasa el 58,5 %, frente al 22,8 % sin ella. Con visibilidad por debajo de 3 millas, el 36,5 % frente al 22,7 %, y con techo por debajo de 1.000 ft, el 28,2 % frente al 22,8 %.

### H11 · En BTS, los ausentes son estructurales

**2026-12-01 · `notebooks/01_eda_bts.ipynb`, feb-2024 a ene-2025, salidas desde hubs (3.569.311 vuelos)**

- `ArrDelay` falta solo en cancelados y desviados (1,5 %). Las cinco columnas de causa solo existen cuando `ArrDelay ≥ 15` (78 % vacías), y `CancellationCode` solo en los cancelados. Por eso cada fila tiene 1, 6 o 7 ausentes.
- Ninguna columna disponible antes del corte tiene ausentes: en BTS no hay nada que imputar.

### H12 · La prevalencia de retraso cambia mucho por mes

**2026-12-01 · `notebooks/01_eda_bts.ipynb`**

- El 22,2 % de los vuelos operados llega con 15 min o más, dentro de la predicción del plan (20–30 %). Por meses va del 14,0 % (oct-2024) al 32,4 % (jul-2024), y cinco meses quedan por debajo del 20 %. Las cancelaciones suben en los mismos meses: 3,15 % en julio y 2,58 % en enero, frente al 1,27 % del año.
- **Qué implica:** la prevalencia cambia entre entrenamiento, validación y test. AUC-PR hay que leerla contra la de cada conjunto, y el umbral de C5 se fija en validación.

### H13 · Security es el 0,2 % de los retrasos

**2026-12-01 · `notebooks/01_eda_bts.ipynb`**

- Causa dominante: LateAircraft 37,2 %, Carrier 33,6 %, NAS 25,5 %, Weather 3,4 % y Security 0,2 % (1.921 vuelos en el año, unos 160 al mes).
- **Para §10.3:** recomendado fusionar Security con Carrier. Weather como causa es rara porque BTS atribuye a NAS buena parte del efecto del tiempo no extremo.

### H14 · La población de hubs deja fuera tres de cada cuatro tamaños de aeropuerto

**2026-12-01 · `notebooks/01_eda_bts.ipynb`, todos los orígenes (7.071.537 vuelos)**

- Los 20 hubs son 20 de los 30 aeropuertos large y concentran el 50,5 % de los vuelos (el 77,8 % de los de tamaño large). Los aeropuertos medium, small y nonhub, 316 aeropuertos y el 35,1 % de los vuelos, quedan enteros fuera.
- **Qué implica:** con la población actual, el análisis de errores por tamaño (I3) solo compara hubs entre sí. Es un argumento para la decisión abierta de §10.1.

### H15 · `ArrDelay`: mayoría de adelantos y cola de hasta 56 h

**2026-12-01 · `notebooks/01_eda_bts.ipynb`, 3.514.856 vuelos operados**

- Mediana de −6 min; el 60,5 % llega antes de hora. P90 de 46 min, P99 de 208 y P99,9 de 676. Hay 48.538 vuelos (1,38 %) con 3 h o más y 3.002 con 12 h o más; el máximo es de 3.359 min. Media de 7,7.
- **Qué implica:** no se recorta, porque son retrasos reales. En R3 el MAE lo domina el cuerpo y el RMSE la cola: conviene reportar el error por tramos y probar una pérdida robusta.

### H16 · La hora de salida pesa más que cualquier otra numérica

**2026-12-01 · `notebooks/01_eda_bts.ipynb`**

- Spearman con `ArrDelay`: hora de salida 0,17, hora de llegada 0,15; distancia y duración, menos de 0,06 en valor absoluto. `Distance` y `CRSElapsedTime` tienen ρ = 0,98 entre sí.
- Por horas, el retraso sube del 8,3 % (salidas de las 5 h) al 31,4 % (20 h) y baja después: es el retraso que se acumula durante el día, coherente con LateAircraft como primera causa. Respalda la hora cíclica (P10) y la ventana de retrasos recientes (P6).

### H17 · Filas y prevalencia de cada corte, y el día de pausa

**2026-12-01 · `python -m auditorias.audit_p12` sobre `data/raw`; detalle en [results/p12_audit.md](../results/p12_audit.md)**

- **Cortes** (salidas desde hubs; prevalencia entre operados):

  | Corte | Entrena | Vuelos | Prevalencia | Valida | Vuelos | Prevalencia |
  |---|---|---|---|---|---|---|
  | 1 | feb → 30-mar-2024 | 549.083 | 20,4 % | abr-2024 | 293.901 | 20,9 % |
  | 2 | feb → 29-jun-2024 | 1.457.588 | 23,7 % | jul-2024 | 316.967 | 32,4 % |
  | 3 | feb → 29-sep-2024 | 2.382.240 | 24,4 % | oct-2024 | 311.703 | 14,0 % |
  | 4 | feb → 30-dic-2024 | 3.285.867 | 22,4 % | ene-2025 | 274.999 | 19,6 % |
  | Final | feb-2024 → 30-ene-2025 | 3.560.107 | 22,2 % | test feb-2025 → ene-2026 | 3.529.657 | se mide al final |

- **Lectura:** la prevalencia de validación va del 14,0 % al 32,4 %, mientras la de entrenamiento se queda entre el 20 % y el 24 %. Los resultados de cada corte se leen por separado, con su propia prevalencia. Del test solo se cuentan los vuelos programados: cuántos se operaron y cuántos se retrasaron son resultados del test.
- **El día de pausa basta:** en el año de entrenamiento, la etiqueta (salida programada + duración + retraso de llegada) se conoce antes de 48 h desde el inicio del día de salida en todos los vuelos salvo 32 de 3.505.735, con un máximo de 67 h. Solo importarían si cayeran el último día de entrenamiento de un corte.

### H18 · La congelación de `datos-v2`: 24 lotes, ninguno en cuarentena

**2026-12-01 · `python -m src.freeze` sobre `data/raw` (datos-v2, 20 hubs); detalle en [results/quality_report.md](../results/quality_report.md)**

- **Salida:** 24 Parquet (12 del año de desarrollo, feb-2024 a ene-2025; 12 de test, feb-2025 a ene-2026), 397 MB, con claves, etiquetas y las 109 variables de X. Son 6.980.095 vuelos operados de 7.098.968 que salen de hubs: fuera quedan 99.735 cancelados y 19.138 desviados.
- **Decisión por lote:** 19 ACEPTAR y 5 NOTIFICAR, todos esperados:
  - feb-2024 no tiene mes anterior para los bordes de P6 y P7, y ene-2026 no tiene mes siguiente;
  - en mar, ago y nov de 2025 hay un vuelo con más de 19,5 h programadas (H9);
  - en ene-2026, el pronóstico en origen cubre el 99,25 %, porque los vuelos de la noche del 31 caen fuera del periodo descargado.
- **Calidad:** 0 vuelos sin zona horaria, 0 duplicados, pronóstico en origen para el 99,97 % y METAR para casi el 100 %. El clima de destino falta hasta en el 60 %, porque solo hay clima para los 20 hubs (H5).
- **Reproducible:** la primera congelación se hizo sin commit. Repetida sobre `51031ff`, sin cambios pendientes, dio los mismos 24 SHA-256.
- **Publicada:** como capa `curated` de `datos-v2` (24 assets, 1-dic-2026), con una fila por archivo en `data/manifest.csv`. Se baja con `python -m src.data mount curated`, que verificó los 24.

### H19 · IEM repite 36 reportes con una copia incompleta de MADIS

**2026-12-02 · Emilio, en [A06](AUDITORIA_BASE_Y_PREPROCESAMIENTO.md#a06--load_iem-no-deduplica-timestamps-valid-repetidos-en-iem-asos); `python -m auditorias.audit_p9`, detalle en [results/p9_audit.md](../results/p9_audit.md)**

- **Qué se vio:** de 406.792 reportes, 36 pares comparten estación y minuto, repartidos en 12 hubs (BOS tiene 9). En los 36, una de las dos filas es una copia `AUTO … MADISHF` (el feed de alta frecuencia de MADIS), y esas 36 son todas las `MADISHF` de `datos-v2`. La copia siempre tiene menos campos informados: le faltan `tmpf` o `wxcodes`, y a veces da otra `vsby` u otro `sknt`.
- **Por qué importaba:** `join_metar()` usa `merge_asof`, que con dos filas a la misma hora toma la última. La copia MADIS iba detrás en 13 de los 36 pares, así que esos vuelos recibían el reporte incompleto. Ejemplo: ATL, 14-jun-2025 23:40 UTC, donde el METAR oficial trae `TS` y la copia no.
- **Decisión:** `prepare_metar()` se queda con el reporte con más campos informados de cada (estación, minuto); con empate, el primero del CSV. El número de reportes quitados queda en `attrs["metar_duplicates_dropped"]`, y `python -m src.freeze` lo escribirá en `decision_log.csv` (fila `todos · METAR duplicados`).
- **Efecto sobre los vuelos de hubs:** 14 vuelos más con tormenta en origen (49.696), 15 más con techo por debajo de 1.000 ft y 29 más con visibilidad por debajo de 3 millas. Los porcentajes de H10 no cambian al primer decimal.
- **Pendiente:** los Parquet de `datos-v2` se congelaron antes del arreglo. Se corrige en la próxima congelación, junto con A01, A04 y A07.

### H20 · La clave de negocio se repite una vez en 24 meses, y en un vuelo cancelado

**2026-12-02 · Camilo, al revisar [A04](AUDITORIA_BASE_Y_PREPROCESAMIENTO.md#a04--clave-de-negocio-incumplida-originairportid-ausente-y-control-de-unicidad-c3-permisivo); los 7.098.968 vuelos que salen de hubs, feb-2024 a ene-2026**

- **Conflictos de `FLIGHT_KEY`:** una sola clave repetida, dos filas. Es F9 3237 del 4-ene-2026 desde JFK (`OriginAirportID` 12478): una fila va a CVG y otra a LAS, las dos a las 06:59 y las dos **canceladas**. Por eso no llega a los Parquet, y C6 da 0 en todos los lotes.
- **`Origin` frente a `OriginAirportID`:** cada uno de los 20 hubs tiene un único `OriginAirportID` en el periodo. Para esta población, cambiar la clave no cambia qué filas se consideran el mismo vuelo; lo que cambia es que ahora la clave es la del contrato y se puede comprobar.
- **Cuarentena de etiqueta:** 11 vuelos de hubs operados quedan fuera de `splits/`: 1 en desarrollo (jul-2024) y 10 en test (2 en sep-2025, 1 en oct-2025 y 7 en nov-2025). 10 son retrasos sin minutos de causa, y 1 no tiene `ArrDelay`.
- **Congelación con D22:** sobre `65bd8cb`, sin cambios pendientes. Quedan 6.980.084 vuelos congelados (6.980.095 de H18 menos los 11), sin vacíos en las etiquetas y con las mismas decisiones por lote: 19 ACEPTAR y 5 NOTIFICAR. Se republicó la capa `curated` de `datos-v2`: 24 Parquet y `quarantine.parquet`, 25 assets que `mount curated` verificó.

### H21 · En Open-Meteo, `showers` es siempre 0 y `rain` es una resta

**2026-12-02 · Emilio, `notebooks/02_eda_weather.ipynb`, 175.680 horas-hub de feb-2024 a ene-2025**

- **Qué se vio:** el pronóstico está completo (8.784 horas en cada hub), salvo `rain`, vacía en el 84,6 % de las horas (H1). `showers_previous_day1` vale 0 en todas las horas del año, aunque `weather_code` marca chubascos (80–86) en 4.848. En las horas con lluvia, `precipitation = rain + snowfall × 10/7` con un error de 1e-15 mm.
- **Qué implica:** `rain` y `showers` no aportan nada que no esté en `precipitation` y `snowfall`: una es una resta y la otra, una constante. Propuesta: sacarlas de `FEATURES_ALLOWED` en origen y destino. Si se acepta, `reconstruct_rain()` deja de hacer falta para `X`.
- **En IEM**, los vacíos grandes son estructurales y significan «no ocurrió» (H2): `gust` y `wxcodes` faltan en el 84 % de los reportes y las capas de nubes 2–4 en el 42–94 %. Las variables de P9 tienen como mucho un 3 % de vacíos (`drct`, viento variable).

### H22 · El METAR no tiene huecos de más de 4 h, y casi la mitad de la lluvia es traza

**2026-12-02 · Emilio, `notebooks/02_eda_weather.ipynb`, 203.270 reportes de los 20 hubs**

- **Huecos:** el intervalo mediano entre reportes es de 60 min en los 20 hubs; el mayor es de 4 h justas (ATL y LAS), sin pasar la tolerancia de P9. Hay de 1,03 a 1,25 reportes por hora, por los SPECI. Las horas sin ningún reporte aparecen en 63 de los 240 hub-mes, y como mucho son el 1,08 % del mes (LAS, mar-2024). La cobertura del clima en origen no depende del hub ni del mes.
- **Trazas:** el 6,8 % de los reportes trae `T` en `p01i`, y las trazas son el 47 % de los reportes con precipitación positiva. El valor 0,0001 de D3 las deja por encima de 0 y por debajo de la primera cantidad medible: es la codificación correcta. Tratarlas como vacío borraría la mitad de los episodios de lluvia.
- **Racha:** falta en el 83,9 % de los reportes y se rellena con el viento sostenido (H2).

### H23 · Dos METAR con viento imposible; IQR y MAD no sirven para visibilidad ni precipitación

**2026-12-02 · Emilio, `notebooks/02_eda_weather.ipynb`**

- **Detectores:** IQR (3 × IQR) y MAD (5 × MAD) no marcan nada en temperatura, rocío, humedad ni techo, y menos del 0,1 % en viento y presión. En `vsby` y `p01i` el IQR vale 0: IQR marca el 17,6 % y el 14,4 %, y MAD no se puede calcular. Ahí lo «atípico» es la señal (niebla, lluvia), así que no se recorta.
- **Errores:** LAS, 23-ago-2024 18:56 UTC, `COR 180116G25KT` (116 kt con racha de 25), y MCO, 21-oct-2024 04:46 UTC, `30669KT` (69 kt sin racha ni fenómeno y con una dirección que no acaba en 0). Son los únicos dos reportes con más de 60 kt sin fenómeno. La racha menor que el sostenido aparece en otros dos: el de LAS y MCO el 9-oct-2024 21:53 UTC (huracán Milton), donde el texto dice `06018G27KT` pero IEM da `sknt` = 39, un error de IEM al decodificar el viento. El de LAS llega a 2 vuelos de desarrollo como último METAR antes del corte; el de MCO del 21-oct, a ninguno.
- **Reales:** los 119 °F de LAS el 7-jul-2024 y el techo de 0 ft (`VV000`) en CLT el 4-mar-2024.
- **Propuesta para P9 (con D20 y A05):** si la racha informada es menor que el viento sostenido, o este pasa de 60 kt sin fenómeno que lo explique, `sknt` (y la racha que se rellena con él) pasa a NA y `sknt_metar_*_was_missing` vale 1. **Aplicada como [D27](#d27--viento-imposible-en-el-metar-sknt-a-vacío) (2-dic, Emilio).**

### H24 · El pronóstico de 24 h acierta la temperatura y falla las tormentas

**2026-12-02 · Emilio, `notebooks/02_eda_weather.ipynb`, 175.575 pares hora-hub de pronóstico y METAR**

- **Temperatura:** MAE 1,7 °C y Pearson 0,98, con un sesgo frío de 1 °C en 19 de los 20 hubs. Humedad relativa: Pearson 0,88. Viento sostenido: Pearson 0,68, MAE 2,8 kt.
- **Tormenta:** de 1.342 horas-hub con tormenta observada, el pronóstico (WMO 95–99) la daba en el 13,5 %; de las 1.581 en que la pronosticaba, se observó en el 11,4 %. **Precipitación:** el pronóstico la da en 7.594 horas y el METAR la observa en 16.877; acierta 2 de cada 3 veces que la da, pero solo ve el 30 % de lo observado.
- **Qué implica:** las dos fuentes no son redundantes. La convección es local y de pocas horas, y solo el METAR en `T_corte` ve la que ya está pasando. Justifica cruzar las dos (P8 y P9) y medir su aporte por separado en I4.

### H25 · Parejas redundantes en el clima

**2026-12-02 · Emilio, `notebooks/02_eda_weather.ipynb`, Spearman**

- Pronóstico: `temperature_2m` y `apparent_temperature` (0,98), `wind_speed_10m` y `wind_gusts_10m` (0,83), `apparent_temperature` y `lifted_index` (−0,82). METAR: `sknt` y `gust` (0,98), porque la racha se rellena con el sostenido, y `ceiling_ft` y `sky_cover` (−0,88), porque sin capa BKN/OVC el techo vale 30.000 ft.
- **Qué implica:** en modelos lineales basta una de cada pareja. Racha y techo mezclan si existen y cuánto valen: es lo que separan `gust_excess_metar_*` y `has_ceiling_metar_*` (D20).

### H26 · Nieve, tormenta y engelante en el origen doblan o triplican el retraso

**2026-12-02 · Emilio, `notebooks/02_eda_weather.ipynb`, 3.514.855 vuelos de desarrollo congelados (media de retraso 22,2 %)**

- **Familias WMO pronosticadas en el origen (D19):** nieve 63,7 %, tormenta 48,2 %, chubascos 38,2 %, chubascos de nieve 35,4 %, llovizna 28,6 %, lluvia 28,2 %, despejado o nublado 21,2 % y niebla 13,7 % (la niebla se pronostica de madrugada, cuando hay pocos retrasos: H16). En el destino, el efecto es menor (tormenta 41,1 %).
- **Umbral de D14:** con códigos sueltos y `min_frequency` = 0,001, diez códigos caerían en «otros» (48, 53, 55, 65, 66, 75, 77, 82, 85 y 86; 0,28 % de los vuelos). Por familias, solo «chubascos de nieve» (1.874 vuelos, 0,05 %) queda por debajo. **Para D19:** unirla a «nieve», o codificar las familias sin `min_frequency`.
- **Fenómenos del último METAR antes del corte (origen):** engelante 59,9 %, tormenta 56,9 % y nieve 51,5 %, frente al 22 % sin ellos; lluvia 32,5 % y niebla o bruma 29,0 %. Con tormenta, la causa Weather pasa del 3,2 % al 12,1 % de los retrasos y LateAircraft del 37,0 % al 49,4 %; NAS baja del 25,7 % al 16,5 %.
- **Techo y racha:** con techo de cualquier altura, del 24,9 % al 26,7 %; sin techo, 19,2 %. Con racha informada, 28,3 %; sin ella, 21,0 %. Importa que existan más que su valor: respalda D20.


### H27 · Con un día de pausa, una etiqueta del corte 2 llegaba tarde; con dos, todos tienen más de 25 h de margen

**2026-12-02 · Camilo, en [A09](AUDITORIA_BASE_Y_PREPROCESAMIENTO.md#a09--fronteras-temporales-anomalías-de-bts-auditorías-de-23-meses-y-conservación-de-_raw); `python -m auditorias.audit_p12` sobre los 24 meses de `data/raw`, detalle en [results/p12_audit.md](../results/p12_audit.md) y `results/tables/p12_frontier.csv`. Sustituye las cifras de la tabla de H17**

- **Control:** en cada corte, la última etiqueta de entrenamiento (`CRSArr_utc + ArrDelay`, en UTC) frente al primer `T_corte_utc` de la evaluación. Sin los vuelos de duración imposible (D24). En el corte final solo se usa la hora programada del test.
- **Con un día (D13):** el corte 2 fallaba por un vuelo, AA 751 del 29-jun-2024 PHX→CMH, que aterrizó el 1-jul a las 03:49 UTC, 3,3 h después del primer corte de julio (00:29). El corte 4 tenía 0,8 h de margen. La auditoría termina con error en ese caso.
- **Con dos días (D26):**

  | Corte | Entrena | Vuelos | Prevalencia | Última etiqueta de train (UTC) | Primer corte evaluado (UTC) | Margen |
  |---|---|---|---|---|---|---|
  | 1 | feb → 29-mar-2024 | 540.069 | 20,4 % | 30-mar 21:39 (G4 262 DEN→AVL) | 1-abr 02:18 | 28,6 h |
  | 2 | feb → 28-jun-2024 | 1.448.026 | 23,6 % | 29-jun 23:04 (AA 10 LAX→JFK) | 1-jul 00:29 | 25,4 h |
  | 3 | feb → 28-sep-2024 | 2.371.561 | 24,4 % | 29-sep 22:30 (AA 276 SFO→JFK) | 1-oct 02:20 | 27,8 h |
  | 4 | feb → 29-dic-2024 | 3.275.627 | 22,4 % | 30-dic 23:36 (AA 1923 DFW→JAC) | 1-ene 03:28 | 27,9 h |
  | Final | feb-2024 → 29-ene-2025 | 3.550.813 | 22,2 % | 31-ene 00:21 (AA 2420 IAH→DFW) | 1-feb 03:45 | 27,4 h |

  Validación sin cambios: abr 293.901 vuelos (20,9 %), jul 316.967 (32,4 %), oct 311.703 (14,0 %), ene 274.999 (19,6 %). En la aproximación en hora local, ningún vuelo del año de entrenamiento tiene la etiqueta después de 72 h (máximo 67,1 h).
- **Qué implica:** la pausa de dos días deja más de un día de margen en todos los cortes, también para los vuelos con retrasos extremos (H15). La tabla de H17 queda como histórico de la partición con un día.

### H28 · IQR y MAD marcan como atípico el 42 % de los retrasos: no se recorta `ArrDelay`

**2026-12-02 · Camilo, en [A10](AUDITORIA_BASE_Y_PREPROCESAMIENTO.md); `notebooks/01_eda_bts.ipynb` §5b, 3.514.856 vuelos operados de hubs, feb-2024 a ene-2025**

- **Detectores (Playbook §2.2, §3.5):** IQR con k = 1,5 marca el 9,2 % de los vuelos (por encima de 50 min) y con k = 3 el 4,7 % (por encima de 89). MAD, con score modificado |M| > 3,5, marca el 9,1 % (por encima de 51 min). Por abajo, IQR solo marca el 0,05 % (adelantos de más de 54 min).
- **Qué marcan:** retrasos reales. Lo marcado con k = 1,5 es el 42 % de los vuelos retrasados (22,2 %, H12).
- **Depende del grupo:** el límite de IQR va de 33 min (oct-2024) a 83 min (jul-2024) por mes, de 29 a 75 por aerolínea y de 38 a 65 por hub. Un límite global marcaría sobre todo el verano y los hubs con más retraso.
- **Decisión:** conservar sin recortar ni winsorizar (`keep_and_flag`, H15). Los errores de horario salen por D24, que es una regla de validez, no por estos detectores. Para R: pérdida robusta (Huber) y error por tramos.
- **Unicidad en el mismo año:** 0 filas duplicadas y 0 conflictos de `FLIGHT_KEY` entre los vuelos de hubs. Ningún origen tiene más de un `OriginAirportID`. El único conflicto de los 24 meses es de ene-2026 (H20).
- **Representatividad relativa (S01, D17):** es el % de la muestra (vuelos de hubs con etiqueta válida) dividido entre el % de la población (todos los vuelos de BTS).
  - En origen: large 1,54; medium, small y nonhub 0.
  - En destino: large 0,84, medium 1,23, small 1,35 y nonhub 1,57.
  - Ningún tamaño de destino baja de 0,8, así que I3 se puede medir por `faa_size_dest`.

### H31 · I1 queda bloqueado: no se ha publicado el artefacto OOF

**2026-12-02 · Inspección de `dylan_branch`; sin leer ningún `test_*.parquet`**

- **Expectativa:** comparar el mejor candidato de regresión sin probabilidades frente a `P(retraso)` y las probabilidades de causa, usando el mismo subconjunto enlazado 1:1, los mismos cortes activos y la misma semilla. D21 deja abril fuera si no hay entrenamiento OOF antes del corte; los cortes 2–4 se evalúan solo si conservan entrenamiento y validación con cobertura.
- **Diagnóstico:** `data/processed/oof_probs.parquet` no existe en el checkout. El notebook 04 no contiene ejecución ni salidas guardadas. Los resultados R1 son baselines sobre desarrollo completo; R2/R5 son comparaciones sobre una muestra mensual de 180.000 filas, y su partición/contrato no coincide con la configuración posterior al merge (pausa de dos días y variables actualizadas). Ninguno sustituye el contraste I1 ni permite inferir el efecto de probabilidades.
- **Decisión:** no ajustar regresores con probabilidades sintéticas ni reportar métricas, calidad o aporte de la clasificación. Se deja el experimento preparado en `notebooks/05_regression.ipynb`, pero bloqueado hasta disponer de OOF real y de datos de desarrollo compatibles con el contrato activo. Al desbloquearlo, se registrarán cobertura, parámetros, métricas por corte, sesgo, Δ pareadas y cumplimiento de la regla dual; no se declarará modelo final.

### H32 · Los Parquet montados de desarrollo no cumplen el contrato activo de `FEATURES_ALLOWED`

**2026-12-03 · Auditoría de esquema y claves de los 12 `desarrollo_*.parquet`; sin abrir `test_*.parquet`**

- **Expectativa:** cada lote de desarrollo debe contener las variables permitidas por `config.FEATURES_ALLOWED` y una clave completa para que C7 pueda entrenar y el regresor pueda unir probabilidades 1:1.
- **Diagnóstico:** los 12 lotes comparten la misma discrepancia: falta `recent_delay_was_missing` (requerida por la configuración activa) y permanece la variable histórica `faa_size_origin`. En `desarrollo_2024-08.parquet` se encontró además una clave nula de `Flight_Number_Reporting_Airline`. El artefacto `data/processed/oof_probs.parquet` tampoco existe.
- **Decisión:** no ejecutar C7/I1 con columnas omitidas, no eliminar la variable exigida para hacer pasar la carga y no sustituir la clave nula por un identificador artificial. Preprocesamiento/P14 debe reconciliar y volver a publicar los lotes de desarrollo, conservando el test intacto; después se podrá generar OOF y medir I1. El cargador I1 ya acepta el formato C7 `p_<clase>` y lo normaliza internamente a `prob_<clase>`.
- **Resolución (3-dic, Camilo, con el visto bueno de Emilio):** el código ya generaba `recent_delay_was_missing` (D20) y mandaba la clave incompleta a la cuarentena (H30); el problema era solo de congelación. Se congelaron otra vez los 24 meses, también los 12 de test: a los `test_*` anteriores les faltaban las 9 variables nuevas (D19, D20) y I2 no habría podido cargarlos. Congelar no evalúa ningún modelo sobre el test. `check_curated_schema()` (`src/data/checks.py`) compara cada Parquet con `FEATURES_ALLOWED`, `python -m src.data mount curated` sale con error si falta alguna, y `src.freeze` se niega a escribir un lote incompleto.

### H33 · Revalidación inicial de regresión tras P14/D35

**2026-12-03 · `dylan_branch`, `datos-v2`; sin abrir `test_*.parquet`**

- **Expectativa:** revalidar R1 sobre todo el desarrollo con 115 features y cortes de dos días; comparar los dos candidatos LightGBM de R5 sobre una muestra única por modelo, semilla 42, mismas filas y cortes. Exigir a cada candidato superar `train_mean` en RMSE y `zero` en MedAE en todos los cortes.
- **Diagnóstico:** 12/12 Parquet de desarrollo coinciden con `data/manifest.csv`, pasan el lector estricto y suman 3.514.854 filas. R1 completo muestra que `recent_delay_rule` empeora RMSE en los cortes 1, 2 y 4 y empata MedAE con `zero` en el corte 2. En la muestra común de 180.000 vuelos, LightGBM L1 pasa la regla dual en 4/4; su sesgo medio es −10,67 min (−18,13 en julio). LightGBM L2 mejora RMSE en 4/4, pero falla MedAE en todos. Los universos de R1 y R2 no se comparan entre sí. Métricas y Δ por corte están en `results/experiment_log.md` y `results/tables/r*_recheck_*_2026-12-03.csv`.
- **Decisión:** descartar `recent_delay_rule` como candidato a superar la regla dual; conservar L1 únicamente como candidato provisional de muestra y no seleccionar un modelo final. El sesgo negativo de L1 requiere diagnóstico R3/R4; es una observación, no una explicación causal ni motivo para añadir variables. La mejora por probabilidades queda sin medir hasta que C7 produzca OOF real para I1.

### H34 · Comparación ampliada R2 y diagnósticos R3/R4 sobre datos actuales

**2026-12-03 · `dylan_branch`, muestra común de desarrollo; sin abrir `test_*.parquet`**

- **Expectativa:** contrastar las familias R2 sobre los mismos 180.000 vuelos, cuatro cortes activos y semilla 42; aplicar en cada corte la regla dual, y usar solo una variante elegible para los diagnósticos R3/R4.
- **Diagnóstico:** se compararon 15 variantes con 115 features y dos días de pausa. `lightgbm_l1` fue la única que pasó la regla dual 4/4 (RMSE medio 52,36; MedAE 11,46; sesgo −10,67 min). `lightgbm_tuned` tuvo el mejor RMSE medio (51,20), pero falló MedAE en 4/4. Para L1, los vuelos con retraso ≥180 min fueron el 0,57–2,83 % por corte y aportaron el 63,70–71,53 % del MSE; su sesgo en ese tramo fue negativo en todos los cortes. Julio fue el bloque más difícil (RMSE 64,61; sesgo −18,13). Los hallazgos por hora, hub y tamaño FAA son descriptivos y no sostienen causalidad ni incorporación de variables.
- **Decisión (estado al cierre de H34):** mantener L1 como candidato, no como modelo final; la confirmación full-dev y la ejecución I1 estaban pendientes. Ambas se completaron después: L1 quedó confirmado como baseline provisional (D36) e I1 se registró en H35. Evidencia y parámetros de H34 en `results/experiment_log.md`, `scripts/revalidate_regression.py` y las tablas `r2_full_candidates_sample_*`, `r3_*_recheck_*`, `r3_lightgbm_l1_bins_by_block_*` y `r4_recheck_*` de `results/tables/`.

### H35 · OOF completo enlaza con desarrollo, pero su aporte no es consistente por corte

**2026-12-03 · I1 en muestra común; sin abrir `test_*.parquet`**

- **Expectativa:** comprobar si `binary_only` o `all_causes` mejora al baseline L1 sin OOF, usando las mismas filas enlazadas 1:1, los mismos cortes temporales activos y los criterios duales de `train_mean`/`zero`.
- **Validación y diseño:** el Parquet externo coincide con el SHA-256 publicado por C7 (`2e33b0aaf1d3392a898e0b9de86f6b589273738a480f657011b7e8c0ba04fbfb`). El validador C7 pasa para 2.961.054 filas, las claves de cada uno de los diez meses coinciden exactamente con desarrollo y las cinco probabilidades suman 1 (desviación máxima `4,44e-16`). C7 registra `uncommitted_changes=true`, limitación de procedencia que se conserva en el contexto. La comparación usa 15.000 filas por mes como máximo, semilla 42 y 115 features; 150.000 vuelos OOF se enlazan, con cortes 2–4 activos. Corte 1 se omite porque no tiene entrenamiento con cobertura OOF.
- **Medido:** `none`, `binary_only` y `all_causes` pasan la regla dual en 3/3 cortes activos, pero esto no es el criterio de cuatro cortes ni autoriza selección final. Contra `none`, `binary_only` cambia RMSE −0,125 / +0,297 / −0,571 min y MedAE −0,157 / −0,452 / +0,179 (cortes 2/3/4). `all_causes` cambia RMSE −0,200 / +0,275 / −0,651 y MedAE −0,156 / −0,531 / +0,383. `all_causes` frente a `binary_only` mejora RMSE en los tres cortes (media −0,059), pero empeora MedAE en media `+0,042` min. Las diferencias son pequeñas y no uniformes frente a `none`.
- **Decisión y límites:** conservar `none` como referencia provisional y no atribuir una mejora robusta a las probabilidades; no se declara modelo final. No se cambió objetivo ni se ajustaron segmentos con estas validaciones. El cuaderno y las tablas/metadata reproducibles están en `notebooks/06_hierarchical_pipeline.ipynb` y `results/tables/i1_oof_*_2026-12-03.*`; el Parquet entregado permanece fuera de Git.
