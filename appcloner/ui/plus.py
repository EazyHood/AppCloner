"""Dialogos de AppCloner Plus: la licencia y sus tres funciones.

Regla de esta pantalla: nunca se le pone delante a quien no la pidio. No hay
avisos al arrancar ni cuenta atras en la ventana principal. Se abre cuando la
persona pulsa «AppCloner Plus» o una de las tres funciones que abre, y dice con
claridad que todo lo demas es y seguira siendo gratis.

Dos reglas de forma, para los cuatro dialogos:

- **Los botones de abajo siempre se ven.** El tamano crece con la escala de
  interfaz de Preferencias y nunca pasa del alto de la pantalla; el pie se
  empaqueta primero y lo de en medio se desplaza. Un «Guardar» fuera de la
  ventana es un ajuste que no se puede guardar.
- **Nada que pueda tardar corre en el hilo de la interfaz.** Hablar con la
  tienda (hasta 15 s sin red) y registrar la tarea con `schtasks` van en un hilo,
  y su resultado vuelve por la ventana principal, que sigue ahi aunque el dialogo
  se cierre mientras tanto.
"""
from __future__ import annotations

import os
import threading
from datetime import date, datetime
from tkinter import filedialog

import customtkinter as ctk

from ..core import autobackup, hotkeys, plus_config, winextra
from ..core import license as lic
from ..core.i18n import tr
from . import theme
from .dialogs import ModalBase, _check, _entry, _ghost, _label, _menu, _primary, _section, ask

# Margen del contenido dentro del centro desplazable: 12 por fuera y 16 por dentro
# caen donde los 28 de la cabecera y el pie.
_IN = 16


# ------------------------------------------------------------ forma y tiempo ---
def _scales(master) -> tuple[float, float]:
    """(cuanto crecen los controles respecto a la ventana, escala de la ventana en pixeles)."""
    try:
        ratio = float(ctk.ScalingTracker.widget_scaling) / float(ctk.ScalingTracker.window_scaling)
    except (AttributeError, TypeError, ValueError, ZeroDivisionError):
        ratio = 1.0
    try:
        window = float(ctk.ScalingTracker.get_window_scaling(master)) or 1.0
    except Exception:          # noqa: BLE001 - sin datos de escala, la de 100 %
        window = 1.0
    return min(max(ratio, 0.8), 2.0), window


def _work_area(master) -> tuple[int, int, int, int]:
    """(x, y, ancho, alto) en pixeles reales del monitor donde esta `master`.

    Con dos pantallas la principal no tiene por que ser la de la ventana. Sin
    datos de monitores, la pantalla que da Tk.
    """
    try:
        cx = master.winfo_rootx() + master.winfo_width() // 2
        cy = master.winfo_rooty() + master.winfo_height() // 2
    except Exception:          # noqa: BLE001
        cx = cy = 0
    mons = winextra.monitors()
    for m in mons:
        x, y, w, h = m["work"]
        if x <= cx < x + w and y <= cy < y + h:
            return x, y, w, h
    for m in mons:
        if m.get("primary"):
            return tuple(m["work"])
    try:
        return 0, 0, master.winfo_screenwidth(), master.winfo_screenheight()
    except Exception:          # noqa: BLE001
        return 0, 0, 1280, 720


def fit_size(master, width: int, height: int) -> tuple[int, int]:
    """Tamano de un dialogo (en unidades de CTk) para la escala elegida, sin salirse.

    La escala de Preferencias (80-150 %) agranda los controles y el ajuste de
    linea, pero no las ventanas: un dialogo de tamano fijo perdia sus botones de
    abajo desde el 125 %. Se agranda en proporcion y, si no cabe en el area de
    trabajo del monitor, se queda en lo que cabe.
    """
    ratio, window = _scales(master)
    _x, _y, aw, ah = _work_area(master)
    w = min(round(width * ratio), int(aw / window) - 16)
    h = min(round(height * ratio), int(ah / window) - 48)      # la barra de titulo va aparte
    return max(w, 360), max(h, 360)


def run_in_background(owner, work, done, every: int = 120):
    """Hace `work()` en un hilo y entrega `done(resultado, error)` en el hilo de la interfaz.

    El resultado se recoge mirando cada `every` ms desde la interfaz, en vez de
    que el hilo llame a Tk: asi no depende de que el bucle principal este en
    marcha y las pruebas lo ejercitan con `update()`. `owner` tiene que durar lo
    que dure el trabajo: la ventana principal, no un dialogo que se cierra antes.
    """
    box: dict = {}

    def run():
        try:
            box["value"] = work()
        except Exception as exc:      # noqa: BLE001 - se entrega, no se pierde en el hilo
            box["error"] = exc
        box["done"] = True

    def check():
        if not box.get("done"):
            try:
                owner.after(every, check)
            except Exception:         # noqa: BLE001 - la ventana ya no existe
                pass
            return
        done(box.get("value"), box.get("error"))

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    owner.after(every, check)
    return worker


class _PlusModal(ModalBase):
    """Dialogo a la medida de la escala de interfaz y del monitor de la ventana."""

    def __init__(self, master, title: str, width: int, height: int):
        super().__init__(master, title, *fit_size(master, width, height))

    def _center(self, master, w, h):
        """Centrado sobre la ventana principal, sin salirse del area de trabajo.

        Tk mide la posicion en pixeles reales y CTk multiplica el ancho y el alto
        por la escala de la ventana: todo se pasa a pixeles reales antes de restar.
        """
        master.update_idletasks()
        _ratio, window = _scales(master)
        ax, ay, aw, ah = _work_area(master)
        pw, ph = round(w * window), round(h * window)
        x = master.winfo_rootx() + (master.winfo_width() - pw) // 2
        y = master.winfo_rooty() + (master.winfo_height() - ph) // 2
        x = max(ax, min(x, ax + aw - pw))
        y = max(ay, min(y, ay + ah - ph - round(40 * window)))
        self.geometry(f"{w}x{h}+{x}+{y}")


