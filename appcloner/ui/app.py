"""Ventana principal de AppCloner (interfaz profesional, claro/oscuro, 6 idiomas)."""
from __future__ import annotations

import os
import subprocess
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk
from PIL import Image

from .. import __version__
from ..core import icons, paths, i18n
from ..core.i18n import tr
from ..core.launcher import LaunchError
from ..core.manager import Manager
from ..core.model import Clone
from ..core.settings import Settings, resolve_theme
from . import theme
from .dialogs import (CloneDialog, AppPickerDialog, BulkDialog, DetailsDialog,
                      AboutDialog, BusyDialog, ask, alert)

GRID_W = 340
GRID_H = 152


class CloneCard(ctk.CTkFrame):
    def __init__(self, master, app: "App", clone: Clone, view: str = "grid"):
        h = GRID_H if view == "grid" else 64
        super().__init__(master, fg_color=theme.CARD, corner_radius=12, height=h,
                         border_width=1, border_color=theme.STROKE)
        self.app = app
        self.clone = clone
        self.view = view
        self.grid_propagate(False)
        self.pack_propagate(False)

        rail = ctk.CTkFrame(self, fg_color=clone.accent, width=5, corner_radius=0)
        rail.pack(side="left", fill="y", padx=(0, 0))

        if view == "grid":
            self._build_grid()
        else:
            self._build_list()

        for w in self._hover_widgets():
            w.bind("<Enter>", self._hover_on)
            w.bind("<Leave>", self._hover_off)
            w.bind("<Button-3>", self._menu)
            w.bind("<Double-Button-1>", lambda _e: self._open())

    # -------------------------------------------------------------- layouts
    def _build_grid(self):
        content = ctk.CTkFrame(self, fg_color="transparent")
        content.pack(side="left", fill="both", expand=True, padx=14, pady=12)
        self._content = content

        top = ctk.CTkFrame(content, fg_color="transparent")
        top.pack(fill="x")
        self.icon_lbl = ctk.CTkLabel(top, text="", image=self.app.image_for(self.clone, 42))
        self.icon_lbl.pack(side="left")
        info = ctk.CTkFrame(top, fg_color="transparent")
        info.pack(side="left", fill="x", expand=True, padx=(12, 0))
        namerow = ctk.CTkFrame(info, fg_color="transparent")
        namerow.pack(fill="x")
        ctk.CTkLabel(namerow, text=self._trim(self.clone.name, 22), font=theme.font(15, "bold"),
                     text_color=theme.TEXT, anchor="w").pack(side="left")
        self.star = ctk.CTkButton(top, text="★" if self.clone.favorite else "☆", width=26, height=26,
                                  fg_color="transparent", hover_color=theme.CARD_HOVER,
                                  text_color=theme.AMBER if self.clone.favorite else theme.FAINT,
                                  font=theme.font(15), command=self._toggle_fav)
        self.star.pack(side="right")
        sub = f"{self.clone.target_name}  ·  {tr(self.clone.strategy.name)}"
        ctk.CTkLabel(info, text=self._trim(sub, 34),
                     font=theme.font(11), text_color=theme.MUTED, anchor="w").pack(fill="x")

        pills = ctk.CTkFrame(content, fg_color="transparent")
        pills.pack(fill="x", pady=(8, 0))
        fg, bg = theme.reliability_colors(self.clone.strategy.reliability)
        self._pill(pills, tr(self.clone.strategy.reliability.capitalize()), fg, bg).pack(side="left")
        self.status_pill = self._pill(pills, tr("En ejecucion"), theme.GREEN, theme.GREEN_SOFT)
        if not self.clone.exists:
            self._pill(pills, tr("app no encontrada"), theme.RED, theme.RED_SOFT).pack(side="left", padx=(6, 0))

        bottom = ctk.CTkFrame(content, fg_color="transparent")
        bottom.pack(side="bottom", fill="x", pady=(8, 0))
        self.open_btn = ctk.CTkButton(bottom, text=tr("Abrir"), width=104, height=32,
                                      font=theme.font(13, "bold"), fg_color=theme.ACCENT,
                                      hover_color=theme.ACCENT_HOVER, text_color=theme.ON_ACCENT,
                                      command=self._open)
        self.open_btn.pack(side="left")
        self.stop_btn = ctk.CTkButton(bottom, text=tr("Detener"), width=76, height=32,
                                      font=theme.font(12), fg_color="transparent",
                                      hover_color=theme.RED_SOFT, text_color=theme.RED,
                                      border_width=1, border_color=theme.STROKE, command=self._stop)
        ctk.CTkButton(bottom, text="⋯", width=34, height=32, fg_color=theme.INPUT,
                      hover_color=theme.CARD_HOVER, text_color=theme.TEXT, font=theme.font(15, "bold"),
                      command=self._menu).pack(side="right")

    def _build_list(self):
        content = ctk.CTkFrame(self, fg_color="transparent")
        content.pack(side="left", fill="both", expand=True, padx=12, pady=8)
        self._content = content
        self.icon_lbl = ctk.CTkLabel(content, text="", image=self.app.image_for(self.clone, 30))
        self.icon_lbl.pack(side="left")
        info = ctk.CTkFrame(content, fg_color="transparent")
        info.pack(side="left", fill="x", expand=True, padx=(12, 0))
        ctk.CTkLabel(info, text=self._trim(self.clone.name, 40), font=theme.font(14, "bold"),
                     text_color=theme.TEXT, anchor="w").pack(fill="x")
        sub = f"{self.clone.target_name}  ·  {tr(self.clone.strategy.name)}"
        ctk.CTkLabel(info, text=self._trim(sub, 52),
                     font=theme.font(11), text_color=theme.MUTED, anchor="w").pack(fill="x")
        ctk.CTkButton(content, text="⋯", width=34, height=32, fg_color=theme.INPUT,
                      hover_color=theme.CARD_HOVER, text_color=theme.TEXT, font=theme.font(15, "bold"),
                      command=self._menu).pack(side="right", padx=(8, 0))
        self.open_btn = ctk.CTkButton(content, text=tr("Abrir"), width=90, height=32,
                                      font=theme.font(13, "bold"), fg_color=theme.ACCENT,
                                      hover_color=theme.ACCENT_HOVER, text_color=theme.ON_ACCENT,
                                      command=self._open)
        self.open_btn.pack(side="right")
        self.stop_btn = ctk.CTkButton(content, text=tr("Detener"), width=76, height=32,
                                      font=theme.font(12), fg_color="transparent",
                                      hover_color=theme.RED_SOFT, text_color=theme.RED,
                                      border_width=1, border_color=theme.STROKE, command=self._stop)
        self.status_pill = self._pill(content, tr("En ejecucion"), theme.GREEN, theme.GREEN_SOFT)
        self.star = None

    def _hover_widgets(self):
        widgets = [self, self._content]
        return widgets

    def _pill(self, parent, text, fg, bg):
        return ctk.CTkLabel(parent, text=f" {text} ", font=theme.font(10, "bold"),
                            text_color=fg, fg_color=bg, corner_radius=8, height=20)

    @staticmethod
    def _trim(text, n):
        return text if len(text) <= n else text[:n - 1].rstrip() + "…"

    # -------------------------------------------------------------- estado
    def refresh_running(self):
        running = self.app.manager.is_running(self.clone.id)
        if self.view == "grid":
            if running:
                self.status_pill.pack(side="left", padx=(6, 0))
                self.stop_btn.pack(side="left", padx=(8, 0))
            else:
                self.status_pill.pack_forget()
                self.stop_btn.pack_forget()
        else:
            if running:
                self.status_pill.pack(side="right", padx=(8, 0))
                self.stop_btn.pack(side="right", padx=(8, 0))
            else:
                self.status_pill.pack_forget()
                self.stop_btn.pack_forget()

    def _hover_on(self, _e=None):
        self.configure(fg_color=theme.CARD_HOVER, border_color=self.clone.accent)

    def _hover_off(self, _e=None):
        self.configure(fg_color=theme.CARD, border_color=theme.STROKE)

    # -------------------------------------------------------------- acciones
    def _open(self):
        self.app.launch_clone(self.clone)

    def _stop(self):
        self.app.terminate_clone(self.clone)

    def _toggle_fav(self):
        self.app.toggle_favorite(self.clone)

    def _open_folder(self):
        d = self.clone.profile_dir
        d.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(d))  # type: ignore[attr-defined]
        except OSError:
            pass

    def _menu(self, event=None):
        c = self.clone
        m = tk.Menu(self, tearoff=0, bg=theme.CARD, fg=theme.TEXT,
                    activebackground=theme.ACCENT, activeforeground=theme.ON_ACCENT,
                    bd=0, relief="flat", font=(theme.FONT, 10))
        m.add_command(label="  " + tr("Abrir"), command=self._open)
        if self.app.manager.is_running(c.id):
            m.add_command(label="  " + tr("Detener"), command=self._stop)
        m.add_command(label="  " + tr("Detalles"), command=lambda: self.app.show_details(c))
        m.add_command(label="  " + tr("Editar"), command=lambda: self.app.edit_clone(c))
        m.add_command(label="  " + tr("Duplicar"), command=lambda: self.app.duplicate_clone(c))
        m.add_command(label="  " + tr("Reubicar app (.exe)"), command=lambda: self.app.relocate_app(c))
        m.add_separator()
        m.add_command(label="  " + (tr("Quitar de favoritos") if c.favorite else tr("Marcar favorito")),
                      command=self._toggle_fav)
        m.add_command(label="  " + tr("Subir"), command=lambda: self.app.move_clone(c, -1))
        m.add_command(label="  " + tr("Bajar"), command=lambda: self.app.move_clone(c, +1))
        m.add_separator()
        m.add_command(label="  " + (tr("Quitar acceso directo del escritorio") if c.desktop_shortcut
                                    else tr("Acceso directo en el escritorio")),
                      command=lambda: self.app.toggle_shortcut(c, "desktop"))
        m.add_command(label="  " + (tr("Quitar del menu Inicio") if c.start_menu
                                    else tr("Anadir al menu Inicio")),
                      command=lambda: self.app.toggle_shortcut(c, "start_menu"))
        m.add_command(label="  " + (tr("No iniciar con Windows") if c.startup
                                    else tr("Iniciar con Windows")),
                      command=lambda: self.app.toggle_shortcut(c, "startup"))
        m.add_command(label="  " + tr("Copiar comando de lanzamiento"),
                      command=lambda: self.app.copy_launch_command(c))
        m.add_command(label="  " + tr("Abrir carpeta de datos"), command=self._open_folder)
        m.add_command(label="  " + tr("Reiniciar sesion (borrar datos)"),
                      command=lambda: self.app.reset_clone(c))
        m.add_separator()
        m.add_command(label="  " + tr("Eliminar clon"), command=lambda: self.app.delete_clone(c))
        try:
            if event is not None:
                m.tk_popup(event.x_root, event.y_root)
            else:
                m.tk_popup(self.winfo_rootx() + self.winfo_width() - 30,
                           self.winfo_rooty() + self.winfo_height() - 20)
        finally:
            m.grab_release()


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.manager = Manager()
        self.settings = Settings()
        i18n.set_language(self.settings.get("language"))
        self._mode = resolve_theme(self.settings.get("theme"))
        theme.apply(self._mode)
        ctk.set_appearance_mode(self._mode)

        self._img_cache: dict[str, ctk.CTkImage] = {}
        self.cards: list[CloneCard] = []
        self.view = self.settings.get("view")
        self.sort = self.settings.get("sort")
        self.tag_filter = "Todas"

        self.title(tr("AppCloner  ·  clonador de apps con sesiones independientes"))
        self.geometry("1120x720")
        self.minsize(860, 560)
        self._set_window_icon()

        self._build_ui()
        self.refresh()
        self._bind_keys()
        self.after(1500, self._poll)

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
        self.bind("<Control-n>", lambda _e: self.new_clone())
        self.bind("<Control-f>", lambda _e: self.search.focus_set())
        self.bind("<F5>", lambda _e: self.refresh())
        self.bind("<Control-q>", lambda _e: self.close_all())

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
        bar = ctk.CTkFrame(self, fg_color=theme.SIDEBAR, corner_radius=0, width=244,
                           border_width=0)
        bar.pack(side="left", fill="y")
        bar.pack_propagate(False)
        ctk.CTkFrame(self, fg_color=theme.STROKE, width=1, corner_radius=0).pack(side="left", fill="y")

        head = ctk.CTkFrame(bar, fg_color="transparent")
        head.pack(fill="x", padx=20, pady=(24, 16))
        logo = self.image_logo()
        if logo:
            ctk.CTkLabel(head, text="", image=logo).pack(side="left")
        box = ctk.CTkFrame(head, fg_color="transparent")
        box.pack(side="left", padx=(10, 0))
        ctk.CTkLabel(box, text="AppCloner", font=theme.font(18, "bold"),
                     text_color=theme.TEXT).pack(anchor="w")
        ctk.CTkLabel(box, text=tr("sesiones independientes"), font=theme.font(10),
                     text_color=theme.MUTED).pack(anchor="w")

        ctk.CTkButton(bar, text="＋  " + tr("Nuevo clon"), height=42, font=theme.font(14, "bold"),
                      fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER, text_color=theme.ON_ACCENT,
                      command=self.new_clone).pack(fill="x", padx=16, pady=(4, 8))
        ctk.CTkButton(bar, text=tr("Desde apps instaladas"), height=36, font=theme.font(12),
                      fg_color=theme.INPUT, hover_color=theme.CARD_HOVER, text_color=theme.TEXT,
                      border_width=1, border_color=theme.STROKE,
                      command=self.add_from_installed).pack(fill="x", padx=16, pady=(0, 6))
        ctk.CTkButton(bar, text=tr("Crear varios clones"), height=36, font=theme.font(12),
                      fg_color=theme.INPUT, hover_color=theme.CARD_HOVER, text_color=theme.TEXT,
                      border_width=1, border_color=theme.STROKE,
                      command=self.bulk_create).pack(fill="x", padx=16, pady=(0, 14))

        ctk.CTkLabel(bar, text=tr("FILTRAR POR ETIQUETA"), font=theme.font(10, "bold"),
                     text_color=theme.FAINT).pack(anchor="w", padx=20, pady=(4, 4))
        self.tag_menu = ctk.CTkOptionMenu(bar, values=[tr("Todas")], command=self._on_tag,
                                          fg_color=theme.INPUT, button_color=theme.INPUT,
                                          button_hover_color=theme.CARD_HOVER, text_color=theme.TEXT,
                                          dropdown_fg_color=theme.CARD, dropdown_hover_color=theme.CARD_HOVER,
                                          dropdown_text_color=theme.TEXT)
        self.tag_menu.pack(fill="x", padx=16)

        # Footer
        foot = ctk.CTkFrame(bar, fg_color="transparent")
        foot.pack(side="bottom", fill="x", padx=16, pady=16)
        self.stats_lbl = ctk.CTkLabel(foot, text="", font=theme.font(11), text_color=theme.MUTED,
                                      anchor="w", justify="left")
        self.stats_lbl.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(foot, text=tr("IDIOMA"), font=theme.font(10, "bold"),
                     text_color=theme.FAINT).pack(anchor="w", pady=(0, 2))
        self.lang_menu = ctk.CTkOptionMenu(
            foot, values=list(i18n.LANGS.values()), command=self._on_lang,
            fg_color=theme.INPUT, button_color=theme.INPUT,
            button_hover_color=theme.CARD_HOVER, text_color=theme.TEXT,
            dropdown_fg_color=theme.CARD, dropdown_hover_color=theme.CARD_HOVER,
            dropdown_text_color=theme.TEXT)
        self.lang_menu.set(i18n.LANGS.get(i18n.current(), "Español"))
        self.lang_menu.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(foot, text=tr("TEMA"), font=theme.font(10, "bold"),
                     text_color=theme.FAINT).pack(anchor="w", pady=(0, 2))
        self._theme_labels = {"light": tr("Claro"), "dark": tr("Oscuro"), "system": tr("Sistema")}
        self.theme_seg = ctk.CTkSegmentedButton(
            foot, values=list(self._theme_labels.values()), command=self._on_theme,
            fg_color=theme.INPUT, selected_color=theme.ACCENT, selected_hover_color=theme.ACCENT_HOVER,
            unselected_color=theme.INPUT, unselected_hover_color=theme.CARD_HOVER,
            text_color=theme.TEXT)
        self.theme_seg.set(self._theme_labels.get(self.settings.get("theme"), tr("Claro")))
        self.theme_seg.pack(fill="x", pady=(0, 10))

        rowb = ctk.CTkFrame(foot, fg_color="transparent")
        rowb.pack(fill="x")
        ctk.CTkButton(rowb, text=tr("Carpeta de datos"), height=32, font=theme.font(11),
                      fg_color=theme.INPUT, hover_color=theme.CARD_HOVER, text_color=theme.MUTED,
                      border_width=1, border_color=theme.STROKE,
                      command=self._open_data).pack(side="left", fill="x", expand=True)
        ctk.CTkButton(rowb, text=tr("Mas") + " ▾", width=64, height=32, font=theme.font(11),
                      fg_color=theme.INPUT, hover_color=theme.CARD_HOVER, text_color=theme.MUTED,
                      border_width=1, border_color=theme.STROKE,
                      command=self._more_menu).pack(side="left", padx=(6, 0))
        ctk.CTkLabel(foot, text=f"v{__version__}", font=theme.font(10),
                     text_color=theme.FAINT).pack(anchor="w", pady=(8, 0))

    # -------------------------------------------------------------- main
    def _build_main(self):
        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.pack(side="left", fill="both", expand=True)

        bar = ctk.CTkFrame(wrap, fg_color="transparent")
        bar.pack(fill="x", padx=28, pady=(22, 6))
        left = ctk.CTkFrame(bar, fg_color="transparent")
        left.pack(side="left", anchor="w")
        ctk.CTkLabel(left, text=tr("Mis clones"), font=theme.font(23, "bold"),
                     text_color=theme.TEXT).pack(anchor="w")
        self.subtitle = ctk.CTkLabel(left, text="", font=theme.font(12), text_color=theme.MUTED)
        self.subtitle.pack(anchor="w", pady=(1, 0))

        right = ctk.CTkFrame(bar, fg_color="transparent")
        right.pack(side="right", anchor="e")
        self.search = ctk.CTkEntry(right, width=200, height=36, fg_color=theme.INPUT,
                                   border_color=theme.INPUT_BORDER, text_color=theme.TEXT,
                                   placeholder_text=tr("Buscar…"))
        self.search.pack(side="left", padx=(0, 8))
        self.search.bind("<KeyRelease>", lambda _e: self.refresh())
        self._sort_labels = {"manual": tr("Manual"), "name": tr("Nombre"),
                             "recent": tr("Recientes"), "used": tr("Mas usados")}
        self.sort_menu = ctk.CTkOptionMenu(
            right, width=140, values=list(self._sort_labels.values()),
            command=self._on_sort, fg_color=theme.INPUT, button_color=theme.INPUT,
            button_hover_color=theme.CARD_HOVER, text_color=theme.TEXT,
            dropdown_fg_color=theme.CARD, dropdown_hover_color=theme.CARD_HOVER,
            dropdown_text_color=theme.TEXT)
        self.sort_menu.set(self._sort_labels.get(self.sort, tr("Manual")))
        self.sort_menu.pack(side="left", padx=(0, 8))
        self.view_btn = ctk.CTkButton(right, text="☰" if self.view == "grid" else "▦", width=40,
                                      height=36, fg_color=theme.INPUT, hover_color=theme.CARD_HOVER,
                                      text_color=theme.TEXT, font=theme.font(15),
                                      command=self._toggle_view)
        self.view_btn.pack(side="left", padx=(0, 8))
        ctk.CTkButton(right, text=tr("Cerrar todo"), height=36, font=theme.font(12),
                      fg_color=theme.INPUT, hover_color=theme.RED_SOFT, text_color=theme.MUTED,
                      border_width=1, border_color=theme.STROKE,
                      command=self.close_all).pack(side="left")

        self.toast = ctk.CTkLabel(wrap, text="", font=theme.font(11), text_color=theme.ACCENT,
                                  anchor="w")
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
            p = paths.resource("appcloner/assets/appcloner.png")
            pil = Image.open(p).convert("RGBA")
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
            pil = icons.make_avatar(clone.name, clone.accent, 64)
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
        clones = list(self.manager.clones)
        key = {
            "name": lambda c: c.name.lower(),
            "recent": lambda c: c.last_opened or "",
            "used": lambda c: c.usage_count or 0,
            "manual": lambda c: c.position,
        }.get(self.sort, lambda c: c.position)
        reverse = self.sort in ("recent", "used")
        clones.sort(key=key, reverse=reverse)
        clones.sort(key=lambda c: not c.favorite)  # favoritos arriba (estable)
        return clones

    def _filtered(self) -> list[Clone]:
        q = self.search.get().strip().lower() if hasattr(self, "search") else ""
        tag = self.tag_filter
        out = []
        for c in self._ordered():
            if q and q not in c.name.lower() and q not in c.target_name.lower() \
                    and not any(q in t.lower() for t in c.tags):
                continue
            if tag != "Todas" and tag not in c.tags:
                continue
            out.append(c)
        return out

    def _all_tags(self) -> list[str]:
        tags = set()
        for c in self.manager.clones:
            tags.update(c.tags)
        return sorted(tags)

    # -------------------------------------------------------------- refresco
    def refresh(self):
        for card in self.cards:
            card.destroy()
        self.cards.clear()
        clones = self._filtered()
        for clone in clones:
            self.cards.append(CloneCard(self.grid_frame, self, clone, self.view))

        has_any = bool(self.manager.clones)
        if not has_any:
            self.grid_frame.pack_forget()
            self.empty.pack(fill="both", expand=True)
        else:
            self.empty.pack_forget()
            self.grid_frame.pack(fill="both", expand=True, padx=18, pady=(4, 16))

        # menu de etiquetas
        tags = [tr("Todas")] + self._all_tags()
        self.tag_menu.configure(values=tags)
        if self.tag_filter != "Todas" and self.tag_filter not in self._all_tags():
            self.tag_filter = "Todas"
            self.tag_menu.set(tr("Todas"))

        self._update_counts()
        for c in self.cards:
            c.refresh_running()
        self._relayout()

    def _relayout(self):
        if not self.cards:
            return
        width = self.grid_frame.winfo_width()
        if self.view == "list":
            cols = 1
        else:
            cols = max(1, min(4, width // (GRID_W + 16)))
        for card in self.cards:
            card.grid_forget()
        for i in range(8):
            self.grid_frame.grid_columnconfigure(i, weight=1 if i < cols else 0)
        sticky = "ew" if self.view == "list" else "nsew"
        for idx, card in enumerate(self.cards):
            r, c = divmod(idx, cols)
            card.grid(row=r, column=c, padx=8, pady=7, sticky=sticky)

    def _poll(self):
        for card in self.cards:
            try:
                card.refresh_running()
            except Exception:
                pass
        self._update_counts()
        self.after(1500, self._poll)

    def _update_counts(self):
        n = len(self.manager.clones)
        run = self.manager.running_count()
        if n == 1:
            self.subtitle.configure(text=tr("1 clon  ·  {run} en ejecucion").format(run=run))
        else:
            self.subtitle.configure(text=tr("{n} clones  ·  {run} en ejecucion").format(n=n, run=run))
        try:
            size = self.manager.total_size_mb()
        except Exception:
            size = 0.0
        self.stats_lbl.configure(
            text=tr("{n} clones · {run} activos").format(n=n, run=run) + "\n"
                 + tr("{size} MB en disco").format(size=f"{size:.0f}") + "\n"
                 + str(paths.data_dir()))

    # -------------------------------------------------------------- toast/espera
    def _toast(self, text: str, color=None):
        self.toast.configure(text=text, text_color=color or theme.ACCENT)
        self.after(2600, lambda: self.toast.configure(text=""))

    def _run_busy(self, message: str, work, done=None):
        """Ejecuta `work()` en segundo plano mostrando una barra animada; al
        terminar llama `done(resultado)` en el hilo de la interfaz."""
        busy = BusyDialog(self, message)
        state: dict = {}

        def worker():
            try:
                state["value"] = work()
            except Exception as exc:  # noqa: BLE001 - se reporta al usuario
                state["error"] = exc
            self.after(0, finish)

        def finish():
            busy.close()
            if "error" in state:
                alert(self, tr("Ha ocurrido un problema"), str(state["error"]))
            elif done:
                done(state.get("value"))

        threading.Thread(target=worker, daemon=True).start()

    # -------------------------------------------------------------- tema/vista
    def _on_theme(self, value):
        mode = next((k for k, v in self._theme_labels.items() if v == value), "light")
        self.settings.set("theme", mode)
        self._mode = resolve_theme(mode)
        theme.apply(self._mode)
        ctk.set_appearance_mode(self._mode)
        self._rebuild()

    def _on_lang(self, value):
        code = next((k for k, v in i18n.LANGS.items() if v == value), "es")
        self.settings.set("language", code)
        i18n.set_language(code)
        self._rebuild()

    def _toggle_view(self):
        self.view = "list" if self.view == "grid" else "grid"
        self.settings.set("view", self.view)
        self.view_btn.configure(text="☰" if self.view == "grid" else "▦")
        self.refresh()

    def _on_sort(self, value):
        self.sort = next((k for k, v in self._sort_labels.items() if v == value), "manual")
        self.settings.set("sort", self.sort)
        self.refresh()

    def _on_tag(self, value):
        self.tag_filter = "Todas" if value == tr("Todas") else value
        self.refresh()

    def _more_menu(self):
        m = tk.Menu(self, tearoff=0, bg=theme.CARD, fg=theme.TEXT,
                    activebackground=theme.ACCENT, activeforeground=theme.ON_ACCENT,
                    bd=0, relief="flat", font=(theme.FONT, 10))
        m.add_command(label="  " + tr("Exportar configuracion…"), command=self.export_config)
        m.add_command(label="  " + tr("Importar configuracion…"), command=self.import_config)
        m.add_separator()
        m.add_command(label="  " + tr("Cerrar todos los clones"), command=self.close_all)
        m.add_command(label="  " + tr("Acerca de AppCloner"),
                      command=lambda: AboutDialog(self, __version__))
        try:
            x = self.winfo_pointerx()
            y = self.winfo_pointery()
            m.tk_popup(x, y)
        finally:
            m.grab_release()

    # -------------------------------------------------------------- acciones
    def _safe_sync(self, fn, clone):
        try:
            fn(clone)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as exc:
            alert(self, tr("Aviso"),
                  tr("No se pudo actualizar un acceso directo:\n{error}").format(error=exc))

    def _apply_result(self, clone: Clone, r: dict):
        clone.name = r["name"]
        if r["target"] != clone.target:
            clone.target = r["target"]
            clone.icon = None
        clone.args = r["args"]
        clone.accent = r["accent"]
        clone.tags = r["tags"]
        clone.notes = r["notes"]
        clone.extra_env = r["extra_env"]
        clone.desktop_shortcut = r["desktop_shortcut"]
        clone.start_menu = r["start_menu"]
        clone.startup = r["startup"]
        clone.full_sandbox = r["full_sandbox"]

    def new_clone(self, preset: dict | None = None):
        dlg = CloneDialog(self, preset=preset)
        self.wait_window(dlg)
        if dlg.result:
            r = dlg.result
            clone = self.manager.create(
                r["name"], r["target"], r["args"], r["accent"],
                full_sandbox=r["full_sandbox"], desktop_shortcut=r["desktop_shortcut"],
                notes=r["notes"], tags=r["tags"], extra_env=r["extra_env"])
            clone.start_menu = r["start_menu"]
            clone.startup = r["startup"]
            self._safe_sync(self.manager.sync_all_shortcuts, clone)
            self.refresh()

    def edit_clone(self, clone: Clone):
        dlg = CloneDialog(self, clone)
        self.wait_window(dlg)
        if dlg.result:
            self._apply_result(clone, dlg.result)
            self.manager.save(clone)
            self._safe_sync(self.manager.sync_all_shortcuts, clone)
            self._img_cache.clear()
            self.refresh()

    def duplicate_clone(self, clone: Clone):
        dup = self.manager.duplicate(clone)
        if dup and (dup.desktop_shortcut or dup.start_menu or dup.startup):
            self._safe_sync(self.manager.sync_all_shortcuts, dup)
        self.refresh()

    def relocate_app(self, clone: Clone):
        path = filedialog.askopenfilename(
            parent=self, title=tr("Elige el nuevo .exe de la app"),
            filetypes=[(tr("Aplicaciones"), "*.exe"), (tr("Todos"), "*.*")])
        if not path:
            return
        clone.target = os.path.normpath(path)
        clone.icon = None
        self.manager.save(clone)
        self._safe_sync(self.manager.sync_all_shortcuts, clone)
        self._img_cache.clear()
        self._toast(tr("Ruta de la app actualizada"))
        self.refresh()

    def toggle_favorite(self, clone: Clone):
        clone.favorite = not clone.favorite
        self.manager.save(clone)
        self.refresh()

    def move_clone(self, clone: Clone, delta: int):
        self.manager.move(clone, delta)
        if self.sort != "manual":
            self.sort = "manual"
            self.settings.set("sort", "manual")
            self.sort_menu.set(self._sort_labels["manual"])
        self.refresh()

    def toggle_shortcut(self, clone: Clone, kind: str):
        if kind == "desktop":
            clone.desktop_shortcut = not clone.desktop_shortcut
            self._safe_sync(self.manager.sync_desktop_shortcut, clone)
        elif kind == "start_menu":
            clone.start_menu = not clone.start_menu
            self._safe_sync(self.manager.sync_start_menu, clone)
        elif kind == "startup":
            clone.startup = not clone.startup
            self._safe_sync(self.manager.sync_startup, clone)
        self.refresh()

    def copy_launch_command(self, clone: Clone):
        try:
            self.clipboard_clear()
            self.clipboard_append(self.manager.copy_command(clone))
            self._toast(tr("Comando de lanzamiento copiado al portapapeles"))
        except Exception:
            pass

    def show_details(self, clone: Clone):
        DetailsDialog(self, self, clone)

    def delete_clone(self, clone: Clone):
        if ask(self, tr("Eliminar clon"),
               tr("¿Eliminar «{name}» y todos sus datos de sesion? No se puede deshacer.").format(
                   name=clone.name),
               ok_text=tr("Eliminar"), danger=True):
            self.manager.delete(clone, delete_data=True)
            self.refresh()

    def reset_clone(self, clone: Clone):
        if ask(self, tr("Reiniciar sesion"),
               tr("¿Borrar los datos de sesion de «{name}»? Tendras que iniciar sesion de nuevo.").format(
                   name=clone.name),
               ok_text=tr("Reiniciar"), danger=True):
            self.manager.reset_session(clone)
            self._toast(tr("Sesion del clon reiniciada"))

    def launch_clone(self, clone: Clone):
        already = self.manager.is_running(clone.id)
        try:
            self.manager.launch(clone)
        except LaunchError as exc:
            alert(self, tr("No se pudo abrir el clon"), str(exc))
            self.refresh()
            return
        if already:
            self._toast(tr("«{name}» ya estaba abierta").format(name=clone.name))
        self.after(400, lambda: [c.refresh_running() for c in self.cards])
        self.after(1500, lambda: self._post_launch(clone))

    def _post_launch(self, clone: Clone):
        msg = self.manager.check_launch(clone)
        if msg:
            alert(self, tr("El clon no se mantuvo abierto"), msg)

    def terminate_clone(self, clone: Clone):
        self.manager.terminate(clone)
        self._toast(tr("«{name}» detenido").format(name=clone.name))
        self.after(300, lambda: [c.refresh_running() for c in self.cards])

    def close_all(self):
        run = self.manager.running_count()
        if run == 0:
            self._toast(tr("No hay clones en ejecucion"))
            return
        if ask(self, tr("Cerrar todos"),
               tr("¿Cerrar los {run} clones en ejecucion?").format(run=run),
               ok_text=tr("Cerrar todo")):
            n = self.manager.close_all()
            self._toast(tr("{n} clones cerrados").format(n=n))
            self.after(400, lambda: [c.refresh_running() for c in self.cards])

    # -------------------------------------------------------------- apps/bulk
    def add_from_installed(self):
        self._run_busy(tr("Buscando apps instaladas…"), self.manager.scan_apps,
                       self._show_app_picker)

    def _show_app_picker(self, apps):
        if not apps:
            alert(self, tr("Sin resultados"),
                  tr("No se encontraron apps instaladas para clonar."))
            return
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

        def done(n):
            self._toast(tr("{n} clones creados").format(n=n))
            self.refresh()

        self._run_busy(tr("Creando {n} clones…").format(n=r["count"]), work, done)

    # -------------------------------------------------------------- config
    def export_config(self):
        path = filedialog.asksaveasfilename(
            parent=self, title=tr("Exportar configuracion"), defaultextension=".json",
            initialfile="appcloner-clones.json", filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            self.manager.export_config(path)
            self._toast(tr("Configuracion exportada"))
        except OSError as exc:
            alert(self, tr("Error al exportar"), str(exc))

    def import_config(self):
        path = filedialog.askopenfilename(
            parent=self, title=tr("Importar configuracion"),
            filetypes=[("JSON", "*.json"), (tr("Todos"), "*.*")])
        if not path:
            return

        def done(n):
            self._img_cache.clear()
            self._toast(tr("{n} clones importados").format(n=n))
            self.refresh()

        self._run_busy(tr("Importando configuracion…"),
                       lambda: self.manager.import_config(path, replace=False), done)

    def _open_data(self):
        try:
            os.startfile(str(paths.data_dir()))  # type: ignore[attr-defined]
        except OSError:
            pass


def run():
    app = App()
    app.mainloop()
