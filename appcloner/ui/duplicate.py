"""Dialogos de duplicado: crear otro clon de una app que ya tienes clonada.

Duplicar era una entrada perdida en el menu contextual que creaba «X (copia)» con
la sesion vacia — y que ademas nunca llego a funcionar (ver `CloneStore.duplicate`).
Aqui esta lo que hace falta para que sea la operacion mas comoda de la app:

- el nombre viene puesto y continua la numeracion del original;
- se pueden pedir varias copias de golpe, con los nombres a la vista antes de crear;
- y, lo importante, se puede **copiar la sesion**: el clon nuevo abre ya dentro de
  la misma cuenta, sin volver a iniciar sesion.

La copia de sesion tiene una barra de progreso real y se puede cancelar, porque un
perfil de navegador con cache son varios GB y una barra indeterminada ahi no dice
si quedan dos segundos o dos minutos.
"""
from __future__ import annotations

import threading

import customtkinter as ctk

from ..core import duplicate as dup
from ..core.i18n import tr
from ..core.model import ACCENTS
from . import theme
from .dialogs import ModalBase, _check, _entry, _ghost, _label, _menu, _primary, _section

MAX_COPIES = 10


def _fmt_mb(mb: float) -> str:
    if mb >= 1024:
        return tr("{n} GB").format(n=f"{mb / 1024:.1f}")
    return tr("{n} MB").format(n=f"{mb:.0f}")


# --------------------------------------------------------------- progreso ----
class ProgressDialog(ctk.CTkToplevel):
    """Barra de progreso determinada y cancelable.

    A diferencia de `BusyDialog`, esta sabe cuanto falta. Copiar la sesion de un
    clon puede tardar minutos y el usuario tiene derecho a saber si le da tiempo a
    esperar o prefiere cancelar.
    """

    def __init__(self, master, title: str, cancel_event: threading.Event | None = None):
        super().__init__(master)
        self.configure(fg_color=theme.CARD)
        self.cancel_event = cancel_event or threading.Event()
        try:
            self.overrideredirect(True)
        except Exception:
            pass
        self.attributes("-topmost", True)
        w, h = 400, 168
        master.update_idletasks()
        x = master.winfo_rootx() + (master.winfo_width() - w) // 2
        y = master.winfo_rooty() + (master.winfo_height() - h) // 2
        self.geometry(f"{w}x{h}+{max(x, 0)}+{max(y, 0)}")
        card = ctk.CTkFrame(self, fg_color=theme.CARD, corner_radius=14,
                            border_width=1, border_color=theme.STROKE)
        card.pack(fill="both", expand=True)
        ctk.CTkLabel(card, text=title, font=theme.font(13, "bold"), text_color=theme.TEXT,
                     wraplength=340).pack(pady=(22, 4), padx=20)
        self.detail = ctk.CTkLabel(card, text="", font=theme.font(11), text_color=theme.MUTED,
                                   wraplength=340)
        self.detail.pack(padx=20)
        self.bar = ctk.CTkProgressBar(card, width=320, height=8, progress_color=theme.ACCENT,
                                      fg_color=theme.STROKE_SOFT)
        self.bar.set(0)
        self.bar.pack(pady=(12, 12))
        self._cancel_btn = ctk.CTkButton(card, text=tr("Cancelar"), width=110, height=30,
                                         font=theme.font(11), fg_color="transparent",
                                         hover_color=theme.CARD_HOVER, text_color=theme.MUTED,
                                         border_width=1, border_color=theme.STROKE,
                                         command=self._cancel)
        self._cancel_btn.pack(pady=(0, 16))
        self.after(10, self._raise)

    def _raise(self):
        try:
            self.lift(); self.focus_force()
        except Exception:
            pass

    def _cancel(self):
        self.cancel_event.set()
        try:
            self._cancel_btn.configure(state="disabled", text=tr("Cancelando…"))
        except Exception:
            pass

    def update_progress(self, fraction: float, detail: str = ""):
        try:
            self.bar.set(max(0.0, min(1.0, fraction)))
            if detail:
                self.detail.configure(text=detail)
        except Exception:
            pass

    def close(self):
        try:
            self.destroy()
        except Exception:
            pass


