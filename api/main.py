from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.dependencias import crear_motor
from api.rutas import salud, trabajos


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.motor = crear_motor()
    try:
        yield
    finally:
        app.state.motor.detener()


app = FastAPI(title="Datalake API", version="0.2.0", lifespan=lifespan)

# Solo para desarrollo con `ng serve`; en producción Angular se sirve en el mismo origen.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:4200"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(salud.router, prefix="/api")
app.include_router(trabajos.router, prefix="/api")
