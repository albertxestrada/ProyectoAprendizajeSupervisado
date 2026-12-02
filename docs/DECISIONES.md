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

**2026-12-01 · decide Camilo, en [P12](PLAN.md#p12--partición-temporal-con-separación)**

- **Qué:** la partición del PLAN (§6.2). Cuatro cortes que entrenan desde el 1-feb-2024 y validan abril, julio y octubre de 2024 y enero de 2025. El modelo final entrena del 1-feb-2024 al 30-ene-2025, y el test va del 1-feb-2025 al 31-ene-2026. Hay un día de pausa antes de cada validación y antes del test.
- **Descartada:** un solo corte, con entrenamiento de feb-2024 a ago-2025, validación sep–oct 2025 y test nov–dic 2025. Figuraba en el ESTADO como «las fechas del plan», pero no lo eran.
- **Por qué:**
  - La prevalencia cambia del 14 % al 32 % según el mes (H12). Validar en las cuatro estaciones elige modelos y umbrales que sirven todo el año. La opción descartada validaba en sep–oct, los meses más tranquilos, y medía solo nov–dic.
  - El test de un año completo incluye verano e invierno, lo que importa en un proyecto centrado en el clima.
  - El EDA y el tamaño FAA ya usan justo el año de entrenamiento.
- **Código:** las fechas están en `config.py`. `temporal_folds()` deriva las de cada corte y falla si algo se solapa; `split_fold()` parte un corte y `cv_splits()` da los índices para el `cv=` de scikit-learn.
- **Coste si es un error:** el modelo final solo ve 12 de los 24 meses, y el test llega hasta 12 meses después del último dato de entrenamiento, más que en la operación real, donde se reentrenaría cada mes (I6).

### D14 · Preprocesado: cinco ramas ajustadas solo con train

**2026-12-01 · decide Camilo, en [P13](PLAN.md#p13--transformaciones-dentro-de-un-pipeline); revisan Alberto y Dylan, que lo usan en C y R**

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
- **Relacionado, pero aparte:** el tamaño FAA se calcula hoy con las salidas del año de desarrollo (D12). Pasar a la tabla oficial de embarques FAA CY 2023 es B3 (Camilo) y no depende de esta decisión.
- **Coste si es un error:** si el profesor exige equidad para orígenes pequeños, no hay forma de medirla sin `datos-v3`. Hacerla después significa congelar otra vez y repetir C y R. El código ya lo admite (`hubs=None`, `python -m src.freeze`), pero gasta tiempo de calendario.

### D18 · `Delay_Security` se fusiona con `Delay_Carrier`: cinco clases

**2026-12-02 · decide el equipo, a propuesta de Emilio, en [§5.2](PLAN_v2.md#5-decisiones-a-cerrar-antes-de-modelar), [P5](PLAN_v2.md#fase-1--preprocesamiento-ajustes-v2-sobre-p1p14) y C6; cierra lo abierto en H6 y H13**

- **Qué:** el clasificador trabaja con cinco clases: `OnTime`, `Delay_Carrier`, `Delay_Weather`, `Delay_NAS` y `Delay_LateAircraft`. Un vuelo cuya causa dominante sea `SecurityDelay` se etiqueta como `Delay_Carrier`. El desempate de P5 no cambia. Cambian `CLASSIFICATION_LABELS` en `config.py` y el mapeo de `src/preprocessing.py`, y la clase original queda en una columna aparte para poder auditarla.
- **Por qué:**
  - Security es el 0,2 % de los retrasos: 1.921 vuelos en el año de desarrollo, unos 160 al mes (H13), y el 0,05 % de las etiquetas válidas (H6). Hay meses de validación con tan pocos casos que su AUC-PR por clase sería ruido.
  - Fusionar niveles raros está en el temario [S03]. Se elige Carrier, como propone el plan, porque es la única de las cuatro que no es el tiempo, el sistema aéreo ni el avión anterior, y Security tampoco es ninguna de ellas.
  - Con cinco columnas, `oof_probs.parquet` y la media macro de C6 no arrastran una clase que nunca se aprende.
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

### D20 · Variables nuevas en la lista blanca

**2026-12-02 · decide el equipo, a propuesta de Emilio, en [P2](PLAN_v2.md#fase-1--preprocesamiento-ajustes-v2-sobre-p1p14), P6, P9 y P13; cambia en parte D10 y D11**

- **Qué entra en `FEATURES_ALLOWED`** (cada una con su disponibilidad en `FEATURE_AVAILABILITY`):
  - `recent_delay_was_missing`: 1 si la ventana de P6 está vacía. Es el 25,8 % de los vuelos (H7), y sin el indicador la mediana imputada se confunde con un dato real.
  - `has_ceiling_metar_{lado}`: 1 si hay capa BKN, OVC o VV. El 44,6 % de los reportes no la tiene (H10), y el tope de 30.000 ft de D11 lo lee un modelo lineal como una altura real.
  - `gust_excess_metar_{lado}` = `gust − sknt`. Como `gust` se rellena con `sknt` cuando no hay racha (D11), la diferencia aísla la racha de verdad.
  - En `METAR_WX_GROUPS`: `SQ` (turbonada) y `FC` (tromba o nube embudo), en un grupo nuevo `wx_severe`.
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

### D24 · Regresión consume Parquet limpio mediante contrato y lista blanca por familias

**2026-12-01 · decide Dylan; reemplazada por [D27](#d27--toda-transformación-de-x-viene-de-preprocesamiento-regresión-solo-envuelve-opcionalmente-el-objetivo-y) y finalmente por [D28](#d28--acoplamiento-de-regresión-a-los-24-parquets-mensuales-de-p14-los-cortes-de-p12-y-el-pipeline-de-p13)**

- **Qué:** el paquete `src/regression/` no implementa limpieza, cruces temporales ni ingeniería de características. Exige recibir `splits/*.parquet` ya limpios desde preprocesamiento y valida la frontera en `src/regression/schema.py` e `io.py` con una lista blanca declarativa por familias (`numeric`, `ordinal`, `categorical` y `prob_*`) y un guardia explícito (`FORBIDDEN_POST_CUTOFF`) que rechaza cualquier variable posterior a $T - 4\text{ h}$. `load_all_splits` carga solo `train` y `val` por defecto para proteger el uso único de `test`.
- **Por qué:**
  - Preprocesamiento entregará primero datos limpios en Parquet mientras se completa la ingeniería de características (`P6–P10`). Tomar la intersección entre las columnas presentes y la lista blanca permite probar los modelos desde el primer Parquet limpio e incorporar automáticamente las variables nuevas cuando lleguen, sin reescribir código ni duplicar transformaciones de compañeros.
  - Como `splits/*.parquet` es compartido con clasificación (`04_classification`), columnas como `delay_label` pueden venir legítimamente en el archivo: el extractor las ignora y las excluye de `X`, pero falla en voz alta si entran crudos de fuga (`DepDelay`, `AirTime`, `CarrierDelay`, `Cancelled`, `Tail_Number`, `Div1*..Div5*`).
- **Cómo se comprueba:** 9 pruebas unitarias en `tests/regression/test_schema_io.py` sobre Parquets sintéticos con y sin ingeniería de características.
- **Coste si es un error:** si preprocesamiento bautiza una variable nueva con un nombre no contemplado en `DEFAULT_SCHEMA`, quedará fuera de `X` (registrada en `LoadedSplit.ignored_columns`) hasta añadir su nombre a la lista blanca o sincronizarla con `config.FEATURES_ALLOWED` (`P2`).

### D25 · Las ventanas crecientes de regresión dejan días calendario completos de colchón

**2026-12-01 · decide Dylan; alineado con [PLAN.md · 6.2](PLAN.md#62-partición-temporal) y [P12](PLAN.md#p12--partición-temporal-con-separación); fechas de `OFFICIAL_BLOCKS` actualizadas en [D28](#d28--acoplamiento-de-regresión-a-los-24-parquets-mensuales-de-p14-los-cortes-de-p12-y-el-pipeline-de-p13) según [D13](#d13--partición-cuatro-cortes-que-crecen-y-un-año-de-test)**

- **Qué:** `ExpandingTemporalSplitter` (`src/regression/splits.py`) exige al menos `gap_days = 1` día calendario completo vacío entre `train_end` y `val_start` en cada bloque (por ejemplo, en `OFFICIAL_BLOCKS` el bloque 1 entrena hasta el `2024-11-29`, excluye el `2024-11-30` y valida del `2024-12-01` al `2025-01-31`), manteniendo las ventanas de validación contiguas entre sí y rechazando cualquier fecha posterior a `max_allowed_date` cuando se fija la frontera de desarrollo. Si el Parquet provisional cubre un periodo más corto, `build_expanding_blocks` reparte automáticamente el tramo tras el calentamiento inicial con el mismo colchón.
- **Por qué:**
  - Con `FlightDate` a medianoche, dos días consecutivos (`Nov 30` y `Dec 1`) parecen distar `1 day`, pero un vuelo a las `23:55` y otro a las `00:05` están a diez minutos y sus ventanas de retrasos recientes (`2 h` antes de $T - 4\text{ h}$) se cruzan. Dejar un día calendario completo garantiza más de `24 h` reales de separación incluso con marcas horarias UTC.
  - Al mantener contiguas las ventanas de validación $[v_{\text{start}, k}, v_{\text{end}, k}]$ y retroceder solo `train_end` un día antes de cada $v_{\text{start}, k}$, no se pierde ningún vuelo poscalentamiento al cruzar con `oof_probs.parquet` en `C7`/`I1`.
- **Cómo se comprueba:** 6 pruebas en `tests/regression/test_splits.py` sobre `OFFICIAL_BLOCKS`, rangos cortos desordenados, marcas `UTC` en borde de medianoche y bloqueo de fechas de `test`.
- **Coste si es un error:** en cada bloque el entrenamiento prescinde de las filas del día colchón previo a `val_start` (~0,2 % de un año y medio), pérdida despreciable frente a la garantía anti-fuga.

### D26 · RMSE como métrica principal (casos atípicos), MedAE como secundaria (centro) y exclusión de MAPE

**2026-12-01 · decide Dylan; ajusta el criterio de selección respecto a [PLAN.md · R3](PLAN.md#r3--métricas-y-cola-larga) e [I1](PLAN.md#i1--regresor-con-y-sin-probabilidades)**

- **Qué:** en `src/regression/metrics.py` y `src/evaluation.py` se establece `PRIMARY_METRIC = "rmse"` y `SECONDARY_METRIC = "median_ae"` (MedAE), seguidas de `mae`, `r2` y `mean_error` como reporte complementario, dejando `mape = NaN` siempre que exista algún valor real $\le 0$. `metrics_by_delay_bin` desglosa esas mismas métricas en cinco tramos semiabiertos disjuntos $(-\infty, 0)$, $[0, 15)$, $[15, 60)$, $[60, 180)$ y $[180, +\infty)$, `paired_block_comparison` mide $\Delta_k$ bloque a bloque y `bootstrap_metric_ci` calcula intervalos para `rmse`, `median_ae` o `mae`.
- **Por qué:**
  - En un problema dominado en un ~75–80 % por vuelos puntuales, optimizar solo `MAE` incentiva predicciones conservadoras pegadas a `0` que ignoran las grandes disrupciones. **RMSE** castiga cuadráticamente los casos atípicos de la cola —el caos aéreo que más perjudica al pasajero y donde más pueden aportar las probabilidades de causa de `I1`—, mientras que **MedAE** vigila de forma robusta el error típico en el centro sin contaminarse por valores extremos.
  - `ArrDelay` vale cero o es negativo en vuelos puntuales o adelantados: dividir por $|y|$ en `MAPE` explota ([S04]). Se conserva la clave con `NaN` y solo se calcula si todos los valores son estrictamente positivos.
  - Con intervalos semiabiertos $[a, b)$, el corte en `15.0` coincide con `ArrDel15` de BTS y la suma de los cinco tramos cuadra con el total; submuestrear los gráficos a `20.000` puntos e iterar el *bootstrap* vector a vector protege el límite de `8 GiB` de RAM.
- **Cómo se comprueba:** 8 pruebas en `tests/regression/test_metrics.py`, incluyendo un caso sintético con 9 vuelos centrales y 1 atípico severo que verifica cómo `MedAE` retiene el centro (`2 min`) mientras `RMSE` captura la cola (`> 63 min`).
- **Coste si es un error:** `RMSE` es más sensible a retrasos extremos aislados (p. ej. averías de muchas horas impredecibles a $T - 4\text{ h}$); leerlo siempre en pareja con `MedAE` y con la tabla de 5 tramos evita elegir un modelo inestable por un único valor extremo.

### D27 · Toda transformación de `X` viene de Preprocesamiento; Regresión solo envuelve opcionalmente el objetivo `y`

**2026-12-01 · decide Dylan; reemplazaba a D24 antes del cierre de Fase 1; reemplazada en el formato físico de `splits/*.parquet` por [D28](#d28--acoplamiento-de-regresión-a-los-24-parquets-mensuales-de-p14-los-cortes-de-p12-y-el-pipeline-de-p13) ([D14](#d14--preprocesado-cinco-ramas-ajustadas-solo-con-train) y [D15](#d15--calidad-por-lote-mensual-y-congelación-en-parquet))**

- **Qué:** se elimina cualquier imputación, escalado o codificación ordinal/one-hot dentro de `src/regression/`. `schema.py` e `io.py` exigen que todas las columnas predictoras `X` de `splits/*.parquet` lleguen **ya numéricas, finitas y sin nulos** desde Preprocesamiento (`P13`/`P14`), separando en `LoadedSplit.meta` las columnas auxiliares no predictoras (`delay_label`, `Origin`, `faa_hub_size`, `dep_hour_local`, `recent_delay_median_raw`). `src/regression/pipeline.py` pasa `X` intacta al estimador y limita su alcance a la variante opcional sobre el objetivo `ArrDelay` (`TransformedTargetRegressor` con `signed_log1p` y `signed_expm1`, propia de `R3`).
- **Por qué:**
  - En el reparto del [PLAN.md](PLAN.md#7-tabla-de-acción), imputación, escalado, codificación y niveles raros pertenecen íntegramente a Preprocesamiento (`P10`, `P13`, `P14`). Reimplementarlos en Regresión duplicaría lógica del equipo y arriesgaría re-escalar o re-codificar matrices ya transformadas.
  - Al aceptar automáticamente toda columna numérica finita que no sea clave, fecha, metadato ni columna prohibida post-corte (o validar contra `allowed_features` cuando `P2` congele la lista), las nuevas columnas one-hot y de ingeniería de características que Preprocesamiento vaya añadiendo entran solas a `X` sin tocar código en Regresión.
- **Cómo se comprueba:** 13 pruebas entre `tests/regression/test_schema_io.py` y `tests/regression/test_pipeline.py` verificando rechazo explícito de texto sin codificar o `NaN` en `X`, paso bit a bit intacto de `X` al estimador e inversibilidad exacta de `signed_log1p`/`signed_expm1`.
- **Coste si es un error:** si Preprocesamiento guarda una columna auxiliar en texto que no figure en `KNOWN_METADATA_COLS`, `io.py` fallará avisando qué columna llegó sin codificar hasta declararla como metadato o codificarla en `P13`.

### D28 · Acoplamiento de Regresión a los 24 Parquets mensuales de P14, los cortes de P12 y el Pipeline de P13

**2026-12-02 · decide Dylan, al integrar la entrega de Fase 1 ([D10](#d10--convención-de-nombres-y-lista-blanca-de-x), [D13](#d13--partición-cuatro-cortes-que-crecen-y-un-año-de-test), [D14](#d14--preprocesado-cinco-ramas-ajustadas-solo-con-train) y [D15](#d15--calidad-por-lote-mensual-y-congelación-en-parquet)); reemplaza a D24 y D27 en el contrato físico de entrada y actualiza las fechas de D25**

- **Qué:** se alinea `src/regression/` con los artefactos definitivos de Fase 1 montados mediante `python -m src.data mount curated` (`24` lotes `data/processed/splits/{train|test}_AAAA-MM.parquet`, `397 MB`), manteniendo **cero** lógica propia de limpieza, ingeniería o transformación de características en Regresión:
  - `schema.py` fija `DEFAULT_ALLOWED_FEATURES = tuple(config.FEATURE_AVAILABILITY)` (`109` variables de `P2`), la clave única de 6 columnas de `src.quality.KEY` (`FlightDate`, `Reporting_Airline`, `Flight_Number_Reporting_Airline`, `Origin`, `Dest`, `CRSDep_utc`) y una lista explícita `RAW_POST_CUTOFF_COLUMNS` para no confundir el inventario documental `config.LEAKAGE_COLUMNS` (que incluye `FlightDate` u `Origin`) con columnas prohibidas.
  - `io.py` conserva `X` en sus tipos originales compactos (`float32`, enteros y categorías en texto con sus `NaN` pre-`P13`), proyecta en `LoadedSplit.meta` las columnas en unidades reales necesarias para `R1` (`recent_delay_median`, `recent_flight_count`) y `R4`/`I3` (`Origin`, `Dest`, `faa_size_origin`, `faa_size_dest`, `CRSDep_utc`, `delay_label`), e incorpora `load_frozen_split` con submuestreo estratificado determinista por mes (`max_rows_per_month` / `sample_frac`, `RANDOM_STATE = 42`) dejando `test_*.parquet` intacto por defecto.
  - `splits.py` deriva `OFFICIAL_BLOCKS` (`corte_1`..`corte_4`: validaciones estacionales en `abr-2024`, `jul-2024`, `oct-2024` y `ene-2025` con 1 día de pausa) directamente de `src.preprocessing.temporal_folds()`, más `final_train_indices` hasta `FINAL_TRAIN_END = 2025-01-30`.
  - `pipeline.py` delega el 100 % de la transformación de `X` en `src.pipeline.build_preprocessor(scale=...)` (`float32` por pliegue) y añade únicamente un paso directo en `float32` para las columnas `prob_*` fuera de pliegue en `I1` (que `feature_groups()` rechazaría por no pertenecer a `FEATURES_ALLOWED`) junto a la opción `signed_log1p` sobre `y` (`R3`).
- **Por qué:**
  - En validación cruzada temporal (`P12`/`P13`), los estadísticos de imputación, escalado y niveles raros no pueden congelarse precalculados en los Parquets sin filtrar información futura entre `corte_1`..`corte_4`; por eso `P14` congela las `109` variables limpias pre-`ColumnTransformer` y `src.pipeline.build_preprocessor` las transforma a `309` columnas `float32` dentro de cada corte.
  - Con `363 MB/mes` tras expandir a `309` columnas (`~4,3 GB` el año de entrenamiento), muestrear de forma estratificada mes a mes antes de concatenar evita desbordar los `8 GiB` de RAM al ajustar ensambles, y mantener `prob_*` en `float32` impide que `np.hstack` duplique la matriz a `float64` en `I1`.
- **Cómo se comprueba:** 27 pruebas en `tests/regression/` (`1,28 s`), incluyendo igualdad exacta índice a índice entre `ExpandingTemporalSplitter.from_official` y `src.preprocessing.cv_splits`, equivalencia bit a bit con `src.pipeline.build_pipeline`, paso en `float32` de `prob_*` y prueba de humo real sobre `data/processed/splits/train_2024-03.parquet`.
- **Coste si es un error:** al activar `max_rows_per_month` o `sample_frac` para modelos pesados se entrena con una submuestra de los `3,51 M` vuelos de desarrollo; su impacto real sobre `RMSE` y `MedAE` se cuantificará explícitamente en la curva de capacidad cronológica de `R4`.

### D29 · Regla de retrasos recientes en R1 con respaldo sin fuga en ventanas vacías y anclas relativas de R3

**2026-12-02 · decide Dylan, en [R1](PLAN.md#r1--baselines) y [R3](PLAN.md#r3--métricas-y-cola-larga)**

- **Qué:** `src/regression/baselines.py` implementa los cuatro baselines de `R1` (`zero`, `train_median`, `train_mean` y `recent_delay_rule`) junto con sus hipótesis previas escritas antes de medir (`BASELINE_HYPOTHESES`). En `RecentDelayRuleRegressor`, cuando `recent_delay_median` (`P6`) está en `NaN` por ausencia de llegadas previas de la aerolínea en la ventana de `2 h` (`25,8 %` de los vuelos, concentrados antes de las 10:00 locales según [H7](#h7--la-ventana-de-retrasos-sobre-los-vuelos-de-hubs)), se predice un valor de respaldo aprendido exclusivamente sobre el `y_train` del corte activo (`fallback="train_median"` por defecto). Además, `src/regression/evaluate.py` (`evaluate_models_cv`) mide corte a corte `RMSE`, `MedAE`, `MAE`, $R^2$, sesgo medio y brecha `val_rmse - train_rmse`, liberando cada modelo al terminar el pliegue (`8 GiB` RAM) y calculando automáticamente las dos metas relativas de `PLAN.md · R3` (`beats_mean_on_rmse_all_blocks` y `beats_zero_on_medae_all_blocks`).
- **Por qué:**
  - Las métricas de regresión exigen predicciones finitas en el 100 % de las filas de validación: descartar el `25,8 %` de vuelos matinales cambiaría la población evaluada frente al resto de modelos, y rellenar con un estadístico global filtraría información entre cortes. Calcular el respaldo solo con `y_train` de cada corte mantiene exactamente la misma muestra y cero fuga.
  - Declarar `BASELINE_HYPOTHESES` en código antes de ejecutar el cuaderno cumple el requisito de `R1` («con la predicción escrita antes») y deja automatizada para `R2` e `I1` la verificación de superar simultáneamente a `train_mean` en `RMSE` y a `zero` en `MedAE` en los cuatro cortes.
- **Cómo se comprueba:** 5 pruebas en `tests/regression/test_baselines.py` (`32` en total en `tests/regression/`), incluida la corrida real sobre los 12 lotes `train_*.parquet` en `corte_1`..`corte_4` donde `train_mean` bate a `zero` en `RMSE`.
- **Coste si es un error:** usar `train_median` (~`-6 min`, [H15](#h15--arrdelay-mayoría-de-adelantos-y-cola-de-hasta-56-h)) como respaldo en salidas matinales sin ventana reciente prioriza el centro (`MedAE`) —coherente con que a primera hora solo se retrasa el `8,3 %` de vuelos ([H16](#h16--la-hora-de-salida-pesa-más-que-cualquier-otra-numérica))— frente a usar `train_mean` (~`+7,7 min`); `fallback` queda parametrizado (`"train_median" | "train_mean" | "zero"`) para poder contrastarlo en `05_regression.ipynb`.

### D30 · Catálogo de modelos R2 (L2 vs. L1 en LightGBM, exclusión de SVR) y parada temprana cronológica interna

**2026-12-02 · decide Dylan, en [R2](PLAN.md#r2--modelos) y [R3](PLAN.md#r3--métricas-y-cola-larga)**

- **Qué:** `src/regression/models.py` construye el catálogo completo de `R2` delegando `X` a `src.pipeline.build_preprocessor` (`scale=True` en `linear`, `ridge`, `lasso` y `elastic_net`; `scale=False` en `decision_tree`, `random_forest`, `lightgbm`, `lightgbm_l1` y `xgboost` opcional), documenta la exclusión de `SVR` (`EXCLUDED_CANDIDATES`) e implementa `fit_boosting_with_chronological_early_stopping`, que separa el tramo cronológico final del propio `train` con al menos `1` día calendario de pausa (`gap_days >= 1`) y ajusta `prep` exclusivamente con `inner_train`. Además, `src/regression/tuning.py` (`tune_candidate_cv`) ejecuta búsqueda determinista sobre `corte_1`..`corte_4` con escalas logarítmicas, seleccionando por `RMSE` medio (desempate `MedAE`) y calculando $\Delta_k$ corte a corte entre la primera y la segunda configuración (`S07`).
- **Por qué:**
  - Ante una cola derecha de hasta `3.359 min` ([H15](#h15--arrdelay-mayoría-de-adelantos-y-cola-de-hasta-56-h)), comparar `LGBMRegressor(objective="regression")` (pérdida L2 alineada con `RMSE`) frente a `LGBMRegressor(objective="regression_l1")` (pérdida L1 robusta alineada con `MedAE`/`MAE`) mide directamente el compromiso entre casos atípicos y centro establecido en [D26](#d26--rmse-como-métrica-principal-casos-atípicos-medae-como-secundaria-centro-y-exclusión-de-mape). En ambos se fija `subsample_freq=1` para que `subsample < 1` actúe efectivamente.
  - `SVR` no lineal requiere memoria $\mathcal{O}(n^2)$ y tiempo $\mathcal{O}(n^2\text{–}n^3)$, inviable con $0,55\text{ M–}3,29\text{ M}$ vuelos por corte dentro del tope de `8 GiB` de RAM ([PLAN.md · R2](PLAN.md#r2--modelos)).
  - Usar `val_idx` del corte externo en `early_stopping` filtraría el mes de validación al decidir el número de árboles; reservar una cola cronológica interna de `train` con `1` día de pausa y ajustar `prep` solo en `inner_train` respeta los Principios 1 y 2 ([S06]).
- **Cómo se comprueba:** 4 pruebas en `tests/regression/test_models.py` (`36` en total en `tests/regression/`, sin avisos), verificando `StandardScaler` solo en modelos lineales, ajuste y predicción finita en todas las familias, aislamiento de `val_idx` con `gap_days >= 1` en parada temprana (con y sin `signed_log1p`) y determinismo + $\Delta_k$ en `tune_candidate_cv`.
- **Coste si es un error:** reservar el `15 %` cronológico final de `train` para parada temprana reduce ligeramente las filas más recientes vistas por los árboles de ese pliegue; si en `05_regression.ipynb` penalizara el aprendizaje estacional, puede fijarse el `best_iteration` medio observado y reajustar sobre todo el `train` del corte.

### D31 · Alineación de Regresión con `PLAN_v2`: lotes `desarrollo_*.parquet`, cuarentena `A01/A09`, variante OLS podada (`A11`) y trazabilidad JSON (`S16`)

**2026-12-02 · decide Dylan, al integrar [PLAN_v2.md](PLAN_v2.md) y [D22](#d22--cuarentena-aparte-y-clave-de-negocio-con-originairportid) en `src/regression/`**

- **Qué:** se actualiza `src/regression/` para cumplir de forma compatible las exigencias de `PLAN_v2.md` y la recongelación de `D22` sin editar módulos ajenos de Fase 1:
  - `io.py` y `schema.py` adoptan `DEV_SPLIT = "desarrollo"` (`desarrollo_AAAA-MM.parquet`, manteniendo `'train'` como alias compatible), incorporan `isolate_quarantine_rows` (`drop_quarantine=True` aísla registros con `label_quarantine == True`, `ArrDelay` nulo o duración programada `<= 0` / `> 19,5 h`, `A01`/`A09`) y resuelven dinámicamente `config.FLIGHT_KEY` (`D22`/`A04`) y categorías WMO (`D19`/`A05`).
  - `pipeline.py` y `models.py` añaden `drop_first=True` opcional sobre el `OneHotEncoder` clonado de `P13` y `build_ols_collinearity_safe_regressor` (`linear_ols_pruned`), que poda las 8 columnas con redundancia estructural/exacta identificadas en `A02` y `A11` (`faa_size_origin` constante, `CRSElapsedTime`, `precipitation_previous_day1_*`, `apparent_temperature_previous_day1_*` y `surface_pressure_previous_day1_*`).
  - `evaluate.py` (`save_candidate_record`) persiste en `results/candidates/reg_*.json` el `git_commit`, el `datos_sha256` agregado desde `results/run_manifest.json`, las métricas por corte y la `prediccion_control` verificable sin `fit()` (`S16`), y `metrics.py`/`evaluation.py` eliminan la dependencia rígida de `TARGET_MAE` (`B4`).
- **Por qué:** permite ejecutar `05_regression.ipynb` sobre `datos-v2` cumpliendo las reglas de cuarentena, `FLIGHT_KEY` y trazabilidad de `PLAN_v2` / `D22`, garantizando compatibilidad directa con los 25 assets publicados en la capa `curated`.
- **Cómo se comprueba:** 47 pruebas aprobadas en `tests/regression/` y recarga verificada con `np.isclose` en `05_regression.ipynb`.
- **Coste si es un error:** cuando `src/pipeline.py` se rediseñe en `A05` (`sparse_output=True` y ramas `Standard`/`Robust`) y entren las variables de `D17`/`D19`/`D20`, bastará re-ejecutar `05_regression.ipynb` para actualizar `results/candidates/` y `prediccion_control` con la nueva matriz de características.

### D32 · Selección de `lightgbm_tuned` para `I1` y acoplamiento 1:1 de `oof_probs.parquet` con control de cobertura por corte

**2026-12-02 · decide Dylan, en [R2](PLAN_v2.md#9-detalle-de-tareas--modelado-clasificación-y-regresión-fases-2-y-3) e [I1](PLAN_v2.md#10-detalle-de-tareas--integración-evaluación-final-y-entrega-fases-4-y-5); alineada con [D18](#d18--delay_security-se-fusiona-con-delay_carrier-cinco-clases), [D21](#d21--probabilidades-fuera-de-pliegue-mes-a-mes-y-expansivas-desde-abril-de-2024) y [D22](#d22--cuarentena-aparte-y-clave-de-negocio-con-originairportid)**

- **Qué:** se selecciona `lightgbm_tuned` (`objective="regression"`, `learning_rate=0.03`, `num_leaves=95`, `min_child_samples=100`, `subsample=0.8`, `colsample_bytree=0.7`, `reg_alpha=0.5`, `reg_lambda=15.0`) como regresor base sin OOF para `I1` (`val_rmse_mean = 50,35 min`, superando a `train_mean` y `random_forest` en 4/4 cortes y a `ridge_tuned` en 3/4 cortes con ventaja creciente hasta `-0,69 min` en `corte_4`), documentando `lightgbm_l1` como alternativa Pareto en el centro (`MedAE = 11,36 min`). En `src/regression/hierarchical.py`, `load_and_validate_oof`, `attach_oof_probabilities` y `compare_with_and_without_oof` unen 1:1 por `FLIGHT_KEY` normalizada (`D22`, soportando 5 o 6 clases según `D18` y `p_delay` o `1 - prob_OnTime`) y evalúan `none`, `binary_only` y `all_causes` sobre **exactamente el mismo subconjunto de vuelos y cortes activos**.
- **Por qué:**
  - Conforme a [D21](#d21--probabilidades-fuera-de-pliegue-mes-a-mes-y-expansivas-desde-abril-de-2024), `C7` genera OOF expansivas desde `2024-04` hasta `2025-01`, por lo que `corte_1` (`train_end = 2024-03-30`, `val = 2024-04`) carece de filas de entrenamiento con OOF; `_active_splitter_for_oof` detecta automáticamente ese caso y evalúa de forma pareada los **cortes 2, 3 y 4** registrando `skipped_blocks = ["corte_1"]` (y si un `oof_probs.parquet` incluyera `2024-03`, evaluaría los 4 cortes sin tocar código).
- **Cómo se comprueba:** 4 pruebas unitarias en `tests/regression/test_hierarchical.py` cubriendo 5 y 6 clases, claves duplicadas/sumas inválidas, subconjuntos desordenados y cálculo de $\Delta_k$.
- **Coste si es un error:** filtrar al universo con cobertura OOF (`abr-2024` en adelante) en `mode="none"` recorta `feb–mar 2024` respecto al modelo entrenado desde `2024-02`, pero es imprescindible para que $\Delta_k$ mida únicamente el aporte de `prob_*` y no un cambio de tamaño muestral ([D21](#d21--probabilidades-fuera-de-pliegue-mes-a-mes-y-expansivas-desde-abril-de-2024)); en `I2` se compara además contra el modelo completo de 12 meses si $\Delta_k \approx 0$.

### D33 · `lightgbm_l1` cumple la regla dual solo en la ronda controlada de muestra; no es aún selección final

**2026-12-02 · decisión provisional de R5, sujeta a recongelación y confirmación completa**

- **Qué:** con `RANDOM_STATE=42`, los mismos `180.000` vuelos (15.000 por lote mensual), los mismos cuatro cortes del checkout actual y `test` intacto, `lightgbm_l1` es el único de los modelos comparados que supera a `train_mean` en RMSE y a `zero` en MedAE en los cuatro cortes. Su media es `RMSE=51,46 min`, `MedAE=11,33 min`; `lightgbm_tuned` L2 minimiza el RMSE medio (`50,35 min`) pero falla MedAE en 4/4, y Huber (`alpha=0.9`) falla la regla dual en 3/4.
- **Alcance de la decisión:** L1 es la variante preferida para la confirmación siguiente, no el regresor final. Esta corrida usa los cortes de un día y el contrato de datos de este checkout; no reemplaza D32 ni autoriza a guardar o declarar final un modelo hasta repetir la comparación y medir el desarrollo completo sobre la versión reconciliada con `main`. El checkout está 14 commits por delante y 16 por detrás de `origin/main`; la punta actual usa dos días de pausa, `FINAL_TRAIN_END=2025-01-29` y otro contrato de variables (`D17`/`D20`).
- **Evidencia:** `results/tables/r5_controlled_summary.csv`, `r5_controlled_per_block.csv`, `r5_paired_deltas.csv`, `r5_corte_2_*.csv` y los candidatos R5 en `results/candidates/`. En julio, `lightgbm_l1` da `RMSE=70,03`, `MedAE=14,14` y sesgo medio `−18,60 min`; la subestimación en el tramo `ArrDelay >= 180` es `−302,84 min` en promedio.
- **Coste si es un error:** la mejora RMSE de L1 sobre `train_mean` en julio es solo `0,40 min`, mientras que la cola extrema sigue mal estimada. El resultado depende además de una muestra determinista y de una partición que difiere de la definición más reciente en `origin/main`.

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

### H6 · Horas UTC y etiquetas sobre los 23 meses locales

**2026-12-01 · `python -m auditorias.audit_p4_p5`; detalle en [results/p4_p5_audit.md](../results/p4_p5_audit.md)**

- **Datos:** los 23 CSV de BTS en `data/raw/bts/`, de feb-2024 a dic-2025: 13.533.409 vuelos. Enero de 2026 no estaba en la copia local.
- **Zonas:** ningún vuelo tiene origen o destino sin zona, y ninguno entra en la cuarentena temporal.
- **Comprobación independiente:** BTS publica `CRSElapsedTime`, la duración programada, que la conversión no usa. `CRSArr_utc − CRSDep_utc` coincide con ella en 13.532.514 de 13.533.406 vuelos. Los 892 que no coinciden (0,007 %) están en `results/tables/p4_elapsed_mismatches.csv`. Una cuarta parte difiere en exactamente 60 minutos y se concentra en las vísperas del cambio de hora de marzo (53 el 9-mar-2024, 38 el 8-mar-2025). Revisados a mano, la conversión respeta la zona de cada aeropuerto; el desfase está en el dato de BTS. El resto son diferencias sueltas, sobre todo en julio de 2024.
- **Muestra de 20 vuelos:** `results/tables/p4_utc_sample_20.csv` incluye salidas a las 2400, vuelos que cruzan la medianoche, Hawái, Alaska, Arizona (sin cambio de hora), Puerto Rico y un día de cambio de hora. Los 20 coinciden con una segunda conversión hecha con `datetime` + `zoneinfo` y con `CRSElapsedTime`.
- **Etiquetas:** de 13.354.607 vuelos operados, 13.319.345 tienen etiqueta válida. Quedan en cuarentena 35.245 desviados, 1 sin `ArrDelay` y 16 con retraso pero sin minutos de causa. La suma cuadra con los operados. Los cancelados son 178.802.
- **Código D:** no aparece ningún código de cancelación entre los vuelos operados.
- **Clases válidas:** OnTime 78,54 %, LateAircraft 8,35 %, Carrier 6,54 %, NAS 5,69 %, Weather 0,83 %, Security 0,05 % (6.049 vuelos). Tabla en `results/tables/p5_label_frequencies.csv`.
- **Qué implica:** Security es una clase muy rara; C6 tiene que decidir si se agrupa con otra o se evalúa aparte.

### H7 · La ventana de retrasos sobre los vuelos de hubs

**2026-12-01 · `python -m auditorias.audit_p6`; detalle en [results/p6_audit.md](../results/p6_audit.md)**

- **Datos:** los 6.822.786 vuelos que salen de los 20 hubs en los 23 meses locales. Las llegadas vienen de todos los orígenes, con cancelados y la cola del mes anterior. El cálculo tarda 104 s.
- **Ventanas vacías:** el 25,8 % de los vuelos no tiene ninguna llegada de su aerolínea en la ventana. En julio de 2024, el 78 % de esos vuelos sale antes de las 10:00 locales, frente al 27 % del total: son las primeras salidas, con el corte de madrugada.
- **Efecto de cargar solo hubs (D5):** si las llegadas se limitan a vuelos que salen de hubs, la media de vuelos en la ventana baja de 13,9 a 4,2 (el 31 %) y las ventanas vacías suben al 38,4 %.
- **Señal:** entre vuelos operados con ventana, se retrasan el 41,0 % cuando la mediana es ≥ 15 min y el 24,6 % cuando es menor.
- **Distribución:** la mediana de la ventana va de −19 (P10) a 10 min (P90), con P99 en 60. La ventana tiene 12 vuelos de mediana y 91 en el P99.

### H8 · La congestión programada sobre los vuelos de hubs

**2026-12-01 · `python -m auditorias.audit_p7`; detalle en [results/p7_audit.md](../results/p7_audit.md)**

- **Datos:** los 6.822.786 vuelos que salen de los 20 hubs en los 23 meses locales. El horario de cada mes tiene todos los orígenes, los cancelados y los bordes de los meses vecinos. La aserción de `add_scheduled_congestion()` pasó en todos los meses. El cálculo tarda 5 s.
- **Fuga por cancelados:** contar después de quitar los cancelados cambia algún conteo en el 33,1 % de los vuelos.
- **Bordes del mes:** sin los vuelos de los meses vecinos cambia el 0,5 %, sobre todo en las horas UTC del primer y el último día.
- **Efecto de cargar solo hubs (D5):** la congestión media en destino baja de 32,3 a 19,3 vuelos por hora.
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
- **Propuesta para P9 (con D20 y A05):** si la racha informada es menor que el viento sostenido, o este pasa de 60 kt sin fenómeno que lo explique, `sknt` (y la racha que se rellena con él) pasa a NA y `sknt_metar_*_was_missing` vale 1.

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

### H27 · En regresión a `T − 4 h`, el 1,39 % de vuelos extremos (`>= 180 min`) genera el 64,15 % del MSE total y separa el frente de Pareto L2 vs L1

**2026-12-02 · Dylan, `notebooks/05_regression.ipynb` sobre `desarrollo_*.parquet` (`test` intacto); tablas en `results/tables/r1_*`, `r2_*` y `r3_delay_bins_comparison.csv`**

- **Baselines (`R1`, 3.514.855 vuelos limpios):** se confirman las hipótesis previas: `train_mean` gana en `RMSE` (`53,93 min` vs `54,12` de `zero` y `54,87` de `train_median`), mientras `train_median` (`12,25 min`) y `zero` (`14,00 min`) dominan `MedAE` (`19,74 min` en `train_mean`). La regla cruda `recent_delay_median` mejora el centro frente a `zero` (`MedAE = 12,75 min`), pero eleva `RMSE` a `54,97 min` por falta de contracción en ventanas pequeñas.
- **Peso de la cola (`R3`):** en validación cruzada estacional, el **`1,39 %` de vuelos con `ArrDelay >= 180 min` aporta por sí solo el `64,15 %` del `MSE` total** de `lightgbm_tuned`, y el `7,67 %` de vuelos con `ArrDelay >= 60 min` explica el **`81,80 %`**. En esos tramos disruptivos, `lightgbm_tuned` reduce el `RMSE` de `60–180 min` de `96,23` (`train_mean`) a **`86,24 min`** y el de `>= 180 min` de `361,85` a **`349,73 min`**.
- **Frente de Pareto L2 vs L1 (`R2`):** cualquier estimador L2 predice la media condicional y sitúa `MedAE` en `16,1–17,4 min` (`lightgbm_tuned` lidera `RMSE` con **`50,35 min`**, $R^2 = +0,044$). En cambio, **`lightgbm_l1` (`objective="regression_l1"`) es el único modelo que bate simultáneamente a `train_mean` en `RMSE` (`51,43 min`, 4/4 cortes) y a `zero` y `train_median` en `MedAE` (`11,36 min`, `MAE = 22,61 min`, 4/4 cortes)**.

### H28 · Colinealidad `A11` en `float32`, parada temprana cronológica y techo de capacidad a `T − 4 h`

**2026-12-02 · Dylan, `notebooks/05_regression.ipynb`; tablas en `results/tables/r2_tuning_*` y `r4_learning_curve_corte4.csv`**

- **Colinealidad numérica (`A11` / `H25`):** en la matriz expandida de `316` columnas `float32`, `Ridge(alpha <= 1)` dispara `LinAlgWarning` (`rcond ~ 1,4e-8`) por las identidades exactas de precipitación y `Distance`/`CRSElapsedTime`. Subir a `Ridge(alpha=100)` (`50,56 min`) o podar las 8 variables redundantes con `drop_first=True` (`linear_ols_pruned`, `50,63 min` RMSE y `16,16 min` MedAE) elimina la inestabilidad sin pérdida predictiva.
- **Parada temprana cronológica (`S06`):** `LightGBM` sin parada temprana memoriza atípicos en entrenamiento (`train_rmse = 44,41 min` vs `val_rmse = 50,70 min`, brecha `+6,29 min`). La validación interna cronológica con `1` día de pausa (`lightgbm_early_stop`) reduce la brecha a `-0,66 min` y baja `RMSE` a `50,55 min`.
- **Curva de capacidad e inspección de peores errores (`R4`):** en `corte_4` (`ene-2025`), ampliar el entrenamiento de `41k` a `274k` filas baja `val_rmse` de `45,86` a `45,33 min` y `val_median_ae` de `17,54` a `15,18 min` (con caída marcada al entrar febrero de 2024), pero se aplana en `~45,3 min` porque los mayores residuos (`612` a `1.729 min`) son averías `Delay_Carrier` o pernoctas impredecibles 4 h antes sin registros internos de mantenimiento.

### H29 · Equidad en destino (`faa_size_dest`), propagación horaria local y parsimonia de Lasso (`77,5 %` de ceros)

**2026-12-02 · Dylan, `notebooks/05_regression.ipynb`; tablas en `results/tables/r4_residuals_by_*` e `i4_*`**

- **Equidad por tamaño FAA en destino (`R4` / `D17` / `A02`):** pese a carecer de clima local en el 58 % de destinos fuera de hubs (`H5`), los aeropuertos destino `0_nonhub` (`RMSE = 46,62 min`, `MedAE = 14,88 min`), `2_medium` (`43,65` / `14,71 min`) y `1_small` (`53,22` / `14,56 min`) no rinden peor —sino igual o mejor— que los grandes hubs `3_large` (`54,63` / `17,37 min`), más expuestos a programas de control de afluencia (`NAS`). En origen se mantiene la limitación declarada de cobertura `0,0` fuera de los 20 hubs en `datos-v2` (`D17`).
- **Heteroscedasticidad horaria local (`R4`):** usando la zona IANA oficial de `airports.csv`, `MedAE` sube monótonamente de `11,43 min` (05:00 locales) a `20,39 min` (18:00 locales) y `RMSE` de `39,70 min` (08:00) a `79,38 min` (22:00).
- **Interpretación convergente (`I4`):** `Lasso(alpha=0.1)` anula exactamente **245 de 316 columnas (`77,5 %`)** manteniendo `RMSE = 50,64 min`; tanto sus mayores coeficientes (`wx_thunder_metar_origin`, `hour_sin`, aerolínea, `recent_delay_median/rate`, códigos WMO `80`/`95`, `cape`, `vsby`) como la importancia por permutación en `LightGBM` (`recent_delay_rate`, `hour_sin`, `recent_delay_median`, `snowfall_previous_day1_origin`, `recent_flight_count`, `Reporting_Airline`, `vsby_metar_origin`, `hour_congestion_origin`) coinciden con los mecanismos operativos del dominio.

### H30 · Un vuelo de desarrollo tiene incompleta la clave `FLIGHT_KEY`, aunque C6 no informa conflictos

**2026-12-02 · comprobación de carga para la confirmación completa de R5; solo lectura de `desarrollo_*.parquet`**

- **Qué se vio:** `load_frozen_split(..., split="desarrollo", drop_quarantine=True)` rechaza una fila de `desarrollo_2024-08.parquet`: 25-ago-2024, F9, MIA→ATL, `Flight_Number_Reporting_Airline` nulo. `ArrDelay=-5` y `delay_label=OnTime`; las etiquetas no están vacías. Como ese campo pertenece a `FLIGHT_KEY`, la fila no tiene identidad de negocio completa y no puede participar en una comprobación estricta de unicidad ni en una unión 1:1.
- **Por qué no contradice D22:** el control C6 informa conflictos entre claves observables; un valor nulo no constituye una clave repetida y, por tanto, el resultado «0 conflictos» no demuestra que todos los componentes de la clave estén presentes. El extractor de Regresión lo rechaza correctamente.
- **Acción:** Preprocesamiento debe decidir si corrige o pone la fila en cuarentena y recongelar los lotes/manifiesto. No se debilita la validación de Regresión y no se descarta la fila de forma implícita. Las pruebas y corridas de esta revisión no leyeron `test_*.parquet`.
