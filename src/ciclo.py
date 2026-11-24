import traceback
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from pathlib import Path

from src.config import RUTA_SALIDA

MESES = tuple(range(2, 11))


def ruta_log(id_suscriptor: str) -> Path:
    return (
        Path(RUTA_SALIDA)
        / f"Suscriptor {id_suscriptor}"
        / f"ejecucion_{datetime.now():%Y%m%d_%H%M}.log"
    )


def procesar_meses(id_suscriptor, procesar, guardar) -> list[Path]:
    rutas = []

    for mes in MESES:
        resultados = procesar(id_suscriptor, mes)
        rutas.append(guardar(id_suscriptor, mes, resultados))

    return rutas


def procesar_suscriptor(id_suscriptor, procesar, guardar) -> list[Path]:
    ruta = ruta_log(id_suscriptor)
    ruta.parent.mkdir(parents=True, exist_ok=True)

    with ruta.open("a", encoding="utf-8") as archivo:
        try:
            with redirect_stdout(archivo), redirect_stderr(archivo):
                rutas = procesar_meses(id_suscriptor, procesar, guardar)
        except Exception:
            archivo.write(traceback.format_exc())
            raise

    return rutas
