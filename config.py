"""
Configuracion centralizada del proyecto.
Todas las constantes, semillas, rutas y fechas de split se definen aqui.
Importar desde este archivo en notebooks y modulos de src/.
"""

from pathlib import Path

# =============================================================================
# Rutas del proyecto
# =============================================================================
PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"
REFERENCE_DIR = DATA_DIR / "reference"
AIRPORTS_REF_PATH = REFERENCE_DIR / "airports.csv"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
SPLITS_DIR = PROCESSED_DIR / "splits"
MODELS_DIR = PROJECT_ROOT / "models"
RESULTS_DIR = PROJECT_ROOT / "results"
FIGURES_DIR = RESULTS_DIR / "figures"
TABLES_DIR = RESULTS_DIR / "tables"

# =============================================================================
# Reproducibilidad
# =============================================================================
RANDOM_STATE = 42

# =============================================================================
# Separacion temporal (cronologica, sin fugas)
# Basado en vuelos domesticos EE.UU. 2024
# =============================================================================
TRAIN_END = "2024-08-31"      # Train: Ene-Ago 2024
VAL_START = "2024-09-01"
VAL_END = "2024-10-31"        # Validation: Sep-Oct 2024
TEST_START = "2024-11-01"     # Test: Nov-Dic 2024

# =============================================================================
# Inventario de columnas crudas y disponibilidad respecto al corte T-4 h.
# Esta lista sirve para auditar el esquema; la seleccion de predictores
# se define exclusivamente en FEATURES_ALLOWED.
# =============================================================================
LEAKAGE_COLUMNS = [
       # BTS
    "Year",  # Ano del vuelo; NO FUGA | REDUNDANCIA: REPETIDA: se deriva de FlightDate; mantener FlightDate y derivar estos campos si hacen f
    "Quarter",  # Trimestre del ano; NO FUGA | REDUNDANCIA: REPETIDA: se deriva de FlightDate; mantener FlightDate y derivar estos campos si hacen falta.
    "Month",  # Mes del vuelo; NO FUGA | REDUNDANCIA: REPETIDA: se deriva de FlightDate; mantener FlightDate y derivar estos campos si hacen falta.
    "DayofMonth",  # Dia del mes; NO FUGA | REDUNDANCIA: REPETIDA: se deriva de FlightDate; mantener FlightDate y derivar estos campos si hacen falta.
    "DayOfWeek",  # Codigo BTS del dia de la semana; NO FUGA | REDUNDANCIA: REPETIDA: se deriva de FlightDate; mantener FlightDate y derivar estos campos si hacen falta.
    "FlightDate",  # Fecha local programada del vuelo; NO FUGA | REDUNDANCIA: BASE TEMPORAL: mantener esta fecha y derivar Year/Quarter/Month/Day/DayOfWeek.
    "Reporting_Airline",  # Codigo de la aerolinea informante; NO FUGA | REDUNDANCIA: IDENTIDAD SOLAPADA: conservar como categoria de aerolinea; no duplicar con los codigos alternativos.
    "DOT_ID_Reporting_Airline",  # Identificador DOT de la aerolinea; NO FUGA | REDUNDANCIA: IDENTIDAD SOLAPADA: conservar solo para cruces DOT; para el modelo usar Reporting_Airline.
    "IATA_CODE_Reporting_Airline",  # Codigo IATA de la aerolinea; NO FUGA | REDUNDANCIA: IDENTIDAD SOLAPADA: conservar solo si difiere del codigo informado; para el modelo usar Reporting_Airline.
    "Tail_Number",  # Matricula del avion que opero el vuelo; FUGA | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "Flight_Number_Reporting_Airline",  # Numero de vuelo de la aerolinea; NO FUGA | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "OriginAirportID",  # Identificador BTS del aeropuerto de origen; NO FUGA | REDUNDANCIA: UBICACION SOLAPADA: conservar Origin como categoria; los demas codigos/nombres solo para joins o grupos.
    "OriginAirportSeqID",  # Identificador secuencial BTS del aeropuerto de origen; NO FUGA | REDUNDANCIA: UBICACION SOLAPADA: conservar Origin como categoria; los demas codigos/nombres solo para joins o grupos.
    "OriginCityMarketID",  # Identificador del mercado de la ciudad de origen; NO FUGA | REDUNDANCIA: UBICACION SOLAPADA: conservar Origin como categoria; los demas codigos/nombres solo para joins o grupos.
    "Origin",  # Codigo IATA del aeropuerto de origen; NO FUGA | REDUNDANCIA: UBICACION CANONICA: conservar Origin como categoria; evitar duplicarlo con IDs, ciudad y estado.
    "OriginCityName",  # Ciudad de origen; NO FUGA | REDUNDANCIA: UBICACION SOLAPADA: conservar Origin como categoria; los demas codigos/nombres solo para joins o grupos.
    "OriginState",  # Abreviatura del estado de origen; NO FUGA | REDUNDANCIA: UBICACION SOLAPADA: conservar Origin como categoria; los demas codigos/nombres solo para joins o grupos.
    "OriginStateFips",  # Codigo FIPS del estado de origen; NO FUGA | REDUNDANCIA: UBICACION SOLAPADA: conservar Origin como categoria; los demas codigos/nombres solo para joins o grupos.
    "OriginStateName",  # Nombre del estado de origen; NO FUGA | REDUNDANCIA: UBICACION SOLAPADA: conservar Origin como categoria; los demas codigos/nombres solo para joins o grupos.
    "OriginWac",  # Codigo del area mundial de origen; NO FUGA | REDUNDANCIA: UBICACION SOLAPADA: conservar Origin como categoria; los demas codigos/nombres solo para joins o grupos.
    "DestAirportID",  # Identificador BTS del aeropuerto de destino; NO FUGA | REDUNDANCIA: UBICACION SOLAPADA: conservar Dest como categoria; los demas codigos/nombres solo para joins o grupos.
    "DestAirportSeqID",  # Identificador secuencial BTS del aeropuerto de destino; NO FUGA | REDUNDANCIA: UBICACION SOLAPADA: conservar Dest como categoria; los demas codigos/nombres solo para joins o grupos.
    "DestCityMarketID",  # Identificador del mercado de la ciudad de destino; NO FUGA | REDUNDANCIA: UBICACION SOLAPADA: conservar Dest como categoria; los demas codigos/nombres solo para joins o grupos.
    "Dest",  # Codigo IATA del aeropuerto de destino; NO FUGA | REDUNDANCIA: UBICACION CANONICA: conservar Dest como categoria; evitar duplicarlo con IDs, ciudad y estado.
    "DestCityName",  # Ciudad de destino; NO FUGA | REDUNDANCIA: UBICACION SOLAPADA: conservar Dest como categoria; los demas codigos/nombres solo para joins o grupos.
    "DestState",  # Abreviatura del estado de destino; NO FUGA | REDUNDANCIA: UBICACION SOLAPADA: conservar Dest como categoria; los demas codigos/nombres solo para joins o grupos.
    "DestStateFips",  # Codigo FIPS del estado de destino; NO FUGA | REDUNDANCIA: UBICACION SOLAPADA: conservar Dest como categoria; los demas codigos/nombres solo para joins o grupos.
    "DestStateName",  # Nombre del estado de destino; NO FUGA | REDUNDANCIA: UBICACION SOLAPADA: conservar Dest como categoria; los demas codigos/nombres solo para joins o grupos.
    "DestWac",  # Codigo del area mundial de destino; NO FUGA | REDUNDANCIA: UBICACION SOLAPADA: conservar Dest como categoria; los demas codigos/nombres solo para joins o grupos.
    "CRSDepTime",  # Hora local de salida programada (HHMM); NO FUGA | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "DepTime",  # Hora local real de salida (HHMM); FUGA | REDUNDANCIA: SOLAPADA: con CRSDepTime determina DepDelay; para una medida de retraso conservar DepDelay.
    "DepDelay",  # Diferencia entre salida real y programada, en minutos; FUGA | REDUNDANCIA: CANONICA DE RETRASO: mantener el valor con signo; DepDelayMinutes/DepDel15/DepartureDelayGroups son derivados.
    "DepDelayMinutes",  # Minutos de retraso de salida; FUGA | REDUNDANCIA: DERIVADA DE DepDelay: conservar DepDelay si se necesita la medida base, no ambas representaciones.
    "DepDel15",  # Indicador de retraso de salida de 15 minutos o mas; FUGA | REDUNDANCIA: DERIVADA DE DepDelay: conservar DepDelay si se necesita la medida base, no ambas representaciones.
    "DepartureDelayGroups",  # Categoria de retraso de salida; FUGA | REDUNDANCIA: DERIVADA DE DepDelay: conservar DepDelay si se necesita la medida base, no ambas representaciones.
    "DepTimeBlk",  # Franja horaria de salida programada; NO FUGA | REDUNDANCIA: DERIVADA: franja obtenida de CRSDepTime; mantener CRSDepTime o su codificacion ciclica.
    "TaxiOut",  # Minutos desde la salida de puerta hasta el despegue; FUGA | REDUNDANCIA: SOLAPAMIENTO ARITMETICO: AirTime + TaxiOut + TaxiIn aproxima ActualElapsedTime; conservar solo la duracion necesaria.
    "WheelsOff",  # Hora local en que el avion despega (HHMM); FUGA | REDUNDANCIA: SOLAPADA: junto con WheelsOn determina AirTime; mantener solo si se necesita analizar horas operativas.
    "WheelsOn",  # Hora local en que el avion aterriza (HHMM); FUGA | REDUNDANCIA: SOLAPADA: junto con WheelsOff determina AirTime; mantener solo si se necesita analizar horas operativas.
    "TaxiIn",  # Minutos desde el aterrizaje hasta llegar a la puerta; FUGA | REDUNDANCIA: SOLAPAMIENTO ARITMETICO: AirTime + TaxiOut + TaxiIn aproxima ActualElapsedTime; conservar solo la duracion necesaria.
    "CRSArrTime",  # Hora local de llegada programada (HHMM); NO FUGA | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "ArrTime",  # Hora local real de llegada a la puerta (HHMM); FUGA | REDUNDANCIA: SOLAPADA: con CRSArrTime determina ArrDelay; para la magnitud conservar ArrDelay.
    "ArrDelay",  # Diferencia entre llegada real y programada, en minutos; FUGA | REDUNDANCIA: CANONICA DE RETRASO: mantener con signo; las otras medidas de llegada son derivados o versiones recortadas.
    "ArrDelayMinutes",  # Minutos de retraso de llegada; FUGA | REDUNDANCIA: DERIVADA DE ArrDelay: conservar ArrDelay como medida base, no ambas representaciones.
    "ArrDel15",  # Indicador de retraso de llegada de 15 minutos o mas; FUGA | REDUNDANCIA: DERIVADA DE ArrDelay: conservar ArrDelay como medida base, no ambas representaciones.
    "ArrivalDelayGroups",  # Categoria de retraso de llegada; FUGA | REDUNDANCIA: DERIVADA DE ArrDelay: conservar ArrDelay como medida base, no ambas representaciones.
    "ArrTimeBlk",  # Franja horaria de llegada programada; NO FUGA | REDUNDANCIA: DERIVADA: franja obtenida de CRSArrTime; mantener CRSArrTime o su codificacion ciclica.
    "Cancelled",  # Indicador de vuelo cancelado; FUGA | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "CancellationCode",  # Codigo de la causa de cancelacion; FUGA | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "Diverted",  # Indicador de vuelo desviado; FUGA | REDUNDANCIA: RESUMEN: conservar como indicador; las columnas Div1-Div5 son detalle para analisis de desvios.
    "CRSElapsedTime",  # Duracion programada entre salida y llegada, en minutos; NO FUGA | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "ActualElapsedTime",  # Duracion real entre salida y llegada, en minutos; FUGA | REDUNDANCIA: SOLAPAMIENTO ARITMETICO: AirTime + TaxiOut + TaxiIn aproxima ActualElapsedTime; conservar solo la duracion necesaria.
    "AirTime",  # Tiempo en el aire entre despegue y aterrizaje, en minutos; FUGA | REDUNDANCIA: SOLAPAMIENTO ARITMETICO: AirTime + TaxiOut + TaxiIn aproxima ActualElapsedTime; conservar solo la duracion necesaria.
    "Flights",  # Numero de vuelos representados por el registro; NO FUGA | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "Distance",  # Distancia del vuelo, en millas; NO FUGA | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "DistanceGroup",  # Categoria de distancia BTS; NO FUGA | REDUNDANCIA: DERIVADA: categoria calculada desde Distance; mantener Distance.
    "CarrierDelay",  # Minutos de retraso atribuidos a la aerolinea; FUGA | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "WeatherDelay",  # Minutos de retraso atribuidos al clima; FUGA | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "NASDelay",  # Minutos de retraso atribuidos al sistema aereo nacional; FUGA | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "SecurityDelay",  # Minutos de retraso atribuidos a seguridad; FUGA | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "LateAircraftDelay",  # Minutos por llegada tardia del avion; FUGA | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "FirstDepTime",  # Hora de primera salida real del avion ese dia (HHMM); FUGA | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "TotalAddGTime",  # Tiempo adicional en tierra por desvio, en minutos; FUGA | REDUNDANCIA: AGREGADO: resume tiempo adicional en tierra; conservarlo o los tiempos DivN, no ambos.
    "LongestAddGTime",  # Mayor tiempo adicional en tierra por desvio; FUGA | REDUNDANCIA: AGREGADO: resume la mayor espera en tierra; conservarlo o DivNLongestGTime, no ambos.
    "DivAirportLandings",  # Numero de aterrizajes en aeropuertos de desvio; FUGA | REDUNDANCIA: RESUMEN: cuenta escalas de desvio; conservar esta cuenta o el detalle Div1-Div5, segun el analisis.
    "DivReachedDest",  # Si el vuelo desviado llego al destino original; FUGA | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "DivActualElapsedTime",  # Duracion real del vuelo desviado, en minutos; FUGA | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "DivArrDelay",  # Retraso de llegada del vuelo desviado, en minutos; FUGA | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "DivDistance",  # Distancia recorrida asociada al desvio, en millas; FUGA | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "Div1Airport",  # Codigo del primer aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div1AirportID",  # Identificador BTS del primer aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div1AirportSeqID",  # Identificador secuencial del primer aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div1WheelsOn",  # Hora de aterrizaje en el primer aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div1TotalGTime",  # Tiempo total en tierra en el primer aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE: se solapa con TotalAddGTime; conservar el agregado salvo analisis por aeropuerto.
    "Div1LongestGTime",  # Mayor tiempo en tierra en el primer aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE: se solapa con LongestAddGTime; conservar el agregado salvo analisis por aeropuerto.
    "Div1WheelsOff",  # Hora de salida del primer aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div1TailNum",  # Matricula asociada al primer desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div2Airport",  # Codigo del segundo aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div2AirportID",  # Identificador BTS del segundo aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div2AirportSeqID",  # Identificador secuencial del segundo aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div2WheelsOn",  # Hora de aterrizaje en el segundo aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div2TotalGTime",  # Tiempo total en tierra en el segundo aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE: se solapa con TotalAddGTime; conservar el agregado salvo analisis por aeropuerto.
    "Div2LongestGTime",  # Mayor tiempo en tierra en el segundo aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE: se solapa con LongestAddGTime; conservar el agregado salvo analisis por aeropuerto.
    "Div2WheelsOff",  # Hora de salida del segundo aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div2TailNum",  # Matricula asociada al segundo desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div3Airport",  # Codigo del tercer aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div3AirportID",  # Identificador BTS del tercer aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div3AirportSeqID",  # Identificador secuencial del tercer aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div3WheelsOn",  # Hora de aterrizaje en el tercer aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div3TotalGTime",  # Tiempo total en tierra en el tercer aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE: se solapa con TotalAddGTime; conservar el agregado salvo analisis por aeropuerto.
    "Div3LongestGTime",  # Mayor tiempo en tierra en el tercer aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE: se solapa con LongestAddGTime; conservar el agregado salvo analisis por aeropuerto.
    "Div3WheelsOff",  # Hora de salida del tercer aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div3TailNum",  # Matricula asociada al tercer desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div4Airport",  # Codigo del cuarto aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div4AirportID",  # Identificador BTS del cuarto aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div4AirportSeqID",  # Identificador secuencial del cuarto aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div4WheelsOn",  # Hora de aterrizaje en el cuarto aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div4TotalGTime",  # Tiempo total en tierra en el cuarto aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE: se solapa con TotalAddGTime; conservar el agregado salvo analisis por aeropuerto.
    "Div4LongestGTime",  # Mayor tiempo en tierra en el cuarto aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE: se solapa con LongestAddGTime; conservar el agregado salvo analisis por aeropuerto.
    "Div4WheelsOff",  # Hora de salida del cuarto aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div4TailNum",  # Matricula asociada al cuarto desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div5Airport",  # Codigo del quinto aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div5AirportID",  # Identificador BTS del quinto aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div5AirportSeqID",  # Identificador secuencial del quinto aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div5WheelsOn",  # Hora de aterrizaje en el quinto aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div5TotalGTime",  # Tiempo total en tierra en el quinto aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE: se solapa con TotalAddGTime; conservar el agregado salvo analisis por aeropuerto.
    "Div5LongestGTime",  # Mayor tiempo en tierra en el quinto aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE: se solapa con LongestAddGTime; conservar el agregado salvo analisis por aeropuerto.
    "Div5WheelsOff",  # Hora de salida del quinto aeropuerto de desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    "Div5TailNum",  # Matricula asociada al quinto desvio; FUGA | REDUNDANCIA: DETALLE DEL MISMO DESVIO: no es duplicado de otra parada; usar solo para analisis especifico de desvios.
    # IEM
    "station",  # Identificador de estacion; NO FUGA | REDUNDANCIA: CLAVE DE UBICACION: puede repetir Origin/Dest tras el cruce; mantener para el join, excluir como predictor.
    "valid",  # Fecha y hora UTC de observacion; CONDICIONAL (valid <= T_corte) | REDUNDANCIA: MARCA TEMPORAL: no es igual a time de Open-Meteo; mantener para el join IEM y no como predictor.
    "tmpf",  # Temperatura del aire, grados Fahrenheit; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "dwpf",  # Punto de rocio, grados Fahrenheit; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "relh",  # Humedad relativa, porcentaje; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "drct",  # Direccion del viento, grados; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "sknt",  # Velocidad sostenida del viento, nudos; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "p01i",  # Precipitacion de la ultima hora, pulgadas; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "alti",  # Ajuste altimetrico, pulgadas de mercurio; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "mslp",  # Presion al nivel del mar, milibares; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "vsby",  # Visibilidad horizontal, millas; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "gust",  # Racha maxima de viento, nudos; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "skyc1",  # Cobertura de nubes de la primera capa; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "skyc2",  # Cobertura de nubes de la segunda capa; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "skyc3",  # Cobertura de nubes de la tercera capa; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "skyc4",  # Cobertura de nubes de la cuarta capa; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "skyl1",  # Altura de base de la primera capa, pies; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "skyl2",  # Altura de base de la segunda capa, pies; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "skyl3",  # Altura de base de la tercera capa, pies; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "skyl4",  # Altura de base de la cuarta capa, pies; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "wxcodes",  # Codigos de fenomenos meteorologicos; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "ice_accretion_1hr",  # Acumulacion de hielo en una hora, pulgadas; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "ice_accretion_3hr",  # Acumulacion de hielo en tres horas, pulgadas; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "ice_accretion_6hr",  # Acumulacion de hielo en seis horas, pulgadas; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "peak_wind_gust",  # Velocidad de la racha maxima, nudos; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "peak_wind_drct",  # Direccion de la racha maxima, grados; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "peak_wind_time",  # Hora de la racha maxima; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "feel",  # Sensacion termica, grados Fahrenheit; CONDICIONAL | REDUNDANCIA: DERIVADA/RELACIONADA: sensacion termica usa temperatura y otras condiciones; preferir tmpf y variables meteorologicas base.
    "metar",  # Informe meteorologico METAR original; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "snowdepth",  # Profundidad de nieve, pulgadas; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    # Open-Meteo (se conservan los nombres crudos, con unidades)
    "time",  # Hora UTC valida del pronostico; NO FUGA | REDUNDANCIA: MARCA TEMPORAL: corresponde al pronostico; no es igual a valid de IEM. Mantener para el join, no como predictor.
    "temperature_2m_previous_day1 (°C)",  # Temperatura a 2 m prevista; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: BASE; conservar temperatura y variables meteorologicas de origen.
    "relative_humidity_2m_previous_day1 (%)",  # Humedad relativa prevista; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: HUMEDAD SOLAPADA: relacionada con dew_point; elegir una si se necesita reducir colinealidad.
    "dew_point_2m_previous_day1 (°C)",  # Punto de rocio previsto; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: HUMEDAD SOLAPADA: relacionada con relative_humidity; elegir una si se reduce colinealidad.
    "apparent_temperature_previous_day1 (°C)",  # Temperatura aparente prevista; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: DERIVADA/RELACIONADA: se solapa con temperatura, humedad y viento; preferir variables base o esta, no todas.
    "precipitation_previous_day1 (mm)",  # Precipitacion prevista; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: AGREGADO: representa precipitacion total; mantenerlo o los componentes rain/showers/snowfall.
    "rain_previous_day1 (mm)",  # Lluvia prevista; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: COMPONENTE: se solapa con precipitation total; mantener componentes para tipo de precipitacion o solo el total.
    "showers_previous_day1 (mm)",  # Chubascos previstos; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: COMPONENTE: se solapa con precipitation total; mantener componentes para tipo de precipitacion o solo el total.
    "snowfall_previous_day1 (cm)",  # Nieve prevista; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: COMPONENTE: se solapa con precipitation total; mantener componentes para tipo de precipitacion o solo el total.
    "weather_code_previous_day1 (wmo code)",  # Codigo WMO previsto; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: RESUMEN CATEGORICO: condensa condiciones meteorologicas; evitar duplicarlo con todos los campos de clima si se reduce redundancia.
    "pressure_msl_previous_day1 (hPa)",  # Presion a nivel del mar prevista; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: PRESION RELACIONADA: no es identica a surface_pressure; conservar esta para presion a nivel del mar.
    "surface_pressure_previous_day1 (hPa)",  # Presion de superficie prevista; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: PRESION RELACIONADA: no es identica a pressure_msl; conservar solo si interesa presion en superficie.
    "cloud_cover_previous_day1 (%)",  # Nubosidad prevista; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "wind_speed_10m_previous_day1 (km/h)",  # Viento a 10 m previsto; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: SOLAPADA CON COMPONENTES: si se usan headwind/crosswind derivados, conservar componentes o velocidad/direccion, no ambos.
    "wind_direction_10m_previous_day1 (°)",  # Direccion del viento prevista; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: SOLAPADA CON COMPONENTES: si se usan headwind/crosswind derivados, conservar componentes o velocidad/direccion, no ambos.
    "wind_gusts_10m_previous_day1 (km/h)",  # Rachas previstas; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "cape_previous_day1 (J/kg)",  # Energia convectiva prevista; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "lifted_index_previous_day1 ()",  # Indice de estabilidad previsto; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "wind_speed_250hPa (km/h)",  # Viento a 250 hPa; CONDICIONAL (verificar corrida previa a T_corte) | REDUNDANCIA: SOLAPADA CON COMPONENTES: si se usan headwind/crosswind derivados, conservar componentes o velocidad/direccion, no ambos.
    "wind_direction_250hPa (°)",  # Direccion del viento a 250 hPa; CONDICIONAL (verificar corrida previa a T_corte) | REDUNDANCIA: SOLAPADA CON COMPONENTES: si se usan headwind/crosswind derivados, conservar componentes o velocidad/direccion, no ambos.

]

