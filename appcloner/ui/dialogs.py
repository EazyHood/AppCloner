"""Dialogos de AppCloner (tema profesional claro/oscuro, traducibles)."""
from __future__ import annotations

import os
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk

from . import theme
from ..core import strategies
from ..core.i18n import tr
from ..core.model import Clone, ACCENTS


# ------------------------------------------------------------------- base ----
class ModalBase(ctk.CTkToplevel):
    def __init__(self, master, title: str, width: int, height: int):
        super().__init__(master)
        self.title(title)
        self.configure(fg_color=theme.BG)
        self.resizable(False, False)
        self.transient(master)
        self._center(master, width, height)
        self.after(10, self._grab)

    def _grab(self):
        try:
            self.grab_set(); self.lift(); self.focus_force()
        except Exception:
            pass

    def _center(self, master, w, h):
        master.update_idletasks()
        x = master.winfo_rootx() + (master.winfo_width() - w) // 2
        y = master.winfo_rooty() + (master.winfo_height() - h) // 2
        self.geometry(f"{w}x{h}+{max(x, 0)}+{max(y, 20)}")

    def _close(self):
        try:
            self.grab_release()
        except Exception:
            pass
        self.destroy()


def _label(master, text):
    return ctk.CTkLabel(master, text=text, font=theme.font(12, "bold"),
                        text_color=theme.MUTED, anchor="w")


def _entry(master, placeholder=""):
    return ctk.CTkEntry(master, height=38, fg_color=theme.INPUT, border_color=theme.INPUT_BORDER,
                        text_color=theme.TEXT, placeholder_text=placeholder)


def _primary(master, text, command, width=140):
    return ctk.CTkButton(master, text=text, width=width, height=40, fg_color=theme.ACCENT,
                         hover_color=theme.ACCENT_HOVER, text_color=theme.ON_ACCENT,
                         font=theme.font(13, "bold"), command=command)


def _ghost(master, text, command, width=110, danger=False):
    return ctk.CTkButton(master, text=text, width=width, height=40, fg_color="transparent",
                         hover_color=theme.CARD_HOVER,
                         text_color=theme.RED if danger else theme.MUTED,
                         border_width=1, border_color=theme.STROKE, command=command)


