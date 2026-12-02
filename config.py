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
# Filas retiradas del consumo, con clave y motivo (P14, D22): fuera de splits/.
QUARANTINE_PATH = PROCESSED_DIR / "quarantine.parquet"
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
# P12 (PLAN §6.2, D13): cuatro cortes que crecen desde TRAIN_START y validan el
# mes central de cada estacion; dos dias de pausa antes de cada validacion y antes
# del test (D26: con uno, una etiqueta del corte 2 llegaba tras el primer corte de
# julio). Las fechas de cada corte se derivan en preprocessing.temporal_folds().
TRAIN_START = "2024-02-01"
VALIDATION_MONTHS = ["2024-04", "2024-07", "2024-10", "2025-01"]
SPLIT_GAP_DAYS = 2
FINAL_TRAIN_END = "2025-01-29"   # modelo final: los doce meses, menos los dias de pausa
TEST_START = "2025-02-01"        # test: una sola vez, al final
TEST_END = "2026-01-31"
# Nombres de los Parquet congelados (P14), {conjunto}_{AAAA-MM}.parquet. El año de
# desarrollo (TRAIN_START a EDA_END) contiene los cuatro cortes, sus meses de
# validacion y los dias de pausa: se parte con split_fold(), nunca se usa entero.
DEV_SPLIT = "desarrollo"
TEST_SPLIT = "test"
# Version de data/data_contract.md con la que se congela (P1, P14): va al run_manifest.
CONTRACT_VERSION = "2.0"

# Clave de negocio de un vuelo (PLAN §9, contrato de datos, D22). OriginAirportID
# y no Origin: los codigos IATA cambian y se reutilizan entre años. Es la clave
# de unicidad de P14 y la de union de C7 (oof_probs.parquet).
FLIGHT_KEY = ["Reporting_Airline", "Flight_Number_Reporting_Airline", "FlightDate", "OriginAirportID"]

# P13: los niveles de aerolinea, origen y destino con menos de esta fraccion de
# las filas de entrenamiento se agrupan en «otros», igual que los no vistos (D14, D25).
RARE_CATEGORY_MIN_FREQ = 0.001
PREPROCESSOR_PATH = MODELS_DIR / "preprocessor.joblib"
FEATURE_MANIFEST_PATH = RESULTS_DIR / "feature_manifest.json"

# Columnas que nunca pueden entrar en X (Playbook §5.3, no_forbidden_columns):
# resultados del vuelo y etiquetas, claves y horas que solo sirven para cruzar y
# partir, y el viento a 250 hPa del mismo dia (D16).
FORBIDDEN_COLUMNS = frozenset({
    # resultados y etiquetas
    "AirTime", "ArrDelay", "ArrDelayMinutes", "ArrDel15", "DepDelay", "DepDelayMinutes", "DepDel15",
    "DepTime", "ArrTime", "WheelsOff", "WheelsOn", "TaxiOut", "TaxiIn", "ActualElapsedTime",
    "CarrierDelay", "WeatherDelay", "NASDelay", "SecurityDelay", "LateAircraftDelay",
    "Cancelled", "CancellationCode", "Diverted", "Tail_Number",
    "binary_delay", "is_delayed", "cause_label", "cause_label_original", "delay_label",
    "label_quarantine", "quarantine_reason", "time_quarantine", "time_quarantine_reason",
    # claves y horas, solo para cruces y particion
    "FlightDate", "Flight_Number_Reporting_Airline", "OriginAirportID", "DestAirportID",
    "CRSDepTime", "CRSArrTime", "CRSDep_raw", "CRSArr_raw",
    "CRSDep_utc", "CRSArr_utc", "T_corte_utc", "timestamp_utc", "airport", "station",
    "station_icao", "time", "valid", "metar",
    # D16: viento a 250 hPa del mismo dia
    "wind_speed_250hPa", "wind_direction_250hPa",
    "wind_speed_250hPa_origin", "wind_direction_250hPa_origin",
    "headwind_component", "crosswind_component",
})

# Ventana del EDA (P11): el año de entrenamiento, sin ver el test.
EDA_START = "2024-02-01"
EDA_END = "2025-01-31"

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
    "wind_speed_250hPa (km/h)",  # Viento a 250 hPa del mismo dia; FUGA (D16: posterior a T_corte, ya no se captura) | REDUNDANCIA: SOLAPADA CON COMPONENTES: si se usan headwind/crosswind derivados, conservar componentes o velocidad/direccion, no ambos.
    "wind_direction_250hPa (°)",  # Direccion del viento a 250 hPa del mismo dia; FUGA (D16: posterior a T_corte, ya no se captura) | REDUNDANCIA: SOLAPADA CON COMPONENTES: si se usan headwind/crosswind derivados, conservar componentes o velocidad/direccion, no ambos.

]

