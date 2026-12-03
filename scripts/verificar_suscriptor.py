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
from api.servicios import analisis_suscriptor
from api.servicios.trabajos import MotorTrabajos
from src.clave_acceso import desglosar
from src.exportar_excel import MESES
from src.fechas import meses_disponibles

clave_ok = "05022026" + "01" + "0992106891001" + "1" * 26
clave_ausente = "07022026" + "01" + "0992106891001" + "3" * 26
clave_invalida = "12345"

hoy = date.today()
anio = hoy.year - 1  # el año anterior siempre tiene los 12 meses.

TERMINALES = {"completado", "fallido", "cancelado"}


def esperar(motor, id_trabajo, timeout=10.0):
    limite = time.time() + timeout
    while time.time() < limite:
        datos = motor.detalle(id_trabajo)
        if datos["estado"] in TERMINALES:
            return datos
        time.sleep(0.02)
    raise AssertionError(f"El trabajo {id_trabajo} no terminó")


assert len(MESES) == 12
assert MESES[10] == "Noviembre" and MESES[11] == "Diciembre"

# --- Meses disponibles --------------------------------------------------------
assert meses_disponibles(2026, date(2026, 12, 2)) == list(range(2, 12))
assert meses_disponibles(2026, date(2026, 3, 15)) == [2]
assert meses_disponibles(2025, date(2026, 3, 15)) == list(range(1, 13))
assert meses_disponibles(2024, date(2026, 3, 15)) == []

meses_actuales = meses_disponibles(hoy.year, hoy)
assert 1 not in meses_actuales
assert hoy.month not in meses_actuales

# --- Validación de parámetros -------------------------------------------------
preparar = analisis_suscriptor.preparar_parametros
assert preparar({"id_suscriptor": "5", "anio": anio, "mes_desde": 2, "mes_hasta": 4}) == (
    "5", anio, [2, 3, 4],
)
assert preparar({"id_suscriptor": "5", "anio": anio, "mes_desde": 2}) == ("5", anio, [2])

for malo in (
    {"id_suscriptor": "abc", "anio": anio, "mes_desde": 1},
    {"id_suscriptor": "5", "anio": hoy.year + 1, "mes_desde": 1},
    {"id_suscriptor": "5", "anio": anio, "mes_desde": 5, "mes_hasta": 2},
    {"id_suscriptor": "5", "anio": anio, "mes_desde": 0},
    {"id_suscriptor": "5", "anio": anio, "mes_desde": 13},
):
    try:
        preparar(malo)
    except ValueError:
        pass
    else:
        raise AssertionError(f"Parámetros inválidos aceptados: {malo}")

for mes in (1, 12):
    try:
        preparar({"id_suscriptor": "5", "anio": hoy.year, "mes_desde": mes})
    except ValueError:
        pass
    else:
        raise AssertionError(f"El mes {mes} del año actual debería estar fuera")