# --------------------------------------------------------- crear / editar ----
class CloneDialog(ModalBase):
    def __init__(self, master, clone: Clone | None = None, preset: dict | None = None):
        super().__init__(master, tr("Editar clon") if clone else tr("Nuevo clon"), 560, 720)
        self.result: dict | None = None
        self._accent = clone.accent if clone else ACCENTS[0]

        ctk.CTkLabel(self, text=tr("Editar clon") if clone else tr("Nuevo clon"),
                     font=theme.font(20, "bold"), text_color=theme.TEXT).pack(anchor="w", padx=28, pady=(22, 0))
        ctk.CTkLabel(self, text=tr("Cada clon abre la app con su propia sesion aislada."),
                     font=theme.font(12), text_color=theme.MUTED).pack(anchor="w", padx=28, pady=(2, 12))

        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16)
        px = {"padx": 12}

        _label(body, tr("Nombre")).pack(anchor="w", **px)
        self.name = _entry(body, tr("Ej. WhatsApp Trabajo"))
        self.name.pack(fill="x", pady=(4, 14), **px)

        _label(body, tr("Aplicacion (.exe)")).pack(anchor="w", **px)
        row = ctk.CTkFrame(body, fg_color="transparent")
        row.pack(fill="x", pady=(4, 2), **px)
        self.target = _entry(row, "C:\\...\\app.exe")
        self.target.pack(side="left", fill="x", expand=True)
        self.target.bind("<KeyRelease>", lambda _e: self._update_strategy())
        ctk.CTkButton(row, text=tr("Examinar"), width=96, height=38, fg_color=theme.INPUT,
                      hover_color=theme.CARD_HOVER, text_color=theme.TEXT, border_width=1,
                      border_color=theme.INPUT_BORDER, command=self._browse).pack(side="left", padx=(8, 0))
        self.strat_lbl = ctk.CTkLabel(body, text="", font=theme.font(12), anchor="w",
                                      justify="left", wraplength=470, text_color=theme.MUTED)
        self.strat_lbl.pack(anchor="w", pady=(4, 12), **px)

        _label(body, tr("Color")).pack(anchor="w", **px)
        sw = ctk.CTkFrame(body, fg_color="transparent")
        sw.pack(anchor="w", pady=(6, 14), **px)
        self._swatch = {}
        for c in ACCENTS:
            b = ctk.CTkButton(sw, text="", width=28, height=28, corner_radius=14, fg_color=c,
                              hover_color=c, border_width=0, command=lambda col=c: self._pick(col))
            b.pack(side="left", padx=4)
            self._swatch[c] = b

        _label(body, tr("Etiquetas (separadas por comas)")).pack(anchor="w", **px)
        self.tags = _entry(body, tr("trabajo, personal"))
        self.tags.pack(fill="x", pady=(4, 14), **px)

        _label(body, tr("Notas")).pack(anchor="w", **px)
        self.notes = ctk.CTkTextbox(body, height=60, fg_color=theme.INPUT, border_color=theme.INPUT_BORDER,
                                    border_width=1, text_color=theme.TEXT, font=theme.font(12))
        self.notes.pack(fill="x", pady=(4, 14), **px)

        _label(body, tr("Argumentos extra (opcional)")).pack(anchor="w", **px)
        self.args = _entry(body, "--algo=valor")
        self.args.pack(fill="x", pady=(4, 14), **px)

        _label(body, tr("Variables de entorno propias (una por linea, CLAVE=valor)")).pack(anchor="w", **px)
        self.env = ctk.CTkTextbox(body, height=54, fg_color=theme.INPUT, border_color=theme.INPUT_BORDER,
                                  border_width=1, text_color=theme.TEXT, font=theme.font(12))
        self.env.pack(fill="x", pady=(4, 14), **px)

        # Accesos directos y opciones
        _label(body, tr("Accesos directos y opciones")).pack(anchor="w", pady=(2, 2), **px)
        self.chk_desktop = self._check(body, tr("Crear acceso directo en el escritorio"))
        self.chk_startmenu = self._check(body, tr("Anadir al menu Inicio"))
        self.chk_startup = self._check(body, tr("Iniciar este clon al arrancar Windows"))
        self.chk_sandbox = self._check(body, tr("Aislamiento maximo (aisla tambien el perfil de usuario)"))

        # Botones
        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.pack(fill="x", padx=28, pady=(6, 18))
        _ghost(actions, tr("Cancelar"), self._cancel).pack(side="right")
        _primary(actions, tr("Guardar") if clone else tr("Crear clon"),
                 self._save).pack(side="right", padx=(0, 10))

        self._fill(clone, preset)
        self._pick(self._accent)
        self._update_strategy()
        self.name.focus_set()
        self.bind("<Escape>", lambda _e: self._cancel())

    def _check(self, master, text):
        c = ctk.CTkCheckBox(master, text=text, font=theme.font(12), text_color=theme.MUTED,
                            fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
                            text_color_disabled=theme.FAINT, checkbox_width=20, checkbox_height=20)
        c.pack(anchor="w", pady=(8, 0), padx=12)
        return c

    def _fill(self, clone, preset):
        if clone:
            self.name.insert(0, clone.name)
            self.target.insert(0, clone.target)
            self.args.insert(0, clone.args)
            self.tags.insert(0, ", ".join(clone.tags))
            self.notes.insert("1.0", clone.notes or "")
            self.env.insert("1.0", "\n".join(f"{k}={v}" for k, v in (clone.extra_env or {}).items()))
            if clone.desktop_shortcut: self.chk_desktop.select()
            if clone.start_menu: self.chk_startmenu.select()
            if clone.startup: self.chk_startup.select()
            if clone.full_sandbox: self.chk_sandbox.select()
            self._accent = clone.accent
        else:
            self.chk_desktop.select()  # por defecto en clones nuevos
            if preset:
                self.name.insert(0, preset.get("name", ""))
                self.target.insert(0, preset.get("target", ""))

    def _browse(self):
        path = filedialog.askopenfilename(
            parent=self, title=tr("Elige la aplicacion a clonar"),
            initialdir=os.environ.get("ProgramFiles", "C:\\"),
            filetypes=[(tr("Aplicaciones"), "*.exe"), (tr("Todos"), "*.*")])
        if path:
            self.target.delete(0, "end")
            self.target.insert(0, os.path.normpath(path))
            if not self.name.get().strip():
                self.name.insert(0, Path(path).stem.replace("_", " ").title())
            self._update_strategy()

    def _update_strategy(self):
        target = self.target.get().strip()
        if not target:
            self.strat_lbl.configure(text="")
            return
        s = strategies.resolve(target)
        rel = {"alta": tr("aislamiento fiable"), "media": tr("aislamiento con matices"),
               "baja": tr("aislamiento limitado")}.get(s.reliability, "")
        txt = tr("Metodo: {name}  ·  {rel}").format(name=tr(s.name), rel=rel) + "\n" + tr(s.note)
        if s.warn:
            txt += "\n⚠ " + tr(s.warn)
        color = theme.RED if (s.needs_escalation or s.reliability == "baja") else (
            theme.AMBER if (s.warn or s.reliability == "media") else theme.GREEN)
        self.strat_lbl.configure(text=txt, text_color=color)

    def _pick(self, color):
        self._accent = color
        for c, b in self._swatch.items():
            b.configure(border_width=3 if c == color else 0, border_color=theme.TEXT)

    def _save(self):
        name = self.name.get().strip()
        target = self.target.get().strip()
        if not name:
            self.name.configure(border_color=theme.RED); return
        if not target:
            self.target.configure(border_color=theme.RED); return
        tags = [t.strip() for t in self.tags.get().split(",") if t.strip()]
        env = {}
        for line in self.env.get("1.0", "end").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                if k.strip():
                    env[k.strip()] = v.strip()
        self.result = {
            "name": name, "target": os.path.normpath(target),
            "args": self.args.get().strip(), "accent": self._accent,
            "tags": tags, "notes": self.notes.get("1.0", "end").strip(),
            "extra_env": env,
            "desktop_shortcut": bool(self.chk_desktop.get()),
            "start_menu": bool(self.chk_startmenu.get()),
            "startup": bool(self.chk_startup.get()),
            "full_sandbox": bool(self.chk_sandbox.get()),
        }
        self._close()

    def _cancel(self):
        self.result = None
        self._close()


