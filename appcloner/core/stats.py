"""Estadisticas de procesos: RAM y CPU de un clon en ejecucion."""
from __future__ import annotations

import re
import subprocess
import sys

from . import syscmd

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
_ID_RE = re.compile(r"^[0-9a-fA-F]{6,32}$")


def process_stats(clone_id: str) -> dict:
    """RAM (MB) y numero de procesos de un clon, buscando su id en el comando.

    Devuelve {ram_mb, procs}. Vacio si no se encuentra o falla.
    """
    if sys.platform != "win32" or not clone_id:
        return {}
    # El id se interpola en una cadena de PowerShell: exigir que sea un id hex
    # como los que genera la app. Bloquea cualquier metacaracter (inyeccion).
    if not _ID_RE.match(clone_id):
        return {}
    ps = (
        "$p = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "
        f"'*{clone_id}*' }};"
        "$ram = ($p | Measure-Object WorkingSetSize -Sum).Sum;"
        "Write-Output (\"{0}|{1}\" -f $p.Count, ([int64]$ram))"
    )
    try:
        r = subprocess.run([syscmd.powershell(), "-NoProfile", "-NonInteractive", "-Command", ps],
                           capture_output=True, text=True, timeout=15, creationflags=NO_WINDOW)
        out = r.stdout.strip()
        if "|" in out:
            n, ram = out.split("|", 1)
            return {"procs": int(n or 0), "ram_mb": round(int(ram or 0) / (1024 * 1024), 1)}
    except (subprocess.SubprocessError, OSError, ValueError):
        pass
    return {}


def format_duration(seconds: int) -> str:
    """Segundos -> '3 h 12 min' / '5 min' / '40 s'."""
    seconds = int(seconds or 0)
    if seconds < 60:
        return f"{seconds} s"
    m, _s = divmod(seconds, 60)
    if m < 60:
        return f"{m} min"
    h, m = divmod(m, 60)
    return f"{h} h {m} min" if m else f"{h} h"
