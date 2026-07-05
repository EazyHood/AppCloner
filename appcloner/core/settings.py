"""Ajustes globales de la app (tema, vista, orden) en settings.json."""
from __future__ import annotations

import json

from . import paths

_DEFAULTS = {
    "theme": "light",     # light | dark | system
    "view": "grid",       # grid | list
    "sort": "manual",     # manual | name | recent | used
    "language": "system", # es | en | zh | pt | fr | de | system
}


class Settings:
    def __init__(self) -> None:
        self.data = dict(_DEFAULTS)
        self.load()

    def _file(self):
        return paths.data_dir() / "settings.json"

    def load(self) -> None:
        f = self._file()
        if f.exists():
            try:
                self.data.update(json.loads(f.read_text(encoding="utf-8")))
            except (json.JSONDecodeError, OSError):
                pass

    def save(self) -> None:
        try:
            self._file().write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        except OSError:
            pass

    def get(self, key: str):
        return self.data.get(key, _DEFAULTS.get(key))

    def set(self, key: str, value) -> None:
        self.data[key] = value
        self.save()


def resolve_theme(mode: str) -> str:
    """Convierte 'system' en 'light'/'dark' segun el tema de Windows."""
    if mode in ("light", "dark"):
        return mode
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        winreg.CloseKey(key)
        return "light" if val == 1 else "dark"
    except OSError:
        return "light"
