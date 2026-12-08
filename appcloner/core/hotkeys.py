"""Atajos de teclado globales (AppCloner Plus).

Un atajo global funciona desde cualquier programa: `Ctrl+Alt+Shift+1` y el
WhatsApp del trabajo pasa al frente, o se abre si estaba cerrado. Con cinco clones de la misma
app en la barra de tareas, todos con el mismo icono, es la manera de ir al que
quieres sin adivinar cual es.

Como funciona en Windows, y lo que condiciona:

- `RegisterHotKey` entrega el aviso (`WM_HOTKEY`) a la cola de mensajes del HILO
  que registro el atajo. Por eso hay un hilo propio que registra, espera y
  desregistra: Tk tiene su bucle y no deja meter mensajes de Win32 en el.
- Un atajo registrado deja de llegar a TODAS las demas apps. Registrar `Ctrl+C`
  dejaria el equipo sin copiar. De ahi la regla de dos modificadores como minimo
  (`Ctrl+Shift+…`, `Ctrl+Alt+Shift+…`): no se puede pisar por descuido un atajo
  de uso diario.
- **Ctrl+Alt a secas no vale con letras ni numeros.** Windows lee AltGr como
  Ctrl+Alt: `Ctrl+Alt+2` dejaria sin «@» los teclados espanol y portugues, y
  `Ctrl+Alt+Q` sin «@» el latinoamericano y el aleman, en todo el equipo. Con
  Shift o Win anadidos, o con una tecla de funcion, no hay conflicto.
- Si otra app ya tiene esa combinacion, `RegisterHotKey` falla. No es un error
  del programa: se devuelve la lista de las que no se pudieron registrar para
  decirselo a la persona.
- Solo existen mientras AppCloner esta abierto (puede estar en la bandeja).
"""
from __future__ import annotations

import sys
import threading

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN = 0x1, 0x2, 0x4, 0x8
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

# Orden en que se escriben los modificadores («Ctrl+Alt+Shift+Win+Tecla»).
MODIFIERS = (("Ctrl", MOD_CONTROL), ("Alt", MOD_ALT), ("Shift", MOD_SHIFT), ("Win", MOD_WIN))
_MOD_ALIASES = {"ctrl": MOD_CONTROL, "control": MOD_CONTROL, "alt": MOD_ALT,
                "shift": MOD_SHIFT, "win": MOD_WIN, "windows": MOD_WIN}

# Teclas admitidas -> codigo virtual. Letras, numeros y teclas de funcion: son las
# que valen lo mismo en todas las distribuciones de teclado.
KEYS: dict[str, int] = {}
KEYS.update({str(d): 0x30 + d for d in range(10)})
KEYS.update({chr(c): c for c in range(ord("A"), ord("Z") + 1)})
KEYS.update({f"F{n}": 0x6F + n for n in range(1, 25)})

# Lo que puede hacer un atajo.
ACTION_SHOW = "show"          # traer AppCloner al frente
ACTION_TILE = "tile"          # organizar las ventanas de los clones abiertos
_PREFIXES = ("clone:", "profile:")


def parse(combo: str) -> tuple[int, int]:
    """«Ctrl+Alt+Shift+1» -> (modificadores, tecla). Lanza ValueError con el motivo.

    Los motivos son codigos (`key`, `modifiers`, `altgr`, `format`) que la
    interfaz traduce.
    """
    parts = [p.strip() for p in str(combo or "").split("+") if p.strip()]
    if not parts:
        raise ValueError("format")
    mods = 0
    key = None
    for part in parts:
        low = part.lower()
        if low in _MOD_ALIASES:
            mods |= _MOD_ALIASES[low]
        elif key is None:
            key = part.upper()
        else:
            raise ValueError("format")            # dos teclas que no son modificadores
    if key is None or key not in KEYS:
        raise ValueError("key")
    if bin(mods).count("1") < 2:
        raise ValueError("modifiers")
    if mods == MOD_CONTROL | MOD_ALT and not key.startswith("F"):
        raise ValueError("altgr")                 # Ctrl+Alt = AltGr: taparia caracteres
    return mods, KEYS[key]


def fmt(mods: int, vk: int) -> str:
    names = [name for name, flag in MODIFIERS if mods & flag]
    key = next((k for k, code in KEYS.items() if code == vk), "?")
    return "+".join(names + [key])


def normalize(combo: str) -> str:
    """La combinacion escrita de la unica forma canonica («ctrl + alt+a» -> «Ctrl+Alt+A»)."""
    return fmt(*parse(combo))


def valid_action(action: str) -> bool:
    action = str(action or "")
    if action in (ACTION_SHOW, ACTION_TILE):
        return True
    return any(action.startswith(p) and len(action) > len(p) for p in _PREFIXES)


def clean(raw) -> list[dict]:
    """Los atajos guardados, saneados: sin combinaciones invalidas ni repetidas.

    Lo que hay en `settings.json` lo pudo escribir otra version, o una mano.
    """
    out: list[dict] = []
    seen: set[str] = set()
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        try:
            combo = normalize(item.get("combo"))
        except ValueError:
            continue
        action = str(item.get("action") or "")
        if combo in seen or not valid_action(action):
            continue
        seen.add(combo)
        out.append({"combo": combo, "action": action})
    return out


def with_binding(bindings, combo: str, action: str) -> list[dict]:
    """La lista con este atajo anadido. Lanza ValueError(`duplicate` | …).

    Una accion tiene un solo atajo: asignarle otro sustituye al anterior. Una
    combinacion ya usada por OTRA accion no se roba en silencio.
    """
    combo = normalize(combo)
    if not valid_action(action):
        raise ValueError("action")
    current = clean(bindings)
    if any(b["combo"] == combo and b["action"] != action for b in current):
        raise ValueError("duplicate")
    kept = [b for b in current if b["action"] != action and b["combo"] != combo]
    return kept + [{"combo": combo, "action": action}]


