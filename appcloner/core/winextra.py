"""Utilidades varias de Windows: color de acento, notificaciones toast, monitores."""
from __future__ import annotations

import os
import subprocess
import sys

from . import syscmd

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


# ------------------------------------------------------------- color de acento
def windows_accent() -> str | None:
    """Color de acento de Windows como #rrggbb, o None."""
    if sys.platform != "win32":
        return None
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             r"Software\Microsoft\Windows\DWM")
        val, _ = winreg.QueryValueEx(key, "AccentColor")  # 0xAABBGGRR
        winreg.CloseKey(key)
        b = (val >> 16) & 0xFF
        g = (val >> 8) & 0xFF
        r = val & 0xFF
        return f"#{r:02x}{g:02x}{b:02x}"
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- toast nativo
# El titulo y el mensaje se pasan por variables de entorno y se leen con $env:
# dentro del script. NUNCA interpolarlos en la linea de -Command: PowerShell
# ejecutaria como codigo cualquier metacaracter del nombre de un clon (RCE).
_TOAST_PS = r"""
$Title = [string]$env:APPCLONER_TOAST_TITLE
$Msg = [string]$env:APPCLONER_TOAST_MSG
try {
  [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime] | Out-Null
  $tpl = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
  $texts = $tpl.GetElementsByTagName("text")
  $texts.Item(0).AppendChild($tpl.CreateTextNode($Title)) | Out-Null
  $texts.Item(1).AppendChild($tpl.CreateTextNode($Msg)) | Out-Null
  $toast = [Windows.UI.Notifications.ToastNotification]::new($tpl)
  $notifier = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("AppCloner")
  $notifier.Show($toast)
} catch { }
"""


def toast(title: str, message: str) -> None:
    """Muestra una notificacion nativa de Windows (silenciosa si falla)."""
    if sys.platform != "win32":
        return
    env = dict(os.environ)
    env["APPCLONER_TOAST_TITLE"] = title or ""
    env["APPCLONER_TOAST_MSG"] = message or ""
    try:
        subprocess.Popen(
            [syscmd.powershell(), "-NoProfile", "-NonInteractive", "-Command", _TOAST_PS],
            creationflags=NO_WINDOW, env=env)
    except OSError:
        pass


# ---------------------------------------------------------------- monitores
def monitors() -> list[dict]:
    """Lista de monitores: [{index, x, y, w, h, primary}]."""
    if sys.platform != "win32":
        return []
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        results = []

        class RECT(ctypes.Structure):
            _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                        ("right", wintypes.LONG), ("bottom", wintypes.LONG)]

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", RECT),
                        ("rcWork", RECT), ("dwFlags", wintypes.DWORD)]

        MonitorEnumProc = ctypes.WINFUNCTYPE(
            wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
            ctypes.POINTER(RECT), wintypes.LPARAM)

        # Con los tipos declarados: un HMONITOR pasado como entero suelto se
        # trunca a 32 bits en Windows de 64.
        typed = ctypes.WinDLL("user32")
        typed.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFO)]
        typed.GetMonitorInfoW.restype = wintypes.BOOL

        def cb(hmon, hdc, lprc, lparam):
            r = lprc.contents
            mon = {"x": r.left, "y": r.top,
                   "w": r.right - r.left, "h": r.bottom - r.top}
            # Area de trabajo: el monitor menos la barra de tareas. Es donde
            # caben las ventanas; colocar contra el monitor entero las mete
            # debajo de la barra.
            mon["work"] = (mon["x"], mon["y"], mon["w"], mon["h"])
            try:
                info = MONITORINFO()
                info.cbSize = ctypes.sizeof(MONITORINFO)
                if typed.GetMonitorInfoW(hmon, ctypes.byref(info)):
                    wk = info.rcWork
                    mon["work"] = (wk.left, wk.top, wk.right - wk.left, wk.bottom - wk.top)
            except Exception:
                pass
            results.append(mon)
            return True

        user32.EnumDisplayMonitors(None, None, MonitorEnumProc(cb), 0)
        for i, m in enumerate(results):
            m["index"] = i
            m["primary"] = (m["x"] == 0 and m["y"] == 0)
        return results
    except Exception:
        return []


