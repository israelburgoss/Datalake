"""Trabajo de envío de XML del SRI al segundo Data Lake."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from azure.core.exceptions import AzureError

from src.base_datos import obtener_comprobante_envio, obtener_comprobantes_envio
from src.clave_acceso import desglosar, es_valida
from src.config import SQL_DATABASE
from src.datalake_envio import ruta_destino, subir_xml, verificar_configuracion
from src.sri import SRIError, obtener_xml_autorizado

from api.servicios.formato import enmascarar
from api.servicios.trabajos import ContextoTrabajo

CHECKPOINT = "enviados.txt"


def _fecha(valor: str) -> str:
    try:
        return date.fromisoformat(valor).isoformat()
    except ValueError as exc:
        raise ValueError(f"La fecha {valor or 'vacía'} no es válida (usa AAAA-MM-DD)") from exc


def preparar_parametros(parametros: dict) -> dict:
    """Valida el modo clave o el modo rango; la fecha de la clave no se pide."""
    id_suscriptor = str(parametros.get("id_suscriptor") or "").strip()
    if not id_suscriptor.isdigit():
        raise ValueError("id_suscriptor debe ser numérico")

    clave = str(parametros.get("clave") or "").strip()
    if clave:
        if not es_valida(clave):
            raise ValueError("La clave debe tener 49 dígitos")

        datos = desglosar(clave)
        try:
            date(int(datos["anio"]), int(datos["mes"]), int(datos["dia"]))
        except ValueError as exc:
            raise ValueError("La fecha de la clave no es válida") from exc

        return {"id_suscriptor": id_suscriptor, "clave": clave}

    desde = _fecha(str(parametros.get("desde") or "").strip())
    hasta = _fecha(str(parametros.get("hasta") or "").strip())
    if desde > hasta:
        raise ValueError("La fecha desde no puede ser mayor que la hasta")
    return {"id_suscriptor": id_suscriptor, "desde": desde, "hasta": hasta}


def _leer_enviadas(carpeta: Path) -> set[str]:
    ruta = carpeta / CHECKPOINT
    try:
        return {
            linea.strip()
            for linea in ruta.read_text(encoding="utf-8").splitlines()
            if linea.strip()
        }
    except FileNotFoundError:
        return set()


def _guardar_enviadas(carpeta: Path, enviadas: set[str]) -> None:
    (carpeta / CHECKPOINT).write_text(
        "\n".join(sorted(enviadas)) + "\n", encoding="utf-8"
    )


def _agregar_enviada(carpeta: Path, clave: str) -> None:
    with (carpeta / CHECKPOINT).open("a", encoding="utf-8") as archivo:
        archivo.write(clave + "\n")


def _reconstruir_enviadas(carpeta: Path, claves: list[str]) -> set[str] | None:
    """Trabajo anterior sin checkpoint: deduce del log qué claves se enviaron.

    Devuelve None si el log no se puede emparejar con la lista actual.
    """
    try:
        lineas = (carpeta / "log.txt").read_text(
            encoding="utf-8", errors="replace"
        ).splitlines()
    except FileNotFoundError:
        return set()

    resultados = []
    for linea in lineas:
        cuerpo = linea.split("] ", 1)[-1]
        if " | ENVIADO a " in cuerpo:
            resultados.append((cuerpo.split(" | ", 1)[0], True))
        elif " | ERROR:" in cuerpo:
            resultados.append((cuerpo.split(" | ", 1)[0], False))

    if not resultados:
        return set()
    if len(resultados) > len(claves):
        return None

    enviadas = set()
    for clave, (mascara, enviado) in zip(claves, resultados):
        if enmascarar(clave) != mascara:
            return None
        if enviado:
            enviadas.add(clave)
    return enviadas


def _enviar_una(ctx: ContextoTrabajo, id_suscriptor: str, clave: str) -> dict:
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


def _enviar_rango(
    ctx: ContextoTrabajo, id_suscriptor: str, desde: str, hasta: str
) -> dict:
    ctx.log(f"Suscriptor {id_suscriptor} | {desde} a {hasta}")
    comprobantes = obtener_comprobantes_envio(id_suscriptor, desde, hasta, SQL_DATABASE)
    total = len(comprobantes)
    if not comprobantes:
        ctx.progreso(0, 0, "comprobantes")
        ctx.log("Sin comprobantes VAS en el rango")
        resumen = {"ENVIADO": 0, "ERROR": 0}
        ctx.resumen(resumen)
        return {"desde": desde, "hasta": hasta, "resumen": resumen}

    claves = [str(comprobante["CLAVE_ACCESO"]) for comprobante in comprobantes]
    if (ctx.carpeta / CHECKPOINT).is_file():
        enviadas = _leer_enviadas(ctx.carpeta) & set(claves)
    else:
        reconstruidas = _reconstruir_enviadas(ctx.carpeta, claves)
        if reconstruidas is None:
            ctx.log("No se pudo reconstruir el avance anterior; se reenvía el rango completo")
            enviadas = set()
        else:
            enviadas = reconstruidas
            if enviadas:
                _guardar_enviadas(ctx.carpeta, enviadas)

    if enviadas:
        ctx.log(f"Reanudando: {len(enviadas)} comprobantes ya enviados")

    resumen = {"ENVIADO": len(enviadas), "ERROR": 0}
    hechos = len(enviadas)
    ctx.progreso(hechos, total, "comprobantes")

    for comprobante in comprobantes:
        if ctx.cancelado():
            ctx.log("Envío cancelado")
            break

        clave = str(comprobante["CLAVE_ACCESO"])
        if clave in enviadas:
            continue

        try:
            ruta = ruta_destino(id_suscriptor, str(comprobante["RUC_DESTINATARIO"]), clave)
            subir_xml(ruta, obtener_xml_autorizado(clave))
        except Exception as exc:
            ctx.log(f"{enmascarar(clave)} | ERROR: {type(exc).__name__}: {exc}")
            resumen["ERROR"] += 1
        else:
            ctx.log(f"{enmascarar(clave)} | ENVIADO a {ruta}")
            resumen["ENVIADO"] += 1
            enviadas.add(clave)
            _agregar_enviada(ctx.carpeta, clave)
        hechos += 1
        ctx.progreso(hechos, total, "comprobantes")

    ctx.resumen(resumen)
    return {"desde": desde, "hasta": hasta, "resumen": resumen}


def ejecutar(ctx: ContextoTrabajo, parametros: dict) -> dict:
    parametros = preparar_parametros(parametros)
    verificar_configuracion()

    id_suscriptor = parametros["id_suscriptor"]
    if "clave" in parametros:
        return _enviar_una(ctx, id_suscriptor, parametros["clave"])
    return _enviar_rango(ctx, id_suscriptor, parametros["desde"], parametros["hasta"])
