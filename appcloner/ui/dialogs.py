"""Dialogos de AppCloner (tema profesional, traducibles, con opciones avanzadas)."""
from __future__ import annotations

import os
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk

from ..core import sandbox, strategies, winextra
from ..core.i18n import tr
from ..core.model import ACCENTS, Clone
from . import theme


# ----------------------------------------------------------------- tooltip ----
class Tooltip:
    """Ayuda flotante al pasar el raton sobre un widget (documentacion, 15)."""

    def __init__(self, widget, text: str):
        self.widget = widget
        self.text = text
        self.tip = None
        widget.bind("<Enter>", self._show, add="+")
        widget.bind("<Leave>", self._hide, add="+")

    def _show(self, _e=None):
        if self.tip or not self.text:
            return
        try:
            x = self.widget.winfo_rootx() + 20
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        except Exception:
            return
        self.tip = ctk.CTkToplevel(self.widget)
        self.tip.overrideredirect(True)
        self.tip.attributes("-topmost", True)
        self.tip.geometry(f"+{x}+{y}")
        ctk.CTkLabel(self.tip, text=self.text, font=theme.font(11), text_color=theme.TEXT,
                     fg_color=theme.CARD, corner_radius=6, wraplength=300,
                     justify="left").pack(ipadx=8, ipady=5)

    def _hide(self, _e=None):
        if self.tip:
            self.tip.destroy()
            self.tip = None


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


def _section(master, text):
    return ctk.CTkLabel(master, text=text.upper(), font=theme.font(10, "bold"),
                        text_color=theme.FAINT, anchor="w")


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


def _menu(master, values, default=None):
    m = ctk.CTkOptionMenu(master, values=values, fg_color=theme.INPUT, button_color=theme.INPUT,
                          button_hover_color=theme.CARD_HOVER, text_color=theme.TEXT,
                          dropdown_fg_color=theme.CARD, dropdown_hover_color=theme.CARD_HOVER,
                          dropdown_text_color=theme.TEXT)
    if default is not None:
        m.set(default)
    return m


def _check(master, text):
    c = ctk.CTkCheckBox(master, text=text, font=theme.font(12), text_color=theme.MUTED,
                        fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
                        checkbox_width=20, checkbox_height=20)
    return c


