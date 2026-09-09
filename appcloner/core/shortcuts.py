"""Accesos directos: crea un .lnk por clon que lo lanza directamente.

El acceso directo ejecuta `pythonw -m appcloner --launch <id>` (o el exe
empaquetado), de modo que hacer doble clic abre ese clon aislado sin pasar por el
gestor. Se usa WScript.Shell via PowerShell para no depender de pywin32.

Dos cosas que hacian que un clon no se pareciese a su app en el escritorio:

1. **El icono acababa siendo el del lanzador.** El .lnk apunta a AppCloner.exe (o a
   pythonw.exe), y el icono cacheado de la app es un PNG. Como Windows no acepta un
   PNG en IconLocation, el codigo caia a un respaldo... que era el propio destino
   del .lnk, es decir el lanzador. Resultado: todos los accesos directos con el
   icono de Python o de AppCloner. Ahora se genera un **.ico multi-resolucion** con
   el icono real de la app (mas el punto de color del clon) y se apunta ahi.

2. **Todos los clones compartian un boton en la barra de tareas.** Windows agrupa
   las ventanas por AppUserModelID; sin uno propio, dos clones de la misma app caen
   en el mismo boton con un solo icono. Al fijar `System.AppUserModel.ID` en el .lnk,
   cada clon obtiene su sitio, su icono y su lista de saltos.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from . import icons, paths, syscmd
from .model import Clone

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

# Propiedad del shell que fija el AppUserModelID de un acceso directo.
# {9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3} es FMTID_AppUserModel; 5 es su PID_ID.
_AUMID_PROPERTY = "{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3},5"


def aumid_for(clone: Clone) -> str:
    """AppUserModelID propio del clon (asi la barra de tareas no los agrupa)."""
    return f"EazyHood.AppCloner.{clone.id}"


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


def icon_location(clone: Clone) -> str:
    """Archivo de icono para el .lnk: un .ico de verdad con el icono de la app.

    Se prefiere el .ico generado (nitido en todos los tamanos y con el color del
    clon). Si no se pudiera generar, se usa el .exe de LA APP —nunca el lanzador—
    para que al menos salga su icono.
    """
    from . import target as target_mod
    exe = target_mod.resolve_exe(clone.target)
    ico = icons.ico_for(exe, accent=clone.accent)
    if ico:
        return ico
    if clone.icon and clone.icon.lower().endswith(".ico") and Path(clone.icon).exists():
        return clone.icon
    return exe if exe and Path(exe).exists() else ""


def create_shortcut(clone: Clone, folder: Path | None = None) -> Path:
    """Crea/actualiza el .lnk del clon. Devuelve su ruta."""
    folder = folder or paths.shortcuts_dir()
    folder.mkdir(parents=True, exist_ok=True)
    safe = "".join(c for c in clone.name if c not in '<>:"/\\|?*').strip() or clone.id
    # Incluir un fragmento del id: dos clones con el mismo nombre no se pisan el
    # .lnk (antes el segundo sobrescribia al primero y borrar uno borraba ambos).
    lnk = folder / f"{safe} ({clone.id[:6]}).lnk"

    target, args, workdir = _launcher_command(clone.id)
    ps = _build_ps(str(lnk), target, args, workdir, icon_location(clone),
                   clone.name, aumid_for(clone))
    r = subprocess.run(
        [syscmd.powershell(), "-NoProfile", "-NonInteractive", "-Command", ps],
        capture_output=True, timeout=45, creationflags=NO_WINDOW,
    )
    # El .lnk se guarda ANTES de fijar el AppUserModelID, y ese ultimo paso puede
    # fallar por si solo: hay builds de Windows donde el objeto del shell no expone
    # SetProperty. Su `catch` vacio se traga la excepcion, pero deja `$?` en falso
    # y `powershell -Command` termina en 1; con `check=True` eso reventaba la
    # creacion del acceso directo entero aunque el archivo estuviese ya escrito
    # (sintoma medido: el .lnk en el escritorio y `shortcut_path` a null).
    # Se juzga por el resultado —el archivo— y no por el codigo de salida.
    if not lnk.exists():
        detalle = (r.stderr or b"").decode("utf-8", "replace").strip()
        raise OSError(f"No se pudo crear el acceso directo {lnk.name}"
                      + (f": {detalle}" if detalle else ""))
    icons.refresh_shell_icons()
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


def read_target(lnk: str | Path) -> str:
    """Ejecutable al que apunta un .lnk, o "" si no se puede leer.

    Sirve para aceptar un acceso directo donde se espera un .exe: la gente arrastra
    o copia el icono del escritorio, no el binario enterrado en Program Files.
    """
    p = Path(lnk)
    if p.suffix.lower() != ".lnk" or not p.exists():
        return ""
    ps = ("$ws = New-Object -ComObject WScript.Shell; "
          f"$ws.CreateShortcut({_ps_quote(str(p))}).TargetPath")
    try:
        r = subprocess.run(
            [syscmd.powershell(), "-NoProfile", "-NonInteractive", "-Command", ps],
            capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW)
        out = (r.stdout or "").strip()
        return out if out and Path(out).exists() else ""
    except (subprocess.SubprocessError, OSError):
        return ""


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


def _build_ps(lnk: str, target: str, args: str, workdir: str, icon: str, desc: str,
              aumid: str) -> str:
    lines = [
        "$ws = New-Object -ComObject WScript.Shell",
        f"$s = $ws.CreateShortcut({_ps_quote(lnk)})",
        f"$s.TargetPath = {_ps_quote(target)}",
        f"$s.Arguments = {_ps_quote(args)}",
        f"$s.WorkingDirectory = {_ps_quote(workdir)}",
        f"$s.Description = {_ps_quote('AppCloner: ' + desc)}",
    ]
    if icon:
        # Solo .ico y .exe valen como IconLocation; un .png no lo dibuja Windows.
        if icon.lower().endswith((".ico", ".exe")):
            lines.append(f"$s.IconLocation = {_ps_quote(icon)}")
    lines.append("$s.Save()")

    # El AppUserModelID no se puede fijar con WScript.Shell: hay que escribir la
    # propiedad del shell sobre el .lnk ya guardado. Si la API no esta disponible,
    # el acceso directo sigue siendo valido (solo se pierde el agrupado propio).
    lines += [
        "try {",
        "  $shell = New-Object -ComObject Shell.Application",
        f"  $item = $shell.Namespace((Split-Path {_ps_quote(lnk)})).ParseName("
        f"(Split-Path {_ps_quote(lnk)} -Leaf))",
        f"  $link = $item.GetLink; $link.SetProperty({_ps_quote(_AUMID_PROPERTY)}, "
        f"{_ps_quote(aumid)}); $link.Save()",
        "} catch { }",
    ]
    return "; ".join(lines)
