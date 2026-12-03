"""Pruebas de la herramienta que emite las claves firmadas (`tools/plus_keys.py`).

Usa DPAPI de verdad, en una carpeta temporal: es justo la parte que no se puede
dar por buena leyendo el codigo (un puntero mal sujeto y el archivo guarda basura
que solo se descubre el dia que hay que emitir una clave).
"""
import importlib.util
import sys
from pathlib import Path

import pytest

from appcloner.core import ed25519
from appcloner.core import license as lic

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="DPAPI es de Windows")

ROOT = Path(__file__).resolve().parents[1]


def _load_tool():
    # Por ruta y no con `import tools...`: un paquete «tools» instalado en el
    # sistema le ganaria a esta carpeta, que no tiene __init__.py.
    spec = importlib.util.spec_from_file_location("plus_keys_tool", ROOT / "tools" / "plus_keys.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def tool(tmp_path, monkeypatch):
    monkeypatch.setenv("APPCLONER_PLUS_HOME", str(tmp_path / "plus-home"))
    return _load_tool()


def test_init_issue_check_and_ledger(tool, monkeypatch):
    public = tool.init()
    assert len(bytes.fromhex(public)) == 32
    assert tool.pubkey() == public                     # sobrevive a guardarse con DPAPI
    assert (tool.home() / "LEEME.txt").exists()

    monkeypatch.setattr(lic, "PUBLIC_KEYS", (public,))
    token = tool.issue("  Ana   Ruiz ", note="regalo por traducir", today="2026-12-02")
    got = lic.parse_signed(token)
    assert got.holder == "Ana Ruiz" and got.issued == "2026-12-02"
    assert got.serial.startswith("P-") and len(got.serial) == 10

    rows = tool.issued()
    assert rows == [{"fecha": "2026-12-02", "numero": got.serial,
                     "nombre": "Ana Ruiz", "nota": "regalo por traducir"}]
    verdict = tool.check(token)
    assert "ACEPTA" in verdict and "Firmada con la clave de firma de este equipo." in verdict
    # Dos claves para la misma persona son dos claves distintas.
    assert tool.issue("Ana Ruiz") != token and len(tool.issued()) == 2


def test_the_private_seed_is_not_readable_from_the_file(tool):
    public = tool.init()
    blob = (tool.home() / tool.KEY_FILE).read_bytes()
    seed = tool.load_seed()
    assert ed25519.public_key(seed).hex() == public
    assert seed not in blob and len(blob) > 64        # protegido, no en claro


def test_init_refuses_to_overwrite_and_new_keeps_the_old_file(tool):
    first = tool.init()
    with pytest.raises(FileExistsError):
        tool.init()
    assert tool.pubkey() == first                      # intacta tras la negativa
    second = tool.init(new=True)
    assert second != first and tool.pubkey() == second
    assert len(list(tool.home().glob("signing-key-*.dpapi.old"))) == 1


def test_issue_needs_a_name_and_a_key(tool):
    with pytest.raises(FileNotFoundError):
        tool.issue("Ana")                              # todavia no hay clave de firma
    tool.init()
    with pytest.raises(ValueError):
        tool.issue("   ")
    assert tool.issued() == []                         # nada apuntado por un intento fallido


def test_check_warns_when_the_app_would_not_accept_what_this_pc_signs(tool, monkeypatch):
    tool.init()
    token = tool.issue("Ana")
    monkeypatch.setattr(lic, "PUBLIC_KEYS", (ed25519.public_key(bytes(32)).hex(),))
    verdict = tool.check(token)
    assert "RECHAZA" in verdict and "no esta en PUBLIC_KEYS" in verdict


def test_cli_entry_points(tool, capsys):
    assert tool.main(["init"]) == 0
    assert tool.main(["issue", "--name", "Ana Ruiz"]) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert out[-1].startswith("ACP1.")
    assert tool.main(["list"]) == 0
    assert "1 claves emitidas." in capsys.readouterr().out
    assert tool.main(["init"]) == 1                    # ya existe: error, no excepcion
    assert "Ya hay una clave" in capsys.readouterr().err


def test_the_authors_signing_key_matches_the_one_shipped_in_the_app(monkeypatch):
    """Solo en el equipo del autor: lo que el emite, la app lo acepta.

    En CI no hay clave de firma y la prueba se salta. Donde si la hay, evita
    publicar una version cuya clave publica no corresponde a la privada con la
    que se van a emitir las licencias.
    """
    monkeypatch.delenv("APPCLONER_PLUS_HOME", raising=False)
    tool = _load_tool()
    if not (tool.home() / tool.KEY_FILE).exists():
        pytest.skip("este equipo no tiene la clave de firma del autor")
    try:
        local = tool.pubkey()
    except OSError:
        pytest.skip("la clave de firma es de otra cuenta de Windows")
    assert local in lic.PUBLIC_KEYS
