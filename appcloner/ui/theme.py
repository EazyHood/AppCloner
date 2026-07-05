"""Tema visual de AppCloner: paleta profesional clara (por defecto) u oscura.

Se evita el aspecto tipico "de IA" (violeta neon sobre fondo casi negro): la
paleta clara es un lienzo neutro calido con superficies blancas, bordes finos y
un unico acento azul sobrio; la oscura es un gris profesional, tambien sin neon.
Los colores se exponen como atributos del modulo y `apply(mode)` los reasigna;
la ventana se reconstruye tras cambiar de modo para que tomen efecto.
"""
from __future__ import annotations

FONT = "Segoe UI"

# Paleta de identidad por clon (tonos sobrios, legibles en claro y oscuro).
CLONE_COLORS = [
    "#3b6fd4", "#1f9b8e", "#3a9e57", "#d99a2b",
    "#d8574e", "#7a5cd0", "#c8578a", "#5b7089",
]

LIGHT = {
    "bg": "#f3f5fa", "bg2": "#e8ecf5", "sidebar": "#ffffff", "topbar": "#ffffff",
    "card": "#ffffff", "card_hover": "#f5f8ff", "input": "#f7f9fc",
    "input_border": "#d4dae2", "stroke": "#e4e7ec", "stroke_soft": "#eef0f3",
    "text": "#161b26", "muted": "#5c6472", "faint": "#98a0af",
    "accent": "#2b5fd0", "accent2": "#5b76f0", "accent_hover": "#2450b4", "accent_soft": "#e9eefb",
    "on_accent": "#ffffff",
    "green": "#1a8f4e", "green_soft": "#e4f6ea",
    "amber": "#96660a", "amber_soft": "#f9efd8",
    "red": "#cf3d36", "red_hover": "#b5322c", "red_soft": "#fbe7e5",
    "shadow": "#d7dce6",
}

DARK = {
    "bg": "#14161b", "bg2": "#0d0f14", "sidebar": "#191c22", "topbar": "#191c22",
    "card": "#1f232b", "card_hover": "#272c35", "input": "#1c1f26",
    "input_border": "#343b45", "stroke": "#2c313a", "stroke_soft": "#23272e",
    "text": "#e9ecf3", "muted": "#98a1b1", "faint": "#5f6672",
    "accent": "#4d82f0", "accent2": "#7a63f0", "accent_hover": "#3f70d8", "accent_soft": "#1f2b45",
    "on_accent": "#ffffff",
    "green": "#35bd6c", "green_soft": "#16301f",
    "amber": "#e0a53a", "amber_soft": "#322810",
    "red": "#ef6a61", "red_hover": "#d8564d", "red_soft": "#331f1e",
    "shadow": "#0a0c10",
}

# Alto contraste (accesibilidad): negro puro, texto blanco, bordes marcados.
HIGH_CONTRAST = {
    "bg": "#000000", "bg2": "#000000", "accent2": "#ffff00",
    "sidebar": "#000000", "topbar": "#000000",
    "card": "#000000", "card_hover": "#1a1a1a", "input": "#000000",
    "input_border": "#ffffff", "stroke": "#ffffff", "stroke_soft": "#c8c8c8",
    "text": "#ffffff", "muted": "#f0f000", "faint": "#c8c8c8",
    "accent": "#ffff00", "accent_hover": "#e6e600", "accent_soft": "#333300",
    "on_accent": "#000000",
    "green": "#00ff5f", "green_soft": "#003315",
    "amber": "#ffb000", "amber_soft": "#332400",
    "red": "#ff5050", "red_hover": "#ff3030", "red_soft": "#330f0f",
    "shadow": "#000000",
}

# Atributos exportados (se rellenan en apply()).
BG = BG2 = SIDEBAR = TOPBAR = CARD = CARD_HOVER = INPUT = INPUT_BORDER = ""
STROKE = STROKE_SOFT = TEXT = MUTED = FAINT = ACCENT = ACCENT2 = ACCENT_HOVER = ""
ACCENT_SOFT = ON_ACCENT = GREEN = GREEN_SOFT = AMBER = AMBER_SOFT = ""
RED = RED_HOVER = RED_SOFT = SHADOW = ""
MODE = "light"


def apply(mode: str, high_contrast: bool = False, accent: str | None = None) -> str:
    """Aplica la paleta y devuelve el modo efectivo.

    high_contrast fuerza la paleta accesible; `accent` (hex) sustituye el color
    de acento (p. ej. el de Windows) si se pasa.
    """
    global MODE
    global BG, BG2, SIDEBAR, TOPBAR, CARD, CARD_HOVER, INPUT, INPUT_BORDER, STROKE, STROKE_SOFT
    global TEXT, MUTED, FAINT, ACCENT, ACCENT2, ACCENT_HOVER, ACCENT_SOFT, ON_ACCENT
    global GREEN, GREEN_SOFT, AMBER, AMBER_SOFT, RED, RED_HOVER, RED_SOFT, SHADOW
    if high_contrast:
        MODE = "dark"
        p = HIGH_CONTRAST
    else:
        MODE = "dark" if mode == "dark" else "light"
        p = DARK if MODE == "dark" else LIGHT
    BG, BG2, SIDEBAR, TOPBAR = p["bg"], p["bg2"], p["sidebar"], p["topbar"]
    CARD, CARD_HOVER, INPUT = p["card"], p["card_hover"], p["input"]
    INPUT_BORDER, STROKE, STROKE_SOFT = p["input_border"], p["stroke"], p["stroke_soft"]
    TEXT, MUTED, FAINT = p["text"], p["muted"], p["faint"]
    ACCENT, ACCENT2, ACCENT_HOVER, ACCENT_SOFT = p["accent"], p["accent2"], p["accent_hover"], p["accent_soft"]
    ON_ACCENT = p["on_accent"]
    GREEN, GREEN_SOFT = p["green"], p["green_soft"]
    AMBER, AMBER_SOFT = p["amber"], p["amber_soft"]
    RED, RED_HOVER, RED_SOFT = p["red"], p["red_hover"], p["red_soft"]
    SHADOW = p["shadow"]
    if accent and not high_contrast:
        ACCENT = accent
        ACCENT_HOVER = _darken(accent, 0.12)
        ACCENT2 = _lighten(accent, 0.18)
    return MODE


def _lighten(hex_color: str, amount: float) -> str:
    try:
        h = hex_color.lstrip("#")
        r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
        r, g, b = (int(c + (255 - c) * amount) for c in (r, g, b))
        return f"#{r:02x}{g:02x}{b:02x}"
    except (ValueError, IndexError):
        return hex_color


def _darken(hex_color: str, amount: float) -> str:
    try:
        h = hex_color.lstrip("#")
        r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
        r, g, b = (int(c * (1 - amount)) for c in (r, g, b))
        return f"#{r:02x}{g:02x}{b:02x}"
    except (ValueError, IndexError):
        return hex_color


def reliability_colors(reliability: str) -> tuple[str, str]:
    """(texto, fondo) para el distintivo de fiabilidad."""
    return {
        "alta": (GREEN, GREEN_SOFT),
        "media": (AMBER, AMBER_SOFT),
        "baja": (RED, RED_SOFT),
    }.get(reliability, (MUTED, STROKE_SOFT))


def font(size: int = 13, weight: str = "normal"):
    import customtkinter as ctk
    return ctk.CTkFont(family=FONT, size=size, weight=weight)


apply("light")
