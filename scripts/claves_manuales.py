import argparse
import sys
from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from src.clave_acceso import desglosar, es_valida
from src.config import RUTA_SALIDA
from src.data_lake import existe_comprobante, existe_comprobante_firmado
from src.exportar_excel import ENCABEZADOS


def leer_claves(archivo: Path) -> list[str]:
    return [
        linea.strip()
        for linea in archivo.read_text(encoding="utf-8").splitlines()
        if linea.strip()
    ]


def clasificar(id_suscriptor: str, clave: str) -> dict:
    if not es_valida(clave):
        return {
            "fecha": None, "clave": clave, "ruc": "-",
            "id": id_suscriptor, "estado": "INVALIDA",
        }

    datos = desglosar(clave)
    try:
        fecha = date(int(datos["anio"]), int(datos["mes"]), int(datos["dia"]))
    except ValueError:
        fecha = None

    if existe_comprobante(id_suscriptor, clave):
        estado = "OK"
    elif existe_comprobante_firmado(id_suscriptor, clave):
        estado = "OK-FIRMADO"
    else:
        estado = "NOT FOUND"

    return {
        "fecha": fecha, "clave": clave, "ruc": datos["ruc"],
        "id": id_suscriptor, "estado": estado,
    }


def guardar_resultados(id_suscriptor: str, resultados: list[dict]) -> Path:
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Claves"

    for columna, texto in enumerate(ENCABEZADOS, start=1):
        hoja.cell(row=1, column=columna, value=texto).font = Font(bold=True)

    for fila, r in enumerate(resultados, start=2):
        valores = (r["fecha"], r["clave"], r["ruc"], r["id"], r["estado"])
        for columna, valor in enumerate(valores, start=1):
            celda = hoja.cell(row=fila, column=columna, value=valor)
            if columna == 1:
                celda.number_format = "d-mmm"

    carpeta = Path(RUTA_SALIDA) / f"Suscriptor {id_suscriptor}"
    carpeta.mkdir(parents=True, exist_ok=True)

    nombre = f"reporte_claves_manuales_{datetime.now():%Y%m%d_%H%M%S}.xlsx"
    ruta = carpeta / nombre
    libro.save(ruta)
    return ruta


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--id-suscriptor", required=True)
    parser.add_argument("--archivo", required=True, type=Path)
    args = parser.parse_args()

    if not args.id_suscriptor.isdigit():
        parser.error("--id-suscriptor debe ser un número")

    resultados = [clasificar(args.id_suscriptor, clave) for clave in leer_claves(args.archivo)]

    for r in resultados:
        print(f"CLAVE: {r['clave']} | RUC: {r['ruc']} | ID SUSCRIPTOR: {r['id']} | {r['estado']}")

    ruta = guardar_resultados(args.id_suscriptor, resultados)
    print(f"\nReporte guardado en: {ruta}")


if __name__ == "__main__":
    main()
