import json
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
    "WEB_ESTADO_DIR",
):
    os.environ.setdefault(variable, "prueba")

from fastapi.testclient import TestClient

from api.main import app
from api.servicios.trabajos import MotorTrabajos, TrabajoInvalido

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
    base = Path(temporal) / "trabajos"
    motor = MotorTrabajos(base, max_ligeros=2, max_pesados=1, ttl_horas=24)

    # --- Trabajo exitoso: log, progreso, resumen, archivos y descarga --------
    def basico(ctx, parametros):
        ctx.log(f"valor={parametros['valor']}")
        (ctx.salida / "reporte.xlsx").write_bytes(b"datos")
        ctx.progreso(1, 1, "clave")
        ctx.resumen({"OK": 1})
        return {"archivos": 1}

    motor.registrar("basico", basico)
    creado = motor.crear("basico", {"valor": "x"})
    datos = esperar(motor, creado["id"])

    assert datos["tipo"] == "basico"
    assert datos["estado"] == "completado"
    assert datos["iniciado_en"] and datos["terminado_en"]
    assert datos["progreso"] == {"actual": 1, "total": 1, "unidad": "clave"}
    assert datos["resumen"] == {"OK": 1}
    assert datos["resultado"] == {"archivos": 1}
    assert datos["error"] is None

    lineas, siguiente = motor.leer_log(creado["id"], 0)
    assert lineas[0].endswith("Trabajo iniciado")
    assert any("valor=x" in linea for linea in lineas)
    assert siguiente == len(lineas)
    assert motor.leer_log(creado["id"], siguiente) == ([], siguiente)

    assert motor.archivos(creado["id"]) == [{"nombre": "reporte.xlsx", "tamano": 5}]

    ruta, nombre = motor.preparar_descarga(creado["id"])
    assert nombre == "reporte.xlsx"
    assert ruta.read_bytes() == b"datos"

    # Varios archivos => ZIP con las rutas relativas.
    (base / creado["id"] / "salida" / "Suscriptor 5").mkdir()
    (base / creado["id"] / "salida" / "Suscriptor 5" / "segundo.xlsx").write_bytes(b"b")
    ruta, nombre = motor.preparar_descarga(creado["id"])
    assert nombre.endswith(".zip")
    with zipfile.ZipFile(ruta) as paquete:
        assert sorted(paquete.namelist()) == ["Suscriptor 5/segundo.xlsx", "reporte.xlsx"]

    # --- Cancelación cooperativa --------------------------------------------
    iniciado = threading.Event()

    def largo(ctx, parametros):
        iniciado.set()
        while not ctx.cancelado():
            time.sleep(0.01)
        ctx.log("detenido por cancelacion")

    motor.registrar("largo", largo)
    creado = motor.crear("largo", {})
    assert iniciado.wait(2), "El trabajo largo no arrancó"

    cancelado = motor.cancelar(creado["id"])
    assert cancelado["estado"] == "cancelado"

    limite = time.time() + 2
    while time.time() < limite:
        texto = "\n".join(motor.leer_log(creado["id"], 0)[0])
        if "detenido por cancelacion" in texto:
            break
        time.sleep(0.02)
    assert "detenido por cancelacion" in texto
    assert motor.detalle(creado["id"])["estado"] == "cancelado"

    # --- Fallo ---------------------------------------------------------------
    def falla(ctx, parametros):
        ctx.log("antes del error")
        raise ValueError("boom")

    motor.registrar("falla", falla)
    creado = motor.crear("falla", {})
    datos = esperar(motor, creado["id"])

    assert datos["estado"] == "fallido"
    assert datos["error"] == "boom"
    texto = "\n".join(motor.leer_log(creado["id"], 0)[0])
    assert "antes del error" in texto
    assert "ValueError: boom" in texto

    # --- Reanudación manual --------------------------------------------------
    intentos = {"n": 0}

    def intermitente(ctx, parametros):
        intentos["n"] += 1
        if intentos["n"] == 1:
            ctx.progreso(1, 2, "clave")
            (ctx.salida / "parcial.xlsx").write_bytes(b"parcial")
            ctx.log("caido")
            raise ValueError("vpn caida")
        ctx.progreso(2, 2, "clave")
        (ctx.salida / "final.xlsx").write_bytes(b"final")
        ctx.log("terminado")

    motor.registrar("intermitente", intermitente, reanudable=True)
    creado = motor.crear("intermitente", {})
    assert esperar(motor, creado["id"])["estado"] == "fallido"
    reanudado = motor.reanudar(creado["id"])
    assert reanudado["estado"] == "pendiente"
    assert reanudado["error"] is None
    assert reanudado["terminado_en"] is None
    assert esperar(motor, creado["id"])["estado"] == "completado"
    assert motor.detalle(creado["id"])["progreso"]["actual"] == 2
    texto = "\n".join(motor.leer_log(creado["id"], 0)[0])
    assert "Reanudado manualmente" in texto
    assert sorted(a["nombre"] for a in motor.archivos(creado["id"])) == [
        "final.xlsx", "parcial.xlsx",
    ]

    motor.registrar("no-reanudable", basico)
    creado = motor.crear("no-reanudable", {"valor": "x"})
    esperar(motor, creado["id"])
    try:
        motor.reanudar(creado["id"])
    except TrabajoInvalido:
        pass
    else:
        raise AssertionError("Un tipo no reanudable no debía reanudarse")

    # --- Tipo inválido -------------------------------------------------------
    try:
        motor.crear("no-existe", {})
    except TrabajoInvalido:
        pass
    else:
        raise AssertionError("Un tipo no registrado debía fallar")

    # --- Cola pesada: un solo trabajo a la vez -------------------------------
    estado_pesado = {"activos": 0, "maximo": 0}
    candado = threading.Lock()

    def pesado(ctx, parametros):
        with candado:
            estado_pesado["activos"] += 1
            estado_pesado["maximo"] = max(estado_pesado["maximo"], estado_pesado["activos"])
        time.sleep(0.15)
        with candado:
            estado_pesado["activos"] -= 1

    motor.registrar("pesado", pesado, pesado=True)
    primero = motor.crear("pesado", {})
    segundo = motor.crear("pesado", {})
    esperar(motor, primero["id"])
    esperar(motor, segundo["id"])
    assert estado_pesado["maximo"] == 1

    # --- Persistencia entre reinicios ---------------------------------------
    otro = MotorTrabajos(base, max_ligeros=1, max_pesados=1, ttl_horas=24)
    assert otro.detalle(primero["id"])["estado"] == "completado"
    otro.detener()

    # --- TTL -----------------------------------------------------------------
    viejo = base / ("a" * 32)
    viejo.mkdir()
    (viejo / "trabajo.json").write_text(
        json.dumps({
            "id": "a" * 32, "tipo": "x", "parametros": {}, "estado": "completado",
            "creado_en": "2020-01-01T00:00:00+00:00",
            "terminado_en": "2020-01-01T00:00:00+00:00",
        }),
        encoding="utf-8",
    )
    motor.limpiar_antiguos()
    assert not viejo.exists()

    # --- API -----------------------------------------------------------------
    app.state.motor = motor
    cliente = TestClient(app)

    respuesta = cliente.post("/api/trabajos", json={"tipo": "basico", "parametros": {"valor": "api"}})
    assert respuesta.status_code == 201
    id_api = respuesta.json()["id"]

    limite = time.time() + 5
    while time.time() < limite:
        detalle = cliente.get(f"/api/trabajos/{id_api}").json()
        if detalle["estado"] in TERMINALES:
            break
        time.sleep(0.02)
    assert detalle["estado"] == "completado"

    log = cliente.get(f"/api/trabajos/{id_api}/log", params={"desde": 0})
    assert log.status_code == 200
    assert log.json()["siguiente"] == len(log.json()["lineas"])

    archivos = cliente.get(f"/api/trabajos/{id_api}/archivos")
    assert archivos.status_code == 200
    assert archivos.json()["archivos"][0]["nombre"] == "reporte.xlsx"

    descarga = cliente.get(f"/api/trabajos/{id_api}/descarga")
    assert descarga.status_code == 200
    assert descarga.content == b"datos"

    # Reanudado por API.
    motor2 = MotorTrabajos(Path(temporal) / "api_reanudar", max_ligeros=1, max_pesados=1, ttl_horas=24)
    intentos_api = {"n": 0}

    def intermitente_api(ctx, parametros):
        intentos_api["n"] += 1
        if intentos_api["n"] == 1:
            raise ValueError("vpn caida")
        ctx.resumen({"ok": 1})

    motor2.registrar("intermitente", intermitente_api, reanudable=True)
    motor2.registrar("basico", basico)
    app.state.motor = motor2
    cliente2 = TestClient(app)
    creado = cliente2.post("/api/trabajos", json={"tipo": "intermitente"}).json()["id"]
    limite = time.time() + 5
    detalle = None
    while time.time() < limite:
        detalle = cliente2.get(f"/api/trabajos/{creado}").json()
        if detalle["estado"] in TERMINALES:
            break
        time.sleep(0.02)
    assert detalle["estado"] == "fallido"
    reanudado = cliente2.post(f"/api/trabajos/{creado}/reanudar")
    assert reanudado.status_code == 200
    assert reanudado.json()["estado"] == "pendiente"
    limite = time.time() + 5
    while time.time() < limite:
        detalle = cliente2.get(f"/api/trabajos/{creado}").json()
        if detalle["estado"] == "completado":
            break
        time.sleep(0.02)
    assert detalle["estado"] == "completado"
    assert detalle["resumen"] == {"ok": 1}

    creado = cliente2.post("/api/trabajos", json={"tipo": "basico", "parametros": {"valor": "x"}}).json()["id"]
    esperar(motor2, creado)
    assert cliente2.post(f"/api/trabajos/{creado}/reanudar").status_code == 400
    assert cliente2.post("/api/trabajos/no-existe/reanudar").status_code == 404

    app.state.motor = motor
    cliente = TestClient(app)

    assert cliente.post("/api/trabajos", json={"tipo": "no-existe"}).status_code == 400
    assert cliente.get("/api/trabajos/no-existe").status_code == 404
    assert cliente.get("/api/trabajos/../trabajo.json").status_code == 404

    # --- Resumen por suscriptor ---------------------------------------------
    (base / id_api / "progreso.json").write_text(
        json.dumps({
            "por_suscriptor": {"5": {"OK": 2, "NOT FOUND": 1}, "6": {"OK": 1}},
            "por_suscriptor_mes": {
                "5": {"2": {"OK": 2, "NOT FOUND": 1}},
                "6": {"3": {"OK": 1}},
            },
        }),
        encoding="utf-8",
    )
    esperado = {
        "por_suscriptor": {"5": {"OK": 2, "NOT FOUND": 1}, "6": {"OK": 1}},
        "por_suscriptor_mes": {
            "5": {"2": {"OK": 2, "NOT FOUND": 1}},
            "6": {"3": {"OK": 1}},
        },
    }
    assert motor.resumen_suscriptores(id_api) == esperado
    respuesta = cliente.get(f"/api/trabajos/{id_api}/resumen-suscriptores")
    assert respuesta.status_code == 200
    assert respuesta.json() == esperado
    assert cliente.get("/api/trabajos/no-existe/resumen-suscriptores").status_code == 404

    sin_detalle = motor.crear("basico", {"valor": "sin-detalle"})["id"]
    esperar(motor, sin_detalle)
    vacio = {"por_suscriptor": {}, "por_suscriptor_mes": {}}
    assert motor.resumen_suscriptores(sin_detalle) == vacio
    assert cliente.get(f"/api/trabajos/{sin_detalle}/resumen-suscriptores").json() == vacio

    motor.detener()

print("Verificación de trabajos OK")