# ----------------------------------------------------- selector de apps ----
class AppPickerDialog(ModalBase):
    """Lista de apps instaladas (menu Inicio + Microsoft Store) para elegir una."""

    def __init__(self, master, apps: list[dict]):
        super().__init__(master, tr("Anadir desde apps instaladas"), 520, 620)
        self.result: dict | None = None
        self._apps = apps

        ctk.CTkLabel(self, text=tr("Apps instaladas"), font=theme.font(20, "bold"),
                     text_color=theme.TEXT).pack(anchor="w", padx=28, pady=(22, 2))
        ctk.CTkLabel(self, text=tr("Elige una app para clonarla."), font=theme.font(12),
                     text_color=theme.MUTED).pack(anchor="w", padx=28, pady=(0, 12))

        self.search = _entry(self, tr("Buscar…"))
        self.search.pack(fill="x", padx=28)
        self.search.bind("<KeyRelease>", lambda _e: self._render())

        self.list = ctk.CTkScrollableFrame(self, fg_color=theme.CARD, corner_radius=10,
                                           border_width=1, border_color=theme.STROKE)
        self.list.pack(fill="both", expand=True, padx=28, pady=14)

        _ghost(self, tr("Cerrar"), self._cancel).pack(anchor="e", padx=28, pady=(0, 16))
        self._render()

    def _render(self):
        for w in self.list.winfo_children():
            w.destroy()
        q = self.search.get().strip().lower()
        shown = [a for a in self._apps if not q or q in a["name"].lower()]
        if not shown:
            ctk.CTkLabel(self.list, text=tr("Sin resultados"), font=theme.font(12),
                         text_color=theme.MUTED).pack(pady=20)
            return
        for a in shown[:500]:
            row = ctk.CTkFrame(self.list, fg_color="transparent", height=38)
            row.pack(fill="x", padx=4, pady=1)
            row.pack_propagate(False)
            ctk.CTkButton(row, text=f"  {a['name']}", anchor="w", height=36,
                          fg_color="transparent", hover_color=theme.CARD_HOVER,
                          text_color=theme.TEXT, font=theme.font(13),
                          command=lambda app=a: self._choose(app)).pack(side="left", fill="x", expand=True)
            if a.get("kind") == "store":
                ctk.CTkLabel(row, text=" Store ", font=theme.font(9, "bold"),
                             text_color=theme.ACCENT, fg_color=theme.ACCENT_SOFT,
                             corner_radius=6, height=20).pack(side="right", padx=(0, 8))

    def _choose(self, app):
        self.result = app
        self._close()

    def _cancel(self):
        self.result = None
        self._close()


