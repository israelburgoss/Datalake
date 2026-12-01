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

from openpyxl import load_workbook

import claves_manuales
import main

clave_normal = "05022026" + "01" + "0992106891001" + "1" * 26
clave_firmada = "06022026" + "01" + "0992106891001" + "2" * 26
clave_ausente = "07022026" + "01" + "0992106891001" + "3" * 26
clave_invalida = "12345"
clave_fecha_imposible = "99992026" + "01" + "0992106891001" + "4" * 26

assert len(clave_normal) == 49
assert len(clave_fecha_imposible) == 49

with tempfile.TemporaryDirectory() as temporal:
    temporal = Path(temporal)
    claves_manuales.RUTA_SALIDA = temporal
    claves_manuales.existe_comprobante = lambda id_suscriptor, clave: clave == clave_normal
    claves_manuales.existe_comprobante_firmado = lambda id_suscriptor, clave: clave == clave_firmada

    archivo = temporal / "claves.txt"
    archivo.write_text(
        "\n".join(["", clave_normal, "   ", clave_firmada, clave_ausente, clave_invalida, ""]),
        encoding="utf-8",
    )

    assert claves_manuales.leer_claves(archivo) == [
        clave_normal, clave_firmada, clave_ausente, clave_invalida
    ]

    resultados = [claves_manuales.clasificar("40", clave) for clave in claves_manuales.leer_claves(archivo)]

    assert [r["estado"] for r in resultados] == ["OK", "OK-FIRMADO", "NOT FOUND", "INVALIDA"]
    assert [r["id"] for r in resultados] == ["40", "40", "40", "40"]
    assert resultados[0]["fecha"] == date(2026, 2, 5)
    assert resultados[1]["fecha"] == date(2026, 2, 6)
    assert resultados[0]["ruc"] == "0992106891001"
    assert resultados[3]["ruc"] == "-"
    assert resultados[3]["fecha"] is None

    imposible = claves_manuales.clasificar("40", clave_fecha_imposible)
    assert imposible["estado"] == "NOT FOUND"
    assert imposible["fecha"] is None
    assert imposible["ruc"] == "0992106891001"

    ruta = claves_manuales.guardar_resultados("40", resultados)
    assert ruta.parent == temporal / "Suscriptor 40"
    assert ruta.name.startswith("reporte_claves_manuales_")
    assert ruta.suffix == ".xlsx"

    libro = load_workbook(ruta)
    hoja = libro["Claves"]

    assert [hoja.cell(1, c).value for c in range(1, 6)] == list(claves_manuales.ENCABEZADOS)
    assert hoja.cell(1, 1).font.bold
    assert [hoja.cell(f, 5).value for f in range(2, 6)] == [
        "OK", "OK-FIRMADO", "NOT FOUND", "INVALIDA"
    ]
    assert hoja.cell(2, 1).value.date() == date(2026, 2, 5)
    assert hoja.cell(2, 1).number_format == "d-mmm"
    assert hoja.cell(2, 2).value == clave_normal
    assert hoja.cell(2, 4).value == "40"
    assert hoja.max_row == 5
    libro.close()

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
