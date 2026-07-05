"""Gestor de alto nivel: une el almacen de clones con el lanzamiento, el
seguimiento de procesos, los accesos directos y las utilidades (exportar,
escanear apps, tamano en disco...)."""
from __future__ import annotations

import subprocess

from . import launcher, icons, shortcuts, winproc, appscan
from .launcher import LaunchError
from .model import Clone, CloneStore


class Manager:
    def __init__(self) -> None:
        self.store = CloneStore()
        self._procs: dict[str, subprocess.Popen] = {}

    # --- clones ---
    @property
    def clones(self) -> list[Clone]:
        return self.store.clones

    def create(self, name: str, target: str, args: str = "", accent: str | None = None,
               full_sandbox: bool = False, desktop_shortcut: bool = False,
               notes: str = "", tags: list | None = None,
               extra_env: dict | None = None) -> Clone:
        clone = Clone.new(name, target, args, accent, full_sandbox=full_sandbox,
                          desktop_shortcut=desktop_shortcut)
        clone.notes = notes or ""
        clone.tags = list(tags or [])
        clone.extra_env = dict(extra_env or {})
        clone.icon = icons.extract_exe_icon(target)
        return self.store.add(clone)

    def save(self, clone: Clone) -> None:
        if not clone.icon:
            clone.icon = icons.extract_exe_icon(clone.target)
        self.store.update(clone)

    def duplicate(self, clone: Clone) -> Clone | None:
        return self.store.duplicate(clone.id)

    def reset_session(self, clone: Clone) -> None:
        self.store.wipe_profile(clone.id)

    def move(self, clone: Clone, delta: int) -> None:
        self.store.move(clone.id, delta)

    def delete(self, clone: Clone, delete_data: bool = True) -> None:
        self._procs.pop(clone.id, None)
        shortcuts.remove(clone.shortcut_path)
        shortcuts.remove(clone.start_menu_path)
        shortcuts.remove(clone.startup_path)
        self.store.remove(clone.id, delete_data=delete_data)

    # --- accesos directos ---
    def sync_desktop_shortcut(self, clone: Clone) -> None:
        shortcuts.remove(clone.shortcut_path)
        clone.shortcut_path = None
        if clone.desktop_shortcut:
            clone.shortcut_path = str(shortcuts.create_on_desktop(clone))
        self.store.update(clone)

    def sync_start_menu(self, clone: Clone) -> None:
        shortcuts.remove(clone.start_menu_path)
        clone.start_menu_path = None
        if clone.start_menu:
            clone.start_menu_path = str(shortcuts.create_in_start_menu(clone))
        self.store.update(clone)

    def sync_startup(self, clone: Clone) -> None:
        shortcuts.remove(clone.startup_path)
        clone.startup_path = None
        if clone.startup:
            clone.startup_path = str(shortcuts.create_in_startup(clone))
        self.store.update(clone)

    def sync_all_shortcuts(self, clone: Clone) -> None:
        self.sync_desktop_shortcut(clone)
        self.sync_start_menu(clone)
        self.sync_startup(clone)

    # --- ejecucion ---
    def launch(self, clone: Clone, full_sandbox: bool | None = None) -> None:
        proc = launcher.launch(clone, full_sandbox=full_sandbox)
        self._procs[clone.id] = proc
        clone.usage_count = (clone.usage_count or 0) + 1
        self.store.update(clone)  # persiste last_opened, last_pid, usage_count, target reparado

    def check_launch(self, clone: Clone) -> str | None:
        """Tras lanzar, indica si el proceso murio al instante con error."""
        proc = self._procs.get(clone.id)
        if proc is None:
            return None
        code = proc.poll()
        if code is None or code == 0:
            return None  # sigue vivo, o un lanzador que delego y salio bien
        from .i18n import tr
        return tr("«{name}» se cerro nada mas abrir (codigo {code}).\n\n"
                  "Puede que ya estuviera abierta, que la app impida dos instancias, "
                  "o que necesite otra configuracion. Revisa la ficha del clon.").format(
                      name=clone.name, code=code)

    def is_running(self, clone_id: str) -> bool:
        proc = self._procs.get(clone_id)
        if proc is not None:
            if proc.poll() is None:
                return True
            self._procs.pop(clone_id, None)
        clone = self.store.get(clone_id)
        if clone and clone.last_pid and winproc.pid_alive(clone.last_pid):
            return True
        return False

    def running_count(self) -> int:
        # copia: puede haber un hilo de fondo creando clones a la vez.
        return sum(1 for c in list(self.clones) if self.is_running(c.id))

    def terminate(self, clone: Clone) -> None:
        proc = self._procs.pop(clone.id, None)
        pid = proc.pid if proc else clone.last_pid
        winproc.terminate(pid)

    def close_all(self) -> int:
        n = 0
        for c in list(self.clones):
            if self.is_running(c.id):
                self.terminate(c)
                n += 1
        return n

    # --- utilidades ---
    def copy_command(self, clone: Clone) -> str:
        return launcher.launch_command_text(clone)

    def export_config(self, path) -> None:
        self.store.export_to(path)

    def import_config(self, path, replace: bool = False) -> int:
        return self.store.import_from(path, replace=replace)

    def scan_apps(self) -> list[dict]:
        return appscan.scan_installed_apps()

    def total_size_mb(self) -> float:
        return sum(c.profile_size_mb() for c in list(self.clones))
