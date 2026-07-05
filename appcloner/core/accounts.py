"""Lanzar un clon bajo OTRA cuenta de Windows (aislamiento por perfil de usuario).

Es el aislamiento mas completo sin sandbox: cada cuenta de Windows tiene su
propio HKCU y su propio arbol de perfil, asi que la app queda 100% separada
(incluye registro y apps de la Store). Se usa CreateProcessWithLogonW; la
contrasena se pide al lanzar y NO se guarda en disco.
"""
from __future__ import annotations

import subprocess
import sys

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
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                           capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW)
        return [x.strip() for x in r.stdout.splitlines() if x.strip()]
    except (subprocess.SubprocessError, OSError):
        return []


def launch_as(account: str, password: str, cmd: list[str], cwd: str, env: dict) -> int:
    """Lanza `cmd` como `account`. Devuelve el PID. Lanza en caso de error."""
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

    # bloque de entorno UTF-16 (name=value\0 ... \0\0)
    block = "".join(f"{k}={v}\0" for k, v in env.items()) + "\0"
    env_buf = ctypes.create_unicode_buffer(block)

    si = STARTUPINFO()
    si.cb = ctypes.sizeof(STARTUPINFO)
    pi = PROCESS_INFORMATION()

    cmdline = subprocess.list2cmdline(cmd)
    advapi = ctypes.windll.advapi32
    advapi.CreateProcessWithLogonW.restype = wintypes.BOOL
    ok = advapi.CreateProcessWithLogonW(
        user, domain, password, LOGON_WITH_PROFILE,
        None, ctypes.create_unicode_buffer(cmdline),
        CREATE_UNICODE_ENVIRONMENT, ctypes.cast(env_buf, ctypes.c_void_p),
        cwd, ctypes.byref(si), ctypes.byref(pi))
    if not ok:
        err = ctypes.get_last_error() or ctypes.GetLastError()
        raise OSError(f"CreateProcessWithLogonW fallo (codigo {err}). "
                      "Comprueba la cuenta y la contrasena.")
    pid = pi.dwProcessId
    ctypes.windll.kernel32.CloseHandle(pi.hProcess)
    ctypes.windll.kernel32.CloseHandle(pi.hThread)
    return pid
