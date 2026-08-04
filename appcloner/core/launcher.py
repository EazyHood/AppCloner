"""Motor de aislamiento: construye el entorno redirigido + comando y lanza el clon.

La idea central: arrancar el ejecutable destino con un bloque de entorno propio
en el que APPDATA/LOCALAPPDATA/TEMP (y opcionalmente USERPROFILE) apuntan a
carpetas exclusivas del clon, y — para navegadores y apps de Electron — pasando
ademas su flag oficial de perfil (--user-data-dir / -profile / -workdir).

Fiabilidad: muchas apps (Discord, Signal, WhatsApp...) viven en una carpeta con
su version (`app-1.2.3`), que cambia al actualizarse; por eso la ruta guardada
puede quedar obsoleta y "el clon no abre". `resolve_target` reencuentra el .exe
en la version mas reciente. Ademas se detecta si el proceso murio al instante.
"""
from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from .model import Clone

if sys.platform == "win32":
    _CREATE_FLAGS = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
else:
    _CREATE_FLAGS = 0


class LaunchError(Exception):
    pass


def resolve_target(target: str) -> str:
    """Devuelve una ruta valida al .exe, reparando versiones de Electron.

    Si `...\\app-1.2.3\\App.exe` ya no existe (la app se actualizo), busca el
    `app-*` mas reciente que contenga el mismo .exe. Si no hay arreglo, devuelve
    la ruta original tal cual.
    """
    if not target:
        return target
    p = Path(target)
    if p.exists():
        return target
    parent, name = p.parent, p.name
    # Electron/Squirrel: carpeta 'app-<version>' hermana
    if parent.name.lower().startswith("app-") and parent.parent.exists():
        cands = [d for d in parent.parent.glob("app-*") if (d / name).exists()]
        if cands:
            newest = max(cands, key=lambda d: d.stat().st_mtime)
            return str(newest / name)

    # Microsoft Store (MSIX): .../WindowsApps/<Nombre>_<version>_<arch>__<hash>/<rel>/App.exe
    # Al actualizarse la app, cambia <version>; se reencuentra el paquete vigente.
    parts = p.parts
    for i, seg in enumerate(parts):
        if seg.lower() == "windowsapps" and i + 1 < len(parts):
            pkg = parts[i + 1]
            m = re.match(r"^(.*?)_[\d.]+_(x64|x86|arm64|arm|neutral)__(.+)$", pkg)
            if m:
                base = Path(*parts[:i + 1])                 # ...\WindowsApps
                rel = Path(*parts[i + 2:])                  # app\Claude.exe
                pattern = f"{m.group(1)}_*_{m.group(2)}__{m.group(3)}"
                for cand in base.glob(pattern):
                    if (cand / rel).exists():
                        return str(cand / rel)
            break
    return target


def _profile_dirs(clone: Clone) -> dict[str, Path]:
    root = clone.profile_dir
    dirs = {
        "root": root,
        "profile": root / "profile",
        "APPDATA": root / "AppData" / "Roaming",
        "LOCALAPPDATA": root / "AppData" / "Local",
        "TEMP": root / "Temp",
        "TMP": root / "Temp",
        "USERPROFILE": root / "Home",
    }
    for key in ("profile", "APPDATA", "LOCALAPPDATA", "TEMP"):
        dirs[key].mkdir(parents=True, exist_ok=True)
    return dirs


def build_environment(clone: Clone, full_sandbox: bool | None = None) -> dict[str, str]:
    if full_sandbox is None:
        full_sandbox = getattr(clone, "full_sandbox", False)
    dirs = _profile_dirs(clone)
    env = dict(os.environ)
    strat = clone.strategy

    for key in strat.env_redirect:
        if key in dirs:
            env[key] = str(dirs[key])

    for var, tmpl in strat.extra_env:
        env[var] = tmpl.replace("{DIR}", str(dirs["profile"]))

    if full_sandbox:
        home = dirs["USERPROFILE"]
        (home / "AppData" / "Roaming").mkdir(parents=True, exist_ok=True)
        (home / "AppData" / "Local").mkdir(parents=True, exist_ok=True)
        for sub in ("Desktop", "Documents", "Downloads"):
            (home / sub).mkdir(parents=True, exist_ok=True)
        drive, tail = os.path.splitdrive(str(home))
        env["USERPROFILE"] = str(home)
        env["HOME"] = str(home)
        env["HOMEDRIVE"] = drive
        env["HOMEPATH"] = tail
        env["APPDATA"] = str(home / "AppData" / "Roaming")
        env["LOCALAPPDATA"] = str(home / "AppData" / "Local")
        env["TEMP"] = str(dirs["TEMP"])
        env["TMP"] = str(dirs["TEMP"])

    # Variables de entorno personalizadas por el usuario (avanzado).
    for k, v in (getattr(clone, "extra_env", {}) or {}).items():
        if k:
            env[str(k)] = str(v)

    env["APPCLONER_CLONE_ID"] = clone.id
    env["APPCLONER_CLONE_NAME"] = clone.name
    return env


def _split_args(text: str) -> list[str]:
    tokens = shlex.split(text, posix=False)
    cleaned = []
    for tok in tokens:
        if len(tok) >= 2 and tok[0] == '"' and tok[-1] == '"':
            tok = tok[1:-1]
        cleaned.append(tok)
    return cleaned


