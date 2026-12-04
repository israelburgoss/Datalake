import pyodbc
from src.config import cadena_conexion

def conectarbase(nombre_base:str) -> pyodbc.Connection:
    cn = pyodbc.connect(cadena_conexion(nombre_base), readonly=True)
    cur = cn.cursor()
    cur.execute("SET ARITHABORT ON")
    cur.close()
    return cn

CONSULTA_PENDIENTES = """
SELECT TOP 100
    FCPI.CLAVE_ACCESO,
    FCPI.ID_SUSCRIPTOR,
    FCPI.COMPANIA
FROM DB_SEED_BILLING_TRX.dbo.FE_COMPROBANTES_PROC_INDIV FCPI with (nolock)
WHERE FCPI.ID_SUSCRIPTOR = ?
  AND FCPI.FECHA_EMISION >= ?
  AND FCPI.FECHA_EMISION < ?
  AND FCPI.ESTADO = 'A'
  AND EXISTS (
      SELECT 1
      FROM DB_SEED_BILLING_TRX.dbo.FE_COMPROBANTES_PROC_XML FCPX with (nolock)
      WHERE FCPX.CLAVE_ACCESO = FCPI.CLAVE_ACCESO
        AND (
            FCPX.ENVIADO_DATALAKE = '0'
            OR FCPX.ENVIADO_DATALAKE IS NULL
        )
  );
"""

def obtener_claves_pendientes(id_suscriptor:str, fecha_inicio: str, fecha_fin: str, nombre_base:str) -> list[dict]:
    cn = conectarbase(nombre_base)
    try:
        cur = cn.cursor()
        cur.execute(CONSULTA_PENDIENTES, id_suscriptor, fecha_inicio, fecha_fin)
        columnas = [col[0] for col in cur.description]
        filas = cur.fetchall()
    finally:
        cn.close()
    return [dict(zip(columnas, filas)) for filas in filas]