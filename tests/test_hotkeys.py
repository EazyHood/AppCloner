"""Pruebas de los atajos globales (AppCloner Plus).

La parte de Windows se prueba de verdad pero sin tocar el teclado: el servicio
registra una combinacion que nadie usa (Ctrl+Alt+Shift+F24) y la «pulsacion» es
el mismo mensaje `WM_HOTKEY` que enviaria Windows, puesto a mano en la cola de su
hilo. Asi se recorre el bucle real —registrar, esperar, avisar, desregistrar— sin
que nada llegue a la sesion de quien este usando el equipo.
"""
import ctypes
import queue
import sys
import threading
import time
from ctypes import wintypes

import pytest

from appcloner.core import hotkeys as hk


# ------------------------------------------------------------- combinaciones ---
def test_parse_and_format_are_inverse_and_canonical():
    assert hk.parse("Ctrl+Alt+Shift+1") == (hk.MOD_CONTROL | hk.MOD_ALT | hk.MOD_SHIFT, 0x31)
    assert hk.normalize(" alt + CTRL+shift+a ") == "Ctrl+Alt+Shift+A"
    assert hk.normalize("win+shift+f5") == "Shift+Win+F5"
    assert hk.normalize("control+windows+Z") == "Ctrl+Win+Z"
    assert hk.parse("Ctrl+Alt+Shift+F24")[1] == 0x87
    for combo in ("Ctrl+Alt+Shift+0", "Ctrl+Shift+Q", "Alt+Shift+F12",
                  "Ctrl+Alt+Shift+Win+M", "Ctrl+Alt+F5"):
        assert hk.fmt(*hk.parse(combo)) == combo


@pytest.mark.parametrize("combo,code", [
    ("Ctrl+C", "modifiers"),          # dejaria el equipo sin copiar
    ("Alt+F4", "modifiers"),          # ni cerrar ventanas
    ("F5", "modifiers"),
    ("Shift+A", "modifiers"),         # seria no poder escribir una A mayuscula
    ("Ctrl+Alt+2", "altgr"),          # AltGr+2 es «@» en los teclados espanol y portugues
    ("ctrl+alt+q", "altgr"),          # AltGr+Q es «@» en el latinoamericano y el aleman
    ("Ctrl+Alt+E", "altgr"),          # AltGr+E es «€»
    ("Ctrl+Alt", "key"),
    ("Ctrl+Alt+Enter", "key"),
    ("Ctrl+Alt+A+B", "format"),
    ("", "format"),
    (None, "format"),
    ("+++", "format"),
])
def test_dangerous_or_malformed_combos_are_refused(combo, code):
    with pytest.raises(ValueError) as exc:
        hk.parse(combo)
    assert str(exc.value) == code


def test_ctrl_alt_is_fine_with_shift_win_or_a_function_key():
    # AltGr no produce caracteres con teclas de funcion, y Shift o Win anadidos
    # ya no son AltGr a secas.
    for combo in ("Ctrl+Alt+Shift+2", "Ctrl+Alt+Win+2", "Ctrl+Alt+F5", "Ctrl+Alt+F12"):
        hk.parse(combo)


def test_clean_drops_what_another_version_or_a_hand_could_have_written():
    raw = [
        {"combo": "ctrl+alt+shift+1", "action": "clone:abc"},
        {"combo": "Ctrl+Alt+Shift+1", "action": "clone:otro"},  # combinacion repetida
        {"combo": "Ctrl+C", "action": "clone:abc"},             # peligrosa
        {"combo": "Ctrl+Alt+2", "action": "clone:def"},         # AltGr
        {"combo": "Ctrl+Alt+Shift+2", "action": "formatear:c"},  # accion que no existe
        {"combo": "Ctrl+Alt+Shift+3", "action": "clone:"},      # sin destino
        {"combo": "Ctrl+Alt+Shift+4", "action": "tile"},
        "basura", None, 7,
    ]
    assert hk.clean(raw) == [{"combo": "Ctrl+Alt+Shift+1", "action": "clone:abc"},
                             {"combo": "Ctrl+Alt+Shift+4", "action": "tile"}]
    assert hk.clean(None) == [] and hk.clean("x") == [] and hk.clean({}) == []


