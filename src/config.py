import os
from pathlib import Path

from dotenv import load_dotenv
import pyodbc

load_dotenv(override=True)

SQL_SERVER = os.getenv("SQL_SERVER")
SQL_USER = os.getenv("SQL_USER")
SQL_PASSWORD = os.getenv("SQL_PASSWORD")
SQL_DATABASE = os.getenv("SQL_DATABASE")
DL_ACCOUNT_URL = os.getenv("DL_ACCOUNT_URL")
DL_FILESYSTEM = os.getenv("DL_FILESYSTEM")
DL_SAS_TOKEN = os.getenv("DL_SAS_TOKEN")
DL_ACCOUNT_URL_2 = os.getenv("DL_ACCOUNT_URL_2")
DL_FILESYSTEM_2 = os.getenv("DL_FILESYSTEM_2")
DL_SAS_TOKEN_2 = os.getenv("DL_SAS_TOKEN_2")
RUTA_SALIDA = os.getenv("RUTA_SALIDA")

WEB_HOST = os.getenv("WEB_HOST", "127.0.0.1")
WEB_PORT = int(os.getenv("WEB_PORT", "8000"))
WEB_ESTADO_DIR = Path(
    os.getenv(
        "WEB_ESTADO_DIR",
        str(Path(__file__).resolve().parent.parent / "estado" / "web" / "trabajos"),
    )
)
WEB_MAX_LIGEROS = int(os.getenv("WEB_MAX_LIGEROS", "2"))
WEB_MAX_PESADOS = int(os.getenv("WEB_MAX_PESADOS", "1"))
WEB_TTL_HORAS = float(os.getenv("WEB_TTL_HORAS", "24"))

ANIO_PROCESO = 2026

_VARIABLES = {
    "SQL_SERVER": SQL_SERVER,
    "SQL_USER": SQL_USER,
    "SQL_PASSWORD": SQL_PASSWORD,
    "SQL_DATABASE": SQL_DATABASE,
    "DL_ACCOUNT_URL": DL_ACCOUNT_URL,
    "DL_FILESYSTEM": DL_FILESYSTEM,
    "DL_TOKEN": DL_SAS_TOKEN,
    "RUTA_SALIDA": RUTA_SALIDA,
}

BASES_PERMITIDAS = {
    SQL_DATABASE
}

_faltantes = [nombre for nombre, valor in _VARIABLES.items() if not valor]

if _faltantes:
    raise SystemExit("Faltan variables en el archivo .env: " + ", ".join(_faltantes))

SQL_CONN_BASE = (
    "DRIVER={ODBC Driver 18 for SQL SERVER};"
    f"SERVER={SQL_SERVER};"
    f"UID={SQL_USER};"
    f"PWD={{{SQL_PASSWORD}}};"
    "ENCRYPT=yes;"
    "TrustServerCertificate=no;"
)

def cadena_conexion(nombre_base:str) -> str:
    if nombre_base not in BASES_PERMITIDAS:
        raise ValueError("Nombre de base de datos no permitido")

    return SQL_CONN_BASE + "DATABASE=" + nombre_base + ";"