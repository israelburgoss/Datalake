import json
import os
import sys
import tempfile
from datetime import datetime, timedelta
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

from src import ciclo, estado, exportar_excel
from src.suscriptores import SUSCRIPTORES

assert len(SUSCRIPTORES) == 89
assert SUSCRIPTORES[0] == "40"
assert SUSCRIPTORES[-1] == "146"
assert len(set(SUSCRIPTORES)) == len(SUSCRIPTORES)

with tempfile.TemporaryDirectory() as temporal:
    estado.RUTA_ESTADO = Path(temporal) / "finalizadas.json"

    assert estado.cargar_finalizadas() == set()

    estado.guardar_finalizadas({"40", "146"})
    assert estado.cargar_finalizadas() == {"40", "146"}
    assert json.loads(estado.RUTA_ESTADO.read_text(encoding="utf-8")) == ["40", "146"]

    assert estado.pendientes({"40", "146"})[0] == "41"
    assert "40" not in estado.pendientes({"40", "146"})
    assert len(estado.pendientes(set())) == 89

    estado.RUTA_ESTADO.write_text("{mal json", encoding="utf-8")
    try:
        estado.cargar_finalizadas()
    except RuntimeError:
        pass
    else:
        raise AssertionError("Un JSON corrupto debía fallar")

llamadas = []


def procesar_falso(id_suscriptor, mes):
    llamadas.append(("procesar", id_suscriptor, mes))
    return []


def guardar_falso(id_suscriptor, mes, resultados):
    llamadas.append(("guardar", id_suscriptor, mes))
    return f"reporte_{mes}"


rutas = ciclo.procesar_meses("40", procesar_falso, guardar_falso)

assert rutas == [f"reporte_{mes}" for mes in range(2, 11)]
assert [mes for accion, _, mes in llamadas if accion == "procesar"] == list(range(2, 11))
assert [mes for accion, _, mes in llamadas if accion == "guardar"] == list(range(2, 11))
assert all(id_suscriptor == "40" for _, id_suscriptor, _ in llamadas)

with tempfile.TemporaryDirectory() as temporal:
    exportar_excel.RUTA_SALIDA = temporal

    ruta = exportar_excel.ruta_archivo("40", 2)

    assert ruta.parent == Path(temporal) / "Suscriptor 40"
    assert ruta.parent.is_dir()
    assert ruta.name == "reporte_suscriptor40_febrero_2026.xlsx"

with tempfile.TemporaryDirectory() as temporal:
    ciclo.RUTA_SALIDA = temporal

    def procesar_con_print(id_suscriptor, mes):
        print(f"procesando {mes}")
        return []

    def guardar_falso(id_suscriptor, mes, resultados):
        return f"reporte_{mes}"

    rutas = ciclo.procesar_suscriptor("40", procesar_con_print, guardar_falso)

    assert len(rutas) == 9

    carpeta = Path(temporal) / "Suscriptor 40"
    logs = list(carpeta.glob("ejecucion_*.log"))
    assert logs

    texto = "".join(log.read_text(encoding="utf-8") for log in logs)
    assert "procesando 2" in texto
    assert "procesando 10" in texto

    def procesar_con_error(id_suscriptor, mes):
        print("antes del error")
        raise ValueError("boom")

    try:
        ciclo.procesar_suscriptor("40", procesar_con_error, guardar_falso)
    except ValueError:
        pass
    else:
        raise AssertionError("El error debía propagarse")

    logs = list(carpeta.glob("ejecucion_*.log"))
    texto = "".join(log.read_text(encoding="utf-8") for log in logs)
    assert "antes del error" in texto
    assert "ValueError: boom" in texto

