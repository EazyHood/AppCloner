"""Duplicar un clon: nombre siguiente, color libre y copia de la sesion.

Duplicar era hasta ahora copiar la ficha del clon y poco mas: el clon nuevo salia
llamandose «X (copia)», con el mismo color que el original y con la sesion VACIA.
Es decir, para tener una segunda ventana de la misma cuenta habia que volver a
iniciar sesion a mano, que es justo el trabajo que la app existe para evitar.

Aqui vive lo que faltaba:

- `suggest_name` da el nombre que la persona iba a escribir igualmente
  («Claude cuenta 4» -> «Claude cuenta 5», «WhatsApp» -> «WhatsApp 2»), sin
  colisionar con los que ya existen.
- `next_accent` reparte los colores de la paleta: dos clones de la misma app con
  el mismo color son indistinguibles de un vistazo, que es cuando mas duele.
- `copy_profile` copia la carpeta de sesion de un clon a otro. Es la funcion con
  mas trampas del modulo y todas estan documentadas abajo.

## Por que no vale un `shutil.copytree`

1. **Los junctions.** El perfil de un clon lleva enlaces que reenganchan la
   instalacion real de la app (ver `links`). `copytree` copia el CONTENIDO del
   enlace: duplicar un clon de Claude se llevaria los ~700 MB de la instalacion
   dentro del perfil nuevo, que ademas dejaria de actualizarse con la app.

2. **Los cerrojos de instancia unica.** Chromium y Electron dejan en la carpeta
   de datos un `lockfile` (y los `Singleton*` cuando existen) que apunta al
   equipo y al PID que la tiene abierta; Firefox deja `parent.lock`; LevelDB deja
   un `LOCK` en cada base. Copiados tal cual, la app nueva cree que ese perfil ya
   esta en uso: **cede a la instancia viva y se cierra**, o arranca en modo de
   solo lectura. Es el motivo clasico por el que copiar a mano una carpeta de
   perfil «no funciona». Se omiten y las vuelve a crear la app al arrancar.

3. **La cache no es sesion.** Copiar `Cache`, `Code Cache` y `GPUCache` puede
   multiplicar por diez el tamano y el tiempo de la copia sin aportar nada: se
   regeneran solas. Se omiten salvo que se pidan.

Lo que SI viaja es lo que hace que el clon nuevo entre ya con la cuenta puesta:
cookies, `Local State`, `Preferences`, almacenamiento local, IndexedDB y bases de
datos de la app. El cifrado de las cookies de Chromium va con DPAPI del USUARIO
de Windows, no de la carpeta, asi que una copia entre dos perfiles del mismo
usuario descifra sin problema.
"""
from __future__ import annotations

import os
import re
import shutil
import threading
from dataclasses import dataclass, field
from pathlib import Path

from . import links, paths

# --------------------------------------------------------------- omisiones ---

# Cerrojos de instancia unica y de base de datos. Copiarlos hace que la app crea
# que el perfil ya esta abierto en otro sitio. Se recrean solos.
LOCK_NAMES = {
    "lockfile", "singletonlock", "singletoncookie", "singletonsocket",
    "parent.lock", ".parentlock", "lock", "lock.mdb", ".lock",
}

# Carpetas que solo guardan cache o volcados de fallo: se regeneran.
CACHE_DIRS = {
    "cache", "cache_data", "code cache", "gpucache", "shadercache",
    "grshadercache", "dawncache", "dawnwebgpucache", "dawngraphitecache",
    "component_crx_cache", "crashpad", "crashpadmetrics", "crashdumps",
    "gracache", "optimization_guide_prediction_model_downloads",
    "extensions_crx_cache", "shared_proto_db",
}

# Carpetas del perfil que nunca son sesion (las crea el propio AppCloner).
ALWAYS_SKIP_TOP = {"temp"}


def _is_lock(name: str) -> bool:
    low = name.lower()
    return low in LOCK_NAMES or low.endswith(".lock") or low.endswith(".pid")


@dataclass
class CopyReport:
    """Resultado de copiar una sesion de un clon a otro."""

    files: int = 0
    bytes: int = 0
    skipped_links: int = 0
    skipped_locks: int = 0
    errors: list[str] = field(default_factory=list)
    cancelled: bool = False

    @property
    def mb(self) -> float:
        return round(self.bytes / (1024 * 1024), 1)


