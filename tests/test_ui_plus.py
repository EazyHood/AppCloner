"""Pruebas de los dialogos de AppCloner Plus, sin mostrar ninguna ventana.

Mismo metodo que `test_ui_duplicate.py`: una raiz de Tk retirada antes de
cualquier `update`, de modo que los widgets se construyen de verdad y nada llega
a la pantalla. Lo que se comprueba es el recorrido de quien paga —empezar la
prueba, pegar la clave, verla aceptada o rechazada con un motivo que se entiende—
y que cada dialogo guarda exactamente lo que ensena.
"""
import os
from datetime import date

import pytest

from appcloner.core import autobackup, ed25519, hotkeys, i18n
from appcloner.core import license as lic
from appcloner.core import plus_config as cfg
from appcloner.core.manager import Manager
from appcloner.core.profiles import LaunchProfile

ctk = pytest.importorskip("customtkinter")
tk = pytest.importorskip("tkinter")

SEED = bytes(range(32))
PUB = ed25519.public_key(SEED).hex()


@pytest.fixture(scope="module")
def root():
    try:
        r = ctk.CTk()
    except tk.TclError:                       # sin escritorio disponible
        pytest.skip("sin display")
    r.withdraw()
    yield r
    try:
        r.destroy()
    except tk.TclError:
        pass


class FakeSettings:
    def __init__(self, **data):
        self.data = dict(data)

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value):
        self.data[key] = value


class FakeApp:
    """Lo que los dialogos de Plus le piden a la ventana principal."""

    def __init__(self, manager, **settings):
        self.manager = manager
        self.settings = FakeSettings(**settings)
        self.calls = []
        self.hotkeys_failed = []
        self.refuse = set()               # combinaciones que «ya usa otro programa»

    def plus_active(self):
        return lic.active(self.settings)

    def on_plus_changed(self):
        self.calls.append("changed")

    def open_donate(self):
        self.calls.append("donate")

    def _open_url(self, url):
        self.calls.append(("url", url))

    def _toast(self, text, color=None):
        self.calls.append(("toast", text))

    def apply_hotkeys(self):
        self.calls.append("hotkeys")
        self.hotkeys_failed = [b["combo"] for b in hotkeys.clean(self.settings.get("hotkeys"))
                               if b["combo"] in self.refuse]
        return list(self.hotkeys_failed)

    def tile_now(self, ids=None):
        self.calls.append("tile")

    def run_autobackup(self, parent=None, done=None):
        self.calls.append("backup")

    def restore_backup(self, initialdir=None):
        self.calls.append(("restore", initialdir))


@pytest.fixture()
def fresh(monkeypatch):
    """Sin licencia guardada y con la clave publica de prueba."""
    def wipe():
        f = lic._file()
        for cand in (f, f.with_suffix(f.suffix + ".bak")):
            try:
                cand.unlink()
            except OSError:
                pass
        lic._forget_cache()
    wipe()
    monkeypatch.setattr(lic, "PUBLIC_KEYS", (PUB,))
    yield
    wipe()


def build(cls, root, *args):
    dlg = cls(root, *args)
    dlg.withdraw()
    root.update_idletasks()
    return dlg


def texts(widget) -> str:
    """Todo el texto visible bajo un widget, para afirmar sobre lo que se LEE."""
    out = []
    try:
        out.append(str(widget.cget("text")))
    except Exception:
        pass
    for ch in widget.winfo_children():
        out.append(texts(ch))
    return "\n".join(t for t in out if t)


# ------------------------------------------------------------------ licencia ---
def test_free_state_offers_trial_and_purchase_and_promises_free_stays_free(root, fresh):
    from appcloner.ui.plus import PlusDialog

    app = FakeApp(Manager())
    dlg = build(PlusDialog, root, app, "hotkeys")
    seen = texts(dlg)
    assert "Todo lo que ya era gratis lo sigue siendo" in seen
    for title in ("Copias automaticas", "Atajos globales", "Organizar ventanas"):
        assert title in seen
    assert hasattr(dlg, "trial_btn") and hasattr(dlg, "buy_btn") and hasattr(dlg, "key")

    dlg._buy()
    assert app.calls[-1] == ("url", cfg.buy_url())

    dlg._start_trial()
    assert lic.status(app.settings).state == "trial"
    assert "changed" in app.calls and dlg.changed
    seen = texts(dlg)
    assert "Tiempo restante: 14 dias" in seen
    assert "Probar 14 dias gratis" not in seen        # la prueba no se ofrece dos veces


