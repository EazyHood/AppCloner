"""Estrategias de aislamiento por aplicacion (basadas en investigacion verificada).

Regla clave aprendida: las apps Chromium/Electron (navegadores, Discord, Slack,
WhatsApp, Signal, Teams...) resuelven su carpeta de perfil llamando a la API de
Windows SHGetKnownFolderPath, NO leyendo %APPDATA%/%LOCALAPPDATA%. Por eso a esas
apps hay que pasarles el flag oficial `--user-data-dir`, no basta redirigir el
entorno. Para apps nativas que si leen las variables de entorno, la redireccion
de entorno es el mejor metodo sin permisos de administrador.

Cada estrategia declara:
- `extra_args`: argumentos de linea de comando ({DIR} -> carpeta de perfil del clon).
- `env_redirect`: variables de entorno estandar a redirigir a carpetas del clon.
- `extra_env`: variables especificas de la app (p. ej. DISCORD_USER_DATA_DIR).
- `reliability`: que tan fiable es el aislamiento ('alta' | 'media' | 'baja').
- `needs_escalation`: True si la app fuerza una sola instancia a nivel de sistema
  y el aislamiento concurrente real requiere una cuenta de Windows aparte o un
  sandbox (Sandboxie/Windows Sandbox). Se avisa claramente al usuario.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


@dataclass(frozen=True)
class Strategy:
    key: str
    name: str
    matches: tuple[str, ...]
    extra_args: tuple[str, ...] = ()
    env_redirect: tuple[str, ...] = ()
    extra_env: tuple[tuple[str, str], ...] = ()   # (VAR, plantilla con {DIR})
    single_instance: bool = False
    needs_escalation: bool = False
    reliability: str = "alta"                      # alta | media | baja
    warn: str = ""
    note: str = ""


# A que subcarpeta del perfil apunta cada variable estandar.
ENV_SUBDIR = {
    "APPDATA": ("AppData", "Roaming"),
    "LOCALAPPDATA": ("AppData", "Local"),
    "TEMP": ("Temp",),
    "TMP": ("Temp",),
}

_CORE_ENV = ("APPDATA", "LOCALAPPDATA", "TEMP", "TMP")


# --------------------------------------------------------------- navegadores
CHROMIUM = Strategy(
    key="chromium",
    name="Navegador Chromium",
    matches=("chrome", "msedge", "brave", "vivaldi", "chromium", "thorium"),
    extra_args=("--user-data-dir={DIR}", "--no-first-run", "--no-default-browser-check"),
    reliability="alta",
    note="Cada --user-data-dir es una sesion totalmente separada e independiente. Metodo oficial y fiable.",
)

OPERA = Strategy(
    key="opera",
    name="Opera / Opera GX",
    matches=("opera", "operagx", "opera_gx"),
    extra_args=("--user-data-dir={DIR}",),
    reliability="media",
    warn="Apunta el clon a opera.exe (no a launcher.exe) o el flag puede perderse.",
    note="Opera es Chromium: --user-data-dir aisla la sesion.",
)

FIREFOX = Strategy(
    key="firefox",
    name="Mozilla Firefox",
    matches=("firefox", "waterfox", "librewolf"),
    extra_args=("-no-remote", "-profile", "{DIR}"),
    reliability="alta",
    note="-no-remote fuerza una instancia nueva; -profile fija una carpeta de perfil propia por clon.",
)


# ----------------------------------------------------------- mensajeria/Electron
DISCORD = Strategy(
    key="discord",
    name="Discord",
    matches=("discord", "discordptb", "discordcanary"),
    extra_args=("--multi-instance", "--user-data-dir={DIR}"),
    extra_env=(("DISCORD_USER_DATA_DIR", "{DIR}"),),
    single_instance=True,
    reliability="alta",
    note="--multi-instance vence el bloqueo de instancia unica y --user-data-dir aisla la cuenta. Apunta al Discord.exe con version, no a Update.exe.",
)

SIGNAL = Strategy(
    key="signal",
    name="Signal",
    matches=("signal",),
    extra_args=("--user-data-dir={DIR}",),
    single_instance=True,
    reliability="alta",
    note="El bloqueo de instancia unica va ligado a la carpeta de datos: cada --user-data-dir permite otra cuenta en paralelo.",
)

SLACK = Strategy(
    key="slack",
    name="Slack",
    matches=("slack",),
    extra_args=("--user-data-dir={DIR}",),
    reliability="media",
    warn="Funciona con Slack instalado (no la version de la Microsoft Store).",
    note="Electron: --user-data-dir aisla la sesion. Slack tambien admite varios espacios dentro de un perfil.",
)

TEAMS_CLASSIC = Strategy(
    key="teams",
    name="Microsoft Teams (clasico)",
    matches=("teams",),
    extra_args=("--user-data-dir={DIR}",),
    reliability="media",
    note="Teams clasico (Electron) admite --user-data-dir. El Teams nuevo (ms-teams.exe) no.",
)

TEAMS_NEW = Strategy(
    key="teams_new",
    name="Microsoft Teams (nuevo)",
    matches=("ms-teams",),
    env_redirect=_CORE_ENV,
    single_instance=True,
    needs_escalation=True,
    reliability="baja",
    warn="El Teams nuevo es una app empaquetada (MSIX) de instancia unica: para dos sesiones simultaneas necesitas una cuenta de Windows aparte. Usa el cambio de cuenta dentro de la propia app si te vale.",
    note="No admite --user-data-dir de forma fiable.",
)

WHATSAPP = Strategy(
    key="whatsapp",
    name="WhatsApp Desktop",
    matches=("whatsapp",),
    extra_args=("--user-data-dir={DIR}",),
    extra_env=(("WHATSAPP_USER_DATA_DIR", "{DIR}"),),
    single_instance=True,
    reliability="baja",
    warn="Hay dos versiones de WhatsApp. La clasica (Electron) se aisla bien; la de la Microsoft Store no admite este metodo y necesitaria una cuenta de Windows aparte.",
    note="Se intenta --user-data-dir y variable propia (mejor esfuerzo).",
)

TELEGRAM = Strategy(
    key="telegram",
    name="Telegram Desktop",
    matches=("telegram",),
    extra_args=("-workdir", "{DIR}"),
    reliability="alta",
    note="-workdir aisla los datos (tdata) de cada cuenta. Telegram admite varias instancias con carpetas distintas.",
)

CLAUDE = Strategy(
    key="claude",
    name="Claude Desktop",
    matches=("claude",),
    extra_args=("--user-data-dir={DIR}",),
    reliability="alta",
    note="Claude es Electron: --user-data-dir abre una sesion aislada. Funciona tambien con la version de la Microsoft Store (se lanza su .exe real). Elige Claude en 'Anadir desde apps instaladas'.",
)


# ----------------------------------------------------- instancia unica dura
SPOTIFY = Strategy(
    key="spotify",
    name="Spotify",
    matches=("spotify",),
    env_redirect=_CORE_ENV,
    single_instance=True,
    needs_escalation=True,
    reliability="baja",
    warn="Spotify solo permite una instancia por sesion de Windows. El aislamiento de datos funciona, pero para dos cuentas a la vez necesitas una cuenta de Windows aparte o Sandboxie.",
    note="Guarda la sesion en %APPDATA%\\Spotify; se redirige el entorno (mejor esfuerzo).",
)

STEAM = Strategy(
    key="steam",
    name="Steam",
    matches=("steam",),
    single_instance=True,
    needs_escalation=True,
    reliability="baja",
    warn="Steam usa un bloqueo global: no se puede clonar solo con carpetas. Para dos cuentas a la vez necesitas Sandboxie o una cuenta de Windows aparte. Solo una cuenta puede estar activa por cliente.",
    note="Sin flag de perfil soportado.",
)

EPIC = Strategy(
    key="epic",
    name="Epic Games Launcher",
    matches=("epicgameslauncher",),
    single_instance=True,
    needs_escalation=True,
    reliability="baja",
    warn="Epic fuerza una sola instancia y no tiene flag de perfil: para dos cuentas a la vez necesitas Sandboxie o una cuenta de Windows aparte.",
    note="Sin metodo por carpeta soportado.",
)


# ------------------------------------------------------------------- fallbacks
ELECTRON_GENERIC = Strategy(
    key="electron",
    name="App de Electron",
    matches=(),
    extra_args=("--user-data-dir={DIR}",),
    reliability="media",
    note="Detectada como Electron: se pasa --user-data-dir para un perfil aislado. Si sigue abriendo una sola ventana, la app puede requerir un flag propio de multi-instancia.",
)

GENERIC = Strategy(
    key="generic",
    name="Generico",
    matches=(),
    env_redirect=_CORE_ENV,
    reliability="media",
    note="Redirige AppData/LocalAppData/Temp a carpetas propias del clon. Funciona con apps que respetan esas variables; si la app usa rutas fijas o el registro (HKCU), puede no aislarse.",
)


NAMED: tuple[Strategy, ...] = (
    CHROMIUM, OPERA, FIREFOX,
    DISCORD, SIGNAL, SLACK, TEAMS_CLASSIC, TEAMS_NEW, WHATSAPP, TELEGRAM, CLAUDE,
    SPOTIFY, STEAM, EPIC,
)
ALL_STRATEGIES: tuple[Strategy, ...] = NAMED + (ELECTRON_GENERIC, GENERIC)


def _basename(target: str) -> str:
    name = os.path.basename(target).lower()
    if name.endswith(".exe"):
        name = name[:-4]
    return name


# Archivos que delatan un runtime Chromium/Electron junto al ejecutable. Cuantos
# mas se reconozcan, menos apps de Electron caen en la estrategia generica (que
# redirige el entorno y NO aisla a un Chromium, porque este resuelve su carpeta de
# perfil con SHGetKnownFolderPath y se salta las variables).
_ELECTRON_MARKERS = (
    ("resources", "app.asar"),
    ("resources", "electron.asar"),
    ("resources", "default_app.asar"),
    ("chrome_100_percent.pak",),
    ("chrome_200_percent.pak",),
    ("resources.pak",),
    ("icudtl.dat",),
    ("v8_context_snapshot.bin",),
    ("snapshot_blob.bin",),
    ("libEGL.dll",),
    ("vk_swiftshader.dll",),
)


def _is_electron(target: str) -> bool:
    """Heuristica: la carpeta del exe contiene marcadores de un runtime Electron."""
    try:
        folder = Path(target).parent
        if not folder.exists():
            return False
        for parts in _ELECTRON_MARKERS:
            if (folder.joinpath(*parts)).exists():
                return True
    except OSError:
        pass
    return False


def squirrel_real_exe(target: str) -> str | None:
    """Ejecutable versionado real de una app Squirrel, o None.

    Se conserva aqui por compatibilidad; la implementacion (que cubre tanto el
    `Update.exe` como el stub del mismo nombre que la app) vive en `target.py`,
    donde se centralizo toda la resolucion de destinos.
    """
    from . import target as target_mod
    return target_mod.squirrel_real_exe(target)


@lru_cache(maxsize=512)
def resolve(target: str) -> Strategy:
    """Elige la estrategia para un ejecutable dado.

    Resuelve antes stubs y actualizadores de Squirrel: sin eso, un Electron cuyo
    stub no delata su naturaleza caia en GENERIC y el clon compartia sesion con la
    app original sin avisar de nada.

    Se cachea porque `Clone.strategy` es una propiedad que la interfaz consulta al
    dibujar cada tarjeta, y aqui se toca el disco.
    """
    if not target:
        return GENERIC
    from . import target as target_mod
    real = target_mod.squirrel_real_exe(target)
    if not real and not Path(target).exists():
        real = target_mod.repair_missing(target)
    if real:
        target = real
    base = _basename(target)
    for strat in NAMED:
        if base in strat.matches:
            return strat
    # recetas aportadas por la comunidad (data/recipes.json)
    try:
        from . import recipes
        for strat in recipes.user_strategies():
            if base in strat.matches:
                return strat
    except Exception:
        pass
    if _is_electron(target):
        return ELECTRON_GENERIC
    return GENERIC


def forget_cached() -> None:
    """Olvida las estrategias cacheadas (tras editar recetas o reubicar una app)."""
    resolve.cache_clear()


def strategy_by_key(key: str) -> Strategy:
    for strat in ALL_STRATEGIES:
        if strat.key == key:
            return strat
    return GENERIC