class LazyProgress:
    """Barra de progreso que solo aparece si el trabajo NO acaba enseguida.

    Duplicar sin copiar sesion son cuatro escrituras en JSON: si el dialogo se
    abriera siempre, en ese caso solo se veria un parpadeo. Pero el trabajo tiene
    que ir en un hilo igual (crear un acceso directo llama a PowerShell, ~1 s por
    clon, y diez clones congelarian la ventana), asi que la barra se programa y se
    cancela si el trabajo termino antes de que tocara pintarla.
    """

    def __init__(self, master, title: str, delay_ms: int = 450):
        self.master = master
        self.title = title
        self.cancel_event = threading.Event()
        self._dlg: ProgressDialog | None = None
        self._done = False
        self._pending = 0.0
        self._detail = ""
        try:
            self._after = master.after(delay_ms, self._show)
        except Exception:
            self._after = None

    def _show(self):
        if self._done:
            return
        self._dlg = ProgressDialog(self.master, self.title, self.cancel_event)
        self._dlg.update_progress(self._pending, self._detail)

    def update_progress(self, fraction: float, detail: str = ""):
        # Se guarda aunque el dialogo aun no exista: al aparecer, arranca ya en el
        # punto real y no desde cero.
        self._pending = fraction
        if detail:
            self._detail = detail
        if self._dlg is not None:
            self._dlg.update_progress(fraction, detail)

    def close(self):
        self._done = True
        if self._after is not None:
            try:
                self.master.after_cancel(self._after)
            except Exception:
                pass
        if self._dlg is not None:
            self._dlg.close()
            self._dlg = None


