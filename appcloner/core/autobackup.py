"""Copias automaticas de las sesiones de los clones (AppCloner Plus).

La copia de un clon ya existia y sigue siendo gratis: menu del clon, «Copia de
seguridad». Lo que anade Plus es que ocurra SOLA: todos los clones, cada dia o
cada semana, guardando las ultimas N de cada uno en la carpeta que se elija. Una
sesion es lo unico de un clon que no se puede volver a crear con dos clics —es
volver a iniciar sesion, con su verificacion en dos pasos, en cada cuenta—, y el
dia que se pierde es tarde para acordarse de la copia manual.

Decisiones que no son obvias:

- **Un clon abierto no se copia.** Sus bases SQLite estan a medio escribir y la
  copia saldria corrupta sin avisar. Se anota como «abierto», con la fecha de su
  ultima copia buena, y se intenta en la siguiente pasada. Un clon que SIEMPRE
  esta abierto a esa hora (WhatsApp, el correo) no entraria nunca: si lleva una
  semana sin copia, la tarea lo dice en una notificacion, como mucho una vez por
  semana. Preguntar si esta abierto no puede escribir en `clones.json`: esto
  corre tambien desde una tarea programada, con el gestor abierto al lado, y el
  gestor reescribe ese archivo entero.
- **Mismo formato que la copia manual** (`.acbackup`): lo que se guarda aqui se
  restaura con «Restaurar copia de un clon», que es gratis. Si Plus se desactiva,
  las copias siguen siendo de quien las hizo.
- **Solo la sesion.** Sin cache, sin cerrojos y sin los enlaces a la instalacion
  de la app (ver `duplicate`): es lo que separa una copia de 40 MB de una de 2 GB.
- **Un clon cifrado con EFS se salta.** Leerlo lo descifra, y el zip quedaria en
  claro junto a una carpeta que su dueno cifro a proposito.
- **Se escribe en `.part` y se renombra al final.** Un corte a mitad no deja un
  archivo con nombre de copia buena y medio contenido.
- **La tarea se registra con XML, no con las banderas de `schtasks`.** Por
  banderas no se puede pedir que corra con bateria ni que recupere una ejecucion
  perdida, y en un portatil eso es que la copia no ocurra casi nunca.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import zipfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from xml.sax.saxutils import escape

from . import duplicate as dup
from . import logs, paths, syscmd, winproc

if sys.platform == "win32":
    import msvcrt
else:                                     # pragma: no cover - la app es de Windows
    msvcrt = None

TASK_NAME = "AppCloner_AutoBackup"
EXT = ".acbackup"
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

# Motivos por los que un clon se salta (la interfaz los traduce).
SKIP_OPEN = "open"
SKIP_EMPTY = "empty"
SKIP_GUEST = "guest"
SKIP_ENCRYPTED = "encrypted"

# Solo se rotan archivos con el nombre que pone este modulo. En esa carpeta puede
# haber copias hechas a mano, y borrarlas por estar «de mas» seria imperdonable.
_OURS = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{6}" + re.escape(EXT) + r"$")
_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class Cancelled(Exception):
    pass


def _norm(path) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def default_data_dir() -> Path:
    """Donde guarda sus datos el `.exe` normal (`%LOCALAPPDATA%\\AppCloner`)."""
    return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "AppCloner"


def task_name() -> str:
    """Nombre de la tarea programada de ESTE almacen de datos.

    Una tarea por carpeta de datos. Solo el `.exe` con su carpeta de siempre usa
    el nombre fijo; cualquier otra combinacion (desde el codigo fuente, un `.exe`
    en modo portatil con sus datos al lado, `APPCLONER_DATA`, las pruebas) usa un
    nombre derivado de su carpeta. Sin esto, dos instalaciones se quitarian la
    tarea la una a la otra, y una prueba podria borrar la tarea real de quien la
    ejecuta.
    """
    data = paths.data_dir()
    if getattr(sys, "frozen", False) and _norm(data) == _norm(default_data_dir()):
        return TASK_NAME
    digest = hashlib.sha256(_norm(data).encode("utf-8")).hexdigest()[:8]
    return f"{TASK_NAME}_{digest}"


@dataclass
class Report:
    """Lo que paso en una pasada de copias."""

    dest: str = ""
    started: str = ""
    finished: str = ""
    saved: list = field(default_factory=list)      # {"name", "file", "mb", "unreadable"}
    skipped: list = field(default_factory=list)    # {"name", "reason"[, "last"]}
    errors: list = field(default_factory=list)     # {"name", "error"}
    cancelled: bool = False
    busy: bool = False                             # ya habia otra pasada en marcha

    @property
    def total_mb(self) -> float:
        return round(sum(s.get("mb", 0.0) for s in self.saved), 1)


# ------------------------------------------------------------------ carpetas ---
def default_dir() -> Path:
    """Carpeta por defecto: `Backups` dentro de los datos de AppCloner.

    No es Documentos a proposito. En Windows 11, OneDrive sincroniza Documentos
    por defecto, y una copia lleva las sesiones abiertas de cada cuenta (cookies
    y tokens): por defecto no se sube nada a la nube sin que la persona lo elija.
    """
    return paths.data_dir() / "Backups"


_CLOUD_DIRS = (("dropbox", "Dropbox"), ("google drive", "Google Drive"),
               ("my drive", "Google Drive"), ("icloud drive", "iCloud"),
               ("icloudrive", "iCloud"), ("box", "Box"), ("mega", "MEGA"))


def cloud_service(path) -> str:
    """Servicio que sube a la nube lo que hay en `path` ("OneDrive", "Dropbox"…), o "".

    Sirve para avisar: las copias llevan sesiones abiertas. OneDrive se reconoce
    por sus variables de entorno (tambien cuando ha movido Documentos dentro de
    su carpeta); los demas, por el nombre de una carpeta de la ruta.
    """
    target = _norm(path)
    for var in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        base = os.environ.get(var)
        if base and (target == _norm(base) or target.startswith(_norm(base) + os.sep)):
            return "OneDrive"
    parts = [p.lower() for p in Path(target).parts]
    for folder, label in _CLOUD_DIRS:
        if folder in parts:
            return label
    return ""


def dest_dir(settings) -> Path:
    custom = str(settings.get("autobackup_dir") or "").strip()
    return Path(custom) if custom else default_dir()


def _safe_name(name: str) -> str:
    out = _BAD_CHARS.sub("_", name or "").strip(" .")
    return (out or "clon")[:60].rstrip(" .")


def clone_folder(dest: Path, clone) -> Path:
    """Carpeta de las copias de un clon: «Nombre [id]».

    El id manda. Si el clon cambio de nombre, su carpeta se renombra en vez de
    abrir otra: con dos carpetas, la vieja no se rotaria nunca y la nueva
    empezaria sin historial.
    """
    wanted = dest / f"{_safe_name(clone.name)} [{clone.id}]"
    suffix = f" [{clone.id}]"
    try:
        for d in dest.iterdir():
            if d.is_dir() and d.name.endswith(suffix) and d != wanted:
                try:
                    d.rename(wanted)
                except OSError:
                    return d              # no se pudo renombrar: se sigue en la vieja
                break
    except OSError:
        pass
    return wanted


def list_backups(folder: Path) -> list[Path]:
    """Copias automaticas de una carpeta, de la mas antigua a la mas nueva."""
    try:
        return sorted(p for p in folder.iterdir() if p.is_file() and _OURS.match(p.name))
    except OSError:
        return []


def last_backup_time(dest, clone) -> str:
    """Fecha de la copia mas reciente de `clone` en `dest` (ISO, hora local), o "".

    Sale del nombre del archivo, que es la hora en que se hizo. Busca la carpeta
    por el id y no la renombra: esto se pregunta tambien por los clones que se
    saltan, y saltarse un clon no deberia tocar nada en disco.
    """
    suffix = f" [{clone.id}]"
    newest = ""
    try:
        folders = [d for d in Path(dest).iterdir() if d.is_dir() and d.name.endswith(suffix)]
    except OSError:
        return ""
    for folder in folders:
        files = list_backups(folder)
        if files and files[-1].name > newest:
            newest = files[-1].name
    if not newest:
        return ""
    try:
        return datetime.strptime(newest[:17], "%Y-%m-%d_%H%M%S").isoformat(timespec="minutes")
    except ValueError:
        return ""


def stale_open(report, days: int = 7, now: datetime | None = None) -> list[str]:
    """Clones que la pasada salto por estar abiertos y llevan `days` dias o mas sin copia.

    Acepta el `Report` o el dict guardado. Sin copia ninguna cuenta como viejo: es
    justo el caso del clon que esta abierto todos los dias a la hora de la copia.
    """
    skipped = report.get("skipped") if isinstance(report, dict) else getattr(report, "skipped", [])
    limit = (now or datetime.now()) - timedelta(days=days)
    out = []
    for s in skipped or []:
        if s.get("reason") != SKIP_OPEN:
            continue
        try:
            last = datetime.fromisoformat(str(s.get("last") or ""))
        except ValueError:
            last = None
        if last is not None and last.tzinfo is not None:
            last = last.astimezone().replace(tzinfo=None)
        if last is None or last <= limit:
            out.append(str(s.get("name") or "?"))
    return out


def _notices_file() -> Path:
    return paths.data_dir() / "autobackup_avisos.json"


def notice_due(kind: str, every_days: int = 7, now: datetime | None = None) -> bool:
    """True si toca avisar de `kind` y lo apunta; False si ya se aviso hace menos de `every_days`.

    Una notificacion que sale cada dia por lo mismo se aprende a ignorar, y con
    ella las que importan.
    """
    now = now or datetime.now()
    f = _notices_file()
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    try:
        last = datetime.fromisoformat(str(data.get(kind) or ""))
    except ValueError:
        last = None
    if last is not None and timedelta(0) <= now - last < timedelta(days=every_days):
        return False
    data[kind] = now.isoformat(timespec="seconds")
    try:
        paths.write_atomic(f, json.dumps(data, indent=2))
    except OSError:
        pass
    return True


def prune(folder: Path, keep: int) -> int:
    """Deja las `keep` copias mas nuevas. Devuelve cuantas borro."""
    keep = max(1, int(keep))
    removed = 0
    for old in list_backups(folder)[:-keep]:
        try:
            old.unlink()
            removed += 1
        except OSError:
            pass
    # Restos de una pasada cortada (apagon, proceso matado): no son copias.
    try:
        for part in folder.glob("*" + EXT + ".part"):
            try:
                part.unlink()
            except OSError:
                pass
    except OSError:
        pass
    return removed


# ------------------------------------------------------------------ un clon ---
def is_open(clone) -> bool:
    """True si el clon esta en uso. No escribe nada (ver la cabecera)."""
    if dup.profile_in_use(clone.id):
        return True
    pid = getattr(clone, "last_pid", None)
    return bool(pid and winproc.pid_alive(pid) and winproc.pid_matches(pid, clone.target))


def skip_reason(clone) -> str:
    """Por que NO se copia este clon ahora, o "" si se puede copiar."""
    if getattr(clone, "ephemeral", False):
        return SKIP_GUEST                 # su sesion se borra al cerrar: no hay que guardar
    if getattr(clone, "encrypted", False):
        return SKIP_ENCRYPTED
    if is_open(clone):
        return SKIP_OPEN
    if not dup.has_session(clone.id):
        return SKIP_EMPTY
    return ""


def write_backup(clone, zip_path: Path, cancel=None) -> tuple[int, int]:
    """Escribe la copia de `clone` en `zip_path`. Devuelve (archivos, ilegibles).

    Mismo contenido que `backup.backup_clone` (ficha + `profile/…`), con la
    seleccion de archivos de `duplicate` y escritura atomica.
    """
    zip_path = Path(zip_path)
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    part = zip_path.with_name(zip_path.name + ".part")
    root, files = dup.session_files(clone.id, include_cache=False)
    done = unreadable = 0
    try:
        # Nivel 3: en perfiles de cientos de MB el nivel por defecto (6) tarda el
        # doble para ahorrar un 3 %; ya van casi todos los archivos comprimidos.
        # `strict_timestamps=False`: un archivo con fecha anterior a 1980 (pasa en
        # perfiles restaurados) haria fallar la copia ENTERA del clon.
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=3,
                             strict_timestamps=False) as z:
            z.writestr("clone.json", json.dumps(asdict(clone), ensure_ascii=False, indent=2))
            for rel in files:
                if cancel is not None and cancel.is_set():
                    raise Cancelled()
                try:
                    z.write(root / rel, "profile/" + rel.as_posix())
                    done += 1
                except OSError:
                    unreadable += 1       # bloqueado o borrado mientras se leia
        os.replace(part, zip_path)
    except BaseException:
        try:
            part.unlink()
        except OSError:
            pass
        raise
    return done, unreadable


# ------------------------------------------------------------------ la pasada ---
def _lock_file() -> Path:
    return paths.data_dir() / "autobackup.lock"


_RUN_LOCK = threading.Lock()              # una pasada a la vez dentro del proceso
_lock_handle = None


def _take_lock() -> bool:
    """Una sola pasada a la vez: en este proceso y entre procesos.

    - En el proceso, un `threading.Lock` (dos clics seguidos en «Copiar ahora»).
    - Entre procesos (la tarea programada y el gestor), un bloqueo de Windows
      sobre el primer byte de `autobackup.lock`, con el archivo abierto toda la
      pasada. Lo suelta el sistema cuando el proceso muere, asi que no quedan
      cerrojos huerfanos: un cerrojo hecho de un PID escrito en un archivo dejaba
      las copias paradas para siempre en cuanto otro programa heredaba ese PID.
    """
    global _lock_handle
    if not _RUN_LOCK.acquire(blocking=False):
        return False
    if msvcrt is None:
        return True
    try:
        fh = open(_lock_file(), "a+b")
    except OSError:
        return True                       # sin archivo de cerrojo se copia igual
    try:
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        fh.close()
        _RUN_LOCK.release()
        return False
    _lock_handle = fh
    return True


def _release_lock() -> None:
    global _lock_handle
    fh, _lock_handle = _lock_handle, None
    if fh is not None:
        try:
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        fh.close()
    _RUN_LOCK.release()


def _now() -> datetime:
    return datetime.now().astimezone()


def run(clones, dest, keep: int = 5, on_progress=None, cancel=None) -> Report:
    """Copia la sesion de cada clon de `clones` en `dest` y rota las antiguas.

    `on_progress(hechos, total, nombre)` es para la barra; `cancel` es un
    `threading.Event`. Nunca lanza por un clon que falle: lo apunta y sigue con el
    siguiente, porque una copia de nueve clones vale mas que ninguna de diez.
    """
    dest = Path(dest)
    rep = Report(dest=str(dest), started=_now().isoformat(timespec="seconds"))
    if not _take_lock():
        rep.busy = True
        rep.finished = rep.started
        return rep
    try:
        try:
            dest.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            rep.errors.append({"name": "", "error": f"{dest}: {exc}"})
            return rep
        todo = list(clones)
        for i, clone in enumerate(todo):
            if cancel is not None and cancel.is_set():
                rep.cancelled = True
                break
            if on_progress is not None:
                try:
                    on_progress(i, len(todo), clone.name)
                except Exception:
                    pass
            reason = skip_reason(clone)
            if reason:
                entry = {"name": clone.name, "reason": reason}
                if reason == SKIP_OPEN:
                    # Para saber si «la siguiente pasada» llega de verdad.
                    entry["last"] = last_backup_time(dest, clone)
                rep.skipped.append(entry)
                continue
            folder = clone_folder(dest, clone)
            try:
                # Sin sitio, mejor decirlo que dejar el disco lleno a mitad de zip.
                _n, size = dup.estimate(clone.id, include_cache=False)
                folder.mkdir(parents=True, exist_ok=True)
                if shutil.disk_usage(folder).free < size + 64 * 1024 * 1024:
                    rep.errors.append({"name": clone.name, "error": "disk"})
                    continue
                target = folder / (_now().strftime("%Y-%m-%d_%H%M%S") + EXT)
                files, unreadable = write_backup(clone, target, cancel)
                rep.saved.append({
                    "name": clone.name, "file": str(target), "files": files,
                    "mb": round(target.stat().st_size / (1024 * 1024), 1),
                    "unreadable": unreadable})
                prune(folder, keep)
            except Cancelled:
                rep.cancelled = True
                break
            except (OSError, zipfile.BadZipFile, ValueError) as exc:
                rep.errors.append({"name": clone.name, "error": str(exc)})
        if on_progress is not None and not rep.cancelled:
            try:
                on_progress(len(todo), len(todo), "")
            except Exception:
                pass
    finally:
        rep.finished = _now().isoformat(timespec="seconds")
        _release_lock()
    return rep


def _report_file() -> Path:
    return paths.data_dir() / "autobackup_last.json"


def save_report(rep: Report) -> None:
    try:
        paths.write_atomic(_report_file(), json.dumps(asdict(rep), indent=2, ensure_ascii=False))
    except OSError:
        pass


def last_report() -> dict | None:
    try:
        data = json.loads(_report_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def run_from_settings(settings, clones=None, on_progress=None, cancel=None) -> Report:
    """La pasada completa con lo que diga Preferencias; guarda el resultado."""
    if clones is None:
        from .model import CloneStore
        clones = CloneStore().clones       # solo lectura: aqui no se guarda nada
    try:
        keep = int(settings.get("autobackup_keep") or 5)
    except (TypeError, ValueError):
        keep = 5
    rep = run(clones, dest_dir(settings), keep, on_progress=on_progress, cancel=cancel)
    if not rep.busy:
        save_report(rep)
        logs.log("autobackup", f"{len(rep.saved)} ok / {len(rep.skipped)} saltados / "
                               f"{len(rep.errors)} errores / {rep.total_mb} MB")
    return rep


# ------------------------------------------------------------------ la tarea ---
def clean_time(hhmm: str) -> str:
    hhmm = str(hhmm or "").strip()
    return hhmm if _HHMM.match(hhmm) else "13:00"


def task_xml(command: str, arguments: str, workdir: str, when: str = "DAILY",
             hhmm: str = "13:00", start: datetime | None = None) -> str:
    """Definicion de la tarea programada.

    Lo que no se puede pedir con `schtasks /Create /SC ...`:
    - que corra con el portatil en bateria (por defecto NO corre, y se detiene si
      se desenchufa a mitad);
    - que recupere la ejecucion si el equipo estaba apagado a esa hora.
    """
    days = 7 if when == "WEEKLY" else 1
    start = start or datetime.now()
    boundary = start.strftime("%Y-%m-%d") + "T" + clean_time(hhmm) + ":00"
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>AppCloner Plus: copia automatica de las sesiones de los clones.</Description>
  </RegistrationInfo>
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>{boundary}</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByDay>
        <DaysInterval>{days}</DaysInterval>
      </ScheduleByDay>
    </CalendarTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT6H</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(command)}</Command>
      <Arguments>{escape(arguments)}</Arguments>
      <WorkingDirectory>{escape(workdir)}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def _schtasks(args) -> subprocess.CompletedProcess:
    return subprocess.run([syscmd.system32("schtasks.exe")] + args, capture_output=True,
                          text=True, timeout=30, creationflags=NO_WINDOW)


def backup_command() -> tuple[str, str, str]:
    """(programa, argumentos, carpeta) que ejecuta la tarea.

    La carpeta de datos va en la orden: la tarea no hereda el entorno de quien la
    registro, y sin ella una instalacion con datos en otro sitio copiaria (o
    borraria la tarea de) otra.
    """
    exe, base, workdir = paths.self_launcher()
    args = list(base) + ["--backup-all", "--data", str(paths.data_dir())]
    return exe, subprocess.list2cmdline(args), workdir


def _anchor_datetime(anchor) -> datetime | None:
    try:
        return datetime.fromisoformat(str(anchor or "")[:10])
    except ValueError:
        return None


def schedule(when: str = "DAILY", hhmm: str = "13:00", task: str | None = None,
             command: tuple | None = None, anchor: str | None = None) -> bool:
    """Crea o reemplaza la tarea de la copia automatica. No necesita administrador.

    `anchor` es el dia en que la persona fijo el horario. Con la copia semanal
    importa: si la fecha de inicio fuera «hoy» en cada registro (y se registra en
    cada arranque del gestor), quien abre AppCloner a diario correria el inicio
    un dia cada vez y la copia semanal no llegaria nunca, o seria diaria.
    """
    if sys.platform != "win32":
        return False
    task = task or task_name()
    command = command or backup_command()
    xml = task_xml(command[0], command[1], command[2], when, hhmm,
                   start=_anchor_datetime(anchor))
    fd, tmp = tempfile.mkstemp(prefix="appcloner_task_", suffix=".xml")
    try:
        with os.fdopen(fd, "w", encoding="utf-16") as fh:      # con BOM, como lo declara
            fh.write(xml)
        return _schtasks(["/Create", "/TN", task, "/XML", tmp, "/F"]).returncode == 0
    except (subprocess.SubprocessError, OSError):
        return False
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def unschedule(task: str | None = None) -> bool:
    if sys.platform != "win32":
        return False
    try:
        return _schtasks(["/Delete", "/F", "/TN", task or task_name()]).returncode == 0
    except (subprocess.SubprocessError, OSError):
        return False


def is_scheduled(task: str | None = None) -> bool:
    if sys.platform != "win32":
        return False
    try:
        return _schtasks(["/Query", "/TN", task or task_name()]).returncode == 0
    except (subprocess.SubprocessError, OSError):
        return False


_SCHEDULE_LOCK = threading.Lock()


def sync_schedule(settings, plus_active: bool) -> bool:
    """Deja la tarea como dicen los ajustes. True si quedo programada.

    Se llama al guardar el dialogo y en cada arranque del gestor: asi la tarea
    sigue apuntando al `.exe` aunque se haya movido de carpeta, y deja de existir
    si la prueba de Plus termino (una tarea que despierta cada dia para no hacer
    nada es ruido en el equipo de otro).

    Corre en hilos aparte (`schtasks` tarda), asi que dos guardados seguidos
    pueden solaparse. Van de uno en uno y cada uno lee los ajustes al empezar: el
    ultimo deja la tarea como dicen los ajustes de ese momento, en vez de que un
    «crear» lento llegue despues de un «quitar».
    """
    with _SCHEDULE_LOCK:
        if plus_active and settings.get("autobackup_enabled"):
            return schedule(str(settings.get("autobackup_when") or "DAILY"),
                            clean_time(settings.get("autobackup_time")),
                            anchor=settings.get("autobackup_anchor"))
        if is_scheduled():
            unschedule()
        return False