# --------------------------------------------------------- crear / editar ----
class CloneDialog(ModalBase):
    def __init__(self, master, clone: Clone | None = None, preset: dict | None = None):
        super().__init__(master, tr("Editar clon") if clone else tr("Nuevo clon"), 580, 760)
        self.result: dict | None = None
        self._accent = clone.accent if clone else ACCENTS[0]

        ctk.CTkLabel(self, text=tr("Editar clon") if clone else tr("Nuevo clon"),
                     font=theme.font(20, "bold"), text_color=theme.TEXT).pack(anchor="w", padx=28, pady=(20, 0))
        ctk.CTkLabel(self, text=tr("Cada clon abre la app con su propia sesion aislada."),
                     font=theme.font(12), text_color=theme.MUTED).pack(anchor="w", padx=28, pady=(2, 10))

        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16)
        px = {"padx": 12}

        _label(body, tr("Nombre")).pack(anchor="w", **px)
        self.name = _entry(body, tr("Ej. WhatsApp Trabajo"))
        self.name.pack(fill="x", pady=(4, 12), **px)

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
                                      justify="left", wraplength=490, text_color=theme.MUTED)
        self.strat_lbl.pack(anchor="w", pady=(4, 10), **px)

        _label(body, tr("Color")).pack(anchor="w", **px)
        sw = ctk.CTkFrame(body, fg_color="transparent")
        sw.pack(anchor="w", pady=(6, 12), **px)
        self._swatch = {}
        for c in ACCENTS:
            b = ctk.CTkButton(sw, text="", width=26, height=26, corner_radius=13, fg_color=c,
                              hover_color=c, border_width=0, command=lambda col=c: self._pick(col))
            b.pack(side="left", padx=3)
            self._swatch[c] = b

        two = ctk.CTkFrame(body, fg_color="transparent")
        two.pack(fill="x", **px)
        col1 = ctk.CTkFrame(two, fg_color="transparent"); col1.pack(side="left", fill="x", expand=True, padx=(0, 6))
        col2 = ctk.CTkFrame(two, fg_color="transparent"); col2.pack(side="left", fill="x", expand=True, padx=(6, 0))
        _label(col1, tr("Etiquetas (separadas por comas)")).pack(anchor="w")
        self.tags = _entry(col1, tr("trabajo, personal")); self.tags.pack(fill="x", pady=(4, 12))
        _label(col2, tr("Grupo")).pack(anchor="w")
        self.group = _entry(col2, tr("Sin grupo")); self.group.pack(fill="x", pady=(4, 12))

        _label(body, tr("Notas")).pack(anchor="w", **px)
        self.notes = ctk.CTkTextbox(body, height=52, fg_color=theme.INPUT, border_color=theme.INPUT_BORDER,
                                    border_width=1, text_color=theme.TEXT, font=theme.font(12))
        self.notes.pack(fill="x", pady=(4, 12), **px)

        _label(body, tr("Argumentos extra (opcional)")).pack(anchor="w", **px)
        self.args = _entry(body, "--algo=valor"); self.args.pack(fill="x", pady=(4, 12), **px)

        _label(body, tr("Variables de entorno propias (una por linea, CLAVE=valor)")).pack(anchor="w", **px)
        self.env = ctk.CTkTextbox(body, height=48, fg_color=theme.INPUT, border_color=theme.INPUT_BORDER,
                                  border_width=1, text_color=theme.TEXT, font=theme.font(12))
        self.env.pack(fill="x", pady=(4, 12), **px)

        # --- Aislamiento ---
        _section(body, tr("Aislamiento")).pack(anchor="w", pady=(6, 4), **px)
        self.mode = _menu(body, [tr("Normal (carpeta)"), tr("Sandboxie"),
                                 tr("Otra cuenta de Windows")], tr("Normal (carpeta)"))
        self.mode.configure(command=lambda _v: self._mode_changed())
        self.mode.pack(fill="x", **px)
        self.mode_extra = ctk.CTkFrame(body, fg_color="transparent")
        self.mode_extra.pack(fill="x", pady=(4, 2), **px)
        self.sandbox_lbl = _label(self.mode_extra, tr("Caja de Sandboxie (vacio = una por clon)"))
        self.sandbox_box = _entry(self.mode_extra, tr("automatica por clon"))
        self.account = _menu(self.mode_extra, [tr("(elige una cuenta)")])
        self.chk_sandbox = _check(body, tr("Aislamiento maximo (aisla tambien el perfil de usuario)"))
        self.chk_sandbox.pack(anchor="w", pady=(6, 4), **px)
        self.chk_ephemeral = _check(body, tr("Clon invitado (borra la sesion al cerrar)"))
        self.chk_ephemeral.pack(anchor="w", pady=(2, 4), **px)
        # Muchas apps de escritorio embeben un panel web (WebView2) y guardan ahi la
        # sesion. Nace activado en los clones nuevos; en los que ya existian queda a
        # eleccion del usuario, porque activarlo mueve la carpeta de datos y la app
        # pediria iniciar sesion otra vez.
        self.chk_webview2 = _check(body, tr("Aislar tambien el panel web (WebView2)"))
        self.chk_webview2.pack(anchor="w", pady=(2, 4), **px)
        self.chk_locked = _check(body, tr("Pedir PIN para abrir este clon"))
        self.chk_locked.pack(anchor="w", pady=(2, 8), **px)

        # --- Red (navegadores) ---
        _section(body, tr("Red (navegadores)")).pack(anchor="w", pady=(6, 4), **px)
        _label(body, tr("Proxy (host:puerto)")).pack(anchor="w", **px)
        self.proxy = _entry(body, "127.0.0.1:8080"); self.proxy.pack(fill="x", pady=(4, 8), **px)
        _label(body, tr("User-Agent")).pack(anchor="w", **px)
        self.ua = _entry(body, ""); self.ua.pack(fill="x", pady=(4, 12), **px)

        # --- Ventana ---
        _section(body, tr("Ventana")).pack(anchor="w", pady=(6, 4), **px)
        _label(body, tr("Abrir en el monitor")).pack(anchor="w", **px)
        mons = winextra.monitors()
        self._mon_values = [tr("Automatico")] + [tr("Monitor {n}").format(n=m["index"] + 1) for m in mons]
        self.monitor = _menu(body, self._mon_values, tr("Automatico")); self.monitor.pack(fill="x", **px)
        self.chk_remember = _check(body, tr("Recordar posicion y tamano de la ventana"))
        self.chk_remember.pack(anchor="w", pady=(6, 8), **px)

        # --- Al cerrar / limites ---
        _section(body, tr("Al cerrar y limites")).pack(anchor="w", pady=(6, 4), **px)
        _label(body, tr("Al cerrar el clon")).pack(anchor="w", **px)
        self.on_close = _menu(body, [tr("No hacer nada"), tr("Borrar cache"),
                                     tr("Borrar la sesion")], tr("No hacer nada"))
        self.on_close.pack(fill="x", **px)
        _label(body, tr("Aviso al superar (MB en disco, 0 = sin limite)")).pack(anchor="w", pady=(8, 0), **px)
        self.disk_limit = _entry(body, "0"); self.disk_limit.pack(fill="x", pady=(4, 10), **px)

        # --- Accesos directos ---
        _section(body, tr("Accesos directos")).pack(anchor="w", pady=(6, 4), **px)
        self.chk_desktop = _check(body, tr("Crear acceso directo en el escritorio")); self.chk_desktop.pack(anchor="w", pady=(2, 2), **px)
        self.chk_startmenu = _check(body, tr("Anadir al menu Inicio")); self.chk_startmenu.pack(anchor="w", pady=(2, 2), **px)
        self.chk_startup = _check(body, tr("Iniciar este clon al arrancar Windows")); self.chk_startup.pack(anchor="w", pady=(2, 8), **px)

        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.pack(fill="x", padx=28, pady=(6, 16))
        _ghost(actions, tr("Cancelar"), self._cancel).pack(side="right")
        _primary(actions, tr("Guardar") if clone else tr("Crear clon"), self._save).pack(side="right", padx=(0, 10))

        self._fill(clone, preset)
        self._pick(self._accent)
        self._mode_changed()
        self._update_strategy()
        self.name.focus_set()
        self.bind("<Escape>", lambda _e: self._cancel())

    def _mode_changed(self):
        val = self.mode.get()
        # Ocultar todos los extras; se crearon una sola vez (no acumular etiquetas).
        self.sandbox_lbl.pack_forget(); self.sandbox_box.pack_forget(); self.account.pack_forget()
        if val == tr("Sandboxie"):
            self.sandbox_lbl.pack(anchor="w")
            self.sandbox_box.pack(fill="x", pady=(4, 2))
            if not sandbox.is_available():
                self.sandbox_box.configure(placeholder_text=tr("Sandboxie no detectado"))
        elif val == tr("Otra cuenta de Windows"):
            from ..core import accounts
            accs = accounts.list_local_accounts() or [tr("(sin cuentas)")]
            self.account.configure(values=accs)
            if self.account.get() not in accs:
                self.account.set(accs[0])
            self.account.pack(fill="x", pady=(4, 2))

    def _fill(self, clone, preset):
        if clone:
            self.name.insert(0, clone.name)
            self.target.insert(0, clone.target)
            self.args.insert(0, clone.args)
            self.tags.insert(0, ", ".join(clone.tags))
            self.group.insert(0, clone.group)
            self.notes.insert("1.0", clone.notes or "")
            self.env.insert("1.0", "\n".join(f"{k}={v}" for k, v in (clone.extra_env or {}).items()))
            self.proxy.insert(0, clone.proxy)
            self.ua.insert(0, clone.user_agent)
            self.disk_limit.delete(0, "end"); self.disk_limit.insert(0, str(clone.disk_limit_mb))
            # vacio = caja automatica por clon; solo se muestra si el usuario fijo una propia
            if clone.sandbox_box and clone.sandbox_box.lower() != "defaultbox":
                self.sandbox_box.insert(0, clone.sandbox_box)
            self.mode.set({"sandbox": tr("Sandboxie"), "account": tr("Otra cuenta de Windows")}.get(
                clone.launch_mode, tr("Normal (carpeta)")))
            if clone.run_account:
                self.account.set(clone.run_account)
            self.on_close.set({"wipe_cache": tr("Borrar cache"),
                               "wipe_session": tr("Borrar la sesion")}.get(clone.on_close, tr("No hacer nada")))
            if clone.monitor is not None and 0 <= clone.monitor < len(self._mon_values) - 1:
                self.monitor.set(tr("Monitor {n}").format(n=clone.monitor + 1))
            for chk, on in [(self.chk_desktop, clone.desktop_shortcut), (self.chk_startmenu, clone.start_menu),
                            (self.chk_startup, clone.startup), (self.chk_sandbox, clone.full_sandbox),
                            (self.chk_ephemeral, clone.ephemeral), (self.chk_locked, clone.locked),
                            (self.chk_remember, clone.remember_window),
                            (self.chk_webview2, getattr(clone, "isolate_webview2", False))]:
                if on:
                    chk.select()
            self._accent = clone.accent
        else:
            self.chk_desktop.select()
            if preset:
                self.name.insert(0, preset.get("name", ""))
                self.target.insert(0, preset.get("target", ""))

    def _browse(self):
        path = filedialog.askopenfilename(
            parent=self, title=tr("Elige la aplicacion a clonar"),
            initialdir=os.environ.get("ProgramFiles", "C:\\"),
            filetypes=[(tr("Aplicaciones"), "*.exe"), (tr("Todos"), "*.*")])
        if path:
            self.target.delete(0, "end"); self.target.insert(0, os.path.normpath(path))
            if not self.name.get().strip():
                self.name.insert(0, Path(path).stem.replace("_", " ").title())
            self._update_strategy()

    def _update_strategy(self):
        target = self.target.get().strip()
        if not target:
            self.strat_lbl.configure(text=""); return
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
        mode = {tr("Sandboxie"): "sandbox", tr("Otra cuenta de Windows"): "account"}.get(
            self.mode.get(), "normal")
        try:
            limit = int(self.disk_limit.get() or "0")
        except ValueError:
            limit = 0
        monitor = -1
        mv = self.monitor.get()
        if mv != tr("Automatico") and mv in self._mon_values:
            monitor = self._mon_values.index(mv) - 1
        self.result = {
            "name": name, "target": os.path.normpath(target),
            "args": self.args.get().strip(), "accent": self._accent,
            "tags": tags, "group": self.group.get().strip(),
            "notes": self.notes.get("1.0", "end").strip(), "extra_env": env,
            "desktop_shortcut": bool(self.chk_desktop.get()),
            "start_menu": bool(self.chk_startmenu.get()),
            "startup": bool(self.chk_startup.get()),
            "full_sandbox": bool(self.chk_sandbox.get()),
            "launch_mode": mode, "sandbox_box": self.sandbox_box.get().strip(),
            "run_account": self.account.get() if mode == "account" else "",
            "proxy": self.proxy.get().strip(), "user_agent": self.ua.get().strip(),
            "monitor": monitor, "remember_window": bool(self.chk_remember.get()),
            "on_close": {tr("Borrar cache"): "wipe_cache", tr("Borrar la sesion"): "wipe_session"}.get(
                self.on_close.get(), ""),
            "disk_limit_mb": limit, "ephemeral": bool(self.chk_ephemeral.get()),
            "locked": bool(self.chk_locked.get()),
            "isolate_webview2": bool(self.chk_webview2.get()),
        }
        self._close()

    def _cancel(self):
        self.result = None
        self._close()