def without_action(bindings, action: str) -> list[dict]:
    return [b for b in clean(bindings) if b["action"] != action]


def suggest(bindings) -> str:
    """Primera combinacion libre: Ctrl+Alt+Shift+1 … 9, 0, y despues Ctrl+Alt+F1 … F12."""
    used = {b["combo"] for b in clean(bindings)}
    candidates = [f"Ctrl+Alt+Shift+{d}" for d in "1234567890"]
    candidates += [f"Ctrl+Alt+F{n}" for n in range(1, 13)]
    for combo in candidates:
        if combo not in used:
            return combo
    return candidates[0]


# ----------------------------------------------------------------- servicio ---
class _Win32:
    """Las cuatro llamadas de Windows que hacen falta, con sus tipos declarados."""

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes
        self._ct = ctypes
        self._wt = wintypes
        u = ctypes.WinDLL("user32", use_last_error=True)
        u.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        u.RegisterHotKey.restype = wintypes.BOOL
        u.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
        u.UnregisterHotKey.restype = wintypes.BOOL
        u.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                                  wintypes.UINT, wintypes.UINT]
        u.GetMessageW.restype = ctypes.c_int
        u.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                                   wintypes.UINT, wintypes.UINT, wintypes.UINT]
        u.PeekMessageW.restype = wintypes.BOOL
        u.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT,
                                         wintypes.WPARAM, wintypes.LPARAM]
        u.PostThreadMessageW.restype = wintypes.BOOL
        self._u = u
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.GetCurrentThreadId.restype = wintypes.DWORD
        self._k = k

    def open_queue(self) -> int:
        """Crea la cola de mensajes del hilo actual y devuelve su id.

        Hasta que un hilo no llama a una funcion de USER32 no tiene cola, y un
        `PostThreadMessage` hacia el se pierde: sin esto, parar el servicio justo
        despues de arrancarlo lo dejaria esperando para siempre.
        """
        msg = self._wt.MSG()
        self._u.PeekMessageW(self._ct.byref(msg), None, 0, 0, 0)
        return int(self._k.GetCurrentThreadId())

    def register(self, ident: int, mods: int, vk: int) -> bool:
        return bool(self._u.RegisterHotKey(None, ident, mods | MOD_NOREPEAT, vk))

    def unregister(self, ident: int) -> None:
        self._u.UnregisterHotKey(None, ident)

    def wait(self) -> int | None:
        """Bloquea hasta el siguiente atajo. Devuelve su id, o None para terminar."""
        msg = self._wt.MSG()
        while True:
            got = self._u.GetMessageW(self._ct.byref(msg), None, 0, 0)
            if got <= 0:                      # 0 = WM_QUIT, -1 = error
                return None
            if msg.message == WM_HOTKEY:
                return int(msg.wParam)

    def post(self, thread_id: int, message: int, wparam: int = 0) -> bool:
        return bool(self._u.PostThreadMessageW(thread_id, message, wparam, 0))


class HotkeyService:
    """Registra los atajos y avisa cuando se pulsa uno.

    `on_hotkey(binding)` se llama DESDE EL HILO DEL SERVICIO: quien lo reciba y
    toque la interfaz tiene que pasarlo al hilo de Tk (`app.after`).
    """

    def __init__(self, on_hotkey, api=None) -> None:
        self._on_hotkey = on_hotkey
        self._api = api
        self._thread: threading.Thread | None = None
        self._thread_id = 0
        self._ready = threading.Event()
        self._failed: list[str] = []
        self._ids: dict[int, dict] = {}

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def thread_id(self) -> int:
        return self._thread_id

    def ids(self) -> dict[int, dict]:
        """id de registro -> atajo, de los que SI se registraron."""
        return dict(self._ids)

    def start(self, bindings) -> list[str]:
        """Registra `bindings` (sustituye a los anteriores).

        Devuelve las combinaciones que NO se pudieron registrar porque ya las usa
        otro programa.
        """
        self.stop()
        todo = clean(bindings)
        if not todo or (self._api is None and sys.platform != "win32"):
            return []
        self._ready.clear()
        self._failed = []
        self._ids = {}
        self._thread = threading.Thread(target=self._loop, args=(todo,), daemon=True,
                                        name="appcloner-hotkeys")
        self._thread.start()
        self._ready.wait(timeout=5)
        return list(self._failed)

    def _loop(self, bindings) -> None:
        try:
            api = self._api or _Win32()
            self._api = api
            self._thread_id = api.open_queue()
        except Exception:
            self._failed = [b["combo"] for b in bindings]
            self._ready.set()
            return
        registered: dict[int, dict] = {}
        try:
            for ident, binding in enumerate(bindings, start=1):
                mods, vk = parse(binding["combo"])
                if api.register(ident, mods, vk):
                    registered[ident] = binding
                else:
                    self._failed.append(binding["combo"])
            self._ids = dict(registered)
            self._ready.set()
            while True:
                ident = api.wait()
                if ident is None:
                    break
                binding = registered.get(ident)
                if binding is not None:
                    try:
                        self._on_hotkey(dict(binding))
                    except Exception:
                        pass                  # un fallo al atender no mata el servicio
        finally:
            for ident in registered:
                try:
                    api.unregister(ident)
                except Exception:
                    pass
            self._ready.set()

    def stop(self) -> None:
        thread = self._thread
        if thread is None:
            return
        if thread.is_alive() and self._api is not None and self._thread_id:
            try:
                self._api.post(self._thread_id, WM_QUIT)
            except Exception:
                pass
            thread.join(timeout=3)
        self._thread = None
        self._thread_id = 0
        self._ids = {}
