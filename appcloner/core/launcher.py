"""Motor de aislamiento: construye el entorno redirigido + comando y lanza el clon.

La idea central: arrancar el ejecutable destino con un bloque de entorno propio en
el que APPDATA/LOCALAPPDATA/TEMP (y opcionalmente USERPROFILE) apuntan a carpetas
exclusivas del clon, y — para navegadores y apps de Electron — pasandole ademas su
flag oficial de perfil (--user-data-dir / -profile / -workdir).

Tres cosas que este motor aprendio a la fuerza:

1. **Que se lanza importa mas que como.** Antes se elegia la estrategia mirando un
   ejecutable y se lanzaba otro (el stub o el Update.exe de Squirrel). El resultado
   era un clon que "moria" al segundo, o peor, uno que arrancaba sin aislamiento.
   Ahora el destino se resuelve una sola vez en `target.resolve()` y todo — flags,
   entorno, icono, seguimiento — se deriva de ESE ejecutable.

2. **Redirigir una variable puede quitarle a la app sus propios archivos.** Muchas
   apps se instalan dentro de `%LOCALAPPDATA%` o `%APPDATA%` (todo lo que use
   Squirrel, Spotify, Teams...). Apuntar esa variable a una carpeta vacia le esconde
   a la app su propia instalacion: arranca mutilada o no arranca. Por eso, cuando el
   ejecutable vive bajo una raiz que se va a redirigir, su carpeta de instalacion se
   reengancha con un junction. Los junctions de directorio no necesitan permisos de
   administrador.

3. **Lanzar no es arrancar.** El docstring de este modulo prometia detectar que el
   proceso murio al instante y no habia tal comprobacion. Ahora `launch()` vigila
   el arranque unos segundos y distingue vivo / cesion a otra instancia / muerte
   con codigo, que es lo unico que permite explicarle al usuario que paso.
"""
from __future__ import annotations

import os
import shlex
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import childenv, health, links, msix
from . import target as target_mod
from .model import Clone
from .target import Resolved

if sys.platform == "win32":
    _CREATE_FLAGS = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    NO_WINDOW = 0x08000000
else:
    _CREATE_FLAGS = 0
    NO_WINDOW = 0


class LaunchError(Exception):
    pass


@dataclass
class Outcome:
    """Resultado de un lanzamiento: que se lanzo y como fue."""

    resolved: Resolved
    proc: subprocess.Popen | None = None
    pid: int | None = None
    state: str = health.UNKNOWN
    exit_code: int | None = None
    message: str = ""                       # vacio si arranco bien
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.state in (health.ALIVE, health.UNKNOWN)


def resolve_target(target: str) -> str:
    """Ruta valida al .exe, reparando versiones y stubs. Ver `target.resolve`."""
    return target_mod.resolve_exe(target)


# --------------------------------------------------------------- carpetas ---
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
        "WEBVIEW2": root / "WebView2",
    }
    for key in ("profile", "APPDATA", "LOCALAPPDATA", "TEMP", "WEBVIEW2"):
        dirs[key].mkdir(parents=True, exist_ok=True)
    # En un perfil real de Windows, AppData\Local\Temp existe siempre. Algunas apps
    # dan por hecho que esta ahi y fallan al arrancar si no la encuentran.
    (dirs["LOCALAPPDATA"] / "Temp").mkdir(parents=True, exist_ok=True)
    return dirs


def _preserve_install_dir(exe: str, dirs: dict[str, Path],
                          redirected: tuple[str, ...]) -> list[str]:
    """Reengancha la carpeta de instalacion de la app si cae en una raiz redirigida.

    Ejemplo real: Claude se instala en `%LOCALAPPDATA%\\AnthropicClaude`. Si el clon
    redirige LOCALAPPDATA a una carpeta vacia, la app deja de encontrar sus propios
    binarios y recursos. Con el junction, `%LOCALAPPDATA%\\AnthropicClaude` del clon
    apunta a la instalacion real y la app conserva TODAS sus capacidades, mientras
    lo que escriba en cualquier otro sitio de Local sigue siendo suyo y solo suyo.
    """
    notes: list[str] = []
    try:
        exe_path = Path(exe).resolve()
    except OSError:
        return notes

    for var in redirected:
        if var not in ("APPDATA", "LOCALAPPDATA"):
            continue
        real_root = os.environ.get(var)
        if not real_root:
            continue
        try:
            real = Path(real_root).resolve()
            rel = exe_path.relative_to(real)
        except (ValueError, OSError):
            continue                          # la app no vive bajo esta raiz
        if not rel.parts:
            continue
        app_folder = rel.parts[0]             # p. ej. 'AnthropicClaude'
        if links.create(dirs[var] / app_folder, real / app_folder):
            notes.append(
                f"La app esta instalada en %{var}%\\{app_folder}: se reengancho esa "
                f"carpeta al perfil del clon para que no pierda sus archivos.")
    return notes


