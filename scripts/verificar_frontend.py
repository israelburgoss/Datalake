import json
import os
import re
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
FRONTEND = RAIZ / "frontend"
DIST = FRONTEND / "dist" / "frontend" / "browser"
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

# El build es la verificación real: tipos, plantillas y presupuestos.
npm = "npm.cmd" if os.name == "nt" else "npm"
resultado = subprocess.run(
    [npm, "run", "build"],
    cwd=FRONTEND,
    capture_output=True,
    text=True,
    encoding="utf-8",
    errors="replace",
)
assert resultado.returncode == 0, resultado.stderr or resultado.stdout

indice = DIST / "index.html"
assert indice.is_file(), "El build no generó index.html"
html = indice.read_text(encoding="utf-8")
assert "<app-root>" in html
assert "<title>Datalake</title>" in html

for script in re.findall(r'src="([^"]+\.js)"', html):
    assert (DIST / script.lstrip("/")).is_file(), f"Falta {script}"

bundle = "".join(
    (DIST / script.lstrip("/")).read_text(encoding="utf-8")
    for script in re.findall(r'src="([^"]+\.js)"', html)
)
assert "Enviar XML" in bundle
assert "Por rango" in bundle

app_ts = (FRONTEND / "src" / "app" / "app.ts").read_text(encoding="utf-8")
assert "['completo', 'envio']" in app_ts

proxy = json.loads((FRONTEND / "proxy.conf.json").read_text(encoding="utf-8"))
assert proxy["/api"]["target"] == "http://127.0.0.1:8000"

from fastapi.testclient import TestClient

from api.main import app

cliente = TestClient(app)

raiz = cliente.get("/")
assert raiz.status_code == 200
assert "text/html" in raiz.headers["content-type"]
assert "<app-root>" in raiz.text

salud = cliente.get("/api/salud")
assert salud.status_code == 200
assert salud.json()["estado"] == "ok"

print("Verificación de frontend OK")
