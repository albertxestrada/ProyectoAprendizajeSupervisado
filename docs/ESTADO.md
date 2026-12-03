# Estado del proyecto

Qué está hecho y qué falta en cada tarea. El [plan](PLAN.md) dice qué hacer, quién y por qué; este archivo dice solo hasta dónde se ha llegado.

## Prioridad alta (2-dic-2026)

Lo que más frena a los demás. Cada punto sale de esta sección cuando se resuelve y se cierra en el mismo PR que lo arregla.

| # | Qué | Responsable | Bloquea a |
|---|---|---|---|
| 1 | Republicar los datos congelados con `recent_delay_was_missing` y comprobar las columnas | Emilio (P14) | Corrida completa del notebook 04 (C1–C7), el regresor (R) y la integración (I) |
| 2 | Escalado de las variables de cola pesada en P13 | Camilo (P13) | Todo modelo lineal (baseline logística de C1, regresión lineal de R1) |
| 3 | Decidir qué hacer con el clima de destino | Camilo y Emilio, con el equipo | Los resultados finales: si se amplía, hay que repetir 1 y volver a correr los modelos |

### 1. Republicar los datos congelados (Emilio · P14)

**Qué pasa.** `config.FEATURES_ALLOWED` tiene 109 columnas e incluye `recent_delay_was_missing`. Los 24 Parquet de la capa `curated` de `datos-v2` se congelaron antes de añadirla y traen 108. Cualquier máquina que monte los datos con `python -m src.data mount curated` y llame a `load_fold()` o `load_frozen()` con la lista blanca falla con `No match for FieldRef.Name(recent_delay_was_missing)`. Se vio al ejecutar el notebook 04 sobre el `main` posterior al PR #13.

