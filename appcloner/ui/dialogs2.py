"""Dialogos secundarios: preferencias, asistente, papelera, plantillas,
perfiles de arranque, registro de eventos y ayuda."""
from __future__ import annotations

import customtkinter as ctk

from ..core.i18n import tr
from . import theme
from .dialogs import ModalBase, _check, _entry, _ghost, _label, _menu, _primary, _section, alert, ask


# --------------------------------------------------------- preferencias ----
class PreferencesDialog(ModalBase):
    def __init__(self, master, app):
        super().__init__(master, tr("Preferencias"), 560, 720)
        self.app = app
        self.s = app.settings
        ctk.CTkLabel(self, text=tr("Preferencias"), font=theme.font(20, "bold"),
                     text_color=theme.TEXT).pack(anchor="w", padx=28, pady=(22, 10))
        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16)
        px = {"padx": 12}

        _section(body, tr("Accesibilidad")).pack(anchor="w", pady=(4, 4), **px)
        _label(body, tr("Tamano de la interfaz")).pack(anchor="w", **px)
        self.scale = _menu(body, ["80%", "90%", "100%", "110%", "125%", "150%"],
                           f"{int(float(self.s.get('ui_scale')) * 100)}%")
        self.scale.pack(fill="x", **px)
        self.hc = _check(body, tr("Alto contraste")); self.hc.pack(anchor="w", pady=(8, 2), **px)
        if self.s.get("high_contrast"):
            self.hc.select()
        self.rm = _check(body, tr("Reducir animaciones")); self.rm.pack(anchor="w", pady=(2, 2), **px)
        if self.s.get("reduce_motion"):
            self.rm.select()
        self.acc = _check(body, tr("Usar el color de acento de Windows")); self.acc.pack(anchor="w", pady=(2, 8), **px)
        if self.s.get("accent_from_windows"):
            self.acc.select()

        _section(body, tr("General")).pack(anchor="w", pady=(8, 4), **px)
        self.notif = _check(body, tr("Notificaciones de Windows")); self.notif.pack(anchor="w", pady=(2, 2), **px)
        if self.s.get("notifications"):
            self.notif.select()
        self.tray = _check(body, tr("Al cerrar la ventana, minimizar a la bandeja")); self.tray.pack(anchor="w", pady=(2, 2), **px)
        if self.s.get("minimize_to_tray"):
            self.tray.select()
        self.upd = _check(body, tr("Comprobar actualizaciones al arrancar")); self.upd.pack(anchor="w", pady=(2, 2), **px)
        if self.s.get("check_updates"):
            self.upd.select()
        self.autoupd = _check(body, tr("Instalar las actualizaciones automaticamente"))
        self.autoupd.pack(anchor="w", pady=(2, 0), **px)
        if self.s.get("auto_update"):
            self.autoupd.select()
        from ..core import selfupdate
        can, why = selfupdate.can_self_update()
        nota = (tr("Se descarga y se comprueba su SHA256; se instala al cerrar la app.")
                if can else why)
        ctk.CTkLabel(body, text=nota, font=theme.font(11),
                     text_color=theme.MUTED if can else theme.AMBER, anchor="w",
                     justify="left", wraplength=470).pack(anchor="w", padx=(34, 12),
                                                          pady=(0, 6))
        self.cdel = _check(body, tr("Pedir confirmacion al eliminar")); self.cdel.pack(anchor="w", pady=(2, 2), **px)
        if self.s.get("confirm_delete"):
            self.cdel.select()
        self.ctxm = _check(body, tr("Menu 'Clonar con AppCloner' en el Explorador")); self.ctxm.pack(anchor="w", pady=(2, 8), **px)
        if self.s.get("context_menu"):
            self.ctxm.select()

        _label(body, tr("Dias en la papelera antes de borrar")).pack(anchor="w", **px)
        self.trash = _entry(body, "30"); self.trash.insert(0, str(self.s.get("trash_days")))
        self.trash.pack(fill="x", pady=(4, 8), **px)

        _section(body, tr("Seguridad")).pack(anchor="w", pady=(8, 4), **px)
        from ..core import security
        pin_txt = tr("Cambiar PIN") if security.has_pin() else tr("Establecer PIN")
        row = ctk.CTkFrame(body, fg_color="transparent"); row.pack(fill="x", **px)
        ctk.CTkButton(row, text=pin_txt, height=34, fg_color=theme.INPUT, hover_color=theme.CARD_HOVER,
                      text_color=theme.TEXT, border_width=1, border_color=theme.STROKE,
                      command=self._set_pin).pack(side="left")
        if security.has_pin():
            ctk.CTkButton(row, text=tr("Quitar PIN"), height=34, fg_color=theme.INPUT,
                          hover_color=theme.RED_SOFT, text_color=theme.RED, border_width=1,
                          border_color=theme.STROKE, command=self._clear_pin).pack(side="left", padx=(8, 0))

        _section(body, tr("Herramientas")).pack(anchor="w", pady=(10, 4), **px)
        for label, cmd in [(tr("Papelera"), app.open_trash), (tr("Registro de eventos"), app.open_log),
                           (tr("Plantillas"), app.open_templates), (tr("Perfiles de arranque"), app.open_profiles),
                           (tr("Ayuda"), app.open_help)]:
            ctk.CTkButton(body, text=label, height=34, anchor="w", fg_color="transparent",
                          hover_color=theme.CARD_HOVER, text_color=theme.TEXT, font=theme.font(12),
                          command=lambda c=cmd: (self._close(), c())).pack(fill="x", padx=12, pady=1)

        actions = ctk.CTkFrame(self, fg_color="transparent"); actions.pack(fill="x", padx=28, pady=16)
        _ghost(actions, tr("Cancelar"), self._close).pack(side="right")
        _primary(actions, tr("Guardar"), self._save).pack(side="right", padx=(0, 10))

    def _set_pin(self):
        from ..core import security
        from .dialogs import prompt
        p = prompt(self, tr("PIN"), tr("Escribe un PIN numerico."), secret=True)
        if p:
            security.set_pin(p)
            alert(self, tr("Listo"), tr("PIN guardado."))

    def _clear_pin(self):
        from ..core import security
        security.clear_pin()
        alert(self, tr("Listo"), tr("PIN eliminado."))

    def _save(self):
        try:
            self.s.set("ui_scale", int(self.scale.get().rstrip("%")) / 100)
        except ValueError:
            pass
        self.s.set("high_contrast", bool(self.hc.get()))
        self.s.set("reduce_motion", bool(self.rm.get()))
        self.s.set("accent_from_windows", bool(self.acc.get()))
        self.s.set("notifications", bool(self.notif.get()))
        self.s.set("minimize_to_tray", bool(self.tray.get()))
        self.s.set("check_updates", bool(self.upd.get()))
        self.s.set("auto_update", bool(self.autoupd.get()))
        self.s.set("confirm_delete", bool(self.cdel.get()))
        try:
            self.s.set("trash_days", max(0, int(self.trash.get() or "30")))
        except ValueError:
            pass
        want_ctx = bool(self.ctxm.get())
        if want_ctx != bool(self.s.get("context_menu")):
            from ..core import contextmenu
            (contextmenu.register if want_ctx else contextmenu.unregister)()
            self.s.set("context_menu", want_ctx)
        self._close()
        self.app.apply_preferences()