def _body(dialog):
    """Centro desplazable: lo que no quepa se desplaza, y el pie no se mueve."""
    body = ctk.CTkScrollableFrame(dialog, fg_color="transparent")
    body.pack(fill="both", expand=True, padx=12)
    return body


def _title(dialog, text: str):
    ctk.CTkLabel(dialog, text=text, font=theme.font(20, "bold"),
                 text_color=theme.TEXT, anchor="w").pack(fill="x", padx=28, pady=(22, 6))


# ------------------------------------------------------------------- textos ---
def feature_list() -> list[tuple[str, str, str]]:
    """(id, titulo, que hace) de lo que abre Plus. Un solo sitio para los tres textos."""
    return [
        ("autobackup", tr("Copias automaticas"),
         tr("Guarda sola la sesion de cada clon, cada dia o cada semana, y conserva "
            "las ultimas. Asi no hay que volver a iniciar sesion en todas las "
            "cuentas si algo se rompe.")),
        ("hotkeys", tr("Atajos globales"),
         tr("Una combinacion de teclas por clon o por perfil: lo abre, o lo trae al "
            "frente, desde cualquier programa.")),
        ("layouts", tr("Organizar ventanas"),
         tr("Reparte en mosaico las ventanas de los clones abiertos, con un clic o "
            "al abrir un perfil de arranque.")),
    ]


def days_text(n: int) -> str:
    """«1 dia» / «5 dias»: el numero con su palabra, para no escribir «1 dias»."""
    return tr("1 dia") if n == 1 else tr("{n} dias").format(n=n)


def error_text(code: str) -> str:
    """Lo que se le dice a la persona cuando una clave no entra."""
    if code == "refused":
        # Que hacer depende de la tienda: Polar libera activaciones (al quitar la
        # licencia en un equipo, o desde su portal); Gumroad no devuelve usos.
        if plus_config.PROVIDER == "gumroad":
            return tr("Esa clave ya gasto sus activaciones, o fue desactivada. Gumroad no "
                      "deja liberarlas desde la app: pide al vendedor que la reinicie.")
        return tr("Esa clave ya no admite mas activaciones, o fue desactivada. Quitala en "
                  "otro de tus equipos, o libera uno desde tu portal de cliente de Polar, "
                  "y vuelve a intentarlo.")
    return {
        "empty": tr("Pega la clave en la casilla."),
        "format": tr("Eso no parece una clave de AppCloner Plus. Copiala entera, sin "
                     "cortar el principio ni el final."),
        "signature": tr("La clave no es valida. Comprueba que la copiaste entera, "
                        "tal como te llego."),
        "product": tr("Esa clave es de otro producto."),
        "network": tr("No se pudo contactar con la tienda. Comprueba la conexion e "
                      "intentalo otra vez; no se ha gastado ninguna activacion."),
        "not_found": tr("La tienda no reconoce esa clave. Copiala tal como aparece en "
                        "el correo de la compra."),
        "unavailable": tr("Esta version solo admite claves firmadas, las que empiezan "
                          "por ACP1."),
        "locked": tr("Otro programa tiene abierto el archivo de la licencia (puede ser el "
                     "antivirus). Intentalo otra vez en unos segundos."),
    }.get(code, tr("La tienda respondio algo inesperado. Intentalo mas tarde."))


def removed_text(kind: str, freed: bool) -> str:
    """Lo que se le dice al quitar la licencia, segun lo que pueda hacer su tienda."""
    if kind == "polar":
        if freed:
            return tr("Licencia quitada. Su activacion queda libre para otro equipo.")
        return tr("Licencia quitada de este equipo, pero no se pudo avisar a la tienda: la "
                  "activacion sigue contando. Puedes liberarla desde tu portal de cliente "
                  "de Polar.")
    if kind == "gumroad":
        return tr("Licencia quitada de este equipo. Gumroad no devuelve activaciones: esta "
                  "sigue contando entre las de tu clave.")
    return tr("Licencia quitada de este equipo.")


