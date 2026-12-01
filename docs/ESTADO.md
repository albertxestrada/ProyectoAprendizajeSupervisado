# Estado del proyecto

Qué está hecho y qué falta en cada tarea. El [plan](PLAN.md) dice qué hacer, quién y por qué; este archivo dice solo hasta dónde se ha llegado.

**Última revisión:** 1-dic-2026, cotejo de `camilo_branch` en `b49ec17`, que ya contiene `main` en `275391e`. Lo nuevo de P2–P7, P12 y B7 está **solo en esa rama**: por eso sigue en ◐ hasta llegar a `main`.

**Pruebas de esta revisión:** con el entorno fijado (B5), archivo por archivo. De 105 pruebas fallan 7, todas por P2: seis subpruebas de `tests/test_features.py` y una de `tests/data/test_load.py`. El resto pasa. Mientras falte B2, `python -m unittest` sin argumentos corre cero pruebas; se corren así:

```bash
for f in tests/test_*.py tests/data/test_*.py; do python -m unittest "$f"; done
```

> **Dónde estamos.** `camilo_branch` trae funciones y pruebas para etiquetas, horas UTC, retrasos recientes y congestión programada. La lista blanca y su validación existen, pero el último commit (`b49ec17`) intercambió el contenido de las dos listas de `config.py`. El contrato de datos sigue desactualizado y no hay flujo completo en notebook.
>
> **Qué bloquea.** Tres cosas impiden fusionar `camilo_branch` a `main`. Primero, las listas intercambiadas de P2: la lista blanca deja pasar `ArrDelay` y la negra borra `FlightDate` y `Origin`. Segundo, `95d13aa` deshizo en la rama el arreglo `ca4814b` que ya está en `main` (descarga y nombres de columnas del clima). Tercero, la ventana de P6 cuenta vuelos que **salen** del origen, no los que **llegan** a él.
>
> **Qué va primero.** Devolver cada contenido a su lista y recuperar `ca4814b` hasta que las 105 pruebas pasen; luego fusionar la rama (B9). Después, corregir P6 y las fechas de P12. Por último, integrar todo en el notebook 03 con `Pipeline` (P13) y congelación (P14). No empezar los modelos con datos sin congelar.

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
| [B1](PLAN.md#b1--gitignore-correcto) | `.gitignore` correcto y fuera los `.DS_Store` | Emilio | ◐ | Patrones corregidos y los tres `.DS_Store` fuera del índice (`f96bfe4`). Falta comprobarlo tras correr un notebook; `emilio_branch` trae otro `.gitignore` y hay que quedarse con uno |
| [B2](PLAN.md#b2--importar-sin-syspath) | Importar sin `sys.path` y descubrir las pruebas | Alberto | ○ | `sys.path.append` en trece `.py` (siete en `src/data`) y en el notebook 04 de la rama de Alberto. Falta `tests/__init__.py`: sin él, `python -m unittest` corre cero pruebas y `discover -s tests` falla |
| [B3](PLAN.md#b3--una-sola-fuente-de-aeropuertos) | Una sola fuente de aeropuertos | Camilo | ○ | Datos de aeropuertos en cinco sitios |
| [B4](PLAN.md#b4--constantes-en-configpy) | Constantes en `config.py` | Camilo | ○ | `PREDICTION_HORIZON_H = 4` sigue en `src/preprocessing.py`, no en `config.py` |
| [B5](PLAN.md#b5--entorno-fijado) | Entorno fijado | Dylan | ◐ | Python 3.12, `uv.lock` y `requirements.txt`. Falta probarlo con el notebook 03 cuando exista |
| [B6](PLAN.md#b6--descarga-que-falla-en-voz-alta) | Descarga que falla en voz alta | Camilo | ◐ | `python -m src.data capture` valida cada archivo, termina con error si algo falla y nombra el clima por su periodo real. En `camilo_branch`, `data/raw/download_data.py` retrocedió (`95d13aa` deshizo `ca4814b`): importa `config` antes de añadir la ruta y fija el fin en `2026-01-01`, así que pierde enero de 2026. Falta recuperar `ca4814b` y decidir si la captura sustituye al script |
| [B7](PLAN.md#b7--pruebas-separadas) | Pruebas separadas por tipo | Dylan | ◐ | `camilo_branch` borró `tests/test_data_feature_engineering.py`. La partición, las etiquetas y el rumbo pasaron a `tests/test_p3_preprocessing.py`, que aún fija los cortes de 2024. Falta una prueba del signo del viento de cara y otra de los cargadores de `src/data_loading.py` |
| [B8](PLAN.md#b8--datos-compartidos) | Datos compartidos y verificables | Emilio | ● | Manifiesto, `python -m src.data mount` y `check`, y las publicaciones [`datos-v1`](https://github.com/albertxestrada/ProyectoAprendizajeSupervisado/releases/tag/datos-v1) y [`datos-v2`](https://github.com/albertxestrada/ProyectoAprendizajeSupervisado/releases/tag/datos-v2). `datos-v1`, probado en una carpeta vacía el 28-nov: 63 de 63. `datos-v2`, `check` sobre la captura el 29-nov: 64 de 64. `mount` de `datos-v2` sobre la carpeta de `datos-v1`: 23 verificados, 41 descargados y `check` completo. Los 40 sobrantes de v1 se borraron a mano; desde `cc62b35`, `mount` borra solo lo que la versión no trae |
| [B9](PLAN.md#b9--fusionar-ramas) | Fusionar ramas pendientes | Alberto · Emilio | ○ | `camilo_branch` está al día con `main`, pero no puede fusionarse hasta que pasen las pruebas (P2 y `ca4814b`). `emilio_branch` y `feature/clasificacion-alberto`, sin cambios |

### Preprocesamiento

| ID | Tarea | Responsable | Estado | Qué falta |
|---|---|---|---|---|
| [P1](PLAN.md#p1--contrato-de-datos-y-trazabilidad) | Contrato de datos y trazabilidad | Emilio | ◐ | Existe `data/data_contract.md` con los seis bloques, pero está desactualizado: dice 26 archivos y fin en dic-2025, y usa los nombres de clima antiguos (`_2024`). `datos-v2` publica 64 archivos y llega a ene-2026. Tampoco coinciden las variables Open-Meteo/IEM ni las reglas de calidad con los cargadores. Revisar también términos y hashes del manifiesto |
| [P2](PLAN.md#p2--lista-blanca-de-variables) | Lista blanca de variables | Camilo | ◐ | Existen `FEATURES_ALLOWED`, `validate_features()` y `tests/test_features.py`. En `b49ec17` el contenido de las dos listas quedó intercambiado: `FEATURES_ALLOWED` tiene el inventario de 159 columnas crudas, 73 de ellas marcadas FUGA (`ArrDelay`, `AirTime`, `Cancelled`…), y `LEAKAGE_COLUMNS` tiene las 63 utilizables. Por eso fallan 7 pruebas. La lista blanca correcta, con las variables derivadas, está en `95d13aa`. Falta devolver cada contenido a su lista, decidir qué borra `drop_leakage` en `src/data/load.py` y comprobar X ⊆ lista blanca sobre la matriz final |
| [P3](PLAN.md#p3--arreglos-de-carga-y-transformación) | Arreglos de carga y transformación | Camilo | ◐ | Hay pruebas de 2400, etiquetas, partición y rumbo. Ambos cargadores filtran `months` sin año. `prediction_time_utc`, `pred_datetime_utc` y `T_corte_utc` son la misma hora con tres nombres. En la rama, `src/data_loading.py` volvió a renombrar el clima a `time` y `station` (deshace `ca4814b`), y sigue distinto de `src/data/load.py`. Falta el notebook 03 ejecutado de principio a fin |
| [P4](PLAN.md#p4--horas-en-utc-para-todos-los-aeropuertos) | Horas UTC de todos los aeropuertos | Camilo | ◐ | Hay resolución por estado con excepciones por aeropuerto y pruebas para algunos casos, pero no una referencia única de zonas horarias. Falta verificar cobertura sobre toda la población, contar/cuarentenar horas inválidas y mover el horizonte de 4 h a `config.py` |
| [P5](PLAN.md#p5--etiquetas) | Etiquetas | Camilo | ◐ | Implementadas etiqueta binaria, causas con desempate fijo, seguridad y cuarentena para cancelados o retrasos sin causa. Los desviados no tienen `ArrDelay` y hoy reciben `OnTime`. Falta decidir y probar su tratamiento, confirmar la regla de `CancellationCode` D y la tabla de frecuencias para la memoria |
| [P6](PLAN.md#p6--ventana-de-retrasos-recientes) | Ventana de retrasos recientes | Camilo | ◐ | `recent_delays()` y tres pruebas cubren ventana, aerolínea y cancelados. Agrupa por aerolínea y **origen**: cuenta vuelos que salen del mismo aeropuerto, no los que llegan a él (`Dest` igual al origen del vuelo), y las pruebas no lo detectan. Usa el `ArrDelay` final aunque el vuelo aún no hubiera llegado a T_corte; debe usar el retraso acumulado hasta el corte. Recorre fila a fila con `iterrows` y no se ha medido con el dataset completo. No está en `apply_all_features()` |
| [P7](PLAN.md#p7--congestión-programada) | Congestión programada | Camilo | ◐ | `add_scheduled_congestion()` cuenta salidas y llegadas por hora UTC e incluye cancelados; hay tres pruebas. `apply_all_features()` la llama junto al proxy diario `add_hub_congestion()`. Falta la aserción del «hecho cuando», contar sobre el dataset sin filtrar dentro del flujo completo y decidir si el proxy diario se retira |
| [P8](PLAN.md#p8--clima-pronóstico-archivado-open-meteo) | Clima: pronóstico archivado | Emilio | ◐ | La captura pide superficie `previous_day1` y el cálculo de viento usa el signo correcto. El viento a 250 hPa sigue siendo del mismo día y su disponibilidad antes de T_corte está abierta; `rain` tiene un hueco histórico y la vía antigua de descarga/carga no está alineada con la nueva |
| [P9](PLAN.md#p9--clima-observado-iem-asosmetar) | Clima observado | Emilio | ◐ | Se descargan y cargan los campos IEM, incluidos `skyl1`–`skyl4`, y se convierten `M`/`T`. El cruce temporal actual solo contempla origen; faltan destino antes del corte, antigüedad de observación e indicadores de ausencia, y alinear el tratamiento entre cargadores |
| [P10](PLAN.md#p10--variables-de-calendario-y-ruta) | Calendario y ruta | Camilo | ◐ | Hay variables cíclicas, festivos, rumbo y congestión. El rumbo solo tiene coordenadas para 20 hubs; faltan referencia de aeropuertos/tamaño FAA y tratamiento de niveles raros dentro del pipeline |
| [P11](PLAN.md#p11--eda-guiado-por-preguntas) | EDA guiado por preguntas | Camilo (BTS) · Emilio (clima) | ○ | Notebooks 01 y 02 no existen |
| [P12](PLAN.md#p12--partición-temporal-con-separación) | Partición temporal | Camilo | ◐ | `config.py` conserva los cortes de 2024. Faltan las fechas del plan (train feb-2024 a ago-2025, validación sep–oct 2025, test nov–dic 2025), el día de separación y la validación de no solapamiento. La prueba de límites de `tests/test_p3_preprocessing.py` usa los cortes antiguos |
| [P13](PLAN.md#p13--transformaciones-dentro-de-un-pipeline) | Transformaciones en un `Pipeline` | Camilo | ○ | No existe `build_pipeline()`; faltan imputación, codificación y escalado ajustados solo con train |
| [P14](PLAN.md#p14--calidad-y-congelación-de-datos) | Calidad y congelación | Emilio | ◐ | Existe `save_splits()`, pero no hay Parquet de train/val/test ni informe, scorecard, hash o manifiesto de ejecución |

### Clasificación

| ID | Tarea | Responsable | Estado | Qué falta |
|---|---|---|---|---|
| [C1](PLAN.md#c1--baselines) | Baselines | Alberto | ◐ | Notebook 04 sin ejecutar; funciones solo en su rama |
| [C2](PLAN.md#c2--modelos-candidatos) | Modelos candidatos | Alberto | ◐ | SMOTE y submuestreo; `is_unbalance` en multiclase |
| [C3](PLAN.md#c3--optimización-de-hiperparámetros) | Búsqueda de hiperparámetros | Alberto | ◐ | Comprobar separación entre bloques y criterio AUC-PR |
| [C4](PLAN.md#c4--diagnóstico-de-capacidad) | Diagnóstico de capacidad | Alberto | ○ | Sin empezar |
| [C5](PLAN.md#c5--calibración-y-umbral) | Calibración y umbral | Alberto | ○ | Sin empezar |
| [C6](PLAN.md#c6--evaluación-de-la-causa) | Evaluación de la causa | Alberto | ○ | Sin empezar |
| [C7](PLAN.md#c7--probabilidades-fuera-de-pliegue-para-el-regresor) | Probabilidades fuera de pliegue | Alberto | ○ | Hoy exporta `predict_proba` sobre validación |

**Notebook 04** (rama de Alberto): 52 celdas escritas, ninguna ejecutada. Ya trae curvas PR, `average_precision`, `Pipeline` con escalado y búsqueda con `TimeSeriesSplit`. Le sobran SMOTE, el submuestreo e `is_unbalance`, y le falta la parte fuera de pliegue.

### Regresión

| ID | Tarea | Responsable | Estado | Qué falta |
|---|---|---|---|---|
| [R1](PLAN.md#r1--baselines) | Baselines | Dylan | ○ | Sin empezar |
| [R2](PLAN.md#r2--modelos) | Modelos | Dylan | ○ | Sin empezar |
| [R3](PLAN.md#r3--métricas-y-cola-larga) | Métricas y cola larga | Dylan | ○ | Funciones de regresión vacías en `src/evaluation.py` |
| [R4](PLAN.md#r4--residuos-y-capacidad) | Residuos y capacidad | Dylan | ○ | Sin empezar |

### Integración

| ID | Tarea | Responsable | Estado | Qué falta |
|---|---|---|---|---|
| [I1](PLAN.md#i1--regresor-con-y-sin-probabilidades) | Regresor con y sin probabilidades | Dylan | ○ | Sin empezar |
| [I2](PLAN.md#i2--selección-final-y-test-único) | Selección final y test único | Emilio | ○ | Sin empezar |
| [I3](PLAN.md#i3--análisis-de-errores-por-grupos) | Errores por grupos | Emilio | ○ | Sin empezar |
| [I4](PLAN.md#i4--interpretación) | Interpretación | Alberto · Dylan | ○ | Sin empezar |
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
| B2 | `sys.path.append` en trece `.py` (los cinco módulos de `src/`, siete de `src/data` y `download_data.py`) y en el notebook 04. | Los imports dependen de la carpeta desde la que se arranca. |
| B2 | `python -m unittest` corre cero pruebas y `python -m unittest discover -s tests` falla. | Falta `tests/__init__.py`. Mientras tanto hay que correr las pruebas archivo por archivo. |
| B3 | Las estructuras de aeropuertos están en cinco sitios: `CORE_HUBS`, tres `HUB_COORDS` y `AIRPORT_TIMEZONES`, más `IATA_TO_ICAO`. La tercera `HUB_COORDS`, idéntica a la de `src/feature_engineering.py`, llegó con `src/data/sources.py`. | Cinco copias acaban diciendo cosas distintas. |
| B4 | El horizonte de cuatro horas vive en `preprocessing.py`, no en `config.py`. | Cambiar el corte obliga a tocar código. |
| B6 | La descarga captura `except Exception`, sigue y termina con código 0. `python -m src.data capture` sí termina con error. | Una descarga incompleta parece terminada. |
| B6 | En `camilo_branch`, `download_data.py` importa `config` antes de añadir la ruta y fija el fin de Open-Meteo e IEM en `2026-01-01`. `95d13aa` deshizo así el arreglo `ca4814b`, que ya está en `main`. | Como script falla al importar, y aunque arranque pierde enero de 2026. Al fusionar, la rama pisaría el arreglo de `main`. |
| B6 | Archivos de clima con `_2024` en el nombre. En `datos-v2` ya se llaman, por ejemplo, `iem_ATL_2024-02_2026-01.csv`. | Cubren dos años. |
| B7 | Los cargadores de `src/data_loading.py` no tienen prueba desde que `camilo_branch` borró `tests/test_data_feature_engineering.py`; solo se prueba `validate_features()`. | Un cambio de nombres de columnas, como el que deshizo `ca4814b`, pasa sin que nada falle. |
| B7 | La prueba de partición fija las fechas de 2024; ahora vive en `tests/test_p3_preprocessing.py`. | Hay que cambiarla con P12. |
| B9 | Ramas pendientes. | `emilio_branch` choca con `main`; `feature/clasificacion-alberto` nació antes que `main` y arrastra versiones viejas de `src/`; `camilo_branch` ya incluye `main`, pero rompe 7 pruebas y deshace `ca4814b`. |
| P1 | El contrato llama «reanálisis» a Open-Meteo *Previous Runs* y describe periodo, rutas y esquema antiguos: 26 archivos hasta dic-2025, con nombres `_2024`. | Son pronósticos archivados; las descripciones deben coincidir con los 64 CSV publicados en `datos-v2`, que llegan a ene-2026, y con los cargadores actuales. |
| P2 | `b49ec17` intercambió el contenido de las listas: `FEATURES_ALLOWED` guarda el inventario de 159 columnas crudas (73 marcadas FUGA) y `LEAKAGE_COLUMNS`, las 63 utilizables. D6 en `DECISIONES.md` describe el diseño pensado, no el código. | La validación deja pasar `ArrDelay` o `Tail_Number`, y `drop_leakage` de `src/data/load.py` borra `FlightDate` y `Origin`. Fallan 7 pruebas. |
| P3 | Los dos `load_bts(months=…)` filtran por número de mes, sin año. | `months=[2]` trae febrero de todos los años disponibles. |
| P3 | `prediction_time_utc`, `pred_datetime_utc` y `T_corte_utc` guardan la misma hora. | Tres nombres para un mismo dato; basta `T_corte_utc`. |
| P3 | En `camilo_branch`, `load_open_meteo` vuelve a renombrar `timestamp_utc` a `time` y `airport` a `station`, y `load_iem` ya no lleva `airport_iata` a `station`. Deshace `ca4814b`. | Las columnas no coinciden con los CSV de `datos-v2` ni con lo que esperan los cruces. |
| P3 | `src/data_loading.py` y `src/data/load.py` mantienen cargadores distintos. | Cambian los nombres, filtros y el tratamiento de los valores ausentes; falta escoger y probar una vía única. |
| P4 | La zona horaria se infiere por estado salvo algunas excepciones. | Estados con varias zonas pueden asignar una hora equivocada; falta contrastar los aeropuertos de la población y registrar los no resueltos. |
| P5 | Los desviados no tienen `ArrDelay`: `ArrDelay >= 15` da falso y reciben `OnTime`. Tampoco hay regla probada para todos los casos de `CancellationCode` D. | Un vuelo desviado no llegó a tiempo; contarlo como puntual ensucia la clase mayoritaria. |
| P6 | `recent_delays()` agrupa por aerolínea y `Origin`: toma vuelos que **salen** del mismo aeropuerto. El plan pide los que **llegan** a él (`Dest` igual al origen del vuelo). Las pruebas no lo detectan. | La variable mide otra cosa: el retraso de la red saliente, no el de los aviones que vienen a operar. |
| P6 | `recent_delays()` usa el `ArrDelay` final de vuelos no cancelados aunque su llegada real pueda ser posterior a T_corte. | El valor final no estaba disponible al corte; usarlo filtraría información futura. |
| P6 | `recent_delays()` recorre fila a fila con `iterrows` y copia candidatos en cada vuelo. | No se ha medido con el dataset completo, que tiene millones de vuelos. Medirlo antes de meterlo en el flujo. |
| P6, P7 | La población solo trae vuelos que salen de los 20 hubs (D5 en `DECISIONES.md`). | Las llegadas a un hub desde aeropuertos fuera de la lista no están en los datos: la ventana y la congestión de llegadas cuentan de menos. Hay que decirlo en la memoria o ampliar la descarga. |
| P7 | Coexisten congestión diaria y horaria; el flujo completo no fija todavía cuál aplicar ni cuándo. | La congestión debe calcularse por horario programado y con cancelados incluidos, antes de filtrarlos. |
| P8 | El viento a 250 hPa se captura para el mismo día; `data/raw/download_data.py` no está alineado con la captura nueva. | La corrida del mismo día puede ser posterior a T_corte; falta cerrar la fuente y el flujo reproducible. |
| P8 | `rain_previous_day1` tiene un hueco histórico conocido. | No imputar esos meses sin aplicar la reconstrucción documentada en D/H1 de `DECISIONES.md`. |
| P8 | El signo del viento de cara está corregido en `feature_engineering.py`, pero falta una prueba con un caso conocido. | Sin esa prueba una regresión del signo puede pasar inadvertida; B7 ya define el caso de referencia. |
| P9 | El cruce de clima observado solo usa origen; no conserva antigüedad ni indicador de ausencia. | Falta comprobar disponibilidad antes del corte en origen y destino, y distinguir una observación antigua de una ausente. |
| P10 | `add_flight_bearing()` solo tiene coordenadas para 20 hubs; no hay tamaño FAA ni agrupación de niveles raros en el pipeline. | No se calculan estas variables para todos los aeropuertos y falta cerrar el tratamiento categórico con train. |
| P11, P13, R, I | No existen los notebooks 01, 02, 03, 05, 06 ni 07. | No hay recorrido reproducible de preparación, modelado e integración. |
| P12 | La partición de `config.py` sigue en 2024. | Con datos hasta ene-2026, train queda en feb–ago 2024 (sin diciembre ni enero) y test, sin fecha de fin, en 15 meses. |
| P14 | No hay splits guardados, informe de calidad ni hashes de ejecución. | No se pueden entregar ni reproducir los datos preparados como pide el plan. |
| C1, R3 | `src/evaluation.py` son plantillas vacías en `main`. | Las métricas de clasificación están solo en la rama de Alberto, y las de regresión no existen. |
| C1–C3 | El notebook 04 no está ejecutado, usa SMOTE y `is_unbalance`. | SMOTE distorsiona las probabilidades que recibe el regresor, e `is_unbalance` no hace nada en multiclase. |
