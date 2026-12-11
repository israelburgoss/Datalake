import base64
import os
import sys
import xml.etree.ElementTree as ET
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


# La respuesta se guarda como bloque <autorizacion> con el comprobante en CDATA.
sesion = SesionFalsa(RespuestaFalsa(respuesta_soap()))
resultado = sri.obtener_xml_autorizado(CLAVE, sesion=sesion)
assert resultado.startswith(f"{sri.DECLARACION}\n<autorizacion>")
assert "<estado>AUTORIZADO</estado>" in resultado
assert "<numeroAutorizacion>0912202607099037901700120010042013511570000000111</numeroAutorizacion>" in resultado
assert "<fechaAutorizacion>2026-12-09T08:00:00-05:00</fechaAutorizacion>" in resultado
assert "<ambiente>PRODUCCION</ambiente>" in resultado
assert f"<comprobante><![CDATA[{XML}]]></comprobante>" in resultado
assert resultado.endswith("</autorizacion>")
assert ET.fromstring(resultado).tag == "autorizacion"
llamada = sesion.llamadas[0]
assert llamada["url"] == sri.URL
assert b"autorizacionComprobante" in llamada["data"]
assert CLAVE.encode() in llamada["data"]
assert llamada["headers"]["SOAPAction"] == ""
assert "text/xml" in llamada["headers"]["Content-Type"]
assert llamada["timeout"] == 30

# El SRI puede devolver el XML en base64 en vez de CDATA.
en_base64 = base64.b64encode(XML.encode("utf-8")).decode("ascii")
bloque = sri.obtener_xml_autorizado(CLAVE, sesion=SesionFalsa(RespuestaFalsa(respuesta_soap(comprobante=en_base64))))
assert f"<comprobante><![CDATA[{XML}]]></comprobante>" in bloque
assert en_base64 not in bloque

# También puede venir escapado (&lt;), como en la respuesta real.
escapado = XML.replace("<", "&lt;").replace(">", "&gt;")
bloque = sri.obtener_xml_autorizado(CLAVE, sesion=SesionFalsa(RespuestaFalsa(respuesta_soap(comprobante=escapado))))
assert f"<comprobante><![CDATA[{XML}]]></comprobante>" in bloque
assert "&lt;?xml" not in bloque

# Una barra invertida seguida de un dígito en el comprobante no debe leerse como grupo de re.sub.
con_barras = XML.replace("</factura>", "<detalle>Ruta C:\\4\\datos</detalle></factura>")
escapado = con_barras.replace("<", "&lt;").replace(">", "&gt;")
bloque = sri.obtener_xml_autorizado(
    CLAVE, sesion=SesionFalsa(RespuestaFalsa(respuesta_soap(comprobante=escapado)))
)
assert f"<comprobante><![CDATA[{con_barras}]]></comprobante>" in bloque
assert "Ruta C:\\4\\datos" in bloque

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
    reintento = sri.obtener_xml_autorizado(CLAVE, sesion=sesion)
assert reintento.startswith(f"{sri.DECLARACION}\n<autorizacion>")
assert f"<comprobante><![CDATA[{XML}]]></comprobante>" in reintento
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

with patch.object(datalake_envio, "DL_SAS_TOKEN_2", None):
    try:
        datalake_envio._contenedor()
    except RuntimeError as exc:
        assert "DL_SAS_TOKEN_2" in str(exc)
    else:
        raise AssertionError("Debía fallar sin el token del DL2")

# El token mantiene su formato aunque venga con '?' y se usa con el contenedor del DL2.
with (
    patch.object(datalake_envio, "DL_ACCOUNT_URL_2", "https://recepcionxml.blob.core.windows.net"),
    patch.object(datalake_envio, "DL_FILESYSTEM_2", "recepcion"),
    patch.object(datalake_envio, "DL_SAS_TOKEN_2", "?sv=2&sig=x"),
):
    contenedor = datalake_envio._contenedor()
assert contenedor.url.startswith("https://recepcionxml.blob.core.windows.net/recepcion")
assert "sv=2" in contenedor.url

