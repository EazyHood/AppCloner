"""Pruebas del mosaico de ventanas (AppCloner Plus).

Casi todo es aritmetica, y es donde estan los fallos que se ven a simple vista:
un pixel sin cubrir en el borde derecho, dos ventanas que se pisan, una fila que
deja un hueco. Se comprueba la propiedad entera —los rectangulos cubren el area
exacta y no se solapan— para todos los tamanos, no tres ejemplos elegidos.
"""
import pytest

from appcloner.core import tiling, winextra

FULL_HD = (0, 0, 1920, 1040)
SECOND = (-1080, 137, 1080, 1870)       # monitor vertical a la izquierda (x negativa)
ODD = (7, 13, 1367, 761)                # nada divide exacto


def area_of(rects):
    return sum(w * h for _x, _y, w, h in rects)


def overlap(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


@pytest.mark.parametrize("area", [FULL_HD, SECOND, ODD])
@pytest.mark.parametrize("layout", tiling.LAYOUTS)
def test_tiles_cover_the_area_exactly_and_never_overlap(area, layout):
    x0, y0, w0, h0 = area
    for n in range(1, 17):
        rects = tiling.tile_rects(area, n, layout)
        assert len(rects) == n, (layout, n)
        assert area_of(rects) == w0 * h0, (layout, n)          # ni un pixel de mas o de menos
        for i, r in enumerate(rects):
            x, y, w, h = r
            assert w > 0 and h > 0
            assert x >= x0 and y >= y0 and x + w <= x0 + w0 and y + h <= y0 + h0
            for other in rects[i + 1:]:
                assert not overlap(r, other), (layout, n, r, other)


def test_grid_shapes_people_expect():
    assert tiling.tile_rects(FULL_HD, 1) == [FULL_HD]
    # Dos: lado a lado en apaisado.
    assert tiling.tile_rects(FULL_HD, 2) == [(0, 0, 960, 1040), (960, 0, 960, 1040)]
    # Tres: dos arriba y una abajo que ocupa todo el ancho (sin hueco).
    assert tiling.tile_rects(FULL_HD, 3) == [
        (0, 0, 960, 520), (960, 0, 960, 520), (0, 520, 1920, 520)]
    # Cuatro: 2x2. Seis: 3x2.
    assert len({r[1] for r in tiling.tile_rects(FULL_HD, 4)}) == 2
    six = tiling.tile_rects(FULL_HD, 6)
    assert [r[2] for r in six] == [640] * 6 and len({r[1] for r in six}) == 2
    # Siete: 3 + 2 + 2, mas parejo que 3 + 3 + 1.
    rows = {}
    for r in tiling.tile_rects(FULL_HD, 7):
        rows.setdefault(r[1], []).append(r)
    assert [len(v) for _k, v in sorted(rows.items())] == [3, 2, 2]


def test_a_portrait_monitor_stacks_instead_of_squeezing_columns():
    two = tiling.tile_rects(SECOND, 2)
    assert two[0][2] == two[1][2] == 1080 and two[0][1] != two[1][1]
    assert tiling.grid_shape(2, landscape=False) == (1, 2)
    assert tiling.grid_shape(2, landscape=True) == (2, 1)
    assert tiling.grid_shape(6, landscape=True) == (3, 2)
    assert tiling.grid_shape(6, landscape=False) == (2, 3)


def test_columns_and_rows_layouts():
    cols = tiling.tile_rects(FULL_HD, 3, "columns")
    assert [r[0] for r in cols] == [0, 640, 1280] and all(r[3] == 1040 for r in cols)
    rows = tiling.tile_rects(FULL_HD, 2, "rows")
    assert rows == [(0, 0, 1920, 520), (0, 520, 1920, 520)]
    # Un nombre de disposicion desconocido cae en la cuadricula, no en un error.
    assert tiling.tile_rects(FULL_HD, 4, "espiral") == tiling.tile_rects(FULL_HD, 4, "grid")


def test_nothing_to_tile_is_an_empty_plan_not_a_crash():
    assert tiling.tile_rects(FULL_HD, 0) == []
    assert tiling.tile_rects(FULL_HD, -3) == []
    assert tiling.tile_rects((0, 0, 0, 1040), 3) == []
    assert tiling.arrange([], FULL_HD, place=lambda *a: True) == 0


def test_arrange_places_each_window_and_survives_one_that_vanished():
    placed = []

    def place(hwnd, x, y, w, h):
        if hwnd == "cerrada":
            raise OSError("la ventana ya no existe")
        placed.append((hwnd, x, y, w, h))
        return hwnd != "rebelde"            # una que no se deja mover

    done = tiling.arrange(["a", "cerrada", "rebelde", "d"], FULL_HD, "grid", place=place)
    assert done == 2
    assert placed[0] == ("a", 0, 0, 960, 520)
    assert placed[-1] == ("d", 960, 520, 960, 520)        # cada una en SU casilla


def test_frame_margins_compensate_the_invisible_border_only_when_sane():
    outer = (93, 100, 1067, 720)            # rectangulo de la ventana
    visible = (100, 100, 1060, 713)         # lo que se ve: 7 px menos por tres lados
    assert winextra.frame_margins(outer, visible) == (7, 0, 7, 7)
    # Medidas en escalas distintas (proceso sin reconocimiento de PPP): no se toca nada.
    assert winextra.frame_margins(outer, (150, 150, 1590, 1069)) == (0, 0, 0, 0)
    assert winextra.frame_margins(outer, (60, 100, 1060, 713)) == (0, 0, 0, 0)
    assert winextra.frame_margins(outer, outer) == (0, 0, 0, 0)


def test_window_helpers_refuse_nonsense_without_touching_anything():
    assert winextra.place_window(0, 0, 0, 100, 100) is False
    assert winextra.place_window(None, 0, 0, 100, 100) is False
    assert winextra.focus_window(0) is False
    assert winextra.window_of_pid(None) is None and winextra.window_of_pid(0) is None
    # Un identificador que no es de ninguna ventana: no se mueve ni se enfoca nada.
    assert winextra.place_window(0x7FFFFFF0, 0, 0, 100, 100) is False
    assert winextra.focus_window(0x7FFFFFF0) is False


def test_work_area_is_inside_its_monitor():
    mons = winextra.monitors()
    if not mons:
        pytest.skip("sin monitores (sesion sin escritorio)")
    for m in mons:
        x, y, w, h = m["work"]
        assert w > 0 and h > 0
        assert x >= m["x"] and y >= m["y"]
        assert x + w <= m["x"] + m["w"] and y + h <= m["y"] + m["h"]
    assert winextra.work_area(0) == tuple(mons[0]["work"])
    assert winextra.work_area(99) is not None             # indice imposible: el principal
