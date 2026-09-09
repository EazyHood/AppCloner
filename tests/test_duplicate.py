"""Pruebas del duplicado: nombres, colores y copia de la sesion.

Lo que se comprueba aqui es justo lo que hacia falso el duplicado anterior: que
el nombre continua la numeracion en vez de encadenar «(copia)», que el color no
se repite, y sobre todo que la sesion copiada llega ENTERA pero SIN los cerrojos
de instancia unica ni el contenido de los junctions, que son las dos cosas que
convierten una copia de perfil en un clon que no arranca o que pesa 700 MB.
"""
import os

from appcloner.core import duplicate as dup
from appcloner.core import links, paths
from appcloner.core.manager import Manager
from appcloner.core.model import ACCENTS


# ------------------------------------------------------------------ nombres --
def test_suggest_name_continues_numbering():
    assert dup.suggest_name("Claude cuenta 4", []) == "Claude cuenta 5"
    assert dup.suggest_name("Cuenta 4", ["Cuenta 5"]) == "Cuenta 6"
    assert dup.suggest_name("WhatsApp", []) == "WhatsApp 2"
    assert dup.suggest_name("WhatsApp", ["WhatsApp 2", "whatsapp 3"]) == "WhatsApp 4"


def test_suggest_name_does_not_stack_copy_suffixes():
    assert dup.suggest_name("Chrome (copia)", []) == "Chrome 2"
    assert dup.suggest_name("Chrome (copia) (copia)", []) == "Chrome 2"
    assert dup.suggest_name("Chrome (copy)", []) == "Chrome 2"


def test_suggest_names_are_unique_between_them():
    names = dup.suggest_names("Perfil 1", [], 3)
    assert names == ["Perfil 2", "Perfil 3", "Perfil 4"]
    assert len(set(names)) == 3


def test_next_accent_picks_least_used():
    taken = [ACCENTS[0], ACCENTS[0], ACCENTS[1]]
    assert dup.next_accent(ACCENTS, taken) == ACCENTS[2]
    # Con la paleta agotada por igual, vuelve al primero (estable, no aleatorio).
    assert dup.next_accent(ACCENTS, ACCENTS) == ACCENTS[0]


# ------------------------------------------------------------- copia de datos --
def _seed_profile(clone_id: str) -> None:
    """Perfil realista: sesion, cerrojo, cache y un junction hacia fuera."""
    root = paths.profile_path(clone_id)
    prof = root / "profile"
    (prof / "Default" / "Local Storage").mkdir(parents=True, exist_ok=True)
    (prof / "Local State").write_text('{"os_crypt": {}}', encoding="utf-8")
    (prof / "Default" / "Cookies").write_bytes(b"SQLite format 3\x00" + b"x" * 200)
    (prof / "Default" / "Local Storage" / "leveldb.log").write_bytes(b"y" * 100)
    # cerrojos: no deben viajar
    (prof / "lockfile").write_text("host-1234", encoding="utf-8")
    (prof / "Default" / "Local Storage" / "LOCK").write_bytes(b"")
    # cache: solo si se pide
    (prof / "Default" / "Cache").mkdir(parents=True, exist_ok=True)
    (prof / "Default" / "Cache" / "data_0").write_bytes(b"z" * 5000)
    # temporales del propio AppCloner
    (root / "Temp").mkdir(parents=True, exist_ok=True)
    (root / "Temp" / "scratch.tmp").write_bytes(b"t" * 50)


def test_copy_profile_carries_session_and_drops_locks_and_cache(tmp_path):
    m = Manager()
    src = m.create("Origen", os.environ.get("COMSPEC", "cmd.exe"))
    _seed_profile(src.id)

    dst = m.create("Destino", src.target)
    rep = dup.copy_profile(src.id, dst.id)

    out = paths.profile_path(dst.id) / "profile"
    assert (out / "Local State").exists()
    assert (out / "Default" / "Cookies").exists()
    assert (out / "Default" / "Local Storage" / "leveldb.log").exists()
    # los cerrojos se quedan en el origen
    assert not (out / "lockfile").exists()
    assert not (out / "Default" / "Local Storage" / "LOCK").exists()
    assert rep.skipped_locks >= 2
    # la cache y los temporales, tampoco
    assert not (out / "Default" / "Cache").exists()
    assert not (paths.profile_path(dst.id) / "Temp").exists()
    # los 3 de sesion: Local State, Cookies y el leveldb del almacenamiento local
    assert rep.files == 3 and not rep.errors and not rep.cancelled


