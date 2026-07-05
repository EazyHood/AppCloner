"""Integracion opcional con Sandboxie-Plus para aislar apps duras.

Sandboxie virtualiza sistema de archivos Y registro por "caja", asi que clona de
verdad apps de instancia unica o que guardan sesion en HKCU (Steam, Epic,
Spotify...). Requiere que el usuario lo tenga instalado; aqui solo se detecta su
`Start.exe` y se construye el comando `Start.exe /box:<caja> <exe> <args>`.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

_CANDIDATES = [
    r"C:\Program Files\Sandboxie-Plus\Start.exe",
    r"C:\Program Files\Sandboxie\Start.exe",
    r"C:\Program Files (x86)\Sandboxie-Plus\Start.exe",
    r"C:\Program Files (x86)\Sandboxie\Start.exe",
]


@lru_cache(maxsize=1)
def find_start_exe() -> str | None:
    """Ruta a Start.exe de Sandboxie, o None si no esta instalado."""
    for p in _CANDIDATES:
        if os.path.exists(p):
            return p
    # variable de entorno o PATH
    for base in filter(None, [os.environ.get("ProgramFiles"),
                              os.environ.get("ProgramFiles(x86)")]):
        cand = Path(base) / "Sandboxie-Plus" / "Start.exe"
        if cand.exists():
            return str(cand)
    return None


def is_available() -> bool:
    return find_start_exe() is not None


def wrap_command(box: str, cmd: list[str]) -> list[str]:
    """Envuelve un comando para lanzarlo dentro de una caja de Sandboxie."""
    start = find_start_exe()
    if not start:
        raise RuntimeError("Sandboxie no esta instalado.")
    box = (box or "DefaultBox").strip() or "DefaultBox"
    return [start, f"/box:{box}", "/wait"] + cmd