# --------------------------------------------------- creacion multiple ----
class BulkDialog(ModalBase):
    def __init__(self, master):
        super().__init__(master, tr("Crear varios clones"), 500, 400)
        self.result: dict | None = None

        ctk.CTkLabel(self, text=tr("Crear varios clones"), font=theme.font(20, "bold"),
                     text_color=theme.TEXT).pack(anchor="w", padx=28, pady=(22, 2))
        ctk.CTkLabel(self, text=tr("Crea de golpe varias cuentas de la misma app (Base 1, Base 2…)."),
                     font=theme.font(12), text_color=theme.MUTED, wraplength=440,
                     justify="left").pack(anchor="w", padx=28, pady=(0, 14))

        _label(self, tr("Nombre base")).pack(anchor="w", padx=28)
        self.base = _entry(self, tr("Cuenta"))
        self.base.pack(fill="x", padx=28, pady=(4, 12))

        _label(self, tr("Aplicacion (.exe)")).pack(anchor="w", padx=28)
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=28, pady=(4, 12))
        self.target = _entry(row, "C:\\...\\app.exe")
        self.target.pack(side="left", fill="x", expand=True)
        ctk.CTkButton(row, text=tr("Examinar"), width=96, height=38, fg_color=theme.INPUT,
                      hover_color=theme.CARD_HOVER, text_color=theme.TEXT, border_width=1,
                      border_color=theme.INPUT_BORDER, command=self._browse).pack(side="left", padx=(8, 0))

        _label(self, tr("Cuantos")).pack(anchor="w", padx=28)
        self.count = ctk.CTkOptionMenu(self, values=[str(i) for i in range(2, 11)],
                                       fg_color=theme.INPUT, button_color=theme.ACCENT,
                                       button_hover_color=theme.ACCENT_HOVER, text_color=theme.TEXT)
        self.count.set("3")
        self.count.pack(anchor="w", padx=28, pady=(4, 4))

        self.chk_desktop = ctk.CTkCheckBox(self, text=tr("Crear acceso directo de cada uno"),
                                           font=theme.font(12), text_color=theme.MUTED,
                                           fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
                                           checkbox_width=20, checkbox_height=20)
        self.chk_desktop.pack(anchor="w", padx=28, pady=(10, 0))

        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.pack(side="bottom", fill="x", padx=28, pady=18)
        _ghost(actions, tr("Cancelar"), self._cancel).pack(side="right")
        _primary(actions, tr("Crear"), self._save).pack(side="right", padx=(0, 10))

    def _browse(self):
        path = filedialog.askopenfilename(parent=self, title=tr("Elige la aplicacion a clonar"),
                                          filetypes=[(tr("Aplicaciones"), "*.exe"), (tr("Todos"), "*.*")])
        if path:
            self.target.delete(0, "end")
            self.target.insert(0, os.path.normpath(path))

    def _save(self):
        base = self.base.get().strip()
        target = self.target.get().strip()
        if not base:
            self.base.configure(border_color=theme.RED); return
        if not target:
            self.target.configure(border_color=theme.RED); return
        self.result = {"base": base, "target": os.path.normpath(target),
                       "count": int(self.count.get()),
                       "desktop_shortcut": bool(self.chk_desktop.get())}
        self._close()

    def _cancel(self):
        self.result = None
        self._close()


