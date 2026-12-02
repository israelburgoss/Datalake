import os
import sys
from pathlib import Path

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

from src import data_lake

clave_normal = "05022026" + "01" + "0992106891001" + "1" * 26
clave_firmada = "06022026" + "02" + "0992106891001" + "2" * 26

assert len(clave_normal) == 49
assert len(clave_firmada) == 49

datos = data_lake.desglosar(clave_normal)
carpeta = data_lake.ruta_carpeta("40", datos)
firmado = data_lake.ruta_carpeta_firmado("40", datos)

assert carpeta == "40/0992106891001/2026/02/05/01"
assert firmado == "40/0992106891001/2026/02/05/01_FIRMADO"

llamadas = []


def listar_solo(prefijo_esperado):
    def falso(prefijo):
        llamadas.append(prefijo)
        return [prefijo + ".xml"] if prefijo == prefijo_esperado else []
    return falso


esperado_normal = carpeta + "/" + clave_normal
data_lake.listar_nombres = listar_solo(esperado_normal)

assert data_lake.existe_comprobante("40", clave_normal) is True
assert llamadas[-1] == esperado_normal

data_lake.listar_nombres = listar_solo("no-existe")
assert data_lake.existe_comprobante("40", clave_normal) is False
assert llamadas[-1] == esperado_normal

datos_firmado = data_lake.desglosar(clave_firmada)
esperado_firmado = data_lake.ruta_carpeta_firmado("40", datos_firmado) + "/" + clave_firmada

assert "_FIRMADO/" in esperado_firmado

data_lake.listar_nombres = listar_solo(esperado_firmado)
assert data_lake.existe_comprobante_firmado("40", clave_firmada) is True
assert llamadas[-1] == esperado_firmado

# La búsqueda normal no debe encontrar lo que está solo en la carpeta firmada.
data_lake.listar_nombres = listar_solo(esperado_firmado)
assert data_lake.existe_comprobante("40", clave_firmada) is False
assert llamadas[-1] == data_lake.ruta_carpeta("40", datos_firmado) + "/" + clave_firmada

print("Verificación de Data Lake OK")