# --- Fase 4: worker y endpoint de envio ---
import tempfile
import time

from fastapi.testclient import TestClient

from api.main import app
from api.servicios import envio
from api.servicios.trabajos import MotorTrabajos


class ContextoFalso:
    def __init__(self, cancelar_despues=None, carpeta=None):
        self.lineas = []
        self.progresos = []
        self.resumenes = []
        self.cancelar_despues = cancelar_despues
        self.carpeta = Path(carpeta) if carpeta else Path(tempfile.mkdtemp())

    def log(self, mensaje):
        self.lineas.append(mensaje)

    def progreso(self, actual, total=None, unidad=""):
        self.progresos.append((actual, total, unidad))

    def resumen(self, datos):
        self.resumenes.append(datos)

    def cancelado(self):
        if self.cancelar_despues is None:
            return False
        return len(self.progresos) > self.cancelar_despues


def ejecutar_envio(*, comprobante=None, error_sri=None):
    """Corre el worker con SQL, SRI y subida simulados y devuelve lo observado."""
    enviados = []
    ctx = ContextoFalso()

    def consultar(clave):
        if error_sri:
            raise error_sri
        return xml

    with (
        patch.object(envio, "verificar_configuracion"),
        patch.object(envio, "obtener_comprobante_envio", return_value=comprobante),
        patch.object(envio, "obtener_xml_autorizado", side_effect=consultar),
        patch.object(
            envio,
            "subir_xml",
            side_effect=lambda ruta, contenido: enviados.append((ruta, contenido)),
        ),
    ):
        resultado = envio.ejecutar(ctx, {"id_suscriptor": "16", "clave": CLAVE})

    return ctx, resultado, enviados


def ejecutar_rango(
    *, filas, error_claves=(), error_inesperado=(), cancelar_despues=None, carpeta=None
):
    """Corre el worker del rango con SQL, SRI y subida simulados."""
    enviados = []
    ctx = ContextoFalso(cancelar_despues=cancelar_despues, carpeta=carpeta)

    def consultar(clave):
        if clave in error_claves:
            raise sri.SRIError("no autorizado")
        if clave in error_inesperado:
            raise RuntimeError("fallo inesperado")
        return xml

    with (
        patch.object(envio, "verificar_configuracion"),
        patch.object(envio, "obtener_comprobantes_envio", return_value=filas),
        patch.object(envio, "obtener_xml_autorizado", side_effect=consultar),
        patch.object(
            envio,
            "subir_xml",
            side_effect=lambda ruta, contenido: enviados.append((ruta, contenido)),
        ),
    ):
        resultado = envio.ejecutar(
            ctx, {"id_suscriptor": "16", "desde": "2026-12-09", "hasta": "2026-12-09"}
        )

    return ctx, resultado, enviados


xml = "<factura/>"
comprobante = {"CLAVE_ACCESO": CLAVE, "RUC_DESTINATARIO": "0990017514001"}
DESTINO_COMPROBANTE = f"16/0990017514001/2026/12/09/07/{CLAVE}.xml"
ctx, resultado, enviados = ejecutar_envio(comprobante=comprobante)
assert resultado["resumen"] == {"ENVIADO": 1, "ERROR": 0}
assert resultado["ruta"] == DESTINO_COMPROBANTE
assert enviados == [(DESTINO_COMPROBANTE, xml)]
assert ctx.progresos == [(0, 1, "comprobantes"), (1, 1, "comprobantes")]
assert ctx.resumenes == [{"ENVIADO": 1, "ERROR": 0}]
assert any("ENVIADO" in linea and DESTINO_COMPROBANTE in linea for linea in ctx.lineas)
assert any("..." in linea for linea in ctx.lineas)

# Sin fila en SQL, error y no se consulta al SRI.
ctx, resultado, enviados = ejecutar_envio(comprobante=None)
assert resultado["resumen"] == {"ENVIADO": 0, "ERROR": 1}
assert resultado["ruta"] is None and enviados == []
assert any("no existe" in linea for linea in ctx.lineas)

