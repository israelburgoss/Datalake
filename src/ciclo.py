from pathlib import Path

MESES = tuple(range(2, 11))


def procesar_meses(id_suscriptor, procesar, guardar) -> list[Path]:
    rutas = []

    for mes in MESES:
        resultados = procesar(id_suscriptor, mes)
        rutas.append(guardar(id_suscriptor, mes, resultados))

    return rutas