# ------------------------------------------------------------------ nombres ---

# «Cuenta 4», «Claude 12», «Perfil  3»: el numero final es lo que se incrementa.
_TRAILING_NUM = re.compile(r"^(?P<base>.*?)(?P<sep>[ _\-#]*)(?P<num>\d+)\s*$")

# Sufijos que dejaban las versiones anteriores y que no deben acumularse
# («X (copia) (copia) (copia)»).
_COPY_SUFFIX = re.compile(
    r"\s*[\(\[](?:copia|copy|kopie|c[oó]pia|copie|副本)\s*\d*[\)\]]\s*$", re.I)


def strip_copy_suffix(name: str) -> str:
    """Quita los «(copia)» acumulados al final de un nombre."""
    prev = None
    out = name.strip()
    while out != prev:
        prev = out
        out = _COPY_SUFFIX.sub("", out).strip()
    return out or name.strip()


def suggest_name(base: str, taken, limit: int = 999) -> str:
    """Siguiente nombre libre a partir de `base`.

    `taken` es cualquier iterable de nombres ya usados; la comparacion ignora
    mayusculas y espacios de sobra, que es como los lee una persona.
    """
    used = {str(t).strip().lower() for t in taken}
    clean = strip_copy_suffix(base)

    m = _TRAILING_NUM.match(clean)
    if m and m.group("base").strip():
        head = m.group("base").rstrip()
        sep = m.group("sep") or " "
        if not sep.strip():
            sep = " "
        start = int(m.group("num")) + 1
        pattern = f"{head}{sep}" + "{n}"
    else:
        pattern = f"{clean} " + "{n}"
        start = 2

    for n in range(start, start + limit):
        cand = pattern.format(n=n)
        if cand.strip().lower() not in used:
            return cand
    return f"{clean} {start}"


def suggest_names(base: str, taken, count: int) -> list[str]:
    """`count` nombres libres seguidos, sin repetirse entre ellos."""
    used = [str(t) for t in taken]
    out: list[str] = []
    for _ in range(max(1, count)):
        name = suggest_name(base, used)
        out.append(name)
        used.append(name)
    return out


def next_accent(accents, taken) -> str:
    """Color de la paleta menos usado (para no repetir el del original)."""
    palette = list(accents)
    if not palette:
        return ""
    counts = {c: 0 for c in palette}
    for t in taken:
        if t in counts:
            counts[t] += 1
    least = min(counts.values())
    for c in palette:                      # el primero del menos usado: estable
        if counts[c] == least:
            return c
    return palette[0]


# ------------------------------------------------------------ copia de datos ---
def _walk(root: Path, include_cache: bool):
    """(directorios, archivos) del perfil, sin entrar en enlaces ni en la cache.

    Devuelve rutas relativas a `root`. Se recorre a mano en vez de con `os.walk`
    porque `os.walk` SI entra en los junctions (ver `links`).
    """
    dirs: list[Path] = []
    files: list[Path] = []
    n_links = 0
    n_locks = 0
    stack = [Path(".")]
    while stack:
        rel = stack.pop()
        folder = root / rel
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        for e in entries:
            erel = rel / e.name if str(rel) != "." else Path(e.name)
            low = e.name.lower()
            try:
                if links.is_link(e.path):
                    n_links += 1
                    continue                 # lo recrea el proximo lanzamiento
                if e.is_dir(follow_symlinks=False):
                    if len(erel.parts) == 1 and low in ALWAYS_SKIP_TOP:
                        continue
                    if not include_cache and low in CACHE_DIRS:
                        continue
                    dirs.append(erel)
                    stack.append(erel)
                elif e.is_file(follow_symlinks=False):
                    if _is_lock(e.name):
                        n_locks += 1
                        continue
                    files.append(erel)
            except OSError:
                continue
    return dirs, files, n_links, n_locks