def test_pasting_a_signed_key_activates_offline_and_shows_who_it_belongs_to(root, fresh):
    from appcloner.ui.plus import PlusDialog

    app = FakeApp(Manager())
    dlg = build(PlusDialog, root, app)
    token = lic.build_token(SEED, "Ana Ruiz", "P-0007")
    # Como llega por correo: partida en dos lineas y con espacios.
    dlg.key.insert(0, "  " + token[:70] + "\n " + token[70:])
    dlg._activate()
    assert lic.status(app.settings).state == "licensed"
    seen = texts(dlg)
    assert "Plus activo" in seen and "Ana Ruiz" in seen and "P-0007" in seen
    assert "changed" in app.calls
    assert hasattr(dlg, "remove_btn")

    dlg.remove_now()
    assert lic.current() is None
    assert "Licencia quitada de este equipo." in texts(dlg)
    assert "Ver precio y comprar" in texts(dlg)        # vuelve a la oferta


@pytest.mark.parametrize("pasted,expected", [
    ("", "Pega la clave en la casilla."),
    ("ACP1.estonoes.unaclave", "La clave no es valida."),
    ("ACP1.solo-dos", "Eso no parece una clave de AppCloner Plus."),
    ("APPCLONER-1C285B2D-6CE6", "Esta version solo admite claves firmadas"),
])
def test_a_rejected_key_says_why_and_changes_nothing(root, fresh, pasted, expected):
    from appcloner.ui.plus import PlusDialog

    app = FakeApp(Manager())
    dlg = build(PlusDialog, root, app)
    dlg.key.insert(0, pasted)
    if pasted.startswith("APPCLONER"):
        dlg.activate_now(pasted)             # la via de la tienda, sin hilo
    else:
        dlg._activate()
    assert expected in texts(dlg)
    assert lic.current() is None and "changed" not in app.calls


def test_store_key_flow_with_a_fake_store(root, fresh, monkeypatch):
    from appcloner.ui.plus import PlusDialog

    monkeypatch.setattr(cfg, "PROVIDER", "polar")
    monkeypatch.setattr(cfg, "POLAR_ORGANIZATION_ID", "11111111-1111-4111-8111-111111111111")
    monkeypatch.setattr(cfg, "POLAR_BENEFIT_ID", "")
    key = "APPCLONER-1C285B2D-6CE6-4BC7-B8BE-ADB6A7E304DA"
    sent = []

    def store(url, payload, form=False):
        sent.append(url.rsplit("/", 1)[-1])
        if url.endswith("/activate"):
            return 200, {"id": "ac-1", "license_key": {"id": "lk-1", "display_key": "****-E304DA"}}
        return 204, None

    app = FakeApp(Manager())
    dlg = build(PlusDialog, root, app)
    assert dlg.activate_now(key, store) is True
    assert lic.current().kind == "polar" and "****-E304DA" in texts(dlg)

    # Sin red al quitarla: se quita igual y se explica que hacer.
    def offline(url, payload, form=False):
        from appcloner.core import license_online as online
        raise online.OnlineError("network", "sin red")
    dlg.remove_now(offline)
    assert lic.current() is None
    assert "libera este equipo desde tu pagina de compra" in texts(dlg)

    # Y los motivos de rechazo de la tienda llegan traducidos a algo accionable.
    def gone(url, payload, form=False):
        return 404, {"error": "ResourceNotFound", "detail": "Not found"}
    assert dlg.activate_now(key, gone) is False
    assert "La tienda no reconoce esa clave" in texts(dlg)
    assert sent == ["activate"]


def test_expired_trial_state_is_calm_and_still_sells(root, fresh):
    from appcloner.ui.plus import PlusDialog

    app = FakeApp(Manager(), plus_trial_started="2020-01-01")
    dlg = build(PlusDialog, root, app)
    seen = texts(dlg)
    assert "La prueba termino." in seen and "siguen guardados" in seen
    assert hasattr(dlg, "buy_btn") and not hasattr(dlg, "trial_btn")


