"""Modelo de datos de un clon y su almacen persistente (JSON)."""
from __future__ import annotations

import json
import os
import shutil
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import paths, strategies

# Paleta de acentos para la identidad de cada clon (se asigna al crear).
ACCENTS = [
    "#3b6fd4", "#1f9b8e", "#3a9e57", "#d99a2b",
    "#d8574e", "#7a5cd0", "#c8578a", "#5b7089",
]


@dataclass
class Clone:
    id: str
    name: str
    target: str                 # ruta al .exe destino
    args: str = ""              # argumentos extra del usuario
    accent: str = ACCENTS[0]
    icon: str | None = None       # ruta a un png de icono cacheado
    full_sandbox: bool = False    # aislar tambien el perfil de usuario (maximo)
    desktop_shortcut: bool = False  # mantener un acceso directo en el escritorio
    shortcut_path: str | None = None  # ruta del .lnk del escritorio
    start_menu: bool = False          # acceso directo en el menu Inicio
    start_menu_path: str | None = None
    startup: bool = False             # iniciar el clon con Windows
    startup_path: str | None = None
    favorite: bool = False            # fijado arriba
    tags: list = field(default_factory=list)      # etiquetas de organizacion
    notes: str = ""                   # notas del usuario
    extra_env: dict = field(default_factory=dict)  # variables de entorno propias
    usage_count: int = 0              # veces abierto
    last_pid: int | None = None       # ultimo PID lanzado (deteccion de ejecucion)
    position: int = 0                 # orden manual
    created_at: str = ""
    last_opened: str | None = None
    # --- v3: extras por area de mejora ---
    group: str = ""                   # grupo de organizacion (21)
    archived: bool = False            # archivado sin borrar (21)
    launch_mode: str = "normal"       # normal | sandbox | account (1)
    sandbox_box: str = "DefaultBox"   # caja de Sandboxie (1)
    run_account: str = ""             # cuenta de Windows para runas (1)
    proxy: str = ""                   # proxy por clon, navegadores (19)
    user_agent: str = ""              # user-agent por clon, navegadores (19)
    remember_window: bool = False     # recordar posicion/tamano de ventana (18)
    window_bounds: str = ""           # "WxH+X+Y" recordado (18)
    monitor: int = -1                 # abrir en este monitor (18)
    locked: bool = False              # requiere PIN para abrir (10)
    encrypted: bool = False           # perfil cifrado con EFS (10)
    ephemeral: bool = False           # clon invitado: borra sesion al cerrar (10)
    on_close: str = ""                # accion al cerrar: "" | wipe_cache | wipe_session (6)
    disk_limit_mb: int = 0            # aviso al superar este tamano (11)
    total_seconds: int = 0            # tiempo de uso acumulado (17)
    template: str = ""                # plantilla de la que deriva (20)
    last_size_mb: float = -1.0        # tamano en disco cacheado (8)
    launched_at: str = ""             # marca de inicio de la sesion actual (17)
    # --- v4 ---
    # Aislar la carpeta de datos de WebView2 (el panel web que embeben muchas apps
    # de escritorio). Nace en False a proposito: un clon que YA existia puede tener
    # ahi su sesion, y cambiarle la variable al actualizar AppCloner lo desloguearia
    # sin avisar. `Clone.new` lo pone en True para los clones nuevos, y los antiguos
    # lo pueden activar desde su ficha cuando quieran.
    isolate_webview2: bool = False
    # --- v4.1 ---
    copied_from: str = ""             # id del clon del que se duplico (trazabilidad)
    session_copied: bool = False      # el duplicado arranco con la sesion del original

    @staticmethod
    def new(name: str, target: str, args: str = "", accent: str | None = None,
            full_sandbox: bool = False, desktop_shortcut: bool = False) -> "Clone":
        return Clone(
            id=uuid.uuid4().hex[:12],
            name=name.strip() or "Clon",
            target=target,
            args=args,
            accent=accent or ACCENTS[0],
            full_sandbox=bool(full_sandbox),
            desktop_shortcut=bool(desktop_shortcut),
            created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            isolate_webview2=True,
        )

    # --- derivados ---
    @property
    def strategy(self) -> strategies.Strategy:
        return strategies.resolve(self.target)

    @property
    def target_name(self) -> str:
        return os.path.basename(self.target) or self.target

    @property
    def exists(self) -> bool:
        return bool(self.target) and Path(self.target).exists()

    @property
    def profile_dir(self) -> Path:
        return paths.profile_path(self.id)

    def profile_size_mb(self) -> float:
        """Tamano de la sesion del clon en MB.

        Se recorre con `links.walk_files` para NO entrar en los junctions que
        reenganchan la instalacion real de la app: si se entrara, un clon de una app
        de 200 MB diria pesar 200 MB de sesion y el aviso de limite de disco saltaria
        sin motivo.
        """
        from . import links
        root = self.profile_dir
        if not root.exists():
            return 0.0
        total = 0
        for f in links.walk_files(root):
            try:
                total += f.stat().st_size
            except OSError:
                pass
        return total / (1024 * 1024)


