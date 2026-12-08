"""Punto de entrada.

  python -m appcloner                 -> abre el gestor (interfaz grafica)
  python -m appcloner --launch ID     -> lanza directamente ese clon (accesos directos)
  python -m appcloner --profile PID   -> lanza un perfil de arranque (grupo de clones)
  python -m appcloner --clone RUTA    -> abre el gestor y precarga Nuevo clon con esa app
  python -m appcloner --list          -> lista los clones
  python -m appcloner --help          -> ayuda (antes esto abria la ventana)
"""
from __future__ import annotations

import sys


def _err(msg: str) -> None:
    """Muestra un error de forma segura aunque no haya consola.

    El .exe se compila con --windowed (sin consola) y los .lnk usan pythonw, asi
    que sys.stderr es None: escribir en el sin comprobar lanza AttributeError y
    PyInstaller mostraria un traceback cripticо en vez del mensaje real.
    """
    try:
        if sys.stderr is not None:
            sys.stderr.write(msg + "\n")
            return
    except Exception:
        pass
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, msg, "AppCloner", 0x10)
        except Exception:
            pass


def _launch(clone_id: str) -> int:
    from .core import security
    from .core.launcher import LaunchError, launch
    from .core.model import CloneStore
    store = CloneStore()
    clone = store.get(clone_id)
    if clone is None:
        _err(f"No existe el clon con id {clone_id}")
        return 2
    if getattr(clone, "launch_mode", "normal") == "account":
        _err("Este clon requiere una cuenta de Windows y contrasena; abrelo desde el gestor.")
        return 3
    # Un clon bloqueado con PIN no debe abrirse sin verificarlo: por la ruta CLI
    # (acceso directo, tarea programada, menu contextual) no hay dialogo donde
    # pedirlo, asi que se exige abrirlo desde el gestor.
    if getattr(clone, "locked", False) and security.has_pin():
        _err("Este clon esta protegido con PIN; abrelo desde el gestor de AppCloner.")
        return 4
    try:
        # Aqui SI se espera a ver si arranca: por esta via (acceso directo, tarea
        # programada, menu contextual) no hay ventana donde avisar despues, y un
        # doble clic que no hacia absolutamente nada era el peor de los casos.
        outcome = launch(clone, watch_seconds=4.0)
    except LaunchError as exc:
        _err(str(exc))
        return 1
    store.update(clone)
    if outcome.message:
        _err(outcome.message)
        return 5
    return 0


def _launch_profile(profile_id: str) -> int:
    from .core import security
    from .core.launcher import LaunchError, launch
    from .core.model import CloneStore
    from .core.profiles import ProfileStore
    store = CloneStore()
    prof = ProfileStore().get(profile_id)
    if prof is None:
        _err(f"No existe el perfil {profile_id}")
        return 2
    has_pin = security.has_pin()
    for cid in prof.clone_ids:
        c = store.get(cid)
        if not c or getattr(c, "launch_mode", "normal") == "account":
            continue
        if getattr(c, "locked", False) and has_pin:
            continue   # clon protegido con PIN: se omite en el arranque por CLI
        try:
            launch(c)
            store.update(c)
        except LaunchError:
            pass
    return 0


def _list() -> int:
    from .core.model import CloneStore
    for c in CloneStore().clones:
        state = "" if c.exists else "  (ejecutable no encontrado)"
        print(f"{c.id}  {c.name}  ->  {c.target}  [{c.strategy.name}]{state}")
    return 0


def _update(apply_now: bool) -> int:
    """Comprueba, descarga y verifica la version nueva desde la consola.

    Con `apply_now` deja el ayudante lanzado: sustituira el .exe en cuanto este
    proceso termine (no antes; ver `core/selfupdate`).
    """
    from .core import selfupdate, updates
    # Si ya hay una version descargada y verificada esperando, `--now` la instala
    # sin volver a preguntarle a GitHub: puede no haber red, y lo que esta en
    # disco ya paso su comprobacion de hash.
    listo = selfupdate.pending()
    if listo and apply_now:
        if not selfupdate.launch_helper(relaunch=False):
            _err("No se pudo lanzar el instalador de la actualizacion.")
            return 4
        _err(f"Instalando la version {listo['version']}…")
        return 0
    info = updates.check_latest()
    if not info:
        _err("No se pudo comprobar si hay una version nueva.")
        return 1
    if not info.get("newer"):
        _err(f"Ya tienes la ultima version ({info['current']}).")
        return 0
    can, why = selfupdate.can_self_update()
    if not can:
        _err(f"Hay una version nueva ({info['version']}), pero no se puede instalar "
             f"sola aqui:\n{why}\n\n{info['url']}")
        return 2
    mark = selfupdate.pending()
    if not mark:
        try:
            mark = selfupdate.stage(info)
        except Exception as exc:  # noqa: BLE001
            _err(f"No se pudo preparar la actualizacion: {exc}")
            return 3
    if not apply_now:
        _err(f"Version {mark['version']} descargada y verificada. Se instalara al "
             f"cerrar AppCloner.")
        return 0
    if not selfupdate.launch_helper(relaunch=False):
        _err("No se pudo lanzar el instalador de la actualizacion.")
        return 4
    _err(f"Instalando la version {mark['version']}…")
    return 0


