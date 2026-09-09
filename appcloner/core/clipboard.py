"""Leer una aplicacion del portapapeles, para crear un clon pegando (Ctrl+V).

Hay dos formas de «copiar una app» en Windows y la gente usa las dos sin pensar:

- **Copiar como ruta** (Mayus + clic derecho): deja TEXTO, casi siempre entre
  comillas. Eso lo ve cualquiera, Tk incluido.
- **Copiar** a secas (Ctrl+C sobre el icono): deja una lista de archivos en el
  formato CF_HDROP. **Tk no lo lee**: `clipboard_get()` lanza `TclError` y parece
  que el portapapeles esta vacio, cuando lo que hay es un archivo perfectamente
  valido. Para ese caso se pregunta a PowerShell, que si sabe leer CF_HDROP.

Y en los dos casos lo copiado suele ser un **acceso directo**, no el ejecutable:
el icono del escritorio es un `.lnk`. Se resuelve a su destino, porque un clon
que apunta al `.lnk` acaba lanzando el lanzador y no la app (justo el fallo que
costo la reescritura del motor en la v4).
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from . import syscmd

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

# Lo que tiene sentido clonar. `.lnk` entra porque se resuelve a su destino.
APP_SUFFIXES = (".exe", ".lnk")


def _clean(text: str) -> str:
    return text.strip().strip('"').strip("'").strip()


def path_from_text(text: str) -> str:
    """Ruta a una app dentro de un texto pegado, o "" si no la hay."""
    for line in (text or "").splitlines():
        cand = _clean(line)
        if not cand or len(cand) > 32000:
            continue
        if not cand.lower().endswith(APP_SUFFIXES):
            continue
        try:
            if Path(cand).is_file():
                return cand
        except OSError:
            continue
    return ""


def _file_drop_list() -> list[str]:
    """Archivos copiados con Ctrl+C en el Explorador (formato CF_HDROP)."""
    if sys.platform != "win32":
        return []
    ps = ("Add-Type -AssemblyName System.Windows.Forms; "
          "$f = [Windows.Forms.Clipboard]::GetFileDropList(); "
          "if ($f) { $f -join [Environment]::NewLine }")
    try:
        r = subprocess.run(
            [syscmd.powershell(), "-NoProfile", "-NonInteractive", "-STA",
             "-Command", ps],
            capture_output=True, text=True, timeout=15, creationflags=NO_WINDOW)
        return [ln.strip() for ln in (r.stdout or "").splitlines() if ln.strip()]
    except (subprocess.SubprocessError, OSError):
        return []


def app_in_clipboard(text: str = "") -> str:
    """Ruta al .exe de la app que hay en el portapapeles, o "".

    `text` es lo que ya leyo Tk (si pudo). Se prueba primero porque es instantaneo;
    solo si ahi no hay nada util se paga la llamada a PowerShell.
    """
    from . import shortcuts

    cand = path_from_text(text)
    if not cand:
        for f in _file_drop_list():
            if f.lower().endswith(APP_SUFFIXES) and Path(f).is_file():
                cand = f
                break
    if not cand:
        return ""
    if cand.lower().endswith(".lnk"):
        # Un .lnk apunta muchas veces al lanzador; `target.resolve` lo afinara
        # despues, pero al menos hay que salir del acceso directo.
        return shortcuts.read_target(cand) or ""
    return cand


def suggested_name(exe: str) -> str:
    """Nombre presentable para un clon a partir de la ruta del ejecutable."""
    stem = Path(exe).stem.replace("_", " ").replace("-", " ").strip()
    return stem.title() if stem.islower() else (stem or "Clon")
