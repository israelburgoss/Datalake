import argparse

from src import analisis
from src.base_datos import obtener_claves_pendientes
from src.ciclo import ejecutar_nocturno, procesar_suscriptor
from src.config import ANIO_PROCESO, SQL_DATABASE
from src.data_lake import existe_comprobante, existe_comprobante_firmado
from src.entrada import pedir_id_suscriptor, pedir_mes
from src.exportar_excel import guardar_reporte
from src.reporte import mostrar_encabezado_dia, mostrar_resultado


def procesar_suscriptor_mes(id_suscriptor: str, mes: int) -> list[dict]:
    return analisis.procesar_suscriptor_mes(
        id_suscriptor,
        mes,
        anio=ANIO_PROCESO,
        obtener_claves=obtener_claves_pendientes,
        base_datos=SQL_DATABASE,
        buscar=existe_comprobante,
        buscar_firmado=existe_comprobante_firmado,
        mostrar_encabezado=mostrar_encabezado_dia,
        mostrar_resultado=mostrar_resultado,
    )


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
