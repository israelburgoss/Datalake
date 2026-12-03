import os
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from pathlib import Path
from src.config import ANIO_PROCESO, RUTA_SALIDA

MESES = [
    "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
    "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre",
]

ENCABEZADOS = [
    "FECHA", "CLAVE DE ACCESO", "RUC", "ID_SUSCRIPTOR", "ESTADO EN EL DATALAKE"
]

def _preparar_hoja(hoja, mes: int) -> None:
    hoja.title = MESES[mes-1]

    hoja.merge_cells("A1:E1")
    hoja["A1"] = MESES[mes-1]
    hoja["A1"].font = Font(bold=True)
    hoja["A1"].alignment = Alignment(horizontal="center")

    for col, texto in enumerate(ENCABEZADOS, start=1):
        celda = hoja.cell(row=2, column = col, value = texto or None)
        celda.font = Font(bold=True)

def crear_hoja(mes: int):
    libro = Workbook()
    hoja = libro.active
    _preparar_hoja(hoja, mes)
    return libro, hoja

def escribir_filas(hoja, resultados: list[dict]) -> None:
    fila = 3

    for r in resultados:
        celda_fecha = hoja.cell(row = fila, column = 1, value = r["fecha"])
        celda_fecha.number_format = "d-mmm"

        if r["fecha"] is None:
            valores = ["Sin Datos"] * 4
        else:
            valores = [r["clave"], r["ruc"], r["id"], r["estado"]]

        for col, valor in enumerate(valores, start = 2):
            hoja.cell(row = fila, column = col, value = valor)

        fila += 1

def ruta_archivo(
    id_suscriptor: str,
    mes: int,
    anio: int | None = None,
    carpeta_base: Path | str | None = None,
) -> Path:
    anio = anio or ANIO_PROCESO
    carpeta = Path(carpeta_base or RUTA_SALIDA) / f"Suscriptor {id_suscriptor}"
    carpeta.mkdir(parents=True, exist_ok=True)

    nombre = f"reporte_suscriptor{id_suscriptor}_{MESES[mes - 1].lower()}_{anio}.xlsx"
    return carpeta / nombre

def guardar_reporte(
    id_suscriptor: str,
    mes: int,
    resultados: list[dict],
    *,
    anio: int | None = None,
    carpeta_base: Path | str | None = None,
) -> Path:
    libro, hoja = crear_hoja(mes)
    escribir_filas(hoja, resultados)

    ruta = ruta_archivo(id_suscriptor, mes, anio=anio, carpeta_base=carpeta_base)
    libro.save(ruta)
    return ruta

def guardar_reporte_consolidado(
    id_suscriptor: str,
    resultados_por_mes: list[tuple[int, list[dict]]],
    *,
    carpeta_base: Path | str | None = None,
) -> Path:
    """Un libro por suscriptor con una hoja por mes."""
    libro = Workbook()
    libro.remove(libro.active)

    for mes, resultados in resultados_por_mes:
        hoja = libro.create_sheet(title=MESES[mes - 1])
        _preparar_hoja(hoja, mes)
        escribir_filas(hoja, resultados)

    carpeta = Path(carpeta_base or RUTA_SALIDA)
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"Suscriptor {id_suscriptor}.xlsx"
    temporal = ruta.with_suffix(".tmp")
    libro.save(temporal)
    os.replace(temporal, ruta)
    return ruta
