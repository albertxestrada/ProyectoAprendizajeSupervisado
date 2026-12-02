# Entendimiento del negocio y del dominio · Aviación comercial EE. UU.

Base de conocimiento de dominio que sustenta el diseño de datos, el preprocesamiento, las métricas, la equidad y el ciclo de vida del proyecto **Anticipando el caos aéreo** (MUCSI · 520291 Aprendizaje Automático).  
Consolida la investigación normativa, técnica y empírica del proyecto de referencia `entendimiento-aviacion` (`dominio/01–09` y `decisiones.md`), distinguiendo explícitamente **hechos con fuente oficial**, **inferencias razonadas** y **supuestos o huecos sin fuente** (imprescindibles para defender la memoria `E1` y la exposición `E2`).

> **Documentos complementarios:** decisiones cerradas del proyecto en [DECISIONES.md](DECISIONES.md); auditoría de brechas en [AUDITORIA_BASE_Y_PREPROCESAMIENTO.md](AUDITORIA_BASE_Y_PREPROCESAMIENTO.md); plan de ejecución en [PLAN_v2.md](PLAN_v2.md).

---

## 1. Cómo transcurre un vuelo y qué registran los datos

### 1.1 Secuencia física (OOOI) y división de responsabilidades

Un vuelo comercial doméstico en EE. UU. no registra autorizaciones ni decisiones internas (cierre de puerta o autorizaciones verbales de ATC), sino **cuatro eventos físicos (OOOI)** medidos en la puerta y en la pista (`ASPM` / `14 CFR 234.4(f)`):

| Hito | Evento físico | Quién controla esa fase | Fuente oficial |
|---|---|---|---|
| **Gate Out (OUT)** | El avión sale de la puerta (*pushback*). | Aerolínea / piloto / gerencia del aeropuerto (zona de no movimiento, *nonmovement area*). | `JO 7110.65 §3-7-2 NOTA 2`; `14 CFR 234.4(f)` |
| *(Entrada a pista)* | Paso de la rampa a pistas y calles de rodaje (*movement area*). | **ATC** (en aeropuertos con torre exige aprobación específica). | `FAA Pilot/Controller Glossary: MOVEMENT AREA` |
| **Wheels Off (OFF)** | Despegue (las ruedas dejan la pista). | **Torre de control** (dependencia terminal distinta del control de aproximación y del centro de ruta `ARTCC`). | `Glosario P/C: TOWER`; `JO 7110.65 §3-9-10 a` |
| **Wheels On (ON)** | Aterrizaje (las ruedas tocan pista). | **Torre de control**. | `JO 7110.65 §3-10-5 a` |
| **Gate In (IN)** | Llegada a la puerta o zona de embarque en destino. | Aerolínea / piloto / aeropuerto. | `JO 7110.65 §3-7-2 NOTA 2`; `14 CFR 234.4(f)` |

- **Tiempos derivados:** `TaxiOut = OFF − OUT`, `AirTime = ON − OFF`, `TaxiIn = IN − ON`, `ActualElapsedTime (Actual Block Time) = IN − OUT`.
- **Regresos a la puerta (*gate return*):** si el avión sale a las 10:00, vuelve a puerta y sale definitivamente a las 10:40, el `Gate Out` (`DepTime`) registra la **última** salida (10:40), mientras `FirstDepTime` (`14 CFR 234.4(a)(22)`) guarda la primera (10:00) y `TotalAddGTime` el tiempo fuera de puerta.
- **Implicación directa para el objetivo de regresión:** predecir `AirTime` solo cubre `ON − OFF` (explicado en ~97 % por `Distance`) y deja fuera todo lo que ocurre en puerta y rodaje, donde se originan la mayoría de retrasos. Por eso el objetivo de regresión del proyecto es **`ArrDelay` en minutos con signo** (`Actual Gate In − Scheduled Gate In`): informa al pasajero de su llegada real (incluyendo adelantos, que `ArrDelayMinutes` trunca a `0`).

