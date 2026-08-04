"""Plantillas de clon: define una configuracion base y crea clones desde ella.

P. ej. "Navegador de trabajo" con su app, flags, etiquetas y modo de aislamiento;
luego creas clones que heredan todo eso y solo cambias el nombre.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field

from . import paths
from .model import ACCENTS, Clone


@dataclass
class Template:
    id: str
    name: str
    target: str = ""
    args: str = ""
    accent: str = ACCENTS[0]
    tags: list = field(default_factory=list)
    extra_env: dict = field(default_factory=dict)
    launch_mode: str = "normal"
    sandbox_box: str = "DefaultBox"
    full_sandbox: bool = False
    proxy: str = ""
    user_agent: str = ""
    desktop_shortcut: bool = True
    notes: str = ""

    @staticmethod
    def new(name: str, **kw) -> "Template":
        return Template(id=uuid.uuid4().hex[:10], name=name.strip() or "Plantilla", **kw)


class TemplateStore:
    def __init__(self) -> None:
        self.templates: list[Template] = []
        self.load()

    def _file(self):
        return paths.data_dir() / "templates.json"

    def load(self) -> None:
        f = self._file()
        self.templates = []
        raw = None
        for cand in (f, f.with_suffix(f.suffix + ".bak")):
            if not cand.exists():
                continue
            try:
                raw = json.loads(cand.read_text(encoding="utf-8"))
                break
            except (OSError, json.JSONDecodeError):
                continue
        if raw is None:
            return
        for item in raw.get("templates", []):
            kwargs = {k: item[k] for k in Template.__dataclass_fields__ if k in item}
            try:
                self.templates.append(Template(**kwargs))
            except TypeError:
                continue

    def save(self) -> None:
        data = {"templates": [asdict(t) for t in self.templates]}
        paths.write_atomic(self._file(), json.dumps(data, indent=2, ensure_ascii=False))

    def add(self, t: Template) -> Template:
        self.templates.append(t)
        self.save()
        return t

    def get(self, tid: str) -> Template | None:
        return next((t for t in self.templates if t.id == tid), None)

    def remove(self, tid: str) -> None:
        self.templates = [t for t in self.templates if t.id != tid]
        self.save()


def clone_from_template(t: Template, name: str) -> Clone:
    """Crea un Clone nuevo a partir de una plantilla."""
    c = Clone.new(name, t.target, t.args, t.accent,
                  full_sandbox=t.full_sandbox, desktop_shortcut=t.desktop_shortcut)
    c.tags = list(t.tags)
    c.extra_env = dict(t.extra_env)
    c.launch_mode = t.launch_mode
    c.sandbox_box = t.sandbox_box
    c.proxy = t.proxy
    c.user_agent = t.user_agent
    c.notes = t.notes
    c.template = t.id
    return c
