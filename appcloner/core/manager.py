"""Gestor de alto nivel: une el almacen de clones con el lanzamiento, el
seguimiento de procesos, los accesos directos, plantillas, perfiles de arranque,
papelera, estadisticas, seguridad y utilidades."""
from __future__ import annotations

import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path

from . import (
    appscan,
    backup,
    icons,
    launcher,
    links,
    logs,
    schedule,
    security,
    shortcuts,
    stats,
    strategies,
    trash,
    verify,
    winextra,
    winproc,
)
from .launcher import LaunchError
from .model import Clone, CloneStore
from .profiles import LaunchProfile, ProfileStore
from .templates import Template, TemplateStore, clone_from_template


def _cache_dirs_under(root, names: set, max_depth: int = 3) -> list:
    """Carpetas de cache dentro de `root`, sin entrar en enlaces.

    Se acota la profundidad: un `rglob('*')` sobre el perfil de un Chromium recorre
    decenas de miles de entradas cada vez que se cierra un clon.
    """
    out = []

    def walk(folder, depth):
        if depth > max_depth:
            return
        try:
            entries = list(folder.iterdir())
        except OSError:
            return
        for e in entries:
            try:
                if not e.is_dir() or links.is_link(e):
                    continue
                if e.name.lower() in names:
                    out.append(e)
                else:
                    walk(e, depth + 1)
            except OSError:
                continue

    walk(root, 0)
    return out


def _chromium_profiles(profile_root) -> list:
    """Subcarpetas de perfil de un Chromium: Default, Profile 1, Profile 2..."""
    try:
        if not profile_root.is_dir():
            return []
        return [d for d in profile_root.iterdir()
                if d.is_dir() and (d.name == "Default" or d.name.startswith("Profile "))]
    except OSError:
        return []


