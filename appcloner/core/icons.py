"""Iconos: extrae el icono real del .exe destino y genera avatares de respaldo.

Estrategia de extraccion (en orden):
  1. Win32 puro via ctypes (PrivateExtractIconsW + DrawIconEx) -> PNG nitido 64px.
  2. PowerShell ExtractAssociatedIcon -> PNG 32px (respaldo verificado).
  3. Avatar con la inicial sobre el color de acento (si todo lo demas falla).

Nota tecnica: en Windows de 64 bits hay que declarar restype/argtypes de las
funciones que devuelven HANDLE/HDC/HBITMAP, o ctypes los trunca a 32 bits y los
handles quedan invalidos. Ese es el motivo de los prototipos de abajo.
"""
from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

from . import paths

# Evita que los subprocesos de consola (PowerShell) abran una ventana negra.
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

try:
    from PIL import Image, ImageDraw, ImageFont  # Pillow viene con customtkinter
    _PIL = True
except ImportError:  # pragma: no cover
    _PIL = False


def _icon_cache_path(target: str) -> Path:
    h = hashlib.sha1(target.lower().encode("utf-8")).hexdigest()[:16]
    return paths.icons_dir() / f"{h}.png"


def extract_exe_icon(target: str, size: int = 64) -> str | None:
    """Extrae el icono de un .exe a un PNG cacheado. Devuelve la ruta o None."""
    if not _PIL or sys.platform != "win32":
        return None
    src = Path(target)
    if not src.exists():
        return None
    out = _icon_cache_path(target)
    if out.exists():
        return str(out)

    img = None
    try:
        img = _extract_ctypes(str(src), size)
    except Exception:
        img = None
    if img is not None:
        try:
            img.save(out, "PNG")
            return str(out)
        except OSError:
            pass

    # Respaldo por PowerShell (32px)
    if _extract_powershell(str(src), out):
        return str(out)
    return None


# ------------------------------------------------------------- ctypes (Win32)
_PROTOS_SET = False


def _setup_protos():
    global _PROTOS_SET
    if _PROTOS_SET:
        return
    import ctypes
    from ctypes import wintypes

    user32, gdi32, shell32 = ctypes.windll.user32, ctypes.windll.gdi32, ctypes.windll.shell32

    shell32.PrivateExtractIconsW.restype = wintypes.UINT
    shell32.PrivateExtractIconsW.argtypes = [
        wintypes.LPCWSTR, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.POINTER(wintypes.HICON), ctypes.POINTER(wintypes.UINT),
        wintypes.UINT, wintypes.DWORD]

    user32.GetDC.restype = wintypes.HDC
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.DrawIconEx.argtypes = [
        wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.HICON,
        ctypes.c_int, ctypes.c_int, wintypes.UINT, wintypes.HANDLE, wintypes.UINT]
    user32.DestroyIcon.argtypes = [wintypes.HICON]

    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    gdi32.CreateDIBSection.argtypes = [
        wintypes.HDC, ctypes.c_void_p, wintypes.UINT,
        ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
    gdi32.SelectObject.restype = wintypes.HANDLE
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HANDLE]
    gdi32.DeleteObject.argtypes = [wintypes.HANDLE]
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    _PROTOS_SET = True


def _extract_ctypes(path: str, size: int):
    import ctypes
    from ctypes import wintypes

    _setup_protos()
    user32, gdi32, shell32 = ctypes.windll.user32, ctypes.windll.gdi32, ctypes.windll.shell32

    hicon = wintypes.HICON()
    iconid = wintypes.UINT()
    got = shell32.PrivateExtractIconsW(path, 0, size, size,
                                       ctypes.byref(hicon), ctypes.byref(iconid), 1, 0)
    if got < 1 or not hicon.value:
        return None
    try:
        return _hicon_to_image(hicon, size, user32, gdi32)
    finally:
        user32.DestroyIcon(hicon)


