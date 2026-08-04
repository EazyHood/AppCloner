"""Pruebas del motor de aislamiento y resolucion de estrategias."""
import os

from appcloner.core import launcher, strategies
from appcloner.core.model import Clone


def test_strategies_resolve():
    assert strategies.resolve(r"C:\x\chrome.exe").key == "chromium"
    assert strategies.resolve(r"C:\x\msedge.exe").key == "chromium"
    assert strategies.resolve(r"C:\x\firefox.exe").key == "firefox"
    assert strategies.resolve(r"C:\x\Discord.exe").key == "discord"
    assert strategies.resolve(r"C:\x\Telegram.exe").key == "telegram"
    assert strategies.resolve(r"C:\x\steam.exe").key == "steam"
    assert strategies.resolve(r"C:\x\Random.exe").key == "generic"


def test_env_redirection_isolates(notepad):
    c = Clone.new("t", notepad)
    env = launcher.build_environment(c)
    assert str(c.profile_dir) in env["APPDATA"]
    assert env["APPDATA"] != os.environ.get("APPDATA")


def test_resolve_target_electron_version(tmp_path):
    base = tmp_path / "App"
    (base / "app-1.0.0").mkdir(parents=True)
    (base / "app-2.0.0").mkdir(parents=True)
    (base / "app-2.0.0" / "App.exe").write_text("x")
    stale = str(base / "app-1.0.0" / "App.exe")
    assert launcher.resolve_target(stale) == str(base / "app-2.0.0" / "App.exe")


def test_network_args_for_chromium():
    c = Clone.new("t", r"C:\x\chrome.exe")
    c.proxy = "127.0.0.1:8080"
    c.user_agent = "MiUA"
    cmd = launcher.build_command(c, r"C:\x\chrome.exe")
    assert "--proxy-server=127.0.0.1:8080" in cmd
    assert "--user-agent=MiUA" in cmd


def test_launch_command_text(notepad):
    c = Clone.new("t", notepad)
    assert notepad.lower() in launcher.launch_command_text(c).lower()


def test_squirrel_update_exe_resolves_to_real_app(tmp_path):
    # Un .lnk de Discord apunta a Update.exe; debe resolverse al Discord.exe real
    # y NO caer en la estrategia generica (que compartiria la sesion real).
    root = tmp_path / "Discord"
    (root / "app-1.0.0").mkdir(parents=True)
    (root / "app-1.0.1").mkdir(parents=True)
    (root / "app-1.0.1" / "Discord.exe").write_text("x")
    (root / "Update.exe").write_text("x")
    real = strategies.squirrel_real_exe(str(root / "Update.exe"))
    assert real == str(root / "app-1.0.1" / "Discord.exe")
    assert strategies.resolve(str(root / "Update.exe")).key == "discord"


def test_sandbox_box_is_per_clone():
    from appcloner.core import sandbox
    c = Clone.new("t", r"C:\x\steam.exe")
    # por defecto (DefaultBox / vacio) -> una caja unica por clon
    assert sandbox.box_for(c) == f"AppCloner_{c.id[:8]}"
    c.sandbox_box = "MiCaja"
    assert sandbox.box_for(c) == "MiCaja"


def test_verify_excludes_temp(tmp_path, monkeypatch, notepad):
    from appcloner.core import verify
    c = Clone.new("t", notepad)
    root = c.profile_dir
    (root / "Temp").mkdir(parents=True, exist_ok=True)
    for i in range(20):
        (root / "Temp" / f"f{i}.tmp").write_text("x")   # solo temporales
    # Temporales no cuentan como aislamiento real:
    assert verify.profile_file_count(c) == 0
    appdata = root / "AppData" / "Roaming"
    appdata.mkdir(parents=True, exist_ok=True)
    for i in range(10):
        (appdata / f"d{i}.dat").write_text("x")
    ok, _msg = verify.verdict(c)
    assert ok