# ------------------------------------------------------------ detalles ----
class DetailsDialog(ModalBase):
    def __init__(self, master, app, clone: Clone):
        super().__init__(master, clone.name, 520, 560)
        self.app = app
        self.clone = clone

        ctk.CTkLabel(self, text=clone.name, font=theme.font(20, "bold"),
                     text_color=theme.TEXT).pack(anchor="w", padx=28, pady=(22, 2))
        s = clone.strategy
        rel = {"alta": tr("Aislamiento fiable"), "media": tr("Aislamiento con matices"),
               "baja": tr("Aislamiento limitado")}.get(s.reliability, "")
        ctk.CTkLabel(self, text=f"{tr(s.name)}  ·  {rel}", font=theme.font(12),
                     text_color=theme.MUTED).pack(anchor="w", padx=28, pady=(0, 12))

        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16)

        def _rowinfo(k, v):
            r = ctk.CTkFrame(body, fg_color="transparent")
            r.pack(fill="x", padx=12, pady=3)
            ctk.CTkLabel(r, text=k, font=theme.font(12, "bold"), text_color=theme.MUTED,
                         width=130, anchor="w").pack(side="left")
            ctk.CTkLabel(r, text=v, font=theme.font(12), text_color=theme.TEXT,
                         anchor="w", justify="left", wraplength=320).pack(side="left", fill="x", expand=True)

        _rowinfo(tr("Aplicacion"), clone.target)
        _rowinfo(tr("Estado"), tr("En ejecucion") if app.manager.is_running(clone.id) else tr("Detenido"))
        _rowinfo(tr("Tamano en disco"), f"{clone.profile_size_mb():.1f} MB")
        _rowinfo(tr("Veces abierto"), str(clone.usage_count or 0))
        _rowinfo(tr("Ultima vez"), app.human_date(clone.last_opened))
        _rowinfo(tr("Creado"), app.human_date(clone.created_at))
        if clone.tags:
            _rowinfo(tr("Etiquetas"), ", ".join(clone.tags))
        if clone.notes:
            _rowinfo(tr("Notas"), clone.notes)

        ctk.CTkLabel(body, text=tr("Comando de lanzamiento"), font=theme.font(12, "bold"),
                     text_color=theme.MUTED).pack(anchor="w", padx=12, pady=(12, 2))
        box = ctk.CTkTextbox(body, height=54, fg_color=theme.INPUT, border_color=theme.INPUT_BORDER,
                             border_width=1, text_color=theme.TEXT, font=theme.font(11))
        box.pack(fill="x", padx=12)
        try:
            box.insert("1.0", app.manager.copy_command(clone))
        except Exception:
            box.insert("1.0", clone.target)
        box.configure(state="disabled")

        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.pack(fill="x", padx=28, pady=16)
        _ghost(actions, tr("Cerrar"), self._close).pack(side="right")
        ctk.CTkButton(actions, text=tr("Copiar comando"), width=150, height=40, fg_color=theme.INPUT,
                      hover_color=theme.CARD_HOVER, text_color=theme.TEXT, border_width=1,
                      border_color=theme.STROKE,
                      command=lambda: app.copy_launch_command(clone)).pack(side="left")
        _primary(actions, tr("Abrir"), lambda: (self._close(), app.launch_clone(clone)),
                 width=110).pack(side="right", padx=(0, 10))


# -------------------------------------------------------------- acerca ----
class AboutDialog(ModalBase):
    def __init__(self, master, version: str):
        super().__init__(master, tr("Acerca de AppCloner"), 460, 400)
        ctk.CTkLabel(self, text="AppCloner", font=theme.font(24, "bold"),
                     text_color=theme.TEXT).pack(pady=(30, 2))
        ctk.CTkLabel(self, text=tr("version {v}").format(v=version), font=theme.font(12),
                     text_color=theme.MUTED).pack()
        ctk.CTkLabel(self, text=tr("Clona apps de Windows con sesiones independientes:\n"
                                   "cada clon abre la misma app con su propio inicio de sesion."),
                     font=theme.font(13), text_color=theme.TEXT, justify="center",
                     wraplength=380).pack(pady=(18, 10))
        ctk.CTkLabel(self, text=tr("Navegadores y apps de Electron: aislamiento fiable por\n"
                                   "carpeta de perfil. Otras apps: por redireccion de entorno.\n"
                                   "No es una barrera de seguridad; es comodidad para separar cuentas."),
                     font=theme.font(11), text_color=theme.MUTED, justify="center",
                     wraplength=380).pack()
        _primary(self, tr("Cerrar"), self._close, width=130).pack(side="bottom", pady=22)


