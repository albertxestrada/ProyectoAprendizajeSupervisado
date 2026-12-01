"""
Datos del proyecto: capturar, montar, comprobar y cargar los crudos.

Uso, desde la raíz del repositorio:
    python -m src.data mount           # crudos de la publicación datos-vN
    python -m src.data mount todo      # todas las capas publicadas
    python -m src.data check           # ¿están todos los crudos y cuadran?
    python -m src.data capture --version datos-vN   # de las fuentes a data/_staging

En código:
    from src.data.load import load_bts, load_open_meteo, load_iem

Módulos:
    manifest   el manifiesto data/manifest.csv
    transfer   descargas verificadas, con reintentos
    sources    las tres fuentes originales: BTS, Open-Meteo e IEM
    mount      trabajos para montar desde la publicación y lo que sobra
    checks     comprobación de los crudos ya descargados
    capture    captura desde las fuentes, con su manifiesto
    load       cargadores de los CSV crudos (mismas columnas clave que src/data_loading.py)
"""