# El SRI falla: se registra el error y el trabajo no se cae.
ctx, resultado, enviados = ejecutar_envio(
    comprobante=comprobante, error_sri=sri.SRIError("no autorizado")
)
assert resultado["resumen"] == {"ENVIADO": 0, "ERROR": 1}
assert enviados == []

# Un RUC inválido no intenta subir nada.
ctx, resultado, enviados = ejecutar_envio(
    comprobante={"CLAVE_ACCESO": CLAVE, "RUC_DESTINATARIO": "123"}
)
assert resultado["resumen"] == {"ENVIADO": 0, "ERROR": 1}
assert enviados == []

# --- Rango: envía todas las claves VAS de los días elegidos ---
otra = "0912202607099037901700120010042013516420000000116"
filas = [
    {"CLAVE_ACCESO": CLAVE, "RUC_DESTINATARIO": "0990017514001"},
    {"CLAVE_ACCESO": otra, "RUC_DESTINATARIO": "0990017514001"},
]
ctx, resultado, enviados = ejecutar_rango(filas=filas)
assert resultado["resumen"] == {"ENVIADO": 2, "ERROR": 0}
assert resultado["desde"] == "2026-12-09" and resultado["hasta"] == "2026-12-09"
assert [ruta for ruta, _ in enviados] == [
    f"16/0990017514001/2026/12/09/07/{CLAVE}.xml",
    f"16/0990017514001/2026/12/09/07/{otra}.xml",
]
assert ctx.progresos == [
    (0, 2, "comprobantes"),
    (1, 2, "comprobantes"),
    (2, 2, "comprobantes"),
]
assert ctx.resumenes == [{"ENVIADO": 2, "ERROR": 0}]
assert any("ENVIADO" in linea and "..." in linea for linea in ctx.lineas)

# Una clave que falla no corta el resto del rango.
ctx, resultado, enviados = ejecutar_rango(filas=filas, error_claves={otra})
assert resultado["resumen"] == {"ENVIADO": 1, "ERROR": 1}
assert [ruta for ruta, _ in enviados] == [f"16/0990017514001/2026/12/09/07/{CLAVE}.xml"]
assert any("ERROR" in linea and "..." in linea for linea in ctx.lineas)

# Un error inesperado en una clave tampoco corta el rango.
ctx, resultado, enviados = ejecutar_rango(filas=filas, error_inesperado={otra})
assert resultado["resumen"] == {"ENVIADO": 1, "ERROR": 1}
assert [ruta for ruta, _ in enviados] == [f"16/0990017514001/2026/12/09/07/{CLAVE}.xml"]
assert any("RuntimeError: fallo inesperado" in linea for linea in ctx.lineas)

# --- Reanudar: el checkpoint evita reenviar lo que ya salió ---
with tempfile.TemporaryDirectory() as temporal:
    ctx, resultado, enviados = ejecutar_rango(
        filas=filas, error_claves={otra}, carpeta=temporal
    )
    assert resultado["resumen"] == {"ENVIADO": 1, "ERROR": 1}
    assert (Path(temporal) / "enviados.txt").read_text(encoding="utf-8").split() == [CLAVE]

    ctx, resultado, enviados = ejecutar_rango(filas=filas, carpeta=temporal)
    assert [ruta for ruta, _ in enviados] == [
        f"16/0990017514001/2026/12/09/07/{otra}.xml"
    ]
    assert resultado["resumen"] == {"ENVIADO": 2, "ERROR": 0}
    assert any("Reanudando: 1" in linea for linea in ctx.lineas)
    assert ctx.progresos[0] == (1, 2, "comprobantes")
    assert set((Path(temporal) / "enviados.txt").read_text(encoding="utf-8").split()) == {
        CLAVE,
        otra,
    }

    # Con todo enviado no se vuelve a consultar el SRI.
    ctx, resultado, enviados = ejecutar_rango(filas=filas, carpeta=temporal)
    assert enviados == []
    assert resultado["resumen"] == {"ENVIADO": 2, "ERROR": 0}

