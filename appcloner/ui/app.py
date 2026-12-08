"""Ventana principal de AppCloner (interfaz completa, 6 idiomas, muchas funciones)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk
from PIL import Image

from .. import __version__
from ..core import (
    autobackup,
    clipboard,
    hotkeys,
    i18n,
    icons,
    paths,
    plus_config,
    schedule,
    security,
    selfupdate,
    updates,
    winextra,
)
from ..core import license as lic
from ..core.i18n import tr
from ..core.launcher import LaunchError
from ..core.manager import Manager
from ..core.model import Clone
from ..core.settings import Settings, resolve_theme
from . import graphics, theme
from .dialogs import (
    AboutDialog,
    AppPickerDialog,
    BulkDialog,
    BusyDialog,
    CloneDialog,
    DetailsDialog,
    Tooltip,
    alert,
    ask,
    prompt,
)
from .dialogs2 import (
    HelpDialog,
    LogDialog,
    PreferencesDialog,
    ProfilesDialog,
    TemplatesDialog,
    TrashDialog,
    WizardDialog,
)
from .duplicate import CopySessionDialog, DuplicateDialog, LazyProgress
from .plus import (
    AutoBackupDialog,
    HotkeysDialog,
    LayoutDialog,
    PlusDialog,
    days_text,
    run_in_background,
)
from .tray import Tray

GRID_W = 340
GRID_H = 152
ICON_W = 150
ICON_H = 128


class CloneCard(ctk.CTkFrame):
    def __init__(self, master, app: "App", clone: Clone, view: str = "grid"):
        h = {"grid": GRID_H, "list": 64, "icons": ICON_H}[view]
        w = {"grid": GRID_W, "list": 420, "icons": ICON_W}[view]
        super().__init__(master, fg_color=theme.CARD, corner_radius=14, height=h, width=w,
                         border_width=1, border_color=theme.STROKE)
        self.app = app
        self.clone = clone
        self.view = view
        self.grid_propagate(False)
        self.pack_propagate(False)
        if view != "icons":
            railimg = graphics.rail(h, clone.accent, theme._darken(clone.accent, 0.30), width=6)
            if railimg:
                self._railimg = railimg
                ctk.CTkLabel(self, text="", image=railimg).pack(side="left", fill="y")
            else:
                ctk.CTkFrame(self, fg_color=clone.accent, width=6, corner_radius=0).pack(side="left", fill="y")
        {"grid": self._build_grid, "list": self._build_list,
         "icons": self._build_icons}[view]()
        # Ligar los eventos a TODA la tarjeta y sus hijos: en Tk los eventos no
        # suben de los hijos al padre, asi que sin esto el clic derecho, el doble
        # clic y el Ctrl+clic solo respondian en los pocos px de padding.
        self._bind_events(self)
        self._apply_selection()

    def _bind_events(self, w):
        # No pisar los botones con comando propio (Abrir/Detener/★/⋯).
        if not isinstance(w, ctk.CTkButton):
            w.bind("<Enter>", self._hover_on)
            w.bind("<Leave>", self._hover_off)
            w.bind("<Button-3>", self._menu)
            w.bind("<Double-Button-1>", lambda _e: self._open())
            w.bind("<Control-Button-1>", self._toggle_select)
            if self.view == "icons":
                w.bind("<Button-1>", lambda _e: self._open())
        for ch in w.winfo_children():
            self._bind_events(ch)

    def _build_grid(self):
        content = ctk.CTkFrame(self, fg_color="transparent")
        content.pack(side="left", fill="both", expand=True, padx=14, pady=12)
        self._content = content
        top = ctk.CTkFrame(content, fg_color="transparent"); top.pack(fill="x")
        ctk.CTkLabel(top, text="", image=self.app.image_for(self.clone, 42)).pack(side="left")
        info = ctk.CTkFrame(top, fg_color="transparent"); info.pack(side="left", fill="x", expand=True, padx=(12, 0))
        ctk.CTkLabel(info, text=self._trim(self.clone.name, 22), font=theme.font(15, "bold"),
                     text_color=theme.TEXT, anchor="w").pack(fill="x")
        self.star = ctk.CTkButton(top, text="★" if self.clone.favorite else "☆", width=26, height=26,
                                  fg_color="transparent", hover_color=theme.CARD_HOVER,
                                  text_color=theme.AMBER if self.clone.favorite else theme.FAINT,
                                  font=theme.font(15), command=self._toggle_fav)
        self.star.pack(side="right")
        ctk.CTkLabel(info, text=self._trim(f"{self.clone.target_name}  ·  {tr(self.clone.strategy.name)}", 34),
                     font=theme.font(11), text_color=theme.MUTED, anchor="w").pack(fill="x")
        pills = ctk.CTkFrame(content, fg_color="transparent"); pills.pack(fill="x", pady=(8, 0))
        fg, bg = theme.reliability_colors(self.clone.strategy.reliability)
        self._pill(pills, tr(self.clone.strategy.reliability.capitalize()), fg, bg).pack(side="left")
        self.status_pill = self._pill(pills, tr("En ejecucion"), theme.GREEN, theme.GREEN_SOFT)
        self._mode_pill(pills)
        if not self.clone.exists:
            self._pill(pills, tr("app no encontrada"), theme.RED, theme.RED_SOFT).pack(side="left", padx=(6, 0))
        bottom = ctk.CTkFrame(content, fg_color="transparent"); bottom.pack(side="bottom", fill="x", pady=(8, 0))
        self.open_btn = ctk.CTkButton(bottom, text=" " + tr("Abrir"), width=108, height=34, font=theme.font(13, "bold"),
                                      fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER, corner_radius=9,
                                      image=graphics.ctk_glyph("play", 13, theme.ON_ACCENT), compound="left",
                                      text_color=theme.ON_ACCENT, command=self._open)
        self.open_btn.pack(side="left")
        self.stop_btn = ctk.CTkButton(bottom, text=" " + tr("Detener"), width=82, height=34, font=theme.font(12),
                                      fg_color="transparent", hover_color=theme.RED_SOFT, text_color=theme.RED,
                                      image=graphics.ctk_glyph("stop", 11, theme.RED), compound="left", corner_radius=9,
                                      border_width=1, border_color=theme.STROKE, command=self._stop)
        ctk.CTkButton(bottom, text="", width=36, height=34, fg_color=theme.INPUT, hover_color=theme.CARD_HOVER,
                      image=graphics.ctk_glyph("dots", 16, theme.MUTED), corner_radius=9,
                      command=self._menu).pack(side="right")
        # Duplicar a la vista: era la accion que mas se pide (otra cuenta de la
        # misma app) y vivia escondida en el menu contextual.
        dup_btn = ctk.CTkButton(bottom, text="", width=36, height=34, fg_color=theme.INPUT,
                                hover_color=theme.CARD_HOVER, corner_radius=9,
                                image=graphics.ctk_glyph("copy", 15, theme.MUTED),
                                command=self._duplicate)
        dup_btn.pack(side="right", padx=(0, 6))
        Tooltip(dup_btn, tr("Duplicar este clon (Ctrl+D)"))

    def _build_list(self):
        content = ctk.CTkFrame(self, fg_color="transparent")
        content.pack(side="left", fill="both", expand=True, padx=12, pady=8)
        self._content = content
        ctk.CTkLabel(content, text="", image=self.app.image_for(self.clone, 30)).pack(side="left")
        info = ctk.CTkFrame(content, fg_color="transparent"); info.pack(side="left", fill="x", expand=True, padx=(12, 0))
        ctk.CTkLabel(info, text=self._trim(self.clone.name, 40), font=theme.font(14, "bold"),
                     text_color=theme.TEXT, anchor="w").pack(fill="x")
        ctk.CTkLabel(info, text=self._trim(f"{self.clone.target_name}  ·  {tr(self.clone.strategy.name)}", 52),
                     font=theme.font(11), text_color=theme.MUTED, anchor="w").pack(fill="x")
        ctk.CTkButton(content, text="", width=36, height=34, fg_color=theme.INPUT, hover_color=theme.CARD_HOVER,
                      image=graphics.ctk_glyph("dots", 16, theme.MUTED), corner_radius=9,
                      command=self._menu).pack(side="right", padx=(8, 0))
        dup_btn = ctk.CTkButton(content, text="", width=36, height=34, fg_color=theme.INPUT,
                                hover_color=theme.CARD_HOVER, corner_radius=9,
                                image=graphics.ctk_glyph("copy", 15, theme.MUTED),
                                command=self._duplicate)
        dup_btn.pack(side="right", padx=(6, 0))
        Tooltip(dup_btn, tr("Duplicar este clon (Ctrl+D)"))
        self.open_btn = ctk.CTkButton(content, text=" " + tr("Abrir"), width=96, height=34, font=theme.font(13, "bold"),
                                      fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER, corner_radius=9,
                                      image=graphics.ctk_glyph("play", 13, theme.ON_ACCENT), compound="left",
                                      text_color=theme.ON_ACCENT, command=self._open)
        self.open_btn.pack(side="right")
        self.stop_btn = ctk.CTkButton(content, text=" " + tr("Detener"), width=82, height=34, font=theme.font(12),
                                      fg_color="transparent", hover_color=theme.RED_SOFT, text_color=theme.RED,
                                      image=graphics.ctk_glyph("stop", 11, theme.RED), compound="left", corner_radius=9,
                                      border_width=1, border_color=theme.STROKE, command=self._stop)
        self.status_pill = self._pill(content, tr("En ejecucion"), theme.GREEN, theme.GREEN_SOFT)
        self.star = None

    def _build_icons(self):
        content = ctk.CTkFrame(self, fg_color="transparent")
        content.pack(fill="both", expand=True, padx=8, pady=10)
        self._content = content
        ctk.CTkLabel(content, text="", image=self.app.image_for(self.clone, 48)).pack(pady=(4, 6))
        ctk.CTkLabel(content, text=self._trim(self.clone.name, 16), font=theme.font(12, "bold"),
                     text_color=theme.TEXT, wraplength=130).pack()
        self.status_pill = self._pill(content, tr("En ejecucion"), theme.GREEN, theme.GREEN_SOFT)
        self.open_btn = self.stop_btn = None
        self.star = None
        content.bind("<Button-1>", lambda _e: self._open())

    def _mode_pill(self, parent):
        mode = getattr(self.clone, "launch_mode", "normal")
        label = {"sandbox": "Sandboxie", "account": tr("Cuenta")}.get(mode)
        if label:
            self._pill(parent, label, theme.ACCENT, theme.ACCENT_SOFT).pack(side="left", padx=(6, 0))
        if self.clone.locked:
            self._pill(parent, "🔒", theme.MUTED, theme.STROKE_SOFT).pack(side="left", padx=(6, 0))

    def _pill(self, parent, text, fg, bg):
        return ctk.CTkLabel(parent, text=f" {text} ", font=theme.font(10, "bold"),
                            text_color=fg, fg_color=bg, corner_radius=8, height=20)

    @staticmethod
    def _trim(t, n):
        return t if len(t) <= n else t[:n - 1].rstrip() + "…"

    def refresh_running(self):
        running = self.app.manager.is_running(self.clone.id)
        if not hasattr(self, "status_pill"):
            return
        side = "left" if self.view == "grid" else ("top" if self.view == "icons" else "right")
        if running:
            self.status_pill.pack(side=side, padx=(6, 0) if self.view != "icons" else 0,
                                  pady=(4, 0) if self.view == "icons" else 0)
            if self.stop_btn:
                self.stop_btn.pack(side="left" if self.view == "grid" else "right", padx=(8, 0))
        else:
            self.status_pill.pack_forget()
            if self.stop_btn:
                self.stop_btn.pack_forget()

    def _apply_selection(self):
        if self.clone.id in self.app.selected:
            self.configure(border_color=theme.ACCENT, border_width=2)
        else:
            self.configure(border_color=theme.STROKE, border_width=1)

    def _hover_on(self, _e=None):
        if self.clone.id not in self.app.selected:
            self.configure(fg_color=theme.CARD_HOVER, border_color=self.clone.accent)

    def _hover_off(self, _e=None):
        # Con binds recursivos, entrar en un hijo dispara <Leave> del padre; solo
        # quitar el resaltado si el puntero salio de verdad de la tarjeta.
        try:
            w = self.winfo_containing(self.winfo_pointerx(), self.winfo_pointery())
            while w is not None:
                if w == self:
                    return
                w = w.master
        except Exception:
            pass
        self.configure(fg_color=theme.CARD)
        self._apply_selection()

    def _toggle_select(self, _e=None):
        self.app.toggle_selection(self.clone.id)
        return "break"

    def _open(self):
        self.app.launch_clone(self.clone)

    def _stop(self):
        self.app.terminate_clone(self.clone)

    def _duplicate(self):
        self.app.duplicate_clone(self.clone)

    def _toggle_fav(self):
        self.app.toggle_favorite(self.clone)

    def _open_folder(self):
        d = self.clone.profile_dir; d.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(d))  # type: ignore[attr-defined]
        except OSError:
            pass

    def _menu(self, event=None):
        self.app.card_menu(self.clone, event, self)


class App(ctk.CTk):
    def __init__(self, clone_preset: dict | None = None):
        super().__init__()
        self.manager = Manager()
        self.settings = Settings()
        self._preset = clone_preset
        i18n.set_language(self.settings.get("language"))
        self._apply_scale_and_theme()

        self._img_cache: dict[str, ctk.CTkImage] = {}
        self.cards: list[CloneCard] = []
        self.selected: set[str] = set()
        self.view = self.settings.get("view")
        self.sort = self.settings.get("sort")
        self.tag_filter = "Todas"
        self.show_archived = False
        self.tray = Tray(self)
        # Atajos globales (AppCloner Plus). El servicio avisa desde SU hilo; lo que
        # toque la interfaz se pasa al de Tk en `_hotkey_from_thread`.
        self.hotkeys = hotkeys.HotkeyService(self._hotkey_from_thread)
        self.hotkeys_failed: list[str] = []

        self.title(tr("AppCloner  ·  clonador de apps con sesiones independientes"))
        self.geometry("1160x740")
        self.minsize(880, 580)
        self._set_window_icon()
        self.protocol("WM_DELETE_WINDOW", self._on_close_window)

        self._build_ui()
        self.refresh()
        self._bind_keys()
        self.after(1500, self._poll)
        self.after(300, self._startup_tasks)

    def _apply_scale_and_theme(self):
        try:
            ctk.set_widget_scaling(float(self.settings.get("ui_scale")))
        except Exception:
            pass
        self._mode = resolve_theme(self.settings.get("theme"))
        accent = winextra.windows_accent() if self.settings.get("accent_from_windows") else None
        theme.apply(self._mode, high_contrast=bool(self.settings.get("high_contrast")), accent=accent)
        ctk.set_appearance_mode(theme.MODE)

    def _startup_tasks(self):
        self.manager.trash_purge(int(self.settings.get("trash_days") or 30))
        # Lo primero, contar como fue la actualizacion anterior (si la hubo) y
        # barrer sus restos. Antes de ofrecer otra.
        self._report_update_result()
        try:
            selfupdate.cleanup()
        except Exception:
            pass
        # Calcular tamanos en disco en segundo plano: os.walk sobre perfiles de
        # varios GB no debe correr en el hilo de UI (congelaria la ventana).
        threading.Thread(target=self._refresh_sizes_bg, daemon=True).start()
        self._plus_startup()
        if self.settings.get("minimize_to_tray") and self.tray.available():
            self.tray.start()
        if selfupdate.pending():
            # Quedo lista en una sesion anterior y no se llego a cerrar la app.
            self.after(600, self._ready_banner)
        elif self.settings.get("check_updates"):
            threading.Thread(target=self._check_updates_bg, daemon=True).start()
        if not self.settings.get("first_run_done"):
            self.settings.set("first_run_done", True)
            self.after(400, self._run_wizard)
        elif self._preset:
            self.after(200, lambda: self.new_clone(preset=self._preset))

    # ---------------------------------------------------------------- setup
    def _set_window_icon(self):
        try:
            ico = paths.resource("appcloner/assets/appcloner.ico")
            if os.path.exists(ico):
                self.iconbitmap(ico)
                self.after(300, lambda: self._safe_icon(ico))
        except Exception:
            pass

    def _safe_icon(self, ico):
        try:
            self.iconbitmap(ico)
        except Exception:
            pass

    def _bind_keys(self):
        self.bind("<Control-n>", lambda _e: self._key_action(self.new_clone))
        self.bind("<Control-d>", lambda _e: self._key_action(self._duplicate_selected))
        self.bind("<Control-v>", lambda _e: self._key_action(self.paste_app))
        self.bind("<Control-a>", lambda _e: self._key_action(self.select_all))
        self.bind("<Control-f>", lambda _e: self.search.focus_set())
        self.bind("<F5>", lambda _e: self.refresh())
        self.bind("<Control-q>", lambda _e: self._key_action(self.close_all))
        self.bind("<Control-comma>", lambda _e: self.open_preferences())
        self.bind("<Escape>", lambda _e: self.clear_selection())
        self.bind("<Delete>", lambda _e: self._key_action(self._delete_selected))

    def _key_action(self, fn):
        """Ejecuta un atajo salvo que el foco este en un campo de texto.

        Las teclas se ligan al toplevel y tambien llegan mientras escribes en el
        buscador; sin este filtro, pulsar Supr para corregir una letra enviaria
        los clones seleccionados a la papelera.
        """
        w = self.focus_get()
        if isinstance(w, (tk.Entry, tk.Text)):
            return
        fn()

    def _build_ui(self):
        self.configure(fg_color=theme.BG)
        self._build_sidebar()
        self._build_main()

    def _rebuild(self):
        for w in list(self.winfo_children()):
            w.destroy()
        self._img_cache.clear()
        self.cards = []
        self.title(tr("AppCloner  ·  clonador de apps con sesiones independientes"))
        self._build_ui()
        self.refresh()

    # -------------------------------------------------------------- sidebar
    def _build_sidebar(self):
        bar = ctk.CTkScrollableFrame(self, fg_color=theme.SIDEBAR, corner_radius=0, width=244)
        bar.pack(side="left", fill="y")
        try:
            bar._scrollbar.configure(width=0)
        except Exception:
            pass
        ctk.CTkFrame(self, fg_color=theme.STROKE, width=1, corner_radius=0).pack(side="left", fill="y")

        head = ctk.CTkFrame(bar, fg_color="transparent"); head.pack(fill="x", padx=16, pady=(20, 14))
        logo = self.image_logo()
        if logo:
            ctk.CTkLabel(head, text="", image=logo).pack(side="left")
        box = ctk.CTkFrame(head, fg_color="transparent"); box.pack(side="left", padx=(10, 0))
        ctk.CTkLabel(box, text="AppCloner", font=theme.font(18, "bold"), text_color=theme.TEXT).pack(anchor="w")
        ctk.CTkLabel(box, text=tr("sesiones independientes"), font=theme.font(10), text_color=theme.MUTED).pack(anchor="w")

        self._side_btn(bar, "＋  " + tr("Nuevo clon"), self.new_clone, primary=True)
        self._side_btn(bar, tr("Desde apps instaladas"), self.add_from_installed)
        self._side_btn(bar, tr("Pegar app del portapapeles"), self.paste_app)
        self._side_btn(bar, tr("Crear varios clones"), self.bulk_create)

        ctk.CTkLabel(bar, text=tr("FILTRAR POR ETIQUETA"), font=theme.font(10, "bold"),
                     text_color=theme.FAINT).pack(anchor="w", padx=18, pady=(10, 3))
        self.tag_menu = self._side_menu(bar, [tr("Todas")], self._on_tag)
        ctk.CTkLabel(bar, text=tr("GRUPO"), font=theme.font(10, "bold"),
                     text_color=theme.FAINT).pack(anchor="w", padx=18, pady=(8, 3))
        self.group_menu = self._side_menu(bar, [tr("Todos")], self._on_group)

        ctk.CTkLabel(bar, text=tr("HERRAMIENTAS"), font=theme.font(10, "bold"),
                     text_color=theme.FAINT).pack(anchor="w", padx=18, pady=(12, 3))
        for label, cmd in [(tr("Plantillas"), self.open_templates),
                           (tr("Perfiles de arranque"), self.open_profiles),
                           (tr("Papelera"), self.open_trash),
                           (tr("Preferencias"), self.open_preferences)]:
            ctk.CTkButton(bar, text=label, height=32, anchor="w", fg_color="transparent",
                          hover_color=theme.CARD_HOVER, text_color=theme.TEXT, font=theme.font(12),
                          command=cmd).pack(fill="x", padx=14, pady=1)

        # Las tres funciones de AppCloner Plus, a la vista y con su nombre. Sin
        # Plus, el clic explica que es y deja probarlo; no hay nada escondido.
        ctk.CTkLabel(bar, text="PLUS", font=theme.font(10, "bold"),
                     text_color=theme.FAINT).pack(anchor="w", padx=18, pady=(12, 3))
        for label, cmd in [(tr("Copias automaticas"), self.open_autobackup),
                           (tr("Atajos globales"), self.open_hotkeys),
                           (tr("Organizar ventanas"), self.open_layout)]:
            ctk.CTkButton(bar, text=label, height=32, anchor="w", fg_color="transparent",
                          hover_color=theme.CARD_HOVER, text_color=theme.TEXT, font=theme.font(12),
                          command=cmd).pack(fill="x", padx=14, pady=1)

        foot = ctk.CTkFrame(bar, fg_color="transparent"); foot.pack(fill="x", padx=16, pady=(14, 12))
        self.stats_lbl = ctk.CTkLabel(foot, text="", font=theme.font(11), text_color=theme.MUTED,
                                      anchor="w", justify="left")
        self.stats_lbl.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(foot, text=tr("IDIOMA"), font=theme.font(10, "bold"), text_color=theme.FAINT).pack(anchor="w")
        self.lang_menu = self._side_menu(foot, list(i18n.LANGS.values()), self._on_lang,
                                         i18n.LANGS.get(i18n.current(), "Español"))
        ctk.CTkLabel(foot, text=tr("TEMA"), font=theme.font(10, "bold"), text_color=theme.FAINT).pack(anchor="w", pady=(8, 2))
        self._theme_labels = {"light": tr("Claro"), "dark": tr("Oscuro"), "system": tr("Sistema")}
        self.theme_seg = ctk.CTkSegmentedButton(foot, values=list(self._theme_labels.values()),
                                                command=self._on_theme, fg_color=theme.INPUT,
                                                selected_color=theme.ACCENT, selected_hover_color=theme.ACCENT_HOVER,
                                                unselected_color=theme.INPUT, unselected_hover_color=theme.CARD_HOVER,
                                                text_color=theme.TEXT)
        self.theme_seg.set(self._theme_labels.get(self.settings.get("theme"), tr("Claro")))
        self.theme_seg.pack(fill="x", pady=(0, 8))
        rowb = ctk.CTkFrame(foot, fg_color="transparent"); rowb.pack(fill="x")
        ctk.CTkButton(rowb, text=tr("Carpeta de datos"), height=32, font=theme.font(11), fg_color=theme.INPUT,
                      hover_color=theme.CARD_HOVER, text_color=theme.MUTED, border_width=1, border_color=theme.STROKE,
                      command=self._open_data).pack(side="left", fill="x", expand=True)
        ctk.CTkButton(rowb, text=tr("Mas") + " ▾", width=64, height=32, font=theme.font(11), fg_color=theme.INPUT,
                      hover_color=theme.CARD_HOVER, text_color=theme.MUTED, border_width=1, border_color=theme.STROKE,
                      command=self._more_menu).pack(side="left", padx=(6, 0))
        # Apoyar el proyecto: abre AppCloner Plus, que dentro conserva el enlace
        # de Ko-fi para quien solo quiera dar las gracias.
        self.plus_btn = ctk.CTkButton(
            foot, text=" " + self._plus_label(), height=34, font=theme.font(12, "bold"),
            image=graphics.ctk_glyph("heart", 13, "#ffffff"), compound="left", corner_radius=9,
            fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER, text_color="#ffffff",
            command=self.open_plus)
        self.plus_btn.pack(fill="x", pady=(10, 0))
        ctk.CTkLabel(foot, text=f"v{__version__}", font=theme.font(10), text_color=theme.FAINT).pack(anchor="w", pady=(8, 0))

    def _side_btn(self, parent, text, cmd, primary=False):
        ctk.CTkButton(parent, text=text, height=42 if primary else 34,
                      font=theme.font(14 if primary else 12, "bold" if primary else "normal"),
                      fg_color=theme.ACCENT if primary else theme.INPUT,
                      hover_color=theme.ACCENT_HOVER if primary else theme.CARD_HOVER,
                      text_color=theme.ON_ACCENT if primary else theme.TEXT,
                      border_width=0 if primary else 1, border_color=theme.STROKE,
                      command=cmd).pack(fill="x", padx=16, pady=(4, 4))

    def _side_menu(self, parent, values, cmd, default=None):
        m = ctk.CTkOptionMenu(parent, values=values, command=cmd, fg_color=theme.INPUT, button_color=theme.INPUT,
                              button_hover_color=theme.CARD_HOVER, text_color=theme.TEXT, dropdown_fg_color=theme.CARD,
                              dropdown_hover_color=theme.CARD_HOVER, dropdown_text_color=theme.TEXT)
        if default:
            m.set(default)
        m.pack(fill="x", padx=14)
        return m

    # -------------------------------------------------------------- main
    def _build_main(self):
        wrap = ctk.CTkFrame(self, fg_color="transparent"); wrap.pack(side="left", fill="both", expand=True)
        self._wrap = wrap
        # Fondo con degradado suave (decorativo) detras de todo el contenido.
        self._bg = ctk.CTkLabel(wrap, text="")
        self._bg.place(x=0, y=0, relwidth=1, relheight=1)
        self._bg_size = (0, 0)
        wrap.bind("<Configure>", self._update_bg)

        self.banner = ctk.CTkFrame(wrap, fg_color=theme.ACCENT_SOFT, corner_radius=0, height=0)
        # (se muestra si hay actualizacion)

        bar = ctk.CTkFrame(wrap, fg_color="transparent"); bar.pack(fill="x", padx=28, pady=(20, 6))
        self._topbar = bar
        left = ctk.CTkFrame(bar, fg_color="transparent"); left.pack(side="left", anchor="w")
        ctk.CTkLabel(left, text=tr("Mis clones"), font=theme.font(24, "bold"), text_color=theme.TEXT).pack(anchor="w")
        underline = graphics.gradient_image(58, 4, theme.ACCENT, theme.ACCENT2, vertical=False)
        if underline:
            self._underline = underline
            ctk.CTkLabel(left, text="", image=underline).pack(anchor="w", pady=(3, 2))
        self.subtitle = ctk.CTkLabel(left, text="", font=theme.font(12), text_color=theme.MUTED)
        self.subtitle.pack(anchor="w", pady=(1, 0))
        right = ctk.CTkFrame(bar, fg_color="transparent"); right.pack(side="right", anchor="e")
        self.search = ctk.CTkEntry(right, width=190, height=36, fg_color=theme.INPUT, border_color=theme.INPUT_BORDER,
                                   text_color=theme.TEXT, placeholder_text=tr("Buscar…"))
        self.search.pack(side="left", padx=(0, 8))
        self.search.bind("<KeyRelease>", lambda _e: self.refresh())
        self._sort_labels = {"manual": tr("Manual"), "name": tr("Nombre"), "recent": tr("Recientes"), "used": tr("Mas usados")}
        self.sort_menu = ctk.CTkOptionMenu(right, width=130, values=list(self._sort_labels.values()),
                                           command=self._on_sort, fg_color=theme.INPUT, button_color=theme.INPUT,
                                           button_hover_color=theme.CARD_HOVER, text_color=theme.TEXT,
                                           dropdown_fg_color=theme.CARD, dropdown_hover_color=theme.CARD_HOVER,
                                           dropdown_text_color=theme.TEXT)
        self.sort_menu.set(self._sort_labels.get(self.sort, tr("Manual")))
        self.sort_menu.pack(side="left", padx=(0, 8))
        self._view_icon = {"grid": "☰", "list": "▦", "icons": "◳"}
        self.view_btn = ctk.CTkButton(right, text=self._view_icon.get(self.view, "☰"), width=40, height=36,
                                      fg_color=theme.INPUT, hover_color=theme.CARD_HOVER, text_color=theme.TEXT,
                                      font=theme.font(15), command=self._cycle_view)
        self.view_btn.pack(side="left", padx=(0, 8))
        Tooltip(self.view_btn, tr("Cambiar vista (cuadricula / lista / iconos)"))
        ctk.CTkButton(right, text=tr("Cerrar todo"), height=36, font=theme.font(12), fg_color=theme.INPUT,
                      hover_color=theme.RED_SOFT, text_color=theme.MUTED, border_width=1, border_color=theme.STROKE,
                      command=self.close_all).pack(side="left")

        # barra de accion en lote (multiseleccion)
        self.bulk = ctk.CTkFrame(wrap, fg_color=theme.ACCENT_SOFT, corner_radius=10)
        self.bulk_lbl = ctk.CTkLabel(self.bulk, text="", font=theme.font(12, "bold"), text_color=theme.ACCENT)
        self.bulk_lbl.pack(side="left", padx=14, pady=8)
        for label, cmd in [(tr("Abrir"), self._bulk_open), (tr("Cerrar"), self._bulk_close),
                           (tr("Duplicar"), self._duplicate_selected),
                           (tr("Grupo…"), self._bulk_group), (tr("Archivar"), self._bulk_archive),
                           (tr("Eliminar"), self._delete_selected)]:
            ctk.CTkButton(self.bulk, text=label, height=30, font=theme.font(11), fg_color=theme.CARD,
                          hover_color=theme.CARD_HOVER, text_color=theme.TEXT, border_width=1,
                          border_color=theme.STROKE, command=cmd).pack(side="left", padx=(0, 6), pady=8)
        ctk.CTkButton(self.bulk, text="✕", width=30, height=30, font=theme.font(12), fg_color="transparent",
                      hover_color=theme.CARD_HOVER, text_color=theme.MUTED,
                      command=self.clear_selection).pack(side="right", padx=8)

        self.toast = ctk.CTkLabel(wrap, text="", font=theme.font(11), text_color=theme.ACCENT, anchor="w")
        self.toast.pack(fill="x", padx=30)
        self.grid_frame = ctk.CTkScrollableFrame(wrap, fg_color="transparent")
        self.grid_frame.pack(fill="both", expand=True, padx=18, pady=(4, 16))
        self.grid_frame.bind("<Configure>", lambda _e: self._relayout())

        self.empty = ctk.CTkFrame(wrap, fg_color="transparent")
        logo = self.image_logo(64)
        if logo:
            ctk.CTkLabel(self.empty, text="", image=logo).pack(pady=(70, 12))
        ctk.CTkLabel(self.empty, text=tr("Aun no tienes clones"), font=theme.font(19, "bold"),
                     text_color=theme.TEXT).pack()
        ctk.CTkLabel(self.empty, text=tr("Crea uno y elige la app que quieres duplicar.\n"
                                         "Cada clon tendra su propio inicio de sesion."),
                     font=theme.font(13), text_color=theme.MUTED, justify="center").pack(pady=(6, 18))
        ctk.CTkButton(self.empty, text="＋  " + tr("Crear mi primer clon"), height=44, width=230,
                      font=theme.font(14, "bold"), fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
                      text_color=theme.ON_ACCENT, command=self.new_clone).pack()

    # -------------------------------------------------------------- imagenes
    def image_logo(self, size: int = 30):
        key = f"__logo{size}"
        if key in self._img_cache:
            return self._img_cache[key]
        try:
            pil = Image.open(paths.resource("appcloner/assets/appcloner.png")).convert("RGBA")
            img = ctk.CTkImage(light_image=pil, dark_image=pil, size=(size, size))
            self._img_cache[key] = img
            return img
        except Exception:
            return None

    def image_for(self, clone: Clone, size: int = 42) -> ctk.CTkImage:
        key = f"{clone.id}:{clone.accent}:{clone.icon}:{size}"
        if key in self._img_cache:
            return self._img_cache[key]
        pil = None
        if clone.icon and Path(clone.icon).exists():
            try:
                pil = Image.open(clone.icon).convert("RGBA")
            except OSError:
                pil = None
        if pil is None:
            pil = graphics.avatar(clone.name, clone.accent, 64) or icons.make_avatar(clone.name, clone.accent, 64)
        img = ctk.CTkImage(light_image=pil, dark_image=pil, size=(size, size))
        self._img_cache[key] = img
        return img

    # -------------------------------------------------------------- datos
    def human_date(self, iso) -> str:
        if not iso:
            return tr("nunca")
        try:
            dt = datetime.fromisoformat(iso)
            if dt.tzinfo:
                dt = dt.astimezone()
            return dt.strftime("%d/%m/%Y %H:%M")
        except Exception:
            return str(iso)

    def _ordered(self) -> list[Clone]:
        clones = [c for c in self.manager.clones if self.show_archived or not c.archived]
        key = {"name": lambda c: c.name.lower(), "recent": lambda c: c.last_opened or "",
               "used": lambda c: c.usage_count or 0, "manual": lambda c: c.position}.get(
            self.sort, lambda c: c.position)
        clones.sort(key=key, reverse=self.sort in ("recent", "used"))
        clones.sort(key=lambda c: (c.group or "￿"))   # agrupar
        clones.sort(key=lambda c: not c.favorite)
        return clones

    def _filtered(self) -> list[Clone]:
        q = self.search.get().strip().lower() if hasattr(self, "search") else ""
        out = []
        for c in self._ordered():
            # Buscar tambien en notas y grupo: con veinte clones de la misma app,
            # el nombre del .exe no distingue nada y la nota («cuenta del banco»)
            # es justo lo que la persona recuerda.
            if q and not any(q in h for h in (
                    c.name.lower(), c.target_name.lower(), (c.notes or "").lower(),
                    (c.group or "").lower(), *(t.lower() for t in c.tags))):
                continue
            if self.tag_filter != "Todas" and self.tag_filter not in c.tags:
                continue
            if getattr(self, "group_filter", "Todos") != "Todos" and c.group != self.group_filter:
                continue
            out.append(c)
        return out

    def _all_tags(self):
        s = set()
        for c in self.manager.clones:
            s.update(c.tags)
        return sorted(s)

    # -------------------------------------------------------------- refresco
    def refresh(self):
        for cell in getattr(self, "cells", []):
            cell.destroy()
        self.cards = []
        self.cells = []
        for clone in self._filtered():
            if self.view == "list":
                card = CloneCard(self.grid_frame, self, clone, "list")
                self.cards.append(card); self.cells.append(card)
            else:
                cell = ctk.CTkFrame(self.grid_frame, fg_color="transparent")
                cell.grid_propagate(False); cell.pack_propagate(False)
                shadow = ctk.CTkLabel(cell, text=""); shadow.place(x=0, y=0)
                card = CloneCard(cell, self, clone, self.view)
                cell._card = card; cell._shadow = shadow; cell._clone = clone
                self.cards.append(card); self.cells.append(cell)
        has_any = bool([c for c in self.manager.clones if self.show_archived or not c.archived])
        if not has_any:
            self.grid_frame.pack_forget(); self.empty.pack(fill="both", expand=True)
        else:
            self.empty.pack_forget()
            self.grid_frame.pack(fill="both", expand=True, padx=18, pady=(4, 16))
        self.tag_menu.configure(values=[tr("Todas")] + self._all_tags())
        self.group_menu.configure(values=[tr("Todos")] + self.manager.all_groups())
        self._update_counts()
        for c in self.cards:
            c.refresh_running()
        self._relayout()
        self._update_bulk_bar()
        if self.tray.icon:
            self.tray.refresh()

    @staticmethod
    def _cell_clone(cell):
        return getattr(cell, "clone", None) or getattr(cell, "_clone", None)

    def _relayout(self):
        for h in getattr(self, "_group_headers", []):
            h.destroy()
        self._group_headers = []
        if not getattr(self, "cells", None):
            return
        width = self.grid_frame.winfo_width()
        m = 9
        if self.view == "grid":
            cellw, cellh = GRID_W + 2 * m, GRID_H + 2 * m
        elif self.view == "icons":
            cellw, cellh = ICON_W + 2 * m, ICON_H + 2 * m
        else:
            cellw = cellh = 99999
        cols = 1 if self.view == "list" else max(1, min(6, width // (cellw + 6)))
        for cell in self.cells:
            cell.grid_forget()
        for i in range(8):
            self.grid_frame.grid_columnconfigure(i, weight=1 if i < cols else 0)
        # sombra (segun tema)
        shadow_img = None
        if self.view != "list":
            sc, sa, sb = ("#8b98b4", 60, 9) if theme.MODE == "light" else ("#000000", 130, 10)
            shadow_img = graphics.card_shadow(cellw, cellh, color=sc, alpha=sa, blur=sb)
        grouped = self._has_multiple_groups()
        row = col = 0
        cur = object()
        for cell in self.cells:
            g = (self._cell_clone(cell).group or "") if self._cell_clone(cell) else ""
            if grouped and g != cur:
                if col != 0:
                    row += 1; col = 0
                header = ctk.CTkLabel(self.grid_frame, text=(g or tr("Sin grupo")).upper(),
                                      font=theme.font(11, "bold"), text_color=theme.FAINT, anchor="w")
                header.grid(row=row, column=0, columnspan=max(cols, 1), sticky="w", padx=12, pady=(12, 2))
                self._group_headers.append(header)
                row += 1
                cur = g
            if self.view == "list":
                cell.grid(row=row, column=col, padx=8, pady=6, sticky="ew")
            else:
                cell.configure(width=cellw, height=cellh)
                if shadow_img is not None:
                    cell._shadow.configure(image=shadow_img); cell._shadow.place(x=0, y=0)
                cell._card.place(x=m, y=m - 2)
                cell.grid(row=row, column=col, padx=0, pady=0, sticky="n")
            col += 1
            if col >= cols:
                col = 0; row += 1

    def _has_multiple_groups(self):
        gs = {(self._cell_clone(c).group or "") for c in self.cells if self._cell_clone(c)}
        return len(gs) > 1

    def _update_bg(self, _e=None):
        if not hasattr(self, "_bg"):
            return
        w = max(1, self._wrap.winfo_width())
        h = max(1, self._wrap.winfo_height())
        if abs(w - self._bg_size[0]) < 24 and abs(h - self._bg_size[1]) < 24:
            return
        self._bg_size = (w, h)
        img = graphics.gradient_image(w, h, theme.BG, theme.BG2, diag=True)
        if img:
            self._bg_img = img
            self._bg.configure(image=img)

    def _poll(self):
        self.manager.reconcile_usage()
        for card in self.cards:
            try:
                card.refresh_running()
            except Exception:
                pass
        self._update_counts()
        self._check_pending_preset()
        # Si la prueba de Plus vence con la app abierta, los atajos se sueltan en
        # ese momento: registrados, seguirian quitandoles teclas a las demas apps.
        if self.hotkeys.running and not self.plus_active():
            self.apply_hotkeys()
        # Y el boton de la barra dice los dias que quedan: con la app abierta de
        # un dia para otro, o al vencer la prueba, tiene que cambiar solo.
        self._refresh_plus_button()
        self.after(1500, self._poll)

    def _check_pending_preset(self):
        """Recoge un 'Nuevo clon' que otra invocacion (menu contextual con la app
        ya abierta) dejo pendiente, en vez de abrir un segundo gestor."""
        try:
            f = paths.data_dir() / "pending_clone.json"
            if not f.exists():
                return
            data = json.loads(f.read_text(encoding="utf-8"))
            f.unlink()
            self.show_from_tray()
            if isinstance(data, dict) and data.get("target"):
                self.after(50, lambda: self.new_clone(preset=data))
        except Exception:
            pass

    def _update_counts(self):
        n = len([c for c in self.manager.clones if not c.archived])
        run = self.manager.running_count()
        self.subtitle.configure(text=(tr("1 clon  ·  {run} en ejecucion").format(run=run) if n == 1
                                      else tr("{n} clones  ·  {run} en ejecucion").format(n=n, run=run)))
        try:
            size = self.manager.total_size_mb()
        except Exception:
            size = 0.0
        self.stats_lbl.configure(text=tr("{n} clones · {run} activos").format(n=n, run=run) + "\n"
                                 + tr("{size} MB en disco").format(size=f"{size:.0f}"))

    # -------------------------------------------------------------- toast/espera
    def _toast(self, text, color=None):
        self.toast.configure(text=text, text_color=color or theme.ACCENT)
        self.after(2600, lambda: self.toast.configure(text=""))
        if self.settings.get("notifications") and color == theme.GREEN:
            winextra.toast("AppCloner", text)

    def _run_busy(self, message, work, done=None):
        busy = BusyDialog(self, message)
        state: dict = {}

        def worker():
            try:
                state["value"] = work()
            except Exception as exc:  # noqa: BLE001
                state["error"] = exc
            self.after(0, finish)

        def finish():
            busy.close()
            if "error" in state:
                alert(self, tr("Ha ocurrido un problema"), str(state["error"]))
            elif done:
                done(state.get("value"))
        threading.Thread(target=worker, daemon=True).start()

    # -------------------------------------------------------------- selección
    def toggle_selection(self, cid):
        if cid in self.selected:
            self.selected.discard(cid)
        else:
            self.selected.add(cid)
        for c in self.cards:
            c._apply_selection()
        self._update_bulk_bar()

    def clear_selection(self):
        self.selected.clear()
        for c in self.cards:
            c._apply_selection()
        self._update_bulk_bar()

    def select_all(self):
        """Ctrl+A: selecciona los clones que se estan viendo (no los filtrados)."""
        self.selected = {c.id for c in self._filtered()}
        for c in self.cards:
            c._apply_selection()
        self._update_bulk_bar()

    def _update_bulk_bar(self):
        if self.selected:
            self.bulk_lbl.configure(text=tr("{n} seleccionados").format(n=len(self.selected)))
            self.bulk.pack(fill="x", padx=28, pady=(0, 6), before=self.toast)
        else:
            self.bulk.pack_forget()

    def _selected_clones(self):
        return [c for c in self.manager.clones if c.id in self.selected]

    def _bulk_open(self):
        for c in self._selected_clones():
            if not self.needs_pw(c):
                self.launch_clone(c)
        self.clear_selection()

    def _bulk_close(self):
        for c in self._selected_clones():
            if self.manager.is_running(c.id):
                self.manager.terminate(c)
        self.clear_selection(); self.refresh()

    def _bulk_group(self):
        g = prompt(self, tr("Grupo"), tr("Nombre del grupo (vacio = sin grupo):"))
        if g is None:
            return
        for c in self._selected_clones():
            c.group = g.strip(); self.manager.save(c)
        self.clear_selection(); self.refresh()

    def _bulk_archive(self):
        for c in self._selected_clones():
            c.archived = True; self.manager.save(c)
        self.clear_selection(); self.refresh()

    def _delete_selected(self):
        cl = self._selected_clones()
        if not cl:
            return
        if not self.settings.get("confirm_delete") or ask(
                self, tr("Eliminar"), tr("¿Enviar {n} clones a la papelera?").format(n=len(cl)),
                ok_text=tr("Eliminar"), danger=True):
            for c in cl:
                self.manager.delete(c)
            self.clear_selection(); self.refresh()

    # -------------------------------------------------------------- tema/vista/idioma
    def _on_theme(self, value):
        mode = next((k for k, v in self._theme_labels.items() if v == value), "light")
        self.settings.set("theme", mode)
        self._apply_scale_and_theme(); self._rebuild()

    def _on_lang(self, value):
        code = next((k for k, v in i18n.LANGS.items() if v == value), "es")
        self.settings.set("language", code); i18n.set_language(code); self._rebuild()

    def _cycle_view(self):
        order = ["grid", "list", "icons"]
        self.view = order[(order.index(self.view) + 1) % 3]
        self.settings.set("view", self.view)
        self.view_btn.configure(text=self._view_icon[self.view]); self.refresh()

    def _on_sort(self, value):
        self.sort = next((k for k, v in self._sort_labels.items() if v == value), "manual")
        self.settings.set("sort", self.sort); self.refresh()

    def _on_tag(self, value):
        self.tag_filter = "Todas" if value == tr("Todas") else value; self.refresh()

    def _on_group(self, value):
        self.group_filter = "Todos" if value == tr("Todos") else value; self.refresh()

    def apply_preferences(self):
        self._apply_scale_and_theme()
        if self.settings.get("minimize_to_tray") and self.tray.available() and not self.tray.icon:
            self.tray.start()
        self._rebuild()

    def _more_menu(self):
        m = tk.Menu(self, tearoff=0, bg=theme.CARD, fg=theme.TEXT, activebackground=theme.ACCENT,
                    activeforeground=theme.ON_ACCENT, bd=0, relief="flat", font=(theme.FONT, 10))
        m.add_command(label="  " + tr("Exportar configuracion…"), command=self.export_config)
        m.add_command(label="  " + tr("Importar configuracion…"), command=self.import_config)
        m.add_command(label="  " + tr("Restaurar copia de un clon…"), command=self.restore_backup)
        m.add_separator()
        m.add_command(label="  " + (tr("Ocultar archivados") if self.show_archived else tr("Mostrar archivados")),
                      command=self._toggle_archived)
        m.add_command(label="  " + tr("Registro de eventos"), command=self.open_log)
        m.add_command(label="  " + tr("Ayuda"), command=self.open_help)
        m.add_command(label="  " + tr("Buscar actualizaciones"), command=self._check_updates_now)
        m.add_separator()
        m.add_command(label="  " + tr("Cerrar todos los clones"), command=self.close_all)
        m.add_command(label="  AppCloner Plus", command=self.open_plus)
        m.add_command(label="  " + tr("Acerca de AppCloner"), command=lambda: AboutDialog(self, __version__))
        try:
            m.tk_popup(self.winfo_pointerx(), self.winfo_pointery())
        finally:
            m.grab_release()

    def _toggle_archived(self):
        self.show_archived = not self.show_archived; self.refresh()

    # -------------------------------------------------------------- acciones clon
    def _safe_sync(self, fn, clone):
        try:
            fn(clone)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as exc:
            alert(self, tr("Aviso"), tr("No se pudo actualizar un acceso directo:\n{error}").format(error=exc))

    def _apply_result(self, clone, r):
        clone.name = r["name"]
        if r["target"] != clone.target:
            clone.target = r["target"]; clone.icon = None
        clone.args = r["args"]; clone.accent = r["accent"]; clone.tags = r["tags"]
        clone.group = r["group"]; clone.notes = r["notes"]; clone.extra_env = r["extra_env"]
        clone.desktop_shortcut = r["desktop_shortcut"]; clone.start_menu = r["start_menu"]
        clone.startup = r["startup"]; clone.full_sandbox = r["full_sandbox"]
        clone.launch_mode = r["launch_mode"]; clone.sandbox_box = r["sandbox_box"]
        clone.run_account = r["run_account"]; clone.proxy = r["proxy"]; clone.user_agent = r["user_agent"]
        clone.monitor = r["monitor"]; clone.remember_window = r["remember_window"]
        clone.on_close = r["on_close"]; clone.disk_limit_mb = r["disk_limit_mb"]
        clone.ephemeral = r["ephemeral"]; clone.locked = r["locked"]
        clone.isolate_webview2 = r["isolate_webview2"]

    def new_clone(self, preset=None):
        dlg = CloneDialog(self, preset=preset)
        self.wait_window(dlg)
        if dlg.result:
            r = dlg.result
            clone = self.manager.create(r["name"], r["target"], r["args"], r["accent"],
                                        full_sandbox=r["full_sandbox"], desktop_shortcut=r["desktop_shortcut"],
                                        notes=r["notes"], tags=r["tags"], extra_env=r["extra_env"])
            self._apply_result(clone, r)
            self.manager.save(clone)
            self._safe_sync(self.manager.sync_all_shortcuts, clone)
            self.refresh()

    def edit_clone(self, clone):
        dlg = CloneDialog(self, clone)
        self.wait_window(dlg)
        if dlg.result:
            self._apply_result(clone, dlg.result)
            self.manager.save(clone)
            self._safe_sync(self.manager.sync_all_shortcuts, clone)
            self._img_cache.clear(); self.refresh()

    def duplicate_clone(self, clone):
        """Duplicar con opciones: cuantas copias y si se copia la sesion."""
        dlg = DuplicateDialog(self, self, clone)
        self.wait_window(dlg)
        if dlg.result:
            self._run_duplicate(clone, dlg.result)

    def quick_duplicate(self, clone):
        """Una copia, sin preguntar nada. Para cuando ya sabes lo que quieres."""
        made = self.manager.duplicate(clone, shortcuts_too=clone.desktop_shortcut)
        self._img_cache.clear()
        self.refresh()
        if made:
            self._toast(tr("Creado «{name}»").format(name=made[0].name), theme.GREEN)

    def _run_duplicate(self, clone, r):
        """Ejecuta el duplicado en segundo plano con barra de progreso.

        La copia de la sesion puede ser de varios GB: si corriera en el hilo de la
        interfaz, la ventana se quedaria congelada sin decir nada durante minutos.
        """
        n_clones = len(r["names"])
        title = (tr("Duplicando «{name}»…").format(name=clone.name) if n_clones == 1
                 else tr("Creando {n} clones…").format(n=n_clones))
        prog = LazyProgress(self, title)
        state: dict = {}

        def on_progress(idx, total_clones, done, total_files):
            frac = (idx + (done / total_files if total_files else 0.0)) / max(1, total_clones)
            if total_files:
                text = tr("Copiando la sesion: {done} de {total} archivos").format(
                    done=done, total=total_files)
            else:
                text = tr("Clon {done} de {total}").format(done=idx, total=total_clones)
            try:
                self.after(0, lambda: prog.update_progress(frac, text))
            except Exception:
                pass

        def worker():
            try:
                state["made"] = self.manager.duplicate(
                    clone, names=r["names"], copy_session=r["copy_session"],
                    include_cache=r["include_cache"], accent=r["accent"],
                    shortcuts_too=r["desktop_shortcut"],
                    on_progress=on_progress, cancel=prog.cancel_event)
            except Exception as exc:      # noqa: BLE001
                state["error"] = exc
            try:
                self.after(0, finish)
            except Exception:
                pass

        def finish():
            prog.close()
            self._img_cache.clear()
            self.refresh()
            if "error" in state:
                alert(self, tr("No se pudo duplicar"), str(state["error"]))
                return
            made = state.get("made") or []
            if not made:
                self._toast(tr("Duplicado cancelado"), theme.AMBER)
                return
            if len(made) == 1:
                msg = tr("Creado «{name}»").format(name=made[0].name)
            else:
                msg = tr("{n} clones creados").format(n=len(made))
            if r["copy_session"]:
                msg += "  ·  " + tr("con la sesion copiada")
            self._toast(msg, theme.GREEN)
            if r.get("open_after"):
                self.after(300, lambda: self.launch_clone(made[0]))

        threading.Thread(target=worker, daemon=True).start()

    def copy_session_to(self, clone):
        """Reemplaza la sesion de `clone` por la de otro clon que el usuario elija."""
        dlg = CopySessionDialog(self, self, clone)
        self.wait_window(dlg)
        if not dlg.result:
            return
        src = dlg.result["source"]
        if not ask(self, tr("Copiar sesion"),
                   tr("Se borrara la sesion actual de «{dst}» y se pondra una copia "
                      "de la de «{src}». Esto no se puede deshacer.").format(
                          dst=clone.name, src=src.name),
                   ok_text=tr("Copiar sesion"), danger=True):
            return
        prog = LazyProgress(self, tr("Copiando la sesion de «{name}»…").format(name=src.name))
        state: dict = {}

        def on_progress(done, total, _name):
            frac = done / total if total else 1.0
            try:
                self.after(0, lambda: prog.update_progress(
                    frac, tr("Copiando la sesion: {done} de {total} archivos").format(
                        done=done, total=total)))
            except Exception:
                pass

        def worker():
            try:
                state["rep"] = self.manager.copy_session_into(
                    src, clone, include_cache=dlg.result["include_cache"],
                    on_progress=on_progress, cancel=prog.cancel_event)
            except Exception as exc:      # noqa: BLE001
                state["error"] = exc
            try:
                self.after(0, finish)
            except Exception:
                pass

        def finish():
            prog.close()
            self.refresh()
            if "error" in state:
                alert(self, tr("No se pudo copiar la sesion"), str(state["error"]))
                return
            rep = state.get("rep")
            if rep and rep.cancelled:
                self._toast(tr("Copia cancelada: la sesion quedo a medias"), theme.AMBER)
            elif rep:
                self._toast(tr("Sesion copiada: {n} archivos").format(n=rep.files), theme.GREEN)

        threading.Thread(target=worker, daemon=True).start()

    def _duplicate_selected(self):
        cl = self._selected_clones()
        if not cl:
            self._toast(tr("Selecciona un clon con Ctrl+clic"))
            return
        if len(cl) == 1:
            self.clear_selection()
            self.duplicate_clone(cl[0])
            return
        if not ask(self, tr("Duplicar"),
                   tr("¿Crear una copia de cada uno de los {n} clones seleccionados? "
                      "Empezaran con la sesion vacia.").format(n=len(cl)),
                   ok_text=tr("Duplicar")):
            return
        made = []
        for c in cl:
            made += self.manager.duplicate(c, shortcuts_too=c.desktop_shortcut)
        self.clear_selection()
        self._img_cache.clear()
        self.refresh()
        self._toast(tr("{n} clones creados").format(n=len(made)), theme.GREEN)

    def paste_app(self):
        """Ctrl+V: crea un clon con la app que haya en el portapapeles.

        Acepta tanto «Copiar como ruta» (texto) como «Copiar» a secas (lista de
        archivos), y resuelve los accesos directos a su ejecutable.
        """
        text = ""
        try:
            text = self.clipboard_get()
        except Exception:
            text = ""                     # el portapapeles no tiene texto: CF_HDROP

        def work():
            return clipboard.app_in_clipboard(text)

        def done(exe):
            if not exe:
                self._toast(tr("En el portapapeles no hay ninguna app (.exe o acceso "
                               "directo)"), theme.AMBER)
                return
            self.new_clone(preset={"name": clipboard.suggested_name(exe), "target": exe})
        self._run_busy(tr("Leyendo el portapapeles…"), work, done)

    def relocate_app(self, clone):
        path = filedialog.askopenfilename(parent=self, title=tr("Elige el nuevo .exe de la app"),
                                          filetypes=[(tr("Aplicaciones"), "*.exe"), (tr("Todos"), "*.*")])
        if not path:
            return
        clone.target = os.path.normpath(path); clone.icon = None
        self.manager.save(clone); self._safe_sync(self.manager.sync_all_shortcuts, clone)
        self._img_cache.clear(); self._toast(tr("Ruta de la app actualizada")); self.refresh()

    def repair_clone(self, clone):
        """Revisa el clon y arregla ruta, icono y accesos directos."""
        def work():
            try:
                done = self.manager.repair(clone)
            except Exception as exc:                       # nunca dejar la UI colgada
                done = [tr("No se pudo revisar el clon: {error}").format(error=exc)]
            self.after(0, lambda: finish(done))

        def finish(done):
            self._img_cache.clear()
            self.refresh()
            alert(self, tr("Revision de «{name}»").format(name=clone.name),
                  "\n\n".join("• " + d for d in done))

        self._toast(tr("Revisando «{name}»…").format(name=clone.name))
        threading.Thread(target=work, daemon=True).start()

    def toggle_favorite(self, clone):
        clone.favorite = not clone.favorite; self.manager.save(clone); self.refresh()

    def move_clone(self, clone, delta):
        self.manager.move(clone, delta)
        if self.sort != "manual":
            self.sort = "manual"; self.settings.set("sort", "manual"); self.sort_menu.set(self._sort_labels["manual"])
        self.refresh()

    def toggle_shortcut(self, clone, kind):
        if kind == "desktop":
            clone.desktop_shortcut = not clone.desktop_shortcut; self._safe_sync(self.manager.sync_desktop_shortcut, clone)
        elif kind == "start_menu":
            clone.start_menu = not clone.start_menu; self._safe_sync(self.manager.sync_start_menu, clone)
        elif kind == "startup":
            clone.startup = not clone.startup; self._safe_sync(self.manager.sync_startup, clone)
        self.refresh()

    def copy_launch_command(self, clone):
        try:
            self.clipboard_clear(); self.clipboard_append(self.manager.copy_command(clone))
            self._toast(tr("Comando de lanzamiento copiado al portapapeles"))
        except Exception:
            pass

    def show_details(self, clone):
        DetailsDialog(self, self, clone)

    def delete_clone(self, clone):
        if not self.settings.get("confirm_delete") or ask(
                self, tr("Eliminar clon"),
                tr("¿Enviar «{name}» a la papelera? Podras restaurarlo despues.").format(name=clone.name),
                ok_text=tr("Eliminar"), danger=True):
            self.manager.delete(clone); self.refresh()

    def reset_clone(self, clone):
        if ask(self, tr("Reiniciar sesion"),
               tr("¿Borrar los datos de sesion de «{name}»? Tendras que iniciar sesion de nuevo.").format(name=clone.name),
               ok_text=tr("Reiniciar"), danger=True):
            self.manager.reset_session(clone); self._toast(tr("Sesion del clon reiniciada"))

    def archive_clone(self, clone):
        clone.archived = not clone.archived; self.manager.save(clone); self.refresh()

    def clear_cache(self, clone):
        def work():
            return self.manager.clear_cache(clone)

        def done(freed):
            self.manager.save(clone)
            self._toast(tr("Cache borrada: {mb} MB liberados").format(mb=freed), theme.GREEN)
        self._run_busy(tr("Borrando cache…"), work, done)

    def encrypt_clone(self, clone):
        turn_on = not clone.encrypted

        def work():
            return self.manager.set_encrypted(clone, turn_on)

        def done(ok):
            if ok:
                self._toast(tr("Carpeta cifrada") if turn_on else tr("Cifrado desactivado"), theme.GREEN)
            else:
                alert(self, tr("Aviso"), tr("No se pudo cambiar el cifrado (EFS puede no estar disponible)."))
            self.refresh()
        self._run_busy(tr("Aplicando cifrado…"), work, done)

    def backup_clone(self, clone):
        path = filedialog.asksaveasfilename(parent=self, title=tr("Copia de seguridad del clon"),
                                            defaultextension=".acbackup",
                                            initialfile=f"{clone.name}.acbackup",
                                            filetypes=[("AppCloner backup", "*.acbackup"), ("ZIP", "*.zip")])
        if not path:
            return
        self._run_busy(tr("Creando copia de seguridad…"), lambda: self.manager.backup_clone(clone, path),
                       lambda _v: self._toast(tr("Copia guardada"), theme.GREEN))

    def save_as_template(self, clone):
        name = prompt(self, tr("Guardar como plantilla"), tr("Nombre de la plantilla:"), placeholder=clone.name)
        if not name:
            return
        from ..core.templates import Template
        t = Template.new(name, target=clone.target, args=clone.args, accent=clone.accent, tags=list(clone.tags),
                         extra_env=dict(clone.extra_env), launch_mode=clone.launch_mode,
                         sandbox_box=clone.sandbox_box, full_sandbox=clone.full_sandbox,
                         proxy=clone.proxy, user_agent=clone.user_agent,
                         desktop_shortcut=clone.desktop_shortcut, notes=clone.notes)
        self.manager.templates.add(t)
        self._toast(tr("Plantilla guardada"), theme.GREEN)

    def schedule_clone(self, clone, when):
        if when == "off":
            schedule.unschedule_clone(clone.id); self._toast(tr("Programacion quitada")); return
        t = "09:00"
        if when == "DAILY":
            t = prompt(self, tr("Hora diaria"), tr("Hora en formato 24h (HH:MM):"), placeholder="09:00") or "09:00"
        ok = schedule.schedule_clone(clone.id, clone.name, when, t)
        self._toast(tr("Apertura programada") if ok else tr("No se pudo programar"),
                    theme.GREEN if ok else theme.RED)

    def add_to_profile(self, clone, profile):
        if clone.id not in profile.clone_ids:
            profile.clone_ids.append(clone.id); self.manager.profiles.update(profile)
        self._toast(tr("Anadido a «{name}»").format(name=profile.name), theme.GREEN)

    def open_in_monitor(self, clone, idx):
        clone.monitor = idx; self.manager.save(clone)
        if self.manager.is_running(clone.id):
            self.manager.apply_window(clone)
        self._toast(tr("Se abrira en el monitor {n}").format(n=idx + 1))

    # -------------------------------------------------------------- lanzar
    def needs_pw(self, clone):
        return self.manager.needs_password(clone)

    def launch_clone(self, clone):
        if clone.locked and security.has_pin():
            p = prompt(self, tr("PIN"), tr("Introduce el PIN para abrir «{name}».").format(name=clone.name), secret=True)
            if not p or not security.verify_pin(p):
                self._toast(tr("PIN incorrecto"), theme.RED); return
        password = None
        if self.needs_pw(clone):
            password = prompt(self, tr("Contrasena de Windows"),
                              tr("Contrasena de la cuenta «{acc}»:").format(acc=clone.run_account), secret=True)
            if password is None:
                return
        already = self.manager.is_running(clone.id)
        try:
            self.manager.launch(clone, password=password)
        except LaunchError as exc:
            alert(self, tr("No se pudo abrir el clon"), str(exc)); self.refresh(); return
        if already:
            self._toast(tr("«{name}» ya estaba abierta").format(name=clone.name))
        else:
            self._toast(tr("Abriendo «{name}»…").format(name=clone.name), theme.GREEN)
        self.after(400, lambda: [c.refresh_running() for c in self.cards])
        self.after(1200, lambda: self.manager.apply_window(clone))
        self.after(1600, lambda: self._post_launch(clone))
        # El diagnostico del arranque lo calcula un hilo que vigila unos segundos:
        # se vuelve a preguntar mas tarde, cuando ya se sabe si la app se mantuvo.
        self.after(6000, lambda: self._post_launch(clone, late=True))

    def _post_launch(self, clone, late: bool = False):
        msg = self.manager.check_launch(clone)
        if msg:
            alert(self, tr("Aviso al abrir el clon"), msg)
        for note in self.manager.launch_notes(clone):
            self._toast(note, theme.AMBER)
        if late:
            return
        # Tamano cacheado: `profile_size_mb()` recorre el disco entero y aqui
        # estamos en el hilo de la interfaz. Lo mantiene al dia el hilo de fondo.
        size = self.manager.profile_size(clone, cached=True)
        if clone.disk_limit_mb and size > clone.disk_limit_mb:
            self._toast(tr("«{name}» supera su limite de disco").format(name=clone.name), theme.AMBER)

    def terminate_clone(self, clone):
        self.manager.terminate(clone); self._toast(tr("«{name}» detenido").format(name=clone.name))
        self.after(300, lambda: [c.refresh_running() for c in self.cards])

    def close_all(self):
        run = self.manager.running_count()
        if run == 0:
            self._toast(tr("No hay clones en ejecucion")); return
        if ask(self, tr("Cerrar todos"), tr("¿Cerrar los {run} clones en ejecucion?").format(run=run), ok_text=tr("Cerrar todo")):
            n = self.manager.close_all(); self._toast(tr("{n} clones cerrados").format(n=n))
            self.after(400, self.refresh)

    def run_profile(self, profile):
        n = self.manager.launch_profile(profile)
        self._toast(tr("Abriendo {n} clones…").format(n=n), theme.GREEN)
        self.after(600, self.refresh)
        if n and self.settings.get("layout_profiles") and self.plus_active():
            self._tile_when_ready(list(profile.clone_ids), expect=n)

    # -------------------------------------------------------------- menu tarjeta
    def card_menu(self, clone, event, card):
        c = clone
        m = tk.Menu(self, tearoff=0, bg=theme.CARD, fg=theme.TEXT, activebackground=theme.ACCENT,
                    activeforeground=theme.ON_ACCENT, bd=0, relief="flat", font=(theme.FONT, 10))
        m.add_command(label="  " + tr("Abrir"), command=lambda: self.launch_clone(c))
        if self.manager.is_running(c.id):
            m.add_command(label="  " + tr("Detener"), command=lambda: self.terminate_clone(c))
        m.add_command(label="  " + tr("Detalles"), command=lambda: self.show_details(c))
        m.add_command(label="  " + tr("Editar"), command=lambda: self.edit_clone(c))
        # Duplicar arriba y en tres formas: la que pregunta, la que no pregunta y
        # la que trae la cuenta de otro clon. Es la operacion central de la app.
        dm = tk.Menu(m, tearoff=0, bg=theme.CARD, fg=theme.TEXT, activebackground=theme.ACCENT,
                     activeforeground=theme.ON_ACCENT, font=(theme.FONT, 10))
        dm.add_command(label="  " + tr("Duplicar con opciones…  (Ctrl+D)"),
                       command=lambda: self.duplicate_clone(c))
        dm.add_command(label="  " + tr("Duplicar ya (sesion nueva)"),
                       command=lambda: self.quick_duplicate(c))
        dm.add_separator()
        dm.add_command(label="  " + tr("Copiar aqui la sesion de otro clon…"),
                       command=lambda: self.copy_session_to(c))
        m.add_cascade(label="  " + tr("Duplicar"), menu=dm)
        m.add_command(label="  " + tr("Guardar como plantilla"), command=lambda: self.save_as_template(c))
        m.add_command(label="  " + tr("Revisar y reparar"), command=lambda: self.repair_clone(c))
        m.add_command(label="  " + tr("Reubicar app (.exe)"), command=lambda: self.relocate_app(c))
        m.add_separator()
        m.add_command(label="  " + (tr("Quitar de favoritos") if c.favorite else tr("Marcar favorito")),
                      command=lambda: self.toggle_favorite(c))
        m.add_command(label="  " + tr("Subir"), command=lambda: self.move_clone(c, -1))
        m.add_command(label="  " + tr("Bajar"), command=lambda: self.move_clone(c, +1))
        m.add_command(label="  " + (tr("Desarchivar") if c.archived else tr("Archivar")),
                      command=lambda: self.archive_clone(c))
        # submenu accesos directos
        sc = tk.Menu(m, tearoff=0, bg=theme.CARD, fg=theme.TEXT, activebackground=theme.ACCENT,
                     activeforeground=theme.ON_ACCENT, font=(theme.FONT, 10))
        sc.add_command(label="  " + (tr("Quitar acceso directo del escritorio") if c.desktop_shortcut
                                     else tr("Acceso directo en el escritorio")),
                       command=lambda: self.toggle_shortcut(c, "desktop"))
        sc.add_command(label="  " + (tr("Quitar del menu Inicio") if c.start_menu else tr("Anadir al menu Inicio")),
                       command=lambda: self.toggle_shortcut(c, "start_menu"))
        sc.add_command(label="  " + (tr("No iniciar con Windows") if c.startup else tr("Iniciar con Windows")),
                       command=lambda: self.toggle_shortcut(c, "startup"))
        m.add_cascade(label="  " + tr("Accesos directos"), menu=sc)
        # submenu programar
        sch = tk.Menu(m, tearoff=0, bg=theme.CARD, fg=theme.TEXT, activebackground=theme.ACCENT,
                      activeforeground=theme.ON_ACCENT, font=(theme.FONT, 10))
        sch.add_command(label="  " + tr("Cada dia a una hora…"), command=lambda: self.schedule_clone(c, "DAILY"))
        sch.add_command(label="  " + tr("Al iniciar sesion en Windows"), command=lambda: self.schedule_clone(c, "ONLOGON"))
        sch.add_command(label="  " + tr("Quitar programacion"), command=lambda: self.schedule_clone(c, "off"))
        m.add_cascade(label="  " + tr("Programar apertura"), menu=sch)
        # submenu perfiles
        if self.manager.profiles.profiles:
            pf = tk.Menu(m, tearoff=0, bg=theme.CARD, fg=theme.TEXT, activebackground=theme.ACCENT,
                         activeforeground=theme.ON_ACCENT, font=(theme.FONT, 10))
            for p in self.manager.profiles.profiles:
                pf.add_command(label="  " + p.name, command=lambda pp=p: self.add_to_profile(c, pp))
            m.add_cascade(label="  " + tr("Anadir a perfil"), menu=pf)
        # submenu monitor
        mons = winextra.monitors()
        if len(mons) > 1:
            mm = tk.Menu(m, tearoff=0, bg=theme.CARD, fg=theme.TEXT, activebackground=theme.ACCENT,
                         activeforeground=theme.ON_ACCENT, font=(theme.FONT, 10))
            for mon in mons:
                mm.add_command(label="  " + tr("Monitor {n}").format(n=mon["index"] + 1),
                               command=lambda i=mon["index"]: self.open_in_monitor(c, i))
            m.add_cascade(label="  " + tr("Abrir en monitor"), menu=mm)
        m.add_command(label="  " + tr("Atajo global…"),
                      command=lambda: self.open_hotkeys(preset="clone:" + c.id))
        m.add_separator()
        m.add_command(label="  " + tr("Copiar comando de lanzamiento"), command=lambda: self.copy_launch_command(c))
        m.add_command(label="  " + tr("Abrir carpeta de datos"), command=card._open_folder)
        m.add_command(label="  " + tr("Borrar cache"), command=lambda: self.clear_cache(c))
        m.add_command(label="  " + (tr("Descifrar carpeta") if c.encrypted else tr("Cifrar carpeta (EFS)")),
                      command=lambda: self.encrypt_clone(c))
        m.add_command(label="  " + tr("Copia de seguridad…"), command=lambda: self.backup_clone(c))
        m.add_command(label="  " + tr("Reiniciar sesion (borrar datos)"), command=lambda: self.reset_clone(c))
        m.add_separator()
        m.add_command(label="  " + tr("Eliminar clon"), command=lambda: self.delete_clone(c))
        try:
            if event is not None:
                m.tk_popup(event.x_root, event.y_root)
            else:
                m.tk_popup(card.winfo_rootx() + 20, card.winfo_rooty() + 20)
        finally:
            m.grab_release()

    # -------------------------------------------------------------- apps/bulk
    def add_from_installed(self):
        self._run_busy(tr("Buscando apps instaladas…"), self.manager.scan_apps, self._show_app_picker)

    def _show_app_picker(self, apps):
        if not apps:
            alert(self, tr("Sin resultados"), tr("No se encontraron apps instaladas para clonar.")); return
        dlg = AppPickerDialog(self, apps)
        self.wait_window(dlg)
        if dlg.result:
            self.new_clone(preset=dlg.result)

    def bulk_create(self):
        dlg = BulkDialog(self)
        self.wait_window(dlg)
        if not dlg.result:
            return
        r = dlg.result
        from ..core.model import ACCENTS

        def work():
            for i in range(1, r["count"] + 1):
                clone = self.manager.create(f"{r['base']} {i}", r["target"],
                                            accent=ACCENTS[(i - 1) % len(ACCENTS)],
                                            desktop_shortcut=r["desktop_shortcut"])
                if r["desktop_shortcut"]:
                    try:
                        self.manager.sync_desktop_shortcut(clone)
                    except Exception:
                        pass
            return r["count"]
        self._run_busy(tr("Creando {n} clones…").format(n=r["count"]),
                       work, lambda n: (self._toast(tr("{n} clones creados").format(n=n), theme.GREEN), self.refresh()))

    # -------------------------------------------------------------- config
    def export_config(self):
        path = filedialog.asksaveasfilename(parent=self, title=tr("Exportar configuracion"),
                                            defaultextension=".json", initialfile="appcloner-clones.json",
                                            filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            self.manager.export_config(path); self._toast(tr("Configuracion exportada"))
        except OSError as exc:
            alert(self, tr("Error al exportar"), str(exc))

    def import_config(self):
        path = filedialog.askopenfilename(parent=self, title=tr("Importar configuracion"),
                                          filetypes=[("JSON", "*.json"), (tr("Todos"), "*.*")])
        if not path:
            return
        self._run_busy(tr("Importando configuracion…"), lambda: self.manager.import_config(path, replace=False),
                       lambda n: (self._img_cache.clear(), self._toast(tr("{n} clones importados").format(n=n)), self.refresh()))

    def restore_backup(self, initialdir=None):
        path = filedialog.askopenfilename(parent=self, title=tr("Restaurar copia de un clon"),
                                          initialdir=initialdir,
                                          filetypes=[("AppCloner backup", "*.acbackup"), ("ZIP", "*.zip"), (tr("Todos"), "*.*")])
        if not path:
            return
        self._run_busy(tr("Restaurando…"), lambda: self.manager.restore_backup(path),
                       lambda c: (self._toast(tr("Clon restaurado") if c else tr("No se pudo restaurar"),
                                              theme.GREEN if c else theme.RED), self.refresh()))

    def _open_data(self):
        try:
            os.startfile(str(paths.data_dir()))  # type: ignore[attr-defined]
        except OSError:
            pass

    # -------------------------------------------------------------- tools/dialogs
    def open_preferences(self):
        PreferencesDialog(self, self)

    def open_trash(self):
        TrashDialog(self, self)

    def open_templates(self):
        TemplatesDialog(self, self)

    def open_profiles(self):
        ProfilesDialog(self, self)

    def open_log(self):
        LogDialog(self, self)

    def open_help(self):
        HelpDialog(self)

    # -------------------------------------------------------------- wizard/updates
    def _run_wizard(self):
        def work():
            apps = self.manager.scan_apps()
            from ..core.recipes import POPULAR
            names = {p["name"].lower() for p in POPULAR}
            exes = {p["exe"].lower() for p in POPULAR}
            sugg = []
            for a in apps:
                nm = a["name"].lower()
                ex = os.path.basename(a["target"]).lower()
                if any(k in nm for k in names) or ex in exes:
                    sugg.append(a)
            uniq = {}
            for a in sugg:
                uniq.setdefault(a["name"], a)
            return list(uniq.values())

        def done(sugg):
            dlg = WizardDialog(self, self, sugg or [])
            self.wait_window(dlg)
            for a in dlg.result:
                clone = self.manager.create(a["name"], a["target"], desktop_shortcut=True)
                try:
                    self.manager.sync_desktop_shortcut(clone)
                except Exception:
                    pass
            if dlg.result:
                self._toast(tr("{n} clones creados").format(n=len(dlg.result)), theme.GREEN)
            self.refresh()
            if self._preset:
                self.after(200, lambda: self.new_clone(preset=self._preset))
        self._run_busy(tr("Buscando apps instaladas…"), work, done)

    def _refresh_sizes_bg(self):
        try:
            self.manager.refresh_sizes()
        except Exception:
            pass
        try:
            self.after(0, self._update_counts)
        except Exception:
            pass

    def _check_updates_bg(self):
        info = updates.check_latest()
        if info and info.get("newer"):
            self.after(0, lambda: self._on_update_found(info, quiet=True))

    def _check_updates_now(self):
        self._run_busy(tr("Buscando actualizaciones…"), updates.check_latest, self._updates_result)

    def _updates_result(self, info):
        if info and info.get("newer"):
            self._on_update_found(info, quiet=False)
        elif info:
            self._toast(tr("Ya tienes la ultima version"), theme.GREEN)
        else:
            self._toast(tr("No se pudo comprobar"), theme.AMBER)

    # ------------------------------------------------ actualizacion automatica
    def _on_update_found(self, info, quiet: bool):
        """Hay version nueva: descargarla si se puede, o solo avisar.

        Descargar no es instalar. La version nueva se deja verificada y a la
        espera, y se aplica al cerrar la app; nunca se sustituye el ejecutable
        mientras se esta usando (ver `core/selfupdate`).
        """
        self._update_info = info
        can, why = selfupdate.can_self_update()
        if not can or not self.settings.get("auto_update"):
            self._update_banner(tr("Nueva version disponible: {v}").format(v=info["version"]),
                                detail=why if not can else "",
                                action=(tr("Descargar"), lambda: self._open_url(info["url"])))
            return
        if selfupdate.pending():
            self._ready_banner()
            return
        self._update_banner(tr("Descargando la version {v}…").format(v=info["version"]),
                            progress=True)
        threading.Thread(target=self._download_update_bg, args=(info,), daemon=True).start()

    def _download_update_bg(self, info):
        def on_progress(done, total):
            frac = (done / total) if total else 0.0
            try:
                self.after(0, lambda: self._update_progress(frac))
            except Exception:
                pass
        try:
            selfupdate.stage(info, on_progress=on_progress)
        except Exception as exc:      # noqa: BLE001
            msg = str(exc)
            try:
                self.after(0, lambda: self._update_banner(
                    tr("No se pudo preparar la actualizacion: {error}").format(error=msg),
                    action=(tr("Descargar"), lambda: self._open_url(info["url"]))))
            except Exception:
                pass
            return
        try:
            self.after(0, self._ready_banner)
        except Exception:
            pass

    def _ready_banner(self):
        mark = selfupdate.pending()
        if not mark:
            return
        self._update_banner(
            tr("Version {v} lista: se instala al cerrar AppCloner.").format(v=mark["version"]),
            action=(tr("Reiniciar ahora"), self._restart_with_update))

    def _restart_with_update(self):
        if self.manager.running_count() and not ask(
                self, tr("Reiniciar para actualizar"),
                tr("Hay clones abiertos. Se quedaran abiertos, solo se reinicia el "
                   "gestor de AppCloner. ¿Seguir?"), ok_text=tr("Reiniciar")):
            return
        if not selfupdate.launch_helper(relaunch=True):
            self._toast(tr("No hay ninguna actualizacion lista"), theme.AMBER)
            return
        # El ayudante espera a que este proceso muera para sustituir el .exe.
        self.quit_app()

    def _update_banner(self, text, detail="", action=None, progress=False):
        for w in self.banner.winfo_children():
            w.destroy()
        self.banner.configure(height=64 if detail else 44)
        try:
            self.banner.pack(fill="x", before=self._topbar)
        except Exception:
            self.banner.pack(fill="x")
        box = ctk.CTkFrame(self.banner, fg_color="transparent")
        box.pack(side="left", padx=16, pady=6, fill="x", expand=True)
        ctk.CTkLabel(box, text=text, font=theme.font(12, "bold"), text_color=theme.ACCENT,
                     anchor="w", justify="left", wraplength=620).pack(anchor="w")
        if detail:
            ctk.CTkLabel(box, text=detail, font=theme.font(11), text_color=theme.MUTED,
                         anchor="w", justify="left", wraplength=620).pack(anchor="w")
        self._update_bar = None
        if progress:
            self._update_bar = ctk.CTkProgressBar(box, height=6, width=260,
                                                  progress_color=theme.ACCENT,
                                                  fg_color=theme.STROKE_SOFT)
            self._update_bar.set(0)
            self._update_bar.pack(anchor="w", pady=(4, 0))
        ctk.CTkButton(self.banner, text="✕", width=30, height=30, fg_color="transparent",
                      hover_color=theme.CARD_HOVER, text_color=theme.MUTED,
                      command=lambda: self.banner.pack_forget()).pack(side="right", padx=6)
        if action:
            label, cmd = action
            ctk.CTkButton(self.banner, text=label, height=30, font=theme.font(11),
                          fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
                          text_color=theme.ON_ACCENT,
                          command=cmd).pack(side="right", padx=8, pady=7)

    def _update_progress(self, fraction):
        bar = getattr(self, "_update_bar", None)
        if bar is not None:
            try:
                bar.set(max(0.0, min(1.0, fraction)))
            except Exception:
                pass

    def _report_update_result(self):
        """Cuenta como fue el ayudante de la ultima actualizacion.

        Una actualizacion que falla en silencio deja al usuario creyendo que esta
        al dia. El ayudante deja el resultado en un archivo y se lee aqui.
        """
        res = selfupdate.take_result()
        if not res:
            return
        if res.get("ok"):
            self._toast(tr("AppCloner se actualizo a la version {v}").format(
                v=__version__), theme.GREEN)
        else:
            alert(self, tr("La actualizacion no se pudo aplicar"),
                  tr("El ejecutable no se pudo sustituir, asi que sigues en la "
                     "version {v}. Motivo:\n\n{error}").format(
                         v=__version__, error=res.get("error") or "?"))

    def _open_url(self, url):
        try:
            import webbrowser
            webbrowser.open(url)
        except Exception:
            pass

    def open_donate(self):
        self._open_url(plus_config.DONATE_URL)

    # ---------------------------------------------------------- AppCloner Plus
    def plus_status(self):
        return lic.status(self.settings)

    def plus_active(self) -> bool:
        return self.plus_status().active

    def _plus_label(self) -> str:
        st = self.plus_status()
        if st.state == "licensed":
            return tr("Plus activo")
        if st.state == "trial":
            return tr("Plus · prueba: {days}").format(days=days_text(st.trial_days_left))
        return "AppCloner Plus"

    def open_plus(self, feature=None):
        dlg = PlusDialog(self, self, feature)
        self.wait_window(dlg)

    def _need_plus(self, feature) -> bool:
        """True si esa funcion de Plus se puede usar ahora.

        Sin Plus, abre la explicacion (con esa funcion resaltada) y vuelve a
        mirar al cerrarse: quien acaba de empezar la prueba o de activar su clave
        entra directamente en lo que habia pedido.
        """
        if self.plus_active():
            return True
        self.open_plus(feature)
        return self.plus_active()

    def open_autobackup(self):
        if self._need_plus("autobackup"):
            AutoBackupDialog(self, self)

    def open_hotkeys(self, preset=None):
        if self._need_plus("hotkeys"):
            HotkeysDialog(self, self, preset)

    def open_layout(self):
        if self._need_plus("layouts"):
            LayoutDialog(self, self)

    def on_plus_changed(self):
        """Plus se activo, se quito o empezo la prueba: poner al dia lo que cuelga de el.

        No reconstruye la ventana: esto se llama con el dialogo de Plus abierto, y
        `_rebuild` destruye todos los hijos de la raiz, el dialogo incluido.
        """
        self._refresh_plus_button()
        self.apply_hotkeys()
        self._sync_autobackup_bg()

    def _refresh_plus_button(self):
        """Pone al dia el texto del boton de Plus, solo si cambio (no repinta en balde)."""
        try:
            text = " " + self._plus_label()
            if self.plus_btn.cget("text") != text:
                self.plus_btn.configure(text=text)
        except Exception:
            pass

    def _plus_startup(self):
        st = self.plus_status()
        if st.active:
            self.apply_hotkeys()
        elif st.state == "trial_over" and not self.settings.get("plus_trial_over_seen"):
            # Una vez, y en la linea de avisos: no un cuadro que haya que cerrar.
            self.settings.set("plus_trial_over_seen", True)
            self.after(1800, lambda: self._toast(
                tr("La prueba de AppCloner Plus termino. Todo lo demas sigue igual."),
                theme.AMBER))
        self._sync_autobackup_bg()

    def _sync_autobackup_bg(self):
        """Deja la tarea de la copia automatica como toca, sin frenar la ventana.

        Solo si la copia esta activada en los ajustes: quien nunca la uso no tiene
        por que pagar una consulta al Programador de tareas en cada arranque.
        """
        if not self.settings.get("autobackup_enabled"):
            return
        self.sync_autobackup()

    def sync_autobackup(self, warn: bool = False):
        """Deja la tarea programada como dicen los ajustes, en segundo plano.

        `schtasks` puede tardar segundos (hasta 30 de espera maxima), y en el hilo
        de la interfaz la ventana se quedaria en «No responde». Con `warn`, si la
        copia esta activada y Windows no deja crear la tarea, se avisa aqui: el
        dialogo que lo pidio puede haberse cerrado ya.
        """
        def work():
            active = self.plus_active()
            ok = autobackup.sync_schedule(self.settings, active)
            return ok, active and bool(self.settings.get("autobackup_enabled"))

        def done(result, _error):
            ok, wanted = result if result else (False, bool(self.settings.get("autobackup_enabled")))
            if warn and wanted and not ok:
                alert(self, tr("Aviso"), tr("No se pudo crear la tarea programada de Windows. "
                                            "La copia manual («Copiar ahora») sigue "
                                            "funcionando."))
        return run_in_background(self, work, done)

    def apply_hotkeys(self) -> list:
        """(Re)registra los atajos guardados. Devuelve los que Windows rechazo."""
        if not self.plus_active():
            self.hotkeys.stop()
            self.hotkeys_failed = []
            return []
        self.hotkeys_failed = list(self.hotkeys.start(self.settings.get("hotkeys")))
        return list(self.hotkeys_failed)

    def _hotkey_from_thread(self, binding):
        try:
            self.after(0, lambda: self.on_hotkey(binding))
        except Exception:
            pass

    def on_hotkey(self, binding):
        """Se pulso un atajo global (ya en el hilo de la interfaz)."""
        if not self.plus_active():
            self.apply_hotkeys()           # sin Plus, se sueltan todos
            return
        action = str(binding.get("action") or "")
        if action == hotkeys.ACTION_SHOW:
            self.show_from_tray()
            return
        if action == hotkeys.ACTION_TILE:
            self.tile_now()
            return
        kind, _, ident = action.partition(":")
        if kind == "clone":
            clone = self.manager.store.get(ident)
            if clone is None:
                self._toast(tr("El clon de ese atajo ya no existe"), theme.AMBER)
                return
            if self.manager.focus_clone(clone):
                return                     # ya estaba abierto: al frente y listo
            if (clone.locked and security.has_pin()) or self.needs_pw(clone):
                # El PIN se pide en un dialogo del gestor; con el gestor en la
                # bandeja ese dialogo no se veria y el atajo pareceria no hacer nada.
                self.show_from_tray()
            self.launch_clone(clone)
        elif kind == "profile":
            prof = self.manager.profiles.get(ident)
            if prof is None:
                self._toast(tr("El perfil de ese atajo ya no existe"), theme.AMBER)
                return
            self.run_profile(prof)

    def tile_now(self, ids=None):
        """Organiza en mosaico las ventanas de los clones abiertos (o de `ids`).

        Hace dos pasadas: la segunda, medio segundo despues, recoloca las ventanas
        que se redimensionaron solas al cambiar a un monitor con otra escala, y
        mide bien el borde de las que estaban minimizadas en la primera.
        """
        if not self.plus_active():
            return
        try:
            monitor = int(self.settings.get("layout_monitor") or 0)
        except (TypeError, ValueError):
            monitor = 0
        layout = str(self.settings.get("layout_mode") or "grid")
        placed, missing = self.manager.tile_windows(monitor, layout, ids)
        if placed:
            self.after(450, lambda: self.manager.tile_windows(monitor, layout, ids))
        if not placed:
            self._toast(tr("No hay ventanas de clones abiertos que organizar"), theme.AMBER)
            return
        msg = (tr("1 ventana organizada") if placed == 1
               else tr("{n} ventanas organizadas").format(n=placed))
        if missing:
            msg += "  ·  " + tr("{n} sin ventana que mover").format(n=missing)
        self._toast(msg)

    def _tile_when_ready(self, ids, expect: int, tries: int = 36):
        """Organiza las ventanas de un perfil cuando ya existen.

        Abrir un clon no es tener su ventana: una app tarda de uno a quince
        segundos en pintarla. Se mira cada 0,7 s (hasta ~25 s) y se organiza cuando
        estan todas las que se lanzaron, o las que haya al agotar la espera.
        """
        found, _missing = self.manager.running_windows(ids)
        if len(found) >= expect or tries <= 0:
            if found:
                # Margen final: muchas apps restauran su ultimo tamano justo
                # despues de aparecer, y desharian el mosaico recien hecho.
                self.after(1500, lambda: self.tile_now(ids))
            return
        self.after(700, lambda: self._tile_when_ready(ids, expect, tries - 1))

    def run_autobackup(self, parent=None, done=None):
        """Copia ahora la sesion de todos los clones, con barra y cancelable."""
        if not self.plus_active():
            return
        owner = parent or self
        prog = LazyProgress(owner, tr("Copiando las sesiones…"))
        state: dict = {}

        def on_progress(i, total, name):
            frac = (i / total) if total else 1.0
            try:
                self.after(0, lambda: prog.update_progress(frac, name))
            except Exception:
                pass

        def worker():
            try:
                state["rep"] = autobackup.run_from_settings(
                    self.settings, clones=list(self.manager.clones),
                    on_progress=on_progress, cancel=prog.cancel_event)
            except Exception as exc:      # noqa: BLE001
                state["error"] = exc
            try:
                self.after(0, finish)
            except Exception:
                pass

        def finish():
            prog.close()
            rep = state.get("rep")
            if rep is None:
                alert(owner, tr("No se pudo hacer la copia"), str(state.get("error") or ""))
                return
            if rep.busy:
                self._toast(tr("Ya hay una copia en marcha"), theme.AMBER)
            elif rep.cancelled:
                self._toast(tr("Copia cancelada"), theme.AMBER)
            elif rep.errors:
                self._toast(tr("Copia terminada con errores: {n}").format(n=len(rep.errors)),
                            theme.RED)
            else:
                self._toast(tr("Copia hecha. Clones copiados: {n} ({mb} MB)").format(
                    n=len(rep.saved), mb=rep.total_mb), theme.GREEN)
            if done:
                done(rep)

        threading.Thread(target=worker, daemon=True).start()

    # -------------------------------------------------------------- tray/cierre
    def show_from_tray(self):
        try:
            self.deiconify(); self.lift(); self.focus_force()
        except Exception:
            pass

    def _on_close_window(self):
        if self.settings.get("minimize_to_tray") and self.tray.available():
            if not self.tray.icon:
                self.tray.start()
            self.withdraw()
        else:
            self.quit_app()

    def quit_app(self):
        try:
            self.tray.stop()
        except Exception:
            pass
        try:
            self.hotkeys.stop()            # suelta los atajos globales
        except Exception:
            pass
        # Aqui se instala la version nueva: la app se esta cerrando, asi que el
        # ayudante puede sustituir el .exe sin quitarle nada de las manos a nadie.
        # `launch_helper` borra la marca, de modo que llamar dos veces no duplica.
        if self.settings.get("auto_update"):
            try:
                selfupdate.launch_helper(relaunch=False)
            except Exception:
                pass
        self.destroy()


def _single_instance_lock():
    """Evita dos gestores abiertos a la vez (se pisarian clones.json).

    Devuelve un manejador de bloqueo, o None si ya hay otra instancia viva.
    """
    try:
        from ..core import paths, winproc
        lock = paths.data_dir() / "app.lock"
        if lock.exists():
            try:
                pid = int(lock.read_text(encoding="utf-8").strip() or "0")
            except (OSError, ValueError):
                pid = 0
            if pid and pid != os.getpid() and winproc.pid_alive(pid):
                return None   # otra instancia sigue viva
        lock.write_text(str(os.getpid()), encoding="utf-8")
        return lock
    except Exception:
        return "noop"   # ante cualquier fallo, no bloquear el arranque


def run(clone_preset: dict | None = None):
    lock = _single_instance_lock()
    if lock is None:
        # Ya hay un gestor abierto: no abrir un segundo (se pisarian clones.json).
        if clone_preset:
            # Dejar el 'Nuevo clon' pendiente para que el gestor abierto lo recoja.
            try:
                from ..core import paths
                (paths.data_dir() / "pending_clone.json").write_text(
                    json.dumps(clone_preset), encoding="utf-8")
            except Exception:
                pass
        elif sys.platform == "win32":
            try:
                import ctypes
                ctypes.windll.user32.MessageBoxW(
                    0, "AppCloner ya esta abierto.", "AppCloner", 0x40)
            except Exception:
                pass
        return
    try:
        app = App(clone_preset=clone_preset)
        app.mainloop()
    finally:
        try:
            if hasattr(lock, "unlink"):
                lock.unlink()
        except OSError:
            pass
