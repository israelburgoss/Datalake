def mostrar_encabezado_dia(dia: int, mes: int, anio: int) -> None:
    print(f"\n==== DIA {dia:02d}/{mes:02d}/{anio} ====")

def mostrar_claves(claves: list[dict]) -> None:
    if not claves:
        print("Sin claves pendientes")
        return

    for fila in claves:
        print(
            f"CLAVE: {fila['CLAVE_ACCESO']} | "
            f"ID_SUSCRIPTOR: {fila['ID_SUSCRIPTOR']} | "
            f"COMPANIA: {fila['COMPANIA']}"
        )

def mostrar_resultado(clave: str, ruc: str, id_suscriptor: str, estado: str) -> None:
    print(
        f"CLAVE: {clave} | RUC: {ruc} | ID SUSCRIPTOR: {id_suscriptor} | {estado}"
    )