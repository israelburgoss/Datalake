import argparse
import sys
from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from src.clave_acceso import desglosar, es_valida
from src.config import RUTA_SALIDA
from src.data_lake import existe_comprobante, existe_comprobante_firmado
from src.exportar_excel import ENCABEZADOS

CABECERAS_ID = {"IDSUSCRIPTOR", "ID"}
CABECERAS_CLAVE = {"CLAVEDEACCESO", "CLAVEACCESO", "CLAVE"}


def _texto(valor) -> str:
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor).strip()


def _celda(fila: tuple, indice: int) -> str:
    return _texto(fila[indice]) if indice < len(fila) else ""


def _leer_txt(archivo: Path, id_por_defecto: str | None) -> list[tuple[str, str]]:
    cola = []

    for numero, linea in enumerate(archivo.read_text(encoding="utf-8").splitlines(), start=1):
        partes = linea.split()
        if not partes:
            continue

        if len(partes) == 1 and id_por_defecto:
            id_suscriptor, clave = id_por_defecto, partes[0]
        elif len(partes) == 2:
            id_suscriptor, clave = partes
        else:
            raise ValueError(
                f"Línea {numero}: se esperaba 'id_suscriptor clave' o solo la clave"
            )

        if not id_suscriptor.isdigit():
            raise ValueError(f"Línea {numero}: id_suscriptor no numérico: {id_suscriptor!r}")

        cola.append((id_suscriptor, clave))

    return cola


def _cabecera(fila: tuple) -> tuple[int, int] | None:
    normalizadas = ["".join(c for c in _texto(valor).upper() if c.isalnum()) for valor in fila]
    columnas_id = [i for i, valor in enumerate(normalizadas) if valor in CABECERAS_ID]
    columnas_clave = [i for i, valor in enumerate(normalizadas) if valor in CABECERAS_CLAVE]

    if columnas_id and columnas_clave:
        return columnas_id[0], columnas_clave[0]
    return None


def _leer_hoja(hoja) -> list[tuple[str, str]]:
    filas = list(hoja.iter_rows(values_only=True))
    columna_id, columna_clave, inicio = 0, 1, 0

    for posicion, fila in enumerate(filas[:5]):
        columnas = _cabecera(fila)
        if columnas:
            columna_id, columna_clave = columnas
            inicio = posicion + 1
            break

    cola = []
    for indice, fila in enumerate(filas[inicio:], start=inicio + 1):
        id_suscriptor = _celda(fila, columna_id)
        clave = _celda(fila, columna_clave)

        if not id_suscriptor and not clave:
            continue
        if not id_suscriptor.isdigit():
            raise ValueError(
                f"Hoja '{hoja.title}', fila {indice}: id_suscriptor no numérico: {id_suscriptor!r}"
            )
        if not clave:
            raise ValueError(f"Hoja '{hoja.title}', fila {indice}: falta la clave de acceso")

        cola.append((id_suscriptor, clave))

    return cola


def _leer_excel(archivo: Path) -> list[tuple[str, str]]:
    libro = load_workbook(archivo, read_only=True, data_only=True)
    try:
        cola = []
        for hoja in libro.worksheets:
            cola.extend(_leer_hoja(hoja))
        return cola
    finally:
        libro.close()


def leer_cola(archivo: Path, id_por_defecto: str | None = None) -> list[tuple[str, str]]:
    sufijo = archivo.suffix.lower()
    if sufijo == ".txt":
        return _leer_txt(archivo, id_por_defecto)
    if sufijo == ".xlsx":
        return _leer_excel(archivo)
    raise ValueError(f"Formato no soportado: {archivo.name}. Usa .txt o .xlsx")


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


def guardar_resultados(id_suscriptor: str, resultados: list[dict], marca: str) -> Path:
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

    ruta = carpeta / f"reporte_claves_manuales_{marca}.xlsx"
    libro.save(ruta)
    return ruta


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--id-suscriptor", help="usar solo si el .txt no trae el id")
    parser.add_argument("--archivo", required=True, type=Path)
    args = parser.parse_args()

    if args.id_suscriptor and not args.id_suscriptor.isdigit():
        parser.error("--id-suscriptor debe ser un número")
    if not args.archivo.is_file():
        raise SystemExit(f"No existe el archivo: {args.archivo}")

    cola = leer_cola(args.archivo, args.id_suscriptor)
    if not cola:
        raise SystemExit("No se encontraron claves en el archivo")

    print(f"Cola: {len(cola)} claves, {len({id_suscriptor for id_suscriptor, _ in cola})} suscriptores")

    resultados = []
    for numero, (id_suscriptor, clave) in enumerate(cola, start=1):
        r = clasificar(id_suscriptor, clave)
        print(
            f"[{numero}/{len(cola)}] CLAVE: {r['clave']} | RUC: {r['ruc']} | "
            f"ID SUSCRIPTOR: {r['id']} | {r['estado']}"
        )
        resultados.append(r)

    por_suscriptor: dict[str, list[dict]] = {}
    for r in resultados:
        por_suscriptor.setdefault(r["id"], []).append(r)

    marca = datetime.now().strftime("%Y%m%d_%H%M%S")
    rutas = [
        guardar_resultados(id_suscriptor, filas, marca)
        for id_suscriptor, filas in por_suscriptor.items()
    ]

    resumen: dict[str, int] = {}
    for r in resultados:
        resumen[r["estado"]] = resumen.get(r["estado"], 0) + 1

    print("\nResumen: " + " | ".join(f"{estado} {n}" for estado, n in resumen.items()))
    for ruta in rutas:
        print(f"Reporte guardado en: {ruta}")


if __name__ == "__main__":
    main()
