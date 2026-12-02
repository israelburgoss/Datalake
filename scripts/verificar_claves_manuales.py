import os
import sys
import tempfile
from datetime import date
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

import claves_manuales
import main

clave_normal = "05022026" + "01" + "0992106891001" + "1" * 26
clave_firmada = "06022026" + "01" + "0992106891001" + "2" * 26
clave_ausente = "07022026" + "01" + "0992106891001" + "3" * 26
clave_invalida = "12345"
clave_fecha_imposible = "99992026" + "01" + "0992106891001" + "4" * 26

assert len(clave_normal) == 49
assert len(clave_fecha_imposible) == 49

claves_manuales.existe_comprobante = lambda id_suscriptor, clave: clave == clave_normal
claves_manuales.existe_comprobante_firmado = lambda id_suscriptor, clave: clave == clave_firmada

# --- Clasificación -----------------------------------------------------------

assert claves_manuales.clasificar("40", clave_normal)["estado"] == "OK"
assert claves_manuales.clasificar("40", clave_firmada)["estado"] == "OK-FIRMADO"
assert claves_manuales.clasificar("40", clave_ausente)["estado"] == "NOT FOUND"

invalida = claves_manuales.clasificar("40", clave_invalida)
assert invalida["estado"] == "INVALIDA"
assert invalida["ruc"] == "-"
assert invalida["fecha"] is None

normal = claves_manuales.clasificar("40", clave_normal)
assert normal["fecha"] == date(2026, 2, 5)
assert normal["ruc"] == "0992106891001"
assert normal["id"] == "40"

imposible = claves_manuales.clasificar("40", clave_fecha_imposible)
assert imposible["estado"] == "NOT FOUND"
assert imposible["fecha"] is None
assert imposible["ruc"] == "0992106891001"

# --- Entrada .txt ------------------------------------------------------------

with tempfile.TemporaryDirectory() as temporal:
    temporal = Path(temporal)

    texto = temporal / "lote.txt"
    texto.write_text(
        "\n".join([
            "",
            f"5\t{clave_normal}",
            "   ",
            clave_firmada,
            f"33  {clave_ausente}",
            "",
        ]),
        encoding="utf-8",
    )

    assert claves_manuales.leer_cola(texto, "40") == [
        ("5", clave_normal),
        ("40", clave_firmada),
        ("33", clave_ausente),
    ]

    try:
        claves_manuales.leer_cola(texto)
    except ValueError as error:
        assert "Línea 4" in str(error)
    else:
        raise AssertionError("Una clave sin id debía fallar")

    tres = temporal / "tres.txt"
    tres.write_text(f"5\t{clave_normal}\tsobra\n", encoding="utf-8")
    try:
        claves_manuales.leer_cola(tres)
    except ValueError as error:
        assert "Línea 1" in str(error)
    else:
        raise AssertionError("Una línea con tres columnas debía fallar")

    mal_id = temporal / "mal_id.txt"
    mal_id.write_text(f"X5\t{clave_normal}\n", encoding="utf-8")
    try:
        claves_manuales.leer_cola(mal_id)
    except ValueError as error:
        assert "no numérico" in str(error)
    else:
        raise AssertionError("Un id no numérico debía fallar")

    otro = temporal / "claves.csv"
    otro.write_text("5;clave\n", encoding="utf-8")
    try:
        claves_manuales.leer_cola(otro)
    except ValueError as error:
        assert "Formato no soportado" in str(error)
    else:
        raise AssertionError("Un formato no soportado debía fallar")

# --- Entrada .xlsx -----------------------------------------------------------

