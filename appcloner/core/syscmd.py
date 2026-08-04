"""Rutas absolutas a binarios del sistema de Windows.

Invocar `powershell`, `taskkill`, `cipher`, `schtasks`... por nombre suelto hace
que CreateProcess los busque en el directorio de la imagen y en el directorio
actual antes que en System32, lo que permite un secuestro del ejecutable si el
CWD es escribible por un atacante. Resolver siempre la ruta absoluta lo evita.
"""
from __future__ import annotations

import os


def _system_root() -> str:
    return os.environ.get("SystemRoot") or os.environ.get("windir") or r"C:\Windows"


def system32(exe: str) -> str:
    """Ruta absoluta a un .exe de System32 (fallback al nombre suelto)."""
    p = os.path.join(_system_root(), "System32", exe)
    return p if os.path.exists(p) else exe


def powershell() -> str:
    """Ruta absoluta a Windows PowerShell (fallback al nombre suelto)."""
    p = os.path.join(_system_root(), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    return p if os.path.exists(p) else "powershell"
