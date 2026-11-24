import time
import traceback
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path

from src import estado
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


def _fin_ventana(ahora: datetime) -> datetime:
    return ahora.replace(hour=3, minute=0, second=0, microsecond=0)


def _siguiente_corte(ahora: datetime) -> datetime:
    base = ahora.replace(minute=0, second=0, microsecond=0)
    return base + timedelta(minutes=30 if ahora.minute < 30 else 60)


def ejecutar_nocturno(procesar, guardar, ahora=None, dormir=None) -> None:
    reloj = ahora or datetime.now
    dormir_segundos = dormir or time.sleep

    momento = reloj()
    fin = _fin_ventana(momento)

    if momento >= fin:
        print("Fuera de la ventana nocturna (00:00-03:00)")
        return

    finalizadas = estado.cargar_finalizadas()

    while reloj() < fin:
        pendientes = estado.pendientes(finalizadas)
        if not pendientes:
            print("Sin suscriptores pendientes")
            break

        for id_suscriptor in pendientes:
            if reloj() >= fin:
                break

            try:
                procesar_suscriptor(id_suscriptor, procesar, guardar)
            except Exception as exc:
                print(f"Suscriptor {id_suscriptor} falló: {exc}")
                continue

            finalizadas.add(id_suscriptor)
            estado.guardar_finalizadas(finalizadas)

            if reloj() >= fin:
                break

        if reloj() >= fin:
            break

        if not estado.pendientes(finalizadas):
            print("Sin suscriptores pendientes")
            break

        momento = reloj()
        siguiente = _siguiente_corte(momento)
        if siguiente >= fin:
            break

        dormir_segundos((siguiente - momento).total_seconds())

    print("Ejecución nocturna terminada")
