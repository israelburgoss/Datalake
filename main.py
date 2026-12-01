import argparse
from datetime import date

from src.base_datos import obtener_claves_pendientes
from src.ciclo import ejecutar_nocturno, procesar_suscriptor
from src.clave_acceso import desglosar, es_valida
from src.config import ANIO_PROCESO, SQL_DATABASE
from src.data_lake import existe_comprobante, existe_comprobante_firmado
from src.entrada import pedir_id_suscriptor, pedir_mes
from src.exportar_excel import guardar_reporte
from src.fechas import dias_a_consultar, rango_de_dia
from src.reporte import mostrar_encabezado_dia, mostrar_resultado


def procesar_suscriptor_mes(id_suscriptor: str, mes: int) -> list[dict]:
    resultados = []

    for dia in dias_a_consultar(mes):
        inicio, fin = rango_de_dia(mes, dia)
        fecha = date(ANIO_PROCESO, mes, dia)
        claves = obtener_claves_pendientes(id_suscriptor, inicio, fin, SQL_DATABASE)

        mostrar_encabezado_dia(dia, mes, ANIO_PROCESO)

        if not claves:
            print("Sin claves pendientes")
            resultados.append({
                "fecha": fecha, "clave": None, "ruc": None,
                "id": None, "estado": None,
            })
            continue

        for fila in claves:
            clave = str(fila["CLAVE_ACCESO"]).strip()

            if not es_valida(clave):
                ruc = "-"
                estado = "INVALIDA"
            else:
                ruc = desglosar(clave)["ruc"]
                if existe_comprobante(id_suscriptor, clave):
                    estado = "OK"
                elif existe_comprobante_firmado(id_suscriptor, clave):
                    estado = "OK-FIRMADO"
                else:
                    estado = "NOT FOUND"

            mostrar_resultado(clave, ruc, id_suscriptor, estado)
            resultados.append({
                "fecha": fecha, "clave": clave, "ruc": ruc,
                "id": id_suscriptor, "estado": estado,
            })

    return resultados


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--modo-nocturno", action="store_true")
    parser.add_argument("--id-suscriptor")
    args = parser.parse_args()

    if args.modo_nocturno:
        if args.id_suscriptor:
            if not args.id_suscriptor.isdigit():
                parser.error("--id-suscriptor debe ser un número en --modo-nocturno")

            rutas = procesar_suscriptor(
                args.id_suscriptor, procesar_suscriptor_mes, guardar_reporte
            )
            for ruta in rutas:
                print(f"Reporte guardado en: {ruta}")
        else:
            ejecutar_nocturno(procesar_suscriptor_mes, guardar_reporte)
        return

    id_suscriptor = pedir_id_suscriptor()
    mes = pedir_mes()
    resultados = procesar_suscriptor_mes(id_suscriptor, mes)

    ruta = guardar_reporte(id_suscriptor, mes, resultados)
    print(f"\nReporte guardado en: {ruta}")


if __name__ == "__main__":
    main()
