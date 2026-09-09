"""Gráficos decorativos para una interfaz con más detalle: degradados, iconos
nítidos, raíles con degradado, avatares con anillo y brillos suaves.

Todo se genera con Pillow y se cachea como CTkImage. Si algo falla, quien llama
debe tolerar un None y usar un color plano de respaldo.
"""
from __future__ import annotations

from functools import lru_cache

import customtkinter as ctk

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    _PIL = True
except Exception:  # pragma: no cover
    _PIL = False


def _rgb(color: str):
    color = color.lstrip("#")
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


def linear(w: int, h: int, c1: str, c2: str, vertical: bool = True):
    """Degradado lineal rápido (interpola una tira de 1px y la escala)."""
    if not _PIL or w < 1 or h < 1:
        return None
    a, b = _rgb(c1), _rgb(c2)
    if vertical:
        strip = Image.new("RGB", (1, h))
        px = strip.load()
        for y in range(h):
            t = y / max(1, h - 1)
            px[0, y] = tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
    else:
        strip = Image.new("RGB", (w, 1))
        px = strip.load()
        for x in range(w):
            t = x / max(1, w - 1)
            px[x, 0] = tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
    return strip.resize((w, h)).convert("RGBA")


def diagonal(w: int, h: int, c1: str, c2: str):
    """Degradado diagonal suave para banners/hero."""
    if not _PIL:
        return None
    base = linear(w, h, c1, c2, vertical=True)
    over = linear(w, h, c2, c1, vertical=False)
    if base is None or over is None:
        return base
    return Image.blend(base, over, 0.5)


@lru_cache(maxsize=64)
def _ctk_cached(kind: str, w: int, h: int, c1: str, c2: str):
    img = diagonal(w, h, c1, c2) if kind == "diag" else linear(w, h, c1, c2, kind == "v")
    if img is None:
        return None
    return ctk.CTkImage(light_image=img, dark_image=img, size=(w, h))


def gradient_image(w: int, h: int, c1: str, c2: str, vertical=True, diag=False):
    kind = "diag" if diag else ("v" if vertical else "h")
    return _ctk_cached(kind, int(w), int(h), c1, c2)


def rail(h: int, c1: str, c2: str, width: int = 6):
    """Raíl vertical con degradado (barra de color de la tarjeta)."""
    img = linear(width, h, c1, c2, vertical=True)
    if img is None:
        return None
    return ctk.CTkImage(light_image=img, dark_image=img, size=(width, h))


@lru_cache(maxsize=128)
def glyph(name: str, size: int, color: str):
    """Icono monocromo nítido (renderizado a 3x y reducido)."""
    if not _PIL:
        return None
    s = size * 3
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    col = _rgb(color) + (255,)
    if name == "play":
        d.polygon([(s * 0.30, s * 0.20), (s * 0.80, s * 0.50), (s * 0.30, s * 0.80)], fill=col)
    elif name == "stop":
        d.rounded_rectangle([s * 0.28, s * 0.28, s * 0.72, s * 0.72], radius=s * 0.12, fill=col)
    elif name == "dots":
        for cx in (0.24, 0.5, 0.76):
            d.ellipse([s * (cx - 0.07), s * 0.43, s * (cx + 0.07), s * 0.57], fill=col)
    elif name == "search":
        d.ellipse([s * 0.20, s * 0.20, s * 0.62, s * 0.62], outline=col, width=int(s * 0.09))
        d.line([s * 0.58, s * 0.58, s * 0.80, s * 0.80], fill=col, width=int(s * 0.10))
    elif name == "plus":
        d.rounded_rectangle([s * 0.45, s * 0.2, s * 0.55, s * 0.8], radius=s * 0.05, fill=col)
        d.rounded_rectangle([s * 0.2, s * 0.45, s * 0.8, s * 0.55], radius=s * 0.05, fill=col)
    elif name == "star":
        import math
        pts = []
        for i in range(10):
            r = (0.42 if i % 2 == 0 else 0.18) * s
            ang = -math.pi / 2 + i * math.pi / 5
            pts.append((s / 2 + r * math.cos(ang), s / 2 + r * math.sin(ang)))
        d.polygon(pts, fill=col)
    elif name == "heart":
        d.polygon([(s * 0.5, s * 0.78), (s * 0.16, s * 0.42), (s * 0.30, s * 0.24),
                   (s * 0.5, s * 0.38), (s * 0.70, s * 0.24), (s * 0.84, s * 0.42)], fill=col)
        d.ellipse([s * 0.16, s * 0.22, s * 0.44, s * 0.5], fill=col)
        d.ellipse([s * 0.56, s * 0.22, s * 0.84, s * 0.5], fill=col)
    elif name == "grid":
        for gx in (0.22, 0.56):
            for gy in (0.22, 0.56):
                d.rounded_rectangle([s * gx, s * gy, s * (gx + 0.22), s * (gy + 0.22)],
                                    radius=s * 0.05, fill=col)
    elif name == "copy":
        # Dos hojas: la de atras en trazo, la de delante maciza. Entre las dos se
        # borra un margen (el dibujo en RGBA reemplaza pixeles, no compone) para
        # que no se fundan en una mancha al reducir a 13 px.
        d.rounded_rectangle([s * 0.16, s * 0.12, s * 0.64, s * 0.68], radius=s * 0.10,
                            outline=col, width=max(1, int(s * 0.08)))
        d.rounded_rectangle([s * 0.30, s * 0.26, s * 0.88, s * 0.92], radius=s * 0.12,
                            fill=(0, 0, 0, 0))
        d.rounded_rectangle([s * 0.34, s * 0.30, s * 0.84, s * 0.88], radius=s * 0.10,
                            fill=col)
    elif name == "folder":
        d.rounded_rectangle([s * 0.16, s * 0.30, s * 0.84, s * 0.74], radius=s * 0.08, fill=col)
        d.rounded_rectangle([s * 0.16, s * 0.24, s * 0.48, s * 0.40], radius=s * 0.06, fill=col)
    return img.resize((size, size), Image.LANCZOS)


