"""Iconos: extrae el icono REAL de la app y genera los .ico que usa Windows.

Un clon debe verse como la app que clona. Eso se comprueba en cuatro sitios:
la tarjeta del gestor, el acceso directo del escritorio, la barra de tareas y
Alt-Tab. Este modulo produce el material para todos.

Orden de extraccion (se queda con la primera fuente que de un icono grande):
  1. Si el destino es una app empaquetada (MSIX/Store), su logo declarado en
     AppxManifest.xml -> PNG nativo de hasta 256px. Es la UNICA via para esas
     apps: su .exe casi nunca lleva icono embebido.
  2. Un .ico hermano del .exe (muchos instaladores dejan `app.ico` al lado).
  3. Win32 `PrivateExtractIconsW` probando 256 -> 16 px, quedandose con el mayor
     que exista de verdad en el ejecutable.
  4. `ExtractIconExW` (icono grande, 32px) como red de seguridad.
  5. PowerShell `ExtractAssociatedIcon` (32px), ultimo recurso.
  6. Avatar con la inicial sobre el color de acento, si todo lo anterior falla.

Dos detalles de Windows que cuestan un icono correcto si se pasan por alto:

- `PrivateExtractIconsW` la exporta **user32.dll**, NO shell32.dll. Pedirsela a
  shell32 lanza AttributeError, y si eso queda tapado por un `except` amplio, la
  extraccion cae siempre al respaldo de 32px y todos los iconos salen borrosos.
- Un acceso directo .lnk no acepta un PNG en IconLocation: necesita un **.ico**.
  Y Pillow, al guardar un .ico, descarta en silencio los tamanos mayores que la
  imagen de origen, asi que hay que extraer a 256px ANTES de construirlo.

En Windows de 64 bits hay que declarar restype/argtypes de toda funcion que
devuelva HANDLE/HDC/HBITMAP, o ctypes los trunca a 32 bits y los handles quedan
invalidos. De ahi los prototipos de mas abajo.
"""
from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

from . import msix, paths, syscmd

# Evita que los subprocesos de consola (PowerShell) abran una ventana negra.
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

# Tamanos que se piden al ejecutable, de mejor a peor.
_TRY_SIZES = (256, 128, 96, 64, 48, 32, 16)

# Tamanos que lleva dentro el .ico de un acceso directo. Windows elige el que
# necesita segun la vista (lista, iconos grandes, barra de tareas, Alt-Tab).
ICO_SIZES = ((16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256))

try:
    from PIL import Image, ImageDraw, ImageFont  # Pillow viene con customtkinter
    _PIL = True
except ImportError:  # pragma: no cover
    _PIL = False


# --------------------------------------------------------------------- cache
def _stamp(target: str) -> str:
    """Huella de la ruta + su fecha y tamano.

    Incluir mtime y tamano es lo que hace que el icono se REGENERE cuando la app
    se actualiza. Cacheando solo por ruta, un clon se quedaba con el icono viejo
    (o con el del Update.exe) para siempre.
    """
    key = target.lower()
    try:
        st = Path(target).stat()
        key = f"{key}|{int(st.st_mtime)}|{st.st_size}"
    except OSError:
        pass
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def _cache_path(target: str, suffix: str = ".png") -> Path:
    return paths.icons_dir() / f"{_stamp(target)}{suffix}"


def invalidate(target: str) -> None:
    """Borra el icono cacheado de un destino (tras reubicar o actualizar la app)."""
    for suffix in (".png", ".ico"):
        try:
            _cache_path(target, suffix).unlink(missing_ok=True)
        except OSError:
            pass


# ---------------------------------------------------------------- extraccion
def icon_image(target: str, size: int = 256):
    """Mejor imagen de icono disponible para `target`, como imagen Pillow o None."""
    if not _PIL or not target:
        return None

    # 1. App empaquetada: el icono vive en el manifiesto, no en el .exe.
    img = _from_msix(target)
    if img is None:
        # 2. .ico hermano dejado por el instalador.
        img = _from_sibling_ico(target)
    if img is None and sys.platform == "win32":
        # 3-4. Win32 sobre el propio ejecutable.
        img = _from_win32(target)
    if img is None:
        return None
    if img.size != (size, size):
        img = img.resize((size, size), Image.LANCZOS)
    return img


