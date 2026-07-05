"""Utilidades de procesos en Windows: saber si un PID sigue vivo y terminarlo.

La deteccion por PID permite que el gestor sepa que un clon sigue abierto aunque
se haya cerrado y reabierto el gestor (el objeto Popen se pierde, el PID no).
"""
from __future__ import annotations

import subprocess
import sys

_STILL_ACTIVE = 259
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def pid_alive(pid: int | None) -> bool:
    """True si existe un proceso con ese PID y sigue en ejecucion."""
    if not pid or sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.windll.kernel32
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        h = k32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not h:
            return False
        try:
            code = wintypes.DWORD()
            k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
            k32.GetExitCodeProcess(h, ctypes.byref(code))
            return code.value == _STILL_ACTIVE
        finally:
            k32.CloseHandle(h)
    except Exception:
        return False


def terminate(pid: int | None) -> bool:
    """Termina el proceso (y su arbol de hijos) por PID. True si lo intento."""
    if not pid or sys.platform != "win32":
        return False
    try:
        subprocess.run(["taskkill", "/PID", str(int(pid)), "/T", "/F"],
                       capture_output=True, timeout=15, creationflags=NO_WINDOW)
        return True
    except (subprocess.SubprocessError, OSError):
        return False
