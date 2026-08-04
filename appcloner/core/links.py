"""Junctions dentro del perfil de un clon: crearlos y, sobre todo, no pisarlos.

Para que un clon conserve las capacidades de la app original hay que reengancharle
algunas carpetas reales (ver `launcher._preserve_install_dir`). Un junction de
directorio hace eso sin permisos de administrador. Pero mete un enlace vivo hacia
fuera del perfil, y todo lo que recorra el perfil tiene que tenerlo en cuenta:

- `os.walk` y `Path.rglob` **entran** en un junction. Sin filtrarlos, el tamano de
  un clon incluiria la instalacion completa de la app (cientos de MB que ni son
  suyos ni se pueden liberar) y una copia de seguridad se llevaria dentro el
  programa entero.
- `shutil.copytree` copia el CONTENIDO del enlace, no el enlace.
- `shutil.rmtree` si borra solo el enlace y deja la carpeta real intacta
  (comprobado en Windows 11), pero conviene no depender de ese detalle.

Y un aviso que cuesta caro: **`os.path.islink()` devuelve False para un junction**.
Los junctions son puntos de reanalisis, no enlaces simbolicos, asi que hay que
mirar el atributo FILE_ATTRIBUTE_REPARSE_POINT. Un filtro escrito con `islink`
no filtra nada.

Los enlaces son material desechable: si se quitan, el siguiente lanzamiento del
clon los vuelve a crear. Por eso lo correcto antes de empaquetar, mover o medir un
perfil es quitarlos.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import syscmd

FILE_ATTRIBUTE_REPARSE_POINT = 0x400
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def is_link(path: str | Path) -> bool:
    """True si la ruta es un junction o un enlace simbolico.

    No basta `os.path.islink`: no reconoce los junctions de Windows.
    """
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if getattr(st, "st_file_attributes", 0) & FILE_ATTRIBUTE_REPARSE_POINT:
        return True
    return os.path.islink(path)


def create(link: Path, real: Path) -> bool:
    """Crea un junction de directorio `link` -> `real`. No requiere admin."""
    if sys.platform != "win32":
        return False
    try:
        if link.exists() or is_link(link):
            return True                      # ya enganchado en un lanzamiento previo
        if not real.is_dir():
            return False
        link.parent.mkdir(parents=True, exist_ok=True)
        r = subprocess.run([syscmd.system32("cmd.exe"), "/c", "mklink", "/J",
                            str(link), str(real)],
                           capture_output=True, timeout=20, creationflags=NO_WINDOW)
        return r.returncode == 0 and link.exists()
    except (subprocess.SubprocessError, OSError):
        return False


def find(root: str | Path, max_depth: int = 6) -> list[Path]:
    """Enlaces que haya dentro de `root`, sin entrar en ellos."""
    root = Path(root)
    out: list[Path] = []
    if not root.is_dir():
        return out

    def walk(folder: Path, depth: int) -> None:
        if depth > max_depth:
            return
        try:
            entries = list(os.scandir(folder))
        except OSError:
            return
        for e in entries:
            try:
                if is_link(e.path):
                    out.append(Path(e.path))
                elif e.is_dir(follow_symlinks=False):
                    walk(Path(e.path), depth + 1)
            except OSError:
                continue

    walk(root, 0)
    return out


def remove_all(root: str | Path) -> int:
    """Quita los enlaces de dentro de `root`. Devuelve cuantos se quitaron.

    Se llama antes de medir, empaquetar, mover o borrar un perfil. La carpeta real
    a la que apuntaban no se toca, y el proximo lanzamiento los recrea.
    """
    n = 0
    for link in find(root):
        try:
            # Un junction se quita con rmdir, no con unlink.
            os.rmdir(link)
            n += 1
        except OSError:
            try:
                shutil.rmtree(link, ignore_errors=True)
                n += 1
            except OSError:
                pass
    return n


def walk_files(root: str | Path):
    """Genera los archivos de `root` SIN entrar en los enlaces.

    Sustituto directo de `os.walk`/`rglob` para medir y empaquetar un perfil.
    """
    root = Path(root)
    if not root.is_dir():
        return
    stack = [root]
    while stack:
        folder = stack.pop()
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        for e in entries:
            try:
                if is_link(e.path):
                    continue                 # el contenido de un enlace no es del clon
                if e.is_dir(follow_symlinks=False):
                    stack.append(Path(e.path))
                elif e.is_file(follow_symlinks=False):
                    yield Path(e.path)
            except OSError:
                continue
