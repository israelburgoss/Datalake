import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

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

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

import consolidar_excels


def crear_reporte(ruta: Path, mes: str, fecha: datetime) -> None:
    libro = Workbook()
    hoja = libro.active
    hoja.title = mes

    hoja.merge_cells("A1:E1")
    hoja["A1"] = mes
    hoja["A1"].font = Font(bold=True)

    encabezados = (
        "FECHA",
        "CLAVE DE ACCESO",
        "RUC",
        "ID_SUSCRIPTOR",
        "ESTADO EN EL DATALAKE",
    )
    for columna, texto in enumerate(encabezados, 1):
        hoja.cell(2, columna, texto).font = Font(bold=True)

    hoja["A3"] = fecha
    hoja["A3"].number_format = "dd/mm/yyyy"
    hoja["B3"] = "CLAVE"
    hoja["C3"] = "0992106891001"
    hoja["D3"] = "40"
    hoja["E3"] = "OK"

    hoja.column_dimensions["A"].width = 18
    libro.save(ruta)
    libro.close()


def celdas_no_vacias(ruta: Path) -> int:
    libro = load_workbook(ruta, data_only=False)
    total = sum(
        valor is not None
        for hoja in libro.worksheets
        for fila in hoja.iter_rows(values_only=True)
        for valor in fila
    )
    libro.close()
    return total


with tempfile.TemporaryDirectory() as temporal:
    carpeta = Path(temporal) / "Suscriptor 40"
    carpeta.mkdir()

    marzo = carpeta / "reporte_suscriptor40_marzo_2026.xlsx"
    febrero = carpeta / "reporte_suscriptor40_febrero_2026.xlsx"
    crear_reporte(marzo, "Marzo", datetime(2026, 3, 1))
    crear_reporte(febrero, "Febrero", datetime(2026, 2, 1))

    esperado = celdas_no_vacias(marzo) + celdas_no_vacias(febrero)

    salida = consolidar_excels.consolidar_suscriptor(carpeta)
    assert salida == carpeta.parent / "Consolidado_Suscriptor 40.xlsx"
    assert not (carpeta / "Consolidado_Suscriptor 40.xlsx").exists()

    libro = load_workbook(salida, data_only=False)
    assert libro.sheetnames == ["Febrero", "Marzo"]
    assert libro["Febrero"]["A1"].value == "Febrero"
    assert [str(rango) for rango in libro["Febrero"].merged_cells.ranges] == ["A1:E1"]
    assert libro["Febrero"]["A2"].font.bold
    assert libro["Febrero"]["A3"].value == datetime(2026, 2, 1)
    assert libro["Febrero"]["A3"].number_format == "dd/mm/yyyy"
    assert libro["Febrero"].column_dimensions["A"].width == 18
    assert celdas_no_vacias(salida) == esperado
    libro.close()

    consolidar_excels.consolidar_suscriptor(carpeta)
    libro = load_workbook(salida, data_only=False)
    assert libro.sheetnames == ["Febrero", "Marzo"]
    libro.close()

print("Verificación de consolidado OK")
