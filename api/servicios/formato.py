"""Formato de las líneas de log de los trabajos web."""

from __future__ import annotations


def enmascarar(clave: str) -> str:
    """Deja visibles los primeros 8 y últimos 4 caracteres."""
    if len(clave) <= 12:
        return clave
    return f"{clave[:8]}...{clave[-4:]}"
