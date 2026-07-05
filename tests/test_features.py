"""Pruebas de funciones v3: papelera, plantillas, perfiles, backup, PIN, etc."""
import json

from appcloner.core import logs, recipes, security, strategies
from appcloner.core.manager import Manager
from appcloner.core.model import Clone, CloneStore
from appcloner.core.profiles import LaunchProfile
from appcloner.core.templates import Template


def test_model_persistence_and_recovery(notepad):
    store = CloneStore()
    n0 = len(store.clones)
    store.add(Clone.new("A", notepad))
    assert len(CloneStore().clones) == n0 + 1


def test_trash_roundtrip(notepad):
    m = Manager()
    c = m.create("ToTrash", notepad)
    m.delete(c)
    assert m.store.get(c.id) is None
    assert any(t["clone"]["id"] == c.id for t in m.trash_list())
    assert m.trash_restore(c.id) is not None
    assert m.store.get(c.id) is not None


def test_templates(notepad):
    m = Manager()
    t = Template.new("Base", target=notepad, tags=["x"])
    m.templates.add(t)
    clone = m.create_from_template(t, "Derivado")
    assert clone.template == t.id and clone.target == notepad


def test_profiles(notepad):
    m = Manager()
    a = m.create("A", notepad)
    b = m.create("B", notepad)
    p = LaunchProfile.new("Grupo", [a.id, b.id])
    m.profiles.add(p)
    assert m.profiles.get(p.id) is not None
    assert len(m.profiles.get(p.id).clone_ids) == 2


def test_backup_restore(tmp_path, notepad):
    m = Manager()
    c = m.create("Bak", notepad)
    c.profile_dir.mkdir(parents=True, exist_ok=True)
    (c.profile_dir / "probe.txt").write_text("hola")
    zp = tmp_path / "c.acbackup"
    m.backup_clone(c, zp)
    assert zp.exists()
    restored = m.restore_backup(zp)
    assert restored is not None
    assert (restored.profile_dir / "probe.txt").exists()


def test_pin():
    security.set_pin("1234")
    assert security.has_pin()
    assert security.verify_pin("1234")
    assert not security.verify_pin("0000")
    security.clear_pin()
    assert not security.has_pin()


def test_community_recipe(tmp_path, monkeypatch):
    from appcloner.core import paths
    (paths.data_dir() / "recipes.json").write_text(json.dumps({"recipes": [
        {"key": "miapp", "name": "Mi App", "matches": ["miapp2"],
         "env_redirect": ["APPDATA"], "reliability": "media"}]}), encoding="utf-8")
    recipes.user_strategies.cache_clear()
    assert strategies.resolve(r"C:\x\miapp2.exe").key == "recipe:miapp"
    (paths.data_dir() / "recipes.json").unlink()
    recipes.user_strategies.cache_clear()


def test_logs(notepad):
    logs.log("unit", "d", "clone")
    assert any(e["event"] == "unit" for e in logs.tail(20))
