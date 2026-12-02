import time
import xml.etree.ElementTree as ET
from urllib.parse import quote

import requests

from src.clave_acceso import desglosar
from src.config import DL_ACCOUNT_URL, DL_FILESYSTEM, DL_SAS_TOKEN

_sesion = requests.Session()
_cache_carpetas: dict[str, list[str]] = {}


def ruta_carpeta(id_suscriptor: str, datos: dict) -> str:
    return (
        f"{id_suscriptor}/{datos['ruc']}/{datos['anio']}/{datos['mes']}/{datos['dia']}/{datos['tipo']}"
    )

def ruta_carpeta_firmado(id_suscriptor: str, datos: dict) -> str:
    return (
        f"{id_suscriptor}/{datos['ruc']}/{datos['anio']}/{datos['mes']}/{datos['dia']}/{datos['tipo']}_FIRMADO"
    )


def _descargar_listado(url: str, intentos: int = 4) -> str:
    for intento in range(1, intentos + 1):
        try:
            respuesta = _sesion.get(url, timeout=30)
            respuesta.raise_for_status()
            return respuesta.text
        except requests.exceptions.RequestException:
            if intento == intentos:
                raise
            time.sleep(2 * intento)


def listar_nombres(prefijo: str) -> list[str]:
    if prefijo in _cache_carpetas:
        return _cache_carpetas[prefijo]

    url = (
        f"{DL_ACCOUNT_URL}/{DL_FILESYSTEM}"
        f"?restype=container&comp=list&prefix={quote(prefijo, safe='/')}&{DL_SAS_TOKEN}"
    )
    xml_texto = _descargar_listado(url)
    raiz = ET.fromstring(xml_texto)
    nombres = [nodo.text for nodo in raiz.iter("Name")]

    _cache_carpetas[prefijo] = nombres
    return nombres


def existe_comprobante(id_suscriptor: str, clave: str) -> bool:
    datos = desglosar(clave)
    prefijo = ruta_carpeta(id_suscriptor, datos) + "/" + clave
    return any(clave in nombre for nombre in listar_nombres(prefijo))

def existe_comprobante_firmado(id_suscriptor: str, clave: str) -> bool:
    datos = desglosar(clave)
    prefijo = ruta_carpeta_firmado(id_suscriptor, datos) + "/" + clave
    return any(clave in nombre for nombre in listar_nombres(prefijo))