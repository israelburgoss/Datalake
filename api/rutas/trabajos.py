from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse

from api.dependencias import obtener_motor
from api.modelos import (
    ArchivosRespuesta,
    CrearTrabajo,
    LogRespuesta,
    TrabajoRespuesta,
)
from api.servicios.trabajos import MotorTrabajos, TrabajoInvalido, TrabajoNoEncontrado

router = APIRouter(prefix="/trabajos", tags=["trabajos"])

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _mime(ruta: Path) -> str:
    if ruta.suffix.lower() == ".xlsx":
        return XLSX
    if ruta.suffix.lower() == ".zip":
        return "application/zip"
    return "application/octet-stream"


@router.post("", response_model=TrabajoRespuesta, status_code=201)
def crear(datos: CrearTrabajo, motor: MotorTrabajos = Depends(obtener_motor)) -> dict:
    try:
        return motor.crear(datos.tipo, datos.parametros)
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
