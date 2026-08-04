"""Lanzar un clon bajo OTRA cuenta de Windows (aislamiento por perfil de usuario).

Es el aislamiento mas completo sin sandbox: cada cuenta de Windows tiene su
propio HKCU y su propio arbol de perfil, asi que la app queda 100% separada
(incluye registro y apps de la Store). Se usa CreateProcessWithLogonW; la
contrasena se pide al lanzar y NO se guarda en disco.
"""
from __future__ import annotations

import subprocess
import sys

from . import syscmd

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

LOGON_WITH_PROFILE = 0x00000001
CREATE_UNICODE_ENVIRONMENT = 0x00000400


def list_local_accounts() -> list[str]:
    """Cuentas de usuario locales (para elegir en la interfaz)."""
    if sys.platform != "win32":
        return []
    ps = ("Get-CimInstance Win32_UserAccount -Filter \"LocalAccount=True\" | "
          "Where-Object { $_.Disabled -eq $false } | ForEach-Object { $_.Name }")
    try:
        r = subprocess.run([syscmd.powershell(), "-NoProfile", "-NonInteractive", "-Command", ps],
                           capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW)
        return [x.strip() for x in r.stdout.splitlines() if x.strip()]
    except (subprocess.SubprocessError, OSError):
        return []


def launch_as(account: str, password: str, cmd: list[str], cwd: str,
              env: dict | None = None) -> int:
    """Lanza `cmd` como `account`. Devuelve el PID. Lanza en caso de error.

    Si `env` es None (recomendado en modo cuenta), se pasa lpEnvironment=NULL y
    Windows construye el entorno a partir del PERFIL de la cuenta destino: asi la
    app usa el AppData/registro de esa cuenta (aislamiento real) y no se filtra
    el entorno del usuario actual (posibles tokens/API keys) a otra cuenta.
    """
    import ctypes
    from ctypes import wintypes

    user, domain = account, "."
    if "\\" in account:
        domain, user = account.split("\\", 1)

    class STARTUPINFO(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR),
                    ("lpDesktop", wintypes.LPWSTR), ("lpTitle", wintypes.LPWSTR),
                    ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
                    ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD),
                    ("dwXCountChars", wintypes.DWORD), ("dwYCountChars", wintypes.DWORD),
                    ("dwFillAttribute", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                    ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
                    ("lpReserved2", ctypes.c_void_p), ("hStdInput", wintypes.HANDLE),
                    ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE)]

    class PROCESS_INFORMATION(ctypes.Structure):
        _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
                    ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD)]

    # Bloque de entorno solo si se pasa uno explicito; si no, NULL para que
    # Windows use el entorno del perfil de la cuenta destino.
    flags = 0
    env_ptr = None
    if env:
        block = "".join(f"{k}={v}\0" for k, v in env.items()) + "\0"
        env_buf = ctypes.create_unicode_buffer(block)
        env_ptr = ctypes.cast(env_buf, ctypes.c_void_p)
        flags = CREATE_UNICODE_ENVIRONMENT

    si = STARTUPINFO()
    si.cb = ctypes.sizeof(STARTUPINFO)
    pi = PROCESS_INFORMATION()

    cmdline = subprocess.list2cmdline(cmd)
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi.CreateProcessWithLogonW.restype = wintypes.BOOL
    ok = advapi.CreateProcessWithLogonW(
        user, domain, password, LOGON_WITH_PROFILE,
        None, ctypes.create_unicode_buffer(cmdline),
        flags, env_ptr,
        cwd, ctypes.byref(si), ctypes.byref(pi))
    if not ok:
        err = ctypes.get_last_error()
        raise OSError(f"CreateProcessWithLogonW fallo (codigo {err}). "
                      "Comprueba la cuenta y la contrasena.")
    pid = pi.dwProcessId
    ctypes.windll.kernel32.CloseHandle(pi.hProcess)
    ctypes.windll.kernel32.CloseHandle(pi.hThread)
    return pid
