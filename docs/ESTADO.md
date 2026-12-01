# Estado del proyecto

Qué está hecho y qué falta en cada tarea. El [plan](PLAN.md) dice qué hacer, quién y por qué; este archivo dice solo hasta dónde se ha llegado.

**Última revisión:** 1-dic-2026, cotejo local de P1–P14 contra `config.py`, `src/`, `tests/`, `data/` y `notebooks/`. No implica que los cambios locales estén en `main`.

**Pruebas de esta revisión:** no se pudieron ejecutar: el intérprete activo no tiene `pandas`. Los errores fueron de importación, así que los resultados de tests se marcan como no verificados.

> **Dónde estamos.** Hay funciones y pruebas para etiquetas, conversión horaria, retrasos recientes y congestión programada. También existe una allowlist y validación de features, pero la allowlist actual contiene resultados y variables posteriores al vuelo. El contrato de datos y varias decisiones de carga siguen desactualizados; no hay un flujo completo en notebook.
>
> **Qué bloquea.** Corregir P2 es lo primero: `FEATURES_ALLOWED` contiene ahora columnas como `ArrDelay`, `AirTime` y `Cancelled`. Además, las fechas de partición siguen en 2024, P6 aún puede usar un retraso conocido solo después del corte y no existe el pipeline ni la congelación de splits.
>
> **Qué va primero.** Corregir y probar la allowlist; cerrar las fugas temporales de P6 y clima; actualizar fechas y huecos de P12; integrar transformaciones, pipeline y controles de calidad. No empezar los modelos con datos sin congelar.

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
| [B2](PLAN.md#b2--importar-sin-syspath) | Importar sin `sys.path` y descubrir las pruebas | Alberto | ○ | `sys.path.append` en seis `.py` y el notebook 04; falta `tests/__init__.py` |
| [B3](PLAN.md#b3--una-sola-fuente-de-aeropuertos) | Una sola fuente de aeropuertos | Camilo | ○ | Datos de aeropuertos en cinco sitios |
| [B4](PLAN.md#b4--constantes-en-configpy) | Constantes en `config.py` | Camilo | ○ | Horizonte de 4 h fuera de config |
| [B5](PLAN.md#b5--entorno-fijado) | Entorno fijado | Dylan | ◐ | Python 3.12, `uv.lock` y `requirements.txt`. Falta probarlo con el notebook 03 cuando exista |
| [B6](PLAN.md#b6--descarga-que-falla-en-voz-alta) | Descarga que falla en voz alta | Camilo | ◐ | `python -m src.data capture` valida cada archivo, termina con error si algo falla y nombra el clima por su periodo real. `data/raw/download_data.py` sigue igual. Falta decidir si la captura sustituye al script |
| [B7](PLAN.md#b7--pruebas-separadas) | Pruebas separadas por tipo | Dylan | ◐ | La de datos reales no se salta; la de partición fija 2024; la de viento no mira el signo |
| [B8](PLAN.md#b8--datos-compartidos) | Datos compartidos y verificables | Emilio | ● | Manifiesto, `python -m src.data mount` y `check`, y las publicaciones [`datos-v1`](https://github.com/albertxestrada/ProyectoAprendizajeSupervisado/releases/tag/datos-v1) y [`datos-v2`](https://github.com/albertxestrada/ProyectoAprendizajeSupervisado/releases/tag/datos-v2). `datos-v1`, probado en una carpeta vacía el 28-nov: 63 de 63. `datos-v2`, `check` sobre la captura el 29-nov: 64 de 64. `mount` de `datos-v2` sobre la carpeta de `datos-v1`: 23 verificados, 41 descargados y `check` completo. Los 40 sobrantes de v1 se borraron a mano; desde `cc62b35`, `mount` borra solo lo que la versión no trae |
| [B9](PLAN.md#b9--fusionar-ramas) | Fusionar ramas pendientes | Alberto · Emilio | ○ | Una rama vieja y dos con conflictos |

### Preprocesamiento

| ID | Tarea | Responsable | Estado | Qué falta |
|---|---|---|---|---|
| [P1](PLAN.md#p1--contrato-de-datos-y-trazabilidad) | Contrato de datos y trazabilidad | Emilio | ◐ | Existe `data/data_contract.md` con los seis bloques, pero está desactualizado: periodo y rutas, número de archivos, variables Open-Meteo/IEM y reglas de calidad no coinciden con los crudos y cargadores actuales. Revisar también términos y hashes del manifiesto |
| [P2](PLAN.md#p2--lista-blanca-de-variables) | Lista blanca de variables | Camilo | ◐ | Existe `FEATURES_ALLOWED`, `validate_features()` y `tests/test_features.py`, pero la lista actual tiene 159 entradas e incluye `DepTime`, `ArrDelay`, `AirTime`, `Cancelled`, `CancellationCode` y otros resultados. `LEAKAGE_COLUMNS` tiene 63 entradas, no el inventario completo. Dejar en la allowlist solo variables conocidas en T−4 h y alinear ambos cargadores |
| [P3](PLAN.md#p3--arreglos-de-carga-y-transformación) | Arreglos de carga y transformación | Camilo | ◐ | Hay pruebas de 2400, etiquetas, partición y rumbo. Ambos cargadores filtran `months` sin año; `prediction_time_utc` y `pred_datetime_utc` siguen duplicadas; `src/data_loading.py` y `src/data/load.py` mantienen comportamientos distintos. Falta el notebook 03 ejecutado de principio a fin |
| [P4](PLAN.md#p4--horas-en-utc-para-todos-los-aeropuertos) | Horas UTC de todos los aeropuertos | Camilo | ◐ | Hay resolución por estado con excepciones por aeropuerto y pruebas para algunos casos, pero no una referencia única de zonas horarias. Falta verificar cobertura sobre toda la población, contar/cuarentenar horas inválidas y mover el horizonte de 4 h a `config.py` |
| [P5](PLAN.md#p5--etiquetas) | Etiquetas | Camilo | ◐ | Implementadas etiqueta binaria, causas con desempate fijo, seguridad y cuarentena para cancelados o retrasos sin causa. Falta decidir y probar el tratamiento de desviados y confirmar la regla de `CancellationCode` D |
| [P6](PLAN.md#p6--ventana-de-retrasos-recientes) | Ventana de retrasos recientes | Camilo | ◐ | `recent_delays()` y pruebas cubren ventana, aerolínea y cancelados. Falta evitar usar el `ArrDelay` final de un vuelo no cancelado que aún no había llegado a T_corte: debe usarse el retraso acumulado hasta el corte. Tampoco está integrado en el flujo de preprocesamiento |
| [P7](PLAN.md#p7--congestión-programada) | Congestión programada | Camilo | ◐ | `add_scheduled_congestion()` cuenta por hora e incluye cancelados; hay pruebas. Falta comprobar su orden e integración en el flujo completo; sigue existiendo el proxy diario `add_hub_congestion()` |
| [P8](PLAN.md#p8--clima-pronóstico-archivado-open-meteo) | Clima: pronóstico archivado | Emilio | ◐ | La captura pide superficie `previous_day1` y el cálculo de viento usa el signo correcto. El viento a 250 hPa sigue siendo del mismo día y su disponibilidad antes de T_corte está abierta; `rain` tiene un hueco histórico y la vía antigua de descarga/carga no está alineada con la nueva |
| [P9](PLAN.md#p9--clima-observado-iem-asosmetar) | Clima observado | Emilio | ◐ | Se descargan y cargan los campos IEM, incluidos `skyl1`–`skyl4`, y se convierten `M`/`T`. El cruce temporal actual solo contempla origen; faltan destino antes del corte, antigüedad de observación e indicadores de ausencia, y alinear el tratamiento entre cargadores |
| [P10](PLAN.md#p10--variables-de-calendario-y-ruta) | Calendario y ruta | Camilo | ◐ | Hay variables cíclicas, festivos, rumbo y congestión. El rumbo solo tiene coordenadas para 20 hubs; faltan referencia de aeropuertos/tamaño FAA y tratamiento de niveles raros dentro del pipeline |
| [P11](PLAN.md#p11--eda-guiado-por-preguntas) | EDA guiado por preguntas | Camilo (BTS) · Emilio (clima) | ○ | Notebooks 01 y 02 no existen |
| [P12](PLAN.md#p12--partición-temporal-con-separación) | Partición temporal | Camilo | ◐ | `config.py` conserva fechas de 2024; faltan las fechas acordadas para 2025, el hueco entre bloques y la validación de no solapamiento. Hay prueba de límites con el corte antiguo |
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
| B2 | `sys.path.append` en los cinco módulos de `src/`, en `download_data.py` y en el notebook 04. | Los imports dependen de la carpeta desde la que se arranca. |
| B2 | `python -m unittest` corre cero pruebas. | Falta `tests/__init__.py`. |
| B3 | Las estructuras de aeropuertos están en cinco sitios: `CORE_HUBS`, tres `HUB_COORDS` y `AIRPORT_TIMEZONES`, más `IATA_TO_ICAO`. La tercera `HUB_COORDS`, idéntica a la de `src/feature_engineering.py`, llegó con `src/data/sources.py`. | Cinco copias acaban diciendo cosas distintas. |
| B4 | El horizonte de cuatro horas vive en `preprocessing.py`, no en `config.py`. | Cambiar el corte obliga a tocar código. |
| B6 | La descarga captura `except Exception`, sigue y termina con código 0. `python -m src.data capture` sí termina con error. | Una descarga incompleta parece terminada. |
| B6 | Archivos de clima con `_2024` en el nombre. En `datos-v2` ya se llaman, por ejemplo, `iem_ATL_2024-02_2026-01.csv`. | Cubren dos años. |
| B7 | Una prueba necesita los datos reales y no se salta. | Falla en cualquier clon limpio. |
| B7 | La prueba de partición fija las fechas de 2024. | Hay que cambiarla con P12. |
| B9 | Ramas pendientes. | `emilio_branch` choca con `main`; `feature/clasificacion-alberto` nació antes que `main` y arrastra versiones viejas de `src/`; `camilo_branch` pide `numpy<2.0` y el entorno fijado usa la 2.4. |
| P1 | El contrato llama «reanálisis» a Open-Meteo *Previous Runs* y describe periodo, rutas y esquema antiguos. | Son pronósticos archivados; las descripciones deben coincidir con los 64 CSV publicados y los loaders actuales. |
| P2 | La allowlist `FEATURES_ALLOWED` contiene 159 columnas, incluidas `ArrDelay`, `AirTime` y `Cancelled`; `LEAKAGE_COLUMNS` solo tiene 63. La entrada D6 de `DECISIONES.md` aún afirma lo contrario. | La validación no bloquea la fuga si estas columnas entran en X; además los dos cargadores aplican políticas distintas y el registro de decisiones quedó desactualizado. |
| P3 | Los dos `load_bts(months=…)` filtran por número de mes, sin año. | `months=[2]` trae febrero de todos los años disponibles. |
| P3 | Columna duplicada `prediction_time_utc`. | Dos nombres para la misma hora. |
| P3 | `src/data_loading.py` y `src/data/load.py` mantienen cargadores distintos. | Cambian los nombres, filtros y el tratamiento de los valores ausentes; falta escoger y probar una vía única. |
| P4 | La zona horaria se infiere por estado salvo algunas excepciones. | Estados con varias zonas pueden asignar una hora equivocada; falta contrastar los aeropuertos de la población y registrar los no resueltos. |
| P5 | No hay política implementada y probada para los vuelos desviados y todos los casos de `CancellationCode` D. | Pueden recibir una etiqueta impropia o acabar mezclados con vuelos puntuales. |
| P6 | `recent_delays()` usa el `ArrDelay` final de vuelos no cancelados aunque su llegada real pueda ser posterior a T_corte. | El valor final no estaba disponible al corte; usarlo filtraría información futura. |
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