# ------------------------------------------------------------- asistente ----
class WizardDialog(ModalBase):
    def __init__(self, master, app, suggestions: list[dict]):
        super().__init__(master, tr("Bienvenido a AppCloner"), 520, 560)
        self.app = app
        self.result: list[dict] = []
        logo = app.image_logo(64)
        if logo:
            ctk.CTkLabel(self, text="", image=logo).pack(pady=(26, 8))
        ctk.CTkLabel(self, text=tr("Bienvenido a AppCloner"), font=theme.font(22, "bold"),
                     text_color=theme.TEXT).pack()
        ctk.CTkLabel(self, text=tr("Clona una app para usar varias cuentas a la vez.\n"
                                   "Detectamos estas apps; marca las que quieras clonar:"),
                     font=theme.font(12), text_color=theme.MUTED, justify="center").pack(pady=(6, 12))
        self.list = ctk.CTkScrollableFrame(self, fg_color=theme.CARD, corner_radius=10,
                                           border_width=1, border_color=theme.STROKE)
        self.list.pack(fill="both", expand=True, padx=28)
        self._checks = []
        if suggestions:
            for a in suggestions[:14]:
                c = _check(self.list, a["name"]); c.pack(anchor="w", padx=12, pady=4)
                self._checks.append((c, a))
        else:
            ctk.CTkLabel(self.list, text=tr("No detectamos apps conocidas. Puedes crear un "
                                            "clon a mano cuando quieras."),
                         font=theme.font(12), text_color=theme.MUTED, wraplength=380).pack(pady=20)
        actions = ctk.CTkFrame(self, fg_color="transparent"); actions.pack(fill="x", padx=28, pady=16)
        _ghost(actions, tr("Ahora no"), self._skip).pack(side="right")
        _primary(actions, tr("Crear seleccionados"), self._create).pack(side="right", padx=(0, 10))

    def _create(self):
        self.result = [a for c, a in self._checks if c.get()]
        self._close()

    def _skip(self):
        self.result = []
        self._close()


