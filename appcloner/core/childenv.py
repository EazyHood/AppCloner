"""Entorno limpio para los procesos que lanza AppCloner.

El .exe de AppCloner es un *onefile* de PyInstaller. Antes de que corra una sola
linea de la app, el arranque de PyInstaller deja en ESTE proceso cosas que son
solo suyas, y todo hijo las hereda. Medido con el .exe que compila la CI, con un
clon cuya app es una sonda que apunta lo que recibe:

- `_PYI_ARCHIVE_FILE`, `_PYI_APPLICATION_HOME_DIR` y `_PYI_PARENT_PROCESS_LEVEL`
  (y `_PYI_SPLASH_IPC` en los .exe con pantalla de inicio): las variables privadas
  con las que el arranque de PyInstaller habla con sus propios subprocesos
  (documentacion de PyInstaller, advanced-topics, «Private environment variables»).
- `TCL_LIBRARY` y `TK_LIBRARY`: el runtime hook de Tk (`pyi_rth__tkinter`) las
  apunta a `_tcl_data` y `_tk_data` dentro de la carpeta temporal del .exe
  (`sys._MEIPASS`, la `_MEI...` de %TEMP%), pisando el valor que trajera la persona.
- El directorio de DLL: el arranque llama a `SetDllDirectoryW(sys._MEIPASS)` y los
  hijos lo heredan (common-issues-and-pitfalls, «Launching External Programs from
  the Frozen Application»). En la sonda, cargar por nombre tcl86t.dll, tk86t.dll,
  libcrypto-3.dll o libssl-3.dll las sacaba de la carpeta temporal de AppCloner.

Esa carpeta desaparece al cerrar AppCloner. Desde entonces, Tcl y Tk fallaban en
el clon con «Can't find a usable init.tcl» (medido con el Python del sistema), y
las variables seguian pasando a todo lo que el clon abriera. Si lo que se abre
desde el clon es el mismo AppCloner.exe, con las `_PYI_*` heredadas PyInstaller lo
toma por un subproceso de la instancia que ya se cerro y busca su carpeta borrada
(desde PyInstaller 6.10, segun su CHANGES).

Reglas de este modulo:

1. Las `_PYI_*` no salen nunca: son del arranque de PyInstaller, y nada de lo que
   lanza AppCloner es un subproceso suyo.
2. Nada que apunte dentro de `sys._MEIPASS` sale hacia un hijo, sea una ruta
   suelta o una entrada de una lista como PATH: esa carpeta es de AppCloner y se
   borra al cerrarlo. Tampoco sale un TCL_LIBRARY o TK_LIBRARY que sea el
   `_tcl_data`/`_tk_data` de cualquier carpeta `_MEI...`: lo pone el hook de Tk de
   PyInstaller (de este .exe o de otro que lanzo a AppCloner), nunca la persona.
   Si la persona traia los suyos, el hijo recibe los suyos (los apunta antes
   `packaging/pyi_rth_appcloner_env.py`). Lo demas no es de AppCloner y no se toca.
3. Mientras se CREA el proceso, el directorio de DLL vuelve al orden de Windows
   (`standard_dll_search`); despues se restaura, porque la app si lo usa.
4. Para volver a abrir el propio AppCloner.exe se pide una instancia nueva con
   `PYINSTALLER_RESET_ENVIRONMENT=1`, que es la via oficial.

Por donde pasa cada lanzamiento:

- `Popen` con `env=environment()` dentro de `standard_dll_search()`: los clones,
  el ayudante de actualizacion y las notificaciones.
- `shell_open` y `open_url`, para lo que va por ShellExecute (`os.startfile`,
  `webbrowser.open`), que no acepta un entorno: si el navegador o el Explorador no
  estaban abiertos, el proceso nuevo seria hijo de AppCloner. Limpian el entorno
  de la propia app solo mientras dura la llamada, la alternativa que da la
  documentacion de PyInstaller cuando no se puede pasar `env`.
- Las herramientas que AppCloner lanza y ESPERA (schtasks, cipher, taskkill,
  mklink, las consultas de PowerShell) terminan antes que la app: lo que hereden no
  sobrevive a la carpeta del .exe. Las que reciben datos por el entorno (iconos,
  accesos directos) lo construyen igualmente con `environment()`.
"""
from __future__ import annotations

import os
import re
import sys
import threading
from collections.abc import Mapping
from contextlib import contextmanager

