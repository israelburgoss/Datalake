"""Análisis de comprobantes por suscriptor y mes.

Concentra la lógica que antes vivía en main.py para que CLI, nocturno y API
compartan el mismo comportamiento. Las dependencias se inyectan para pruebas.
"""

from __future__ import annotations

from datetime import date
from typing import Callable

from src.clave_acceso import desglosar, es_valida
from src.data_lake import existe_comprobante, existe_comprobante_firmado
from src.fechas import dias_a_consultar, rango_de_dia

Resultado = dict


def clasificar_clave(
    id_suscriptor: str,
    clave: str,
    *,
    buscar: Callable[[str, str], bool] | None = None,
    buscar_firmado: Callable[[str, str], bool] | None = None,
) -> Resultado:
    buscar = buscar or existe_comprobante
    buscar_firmado = buscar_firmado or existe_comprobante_firmado

    if not es_valida(clave):
        return {"clave": clave, "ruc": "-", "id": id_suscriptor, "estado": "INVALIDA"}

    ruc = desglosar(clave)["ruc"]
    if buscar(id_suscriptor, clave):
        estado = "OK"
    elif buscar_firmado(id_suscriptor, clave):
        estado = "OK-FIRMADO"
    else:
        estado = "NOT FOUND"

    return {"clave": clave, "ruc": ruc, "id": id_suscriptor, "estado": estado}


def procesar_suscriptor_mes(
    id_suscriptor: str,
    mes: int,
    *,
    anio: int,
    obtener_claves: Callable[..., list[dict]],
    base_datos: str,
    buscar: Callable[[str, str], bool] | None = None,
    buscar_firmado: Callable[[str, str], bool] | None = None,
    mostrar_encabezado: Callable[[int, int, int], None] | None = None,
    mostrar_resultado: Callable[[str, str, str, str], None] | None = None,
    debe_continuar: Callable[[], bool] | None = None,
) -> list[Resultado]:
    resultados: list[Resultado] = []

    for dia in dias_a_consultar(mes, anio):
        if debe_continuar and not debe_continuar():
            break
        inicio, fin = rango_de_dia(mes, dia, anio)
        fecha = date(anio, mes, dia)
        claves = obtener_claves(id_suscriptor, inicio, fin, base_datos)

        if mostrar_encabezado:
            mostrar_encabezado(dia, mes, anio)

        if not claves:
            resultados.append({
                "fecha": fecha, "clave": None, "ruc": None,
                "id": None, "estado": None,
            })
            continue

        for fila in claves:
            r = clasificar_clave(
                id_suscriptor,
                str(fila["CLAVE_ACCESO"]).strip(),
                buscar=buscar,
                buscar_firmado=buscar_firmado,
            )
            if mostrar_resultado:
                mostrar_resultado(r["clave"], r["ruc"], r["id"], r["estado"])
            resultados.append({**r, "fecha": fecha})

    return resultados
