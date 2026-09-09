"""Pruebas de los dialogos de duplicado, sin mostrar ninguna ventana.

La raiz se retira (`withdraw`) antes de cualquier `update`, asi que Tk nunca llega
a mapear una ventana: no aparece nada en pantalla ni se roba el foco. Aun asi los
widgets se construyen de verdad, que es lo que hay que comprobar — un nombre de
color mal escrito o un metodo que no existe en el gestor solo salen aqui, porque
la interfaz se traga las excepciones de los callbacks y el fallo se ve en tiempo
de uso, no en tiempo de prueba.
"""
import os

import pytest

from appcloner.core import i18n, paths
from appcloner.core.manager import Manager

ctk = pytest.importorskip("customtkinter")
tk = pytest.importorskip("tkinter")


@pytest.fixture(scope="module")
def root():
    """Una sola raiz de Tk para todo el modulo.

    Tk admite una raiz por proceso: crear y destruir un `CTk()` por prueba deja el
    interprete en un estado del que la siguiente construccion no se recupera (se
    veia como un «sin display» intermitente en mitad de la tanda).
    """
    try:
        r = ctk.CTk()
    except tk.TclError:                       # sin escritorio disponible
        pytest.skip("sin display")
    r.withdraw()                              # nunca se mapea: no se ve, no roba foco
    yield r
    try:
        r.destroy()
    except tk.TclError:
        pass


class FakeApp:
    """Lo minimo que los dialogos le piden a la ventana principal."""

    def __init__(self, manager):
        self.manager = manager


def _clone_with_session(m: Manager, name="Cuenta 1"):
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                       "System32", "notepad.exe")
    c = m.create(name, exe)
    prof = paths.profile_path(c.id) / "profile"
    prof.mkdir(parents=True, exist_ok=True)
    (prof / "Local State").write_text("{}", encoding="utf-8")
    (prof / "Cookies").write_bytes(b"SQLite format 3\x00" + b"x" * 100)
    (prof / "lockfile").write_text("host", encoding="utf-8")
    return c


def test_duplicate_dialog_builds_and_returns_a_plan(root):
    from appcloner.ui.duplicate import DuplicateDialog

    m = Manager()
    # Nombre propio de esta prueba: el almacen de datos es de toda la tanda y
    # «Cuenta 2» ya existe si test_duplicate.py corrio antes.
    src = _clone_with_session(m, "Dialogo 1")
    dlg = DuplicateDialog(root, FakeApp(m), src)
    dlg.withdraw()
    root.update_idletasks()

    assert dlg._can_copy, dlg._why
    assert dlg.name.get() == "Dialogo 2"
    assert dlg.names() == ["Dialogo 2"]

    dlg.count.set("3")
    assert dlg.names() == ["Dialogo 2", "Dialogo 3", "Dialogo 4"]

    dlg._save()
    assert dlg.result["copy_session"] is True
    assert dlg.result["names"] == ["Dialogo 2", "Dialogo 3", "Dialogo 4"]
    assert dlg.result["accent"] is None          # automatico por defecto


def test_duplicate_dialog_explains_why_it_cannot_copy(root):
    from appcloner.ui.duplicate import DuplicateDialog

    m = Manager()
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                       "System32", "notepad.exe")
    empty = m.create("Sin sesion", exe)
    dlg = DuplicateDialog(root, FakeApp(m), empty)
    dlg.withdraw()
    root.update_idletasks()

    assert not dlg._can_copy and dlg._why
    dlg._save()
    # Sin sesion que copiar, el plan nunca pide copiarla aunque el radio lo diga.
    assert dlg.result["copy_session"] is False


def test_copy_session_dialog_lists_only_clones_with_session(root):
    from appcloner.ui.duplicate import CopySessionDialog

    m = Manager()
    src = _clone_with_session(m, "Con sesion")
    exe = src.target
    dst = m.create("Destino vacio", exe)
    otro = m.create("Otro vacio", exe)

    dlg = CopySessionDialog(root, FakeApp(m), dst)
    dlg.withdraw()
    root.update_idletasks()
    ids = {c.id for c in dlg._sources}
    assert src.id in ids                       # tiene sesion: es candidato
    assert dst.id not in ids                   # el destino no se ofrece a si mismo
    assert otro.id not in ids                  # sin sesion: no hay nada que copiar
    dlg.src.set(next(k for k, v in dlg._labels.items() if v.id == src.id))
    dlg._save()
    assert dlg.result["source"].id == src.id


def test_progress_dialog_updates_and_cancels(root):
    from appcloner.ui.duplicate import ProgressDialog

    p = ProgressDialog(root, "probando")
    p.withdraw()
    root.update_idletasks()
    p.update_progress(0.5, "mitad")
    assert abs(p.bar.get() - 0.5) < 0.01
    assert not p.cancel_event.is_set()
    p._cancel()
    assert p.cancel_event.is_set()
    p.close()


@pytest.mark.parametrize("code", ["es", "en", "zh", "pt", "fr", "de"])
def test_duplicate_dialog_builds_in_every_language(root, code):
    from appcloner.ui.duplicate import DuplicateDialog

    i18n.set_language(code)
    try:
        m = Manager()
        src = _clone_with_session(m, f"Idioma {code} 1")
        dlg = DuplicateDialog(root, FakeApp(m), src)
        dlg.withdraw()
        root.update_idletasks()
        dlg._save()
        assert dlg.result["names"]
    finally:
        i18n.set_language("es")