PYI_PRIVATE_PREFIX = "_PYI_"
RESET_VAR = "PYINSTALLER_RESET_ENVIRONMENT"
TK_VARS = ("TCL_LIBRARY", "TK_LIBRARY")
# Lo escribe `packaging/pyi_rth_appcloner_env.py`, el runtime hook propio, antes de
# que corra el de Tk: {"TCL_LIBRARY": valor o None, "TK_LIBRARY": valor o None}.
ORIGINALS_ATTR = "_appcloner_original_env"

# Las carpetas que el hook de Tk de PyInstaller pone en TCL_LIBRARY/TK_LIBRARY
# (TCL_ROOTNAME/TK_ROOTNAME en PyInstaller 6; «tcl» y «tk» en versiones anteriores),
# dentro de la carpeta temporal `_MEI<hex>` de un .exe onefile.
_PYI_TK_LEAVES = ("_tcl_data", "_tk_data", "tcl", "tk")
_MEI_DIR = re.compile(r"_MEI[0-9a-f]+", re.IGNORECASE)

_AUTO = object()
_LOCK = threading.RLock()
_K32 = None


# ---------------------------------------------------------------- entorno ---
def bundle_dir() -> str | None:
    """Carpeta temporal del .exe (`sys._MEIPASS`), o None si se corre desde fuente."""
    if not getattr(sys, "frozen", False):
        return None
    return getattr(sys, "_MEIPASS", None) or None


def _originals() -> dict:
    saved = getattr(sys, ORIGINALS_ATTR, None)
    return saved if isinstance(saved, dict) else {}