def session_files(clone_id: str, include_cache: bool = False) -> tuple[Path, list[Path]]:
    """(raiz del perfil, archivos de la sesion relativos a ella) de un clon.

    Es la misma seleccion que copia `copy_profile` —sin enlaces, sin cerrojos y,
    salvo que se pida, sin cache—, para quien necesite la sesion sin copiarla a
    otro clon (las copias de seguridad automaticas).
    """
    root = paths.profile_path(clone_id)
    if not root.is_dir():
        return root, []
    _dirs, files, _links, _locks = _walk(root, include_cache)
    return root, files


def estimate(clone_id: str, include_cache: bool = False) -> tuple[int, int]:
    """(archivos, bytes) que ocuparia copiar la sesion de este clon."""
    root = paths.profile_path(clone_id)
    if not root.is_dir():
        return 0, 0
    _dirs, files, _l, _k = _walk(root, include_cache)
    total = 0
    for rel in files:
        try:
            total += (root / rel).stat().st_size
        except OSError:
            pass
    return len(files), total


def has_session(clone_id: str) -> bool:
    """True si el clon tiene algo que merezca la pena copiar."""
    n, size = estimate(clone_id, include_cache=False)
    return n > 0 and size > 0


# Archivos que la app deja abiertos SIN compartir mientras tiene el perfil vivo.
_PROBE_NAMES = ("lockfile", "SingletonLock", "parent.lock", ".parentlock")


def profile_in_use(clone_id: str) -> bool:
    """True si algo tiene ahora mismo abierto el perfil de este clon.

    Pregunta por el perfil CONCRETO, no por la app: tener el Chrome normal abierto
    no debe impedir duplicar un clon de Chrome que esta cerrado. La prueba es
    abrir el cerrojo del perfil en modo escritura; en Windows eso falla con
    PermissionError mientras otro proceso lo mantiene sin compartir, y ese otro
    proceso solo puede ser quien esta usando ESTA carpeta.

    Ante la duda devuelve False: bloquear un duplicado que si se podia hacer es
    peor que copiar con el clon cerrado hace un segundo.
    """
    root = paths.profile_path(clone_id)
    if not root.is_dir():
        return False
    for folder in (root / "profile", root):
        for name in _PROBE_NAMES:
            f = folder / name
            try:
                if not f.is_file():
                    continue
                with open(f, "r+b"):
                    pass
            except PermissionError:
                return True
            except OSError:
                continue
    return False


def copy_profile(src_id: str, dst_id: str, include_cache: bool = False,
                 on_progress=None, cancel: threading.Event | None = None) -> CopyReport:
    """Copia la sesion del clon `src_id` al clon `dst_id`.

    `on_progress(hechos, total, nombre)` se llama durante la copia (pensado para
    una barra de progreso); `cancel` la interrumpe de forma limpia.

    El origen debe estar CERRADO: copiar bases SQLite de una app en marcha da un
    perfil a medio escribir. Quien llama es responsable de comprobarlo — desde la
    interfaz lo hace `Manager.duplicate`.
    """
    report = CopyReport()
    src = paths.profile_path(src_id)
    dst = paths.profile_path(dst_id)
    if not src.is_dir():
        return report

    dirs, files, n_links, n_locks = _walk(src, include_cache)
    report.skipped_links = n_links
    report.skipped_locks = n_locks
    total = len(files)

    dst.mkdir(parents=True, exist_ok=True)
    for rel in dirs:
        try:
            (dst / rel).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            report.errors.append(f"{rel}: {exc}")

    for i, rel in enumerate(files, 1):
        if cancel is not None and cancel.is_set():
            report.cancelled = True
            break
        s = src / rel
        d = dst / rel
        try:
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(s, d)
            report.files += 1
            report.bytes += d.stat().st_size
        except OSError as exc:
            # Un archivo bloqueado o ilegible no debe abortar la copia entera:
            # se anota y se sigue. La sesion suele sobrevivir a perder uno.
            report.errors.append(f"{rel}: {exc}")
        if on_progress is not None:
            try:
                on_progress(i, total, rel.name)
            except Exception:
                pass
    return report


def clear_profile(clone_id: str) -> None:
    """Deja el perfil del clon vacio (quitando antes sus enlaces)."""
    root = paths.profile_path(clone_id)
    if root.exists():
        links.remove_all(root)
        shutil.rmtree(root, ignore_errors=True)