def extract_exe_icon(target: str, size: int = 256) -> str | None:
    """Extrae el icono a un PNG cacheado. Devuelve la ruta o None."""
    if not _PIL or not target:
        return None
    out = _cache_path(target)
    if out.exists():
        return str(out)

    img = icon_image(target, size)
    if img is not None:
        try:
            img.save(out, "PNG")
            return str(out)
        except OSError:
            pass

    # 5. Ultimo recurso: PowerShell (32px). Solo si nada mejor funciono.
    if sys.platform == "win32" and _extract_powershell(target, out):
        return str(out)
    return None


def _from_msix(target: str):
    """Logo declarado por una app de la Microsoft Store."""
    for logo in msix.logo_files(target):
        try:
            img = Image.open(logo).convert("RGBA")
        except (OSError, ValueError):
            continue
        if img.width >= 32:
            return _trim_transparent(img)
    return None


def _from_sibling_ico(target: str):
    """.ico junto al ejecutable o en la carpeta del paquete (p. ej. `app.ico`)."""
    try:
        exe = Path(target)
        folder = exe.parent
        cands = [folder / f"{exe.stem}.ico", folder / "app.ico", folder / "icon.ico"]
        # Squirrel deja el .ico un nivel por encima de `app-<version>`.
        if folder.name.lower().startswith("app-"):
            cands += [folder.parent / f"{exe.stem}.ico", folder.parent / "app.ico"]
        for cand in cands:
            if not cand.is_file():
                continue
            img = Image.open(cand)
            # Un .ico lleva varios tamanos dentro; hay que pedir el mayor
            # explicitamente o Pillow entrega el primero del archivo.
            try:
                img.size = max(img.ico.sizes())
            except (AttributeError, ValueError):
                pass
            return img.convert("RGBA")
    except (OSError, ValueError):
        pass
    return None


def _from_win32(target: str):
    """Icono embebido en el ejecutable, al mayor tamano que exista de verdad."""
    if not Path(target).exists():
        return None
    for size in _TRY_SIZES:
        try:
            img = _extract_ctypes(target, size)
        except Exception:
            img = None
        if img is not None:
            return img
    try:
        return _extract_icon_ex(target)
    except Exception:
        return None


def _trim_transparent(img):
    """Recorta el marco transparente de los logos MSIX.

    Los `Square44x44Logo` suelen traer el dibujo centrado con mucho aire
    alrededor; sin recortarlo el icono del clon se ve diminuto al lado de los demas.
    """
    try:
        box = img.getchannel("A").getbbox()
        if box and (box[2] - box[0]) >= 16 and (box[3] - box[1]) >= 16:
            side = max(box[2] - box[0], box[3] - box[1])
            cx, cy = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
            half = side // 2
            img = img.crop((cx - half, cy - half, cx + half, cy + half))
    except (ValueError, OSError):
        pass
    return img


# ------------------------------------------------------------- ctypes (Win32)
_PROTOS_SET = False


def _setup_protos():
    global _PROTOS_SET
    if _PROTOS_SET:
        return
    import ctypes
    from ctypes import wintypes

    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32

    # PrivateExtractIconsW y ExtractIconExW viven en user32/shell32
    # respectivamente. Pedir la primera a shell32 es un AttributeError.
    user32.PrivateExtractIconsW.restype = wintypes.UINT
    user32.PrivateExtractIconsW.argtypes = [
        wintypes.LPCWSTR, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.POINTER(wintypes.HICON), ctypes.POINTER(wintypes.UINT),
        wintypes.UINT, wintypes.DWORD]

    shell32 = ctypes.windll.shell32
    shell32.ExtractIconExW.restype = wintypes.UINT
    shell32.ExtractIconExW.argtypes = [
        wintypes.LPCWSTR, ctypes.c_int,
        ctypes.POINTER(wintypes.HICON), ctypes.POINTER(wintypes.HICON), wintypes.UINT]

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
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32

    hicon = wintypes.HICON()
    iconid = wintypes.UINT()
    got = user32.PrivateExtractIconsW(path, 0, size, size,
                                      ctypes.byref(hicon), ctypes.byref(iconid), 1, 0)
    if got < 1 or not hicon.value:
        return None
    try:
        return _hicon_to_image(hicon, size, user32, gdi32)
    finally:
        user32.DestroyIcon(hicon)


