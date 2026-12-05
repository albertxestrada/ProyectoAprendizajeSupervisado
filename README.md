# Anticipando el caos aéreo mediante machine learning

> Sistema predictivo de principio a fin que anticipa el tipo de demora y estima el retraso de llegada de vuelos domésticos en EE. UU., para pasajeros que deciden horas antes del despegue.

**Universidad de Deusto** · Aprendizaje Automático 2026-27

| Documento | Para qué sirve |
|---|---|
| `README.md` | Qué es el sistema y cómo se ejecuta |
| [`docs/PLAN.md`](docs/PLAN.md) | Qué hay que hacer, quién lo hace, flujos y decisiones |
| [`docs/DECISIONES.md`](docs/DECISIONES.md) | Qué se decidió y cómo son los datos, con su evidencia |
| [`data/data_contract.md`](data/data_contract.md) | Fuentes, periodo, columnas y hashes de los datos crudos |

---

## Equipo

| Integrante | Rol | Responsabilidad principal |
|---|---|---|
| Juan Camilo Bolaños Aldana | Datos y feature engineering | Carga, etiquetas, cruce temporal con el clima, variables y partición |
| Alberto Estrada Guerrero | Clasificación (primero en la cadena) | Tipo de demora, desbalance de clases, probabilidades para el regresor |
| Dylan Cantillo Arrieta | Regresión (segundo en la cadena) | Retraso de llegada (`ArrDelay`), con y sin las probabilidades del clasificador |
| Héctor Emilio González González | Integración, memoria y apoyo en preprocesamiento | Contrato de datos, clima, calidad y datos compartidos; flujo jerárquico, memoria y defensa |

