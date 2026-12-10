"""Ruta y subida del XML al segundo Data Lake."""

import re

from azure.storage.blob import BlobServiceClient, ContainerClient

from src.clave_acceso import desglosar, es_valida
from src.config import DL_ACCOUNT_URL_2, DL_FILESYSTEM_2, DL_SAS_TOKEN_2


def ruta_destino(id_suscriptor: str, ruc: str, clave: str) -> str:
    """`{id}/{ruc}/{anio}/{mes}/{dia}/{tipo}/{clave}.xml`, con la fecha de la clave."""
    if not str(id_suscriptor).isdigit():
        raise ValueError("El id_suscriptor debe ser numérico")
    if not re.fullmatch(r"\d{13}", str(ruc)):
        raise ValueError("El RUC debe tener 13 dígitos")
    if not es_valida(clave):
        raise ValueError("La clave debe tener 49 dígitos")

    datos = desglosar(clave)
    return (
        f"{id_suscriptor}/{ruc}/{datos['anio']}/{datos['mes']}/{datos['dia']}"
        f"/{datos['tipo']}/{clave}.xml"
    )


def verificar_configuracion() -> None:
    faltantes = [
        nombre
        for nombre, valor in (
            ("DL_ACCOUNT_URL_2", DL_ACCOUNT_URL_2),
            ("DL_FILESYSTEM_2", DL_FILESYSTEM_2),
            ("DL_SAS_TOKEN_2", DL_SAS_TOKEN_2),
        )
        if not valor
    ]
    if faltantes:
        raise RuntimeError(
            "Faltan variables en el archivo .env: " + ", ".join(faltantes)
        )


def _contenedor() -> ContainerClient:
    verificar_configuracion()

    cuenta = f"{DL_ACCOUNT_URL_2}?{DL_SAS_TOKEN_2.lstrip('?')}"
    return BlobServiceClient(cuenta).get_container_client(DL_FILESYSTEM_2)


def subir_xml(ruta: str, xml: str, *, contenedor=None) -> None:
    """Sube el XML reemplazando el que ya exista en esa ruta."""
    contenedor = contenedor or _contenedor()
    contenedor.get_blob_client(ruta).upload_blob(xml.encode("utf-8"), overwrite=True)
