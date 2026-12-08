"""Organizar las ventanas de los clones en mosaico (AppCloner Plus).

Con cuatro cuentas abiertas a la vez, lo habitual es querer verlas todas: cuatro
ventanas repartidas en el monitor en vez de cuatro ventanas una encima de otra.
Esto calcula el reparto; `winextra.place_window` mueve cada ventana.

El calculo vive aparte de las llamadas a Windows a proposito: son cuentas con
enteros que se pueden probar enteras, y es donde estan los fallos que se ven
(una columna de un pixel de mas, una fila que no llega al borde).
"""
from __future__ import annotations

import math

LAYOUTS = ("grid", "columns", "rows")


def grid_shape(n: int, landscape: bool = True) -> tuple[int, int]:
    """(columnas, filas) para repartir `n` ventanas.

    En un monitor apaisado sobran columnas y faltan filas, asi que se prefieren
    columnas: 2 ventanas van lado a lado, 3 son dos arriba y una abajo, 6 son 3x2.
    En uno vertical, al reves.
    """
    n = max(1, int(n))
    major = math.ceil(math.sqrt(n))
    minor = math.ceil(n / major)
    return (major, minor) if landscape else (minor, major)


def _cuts(start: int, length: int, parts: int) -> list[tuple[int, int]]:
    """Parte un tramo en `parts` trozos que lo cubren ENTERO, sin huecos ni solapes.

    Repartir `length // parts` a cada uno deja sin cubrir los pixeles del resto
    (1920 entre 7 son 274 y sobran 2): se calculan los bordes y no los anchos.
    """
    edges = [start + (length * i) // parts for i in range(parts + 1)]
    return [(edges[i], edges[i + 1] - edges[i]) for i in range(parts)]


def tile_rects(area: tuple[int, int, int, int], n: int,
               layout: str = "grid") -> list[tuple[int, int, int, int]]:
    """Rectangulos (x, y, ancho, alto) para `n` ventanas dentro de `area`.

    En cuadricula las ventanas se reparten entre las filas lo mas parejo posible
    y cada fila llena todo el ancho: con 3 ventanas son dos arriba y una abajo
    ocupando la mitad inferior entera, no una cuadricula 2x2 con un hueco.
    """
    x, y, w, h = (int(v) for v in area)
    n = int(n)
    if n <= 0 or w <= 0 or h <= 0:
        return []
    if layout == "columns":
        return [(cx, y, cw, h) for cx, cw in _cuts(x, w, n)]
    if layout == "rows":
        return [(x, cy, w, ch) for cy, ch in _cuts(y, h, n)]
    _cols, rows = grid_shape(n, landscape=w >= h)
    base, extra = divmod(n, rows)
    out: list[tuple[int, int, int, int]] = []
    for i, (cy, ch) in enumerate(_cuts(y, h, rows)):
        # Las que sobran del reparto exacto van a las filas de arriba.
        for cx, cw in _cuts(x, w, base + (1 if i < extra else 0)):
            out.append((cx, cy, cw, ch))
    return out


def arrange(windows, area, layout: str = "grid", place=None) -> int:
    """Coloca `windows` (identificadores de ventana) en `area`. Devuelve cuantas.

    `place(hwnd, x, y, w, h) -> bool` es `winextra.place_window` salvo en las
    pruebas.
    """
    windows = list(windows)
    if place is None:
        from . import winextra
        place = winextra.place_window
    done = 0
    for hwnd, (x, y, w, h) in zip(windows, tile_rects(area, len(windows), layout)):
        try:
            if place(hwnd, x, y, w, h):
                done += 1
        except Exception:
            continue                      # una ventana que se cerro a mitad no para el resto
    return done
