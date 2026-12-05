# Memoria: borrador de secciones

Texto listo para pasar a la memoria (E1). Cada sección indica de qué tarea sale y dónde está su evidencia.

---

## Propuesta de uso (I5)

**Para quién.** Pasajeros de vuelos nacionales que salen de uno de los 20 *hubs*, que deciden horas antes del despegue si salir antes hacia el aeropuerto, avisar a quien los recoge o buscar una conexión alternativa.

**Cuándo y qué recibe.** Cuatro horas antes de la salida programada (T_corte), el sistema recibe la clave del vuelo (aerolínea, número, fecha y aeropuerto de origen) y devuelve:

- la probabilidad de llegar con 15 minutos o más de retraso;
- la causa más probable si se retrasa (aerolínea, avión anterior, tráfico aéreo o clima), con su probabilidad;
- los minutos estimados de retraso y la hora estimada de llegada, en la hora local del destino.

Si el vuelo ya figura cancelado, no se predice: la respuesta vuelve vacía con un aviso. La función es `predict_flight` (`src/train.py`); un ejemplo con tres vuelos del test (uno puntual, uno retrasado y uno con destino en un aeropuerto pequeño) está ejecutado en la sección 6 de `07_test_final.ipynb`.

**Cómo leerlo.** El sistema da una probabilidad, no un sí o un no: el umbral lo pone el pasajero según lo que le cueste equivocarse. Como referencia, con el umbral que daba una precisión del 50 % en validación (C5), en el test el modelo avisó del 38 % de los retrasos reales y acertó en la mitad de sus avisos. Los minutos estimados son la media esperada: el modelo infravalora los retrasos muy largos (más de 3 h) y no anticipa las reprogramaciones de un día para otro (I3).

---

## Ciclo de vida (I6)

### Operación

- **Cuándo se ejecuta:** para cada vuelo, a T_corte = salida programada − 4 h (`PREDICTION_HORIZON_H`). Todo lo que usa el modelo debe existir en ese momento.
- **Qué consulta en ese momento:**
  - **Horario del vuelo y congestión programada:** el calendario de la aerolínea, conocido con antelación.
  - **Retrasos recientes en el aeropuerto de origen** (ventana de 2 h antes de T_corte): en el proyecto salen de BTS, pero BTS publica cada mes con 49–52 días de retraso. **En producción hace falta una fuente en tiempo real del estado de los vuelos**; es la mayor diferencia entre el prototipo y un sistema real.
  - **Clima observado:** el último METAR de IEM en origen y destino, con 4 h de tolerancia (`METAR_TOLERANCE_H`).
  - **Pronóstico:** la corrida de Open-Meteo emitida la víspera (`_previous_day1`), ya publicada a T_corte.

### Monitorización (cada mes)

| Qué se vigila | Cómo | Referencia (test, feb-2025 a ene-2026) |
|---|---|---|
| Prevalencia predicha frente a real | Media de `P(retraso)` frente a la fracción real de retrasos del mes | Diferencia entre −5,5 y +1,8 puntos; de octubre a enero el modelo infravalora de forma sostenida (−3 a −5,5) |
| Discriminación | ROC-AUC del mes (no cambia con la prevalencia) | 0,695–0,729 por mes |
| Calibración | Tabla de fiabilidad por deciles | En el test, cada decil predice 1–3 puntos menos que la realidad |
| Deriva de variables | Media y porcentaje de vacíos de las variables principales (retrasos recientes, congestión, clima) frente al entrenamiento | Se calcula con los Parquet de entrenamiento; `results/feature_manifest.json` lista las 115 variables y cuándo se conoce cada una |
| Errores por grupo | RMSE y ROC por aerolínea, hora y tamaño de aeropuerto (I3) | Tablas `results/tables/i3_*` |

El dato real de un mes llega con BTS unos 50 días después, así que la monitorización va siempre dos meses por detrás.

### Mantenimiento

- **Reentrenamiento mensual** con una ventana que crece, igual que los cortes de validación (D13). El retraso de publicación de BTS es la separación real: el modelo que se usa en el mes M solo puede entrenar con datos hasta el mes M−2.
- **Disparadores de un reentrenamiento extra o de una revisión:**
  - la diferencia entre prevalencia predicha y real supera 3 puntos en un mes (en el test habría saltado en octubre de 2025);
  - la ROC del mes baja de 0,69, por debajo de lo visto en el test;
  - entra o sale una aerolínea: 9E aparece en desarrollo y no en el test, y una aerolínea nueva no tendría historial con el que el modelo la conozca.
- **Cada versión** se entrena con `python -m src.train` y deja `seleccion.json` con commit, hash de datos y de modelos y una predicción de control (S15, S16), para saber siempre qué modelo produjo cada predicción.

**Lo que muestra el test.** El modelo final se entrenó hasta enero de 2025 y se evaluó un año entero sin reentrenar. La infravaloración creciente de octubre a enero de 2026 es lo que el reentrenamiento mensual corregiría.

### Riesgos

- **Dependencia de fuentes externas:** si Open-Meteo o IEM no responden, el clima queda vacío. El modelo admite vacíos (las variables `_was_missing`), pero la predicción empeora sin avisar; hay que registrar cuántas variables faltan en cada predicción.
- **Cambios de códigos:** aeropuertos o aerolíneas que cambian de código, o fusiones de aerolíneas, rompen la clave del vuelo y las referencias aprendidas. La clave usa `OriginAirportID`, que BTS mantiene aunque cambie el código IATA.
- **Cobertura:** solo vuelos con salida desde los 20 *hubs*. Los aeropuertos pequeños solo aparecen como destino (D34).
- **Mal uso:** un pasajero puede leer una probabilidad del 20 % como «no se retrasa». La salida debe mostrar la probabilidad como tal y decir que los retrasos muy largos no se anticipan.
