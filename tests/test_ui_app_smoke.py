"""La ventana principal de verdad, con AppCloner Plus cableado, sin mostrarla.

Las pruebas de dialogos usan una app de mentira; aqui se construye `App` entera
—barra lateral, menus, servicio de atajos— porque la interfaz se traga las
excepciones de los callbacks y un nombre mal escrito en `_build_sidebar` solo
sale al abrir el programa. Va en un proceso aparte: Tk admite una raiz por
proceso y la tanda ya tiene la suya.

La ventana se retira antes de cualquier `update`, asi que no llega a pintarse.
Los atajos que se registran son combinaciones que nadie usa (Ctrl+Alt+Shift+F21
y F22) y duran lo que dura la prueba.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

SCRIPT = r'''
import json, os, sys
import tkinter as tk
from pathlib import Path

data = Path(os.environ["APPCLONER_DATA"])
data.mkdir(parents=True, exist_ok=True)
(data / "settings.json").write_text(json.dumps(
    {"first_run_done": True, "check_updates": False, "auto_update": False}), encoding="utf-8")

from appcloner.core import ed25519, i18n, paths
from appcloner.core import license as lic
from appcloner.core.profiles import LaunchProfile
from appcloner.ui import app as appmod

assert paths.data_dir() == data, paths.data_dir()
try:
    app = appmod.App()
except tk.TclError:
    print("SIN-DISPLAY")
    raise SystemExit(0)
app.withdraw()
app.update_idletasks()
tk.Menu.tk_popup = lambda self, *a, **k: None          # construir menus sin desplegarlos
toasts = []
app._toast = lambda text, color=None: toasts.append(text)

# --- sin Plus: el boton lo dice, no hay atajos y las acciones no hacen nada ---
assert app._plus_label() == "AppCloner Plus", app._plus_label()
assert app.plus_btn.cget("text").strip() == "AppCloner Plus"
assert app.plus_status().state == "free" and not app.plus_active()
app.settings.set("hotkeys", [{"combo": "Ctrl+Alt+Shift+F22", "action": "clone:no-existe"},
                             {"combo": "Ctrl+Alt+Shift+F21", "action": "tile"}])
assert app.apply_hotkeys() == [] and not app.hotkeys.running
app.tile_now()
app.on_hotkey({"combo": "x", "action": "tile"})
app.run_autobackup()
assert toasts == [], toasts

# --- prueba de 14 dias: el boton cambia y los atajos se registran de verdad ---
lic.start_trial(app.settings)
app.on_plus_changed()
assert "14" in app.plus_btn.cget("text"), app.plus_btn.cget("text")
assert app.plus_active() and app.hotkeys.running
assert len(app.hotkeys.ids()) + len(app.hotkeys_failed) == 2

# --- la tarea de las copias se registra en un hilo; si Windows la rechaza, se avisa ---
import time
from datetime import date, timedelta
from appcloner.core import autobackup
from appcloner.core.i18n import tr
from appcloner.ui.plus import days_text

def wait(cond, seconds=10.0):
    deadline = time.monotonic() + seconds
    while not cond() and time.monotonic() < deadline:
        app.update()
        time.sleep(0.02)
    return cond()

alerts, asked = [], []
appmod.alert = lambda *a, **k: alerts.append(a[1:])
autobackup.sync_schedule = lambda s, active: asked.append(active) or False
app.settings.set("autobackup_enabled", True)
app.sync_autobackup(warn=True)
assert wait(lambda: alerts), "sin aviso de la tarea rechazada"
assert asked == [True] and alerts[0][1] == tr(
    "No se pudo crear la tarea programada de Windows. La copia manual («Copiar ahora») "
    "sigue funcionando."), alerts
# Desactivada, que no haya tarea es lo esperado: nada que avisar.
app.settings.set("autobackup_enabled", False)
app.sync_autobackup(warn=True).join(10)
wait(lambda: False, seconds=0.6)                 # deja que el resultado llegue a la interfaz
assert len(asked) == 2 and len(alerts) == 1, alerts

# --- el boton de Plus cuenta los dias solo, con la app abierta de un dia para otro ---
app.settings.set("plus_trial_started", (date.today() - timedelta(days=13)).isoformat())
app._poll()
assert app.plus_btn.cget("text").strip().endswith(days_text(1)), app.plus_btn.cget("text")
app.settings.set("plus_trial_started", date.today().isoformat())
app._poll()
assert "14" in app.plus_btn.cget("text"), app.plus_btn.cget("text")

# Atajos cuyo destino ya no existe, y organizar sin ventanas: avisan, no revientan.
app.on_hotkey({"combo": "x", "action": "clone:no-existe"})
app.on_hotkey({"combo": "x", "action": "profile:no-existe"})
app.on_hotkey({"combo": "x", "action": "tile"})
app.on_hotkey({"combo": "x", "action": "algo-raro"})
assert len(toasts) == 3, toasts

# --- un clon, sus menus, un perfil que se organiza al abrir ---
notepad = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "notepad.exe")
clone = app.manager.create("Humo", notepad)
app.refresh()
assert app.cards, "la tarjeta del clon no se pinto"
app.card_menu(clone, None, app.cards[0])
app._more_menu()
prof = app.manager.profiles.add(LaunchProfile.new("Vacio", []))
app.settings.set("layout_profiles", True)
app.run_profile(prof)                                   # 0 clones: nada que organizar
app._tile_when_ready([clone.id], expect=1, tries=0)     # espera agotada sin ventanas

# --- cambiar de idioma reconstruye la ventana con la seccion Plus ---
for code in ("en", "de", "zh", "es"):
    app._on_lang(i18n.LANGS[code])
    assert app.plus_btn.winfo_exists()

# --- licencia firmada: el boton pasa a «Plus activo» ---
seed = bytes(range(32))
lic.PUBLIC_KEYS = (ed25519.public_key(seed).hex(),)
lic.activate(lic.build_token(seed, "Ana", "P-1"))
app.on_plus_changed()
assert app.plus_status().state == "licensed"
assert app.plus_btn.cget("text").strip() == "Plus activo", app.plus_btn.cget("text")

# --- quitar la licencia con la prueba ya gastada: los atajos se sueltan ---
lic.remove()
app.settings.set("plus_trial_started", "2020-01-01")
app.on_plus_changed()
assert not app.plus_active() and not app.hotkeys.running
assert app.plus_btn.cget("text").strip() == "AppCloner Plus"

app.quit_app()
assert not app.hotkeys.running
print("OK")
'''


@pytest.mark.skipif(sys.platform != "win32", reason="solo Windows")
def test_main_window_builds_with_plus_wired_in(tmp_path):
    env = dict(os.environ, APPCLONER_DATA=str(tmp_path / "datos"), APPCLONER_NO_DIALOGS="1")
    proc = subprocess.run([sys.executable, "-c", SCRIPT], cwd=str(ROOT), env=env,
                          capture_output=True, text=True, timeout=240,
                          creationflags=0x08000000)             # CREATE_NO_WINDOW
    out = (proc.stdout or "") + (proc.stderr or "")
    if "SIN-DISPLAY" in out:
        pytest.skip("sin display")
    assert proc.returncode == 0, out[-3000:]
    assert proc.stdout.strip().endswith("OK"), out[-3000:]
