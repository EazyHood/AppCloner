"""Pruebas del lanzador `AppCloner.py` (la version sin .exe).

Se ejecuta como subproceso, que es como lo va a usar la gente: doble clic o
`python AppCloner.py`. `APPCLONER_NO_DIALOGS=1` evita que un `MessageBoxW`
modal se quede esperando un clic en mitad de la tanda.
"""
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "AppCloner.py"


def _env(**extra):
    env = dict(os.environ, APPCLONER_NO_DIALOGS="1")
    env.update(extra)
    return env


def _run(args, cwd=None, script=None, timeout=300):
    return subprocess.run([sys.executable, str(script or LAUNCHER), *args],
                          capture_output=True, text=True, timeout=timeout,
                          cwd=str(cwd or ROOT), env=_env())


@pytest.fixture(scope="module")
def mod():
    spec = importlib.util.spec_from_file_location("appcloner_launcher", LAUNCHER)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_launcher_exists_at_the_repo_root():
    assert LAUNCHER.is_file()


def test_no_dependencies_missing_in_this_environment(mod):
    # Si esto falla, el entorno de pruebas no tiene lo que la app necesita.
    assert [m for m, _s, req in mod.missing() if req] == []


def test_ensure_deps_is_a_noop_when_nothing_is_missing(mod):
    assert mod.ensure_deps() is True


def test_hide_console_does_not_touch_another_process_console(mod):
    """No debe esconder la terminal de la que se colgo el proceso.

    No se puede afirmar mucho mas sin una consola propia, pero sí que no lanza
    y que la ventana sigue visible despues (si es de otro proceso).
    """
    mod.hide_console()          # no debe lanzar
    if sys.platform == "win32":
        import ctypes
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            assert ctypes.windll.user32.IsWindowVisible(hwnd) == 1


def test_version_goes_through_the_launcher():
    r = _run(["--version"])
    from appcloner import __version__
    assert r.returncode == 0
    assert __version__ in (r.stdout + r.stderr)


def test_selftest_goes_through_the_launcher(tmp_path):
    """Arranca de verdad: importa toda la interfaz y sale 0."""
    r = subprocess.run([sys.executable, str(LAUNCHER), "--selftest"],
                       capture_output=True, text=True, timeout=300, cwd=str(ROOT),
                       env=_env(APPCLONER_DATA=str(tmp_path / "datos")))
    assert r.returncode == 0, r.stdout + r.stderr


def test_launcher_alone_in_a_folder_explains_itself(tmp_path):
    """Copiado suelto, sin el paquete al lado, tiene que decir por que no abre."""
    suelto = tmp_path / "AppCloner.py"
    shutil.copy2(LAUNCHER, suelto)
    r = _run([], cwd=tmp_path, script=suelto)
    assert r.returncode == 3
    salida = r.stdout + r.stderr
    assert "appcloner" in salida.lower()
    assert str(tmp_path) in salida          # dice DONDE busco


def test_python_too_old_is_reported(mod, monkeypatch, capsys):
    monkeypatch.setattr(mod, "MIN_PY", (99, 0))
    assert mod.main() == 2
    out = capsys.readouterr()
    assert "99.0" in (out.out + out.err)


def test_refusing_the_install_does_not_install_anything(mod, monkeypatch):
    """Si el usuario dice que no, no se llama a pip. El consentimiento es real."""
    llamadas = []
    monkeypatch.setattr(mod, "missing",
                        lambda: [("customtkinter", "customtkinter>=5.2.2,<6", True)])
    monkeypatch.setattr(mod, "confirm", lambda _t: False)
    monkeypatch.setattr(mod, "pip_install",
                        lambda specs: (llamadas.append(specs), (True, ""))[1])
    assert mod.ensure_deps() is False
    assert llamadas == []


def test_only_optional_dependencies_missing_still_starts(mod, monkeypatch):
    """Sin pystray no hay bandeja, pero la app abre: no debe pedir nada."""
    monkeypatch.setattr(mod, "missing",
                        lambda: [("pystray", "pystray>=0.19,<0.20", False)])
    monkeypatch.setattr(mod, "confirm",
                        lambda _t: pytest.fail("no debe preguntar por lo opcional"))
    assert mod.ensure_deps() is True


def test_accepted_install_passes_the_specs_to_pip(mod, monkeypatch):
    """Se pide lo obligatorio Y lo opcional en la misma pasada, en ese orden."""
    pedidos = []
    estado = {"falta": [("customtkinter", "customtkinter>=5.2.2,<6", True),
                        ("pystray", "pystray>=0.19,<0.20", False)]}

    def fake_pip(specs):
        pedidos.append(list(specs))
        estado["falta"] = []          # pip funciono: ya no falta nada
        return True, "ok"

    monkeypatch.setattr(mod, "missing", lambda: list(estado["falta"]))
    monkeypatch.setattr(mod, "confirm", lambda _t: True)
    monkeypatch.setattr(mod, "pip_install", fake_pip)

    assert mod.ensure_deps() is True
    assert pedidos == [["customtkinter>=5.2.2,<6", "pystray>=0.19,<0.20"]]


def test_a_failed_install_retries_with_only_the_required_ones(mod, monkeypatch):
    """Si pystray no compila, la app tiene que poder abrirse igual sin bandeja."""
    pedidos = []
    estado = {"falta": [("customtkinter", "customtkinter>=5.2.2,<6", True),
                        ("pystray", "pystray>=0.19,<0.20", False)]}

    def fake_pip(specs):
        pedidos.append(list(specs))
        if len(specs) > 1:
            return False, "pystray no compila"
        estado["falta"] = [("pystray", "pystray>=0.19,<0.20", False)]
        return True, "ok"

    monkeypatch.setattr(mod, "missing", lambda: list(estado["falta"]))
    monkeypatch.setattr(mod, "confirm", lambda _t: True)
    monkeypatch.setattr(mod, "pip_install", fake_pip)

    assert mod.ensure_deps() is True
    assert pedidos == [["customtkinter>=5.2.2,<6", "pystray>=0.19,<0.20"],
                       ["customtkinter>=5.2.2,<6"]]
