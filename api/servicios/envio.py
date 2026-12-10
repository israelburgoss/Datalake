"""Trabajo de envío de un XML del SRI al segundo Data Lake."""

from __future__ import annotations

from datetime import date

from azure.core.exceptions import AzureError

from src.base_datos import obtener_comprobante_envio
from src.clave_acceso import desglosar, es_valida
from src.config import SQL_DATABASE
from src.datalake_envio import ruta_destino, subir_xml, verificar_configuracion
from src.sri import SRIError, obtener_xml_autorizado

from api.servicios.formato import enmascarar
from api.servicios.trabajos import ContextoTrabajo


def preparar_parametros(parametros: dict) -> tuple[str, str]:
    """Valida el suscriptor y la clave; la fecha sale de la propia clave."""
    id_suscriptor = str(parametros.get("id_suscriptor") or "").strip()
    if not id_suscriptor.isdigit():
        raise ValueError("id_suscriptor debe ser numérico")

    clave = str(parametros.get("clave") or "").strip()
    if not es_valida(clave):
        raise ValueError("La clave debe tener 49 dígitos")

    datos = desglosar(clave)
    try:
        date(int(datos["anio"]), int(datos["mes"]), int(datos["dia"]))
    except ValueError as exc:
        raise ValueError("La fecha de la clave no es válida") from exc

    return id_suscriptor, clave


def ejecutar(ctx: ContextoTrabajo, parametros: dict) -> dict:
    id_suscriptor, clave = preparar_parametros(parametros)
    verificar_configuracion()

    ctx.log(f"Suscriptor {id_suscriptor} | {enmascarar(clave)}")
    ctx.progreso(0, 1, "comprobantes")

    resumen = {"ENVIADO": 0, "ERROR": 0}
    ruta = None
    try:
        comprobante = obtener_comprobante_envio(id_suscriptor, clave, SQL_DATABASE)
        if not comprobante:
            raise ValueError("El comprobante no existe o no está en estado VAS")

        ruta = ruta_destino(id_suscriptor, str(comprobante["RUC_DESTINATARIO"]), clave)
        xml = obtener_xml_autorizado(clave)
        subir_xml(ruta, xml)
    except (SRIError, ValueError, AzureError) as exc:
        ctx.log(f"{enmascarar(clave)} | ERROR: {exc}")
        resumen["ERROR"] += 1
        ruta = None
    else:
        ctx.log(f"{enmascarar(clave)} | ENVIADO a {ruta}")
        resumen["ENVIADO"] += 1

    ctx.progreso(1, 1, "comprobantes")
    ctx.resumen(resumen)
    return {"clave": clave, "ruta": ruta, "resumen": resumen}