# ----------------------------------------------------- selector de apps ----
class AppPickerDialog(ModalBase):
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
            r = ctk.CTkFrame(self.list, fg_color="transparent", height=38); r.pack(fill="x", padx=4, pady=1)
            r.pack_propagate(False)
            ctk.CTkButton(r, text=f"  {a['name']}", anchor="w", height=36, fg_color="transparent",
                          hover_color=theme.CARD_HOVER, text_color=theme.TEXT, font=theme.font(13),
                          command=lambda app=a: self._choose(app)).pack(side="left", fill="x", expand=True)
            if a.get("kind") == "store":
                ctk.CTkLabel(r, text=" Store ", font=theme.font(9, "bold"), text_color=theme.ACCENT,
                             fg_color=theme.ACCENT_SOFT, corner_radius=6, height=20).pack(side="right", padx=(0, 8))

    def _choose(self, app):
        self.result = app; self._close()

    def _cancel(self):
        self.result = None; self._close()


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
        self.base = _entry(self, tr("Cuenta")); self.base.pack(fill="x", padx=28, pady=(4, 12))
        _label(self, tr("Aplicacion (.exe)")).pack(anchor="w", padx=28)
        row = ctk.CTkFrame(self, fg_color="transparent"); row.pack(fill="x", padx=28, pady=(4, 12))
        self.target = _entry(row, "C:\\...\\app.exe"); self.target.pack(side="left", fill="x", expand=True)
        ctk.CTkButton(row, text=tr("Examinar"), width=96, height=38, fg_color=theme.INPUT,
                      hover_color=theme.CARD_HOVER, text_color=theme.TEXT, border_width=1,
                      border_color=theme.INPUT_BORDER, command=self._browse).pack(side="left", padx=(8, 0))
        _label(self, tr("Cuantos")).pack(anchor="w", padx=28)
        self.count = _menu(self, [str(i) for i in range(2, 11)], "3"); self.count.pack(anchor="w", padx=28, pady=(4, 4))
        self.chk_desktop = _check(self, tr("Crear acceso directo de cada uno")); self.chk_desktop.pack(anchor="w", padx=28, pady=(10, 0))
        actions = ctk.CTkFrame(self, fg_color="transparent"); actions.pack(side="bottom", fill="x", padx=28, pady=18)
        _ghost(actions, tr("Cancelar"), self._cancel).pack(side="right")
        _primary(actions, tr("Crear"), self._save).pack(side="right", padx=(0, 10))

    def _browse(self):
        path = filedialog.askopenfilename(parent=self, title=tr("Elige la aplicacion a clonar"),
                                          filetypes=[(tr("Aplicaciones"), "*.exe"), (tr("Todos"), "*.*")])
        if path:
            self.target.delete(0, "end"); self.target.insert(0, os.path.normpath(path))

    def _save(self):
        base = self.base.get().strip(); target = self.target.get().strip()
        if not base:
            self.base.configure(border_color=theme.RED); return
        if not target:
            self.target.configure(border_color=theme.RED); return
        self.result = {"base": base, "target": os.path.normpath(target),
                       "count": int(self.count.get()), "desktop_shortcut": bool(self.chk_desktop.get())}
        self._close()

    def _cancel(self):
        self.result = None; self._close()


