"""Accesos directos: crea un .lnk por clon que lo lanza directamente.

El acceso directo ejecuta `pythonw -m appcloner --launch <id>` (o el exe
empaquetado), de modo que hacer doble clic abre ese clon aislado sin pasar por
el gestor. Se usa WScript.Shell via PowerShell para no depender de pywin32.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from . import paths, syscmd
from .model import Clone

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def _launcher_command(clone_id: str) -> tuple[str, str, str]:
    """Devuelve (target, arguments, workdir) para el .lnk."""
    if getattr(sys, "frozen", False):
        exe = sys.executable                       # el propio AppCloner.exe
        return exe, f'--launch {clone_id}', str(Path(exe).parent)
    # pythonw.exe para no abrir una consola negra.
    pyw = Path(sys.executable).with_name("pythonw.exe")
    exe = str(pyw if pyw.exists() else sys.executable)
    project = str(Path(__file__).resolve().parents[2])
    return exe, f'-m appcloner --launch {clone_id}', project


def create_shortcut(clone: Clone, folder: Path | None = None) -> Path:
    """Crea/actualiza el .lnk del clon. Devuelve su ruta."""
    folder = folder or paths.shortcuts_dir()
    folder.mkdir(parents=True, exist_ok=True)
    safe = "".join(c for c in clone.name if c not in '<>:"/\\|?*').strip() or clone.id
    # Incluir un fragmento del id: dos clones con el mismo nombre no se pisan el
    # .lnk (antes el segundo sobrescribia al primero y borrar uno borraba ambos).
    lnk = folder / f"{safe} ({clone.id[:6]}).lnk"

    target, args, workdir = _launcher_command(clone.id)
    icon = clone.icon if clone.icon and Path(clone.icon).exists() else clone.target

    ps = _build_ps(str(lnk), target, args, workdir, icon, clone.name)
    subprocess.run(
        [syscmd.powershell(), "-NoProfile", "-NonInteractive", "-Command", ps],
        check=True, capture_output=True, timeout=30, creationflags=NO_WINDOW,
    )
    return lnk


def _desktop_dir() -> Path:
    """Carpeta real del Escritorio (soporta redireccion a OneDrive)."""
    try:
        r = subprocess.run(
            [syscmd.powershell(), "-NoProfile", "-NonInteractive", "-Command",
             "[Environment]::GetFolderPath('Desktop')"],
            capture_output=True, text=True, timeout=15, creationflags=NO_WINDOW)
        p = r.stdout.strip()
        if p and Path(p).exists():
            return Path(p)
    except (subprocess.SubprocessError, OSError):
        pass
    return Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"


def create_on_desktop(clone: Clone) -> Path:
    return create_shortcut(clone, _desktop_dir())


def _start_menu_dir() -> Path:
    base = Path(os.environ.get("APPDATA", str(Path.home())))
    return base / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "AppCloner"


def _startup_dir() -> Path:
    base = Path(os.environ.get("APPDATA", str(Path.home())))
    return base / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def create_in_start_menu(clone: Clone) -> Path:
    return create_shortcut(clone, _start_menu_dir())


def create_in_startup(clone: Clone) -> Path:
    return create_shortcut(clone, _startup_dir())


def remove(path: str | Path | None) -> None:
    """Borra un .lnk previamente creado, si existe."""
    if not path:
        return
    try:
        p = Path(path)
        if p.exists():
            p.unlink()
    except OSError:
        pass


def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _build_ps(lnk: str, target: str, args: str, workdir: str, icon: str, desc: str) -> str:
    lines = [
        "$ws = New-Object -ComObject WScript.Shell",
        f"$s = $ws.CreateShortcut({_ps_quote(lnk)})",
        f"$s.TargetPath = {_ps_quote(target)}",
        f"$s.Arguments = {_ps_quote(args)}",
        f"$s.WorkingDirectory = {_ps_quote(workdir)}",
        f"$s.Description = {_ps_quote('AppCloner: ' + desc)}",
    ]
    if icon:
        # .ico o exe -> Windows toma su primer icono; los .png no valen para .lnk,
        # asi que si el icono cacheado es png se usa el exe destino.
        icon_ref = icon if icon.lower().endswith((".ico", ".exe")) else target
        if icon_ref:
            lines.append(f"$s.IconLocation = {_ps_quote(icon_ref)}")
    lines.append("$s.Save()")
    return "; ".join(lines)
