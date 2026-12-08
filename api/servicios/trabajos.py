"""Motor de trabajos en disco.

Cada ejecución tiene su carpeta con `trabajo.json`, `log.txt` y `salida/`.
Hay dos colas: ligera (archivo, suscriptor) y pesada (completo). La pesada
corre de a un trabajo para no saturar SQL Server ni el Data Lake.
"""

from __future__ import annotations

import json
import os
import shutil
import threading
import traceback
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

TERMINALES = frozenset({"completado", "fallido", "cancelado"})
EN_EJECUCION = frozenset({"pendiente", "ejecutando"})

Ejecutor = Callable[["ContextoTrabajo", dict], dict | None]


class TrabajoNoEncontrado(Exception):
    pass


class TrabajoInvalido(Exception):
    pass


def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ContextoTrabajo:
    """Vista que recibe cada worker: log, progreso, resumen y salida."""

    def __init__(self, motor: "MotorTrabajos", id_trabajo: str, carpeta: Path, cancelado: threading.Event):
        self._motor = motor
        self.id = id_trabajo
        self._carpeta = carpeta
        self._cancelado = cancelado

    def log(self, mensaje: str) -> None:
        self._motor._agregar_log(self.id, mensaje)

    def progreso(self, actual: int, total: int | None = None, unidad: str = "") -> None:
        self._motor._actualizar(
            self.id, progreso={"actual": actual, "total": total, "unidad": unidad}
        )

    def resumen(self, datos: dict) -> None:
        self._motor._actualizar(self.id, resumen=datos)

    def cancelado(self) -> bool:
        return self._cancelado.is_set()

    @property
    def salida(self) -> Path:
        ruta = self._carpeta / "salida"
        ruta.mkdir(parents=True, exist_ok=True)
        return ruta

    @property
    def carpeta(self) -> Path:
        return self._carpeta

    @property
    def entrada(self) -> Path:
        ruta = self._carpeta / "entrada"
        ruta.mkdir(parents=True, exist_ok=True)
        return ruta


