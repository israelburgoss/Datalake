def pedir_id_suscriptor() -> str:
    while True:
        valor = input("id_suscriptor: ").strip()
        if valor.isdigit():
            return valor
        print("El id_suscriptor debe ser un numero. Intenta de nuevo.")

def pedir_mes() -> int:
    while True:
        valor = input("mes (2-10): ").strip()
        if valor.isdigit() and 2 <= int(valor) <= 10:
            return int(valor)
        print("El mes debe estar entre 2 y 10. Intenta de nuevo.")