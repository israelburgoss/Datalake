"""CLI de lotes manuales. La lógica vive en src/claves_manuales.py."""

import argparse
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from src import claves_manuales as _core
from src.claves_manuales import leer_cola
from src.config import RUTA_SALIDA
from src.data_lake import existe_comprobante, existe_comprobante_firmado


def clasificar(id_suscriptor: str, clave: str) -> dict:
    return _core.clasificar(
        id_suscriptor,
        clave,
        buscar=existe_comprobante,
        buscar_firmado=existe_comprobante_firmado,
    )


def guardar_resultados(id_suscriptor: str, resultados: list[dict], marca: str) -> Path:
    return _core.guardar_resultados(
        id_suscriptor, resultados, marca, carpeta_base=RUTA_SALIDA
    )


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