# -------------------------------------------------------------- papelera ----
class TrashDialog(ModalBase):
    def __init__(self, master, app):
        super().__init__(master, tr("Papelera"), 520, 560)
        self.app = app
        ctk.CTkLabel(self, text=tr("Papelera"), font=theme.font(20, "bold"),
                     text_color=theme.TEXT).pack(anchor="w", padx=28, pady=(22, 2))
        ctk.CTkLabel(self, text=tr("Clones eliminados. Puedes restaurarlos o borrarlos definitivamente."),
                     font=theme.font(12), text_color=theme.MUTED, wraplength=440,
                     justify="left").pack(anchor="w", padx=28, pady=(0, 12))
        self.list = ctk.CTkScrollableFrame(self, fg_color=theme.CARD, corner_radius=10,
                                           border_width=1, border_color=theme.STROKE)
        self.list.pack(fill="both", expand=True, padx=28, pady=(0, 12))
        _ghost(self, tr("Cerrar"), self._close).pack(anchor="e", padx=28, pady=(0, 16))
        self._render()

    def _render(self):
        for w in self.list.winfo_children():
            w.destroy()
        items = self.app.manager.trash_list()
        if not items:
            ctk.CTkLabel(self.list, text=tr("La papelera esta vacia."), font=theme.font(12),
                         text_color=theme.MUTED).pack(pady=20)
            return
        for meta in items:
            c = meta.get("clone", {})
            r = ctk.CTkFrame(self.list, fg_color="transparent"); r.pack(fill="x", padx=6, pady=3)
            ctk.CTkLabel(r, text=c.get("name", "?"), font=theme.font(13), text_color=theme.TEXT,
                         anchor="w").pack(side="left", fill="x", expand=True)
            ctk.CTkButton(r, text=tr("Eliminar"), width=80, height=30, fg_color=theme.INPUT,
                          hover_color=theme.RED_SOFT, text_color=theme.RED, border_width=1,
                          border_color=theme.STROKE, font=theme.font(11),
                          command=lambda cid=c.get("id"): self._delete(cid)).pack(side="right")
            ctk.CTkButton(r, text=tr("Restaurar"), width=90, height=30, fg_color=theme.ACCENT,
                          hover_color=theme.ACCENT_HOVER, text_color=theme.ON_ACCENT, font=theme.font(11),
                          command=lambda cid=c.get("id"): self._restore(cid)).pack(side="right", padx=(0, 6))

    def _restore(self, cid):
        self.app.manager.trash_restore(cid)
        self.app.refresh()
        self._render()

    def _delete(self, cid):
        # La papelera es la ultima red de seguridad: este borrado es irreversible
        # (perfil, sesion y contrasenas guardadas), asi que siempre se confirma,
        # aunque el usuario haya desactivado la confirmacion general.
        if not ask(self, tr("Eliminar definitivamente"),
                   tr("Esto borra el clon y su sesion para siempre, sin poder recuperarlo. "
                      "¿Continuar?"), ok_text=tr("Eliminar"), danger=True):
            return
        from ..core import trash
        trash.delete_forever(cid)
        self._render()


