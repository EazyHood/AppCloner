"""Utilidades varias de Windows: color de acento, notificaciones toast, monitores."""
from __future__ import annotations

import subprocess
import sys

from . import childenv, syscmd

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
    env = childenv.environment()
    env["APPCLONER_TOAST_TITLE"] = title or ""
    env["APPCLONER_TOAST_MSG"] = message or ""
    try:
        # Puede seguir vivo cuando AppCloner ya se cerro: sin nada del .exe.
        with childenv.standard_dll_search():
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

        MonitorEnumProc = ctypes.WINFUNCTYPE(
            wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
            ctypes.POINTER(RECT), wintypes.LPARAM)

        def cb(hmon, hdc, lprc, lparam):
            r = lprc.contents
            results.append({"x": r.left, "y": r.top,
                            "w": r.right - r.left, "h": r.bottom - r.top})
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