# ------------------------------------------------------- copias automaticas ---
def test_autobackup_dialog_saves_what_it_shows(root, fresh, tmp_path, monkeypatch):
    from appcloner.ui import plus

    synced = []
    monkeypatch.setattr(autobackup, "sync_schedule",
                        lambda s, active: synced.append((bool(s.get("autobackup_enabled")), active)) or True)
    alerts = []
    monkeypatch.setattr(plus, "alert", lambda *a: alerts.append(a[1:]))
    app = FakeApp(Manager(), plus_trial_started=lic._today().isoformat(),
                  autobackup_keep=7, autobackup_time="07:30", autobackup_when="WEEKLY")
    dlg = build(plus.AutoBackupDialog, root, app)
    assert dlg.keep.get() == "7" and dlg.time.get() == "07:30"
    assert dlg.when.get() == "Cada semana"

    dlg.enabled.select()
    dlg.folder.insert(0, str(tmp_path / "mis copias"))
    dlg.time.delete(0, "end")
    dlg.time.insert(0, "25:99")
    assert dlg.values() is None and dlg.apply() is False        # hora imposible: no se guarda nada
    assert app.settings.get("autobackup_enabled") is None and synced == []

    dlg.time.delete(0, "end")
    dlg.time.insert(0, "21:15")
    dlg.keep.set("10")
    dlg._save()
    assert app.settings.get("autobackup_enabled") is True
    assert app.settings.get("autobackup_dir") == str(tmp_path / "mis copias")
    assert app.settings.get("autobackup_time") == "21:15"
    assert app.settings.get("autobackup_keep") == 10
    assert app.settings.get("autobackup_when") == "WEEKLY"
    assert synced == [(True, True)] and alerts == []
    assert ("toast", "Copias automaticas activadas") in app.calls
    # El ciclo semanal empieza el dia en que se fija el horario.
    assert app.settings.get("autobackup_anchor") == date.today().isoformat()


def test_autobackup_dialog_warns_when_the_folder_goes_to_the_cloud(root, fresh, tmp_path,
                                                                   monkeypatch):
    from appcloner.ui import plus

    monkeypatch.setenv("OneDrive", str(tmp_path / "OneDrive"))
    app = FakeApp(Manager(), plus_trial_started=lic._today().isoformat())
    dlg = build(plus.AutoBackupDialog, root, app)
    assert dlg._check_cloud() == "" and dlg.cloud.cget("text") == ""   # por defecto, local
    dlg.folder.insert(0, str(tmp_path / "OneDrive" / "Documents" / "copias"))
    assert dlg._check_cloud() == "OneDrive"
    assert "OneDrive" in dlg.cloud.cget("text") and "sesiones" in dlg.cloud.cget("text")


def test_autobackup_dialog_says_when_windows_refused_the_task(root, fresh, monkeypatch):
    from appcloner.ui import plus

    monkeypatch.setattr(autobackup, "sync_schedule", lambda s, active: False)
    alerts = []
    monkeypatch.setattr(plus, "alert", lambda *a: alerts.append(a[1:]))
    app = FakeApp(Manager(), plus_trial_started=lic._today().isoformat())
    dlg = build(plus.AutoBackupDialog, root, app)
    dlg.enabled.select()
    assert dlg.apply() is True and len(alerts) == 1             # se guarda, y se avisa
    # Desactivada, que no haya tarea es lo esperado: no hay nada que avisar.
    dlg.enabled.deselect()
    assert dlg.apply() is True and len(alerts) == 1


def test_autobackup_dialog_tools(root, fresh, tmp_path, monkeypatch):
    from appcloner.ui import plus

    monkeypatch.setattr(autobackup, "sync_schedule", lambda s, active: True)
    opened = []
    monkeypatch.setattr(os, "startfile", lambda p: opened.append(p), raising=False)
    app = FakeApp(Manager(), plus_trial_started=lic._today().isoformat(),
                  autobackup_dir=str(tmp_path / "copias"))
    dlg = build(plus.AutoBackupDialog, root, app)
    dlg._run_now()
    assert "backup" in app.calls
    dlg._open_folder()
    assert opened == [str(tmp_path / "copias")] and (tmp_path / "copias").is_dir()
    dlg._restore()
    assert app.calls[-1] == ("restore", str(tmp_path / "copias"))


