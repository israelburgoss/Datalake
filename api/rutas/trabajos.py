import tempfile
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse

from api.dependencias import obtener_motor
from api.modelos import (
    ArchivosRespuesta,
    CrearCompleto,
    CrearEnvio,
    CrearSuscriptor,
    CrearTrabajo,
    LogRespuesta,
    ResumenSuscriptoresRespuesta,
    TrabajoRespuesta,
)
from api.servicios.analisis_completo import preparar_parametros as preparar_completo
from api.servicios.analisis_suscriptor import preparar_parametros as preparar_suscriptor
from api.servicios.envio import preparar_parametros as preparar_envio
from api.servicios.trabajos import MotorTrabajos, TrabajoInvalido, TrabajoNoEncontrado
from src.claves_manuales import leer_cola
from src.fechas import meses_disponibles
from src.suscriptores import SUSCRIPTORES

router = APIRouter(prefix="/trabajos", tags=["trabajos"])

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_BYTES = 5 * 1024 * 1024
MAX_CLAVES = 500
EXTENSIONES = {".txt", ".xlsx"}


def _mime(ruta: Path) -> str:
    if ruta.suffix.lower() == ".xlsx":
        return XLSX
    if ruta.suffix.lower() == ".zip":
        return "application/zip"
    return "application/octet-stream"


def _validar_entrada(nombre: str, contenido: bytes, id_suscriptor: str | None) -> None:
    with tempfile.TemporaryDirectory() as temporal:
        ruta = Path(temporal) / nombre
        ruta.write_bytes(contenido)
        try:
            cola = leer_cola(ruta, id_suscriptor)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"No se pudo leer el archivo: {exc}") from exc

    if not cola:
        raise HTTPException(status_code=400, detail="No se encontraron claves en el archivo")
    if len(cola) > MAX_CLAVES:
        raise HTTPException(
            status_code=400,
            detail=f"El archivo supera el máximo de {MAX_CLAVES} claves",
        )


@router.post("", response_model=TrabajoRespuesta, status_code=201)
def crear(datos: CrearTrabajo, motor: MotorTrabajos = Depends(obtener_motor)) -> dict:
    try:
        return motor.crear(datos.tipo, datos.parametros)
    except TrabajoInvalido as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/archivo", response_model=TrabajoRespuesta, status_code=201)
async def crear_archivo(
    archivo: UploadFile = File(...),
    id_suscriptor: str | None = Form(None),
    motor: MotorTrabajos = Depends(obtener_motor),
) -> dict:
    nombre = Path(archivo.filename or "").name
    if not nombre or Path(nombre).suffix.lower() not in EXTENSIONES:
        raise HTTPException(status_code=400, detail="Usa un archivo .txt o .xlsx")

    id_suscriptor = (id_suscriptor or "").strip() or None
    if id_suscriptor and not id_suscriptor.isdigit():
        raise HTTPException(status_code=400, detail="id_suscriptor debe ser numérico")

    contenido = await archivo.read()
    if len(contenido) > MAX_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"El archivo supera los {MAX_BYTES // (1024 * 1024)} MB",
        )

    _validar_entrada(nombre, contenido, id_suscriptor)

    try:
        return motor.crear(
            "archivo",
            {"archivo": nombre, "id_suscriptor": id_suscriptor},
            archivos_entrada={nombre: contenido},
        )
    except TrabajoInvalido as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/opciones")
def opciones() -> dict:
    """Años y meses que se pueden analizar."""
    hoy = date.today()
    anios = []
    for anio in (hoy.year - 1, hoy.year):
        meses = meses_disponibles(anio, hoy)
        if meses:
            anios.append({"anio": anio, "meses": meses})
    return {"anios": anios, "suscriptores": len(SUSCRIPTORES)}


@router.post("/suscriptor", response_model=TrabajoRespuesta, status_code=201)
def crear_suscriptor(
    datos: CrearSuscriptor,
    motor: MotorTrabajos = Depends(obtener_motor),
) -> dict:
    parametros = datos.model_dump()
    try:
        preparar_suscriptor(parametros)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        return motor.crear("suscriptor", parametros)
    except TrabajoInvalido as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/completo", response_model=TrabajoRespuesta, status_code=201)
def crear_completo(
    datos: CrearCompleto,
    motor: MotorTrabajos = Depends(obtener_motor),
) -> dict:
    parametros = datos.model_dump()
    try:
        preparar_completo(parametros)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        return motor.crear("completo", parametros)
    except TrabajoInvalido as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/envio", response_model=TrabajoRespuesta, status_code=201)
def crear_envio(
    datos: CrearEnvio,
    motor: MotorTrabajos = Depends(obtener_motor),
) -> dict:
    parametros = datos.model_dump()
    try:
        parametros = preparar_envio(parametros)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        return motor.crear("envio", parametros)
    except TrabajoInvalido as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("", response_model=list[TrabajoRespuesta])
def listar(
    limite: int = Query(20, ge=1, le=100),
    motor: MotorTrabajos = Depends(obtener_motor),
) -> list[dict]:
    return motor.listar(limite)


@router.get("/{id_trabajo}", response_model=TrabajoRespuesta)
def detalle(id_trabajo: str, motor: MotorTrabajos = Depends(obtener_motor)) -> dict:
    try:
        return motor.detalle(id_trabajo)
    except TrabajoNoEncontrado as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{id_trabajo}/log", response_model=LogRespuesta)
def log(
    id_trabajo: str,
    desde: int = Query(0, ge=0),
    motor: MotorTrabajos = Depends(obtener_motor),
) -> dict:
    try:
        lineas, siguiente = motor.leer_log(id_trabajo, desde)
    except TrabajoNoEncontrado as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"lineas": lineas, "siguiente": siguiente}


@router.get("/{id_trabajo}/archivos", response_model=ArchivosRespuesta)
def archivos(id_trabajo: str, motor: MotorTrabajos = Depends(obtener_motor)) -> dict:
    try:
        return {"archivos": motor.archivos(id_trabajo)}
    except TrabajoNoEncontrado as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{id_trabajo}/resumen-suscriptores", response_model=ResumenSuscriptoresRespuesta)
def resumen_suscriptores(
    id_trabajo: str, motor: MotorTrabajos = Depends(obtener_motor)
) -> dict:
    try:
        return motor.resumen_suscriptores(id_trabajo)
    except TrabajoNoEncontrado as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{id_trabajo}/descarga")
def descargar(id_trabajo: str, motor: MotorTrabajos = Depends(obtener_motor)) -> FileResponse:
    try:
        ruta, nombre = motor.preparar_descarga(id_trabajo)
    except TrabajoNoEncontrado as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(ruta, filename=nombre, media_type=_mime(ruta))


@router.post("/{id_trabajo}/cancelar", response_model=TrabajoRespuesta)
def cancelar(id_trabajo: str, motor: MotorTrabajos = Depends(obtener_motor)) -> dict:
    try:
        return motor.cancelar(id_trabajo)
    except TrabajoNoEncontrado as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{id_trabajo}/reanudar", response_model=TrabajoRespuesta)
def reanudar(id_trabajo: str, motor: MotorTrabajos = Depends(obtener_motor)) -> dict:
    try:
        return motor.reanudar(id_trabajo)
    except TrabajoNoEncontrado as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except TrabajoInvalido as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
