import json
import os
from pathlib import Path

from src.suscriptores import SUSCRIPTORES

RUTA_ESTADO = Path(__file__).resolve().parent.parent / "estado" / "finalizadas.json"


def cargar_finalizadas() -> set[str]:
    if not RUTA_ESTADO.exists():
        return set()

    try:
        datos = json.loads(RUTA_ESTADO.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"No se pudo leer {RUTA_ESTADO}: {exc}") from exc

    if not isinstance(datos, list) or not all(
        isinstance(dato, str) and dato.isdigit() for dato in datos
    ):
        raise RuntimeError(f"Formato inválido en {RUTA_ESTADO}: se esperaba una lista de IDs")

    return set(datos)


def guardar_finalizadas(finalizadas: set[str]) -> None:
    RUTA_ESTADO.parent.mkdir(parents=True, exist_ok=True)
    temporal = RUTA_ESTADO.with_name(RUTA_ESTADO.name + ".tmp")
    temporal.write_text(
        json.dumps(sorted(finalizadas, key=int), indent=2),
        encoding="utf-8",
    )
    os.replace(temporal, RUTA_ESTADO)


def pendientes(finalizadas: set[str]) -> list[str]:
    return [id_suscriptor for id_suscriptor in SUSCRIPTORES if id_suscriptor not in finalizadas]