# ---------------------------------------------------------------- entorno ---
def build_environment(clone: Clone, full_sandbox: bool | None = None,
                      resolved: Resolved | None = None,
                      warnings: list[str] | None = None) -> dict[str, str]:
    if full_sandbox is None:
        full_sandbox = getattr(clone, "full_sandbox", False)
    dirs = _profile_dirs(clone)
    # El entorno de AppCloner SIN lo que puso PyInstaller en el .exe: antes cada
    # clon heredaba TCL_LIBRARY, TK_LIBRARY y las _PYI_* apuntando a la carpeta
    # temporal del .exe, que desaparece al cerrar AppCloner. Ver core/childenv.
    env = childenv.environment()
    strat = clone.strategy
    notes = warnings if warnings is not None else []

    for key in strat.env_redirect:
        if key in dirs:
            env[key] = str(dirs[key])

    for var, tmpl in strat.extra_env:
        env[var] = tmpl.replace("{DIR}", str(dirs["profile"]))

    # WebView2: muchas apps de escritorio modernas embeben un panel web y guardan
    # ahi su sesion. Sin aislarlo, los clones comparten una sola carpeta de datos de
    # WebView2 y la cuenta se pisa entre ellos.
    #
    # Deliberadamente NO se activa para los clones que ya existian: si un clon lleva
    # su sesion de WebView2 en la carpeta por defecto, cambiarle la variable lo
    # deslogueria de golpe y se leeria como "la actualizacion me rompio el clon".
    # `Clone.isolate_webview2` nace en True para los clones nuevos y en False para
    # los antiguos, que pueden activarlo cuando quieran desde su ficha.
    if getattr(clone, "isolate_webview2", False):
        env["WEBVIEW2_USER_DATA_FOLDER"] = str(dirs["WEBVIEW2"])

    if strat.env_redirect:
        notes.extend(_preserve_install_dir(
            (resolved.exe if resolved else clone.target), dirs, strat.env_redirect))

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
        notes.append("Aislamiento maximo: el clon ve un Escritorio, Documentos y "
                     "Descargas vacios, no los tuyos.")

    # Variables del usuario (avanzado). Se aplican al final para que pueda ajustar
    # lo que quiera, pero si pisa una variable del aislamiento se avisa: es la via
    # mas facil de romper la separacion de sesiones sin darse cuenta.
    guarded = set(strat.env_redirect) | {v for v, _ in strat.extra_env}
    for k, v in (getattr(clone, "extra_env", {}) or {}).items():
        if not k:
            continue
        k = str(k)
        if k in guarded and str(v) != env.get(k):
            notes.append(f"Tu variable {k} sustituye a la del aislamiento: el clon "
                         f"puede compartir sesion con la app original.")
        env[k] = str(v)

    env["APPCLONER_CLONE_ID"] = clone.id
    env["APPCLONER_CLONE_NAME"] = clone.name
    return env


def _split_args(text: str) -> list[str]:
    """Parte los argumentos del usuario quitando las comillas que sobran.

    Los argumentos van a `Popen` como lista, asi que Windows NO vuelve a
    interpretar las comillas: cualquiera que quede se le entrega literal a la app.
    Hay que limpiar los dos casos, el token entero entrecomillado y —el que se
    escapaba— solo el valor: `--user-data-dir="D:\\mi carpeta"` llegaba a Chromium
    con las comillas dentro y abria un perfil en una ruta inexistente.
    """
    cleaned = []
    for tok in shlex.split(text, posix=False):
        if len(tok) >= 2 and tok[0] == '"' and tok[-1] == '"':
            tok = tok[1:-1]
        elif tok.startswith("-") and "=" in tok:
            flag, _, value = tok.partition("=")
            if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
                tok = f"{flag}={value[1:-1]}"
        cleaned.append(tok)
    return cleaned


def build_command(clone: Clone, target: str | None = None) -> list[str]:
    exe = target or clone.target
    if not exe:
        raise LaunchError("El clon no tiene una aplicacion destino configurada.")
    dirs = _profile_dirs(clone)
    cmd = [exe]

    user_args = _split_args(clone.args) if clone.args.strip() else []
    # Si el usuario ya escribio a mano un flag de perfil, no se duplica: Chromium
    # se queda con el primero y el del usuario quedaria ignorado en silencio.
    manual = {a.split("=")[0].lower() for a in user_args}
    for tmpl in clone.strategy.extra_args:
        flag = tmpl.split("=")[0].lower()
        if flag in manual:
            continue
        cmd.append(tmpl.replace("{DIR}", str(dirs["profile"])))
    cmd.extend(_network_args(clone))
    cmd.extend(user_args)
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


