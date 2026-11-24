import re

def es_valida(clave: str) -> bool:
    return bool(re.fullmatch(r"\d{49}", clave))

def desglosar(clave:str) -> dict:
    return {
        "dia": clave[0:2],
        "mes": clave[2:4],
        "anio": clave[4:8],
        "tipo": clave[8:10],
        "ruc": clave[10:23],
    }

def desglosarRUC(clave:str) -> dict:
    return {
        "ruc": clave[10:23],
    }