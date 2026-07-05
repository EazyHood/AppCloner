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
    "bg": "#f4f5f7", "sidebar": "#ffffff", "topbar": "#ffffff",
    "card": "#ffffff", "card_hover": "#f6f8fb", "input": "#ffffff",
    "input_border": "#d4dae2", "stroke": "#e4e7ec", "stroke_soft": "#eef0f3",
    "text": "#1a1e27", "muted": "#5c6472", "faint": "#98a0af",
    "accent": "#2b5fd0", "accent_hover": "#2450b4", "accent_soft": "#e9eefb",
    "on_accent": "#ffffff",
    "green": "#1a8f4e", "green_soft": "#e4f6ea",
    "amber": "#96660a", "amber_soft": "#f9efd8",
    "red": "#cf3d36", "red_hover": "#b5322c", "red_soft": "#fbe7e5",
    "shadow": "#e9ebef",
}

DARK = {
    "bg": "#15171c", "sidebar": "#1b1e24", "topbar": "#1b1e24",
    "card": "#202329", "card_hover": "#272b32", "input": "#202329",
    "input_border": "#343b45", "stroke": "#2c313a", "stroke_soft": "#23272e",
    "text": "#e7eaf0", "muted": "#98a1b1", "faint": "#5f6672",
    "accent": "#4d82f0", "accent_hover": "#3f70d8", "accent_soft": "#1f2b45",
    "on_accent": "#ffffff",
    "green": "#35bd6c", "green_soft": "#16301f",
    "amber": "#e0a53a", "amber_soft": "#322810",
    "red": "#ef6a61", "red_hover": "#d8564d", "red_soft": "#331f1e",
    "shadow": "#101215",
}

# Atributos exportados (se rellenan en apply()).
BG = SIDEBAR = TOPBAR = CARD = CARD_HOVER = INPUT = INPUT_BORDER = ""
STROKE = STROKE_SOFT = TEXT = MUTED = FAINT = ACCENT = ACCENT_HOVER = ""
ACCENT_SOFT = ON_ACCENT = GREEN = GREEN_SOFT = AMBER = AMBER_SOFT = ""
RED = RED_HOVER = RED_SOFT = SHADOW = ""
MODE = "light"


def apply(mode: str) -> str:
    """Aplica la paleta 'light' u 'oscura' y devuelve el modo efectivo."""
    global MODE
    global BG, SIDEBAR, TOPBAR, CARD, CARD_HOVER, INPUT, INPUT_BORDER, STROKE, STROKE_SOFT
    global TEXT, MUTED, FAINT, ACCENT, ACCENT_HOVER, ACCENT_SOFT, ON_ACCENT
    global GREEN, GREEN_SOFT, AMBER, AMBER_SOFT, RED, RED_HOVER, RED_SOFT, SHADOW
    MODE = "dark" if mode == "dark" else "light"
    p = DARK if MODE == "dark" else LIGHT
    BG, SIDEBAR, TOPBAR = p["bg"], p["sidebar"], p["topbar"]
    CARD, CARD_HOVER, INPUT = p["card"], p["card_hover"], p["input"]
    INPUT_BORDER, STROKE, STROKE_SOFT = p["input_border"], p["stroke"], p["stroke_soft"]
    TEXT, MUTED, FAINT = p["text"], p["muted"], p["faint"]
    ACCENT, ACCENT_HOVER, ACCENT_SOFT = p["accent"], p["accent_hover"], p["accent_soft"]
    ON_ACCENT = p["on_accent"]
    GREEN, GREEN_SOFT = p["green"], p["green_soft"]
    AMBER, AMBER_SOFT = p["amber"], p["amber_soft"]
    RED, RED_HOVER, RED_SOFT = p["red"], p["red_hover"], p["red_soft"]
    SHADOW = p["shadow"]
    return MODE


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