with tempfile.TemporaryDirectory() as temporal:
    temporal = Path(temporal)
    archivo = temporal / "claves.xlsx"

    libro = Workbook()

    lote = libro.active
    lote.title = "Lote"
    lote.append(["ID_SUSCRIPTOR", "CLAVE DE ACCESO"])
    lote.append([5, clave_normal])
    lote.append([33, clave_firmada])

    reporte = libro.create_sheet("Reporte")
    reporte.append(["Febrero"])
    reporte.append(["FECHA", "CLAVE DE ACCESO", "RUC", "ID_SUSCRIPTOR", "ESTADO EN EL DATALAKE"])
    reporte.append([date(2026, 12, 1), clave_ausente, "0992106891001", 40, "OK"])

    sin_cabecera = libro.create_sheet("SinCabecera")
    sin_cabecera.append([64, clave_invalida])

    libro.save(archivo)
    libro.close()

    assert claves_manuales.leer_cola(archivo) == [
        ("5", clave_normal),
        ("33", clave_firmada),
        ("40", clave_ausente),
        ("64", clave_invalida),
    ]

    falta_clave = temporal / "falta_clave.xlsx"
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Lote"
    hoja.append(["ID_SUSCRIPTOR", "CLAVE DE ACCESO"])
    hoja.append([5, None])
    libro.save(falta_clave)
    libro.close()

    try:
        claves_manuales.leer_cola(falta_clave)
    except ValueError as error:
        assert "falta la clave" in str(error)
    else:
        raise AssertionError("Una fila sin clave debía fallar")

    vacio = temporal / "vacio.xlsx"
    libro = Workbook()
    libro.save(vacio)
    libro.close()
    assert claves_manuales.leer_cola(vacio) == []

# --- Salida por suscriptor ---------------------------------------------------

with tempfile.TemporaryDirectory() as temporal:
    temporal = Path(temporal)
    claves_manuales.RUTA_SALIDA = temporal

    lote = temporal / "lote.txt"
    lote.write_text(
        f"5\t{clave_normal}\n33\t{clave_ausente}\n5\t{clave_firmada}\n",
        encoding="utf-8",
    )

    sys.argv = ["claves_manuales.py", "--archivo", str(lote)]
    claves_manuales.main()

    archivos_5 = list((temporal / "Suscriptor 5").glob("reporte_claves_manuales_*.xlsx"))
    archivos_33 = list((temporal / "Suscriptor 33").glob("reporte_claves_manuales_*.xlsx"))

    assert len(archivos_5) == 1
    assert len(archivos_33) == 1
    assert archivos_5[0].name.startswith("reporte_claves_manuales_")

    libro = load_workbook(archivos_5[0])
    hoja = libro["Claves"]
    assert [hoja.cell(fila, 5).value for fila in range(2, 4)] == ["OK", "OK-FIRMADO"]
    assert hoja.cell(2, 1).value.date() == date(2026, 2, 5)
    assert hoja.cell(2, 1).number_format == "d-mmm"
    assert hoja.cell(2, 2).value == clave_normal
    assert hoja.cell(2, 4).value == "5"
    assert hoja.max_row == 3
    libro.close()

    libro = load_workbook(archivos_33[0])
    hoja = libro["Claves"]
    assert hoja.cell(2, 5).value == "NOT FOUND"
    assert hoja.cell(2, 4).value == "33"
    libro.close()

    vacio = temporal / "vacio.txt"
    vacio.write_text("\n\n", encoding="utf-8")
    sys.argv = ["claves_manuales.py", "--archivo", str(vacio)]
    try:
        claves_manuales.main()
    except SystemExit as error:
        assert "No se encontraron claves" in str(error)
    else:
        raise AssertionError("Un archivo vacío debía detenerse")

    sys.argv = ["claves_manuales.py", "--archivo", str(temporal / "no_existe.txt")]
    try:
        claves_manuales.main()
    except SystemExit as error:
        assert "No existe el archivo" in str(error)
    else:
        raise AssertionError("Un archivo inexistente debía detenerse")

# --- Rama de main.py ---------------------------------------------------------

main.obtener_claves_pendientes = lambda *args: [
    {"CLAVE_ACCESO": clave_normal},
    {"CLAVE_ACCESO": clave_firmada},
    {"CLAVE_ACCESO": clave_ausente},
    {"CLAVE_ACCESO": clave_invalida},
]
main.existe_comprobante = lambda id_suscriptor, clave: clave == clave_normal
main.existe_comprobante_firmado = lambda id_suscriptor, clave: clave == clave_firmada
main.mostrar_encabezado_dia = lambda *args: None
main.mostrar_resultado = lambda *args: None

resultados_main = main.procesar_suscriptor_mes("40", 2)

assert [r["estado"] for r in resultados_main[:4]] == ["OK", "OK-FIRMADO", "NOT FOUND", "INVALIDA"]
assert [r["estado"] for r in resultados_main[4:8]] == ["OK", "OK-FIRMADO", "NOT FOUND", "INVALIDA"]

print("Verificación de claves manuales OK")