# ------------------------------------------------------------ plantillas ----
class TemplatesDialog(ModalBase):
    def __init__(self, master, app):
        super().__init__(master, tr("Plantillas"), 520, 560)
        self.app = app
        ctk.CTkLabel(self, text=tr("Plantillas"), font=theme.font(20, "bold"),
                     text_color=theme.TEXT).pack(anchor="w", padx=28, pady=(22, 2))
        ctk.CTkLabel(self, text=tr("Define una configuracion base y crea clones desde ella."),
                     font=theme.font(12), text_color=theme.MUTED, wraplength=440,
                     justify="left").pack(anchor="w", padx=28, pady=(0, 10))
        ctk.CTkButton(self, text=tr("+  Nueva plantilla"), height=36, fg_color=theme.INPUT,
                      hover_color=theme.CARD_HOVER, text_color=theme.TEXT, border_width=1,
                      border_color=theme.STROKE, command=self._new).pack(fill="x", padx=28)
        self.list = ctk.CTkScrollableFrame(self, fg_color=theme.CARD, corner_radius=10,
                                           border_width=1, border_color=theme.STROKE)
        self.list.pack(fill="both", expand=True, padx=28, pady=12)
        _ghost(self, tr("Cerrar"), self._close).pack(anchor="e", padx=28, pady=(0, 16))
        self._render()

    def _render(self):
        for w in self.list.winfo_children():
            w.destroy()
        temps = self.app.manager.templates.templates
        if not temps:
            ctk.CTkLabel(self.list, text=tr("Aun no hay plantillas."), font=theme.font(12),
                         text_color=theme.MUTED).pack(pady=20)
            return
        for t in temps:
            r = ctk.CTkFrame(self.list, fg_color="transparent"); r.pack(fill="x", padx=6, pady=3)
            box = ctk.CTkFrame(r, fg_color="transparent"); box.pack(side="left", fill="x", expand=True)
            ctk.CTkLabel(box, text=t.name, font=theme.font(13, "bold"), text_color=theme.TEXT,
                         anchor="w").pack(fill="x")
            import os
            ctk.CTkLabel(box, text=os.path.basename(t.target) or "-", font=theme.font(11),
                         text_color=theme.MUTED, anchor="w").pack(fill="x")
            ctk.CTkButton(r, text=tr("Eliminar"), width=70, height=30, fg_color=theme.INPUT,
                          hover_color=theme.RED_SOFT, text_color=theme.RED, border_width=1,
                          border_color=theme.STROKE, font=theme.font(11),
                          command=lambda tid=t.id: self._del(tid)).pack(side="right")
            ctk.CTkButton(r, text=tr("Usar"), width=70, height=30, fg_color=theme.ACCENT,
                          hover_color=theme.ACCENT_HOVER, text_color=theme.ON_ACCENT, font=theme.font(11),
                          command=lambda tt=t: self._use(tt)).pack(side="right", padx=(0, 6))

    def _new(self):
        from .dialogs import CloneDialog
        dlg = CloneDialog(self)
        self.wait_window(dlg)
        if dlg.result:
            r = dlg.result
            from ..core.templates import Template
            t = Template.new(r["name"], target=r["target"], args=r["args"], accent=r["accent"],
                             tags=r["tags"], extra_env=r["extra_env"], launch_mode=r["launch_mode"],
                             sandbox_box=r["sandbox_box"], full_sandbox=r["full_sandbox"],
                             proxy=r["proxy"], user_agent=r["user_agent"],
                             desktop_shortcut=r["desktop_shortcut"], notes=r["notes"])
            self.app.manager.templates.add(t)
            self._render()

    def _use(self, t):
        from .dialogs import prompt
        name = prompt(self, tr("Nombre del clon"), tr("Nombre para el nuevo clon:"),
                      placeholder=t.name)
        if name:
            self.app.manager.create_from_template(t, name)
            self.app.refresh()
            alert(self, tr("Listo"), tr("Clon creado desde la plantilla."))

    def _del(self, tid):
        self.app.manager.templates.remove(tid)
        self._render()