class CloneStore:
    """Lista de clones persistida en clones.json."""

    def __init__(self) -> None:
        self.clones: list[Clone] = []
        self._lock = threading.RLock()
        self.load()

    def load(self) -> None:
        f = paths.clones_file()
        raw = self._read(f) or self._read(f.with_suffix(".bak"))
        self.clones = []
        if not raw:
            return
        for item in raw.get("clones", []):
            if not isinstance(item, dict):
                continue
            kwargs = {k: item[k] for k in Clone.__dataclass_fields__ if k in item}
            try:
                self.clones.append(Clone(**kwargs))
            except TypeError:
                continue

    @staticmethod
    def _read(path):
        try:
            if path.exists():
                return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None
        return None

    def save(self) -> None:
        # Un solo escritor a la vez: la UI hace trabajo en hilos daemon
        # (importar, restaurar, crear en lote) mientras el poll reconcilia uso;
        # sin el lock dos hilos podrian pisarse clones.tmp y corromper el JSON.
        with self._lock:
            data = {"version": 1, "clones": [asdict(c) for c in self.clones]}
            target = paths.clones_file()
            # copia de respaldo del archivo bueno anterior (recuperacion)
            try:
                if target.exists():
                    shutil.copy2(target, target.with_suffix(".bak"))
            except OSError:
                pass
            # tmp con nombre unico por proceso para no colisionar entre escrituras.
            tmp = target.with_suffix(f".tmp{os.getpid()}")
            tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(target)

    # --- operaciones ---
    def add(self, clone: Clone) -> Clone:
        with self._lock:
            if not clone.position:
                clone.position = (max((c.position for c in self.clones), default=0) + 1)
            self.clones.append(clone)
            self.save()
        return clone

    def move(self, clone_id: str, delta: int) -> None:
        """Sube (-1) o baja (+1) un clon en el orden manual."""
        ordered = sorted(self.clones, key=lambda c: c.position)
        idx = next((i for i, c in enumerate(ordered) if c.id == clone_id), None)
        if idx is None:
            return
        j = idx + delta
        if 0 <= j < len(ordered):
            ordered[idx], ordered[j] = ordered[j], ordered[idx]
            for pos, c in enumerate(ordered):
                c.position = pos
            self.save()

    def export_to(self, path) -> None:
        """Guarda toda la configuracion de clones en un archivo JSON."""
        data = {"version": 1, "clones": [asdict(c) for c in self.clones]}
        Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    def import_from(self, path, replace: bool = False) -> int:
        """Importa clones desde un JSON. Devuelve cuantos se anadieron."""
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        items = raw.get("clones", []) if isinstance(raw, dict) else []
        with self._lock:
            if replace:
                self.clones = []
            existing = {c.id for c in self.clones}
            added = 0
            for item in items:
                if not isinstance(item, dict):
                    continue
                kwargs = {k: item[k] for k in Clone.__dataclass_fields__ if k in item}
                try:
                    c = Clone(**kwargs)
                except TypeError:
                    continue
                if c.id in existing:            # evita colisiones de id
                    c.id = uuid.uuid4().hex[:12]
                c.shortcut_path = None          # las rutas de .lnk son de la maquina origen
                c.start_menu_path = c.startup_path = None
                # El icono cacheado tambien es de la maquina de origen: si se
                # conserva, la tarjeta se queda con el avatar de letra para siempre
                # porque nada vuelve a intentar extraerlo. En None se regenera.
                c.icon = None
                self.clones.append(c)
                existing.add(c.id)
                added += 1
            self.save()
        return added

    def update(self, clone: Clone) -> None:
        with self._lock:
            for i, c in enumerate(self.clones):
                if c.id == clone.id:
                    self.clones[i] = clone
                    break
            self.save()

    def get(self, clone_id: str) -> Clone | None:
        return next((c for c in self.clones if c.id == clone_id), None)

    def remove(self, clone_id: str, delete_data: bool = True) -> None:
        with self._lock:
            self.clones = [c for c in self.clones if c.id != clone_id]
            self.save()
        if delete_data:
            self.wipe_profile(clone_id)

    # campos que NO se copian al duplicar (son de la instancia concreta).
    _RUNTIME_FIELDS = ("id", "shortcut_path", "start_menu_path", "startup_path",
                       "last_pid", "usage_count", "position", "last_opened",
                       "total_seconds", "last_size_mb", "launched_at",
                       "window_bounds", "encrypted", "copied_from",
                       "session_copied", "created_at")

    def names(self) -> list[str]:
        return [c.name for c in self.clones]

    def duplicate(self, clone_id: str, name: str | None = None,
                  accent: str | None = None) -> Clone | None:
        """Crea un clon nuevo con la misma configuracion que `clone_id`.

        Sin `name`, el nombre lo elige `duplicate.suggest_name`: continua la
        numeracion del original («Cuenta 4» -> «Cuenta 5») en vez de encadenar
        «(copia)», que era ilegible en cuanto duplicabas dos veces. Sin `accent`,
        toma el color menos usado para que dos clones de la misma app no salgan
        identicos en la cuadricula.

        Solo copia la FICHA. La sesion la copia `Manager.duplicate`, que es quien
        puede comprobar antes que el clon de origen esta cerrado.

        Ojo con el `name`: `Clone` lo declara sin valor por defecto, asi que
        excluirlo del `**data` y ponerlo despues —como se hacia— rompia la
        construccion con `TypeError: missing 1 required positional argument`. El
        duplicado no fallaba a medias: no llegaba a crear nada.
        """
        from . import duplicate as dup

        src = self.get(clone_id)
        if not src:
            return None
        data = {k: v for k, v in asdict(src).items()
                if k not in self._RUNTIME_FIELDS and k != "name"}
        new_name = (name or "").strip() or dup.suggest_name(src.name, self.names())
        copy = Clone(id=uuid.uuid4().hex[:12], name=new_name, **data)
        copy.accent = accent or dup.next_accent(ACCENTS, [c.accent for c in self.clones])
        copy.created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        copy.copied_from = src.id
        return self.add(copy)

    def wipe_profile(self, clone_id: str) -> None:
        """Borra la sesion/datos aislados de un clon (sin borrar el clon)."""
        from . import links
        root = paths.profile_path(clone_id)
        if root.exists():
            # Quitar primero los junctions hacia la instalacion real de la app: no
            # se borra nada de fuera del perfil ni por accidente.
            links.remove_all(root)
            shutil.rmtree(root, ignore_errors=True)
