import json
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from src import estado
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

print("Verificación de Fase 2 OK")
