import json
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from src import ciclo, estado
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

print("Verificación de Fase 2 OK")
print("Verificación de Fase 4 OK")
