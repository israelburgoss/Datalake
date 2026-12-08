"""Trabajo de análisis completo: todos los suscriptores por meses disponibles."""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

from src import analisis
from src.base_datos import obtener_claves_pendientes
from src.config import SQL_DATABASE
from src.data_lake import existe_comprobante, existe_comprobante_firmado
from src.exportar_excel import MESES, guardar_reporte_consolidado
from src.fechas import meses_disponibles
from src.suscriptores import SUSCRIPTORES

from api.servicios.trabajos import ContextoTrabajo


def preparar_parametros(parametros: dict) -> tuple[int, list[int]]:
    anio = parametros.get("anio") or date.today().year
    disponibles = meses_disponibles(anio)
    if not disponibles:
        raise ValueError(f"El año {anio} no está disponible")
    return anio, disponibles


def _leer_progreso(ruta: Path) -> dict:
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {
            "completados": [],
            "total": 0,
            "resumen": {},
            "por_suscriptor": {},
            "por_suscriptor_mes": {},
        }

    por_suscriptor = {}
    for clave, valor in dict(datos.get("por_suscriptor", {})).items():
        if isinstance(valor, dict):
            por_suscriptor[str(clave)] = {str(k): int(v) for k, v in valor.items()}

    por_suscriptor_mes = {}
    for clave, meses in dict(datos.get("por_suscriptor_mes", {})).items():
        if not isinstance(meses, dict):
            continue
        por_suscriptor_mes[str(clave)] = {
            str(mes): {str(estado): int(cantidad) for estado, cantidad in conteo.items()}
            for mes, conteo in meses.items()
            if isinstance(conteo, dict)
        }

    return {
        "completados": [str(item) for item in datos.get("completados", [])],
        "total": int(datos.get("total", 0)),
        "resumen": dict(datos.get("resumen", {})),
        "por_suscriptor": por_suscriptor,
        "por_suscriptor_mes": por_suscriptor_mes,
    }


def _escribir_progreso(ruta: Path, datos: dict) -> None:
    temporal = ruta.with_suffix(".tmp")
    temporal.write_text(
        json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    os.replace(temporal, ruta)


def _conteo(resultados: list[dict]) -> dict[str, int]:
    conteo: dict[str, int] = {}
    for r in resultados:
        estado = r.get("estado")
        if estado:
            conteo[estado] = conteo.get(estado, 0) + 1
    return conteo


def _detalle(resultados: list[dict]) -> str:
    conteo = _conteo(resultados)
    return ", ".join(f"{estado} {cantidad}" for estado, cantidad in conteo.items()) or "sin datos"


def _resumen_suscriptor(resultados_por_mes: list[tuple[int, list[dict]]]) -> dict[str, int]:
    conteo: dict[str, int] = {}
    for _, resultados in resultados_por_mes:
        for estado, cantidad in _conteo(resultados).items():
            conteo[estado] = conteo.get(estado, 0) + cantidad
    return conteo


def ejecutar(ctx: ContextoTrabajo, parametros: dict) -> dict:
    anio, meses = preparar_parametros(parametros)
    ruta_progreso = ctx.carpeta / "progreso.json"
    progreso = _leer_progreso(ruta_progreso)
    completados = set(progreso["completados"])
    total = progreso["total"]
    resumen = progreso["resumen"]
    por_suscriptor = progreso["por_suscriptor"]
    por_suscriptor_mes = progreso["por_suscriptor_mes"]

    ctx.log(
        f"Completo | {anio} | {MESES[meses[0] - 1]} a {MESES[meses[-1] - 1]} | "
        f"{len(SUSCRIPTORES)} suscriptores"
    )
    if completados:
        ctx.log(f"Reanudando: {len(completados)} suscriptores ya procesados")
    ctx.progreso(len(completados), len(SUSCRIPTORES), "suscriptores")

    for id_suscriptor in SUSCRIPTORES:
        if ctx.cancelado():
            break
        if id_suscriptor in completados:
            continue

        ctx.log(f"Suscriptor {id_suscriptor}")
        resultados_por_mes = []
        for mes in meses:
            if ctx.cancelado():
                break
            ctx.log(f"Mes {MESES[mes - 1]}")
            resultados = analisis.procesar_suscriptor_mes(
                id_suscriptor,
                mes,
                anio=anio,
                obtener_claves=obtener_claves_pendientes,
                base_datos=SQL_DATABASE,
                buscar=existe_comprobante,
                buscar_firmado=existe_comprobante_firmado,
                mostrar_encabezado=lambda dia, mes_actual, anio_actual: ctx.log(
                    f"Día {dia:02d}/{mes_actual:02d}/{anio_actual}"
                ),
                debe_continuar=lambda: not ctx.cancelado(),
            )
            if ctx.cancelado():
                break
            resultados_por_mes.append((mes, resultados))
            ctx.log(f"  {MESES[mes - 1]}: {_detalle(resultados)}")

        if ctx.cancelado():
            break

        ruta = guardar_reporte_consolidado(
            id_suscriptor, resultados_por_mes, carpeta_base=ctx.salida
        )
        ctx.log(f"Reporte: {ruta.name}")

        detalle_suscriptor = _resumen_suscriptor(resultados_por_mes)
        por_suscriptor[id_suscriptor] = detalle_suscriptor
        por_suscriptor_mes[id_suscriptor] = {
            str(mes): _conteo(resultados) for mes, resultados in resultados_por_mes
        }
        for estado, cantidad in detalle_suscriptor.items():
            total += cantidad
            resumen[estado] = resumen.get(estado, 0) + cantidad

        completados.add(id_suscriptor)
        _escribir_progreso(
            ruta_progreso,
            {
                "completados": sorted(completados, key=int),
                "total": total,
                "resumen": resumen,
                "por_suscriptor": por_suscriptor,
                "por_suscriptor_mes": por_suscriptor_mes,
            },
        )
        ctx.progreso(len(completados), len(SUSCRIPTORES), "suscriptores")

    if ctx.cancelado():
        ctx.log("Cancelado; se conservan los suscriptores ya guardados")

    ctx.resumen(resumen)
    return {
        "anio": anio,
        "meses": meses,
        "total": total,
        "resumen": resumen,
        "por_suscriptor": por_suscriptor,
        "por_suscriptor_mes": por_suscriptor_mes,
        "suscriptores": len(completados),
        "archivos": sorted(ruta.name for ruta in ctx.salida.glob("*.xlsx")),
    }
