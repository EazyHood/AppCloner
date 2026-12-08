"""Ajustes globales de la app (tema, vista, orden) en settings.json."""
from __future__ import annotations

import json

from . import paths

_DEFAULTS = {
    "theme": "light",        # light | dark | system
    "view": "grid",          # grid | list | icons
    "sort": "manual",        # manual | name | recent | used
    "language": "en",        # en | es | zh | pt | fr | de | system (English by default)
    "ui_scale": 1.0,         # 0.8 .. 1.5 (accesibilidad)
    "high_contrast": False,  # tema de alto contraste (accesibilidad)
    "reduce_motion": False,  # sin animaciones (accesibilidad)
    "accent_from_windows": False,  # usar el color de acento de Windows
    "trash_days": 30,        # retencion de la papelera
    "confirm_delete": True,  # pedir confirmacion al eliminar
    "check_updates": True,   # comprobar actualizaciones al arrancar
    # Descargar la version nueva, comprobar su SHA256 y dejarla lista; se instala
    # al cerrar la app (o al pulsar «Reiniciar ahora»), nunca de golpe mientras
    # se esta usando. Solo aplica al .exe portable: desde fuente, con winget o
    # instalado en Program Files no se toca nada (ver core/selfupdate.py).
    "auto_update": True,
    "minimize_to_tray": False,  # cerrar la ventana -> a la bandeja
    "notifications": True,   # notificaciones nativas de Windows
    "first_run_done": False, # ya se mostro el asistente de bienvenida
    "context_menu": False,   # entrada 'Clonar con AppCloner' en el Explorador
    # --- AppCloner Plus (ver core/license.py). Nada de lo de arriba depende de esto.
    "plus_trial_started": "",       # dia (UTC) en que empezo la prueba de 14 dias
    "plus_trial_over_seen": False,  # ya se aviso de que la prueba termino
    "autobackup_enabled": False,    # copias automaticas de las sesiones
    "autobackup_dir": "",           # vacio = la carpeta Backups de los datos de AppCloner
    "autobackup_when": "DAILY",     # DAILY | WEEKLY
    "autobackup_time": "13:00",     # HH:MM, 24 h
    "autobackup_keep": 5,           # copias que se conservan de cada clon
    "autobackup_anchor": "",        # dia en que se fijo el horario (inicio de la tarea)
    "hotkeys": [],                  # [{"combo": "Ctrl+Alt+1", "action": "clone:<id>"}]
    "layout_mode": "grid",          # grid | columns | rows
    "layout_monitor": 0,            # monitor donde se organizan las ventanas
    "layout_profiles": False,       # organizar tambien al abrir un perfil de arranque
}


class Settings:
    def __init__(self) -> None:
        # Copia tambien las listas: con `dict(_DEFAULTS)` a secas, la lista vacia
        # de `hotkeys` seria LA MISMA en todas las instancias y en los valores por
        # defecto, y anadirle algo en una cambiaria las demas.
        self.data = {k: (list(v) if isinstance(v, list) else v) for k, v in _DEFAULTS.items()}
        self.load()

    def _file(self):
        return paths.data_dir() / "settings.json"

    def load(self) -> None:
        f = self._file()
        for cand in (f, f.with_suffix(f.suffix + ".bak")):
            if not cand.exists():
                continue
            try:
                self.data.update(json.loads(cand.read_text(encoding="utf-8")))
                return
            except (json.JSONDecodeError, OSError):
                continue

    def save(self) -> None:
        try:
            paths.write_atomic(self._file(), json.dumps(self.data, indent=2))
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