El reparto tarea por tarea está en [PLAN.md · Quién hace qué](docs/PLAN.md#4-quién-hace-qué) y en la [tabla de acción](docs/PLAN.md#7-tabla-de-acción).

---

## Arquitectura

```mermaid
%%{init: {'theme':'neutral'}}%%
flowchart TD
    subgraph ENTRADA["Datos disponibles 4 h antes de la salida"]
        BTS["BTS On-Time<br>horarios, aeropuertos,<br>aerolínea, matrícula"]
        OM["Open-Meteo Previous Runs<br>pronóstico archivado<br>de superficie (víspera)"]
        IEM["IEM ASOS/METAR<br>observado: viento, nubes,<br>visibilidad, fenómenos"]
    end

    BTS & OM & IEM --> JOIN["Cruce temporal<br>por aeropuerto y hora UTC"]
    JOIN --> FE["Variables<br>rumbo · hora cíclica<br>congestión · festivos"]

    FE --> CLS["Clasificador<br>tipo de demora"]
    FE --> REG["Regresor<br>retraso de llegada (ArrDelay)"]
    CLS -- "probabilidades<br>fuera de pliegue" --> REG

    CLS & REG --> OUT["Salida<br>minutos estimados · tipo de demora · confianza"]
```

El clasificador estima la probabilidad de cada tipo de demora. Esas probabilidades entran al regresor como variables adicionales. Para que el regresor no aprenda de probabilidades que ya vieron su propia etiqueta, se generan **fuera de pliegue**: cada fila recibe la probabilidad de un modelo que no la usó para entrenar. El detalle está en [PLAN.md · Flujos](docs/PLAN.md#6-flujos).

---

## Cómo ejecutar

Estado de cada paso a día de hoy, en `main`:

| Símbolo | Significa |
|---|---|
| ● | Funciona y está cerrado |
| ◐ | Funciona, con pendientes anotados en el plan |
| ○ | Todavía no existe |

```mermaid
%%{init: {'theme':'neutral'}}%%
flowchart LR
    E["1 · Entorno<br>uv o pip"]:::done --> D["2 · Datos<br>python -m src.data"]:::done
    D --> T["3 · Pruebas<br>unittest"]:::done
    T --> P["4 · Preprocesamiento<br>03_preprocessing"]:::done
    P --> C["5 · Clasificación<br>04_classification"]:::done
    P --> R["6 · Regresión<br>05 y 06"]:::done
    C -- "probabilidades<br>fuera de pliegue" --> R
    C --> I["7 · Modelo final y test<br>src.train, 07 y 08"]:::done
    R --> I

    classDef done fill:#1f1f1f,color:#fff,stroke:#1f1f1f;
    classDef partial fill:#fff,stroke:#d9480f,stroke-width:2px;
    classDef pending fill:#f2f2f2,stroke:#9a9a9a,stroke-dasharray:4 3;
```

Todos los comandos se ejecutan desde la raíz del repositorio.

### 1. Entorno ●

Requiere **Python 3.12**. Las versiones exactas de todas las librerías están fijadas en `uv.lock`; `requirements.txt` se genera desde ese archivo. Con uv o con pip se instala lo mismo, en Windows, macOS y Linux. Quien parte del ZIP de la entrega solo tiene que
descomprimirlo: es el mismo contenido que el repositorio, sin el historial de git.

```bash
git clone https://github.com/albertxestrada/ProyectoAprendizajeSupervisado.git
cd ProyectoAprendizajeSupervisado
```

**Con uv.** Si falta Python 3.12, uv lo descarga.

```bash
uv sync                            # crea .venv/ con las versiones de uv.lock
```

Después, cada comando de esta guía se lanza con `uv run` delante, por ejemplo `uv run python -m unittest discover -s tests -v`. También se puede activar `.venv` como en pip.

**Con pip.** Python 3.12 tiene que estar instalado.

```bash
python3.12 -m venv .venv           # Windows: py -3.12 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Con el entorno activado, los comandos de esta guía se escriben tal cual. En VS Code, el kernel de los cuadernos es el intérprete de `.venv`.

Tres librerías tienen un techo de versión: todo el proyecto se ejecutó con las versiones de `uv.lock`, y la versión siguiente no se probó o cambia el comportamiento. El motivo está comentado en `pyproject.toml`:

| Librería | Techo | Qué falla con la versión siguiente |
|---|---|---|
| pandas | `<3` | pandas 3 guarda el texto con otro tipo; el código que compara con `object` deja el clima como texto, sin error |
| scikit-learn | `<1.8` | 1.8 cambia la API de `LogisticRegression`; los cuadernos 04 y 05 se ejecutaron con 1.7.2 y no se repitieron con 1.8 |
| NumPy | `<2.5` | junto a pandas 2.3 lanza un aviso sobre `timedelta` que pasará a ser error |

**Añadir o cambiar una dependencia.** Se edita `pyproject.toml`, nunca `requirements.txt` a mano, y después se regeneran los otros dos archivos:

```bash
uv lock
uv export --locked --format requirements-txt --no-hashes -o requirements.txt
```

Los tres archivos van en el mismo commit. Quien no tenga uv puede instalarlo solo para esto con `pip install uv`.

### 2. Datos ●

Los datos crudos no van en git ni en el ZIP de entrega: pesan unos 6,5 GB. Todo pasa por un solo punto de entrada, `python -m src.data`.

**Desde la publicación (la vía corta).** Baja los crudos de la publicación `datos-vN` del repositorio, comprueba cada archivo contra `data/manifest.csv` y deja una copia del manifiesto a su lado. Si todo cuadra, borra lo demás que haya en `raw/bts`, `raw/open_meteo` y `raw/iem`: ahí solo quedan los archivos de la versión. Mientras convivan las dos versiones de los datos (ver «La descarga anterior», abajo), conviene bajarla a una carpeta aparte:

```bash
python -m src.data mount --destino data/_publicacion    # los crudos, a data/_publicacion/raw
python -m src.data check --raiz data/_publicacion       # que estén los 64 y cuadren con el manifiesto
```

Cuando el equipo dé por buena la versión nueva y se borre la anterior, `data/` vuelve a ser el destino por defecto: `python -m src.data mount` y `python -m src.data check`, sin más.

La publicación vigente es [`datos-v2`](https://github.com/albertxestrada/ProyectoAprendizajeSupervisado/releases/tag/datos-v2), del 29-nov-2026: los 64 crudos, de feb-2024 a ene-2026. Los 23 meses de BTS hasta dic-2025 son copia verificada de [`datos-v1`](https://github.com/albertxestrada/ProyectoAprendizajeSupervisado/releases/tag/datos-v1), la primera publicación (63 crudos, 28-nov-2026, manifiesto del commit `e6a3ee2`). Ver [B8](docs/PLAN.md#b8--datos-compartidos).

**Desde las fuentes.** Baja cada archivo de BTS, Open-Meteo e IEM a una carpeta de trabajo y anota en su manifiesto de dónde salió, con qué parámetros y su huella SHA-256. Si algo falla, basta con repetir el mismo comando: lo que ya está no se vuelve a bajar.

```bash
python -m src.data capture --version datos-v2          # las tres fuentes, a data/_staging
python -m src.data capture iem --version datos-v2      # o una sola: bts, open_meteo, iem
python -m src.data check --raiz data/_staging
```

Qué deja, 64 archivos:

```text
data/_staging/manifest.csv                           origen, parámetros, tamaño y SHA-256 de cada archivo
data/_staging/raw/bts/on_time_AAAA_MM.csv            uno por mes, de feb-2024 a ene-2026
data/_staging/raw/open_meteo/open_meteo_<IATA>_2024-02_2026-01.csv    uno por hub
data/_staging/raw/iem/iem_<IATA>_2024-02_2026-01.csv                  uno por hub
```

Cambiar la captura (fuentes, periodo, hubs o parámetros) implica una versión nueva, `datos-v3`, en otra carpeta: `capture` se niega a mezclar versiones.

**En código.** `src/data/load.py` es la única vía de carga y lee ese formato:

```python
from pathlib import Path
from src.data.load import load_bts, load_open_meteo, load_iem

vuelos = load_bts(months=[2], raiz=Path("data/_publicacion"))    # los dos febreros; sin raiz, lee data/
```

`load_bts` devuelve solo las salidas desde los 20 hubs de `config.CORE_HUBS` ([D5](docs/DECISIONES.md#d5--los-vuelos-se-cargan-solo-si-salen-de-un-hub)); con `hubs=None`, todos los orígenes. Los 24 meses juntos no caben en 8 GB de memoria ni con el filtro, así que conviene cargar por meses con `months=`.

`load_open_meteo` devuelve `timestamp_utc`, `airport` y las variables `_previous_day1` sin unidad; `load_iem`, `time`, `station` (IATA) y `station_icao`, con «M» como NA y la traza «T» como 0,0001. `load_bts(drop_leakage=True)` deja solo la lista blanca y la comprueba con `validate_features()`.

**La descarga y la carga anteriores se retiraron.** `data/raw/download_data.py` y `src/data_loading.py` leían y escribían el formato de antes (`wind_250hPa_2024.csv`, `asos_metar_2024.csv`) y pedían el viento del mismo día. Ahora todo pasa por `python -m src.data`. `mount` deja en las carpetas de `data/raw` solo los archivos de la versión: reemplaza los meses de BTS que no cuadren con el manifiesto y borra los CSV del formato anterior.

**Los datos preparados (congelación, [P14](docs/PLAN.md#p14--calidad-y-congelación-de-datos)).** De los crudos a las tablas con las que se entrenan los modelos. Tampoco van en git: están publicados como capa `curated` de `datos-v2`, y se bajan y verifican contra el manifiesto igual que los crudos:

```bash
python -m src.data mount curated    # los 24 Parquet, a data/processed/splits/ (397 MB)
```

Para regenerarlos desde los crudos, en vez de bajarlos:

1. Entorno con las versiones de `uv.lock` (arriba) y los crudos de `datos-v2` montados en `data/`: `python -m src.data mount` y `python -m src.data check`. Si están en otra carpeta, se añade `--raiz <carpeta>` en el paso 2.
2. Congelar, unos 15 minutos; va mes a mes para caber en 8 GB:

   ```bash
   python -m src.freeze
   ```

   Imprime una línea por mes con su decisión. Con `datos-v2` deben salir 22 ACEPTAR, 2 NOTIFICAR y ninguna CUARENTENA ([H18](docs/DECISIONES.md#h18--la-congelación-de-datos-v2-24-lotes-ninguno-en-cuarentena)). Si un mes queda en CUARENTENA no se escribe, y el comando termina con código 1.
3. Comprobar que salió lo mismo. La ejecución reescribe `results/run_manifest.json`, que está en git:

   ```bash
   git diff results/run_manifest.json
   ```

   Si solo cambian las fechas, el commit y `git_cambios_sin_confirmar`, los datos son idénticos. Si cambia algún `sha256` pero no las filas, lo más probable es otra versión de pyarrow: hay que instalar el entorno desde `uv.lock`.

**Publicar una congelación nueva** (por ejemplo, con `datos-v3`): con todo confirmado en git, `python -m src.freeze`; después `python -m src.data curate`, que añade los Parquet a `data/manifest.csv` como capa `curated` y lista los nombres de asset, y se suben a la publicación con `gh release upload`. `curate` se niega si la congelación se hizo con cambios sin confirmar.

Qué deja:

```text
data/processed/splits/desarrollo_AAAA-MM.parquet  12 meses, feb-2024 a ene-2025: los cuatro cortes y el entrenamiento final
data/processed/splits/test_AAAA-MM.parquet        12 meses, feb-2025 a ene-2026: no se mira hasta la evaluación final (D13)
data/processed/quarantine.parquet               vuelos retirados (sin hora UTC, sin etiqueta válida), con clave y motivo (D22)
results/quality_report.md                      decisión por mes y las ocho dimensiones de calidad
results/tables/p14_scorecard.csv               cada regla, mes a mes
results/decision_log.csv                       cuántas filas quita cada paso y por qué
results/run_manifest.json                      commit, versión de datos, parámetros, entorno y SHA-256 de entradas y salidas
```

Cada archivo lleva la clave de negocio (`config.FLIGHT_KEY`, con `OriginAirportID`), las etiquetas y las variables de X. Las etiquetas no tienen vacíos: los vuelos sin etiqueta válida están en la cuarentena, así que los datos se pueden pasar a `fit()` sin filtrar. **El año de desarrollo no es un entrenamiento:** contiene los meses de validación y los días de pausa de los cuatro cortes ([D13](docs/DECISIONES.md#d13--partición-cuatro-cortes-que-crecen-y-un-año-de-test)). Se lee así:

```python
from src.dataset import load_fold, load_frozen
from src.preprocessing import cv_splits
from src.pipeline import build_pipeline

train, val = load_fold("corte_2")                  # entrena feb → 28-jun-2024, valida julio; sin los dos días de pausa
dev = load_frozen("desarrollo")                    # el año entero, para búsquedas con cv=
cv = cv_splits(dev["FlightDate"])                  # los cuatro cortes como índices
train, test = load_fold("final", abrir_test=True)  # solo para la evaluación final, una vez
```

`load_fold` lee solo los meses que necesita el corte (el 1, feb–abr), y `columns=[...]` limita las columnas. Si falta un mes, las dos funciones fallan en vez de cambiar los cortes en silencio. El preprocesado es `build_pipeline(modelo)`, que se ajusta solo con el entrenamiento de cada corte ([D14](docs/DECISIONES.md#d14--preprocesado-cinco-ramas-ajustadas-solo-con-train)).

### 3. Pruebas ●

```bash
python -m unittest discover -s tests -p 'test_*.py'    # 392 pruebas, unos 20 segundos
```

Ninguna necesita datos reales ni red: usan datos escritos a mano. Están en `tests/` (preprocesamiento, clasificación, I2 e I3), `tests/data/` (captura y montaje de datos) y `tests/regression/` (regresión e I1).

### 4 a 7. Cuadernos, en orden

Todos están ejecutados de principio a fin, con sus salidas. Las figuras se ven dentro de cada cuaderno: `results/figures/` no se versiona.

| Paso | Cuaderno | Qué hace | Lee | Deja | Responsable |
|---|---|---|---|---|---|
| — | `01_eda_bts` | Exploración de vuelos guiada por preguntas (feb-2024 a ene-2025) | `data/raw/bts/` | hallazgos H11–H16 | Camilo |
| — | `02_eda_weather` | Exploración del clima y su cobertura (año de desarrollo) | `data/raw/open_meteo/`, `data/raw/iem/`, `splits/` | hallazgos H21–H26 | Emilio |
| 4 | `03_preprocessing` | Recorre la cadena con un mes de ejemplo, comprueba que coincide con el Parquet congelado, calidad, partición y preprocesador | `data/raw/`, `splits/` | `models/preprocessor.joblib`, `results/feature_manifest.json` | Camilo, con Emilio |
| 5 | `04_classification` | Baselines, modelos, búsqueda (C3), calibración, causas y probabilidades fuera de pliegue (C7) | `splits/` | `results/candidates/c3_*`, `oof_probs.parquet`, tablas `c*_` | Alberto |
| 6 | `05_regression` | Retraso de llegada (`ArrDelay`): baselines, candidatos, tramos y residuos (R1–R4) | `splits/` | tablas `r*_`, modelo provisional en `models/regression/` | Dylan |
| 6 | `06_hierarchical_pipeline` | El regresor con y sin las probabilidades del clasificador (I1, D37); solo lectura | `oof_probs.parquet`, tablas `i1_*` | la decisión de D37 | Dylan |
| 7 | `07_test_final` | Recarga los modelos finales y abre el test **una sola vez** (I2) | `results/seleccion.json`, `models/`, `test_*.parquet` | `results/test_final.json` (bloqueo), tablas `i2_test_*`, `test_predictions.parquet` | Emilio |
| 7 | `08_error_analysis` | Errores del test por grupos: tamaño FAA, mes, estación, aerolínea, hora; diez peores errores (I3) | `test_predictions.parquet` | tablas `i3_*` | Emilio |

Para abrirlos, con el entorno activado:

```bash
jupyter notebook notebooks/
```

Para ejecutarlos de principio a fin sin abrirlos, que es como debería poder reproducirlos el profesor:

```bash
for nb in notebooks/0*.ipynb; do
    jupyter nbconvert --to notebook --execute --inplace "$nb"
done
```

### 8. Modelo final y test

Los modelos finales se entrenan desde la terminal con los 12 meses de desarrollo, según lo elegido en validación (`results/eleccion.json`: LightGBM de C3 y regresor LightGBM L2 con `P(retraso)`, D37). Necesita los Parquet montados y `data/processed/oof_probs.parquet` (C7); tarda unos 11 minutos:

```bash
python -m src.train     # escribe models/*/final_*.joblib y results/seleccion.json
```

`seleccion.json` guarda el commit, el SHA-256 de los datos y de los modelos y una predicción de control. El cuaderno 07 la vuelve a calcular al recargar los modelos y no abre el test si no coincide. El test ya se abrió (4-dic-2026): `results/test_final.json` lo bloquea, así que volver a ejecutar el 07 solo muestra los resultados guardados. Si falta `data/processed/test_predictions.parquet`, que lee el 08, el 07 lo regenera mes a mes con esos mismos modelos y comprueba que las métricas coinciden con las de `test_final.json`: no es una segunda evaluación. Los modelos de esa evaluación se bajan de [`modelos-v1`](https://github.com/albertxestrada/ProyectoAprendizajeSupervisado/releases/tag/modelos-v1) (ver «Qué queda fuera de git»), sin reentrenar.

### Qué queda fuera de git

```text
data/raw/              crudos; se montan o se descargan (paso 2)
data/_staging/         captura desde las fuentes, antes de publicarla (paso 2)
data/_publicacion/     la publicación montada aparte mientras convivan las dos versiones (paso 2)
data/processed/        Parquet congelados (se montan con mount curated), oof_probs.parquet (C7) y test_predictions.parquet (lo regenera el 07)
models/**/*.joblib     modelos entrenados; los finales se bajan de modelos-v1 (abajo) o se regeneran con python -m src.train (paso 8)
results/figures/       figuras; se ven dentro de los cuadernos
```

**El OOF y los modelos finales** están publicados en [`modelos-v1`](https://github.com/albertxestrada/ProyectoAprendizajeSupervisado/releases/tag/modelos-v1): `oof_probs.parquet` (145 MB) y los dos modelos con los que se abrió el test. Con ellos, el 06 se ejecuta completo, y el 07 recarga los modelos sin reentrenar y regenera las predicciones del test que usa el 08. Los dos comprueban el SHA-256: el 06 rechaza otro OOF, y el 07, un modelo que no sea el de `seleccion.json`. Se bajan desde la raíz del repositorio:

```bash
URL=https://github.com/albertxestrada/ProyectoAprendizajeSupervisado/releases/download/modelos-v1
curl -L -o models/classification/final_classifier.joblib $URL/final_classifier.joblib
curl -L -o models/regression/final_regressor.joblib     $URL/final_regressor.joblib
curl -L -o data/processed/oof_probs.parquet             $URL/oof_probs.parquet
```

Sin la publicación, el OOF se regenera con el cuaderno 04 y los modelos con `python -m src.train`. Los metadatos del OOF están en `data/processed/oof_probs.meta.json`, que sí va en git.

---

## Estructura del repositorio

```text
ProyectoAprendizajeSupervisado/
├── README.md                 este archivo
├── config.py                 rutas, semilla, fechas, clases, aeropuertos
├── .python-version           3.12
├── pyproject.toml            dependencias; único archivo que se edita a mano
├── uv.lock                   versiones exactas, para uv
├── requirements.txt          las mismas versiones, para pip; se genera desde uv.lock
├── data/
│   ├── data_contract.md      fuentes y hashes
│   ├── raw/
│   │   ├── bts/  iem/  open_meteo/
│   └── processed/
│       └── splits/
├── auditorias/               informes sobre los datos reales (H6–H9): python -m auditorias.audit_pX
├── notebooks/                01 a 08, ejecutados (ver la tabla del paso 4)
├── scripts/                  confirmaciones de regresión e I1 sobre desarrollo completo (Dylan)
├── src/
│   ├── data/                 python -m src.data: capturar, montar, comprobar y cargar
│   │   ├── capture.py        de las fuentes a data/_staging, con manifiesto
│   │   ├── mount.py          de la publicación datos-vN a data/
│   │   ├── checks.py         que estén todos y cuadren con el manifiesto
│   │   ├── load.py           cargadores de las tres fuentes y validate_features
│   │   ├── reference.py      tabla de aeropuertos (data/reference/airports.csv, B3)
│   │   └── manifest.py  sources.py  transfer.py
│   ├── dataset.py            cadena P4–P10 para un mes
│   ├── quality.py            P14: scorecard e informe de calidad
│   ├── freeze.py             P14: python -m src.freeze congela los Parquet
│   ├── pipeline.py           P13: ColumnTransformer y Pipeline ajustados solo con train
│   ├── preprocessing.py      UTC, etiquetas, cruce con clima, partición
│   ├── feature_engineering.py
│   ├── evaluation.py         métricas de clasificación v2 (AUC-PR, calibración, causa); regresión y comparación, plantillas
│   ├── oof.py                C7: ventanas y probabilidades fuera de pliegue (D21)
│   ├── regression/           regresión: baselines, modelos, métricas, I1 (hierarchical.py) y diagnóstico
│   ├── train.py              I2: python -m src.train entrena los modelos finales
│   ├── error_analysis.py     I3: métricas por grupo sobre el test
│   └── utils.py              semilla, temporizador, sha256
├── models/
│   ├── classification/
│   └── regression/
├── results/
│   ├── experiment_log.md
│   ├── figures/
│   └── tables/
├── tests/                    392 pruebas con datos a mano
│   ├── data/                 src/data, sin red
│   ├── regression/           src/regression
│   └── test_*.py             preprocesamiento (p*), clasificación (c*), I2 e I3
└── docs/                     plan, decisiones y entendimiento del negocio
    ├── PLAN.md               plan de acción
    └── DECISIONES.md         decisiones tomadas y hallazgos de los datos
```

La estructura objetivo, con cada archivo nuevo marcado con su tarea y su responsable, está en [PLAN.md · Estructura de carpetas](docs/PLAN.md#8-estructura-de-carpetas).

---

## Datos

| Fuente | Tipo | Qué aporta |
|---|---|---|
| [BTS On-Time Performance](https://www.transtats.bts.gov/) | Primaria | Horarios programados y reales, aeropuertos, aerolínea, causas de demora |
| [Open-Meteo Previous Runs](https://open-meteo.com/) | Secundaria | 17 variables de superficie del pronóstico emitido la víspera (sin fuga). El viento a 250 hPa ya no se captura: solo existe del mismo día y es fuga ([D16](docs/DECISIONES.md#d16--fuera-el-viento-a-250-hpa-cierra-lo-abierto-en-d4)) |
| [IEM ASOS/METAR](https://mesonet.agron.iastate.edu/) | Secundaria | Los 28 campos del METAR en el aeropuerto: temperatura, viento, presión, nubes por capa, visibilidad, fenómenos, precipitación y hielo |

- **Periodo:** febrero de 2024 a enero de 2026.
- **Aeropuertos:** hoy, los 20 hubs de `config.CORE_HUBS`. Si se amplía a todos es una [decisión abierta](docs/PLAN.md#10-decisiones-abiertas).
- **Recuento de filas:** en crudo, unos 14,1 millones de vuelos (todo EE. UU.), 351.000 horas de pronóstico (17.544 por hub) y 407.000 reportes METAR. Tras el filtrado: 3.496.665 vuelos en el entrenamiento final (feb-2024 a 29-ene-2025) y 3.465.225 en el test (feb-2025 a ene-2026), con 115 variables.
- **Huecos conocidos en crudo:** conviene leerlos antes del análisis exploratorio. Están en [DECISIONES.md · Hallazgos](docs/DECISIONES.md#hallazgos): la lluvia que falta diez meses de 2024, la «M» de IEM que significa «no ocurrió» y la presión incompleta.

El flujo completo de preprocesamiento, paso a paso, está en [PLAN.md · Flujos](docs/PLAN.md#6-flujos).

---

## Tareas predictivas

### Clasificación: ¿se retrasa y por qué causa?

*¿El vuelo llegará con 15 minutos o más de retraso, y por qué causa?* (`ArrDelay ≥ 15`; [PLAN_v2 §9](docs/PLAN_v2.md), D18)

El clasificador es multiclase sobre los vuelos operados. De sus probabilidades sale la binaria `P(retraso) = 1 − P(OnTime)`.

| Clase | Descripción |
|---|---|
| `OnTime` | Sin retraso significativo (menos de 15 min) |
| `Delay_Carrier` | Retraso atribuible a la aerolínea (incluye `Delay_Security`, fusionada por ser el 0,2 % de los retrasos; D18) |
| `Delay_LateAircraft` | Avión tardío por rotación |
| `Delay_NAS` | Tráfico aéreo o sistema nacional |
| `Delay_Weather` | Condiciones meteorológicas |

Los vuelos cancelados y desviados quedan fuera de la población (se cuentan aparte). `config.CLASSIFICATION_LABELS` y los Parquet congelados tienen las 5 clases.

- **Métrica principal:** AUC-PR de la binaria, con log-loss como desempate. Se reportan también ROC-AUC, Brier, diagrama de fiabilidad y puntos de operación (precisión 50, 60 y 70 %). Por causa: AUC-PR uno contra el resto y su media macro. F1 y accuracy no son criterio (exigen un umbral fijo).
- **Validación:** cuatro cortes temporales que crecen desde feb-2024 (D13), media y desviación entre cortes. El test no se abre hasta la evaluación final.
- **Sin remuestreo:** no se usan SMOTE ni `is_unbalance`; la clase rara se mide con AUC-PR y se calibra.
- **Probabilidades para el regresor:** estrictamente fuera de pliegue y cronológicas, de abril de 2024 a enero de 2025 (`src/oof.py`, D21), en `data/processed/oof_probs.parquet`, unidas por `FLIGHT_KEY`.
- **Modelos:** prior y regla `recent_delay_median >= 15` (referencias), regresión logística, árbol, Random Forest y LightGBM, con búsqueda de hiperparámetros sobre los cuatro cortes y comparación de los dos mejores corte a corte. Diagnóstico de capacidad con una curva de aprendizaje.
- **Resultado en validación** (media de los cuatro cortes): AUC-PR 0,401 con LightGBM afinado, frente a 0,217 del prior y 0,375 de la logística. Detalle en [`results/experiment_log.md`](results/experiment_log.md).

### Regresión: retraso de llegada

*¿Cuántos minutos antes o después de la hora programada llegará el vuelo?*

La variable objetivo es `ArrDelay`: la diferencia, en minutos y con signo, entre la hora real y la hora programada de llegada. Un valor positivo representa retraso y uno negativo, llegada anticipada. Esta predicción informa al pasajero de cuánto podría adelantarse o retrasarse su llegada; no estima el tiempo que el avión pasa en el aire.

- **Evaluación:** RMSE como métrica principal, frente a predecir la media de train (`train_mean`); MedAE como secundaria, frente a predecir cero.
- **Modelos:** cuatro baselines constantes, Ridge, Lasso, Random Forest y LightGBM con varias pérdidas (R1–R4).
- **Elección ([D37](docs/DECISIONES.md#d37--la-regresión-principal-se-elige-por-rmse-frente-a-la-media)):** LightGBM con pérdida cuadrática (L2), con `P(retraso)` del clasificador como variable (`binary_only`, I1). En validación, RMSE 51,7 ± 10,7 min frente a 53,9 de `train_mean`. LightGBM L1 queda como lectura del vuelo típico (MedAE).

### Resultado en el test (una sola vez, 4-dic-2026)

| Tarea | Modelo final | Referencia |
|---|---|---|
| Clasificación: AUC-PR | 0,472 | 0,240 (prior) |
| Clasificación: ROC-AUC | 0,717 | 0,500 |
| Regresión: RMSE | 54,9 min | 57,5 (`train_mean`) |
| Regresión: MedAE | 16,3 min | 15,0 (cero) |

Lectura en `07_test_final.ipynb`; errores por grupos en `08_error_analysis.ipynb`.

---

## Diseño experimental

### Partición temporal

```mermaid
%%{init: {'theme':'neutral'}}%%
gantt
    title Partición cronológica (D13)
    dateFormat YYYY-MM-DD
    axisFormat %b %y
    section Corte 1
    Entrena :c1t, 2024-02-01, 2024-03-29
    Valida  :active, c1v, 2024-04-01, 2024-04-30
    section Corte 2
    Entrena :c2t, 2024-02-01, 2024-06-28
    Valida  :active, c2v, 2024-07-01, 2024-07-31
    section Corte 3
    Entrena :c3t, 2024-02-01, 2024-09-28
    Valida  :active, c3v, 2024-10-01, 2024-10-31
    section Corte 4
    Entrena :c4t, 2024-02-01, 2024-12-29
    Valida  :active, c4v, 2025-01-01, 2025-01-31
    section Final
    Entrena con los doce meses :ft, 2024-02-01, 2025-01-29
    Test, una sola vez :crit, te, 2025-02-01, 2026-01-31
```

- La partición es estrictamente cronológica: cada corte aprende con el pasado y valida el mes siguiente, tras dos días de pausa ([D26](docs/DECISIONES.md#d26--dos-días-de-pausa-entre-entrenamiento-y-evaluación)).
- Los cuatro meses de validación cubren las cuatro estaciones; el test es un año completo y se usó **una sola vez**, al final, en `07_test_final`.
- Cada modelo se resume con una sola cifra: la media de los cuatro cortes ± la desviación entre cortes (D37).
- Fechas en `config.py`; `src.preprocessing.temporal_folds()` las deriva y `cv_splits()` las da a scikit-learn. Filas y prevalencia de cada corte: `python -m auditorias.audit_p12`.

---

## Convenciones del equipo

### Git

- `main` siempre funciona; el trabajo va en ramas `feature/<descripción>`.
- Se fusiona a `main` por pull request con al menos una revisión.
- El orden de fusión de las ramas abiertas está en [PLAN.md · Flujos](docs/PLAN.md#6-flujos).
- Commits descriptivos en español, con prefijo:

| Prefijo | Uso |
|---|---|
| `feat:` | Nueva funcionalidad |
| `fix:` | Corrección de un error |
| `data:` | Cambios en datos o en el preprocesamiento |
| `model:` | Cambios en modelado |
| `docs:` | Documentación |
| `exp:` | Experimento o prueba |

### Código

- La lógica reutilizable vive en `src/`; los cuadernos la llaman, no la copian.
- Las constantes se importan de `config.py`, nunca se escriben a mano en un cuaderno.
- Docstrings en todas las funciones públicas.
- Los cuadernos se suben ejecutados de principio a fin, con sus salidas.
- Cada experimento deja una fila en `results/experiment_log.md`.

---

## Licencia

Proyecto académico. Datos públicos del BTS, Open-Meteo (CC BY 4.0) e IEM.
