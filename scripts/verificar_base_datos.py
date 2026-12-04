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
    def __init__(self):
        self.sentencias = []

    def execute(self, sql, *parametros):
        self.sentencias.append(sql)

    def close(self):
        pass


class ConexionFalsa:
    def __init__(self):
        self.cursor_falso = CursorFalso()

    def cursor(self):
        return self.cursor_falso

    def close(self):
        pass


conexion = ConexionFalsa()
with patch.object(base_datos.pyodbc, "connect", return_value=conexion) as conectar:
    devuelta = base_datos.conectarbase(SQL_DATABASE)

assert devuelta is conexion
assert conexion.cursor_falso.sentencias == ["SET ARITHABORT ON"]
assert conectar.call_args.args[0] == base_datos.cadena_conexion(SQL_DATABASE)
assert conectar.call_args.kwargs.get("readonly") is True

print("Verificación de conexión SQL OK")