# -------------------------------------------------------------- duplicar ----
class DuplicateDialog(ModalBase):
    """Pide como duplicar un clon. `result` es un dict o None si se cancela."""

    def __init__(self, master, app, clone):
        super().__init__(master, tr("Duplicar clon"), 560, 700)
        self.app = app
        self.clone = clone
        self.result: dict | None = None
        self._accent: str | None = None      # None = automatico
        self._can_copy, self._why = app.manager.can_copy_session(clone)

        ctk.CTkLabel(self, text=tr("Duplicar «{name}»").format(name=clone.name),
                     font=theme.font(20, "bold"), text_color=theme.TEXT,
                     wraplength=480, justify="left").pack(anchor="w", padx=28, pady=(20, 0))
        ctk.CTkLabel(self, text=tr("Otra ventana de la misma app, con su propia cuenta."),
                     font=theme.font(12), text_color=theme.MUTED).pack(anchor="w", padx=28,
                                                                       pady=(2, 10))

        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16)
        px = {"padx": 12}

        _label(body, tr("Nombre del clon nuevo")).pack(anchor="w", **px)
        self.name = _entry(body, clone.name)
        self.name.insert(0, app.manager.suggest_name(clone.name))
        self.name.pack(fill="x", pady=(4, 10), **px)
        self.name.bind("<KeyRelease>", lambda _e: self._refresh_preview())

        _label(body, tr("Cuantas copias")).pack(anchor="w", **px)
        self.count = _menu(body, [str(i) for i in range(1, MAX_COPIES + 1)], "1")
        self.count.configure(command=lambda _v: self._refresh_preview(), width=90)
        self.count.pack(anchor="w", pady=(4, 4), **px)
        self.preview = ctk.CTkLabel(body, text="", font=theme.font(11), text_color=theme.MUTED,
                                    anchor="w", justify="left", wraplength=470)
        # Se muestra solo cuando hay varios nombres que ensenar: una etiqueta vacia
        # sigue ocupando su linea y dejaba un hueco raro con una sola copia.

        # --- sesion -------------------------------------------------------
        self._session_head = _section(body, tr("Sesion del clon nuevo"))
        self._session_head.pack(anchor="w", pady=(4, 6), **px)
        self.session_var = ctk.StringVar(value="copy" if self._can_copy else "fresh")
        self._radio(body, tr("Empezar de cero"), "fresh",
                    tr("El clon nuevo pedira iniciar sesion, como uno recien creado.")).pack(
                        anchor="w", fill="x", **px)
        self.copy_radio = self._radio(
            body, tr("Copiar la sesion de «{name}»").format(name=clone.name), "copy",
            tr("Se abre directamente con la misma cuenta, sin volver a entrar."))
        self.copy_radio.pack(anchor="w", fill="x", pady=(6, 0), **px)
        self.size_lbl = ctk.CTkLabel(body, text="", font=theme.font(11), text_color=theme.MUTED,
                                     anchor="w", justify="left", wraplength=440)
        self.size_lbl.pack(anchor="w", padx=(36, 12), pady=(2, 0))
        self.chk_cache = _check(body, tr("Copiar tambien la cache (mas pesado, no hace falta)"))
        self.chk_cache.pack(anchor="w", padx=(36, 12), pady=(6, 4))
        if not self._can_copy:
            for w in self.copy_radio.winfo_children():
                try:
                    w.configure(state="disabled")
                except Exception:
                    pass
            self.size_lbl.configure(text="⚠ " + self._why, text_color=theme.AMBER)
            self.chk_cache.configure(state="disabled")
        else:
            risk = app.manager.session_risk(clone)
            if risk:
                self.size_lbl.configure(text="⚠ " + risk, text_color=theme.AMBER)
            self._measure_async()

        # --- color --------------------------------------------------------
        _section(body, tr("Color")).pack(anchor="w", pady=(10, 4), **px)
        sw = ctk.CTkFrame(body, fg_color="transparent")
        sw.pack(anchor="w", pady=(4, 10), **px)
        self._auto_btn = ctk.CTkButton(
            sw, text=tr("Automatico"), width=96, height=26, corner_radius=13,
            font=theme.font(11), fg_color=theme.INPUT, hover_color=theme.CARD_HOVER,
            text_color=theme.TEXT, border_width=2, border_color=theme.ACCENT,
            command=lambda: self._pick(None))
        self._auto_btn.pack(side="left", padx=(0, 8))
        self._swatch = {}
        for c in ACCENTS:
            b = ctk.CTkButton(sw, text="", width=24, height=24, corner_radius=12, fg_color=c,
                              hover_color=c, border_width=0, command=lambda col=c: self._pick(col))
            b.pack(side="left", padx=2)
            self._swatch[c] = b

        # --- extras -------------------------------------------------------
        self.chk_desktop = _check(body, tr("Crear acceso directo en el escritorio"))
        if clone.desktop_shortcut:
            self.chk_desktop.select()
        self.chk_desktop.pack(anchor="w", pady=(4, 2), **px)
        self.chk_open = _check(body, tr("Abrir el clon nuevo al terminar"))
        self.chk_open.pack(anchor="w", pady=(2, 12), **px)

        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.pack(fill="x", padx=28, pady=(6, 16))
        _ghost(actions, tr("Cancelar"), self._cancel).pack(side="right")
        _primary(actions, tr("Duplicar"), self._save).pack(side="right", padx=(0, 10))

        self._refresh_preview()
        self.name.focus_set()
        self.name.select_range(0, "end")
        self.bind("<Escape>", lambda _e: self._cancel())
        self.bind("<Return>", lambda _e: self._save())

    # -- piezas
    def _radio(self, parent, title, value, note):
        box = ctk.CTkFrame(parent, fg_color="transparent")
        r = ctk.CTkRadioButton(box, text=title, variable=self.session_var, value=value,
                               font=theme.font(13, "bold"), text_color=theme.TEXT,
                               fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
                               radiobutton_width=18, radiobutton_height=18,
                               command=self._session_changed)
        r.pack(anchor="w")
        ctk.CTkLabel(box, text=note, font=theme.font(11), text_color=theme.MUTED,
                     anchor="w", justify="left", wraplength=440).pack(anchor="w", padx=(26, 0))
        return box

    def _session_changed(self):
        state = "normal" if (self.session_var.get() == "copy" and self._can_copy) else "disabled"
        try:
            self.chk_cache.configure(state=state)
        except Exception:
            pass

    def _measure_async(self):
        """Calcula el tamano de la sesion en segundo plano (recorre el disco)."""
        def work():
            try:
                n, mb = self.app.manager.session_estimate(self.clone)
                _n2, mb_cache = self.app.manager.session_estimate(self.clone, True)
            except Exception:
                return
            def apply():
                if not self.winfo_exists() or not self._can_copy:
                    return
                if self.size_lbl.cget("text").startswith("⚠"):
                    return                      # no tapar un aviso
                self.size_lbl.configure(
                    text=tr("{files} archivos · {size} de sesion "
                            "(con cache, {full}).").format(
                                files=n, size=_fmt_mb(mb), full=_fmt_mb(mb_cache)),
                    text_color=theme.MUTED)
            try:
                self.after(0, apply)
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()

    def _pick(self, color):
        self._accent = color
        self._auto_btn.configure(border_width=2 if color is None else 0)
        for c, b in self._swatch.items():
            b.configure(border_width=3 if c == color else 0, border_color=theme.TEXT)

    def names(self) -> list[str]:
        """Nombres que tendran las copias (el primero es el que se escribio)."""
        base = self.name.get().strip() or self.clone.name
        try:
            n = int(self.count.get())
        except ValueError:
            n = 1
        taken = [c.name for c in self.app.manager.clones]
        out = [base]
        for _ in range(max(0, n - 1)):
            out.append(dup.suggest_name(out[-1], taken + out))
        return out

    def _refresh_preview(self):
        names = self.names()
        if len(names) == 1:
            self.preview.pack_forget()
            return
        self.preview.configure(text=tr("Se crearan: {list}").format(list=", ".join(names)))
        self.preview.pack(anchor="w", pady=(0, 8), padx=12, before=self._session_head)

    def _save(self):
        names = self.names()
        if not names[0]:
            self.name.configure(border_color=theme.RED)
            return
        self.result = {
            "names": names,
            "copy_session": self.session_var.get() == "copy" and self._can_copy,
            "include_cache": bool(self.chk_cache.get()),
            "accent": self._accent,
            "desktop_shortcut": bool(self.chk_desktop.get()),
            "open_after": bool(self.chk_open.get()),
        }
        self._close()

    def _cancel(self):
        self.result = None
        self._close()


