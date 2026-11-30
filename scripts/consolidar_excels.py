import sys
from copy import copy
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import MergedCell

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from src.config import RUTA_SALIDA

MESES = (
    "Febrero",
    "Marzo",
    "Abril",
    "Mayo",
    "Junio",
    "Julio",
    "Agosto",
    "Septiembre",
    "Octubre",
)
PREFIJO = "reporte_suscriptor"


def _indice_mes(nombre: str) -> int:
    try:
        return MESES.index(nombre)
    except ValueError:
        return len(MESES)


def _copiar_hoja(origen, destino) -> None:
    for fila in origen.iter_rows():
        for celda in fila:
            if isinstance(celda, MergedCell):
                continue

            nueva = destino[celda.coordinate]
            nueva.value = celda.value
            nueva.font = copy(celda.font)
            nueva.fill = copy(celda.fill)
            nueva.border = copy(celda.border)
            nueva.alignment = copy(celda.alignment)
            nueva.protection = copy(celda.protection)
            nueva.number_format = celda.number_format

    for rango in origen.merged_cells.ranges:
        destino.merge_cells(str(rango))

    for clave, dimension in origen.column_dimensions.items():
        destino.column_dimensions[clave].width = dimension.width
        destino.column_dimensions[clave].hidden = dimension.hidden

    for fila, dimension in origen.row_dimensions.items():
        destino.row_dimensions[fila].height = dimension.height
        destino.row_dimensions[fila].hidden = dimension.hidden

    destino.freeze_panes = origen.freeze_panes


def consolidar_suscriptor(carpeta: Path) -> Path:
    id_suscriptor = carpeta.name.split()[-1]
    archivos = sorted(carpeta.glob(f"{PREFIJO}*_2026.xlsx"))

    hojas = []
    for archivo in archivos:
        libro = load_workbook(archivo, data_only=False)
        for hoja in libro.worksheets:
            hojas.append((_indice_mes(hoja.title), hoja.title, libro, hoja))

    hojas.sort(key=lambda item: (item[0], item[1]))

    consolidado = Workbook()
    consolidado.remove(consolidado.active)

    for _, titulo, _, hoja in hojas:
        destino = consolidado.create_sheet(title=titulo[:31])
        _copiar_hoja(hoja, destino)

    salida = carpeta.parent / f"Consolidado_Suscriptor {id_suscriptor}.xlsx"
    consolidado.save(salida)

    for _, _, libro, _ in hojas:
        libro.close()

    return salida


def main() -> None:
    raiz = Path(RUTA_SALIDA)
    carpetas = sorted(
        (p for p in raiz.glob("Suscriptor *") if p.is_dir()),
        key=lambda p: int(p.name.split()[-1]),
    )

    for carpeta in carpetas:
        salida = consolidar_suscriptor(carpeta)
        print(f"Consolidado: {salida}")

    print(f"Terminado: {len(carpetas)} suscriptores")


if __name__ == "__main__":
    main()
