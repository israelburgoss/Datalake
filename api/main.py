from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.rutas import salud

app = FastAPI(title="Datalake API", version="0.1.0")

# Solo para desarrollo con `ng serve`; en producción Angular se sirve en el mismo origen.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:4200"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(salud.router, prefix="/api")