def test_report_text_reads_like_a_sentence():
    from appcloner.ui.plus import report_text

    assert "ninguna copia" in report_text(None)
    text = report_text({
        "finished": "2026-12-02T13:04:11",      # sin zona: la prueba no depende del reloj del equipo
        "saved": [{"name": "A", "mb": 12.5}, {"name": "B", "mb": 0.5}],
        "skipped": [{"name": "Chrome 2", "reason": "open"}, {"name": "Invitado", "reason": "guest"}],
        "errors": [{"name": "Discord", "error": "disk"}], "cancelled": True})
    assert "02/12/2026 13:04 · clones copiados: 2 · 13.0 MB" in text
    # Una fecha ilegible no rompe el resumen.
    assert "clones copiados: 0" in report_text({"finished": "ayer", "saved": []})
    assert "Chrome 2 (estaba abierto)" in text and "Invitado (clon invitado)" in text
    assert "Discord (falta espacio en disco)" in text
    assert "se cancelo" in text


# ----------------------------------------------------------- atajos globales ---
def _manager_with_two_clones(notepad):
    m = Manager()
    a = m.create("Atajos uno", notepad)
    b = m.create("Atajos dos", notepad)
    p = m.profiles.add(LaunchProfile.new("Trabajo atajos", [a.id, b.id]))
    return m, a, b, p


def set_combo(dlg, mods, key):
    for name, chk in dlg._mods.items():
        (chk.select if name in mods else chk.deselect)()
    dlg.key.set(key)


def test_hotkeys_dialog_adds_validates_and_removes(root, fresh, notepad):
    from appcloner.ui.plus import HotkeysDialog

    m, a, b, p = _manager_with_two_clones(notepad)
    app = FakeApp(m, plus_trial_started=lic._today().isoformat())
    dlg = build(HotkeysDialog, root, app, "clone:" + b.id)
    assert dlg._targets[dlg.target.get()] == "clone:" + b.id    # viene del menu del clon
    assert dlg.combo() == "Ctrl+Alt+Shift+1"                     # primera libre, ya puesta

    dlg._add()
    assert app.settings.get("hotkeys") == [{"combo": "Ctrl+Alt+Shift+1", "action": "clone:" + b.id}]
    assert app.calls[-1] == "hotkeys"                            # se registran al momento
    assert dlg.combo() == "Ctrl+Alt+Shift+2"                     # y sugiere la siguiente
    assert "Atajos dos" in texts(dlg.list)

    # Una sola tecla modificadora: se explica y no se guarda.
    dlg.target.set(next(n for n, act in dlg._targets.items() if act == "clone:" + a.id))
    set_combo(dlg, {"Ctrl"}, "C")
    dlg._add()
    assert "al menos dos" in dlg.msg.cget("text")
    assert len(app.settings.get("hotkeys")) == 1
    # Ctrl+Alt a secas con un numero es AltGr: se explica y no se guarda.
    set_combo(dlg, {"Ctrl", "Alt"}, "2")
    dlg._add()
    assert "AltGr" in dlg.msg.cget("text")
    assert len(app.settings.get("hotkeys")) == 1
    # La combinacion de otro atajo no se roba.
    set_combo(dlg, {"Ctrl", "Alt", "Shift"}, "1")
    dlg._add()
    assert "ya la usa otro atajo" in dlg.msg.cget("text")
    assert len(app.settings.get("hotkeys")) == 1

    # Perfil y accion de organizar tambien admiten atajo.
    dlg.target.set(next(n for n, act in dlg._targets.items() if act == "profile:" + p.id))
    set_combo(dlg, {"Ctrl", "Shift"}, "F9")
    dlg._add()
    dlg.target.set(next(n for n, act in dlg._targets.items() if act == hotkeys.ACTION_TILE))
    set_combo(dlg, {"Alt", "Win"}, "T")
    dlg._add()
    saved = {x["action"]: x["combo"] for x in app.settings.get("hotkeys")}
    assert saved == {"clone:" + b.id: "Ctrl+Alt+Shift+1", "profile:" + p.id: "Ctrl+Shift+F9",
                     "tile": "Alt+Win+T"}

    dlg._remove("clone:" + b.id)
    assert "clone:" + b.id not in {x["action"] for x in app.settings.get("hotkeys")}
    for c in (a, b):
        m.delete(c, to_trash=False)
    m.profiles.remove(p.id)


