from datetime import date, timedelta
from src.config import ANIO_PROCESO
import calendar

def dias_a_consultar(mes: int, anio: int | None = None) -> list[int]:
    anio = anio or ANIO_PROCESO
    ultimo_dia = calendar.monthrange(anio, mes)[1]
    dias = set([1] + list(range(5, 31, 5)) + [ultimo_dia])
    return sorted(dia for dia in dias if dia <= ultimo_dia)

def rango_de_dia(mes: int, dia: int, anio: int | None = None) -> tuple[str, str]:
    anio = anio or ANIO_PROCESO
    inicio = date(anio, mes, dia)
    fin = inicio + timedelta(days=1)
    return inicio.isoformat(), fin.isoformat()

def meses_disponibles(anio: int, hoy: date | None = None) -> list[int]:
    """Año en curso: enero hasta el mes actual. Año anterior: enero a diciembre."""
    hoy = hoy or date.today()
    if anio == hoy.year:
        return list(range(1, hoy.month + 1))
    if anio == hoy.year - 1:
        return list(range(1, 13))
    return []
