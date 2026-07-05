"""Icono en la bandeja del sistema con acceso rapido a los clones (7).

Usa pystray en un hilo aparte; todas las acciones se reenvian al hilo de la
interfaz con `app.after`. Es totalmente opcional: si pystray no esta o falla, el
gestor funciona igual sin bandeja.
"""
from __future__ import annotations

import threading

try:
    import pystray
    from PIL import Image
    _OK = True
except Exception:  # pragma: no cover
    _OK = False

from ..core import paths
from ..core.i18n import tr


class Tray:
    def __init__(self, app):
        self.app = app
        self.icon = None
        self._thread = None

    def available(self) -> bool:
        return _OK

    def start(self):
        if not _OK or self.icon is not None:
            return
        try:
            image = Image.open(paths.resource("appcloner/assets/appcloner.png")).convert("RGBA")
        except Exception:
            image = Image.new("RGBA", (64, 64), (43, 95, 208, 255))
        self.icon = pystray.Icon("AppCloner", image, "AppCloner", menu=self._menu())
        self._thread = threading.Thread(target=self.icon.run, daemon=True)
        self._thread.start()

    def _menu(self):
        def do(fn, *a):
            return lambda *_: self.app.after(0, lambda: fn(*a))

        items = [pystray.MenuItem(tr("Abrir AppCloner"), do(self.app.show_from_tray),
                                  default=True)]
        clones = [c for c in self.app.manager.clones if not c.archived][:12]
        if clones:
            sub = [pystray.MenuItem(c.name, do(self.app.launch_clone, c)) for c in clones]
            items.append(pystray.MenuItem(tr("Abrir un clon"), pystray.Menu(*sub)))
        profs = self.app.manager.profiles.profiles[:8]
        if profs:
            sub = [pystray.MenuItem(p.name, do(self.app.run_profile, p)) for p in profs]
            items.append(pystray.MenuItem(tr("Perfiles de arranque"), pystray.Menu(*sub)))
        items.append(pystray.Menu.SEPARATOR)
        items.append(pystray.MenuItem(tr("Cerrar todos los clones"), do(self.app.close_all)))
        items.append(pystray.MenuItem(tr("Salir"), do(self.app.quit_app)))
        return pystray.Menu(*items)

    def refresh(self):
        if self.icon is not None:
            try:
                self.icon.menu = self._menu()
                self.icon.update_menu()
            except Exception:
                pass

    def stop(self):
        if self.icon is not None:
            try:
                self.icon.stop()
            except Exception:
                pass
            self.icon = None