# ------------------------------------------------- confirmar / avisar ----
class ConfirmDialog(ModalBase):
    def __init__(self, master, title, message, ok_text=None, danger=False):
        super().__init__(master, title, 430, 220)
        self.result = False
        ok_text = ok_text or tr("Aceptar")
        ctk.CTkLabel(self, text=title, font=theme.font(17, "bold"),
                     text_color=theme.TEXT).pack(anchor="w", padx=26, pady=(24, 6))
        ctk.CTkLabel(self, text=message, font=theme.font(13), text_color=theme.MUTED,
                     wraplength=378, justify="left").pack(anchor="w", padx=26)
        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.pack(side="bottom", fill="x", padx=26, pady=22)
        _ghost(actions, tr("Cancelar"), self._no).pack(side="right")
        ctk.CTkButton(actions, text=ok_text, width=130, height=40,
                      fg_color=theme.RED if danger else theme.ACCENT,
                      hover_color=theme.RED_HOVER if danger else theme.ACCENT_HOVER,
                      text_color=theme.ON_ACCENT, font=theme.font(13, "bold"),
                      command=self._yes).pack(side="right", padx=(0, 10))
        self.bind("<Escape>", lambda _e: self._no())

    def _yes(self):
        self.result = True; self._close()

    def _no(self):
        self.result = False; self._close()


class AlertDialog(ModalBase):
    def __init__(self, master, title, message):
        super().__init__(master, title, 450, 230)
        ctk.CTkLabel(self, text=title, font=theme.font(17, "bold"),
                     text_color=theme.TEXT).pack(anchor="w", padx=26, pady=(24, 6))
        ctk.CTkLabel(self, text=message, font=theme.font(13), text_color=theme.MUTED,
                     wraplength=398, justify="left").pack(anchor="w", padx=26)
        _primary(self, tr("Entendido"), self._close, width=130).pack(side="bottom", anchor="e",
                                                                     padx=26, pady=22)
        self.bind("<Escape>", lambda _e: self._close())
        self.bind("<Return>", lambda _e: self._close())


class BusyDialog(ctk.CTkToplevel):
    """Tarjeta flotante con una barra de progreso animada (para esperas)."""

    def __init__(self, master, message: str):
        super().__init__(master)
        self.configure(fg_color=theme.CARD)
        try:
            self.overrideredirect(True)        # sin barra de titulo: look de spinner
        except Exception:
            pass
        self.attributes("-topmost", True)
        w, h = 360, 128
        master.update_idletasks()
        x = master.winfo_rootx() + (master.winfo_width() - w) // 2
        y = master.winfo_rooty() + (master.winfo_height() - h) // 2
        self.geometry(f"{w}x{h}+{max(x, 0)}+{max(y, 0)}")
        card = ctk.CTkFrame(self, fg_color=theme.CARD, corner_radius=14,
                            border_width=1, border_color=theme.STROKE)
        card.pack(fill="both", expand=True)
        ctk.CTkLabel(card, text=message, font=theme.font(13, "bold"), text_color=theme.TEXT,
                     wraplength=310).pack(pady=(26, 16), padx=20)
        self.bar = ctk.CTkProgressBar(card, mode="indeterminate", width=290, height=8,
                                      progress_color=theme.ACCENT, fg_color=theme.STROKE_SOFT)
        self.bar.pack(pady=(0, 22))
        self.bar.start()
        self.after(10, self._raise)

    def _raise(self):
        try:
            self.lift(); self.focus_force()
        except Exception:
            pass

    def close(self):
        try:
            self.bar.stop()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass


def ask(master, title, message, ok_text=None, danger=False) -> bool:
    d = ConfirmDialog(master, title, message, ok_text, danger)
    master.wait_window(d)
    return d.result


def alert(master, title, message) -> None:
    d = AlertDialog(master, title, message)
    master.wait_window(d)
