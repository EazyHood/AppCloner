"""Ubicaciones de datos de la aplicacion.

Todo lo que un clon guarda (perfil aislado, iconos, config) vive bajo un unico
directorio de datos, facil de encontrar y de respaldar.

- Empaquetado (.exe portable): los datos van a %LOCALAPPDATA%\\AppCloner, NO
  junto al .exe. Asi mover el exe, actualizarlo o limpiar Descargas no borra los
  clones ni las sesiones. Si existiera una carpeta `data` heredada junto al exe
  (versiones antiguas), se migra automaticamente la primera vez.
- Desde fuente: se usa `data/` junto al proyecto (comodo para desarrollo).
- `APPCLONER_DATA` fuerza una ruta concreta; un archivo `portable.txt` junto al
  exe fuerza el modo portatil (datos junto al exe).
"""
from __future__ import annotations

import os
import shutil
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
    if override:
        cand = Path(override)
        _DATA_DIR = cand if _is_writable(cand) else (Path.home() / "AppCloner")
        _DATA_DIR.mkdir(parents=True, exist_ok=True)
        return _DATA_DIR

    frozen = bool(getattr(sys, "frozen", False))
    exe_data = _project_root() / "data"
    local = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "AppCloner"
    portable = (_project_root() / "portable.txt").exists()

    if frozen and not portable:
        # Migrar datos heredados junto al exe (versiones antiguas) una sola vez.
        if exe_data.exists() and not local.exists():
            try:
                shutil.move(str(exe_data), str(local))
            except OSError:
                pass
        candidates = [local, exe_data]
    else:
        candidates = [exe_data, local]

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


def write_atomic(path, text: str) -> None:
    """Escribe un archivo de forma atomica (tmp + replace) con copia .bak.

    Evita que un corte a mitad de escritura (apagon, disco lleno, OneDrive)
    deje el JSON truncado y se pierdan perfiles/plantillas/ajustes en silencio.
    """
    path = Path(path)
    try:
        if path.exists():
            shutil.copy2(path, path.with_suffix(path.suffix + ".bak"))
    except OSError:
        pass
    tmp = path.with_suffix(path.suffix + f".tmp{os.getpid()}")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def resource(rel: str) -> str:
    """Ruta a un recurso empaquetado (assets), tanto en fuente como en .exe.

    PyInstaller extrae los datos a sys._MEIPASS; en modo fuente se resuelve
    relativo a la raiz del proyecto.
    """
    base = getattr(sys, "_MEIPASS", None)
    root = Path(base) if base else _project_root()
    return str(root / rel)