def test_copy_profile_with_cache(tmp_path):
    m = Manager()
    src = m.create("ConCache", os.environ.get("COMSPEC", "cmd.exe"))
    _seed_profile(src.id)
    dst = m.create("ConCacheDest", src.target)
    dup.copy_profile(src.id, dst.id, include_cache=True)
    assert (paths.profile_path(dst.id) / "profile" / "Default" / "Cache" / "data_0").exists()


def test_copy_profile_does_not_follow_junctions(tmp_path):
    """Un junction reengancha la instalacion real: su contenido no es del clon."""
    m = Manager()
    src = m.create("ConEnlace", os.environ.get("COMSPEC", "cmd.exe"))
    _seed_profile(src.id)
    real = tmp_path / "instalacion_real"
    real.mkdir()
    (real / "app.dll").write_bytes(b"D" * 100000)
    link = paths.profile_path(src.id) / "AppData" / "Local" / "MiApp"
    link.parent.mkdir(parents=True, exist_ok=True)
    if not links.create(link, real):
        return                              # sin permisos para mklink: nada que probar
    dst = m.create("ConEnlaceDest", src.target)
    rep = dup.copy_profile(src.id, dst.id)
    assert not (paths.profile_path(dst.id) / "AppData" / "Local" / "MiApp").exists()
    assert rep.skipped_links >= 1
    assert rep.bytes < 100000               # no se llevo la instalacion dentro


def test_estimate_matches_what_gets_copied():
    m = Manager()
    src = m.create("Medido", os.environ.get("COMSPEC", "cmd.exe"))
    _seed_profile(src.id)
    n, size = dup.estimate(src.id)
    dst = m.create("MedidoDest", src.target)
    rep = dup.copy_profile(src.id, dst.id)
    assert n == rep.files and size == rep.bytes


def test_profile_in_use_is_false_when_closed():
    m = Manager()
    c = m.create("Cerrado", os.environ.get("COMSPEC", "cmd.exe"))
    _seed_profile(c.id)
    assert dup.profile_in_use(c.id) is False


# ----------------------------------------------------------------- manager ---
def test_manager_duplicate_names_colors_and_link(notepad):
    m = Manager()
    src = m.create("Cuenta 1", notepad)
    src.tags = ["trabajo"]
    src.notes = "una nota"
    m.save(src)
    (copy,) = m.duplicate(src)
    assert copy.name == "Cuenta 2"
    assert copy.accent != src.accent
    assert copy.copied_from == src.id
    assert copy.tags == ["trabajo"] and copy.notes == "una nota"
    assert copy.usage_count == 0 and copy.last_pid is None
    assert copy.id != src.id and copy.profile_dir != src.profile_dir


def test_manager_duplicate_many(notepad):
    m = Manager()
    src = m.create("Lote 1", notepad)
    made = m.duplicate(src, copies=3)
    assert [c.name for c in made] == ["Lote 2", "Lote 3", "Lote 4"]
    assert len({c.id for c in made}) == 3


def test_manager_duplicate_copies_session(notepad):
    m = Manager()
    src = m.create("ConSesion", notepad)
    _seed_profile(src.id)
    ok, why = m.can_copy_session(src)
    assert ok, why
    (copy,) = m.duplicate(src, copy_session=True)
    assert copy.session_copied
    assert (copy.profile_dir / "profile" / "Default" / "Cookies").exists()
    assert not (copy.profile_dir / "profile" / "lockfile").exists()


def test_can_copy_session_refuses_empty_profile(notepad):
    m = Manager()
    c = m.create("Vacio", notepad)
    ok, why = m.can_copy_session(c)
    assert not ok and why


def test_copy_session_into_replaces_destination(notepad):
    m = Manager()
    src = m.create("Fuente", notepad)
    _seed_profile(src.id)
    dst = m.create("Receptor", notepad)
    (dst.profile_dir / "profile").mkdir(parents=True, exist_ok=True)
    (dst.profile_dir / "profile" / "viejo.txt").write_text("x", encoding="utf-8")
    rep = m.copy_session_into(src, dst)
    assert rep.files > 0
    assert not (dst.profile_dir / "profile" / "viejo.txt").exists()
    assert (dst.profile_dir / "profile" / "Local State").exists()


def test_copy_session_into_rejects_same_clone(notepad):
    import pytest
    m = Manager()
    c = m.create("Mismo", notepad)
    _seed_profile(c.id)
    with pytest.raises(ValueError):
        m.copy_session_into(c, c)
