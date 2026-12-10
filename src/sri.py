"""Descarga del XML autorizado desde el web service del SRI."""

from __future__ import annotations

import base64
import time
import xml.etree.ElementTree as ET

import requests

from src.clave_acceso import es_valida

URL = "https://cel.sri.gob.ec/comprobantes-electronicos-ws/AutorizacionComprobantesOffline"
AUTORIZADO = "AUTORIZADO"
TIMEOUT = 30
_sesion = requests.Session()


class SRIError(Exception):
    """El SRI no devolvió un comprobante autorizado."""


def _texto(nodo: ET.Element | None) -> str:
    return (nodo.text or "").strip() if nodo is not None else ""


def _mensaje(raiz: ET.Element) -> str:
    partes = []
    for ruta in (".//{*}mensaje/{*}mensaje", ".//{*}mensaje/{*}informacionAdicional"):
        for nodo in raiz.findall(ruta):
            texto = _texto(nodo)
            if texto:
                partes.append(texto)
    return " ".join(partes)


def _sobre(clave: str) -> str:
    return (
        '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/"'
        ' xmlns:ec="http://ec.gob.sri.ws.autorizacion">'
        "<soapenv:Header/>"
        "<soapenv:Body>"
        "<ec:autorizacionComprobante>"
        f"<claveAccesoComprobante>{clave}</claveAccesoComprobante>"
        "</ec:autorizacionComprobante>"
        "</soapenv:Body>"
        "</soapenv:Envelope>"
    )


def _comprobante(respuesta: bytes | str) -> str:
    raiz = ET.fromstring(respuesta)
    estado = _texto(raiz.find(".//{*}estado"))
    if estado and estado != AUTORIZADO:
        mensaje = _mensaje(raiz)
        detalle = f"El comprobante está {estado}"
        raise SRIError(f"{detalle}: {mensaje}" if mensaje else detalle)

    texto = _texto(raiz.find(".//{*}comprobante"))
    if not texto:
        raise SRIError(_mensaje(raiz) or "El SRI no devolvió el comprobante")

    if not texto.startswith("<"):
        try:
            texto = base64.b64decode(texto).decode("utf-8")
        except ValueError as exc:
            raise SRIError("El comprobante del SRI no es XML ni base64 válido") from exc

    try:
        ET.fromstring(texto)
    except ET.ParseError as exc:
        raise SRIError("El comprobante del SRI no es XML válido") from exc
    return texto


def obtener_xml_autorizado(
    clave: str,
    *,
    sesion: requests.Session | None = None,
    intentos: int = 3,
) -> str:
    """Devuelve el XML autorizado de una clave de 49 dígitos."""
    if not es_valida(clave):
        raise ValueError("La clave debe tener 49 dígitos")

    sesion = sesion or _sesion
    for intento in range(1, intentos + 1):
        try:
            respuesta = sesion.post(
                URL,
                data=_sobre(clave).encode("utf-8"),
                headers={
                    "Content-Type": "text/xml; charset=utf-8",
                    "SOAPAction": "",
                },
                timeout=TIMEOUT,
            )
            respuesta.raise_for_status()
            try:
                return _comprobante(respuesta.content)
            except ET.ParseError as exc:
                raise SRIError("La respuesta del SRI no es XML válido") from exc
        except requests.exceptions.RequestException as exc:
            if intento == intentos:
                raise SRIError(f"No se pudo consultar el SRI: {exc}") from exc
            time.sleep(2 * intento)

    raise SRIError("No se pudo consultar el SRI")