**Qué hacer.**
1. Partir de `main` actualizado (con el PR #13 y el #14) y con los datos crudos de `datos-v2` montados.
2. Volver a congelar los 24 meses con `python -m src.freeze`. Comprobar que cada `desarrollo_AAAA-MM.parquet` y `test_AAAA-MM.parquet` trae todas las columnas de `FEATURES_ALLOWED` y que `quarantine.parquet` sigue generándose.
3. Registrar la capa en el manifiesto con `python -m src.data curate` y republicar los 25 assets `curated` (24 Parquet y `quarantine.parquet`), igual que se hizo en D22.
4. Añadir una comprobación que evite que vuelva a pasar: en `src/data/checks.py` o en una prueba de P14, comparar `set(FEATURES_ALLOWED)` con las columnas de cada Parquet y fallar con la lista de las que faltan.
5. Verificarlo desde cero, en una carpeta limpia: `python -m src.data mount curated` y después `load_fold("corte_1")` sin errores.
6. Avisar a Alberto y a Dylan para que vuelvan a montar los datos.

**Hecho cuando.** `load_fold("corte_1")` funciona sin errores en una máquina limpia, la comprobación de columnas falla si falta alguna, y la fila de P14 en este archivo lo refleja.

### 2. Escalado de las variables de cola pesada (Camilo · P13)

**Qué pasa.** En `src/pipeline.py`, la rama `num_cola_pesada` (prefijos de `HEAVY_TAILED_PREFIXES`) usa mediana y `RobustScaler`, que divide por el IQR. Cuando una columna tiene IQR 0 (p. ej. `ceiling_ft_metar_dest`, casi siempre el mismo valor), el escalador no la divide y sale en pies, con máximos de 25.000 y desviación de unos 8.000. Una regresión logística con el preprocesado por defecto no converge (300 iteraciones) y da un ROC por debajo de 0,5, peor que el prior, incluso sobre el propio entrenamiento. Con `heavy_log1p=True` el mismo modelo llega a AUC-PR 0,39 en validación, parecido a LightGBM. Los árboles no se ven afectados, por eso LightGBM, el árbol y Random Forest salieron bien.

**Qué hacer.**
1. Reproducirlo: ajustar `build_preprocessor()` sobre el entrenamiento de un corte y listar las columnas transformadas con mayor desviación; `ceiling_ft_metar_dest` debe aparecer arriba.
2. Elegir una solución y justificarla en `docs/DECISIONES.md`:
   - **(a)** hacer `heavy_log1p=True` el valor por defecto (aplica `sign(x)·log1p(|x|)` antes del `RobustScaler`);
   - **(b)** `log1p` seguido de `StandardScaler`;
   - **(c)** un escalado que use la desviación cuando el IQR sea 0.
   La (a) es la más sencilla y es la que ya se probó.
3. Comparar la solución en validación (`cv_splits`) con una regresión logística, y comprobar que LightGBM no cambia de forma apreciable.
4. Añadir una prueba con datos construidos a mano: una columna con IQR 0 y valores grandes, y comprobar que tras `fit_transform` ninguna columna numérica supera una magnitud razonable (p. ej. valor absoluto < 50).
5. Actualizar el docstring del módulo y quitar la fila «P13, C1» de la tabla de hallazgos de este archivo.

**Hecho cuando.** Con el preprocesado por defecto, una regresión logística da ROC > 0,5 y queda cerca de los demás modelos, y la prueba nueva pasa.

### 3. Clima de destino (Camilo y Emilio, con el equipo · P13 y captura)

**Qué pasa.** Solo se capturó el clima de los 20 hubs, así que el 58 % de los vuelos no tiene clima en el aeropuerto de destino (H5). El `Pipeline` lo imputa con la mediana de entrenamiento y añade un indicador (D14). Las variables de destino aportan menos de lo que podrían, y esa es la mejora de datos con más efecto posible, pero cambiarla obliga a repetir la congelación (punto 1) y a volver a correr todos los modelos.

**Qué hacer.**
1. **Decidir ahora, antes de que Alberto y Dylan afinen con resultados finales.** Basta una reunión corta con los cuatro.
2. **Opción A, ampliar a `datos-v3`.** Con unos 50 destinos, el 80 % de los vuelos tendría clima (H5): elegir los aeropuertos por frecuencia con `data/reference/airports.csv`, capturar su clima con `python -m src.data capture`, publicar la capa y repetir el punto 1. Coste: captura, nueva congelación y nuevas corridas de C y R.
3. **Opción B, declararlo como limitación.** Dejarlo como está, documentar la decisión en `docs/DECISIONES.md` y explicarlo en la memoria. Coste casi nulo, pero con menos señal en las variables de destino.
4. Si se elige la A, avisar a Alberto y a Dylan **antes** de correr nada completo, para no hacerlo dos veces.

**Hecho cuando.** Hay una decisión registrada en `DECISIONES.md` (con su número) y, si fue la A, los datos nuevos están publicados.

**Última revisión:** 2-dic-2026, sobre `feature/clasificacion-alberto`, que contiene `main` en `1e78f49` (merge del PR #14). En `main` ya están las tres ramas de trabajo: `emilio_branch` (PR #12: contrato de datos v2.0, EDA del clima), `camilo_branch` (PR #13: `Pipeline` de P13, frontera de P12, auditorías de 24 meses, IQR/MAD en el EDA) y la clasificación de Alberto (PR #14). Lo que Alberto añadió después (C1–C6 completos, `src/baselines.py`, `paired_cut_difference`, curva de aprendizaje) está solo en su rama hasta el siguiente PR; por eso las filas de C siguen en ◐.

**Pruebas de esta revisión:** con el entorno fijado (B5), pasan las 274 que descubre `python -m unittest discover -s tests -p "test_*.py"` (incluye las 34 nuevas de clasificación: `test_c1_evaluation.py`, `test_c1_baselines.py` y `test_c7_oof.py`). Se pueden correr también archivo por archivo, que era el procedimiento mientras faltara B2:

```bash
for f in tests/test_*.py tests/data/test_*.py; do python -m unittest "$f"; done
```

> **Dónde estamos.**
> - **Datos y preprocesamiento (Camilo, Emilio):** hechos en código y en `main`. Etiquetas, horas UTC, retrasos recientes, congestión programada, clima (pronóstico y METAR), calendario, partición temporal en cuatro cortes (D13) y `Pipeline` de P13. Los 24 meses de `datos-v2` están congelados y publicados como capa `curated` (6.980.084 vuelos con los 20 hubs, 25 assets con `quarantine.parquet`), con informe de calidad y manifiesto. El contrato de datos v2.0 está al día.
> - **Clasificación (Alberto):** el sistema completo está implementado y probado con muestras (20.000 a 40.000 vuelos por mes): métricas v2 (AUC-PR, log-loss, ROC, Brier, fiabilidad, puntos de operación, AUC-PR por causa), referencias (prior, regla `recent_delay_median >= 15`, logística), candidatos (árbol, Random Forest, LightGBM), búsqueda de hiperparámetros con Δk entre los dos mejores, curva de aprendizaje, y las diez ventanas fuera de pliegue de D21 (`src/oof.py`). **No hay resultados reales todavía**: falta la corrida completa del notebook 04 y, con ella, `oof_probs.parquet`.
> - **Regresión e integración (Dylan, Emilio):** sin empezar. No existen los notebooks 03, 05, 06 ni 07. La regresión depende de `oof_probs.parquet`.
> - **Entrega (Emilio, todos):** memoria, defensa y ZIP, sin empezar.
>
> **Qué bloquea.** El código ya no bloquea, pero hay tres cosas que frenan a los demás, descritas con pasos arriba en «Prioridad alta»: los Parquet publicados no traen `recent_delay_was_missing` y `load_fold()` falla (Emilio); el escalado de las variables de cola pesada rompe los modelos lineales (Camilo); y falta decidir qué hacer con el clima de destino (Camilo y Emilio, con el equipo).
>
> **Qué va primero.**
> 1. Emilio republica los datos congelados (punto 1 de «Prioridad alta») y Camilo arregla el escalado (punto 2). Son independientes y se pueden hacer a la vez.
> 2. El equipo decide el punto 3 (clima de destino) antes de afinar modelos con resultados finales: si se amplía a `datos-v3`, hay que repetir 1 y las corridas de C y R.
> 3. Alberto abre su siguiente PR, monta los datos nuevos, corre el notebook 04 completo (`SAMPLE_PER_MONTH = None`), llena `results/experiment_log.md` y entrega `oof_probs.parquet` a Dylan.
> 4. Dylan empieza R1–R4 con y sin esas probabilidades (I1), y Emilio prepara I2 (test único).
> 5. Camilo escribe el notebook 03, que recorre la preparación de principio a fin.
> 6. Alberto cierra B2 (quitar los `sys.path` y añadir `tests/__init__.py`).

---

## Cómo se lee y cómo se actualiza

| Marca | Significado |
|---|---|
| ● Hecho | Está en `main` y cumple el «hecho cuando» de su ficha en el plan. |
| ◐ Parcial | Existe código, pero le falta algo para cumplir el «hecho cuando». |
| ○ Pendiente | No existe todavía. |

- Quien avanza o cierra una tarea cambia su fila **en el mismo PR**. Un PR que cierra una tarea sin tocar su fila no está terminado.
- Una tarea terminada en una rama sigue en ◐ hasta llegar a `main`, y «Qué falta» lo dice.
- Cuando un hallazgo se resuelve, su fila sale de la tabla de hallazgos.
- Los estados se escriben solo aquí. El plan y el README no los repiten, para que nunca se contradigan.

---

## Tareas

Cada ID enlaza con su ficha en el plan.

### Base del repositorio

| ID | Tarea | Responsable | Estado | Qué falta |
|---|---|---|---|---|
| [B1](PLAN.md#b1--gitignore-correcto) | `.gitignore` correcto y fuera los `.DS_Store` | Emilio | ◐ | Patrones corregidos y los tres `.DS_Store` fuera del índice (`f96bfe4`); un solo `.gitignore` tras la fusión con `main`. Añadidas excepciones para las tablas de modelado (`c*_`, `r*_`, `i*_` en `results/tables/`); `results/candidates/`, `seleccion.json` y `feature_manifest.json` ya se versionan. Nuevo `.gitattributes` (2-dic): LF en textos, binarios marcados y `export-ignore` de `PLAN.md`, `PLAN_v2.md`, `ESTADO.md` y `AUDITORIA_BASE_Y_PREPROCESAMIENTO.md` para el ZIP de E3. `decision_log.csv` pasa a LF. Comprobado: `git status` limpio tras las pruebas y `git archive` deja fuera esos documentos. Falta: fusionar a `main` |
| [B2](PLAN.md#b2--importar-sin-syspath) | Importar sin `sys.path` y descubrir las pruebas | Alberto | ○ | `sys.path.append` en once `.py` (siete en `src/data`) y en el notebook 04. Falta `tests/__init__.py`: sin él, `python -m unittest` corre cero pruebas y `discover -s tests` falla |
| [B3](PLAN.md#b3--una-sola-fuente-de-aeropuertos) | Una sola fuente de aeropuertos | Camilo | ◐ | Cumple el «hecho cuando» en `camilo_branch`. `data/reference/airports.csv` tiene ICAO, zona, coordenadas y tamaño FAA para los 356 aeropuertos, y la genera `python -m src.data.reference` desde OurAirports (dominio público) y las salidas de BTS (D12). `HUB_COORDS` (captura) y las coordenadas de `feature_engineering.py` se leen de la tabla, y los 20 hubs conservan las de `datos-v2`: las 20 consultas de Open-Meteo siguen idénticas al manifiesto. `IATA_TO_ICAO` ya no existe. Queda `CORE_HUBS` en `config.py`, como lista de población (D5). Siete pruebas en `tests/data/test_reference.py`. Falta: fusionar a `main` |
| [B4](PLAN.md#b4--constantes-en-configpy) | Constantes en `config.py` | Camilo | ◐ | Cumple el «hecho cuando» en `camilo_branch`: el horizonte (`PREDICTION_HORIZON_H`), la ventana de P6, la antelación de P8, la tolerancia de P9 y las fechas de P12 (`TRAIN_START`, `VALIDATION_MONTHS`, `SPLIT_GAP_DAYS`, `FINAL_TRAIN_END`, `TEST_START`, `TEST_END`) están en `config.py`; cambiar el corte de 4 a 3 horas es una línea. Falta: fusionar a `main` |
| [B5](PLAN.md#b5--entorno-fijado) | Entorno fijado | Dylan | ◐ | Python 3.12, `uv.lock` y `requirements.txt`. Falta probarlo con el notebook 03 cuando exista |
| [B6](PLAN.md#b6--descarga-que-falla-en-voz-alta) | Descarga que falla en voz alta | Camilo | ◐ | `python -m src.data capture` valida cada archivo, termina con error si algo falla y nombra el clima por su periodo real. La captura sustituye al script: se retiró `data/raw/download_data.py`, que tragaba errores y había perdido el arreglo `ca4814b`. Arreglos de A08 (2-dic, Emilio): IEM pide el ICAO de `airports.csv` en lugar de «K» + IATA (fallaba en AK, HI, PR, Guam y en aeropuertos como AZA → KIWA; IEM confirmó PANC, PHNL, TJSJ y KIWA), y Open-Meteo pide hasta `DATA_END` + 1 día (los 2.235 vuelos de H9). No cambia `datos-v2`: las consultas de IEM de los 20 hubs son idénticas, y `check` no compara la consulta. Falta: comprobarlo en la próxima captura (`datos-v3`) |
| [B7](PLAN.md#b7--pruebas-separadas) | Pruebas separadas por tipo | Dylan | ◐ | Las pruebas unitarias usan datos construidos a mano, un archivo por tarea (`tests/test_pX_*.py`, `tests/data/`). La de partición, `tests/test_p12_partition.py`, lee las fechas de `config.py`. El signo del viento de cara tiene prueba (`tests/test_p8_forecast.py`). Las auditorías sobre datos reales viven aparte, en `auditorias/`. Falta lo que depende de B2: que `python -m unittest` las encuentre en un clon sin datos |
| [B8](PLAN.md#b8--datos-compartidos) | Datos compartidos y verificables | Emilio | ● | Manifiesto, `python -m src.data mount` y `check`, y las publicaciones [`datos-v1`](https://github.com/albertxestrada/ProyectoAprendizajeSupervisado/releases/tag/datos-v1) y [`datos-v2`](https://github.com/albertxestrada/ProyectoAprendizajeSupervisado/releases/tag/datos-v2). `datos-v1`, probado en una carpeta vacía el 28-nov: 63 de 63. `datos-v2`, `check` sobre la captura el 29-nov: 64 de 64. `mount` de `datos-v2` sobre la carpeta de `datos-v1`: 23 verificados, 41 descargados y `check` completo. Los 40 sobrantes de v1 se borraron a mano; desde `cc62b35`, `mount` borra solo lo que la versión no trae |
| [B9](PLAN.md#b9--fusionar-ramas) | Fusionar ramas pendientes | Alberto · Emilio | ◐ | Las tres ramas ya están en `main`: `emilio_branch` (PR #12), `camilo_branch` (PR #13) y `feature/clasificacion-alberto` (PR #14). Lo posterior de Alberto (C1–C6 completos) va en un PR nuevo |

### Preprocesamiento

| ID | Tarea | Responsable | Estado | Qué falta |
|---|---|---|---|---|
| [P1](PLAN.md#p1--contrato-de-datos-y-trazabilidad) | Contrato de datos y trazabilidad | Emilio | ◐ | Cumple el «hecho cuando» en `emilio_branch` (`1ce2021`, 2-dic): `data/data_contract.md` en v2.0, igual que `CONTRACT_VERSION`. Periodo 2024-02-01 a 2026-01-31 con desarrollo, test y cortes de `config.py`; ficha de la Fase 0; inventario de las 89 entradas del manifiesto (64 crudos y 25 curados: PLAN_v2 decía 88, de antes de `quarantine.parquet`); controles C1–C7 y W1–W10 con umbral y severidad copiados de `src/quality.py` y la acción por lote (ACEPTAR, NOTIFICAR, CUARENTENA); licencias y límites de BTS, Open-Meteo, IEM, OurAirports y FAA CY 2023; sin «Cierre P1». Declara lo que falta en otras tareas: la tabla FAA CY 2023 (B3), la referencia en el manifiesto (B8) y las cinco clases en los Parquet (D18). Falta: llegar a `main`, y que PLAN_v2 §4 y el README copien la ficha (duración imposible es W3, no cuarentena; Security dentro de Carrier) |
| [P2](PLAN.md#p2--lista-blanca-de-variables) | Lista blanca de variables | Camilo | ● | `FEATURES_ALLOWED` lista las 115 variables de X tal como salen del flujo (2-dic: `faa_size_origin` salió por D17; `recent_delay_was_missing`, `has_ceiling_metar_*`, `gust_excess_metar_*` y `wx_severe_metar_*` entraron por D20; `weather_group_previous_day1_*` sustituye a `weather_code_previous_day1_*` por D19; los Parquet lo recogen en la próxima congelación), cada una con su disponibilidad en `FEATURE_AVAILABILITY`, y sigue la convención de nombres de D10. `LEAKAGE_COLUMNS` conserva el inventario crudo, y `BTS_PRE_CUTOFF_COLUMNS` las columnas crudas que usa `load_bts(drop_leakage=True)`. `select_features()` saca X y `validate_features()` rechaza lo que no está en la lista. Nueve pruebas en `tests/test_features.py`; con mar-2025 real, X de 298.965 × 57 antes de P9. En `camilo_branch` |
| [P3](PLAN.md#p3--arreglos-de-carga-y-transformación) | Arreglos de carga y transformación | Camilo | ◐ | Hay pruebas de 2400, etiquetas, partición y rumbo. `load_bts(months=…)` filtra sin año. `prediction_time_utc`, `pred_datetime_utc` y `T_corte_utc` son la misma hora con tres nombres. Hay una sola vía de carga, `src/data/load.py`: `src/data_loading.py` se retiró, y `validate_features()` vive ahora en `src/data/load.py`. Falta el notebook 03 ejecutado de principio a fin |
| [P4](PLAN.md#p4--horas-en-utc-para-todos-los-aeropuertos) | Horas UTC de todos los aeropuertos | Camilo | ◐ | Cumple el «hecho cuando» en `camilo_branch`: `python -m auditorias.audit_p4_p5` sobre los 24 meses (14,1 M de vuelos, 2-dic) da 0 sin zona y 86 duraciones imposibles, y la muestra de 20 vuelos coincide con una segunda conversión y con `CRSElapsedTime` (H6 en `DECISIONES.md`). Solo quedan `campo_raw` / `campo_utc` y `T_corte_utc`; la regla del cambio de hora está en D7. Los vuelos con duración programada ≤ 0 o > 19,5 h van a la cuarentena en `load_month()`, antes de P5–P7 (D24, A09, 2-dic). Falta: congelar otra vez para que salgan de `splits/`; fusionar a `main`; que una persona firme la muestra (`revisado_por` en `results/tables/p4_utc_sample_20.csv`) |
| [P5](PLAN.md#p5--etiquetas) | Etiquetas | Camilo | ◐ | Cumple el «hecho cuando» en `camilo_branch`: binaria `ArrDelay >= 15` (NA sin llegada), causa con desempate fijo y `SecurityDelay`, cuarentena con motivo y `label_audit` que exige que la suma cuadre con los operados. Sobre los 24 meses cuadra (13.872.975 operados, 2-dic), no hay código D entre operados y la tabla de frecuencias está en `results/tables/p5_label_frequencies.csv` (H6). Los vuelos en cuarentena de etiqueta salen de `splits/` a `data/processed/quarantine.parquet`, con clave y motivo (A01, D22, 2-dic). Cinco clases (D18, 2-dic): Security se fusiona con Carrier tras el desempate y la causa original queda en `cause_label_original`. Empates de causa medidos (A09, H6): 0,67 % de los retrasos, casi todos entre clases distintas. Falta: congelar otra vez para que los Parquet tengan cinco clases; fusionar a `main`; copiar la tabla a la memoria (E1) |
| [P6](PLAN.md#p6--ventana-de-retrasos-recientes) | Ventana de retrasos recientes | Camilo | ◐ | Cumple el «hecho cuando» en `camilo_branch`. `recent_delays()` toma las llegadas de la misma aerolínea al **origen** del vuelo en [T_corte − 2 h, T_corte). La llegada real se reconstruye como `CRSArr_utc + ArrDelay`; si no había ocurrido en el corte (o el vuelo está cancelado o desviado), cuenta el retraso acumulado. Acepta `arrivals=` para usar todos los orígenes y la cola del mes anterior. Sin vuelos en la ventana devuelve NaN. Una prueba confirma que alterar cualquier dato posterior al corte no cambia nada. `python -m auditorias.audit_p6` lo mide sobre los 7,1 M de vuelos de hubs de los 24 meses (H7, 2-dic). Falta: fusionar a `main`; llamarlo así en el notebook 03; imputar los NaN dentro del `Pipeline`: ya lo hace P13 con la mediana de train, y la ventana vacía se marca con `recent_delay_was_missing` (D20, 2-dic), que llega a los Parquet al congelar otra vez |
| [P7](PLAN.md#p7--congestión-programada) | Congestión programada | Camilo | ◐ | Cumple el «hecho cuando» en `camilo_branch`. `add_scheduled_congestion(df, schedule=)` cuenta salidas y llegadas en el origen a la hora de salida y en el destino a la hora de llegada (antes mezclaba las horas). El horario es el dataset sin filtrar: cancelados, `hubs=None` y bordes de los meses vecinos. La aserción lanza `ValueError` si un vuelo objetivo no se cuenta a sí mismo, y ocho pruebas fijan el caso. `python -m auditorias.audit_p7` la pasa en los 24 meses (2-dic): quitar cancelados antes cambiaría el 33 % de los vuelos (H8). El proxy diario `add_hub_congestion()` se retiró. Falta: fusionar a `main`; llamarla así en el notebook 03 |
| [P8](PLAN.md#p8--clima-pronóstico-archivado-open-meteo) | Clima: pronóstico archivado | Emilio | ◐ | Cumple el «hecho cuando» en `camilo_branch`. El contrato dice qué corrida se usa (`_previous_day1`, predicha 24 h antes de la hora válida) y su antelación sobre T_corte. Cuatro pruebas fijan el signo del viento de cara (B7). `join_forecast()` cruza el origen a la hora de salida y el destino a la de llegada, y anula un lado si su corrida es posterior al corte. `reconstruct_rain()` rellena el hueco de H1. `download_data.py` y `src/data_loading.py` se retiraron: la descarga y la carga van solo por `src/data/`. `python -m auditorias.audit_p8` sobre `data/_publicacion`: 0 pronósticos usados tras el corte y 99,97 % con origen (H9). El viento a 250 hPa se retiró de la captura y de `config.py` (D16, 2-dic). Falta: llamarlo en el notebook 03 **D19 aplicada (2-dic, Emilio):** `weather_group()` agrupa `weather_code` por significado WMO y `join_forecast()` añade `weather_group_previous_day1_*`, que sustituye al código en X; el código crudo queda en los Parquet para auditar. |
| [P9](PLAN.md#p9--clima-observado-iem-asosmetar) | Clima observado | Emilio | ◐ | Cumple el «hecho cuando» en `camilo_branch`. `prepare_metar()` saca de cada reporte las variables de D11: ocho continuas, `gust`, `ceiling_ft` (capa más baja BKN/OVC/VV), `sky_cover` ordinal y cinco indicadores de `wxcodes`. `join_metar()` toma, en origen y en destino, el último reporte estrictamente anterior a T_corte, como mucho 4 h antes, con indicadores `_was_missing` y `metar_age_min`, y falla si alguno usado no es anterior al corte. Hay 13 pruebas. `python -m auditorias.audit_p9` lo pasa en los 24 meses, con METAR en origen para el 100 % de los vuelos (H10). `prepare_metar()` deja un solo reporte por estación y minuto, el más completo (A06, H19, 2-dic). Falta: congelar otra vez para que los Parquet lo recojan; llamarlo en el notebook 03 **D20 aplicada (2-dic, Emilio):** `prepare_metar()` añade `gust_excess`, `has_ceiling` y `wx_severe` (SQ/FC), que `join_metar()` cruza en los dos lados. **D27 (2-dic, Emilio):** `sknt` queda vacío con viento imposible (racha menor que el sostenido, o más de 60 kt sin fenómeno); son 3 reportes en 24 meses (H23). |
| [P10](PLAN.md#p10--variables-de-calendario-y-ruta) | Calendario y ruta | Camilo | ◐ | Hora, día de la semana y mes cíclicos, festivos, distancia, rumbo (ya para los 356 aeropuertos) y tamaño FAA del destino (`faa_size_dest`, ordinal 0–3; el de origen salió por D17, porque con 20 hubs es constante). En mar-2025 real, `flight_bearing` no tiene nulos (antes, 58 %). Agrupar los niveles raros de aerolínea, origen y destino solo puede hacerse dentro del `Pipeline`, con el umbral aprendido en train: va en P13 con `OneHotEncoder(min_frequency=…)`. Falta: fusionar a `main` |
| [P11](PLAN.md#p11--eda-guiado-por-preguntas) | EDA guiado por preguntas | Camilo (BTS) · Emilio (clima) | ◐ | `notebooks/01_eda_bts.ipynb` existe, ejecutado de principio a fin, y cumple el «hecho cuando» en su parte: seis preguntas, cada gráfico debajo de la suya, y cada hallazgo en DECISIONES (H11–H16) y en `results/experiment_log.md`. Usa solo feb-2024 a ene-2025, entrenamiento en las dos propuestas de P12; una aserción lo comprueba. Desde A10 (2-dic) también incluye la unicidad por `FLIGHT_KEY` y `OriginAirportID`, la representatividad relativa por tamaño FAA en origen y destino, y los detectores IQR y MAD sobre `ArrDelay` en global y por mes, aerolínea y hub (H28: no se recorta). **Clima (Emilio, `emilio_branch`, 2-dic):** `notebooks/02_eda_weather.ipynb` existe, ejecutado de principio a fin (27 s), solo con feb-2024 a ene-2025 y con aserciones anti-test en las tres fuentes. Siete preguntas: perfil, huecos por hub y mes, trazas `T`, atípicos con IQR y MAD, pronóstico frente a observación, colinealidad y clima frente a retraso. Hallazgos H21–H26 en DECISIONES y en `results/experiment_log.md`. Propuestas abiertas: quitar `rain` y `showers` de `X` (H21), regla física para `sknt` (H23) y unir «chubascos de nieve» a «nieve» en D19 (H26) |
| [P12](PLAN.md#p12--partición-temporal-con-separación) | Partición temporal | Camilo | ◐ | La del PLAN (D13): cuatro cortes que crecen desde feb-2024 y validan abr, jul, oct-2024 y ene-2025; modelo final con feb-2024 a 30-ene-2025; test de feb-2025 a ene-2026; un día de pausa antes de cada evaluación. `temporal_folds()` deriva las fechas de `config.py` y comprueba que nada se solape; `split_fold()` y `cv_splits()` (para `cv=` de scikit-learn) parten los datos. Nueve pruebas en `tests/test_p12_partition.py`. `python -m auditorias.audit_p12` da la tabla de fechas, filas y prevalencia de cada corte y, desde A09 (2-dic), el control exacto de frontera en UTC: falla si alguna etiqueta de train llega después del primer `T_corte_utc` evaluado. Con un día de pausa fallaba el corte 2 (1 vuelo), así que la pausa pasa a dos días (D26) y los cinco cortes tienen entre 25 y 29 h de margen (H27). Dos pruebas nuevas de `frontier_check()`. Falta: avisar a Alberto y Dylan del cambio de fechas; copiar la tabla a la memoria (E1); fusionar a `main` |
| [P13](PLAN.md#p13--transformaciones-dentro-de-un-pipeline) | Transformaciones en un `Pipeline` | Camilo | ◐ | `src/pipeline.py` (D14): `build_preprocessor()`, un `ColumnTransformer` con cinco ramas (categórica con niveles raros a «otros», numérica con mediana y escala, binaria, circular con seno y coseno, e indicadores de pronóstico ausente), y `build_pipeline(modelo)`, que con `cv_splits()` se reajusta en cada corte. `save_preprocessor()` / `load_preprocessor()` guardan y cargan el ajustado sin reajustar. Rediseñado por A05 (D25, 2-dic): ramas por tipo (`StandardScaler` en simétricas, `RobustScaler` en colas pesadas, cíclicas sin tocar, ordinales aparte con indicador), `RareLevelOneHot` con «otros» siempre presente, `weather_code` sin agrupar por frecuencia, opciones `sparse`, `drop_reference` y `heavy_log1p`, `run_final_checks()` con los seis controles del Playbook §5.3 y `build_feature_manifest()`. 26 pruebas en `tests/test_p13_pipeline.py`. Con el corte 1 real: 337 columnas, los seis controles en verdadero, 568 MB por millón de filas en disperso frente a 1.348 en denso. Falta: ajustarlo en el notebook 03 con el entrenamiento final y cargarlo en el 06 (hecho cuando); fusionar a `main` |
| [P14](PLAN.md#p14--calidad-y-congelación-de-datos) | Calidad y congelación | Emilio | ◐ | Congelados los 24 meses de `datos-v2` con los 20 hubs (D15, H18): `data/processed/splits/{desarrollo|test}_AAAA-MM.parquet`, que se leen con `src.dataset.load_fold()` y `load_frozen()` (24 archivos, 397 MB), `results/quality_report.md`, `results/decision_log.csv`, `results/tables/p14_scorecard.csv` y `results/run_manifest.json` con SHA-256. Ningún lote en cuarentena; 5 NOTIFICAR esperados. El código está en `src/dataset.py`, `src/quality.py` y `src/freeze.py`, con 9 pruebas. Congelado sobre el commit `51031ff` sin cambios pendientes (mismos SHA-256 que la primera vez) y publicado como capa `curated` de `datos-v2`: `python -m src.data mount curated` los baja y verifica (`python -m src.data curate` los registra en el manifiesto). Arreglados en el código A01 y A04 (D22, H20): cuarentena aparte en `quarantine.parquet`, regla CRITICAL C7 sin vacíos en las etiquetas, W7 en número absoluto, clave de negocio `FLIGHT_KEY` con `OriginAirportID` en los Parquet, y unicidad en dos niveles (C3 duplicados exactos, C6 conflictos de clave). Congelado otra vez sobre `65bd8cb` (2-dic, sin cambios pendientes) con A01, A04 y A06: 6.980.084 vuelos, 11 en cuarentena, 19 ACEPTAR y 5 NOTIFICAR; republicado como 25 assets `curated` (24 Parquet y `quarantine.parquet`) y verificado con `mount curated`. Cotejo con el Playbook hecho (A07, D23, 2-dic): scorecard con las 9 columnas de §1.5, las ocho dimensiones de §1.4 (Exactitud contra `CRSElapsedTime`, Puntualidad con SLA, Cobertura y Representatividad por tamaño FAA), `decision_log` con `step, policy, affected_rows, result`, `run_manifest` con `contract_version`, referencia y `checks.idempotent`. Probado sobre los 24 meses: idempotente, y los 25 Parquet salen con los mismos SHA-256 que la congelación de D22. Informes de `results/` regenerados sobre `773dfc0` sin cambios pendientes (2-dic): 25 de 25 SHA-256 iguales al manifiesto, idempotente, contrato 2.0 |

### Clasificación

| ID | Tarea | Responsable | Estado | Qué falta |
|---|---|---|---|---|
| [C1](PLAN.md#c1--baselines) | Baselines | Alberto | ◐ | Prior, regla `recent_delay_median >= 15` con probabilidades (`src/baselines.py`) y logística multinomial (con `heavy_log1p=True`, ver hallazgo de P13) en el notebook 04 v2, probados con muestra; falta la corrida completa en los cuatro cortes |
| [C2](PLAN.md#c2--modelos-candidatos) | Modelos candidatos | Alberto | ◐ | Árbol, Random Forest y LightGBM multiclase sin reponderar (sin SMOTE ni `is_unbalance`) con el mismo protocolo en el notebook 04 v2; falta la corrida completa. Falta comparar `OneHotEncoder` con `TargetEncoder` para `Dest` |
| [C3](PLAN.md#c3--optimización-de-hiperparámetros) | Búsqueda de hiperparámetros | Alberto | ◐ | `RandomizedSearchCV` sobre `cv_splits()` con AUC-PR de la binaria y `refit=False`; diferencia pareada corte a corte entre los dos mejores (`paired_cut_difference`) y JSON del ganador en `results/candidates/`. Falta correrlo completo y registrar la tabla |
| [C4](PLAN.md#c4--diagnóstico-de-capacidad) | Diagnóstico de capacidad | Alberto | ◐ | Curva de aprendizaje (fracciones 10/25/50/100 % más recientes del entrenamiento del corte 4) con brecha train-validación, tabla y figura en el notebook 04. Falta la corrida completa y escribir la interpretación (sesgo o varianza, ¿ayudaría `datos-v3`?) |
| [C5](PLAN.md#c5--calibración-y-umbral) | Calibración y umbral | Alberto | ◐ | `reliability_table`, `plot_reliability`, `operating_points` y `plot_pr_curve` con pruebas; falta la corrida completa y la elección del punto de operación con el equipo |
| [C6](PLAN.md#c6--evaluación-de-la-causa) | Evaluación de la causa | Alberto | ◐ | `cause_metrics` (AUC-PR uno contra el resto, precisión y recall, y macro) y `cause_confusion` entre retrasados, con pruebas; falta la corrida completa. La fusión Security→Carrier se aplica al cargar, porque el Parquet y `config` aún traen 6 clases |
| [C7](PLAN.md#c7--probabilidades-fuera-de-pliegue-para-el-regresor) | Probabilidades fuera de pliegue | Alberto | ◐ | `src/oof.py` (diez ventanas de D21 con aserción de pausa) y `tests/test_c7_oof.py`; el notebook escribe `data/processed/oof_probs.parquet` con `FLIGHT_KEY`. Falta la corrida completa y las del test (I2) |

**Notebook 04** (rama `feature/clasificacion-alberto`): reescrito para el plan v2 (C1–C7, 20 celdas, sin SMOTE ni `is_unbalance`). Solo se ejecutó con una muestra de 3.000 vuelos por mes para comprobar que corre de principio a fin; **la corrida completa (`SAMPLE_PER_MONTH = None`) está pendiente** y necesita bastante memoria (el año de desarrollo expandido a 309 columnas). El test sigue cerrado (`RUN_FINAL = False`).

### Regresión

| ID | Tarea | Responsable | Estado | Qué falta |
|---|---|---|---|---|
| [R1](PLAN_v2.md#9-detalle-de-tareas--modelado-clasificación-y-regresión-fases-2-y-3) | Baselines | Dylan | ◐ | Cumple el «hecho cuando» en la rama: `baselines.py` + evaluación sobre los `3.514.855` vuelos limpios de `desarrollo_*.parquet` en los 4 cortes, registrada en `results/experiment_log.md`, `results/tables/r1_*` y `notebooks/05_regression.ipynb`. Falta: fusionar a `main` |
| [R2](PLAN_v2.md#9-detalle-de-tareas--modelado-clasificación-y-regresión-fases-2-y-3) | Modelos candidatos y optimización | Dylan | ◐ | Además de las 11 configuraciones previas, R5 comparó en los mismos 180.000 vuelos, semilla 42 y cuatro cortes `ridge_tuned`, LightGBM L2, L1, Huber, `train_mean` y `zero`; L1 es la única que cumple la regla dual en 4/4 (D33). Métricas y $\Delta_k$ en `results/tables/r5_*`; 4 JSON de R5 tienen procedencia del manifiesto y control calculado sobre ajuste final de la muestra. **Pendiente:** confirmación con desarrollo completo, rerun del cuaderno y reconciliación con `origin/main` (cortes y contrato actualizados); no guardar aún modelo final |
| [R3](PLAN_v2.md#9-detalle-de-tareas--modelado-clasificación-y-regresión-fases-2-y-3) | Métricas por tramos y cola larga | Dylan | ◐ | Cumple el «hecho cuando» en la rama: `results/tables/r3_delay_bins_comparison.csv`, `results/figures/r3_delay_bins_rmse_medae.png` y análisis en `05_regression.ipynb` (`H27`). Falta: fusionar a `main` |
| [R4](PLAN_v2.md#9-detalle-de-tareas--modelado-clasificación-y-regresión-fases-2-y-3) | Residuos y diagnóstico de capacidad | Dylan | ◐ | Cumple el «hecho cuando» en la rama: `diagnostics.py`, tablas y figuras por predicción, hora local IANA, mes, `faa_size_dest` y hub `Origin`, top-10 errores y curva de aprendizaje cronológica en `05_regression.ipynb` (`H28`–`H29`). Falta: fusionar a `main` |

**Paquete `src/regression/`** ([PLAN_REGRESION.md](PLAN_REGRESION.md) + [PLAN_v2.md](PLAN_v2.md), `D24`–`D33`, `H27`–`H32`): código de Tareas 1–9 e `I1`/`I4` implementado. En esta revisión, 47 de 49 pruebas de `tests/regression/` pasan; los dos fallos restantes son pruebas smoke sobre Parquet montados, bloqueadas por la discrepancia del contrato H32. Las 15 pruebas combinadas de I1 y C7 pasan. La comparación R5 sobre muestra ya está registrada. El intento de re-ejecutar `notebooks/05_regression.ipynb` se detuvo en la primera celda por falta de `results/tables/r0_dev_blocks_full_summary.csv` y del resumen JSON auxiliar; la confirmación del desarrollo completo también está bloqueada por la clave nula de H30 y por terminación del proceso de extracción en el entorno compartido. `test_*.parquet` permaneció intacto.

**I1 · revisión del 3-dic-2026:** `data/processed/oof_probs.parquet` sigue sin existir y los 12 lotes de desarrollo montados carecen de `recent_delay_was_missing`, conservan `faa_size_origin` y uno contiene una clave nula (H32). Se adaptó `hierarchical.py` para aceptar `p_<clase>` del productor C7, con prueba de formato de extremo a extremo. C7/I1 aún no se ejecutan: Preprocesamiento/P14 debe resolver la incompatibilidad y republicar desarrollo; no se midió el efecto de las probabilidades ni se eligió un modelo final.

**Auditoría P14 → R5/I1:** los 12 lotes montados usan el contrato anterior: todos incluyen `faa_size_origin` y carecen de `recent_delay_was_missing`, que sí exige la configuración activa; agosto tiene una clave nula (`Flight_Number_Reporting_Airline`). D17–D20 y las propuestas meteorológicas H21/H23/H26 no se deben dar por aplicadas hasta que Preprocesamiento recongele. D22/D23 sí están representadas en los artefactos (clave con `OriginAirportID`, `quarantine.parquet` fuera de `splits/`, etiquetas no vacías y hashes del manifiesto verificados), con la excepción de completitud de clave hallada en H30/H32. `data/processed/oof_probs.parquet` no existe; I1 ya reconoce el esquema de columnas de C7, pero necesita desarrollo compatible para medir $\Delta_k$ en los cortes que tengan cobertura.

### Integración

| ID | Tarea | Responsable | Estado | Qué falta |
|---|---|---|---|---|
| [I1](PLAN_v2.md#10-detalle-de-tareas--integración-evaluación-final-y-entrega-fases-4-y-5) | Regresor con y sin probabilidades | Dylan | ◐ | `hierarchical.py` admite el formato C7 `p_<clase>` y cubre `none`, `binary_only`, `all_causes`, unión 1:1 y Δ pareadas (pruebas dirigidas 15/15 junto a C7). Ejecución real bloqueada hasta que P14 alinee los 12 lotes de desarrollo (H32) y C7 genere `oof_probs.parquet`; sin métricas ni selección final |
| [I2](PLAN.md#i2--selección-final-y-test-único) | Selección final y test único | Emilio | ○ | Sin empezar |
| [I3](PLAN.md#i3--análisis-de-errores-por-grupos) | Errores por grupos | Emilio | ○ | Sin empezar |
| [I4](PLAN_v2.md#10-detalle-de-tareas--integración-evaluación-final-y-entrega-fases-4-y-5) | Interpretación | Alberto · Dylan | ◐ | Parte de regresión lista en `diagnostics.py`, `results/tables/i4_*`, `results/figures/i4_regression_interpretability.png` y `05_regression.ipynb` (coeficientes `Ridge`/`Lasso` con nota `A11` + impureza y permutación en `LightGBM`). Falta: parte de clasificación (Alberto) y fusionar a `main` |
| [I5](PLAN.md#i5--propuesta-de-uso) | Propuesta de uso | Emilio | ○ | Sin empezar |
| [I6](PLAN.md#i6--ciclo-de-vida) | Ciclo de vida | Emilio | ○ | Sin empezar |
| [I7](PLAN.md#i7--reproducibilidad) | Reproducibilidad | Emilio | ◐ | Semillas sí; versiones fijadas (B5); notebooks sin salidas |

### Entrega

| ID | Tarea | Responsable | Estado | Qué falta |
|---|---|---|---|---|
| [E1](PLAN.md#e1--memoria) | Memoria | Emilio | ○ | Sin empezar |
| [E2](PLAN.md#e2--defensa) | Defensa | Todos | ○ | Sin empezar |
| [E3](PLAN.md#e3--zip) | ZIP | Emilio | ○ | Sin empezar |

---

## Hallazgos abiertos

Lo que encontró la revisión del repositorio y sigue sin resolver, ordenado por tarea. Cada hallazgo se cierra con su tarea.

| Tarea | Hallazgo | Por qué importa |
|---|---|---|
| B2 | `sys.path.append` en once `.py` (cuatro módulos de `src/` y siete de `src/data`) y en el notebook 04. | Los imports dependen de la carpeta desde la que se arranca. |
| B2 | `python -m unittest` corre cero pruebas y `python -m unittest discover -s tests` falla. | Falta `tests/__init__.py`. Mientras tanto hay que correr las pruebas archivo por archivo. |
| B6 | Archivos de clima con `_2024` en el nombre. En `datos-v2` ya se llaman, por ejemplo, `iem_ATL_2024-02_2026-01.csv`. | Cubren dos años. |
| B9 | Ramas pendientes. | `emilio_branch` choca con `main`; `feature/clasificacion-alberto` nació antes que `main` y arrastra versiones viejas de `src/`; `camilo_branch` ya incluye `main` y retira `src/data_loading.py` y `data/raw/download_data.py`, que `main` todavía tiene. |
| P1 | El contrato llama «reanálisis» a Open-Meteo *Previous Runs* y describe periodo, rutas y esquema antiguos: 26 archivos hasta dic-2025, con nombres `_2024`. | Son pronósticos archivados; las descripciones deben coincidir con los 64 CSV publicados en `datos-v2`, que llegan a ene-2026, y con los cargadores actuales. |
| P4, P5 | ~~La auditoría de H6 cubre 23 meses.~~ Resuelto el 2-dic: H6, H7 y H8 se rehicieron con los 24 meses. | Las cifras de la memoria salen ya de los 24 meses. |
| P5 | `Delay_Security` es el 0,2 % de los retrasos: 1.921 vuelos en el año del EDA, unos 160 al mes (H13). | El modelo no aprenderá la clase y un pliegue mensual tendrá muy pocos casos. El EDA recomienda fusionarla con Carrier (§10.3); decide C6 con el equipo. |
| P6, P7 | `load_bts` carga por defecto solo vuelos que salen de los 20 hubs (D5). | Con esa carga la ventana ve el 31 % de las llegadas (H7) y la congestión media en destino baja de 32 a 19 vuelos por hora (H8). El notebook 03 debe calcular P6 con `arrivals=` y P7 con `schedule=` sobre `hubs=None`; el filtro de hubs va después. |

| P4, P8 | 23 vuelos de hubs tienen más de 19,5 h programadas, por `CRSArrTime` ≤ `CRSDepTime` o `CRSElapsedTime` negativo (H9). | Son errores de BTS. Arreglado en el código (D24): van a la cuarentena en P4 y ya no entran en P5–P7. Se cierra al congelar otra vez. |
| P13, C, R | La matriz transformada del año de entrenamiento ocupa unos 4,8 GB en denso (337 columnas `float32`) y unos 2,0 GB con `build_preprocessor(sparse=True)` (D25). | En 8 GB de RAM, el año denso no cabe junto a un modelo grande. Usar `sparse=True` con lineales y LightGBM; con el resto, muestrear de forma estratificada por mes (§10.1). D19 bajará unas 30 columnas. |
| P11, P13, R, I | No existen los notebooks 02, 03, 05, 06 ni 07. | No hay recorrido reproducible de preparación, modelado e integración. |
| P13, C1 | `ceiling_ft_metar_dest` (y otras con IQR 0) sale del `RobustScaler` sin escalar, hasta 25.000. | Un modelo lineal no converge y puede quedar peor que el prior (ROC < 0,5 en una prueba con muestra); con `heavy_log1p=True` se corrige. Los árboles no se ven afectados. Revisar con Camilo si la rama `num_cola_pesada` debe usar `log1p` por defecto o un escalado que no dependa del IQR. |
| P13, §10.1 | Solo hay clima para los 20 hubs: el 58 % de los vuelos no tiene clima de destino (H5). | Se congela así para no frenar la fase 2; el `Pipeline` lo imputa con train y lo marca (D14). Ampliar la captura (`datos-v3`, con 50 destinos el 80 % tendría clima) queda como ajuste posterior, con una nueva congelación. |
| C1, R3 | `src/evaluation.py` son plantillas vacías en `main`. | Las métricas de clasificación (v2) están en la rama de Alberto, pendientes del PR; las de regresión no existen. |
| C1–C3 | El notebook 04 de `main` (v1) usa SMOTE e `is_unbalance` y no está ejecutado; el v2 está en la rama de Alberto, sin corrida completa. | SMOTE distorsiona las probabilidades que recibe el regresor, e `is_unbalance` no hace nada en multiclase. |
