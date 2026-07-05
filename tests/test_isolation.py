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
