import json
import os
import sys
import tempfile
import threading
import time
from datetime import date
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
from openpyxl import load_workbook

from api.main import app
from api.servicios import analisis_completo
from api.servicios.trabajos import MotorTrabajos
from src.exportar_excel import MESES
from src.fechas import meses_disponibles

clave_ok = "05022026" + "01" + "0992106891001" + "1" * 26

hoy = date.today()
anio = hoy.year - 1  # el año anterior siempre tiene los 12 meses.
todos_meses = list(range(1, 13))

TERMINALES = {"completado", "fallido", "cancelado"}


def esperar(motor, id_trabajo, timeout=15.0):
    limite = time.time() + timeout
    while time.time() < limite:
        datos = motor.detalle(id_trabajo)
        if datos["estado"] in TERMINALES:
            return datos
        time.sleep(0.02)
    raise AssertionError(f"El trabajo {id_trabajo} no terminó")


def claves_falsas(id_suscriptor, inicio, fin, base_datos):
    if inicio.endswith("-01"):
        return [{"CLAVE_ACCESO": clave_ok}]
    return []


analisis_completo.SUSCRIPTORES = ["40", "41"]
analisis_completo.existe_comprobante = lambda id_suscriptor, clave: True
analisis_completo.existe_comprobante_firmado = lambda id_suscriptor, clave: False
analisis_completo.obtener_claves_pendientes = claves_falsas

assert meses_disponibles(anio) == todos_meses

meses_actuales = meses_disponibles(hoy.year, hoy)
if meses_actuales:
    assert analisis_completo.preparar_parametros({"anio": hoy.year}) == (
        hoy.year,
        meses_actuales,
    )
assert 1 not in meses_actuales
assert hoy.month not in meses_actuales