with tempfile.TemporaryDirectory() as temporal:
    ciclo.RUTA_SALIDA = temporal
    ciclo.estado.RUTA_ESTADO = Path(temporal) / "finalizadas.json"
    ciclo.estado.SUSCRIPTORES = ["40", "41", "42"]

    reloj = {"t": datetime(2026, 11, 25, 0, 0)}
    esperas = []
    intentos = {"41": 0}

    def ahora():
        return reloj["t"]

    def dormir(segundos):
        esperas.append(segundos)
        reloj["t"] += timedelta(seconds=segundos)

    def procesar_con_reintento(id_suscriptor, mes):
        if id_suscriptor == "41" and intentos["41"] == 0:
            intentos["41"] += 1
            raise ValueError("fallo temporal")
        return []

    def guardar_falso(id_suscriptor, mes, resultados):
        return f"reporte_{id_suscriptor}_{mes}"

    ciclo.ejecutar_nocturno(
        procesar_con_reintento, guardar_falso, ahora=ahora, dormir=dormir
    )

    assert ciclo.estado.cargar_finalizadas() == {"40", "41", "42"}
    assert intentos["41"] == 1
    assert esperas == [1800]

with tempfile.TemporaryDirectory() as temporal:
    ciclo.RUTA_SALIDA = temporal
    ciclo.estado.RUTA_ESTADO = Path(temporal) / "finalizadas.json"
    ciclo.estado.SUSCRIPTORES = ["40", "41"]

    reloj = {"t": datetime(2026, 11, 25, 2, 50)}

    def ahora():
        return reloj["t"]

    def dormir(segundos):
        reloj["t"] += timedelta(seconds=segundos)

    def procesar_cruza(id_suscriptor, mes):
        if id_suscriptor == "40" and mes == 2:
            reloj["t"] += timedelta(minutes=15)
        return []

    def guardar_falso(id_suscriptor, mes, resultados):
        return f"reporte_{id_suscriptor}_{mes}"

    ciclo.ejecutar_nocturno(procesar_cruza, guardar_falso, ahora=ahora, dormir=dormir)

    finalizadas = ciclo.estado.cargar_finalizadas()
    assert finalizadas == {"40"}
    assert ciclo.estado.pendientes(finalizadas) == ["41"]

with tempfile.TemporaryDirectory() as temporal:
    ciclo.RUTA_SALIDA = temporal
    ciclo.estado.RUTA_ESTADO = Path(temporal) / "finalizadas.json"
    ciclo.estado.SUSCRIPTORES = ["40"]

    reloj = {"t": datetime(2026, 11, 25, 3, 30)}
    llamadas = []

    def ahora():
        return reloj["t"]

    def dormir(segundos):
        raise AssertionError("Fuera de ventana no debía dormir")

    def procesar_nunca(id_suscriptor, mes):
        llamadas.append((id_suscriptor, mes))
        return []

    def guardar_falso(id_suscriptor, mes, resultados):
        return f"reporte_{id_suscriptor}_{mes}"

    ciclo.ejecutar_nocturno(procesar_nunca, guardar_falso, ahora=ahora, dormir=dormir)

    assert llamadas == []

ejecutar = (RAIZ / "scripts" / "ejecutar_datalake_nocturno.ps1").read_text(encoding="utf-8")
instalar = (RAIZ / "scripts" / "instalar_tarea_nocturna.ps1").read_text(encoding="utf-8")

assert "--modo-nocturno" in ejecutar
assert ".venv\\Scripts\\python.exe" in ejecutar
assert "main.py" in ejecutar
assert "logs" in ejecutar
assert "exit $LASTEXITCODE" in ejecutar

assert "Datalake-Nocturna" in instalar
assert "-Daily -At 00:00" in instalar
assert "IgnoreNew" in instalar
assert "Interactive" in instalar
assert "Register-ScheduledTask" in instalar

print("Verificación de Fase 2 OK")
print("Verificación de Fase 4 OK")
print("Verificación de Fase 5 OK")
print("Verificación de Fase 6 OK")
print("Verificación de Fase 7 OK")
print("Verificación de Fase 8 OK")
