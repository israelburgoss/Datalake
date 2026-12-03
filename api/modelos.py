from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class CrearTrabajo(BaseModel):
    tipo: str = Field(min_length=1)
    parametros: dict[str, Any] = Field(default_factory=dict)


class Progreso(BaseModel):
    actual: int = 0
    total: int | None = None
    unidad: str = ""


class TrabajoRespuesta(BaseModel):
    id: str
    tipo: str
    parametros: dict[str, Any] = Field(default_factory=dict)
    estado: str
    creado_en: str | None = None
    iniciado_en: str | None = None
    terminado_en: str | None = None
    progreso: Progreso = Field(default_factory=Progreso)
    resumen: dict[str, Any] = Field(default_factory=dict)
    resultado: Any = None
    error: str | None = None


class LogRespuesta(BaseModel):
    lineas: list[str]
    siguiente: int


class ArchivoInfo(BaseModel):
    nombre: str
    tamano: int


class ArchivosRespuesta(BaseModel):
    archivos: list[ArchivoInfo]
