import base64
import os
import sys
from pathlib import Path
from unittest.mock import patch

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

for variable in (
    "SQL_SERVER",
    "SQL_USER",
    "SQL_PASSWORD",
    "SQL_DATABASE",
    "DL_ACCOUNT_URL",
    "DL_FILESYSTEM",
    "DL_SAS_TOKEN",
    "RUTA_SALIDA",
):
    os.environ.setdefault(variable, "prueba")

import requests

from src import sri

CLAVE = "0912202607099037901700120010042013511570000000111"
assert len(CLAVE) == 49

XML = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<factura Id="comprobante" version="1.1.0">'
    f"<infoTributaria><claveAcceso>{CLAVE}</claveAcceso></infoTributaria>"
    "</factura>"
)

SOAP = """<?xml version="1.0" encoding="UTF-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body>
    <ns2:autorizacionComprobanteResponse xmlns:ns2="http://ec.gob.sri.ws.autorizacion">
      <RespuestaAutorizacionComprobante>
        <claveAccesoConsultada>{clave}</claveAccesoConsultada>
        <numeroComprobantes>{numero}</numeroComprobantes>
        <autorizaciones>
          <autorizacion>
            <estado>{estado}</estado>
            <numeroAutorizacion>0912202607099037901700120010042013511570000000111</numeroAutorizacion>
            <fechaAutorizacion>2026-12-09T08:00:00-05:00</fechaAutorizacion>
            <ambiente>PRODUCCION</ambiente>
            <comprobante>{comprobante}</comprobante>
            <mensajes>{mensajes}</mensajes>
          </autorizacion>
        </autorizaciones>
      </RespuestaAutorizacionComprobante>
    </ns2:autorizacionComprobanteResponse>
  </soap:Body>
</soap:Envelope>"""

MENSAJE = (
    "<mensaje><identificador>43</identificador>"
    "<mensaje>CLAVE ACCESO REGISTRADA</mensaje>"
    "<informacionAdicional>Comprobante no autorizado</informacionAdicional>"
    "<tipo>ERROR</tipo></mensaje>"
)


def respuesta_soap(
    *,
    estado: str = "AUTORIZADO",
    comprobante: str | None = None,
    numero: int = 1,
    mensajes: str = "",
) -> bytes:
    if comprobante is None:
        comprobante = f"<![CDATA[{XML}]]>"
    cuerpo = SOAP.format(
        clave=CLAVE, numero=numero, estado=estado, comprobante=comprobante, mensajes=mensajes
    )
    return cuerpo.encode("utf-8")


class RespuestaFalsa:
    def __init__(self, contenido: bytes, estado_http: int = 200):
        self.content = contenido
        self.estado_http = estado_http

    def raise_for_status(self):
        if self.estado_http >= 400:
            raise requests.HTTPError(f"HTTP {self.estado_http}")


class SesionFalsa:
    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.llamadas = []

    def post(self, url, data=None, headers=None, timeout=None):
        self.llamadas.append({"url": url, "data": data, "headers": headers, "timeout": timeout})
        respuesta = self.respuestas.pop(0)
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta


# El sobre SOAP lleva la clave y las cabeceras que exige el SRI.
sesion = SesionFalsa(RespuestaFalsa(respuesta_soap()))
assert sri.obtener_xml_autorizado(CLAVE, sesion=sesion) == XML
llamada = sesion.llamadas[0]
assert llamada["url"] == sri.URL
assert b"autorizacionComprobante" in llamada["data"]
assert CLAVE.encode() in llamada["data"]
assert llamada["headers"]["SOAPAction"] == ""
assert "text/xml" in llamada["headers"]["Content-Type"]
assert llamada["timeout"] == 30

# El SRI puede devolver el XML en base64 en vez de CDATA.
en_base64 = base64.b64encode(XML.encode("utf-8")).decode("ascii")
assert sri.obtener_xml_autorizado(CLAVE, sesion=SesionFalsa(RespuestaFalsa(respuesta_soap(comprobante=en_base64)))) == XML

# Sin comprobante no hay nada que subir.
for vacio in ("", "   "):
    try:
        sri.obtener_xml_autorizado(CLAVE, sesion=SesionFalsa(RespuestaFalsa(respuesta_soap(comprobante=vacio, numero=0))))
    except sri.SRIError as exc:
        assert "no devolvió el comprobante" in str(exc)
    else:
        raise AssertionError("Debía fallar sin comprobante")