def test_one_hotkey_per_action_and_no_silent_stealing():
    b = hk.with_binding([], "Ctrl+Alt+Shift+1", "clone:a")
    b = hk.with_binding(b, "Ctrl+Alt+Shift+2", "clone:b")
    # Otra combinacion para el mismo clon sustituye a la anterior.
    b = hk.with_binding(b, "ctrl+alt+shift+9", "clone:a")
    assert b == [{"combo": "Ctrl+Alt+Shift+2", "action": "clone:b"},
                 {"combo": "Ctrl+Alt+Shift+9", "action": "clone:a"}]
    # La combinacion de OTRO no se roba.
    with pytest.raises(ValueError) as exc:
        hk.with_binding(b, "Ctrl+Alt+Shift+2", "clone:a")
    assert str(exc.value) == "duplicate"
    with pytest.raises(ValueError):
        hk.with_binding(b, "Ctrl+Alt+Shift+5", "nada")
    with pytest.raises(ValueError) as exc:
        hk.with_binding(b, "Ctrl+Alt+5", "clone:c")
    assert str(exc.value) == "altgr"
    assert hk.without_action(b, "clone:b") == [{"combo": "Ctrl+Alt+Shift+9", "action": "clone:a"}]
    # Reasignar la misma combinacion a la misma accion no duplica.
    assert hk.with_binding(b, "Ctrl+Alt+Shift+9", "clone:a") == b


def test_suggest_gives_the_next_free_safe_combination():
    assert hk.suggest([]) == "Ctrl+Alt+Shift+1"
    taken = [{"combo": f"Ctrl+Alt+Shift+{d}", "action": f"clone:{d}"} for d in "12"]
    assert hk.suggest(taken) == "Ctrl+Alt+Shift+3"
    digits = [{"combo": f"Ctrl+Alt+Shift+{d}", "action": f"clone:{d}"} for d in "1234567890"]
    assert hk.suggest(digits) == "Ctrl+Alt+F1"
    # Todo lo sugerido se puede registrar: nada choca con AltGr.
    for b in digits + [{"combo": "Ctrl+Alt+F1", "action": "show"}]:
        hk.parse(b["combo"])
    everything = digits + [{"combo": f"Ctrl+Alt+F{n}", "action": f"clone:f{n}"} for n in range(1, 13)]
    assert hk.suggest(everything) == "Ctrl+Alt+Shift+1"


# ------------------------------------------------- servicio con un Windows falso ---
class FakeApi:
    """Windows de mentira: registra en memoria y entrega lo que se le ponga en cola."""

    def __init__(self, taken=()):
        self.taken = set(taken)             # (mods, vk) que «ya usa otra app»
        self.registered = {}
        self.unregistered = []
        self.inbox = queue.Queue()

    def open_queue(self):
        return 4242

    def register(self, ident, mods, vk):
        if (mods, vk) in self.taken:
            return False
        self.registered[ident] = (mods, vk)
        return True

    def unregister(self, ident):
        self.unregistered.append(ident)

    def wait(self):
        return self.inbox.get(timeout=5)

    def post(self, thread_id, message, wparam=0):
        self.inbox.put(None if message == hk.WM_QUIT else wparam)
        return True


def test_service_dispatches_reports_conflicts_and_cleans_up():
    api = FakeApi(taken={hk.parse("Ctrl+Alt+Shift+2")})
    got = []
    svc = hk.HotkeyService(got.append, api=api)
    failed = svc.start([{"combo": "Ctrl+Alt+Shift+1", "action": "clone:a"},
                        {"combo": "Ctrl+Alt+Shift+2", "action": "clone:b"},
                        {"combo": "Ctrl+Alt+Shift+3", "action": "tile"}])
    assert failed == ["Ctrl+Alt+Shift+2"] and svc.running
    assert {b["action"] for b in svc.ids().values()} == {"clone:a", "tile"}
    api.inbox.put(1)
    api.inbox.put(3)
    api.inbox.put(2)                        # el que no se registro: se ignora
    api.inbox.put(99)                       # un id desconocido: se ignora
    svc.stop()
    assert got == [{"combo": "Ctrl+Alt+Shift+1", "action": "clone:a"},
                   {"combo": "Ctrl+Alt+Shift+3", "action": "tile"}]
    assert not svc.running and sorted(api.unregistered) == [1, 3]


