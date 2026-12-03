"""Trabajo de análisis por archivo (.txt o .xlsx)."""

from __future__ import annotations

from src.claves_manuales import clasificar, leer_cola, procesar_cola, resumir

from api.servicios.trabajos import ContextoTrabajo


def _enmascarar(clave: str) -> str:
    if len(clave) <= 12:
        return clave
    return f"{clave[:8]}...{clave[-4:]}"


def ejecutar(ctx: ContextoTrabajo, parametros: dict) -> dict:
    nombre = parametros["archivo"]
    id_por_defecto = parametros.get("id_suscriptor") or None

    ctx.log(f"Leyendo {nombre}")
    cola = leer_cola(ctx.entrada / nombre, id_por_defecto)
    ctx.log(
        f"Cola: {len(cola)} claves, "
        f"{len({id_suscriptor for id_suscriptor, _ in cola})} suscriptores"
    )
    ctx.progreso(0, len(cola), "claves")

    def al_clasificar(numero: int, total: int, r: dict) -> None:
        ctx.log(
            f"[{numero}/{total}] Suscriptor {r['id']} | "
            f"{_enmascarar(r['clave'])} | {r['estado']}"
        )
        ctx.progreso(numero, total, "claves")

    resultados, rutas = procesar_cola(
        cola,
        carpeta_base=ctx.salida,
        clasificar_clave=clasificar,
        al_clasificar=al_clasificar,
        debe_continuar=lambda: not ctx.cancelado(),
    )

    if ctx.cancelado():
        ctx.log("Cancelado antes de guardar los reportes")
        return {"total": len(resultados), "resumen": resumir(resultados), "archivos": []}

    for ruta in rutas:
        ctx.log(f"Reporte guardado: {ruta.name}")

    resumen = resumir(resultados)
    ctx.resumen(resumen)
    return {
        "total": len(resultados),
        "resumen": resumen,
        "archivos": [ruta.name for ruta in rutas],
    }