def ctk_glyph(name: str, size: int, color: str):
    img = glyph(name, size, color)
    if img is None:
        return None
    return ctk.CTkImage(light_image=img, dark_image=img, size=(size, size))


@lru_cache(maxsize=256)
def _avatar(letter: str, c1: str, c2: str, size: int):
    if not _PIL:
        return None
    s = size * 2
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    grad = linear(s, s, c1, c2, vertical=True)
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, s - 1, s - 1], radius=int(s * 0.30), fill=255)
    img.paste(grad.convert("RGB"), (0, 0), mask)
    # brillo superior
    gloss = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(gloss).ellipse([-s * 0.3, -s * 0.7, s * 1.3, s * 0.45], fill=(255, 255, 255, 40))
    img = Image.alpha_composite(img, Image.composite(gloss, Image.new("RGBA", (s, s)), mask))
    d = ImageDraw.Draw(img)
    font = _font(int(s * 0.5))
    try:
        bb = d.textbbox((0, 0), letter, font=font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        d.text(((s - tw) / 2 - bb[0], (s - th) / 2 - bb[1]), letter, font=font, fill=(255, 255, 255, 240))
    except Exception:
        pass
    return img.resize((size, size), Image.LANCZOS)


def avatar(name: str, accent: str, size: int = 46):
    """Avatar con degradado, brillo y esquinas redondeadas."""
    letter = (name.strip()[:1] or "?").upper()
    from . import theme
    c2 = theme._darken(accent, 0.22) if hasattr(theme, "_darken") else accent
    return _avatar(letter, accent, c2, size)


def _font(size: int):
    for name in ("segoeui.ttf", "arialbd.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


@lru_cache(maxsize=48)
def _shadow(w: int, h: int, margin: int, radius: int, color: str, alpha: int, blur: int):
    if not _PIL:
        return None
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([margin, margin + 3, w - margin, h - margin + 3],
                        radius=radius, fill=_rgb(color) + (alpha,))
    return img.filter(ImageFilter.GaussianBlur(blur))


def card_shadow(w, h, color="#000000", margin=11, radius=16, alpha=55, blur=8):
    """Sombra suave (halo difuminado) para dar elevacion a una tarjeta."""
    img = _shadow(int(w), int(h), margin, radius, color, alpha, blur)
    if img is None:
        return None
    return ctk.CTkImage(light_image=img, dark_image=img, size=(int(w), int(h)))


def soft_glow(size: int, color: str):
    """Círculo con brillo difuminado (para el estado vacío)."""
    if not _PIL:
        return None
    s = size
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse([s * 0.18, s * 0.18, s * 0.82, s * 0.82], fill=_rgb(color) + (90,))
    img = img.filter(ImageFilter.GaussianBlur(s * 0.08))
    return img