# ------------------------------------------------------------ detalles ----
class DetailsDialog(ModalBase):
    def __init__(self, master, app, clone: Clone):
        super().__init__(master, clone.name, 540, 620)
        self.app = app
        self.clone = clone
        ctk.CTkLabel(self, text=clone.name, font=theme.font(20, "bold"),
                     text_color=theme.TEXT).pack(anchor="w", padx=28, pady=(22, 2))
        s = clone.strategy
        rel = {"alta": tr("Aislamiento fiable"), "media": tr("Aislamiento con matices"),
               "baja": tr("Aislamiento limitado")}.get(s.reliability, "")
        ctk.CTkLabel(self, text=f"{tr(s.name)}  ·  {rel}", font=theme.font(12),
                     text_color=theme.MUTED).pack(anchor="w", padx=28, pady=(0, 10))

        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16)

        def rowinfo(k, v):
            r = ctk.CTkFrame(body, fg_color="transparent"); r.pack(fill="x", padx=12, pady=3)
            ctk.CTkLabel(r, text=k, font=theme.font(12, "bold"), text_color=theme.MUTED,
                         width=140, anchor="w").pack(side="left")
            ctk.CTkLabel(r, text=v, font=theme.font(12), text_color=theme.TEXT, anchor="w",
                         justify="left", wraplength=320).pack(side="left", fill="x", expand=True)

        from ..core.stats import format_duration
        running = app.manager.is_running(clone.id)
        rowinfo(tr("Aplicacion"), clone.target)
        rowinfo(tr("Estado"), tr("En ejecucion") if running else tr("Detenido"))
        # RAM (consulta a PowerShell) y tamano en disco (os.walk) pueden tardar
        # varios segundos: se calculan en segundo plano para no congelar la app.
        self._ram_val = ctk.CTkLabel(body, text="", font=theme.font(12), text_color=theme.TEXT,
                                     anchor="w") if running else None
        if running:
            r = ctk.CTkFrame(body, fg_color="transparent"); r.pack(fill="x", padx=12, pady=3)
            ctk.CTkLabel(r, text=tr("Memoria (RAM)"), font=theme.font(12, "bold"),
                         text_color=theme.MUTED, width=140, anchor="w").pack(side="left")
            self._ram_val = ctk.CTkLabel(r, text=tr("calculando…"), font=theme.font(12),
                                         text_color=theme.MUTED, anchor="w")
            self._ram_val.pack(side="left", fill="x", expand=True)
        r2 = ctk.CTkFrame(body, fg_color="transparent"); r2.pack(fill="x", padx=12, pady=3)
        ctk.CTkLabel(r2, text=tr("Tamano en disco"), font=theme.font(12, "bold"),
                     text_color=theme.MUTED, width=140, anchor="w").pack(side="left")
        self._size_val = ctk.CTkLabel(r2, text=tr("calculando…"), font=theme.font(12),
                                      text_color=theme.MUTED, anchor="w")
        self._size_val.pack(side="left", fill="x", expand=True)
        self._load_heavy_async(running)
        rowinfo(tr("Tiempo de uso total"), format_duration(clone.total_seconds))
        rowinfo(tr("Veces abierto"), str(clone.usage_count or 0))
        rowinfo(tr("Ultima vez"), app.human_date(clone.last_opened))
        rowinfo(tr("Creado"), app.human_date(clone.created_at))
        if clone.tags:
            rowinfo(tr("Etiquetas"), ", ".join(clone.tags))
        if clone.notes:
            rowinfo(tr("Notas"), clone.notes)
        # De donde salio y con quien comparte app: con diez clones de la misma
        # aplicacion, saber cual duplico a cual es lo que evita borrar el bueno.
        if getattr(clone, "copied_from", ""):
            origin = app.manager.store.get(clone.copied_from)
            rowinfo(tr("Duplicado de"),
                    origin.name if origin else tr("un clon que ya no existe"))
        if getattr(clone, "session_copied", False):
            rowinfo(tr("Sesion"), tr("copiada del clon original"))
        same = [c for c in app.manager.clones
                if c.id != clone.id and c.target.lower() == clone.target.lower()]
        if same:
            rowinfo(tr("Otros clones de esta app"),
                    f"{len(same)} — " + ", ".join(c.name for c in same[:4])
                    + ("…" if len(same) > 4 else ""))

        self.verify_lbl = ctk.CTkLabel(body, text="", font=theme.font(11), text_color=theme.MUTED,
                                       wraplength=440, justify="left", anchor="w")
        self.verify_lbl.pack(anchor="w", padx=12, pady=(8, 0))

        actions = ctk.CTkFrame(self, fg_color="transparent"); actions.pack(fill="x", padx=24, pady=14)
        _ghost(actions, tr("Cerrar"), self._close, width=90).pack(side="right")
        _primary(actions, tr("Abrir"), lambda: (self._close(), app.launch_clone(clone)), width=90).pack(side="right", padx=(0, 8))
        _ghost(actions, tr("Duplicar"), lambda: (self._close(), app.duplicate_clone(clone)),
               width=100).pack(side="right", padx=(0, 8))
        ctk.CTkButton(actions, text=tr("Verificar aislamiento"), height=40, fg_color=theme.INPUT,
                      hover_color=theme.CARD_HOVER, text_color=theme.TEXT, border_width=1,
                      border_color=theme.STROKE, command=self._verify).pack(side="left")

    def _load_heavy_async(self, running):
        import threading

        def work():
            from ..core.i18n import tr as _tr
            size = None
            try:
                size = self.clone.profile_size_mb()
            except Exception:
                pass
            st = {}
            if running:
                try:
                    st = self.app.manager.stats_for(self.clone) or {}
                except Exception:
                    st = {}

            def apply():
                if not self.winfo_exists():
                    return
                if size is not None:
                    self._size_val.configure(text=f"{size:.1f} MB", text_color=theme.TEXT)
                if running and getattr(self, "_ram_val", None):
                    if st:
                        self._ram_val.configure(
                            text=f"{st.get('ram_mb', 0)} MB  ·  {st.get('procs', 0)} " + _tr("procesos"),
                            text_color=theme.TEXT)
                    else:
                        self._ram_val.configure(text="—", text_color=theme.MUTED)
            try:
                self.after(0, apply)
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()

    def _verify(self):
        ok, msg = self.app.manager.verify_isolation(self.clone)
        self.verify_lbl.configure(text=("✓ " if ok else "⚠ ") + msg,
                                  text_color=theme.GREEN if ok else theme.AMBER)


