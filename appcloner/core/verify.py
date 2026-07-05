"""Verificacion de aislamiento: comprueba que un clon escribio en SU carpeta.

Heuristica honesta: tras lanzar, se cuentan los archivos de la carpeta de perfil
del clon. Si la app creo bastantes archivos ahi, el aislamiento esta funcionando.
Si esta en ejecucion pero su carpeta sigue casi vacia, es probable que la app NO
respete el aislamiento (rutas fijas, registro, o app de la Store sin --user-data-dir).
"""
from __future__ import annotations

from .model import Clone


def profile_file_count(clone: Clone) -> int:
    root = clone.profile_dir
    if not root.exists():
        return 0
    n = 0
    for _dir, _dirs, files in __import__("os").walk(root):
        n += len(files)
        if n > 60:
            break
    return n


def verdict(clone: Clone) -> tuple[bool, str]:
    """(aislado_ok, motivo). Llamar unos segundos despues de lanzar."""
    from .i18n import tr
    n = profile_file_count(clone)
    if n >= 8:
        return True, tr("Aislamiento confirmado: la app escribio en la carpeta propia del clon.")
    return False, tr("Posible fallo de aislamiento: la carpeta del clon esta casi vacia. "
                     "Puede que esta app no respete el aislamiento por carpeta (usa rutas "
                     "fijas, el registro, o es de la Store). Prueba el modo Sandboxie o "
                     "una cuenta de Windows aparte.")