def _hicon_to_image(hicon, size, user32, gdi32):
    import ctypes
    from ctypes import wintypes

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    hdc = user32.GetDC(None)
    memdc = gdi32.CreateCompatibleDC(hdc)

    bmi = BITMAPINFOHEADER()
    bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.biWidth = size
    bmi.biHeight = -size  # negativo => filas de arriba a abajo
    bmi.biPlanes = 1
    bmi.biBitCount = 32
    bmi.biCompression = 0  # BI_RGB

    bits = ctypes.c_void_p()
    hbmp = gdi32.CreateDIBSection(hdc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
    if not hbmp:
        user32.ReleaseDC(None, hdc)
        gdi32.DeleteDC(memdc)
        return None
    old = gdi32.SelectObject(memdc, hbmp)
    user32.DrawIconEx(memdc, 0, 0, hicon, size, size, 0, None, 0x0003)  # DI_NORMAL

    buf_len = size * size * 4
    buffer = (ctypes.c_char * buf_len)()
    ctypes.memmove(buffer, bits, buf_len)

    gdi32.SelectObject(memdc, old)
    gdi32.DeleteObject(hbmp)
    gdi32.DeleteDC(memdc)
    user32.ReleaseDC(None, hdc)

    img = Image.frombuffer("RGBA", (size, size), bytes(buffer), "raw", "BGRA", 0, 1)
    # Si el icono no traia alfa, DrawIconEx deja alfa=0 en todo -> lo corregimos.
    if img.getchannel("A").getextrema() == (0, 0):
        img.putalpha(255)
    return img.copy()


# ------------------------------------------------------------ PowerShell (32px)
def _extract_powershell(path: str, out: Path) -> bool:
    ps = (
        "Add-Type -AssemblyName System.Drawing;"
        "$i=[System.Drawing.Icon]::ExtractAssociatedIcon($env:APPCLONER_EXE);"
        "if($i){$b=$i.ToBitmap();$b.Save($env:APPCLONER_OUT,"
        "[System.Drawing.Imaging.ImageFormat]::Png);$b.Dispose();$i.Dispose()}"
    )
    env = {"APPCLONER_EXE": path, "APPCLONER_OUT": str(out)}
    try:
        import os
        full = dict(os.environ)
        full.update(env)
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                       check=True, capture_output=True, timeout=25, env=full,
                       creationflags=NO_WINDOW)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
        return False
    return out.exists()


# ---------------------------------------------------------------- avatares ---
def make_avatar(name: str, accent: str, size: int = 64):
    """Avatar con la inicial sobre un fondo con el color de acento."""
    if not _PIL:
        return None
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    base = _hex(accent)
    top = _mix(base, (255, 255, 255), 0.18)
    _rounded_gradient(img, top, _mix(base, (0, 0, 0), 0.10), radius=int(size * 0.28))

    letter = (name.strip()[:1] or "?").upper()
    font = _font(int(size * 0.5))
    try:
        bbox = d.textbbox((0, 0), letter, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        d.text(((size - tw) / 2 - bbox[0], (size - th) / 2 - bbox[1]), letter,
               font=font, fill=(255, 255, 255, 235))
    except Exception:
        pass
    return img


def _rounded_gradient(img, top_rgb, bot_rgb, radius):
    w, h = img.size
    grad = Image.new("RGB", (w, h))
    gd = grad.load()
    for y in range(h):
        t = y / max(1, h - 1)
        row = (int(top_rgb[0] + (bot_rgb[0] - top_rgb[0]) * t),
               int(top_rgb[1] + (bot_rgb[1] - top_rgb[1]) * t),
               int(top_rgb[2] + (bot_rgb[2] - top_rgb[2]) * t))
        for x in range(w):
            gd[x, y] = row
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
    img.paste(grad, (0, 0), mask)


def _font(size: int):
    for name in ("segoeui.ttf", "arialbd.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _hex(color: str):
    color = color.lstrip("#")
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


def _mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