# Lista blanca de variables disponibles antes de T-4 h.
# Solo estas columnas pueden formar X. Los nombres crudos se mantienen durante
# carga y cruce; la lista de abajo excluye explicitamente resultados operativos,
# etiquetas y columnas posteriores al corte.
FEATURES_ALLOWED = {
    # BTS
    "FlightDate",  # Fecha local programada del vuelo; NO FUGA | REDUNDANCIA: BASE TEMPORAL: mantener esta fecha y derivar Year/Quarter/Month/Day/DayOfWeek.
    "Reporting_Airline",  # Codigo de la aerolinea informante; NO FUGA | REDUNDANCIA: IDENTIDAD SOLAPADA: conservar como categoria de aerolinea; no duplicar con los codigos alternativos.
    "Origin",  # Codigo IATA del aeropuerto de origen; NO FUGA | REDUNDANCIA: UBICACION CANONICA: conservar Origin como categoria; evitar duplicarlo con IDs, ciudad y estado.
    "OriginCityName",  # Ciudad de origen; NO FUGA | REDUNDANCIA: UBICACION SOLAPADA: conservar Origin como categoria; los demas codigos/nombres solo para joins o grupos.
    "OriginStateName",  # Nombre del estado de origen; NO FUGA | REDUNDANCIA: UBICACION SOLAPADA: conservar Origin como categoria; los demas codigos/nombres solo para joins o grupos.
    "Dest",  # Codigo IATA del aeropuerto de destino; NO FUGA | REDUNDANCIA: UBICACION CANONICA: conservar Dest como categoria; evitar duplicarlo con IDs, ciudad y estado.
    "DestCityName",  # Ciudad de destino; NO FUGA | REDUNDANCIA: UBICACION SOLAPADA: conservar Dest como categoria; los demas codigos/nombres solo para joins o grupos.
    "DestStateName",  # Nombre del estado de destino; NO FUGA | REDUNDANCIA: UBICACION SOLAPADA: conservar Dest como categoria; los demas codigos/nombres solo para joins o grupos.
    "CRSDepTime",  # Hora local de salida programada (HHMM); NO FUGA | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "CRSArrTime",  # Hora local de llegada programada (HHMM); NO FUGA | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "CRSElapsedTime",  # Duracion programada entre salida y llegada, en minutos; NO FUGA | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "Flights",  # Numero de vuelos representados por el registro; NO FUGA | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "Distance",  # Distancia del vuelo, en millas; NO FUGA | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    
    # IEM
    "station",  # Identificador de estacion; NO FUGA | REDUNDANCIA: CLAVE DE UBICACION: puede repetir Origin/Dest tras el cruce; mantener para el join, excluir como predictor.
    "valid",  # Fecha y hora UTC de observacion; CONDICIONAL (valid <= T_corte) | REDUNDANCIA: MARCA TEMPORAL: no es igual a time de Open-Meteo; mantener para el join IEM y no como predictor.
    "tmpf",  # Temperatura del aire, grados Fahrenheit; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "dwpf",  # Punto de rocio, grados Fahrenheit; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "relh",  # Humedad relativa, porcentaje; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "drct",  # Direccion del viento, grados; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "sknt",  # Velocidad sostenida del viento, nudos; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "p01i",  # Precipitacion de la ultima hora, pulgadas; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "alti",  # Ajuste altimetrico, pulgadas de mercurio; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "mslp",  # Presion al nivel del mar, milibares; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "vsby",  # Visibilidad horizontal, millas; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "gust",  # Racha maxima de viento, nudos; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "skyc1",  # Cobertura de nubes de la primera capa; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "skyc2",  # Cobertura de nubes de la segunda capa; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "skyc3",  # Cobertura de nubes de la tercera capa; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "skyc4",  # Cobertura de nubes de la cuarta capa; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "skyl1",  # Altura de base de la primera capa, pies; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "skyl2",  # Altura de base de la segunda capa, pies; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "skyl3",  # Altura de base de la tercera capa, pies; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "skyl4",  # Altura de base de la cuarta capa, pies; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "wxcodes",  # Codigos de fenomenos meteorologicos; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "ice_accretion_1hr",  # Acumulacion de hielo en una hora, pulgadas; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "ice_accretion_3hr",  # Acumulacion de hielo en tres horas, pulgadas; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "ice_accretion_6hr",  # Acumulacion de hielo en seis horas, pulgadas; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "peak_wind_gust",  # Velocidad de la racha maxima, nudos; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "peak_wind_drct",  # Direccion de la racha maxima, grados; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "peak_wind_time",  # Hora de la racha maxima; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "feel",  # Sensacion termica, grados Fahrenheit; CONDICIONAL | REDUNDANCIA: DERIVADA/RELACIONADA: sensacion termica usa temperatura y otras condiciones; preferir tmpf y variables meteorologicas base.
    "metar",  # Informe meteorologico METAR original; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "snowdepth",  # Profundidad de nieve, pulgadas; CONDICIONAL | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    # Open-Meteo (se conservan los nombres crudos, con unidades)
    "time",  # Hora UTC valida del pronostico; NO FUGA | REDUNDANCIA: MARCA TEMPORAL: corresponde al pronostico; no es igual a valid de IEM. Mantener para el join, no como predictor.
    "temperature_2m_previous_day1 (°C)",  # Temperatura a 2 m prevista; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: BASE; conservar temperatura y variables meteorologicas de origen.
    "relative_humidity_2m_previous_day1 (%)",  # Humedad relativa prevista; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: HUMEDAD SOLAPADA: relacionada con dew_point; elegir una si se necesita reducir colinealidad.
    "dew_point_2m_previous_day1 (°C)",  # Punto de rocio previsto; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: HUMEDAD SOLAPADA: relacionada con relative_humidity; elegir una si se reduce colinealidad.
    "apparent_temperature_previous_day1 (°C)",  # Temperatura aparente prevista; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: DERIVADA/RELACIONADA: se solapa con temperatura, humedad y viento; preferir variables base o esta, no todas.
    "precipitation_previous_day1 (mm)",  # Precipitacion prevista; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: AGREGADO: representa precipitacion total; mantenerlo o los componentes rain/showers/snowfall.
    "rain_previous_day1 (mm)",  # Lluvia prevista; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: COMPONENTE: se solapa con precipitation total; mantener componentes para tipo de precipitacion o solo el total.
    "showers_previous_day1 (mm)",  # Chubascos previstos; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: COMPONENTE: se solapa con precipitation total; mantener componentes para tipo de precipitacion o solo el total.
    "snowfall_previous_day1 (cm)",  # Nieve prevista; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: COMPONENTE: se solapa con precipitation total; mantener componentes para tipo de precipitacion o solo el total.
    "weather_code_previous_day1 (wmo code)",  # Codigo WMO previsto; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: RESUMEN CATEGORICO: condensa condiciones meteorologicas; evitar duplicarlo con todos los campos de clima si se reduce redundancia.
    "pressure_msl_previous_day1 (hPa)",  # Presion a nivel del mar prevista; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: PRESION RELACIONADA: no es identica a surface_pressure; conservar esta para presion a nivel del mar.
    "surface_pressure_previous_day1 (hPa)",  # Presion de superficie prevista; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: PRESION RELACIONADA: no es identica a pressure_msl; conservar solo si interesa presion en superficie.
    "cloud_cover_previous_day1 (%)",  # Nubosidad prevista; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "wind_speed_10m_previous_day1 (km/h)",  # Viento a 10 m previsto; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: SOLAPADA CON COMPONENTES: si se usan headwind/crosswind derivados, conservar componentes o velocidad/direccion, no ambos.
    "wind_direction_10m_previous_day1 (°)",  # Direccion del viento prevista; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: SOLAPADA CON COMPONENTES: si se usan headwind/crosswind derivados, conservar componentes o velocidad/direccion, no ambos.
    "wind_gusts_10m_previous_day1 (km/h)",  # Rachas previstas; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "cape_previous_day1 (J/kg)",  # Energia convectiva prevista; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "lifted_index_previous_day1 ()",  # Indice de estabilidad previsto; NO FUGA si la corrida es previa a T_corte | REDUNDANCIA: SIN DUPLICADO DIRECTO: mantener si es pertinente para el analisis.
    "wind_speed_250hPa (km/h)",  # Viento a 250 hPa; CONDICIONAL (verificar corrida previa a T_corte) | REDUNDANCIA: SOLAPADA CON COMPONENTES: si se usan headwind/crosswind derivados, conservar componentes o velocidad/direccion, no ambos.
    "wind_direction_250hPa (°)",  # Direccion del viento a 250 hPa; CONDICIONAL (verificar corrida previa a T_corte) | REDUNDANCIA: SOLAPADA CON COMPONENTES: si se usan headwind/crosswind derivados, conservar componentes o velocidad/direccion, no ambos.
}

