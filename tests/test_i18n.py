"""Pruebas de internacionalizacion: cobertura y marcadores intactos."""
import ast
import json
import re
from pathlib import Path

from appcloner.core import i18n
from appcloner.core.i18n import tr

ROOT = Path(__file__).resolve().parents[1]
I18N_DIR = ROOT / "appcloner" / "assets" / "i18n"
PLACEHOLDER = re.compile(r"\{[a-z]+\}")


def _used_keys() -> set:
    keys = set()
    for py in (ROOT / "appcloner").rglob("*.py"):
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id == "tr" and node.args
                    and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str)):
                keys.add(node.args[0].value)
    from appcloner.core import strategies
    for s in strategies.ALL_STRATEGIES:
        keys.update(x for x in (s.name, s.note, s.warn) if x)
    keys.update(("Alta", "Media", "Baja"))
    return keys


def test_all_languages_cover_all_keys():
    used = _used_keys()
    for code in ("en", "zh", "pt", "fr", "de"):
        table = json.loads((I18N_DIR / f"{code}.json").read_text(encoding="utf-8"))
        missing = used - set(table)
        assert not missing, f"{code}: faltan {len(missing)} claves: {sorted(missing)[:5]}"


def test_placeholders_preserved():
    for code in ("en", "zh", "pt", "fr", "de"):
        table = json.loads((I18N_DIR / f"{code}.json").read_text(encoding="utf-8"))
        for k, v in table.items():
            assert set(PLACEHOLDER.findall(k)) == set(PLACEHOLDER.findall(v)), f"{code}: {k!r}"


def test_translation_switch():
    assert i18n.set_language("es") == "es" and tr("Nuevo clon") == "Nuevo clon"
    assert i18n.set_language("en") == "en" and tr("Nuevo clon") == "New clone"
    assert tr("clave inexistente 123") == "clave inexistente 123"  # fallback
    i18n.set_language("es")