def _norm(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def _roots(root: str) -> tuple[str, ...]:
    """La carpeta del .exe normalizada, tal cual y resuelta (8.3, enlaces)."""
    out = {_norm(root)}
    try:
        out.add(_norm(os.path.realpath(root)))
    except (OSError, ValueError):
        pass
    return tuple(out)


def _inside(entry: str, roots: tuple[str, ...]) -> bool:
    """True si `entry` es una ruta absoluta dentro de alguna de `roots`.

    Solo compara texto: nada de `realpath` sobre valores ajenos, que con una ruta
    de red caida en el PATH podria quedarse esperando segundos.
    """
    entry = entry.strip().strip('"')
    if not entry or not os.path.isabs(entry):
        return False
    p = _norm(entry)
    return any(p == r or p.startswith(r.rstrip(os.sep) + os.sep) for r in roots)


def _without_bundle(value: str, roots: tuple[str, ...]) -> str | None:
    """`value` sin las rutas que caen dentro de la carpeta del .exe.

    Sirve para una ruta suelta y para listas separadas por ';' (PATH y parecidas).
    Si no habia nada que quitar devuelve `value` tal cual; None si no queda nada.
    """
    parts = value.split(os.pathsep)
    keep = [p for p in parts if not _inside(p, roots)]
    if len(keep) == len(parts):
        return value
    if not any(p.strip() for p in keep):
        return None
    return os.pathsep.join(keep)


def _is_pyinstaller_tk_dir(value: str) -> bool:
    """True si `value` es el `_tcl_data`/`_tk_data` (o `tcl`/`tk`, los nombres de
    versiones anteriores de PyInstaller) de una carpeta `_MEI...`."""
    p = os.path.normpath(value.strip().strip('"'))
    parent, leaf = os.path.split(p)
    return (leaf.lower() in _PYI_TK_LEAVES
            and _MEI_DIR.fullmatch(os.path.basename(parent)) is not None)


def _user_value(value: str | None, roots: tuple[str, ...]) -> str | None:
    """El valor apuntado por el hook propio, si de verdad es de la persona."""
    if value is None or _is_pyinstaller_tk_dir(value):
        return None             # lo dejo otro .exe al lanzar a AppCloner: no es suyo
    if roots and _without_bundle(value, roots) != value:
        return None             # un hook propio que corriera despues del de Tk
    return value


def environment(base: Mapping[str, str] | None = None, *, bundle=_AUTO,
                originals=_AUTO) -> dict[str, str]:
    """Copia del entorno para un proceso hijo, sin lo que puso PyInstaller.

    `base` es el entorno de partida (por defecto `os.environ`), `bundle` la carpeta
    temporal del .exe (por defecto `sys._MEIPASS` si la app esta empaquetada) y
    `originals` lo que la persona traia antes de que PyInstaller lo pisara (por
    defecto, lo que apunto el runtime hook propio). Existen para probarlo con un
    entorno falso; quien lanza procesos no los pasa.
    """
    if base is None:
        # Con el cerrojo: `clean_process_environment` puede estar quitando claves de
        # os.environ desde otro hilo, y copiarlo a medias daria KeyError.
        with _LOCK:
            base = dict(os.environ)
    env = dict(base)
    root = bundle_dir() if bundle is _AUTO else bundle
    roots = _roots(root) if root else ()
    saved = _originals() if originals is _AUTO else dict(originals or {})

    for key in list(env):
        if key.upper().startswith(PYI_PRIVATE_PREFIX):
            del env[key]

    for key in list(env):
        value = env[key]
        if key.upper() in TK_VARS and _is_pyinstaller_tk_dir(value):
            clean = None                      # del hook de Tk de PyInstaller
        elif roots:
            clean = _without_bundle(value, roots)
        else:
            continue
        if clean == value:
            continue                          # no es de AppCloner: no se toca
        original = _user_value(saved.get(key.upper()), roots)
        if original is not None:
            env[key] = original               # el de la persona, que el hook de Tk piso
        elif clean is None:
            del env[key]
        else:
            env[key] = clean
    return env


def restart_environment(base: Mapping[str, str] | None = None, *, bundle=_AUTO,
                        originals=_AUTO) -> dict[str, str]:
    """`environment()` para volver a abrir el propio AppCloner.exe.

    Un proceso con el mismo ejecutable que su padre y las `_PYI_*` heredadas se
    toma por un subproceso de trabajo que reutiliza la carpeta temporal del padre.
    Al reiniciar, esa carpeta se borra con el proceso que se cierra, asi que hay
    que pedir una instancia nueva. La documentacion da esta variable como la via
    oficial (common-issues-and-pitfalls, «Using sys.executable to spawn
    subprocesses that outlive the application process / Implementing application
    restart»; CHANGES, 6.10.0).
    """
    env = environment(base, bundle=bundle, originals=originals)
    env[RESET_VAR] = "1"
    return env


# ------------------------------------------------------------ directorio DLL ---
def _kernel32():
    global _K32
    if _K32 is None:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetDllDirectoryW.argtypes = [wintypes.DWORD, wintypes.LPWSTR]
        k32.GetDllDirectoryW.restype = wintypes.DWORD
        k32.SetDllDirectoryW.argtypes = [wintypes.LPCWSTR]
        k32.SetDllDirectoryW.restype = wintypes.BOOL
        _K32 = k32
    return _K32


def dll_directory() -> str:
    """Lo que este proceso tiene puesto con `SetDllDirectoryW` ('' si nada)."""
    if sys.platform != "win32":
        return ""
    import ctypes
    buf = ctypes.create_unicode_buffer(32768)
    n = _kernel32().GetDllDirectoryW(len(buf), buf)
    return buf.value if 0 < n < len(buf) else ""


@contextmanager
def standard_dll_search():
    """Crea los procesos del bloque con el orden de busqueda de DLL de Windows.

    El directorio que pone el arranque de PyInstaller se quita mientras dura el
    bloque y se vuelve a poner al salir: la propia app lo sigue necesitando. El
    cerrojo impide que dos lanzamientos a la vez se pisen la restauracion. Dentro
    va solo la CREACION del proceso (`Popen`), nunca la espera: mientras dura, los
    demas lanzamientos esperan su turno.
    """
    if sys.platform != "win32":
        yield
        return
    with _LOCK:
        previous = dll_directory()
        if previous:
            _kernel32().SetDllDirectoryW(None)
        try:
            yield
        finally:
            if previous:
                _kernel32().SetDllDirectoryW(previous)


# -------------------------------------------------------------- ShellExecute ---
@contextmanager
def clean_process_environment():
    """El entorno de ESTE proceso, limpio, solo mientras dura el bloque.

    Para lo que no acepta `env` (`os.startfile`, `webbrowser.open`): el proceso
    que cree ShellExecute hereda lo que tenga la app en ese momento. Al salir se
    deja todo como estaba. Para AppCloner no cambia nada: Tcl ya leyo TCL_LIBRARY
    al arrancar y nadie mas lee estas variables. El mismo cerrojo que el directorio
    de DLL evita que dos llamadas se pisen la restauracion.
    """
    with _LOCK:
        before = dict(os.environ)
        clean = environment(before)
        try:
            for key in before:
                if key not in clean:
                    del os.environ[key]
            for key, value in clean.items():
                if before.get(key) != value:
                    os.environ[key] = value
            with standard_dll_search():
                yield
        finally:
            for key in list(os.environ):
                if key not in before:
                    del os.environ[key]
            for key, value in before.items():
                if os.environ.get(key) != value:
                    os.environ[key] = value


def shell_open(target: str) -> None:
    """`os.startfile(target)` sin pasarle al proceso que se cree nada del .exe."""
    with clean_process_environment():
        os.startfile(target)  # type: ignore[attr-defined]


def open_url(url: str) -> bool:
    """`webbrowser.open(url)`; si el navegador estaba cerrado, arranca limpio.

    Lo normal en Windows es que `webbrowser` use `os.startfile` (ShellExecute), y
    eso va dentro de `clean_process_environment`. Si la persona definio BROWSER,
    `webbrowser` lanza ese comando y ESPERA a que termine: aqui se lanza el mismo
    comando sin esperar, para no retener el cerrojo ni dejar la app con el entorno
    limpio mientras el navegador siga abierto.
    """
    import subprocess
    import webbrowser
    browser = webbrowser.get()
    if isinstance(browser, webbrowser.GenericBrowser):
        cmd = [browser.name] + [arg.replace("%s", url) for arg in browser.args]
        with standard_dll_search():
            subprocess.Popen(cmd, env=environment(), close_fds=True)
        return True
    with clean_process_environment():
        return browser.open(url)


# ------------------------------------------------------------- autoprueba ---
def selfcheck() -> str:
    """'' si lo que hereda un hijo de ESTE proceso esta limpio; si no, que falla.

    La usa `--selftest`, que la CI ejecuta con el .exe recien compilado: solo el
    ejecutable empaquetado tiene `_MEIPASS`, las `_PYI_*` y el directorio de DLL
    que hay que limpiar, asi que es ahi donde esto prueba algo. Para no repetir la
    logica de `environment()`, la carpeta del .exe se busca por su NOMBRE dentro
    de cada valor.
    """
    root = bundle_dir()
    names = ({os.path.basename(os.path.normpath(r)).lower() for r in (root, os.path.realpath(root))}
             if root else set())

    def from_bundle(value: str | None) -> bool:
        return bool(value) and any(n in value.lower() for n in names)

    def dirty(child_env: Mapping[str, str]) -> str:
        private = sorted(k for k in child_env if k.upper().startswith(PYI_PRIVATE_PREFIX))
        if private:
            return "variables privadas de PyInstaller: " + ", ".join(private)
        leaks = sorted(k for k, v in child_env.items() if from_bundle(v))
        if leaks:
            return "variables que apuntan a la carpeta temporal del .exe: " + ", ".join(leaks)
        return ""

    env = environment()
    problem = dirty(env)
    if problem:
        return "en el entorno de los hijos, " + problem

    # Lo que va por ShellExecute: el entorno de la propia app, limpio solo durante
    # el bloque y con el directorio de DLL de Windows.
    dll_before = dll_directory()
    outside = dict(os.environ)
    with clean_process_environment():
        inside, inside_dll = dict(os.environ), dll_directory()
    problem = dirty(inside)
    if problem:
        return "en lo que heredaria ShellExecute, " + problem
    if inside_dll:
        return f"ShellExecute heredaria el directorio de DLL: {inside_dll}"
    if dict(os.environ) != outside:
        return "el entorno de la app no quedo como estaba tras abrir algo por ShellExecute"
    if dll_directory() != dll_before:
        return f"no se restauro el directorio de DLL tras ShellExecute ({dll_before!r})"

    if root:
        saved = getattr(sys, ORIGINALS_ATTR, None)
        if not isinstance(saved, dict):
            return ("el .exe se compilo sin el runtime hook propio "
                    "(--runtime-hook packaging/pyi_rth_appcloner_env.py)")
        # Si el hook propio corriera DESPUES del de Tk, habria apuntado la ruta del .exe.
        late = sorted(k for k, v in saved.items() if from_bundle(v))
        if late:
            return "el runtime hook propio corrio despues del de Tk: " + ", ".join(late)
        lost = sorted(k for k, v in saved.items()
                      if _user_value(v, _roots(root)) is not None and env.get(k) != v)
        if lost:
            return "el valor de la persona no llega a los hijos: " + ", ".join(lost)

    if restart_environment().get(RESET_VAR) != "1":
        return "el reinicio no pide una instancia nueva de PyInstaller"

    with standard_dll_search():
        during = dll_directory()
    after = dll_directory()
    if during:
        return f"el directorio de DLL sigue puesto al crear el hijo: {during}"
    if after != dll_before:
        return f"no se restauro el directorio de DLL ({dll_before!r} -> {after!r})"
    return ""
