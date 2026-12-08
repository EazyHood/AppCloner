"""Punto de entrada.

  python -m appcloner                 -> abre el gestor (interfaz grafica)
  python -m appcloner --launch ID     -> lanza directamente ese clon (accesos directos)
  python -m appcloner --profile PID   -> lanza un perfil de arranque (grupo de clones)
  python -m appcloner --clone RUTA    -> abre el gestor y precarga Nuevo clon con esa app
  python -m appcloner --list          -> lista los clones
  python -m appcloner --backup-all    -> copia las sesiones (tarea de AppCloner Plus)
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


def _backup_all(data: str | None = None) -> int:
    """Copia la sesion de todos los clones (AppCloner Plus).

    La llama la tarea programada de las copias automaticas, con o sin el gestor
    abierto. No escribe en `clones.json`: el gestor abierto lo reescribe entero y
    dos escritores se pisarian. `data` es la carpeta de datos que puso quien
    registro la tarea; si ya no existe (un disco desconectado), no se hace nada.
    """
    import os
    if data:
        if not os.path.isdir(data):
            return 8
        os.environ["APPCLONER_DATA"] = data   # antes de que nadie pregunte por los datos
    from .core import autobackup, i18n, winextra
    from .core import license as lic
    from .core.i18n import tr
    from .core.settings import Settings
    settings = Settings()
    if not lic.active(settings):
        # La prueba termino o se quito la licencia: la tarea no tiene nada que
        # hacer, y despertar cada dia para nada es ruido en el equipo de otro.
        autobackup.unschedule()
        return 6
    rep = autobackup.run_from_settings(settings)
    if rep.busy:
        return 0
    if rep.errors and settings.get("notifications"):
        i18n.set_language(settings.get("language"))
        winextra.toast("AppCloner", tr("La copia automatica termino con errores ({n}). Abre "
                                       "«Copias automaticas» para verlos.").format(n=len(rep.errors)))
    # Un clon que esta abierto todos los dias a la hora de la copia no se copia
    # nunca, y nada mas lo diria: se avisa cuando lleva una semana sin copia, y
    # como mucho una vez por semana.
    stale = autobackup.stale_open(rep)
    if stale and settings.get("notifications") and autobackup.notice_due("open"):
        i18n.set_language(settings.get("language"))
        if len(stale) == 1:
            text = tr("{name} lleva una semana o mas sin copia: estaba abierto a la hora de "
                      "la copia. Cierralo un momento y pulsa «Copiar ahora», o elige otra "
                      "hora.").format(name=stale[0])
        else:
            text = tr("{names} llevan una semana o mas sin copia: estaban abiertos a la hora "
                      "de la copia. Cierralos un momento y pulsa «Copiar ahora», o elige otra "
                      "hora.").format(names=", ".join(stale[:3]) + ("…" if len(stale) > 3 else ""))
        winextra.toast("AppCloner", text)
    return 7 if rep.errors else 0


def _selftest() -> int:
    """Importa la app y sale 0. Sirve de smoke test del .exe empaquetado en CI."""
    try:
        from .ui import app  # noqa: F401
        return 0
    except Exception as exc:  # noqa: BLE001
        _err(f"Selftest fallo: {exc}")
        return 1


_USAGE = """AppCloner {version} - clona apps de Windows con sesiones independientes.

  appcloner                     abre el gestor (interfaz grafica)
  appcloner --launch ID         lanza ese clon (lo usan los accesos directos)
  appcloner --profile ID        lanza un perfil de arranque (grupo de clones)
  appcloner --clone RUTA        abre el gestor con Nuevo clon precargado
  appcloner --list              lista los clones y su metodo de aislamiento
  appcloner --update            busca, descarga y verifica la version nueva
  appcloner --update --now      y la instala al terminar este proceso
  appcloner --backup-all [--data CARPETA]
                                copia la sesion de todos los clones (AppCloner Plus)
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
    if argv and argv[0] == "--backup-all":
        rest = argv[1:]
        data = rest[rest.index("--data") + 1] if "--data" in rest[:-1] else None
        return _backup_all(data)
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
