# Pendientes para la entrega final (4-dic-2026)

Fuente de los requisitos: el enunciado del proyecto, §4 a §6. Cada quien toma
los puntos de su área.

**Prioridad:**
- **Invalida:** tal cual, falsea algo o hace fallar un criterio.
- **Debilita:** resta puntos.
- **Cosmético:** solo afecta a la presentación.

**Criterios de la rúbrica:**

| Sigla | Criterio | Peso |
|---|---|---|
| Al | Alineamiento | 8 % |
| Da | Datos | 9 % |
| So | Soluciones | 9 % |
| DE | Diseño experimental | 9 % |
| Re | Reproducibilidad | 5 % |
| Me | Memoria y entrega técnica | 5 % |
| Df | Defensa | 5 % |

## Calendario

| Cuándo | Qué |
|---|---|
| Sáb 5-dic | Memoria (16 páginas de contenido, 20 en total) y cuadernos ejecutados |
| Dom 6-dic, antes de las 20:00 | ZIP, diapositivas y comprobación final |
| Dom 6-dic, antes de las 23:59 | Entrega en ALUD de los **tres** componentes: memoria en PDF, ZIP y soporte de la defensa (10 diapositivas como máximo, con portada y cierre). Si falta uno, la entrega es un 0/10 (§6) |
| 10 y 15-dic | Defensas: 10 minutos y hablan todos |

## Empaquetado

| Qué falta | Dónde | Rúbrica | Cómo se comprueba | Prioridad |
|---|---|---|---|---|
| La regresión y I1 no están en `main` | `dylan_branch`; `main` = `061949f` | Re, Me | `git log main` incluye D37 | Invalida |
| El soporte de la defensa no está en el plan | `docs/ESTADO.md:132` (E2) | Df | Un PDF de 10 diapositivas como máximo, en la entrega | Invalida |
| Construir el ZIP desde git, no comprimiendo la carpeta: así no entran 6,1 GB de crudos, los entornos `.venv*` ni las cachés | — | Me | `git archive --format=zip -o ../entrega.zip HEAD`, y `unzip -l ../entrega.zip \| grep -E 'venv\|cache\|data/raw'` no devuelve nada. Pesa unos 2 MB | Invalida |
| El ZIP debe llevar «los datos» (§4). Decidir si entran los Parquet congelados (412 MB) o si basta con `datos-v2`, que es pública, dicho en el README. Comprobar el tamaño máximo de ALUD | README, `data/` | Da, Re | El README dice cómo obtener cada dato y el peso cuadra con ALUD | Debilita |
| El OOF (145 MB, SHA-256 `2e33b0aa…`) no está publicado. Sin él, I1 solo se reproduce volviendo a correr entero el cuaderno 04 | `data/processed/oof_probs.parquet` | Re | Es un *asset* de `datos-v2` o va en el ZIP, con su SHA-256 | Debilita |
| Las figuras de `results/figures/` están ignoradas y son del 2-dic | `.gitignore` | Me | El README dice que las figuras están dentro de los cuadernos | Cosmético |

## Documentos comunes

| Qué falta | Dónde | Rúbrica | Cómo se comprueba | Prioridad |
|---|---|---|---|---|
| README desfasado: el estado de los cuadernos (03, 05 y 06 «no existen»), las pruebas, las clases, los días de pausa, la regla de regresión, el OOF y las figuras (detalle debajo) | `README.md` | Me, Re | Un clon limpio sigue el README sin tropezar | Invalida |
| Memoria: faltan secciones que pide el §4, entre ellas la propuesta de uso (I5), el ciclo de vida (I6), las limitaciones y riesgos, la reproducibilidad y las conclusiones | `docs/ESTADO.md:123-124` | Al, Me | Índice contra la lista del §4; 16 páginas o menos | Debilita |
| Presentar la **causa** como clasificación principal y la binaria como lectura operativa: el §1 no admite discretizar sin una decisión real | `docs/ENTENDIMIENTO_NEGOCIO.md:55` | Al | La memoria lo dice en el problema y en la defensa | Debilita |
| Una sola cifra por modelo: media de los cortes ± desviación poblacional (D37) | Memoria | DE | No aparecen dos cifras del mismo modelo sin explicar | Debilita |
| `ESTADO.md`: hallazgos ya resueltos que siguen como abiertos (`:144`, `:154`, `:156`, `:157`), «cuadernos sin salidas» (`:125`) y «367 pruebas» (`:17`; hoy son 383) | `docs/ESTADO.md` | Me | Actualizarlo o dejarlo fuera del ZIP | Cosmético |
| Siete documentos compiten (`PLAN`, `PLAN_v2`, `PLAN_REGRESION`, `FASE1`, `AUDITORIA`, `ESTADO`, `DECISIONES`). El §4 excluye duplicados y archivos intermedios | `docs/` | Me | Lista acordada de lo que entra en el ZIP | Cosmético |
| Uso de IA: no hay que declararlo. Pero el §6 penaliza el contenido que el equipo no sepa explicar | — | Df | Cada quien explica su pieza sin leer | Debilita |