# ------------------------------------------------------------------ licencia ---
class PlusDialog(_PlusModal):
    """Que es Plus, en que punto esta en este equipo, y donde se pega la clave.

    Cabecera y pie fijos; lo de en medio se desplaza. Con el texto en aleman o a
    una escala del 125 % el contenido no cabe en una ventana fija, y un boton de
    «Activar» fuera de la pantalla es una licencia que no se puede activar.
    """

    def __init__(self, master, app, feature: str | None = None):
        super().__init__(master, "AppCloner Plus", 580, 720)
        self.app = app
        self.feature = feature
        self.changed = False
        self._busy = False
        self._head = ctk.CTkFrame(self, fg_color="transparent")
        self._head.pack(fill="x")
        self._foot = ctk.CTkFrame(self, fg_color="transparent")
        self._foot.pack(side="bottom", fill="x")
        self._mid = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self._mid.pack(fill="both", expand=True, padx=12)
        self._render()
        self.bind("<Escape>", lambda _e: self._close())

    def _status(self):
        return lic.status(self.app.settings)

    def _render(self, message: str = "", ok: bool = False, color=None):
        for box in (self._head, self._mid, self._foot):
            for w in box.winfo_children():
                w.destroy()
        st = self._status()

        head = self._head
        ctk.CTkLabel(head, text="AppCloner Plus", font=theme.font(22, "bold"),
                     text_color=theme.TEXT).pack(anchor="w", padx=28, pady=(22, 2))
        ctk.CTkLabel(head, text=tr("Un pago unico que sostiene el proyecto y abre tres "
                                   "funciones nuevas. Todo lo que ya era gratis lo sigue "
                                   "siendo, sin limites."),
                     font=theme.font(12), text_color=theme.MUTED, wraplength=520,
                     justify="left").pack(anchor="w", padx=28, pady=(0, 8))
        pill = {"licensed": (tr("Plus activo. Gracias por apoyar AppCloner."),
                             theme.GREEN, theme.GREEN_SOFT),
                "trial": (tr("Prueba en curso. Tiempo restante: {days}.").format(
                    days=days_text(st.trial_days_left)), theme.ACCENT, theme.ACCENT_SOFT),
                "trial_over": (tr("La prueba termino. Tus copias y tus atajos siguen "
                                  "guardados."), theme.AMBER, theme.AMBER_SOFT)}.get(st.state)
        if pill:
            ctk.CTkLabel(head, text="  " + pill[0] + "  ", font=theme.font(12, "bold"),
                         text_color=pill[1], fg_color=pill[2], corner_radius=8, height=30,
                         anchor="w").pack(anchor="w", padx=28, pady=(0, 8))

        body = self._mid
        for fid, title, text in feature_list():
            card = ctk.CTkFrame(body, fg_color=theme.CARD, corner_radius=10, border_width=1,
                                border_color=theme.ACCENT if fid == self.feature else theme.STROKE)
            card.pack(fill="x", padx=12, pady=4)
            ctk.CTkLabel(card, text=title, font=theme.font(13, "bold"), text_color=theme.TEXT,
                         anchor="w").pack(fill="x", padx=14, pady=(10, 0))
            ctk.CTkLabel(card, text=text, font=theme.font(12), text_color=theme.MUTED,
                         anchor="w", justify="left", wraplength=470).pack(fill="x", padx=14,
                                                                           pady=(2, 10))
        if st.state == "licensed":
            self._render_licensed(body, st.license)
        else:
            self._render_offer(body, st)

        foot = self._foot
        self.msg = ctk.CTkLabel(foot, text=message, font=theme.font(12),
                                text_color=color or (theme.GREEN if ok else theme.RED),
                                anchor="w", justify="left", wraplength=520)
        self.msg.pack(fill="x", padx=28, pady=(6, 0))
        row = ctk.CTkFrame(foot, fg_color="transparent")
        row.pack(fill="x", padx=28, pady=(8, 16))
        _ghost(row, tr("Cerrar"), self._close, width=100).pack(side="right")
        ctk.CTkButton(row, text=tr("Solo quiero dar las gracias (Ko-fi)"), height=40,
                      fg_color="transparent", hover_color=theme.CARD_HOVER,
                      text_color=theme.MUTED, font=theme.font(12),
                      command=self.app.open_donate).pack(side="left")

    def _render_offer(self, body, st):
        row = ctk.CTkFrame(body, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(10, 4))
        self.buy_btn = _primary(row, tr("Ver precio y comprar"), self._buy, width=200)
        self.buy_btn.pack(side="left")
        if st.state == "free":
            self.trial_btn = _ghost(row, tr("Probar 14 dias gratis"), self._start_trial,
                                    width=190)
            self.trial_btn.configure(text_color=theme.TEXT)
            self.trial_btn.pack(side="left", padx=(10, 0))
            ctk.CTkLabel(body, text=tr("La prueba no pide tarjeta ni cuenta, y al terminar "
                                       "no cobra ni renueva nada."),
                         font=theme.font(11), text_color=theme.FAINT, anchor="w",
                         justify="left", wraplength=490).pack(fill="x", padx=12)

        _label(body, tr("¿Ya tienes una clave?")).pack(anchor="w", padx=12, pady=(12, 0))
        krow = ctk.CTkFrame(body, fg_color="transparent")
        krow.pack(fill="x", padx=12, pady=(4, 0))
        self.key = _entry(krow, tr("Pega aqui tu clave"))
        self.key.pack(side="left", fill="x", expand=True)
        self.key.bind("<Return>", lambda _e: self._activate())
        self.activate_btn = ctk.CTkButton(
            krow, text=tr("Activar"), width=100, height=38, fg_color=theme.INPUT,
            hover_color=theme.CARD_HOVER, text_color=theme.TEXT, border_width=1,
            border_color=theme.INPUT_BORDER, command=self._activate)
        self.activate_btn.pack(side="left", padx=(8, 0))
        ctk.CTkLabel(body, text=tr("Una clave firmada (empieza por ACP1) se comprueba en "
                                   "este equipo, sin conexion. Una clave de la tienda se "
                                   "comprueba por internet solo al activarla y al quitarla: "
                                   "se envian la clave, la version de AppCloner y el nombre "
                                   "de este equipo."),
                     font=theme.font(11), text_color=theme.FAINT, anchor="w", justify="left",
                     wraplength=490).pack(fill="x", padx=12, pady=(6, 8))

    def _render_licensed(self, body, license_):
        box = ctk.CTkFrame(body, fg_color="transparent")
        box.pack(fill="x", padx=12, pady=(10, 0))
        rows = [(tr("Licencia"), license_.display or "—")]
        if license_.holder:
            rows.append((tr("A nombre de"), license_.holder))
        for k, v in rows:
            r = ctk.CTkFrame(box, fg_color="transparent")
            r.pack(fill="x", pady=2)
            ctk.CTkLabel(r, text=k, font=theme.font(12, "bold"), text_color=theme.MUTED,
                         width=120, anchor="w").pack(side="left")
            ctk.CTkLabel(r, text=v, font=theme.font(12), text_color=theme.TEXT,
                         anchor="w").pack(side="left")
        self.remove_btn = _ghost(body, tr("Quitar la licencia de este equipo"), self._remove,
                                 width=260, danger=True)
        self.remove_btn.pack(anchor="w", padx=12, pady=(12, 0))
        ctk.CTkLabel(body, text=tr("Para mudarte de PC: quitala aqui y activala en el nuevo "
                                   "con la misma clave."),
                     font=theme.font(11), text_color=theme.FAINT, anchor="w",
                     wraplength=490).pack(fill="x", padx=12, pady=(4, 8))

    # --- acciones ---
    def _alive(self) -> bool:
        try:
            return bool(self.winfo_exists())
        except Exception:          # noqa: BLE001
            return False

    def _in_background(self, work, done):
        """La espera va en un hilo y el resultado vuelve por la ventana principal:
        si este dialogo se cierra a medias, lo hecho (activar, quitar) cuenta igual."""
        owner = self.app if callable(getattr(self.app, "after", None)) else self
        run_in_background(owner, work, done)

    def _buy(self):
        self.app._open_url(plus_config.buy_url())

    def _start_trial(self):
        if lic.start_trial(self.app.settings):
            self.changed = True
            self.app.on_plus_changed()
            self._render(tr("Prueba activada: tienes 14 dias con las tres funciones "
                            "abiertas."), ok=True)

    def _activation(self, key: str, post=None) -> tuple[str, bool]:
        try:
            lic.activate(key, post)
        except lic.LicenseError as exc:
            return error_text(exc.code), False
        return tr("Clave activada. Gracias por apoyar AppCloner."), True

    def activate_now(self, key: str, post=None) -> bool:
        """Activa la clave y repinta. Sincrono: lo usan las claves firmadas y las pruebas."""
        message, ok = self._activation(key, post)
        self._activation_done(message, ok)
        return ok

    def _activation_done(self, message: str, ok: bool):
        self._busy = False
        if ok:
            self.changed = True
            self.app.on_plus_changed()
        if not self._alive():
            return
        if ok:
            self._render(message, ok)
            return
        # No cambio nada: se dice por que sin redibujar, y la clave pegada sigue
        # en la casilla para corregirla.
        self.msg.configure(text=message, text_color=theme.RED)
        self.activate_btn.configure(state="normal", text=tr("Activar"))

    def _activate(self):
        if self._busy:
            return
        key = self.key.get()
        if not lic.clean_key(key):
            self.msg.configure(text=error_text("empty"), text_color=theme.RED)
            return
        if not lic.activation_goes_online(key):
            self.activate_now(key)             # firmada: se comprueba aqui mismo
            return
        self._busy = True
        self.activate_btn.configure(state="disabled", text=tr("Comprobando…"))
        self.msg.configure(text="")

        def done(result, _error):
            # Un fallo inesperado del hilo no deja el boton en «Comprobando…».
            message, ok = result if result else (error_text("server"), False)
            self._activation_done(message, ok)
        self._in_background(lambda: self._activation(key), done)

    def _remove(self):
        if self._busy:
            return
        if not ask(self, tr("Quitar la licencia"),
                   tr("AppCloner Plus dejara de estar activo en este equipo. Podras "
                      "volver a activarlo con la misma clave."),
                   ok_text=tr("Quitar"), danger=True):
            return
        kind = lic.stored_kind()
        if kind != "polar":
            self.remove_now()                  # firmada o Gumroad: no hay red de por medio
            return
        self._busy = True
        self.remove_btn.configure(state="disabled", text=tr("Quitando…"))

        def done(freed, error):
            if error is not None:
                self._removal_failed(getattr(error, "code", "locked"))
            else:
                self._removal_done(kind, bool(freed))
        self._in_background(lic.remove, done)

    def remove_now(self, post=None):
        """Quita la licencia y repinta. Sincrono: lo usan las pruebas y las claves sin tienda."""
        kind = lic.stored_kind()
        try:
            freed = lic.remove(post)
        except lic.LicenseError as exc:
            self._removal_failed(exc.code)
            return
        self._removal_done(kind, freed)

    def _removal_failed(self, code: str):
        """La licencia sigue puesta: se dice por que y el boton vuelve a servir."""
        self._busy = False
        if self._alive():
            self.msg.configure(text=error_text(code), text_color=theme.RED)
            self.remove_btn.configure(state="normal",
                                      text=tr("Quitar la licencia de este equipo"))

    def _removal_done(self, kind: str, freed: bool):
        self._busy = False
        self.changed = True
        self.app.on_plus_changed()
        if self._alive():
            warn = kind == "polar" and not freed
            self._render(removed_text(kind, freed), ok=not warn,
                         color=theme.AMBER if warn else None)