# --- Reanudar un trabajo anterior: reconstruye el avance desde el log ---
with tempfile.TemporaryDirectory() as temporal:
    carpeta = Path(temporal)
    (carpeta / "log.txt").write_text(
        "[10:00:00] Trabajo iniciado\n"
        f"[10:00:01] {envio.enmascarar(CLAVE)} | ENVIADO a cualquier/ruta.xml\n"
        f"[10:00:02] {envio.enmascarar(otra)} | ERROR: no autorizado\n",
        encoding="utf-8",
    )
    ctx, resultado, enviados = ejecutar_rango(filas=filas, carpeta=carpeta)
    assert [ruta for ruta, _ in enviados] == [
        f"16/0990017514001/2026/12/09/07/{otra}.xml"
    ]
    assert resultado["resumen"] == {"ENVIADO": 2, "ERROR": 0}
    assert any("Reanudando: 1" in linea for linea in ctx.lineas)
    assert set((carpeta / "enviados.txt").read_text(encoding="utf-8").split()) == {
        CLAVE,
        otra,
    }

# Si el log no coincide con la lista actual, se reenvía todo.
with tempfile.TemporaryDirectory() as temporal:
    carpeta = Path(temporal)
    (carpeta / "log.txt").write_text(
        f"[10:00:01] {envio.enmascarar('0' * 49)} | ENVIADO a x.xml\n",
        encoding="utf-8",
    )
    ctx, resultado, enviados = ejecutar_rango(filas=filas, carpeta=carpeta)
    assert len(enviados) == 2
    assert any("No se pudo reconstruir" in linea for linea in ctx.lineas)

# Un rango sin comprobantes no falla: queda 0/0.
ctx, resultado, enviados = ejecutar_rango(filas=[])
assert resultado["resumen"] == {"ENVIADO": 0, "ERROR": 0}
assert enviados == []
assert ctx.progresos == [(0, 0, "comprobantes")]
assert any("Sin comprobantes" in linea for linea in ctx.lineas)

# Cancelado: no sigue con la siguiente clave.
ctx, resultado, enviados = ejecutar_rango(filas=filas, cancelar_despues=1)
assert resultado["resumen"] == {"ENVIADO": 1, "ERROR": 0}
assert len(enviados) == 1
assert any("cancelado" in linea.lower() for linea in ctx.lineas)

# Validaciones previas: clave, fecha y suscriptor.
for parametros in (
    {"id_suscriptor": "abc", "clave": CLAVE},
    {"id_suscriptor": "16", "clave": "123"},
    {"id_suscriptor": "16", "clave": "31132026" + "07" + "0" * 39},
):
    try:
        envio.preparar_parametros(parametros)
    except ValueError:
        pass
    else:
        raise AssertionError(f"Debía rechazar {parametros}")

# Modo rango: normaliza las fechas y exige ambas.
assert envio.preparar_parametros(
    {"id_suscriptor": "16", "desde": "2026-12-09", "hasta": "2026-12-09"}
) == {"id_suscriptor": "16", "desde": "2026-12-09", "hasta": "2026-12-09"}
assert envio.preparar_parametros(
    {"id_suscriptor": "16", "desde": "2026-12-09", "hasta": "2026-12-10"}
)["hasta"] == "2026-12-10"
assert envio.preparar_parametros({"id_suscriptor": "16", "clave": CLAVE}) == {
    "id_suscriptor": "16",
    "clave": CLAVE,
}

for parametros in (
    {"id_suscriptor": "16"},
    {"id_suscriptor": "16", "desde": "2026-12-09"},
    {"id_suscriptor": "16", "desde": "2026-12-10", "hasta": "2026-12-09"},
    {"id_suscriptor": "16", "desde": "2026-13-09", "hasta": "2026-12-09"},
    {"id_suscriptor": "16", "desde": "09-12-2026", "hasta": "2026-12-09"},
):
    try:
        envio.preparar_parametros(parametros)
    except ValueError:
        pass
    else:
        raise AssertionError(f"Debía rechazar {parametros}")

