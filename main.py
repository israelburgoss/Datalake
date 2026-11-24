from datetime import date

from src.base_datos import obtener_claves_pendientes
from src.clave_acceso import desglosar, es_valida
from src.config import ANIO_PROCESO, SQL_DATABASE
from src.data_lake import existe_comprobante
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
                estado = "OK" if existe_comprobante(id_suscriptor, clave) else "NO FOUND"

            mostrar_resultado(clave, ruc, id_suscriptor, estado)
            resultados.append({
                "fecha": fecha, "clave": clave, "ruc": ruc,
                "id": id_suscriptor, "estado": estado,
            })

    return resultados


def main() -> None:
    id_suscriptor = pedir_id_suscriptor()
    mes = pedir_mes()
    resultados = procesar_suscriptor_mes(id_suscriptor, mes)

    ruta = guardar_reporte(id_suscriptor, mes, resultados)
    print(f"\nReporte guardado en: {ruta}")


if __name__ == "__main__":
    main()
