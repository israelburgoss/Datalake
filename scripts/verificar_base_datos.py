import os
import sys
from pathlib import Path
from unittest.mock import patch

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

for variable in (
    "SQL_SERVER",
    "SQL_USER",
    "SQL_PASSWORD",
    "SQL_DATABASE",
    "DL_ACCOUNT_URL",
    "DL_FILESYSTEM",
    "DL_SAS_TOKEN",
    "RUTA_SALIDA",
):
    os.environ.setdefault(variable, "prueba")

import src.base_datos as base_datos
from src.config import SQL_DATABASE


class CursorFalso:
    def __init__(self, descripcion=(), filas=()):
        self.sentencias = []
        self.parametros = []
        self.description = descripcion
        self.filas = list(filas)

    def execute(self, sql, *parametros):
        self.sentencias.append(sql)
        self.parametros.append(parametros)

    def fetchone(self):
        return self.filas.pop(0) if self.filas else None

    def fetchall(self):
        filas, self.filas = self.filas, []
        return filas

    def close(self):
        pass


class ConexionFalsa:
    def __init__(self, cursor_falso=None):
        self.cursor_falso = cursor_falso or CursorFalso()
        self.cerrada = False

    def cursor(self):
        return self.cursor_falso

    def close(self):
        self.cerrada = True


conexion = ConexionFalsa()
with patch.object(base_datos.pyodbc, "connect", return_value=conexion) as conectar:
    devuelta = base_datos.conectarbase(SQL_DATABASE)

assert devuelta is conexion
assert conexion.cursor_falso.sentencias == ["SET ARITHABORT ON"]
assert conectar.call_args.args[0] == base_datos.cadena_conexion(SQL_DATABASE)
assert conectar.call_args.kwargs.get("readonly") is True

# --- Fase 3: consulta del comprobante a enviar ---
from datetime import datetime

clave = "0912202607099037901700120010042013511570000000111"
fila = (clave, "0990017514001", datetime(2026, 12, 9))

cursor = CursorFalso(
    descripcion=[("CLAVE_ACCESO",), ("RUC_DESTINATARIO",), ("FECHA_EMISION",)],
    filas=[fila],
)
conexion = ConexionFalsa(cursor)
with patch.object(base_datos, "conectarbase", return_value=conexion) as conectar:
    comprobante = base_datos.obtener_comprobante_envio("16", clave, SQL_DATABASE)

assert comprobante == {
    "CLAVE_ACCESO": clave,
    "RUC_DESTINATARIO": "0990017514001",
    "FECHA_EMISION": datetime(2026, 12, 9),
}
assert conectar.call_args.args == (SQL_DATABASE,)
assert cursor.sentencias == [base_datos.CONSULTA_ENVIO]
assert cursor.parametros == [("16", clave)]
assert conexion.cerrada

# Filtra por el origen, el estado y el suscriptor de los datos del comprobante.
assert "ORIGEN_INI = 'SRI'" in base_datos.CONSULTA_ENVIO
assert "ESTADO = 'VAS'" in base_datos.CONSULTA_ENVIO
assert "GDC.ID_SUSCRIPTOR = ?" in base_datos.CONSULTA_ENVIO
assert "FE_COMPROBANTES_PROVEEDOR" in base_datos.CONSULTA_ENVIO

# La consulta de pendientes no se toca.
assert "FE_COMPROBANTES_PROC_IND" in base_datos.CONSULTA_PENDIENTES
assert "ENVIADO_DATALAKE" in base_datos.CONSULTA_PENDIENTES

# Sin fila, devuelve None.
cursor = CursorFalso(descripcion=[("CLAVE_ACCESO",)], filas=[])
with patch.object(base_datos, "conectarbase", return_value=ConexionFalsa(cursor)):
    assert base_datos.obtener_comprobante_envio("16", clave, SQL_DATABASE) is None

# --- Rango de días: todas las claves VAS del suscriptor ---
otra = "0912202607099037901700120010042013516420000000116"
cursor = CursorFalso(
    descripcion=[("CLAVE_ACCESO",), ("RUC_DESTINATARIO",), ("FECHA_EMISION",)],
    filas=[fila, (otra, "0990017514001", datetime(2026, 12, 9))],
)
conexion = ConexionFalsa(cursor)
with patch.object(base_datos, "conectarbase", return_value=conexion) as conectar:
    comprobantes = base_datos.obtener_comprobantes_envio(
        "16", "2026-12-09", "2026-12-09", SQL_DATABASE
    )

assert [c["CLAVE_ACCESO"] for c in comprobantes] == [clave, otra]
assert all(c["RUC_DESTINATARIO"] == "0990017514001" for c in comprobantes)
assert conectar.call_args.args == (SQL_DATABASE,)
assert cursor.sentencias == [base_datos.CONSULTA_ENVIO_RANGO]
assert cursor.parametros == [("16", "2026-12-09", "2026-12-09")]
assert conexion.cerrada

# El rango incluye el día completo y no lleva TOP.
assert "TOP" not in base_datos.CONSULTA_ENVIO_RANGO
assert "SFCP.FECHA_EMISION >= ?" in base_datos.CONSULTA_ENVIO_RANGO
assert "SFCP.FECHA_EMISION < DATEADD(day, 1, ?)" in base_datos.CONSULTA_ENVIO_RANGO
assert "ORIGEN_INI = 'SRI'" in base_datos.CONSULTA_ENVIO_RANGO
assert "ESTADO = 'VAS'" in base_datos.CONSULTA_ENVIO_RANGO

# Un rango sin comprobantes devuelve una lista vacía.
cursor = CursorFalso(descripcion=[("CLAVE_ACCESO",)], filas=[])
with patch.object(base_datos, "conectarbase", return_value=ConexionFalsa(cursor)):
    assert base_datos.obtener_comprobantes_envio(
        "16", "2026-12-01", "2026-12-31", SQL_DATABASE
    ) == []

print("Verificación de conexión SQL OK")