# Sin configuración del DL2 el trabajo falla entero.
with patch.object(envio, "verificar_configuracion", side_effect=RuntimeError("Faltan variables")):
    try:
        envio.ejecutar(ContextoFalso(), {"id_suscriptor": "16", "clave": CLAVE})
    except RuntimeError:
        pass
    else:
        raise AssertionError("Debía fallar sin configuración del DL2")

# --- Endpoint POST /api/trabajos/envio ---
with tempfile.TemporaryDirectory() as temporal:
    motor = MotorTrabajos(Path(temporal) / "trabajos", max_ligeros=1, max_pesados=1)
    motor.registrar("envio", lambda ctx, parametros: ctx.resumen({"ENVIADO": 1}))
    app.state.motor = motor
    cliente = TestClient(app)

    respuesta = cliente.post(
        "/api/trabajos/envio", json={"id_suscriptor": "16", "clave": CLAVE}
    )
    assert respuesta.status_code == 201
    assert respuesta.json()["tipo"] == "envio"

    limite = time.time() + 5
    detalle = respuesta.json()
    while time.time() < limite:
        detalle = cliente.get(f"/api/trabajos/{detalle['id']}").json()
        if detalle["estado"] in {"completado", "fallido", "cancelado"}:
            break
        time.sleep(0.02)
    assert detalle["estado"] == "completado"
    assert detalle["resumen"] == {"ENVIADO": 1}

    corta = cliente.post("/api/trabajos/envio", json={"id_suscriptor": "16", "clave": "123"})
    assert corta.status_code == 400
    assert "49" in corta.json()["detail"]

    mal_id = cliente.post("/api/trabajos/envio", json={"id_suscriptor": "abc", "clave": CLAVE})
    assert mal_id.status_code == 400
    assert "numérico" in mal_id.json()["detail"]

    # Modo rango: se acepta y se guardan las fechas normalizadas.
    rango = cliente.post(
        "/api/trabajos/envio",
        json={"id_suscriptor": "16", "desde": "2026-12-09", "hasta": "2026-12-10"},
    )
    assert rango.status_code == 201
    guardado = cliente.get(f"/api/trabajos/{rango.json()['id']}").json()
    assert guardado["parametros"] == {
        "id_suscriptor": "16",
        "desde": "2026-12-09",
        "hasta": "2026-12-10",
    }

    invertido = cliente.post(
        "/api/trabajos/envio",
        json={"id_suscriptor": "16", "desde": "2026-12-10", "hasta": "2026-12-09"},
    )
    assert invertido.status_code == 400
    assert "mayor" in invertido.json()["detail"]

    fecha_mala = cliente.post(
        "/api/trabajos/envio",
        json={"id_suscriptor": "16", "desde": "2026-13-01", "hasta": "2026-12-09"},
    )
    assert fecha_mala.status_code == 400
    assert "fecha" in fecha_mala.json()["detail"].lower()

    sin_clave = cliente.post("/api/trabajos/envio", json={"id_suscriptor": "16"})
    assert sin_clave.status_code == 400
    assert "fecha" in sin_clave.json()["detail"].lower()

    motor.detener(esperar=True)

# El envío queda registrado como reanudable: botón web y recuperación tras reinicio.
from api import dependencias

with tempfile.TemporaryDirectory() as temporal:
    with (
        patch.object(dependencias, "WEB_ESTADO_DIR", Path(temporal) / "trabajos"),
        patch.object(MotorTrabajos, "registrar") as registrar,
        patch.object(MotorTrabajos, "recuperar"),
    ):
        motor_registro = dependencias.crear_motor()

    llamadas = {llamada.args[0]: llamada.kwargs for llamada in registrar.call_args_list}
    assert llamadas["envio"].get("reanudable") is True
    motor_registro.detener()

print("verificar_envio: Fases 1-4 (SRI, DL2, SQL, worker y API) OK")

