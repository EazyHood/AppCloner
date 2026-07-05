"""Punto de entrada.

  python -m appcloner                 -> abre el gestor (interfaz grafica)
  python -m appcloner --launch ID     -> lanza directamente ese clon (accesos directos)
  python -m appcloner --profile PID   -> lanza un perfil de arranque (grupo de clones)
  python -m appcloner --clone RUTA    -> abre el gestor y precarga Nuevo clon con esa app
  python -m appcloner --list          -> lista los clones
"""
from __future__ import annotations

import sys


def _launch(clone_id: str) -> int:
    from .core.launcher import LaunchError, launch
    from .core.model import CloneStore
    store = CloneStore()
    clone = store.get(clone_id)
    if clone is None:
        sys.stderr.write(f"No existe el clon con id {clone_id}\n")
        return 2
    if getattr(clone, "launch_mode", "normal") == "account":
        sys.stderr.write("Este clon requiere una cuenta de Windows y contrasena; "
                         "abrelo desde el gestor.\n")
        return 3
    try:
        launch(clone)
    except LaunchError as exc:
        sys.stderr.write(str(exc) + "\n")
        return 1
    store.update(clone)
    return 0


def _launch_profile(profile_id: str) -> int:
    from .core.launcher import LaunchError, launch
    from .core.model import CloneStore
    from .core.profiles import ProfileStore
    store = CloneStore()
    prof = ProfileStore().get(profile_id)
    if prof is None:
        sys.stderr.write(f"No existe el perfil {profile_id}\n")
        return 2
    for cid in prof.clone_ids:
        c = store.get(cid)
        if c and getattr(c, "launch_mode", "normal") != "account":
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


def main() -> int:
    argv = sys.argv[1:]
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
