"""Programar aperturas de clones con el Programador de tareas de Windows.

Crea tareas `schtasks` que ejecutan `AppCloner.exe --launch <id>` a una hora,
diaria o al iniciar sesion. No requiere admin (tareas del usuario actual).
"""
from __future__ import annotations

import subprocess
import sys

from . import paths, syscmd

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
_PREFIX = "AppCloner_"


def _run(args) -> subprocess.CompletedProcess:
    return subprocess.run([syscmd.system32("schtasks.exe")] + args, capture_output=True,
                          text=True, timeout=30, creationflags=NO_WINDOW)


def _command_for(clone_id: str) -> str:
    exe, base, _wd = paths.self_launcher()
    parts = [exe] + base + ["--launch", clone_id]
    return subprocess.list2cmdline(parts)


def schedule_clone(clone_id: str, name: str, when: str, time_hhmm: str = "09:00") -> bool:
    """Crea/reemplaza una tarea. `when`: 'DAILY' | 'ONLOGON' | 'ONCE'.

    time_hhmm en formato 24h HH:MM (ignorado para ONLOGON).
    """
    if sys.platform != "win32":
        return False
    task = _PREFIX + clone_id
    args = ["/Create", "/F", "/TN", task, "/TR", _command_for(clone_id)]
    if when == "ONLOGON":
        args += ["/SC", "ONLOGON"]
    elif when == "ONCE":
        args += ["/SC", "ONCE", "/ST", time_hhmm]
    else:
        args += ["/SC", "DAILY", "/ST", time_hhmm]
    try:
        return _run(args).returncode == 0
    except (subprocess.SubprocessError, OSError):
        return False


def unschedule_clone(clone_id: str) -> bool:
    if sys.platform != "win32":
        return False
    try:
        return _run(["/Delete", "/F", "/TN", _PREFIX + clone_id]).returncode == 0
    except (subprocess.SubprocessError, OSError):
        return False


def is_scheduled(clone_id: str) -> bool:
    if sys.platform != "win32":
        return False
    try:
        return _run(["/Query", "/TN", _PREFIX + clone_id]).returncode == 0
    except (subprocess.SubprocessError, OSError):
        return False