def test_a_failing_handler_does_not_kill_the_service():
    api = FakeApi()
    calls = []

    def handler(binding):
        calls.append(binding["action"])
        if len(calls) == 1:
            raise RuntimeError("la interfaz ya no existe")
    svc = hk.HotkeyService(handler, api=api)
    svc.start([{"combo": "Ctrl+Alt+Shift+1", "action": "show"}])
    api.inbox.put(1)
    api.inbox.put(1)
    svc.stop()
    assert calls == ["show", "show"]


def test_restart_replaces_bindings_and_empty_list_starts_nothing():
    api = FakeApi()
    svc = hk.HotkeyService(lambda _b: None, api=api)
    svc.start([{"combo": "Ctrl+Alt+Shift+1", "action": "show"}])
    svc.start([{"combo": "Ctrl+Alt+Shift+7", "action": "tile"}])     # para el anterior primero
    assert api.unregistered == [1]
    assert [b["combo"] for b in svc.ids().values()] == ["Ctrl+Alt+Shift+7"]
    svc.stop()
    assert svc.start([]) == [] and not svc.running
    assert svc.start([{"combo": "Ctrl+C", "action": "show"}]) == []   # invalido: nada que registrar
    assert svc.start([{"combo": "Ctrl+Alt+2", "action": "show"}]) == []  # AltGr: tampoco
    svc.stop()
    svc.stop()                              # parar dos veces no falla


# ------------------------------------------------------ servicio con el Windows real ---
@pytest.mark.skipif(sys.platform != "win32", reason="solo Windows")
def test_real_windows_message_loop_end_to_end():
    fired = threading.Event()
    got = []

    def handler(binding):
        got.append((binding, threading.current_thread().name))
        fired.set()

    svc = hk.HotkeyService(handler)
    try:
        failed = svc.start([{"combo": "Ctrl+Alt+Shift+F24", "action": "clone:real"}])
        assert svc.running and svc.thread_id
        ident = next(iter(svc.ids()), 1)
        if failed:                          # otra app tiene F24: se prueba el bucle igual
            pytest.skip("Ctrl+Alt+Shift+F24 ya esta registrada en este equipo")
        user32 = ctypes.WinDLL("user32")
        user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT,
                                              wintypes.WPARAM, wintypes.LPARAM]
        # Un mensaje cualquiera antes: el bucle tiene que ignorarlo y seguir.
        assert user32.PostThreadMessageW(svc.thread_id, 0x0400, 0, 0)
        assert user32.PostThreadMessageW(svc.thread_id, hk.WM_HOTKEY, ident, 0)
        assert fired.wait(5), "el aviso del atajo no llego"
        assert got[0][0] == {"combo": "Ctrl+Alt+Shift+F24", "action": "clone:real"}
        assert got[0][1] == "appcloner-hotkeys"         # llega en el hilo del servicio
    finally:
        svc.stop()
    assert not svc.running
    # Desregistrado de verdad: la misma combinacion se puede volver a registrar.
    again = hk.HotkeyService(lambda _b: None)
    try:
        assert again.start([{"combo": "Ctrl+Alt+Shift+F24", "action": "show"}]) == []
    finally:
        again.stop()


@pytest.mark.skipif(sys.platform != "win32", reason="solo Windows")
def test_real_stop_right_after_start_does_not_hang():
    svc = hk.HotkeyService(lambda _b: None)
    t0 = time.monotonic()
    svc.start([{"combo": "Ctrl+Alt+Shift+F23", "action": "show"}])
    svc.stop()
    assert time.monotonic() - t0 < 3 and not svc.running
