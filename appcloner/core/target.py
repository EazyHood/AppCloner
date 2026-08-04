"""Resolucion del ejecutable REAL de una app. La causa numero uno de "el clon murio".

Lo que el usuario elige al crear un clon casi nunca es el programa que hay que
ejecutar. Puede ser:

- Un **.lnk** del escritorio o del menu Inicio (un atajo, no un programa).
- El **Update.exe de Squirrel**: los atajos de Discord y GitHub Desktop apuntan
  ahi. Ejecutarlo abre el actualizador, no la app.
- Un **stub de Squirrel**: un .exe pequeno en la raiz (`claude.exe`, 355 KB) que
  solo relanza el de verdad (`app-1.24012.9\\claude.exe`, 222 MB) y TERMINA. Esto
  produce el sintoma exacto que se reporta: el clon "muere". No muere la app,
  muere el proceso que AppCloner estaba vigilando, un segundo despues de abrirlo.
  El gestor lo da por cerrado, las estadisticas no cuentan y "cerrar todos" no lo
  encuentra.
- Una ruta **con la version dentro** (`app-1.2.3\\App.exe`) que deja de existir en
  cuanto la app se actualiza sola.
- Una app **empaquetada** (MSIX/Store) en `WindowsApps`, con sus propias reglas.

Ademas de matar clones, resolver mal el destino rompia el aislamiento en silencio:
la estrategia (que flag de perfil usar) se elegia mirando un ejecutable y luego se
lanzaba otro. Un Electron con nombre desconocido cuyo stub no delata su naturaleza
caia en la estrategia generica y el clon compartia la sesion real sin avisar.

Por eso todo el programa resuelve el destino AQUI y una sola vez.
"""
from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from . import msix, syscmd

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


@dataclass(frozen=True)
class Resolved:
    """Destino resuelto: que ejecutar y de donde salio."""

    exe: str                      # el ejecutable que hay que lanzar de verdad
    original: str                 # lo que el usuario habia guardado
    kind: str = "exe"             # exe | squirrel | msix | lnk
    package: msix.Package | None = None
    reason: str = ""              # que se corrigio, para poder explicarlo en la UI

    @property
    def changed(self) -> bool:
        return self.exe.lower() != (self.original or "").lower()

    @property
    def exists(self) -> bool:
        return bool(self.exe) and Path(self.exe).exists()

    @property
    def packaged(self) -> bool:
        return self.package is not None


# ------------------------------------------------------------------ atajos ---
def read_lnk(path: str) -> str | None:
    """Destino de un acceso directo .lnk, o None."""
    if not path or not path.lower().endswith(".lnk") or sys.platform != "win32":
        return None
    ps = ("$ws = New-Object -ComObject WScript.Shell; "
          "$ws.CreateShortcut($env:APPCLONER_LNK).TargetPath")
    try:
        import os
        env = dict(os.environ)
        env["APPCLONER_LNK"] = path
        r = subprocess.run(
            [syscmd.powershell(), "-NoProfile", "-NonInteractive", "-Command", ps],
            capture_output=True, text=True, timeout=20, env=env, creationflags=NO_WINDOW)
        out = (r.stdout or "").strip()
        return out if out and Path(out).exists() else None
    except (subprocess.SubprocessError, OSError):
        return None


# ---------------------------------------------------------------- squirrel ---
def _versioned_dirs(folder: Path) -> list[Path]:
    """Carpetas `app-<version>` de un arbol Squirrel, de la mas nueva a la mas vieja."""
    try:
        dirs = [d for d in folder.glob("app-*") if d.is_dir()]
    except OSError:
        return []

    def version_key(d: Path):
        nums = [int(n) for n in re.findall(r"\d+", d.name)]
        return (nums, d.stat().st_mtime if d.exists() else 0)

    # Ordenar por numero de version, no por fecha: al actualizar, Squirrel puede
    # tocar la carpeta vieja despues de crear la nueva.
    return sorted(dirs, key=version_key, reverse=True)


def squirrel_real_exe(target: str) -> str | None:
    """El ejecutable versionado real de una app Squirrel, o None si no aplica.

    Cubre los dos disfraces: el `Update.exe` al que apuntan los atajos y el stub
    del mismo nombre que la app en la raiz de la instalacion.
    """
    try:
        p = Path(target)
        parent, stem = p.parent, p.stem
        if not parent.exists():
            return None

        # Caso A: Update.exe -> app-*/<NombreDeLaCarpeta>.exe
        if p.name.lower() == "update.exe":
            for d in _versioned_dirs(parent):
                cand = d / f"{parent.name}.exe"
                if cand.is_file():
                    return str(cand)
            # Algunas apps no llaman al exe como la carpeta: se coge el mas grande.
            for d in _versioned_dirs(parent):
                exes = sorted((e for e in d.glob("*.exe") if e.is_file()),
                              key=lambda e: e.stat().st_size, reverse=True)
                if exes:
                    return str(exes[0])
            return None

        # Caso B: stub en la raiz. La firma de Squirrel es tener un Update.exe al
        # lado y un ejecutable del mismo nombre dentro de un `app-<version>`.
        if (parent / "Update.exe").is_file():
            for d in _versioned_dirs(parent):
                cand = d / f"{stem}.exe"
                if cand.is_file() and cand.resolve() != p.resolve():
                    return str(cand)
    except OSError:
        pass
    return None