class MotorTrabajos:
    def __init__(
        self,
        carpeta_base: Path | str,
        *,
        max_ligeros: int = 2,
        max_pesados: int = 1,
        ttl_horas: float = 24,
    ):
        self.carpeta_base = Path(carpeta_base)
        self.carpeta_base.mkdir(parents=True, exist_ok=True)
        self.ttl_horas = ttl_horas
        self._lock = threading.RLock()
        self._cancelaciones: dict[str, threading.Event] = {}
        self._ejecutores: dict[str, tuple[Ejecutor, bool, bool]] = {}
        self._ligero = ThreadPoolExecutor(max_workers=max_ligeros, thread_name_prefix="trabajo-ligero")
        self._pesado = ThreadPoolExecutor(max_workers=max_pesados, thread_name_prefix="trabajo-pesado")

    def registrar(
        self,
        tipo: str,
        ejecutar: Ejecutor,
        *,
        pesado: bool = False,
        reanudable: bool = False,
    ) -> None:
        self._ejecutores[tipo] = (ejecutar, pesado, reanudable)

    def tipos(self) -> dict[str, bool]:
        return {tipo: pesado for tipo, (_, pesado, _) in self._ejecutores.items()}

    def crear(
        self,
        tipo: str,
        parametros: dict | None = None,
        *,
        archivos_entrada: dict[str, bytes] | None = None,
    ) -> dict:
        with self._lock:
            if tipo not in self._ejecutores:
                raise TrabajoInvalido(f"Tipo de trabajo no soportado: {tipo}")

            self.limpiar_antiguos()

            id_trabajo = uuid.uuid4().hex
            carpeta = self.carpeta_base / id_trabajo
            (carpeta / "salida").mkdir(parents=True, exist_ok=True)
            if archivos_entrada:
                entrada = carpeta / "entrada"
                entrada.mkdir(parents=True, exist_ok=True)
                for nombre, contenido in archivos_entrada.items():
                    nombre_seguro = Path(nombre).name
                    if not nombre_seguro:
                        raise TrabajoInvalido("Nombre de archivo de entrada inválido")
                    (entrada / nombre_seguro).write_bytes(contenido)

            datos = {
                "id": id_trabajo,
                "tipo": tipo,
                "parametros": parametros or {},
                "estado": "pendiente",
                "creado_en": _ahora(),
                "iniciado_en": None,
                "terminado_en": None,
                "progreso": {"actual": 0, "total": None, "unidad": ""},
                "resumen": {},
                "resultado": None,
                "error": None,
            }
            self._escribir(id_trabajo, datos)
            self._encolar(id_trabajo, tipo, datos["parametros"])
            return datos

    def recuperar(self) -> None:
        """Reencola los trabajos interrumpidos que se pueden reanudar."""
        with self._lock:
            for carpeta in self.carpeta_base.iterdir():
                if not carpeta.is_dir():
                    continue
                try:
                    datos = self._leer(carpeta.name)
                except (TrabajoNoEncontrado, ValueError, OSError):
                    continue
                if datos.get("estado") not in EN_EJECUCION:
                    continue

                ejecutor = self._ejecutores.get(datos.get("tipo"))
                if ejecutor and ejecutor[2]:
                    datos.update(
                        estado="pendiente",
                        iniciado_en=None,
                        terminado_en=None,
                        error=None,
                    )
                    self._escribir(carpeta.name, datos)
                    self._agregar_log(carpeta.name, "Reanudado tras reinicio del servidor")
                    self._encolar(carpeta.name, datos["tipo"], datos.get("parametros") or {})
                else:
                    datos.update(
                        estado="fallido",
                        error="Interrumpido por reinicio del servidor",
                        terminado_en=_ahora(),
                    )
                    self._escribir(carpeta.name, datos)

    def _encolar(self, id_trabajo: str, tipo: str, parametros: dict) -> None:
        evento = threading.Event()
        self._cancelaciones[id_trabajo] = evento
        ejecutor = self._pesado if self._ejecutores[tipo][1] else self._ligero
        ejecutor.submit(self._ejecutar, id_trabajo, tipo, parametros, evento)

    def detalle(self, id_trabajo: str) -> dict:
        with self._lock:
            return self._leer(id_trabajo)

    def listar(self, limite: int = 20) -> list[dict]:
        with self._lock:
            trabajos = []
            for carpeta in self.carpeta_base.iterdir():
                if not carpeta.is_dir():
                    continue
                try:
                    trabajos.append(self._leer(carpeta.name))
                except (TrabajoNoEncontrado, ValueError, OSError):
                    continue

        trabajos.sort(key=lambda t: t.get("creado_en") or "", reverse=True)
        return trabajos[:limite]

    def leer_log(self, id_trabajo: str, desde: int = 0) -> tuple[list[str], int]:
        with self._lock:
            self._leer(id_trabajo)
            ruta = self._carpeta(id_trabajo) / "log.txt"
            if not ruta.is_file():
                return [], 0
            lineas = ruta.read_text(encoding="utf-8", errors="replace").splitlines()

        desde = max(0, desde)
        return lineas[desde:], len(lineas)

    def archivos(self, id_trabajo: str) -> list[dict]:
        with self._lock:
            self._leer(id_trabajo)
            salida = self._carpeta(id_trabajo) / "salida"
            if not salida.is_dir():
                return []
            archivos = []
            for ruta in sorted(salida.rglob("*")):
                if ruta.is_file():
                    archivos.append({
                        "nombre": ruta.relative_to(salida).as_posix(),
                        "tamano": ruta.stat().st_size,
                    })
            return archivos

    def resumen_suscriptores(self, id_trabajo: str) -> dict:
        """Conteo por suscriptor y por mes guardado en `progreso.json`; vacío si no existe."""
        with self._lock:
            self._leer(id_trabajo)
            ruta = self._carpeta(id_trabajo) / "progreso.json"
            try:
                datos = json.loads(ruta.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return {"por_suscriptor": {}, "por_suscriptor_mes": {}}

        por_suscriptor = {}
        for clave, valor in dict(datos.get("por_suscriptor", {})).items():
            if isinstance(valor, dict):
                por_suscriptor[str(clave)] = {
                    str(estado): int(cantidad) for estado, cantidad in valor.items()
                }

        por_suscriptor_mes = {}
        for clave, meses in dict(datos.get("por_suscriptor_mes", {})).items():
            if not isinstance(meses, dict):
                continue
            por_suscriptor_mes[str(clave)] = {
                str(mes): {str(estado): int(cantidad) for estado, cantidad in conteo.items()}
                for mes, conteo in meses.items()
                if isinstance(conteo, dict)
            }
        return {"por_suscriptor": por_suscriptor, "por_suscriptor_mes": por_suscriptor_mes}

    def preparar_descarga(self, id_trabajo: str) -> tuple[Path, str]:
        """Devuelve el archivo a descargar: el Excel único o un ZIP con todos."""
        with self._lock:
            self._leer(id_trabajo)
            salida = self._carpeta(id_trabajo) / "salida"
            archivos = sorted(ruta for ruta in salida.rglob("*") if ruta.is_file()) if salida.is_dir() else []
            if not archivos:
                raise FileNotFoundError("El trabajo no generó archivos")

            if len(archivos) == 1:
                return archivos[0], archivos[0].name

            destino = self._carpeta(id_trabajo) / "descarga.zip"
            with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as paquete:
                for archivo in archivos:
                    paquete.write(archivo, archivo.relative_to(salida).as_posix())
            return destino, f"trabajo_{id_trabajo}.zip"

    def cancelar(self, id_trabajo: str) -> dict:
        with self._lock:
            datos = self._leer(id_trabajo)
            if datos["estado"] in TERMINALES:
                return datos
            evento = self._cancelaciones.get(id_trabajo)
            if evento:
                evento.set()
            datos.update(estado="cancelado", terminado_en=_ahora())
            self._escribir(id_trabajo, datos)
            return datos

    def reanudar(self, id_trabajo: str) -> dict:
        with self._lock:
            datos = self._leer(id_trabajo)
            ejecutor = self._ejecutores.get(datos.get("tipo"))
            if not ejecutor or not ejecutor[2]:
                raise TrabajoInvalido("Este trabajo no se puede reanudar")
            if datos.get("estado") not in {"fallido", "cancelado"}:
                raise TrabajoInvalido("Solo se puede reanudar un trabajo fallido o cancelado")

            datos.update(
                estado="pendiente",
                iniciado_en=None,
                terminado_en=None,
                error=None,
            )
            self._escribir(id_trabajo, datos)
            self._agregar_log(id_trabajo, "Reanudado manualmente")
            self._encolar(id_trabajo, datos["tipo"], datos.get("parametros") or {})
            return datos

    def limpiar_antiguos(self) -> None:
        if self.ttl_horas <= 0:
            return

        ahora = datetime.now(timezone.utc)
        with self._lock:
            for carpeta in list(self.carpeta_base.iterdir()):
                if not carpeta.is_dir():
                    continue
                try:
                    datos = self._leer(carpeta.name)
                except (TrabajoNoEncontrado, ValueError, OSError):
                    continue
                if datos.get("estado") not in TERMINALES:
                    continue

                referencia = datos.get("terminado_en") or datos.get("creado_en")
                try:
                    fecha = datetime.fromisoformat(referencia)
                except (TypeError, ValueError):
                    continue
                if fecha.tzinfo is None:
                    fecha = fecha.replace(tzinfo=timezone.utc)
                if (ahora - fecha).total_seconds() > self.ttl_horas * 3600:
                    shutil.rmtree(carpeta, ignore_errors=True)

    def detener(self, esperar: bool = False) -> None:
        self._ligero.shutdown(wait=esperar, cancel_futures=True)
        self._pesado.shutdown(wait=esperar, cancel_futures=True)

    def _ejecutar(
        self,
        id_trabajo: str,
        tipo: str,
        parametros: dict,
        evento: threading.Event,
    ) -> None:
        carpeta = self._carpeta(id_trabajo)
        contexto = ContextoTrabajo(self, id_trabajo, carpeta, evento)

        with self._lock:
            datos = self._leer(id_trabajo)
            if datos["estado"] == "cancelado":
                self._cancelaciones.pop(id_trabajo, None)
                return
            datos.update(estado="ejecutando", iniciado_en=_ahora())
            self._escribir(id_trabajo, datos)

        contexto.log("Trabajo iniciado")
        try:
            resultado = self._ejecutores[tipo][0](contexto, parametros)
        except Exception as exc:
            contexto.log(f"Error: {exc}")
            self._agregar_log(id_trabajo, traceback.format_exc(), con_hora=False)
            self._finalizar(id_trabajo, "fallido", error=str(exc))
        else:
            self._finalizar(id_trabajo, "completado", resultado=resultado)
        finally:
            self._cancelaciones.pop(id_trabajo, None)

    def _finalizar(self, id_trabajo: str, estado: str, **campos) -> None:
        with self._lock:
            datos = self._leer(id_trabajo)
            if datos["estado"] == "cancelado":
                datos.setdefault("terminado_en", _ahora())
            else:
                datos.update(estado=estado, terminado_en=_ahora(), **campos)
            self._escribir(id_trabajo, datos)

    def _agregar_log(self, id_trabajo: str, mensaje: str, con_hora: bool = True) -> None:
        texto = f"[{datetime.now():%H:%M:%S}] {mensaje}" if con_hora else mensaje
        with self._lock:
            ruta = self._carpeta(id_trabajo) / "log.txt"
            with ruta.open("a", encoding="utf-8") as archivo:
                archivo.write(texto + "\n")

    def _actualizar(self, id_trabajo: str, **campos) -> dict:
        with self._lock:
            datos = self._leer(id_trabajo)
            datos.update(campos)
            self._escribir(id_trabajo, datos)
            return datos

    def _carpeta(self, id_trabajo: str) -> Path:
        if (
            len(id_trabajo) != 32
            or any(c not in "0123456789abcdef" for c in id_trabajo)
        ):
            raise TrabajoNoEncontrado(f"No existe el trabajo {id_trabajo}")
        return self.carpeta_base / id_trabajo

    def _leer(self, id_trabajo: str) -> dict:
        ruta = self._carpeta(id_trabajo) / "trabajo.json"
        if not ruta.is_file():
            raise TrabajoNoEncontrado(f"No existe el trabajo {id_trabajo}")
        return json.loads(ruta.read_text(encoding="utf-8"))

    def _escribir(self, id_trabajo: str, datos: dict) -> None:
        ruta = self._carpeta(id_trabajo) / "trabajo.json"
        temporal = ruta.with_suffix(".tmp")
        temporal.write_text(
            json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        os.replace(temporal, ruta)
