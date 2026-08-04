"""Utilidades de procesos en Windows: saber si un PID sigue vivo y terminarlo.

La deteccion por PID permite que el gestor sepa que un clon sigue abierto aunque
se haya cerrado y reabierto el gestor (el objeto Popen se pierde, el PID no).
"""
from __future__ import annotations

import os
import subprocess
import sys

from . import syscmd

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


def process_image(pid: int | None) -> str | None:
    """Ruta completa del ejecutable de un PID, o None si no se puede consultar."""
    if not pid or sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.windll.kernel32
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        h = k32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not h:
            return None
        try:
            size = wintypes.DWORD(32768)
            buf = ctypes.create_unicode_buffer(size.value)
            k32.QueryFullProcessImageNameW.argtypes = [
                wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
            if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                return buf.value
            return None
        finally:
            k32.CloseHandle(h)
    except Exception:
        return None


def pid_matches(pid: int | None, target: str | None) -> bool:
    """True si el proceso `pid` corresponde al ejecutable `target`.

    Evita matar (o marcar como 'en ejecucion') un proceso ajeno que casualmente
    reutiliza un PID viejo. Si no se puede consultar la imagen, se es permisivo
    (True) para no romper el rastreo en entornos sin permisos.
    """
    if not target:
        return True
    img = process_image(pid)
    if not img:
        return True
    return os.path.basename(img).lower() == os.path.basename(target).lower()


def pids_for_image(exe: str | None, exclude: int | None = None) -> list[int]:
    """PIDs cuyo ejecutable tiene el mismo nombre de archivo que `exe`.

    Sirve para distinguir dos situaciones que se parecen mucho: un clon que MURIO
    al arrancar y un clon que CEDIO a una instancia ya viva (patron de instancia
    unica: la app pasa sus argumentos al proceso existente y termina con codigo 0).
    Si tras salir con 0 hay otro proceso de la misma imagen, fue una cesion.
    """
    if not exe or sys.platform != "win32":
        return []
    name = os.path.basename(exe).lower()
    try:
        import ctypes
        from ctypes import wintypes

        psapi = ctypes.windll.psapi
        count = 1024
        while True:
            arr = (wintypes.DWORD * count)()
            needed = wintypes.DWORD()
            if not psapi.EnumProcesses(ctypes.byref(arr), ctypes.sizeof(arr),
                                       ctypes.byref(needed)):
                return []
            if needed.value < ctypes.sizeof(arr):
                total = needed.value // ctypes.sizeof(wintypes.DWORD)
                break
            count *= 2                      # el buffer se lleno: puede faltar alguno
            if count > 65536:
                return []
        out = []
        for i in range(total):
            pid = arr[i]
            if not pid or pid == exclude:
                continue
            img = process_image(pid)
            if img and os.path.basename(img).lower() == name:
                out.append(pid)
        return out
    except Exception:
        return []


def terminate(pid: int | None) -> bool:
    """Termina el proceso (y su arbol de hijos) por PID. True si lo intento."""
    if not pid or sys.platform != "win32":
        return False
    try:
        subprocess.run([syscmd.system32("taskkill.exe"), "/PID", str(int(pid)), "/T", "/F"],
                       capture_output=True, timeout=15, creationflags=NO_WINDOW)
        return True
    except (subprocess.SubprocessError, OSError):
        return False
