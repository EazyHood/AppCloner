"""Punto de entrada.

  python -m appcloner              -> abre el gestor (interfaz grafica)
  python -m appcloner --launch ID  -> lanza directamente ese clon (para accesos directos)
  python -m appcloner --list       -> lista los clones
"""
from __future__ import annotations

import sys


def _launch(clone_id: str) -> int:
    from .core.model import CloneStore
    from .core.launcher import launch, LaunchError
    store = CloneStore()
    clone = store.get(clone_id)
    if clone is None:
        sys.stderr.write(f"No existe el clon con id {clone_id}\n")
        return 2
    try:
        launch(clone)
    except LaunchError as exc:
        sys.stderr.write(str(exc) + "\n")
        return 1
    store.update(clone)  # persiste last_opened/last_pid y la ruta reparada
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
    if argv and argv[0] == "--list":
        return _list()
    from .ui.app import run
    run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