with tempfile.TemporaryDirectory() as temporal:
    temporal = Path(temporal)
    motor = MotorTrabajos(temporal / "trabajos", max_ligeros=1, max_pesados=1, ttl_horas=24)
    motor.registrar("suscriptor", analisis_suscriptor.ejecutar)

    def claves_falsas(id_suscriptor, inicio, fin, base_datos):
        assert id_suscriptor == "5"
        if inicio == f"{anio}-01-01":
            return [{"CLAVE_ACCESO": clave_ok}, {"CLAVE_ACCESO": clave_ausente}]
        if inicio == f"{anio}-01-05":
            return [{"CLAVE_ACCESO": clave_invalida}]
        return []

    analisis_suscriptor.obtener_claves_pendientes = claves_falsas
    analisis_suscriptor.existe_comprobante = lambda id_suscriptor, clave: clave == clave_ok
    analisis_suscriptor.existe_comprobante_firmado = lambda id_suscriptor, clave: False

    # --- Rango de meses -------------------------------------------------------
    creado = motor.crear(
        "suscriptor", {"id_suscriptor": "5", "anio": anio, "mes_desde": 1, "mes_hasta": 2}
    )
    datos = esperar(motor, creado["id"])

    assert datos["estado"] == "completado"
    assert datos["resumen"] == {"OK": 1, "NOT FOUND": 1, "INVALIDA": 1}
    assert datos["resultado"]["meses"] == [1, 2]
    assert datos["resultado"]["total"] == 3
    assert datos["resultado"]["archivos"] == [
        f"reporte_suscriptor5_enero_{anio}.xlsx",
        f"reporte_suscriptor5_febrero_{anio}.xlsx",
    ]

    archivos = motor.archivos(creado["id"])
    assert [a["nombre"] for a in archivos] == [
        f"Suscriptor 5/reporte_suscriptor5_enero_{anio}.xlsx",
        f"Suscriptor 5/reporte_suscriptor5_febrero_{anio}.xlsx",
    ]

    texto = "\n".join(motor.leer_log(creado["id"], 0)[0])
    assert f"Suscriptor 5 | {anio} | Enero a Febrero" in texto
    assert "Mes Enero" in texto and "Mes Febrero" in texto
    assert "Día 01/01/" + str(anio) in texto
    assert clave_ok not in texto
    assert clave_ok[:8] in texto

    enero = temporal / "trabajos" / creado["id"] / "salida" / "Suscriptor 5" / f"reporte_suscriptor5_enero_{anio}.xlsx"
    libro = load_workbook(enero)
    hoja = libro["Enero"]

    assert hoja.cell(3, 1).value.date() == date(anio, 1, 1)
    assert hoja.cell(3, 2).value == clave_ok
    assert hoja.cell(3, 3).value == desglosar(clave_ok)["ruc"]
    assert hoja.cell(3, 4).value == "5"
    assert hoja.cell(3, 5).value == "OK"
    assert hoja.cell(4, 2).value == clave_ausente
    assert hoja.cell(4, 5).value == "NOT FOUND"
    assert hoja.cell(5, 2).value == clave_invalida
    assert hoja.cell(5, 5).value == "INVALIDA"
    assert hoja.cell(6, 1).value.date() == date(anio, 1, 10)
    assert hoja.cell(6, 2).value is None
    libro.close()

    ruta, nombre = motor.preparar_descarga(creado["id"])
    assert nombre.endswith(".zip")

    # --- Diciembre (antes fallaba por la lista de meses) ----------------------
    creado_dic = motor.crear(
        "suscriptor", {"id_suscriptor": "5", "anio": anio, "mes_desde": 12}
    )
    datos = esperar(motor, creado_dic["id"])
    assert datos["estado"] == "completado"
    assert datos["resultado"]["archivos"] == [f"reporte_suscriptor5_diciembre_{anio}.xlsx"]

    diciembre = temporal / "trabajos" / creado_dic["id"] / "salida" / "Suscriptor 5" / f"reporte_suscriptor5_diciembre_{anio}.xlsx"
    libro = load_workbook(diciembre)
    assert libro.sheetnames == ["Diciembre"]
    libro.close()

    # --- Cancelación entre días ----------------------------------------------
    iniciado = threading.Event()

    def lento(id_suscriptor, inicio, fin, base_datos):
        iniciado.set()
        time.sleep(0.3)
        return []

    analisis_suscriptor.obtener_claves_pendientes = lento
    creado_lento = motor.crear(
        "suscriptor", {"id_suscriptor": "5", "anio": anio, "mes_desde": 3, "mes_hasta": 4}
    )
    assert iniciado.wait(2), "La consulta lenta no arrancó"
    motor.cancelar(creado_lento["id"])

    limite = time.time() + 3
    texto = ""
    while time.time() < limite:
        texto = "\n".join(motor.leer_log(creado_lento["id"], 0)[0])
        if "Cancelado antes de guardar" in texto:
            break
        time.sleep(0.02)

    assert "Cancelado antes de guardar" in texto
    assert motor.detalle(creado_lento["id"])["estado"] == "cancelado"
    assert motor.archivos(creado_lento["id"]) == []
    analisis_suscriptor.obtener_claves_pendientes = claves_falsas

    # --- API ------------------------------------------------------------------
    app.state.motor = motor
    cliente = TestClient(app)

    opciones = cliente.get("/api/trabajos/opciones")
    assert opciones.status_code == 200
    assert opciones.json()["suscriptores"] == 118
    anios = {a["anio"]: a["meses"] for a in opciones.json()["anios"]}
    assert anios[hoy.year - 1] == list(range(1, 13))
    if meses_actuales:
        assert anios[hoy.year] == meses_actuales
    else:
        assert hoy.year not in anios

    respuesta = cliente.post(
        "/api/trabajos/suscriptor",
        json={"id_suscriptor": "5", "anio": anio, "mes_desde": 1, "mes_hasta": 1},
    )
    assert respuesta.status_code == 201
    id_api = respuesta.json()["id"]
    detalle = esperar(motor, id_api)
    assert detalle["estado"] == "completado"
    assert detalle["resumen"] == {"OK": 1, "NOT FOUND": 1, "INVALIDA": 1}

    assert cliente.get(f"/api/trabajos/{id_api}/descarga").status_code == 200

    assert cliente.post(
        "/api/trabajos/suscriptor",
        json={"id_suscriptor": "abc", "anio": anio, "mes_desde": 1},
    ).status_code == 400
    assert cliente.post(
        "/api/trabajos/suscriptor",
        json={"id_suscriptor": "5", "anio": hoy.year + 1, "mes_desde": 1},
    ).status_code == 400
    assert cliente.post(
        "/api/trabajos/suscriptor",
        json={"id_suscriptor": "5", "anio": anio, "mes_desde": 5, "mes_hasta": 2},
    ).status_code == 400
    assert cliente.post(
        "/api/trabajos/suscriptor",
        json={"id_suscriptor": "5", "anio": anio, "mes_desde": 0},
    ).status_code == 422

    motor.detener()

print("Verificación de análisis por suscriptor OK")