# ------------------------------------------------------- rutas que caducaron ---
def repair_missing(target: str) -> str | None:
    """Reencuentra un ejecutable cuya ruta dejo de existir tras una actualizacion."""
    p = Path(target)
    parent, name = p.parent, p.name

    # Electron/Squirrel: hermana `app-<version>` mas reciente.
    if parent.name.lower().startswith("app-") and parent.parent.exists():
        for d in _versioned_dirs(parent.parent):
            if (d / name).is_file():
                return str(d / name)

    # Store (MSIX): .../WindowsApps/<Nombre>_<version>_<arch>__<hash>/<rel>/App.exe
    parts = p.parts
    for i, seg in enumerate(parts):
        if seg.lower() == "windowsapps" and i + 1 < len(parts):
            m = re.match(r"^(.*?)_[\d.]+_(x64|x86|arm64|arm|neutral)__(.+)$", parts[i + 1])
            if m:
                base = Path(*parts[:i + 1])
                rel = Path(*parts[i + 2:])
                for cand in base.glob(f"{m.group(1)}_*_{m.group(2)}__{m.group(3)}"):
                    if (cand / rel).is_file():
                        return str(cand / rel)
            break
    return None


# ----------------------------------------------------------------- resolver ---
def resolve(target: str) -> Resolved:
    """Devuelve el ejecutable real a lanzar y como se llego a el.

    Nunca lanza excepcion: si no se puede arreglar, devuelve el original y quien
    llama comprueba `.exists`.
    """
    original = target or ""
    if not original:
        return Resolved(exe="", original="", reason="sin destino")

    exe, kind, reason = original, "exe", ""

    # 1. Un atajo no es un programa.
    if exe.lower().endswith(".lnk"):
        dest = read_lnk(exe)
        if dest:
            exe, kind, reason = dest, "lnk", "se siguio el acceso directo"

    # 2. Si la ruta caduco por una actualizacion, reencontrarla.
    if not Path(exe).exists():
        fixed = repair_missing(exe)
        if fixed:
            exe = fixed
            reason = "la app se actualizo: ruta reapuntada a la version vigente"

    # 3. Stub o actualizador de Squirrel -> el ejecutable de verdad.
    real = squirrel_real_exe(exe)
    if real:
        exe, kind = real, "squirrel"
        reason = ("se apunto al ejecutable real de la app (el que se habia elegido "
                  "solo la relanza y termina, y el clon parecia morir)")

    # 4. App empaquetada: se anota su identidad para poder activarla bien.
    pkg = msix.describe(exe)
    if pkg:
        kind = "msix"

    return Resolved(exe=exe, original=original, kind=kind, package=pkg, reason=reason)


def resolve_exe(target: str) -> str:
    """Atajo: solo el ejecutable real (o el original si no se pudo arreglar)."""
    return resolve(target).exe or target


# Interpretes y utilidades del sistema que NO son la app que se quiere clonar.
# Clonar uno de estos es casi siempre un error de eleccion del destino, y da justo
# el sintoma de "el clon no hace nada": se abre una consola, o el proceso arranca,
# cede el trabajo a otro y termina, sin ventana y sin sesion que aislar.
# Caso visto en la practica: un clon llamado "Claude cuenta 4" cuyo destino era
# powershell.exe, detectado con la estrategia generica y sin aislar nada.
_NOT_APPS = {
    "powershell.exe", "pwsh.exe", "cmd.exe", "conhost.exe", "wscript.exe",
    "cscript.exe", "mshta.exe", "rundll32.exe", "regsvr32.exe", "explorer.exe",
    "control.exe", "msiexec.exe", "java.exe", "javaw.exe", "python.exe",
    "pythonw.exe", "node.exe", "wt.exe", "start.exe",
}


def looks_like_launcher(exe: str) -> str:
    """Si el destino no parece una app clonable, devuelve el motivo. Si no, "".

    Se comprueba al crear y al reparar un clon: avisar aqui ahorra el desconcierto
    de un clon que "no abre" cuando en realidad nunca apuntaba a la app.
    """
    if not exe:
        return ""
    name = Path(exe).name.lower()
    if name in _NOT_APPS:
        return (f"«{Path(exe).name}» no es una aplicacion, es una herramienta del "
                f"sistema que solo ejecuta otras cosas. Un clon apuntando ahi no "
                f"tiene ninguna sesion que aislar. Elige el .exe de la app.")
    if name == "update.exe":
        return ("«Update.exe» es el actualizador de la app, no la app. "
                "Elige el ejecutable de la aplicacion.")
    if name.endswith(".lnk"):
        return "Es un acceso directo, no un programa. Se seguira su destino."
    return ""