# No autorizado conserva el mensaje del SRI.
try:
    sri.obtener_xml_autorizado(
        CLAVE,
        sesion=SesionFalsa(RespuestaFalsa(respuesta_soap(estado="NO AUTORIZADO", comprobante="", mensajes=MENSAJE))),
    )
except sri.SRIError as exc:
    assert "NO AUTORIZADO" in str(exc)
    assert "CLAVE ACCESO REGISTRADA" in str(exc)
else:
    raise AssertionError("Debía fallar sin autorización")

# Un comprobante que no es XML se rechaza, aunque el SRI diga AUTORIZADO.
for basura in ("hola mundo", base64.b64encode(b"no es xml").decode("ascii")):
    try:
        sri.obtener_xml_autorizado(CLAVE, sesion=SesionFalsa(RespuestaFalsa(respuesta_soap(comprobante=basura))))
    except sri.SRIError as exc:
        assert "XML" in str(exc) or "base64" in str(exc)
    else:
        raise AssertionError("Debía rechazar el comprobante")

# La clave se valida antes de salir a la red.
try:
    sri.obtener_xml_autorizado("123")
except ValueError as exc:
    assert "49" in str(exc)
else:
    raise AssertionError("Debía rechazar la clave corta")

# Reintenta ante caída de red y 5xx, y no espera de verdad.
sesion = SesionFalsa(
    requests.ConnectionError("sin red"),
    RespuestaFalsa(b"<error/>", estado_http=503),
    RespuestaFalsa(respuesta_soap()),
)
with patch("src.sri.time.sleep") as dormir:
    assert sri.obtener_xml_autorizado(CLAVE, sesion=sesion) == XML
assert len(sesion.llamadas) == 3
assert [c.args[0] for c in dormir.call_args_list] == [2, 4]

# Agotados los intentos, el error es de SRI y no de requests.
try:
    with patch("src.sri.time.sleep"):
        sri.obtener_xml_autorizado(
            CLAVE, sesion=SesionFalsa(*[requests.Timeout("lento")] * 3)
        )
except sri.SRIError as exc:
    assert "No se pudo consultar el SRI" in str(exc)
else:
    raise AssertionError("Debía fallar tras los reintentos")

# --- Fase 2: ruta destino y subida al segundo Data Lake ---
from src import datalake_envio

DESTINO = f"16/0992106891001/2026/12/09/07/{CLAVE}.xml"
assert datalake_envio.ruta_destino("16", "0992106891001", CLAVE) == DESTINO

for invalido in (("abc", "0992106891001", CLAVE), ("16", "123", CLAVE), ("16", "0992106891001", "123")):
    try:
        datalake_envio.ruta_destino(*invalido)
    except ValueError:
        pass
    else:
        raise AssertionError(f"Debía rechazar {invalido}")


class BlobFalso:
    def __init__(self):
        self.llamadas = []

    def upload_blob(self, datos, overwrite=False):
        self.llamadas.append({"datos": datos, "overwrite": overwrite})


class ContenedorFalso:
    def __init__(self):
        self.blob = BlobFalso()
        self.rutas = []

    def get_blob_client(self, ruta):
        self.rutas.append(ruta)
        return self.blob


xml_con_acentos = XML.replace("infoTributaria", "información")
contenedor = ContenedorFalso()
datalake_envio.subir_xml(DESTINO, xml_con_acentos, contenedor=contenedor)
assert contenedor.rutas == [DESTINO]
assert contenedor.blob.llamadas[0]["overwrite"] is True
assert "información".encode("utf-8") in contenedor.blob.llamadas[0]["datos"]

# Sin configuración del DL2, el error dice qué falta en .env.
with patch.object(datalake_envio, "DL_ACCOUNT_URL_2", None):
    try:
        datalake_envio._contenedor()
    except RuntimeError as exc:
        assert "DL_ACCOUNT_URL_2" in str(exc)
    else:
        raise AssertionError("Debía fallar sin configuración del DL2")

# El token mantiene su formato aunque venga con '?' y se usa con el contenedor del DL2.
with (
    patch.object(datalake_envio, "DL_ACCOUNT_URL_2", "https://recepcionxml.blob.core.windows.net"),
    patch.object(datalake_envio, "DL_FILESYSTEM_2", "recepcion"),
    patch.object(datalake_envio, "DL_SAS_TOKEN", "?sv=1&sig=x"),
):
    contenedor = datalake_envio._contenedor()
assert contenedor.url.startswith("https://recepcionxml.blob.core.windows.net/recepcion")
assert "sv=1" in contenedor.url

print("verificar_envio: Fases 1-2 (SRI, ruta y subida al DL2) OK")