# ------------------------------------------------------- copias automaticas ---
def skip_text(reason: str) -> str:
    return {autobackup.SKIP_OPEN: tr("estaba abierto"),
            autobackup.SKIP_EMPTY: tr("sin sesion que guardar"),
            autobackup.SKIP_GUEST: tr("clon invitado"),
            autobackup.SKIP_ENCRYPTED: tr("carpeta cifrada")}.get(reason, reason)


def _local_time(iso: str) -> str:
    """Fecha de la copia como el resto de la app (dd/mm/aaaa hh:mm, hora local)."""
    try:
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo:
            dt = dt.astimezone()
        return dt.strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError):
        return str(iso or "")[:16].replace("T", " ")


def _skipped_entry(s: dict) -> str:
    """«WhatsApp (estaba abierto; ultima copia: 01/12/2026 13:00)».

    De un clon abierto se dice cuando se copio por ultima vez: si esta abierto
    todos los dias a esa hora, «entra en la siguiente» no llega nunca, y esto es
    lo que lo deja ver.
    """
    why = skip_text(str(s.get("reason")))
    if s.get("reason") == autobackup.SKIP_OPEN and "last" in s:
        why += "; " + (tr("ultima copia: {when}").format(when=_local_time(str(s["last"])))
                       if s.get("last") else tr("aun sin ninguna copia"))
    return f"{s.get('name', '?')} ({why})"


