"""Perfiles de arranque: grupos de clones que se abren juntos con un clic."""
from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field

from . import paths


@dataclass
class LaunchProfile:
    id: str
    name: str
    clone_ids: list = field(default_factory=list)

    @staticmethod
    def new(name: str, clone_ids=None) -> "LaunchProfile":
        return LaunchProfile(id=uuid.uuid4().hex[:10],
                             name=name.strip() or "Perfil",
                             clone_ids=list(clone_ids or []))


class ProfileStore:
    def __init__(self) -> None:
        self.profiles: list[LaunchProfile] = []
        self.load()

    def _file(self):
        return paths.data_dir() / "profiles.json"

    def load(self) -> None:
        self.profiles = []
        f = self._file()
        if not f.exists():
            return
        try:
            raw = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        for item in raw.get("profiles", []):
            kwargs = {k: item[k] for k in LaunchProfile.__dataclass_fields__ if k in item}
            try:
                self.profiles.append(LaunchProfile(**kwargs))
            except TypeError:
                continue

    def save(self) -> None:
        self._file().write_text(
            json.dumps({"profiles": [asdict(p) for p in self.profiles]},
                       indent=2, ensure_ascii=False), encoding="utf-8")

    def add(self, p: LaunchProfile) -> LaunchProfile:
        self.profiles.append(p)
        self.save()
        return p

    def get(self, pid: str) -> LaunchProfile | None:
        return next((p for p in self.profiles if p.id == pid), None)

    def update(self, p: LaunchProfile) -> None:
        for i, x in enumerate(self.profiles):
            if x.id == p.id:
                self.profiles[i] = p
                break
        self.save()

    def remove(self, pid: str) -> None:
        self.profiles = [p for p in self.profiles if p.id != pid]
        self.save()