# ------------------------------------------------- perfiles de arranque ----
class ProfilesDialog(ModalBase):
    def __init__(self, master, app):
        super().__init__(master, tr("Perfiles de arranque"), 520, 580)
        self.app = app
        ctk.CTkLabel(self, text=tr("Perfiles de arranque"), font=theme.font(20, "bold"),
                     text_color=theme.TEXT).pack(anchor="w", padx=28, pady=(22, 2))
        ctk.CTkLabel(self, text=tr("Grupos de clones que se abren juntos con un clic."),
                     font=theme.font(12), text_color=theme.MUTED, wraplength=440,
                     justify="left").pack(anchor="w", padx=28, pady=(0, 10))
        ctk.CTkButton(self, text=tr("+  Nuevo perfil"), height=36, fg_color=theme.INPUT,
                      hover_color=theme.CARD_HOVER, text_color=theme.TEXT, border_width=1,
                      border_color=theme.STROKE, command=self._new).pack(fill="x", padx=28)
        self.list = ctk.CTkScrollableFrame(self, fg_color=theme.CARD, corner_radius=10,
                                           border_width=1, border_color=theme.STROKE)
        self.list.pack(fill="both", expand=True, padx=28, pady=12)
        _ghost(self, tr("Cerrar"), self._close).pack(anchor="e", padx=28, pady=(0, 16))
        self._render()

    def _render(self):
        for w in self.list.winfo_children():
            w.destroy()
        profs = self.app.manager.profiles.profiles
        if not profs:
            ctk.CTkLabel(self.list, text=tr("Aun no hay perfiles."), font=theme.font(12),
                         text_color=theme.MUTED).pack(pady=20)
            return
        for p in profs:
            r = ctk.CTkFrame(self.list, fg_color="transparent"); r.pack(fill="x", padx=6, pady=3)
            ctk.CTkLabel(r, text=f"{p.name}  ({len(p.clone_ids)})", font=theme.font(13),
                         text_color=theme.TEXT, anchor="w").pack(side="left", fill="x", expand=True)
            ctk.CTkButton(r, text=tr("Eliminar"), width=70, height=30, fg_color=theme.INPUT,
                          hover_color=theme.RED_SOFT, text_color=theme.RED, border_width=1,
                          border_color=theme.STROKE, font=theme.font(11),
                          command=lambda pid=p.id: self._del(pid)).pack(side="right")
            ctk.CTkButton(r, text=tr("Editar"), width=64, height=30, fg_color=theme.INPUT,
                          hover_color=theme.CARD_HOVER, text_color=theme.TEXT, border_width=1,
                          border_color=theme.STROKE, font=theme.font(11),
                          command=lambda pp=p: self._edit(pp)).pack(side="right", padx=(0, 6))
            ctk.CTkButton(r, text=tr("Abrir"), width=64, height=30, fg_color=theme.ACCENT,
                          hover_color=theme.ACCENT_HOVER, text_color=theme.ON_ACCENT, font=theme.font(11),
                          command=lambda pp=p: self.app.run_profile(pp)).pack(side="right", padx=(0, 6))

    def _new(self):
        self._edit(None)

    def _edit(self, prof):
        dlg = _ProfileEdit(self, self.app, prof)
        self.wait_window(dlg)
        self._render()

    def _del(self, pid):
        self.app.manager.profiles.remove(pid)
        self._render()