def report_text(rep: dict | None) -> str:
    """Resumen legible de la ultima pasada de copias."""
    if not rep:
        return tr("Todavia no se ha hecho ninguna copia.")
    saved = rep.get("saved") or []
    mb = round(sum(float(s.get("mb") or 0) for s in saved), 1)
    lines = [tr("{when} · clones copiados: {n} · {mb} MB").format(
        when=_local_time(str(rep.get("finished") or "")), n=len(saved), mb=mb)]
    skipped = rep.get("skipped") or []
    if skipped:
        lines.append(tr("Sin copiar: {list}").format(list=", ".join(
            _skipped_entry(s) for s in skipped[:6]) + ("…" if len(skipped) > 6 else "")))
    errors = rep.get("errors") or []
    if errors:
        def why(err):
            return tr("falta espacio en disco") if err.get("error") == "disk" else str(err.get("error"))
        lines.append(tr("Con error: {list}").format(list=", ".join(
            f"{e.get('name') or '—'} ({why(e)})" for e in errors[:4])))
    if rep.get("cancelled"):
        lines.append(tr("La copia se cancelo antes de terminar."))
    return "\n".join(lines)


class AutoBackupDialog(_PlusModal):
    KEEP = ["3", "5", "7", "10", "14", "30"]

    def __init__(self, master, app):
        super().__init__(master, tr("Copias automaticas"), 560, 620)
        self.app = app
        self.s = app.settings
        # El pie, primero: es lo ultimo que se queda sin sitio.
        self._foot = ctk.CTkFrame(self, fg_color="transparent")
        self._foot.pack(side="bottom", fill="x", padx=28, pady=16)
        _ghost(self._foot, tr("Cancelar"), self._close).pack(side="right")
        _primary(self._foot, tr("Guardar"), self._save).pack(side="right", padx=(0, 10))
        _title(self, tr("Copias automaticas"))
        body = self._body = _body(self)

        ctk.CTkLabel(body, text=tr("AppCloner guarda la sesion de todos tus clones sin que "
                                   "tengas que acordarte. Cada copia se restaura con "
                                   "«Restaurar copia de un clon», como las manuales."),
                     font=theme.font(12), text_color=theme.MUTED, wraplength=460,
                     justify="left", anchor="w").pack(fill="x", padx=_IN, pady=(0, 10))

        self.enabled = _check(body, tr("Hacer copias automaticas"))
        self.enabled.pack(anchor="w", padx=_IN, pady=(2, 10))
        if self.s.get("autobackup_enabled"):
            self.enabled.select()

        _label(body, tr("Carpeta de las copias")).pack(anchor="w", padx=_IN)
        row = ctk.CTkFrame(body, fg_color="transparent")
        row.pack(fill="x", padx=_IN, pady=(4, 10))
        self.folder = _entry(row, str(autobackup.default_dir()))
        self.folder.pack(side="left", fill="x", expand=True)
        if self.s.get("autobackup_dir"):
            self.folder.insert(0, str(self.s.get("autobackup_dir")))
        self.folder.bind("<KeyRelease>", lambda _e: self._check_cloud())
        ctk.CTkButton(row, text=tr("Examinar"), width=96, height=38, fg_color=theme.INPUT,
                      hover_color=theme.CARD_HOVER, text_color=theme.TEXT, border_width=1,
                      border_color=theme.INPUT_BORDER, command=self._browse).pack(side="left", padx=(8, 0))
        # Una copia lleva las sesiones abiertas de cada cuenta. Si la carpeta la
        # sube un servicio a la nube, se dice; no se prohibe.
        self._folder_row = row
        self.cloud = ctk.CTkLabel(body, text="", font=theme.font(11), text_color=theme.AMBER,
                                  anchor="w", justify="left", wraplength=460)
        self._check_cloud()

        three = ctk.CTkFrame(body, fg_color="transparent")
        three.pack(fill="x", padx=_IN)
        c1 = ctk.CTkFrame(three, fg_color="transparent"); c1.pack(side="left", fill="x", expand=True, padx=(0, 6))
        c2 = ctk.CTkFrame(three, fg_color="transparent"); c2.pack(side="left", fill="x", expand=True, padx=6)
        c3 = ctk.CTkFrame(three, fg_color="transparent"); c3.pack(side="left", fill="x", expand=True, padx=(6, 0))
        self._when = {"DAILY": tr("Cada dia"), "WEEKLY": tr("Cada semana")}
        _label(c1, tr("Frecuencia")).pack(anchor="w")
        self.when = _menu(c1, list(self._when.values()),
                          self._when.get(str(self.s.get("autobackup_when")), self._when["DAILY"]))
        self.when.configure(width=120)
        self.when.pack(fill="x", pady=(4, 0))
        _label(c2, tr("Hora (24 h)")).pack(anchor="w")
        self.time = _entry(c2, "13:00")
        self.time.configure(width=110)
        self.time.insert(0, autobackup.clean_time(self.s.get("autobackup_time")))
        self.time.pack(fill="x", pady=(4, 0))
        _label(c3, tr("Copias por clon")).pack(anchor="w")
        keep = str(self.s.get("autobackup_keep") or 5)
        self.keep = _menu(c3, self.KEEP, keep if keep in self.KEEP else "5")
        self.keep.configure(width=110)
        self.keep.pack(fill="x", pady=(4, 0))

        ctk.CTkLabel(body, text=tr("Si el equipo estaba apagado a esa hora, la copia se hace "
                                   "al encenderlo. Un clon abierto a esa hora no se puede "
                                   "copiar: se intenta en la siguiente y, si lleva una semana "
                                   "sin copia, AppCloner te avisa. Los invitados y los "
                                   "cifrados con EFS no se copian."),
                     font=theme.font(11), text_color=theme.FAINT, wraplength=460,
                     justify="left", anchor="w").pack(fill="x", padx=_IN, pady=(10, 6))

        _section(body, tr("Ultima copia")).pack(anchor="w", padx=_IN, pady=(8, 2))
        self.report = ctk.CTkLabel(body, text=report_text(autobackup.last_report()),
                                   font=theme.font(12), text_color=theme.MUTED, anchor="w",
                                   justify="left", wraplength=460)
        self.report.pack(fill="x", padx=_IN)

        # Tres botones que en aleman no caben en una fila: dos y uno.
        tools = ctk.CTkFrame(body, fg_color="transparent")
        tools.pack(fill="x", padx=_IN, pady=(12, 4))
        tools2 = ctk.CTkFrame(body, fg_color="transparent")
        tools2.pack(fill="x", padx=_IN, pady=(4, 8))
        for parent, label, cmd in [(tools, tr("Copiar ahora"), self._run_now),
                                   (tools, tr("Abrir la carpeta"), self._open_folder),
                                   (tools2, tr("Restaurar una copia…"), self._restore)]:
            ctk.CTkButton(parent, text=label, height=34, font=theme.font(12), fg_color=theme.INPUT,
                          hover_color=theme.CARD_HOVER, text_color=theme.TEXT, border_width=1,
                          border_color=theme.STROKE, command=cmd).pack(side="left", padx=(0, 8))
        self.bind("<Escape>", lambda _e: self._close())

    def _browse(self):
        start = self.folder.get().strip() or str(autobackup.default_dir().parent)
        path = filedialog.askdirectory(parent=self, title=tr("Carpeta de las copias"),
                                       initialdir=start if os.path.isdir(start) else None)
        if path:
            self.folder.delete(0, "end")
            self.folder.insert(0, os.path.normpath(path))
            self._check_cloud()

    def _check_cloud(self) -> str:
        """Avisa si la carpeta elegida la sincroniza OneDrive, Dropbox… Devuelve el servicio."""
        folder = self.folder.get().strip() or str(autobackup.default_dir())
        service = autobackup.cloud_service(folder)
        self.cloud.configure(text=tr("{service} sube esta carpeta a la nube, y las copias llevan "
                                     "tus sesiones abiertas.").format(service=service)
                             if service else "")
        if service:          # solo ocupa sitio cuando hay algo que decir
            self.cloud.pack(fill="x", padx=_IN, pady=(0, 8), after=self._folder_row)
        else:
            self.cloud.pack_forget()
        return service

    def values(self) -> dict | None:
        """Lo que hay en el dialogo, validado. None si la hora no vale."""
        hhmm = self.time.get().strip()
        if autobackup.clean_time(hhmm) != hhmm:
            self.time.configure(border_color=theme.RED)
            return None
        self.time.configure(border_color=theme.INPUT_BORDER)
        when = next((k for k, v in self._when.items() if v == self.when.get()), "DAILY")
        return {"autobackup_enabled": bool(self.enabled.get()),
                "autobackup_dir": self.folder.get().strip(),
                "autobackup_when": when, "autobackup_time": hhmm,
                "autobackup_keep": int(self.keep.get())}

    def apply(self) -> bool:
        """Guarda los ajustes y pide que la tarea programada quede como dicen.

        La tarea la registra la ventana principal en segundo plano: `schtasks`
        puede tardar segundos, y si Windows no deja crearla el aviso sale alli,
        porque este dialogo puede estar ya cerrado.
        """
        vals = self.values()
        if vals is None:
            return False
        before = {k: self.s.get(k) for k in ("autobackup_enabled", "autobackup_when",
                                             "autobackup_time")}
        for k, v in vals.items():
            self.s.set(k, v)
        after = {k: self.s.get(k) for k in before}
        if vals["autobackup_enabled"] and (after != before or not self.s.get("autobackup_anchor")):
            # El ciclo semanal empieza el dia en que se fija, y no se mueve
            # aunque la tarea se vuelva a registrar en cada arranque.
            self.s.set("autobackup_anchor", date.today().isoformat())
        self.app.sync_autobackup(warn=True)
        return True

    def _save(self):
        if self.apply():
            self.app._toast(tr("Copias automaticas activadas") if self.s.get("autobackup_enabled")
                            else tr("Copias automaticas desactivadas"), theme.GREEN)
            self._close()

    def _run_now(self):
        if not self.apply():
            return

        def done(_rep):
            try:
                if self.winfo_exists():
                    self.report.configure(text=report_text(autobackup.last_report()))
            except Exception:
                pass
        self.app.run_autobackup(self, done=done)

    def _open_folder(self):
        folder = self.folder.get().strip() or str(autobackup.default_dir())
        try:
            os.makedirs(folder, exist_ok=True)
            os.startfile(folder)  # type: ignore[attr-defined]
        except OSError:
            pass

    def _restore(self):
        folder = self.folder.get().strip() or str(autobackup.default_dir())
        self._close()
        self.app.restore_backup(initialdir=folder if os.path.isdir(folder) else None)