### 1.2 Latencia de las fuentes operativas vs BTS (clave para Ciclo de Vida `I6`)

- **BTS On-Time Performance (ZIP mensual):** las aerolíneas presentan el formulario 234 mensualmente (`14 CFR 234.4(a)`), con fecha límite el día 15 del mes siguiente (`14 CFR 234.8(c)`), pero BTS publica los datos al público junto con el *Air Travel Consumer Report* (**ATCR**), que sale con **49–52 días reales de retraso** tras el fin de mes (medido en junio–agosto de 2026: 43, 52 y 49 días).
- **ASPM / OOOI (FAA):** tiene ingestión al día siguiente vía `TFMS`, pero con **acceso restringido** bajo credenciales de la FAA.
- **Implicación para el proyecto:** BTS sirve para entrenamiento histórico, validación retrospectiva y simulación fiel de lo que se sabría en `T_corte`, pero **en producción real (`I6`)** el retraso reciente de la aerolínea (`P6`) no podría leerse del ZIP de BTS (requeriría un *feed* operativo en tiempo real como estado de vuelos de aerolínea / FAA SWIM / OAG), y el reentrenamiento mensual debe respetar la latencia real (~2 meses) como separación operativa.

---

## 2. Reglas de BTS: retrasos, causas, cancelaciones, desvíos y matrícula

### 2.1 Retraso oficial y las 5 causas (`14 CFR 234.2` y `234.4(i)–(j)`)

- **Umbral oficial de retraso:** un vuelo se considera retrasado (*late flight*) si llega a la puerta **15 minutos o más** después de su hora publicada en el CRS (`ArrDelay >= 15`, indicador `ArrDel15 = 1`).
- **Cuándo se reportan causas (`14 CFR 234.4(j)`):** solo cuando `ArrDelay >= 15`, reportando cada componente causal de **5 minutos o más**. La asignación la hace la propia aerolínea (sin auditoría externa verificada). Si hay múltiples causas, BTS prorratea los minutos entre ellas.
- **Las 5 categorías y su significado real de negocio:**

| Columna BTS | Causa oficial | Qué incluye en realidad | Peso típico (ATCR ago-2026, % del total) |
|---|---|---|---|
| `LateAircraftDelay` | Late arriving aircraft | El avión llegó tarde de su vuelo anterior (propagación de retraso). | **10,16 %** (1.ª causa) |
| `NASDelay` | National Aviation System | Tráfico denso, control aéreo, operaciones aeroportuarias y **clima NO extremo**. | **7,45 %** |
| `CarrierDelay` | Air Carrier | Circunstancias bajo control de la aerolínea (tripulación, mantenimiento, limpieza, equipaje, repostaje). | **7,29 %** |
| `WeatherDelay` | Extreme Weather | **Solo clima extremo** que impide volar según normativa o criterio de la aerolínea (o deja el avión fuera de posición por clima extremo). | **1,06 %** |
| `SecurityDelay` | Security | Evacuación de terminal, fallo de equipos de filtrado, brecha de seguridad o colas > 29 min en control. | **0,05 %** (muy rara) |

> **Trampas críticas de negocio que explican los datos del EDA (`H13`, `H16`):**
> 1. **`WeatherDelay` es pequeña (~1 % del total, ~3,4 % de retrasados)** porque el clima ordinario (lluvia moderada, viento cruzado, baja visibilidad que reduce capacidad de pistas) BTS lo codifica dentro de **`NASDelay`**, no en `WeatherDelay`.
> 2. **Solapamiento `Weather` / `LateAircraft`:** si el vuelo previo se retrasó por tormenta o por tripulación, el vuelo siguiente se codifica como `LateAircraftDelay` (BTS reconoce que las aerolíneas no propagan la causa raíz al siguiente tramo).
> 3. **Por qué la clasificación no es una discretización trivial:** el umbral de 15 min es la definición regulatoria oficial del DOT/BTS, y la **causa** responde una pregunta distinta al *cuánto*: determina si el pasajero puede reclamar compromisos de atención a la aerolínea (§3).

