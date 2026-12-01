"""
Auditorías sobre los datos reales: no son pruebas, son informes.

Cada una lee los CSV de data/raw (datos-v2), mide una tarea del plan y escribe
results/pX_audit.md y sus tablas en results/tables/. Las cifras de DECISIONES
(H6 a H9) salen de aquí. Se ejecutan desde la raíz del proyecto:

    python -m auditorias.audit_p4_p5   # P4 horas UTC y P5 etiquetas (H6)
    python -m auditorias.audit_p6      # P6 ventana de retrasos (H7)
    python -m auditorias.audit_p7      # P7 congestión programada (H8)
    python -m auditorias.audit_p8      # P8 pronóstico archivado (H9)
    python -m auditorias.audit_p9      # P9 clima observado (H10)
    python -m auditorias.audit_p12     # P12 partición: fechas, filas y prevalencia por corte (H17)

Leen los 24 meses: tardan minutos y necesitan los datos montados
(python -m src.data mount). Las pruebas, rápidas y sin datos, están en tests/.
"""