class Manager:
    def __init__(self) -> None:
        self.store = CloneStore()
        self.templates = TemplateStore()
        self.profiles = ProfileStore()
        self._procs: dict[str, subprocess.Popen] = {}
        # Diagnostico y avisos del ultimo arranque, por clon. Los rellena el hilo
        # que vigila el arranque y los consume la UI cuando pregunta.
        self._messages: dict[str, str] = {}
        self._notes: dict[str, list[str]] = {}
        # Procesos adicionales de un mismo clon (reaperturas que no cedieron a la
        # instancia viva). Se rastrean para poder detenerlos.
        self._extra: dict[str, list] = {}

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
        # El icono se saca del ejecutable REAL: si se saca del stub o del Update.exe
        # de Squirrel, el clon acaba con el icono del actualizador o sin ninguno.
        clone.icon = self._icon_for(clone.target)
        logs.log("create", clone.target, clone.name)
        return self.store.add(clone)

    @staticmethod
    def _icon_for(target: str) -> str | None:
        from . import target as target_mod
        return icons.extract_exe_icon(target_mod.resolve_exe(target))

    def add_clone(self, clone: Clone) -> Clone:
        if not clone.icon or not Path(clone.icon).exists():
            clone.icon = self._icon_for(clone.target)
        return self.store.add(clone)

    def save(self, clone: Clone) -> None:
        # `strategies.resolve` esta cacheada por ruta y toca el disco. Si el usuario
        # acaba de reubicar la app, la estrategia vieja seguiria en la cache.
        strategies.forget_cached()
        # Un icono cacheado que ya no existe (config importada de otra maquina,
        # copia restaurada) dejaba la tarjeta con el avatar de letra para siempre.
        if not clone.icon or not Path(clone.icon).exists():
            clone.icon = self._icon_for(clone.target)
        self.store.update(clone)

    # --- duplicar -----------------------------------------------------------
    def suggest_name(self, base: str) -> str:
        """Siguiente nombre libre a partir de `base` («Cuenta 4» -> «Cuenta 5»)."""
        from . import duplicate as dup
        return dup.suggest_name(base, self.store.names())

    def suggest_names(self, base: str, count: int) -> list[str]:
        from . import duplicate as dup
        return dup.suggest_names(base, self.store.names(), count)

    def session_estimate(self, clone: Clone, include_cache: bool = False) -> tuple[int, float]:
        """(archivos, MB) que ocuparia copiar la sesion de este clon."""
        from . import duplicate as dup
        n, size = dup.estimate(clone.id, include_cache)
        return n, round(size / (1024 * 1024), 1)

    def can_copy_session(self, clone: Clone) -> tuple[bool, str]:
        """(se_puede, motivo) para copiar la sesion de `clone` a otro clon.

        Copiar la carpeta de una app en marcha da bases SQLite a medio escribir:
        el clon nuevo arrancaria con una sesion corrupta y sin explicacion. Pero la
        pregunta correcta es si ESTE perfil esta abierto, no si la app lo esta: con
        `_app_still_alive` no se podria duplicar un clon de Chrome mientras tienes
        tu Chrome normal abierto, que no tiene nada que ver. Se combinan el PID
        rastreado y el cerrojo del propio perfil (`duplicate.profile_in_use`).
        """
        from . import duplicate as dup
        from .i18n import tr
        if self.is_running(clone.id) or dup.profile_in_use(clone.id):
            return False, tr("«{name}» esta abierta. Cierrala para poder copiar su "
                             "sesion sin dejarla a medias.").format(name=clone.name)
        if not dup.has_session(clone.id):
            return False, tr("«{name}» todavia no tiene sesion que copiar: abrela, "
                             "inicia sesion una vez y vuelve a duplicarla.").format(
                                 name=clone.name)
        return True, ""

    def session_risk(self, clone: Clone) -> str:
        """Aviso (no bloqueo) si la copia podria salir a medias. "" si no lo hay.

        Caso real: el clon cedio a una instancia viva y su PID rastreado murio, asi
        que `is_running` dice que no y el perfil sigue escribiendose. No se puede
        confirmar, pero si hay procesos de esa app conviene decirlo antes de copiar.
        """
        from .i18n import tr
        if self._app_still_alive(clone):
            return tr("Hay procesos de esta app en marcha. Si alguno es este clon, "
                      "cierralo antes de copiar o la sesion puede salir a medias.")
        return ""

    def duplicate(self, clone: Clone, name: str | None = None, copies: int = 1,
                  copy_session: bool = False, include_cache: bool = False,
                  accent: str | None = None, shortcuts_too: bool | None = None,
                  names: list[str] | None = None,
                  on_progress=None, cancel=None) -> list[Clone]:
        """Duplica un clon `copies` veces. Devuelve los clones creados.

        Con `copy_session=True` el duplicado nace con la sesion del original ya
        dentro: abre la app y ya esta dentro de la misma cuenta, sin volver a
        iniciar sesion. Es el caso que la gente pide de verdad al «duplicar», y el
        que antes habia que hacer a mano copiando carpetas (y salia mal, porque
        los cerrojos de instancia unica viajaban en la copia).

        `on_progress(indice_clon, total_clones, hechos, total_archivos)` sirve para
        pintar una barra; `cancel` es un `threading.Event` que la detiene.
        """
        from . import duplicate as dup

        if names:
            names = [str(n).strip() for n in names if str(n).strip()]
        if not names:
            copies = max(1, int(copies))
            names = ([name.strip()] if (name and copies == 1)
                     else self.suggest_names(name or clone.name, copies))
        copies = len(names)
        out: list[Clone] = []
        for i, nm in enumerate(names):
            if cancel is not None and cancel.is_set():
                break
            new = self.store.duplicate(clone.id, name=nm,
                                       accent=accent if copies == 1 else None)
            if not new:
                break
            if copy_session:
                def prog(done, total, _n, _i=i):
                    if on_progress:
                        on_progress(_i, len(names), done, total)
                rep = dup.copy_profile(clone.id, new.id, include_cache=include_cache,
                                       on_progress=prog, cancel=cancel)
                new.session_copied = rep.files > 0 and not rep.cancelled
                new.last_size_mb = -1.0
                logs.log("duplicate_session", f"{rep.files} files / {rep.mb} MB", new.name)
            if shortcuts_too is not None:
                new.desktop_shortcut = bool(shortcuts_too)
                new.start_menu = new.startup = False
            self.store.update(new)
            if new.desktop_shortcut or new.start_menu or new.startup:
                try:
                    self.sync_all_shortcuts(new)
                except Exception:      # un .lnk fallido no invalida el duplicado
                    pass
            logs.log("duplicate", clone.name, new.name)
            out.append(new)
            # Tic por clon terminado: sin esto la barra se quedaba a cero cuando no
            # habia sesion que copiar (no se llamaba a on_progress ni una vez).
            if on_progress:
                on_progress(i + 1, copies, 0, 0)
        return out

    def copy_session_into(self, src: Clone, dst: Clone, include_cache: bool = False,
                          on_progress=None, cancel=None):
        """Reemplaza la sesion de `dst` por una copia de la de `src`.

        Los dos clones tienen que estar cerrados: el origen para que la copia no
        salga a medias, y el destino porque su carpeta se borra antes de escribir.
        """
        from . import duplicate as dup
        from .i18n import tr
        if src.id == dst.id:
            raise ValueError(tr("El origen y el destino son el mismo clon."))
        ok, why = self.can_copy_session(src)
        if not ok:
            raise ValueError(why)
        if self.is_running(dst.id) or dup.profile_in_use(dst.id):
            raise ValueError(tr("«{name}» esta abierta. Cierrala antes de "
                                "sobrescribir su sesion.").format(name=dst.name))
        dup.clear_profile(dst.id)
        rep = dup.copy_profile(src.id, dst.id, include_cache=include_cache,
                               on_progress=on_progress, cancel=cancel)
        dst.session_copied = rep.files > 0 and not rep.cancelled
        dst.last_size_mb = -1.0
        self.store.update(dst)
        logs.log("copy_session", f"{src.name} -> {dst.name}", f"{rep.files} / {rep.mb} MB")
        return rep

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
            # taskkill vuelve antes de que el proceso muera de verdad. Sin esperar,
            # el movimiento a la papelera choca con los archivos aun bloqueados.
            self._await_exit(clone)
        self._procs.pop(clone.id, None)
        self._messages.pop(clone.id, None)
        self._notes.pop(clone.id, None)
        shortcuts.remove(clone.shortcut_path)
        shortcuts.remove(clone.start_menu_path)
        shortcuts.remove(clone.startup_path)
        # Una tarea programada que sobrevive al clon lanza un error cada dia a su hora.
        schedule.unschedule_clone(clone.id)
        logs.log("delete", clone.target, clone.name)
        if to_trash:
            moved = trash.send_to_trash(asdict(clone))
            # el perfil ya se movio a la papelera; si no se pudo, se conservo intacto
            self.store.remove(clone.id, delete_data=False)
            if not moved:
                logs.log("trash_incomplete", clone.target, clone.name)
        else:
            self.store.remove(clone.id, delete_data=delete_data)

    @staticmethod
    def _await_exit(clone: Clone, seconds: float = 4.0) -> None:
        """Espera a que el proceso del clon desaparezca de verdad."""
        import time
        pid = clone.last_pid
        if not pid:
            return
        waited = 0.0
        while waited < seconds and winproc.pid_alive(pid):
            time.sleep(0.2)
            waited += 0.2

    # --- papelera ---
    def trash_list(self) -> list[dict]:
        return trash.list_trash()

    def trash_restore(self, clone_id: str) -> Clone | None:
        data = trash.restore(clone_id)
        if not data:
            return None
        kwargs = {k: data[k] for k in Clone.__dataclass_fields__ if k in data}
        clone = Clone(**kwargs)
        clone.icon = self._icon_for(clone.target)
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
        prev_target = clone.target
        if self.needs_password(clone):
            launcher.launch_as_account(clone, clone.run_account, password or "")
            self._procs.pop(clone.id, None)
        else:
            outcome = launcher.launch(clone, full_sandbox=full_sandbox)
            if already:
                # Relanzar un clon ya abierto: los navegadores/Electron hacen
                # "handoff" a la instancia viva y este proceso muere al instante.
                # No sobrescribir el rastreo, o el poll creeria que se cerro y
                # (si es efimero) borraria la sesion mientras la app sigue abierta.
                clone.last_pid = prev_pid
                # Pero el proceso recien lanzado hay que seguirlo igual: si NO cede
                # y se queda vivo (la app si admitia otra instancia), antes quedaba
                # huerfano y ni 'Detener' ni 'Cerrar todos' lo alcanzaban.
                self._extra.setdefault(clone.id, []).append(outcome)
                self._watch(clone, outcome)
            else:
                if outcome.proc is not None:
                    self._procs[clone.id] = outcome.proc
                else:
                    # Activada por AUMID: no hay objeto de proceso, solo el PID.
                    self._procs.pop(clone.id, None)
                self._watch(clone, outcome)
            # Si el destino se reapunto (stub de Squirrel, version nueva), el icono
            # cacheado era del ejecutable viejo: hay que rehacerlo.
            if clone.target != prev_target:
                self.refresh_icon(clone)
            if outcome.warnings:
                self._notes[clone.id] = outcome.warnings
        clone.usage_count = (clone.usage_count or 0) + 1
        clone.launched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        logs.log("launch", getattr(clone, "launch_mode", "normal"), clone.name)
        self.store.update(clone)

    def _watch(self, clone: Clone, outcome) -> None:
        """Vigila el arranque en segundo plano y guarda el diagnostico.

        No se espera en el hilo de la interfaz: un clon que tarda en abrirse
        congelaria la ventana. La UI recoge el resultado con `check_launch()` unos
        segundos despues, que es cuando ya se sabe si la app se mantuvo abierta.
        """
        if outcome.message:
            self._messages[clone.id] = outcome.message
            return

        def work():
            try:
                msg = launcher.watch_outcome(clone, outcome)
            except Exception:
                return
            if msg:
                self._messages[clone.id] = msg

        threading.Thread(target=work, daemon=True).start()

    def launch_notes(self, clone: Clone) -> list[str]:
        """Avisos del ultimo lanzamiento. Se consumen una vez (no se repiten)."""
        return self._notes.pop(clone.id, [])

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
        """Diagnostico del ultimo arranque, o None si fue bien. Se consume una vez.

        Antes esto solo miraba `poll()` y descartaba el codigo 0, con lo que el caso
        mas comun de todos —la app cede a una instancia ya abierta y sale con 0— se
        veia como exito y el clon simplemente no aparecia. Ahora el veredicto lo
        calcula `health` con el codigo de salida y con los procesos vivos.
        """
        return self._messages.pop(clone.id, None)

    def repair(self, clone: Clone) -> list[str]:
        """Revisa y arregla un clon. Devuelve la lista de lo que hizo, para mostrarla.

        Reune en una sola accion los tres fallos que mas se notaban: el clon que no
        abre porque su ruta apunta a un lanzador o a una version que ya no existe, el
        icono que no es el de la app, y el acceso directo que quedo desfasado.
        """
        from . import target as target_mod
        from .i18n import tr

        done: list[str] = []
        strategies.forget_cached()

        res = target_mod.resolve(clone.target)
        if not res.exists:
            done.append(tr("No se encuentra el ejecutable de la app. Usa «Reubicar "
                           "app» y elige el .exe otra vez."))
            return done
        if res.changed:
            clone.target = res.exe
            done.append(tr("Ruta corregida: ahora apunta al ejecutable real de la app "
                           "({reason}).").format(reason=res.reason))

        aviso = target_mod.looks_like_launcher(res.exe)
        if aviso:
            done.append(aviso)

        before = clone.icon
        clone.icon = self._icon_for(clone.target)
        if clone.icon and clone.icon != before:
            done.append(tr("Icono vuelto a extraer de la app."))
        elif not clone.icon:
            done.append(tr("No se pudo sacar el icono de la app; se usara el avatar "
                           "con su inicial."))

        if clone.shortcut_path or clone.start_menu_path or clone.startup_path:
            self.sync_all_shortcuts(clone)
            done.append(tr("Accesos directos regenerados con el icono correcto."))

        done.append(tr("Metodo de aislamiento: {name}.").format(name=clone.strategy.name))
        if res.packaged:
            done.append(tr("Es una app de la Microsoft Store: se abrira por su "
                           "identidad de paquete para no perder capacidades."))

        st, why = verify.state(clone)
        if st == verify.SHARED:
            done.append(tr("Atencion: {why}").format(why=why))

        self.store.update(clone)
        logs.log("repair", clone.target, clone.name)
        return done

    def refresh_icon(self, clone: Clone) -> None:
        """Vuelve a extraer el icono del destino actual y lo persiste."""
        from . import target as target_mod
        exe = target_mod.resolve_exe(clone.target)
        icons.invalidate(exe)
        strategies.forget_cached()
        clone.icon = icons.extract_exe_icon(exe)
        self.store.update(clone)
        # Los accesos directos llevan el icono dentro: hay que regenerarlos.
        if clone.shortcut_path or clone.start_menu_path or clone.startup_path:
            self.sync_all_shortcuts(clone)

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
        # Y los procesos extra de las reaperturas que no cedieron: sin esto,
        # 'Detener' cerraba una ventana del clon y dejaba las demas abiertas.
        for extra in self._extra.pop(clone.id, []):
            other = getattr(extra, "pid", None)
            if other and other != pid:
                winproc.terminate(other)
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
        wipes = clone.ephemeral or clone.on_close == "wipe_session"
        # En modo "otra cuenta de Windows" no se puede saber si la app sigue viva:
        # los procesos de otra cuenta no se pueden consultar desde aqui. Borrar la
        # sesion a ciegas ahi seria destruir datos en uso, asi que no se borra.
        if (wipes or clone.on_close == "wipe_cache") and self.needs_password(clone):
            logs.log("wipe_skipped_account", clone.target, clone.name)
            self.store.update(clone)
            return
        if (wipes or clone.on_close == "wipe_cache") and self._app_still_alive(clone):
            # Salvavidas contra la peor perdida de datos posible: creer que el clon
            # se cerro y borrarle la sesion con la app abierta delante. Pasa cuando
            # el proceso rastreado muere pero la app sigue viva (un stub que relanza,
            # una cesion a otra instancia). Si queda algun proceso de esa app, no se
            # toca nada. Puede quedarse una sesion efimera sin borrar si tienes la
            # app original abierta: preferible a destruir datos en uso.
            logs.log("wipe_skipped", clone.target, clone.name)
            self.store.update(clone)
            return
        if wipes:
            self.store.wipe_profile(clone.id)
        elif clone.on_close == "wipe_cache":
            self.clear_cache(clone)
        self.store.update(clone)

    def _app_still_alive(self, clone: Clone) -> bool:
        """True si queda algun proceso del ejecutable de este clon en marcha."""
        try:
            return bool(winproc.pids_for_image(clone.target))
        except Exception:
            return True          # ante la duda, NO borrar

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

    # --- ventanas de los clones (AppCloner Plus) ---
    def running_windows(self, clone_ids=None) -> tuple[list, list]:
        """(pares (clon, ventana), clones abiertos sin ventana localizable).

        En el orden manual de los clones, para que al organizar cada uno caiga
        siempre en la misma casilla. Un clon puede estar abierto y no tener
        ventana que encontrar: cedio a otra instancia, o la app pinta su ventana
        desde otro proceso que el que se lanzo.
        """
        wanted = None if clone_ids is None else set(clone_ids)
        found, missing = [], []
        for c in sorted(list(self.clones), key=lambda c: c.position):
            if wanted is not None and c.id not in wanted:
                continue
            if not self.is_running(c.id):
                continue
            hwnd = winextra.window_of_pid(c.last_pid)
            if hwnd:
                found.append((c, hwnd))
            else:
                missing.append(c)
        return found, missing

    def tile_windows(self, monitor: int = 0, layout: str = "grid",
                     clone_ids=None) -> tuple[int, int]:
        """Organiza en mosaico las ventanas de los clones abiertos.

        Devuelve (ventanas colocadas, clones abiertos que no se pudieron colocar).
        """
        from . import tiling
        found, missing = self.running_windows(clone_ids)
        area = winextra.work_area(monitor)
        if not found or area is None:
            return 0, len(missing)
        placed = tiling.arrange([hwnd for _c, hwnd in found], area, layout)
        logs.log("tile", f"{placed} / {layout}")
        return placed, len(missing) + (len(found) - placed)

    def focus_clone(self, clone: Clone) -> bool:
        """Trae al frente la ventana de un clon abierto. False si no se pudo."""
        if not self.is_running(clone.id):
            return False
        hwnd = winextra.window_of_pid(clone.last_pid)
        return bool(hwnd) and winextra.focus_window(hwnd)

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

    # Nombres de carpeta que es seguro borrar dentro de AppData/Local. Se quitaron
    # 'service worker' y 'cachestorage': suenan a cache pero guardan el registro de
    # los service workers y el almacen de las apps web, y borrarlos desloguea de las
    # PWA y pierde datos offline. Aqui solo entra lo que se regenera solo.
    _CACHE_NAMES = {"cache", "code cache", "gpucache", "shadercache",
                    "grshadercache", "dawncache", "crashdumps", "crashpad"}

    def clear_cache(self, clone: Clone) -> int:
        """Borra carpetas de cache tipicas dentro del perfil. Devuelve MB liberados.

        NO borra AppData/Local entero: para clones nativos esa carpeta es el
        almacen de datos persistente (SQLite, IndexedDB, tokens), no cache, y
        borrarla al cerrar destruiria la sesion.

        Tampoco se toca nada con el clon abierto: vaciarle la cache a un Chromium en
        marcha le corrompe el perfil.
        """
        import shutil
        if self.is_running(clone.id) or self._app_still_alive(clone):
            return 0
        freed = 0
        root = clone.profile_dir
        # Chromium numera los perfiles (Default, Profile 1...) y ademas guarda cache
        # fuera de Default: apuntar solo a 'Default' dejaba casi todo sin limpiar.
        targets = [root / "Temp"]
        prof = root / "profile"
        for sub in ("Cache", "Code Cache", "GPUCache", "ShaderCache", "GrShaderCache",
                    "DawnCache", "component_crx_cache"):
            targets.append(prof / sub)
            for prof_dir in _chromium_profiles(prof):
                targets.append(prof_dir / sub)
        # Ademas, subcarpetas *cache* conocidas dentro de AppData/Local (un nivel).
        local = root / "AppData" / "Local"
        if local.exists():
            try:
                for app_dir in local.iterdir():
                    # Nunca entrar en un junction: apunta a la instalacion REAL de la
                    # app y ahi dentro no hay cache del clon que limpiar.
                    if not app_dir.is_dir() or links.is_link(app_dir):
                        continue
                    for sub in _cache_dirs_under(app_dir, self._CACHE_NAMES):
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
            c.icon = self._icon_for(c.target)   # el del zip era de la otra maquina
            self.store.update(c)
            logs.log("restore", str(path), c.name)
        return c

    # --- plantillas ---
    def create_from_template(self, template: Template, name: str) -> Clone:
        clone = clone_from_template(template, name)
        clone.icon = self._icon_for(clone.target)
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
