from fastapi import APIRouter

router = APIRouter(tags=["salud"])


@router.get("/salud")
def salud() -> dict:
    return {"estado": "ok", "servicio": "datalake-api"}