class _ProfileEdit(ModalBase):
    def __init__(self, master, app, prof):
        super().__init__(master, tr("Perfil de arranque"), 460, 520)
        self.app = app
        self.prof = prof
        ctk.CTkLabel(self, text=tr("Perfil de arranque"), font=theme.font(18, "bold"),
                     text_color=theme.TEXT).pack(anchor="w", padx=26, pady=(20, 8))
        _label(self, tr("Nombre")).pack(anchor="w", padx=26)
        self.name = _entry(self, tr("Trabajo")); self.name.pack(fill="x", padx=26, pady=(4, 12))
        if prof:
            self.name.insert(0, prof.name)
        _label(self, tr("Clones incluidos")).pack(anchor="w", padx=26)
        self.list = ctk.CTkScrollableFrame(self, fg_color=theme.CARD, corner_radius=10,
                                           border_width=1, border_color=theme.STROKE)
        self.list.pack(fill="both", expand=True, padx=26, pady=(4, 12))
        self._checks = []
        chosen = set(prof.clone_ids) if prof else set()
        for c in app.manager.clones:
            chk = _check(self.list, c.name); chk.pack(anchor="w", padx=10, pady=3)
            if c.id in chosen:
                chk.select()
            self._checks.append((chk, c.id))
        actions = ctk.CTkFrame(self, fg_color="transparent"); actions.pack(fill="x", padx=26, pady=14)
        _ghost(actions, tr("Cancelar"), self._close).pack(side="right")
        _primary(actions, tr("Guardar"), self._save).pack(side="right", padx=(0, 10))

    def _save(self):
        from ..core.profiles import LaunchProfile
        name = self.name.get().strip()
        if not name:
            self.name.configure(border_color=theme.RED); return
        ids = [cid for chk, cid in self._checks if chk.get()]
        if self.prof:
            self.prof.name = name; self.prof.clone_ids = ids
            self.app.manager.profiles.update(self.prof)
        else:
            self.app.manager.profiles.add(LaunchProfile.new(name, ids))
        self._close()


# ------------------------------------------------------------- registro ----
class LogDialog(ModalBase):
    def __init__(self, master, app):
        super().__init__(master, tr("Registro de eventos"), 560, 540)
        ctk.CTkLabel(self, text=tr("Registro de eventos"), font=theme.font(20, "bold"),
                     text_color=theme.TEXT).pack(anchor="w", padx=28, pady=(22, 8))
        box = ctk.CTkTextbox(self, fg_color=theme.CARD, border_color=theme.STROKE, border_width=1,
                             text_color=theme.TEXT, font=("Consolas", 11))
        box.pack(fill="both", expand=True, padx=28, pady=(0, 12))
        from ..core import logs
        lines = []
        for e in logs.tail(300):
            t = e.get("t", "")[:19].replace("T", " ")
            lines.append(f"{t}  {e.get('event',''):8}  {e.get('clone','')}  {e.get('detail','')}")
        box.insert("1.0", "\n".join(lines) or tr("Sin eventos todavia."))
        box.configure(state="disabled")
        _ghost(self, tr("Cerrar"), self._close).pack(anchor="e", padx=28, pady=(0, 16))