def test_hotkeys_dialog_says_when_another_program_owns_the_combo(root, fresh, notepad):
    from appcloner.ui.plus import HotkeysDialog

    m, a, b, p = _manager_with_two_clones(notepad)
    app = FakeApp(m, plus_trial_started=lic._today().isoformat())
    app.refuse = {"Ctrl+Alt+Shift+1"}
    dlg = build(HotkeysDialog, root, app, "clone:" + a.id)
    dlg._add()
    assert "ya lo usa otro programa" in dlg.msg.cget("text")
    assert "en uso por otro programa" in texts(dlg.list)
    for c in (a, b):
        m.delete(c, to_trash=False)
    m.profiles.remove(p.id)


def test_hotkey_targets_with_the_same_name_stay_distinguishable(root, fresh, notepad):
    from appcloner.ui.plus import HotkeysDialog, action_label

    m = Manager()
    twins = [m.create("Gemelo", notepad), m.create("Gemelo", notepad)]
    app = FakeApp(m, plus_trial_started=lic._today().isoformat())
    dlg = build(HotkeysDialog, root, app)
    actions = set(dlg._targets.values())
    assert {"clone:" + c.id for c in twins} <= actions           # ninguno tapa al otro
    assert action_label("clone:no-existe", m) == "Un clon que ya no existe"
    assert action_label("profile:no-existe", m) == "Un perfil que ya no existe"
    assert action_label(hotkeys.ACTION_SHOW, m) == "Mostrar AppCloner"
    for c in twins:
        m.delete(c, to_trash=False)


# -------------------------------------------------------- organizar ventanas ---
def test_layout_dialog_saves_and_tiles(root, fresh):
    from appcloner.ui.plus import LayoutDialog

    app = FakeApp(Manager(), plus_trial_started=lic._today().isoformat(), layout_mode="rows")
    dlg = build(LayoutDialog, root, app)
    assert dlg.values()["layout_mode"] == "rows"
    dlg.mode.set("Columnas")
    dlg.profiles.select()
    dlg._go()
    assert app.settings.get("layout_mode") == "columns"
    assert app.settings.get("layout_profiles") is True
    assert app.settings.get("layout_monitor") == 0
    assert app.calls[-1] == "tile"


def test_layout_dialog_survives_a_saved_monitor_that_is_gone(root, fresh):
    from appcloner.ui.plus import LayoutDialog

    app = FakeApp(Manager(), plus_trial_started=lic._today().isoformat(),
                  layout_monitor=7, layout_mode="lo-que-sea")
    dlg = build(LayoutDialog, root, app)
    assert dlg.values() == {"layout_mode": "grid", "layout_monitor": 0, "layout_profiles": False}


# ------------------------------------------------------------- seis idiomas ---
@pytest.mark.parametrize("code", ["es", "en", "zh", "pt", "fr", "de"])
def test_every_plus_dialog_builds_in_every_language(root, fresh, code, notepad):
    from appcloner.ui import plus

    i18n.set_language(code)
    try:
        m = Manager()
        app = FakeApp(m, plus_trial_started=lic._today().isoformat())
        for state_settings in ({}, {"plus_trial_started": "2020-01-01"},
                               {"plus_trial_started": lic._today().isoformat()}):
            app.settings = FakeSettings(**state_settings)
            build(plus.PlusDialog, root, app)
        lic.activate(lic.build_token(SEED, "Ana", "P-1"))
        assert build(plus.PlusDialog, root, app).remove_btn
        build(plus.AutoBackupDialog, root, app)
        build(plus.HotkeysDialog, root, app)
        build(plus.LayoutDialog, root, app)
        for code_ in ("empty", "format", "signature", "product", "network", "not_found",
                      "refused", "unavailable", "server", "otro"):
            assert plus.error_text(code_)
        assert plus.report_text({"finished": "2026-12-02T13:04", "saved": [], "skipped": [
            {"name": "x", "reason": r} for r in ("open", "empty", "guest", "encrypted")]})
    finally:
        i18n.set_language("es")
