import os
import sys
import tempfile
import threading
import time
import zipfile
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
from openpyxl import Workbook, load_workbook

import src.claves_manuales as dominio
from api.main import app
from api.servicios import analisis_archivo
from api.servicios.trabajos import MotorTrabajos

clave_ok = "05022026" + "01" + "0992106891001" + "1" * 26
clave_firmada = "06022026" + "01" + "0992106891001" + "2" * 26
clave_ausente = "07022026" + "01" + "0992106891001" + "3" * 26
clave_invalida = "12345"

dominio.existe_comprobante = lambda id_suscriptor, clave: clave == clave_ok
dominio.existe_comprobante_firmado = lambda id_suscriptor, clave: clave == clave_firmada

TERMINALES = {"completado", "fallido", "cancelado"}


def esperar(motor, id_trabajo, timeout=5.0):
    limite = time.time() + timeout
    while time.time() < limite:
        datos = motor.detalle(id_trabajo)
        if datos["estado"] in TERMINALES:
            return datos
        time.sleep(0.02)
    raise AssertionError(f"El trabajo {id_trabajo} no terminó")


with tempfile.TemporaryDirectory() as temporal:
    temporal = Path(temporal)
    motor = MotorTrabajos(temporal / "trabajos", max_ligeros=1, max_pesados=1, ttl_horas=24)
    motor.registrar("archivo", analisis_archivo.ejecutar)

    # --- .txt con varios suscriptores y todos los estados --------------------
    contenido = (
        f"5\t{clave_ok}\n"
        f"5\t{clave_firmada}\n"
        f"33\t{clave_ausente}\n"
        f"33\t{clave_invalida}\n"
    ).encode("utf-8")

    creado = motor.crear(
        "archivo",
        {"archivo": "lote.txt", "id_suscriptor": None},
        archivos_entrada={"lote.txt": contenido},
    )
    datos = esperar(motor, creado["id"])

    assert datos["estado"] == "completado"
    assert datos["resumen"] == {
        "OK": 1, "OK-FIRMADO": 1, "NOT FOUND": 1, "INVALIDA": 1,
    }
    assert datos["resultado"]["total"] == 4
    assert len(datos["resultado"]["archivos"]) == 2

    archivos = motor.archivos(creado["id"])
    assert len(archivos) == 2
    assert all(a["nombre"].startswith("Suscriptor ") for a in archivos)

    texto = "\n".join(motor.leer_log(creado["id"], 0)[0])
    assert "Cola: 4 claves, 2 suscriptores" in texto
    assert clave_ok not in texto
    assert clave_ok[:8] in texto

    reporte_5 = next((temporal / "trabajos" / creado["id"] / "salida" / "Suscriptor 5").glob("*.xlsx"))
    libro = load_workbook(reporte_5)
    hoja = libro["Claves"]
    assert hoja.cell(2, 2).value == clave_ok
    assert hoja.cell(2, 5).value == "OK"
    assert hoja.cell(3, 2).value == clave_firmada
    assert hoja.cell(3, 5).value == "OK-FIRMADO"
    libro.close()

    ruta, nombre = motor.preparar_descarga(creado["id"])
    assert nombre.endswith(".zip")
    with zipfile.ZipFile(ruta) as paquete:
        assert len(paquete.namelist()) == 2

    # --- .xlsx de entrada -----------------------------------------------------
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Lote"
    hoja.append(["ID_SUSCRIPTOR", "CLAVE DE ACCESO"])
    hoja.append([5, clave_ok])
    hoja.append([33, clave_ausente])
    entrada = temporal / "entrada.xlsx"
    libro.save(entrada)
    libro.close()

    creado_xlsx = motor.crear(
        "archivo",
        {"archivo": "entrada.xlsx"},
        archivos_entrada={"entrada.xlsx": entrada.read_bytes()},
    )
    datos = esperar(motor, creado_xlsx["id"])
    assert datos["estado"] == "completado"
    assert datos["resumen"] == {"OK": 1, "NOT FOUND": 1}

    # --- Cancelación entre claves --------------------------------------------
    original = analisis_archivo.clasificar
    iniciado = threading.Event()

    def lenta(id_suscriptor, clave):
        iniciado.set()
        time.sleep(0.2)
        return {"clave": clave, "ruc": "-", "id": id_suscriptor, "estado": "OK"}

    analisis_archivo.clasificar = lenta
    creado_lento = motor.crear(
        "archivo",
        {"archivo": "lento.txt"},
        archivos_entrada={"lento.txt": f"5\t{clave_ok}\n".encode("utf-8")},
    )
    assert iniciado.wait(2), "El worker lento no arrancó"
    motor.cancelar(creado_lento["id"])

    limite = time.time() + 2
    texto = ""
    while time.time() < limite:
        texto = "\n".join(motor.leer_log(creado_lento["id"], 0)[0])
        if "Cancelado antes de guardar" in texto:
            break
        time.sleep(0.02)

    assert "Cancelado antes de guardar" in texto
    assert motor.detalle(creado_lento["id"])["estado"] == "cancelado"
    assert motor.archivos(creado_lento["id"]) == []
    analisis_archivo.clasificar = original

    # --- API multipart -------------------------------------------------------
    app.state.motor = motor
    cliente = TestClient(app)

    respuesta = cliente.post(
        "/api/trabajos/archivo",
        files={"archivo": ("api.txt", f"5\t{clave_ok}\n33\t{clave_ausente}\n".encode("utf-8"), "text/plain")},
    )
    assert respuesta.status_code == 201
    id_api = respuesta.json()["id"]

    limite = time.time() + 5
    while time.time() < limite:
        detalle = cliente.get(f"/api/trabajos/{id_api}").json()
        if detalle["estado"] in TERMINALES:
            break
        time.sleep(0.02)
    assert detalle["estado"] == "completado"
    assert detalle["resumen"] == {"OK": 1, "NOT FOUND": 1}

    assert cliente.get(f"/api/trabajos/{id_api}/descarga").status_code == 200

    # Sin ID, solo clave => 400.
    assert cliente.post(
        "/api/trabajos/archivo",
        files={"archivo": ("sin_id.txt", clave_ok.encode("utf-8"), "text/plain")},
    ).status_code == 400

    # Con ID por formulario sí se acepta.
    respuesta = cliente.post(
        "/api/trabajos/archivo",
        data={"id_suscriptor": "5"},
        files={"archivo": ("con_id.txt", clave_ok.encode("utf-8"), "text/plain")},
    )
    assert respuesta.status_code == 201
    esperar(motor, respuesta.json()["id"])

    # Validaciones de entrada.
    assert cliente.post(
        "/api/trabajos/archivo",
        files={"archivo": ("lote.csv", b"5;clave", "text/csv")},
    ).status_code == 400
    assert cliente.post(
        "/api/trabajos/archivo",
        files={"archivo": ("vacio.txt", b"", "text/plain")},
    ).status_code == 400
    assert cliente.post(
        "/api/trabajos/archivo",
        data={"id_suscriptor": "abc"},
        files={"archivo": ("lote.txt", f"5\t{clave_ok}\n".encode("utf-8"), "text/plain")},
    ).status_code == 400

    demasiadas = "".join(f"5\t{clave_ok}\n" for _ in range(501)).encode("utf-8")
    assert cliente.post(
        "/api/trabajos/archivo",
        files={"archivo": ("muchas.txt", demasiadas, "text/plain")},
    ).status_code == 400

    assert cliente.post(
        "/api/trabajos/archivo",
        files={"archivo": ("grande.txt", b"x" * (5 * 1024 * 1024 + 1), "text/plain")},
    ).status_code == 413

    motor.detener()

print("Verificación de análisis por archivo OK")