### 2.2 Cancelados y desviados: por qué quedan fuera de entrenamiento pero dentro de `P6`/`P7`

- **Cancelado (`14 CFR 234.2`):** vuelo no operado que seguía listado en el CRS dentro de los **7 días naturales previos** a la salida (los retirados antes de 7 días son *discontinued* y no figuran en BTS). Códigos de causa (`CancellationCode`): `A` Carrier, `B` Extreme Weather, `C` NAS, `D` Security.
- **Desviado (`14 CFR 234.2`):** operado hacia un aeropuerto distinto del destino programado. `ArrDelay` y `ActualElapsedTime` son siempre **`NULL`** en BTS (si finalmente llega al destino programado, usa `DivArrDelay`).
- **Por qué `Cancelled` y `CancellationCode` son FUGA temporal (`D Cancelados`):**
  - BTS **no registra la hora en que se decidió la cancelación** (verificado en *Technical Reporting Directive #40*, campos A–AP, y en Seelhorst & Hansen, FAA NEXTOR II, 2014).
  - Una cancelación puede decidirse 1 día antes (preventiva por tormenta) o **incluso después de dejar la puerta** (los vuelos cancelados tras *pushback* registran `DepTime`, `TotalAddGTime` e incluso un `9` de *fly return* si despegaron y volvieron). En vuelos cortos las aerolíneas esperan más antes de cancelar.
  - **Sin fuente:** qué porcentaje exacto de cancelaciones se conoce antes de `T − 4 h`.
- **Política de negocio del proyecto:**
  1. **En entrenamiento y evaluación:** se excluyen cancelados y desviados porque constituyen problemas distintos (respaldado por BTS desde 1995, Jatavallabha et al. 2024 y Hendrickx et al. DASC 2021).
  2. **En `P6` (ventana reciente) y `P7` (congestión programada):** se **mantienen** antes de filtrar. Quitar cancelados antes de contar congestión introduce fuga (cambia el 33,1 % de vuelos según `H8`), y en `P6` entran como vuelos que debían llegar y no han llegado (acumulado `T_corte − CRSArr_utc`). *«Prefiero el ruido, la fuga no la podemos asumir»* (`decisiones.md`).
  3. **En producción (`I5`):** si al consultar a `T − 4 h` el vuelo ya figura cancelado, `predict_flight()` devuelve predicción vacía + aviso; si aún no se sabe que se cancelará, predice con normalidad.

### 2.3 Por qué `Tail_Number` (matrícula) es FUGA temporal

- Según *BTS Technical Reporting Directive #40* (p. 12, punto 17), el campo `Tail_Number` reporta **«la matrícula del avión en uso justo después del despegue (*wheels-off*)»**, NO la matrícula planificada a `T − 4 h`.
- Si el avión programado (`N1111`) es sustituido antes de embarcar o tras una avería en pista por `N2222`, BTS solo registra `N2222`. No hay forma en datos históricos de distinguir cuándo hubo sustitución de aeronave.
- Por ello `Tail_Number` queda **prohibida** en `X` y se sustituye por la **ventana causal de retrasos recientes de la misma aerolínea en el origen (`P6`)**, adaptando a causalidad (terminada en `T_corte`, nunca centrada) la idea de Rebollo & Balakrishnan (ICRAT 2012) y UC Berkeley MIDS (2025).

---

## 3. Derechos del pasajero (DOT) y coste asimétrico de errores → elección de métricas

### 3.1 Qué puede reclamar el pasajero según causa y magnitud (`dominio/06`)

1. **Reembolso en dinero (`DOT Refunds`):** obligatorio **sea cual sea la causa** (clima, NAS o aerolínea) si la aerolínea cancela o provoca un **retraso/cambio significativo** ($\ge 3$ h en vuelos domésticos) **y el pasajero decide no viajar**. Si acepta viajar en el vuelo retrasado o alternativo, no aplica reembolso.
2. **Atenciones (comida, hotel, reubicación gratuita en socia):** no son un derecho federal general; dependen del plan de atención al cliente (*Customer Service Plan*) de cada aerolínea (que el DOT exige cumplir, `14 CFR 259.5`) y aplican **solo ante causas controlables por la aerolínea** (mantenimiento, tripulación, carga, repostaje; *inferencia:* alineado con `CarrierDelay` de BTS, aunque ninguna norma enlaza formalmente ambos términos ni aclara si `LateAircraft` originado por tripulación cuenta como controlable).
   - Comida o vale tras $\ge 3$ h de espera: prometido por las 9 grandes del panel DOT.
   - Hotel + traslado si obliga a pasar la noche: todas salvo Frontier.
   - Dinero en efectivo por retraso $\ge 3$ h: **ninguna** aerolínea lo promete.
3. **Lo que el pasajero ya recibe sin modelo (`14 CFR 259.8`):** la aerolínea está obligada a avisar en $\le 30$ min **desde que conoce** una cancelación, desvío o retraso $\ge 30$ min. Nuestro modelo solo aporta valor **antes** de que la aerolínea reconozca el cambio (y ante *creeping delays* que van alargándose).

### 3.2 Coste asimétrico de Falsos Positivos vs Falsos Negativos (`dominio/09`)

Tomando como clase positiva **«el vuelo se retrasa (`ArrDelay >= 15`)»**:

- **Falso Positivo (predecir retraso y el vuelo sale a tiempo):** el coste depende de la acción del pasajero. Va desde casi nulo (mover una recogida), pasando por pagar diferencia de tarifa / cargo por cambio voluntario (las protecciones gratuitas del DOT solo se activan por cambio de la aerolínea, no por una predicción), hasta **perder el vuelo y que la aerolínea cancele todo el itinerario restante incluyendo la vuelta** por *no-show* (`Delta Contract of Carriage Regla 14(C)–(D)`).
- **Falso Negativo (predecir puntual y el vuelo se retrasa):** en vuelo directo cuesta el tiempo de espera; si el pasajero tiene **conexión**, las aerolíneas no garantizan conexiones (`Delta Regla 2`) y una conexión perdida (*misconnection*) eleva el retraso medio del viaje del pasajero (*Passenger Trip Delay*) de **15,9 min a 456,9 min (~7,6 h)** (estudio *Total Delay Impact Study*, TDIS, patrocinado por FAA/NEXTOR, tabla 3-6), creciendo de forma no lineal en rutas con baja frecuencia.
- **Dato clave de negocio:** **BTS On-Time NO sabe qué pasajeros tienen conexión** (solo registra vuelos individuales; las conexiones están en la encuesta trimestral `DB1B` al 10 %, sin fecha ni número de vuelo). Solo el pasajero conoce su conexión y su tolerancia al riesgo.

### 3.3 Traducción directa a métricas de ML (`decisiones.md`, `S04`)

- **Clasificación:**
  - Como **el umbral $\tau$ lo decide el pasajero** según su perfil de riesgo, el sistema entrega **probabilidades calibradas** y se compara recorriendo todos los $\tau$.
  - **Métrica principal de selección:** **AUC-PR** (mide la fiabilidad real de las alertas sobre el mismo conjunto; desempata si discrepa con ROC).
  - **Métrica de comparación entre grupos/periodos:** **AUC-ROC** (invariante a cambios de prevalencia entre verano/invierno o entre aeropuertos).
  - **Calibración:** **Log-loss**, **Brier** y **diagrama de fiabilidad** (si el modelo dice 0,70 pero la frecuencia real es 0,40, induce falsos positivos al pasajero).
  - **Descartadas como criterio de selección:** `Accuracy`, `Balanced Accuracy` y `F1` (exigen fijar un umbral único $\tau$ que el sistema no conoce).
- **Regresión (`ArrDelay`):**
  - **Métrica principal:** **RMSE** (castiga los errores grandes de la cola larga, que son los que disparan conexiones perdidas y derechos de reembolso $\ge 3$ h).
  - **Métrica secundaria:** **MedAE** (indica el error típico del cuerpo central, oculto por RMSE).
  - **Descartadas:** **MAPE** (indefinida en `ArrDelay = 0` y explosiva cerca de 0) y **R²** sola (adimensional y dependiente de la varianza del mes).

---

## 4. Fundamentación del momento de corte (`T_corte = T − 4 h`)

El corte nace de equilibrar dos límites opuestos (`dominio/07`):

1. **Límite tardío (utilidad para el pasajero):** Delta recomienda llegar al aeropuerto **al menos 2 h antes** en vuelos domésticos (maleta 45 min, check-in 30 min, puerta 15 min; varía por aeropuerto). Sumando traslado al aeropuerto (sin cifra oficial) y margen para enterarse y actuar (+2 h supuesto), se fija **`T − 4 h` provisional**. A `T − 2 h` el pasajero ya está de camino; a `T − 6 h` pierde señal operativa reciente.
2. **Límite temprano (información disponible):** sea $B$ la duración del tramo previo del mismo avión y $E$ la escala (*turnaround*: mínimo técnico ~41 min en Boeing 737-8 en condiciones ideales; media planificada ~60 min según OAG). A $T - h$:
   - El tramo previo ya **despegó** solo si $B + E \ge h$ (a `T − 4 h` requiere $B \ge 3$ h 20 min).
   - El tramo previo ya **aterrizó** solo si $E \ge h$ (a `T − 4 h` exigiría escalas $\ge 4$ h).
   - Esto refuerza por qué la ventana de llegadas de la aerolínea en el origen (`P6`, `[T_corte − 2 h, T_corte)`) es operativamente más robusta que intentar rastrear un único tramo previo (además de evitar la fuga de `Tail_Number`).

---

## 5. Población, clasificación FAA y comunidades que quedan fuera (Equidad)

### 5.1 Clasificación oficial de aeropuertos de la FAA (`49 U.S.C. § 47102`, `dominio/05`)

La FAA clasifica aeropuertos comerciales ($\ge 2.500$ embarques/año; primarios $> 10.000$) según su **cuota de embarques de pasajeros de pago (*enplanements*) del año natural anterior** —**no por número de salidas de vuelos**— para el reparto de fondos AIP:

| Categoría FAA | Código Excel FAA (`Hub`) | Cuota nacional de embarques | Aeropuertos en CY 2024 | Aeropuertos en CY 2025 |
|---|---|---|---|---|
| **Large hub** | `L` | $\ge 1{,}00\,\%$ | 31 | 30 |
| **Medium hub** | `M` | $0{,}25\,\%$ a $< 1{,}00\,\%$ | 32 | 35 |
| **Small hub** | `S` | $0{,}05\,\%$ a $< 0{,}25\,\%$ | 77 | 79 |
| **Nonhub primary** | `N` | $< 0{,}05\,\%$ ($> 10.000$ emb.) | 254 | 258 |
| **Nonprimary commercial** | `None` | $2.500$ a $10.000$ emb. | 119 | 114 |

- **Regla temporal clave:** la categoría **cambia cada año** (ej. `SBN` pasó de `N` en 2024 a `S` en 2025). Para evitar cualquier fuga temporal en 2024 (`corte_1`..`corte_4`), debe usarse la clasificación oficial vigente al inicio de 2024 (**CY 2023**), cruzando `Locid` contra IATA de BTS y verificando posibles cambios de código.

### 5.2 Qué vuelos y comunidades quedan fuera de BTS (`14 CFR 234.2`, `dominio/08`)

Incluso sin filtrar por 20 hubs, BTS On-Time **ya tiene sesgos de cobertura estructurales** que deben declararse en *Cobertura y Representatividad* (`S01`, `P14`, `E1`):

1. **Aerolíneas pequeñas sin obligación de reportar:** solo reportan obligatoriamente aerolíneas certificadas bajo `49 U.S.C. 41102` con $\ge 0{,}5\,\%$ de los ingresos domésticos regulares (13–17 según el año, más voluntarias hasta ~21 códigos). Las aerolíneas ***commuter*** (`14 CFR 298`, exentas de 41101), **aerotaxis** y **chárteres públicos** quedan fuera, incluso si operan vuelos en código compartido (la tabla `Reporting Carrier FGJ` solo incluye vuelos operados por la reportante).
2. **Comunidades del *Essential Air Service* (EAS):** a otoño de 2024 el programa subvencionaba **65 comunidades en Alaska y 112 en los 48 estados contiguos, Hawái y Puerto Rico** (aviones de 30–50 plazas o menores hacia un hub grande/mediano). Las servidas por *commuter*, chárter o aerotaxi **no aparecen en BTS**.
3. **Vuelos entre dos aeropuertos no comerciales** ($< 2.500$ embarques/año): no son *reportable flights*.
4. **Filtro adicional del proyecto (`datos-v2`):** restringir `Origin` a los 20 `CORE_HUBS` deja fuera el 100 % de `medium`, `small` y `nonhub` en origen (representación relativa `0,0`), dejando los aeropuertos pequeños únicamente visibles en **`Dest`** (`faa_size_dest`).

---

## 6. Reglas de dominio de las fuentes de datos (BTS, Open-Meteo, IEM ASOS)

### 6.1 BTS On-Time Performance (`dominio/03`)

- **Tabla usada:** *Reporting Carrier* (`FGJ`, 109 campos útiles; el CSV de PREZIP trae una 110.ª columna vacía por coma final en cada línea).
- **Identificadores estables en varios años:**
  - Aerolínea: `Reporting_Airline` (añade sufijo numérico si un código se reutilizó históricamente) o `DOT_ID_Reporting_Airline` (certificado DOT único). El código IATA no siempre es único.
  - Aeropuerto: **`OriginAirportID` / `DestAirportID`** (BTS advierte explícitamente que los códigos de 3 letras `Origin`/`Dest` pueden cambiar y reutilizarse; por eso `OriginAirportID` forma parte de `FLIGHT_KEY`).
- **Tiempo:** todas las horas (`CRSDepTime`, `CRSArrTime`, etc.) son **hora local en reloj de 24 h (`hhmm`, incluyendo `2400`)** sin zona horaria explícita. Comparar salidas/llegadas o cruzar con clima exige localizar con la zona IANA de cada aeropuerto (`data/reference/airports.csv`).

### 6.2 Open-Meteo Previous Runs (`dominio/04`)

- **Naturaleza del dato:** **pronóstico archivado**, nunca observación ni reanálisis. `_previous_day1` devuelve el valor predicho **24 h antes de la hora válida** (`_previous_day0` es la corrida actual = fuga).
- **Disponibilidad histórica medida:** archivo continuo desde `2024-01-19 12:00 UTC` para `_previous_day1` (y `2024-01-25 12:00 UTC` hasta `_previous_day7`), por lo que **febrero de 2024 es el primer mes completo**.
- **Validez temporal por variable:** la mayoría son **instantáneas** a la hora indicada; `precipitation`, `rain`, `showers` (mm) y `snowfall` (cm) son la **suma de la hora anterior**; `wind_gusts_10m` (km/h) es el **máximo de la hora anterior**.
- **Variables vacías o no disponibles en `Previous Runs`:**
  - Vacías en todo el periodo: `visibility`, `cloud_cover_low/mid/high`, `snow_depth`, `convective_inhibition`, `freezing_level_height`.
  - **Niveles de presión (250 hPa, etc.):** NO existen con `_previous_day1` (error de API `Cannot initialize SurfacePressureAndHeightVariable`). En `Single Runs`, solo `ECMWF IFS` empieza en marzo de 2024 (sin febrero 2024) y requiere 4–6 h de cómputo tras la inicialización (`run`) antes de publicarse.
  - `rain_previous_day1`: vacía hasta el `2024-12-06 17:00 UTC`, reconstruible exactamente con `precipitation − showers − snowfall × 10/7` (`H1`).
- **Familias semánticas WMO (`weather_code`):** `0–3` despejado/nublado · `45, 48` niebla · `51–57` llovizna · `61–67` lluvia · `71–77` nieve · `80–82` chubascos · `85–86` chubascos de nieve · `95, 96, 97, 99` tormenta (96/99 solo en modelos con granizo explícito). **Nunca agrupar por frecuencia ciega**, o las tormentas se pierden en `"otros"`.
- **Límites y licencia:** CC BY 4.0, uso no comercial; `< 10.000` peticiones/día, `5.000`/h, `600`/min, `300.000`/mes.

### 6.3 IEM ASOS / METAR (`dominio/04`)

- **Naturaleza del dato:** observaciones reales en aeropuerto en formato METAR/SPECI, sincronizadas cada ~10 min, **con muy poco control de calidad** (*«as-is collection»*).
- **Tipos de informe (`report_type`):** pedir siempre **`3` (METAR rutinario) y `4` (SPECI especial)**. Nunca incluir `1` (`HFMETAR` de 5 min): llega en °C enteros e IEM almacena `tmpf` como `M` (ausente) en el 100 % de esas filas.
- **Trampas verificadas en IEM:**
  1. **`valid` no es única por estación:** pueden coexistir dos filas en el mismo minuto (una con dato válido y otra con `M`), lo que obliga a deduplicar conservando la más completa (`A06`).
  2. **Rango de fechas:** `start` inclusivo, **`end` exclusivo** (hay que pedir `DATA_END + 1 día`).
  3. **Significado ambiguo de `M`:** puede ser dato no medido, fallo QC o **fenómeno no ocurrido** (especialmente en `gust`, `wxcodes`, `skyl*` y `peak_wind_*`, `H2`).
  4. **Trazas (`T`):** precipitación $< 0{,}01$ pulgadas; por defecto `0.0001`.
  5. **`p01i`:** acumulado desde el último reinicio horario de la estación (no una ventana móvil exacta de 60 min).
  6. **Códigos de estación:** el prefijo `"K" + IATA` solo vale para EE. UU. continental (CONUS); Alaska (`PA*`), Hawái (`PH*`), Puerto Rico (`TJ*`) y Guam (`PG*`) requieren el ICAO real de `airports.csv`.
  7. **Límites:** 1 petición/segundo por IP (desde abril 2026); `1.000` estación-años por petición.

---

## 7. Registro explícito de supuestos, inferencias y huecos sin fuente

Mantener esta lista transparente fortalece la defensa (`E2`) y la sección de Limitaciones (`E1`):

- **Supuesto (`T_corte = T − 4 h`):** ninguna norma fija 4 h; parte de las 2 h de llegada de Delta + 2 h supuestas de traslado/margen de actuación (sin fuente sobre tiempos de traslado ni sobre cuánto antes conoce la aerolínea un retraso).
- **Supuesto (coste de error):** ninguna fuente oficial cuantifica si pesa más un FP o un FN para un pasajero genérico; por eso se deja el umbral al usuario.
- **Inferencia (causas DOT vs BTS):** se asume correspondencia práctica entre *controllable* del DOT y `CarrierDelay` de BTS, aunque ninguna norma las iguala explícitamente ni aclara el estatus de `LateAircraftDelay` encadenado.
- **Sin fuente (cancelaciones < 4 h):** se desconoce qué fracción de las cancelaciones de BTS se decidió antes de `T − 4 h`; por prudencia ante fuga se excluyen de modelado y se mantienen en `P6`/`P7`.
- **Sin verificar (datos TDIS):** las cifras de retraso medio por *misconnection* (456,9 min) y coste de retrasos del TDIS corresponden a datos de EE. UU. de 2007 (sirven como orden de magnitud conceptual, no como estadística actual de 2024–2026).
- **Sin medir todavía en los datos del proyecto:** proporción exacta de empates entre causas en `P5`, cuántas comunidades EAS aparecen en BTS 2024–2025, y si existe algún doble vuelo diario con idéntica `FLIGHT_KEY`.