def _extract_icon_ex(path: str):
    """Respaldo: el icono grande (32px) que expone ExtractIconExW."""
    import ctypes
    from ctypes import wintypes

    _setup_protos()
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    large = wintypes.HICON()
    if ctypes.windll.shell32.ExtractIconExW(path, 0, ctypes.byref(large), None, 1) < 1:
        return None
    if not large.value:
        return None
    try:
        return _hicon_to_image(large, 32, user32, gdi32)
    finally:
        user32.DestroyIcon(large)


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
    try:
        import os
        full = dict(os.environ)
        full["APPCLONER_EXE"] = path
        full["APPCLONER_OUT"] = str(out)
        subprocess.run([syscmd.powershell(), "-NoProfile", "-NonInteractive", "-Command", ps],
                       check=True, capture_output=True, timeout=25, env=full,
                       creationflags=NO_WINDOW)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
        return False
    return _looks_like_icon(out)


def _looks_like_icon(png: Path) -> bool:
    """True si el archivo es una imagen valida y no esta practicamente vacia.

    Que el archivo exista no basta: si PowerShell deja un PNG corrupto o
    transparente, dar el respaldo por bueno bloquea la cache con basura e impide
    caer al avatar de acento, que al menos se ve bien.
    """
    try:
        if not png.exists() or png.stat().st_size < 128:
            return False
        with Image.open(png) as img:
            img = img.convert("RGBA")
            if min(img.size) < 16:
                return False
            lo, hi = img.getchannel("A").getextrema()
            return hi > 0            # completamente transparente = no hay icono
    except (OSError, ValueError):
        try:
            png.unlink(missing_ok=True)
        except OSError:
            pass
        return False


# ------------------------------------------------------------------- .ico ---
def build_ico(img, out: Path, accent: str | None = None) -> Path | None:
    """Escribe un .ico multi-resolucion, con un punto de color opcional.

    El punto de acento es lo que permite distinguir de un vistazo dos clones de la
    misma app en el escritorio y en la barra de tareas: comparten el icono de la
    app pero cada uno lleva su color.
    """
    if not _PIL or img is None:
        return None
    try:
        base = img.convert("RGBA")
        if base.size != (256, 256):
            base = base.resize((256, 256), Image.LANCZOS)
        if accent:
            base = _badge(base, accent)
        out.parent.mkdir(parents=True, exist_ok=True)
        base.save(out, format="ICO", sizes=list(ICO_SIZES))
        return out
    except (OSError, ValueError):
        return None


def ico_for(target: str, accent: str | None = None) -> str | None:
    """Ruta a un .ico cacheado con el icono de `target`. None si no hay icono.

    Es lo que se pone en el IconLocation de un acceso directo: Windows no dibuja
    un PNG ahi, necesita un .ico de verdad.
    """
    if not _PIL or not target:
        return None
    tag = f"-{accent.lstrip('#')}" if accent else ""
    out = _cache_path(target, f"{tag}.ico")
    if out.exists():
        return str(out)
    img = icon_image(target, 256)
    if img is None:
        png = extract_exe_icon(target)   # incluye el respaldo por PowerShell
        if not png:
            return None
        try:
            img = Image.open(png).convert("RGBA")
        except (OSError, ValueError):
            return None
    written = build_ico(img, out, accent)
    return str(written) if written else None


def _badge(img, accent: str):
    """Punto de color en la esquina inferior derecha, con aro para que contraste."""
    w, h = img.size
    d = ImageDraw.Draw(img)
    r = int(w * 0.30)
    x1, y1 = w - int(w * 0.04), h - int(h * 0.04)
    x0, y0 = x1 - r, y1 - r
    pad = max(2, int(w * 0.018))
    d.ellipse([x0 - pad, y0 - pad, x1 + pad, y1 + pad], fill=(255, 255, 255, 235))
    d.ellipse([x0, y0, x1, y1], fill=(*_hex(accent), 255))
    return img


def refresh_shell_icons() -> None:
    """Pide al Explorador que relea los iconos.

    Windows cachea el icono de un .lnk; sin este aviso, un acceso directo recien
    corregido puede seguir mostrando el icono anterior hasta reiniciar sesion.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
        SHCNE_ASSOCCHANGED, SHCNF_IDLIST = 0x08000000, 0x0000
        ctypes.windll.shell32.SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, None, None)
    except Exception:
        pass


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
    color = (color or "#3b6fd4").lstrip("#")
    if len(color) != 6:
        color = "3b6fd4"
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


def _mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