def build_command(clone: Clone, target: str | None = None) -> list[str]:
    exe = target or clone.target
    if not exe:
        raise LaunchError("El clon no tiene una aplicacion destino configurada.")
    dirs = _profile_dirs(clone)
    cmd = [exe]
    for tmpl in clone.strategy.extra_args:
        cmd.append(tmpl.replace("{DIR}", str(dirs["profile"])))
    cmd.extend(_network_args(clone))
    if clone.args.strip():
        cmd.extend(_split_args(clone.args))
    return cmd


def _network_args(clone: Clone) -> list[str]:
    """Flags de proxy / user-agent por clon, para navegadores (19)."""
    key = clone.strategy.key
    proxy = (getattr(clone, "proxy", "") or "").strip()
    ua = (getattr(clone, "user_agent", "") or "").strip()
    out: list[str] = []
    if key in ("chromium", "opera", "electron", "discord", "signal", "slack",
               "teams", "whatsapp", "claude"):
        if proxy:
            out.append(f"--proxy-server={proxy}")
        if ua:
            out.append(f"--user-agent={ua}")
    elif key == "firefox":
        # Firefox no toma proxy/UA por linea de comandos; se avisa en la UI.
        pass
    return out


def launch(clone: Clone, full_sandbox: bool | None = None) -> subprocess.Popen:
    """Lanza el clon como proceso independiente y devuelve el Popen.

    Repara la ruta si la app se actualizo. Si no hay .exe valido, lanza
    LaunchError con un mensaje claro.
    """
    from .i18n import tr
    target = resolve_target(clone.target)
    if not target or not Path(target).exists():
        raise LaunchError(
            tr("No se encuentra el ejecutable de la app:\n{target}\n\n"
               "Puede que la app se haya movido o desinstalado. Usa "
               "'Editar' o 'Reubicar app' para elegir el .exe de nuevo.").format(
                   target=clone.target))
    if target != clone.target:
        clone.target = target  # persistir el arreglo (lo guarda el gestor)

    cmd = build_command(clone, target)
    env = build_environment(clone, full_sandbox=full_sandbox)
    workdir = str(Path(target).parent)

    mode = getattr(clone, "launch_mode", "normal")
    if mode == "sandbox":
        from . import sandbox
        if not sandbox.is_available():
            raise LaunchError(tr("Sandboxie no esta instalado. Instala Sandboxie-Plus "
                                 "(gratis) o cambia el modo de aislamiento del clon."))
        box = sandbox.box_for(clone)   # una caja por clon: aislamiento real entre clones
        sandbox.ensure_box(box)
        cmd = sandbox.wrap_command(box, cmd)

    try:
        proc = subprocess.Popen(cmd, env=env, cwd=workdir,
                                creationflags=_CREATE_FLAGS, close_fds=True)
    except OSError as exc:
        raise LaunchError(tr("No se pudo iniciar la aplicacion:\n{error}").format(error=exc)) from exc
    clone.last_opened = datetime.now(timezone.utc).isoformat(timespec="seconds")
    clone.last_pid = proc.pid
    return proc


def launch_as_account(clone: Clone, account: str, password: str) -> int:
    """Lanza el clon bajo otra cuenta de Windows. Devuelve el PID."""
    from . import accounts
    from .i18n import tr
    target = resolve_target(clone.target)
    if not target or not Path(target).exists():
        raise LaunchError(tr("No se encuentra el ejecutable de la app:\n{target}\n\n"
                             "Puede que la app se haya movido o desinstalado. Usa "
                             "'Editar' o 'Reubicar app' para elegir el .exe de nuevo.").format(
                                 target=clone.target))
    cmd = build_command(clone, target)
    # env=None: la cuenta destino aporta su propio perfil/AppData/registro (ese
    # es el aislamiento). No propagamos os.environ del usuario actual (evita
    # filtrar secretos y rutas de perfil inaccesibles a la otra cuenta).
    try:
        pid = accounts.launch_as(account, password, cmd, str(Path(target).parent), None)
    except OSError as exc:
        raise LaunchError(str(exc)) from exc
    clone.last_opened = datetime.now(timezone.utc).isoformat(timespec="seconds")
    clone.last_pid = pid
    return pid


def describe_launch(clone: Clone) -> str:
    target = resolve_target(clone.target)
    cmd = build_command(clone, target)
    env = build_environment(clone)
    root = str(clone.profile_dir)
    lines = [f"Estrategia: {clone.strategy.name}", "", "Comando:", "  " + " ".join(cmd), ""]
    redir = [k for k in ("APPDATA", "LOCALAPPDATA", "TEMP", "USERPROFILE")
             if root in env.get(k, "")]
    if redir:
        lines.append("Entorno redirigido:")
        for k in redir:
            lines.append(f"  {k} = {env[k]}")
    for var, _t in clone.strategy.extra_env:
        if var in env:
            lines.append(f"  {var} = {env[var]}")
    return "\n".join(lines)


def launch_command_text(clone: Clone) -> str:
    """Comando de lanzamiento legible (para copiar al portapapeles)."""
    target = resolve_target(clone.target)
    parts = build_command(clone, target)
    return subprocess.list2cmdline(parts)