# =============================================================================
# Columnas crudas de BTS conocidas antes de T-4 h (horario publicado).
# load_bts(drop_leakage=True) se queda solo con estas. No son X: incluyen
# claves y horas locales de las que se derivan las variables.
# =============================================================================
BTS_PRE_CUTOFF_COLUMNS = {
    "FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline",
    "Origin", "OriginAirportID", "OriginCityName", "OriginStateName",
    "Dest", "DestAirportID", "DestCityName", "DestStateName", "CRSDepTime", "CRSArrTime",
    "CRSElapsedTime", "Flights", "Distance",
}

# =============================================================================
# Lista blanca de X (P2). Convencion de nombres (D10):
#   - snake_case sin unidades; el lado va al final: {variable}_{fuente}_{lado},
#     con lado en FEATURE_SIDES. Fuente: previous_day1 (Open-Meteo, P8),
#     metar (IEM, P9). Indicadores de ausencia: {columna}_was_missing.
#   - Las columnas de BTS que entran tal cual conservan su nombre crudo.
#   - Claves y horas (FlightDate, CRSDep_utc, T_corte_utc, timestamp_utc,
#     station...) y etiquetas nunca estan en X.
# Cada variable lleva su momento de disponibilidad respecto a T_corte.
# =============================================================================
FEATURE_SIDES = ("origin", "dest")

# Variables de superficie de Open-Meteo que se piden con _previous_day1 (D4).
# Fuera quedan siete que vienen vacias en todo el periodo (sondeo del 2026-11-28).
OPEN_METEO_DAY1 = [
    "temperature_2m", "relative_humidity_2m", "dew_point_2m", "apparent_temperature",
    "precipitation", "rain", "showers", "snowfall", "weather_code", "pressure_msl",
    "surface_pressure", "cloud_cover", "wind_speed_10m", "wind_direction_10m",
    "wind_gusts_10m", "cape", "lifted_index",
]
# D19: en X, weather_code se sustituye por su grupo WMO por significado, no por
# frecuencia (los codigos de tormenta son raros y son los que mas retrasan, H26).
# Regla fija: no aprende de los datos. El codigo crudo se queda en los Parquet
# para auditar (dataset.AUDIT_COLUMNS), nunca en X. Un vacio queda NaN, y el
# pipeline lo codifica como «sin_dato».
WMO_WEATHER_GROUPS = {
    "despejado_nubes": (0, 1, 2, 3),
    "niebla": (45, 48),
    "llovizna": (51, 53, 55),
    "engelante": (56, 57, 66, 67),
    "lluvia": (61, 63, 65, 80, 81, 82),
    "nieve": (71, 73, 75, 77, 85, 86),
    "tormenta": (95, 96, 99),
}
# Variables del pronostico que entran en X: las de OPEN_METEO_DAY1 con el grupo en
# lugar del codigo, en el mismo orden.
FORECAST_FEATURES = ["weather_group" if v == "weather_code" else v for v in OPEN_METEO_DAY1]

# Clima observado (P9, D11). Ultimo METAR estrictamente anterior a T_corte.
METAR_TOLERANCE_H = 4          # tolerancia del cruce (B4): sin reporte en 4 h, queda vacio
METAR_CONTINUOUS = ["tmpf", "dwpf", "relh", "sknt", "drct", "alti", "vsby", "p01i"]
VSBY_MAX_SM = 10               # un METAR no informa mas de 10 millas
SKNT_MAX_WITHOUT_WX = 60       # D27: viento sostenido mayor sin fenomeno en wxcodes = error de reporte (H23)
CEILING_UNLIMITED_FT = 30000   # sin capa BKN/OVC/VV: techo ilimitado
SKY_COVER_ORDINAL = {"CLR": 0, "SKC": 0, "NSC": 0, "FEW": 1, "SCT": 2, "BKN": 3, "OVC": 4, "VV": 5}
CEILING_COVERS = ("BKN", "OVC", "VV")
METAR_WX_GROUPS = {            # codigos de wxcodes que activan cada indicador
    "thunder": ("TS",),
    "rain": ("RA", "DZ"),
    "snow": ("SN", "PL", "GS", "GR", "SG"),
    "freezing": ("FZ",),
    "obscuration": ("BR", "FG", "HZ", "FU", "DU", "SA"),
    "severe": ("SQ", "FC"),    # turbonada y tromba o nube embudo (D20)
}
# D20: gust_excess = gust - sknt aisla la racha de verdad (gust se rellena con
# sknt cuando no hay racha); has_ceiling = 1 si hay capa BKN, OVC o VV, para que
# el tope de 30.000 ft de ceiling_ft no se lea como una altura real.
METAR_DERIVED = ["gust", "gust_excess", "ceiling_ft", "has_ceiling", "sky_cover",
                 *[f"wx_{g}" for g in METAR_WX_GROUPS]]