def _selftest() -> int:
    """Smoke test del .exe empaquetado, que corre la CI. Sale 0 si todo va bien.

    Importa la app (1 si falla) y comprueba que lo que AppCloner lanza no hereda el
    entorno de PyInstaller (2 si falla; ver core/childenv). Nunca abre un cuadro de
    dialogo: en la CI un MessageBox modal dejaria el paso colgado hasta el tiempo
    maximo. El motivo va a stderr, que en el .exe sin consola no existe, y al
    fichero de `APPCLONER_SELFTEST_REPORT` si se define: la CI lo muestra al fallar.
    """
    import os

    def falla(msg: str, code: int) -> int:
        if sys.stderr is not None:
            sys.stderr.write(f"Selftest fallo: {msg}\n")
        report = os.environ.get("APPCLONER_SELFTEST_REPORT")
        if report:
            try:
                with open(report, "w", encoding="utf-8") as f:
                    f.write(f"Selftest fallo (codigo {code}): {msg}\n")
            except OSError:
                pass
        return code

    try:
        from .ui import app  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        return falla(f"{type(exc).__name__}: {exc}", 1)
    # Solo el .exe tiene _MEIPASS, las _PYI_* y el directorio de DLL que limpiar:
    # es ahi, con el .exe recien compilado, donde esta comprobacion prueba algo.
    try:
        from .core import childenv
        problem = childenv.selfcheck()
    except Exception as exc:  # noqa: BLE001
        problem = f"{type(exc).__name__}: {exc}"
    return falla(problem, 2) if problem else 0


_USAGE = """AppCloner {version} - clona apps de Windows con sesiones independientes.

  appcloner                     abre el gestor (interfaz grafica)
  appcloner --launch ID         lanza ese clon (lo usan los accesos directos)
  appcloner --profile ID        lanza un perfil de arranque (grupo de clones)
  appcloner --clone RUTA        abre el gestor con Nuevo clon precargado
  appcloner --list              lista los clones y su metodo de aislamiento
  appcloner --update            busca, descarga y verifica la version nueva
  appcloner --update --now      y la instala al terminar este proceso
  appcloner --version           muestra la version
  appcloner --help              muestra esta ayuda
"""


def _usage() -> int:
    from . import __version__
    # Por _err y no por print: con el .exe --windowed no hay consola donde escribir,
    # y pedir ayuda no puede acabar abriendo la ventana del gestor por sorpresa.
    _err(_USAGE.format(version=__version__))
    return 0


def main() -> int:
    argv = sys.argv[1:]
    if argv and argv[0] in ("--help", "-h", "/?"):
        return _usage()
    if argv and argv[0] in ("--version", "-V"):
        from . import __version__
        _err(f"AppCloner {__version__}")
        return 0
    if argv and argv[0] == "--selftest":
        return _selftest()
    if argv and argv[0] == "--update":
        return _update("--now" in argv[1:])
    if argv and argv[0] in ("--launch", "-l") and len(argv) >= 2:
        return _launch(argv[1])
    if argv and argv[0] == "--profile" and len(argv) >= 2:
        return _launch_profile(argv[1])
    if argv and argv[0] == "--list":
        return _list()
    preset = None
    if argv and argv[0] == "--clone" and len(argv) >= 2:
        import os
        p = argv[1]
        preset = {"target": os.path.normpath(p),
                  "name": os.path.splitext(os.path.basename(p))[0].replace("_", " ").title()}
    from .ui.app import run
    run(clone_preset=preset)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