# =============================================================================
# Target de regresion
# =============================================================================
REGRESSION_TARGET = "ArrDelay"

# =============================================================================
# Etiquetas de clasificacion multiclase
# Construidas combinando causas de demora con CancellationCode
# =============================================================================
CLASSIFICATION_LABELS = [
    "OnTime",
    "Delay_Carrier",
    "Delay_Weather",
    "Delay_NAS",
    "Delay_Security",
    "Delay_LateAircraft",
]

# =============================================================================
# Aeropuertos Core Hubs FAA (20 hubs principales)
# =============================================================================
CORE_HUBS = [
    "ATL", "DFW", "DEN", "ORD", "LAX",
    "CLT", "MCO", "LAS", "PHX", "MIA",
    "SEA", "IAH", "JFK", "EWR", "SFO",
    "MSP", "BOS", "DTW", "FLL", "PHL",
]

# =============================================================================
# Metricas objetivo
# =============================================================================
TARGET_MAE = 15        # minutos
TARGET_MACRO_F1 = 0.55

# =============================================================================
# Parametros de Open-Meteo (nivel de presion para jet stream)
# =============================================================================
PRESSURE_LEVEL_HPA = 250  # Nivel de crucero para vientos en altura

# Horizonte de prediccion respecto a la salida programada (horas)
PREDICTION_HORIZON_H = 4

# Antelacion del pronostico archivado (P8). Open-Meteo Previous Runs:
# "_previous_day1 is the value that was predicted 24 hours before valid time".
# Debe ser mayor que PREDICTION_HORIZON_H para que la corrida exista en T_corte.
FORECAST_LEAD_H = 24
FORECAST_SUFFIX = "_previous_day1"

# Ventana de retrasos recientes (P6): llegadas programadas en [T_corte - h, T_corte)
RECENT_DELAY_WINDOW_H = 2

# Periodo de datos del proyecto
DATA_START = "2024-02-01"
DATA_END = "2026-01-31"