# ----------------------------------------------------------- atajos globales ---
def action_label(action: str, manager) -> str:
    """Como se le nombra a la persona lo que hace un atajo."""
    if action == hotkeys.ACTION_SHOW:
        return tr("Mostrar AppCloner")
    if action == hotkeys.ACTION_TILE:
        return tr("Organizar las ventanas")
    kind, _, ident = action.partition(":")
    if kind == "clone":
        c = manager.store.get(ident)
        return (tr("Clon: {name}").format(name=c.name) if c
                else tr("Un clon que ya no existe"))
    if kind == "profile":
        p = manager.profiles.get(ident)
        return (tr("Perfil: {name}").format(name=p.name) if p
                else tr("Un perfil que ya no existe"))
    return action


def hotkey_error(code: str) -> str:
    return {"modifiers": tr("Marca al menos dos de Ctrl, Alt, Shift y Win: con una sola, "
                            "el atajo pisaria uno de uso diario."),
            "altgr": tr("Ctrl+Alt con una letra o un numero es AltGr para Windows: taparia "
                        "caracteres como @, € o { en todo el equipo. Marca tambien Shift o Win, "
                        "o elige una tecla F."),
            "duplicate": tr("Esa combinacion ya la usa otro atajo de la lista."),
            "key": tr("Elige una tecla."),
            }.get(code, tr("Esa combinacion no vale."))