_SCHEDULE = "horario publicado; se conoce al programar el vuelo"
_CALENDAR = "derivada de la fecha y hora programadas; se conoce al programar"
_P6 = "P6: llegadas de la aerolinea al origen en [T_corte - 2 h, T_corte); nada posterior al corte"
_P7 = "P7: conteo del horario programado completo, cancelados incluidos"
_P8 = "P8: pronostico predicho 24 h antes de la hora valida; corrida al menos 19,5 h antes de T_corte"
_P9 = "P9: ultimo METAR estrictamente anterior a T_corte, como mucho 4 h antes"

FEATURE_AVAILABILITY = {
    # BTS, tal cual (P10: nominales y numericas)
    "Reporting_Airline": _SCHEDULE,
    "Origin": _SCHEDULE,
    "Dest": _SCHEDULE,
    "CRSElapsedTime": _SCHEDULE,
    "Distance": _SCHEDULE,
    # Calendario y ruta (P10)
    "hour_sin": _CALENDAR,
    "hour_cos": _CALENDAR,
    "dow_sin": _CALENDAR,
    "dow_cos": _CALENDAR,
    "is_weekend": _CALENDAR,
    "month_sin": _CALENDAR,
    "month_cos": _CALENDAR,
    "is_holiday_window": _CALENDAR,
    "flight_bearing": "coordenadas fijas de origen y destino",
    # Sin faa_size_origin (D17): con los 20 hubs de datos-v2 vale «large» en todas las filas.
    "faa_size_dest": "categoria FAA fija, calculada con el primer año de datos (dentro de train, D12)",
    # Retrasos recientes (P6). Solo en origen: no llevan lado.
    "recent_delay_median": _P6,
    "recent_delay_rate": _P6,
    "recent_flight_count": _P6,
    "recent_delay_was_missing": _P6 + "; 1 si la ventana esta vacia (D20)",
    # Congestion programada (P7)
    **{f"{name}_{side}": _P7
       for name in ("scheduled_departures_hour", "scheduled_arrivals_hour", "hour_congestion")
       for side in FEATURE_SIDES},
    # Pronostico archivado (P8). Sin viento a 250 hPa: es del mismo dia (D16).
    # weather_group en lugar de weather_code (D19).
    **{f"{name}_previous_day1_{side}": _P8 for name in FORECAST_FEATURES for side in FEATURE_SIDES},
    # Clima observado (P9): continuas con su indicador de ausencia, derivadas y antiguedad
    **{f"{name}_metar_{side}{flag}": _P9
       for side in FEATURE_SIDES for name in METAR_CONTINUOUS for flag in ("", "_was_missing")},
    **{f"{name}_metar_{side}": _P9 for side in FEATURE_SIDES for name in METAR_DERIVED},
    **{f"metar_age_min_{side}": _P9 for side in FEATURE_SIDES},
}

FEATURES_ALLOWED = frozenset(FEATURE_AVAILABILITY)

# =============================================================================
# Target de regresion
# =============================================================================
REGRESSION_TARGET = "ArrDelay"

# =============================================================================
# Etiquetas de clasificacion multiclase (P5)
# Clases operadas: puntual o la causa BTS con mas minutos. Cinco clases (D18):
# Security (0,2 % de los retrasos, H13) se fusiona con Carrier. La causa
# original, con las seis categorias, queda en cause_label_original para auditar.
# =============================================================================
CLASSIFICATION_LABELS = [
    "OnTime",
    "Delay_Carrier",
    "Delay_Weather",
    "Delay_NAS",
    "Delay_LateAircraft",
]
CAUSE_MERGES = {"Delay_Security": "Delay_Carrier"}   # clase original -> clase del modelo (D18)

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

# Horizonte de prediccion respecto a la salida programada (horas)
PREDICTION_HORIZON_H = 4

# Duracion programada imposible (A09, H9): <= 0 o mayor que esto, en horas. El
# vuelo nacional mas largo de BTS ronda las 12 h; 19,5 h es el margen que deja
# P8 (corrida 24 h antes de la llegada, corte 4 h antes de la salida). Esos
# vuelos van a la cuarentena en P4, antes de P5-P7.
IMPOSSIBLE_DURATION_H = 19.5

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
