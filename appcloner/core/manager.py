"""Gestor de alto nivel: une el almacen de clones con el lanzamiento, el
seguimiento de procesos, los accesos directos, plantillas, perfiles de arranque,
papelera, estadisticas, seguridad y utilidades."""
from __future__ import annotations

import subprocess
from datetime import datetime, timezone

from . import (
    appscan,
    backup,
    icons,
    launcher,
    logs,
    security,
    shortcuts,
    stats,
    trash,
    verify,
    winextra,
    winproc,
)
from .launcher import LaunchError
from .model import Clone, CloneStore
from .profiles import LaunchProfile, ProfileStore
from .templates import Template, TemplateStore, clone_from_template


class Manager:
    def __init__(self) -> None:
        self.store = CloneStore()
        self.templates = TemplateStore()
        self.profiles = ProfileStore()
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
        logs.log("create", clone.target, clone.name)
        return self.store.add(clone)

    def add_clone(self, clone: Clone) -> Clone:
        if not clone.icon:
            clone.icon = icons.extract_exe_icon(clone.target)
        return self.store.add(clone)

    def save(self, clone: Clone) -> None:
        if not clone.icon:
            clone.icon = icons.extract_exe_icon(clone.target)
        self.store.update(clone)

    def duplicate(self, clone: Clone) -> Clone | None:
        return self.store.duplicate(clone.id)

    def reset_session(self, clone: Clone) -> None:
        self.store.wipe_profile(clone.id)
        logs.log("reset", "", clone.name)

    def move(self, clone: Clone, delta: int) -> None:
        self.store.move(clone.id, delta)

    def delete(self, clone: Clone, delete_data: bool = True, to_trash: bool = True) -> None:
        from dataclasses import asdict
        # Cerrar el clon primero: si sigue abierto, sus archivos estan bloqueados
        # y el movimiento a la papelera fallaria (arriesgando la sesion).
        if self.is_running(clone.id):
            self.terminate(clone)
        self._procs.pop(clone.id, None)
        shortcuts.remove(clone.shortcut_path)
        shortcuts.remove(clone.start_menu_path)
        shortcuts.remove(clone.startup_path)
        logs.log("delete", clone.target, clone.name)
        if to_trash:
            moved = trash.send_to_trash(asdict(clone))
            # el perfil ya se movio a la papelera; si no se pudo, se conservo intacto
            self.store.remove(clone.id, delete_data=False)
            if not moved:
                logs.log("trash_incomplete", clone.target, clone.name)
        else:
            self.store.remove(clone.id, delete_data=delete_data)

    # --- papelera ---
    def trash_list(self) -> list[dict]:
        return trash.list_trash()

    def trash_restore(self, clone_id: str) -> Clone | None:
        data = trash.restore(clone_id)
        if not data:
            return None
        kwargs = {k: data[k] for k in Clone.__dataclass_fields__ if k in data}
        clone = Clone(**kwargs)
        return self.store.add(clone)

    def trash_purge(self, days: int = 30) -> int:
        return trash.purge_old(days)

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
    def needs_password(self, clone: Clone) -> bool:
        return getattr(clone, "launch_mode", "normal") == "account" and bool(clone.run_account)

    def launch(self, clone: Clone, full_sandbox: bool | None = None,
               password: str | None = None) -> None:
        already = self.is_running(clone.id)
        prev_pid = clone.last_pid
        if self.needs_password(clone):
            launcher.launch_as_account(clone, clone.run_account, password or "")
            self._procs.pop(clone.id, None)
        else:
            proc = launcher.launch(clone, full_sandbox=full_sandbox)
            if already:
                # Relanzar un clon ya abierto: los navegadores/Electron hacen
                # "handoff" a la instancia viva y este proceso muere al instante.
                # No sobrescribir el rastreo, o el poll creeria que se cerro y
                # (si es efimero) borraria la sesion mientras la app sigue abierta.
                clone.last_pid = prev_pid
            else:
                self._procs[clone.id] = proc
        clone.usage_count = (clone.usage_count or 0) + 1
        clone.launched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        logs.log("launch", getattr(clone, "launch_mode", "normal"), clone.name)
        self.store.update(clone)

    def launch_profile(self, profile: LaunchProfile) -> int:
        n = 0
        for cid in profile.clone_ids:
            c = self.store.get(cid)
            if c and c.exists and not self.needs_password(c):
                try:
                    self.launch(c)
                    n += 1
                except LaunchError:
                    pass
        return n

    def apply_window(self, clone: Clone, monitors=None) -> None:
        """Coloca la ventana del clon en el monitor / posicion recordada (18)."""
        if not clone.last_pid:
            return
        try:
            if clone.remember_window and clone.window_bounds:
                parts = clone.window_bounds.replace("x", "+").split("+")
                if len(parts) == 4:
                    w, h, x, y = (int(p) for p in parts)
                    winextra.move_pid_window(clone.last_pid, x, y, w, h)
                    return
            if clone.monitor is not None and clone.monitor >= 0:
                mons = monitors or winextra.monitors()
                if 0 <= clone.monitor < len(mons):
                    m = mons[clone.monitor]
                    winextra.move_pid_window(clone.last_pid, m["x"] + 60, m["y"] + 60)
        except Exception:
            pass

    def remember_window_bounds(self, clone: Clone) -> None:
        if not clone.remember_window or not clone.last_pid:
            return
        b = winextra.pid_window_bounds(clone.last_pid)
        if b:
            x, y, w, h = b
            clone.window_bounds = f"{w}x{h}+{x}+{y}"
            self.store.update(clone)

    def check_launch(self, clone: Clone) -> str | None:
        proc = self._procs.get(clone.id)
        if proc is None:
            return None
        code = proc.poll()
        if code is None or code == 0:
            return None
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
            # Windows reutiliza PIDs (sobre todo tras reiniciar): confirmar que el
            # proceso con ese PID es realmente esta app y no un tercero al que
            # 'Detener' mataria por error. Si no coincide, olvidar el PID.
            if winproc.pid_matches(clone.last_pid, clone.target):
                return True
            clone.last_pid = None
            self.store.update(clone)
        return False

    def running_count(self) -> int:
        return sum(1 for c in list(self.clones) if self.is_running(c.id))

    def terminate(self, clone: Clone) -> None:
        proc = self._procs.pop(clone.id, None)
        pid = proc.pid if proc else clone.last_pid
        self.remember_window_bounds(clone)
        winproc.terminate(pid)
        logs.log("stop", "", clone.name)
        self._on_closed(clone)

    def _on_closed(self, clone: Clone) -> None:
        """Acumula tiempo de uso y aplica acciones al cerrar (6, 10, 17)."""
        if clone.launched_at:
            try:
                started = datetime.fromisoformat(clone.launched_at)
                secs = int((datetime.now(timezone.utc) - started).total_seconds())
                if 0 < secs < 60 * 60 * 24:
                    clone.total_seconds = (clone.total_seconds or 0) + secs
            except ValueError:
                pass
            clone.launched_at = ""
        clone.last_pid = None   # el clon se cerro: no arrastrar un PID que Windows reciclara
        if clone.ephemeral or clone.on_close == "wipe_session":
            self.store.wipe_profile(clone.id)
        elif clone.on_close == "wipe_cache":
            self.clear_cache(clone)
        self.store.update(clone)

    def reconcile_usage(self) -> None:
        """Detecta clones que dejaron de correr y cierra su contabilidad."""
        for c in list(self.clones):
            if c.launched_at and not self.is_running(c.id):
                self._on_closed(c)

    def close_all(self) -> int:
        n = 0
        for c in list(self.clones):
            if self.is_running(c.id):
                self.terminate(c)
                n += 1
        return n

    # --- estadisticas / verificacion ---
    def stats_for(self, clone: Clone) -> dict:
        return stats.process_stats(clone.id)

    def verify_isolation(self, clone: Clone) -> tuple[bool, str]:
        return verify.verdict(clone)

    # --- almacenamiento ---
    def profile_size(self, clone: Clone, cached: bool = True) -> float:
        if cached and clone.last_size_mb >= 0:
            return clone.last_size_mb
        size = clone.profile_size_mb()
        clone.last_size_mb = round(size, 1)
        return size

    def refresh_sizes(self) -> float:
        """Recalcula el tamano de todos los clones (para hilo de fondo). Total en MB."""
        total = 0.0
        for c in list(self.clones):
            s = c.profile_size_mb()
            c.last_size_mb = round(s, 1)
            total += s
        self.store.save()
        return total

    # nombres de carpeta de cache que es seguro borrar dentro de AppData/Local.
    _CACHE_NAMES = {"cache", "code cache", "gpucache", "crashdumps", "crashpad",
                    "cachestorage", "service worker"}

    def clear_cache(self, clone: Clone) -> int:
        """Borra carpetas de cache tipicas dentro del perfil. Devuelve MB liberados.

        NO borra AppData/Local entero: para clones nativos esa carpeta es el
        almacen de datos persistente (SQLite, IndexedDB, tokens), no cache, y
        borrarla al cerrar destruiria la sesion.
        """
        import shutil
        freed = 0
        root = clone.profile_dir
        targets = [root / rel for rel in (
            "profile/Default/Cache", "profile/Default/Code Cache",
            "profile/Default/GPUCache", "profile/GPUCache", "Temp")]
        # Ademas, subcarpetas *cache* conocidas dentro de AppData/Local (un nivel).
        local = root / "AppData" / "Local"
        if local.exists():
            try:
                for app_dir in local.iterdir():
                    if not app_dir.is_dir():
                        continue
                    for sub in app_dir.rglob("*"):
                        if sub.is_dir() and sub.name.lower() in self._CACHE_NAMES:
                            targets.append(sub)
            except OSError:
                pass
        for d in targets:
            if d.exists():
                try:
                    freed += sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
                    shutil.rmtree(d, ignore_errors=True)
                except OSError:
                    pass
        clone.last_size_mb = -1.0
        return round(freed / (1024 * 1024), 1)

    def total_size_mb(self) -> float:
        # Solo usa el tamano cacheado (se recalcula en segundo plano). Nunca
        # camina el disco aqui: lo llama el poll de la UI cada 1,5 s.
        return sum(max(c.last_size_mb, 0.0) for c in list(self.clones))

    # --- seguridad ---
    def set_encrypted(self, clone: Clone, on: bool) -> bool:
        clone.profile_dir.mkdir(parents=True, exist_ok=True)
        ok = (security.encrypt_folder(clone.profile_dir) if on
              else security.decrypt_folder(clone.profile_dir))
        if ok:
            clone.encrypted = on
            self.store.update(clone)
        return ok

    # --- backups ---
    def backup_clone(self, clone: Clone, path) -> None:
        backup.backup_clone(clone, path)
        logs.log("backup", str(path), clone.name)

    def restore_backup(self, path) -> Clone | None:
        c = backup.restore_clone(path, self.store)
        if c:
            logs.log("restore", str(path), c.name)
        return c

    # --- plantillas ---
    def create_from_template(self, template: Template, name: str) -> Clone:
        clone = clone_from_template(template, name)
        clone.icon = icons.extract_exe_icon(clone.target)
        return self.store.add(clone)

    # --- utilidades ---
    def copy_command(self, clone: Clone) -> str:
        return launcher.launch_command_text(clone)

    def export_config(self, path) -> None:
        self.store.export_to(path)

    def import_config(self, path, replace: bool = False) -> int:
        return self.store.import_from(path, replace=replace)

    def scan_apps(self) -> list[dict]:
        return appscan.scan_installed_apps()

    def all_groups(self) -> list[str]:
        return sorted({c.group for c in self.clones if c.group})
