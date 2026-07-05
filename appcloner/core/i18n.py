"""Internacionalizacion: tr() traduce las cadenas de la interfaz al idioma activo.

Diseno tipo gettext: la cadena en espanol ES la clave. Cada idioma tiene un JSON
en assets/i18n/<codigo>.json con {"cadena en espanol": "traduccion"}. Si falta
una traduccion se muestra el espanol (nunca se rompe la interfaz). El idioma
"system" se resuelve con el idioma de Windows del usuario.
"""
from __future__ import annotations

import json
import locale
from pathlib import Path

from . import paths

# Codigo -> nombre nativo (lo que ve el usuario en el selector).
LANGS = {
    "es": "Español",
    "en": "English",
    "zh": "中文",
    "pt": "Português",
    "fr": "Français",
    "de": "Deutsch",
}

_current = "es"
_table: dict[str, str] = {}


def detect_system_lang() -> str:
    """Idioma de la interfaz de Windows, acotado a los soportados."""
    code = ""
    try:
        import ctypes
        lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        code = locale.windows_locale.get(lang_id, "")[:2]
    except Exception:
        pass
    if not code:
        try:
            code = (locale.getlocale()[0] or "")[:2]
        except Exception:
            code = ""
    code = code.lower()
    return code if code in LANGS else "en"


def set_language(code: str) -> str:
    """Activa un idioma ('es', 'en', ... o 'system'). Devuelve el efectivo."""
    global _current, _table
    if code == "system" or code not in LANGS:
        code = detect_system_lang() if code == "system" else "es"
    _current = code
    _table = {}
    if code != "es":
        try:
            f = Path(paths.resource(f"appcloner/assets/i18n/{code}.json"))
            _table = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            _table = {}
    return _current


def current() -> str:
    return _current


def tr(text: str) -> str:
    """Traduce una cadena (clave en espanol) al idioma activo."""
    return _table.get(text, text)
