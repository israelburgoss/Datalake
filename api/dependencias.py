from fastapi import Request

from api.servicios.analisis_archivo import ejecutar as ejecutar_archivo
from api.servicios.analisis_completo import ejecutar as ejecutar_completo
from api.servicios.analisis_suscriptor import ejecutar as ejecutar_suscriptor
from api.servicios.envio import ejecutar as ejecutar_envio
from api.servicios.trabajos import MotorTrabajos
from src.config import (
    WEB_ESTADO_DIR,
    WEB_MAX_LIGEROS,
    WEB_MAX_PESADOS,
    WEB_TTL_HORAS,
)


def crear_motor() -> MotorTrabajos:
    motor = MotorTrabajos(
        WEB_ESTADO_DIR,
        max_ligeros=WEB_MAX_LIGEROS,
        max_pesados=WEB_MAX_PESADOS,
        ttl_horas=WEB_TTL_HORAS,
    )
    motor.registrar("archivo", ejecutar_archivo)
    motor.registrar("suscriptor", ejecutar_suscriptor)
    motor.registrar("completo", ejecutar_completo, pesado=True, reanudable=True)
    motor.registrar("envio", ejecutar_envio, reanudable=True)
    motor.recuperar()
    return motor


def obtener_motor(request: Request) -> MotorTrabajos:
    motor = getattr(request.app.state, "motor", None)
    if motor is None:
        motor = crear_motor()
        request.app.state.motor = motor
    return motor
