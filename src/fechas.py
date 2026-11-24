from datetime import date, timedelta
from src.config import ANIO_PROCESO
import calendar

def dias_a_consultar(mes: int) -> list[int]:
    ultimo_dia = calendar.monthrange(ANIO_PROCESO, mes)[1]
    dias = set([1] + list(range(5, 31, 5)) + [ultimo_dia])
    return sorted(dia for dia in dias if dia <= ultimo_dia)

def rango_de_dia(mes: int, dia: int) -> tuple[str, str]:
    inicio = date(ANIO_PROCESO, mes, dia)
    fin = inicio + timedelta(days=1)
    return inicio.isoformat(), fin.isoformat()