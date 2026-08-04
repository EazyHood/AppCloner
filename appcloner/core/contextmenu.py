"""Menu contextual del Explorador: 'Clonar con AppCloner' al hacer clic derecho.

Registra una entrada en HKCU (solo el usuario actual, sin admin) para .exe. Al
elegirla, abre AppCloner con `--clone "<ruta>"`, que precarga el dialogo Nuevo
clon con esa app.
"""
from __future__ import annotations

import subprocess
import sys

from . import paths

_KEY = r"Software\Classes\exefile\shell\AppClonerClone"
_KEY_CMD = _KEY + r"\command"


def _command() -> str:
    exe, base, _wd = paths.self_launcher()
    parts = [exe] + base + ["--clone", "%1"]
    return subprocess.list2cmdline(parts)


def is_registered() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import winreg
        winreg.OpenKey(winreg.HKEY_CURRENT_USER, _KEY).Close()
        return True
    except OSError:
        return False


def register() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import winreg
        # En el exe onefile, los assets viven en sys._MEIPASS, una carpeta temporal
        # que PyInstaller borra al cerrar: registrar ese icono lo deja roto para
        # siempre. En modo empaquetado se usa el propio .exe como fuente del icono.
        if getattr(sys, "frozen", False):
            ico = f'"{sys.executable}",0'
        else:
            ico = paths.resource("appcloner/assets/appcloner.ico")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _KEY) as k:
            winreg.SetValueEx(k, None, 0, winreg.REG_SZ, "Clonar con AppCloner")
            winreg.SetValueEx(k, "Icon", 0, winreg.REG_SZ, ico)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _KEY_CMD) as k:
            winreg.SetValueEx(k, None, 0, winreg.REG_SZ, _command())
        return True
    except OSError:
        return False


def unregister() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import winreg
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, _KEY_CMD)
        except OSError:
            pass
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, _KEY)
        return True
    except OSError:
        return False