# -------------------------------------------------------------- acerca ----
class AboutDialog(ModalBase):
    def __init__(self, master, version: str):
        super().__init__(master, tr("Acerca de AppCloner"), 460, 420)
        ctk.CTkLabel(self, text="AppCloner", font=theme.font(24, "bold"),
                     text_color=theme.TEXT).pack(pady=(28, 2))
        ctk.CTkLabel(self, text=tr("version {v}").format(v=version), font=theme.font(12),
                     text_color=theme.MUTED).pack()
        ctk.CTkLabel(self, text=tr("Clona apps de Windows con sesiones independientes:\n"
                                   "cada clon abre la misma app con su propio inicio de sesion."),
                     font=theme.font(13), text_color=theme.TEXT, justify="center",
                     wraplength=380).pack(pady=(16, 8))
        ctk.CTkLabel(self, text=tr("Navegadores y apps de Electron: aislamiento fiable por\n"
                                   "carpeta de perfil. Otras apps: por redireccion de entorno.\n"
                                   "No es una barrera de seguridad; es comodidad para separar cuentas."),
                     font=theme.font(11), text_color=theme.MUTED, justify="center",
                     wraplength=380).pack()
        ctk.CTkLabel(self, text="github.com/EazyHood/AppCloner", font=theme.font(11),
                     text_color=theme.ACCENT).pack(pady=(10, 0))
        _primary(self, tr("Cerrar"), self._close, width=130).pack(side="bottom", pady=20)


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
        actions = ctk.CTkFrame(self, fg_color="transparent"); actions.pack(side="bottom", fill="x", padx=26, pady=22)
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
        super().__init__(master, title, 450, 240)
        ctk.CTkLabel(self, text=title, font=theme.font(17, "bold"),
                     text_color=theme.TEXT).pack(anchor="w", padx=26, pady=(24, 6))
        ctk.CTkLabel(self, text=message, font=theme.font(13), text_color=theme.MUTED,
                     wraplength=398, justify="left").pack(anchor="w", padx=26)
        _primary(self, tr("Entendido"), self._close, width=130).pack(side="bottom", anchor="e", padx=26, pady=22)
        self.bind("<Escape>", lambda _e: self._close())
        self.bind("<Return>", lambda _e: self._close())