# ------------------------------------------------------- mover/leer ventanas
def _top_window_of_pid(pid: int):
    """HWND de la ventana visible de nivel superior del proceso pid, o None."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found = []

    EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _lp):
        if not user32.IsWindowVisible(hwnd):
            return True
        wpid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
        if wpid.value == pid and user32.GetWindow(hwnd, 4) == 0:  # GW_OWNER=4 -> sin dueno
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                found.append(hwnd)
        return True

    user32.EnumWindows(EnumProc(cb), 0)
    return found[0] if found else None


def move_pid_window(pid: int, x: int, y: int, w: int = 0, h: int = 0, tries: int = 20):
    """Intenta mover/redimensionar la ventana del proceso (varios reintentos)."""
    if sys.platform != "win32" or not pid:
        return False
    import ctypes
    user32 = ctypes.windll.user32
    hwnd = _top_window_of_pid(pid)
    if not hwnd:
        return False
    if w and h:
        user32.MoveWindow(hwnd, int(x), int(y), int(w), int(h), True)
    else:
        SWP_NOSIZE, SWP_NOZORDER = 0x0001, 0x0004
        user32.SetWindowPos(hwnd, 0, int(x), int(y), 0, 0, SWP_NOSIZE | SWP_NOZORDER)
    return True


def pid_window_bounds(pid: int):
    """(x, y, w, h) de la ventana del proceso, o None."""
    if sys.platform != "win32" or not pid:
        return None
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    hwnd = _top_window_of_pid(pid)
    if not hwnd:
        return None

    class RECT(ctypes.Structure):
        _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                    ("right", wintypes.LONG), ("bottom", wintypes.LONG)]
    r = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return (r.left, r.top, r.right - r.left, r.bottom - r.top)


# ------------------------------------------- ventanas de los clones (Plus) ---
# Todo lo de abajo usa un user32 propio con los tipos declarados. Con
# `ctypes.windll.user32` a secas los identificadores viajan como enteros de 32
# bits y los errores salen lejos de aqui, en la ventana equivocada.
_TYPED = None


def _typed_user32():
    global _TYPED
    if _TYPED is None:
        import ctypes
        from ctypes import wintypes
        u = ctypes.WinDLL("user32", use_last_error=True)
        for name in ("IsWindow", "IsIconic", "IsZoomed", "SetForegroundWindow"):
            getattr(u, name).argtypes = [wintypes.HWND]
            getattr(u, name).restype = wintypes.BOOL
        u.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
        u.ShowWindowAsync.restype = wintypes.BOOL
        u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        u.GetWindowRect.restype = wintypes.BOOL
        u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wintypes.UINT]
        u.SetWindowPos.restype = wintypes.BOOL
        _TYPED = u
    return _TYPED


def window_of_pid(pid: int | None):
    """Ventana principal (visible, con titulo) del proceso, o None."""
    if sys.platform != "win32" or not pid:
        return None
    try:
        return _top_window_of_pid(int(pid))
    except Exception:
        return None


def work_area(index: int = 0) -> tuple[int, int, int, int] | None:
    """(x, y, ancho, alto) util del monitor `index`, o None si no existe."""
    mons = monitors()
    if not mons:
        return None
    if not 0 <= index < len(mons):
        index = next((i for i, m in enumerate(mons) if m.get("primary")), 0)
    return tuple(mons[index]["work"])


def frame_margins(outer, visible) -> tuple[int, int, int, int]:
    """Borde invisible de una ventana: (izquierda, arriba, derecha, abajo).

    En Windows 10 y 11 el rectangulo de una ventana incluye unos 7 px de borde
    transparente para poder redimensionarla. Colocar dos ventanas pegadas por ese
    rectangulo deja una rendija de 14 px entre lo que se VE. `outer` es el
    rectangulo de la ventana y `visible` el del marco que dibuja DWM.

    Unos margenes negativos o enormes no son un borde: son dos medidas tomadas
    en escalas distintas (un proceso sin reconocimiento de PPP). Ahi no se
    compensa nada, que es preferible a mandar la ventana fuera de sitio.
    """
    left = visible[0] - outer[0]
    top = visible[1] - outer[1]
    right = outer[2] - visible[2]
    bottom = outer[3] - visible[3]
    if all(0 <= v <= 24 for v in (left, top, right, bottom)):
        return left, top, right, bottom
    return 0, 0, 0, 0


def place_window(hwnd, x: int, y: int, w: int, h: int) -> bool:
    """Lleva la ventana a ese rectangulo VISIBLE, sin activarla.

    Una ventana maximizada o minimizada ignora la posicion que se le pida: antes
    se restaura (sin darle el foco, o cada ventana colocada le quitaria el
    teclado a lo que la persona este usando).

    Todo va en asincrono (`ShowWindowAsync`, `SWP_ASYNCWINDOWPOS`): la ventana
    es de otro proceso, y si ese proceso esta colgado una llamada sincrona
    congelaria AppCloner esperandolo. Quien llama hace una segunda pasada poco
    despues (ver `App.tile_now`): una ventana que cambia de monitor con otra
    escala se redimensiona sola al recibir `WM_DPICHANGED` y deshace la primera.
    """
    if sys.platform != "win32" or not hwnd:
        return False
    import ctypes
    from ctypes import wintypes
    u = _typed_user32()
    if not u.IsWindow(hwnd):
        return False
    if u.IsIconic(hwnd) or u.IsZoomed(hwnd):
        u.ShowWindowAsync(hwnd, 4)                    # SW_SHOWNOACTIVATE
    left = top = right = bottom = 0
    outer = wintypes.RECT()
    if u.GetWindowRect(hwnd, ctypes.byref(outer)):
        try:
            dwm = ctypes.WinDLL("dwmapi")
            dwm.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD,
                                                  ctypes.c_void_p, wintypes.DWORD]
            dwm.DwmGetWindowAttribute.restype = ctypes.c_long
            vis = wintypes.RECT()
            # 9 = DWMWA_EXTENDED_FRAME_BOUNDS
            if dwm.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(vis), ctypes.sizeof(vis)) == 0:
                left, top, right, bottom = frame_margins(
                    (outer.left, outer.top, outer.right, outer.bottom),
                    (vis.left, vis.top, vis.right, vis.bottom))
        except (OSError, AttributeError):
            pass
    # 0x0004 SWP_NOZORDER | 0x0010 SWP_NOACTIVATE | 0x4000 SWP_ASYNCWINDOWPOS
    return bool(u.SetWindowPos(hwnd, None, int(x) - left, int(y) - top,
                               int(w) + left + right, int(h) + top + bottom, 0x4014))


def focus_window(hwnd) -> bool:
    """Trae la ventana al frente (restaurandola si estaba minimizada)."""
    if sys.platform != "win32" or not hwnd:
        return False
    u = _typed_user32()
    if not u.IsWindow(hwnd):
        return False
    if u.IsIconic(hwnd):
        u.ShowWindowAsync(hwnd, 9)                    # SW_RESTORE, sin esperar a la app
    return bool(u.SetForegroundWindow(hwnd))