# ---------------------------------------------------------------- ayuda ----
class HelpDialog(ModalBase):
    def __init__(self, master):
        super().__init__(master, tr("Ayuda"), 580, 620)
        ctk.CTkLabel(self, text=tr("Ayuda y preguntas frecuentes"), font=theme.font(20, "bold"),
                     text_color=theme.TEXT).pack(anchor="w", padx=28, pady=(22, 8))
        box = ctk.CTkScrollableFrame(self, fg_color="transparent")
        box.pack(fill="both", expand=True, padx=20, pady=(0, 8))
        faq = [
            (tr("¿Que es un clon?"),
             tr("Una copia virtual de una app que abre con su propio inicio de sesion, "
                "aislado. No duplica el programa; solo separa sus datos.")),
            (tr("Ya tengo un clon. ¿Como hago otro igual?"),
             tr("Con el boton de duplicar de la tarjeta, o con Ctrl+D. Puedes pedir "
                "varias copias de golpe y, si quieres, COPIAR LA SESION del original: "
                "el clon nuevo abre ya dentro de la misma cuenta, sin volver a entrar. "
                "El original tiene que estar cerrado para copiarla.")),
            (tr("¿Como paso una cuenta de un clon a otro?"),
             tr("Clic derecho en el clon que quieres cambiar, Duplicar, y ahi «Copiar "
                "aqui la sesion de otro clon». Reemplaza su sesion por la del clon "
                "que elijas; los dos tienen que estar cerrados.")),
            (tr("¿Se actualiza sola?"),
             tr("Si, el .exe portable. Comprueba si hay version nueva, la descarga "
                "en segundo plano, comprueba su SHA256 y la instala AL CERRAR "
                "AppCloner, nunca mientras la usas. Puedes apagarlo en "
                "Preferencias. Si la instalaste con winget o en Program Files no "
                "se toca sola: te dice como actualizarla.")),
            (tr("No puedo descargar el .exe. ¿Hay otra forma?"),
             tr("Si: baja el codigo (el zip «-python» de la release) y haz doble "
                "clic en AppCloner.py. Necesita Python 3.10 o mas nuevo; el resto "
                "lo instala solo, preguntandote antes. Es la via cuando el "
                "navegador o el antivirus bloquean el ejecutable.")),
            (tr("¿Hay atajos de teclado?"),
             tr("Ctrl+N nuevo clon · Ctrl+D duplicar el seleccionado · Ctrl+V crear un "
                "clon con la app que tengas copiada · Ctrl+A seleccionar todo · Ctrl+F "
                "buscar · Ctrl+Q cerrar todos · F5 refrescar · Supr a la papelera.")),
            (tr("¿Por que algunas apps no se clonan bien?"),
             tr("Las que guardan la sesion en el Registro de Windows, las de la Microsoft "
                "Store no-Electron, o las de instancia unica global (Steam, Epic). Para esas "
                "usa el modo Sandboxie o 'Otra cuenta de Windows'.")),
            (tr("¿Que pasa cuando la app se actualiza?"),
             tr("AppCloner reencuentra el .exe automaticamente (apps de Electron y de la "
                "Store). Si aun asi no abre, usa 'Reubicar app'.")),
            (tr("¿Que es AppCloner Plus?"),
             tr("Una licencia de apoyo: un pago unico que sostiene el proyecto y abre "
                "tres funciones nuevas (copias automaticas, atajos globales y "
                "organizar ventanas). Se puede probar 14 dias sin dar ningun dato. "
                "Todo lo demas es y seguira siendo gratis.")),
            (tr("¿Es seguro?"),
             tr("El aislamiento por carpeta es comodidad, no una barrera de seguridad. "
                "Para separacion real usa Sandboxie o una cuenta de Windows aparte.")),
            (tr("¿Donde estan mis datos?"),
             tr("El .exe portable los guarda en %LOCALAPPDATA%\\AppCloner (asi mover o "
                "actualizar el .exe no los borra); desde fuente, en la carpeta 'data' del "
                "proyecto. El boton 'Carpeta de datos' abre la ruta real.")),
        ]
        for q, a in faq:
            ctk.CTkLabel(box, text=q, font=theme.font(13, "bold"), text_color=theme.TEXT,
                         anchor="w", justify="left", wraplength=500).pack(fill="x", padx=10, pady=(10, 2))
            ctk.CTkLabel(box, text=a, font=theme.font(12), text_color=theme.MUTED,
                         anchor="w", justify="left", wraplength=500).pack(fill="x", padx=10)
        ctk.CTkLabel(box, text="github.com/EazyHood/AppCloner", font=theme.font(12),
                     text_color=theme.ACCENT).pack(anchor="w", padx=10, pady=(16, 0))
        _primary(self, tr("Cerrar"), self._close, width=120).pack(side="bottom", anchor="e", padx=28, pady=14)
