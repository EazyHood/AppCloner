"""Ubicaciones de datos de la aplicacion.

Todo lo que un clon guarda (perfil aislado, iconos, config) vive bajo un unico
directorio de datos, faciles de encontrar y de respaldar. Por defecto se usa
una carpeta `data/` junto al proyecto; si no fuera escribible (p. ej. instalado
en Archivos de programa) se cae a %LOCALAPPDATA%\\AppCloner.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _project_root() -> Path:
    if getattr(sys, "frozen", False):  # empaquetado con PyInstaller
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def _is_writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


_DATA_DIR: Path | None = None


def data_dir() -> Path:
    """Directorio raiz de datos, resuelto una sola vez."""
    global _DATA_DIR
    if _DATA_DIR is not None:
        return _DATA_DIR

    override = os.environ.get("APPCLONER_DATA")
    candidates = []
    if override:
        candidates.append(Path(override))
    candidates.append(_project_root() / "data")
    candidates.append(Path(os.environ.get("LOCALAPPDATA", Path.home())) / "AppCloner")

    for cand in candidates:
        if _is_writable(cand):
            _DATA_DIR = cand
            break
    else:  # ultimo recurso
        _DATA_DIR = Path.home() / "AppCloner"
        _DATA_DIR.mkdir(parents=True, exist_ok=True)
    return _DATA_DIR


def _sub(name: str) -> Path:
    d = data_dir() / name
    d.mkdir(parents=True, exist_ok=True)
    return d


def profiles_dir() -> Path:
    return _sub("profiles")


def icons_dir() -> Path:
    return _sub("icons")


def shortcuts_dir() -> Path:
    return _sub("shortcuts")


def clones_file() -> Path:
    return data_dir() / "clones.json"


def profile_path(clone_id: str) -> Path:
    """Carpeta raiz del perfil aislado de un clon."""
    return profiles_dir() / clone_id


def self_launcher() -> tuple[str, list, str]:
    """(exe, args_base, workdir) para relanzar AppCloner (frozen o desde fuente)."""
    if getattr(sys, "frozen", False):
        exe = sys.executable
        return exe, [], str(Path(exe).parent)
    pyw = Path(sys.executable).with_name("pythonw.exe")
    exe = str(pyw if pyw.exists() else sys.executable)
    return exe, ["-m", "appcloner"], str(_project_root())


def resource(rel: str) -> str:
    """Ruta a un recurso empaquetado (assets), tanto en fuente como en .exe.

    PyInstaller extrae los datos a sys._MEIPASS; en modo fuente se resuelve
    relativo a la raiz del proyecto.
    """
    base = getattr(sys, "_MEIPASS", None)
    root = Path(base) if base else _project_root()
    return str(root / rel)
