"""Trabajo de análisis por suscriptor (mes o rango de meses)."""

from __future__ import annotations

from datetime import date

from src import analisis
from src.base_datos import obtener_claves_pendientes
from src.config import SQL_DATABASE
from src.data_lake import existe_comprobante, existe_comprobante_firmado
from src.exportar_excel import MESES, guardar_reporte
from src.fechas import meses_disponibles

from api.servicios.formato import enmascarar
from api.servicios.trabajos import ContextoTrabajo


def preparar_parametros(parametros: dict) -> tuple[str, int, list[int]]:
    """Valida y normaliza el suscriptor, el año y los meses a procesar."""
    id_suscriptor = str(parametros.get("id_suscriptor") or "").strip()
    if not id_suscriptor.isdigit():
        raise ValueError("id_suscriptor debe ser numérico")

    anio = parametros.get("anio") or date.today().year
    disponibles = meses_disponibles(anio)
    if not disponibles:
        raise ValueError(f"El año {anio} no está disponible")

    desde = parametros.get("mes_desde")
    hasta = parametros.get("mes_hasta") or desde
    if (
        not isinstance(desde, int)
        or not isinstance(hasta, int)
        or not 1 <= desde <= 12
        or not 1 <= hasta <= 12
    ):
        raise ValueError("Los meses deben estar entre 1 y 12")
    if desde > hasta:
        raise ValueError("mes_desde no puede ser mayor que mes_hasta")

    fuera = [mes for mes in range(desde, hasta + 1) if mes not in disponibles]
    if fuera:
        raise ValueError(
            "Meses no disponibles: " + ", ".join(MESES[mes - 1] for mes in fuera)
        )

    return id_suscriptor, anio, list(range(desde, hasta + 1))


def ejecutar(ctx: ContextoTrabajo, parametros: dict) -> dict:
    id_suscriptor, anio, meses = preparar_parametros(parametros)
    rango = (
        MESES[meses[0] - 1]
        if len(meses) == 1
        else f"{MESES[meses[0] - 1]} a {MESES[meses[-1] - 1]}"
    )

    ctx.log(f"Suscriptor {id_suscriptor} | {anio} | {rango}")
    ctx.progreso(0, len(meses), "meses")

    total = 0
    resumen: dict[str, int] = {}
    rutas = []

    for numero, mes in enumerate(meses, start=1):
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
            mostrar_resultado=lambda clave, ruc, ident, estado: ctx.log(
                f"  {enmascarar(clave)} | {estado}"
            ),
            debe_continuar=lambda: not ctx.cancelado(),
        )

        if ctx.cancelado():
            break

        for r in resultados:
            if r.get("estado"):
                total += 1
                resumen[r["estado"]] = resumen.get(r["estado"], 0) + 1

        ruta = guardar_reporte(
            id_suscriptor, mes, resultados, anio=anio, carpeta_base=ctx.salida
        )
        rutas.append(ruta)
        ctx.log(f"Reporte: {ruta.name}")
        ctx.progreso(numero, len(meses), "meses")

    if ctx.cancelado():
        ctx.log("Cancelado antes de guardar el mes en curso")

    ctx.resumen(resumen)
    return {
        "anio": anio,
        "meses": meses,
        "total": total,
        "resumen": resumen,
        "archivos": [ruta.name for ruta in rutas],
    }
