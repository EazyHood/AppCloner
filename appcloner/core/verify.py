"""Verificacion de aislamiento: comprobar que el clon tiene su propia sesion.

La version anterior contaba archivos en la carpeta del clon y con ocho ya decia
"aislamiento confirmado". Eso mezclaba dos preguntas muy distintas:

    a) la app escribio algo en la carpeta del clon
    b) la app tiene ahi su SESION y no la comparte con la original

Cualquier app respeta %TEMP% y suelta cuatro archivos, asi que (a) se cumplia sola
y el veredicto salia en verde aunque la cuenta fuese la misma. Un aislamiento que
se declara bueno sin serlo es peor que no comprobar nada: el usuario se entera al
ver sus dos cuentas mezcladas.

Ahora se mira lo que de verdad importa:

- Si la estrategia pasa un **flag de perfil** (`--user-data-dir`, `-profile`,
  `-workdir`), la prueba es que exista el CONTENIDO propio de ese perfil: los
  archivos que un Chromium o un Electron crean para guardar la sesion.
- Si la estrategia solo **redirige el entorno**, la prueba es que haya datos reales
  bajo AppData del clon, sin contar temporales ni junctions.
- Si la app es de instancia unica o necesita escalado, se dice claro que la
  comprobacion por carpetas no puede confirmar nada.

El veredicto distingue tres estados en vez de un si/no, porque "todavia no se sabe"
(el clon no se ha abierto nunca) no es lo mismo que "no esta aislado".
"""
from __future__ import annotations

import os

from . import links
from .model import Clone

# Subcarpetas del perfil que cuentan como "datos reales" de la app. Se EXCLUYE
# Temp: casi cualquier app respeta %TEMP% aunque resuelva su AppData real via
# SHGetKnownFolderPath, asi que contar temporales daba falsos "aislado".
_REAL_SUBDIRS = ("profile", os.path.join("AppData", "Roaming"),
                 os.path.join("AppData", "Local"), "Home")

# Archivos que un Chromium/Electron crea SOLO cuando esa carpeta es su perfil de
# verdad. Encontrar cualquiera es prueba fuerte de que el flag surtio efecto.
_PROFILE_MARKERS = (
    "Local State", "Preferences", "Secure Preferences", "Cookies",
    "Network", "Default", "Session Storage", "Local Storage",
    "prefs.js", "places.sqlite", "cookies.sqlite",       # Firefox
    "tdata",                                             # Telegram
)

# Estados del veredicto.
ISOLATED = "aislado"
SHARED = "compartido"
UNKNOWN = "sin_datos"


def profile_file_count(clone: Clone) -> int:
    """Archivos con datos reales en el perfil del clon (sin Temp ni enlaces)."""
    root = clone.profile_dir
    if not root.exists():
        return 0
    n = 0
    for sub in _REAL_SUBDIRS:
        d = root / sub
        if not d.exists():
            continue
        for _f in links.walk_files(d):
            n += 1
            if n > 60:
                return n
    return n


def has_profile_markers(clone: Clone) -> bool:
    """True si en el perfil del clon hay senales de una sesion propia de la app."""
    prof = clone.profile_dir / "profile"
    if not prof.is_dir():
        return False
    try:
        names = {e.name for e in os.scandir(prof)}
    except OSError:
        return False
    return any(m in names for m in _PROFILE_MARKERS)


def state(clone: Clone) -> tuple[str, str]:
    """(estado, motivo) con el aislamiento del clon. Llamar tras abrirlo."""
    from .i18n import tr
    strat = clone.strategy
    n = profile_file_count(clone)

    if n == 0 and not has_profile_markers(clone):
        return UNKNOWN, tr("Todavia no hay datos del clon. Abrelo, usalo un momento "
                           "y vuelve a comprobar.")

    if strat.extra_args:
        # La app recibe su flag oficial de perfil: hay que ver su contenido propio.
        if has_profile_markers(clone):
            return ISOLATED, tr("Aislamiento confirmado: la app creo su propia sesion "
                                "en la carpeta del clon.")
        return SHARED, tr("Hay archivos del clon, pero no la sesion de la app. Es "
                          "probable que siga usando la cuenta de la app original.\n\n"
                          "Suele pasar si el clon apunta a un lanzador en vez de al "
                          "ejecutable de la app. Usa «Diagnostico» para verlo.")

    if strat.needs_escalation:
        return UNKNOWN, tr("Esta app usa un bloqueo de instancia unica o guarda la "
                           "sesion en el registro: comprobandolo por carpetas no se "
                           "puede confirmar. Usa Sandboxie o otra cuenta de Windows y "
                           "compruebalo abriendo las dos a la vez.")

    if n >= 8:
        return ISOLATED, tr("La app esta guardando sus datos en la carpeta del clon.\n\n"
                            "Aviso: esta app se aisla redirigiendo carpetas. Si tambien "
                            "guarda algo en el registro de Windows, eso lo comparte con "
                            "la app original.")
    return SHARED, tr("La carpeta del clon esta casi vacia: es probable que esta app no "
                      "respete el aislamiento por carpeta (rutas fijas o registro). "
                      "Prueba el modo Sandboxie o otra cuenta de Windows.")


def verdict(clone: Clone) -> tuple[bool, str]:
    """(aislado_ok, motivo). Se conserva por compatibilidad con la UI y las pruebas."""
    st, msg = state(clone)
    return st == ISOLATED, msg