# ----------------------------------------------------------------- lanzar ---
def launch(clone: Clone, full_sandbox: bool | None = None,
           watch_seconds: float = 0.0) -> Outcome:
    """Lanza el clon. Devuelve un `Outcome` con lo que se sabe del arranque.

    Repara la ruta si la app se movio o se actualizo. Si no hay ejecutable valido,
    lanza LaunchError con un mensaje que dice que hacer.

    `watch_seconds=0` (lo normal) vuelve en cuanto el proceso arranca, para no
    congelar la interfaz: la vigilancia del arranque la sigue el gestor en segundo
    plano con `watch_outcome()`. La unica espera que se hace aqui, y es corta, es
    con las apps empaquetadas: hay que saber si el .exe murio para reintentar
    activandolo por su AUMID, y eso no puede esperar.
    """
    from .i18n import tr

    res = target_mod.resolve(clone.target)
    if not res.exists:
        raise LaunchError(
            tr("No se encuentra el ejecutable de la app:\n{target}\n\n"
               "Puede que la app se haya movido o desinstalado. Usa "
               "'Editar' o 'Reubicar app' para elegir el .exe de nuevo.").format(
                   target=clone.target))
    if res.changed:
        clone.target = res.exe          # persistir el arreglo (lo guarda el gestor)

    warnings: list[str] = []
    if res.reason:
        warnings.append(res.reason)
    not_app = target_mod.looks_like_launcher(res.exe)
    if not_app:
        warnings.append(not_app)

    cmd = build_command(clone, res.exe)
    env = build_environment(clone, full_sandbox=full_sandbox, resolved=res,
                            warnings=warnings)
    workdir = str(Path(res.exe).parent)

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
        # Sin el directorio de DLL del .exe: si no, el clon carga por nombre DLL de
        # la carpeta temporal de AppCloner (ver core/childenv).
        with childenv.standard_dll_search():
            proc = subprocess.Popen(cmd, env=env, cwd=workdir,
                                    creationflags=_CREATE_FLAGS, close_fds=True)
    except OSError as exc:
        # Las apps de la Store viven en una carpeta protegida: si CreateProcess no
        # puede con el .exe, se activa el paquete por su AUMID, que es la via oficial.
        pid = _activate_packaged(res, clone, warnings)
        if pid:
            return _finish(clone, res, None, pid, health.ALIVE, None, "", warnings)
        raise LaunchError(tr("No se pudo iniciar la aplicacion:\n{error}").format(
            error=exc)) from exc

    # Ventana corta a proposito: un .exe de la Store que no puede arrancar fuera de
    # su contenedor muere en milisegundos (acceso denegado, 740), asi que 0,8 s bastan
    # para decidir si hay que reintentar por AUMID. Esperar 2 s congelaria la interfaz
    # en CADA apertura que si funciona, que es el caso normal.
    probe = watch_seconds if watch_seconds > 0 else (0.8 if res.packaged else 0.0)
    if probe > 0:
        state, code = health.watch(proc, res.exe, seconds=probe)
    else:
        state, code = health.UNKNOWN, None

    # Un paquete de la Store que muere al instante suele ser el caso de "el .exe no
    # arranca fuera de su contenedor": se reintenta activandolo como es debido.
    if state == health.DEAD and res.packaged:
        pid = _activate_packaged(res, clone, warnings)
        if pid:
            return _finish(clone, res, None, pid, health.ALIVE, None, "", warnings)

    message = health.message(state, code, clone.name, _hint_for(clone, res))
    return _finish(clone, res, proc, proc.pid, state, code, message, warnings)


def watch_outcome(clone: Clone, outcome: Outcome, seconds: float = 5.0) -> str:
    """Termina de vigilar un arranque ya iniciado. Devuelve el mensaje (o "").

    Pensado para llamarse desde un hilo de fondo: bloquea hasta `seconds`.
    """
    if outcome.proc is None or outcome.state in (health.DEAD, health.HANDOFF):
        return outcome.message
    state, code = health.watch(outcome.proc, outcome.resolved.exe, seconds=seconds)
    outcome.state, outcome.exit_code = state, code
    outcome.message = health.message(state, code, clone.name,
                                     _hint_for(clone, outcome.resolved))
    return outcome.message


def _finish(clone: Clone, res: Resolved, proc, pid, state, code, message,
            warnings) -> Outcome:
    clone.last_opened = datetime.now(timezone.utc).isoformat(timespec="seconds")
    clone.last_pid = pid
    return Outcome(resolved=res, proc=proc, pid=pid, state=state, exit_code=code,
                   message=message, warnings=warnings)