class HotkeysDialog(_PlusModal):
    """La lista de atajos se lleva el sitio que sobre, y es lo primero que encoge.

    No va dentro de un centro desplazable como los otros dialogos: la lista ya se
    desplaza, y dos zonas desplazables una dentro de otra se pelean por la rueda.
    Se empaqueta la ultima para que, si falta alto, ceda ella y no el formulario.
    """

    def __init__(self, master, app, preset: str | None = None):
        super().__init__(master, tr("Atajos globales"), 580, 640)
        self.app = app
        self.s = app.settings
        foot = ctk.CTkFrame(self, fg_color="transparent")
        foot.pack(side="bottom", fill="x", padx=28, pady=16)
        _ghost(foot, tr("Cerrar"), self._close).pack(side="right")
        self._foot = foot

        form = ctk.CTkFrame(self, fg_color="transparent")
        form.pack(side="bottom", fill="x", padx=28)
        _section(form, tr("Nuevo atajo")).pack(anchor="w", pady=(14, 4))
        self._targets = self._target_map()
        names = list(self._targets) or [tr("(no hay clones)")]
        default = next((n for n, a in self._targets.items() if a == preset), names[0])
        self.target = _menu(form, names, default)
        self.target.pack(fill="x")

        row = ctk.CTkFrame(form, fg_color="transparent")
        row.pack(fill="x", pady=(10, 0))
        self._mods = {}
        for name, _flag in hotkeys.MODIFIERS:
            chk = _check(row, name)
            chk.configure(width=76)
            chk.pack(side="left", padx=(0, 10))
            self._mods[name] = chk
        ctk.CTkLabel(row, text="+", font=theme.font(14, "bold"),
                     text_color=theme.FAINT).pack(side="left", padx=(0, 10))
        self.key = _menu(row, list(hotkeys.KEYS), "1")
        self.key.configure(width=90)
        self.key.pack(side="left")
        self._suggest()

        # El boton va en su fila: junto a las casillas no cabia y quedaba fuera de
        # la ventana, que es un dialogo de atajos sin forma de anadir un atajo.
        add = ctk.CTkFrame(form, fg_color="transparent")
        add.pack(fill="x", pady=(12, 0))
        ctk.CTkButton(add, text=tr("Anadir atajo"), width=150, height=36, fg_color=theme.ACCENT,
                      hover_color=theme.ACCENT_HOVER, text_color=theme.ON_ACCENT,
                      font=theme.font(12, "bold"), command=self._add).pack(side="left")
        self.msg = ctk.CTkLabel(add, text="", font=theme.font(12), text_color=theme.RED,
                                anchor="w", justify="left", wraplength=350)
        self.msg.pack(side="left", fill="x", expand=True, padx=(12, 0))
        ctk.CTkLabel(form, text=tr("Un atajo global deja de llegar a los demas programas: "
                                   "elige combinaciones que no uses dentro de ellos."),
                     font=theme.font(11), text_color=theme.FAINT, wraplength=520,
                     justify="left", anchor="w").pack(fill="x", pady=(4, 0))

        _title(self, tr("Atajos globales"))
        ctk.CTkLabel(self, text=tr("Funcionan desde cualquier programa mientras AppCloner "
                                   "esta abierto (puede estar minimizado en la bandeja). Si "
                                   "el clon esta abierto lo traen al frente; si no, lo abren."),
                     font=theme.font(12), text_color=theme.MUTED, wraplength=520,
                     justify="left", anchor="w").pack(fill="x", padx=28, pady=(0, 10))
        self.list = ctk.CTkScrollableFrame(self, fg_color=theme.CARD, corner_radius=10,
                                           border_width=1, border_color=theme.STROKE, height=120)
        self.list.pack(fill="both", expand=True, padx=28)

        self._failed: list[str] = list(getattr(app, "hotkeys_failed", []))
        self._render()
        self.bind("<Escape>", lambda _e: self._close())

    def _target_map(self) -> dict[str, str]:
        """Texto del desplegable -> accion. Los nombres repetidos se distinguen."""
        out: dict[str, str] = {}

        def put(label, action):
            name, n = label, 2
            while name in out:
                name = f"{label} ({n})"
                n += 1
            out[name] = action
        m = self.app.manager
        for c in sorted(m.clones, key=lambda c: c.position):
            if not c.archived:
                put(tr("Clon: {name}").format(name=c.name), "clone:" + c.id)
        for p in m.profiles.profiles:
            put(tr("Perfil: {name}").format(name=p.name), "profile:" + p.id)
        put(tr("Organizar las ventanas"), hotkeys.ACTION_TILE)
        put(tr("Mostrar AppCloner"), hotkeys.ACTION_SHOW)
        return out

    def bindings(self) -> list[dict]:
        return hotkeys.clean(self.s.get("hotkeys"))

    def _suggest(self):
        mods, vk = hotkeys.parse(hotkeys.suggest(self.bindings()))
        for name, flag in hotkeys.MODIFIERS:
            (self._mods[name].select if mods & flag else self._mods[name].deselect)()
        self.key.set(next(k for k, code in hotkeys.KEYS.items() if code == vk))

    def combo(self) -> str:
        parts = [name for name, _f in hotkeys.MODIFIERS if self._mods[name].get()]
        return "+".join(parts + [self.key.get()])

    def _render(self):
        for w in self.list.winfo_children():
            w.destroy()
        items = self.bindings()
        if not items:
            ctk.CTkLabel(self.list, text=tr("Aun no hay atajos."), font=theme.font(12),
                         text_color=theme.MUTED).pack(pady=20)
            return
        for b in items:
            r = ctk.CTkFrame(self.list, fg_color="transparent")
            r.pack(fill="x", padx=6, pady=3)
            ctk.CTkLabel(r, text=f" {b['combo']} ", font=theme.font(12, "bold"),
                         text_color=theme.ACCENT, fg_color=theme.ACCENT_SOFT, corner_radius=6,
                         height=24).pack(side="left")
            text = action_label(b["action"], self.app.manager)
            color = theme.TEXT
            if b["combo"] in self._failed:
                text += "  ·  " + tr("en uso por otro programa")
                color = theme.AMBER
            ctk.CTkLabel(r, text=text, font=theme.font(12), text_color=color,
                         anchor="w").pack(side="left", padx=(10, 0), fill="x", expand=True)
            ctk.CTkButton(r, text=tr("Quitar"), width=70, height=28, fg_color=theme.INPUT,
                          hover_color=theme.RED_SOFT, text_color=theme.RED, border_width=1,
                          border_color=theme.STROKE, font=theme.font(11),
                          command=lambda a=b["action"]: self._remove(a)).pack(side="right")

    def _commit(self, bindings):
        self.s.set("hotkeys", bindings)
        self._failed = list(self.app.apply_hotkeys())
        self._render()

    def _add(self):
        action = self._targets.get(self.target.get())
        if not action:
            return
        try:
            new = hotkeys.with_binding(self.bindings(), self.combo(), action)
        except ValueError as exc:
            self.msg.configure(text=hotkey_error(str(exc)), text_color=theme.RED)
            return
        self._commit(new)
        combo = hotkeys.normalize(self.combo())
        if combo in self._failed:
            self.msg.configure(text=tr("{combo} ya lo usa otro programa: Windows no deja "
                                       "registrarlo. Prueba con otra combinacion.").format(combo=combo),
                               text_color=theme.AMBER)
        else:
            self.msg.configure(text=tr("{combo} listo.").format(combo=combo),
                               text_color=theme.GREEN)
        self._suggest()

    def _remove(self, action: str):
        self._commit(hotkeys.without_action(self.bindings(), action))
        self.msg.configure(text="")


