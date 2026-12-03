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

from fastapi.testclient import TestClient

from api.main import app

cliente = TestClient(app)

respuesta = cliente.get("/api/salud")
assert respuesta.status_code == 200
assert respuesta.json()["estado"] == "ok"

# OpenAPI debe exponer la ruta para probar la API sin Angular.
esquema = cliente.get("/openapi.json")
assert esquema.status_code == 200
assert "/api/salud" in esquema.json()["paths"]

print("Verificación de API OK")