with tempfile.TemporaryDirectory() as temporal:
    base = Path(temporal) / "trabajos"
    motor = MotorTrabajos(base, max_ligeros=1, max_pesados=1, ttl_horas=24)
    motor.registrar("completo", analisis_completo.ejecutar, pesado=True, reanudable=True)

    # --- Corrida completa -----------------------------------------------------
    creado = motor.crear("completo", {"anio": anio})
    datos = esperar(motor, creado["id"])

    assert datos["estado"] == "completado"
    assert datos["resultado"]["anio"] == anio
    assert datos["resultado"]["meses"] == todos_meses
    assert datos["resultado"]["suscriptores"] == 2
    assert datos["resultado"]["total"] == 24
    assert datos["resultado"]["resumen"] == {"OK": 24}
    assert datos["resultado"]["por_suscriptor"] == {
        "40": {"OK": 12},
        "41": {"OK": 12},
    }
    todos_los_meses = {str(mes): {"OK": 1} for mes in todos_meses}
    assert datos["resultado"]["por_suscriptor_mes"] == {
        "40": todos_los_meses,
        "41": todos_los_meses,
    }
    assert datos["resultado"]["archivos"] == ["Suscriptor 40.xlsx", "Suscriptor 41.xlsx"]

    assert [a["nombre"] for a in motor.archivos(creado["id"])] == [
        "Suscriptor 40.xlsx",
        "Suscriptor 41.xlsx",
    ]

    libro = load_workbook(base / creado["id"] / "salida" / "Suscriptor 40.xlsx")
    assert libro.sheetnames == MESES
    assert libro["Enero"].cell(3, 2).value == clave_ok
    assert libro["Enero"].cell(3, 4).value == "40"
    assert libro["Enero"].cell(3, 5).value == "OK"
    assert libro["Diciembre"].cell(3, 2).value == clave_ok
    libro.close()

    texto = "\n".join(motor.leer_log(creado["id"], 0)[0])
    assert f"Completo | {anio} | Enero a Diciembre | 2 suscriptores" in texto
    assert "Suscriptor 40" in texto and "Suscriptor 41" in texto
    assert "Mes Enero" in texto
    assert f"Día 01/01/{anio}" in texto
    assert "Enero: OK 1" in texto

    progreso = json.loads(
        (base / creado["id"] / "progreso.json").read_text(encoding="utf-8")
    )
    assert progreso == {
        "completados": ["40", "41"],
        "total": 24,
        "resumen": {"OK": 24},
        "por_suscriptor": {"40": {"OK": 12}, "41": {"OK": 12}},
        "por_suscriptor_mes": {
            "40": todos_los_meses,
            "41": todos_los_meses,
        },
    }

    ruta, nombre = motor.preparar_descarga(creado["id"])
    assert nombre.endswith(".zip")

    # --- Cancelación a mitad de suscriptor ------------------------------------
    iniciado = threading.Event()

    def claves_lentas(id_suscriptor, inicio, fin, base_datos):
        if id_suscriptor == "41":
            iniciado.set()
            time.sleep(0.3)
        return claves_falsas(id_suscriptor, inicio, fin, base_datos)

    analisis_completo.obtener_claves_pendientes = claves_lentas
    creado_2 = motor.crear("completo", {"anio": anio})
    assert iniciado.wait(3), "El segundo suscriptor no arrancó"
    motor.cancelar(creado_2["id"])

    limite = time.time() + 5
    texto_2 = ""
    while time.time() < limite:
        texto_2 = "\n".join(motor.leer_log(creado_2["id"], 0)[0])
        if "Cancelado; se conservan" in texto_2:
            break
        time.sleep(0.02)

    assert "Cancelado; se conservan" in texto_2
    assert motor.detalle(creado_2["id"])["estado"] == "cancelado"
    assert [a["nombre"] for a in motor.archivos(creado_2["id"])] == ["Suscriptor 40.xlsx"]
    progreso_2 = json.loads(
        (base / creado_2["id"] / "progreso.json").read_text(encoding="utf-8")
    )
    assert progreso_2["completados"] == ["40"]
    assert progreso_2["total"] == 12
    assert progreso_2["por_suscriptor"] == {"40": {"OK": 12}}
    assert progreso_2["por_suscriptor_mes"] == {"40": todos_los_meses}

    motor.detener(esperar=True)

    # Simular un reinicio: el trabajo quedó "ejecutando" y hay uno no reanudable.
    ruta_trabajo = base / creado_2["id"] / "trabajo.json"
    datos = json.loads(ruta_trabajo.read_text(encoding="utf-8"))
    datos.update(estado="ejecutando", terminado_en=None, error=None)
    ruta_trabajo.write_text(json.dumps(datos), encoding="utf-8")

    falso = base / ("f" * 32)
    falso.mkdir()
    (falso / "trabajo.json").write_text(
        json.dumps({
            "id": "f" * 32,
            "tipo": "archivo",
            "parametros": {},
            "estado": "ejecutando",
            "creado_en": "2026-01-01T00:00:00+00:00",
        }),
        encoding="utf-8",
    )

    procesados = []

    def claves_rapidas(id_suscriptor, inicio, fin, base_datos):
        if inicio.endswith("-01") and id_suscriptor not in procesados:
            procesados.append(id_suscriptor)
        return claves_falsas(id_suscriptor, inicio, fin, base_datos)

    analisis_completo.obtener_claves_pendientes = claves_rapidas

    motor2 = MotorTrabajos(base, max_ligeros=1, max_pesados=1, ttl_horas=24)
    motor2.registrar("archivo", lambda ctx, parametros: None)
    motor2.registrar("completo", analisis_completo.ejecutar, pesado=True, reanudable=True)
    motor2.recuperar()

    datos = esperar(motor2, creado_2["id"])
    assert datos["estado"] == "completado"
    assert datos["resultado"]["suscriptores"] == 2
    assert datos["resultado"]["total"] == 24
    assert datos["resultado"]["resumen"] == {"OK": 24}
    assert datos["resultado"]["por_suscriptor"] == {
        "40": {"OK": 12},
        "41": {"OK": 12},
    }
    assert datos["resultado"]["por_suscriptor_mes"] == {
        "40": todos_los_meses,
        "41": todos_los_meses,
    }
    assert datos["resultado"]["archivos"] == ["Suscriptor 40.xlsx", "Suscriptor 41.xlsx"]
    assert procesados == ["41"]

    texto_2 = "\n".join(motor2.leer_log(creado_2["id"], 0)[0])
    assert "Reanudando: 1 suscriptores ya procesados" in texto_2
    assert "Reanudado tras reinicio del servidor" in texto_2

    falso_datos = motor2.detalle("f" * 32)
    assert falso_datos["estado"] == "fallido"
    assert "Interrumpido por reinicio del servidor" in falso_datos["error"]

    # --- API ------------------------------------------------------------------
    app.state.motor = motor2
    cliente = TestClient(app)

    respuesta = cliente.post("/api/trabajos/completo", json={"anio": anio})
    assert respuesta.status_code == 201
    id_api = respuesta.json()["id"]
    detalle = esperar(motor2, id_api)
    assert detalle["estado"] == "completado"
    assert detalle["resultado"]["suscriptores"] == 2
    assert cliente.get(f"/api/trabajos/{id_api}/descarga").status_code == 200

    assert cliente.post("/api/trabajos/completo", json={"anio": hoy.year + 1}).status_code == 400

    motor2.detener()

print("Verificación de análisis completo OK")