# -------------------------------------------------------- organizar ventanas ---
class LayoutDialog(_PlusModal):
    def __init__(self, master, app):
        super().__init__(master, tr("Organizar ventanas"), 500, 520)
        self.app = app
        self.s = app.settings
        self._foot = ctk.CTkFrame(self, fg_color="transparent")
        self._foot.pack(side="bottom", fill="x", padx=28, pady=16)
        _ghost(self._foot, tr("Cerrar"), self._save_and_close).pack(side="right")
        _primary(self._foot, tr("Organizar ahora"), self._go, width=170).pack(side="right", padx=(0, 10))
        _title(self, tr("Organizar ventanas"))
        body = self._body = _body(self)

        ctk.CTkLabel(body, text=tr("Reparte las ventanas de los clones abiertos para verlas "
                                   "todas a la vez, sin taparse."),
                     font=theme.font(12), text_color=theme.MUTED, wraplength=400,
                     justify="left", anchor="w").pack(fill="x", padx=_IN, pady=(0, 12))

        self._modes = {"grid": tr("Cuadricula"), "columns": tr("Columnas"), "rows": tr("Filas")}
        _label(body, tr("Disposicion")).pack(anchor="w", padx=_IN)
        self.mode = ctk.CTkSegmentedButton(
            body, values=list(self._modes.values()), fg_color=theme.INPUT,
            selected_color=theme.ACCENT, selected_hover_color=theme.ACCENT_HOVER,
            unselected_color=theme.INPUT, unselected_hover_color=theme.CARD_HOVER,
            text_color=theme.TEXT)
        self.mode.set(self._modes.get(str(self.s.get("layout_mode")), self._modes["grid"]))
        self.mode.pack(fill="x", padx=_IN, pady=(4, 12))

        mons = winextra.monitors()
        self._mon_values = [tr("Monitor {n}").format(n=m["index"] + 1)
                            + ("  ·  " + tr("principal") if m.get("primary") else "")
                            for m in mons] or [tr("Monitor {n}").format(n=1)]
        _label(body, tr("Monitor")).pack(anchor="w", padx=_IN)
        try:
            current = int(self.s.get("layout_monitor") or 0)
        except (TypeError, ValueError):
            current = 0
        if not 0 <= current < len(self._mon_values):
            current = 0
        self.monitor = _menu(body, self._mon_values, self._mon_values[current])
        self.monitor.pack(fill="x", padx=_IN, pady=(4, 12))

        self.profiles = _check(body, tr("Organizar tambien al abrir un perfil de arranque"))
        self.profiles.pack(anchor="w", padx=_IN, pady=(2, 4))
        if self.s.get("layout_profiles"):
            self.profiles.select()

        n = app.manager.running_count()
        ctk.CTkLabel(body, text=(tr("Ahora mismo hay 1 clon abierto.") if n == 1 else
                                 tr("Ahora mismo hay {n} clones abiertos.").format(n=n)),
                     font=theme.font(12), text_color=theme.MUTED, anchor="w").pack(
                         fill="x", padx=_IN, pady=(10, 0))
        ctk.CTkLabel(body, text=tr("Puedes darle un atajo global a esta accion desde "
                                   "«Atajos globales»."),
                     font=theme.font(11), text_color=theme.FAINT, anchor="w", wraplength=400,
                     justify="left").pack(fill="x", padx=_IN, pady=(4, 8))
        self.bind("<Escape>", lambda _e: self._save_and_close())

    def values(self) -> dict:
        mode = next((k for k, v in self._modes.items() if v == self.mode.get()), "grid")
        mon = self._mon_values.index(self.monitor.get()) if self.monitor.get() in self._mon_values else 0
        return {"layout_mode": mode, "layout_monitor": mon,
                "layout_profiles": bool(self.profiles.get())}

    def apply(self):
        for k, v in self.values().items():
            self.s.set(k, v)

    def _save_and_close(self):
        self.apply()
        self._close()

    def _go(self):
        self.apply()
        self._close()
        self.app.tile_now()
