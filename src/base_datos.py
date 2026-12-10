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

CONSULTA_ENVIO = """
SELECT TOP 1
    SFCP.CLAVE_ACCESO,
    SFCP.RUC_DESTINATARIO,
    SFCP.FECHA_EMISION
FROM SEED_BILLING.dbo.FE_COMPROBANTES_PROVEEDOR SFCP WITH (NOLOCK)
INNER JOIN SEED_BILLING.dbo.GE_DATOS_COMPANIAS GDC WITH (NOLOCK)
    ON SFCP.RUC_DESTINATARIO = GDC.IDENTIFICACION
   AND GDC.ID_SUSCRIPTOR = SFCP.ID_SUSCRIPTOR
WHERE GDC.ID_SUSCRIPTOR = ?
  AND SFCP.CLAVE_ACCESO = ?
  AND SFCP.ORIGEN_INI = 'SRI'
  AND SFCP.ESTADO = 'VAS';
"""

CONSULTA_ENVIO_RANGO = """
SELECT
    SFCP.CLAVE_ACCESO,
    SFCP.RUC_DESTINATARIO,
    SFCP.FECHA_EMISION
FROM SEED_BILLING.dbo.FE_COMPROBANTES_PROVEEDOR SFCP WITH (NOLOCK)
INNER JOIN SEED_BILLING.dbo.GE_DATOS_COMPANIAS GDC WITH (NOLOCK)
    ON SFCP.RUC_DESTINATARIO = GDC.IDENTIFICACION
   AND GDC.ID_SUSCRIPTOR = SFCP.ID_SUSCRIPTOR
WHERE GDC.ID_SUSCRIPTOR = ?
  AND SFCP.FECHA_EMISION >= ?
  AND SFCP.FECHA_EMISION < DATEADD(day, 1, ?)
  AND SFCP.ORIGEN_INI = 'SRI'
  AND SFCP.ESTADO = 'VAS'
ORDER BY SFCP.FECHA_EMISION, SFCP.CLAVE_ACCESO;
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

def obtener_comprobante_envio(id_suscriptor:str, clave: str, nombre_base:str) -> dict | None:
    cn = conectarbase(nombre_base)
    try:
        cur = cn.cursor()
        cur.execute(CONSULTA_ENVIO, id_suscriptor, clave)
        columnas = [col[0] for col in cur.description]
        fila = cur.fetchone()
    finally:
        cn.close()
    return dict(zip(columnas, fila)) if fila else None

def obtener_comprobantes_envio(id_suscriptor:str, desde: str, hasta: str, nombre_base:str) -> list[dict]:
    cn = conectarbase(nombre_base)
    try:
        cur = cn.cursor()
        cur.execute(CONSULTA_ENVIO_RANGO, id_suscriptor, desde, hasta)
        columnas = [col[0] for col in cur.description]
        filas = cur.fetchall()
    finally:
        cn.close()
    return [dict(zip(columnas, fila)) for fila in filas]