# ------------------------------------------------- copiar sesion existente ----
class CopySessionDialog(ModalBase):
    """Elige de que clon copiar la sesion a otro que ya existe.

    Resuelve el caso «este clon ya lo tenia todo configurado y aquel es el que
    tiene la cuenta buena»: hasta ahora tocaba borrar uno y volver a empezar.
    """

    def __init__(self, master, app, dst):
        super().__init__(master, tr("Copiar sesion"), 500, 420)
        self.app = app
        self.dst = dst
        self.result: dict | None = None

        ctk.CTkLabel(self, text=tr("Copiar sesion a «{name}»").format(name=dst.name),
                     font=theme.font(19, "bold"), text_color=theme.TEXT,
                     wraplength=430, justify="left").pack(anchor="w", padx=26, pady=(22, 2))
        ctk.CTkLabel(self, text=tr("La sesion actual de este clon se reemplaza por la del "
                                   "clon que elijas. No se puede deshacer."),
                     font=theme.font(12), text_color=theme.MUTED, wraplength=430,
                     justify="left").pack(anchor="w", padx=26, pady=(0, 14))

        self._sources = [c for c in app.manager.clones
                         if c.id != dst.id and dup.has_session(c.id)]
        if not self._sources:
            ctk.CTkLabel(self, text=tr("Ningun otro clon tiene todavia una sesion que copiar."),
                         font=theme.font(12), text_color=theme.AMBER, wraplength=430,
                         justify="left").pack(anchor="w", padx=26)
            _ghost(self, tr("Cerrar"), self._cancel).pack(side="bottom", anchor="e",
                                                          padx=26, pady=20)
            self.bind("<Escape>", lambda _e: self._cancel())
            return

        _label(self, tr("Copiar la sesion de")).pack(anchor="w", padx=26)
        self._labels = {f"{c.name}  ({c.target_name})": c for c in self._sources}
        self.src = _menu(self, list(self._labels), list(self._labels)[0])
        self.src.configure(command=lambda _v: self._describe())
        self.src.pack(fill="x", padx=26, pady=(4, 8))
        self.info = ctk.CTkLabel(self, text="", font=theme.font(11), text_color=theme.MUTED,
                                 anchor="w", justify="left", wraplength=430)
        self.info.pack(anchor="w", padx=26)
        self.chk_cache = _check(self, tr("Copiar tambien la cache (mas pesado, no hace falta)"))
        self.chk_cache.pack(anchor="w", padx=26, pady=(10, 0))

        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.pack(side="bottom", fill="x", padx=26, pady=18)
        _ghost(actions, tr("Cancelar"), self._cancel).pack(side="right")
        _primary(actions, tr("Copiar sesion"), self._save).pack(side="right", padx=(0, 10))
        self._describe()
        self.bind("<Escape>", lambda _e: self._cancel())

    def _selected(self):
        return self._labels.get(self.src.get())

    def _describe(self):
        c = self._selected()
        if not c:
            return
        ok, why = self.app.manager.can_copy_session(c)
        if not ok:
            self.info.configure(text="⚠ " + why, text_color=theme.AMBER)
            return
        n, mb = self.app.manager.session_estimate(c)
        self.info.configure(text=tr("{files} archivos · {size}").format(
            files=n, size=_fmt_mb(mb)), text_color=theme.MUTED)

    def _save(self):
        c = self._selected()
        if not c:
            return
        ok, why = self.app.manager.can_copy_session(c)
        if not ok:
            self.info.configure(text="⚠ " + why, text_color=theme.RED)
            return
        self.result = {"source": c, "include_cache": bool(self.chk_cache.get())}
        self._close()

    def _cancel(self):
        self.result = None
        self._close()