**Detalle del README:**
- `:57-80` y `:243-251`: tabla de estado. Además, 05 aparece como «tiempo en el aire» y 07 no existe.
- `:237-239`: pruebas. El comando correcto es `python -m unittest discover -s tests -p 'test_*.py'` (383 pruebas).
- `:375`: 6 clases. `:382`: el cuaderno 04 se probó «con muestra».
- `:406-422`: un día de pausa; son dos, con el final el 29-ene.
- `:390-391`: falta D37.
- `:130` y `:276`: datos y modelos.
- `:111-117`: el techo de scikit-learn se justifica con `multi_class`, que ya no se usa.

## Datos y preprocesamiento

| Qué falta | Dónde | Rúbrica | Cómo se comprueba | Prioridad |
|---|---|---|---|---|
| Un día de pausa y entrenamiento final hasta el 30-ene, frente a `config.py:41-42` (2 días, hasta el 29-ene) | `docs/DECISIONES.md:160` (D13), `docs/ESTADO.md:82`, `docs/PLAN.md:802`, `results/experiment_log.md:433` | DE, Me | `grep -rn 'un día de pausa' docs README.md` solo da texto histórico marcado | Debilita |
| Se dice que la FAA clasifica por embarques, pero `faa_size` se calcula con salidas de BTS | `docs/ENTENDIMIENTO_NEGOCIO.md:128` frente a `src/data/reference.py:15-17` | Da | La memoria lo llama «sustituto por salidas» | Debilita |
| 109 variables; las vigentes son 115 | `docs/FASE1_PREPROCESAMIENTO.md:44`, `:365` | Me | Decir 115, o marcarlo como histórico | Cosmético |
| Una ruta `C:\Users\…` en la salida del cuaderno 03 | `notebooks/03_preprocessing.ipynb` | Me | `grep -c 'Users' notebooks/03_preprocessing.ipynb` da 0 | Cosmético |

## Clasificación

| Qué falta | Dónde | Rúbrica | Cómo se comprueba | Prioridad |
|---|---|---|---|---|
| Sin clasificador final guardado ni test evaluado | `models/classification/` vacío; 04 con `RUN_FINAL = False` | So, DE | Métricas de test en el 04, una sola vez, o la decisión de no abrirlo declarada en la memoria | Debilita |
| Falta elegir el punto de operación por costes (C5). Es lo que convierte la binaria en una decisión operativa real | `docs/ESTADO.md:94` | Al, So | Umbral elegido con su matriz de confusión y su razón | Debilita |
| OOF generado con `uncommitted_changes=true` | `results/experiment_log.md:273` | Re | Declarado en la memoria como límite de trazabilidad | Cosmético |

## Regresión e I1

Hecho el 4-dic:
- D37 aceptada: L2 es la regresión principal y `binary_only` la variante de I1;
- L2 confirmado en los cuatro cortes: 51,7 ± 10,7 min de RMSE frente a 53,9 de `train_mean`;
- cuaderno 05 en solo lectura, ejecutado de principio a fin;
- el cuaderno 06 se ejecuta sin el OOF;
- rutas portables y duplicados retirados.

| Qué falta | Dónde | Rúbrica | Cómo se comprueba | Prioridad |
|---|---|---|---|---|
| Ejecutar el 06 de principio a fin con el OOF | `notebooks/06_hierarchical_pipeline.ipynb` | Me | Contadores en orden y la validación C7 con salida | Debilita |
| La interpretación (I4) no se repitió con el contrato actual; `ESTADO.md:122` cita tablas `i4_*` que no existen | `docs/ESTADO.md:122` | So, Df | Importancias del L2 guardado, o límite declarado | Debilita |
| El test del regresor depende de I2: hace falta el clasificador final para `binary_only` | I2, `docs/ESTADO.md:120` | So, DE | Igual que el test de clasificación | Debilita |
