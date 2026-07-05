"""Modelo de datos de un clon y su almacen persistente (JSON)."""
from __future__ import annotations

import json
import os
import shutil
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path

from . import paths
from . import strategies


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
        root = self.profile_dir
        if not root.exists():
            return 0.0
        total = 0
        for dirpath, _dirs, files in os.walk(root):
            for f in files:
                try:
                    total += os.path.getsize(os.path.join(dirpath, f))
                except OSError:
                    pass
        return total / (1024 * 1024)


class CloneStore:
    """Lista de clones persistida en clones.json."""

    def __init__(self) -> None:
        self.clones: list[Clone] = []
        self.load()

    def load(self) -> None:
        f = paths.clones_file()
        if not f.exists():
            self.clones = []
            return
        try:
            raw = json.loads(f.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            self.clones = []
            return
        self.clones = []
        for item in raw.get("clones", []):
            if not isinstance(item, dict):
                continue
            kwargs = {k: item[k] for k in Clone.__dataclass_fields__ if k in item}
            try:
                self.clones.append(Clone(**kwargs))
            except TypeError:
                continue

    def save(self) -> None:
        data = {"version": 1, "clones": [asdict(c) for c in self.clones]}
        tmp = paths.clones_file().with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(paths.clones_file())

    # --- operaciones ---
    def add(self, clone: Clone) -> Clone:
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
            self.clones.append(c)
            existing.add(c.id)
            added += 1
        self.save()
        return added

    def update(self, clone: Clone) -> None:
        for i, c in enumerate(self.clones):
            if c.id == clone.id:
                self.clones[i] = clone
                break
        self.save()

    def get(self, clone_id: str) -> Clone | None:
        return next((c for c in self.clones if c.id == clone_id), None)

    def remove(self, clone_id: str, delete_data: bool = True) -> None:
        self.clones = [c for c in self.clones if c.id != clone_id]
        self.save()
        if delete_data:
            self.wipe_profile(clone_id)

    def duplicate(self, clone_id: str) -> Clone | None:
        src = self.get(clone_id)
        if not src:
            return None
        copy = Clone.new(f"{src.name} (copia)", src.target, src.args, src.accent,
                         full_sandbox=src.full_sandbox,
                         desktop_shortcut=src.desktop_shortcut)
        copy.icon = src.icon
        return self.add(copy)

    def wipe_profile(self, clone_id: str) -> None:
        """Borra la sesion/datos aislados de un clon (sin borrar el clon)."""
        root = paths.profile_path(clone_id)
        if root.exists():
            shutil.rmtree(root, ignore_errors=True)