class PromptDialog(ModalBase):
    """Pide un texto (o contrasena/PIN si secret=True)."""

    def __init__(self, master, title, message, secret=False, placeholder=""):
        super().__init__(master, title, 420, 230)
        self.result = None
        ctk.CTkLabel(self, text=title, font=theme.font(17, "bold"),
                     text_color=theme.TEXT).pack(anchor="w", padx=26, pady=(24, 4))
        ctk.CTkLabel(self, text=message, font=theme.font(12), text_color=theme.MUTED,
                     wraplength=368, justify="left").pack(anchor="w", padx=26, pady=(0, 10))
        self.entry = ctk.CTkEntry(self, height=38, fg_color=theme.INPUT, border_color=theme.INPUT_BORDER,
                                  text_color=theme.TEXT, placeholder_text=placeholder,
                                  show="•" if secret else "")
        self.entry.pack(fill="x", padx=26)
        actions = ctk.CTkFrame(self, fg_color="transparent"); actions.pack(side="bottom", fill="x", padx=26, pady=20)
        _ghost(actions, tr("Cancelar"), self._cancel).pack(side="right")
        _primary(actions, tr("Aceptar"), self._ok, width=120).pack(side="right", padx=(0, 10))
        self.entry.focus_set()
        self.bind("<Return>", lambda _e: self._ok())
        self.bind("<Escape>", lambda _e: self._cancel())

    def _ok(self):
        self.result = self.entry.get(); self._close()

    def _cancel(self):
        self.result = None; self._close()


class BusyDialog(ctk.CTkToplevel):
    def __init__(self, master, message: str):
        super().__init__(master)
        self.configure(fg_color=theme.CARD)
        try:
            self.overrideredirect(True)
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


def prompt(master, title, message, secret=False, placeholder="") -> str | None:
    d = PromptDialog(master, title, message, secret, placeholder)
    master.wait_window(d)
    return d.result