def _activate_packaged(res: Resolved, clone: Clone, warnings: list[str]) -> int | None:
    """Activa una app de la Store por su AUMID. Devuelve el PID o None."""
    if not res.packaged or not res.package:
        return None
    args = " ".join(build_command(clone, res.exe)[1:])
    pid = msix.activate(res.package.aumid, args)
    if pid:
        warnings.append(
            "Es una app de la Microsoft Store: se activo por su identidad de paquete "
            "para que conserve todas sus capacidades. Ojo: asi Windows arranca la app "
            "y NO hereda las carpetas redirigidas del clon, de modo que el aislamiento "
            "depende solo de los flags de perfil. Si esta app no los admite, usa "
            "Sandboxie o otra cuenta de Windows.")
    return pid


def _hint_for(clone: Clone, res: Resolved) -> str:
    """Pista extra segun la app, para el mensaje de fallo de arranque."""
    strat = clone.strategy
    if res.packaged:
        return ("Es una app de la Microsoft Store: su ejecutable no siempre arranca "
                "fuera de su contenedor. Prueba otra cuenta de Windows.")
    if strat.needs_escalation:
        return strat.warn or ""
    if not strat.extra_args and strat.env_redirect:
        return ("Esta app se aisla por redireccion de carpetas. Si no arranca, puede "
                "estar buscando datos suyos en una ruta fija: prueba el modo Sandboxie.")
    return ""


def launch_as_account(clone: Clone, account: str, password: str) -> int:
    """Lanza el clon bajo otra cuenta de Windows. Devuelve el PID."""
    from . import accounts
    from .i18n import tr
    res = target_mod.resolve(clone.target)
    if not res.exists:
        raise LaunchError(tr("No se encuentra el ejecutable de la app:\n{target}\n\n"
                             "Puede que la app se haya movido o desinstalado. Usa "
                             "'Editar' o 'Reubicar app' para elegir el .exe de nuevo.").format(
                                 target=clone.target))
    if res.changed:
        clone.target = res.exe
    cmd = build_command(clone, res.exe)
    # env=None: la cuenta destino aporta su propio perfil/AppData/registro (ese
    # es el aislamiento). No propagamos os.environ del usuario actual (evita
    # filtrar secretos y rutas de perfil inaccesibles a la otra cuenta). Y, como en
    # `launch`, sin el directorio de DLL del .exe mientras se crea el proceso.
    try:
        with childenv.standard_dll_search():
            pid = accounts.launch_as(account, password, cmd, str(Path(res.exe).parent), None)
    except OSError as exc:
        raise LaunchError(str(exc)) from exc
    clone.last_opened = datetime.now(timezone.utc).isoformat(timespec="seconds")
    clone.last_pid = pid
    return pid


# ------------------------------------------------------------- diagnostico ---
def describe_launch(clone: Clone) -> str:
    res = target_mod.resolve(clone.target)
    warnings: list[str] = []
    cmd = build_command(clone, res.exe)
    env = build_environment(clone, resolved=res, warnings=warnings)
    root = str(clone.profile_dir)
    lines = [f"Estrategia: {clone.strategy.name}"]
    if res.changed:
        lines += ["", f"Ejecutable elegido:  {res.original}",
                  f"Ejecutable real:     {res.exe}",
                  f"  ({res.reason})"]
    if res.packaged and res.package:
        lines += ["", f"App de la Store. AUMID: {res.package.aumid}"]
    lines += ["", "Comando:", "  " + subprocess.list2cmdline(cmd), ""]

    redir = [k for k in ("APPDATA", "LOCALAPPDATA", "TEMP", "USERPROFILE")
             if root in env.get(k, "")]
    if redir:
        lines.append("Entorno redirigido:")
        for k in redir:
            lines.append(f"  {k} = {env[k]}")
    for var, _t in clone.strategy.extra_env:
        if var in env:
            lines.append(f"  {var} = {env[var]}")
    if "WEBVIEW2_USER_DATA_FOLDER" in env and root in env["WEBVIEW2_USER_DATA_FOLDER"]:
        lines.append(f"  WEBVIEW2_USER_DATA_FOLDER = {env['WEBVIEW2_USER_DATA_FOLDER']}")

    # Las variables propias del usuario ya no quedan invisibles aqui.
    extra = {k: v for k, v in (getattr(clone, "extra_env", {}) or {}).items() if k}
    if extra:
        lines += ["", "Variables tuyas:"]
        for k, v in extra.items():
            lines.append(f"  {k} = {v}")
    if warnings:
        lines += ["", "Avisos:"]
        lines += [f"  - {w}" for w in warnings]
    return "\n".join(lines)


def launch_command_text(clone: Clone) -> str:
    """Comando de lanzamiento legible (para copiar al portapapeles)."""
    res = target_mod.resolve(clone.target)
    return subprocess.list2cmdline(build_command(clone, res.exe))
