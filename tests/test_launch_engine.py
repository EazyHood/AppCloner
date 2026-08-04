"""Pruebas del motor de lanzamiento: que se ejecuta el .exe REAL de la app.

El punto ciego que estas pruebas cierran: antes se comprobaba que
`squirrel_real_exe` encontrase el ejecutable versionado y que la estrategia
saliese correcta, pero NADIE comprobaba que el comando construido usara ese
ejecutable. Y no lo usaba: se lanzaba el Update.exe con los flags de Discord, que
no entiende, y el clon moria al instante.
"""
import os
import sys

import pytest

from appcloner.core import health, launcher, links, strategies, target, verify
from appcloner.core.model import Clone

WIN = sys.platform == "win32"


def _squirrel_tree(root, app="Discord", versions=("1.0.0", "1.0.1"), stub=True):
    """Crea un arbol de instalacion tipo Squirrel y devuelve (raiz, exe_real)."""
    base = root / app
    base.mkdir(parents=True)
    (base / "Update.exe").write_text("actualizador")
    real = None
    for v in versions:
        d = base / f"app-{v}"
        d.mkdir()
        real = d / f"{app}.exe"
        real.write_text("app de verdad")
    if stub:
        (base / f"{app}.exe").write_text("stub")     # el que relanza y muere
    return base, real


# --------------------------------------------------------- resolucion de destino
def test_stub_de_squirrel_resuelve_al_exe_real(tmp_path):
    base, real = _squirrel_tree(tmp_path)
    res = target.resolve(str(base / "Discord.exe"))
    assert res.exe == str(real)
    assert res.kind == "squirrel" and res.changed and res.reason


def test_update_exe_resuelve_al_exe_real(tmp_path):
    base, real = _squirrel_tree(tmp_path)
    assert target.resolve(str(base / "Update.exe")).exe == str(real)


def test_se_elige_la_version_mas_alta_no_la_mas_reciente(tmp_path):
    # Squirrel puede tocar la carpeta vieja DESPUES de crear la nueva, asi que
    # ordenar por fecha elegiria la version equivocada.
    base, _ = _squirrel_tree(tmp_path, versions=("1.0.0", "1.0.10", "1.0.2"))
    got = target.resolve(str(base / "Update.exe")).exe
    assert got.endswith(os.path.join("app-1.0.10", "Discord.exe"))


def test_version_desaparecida_se_reapunta(tmp_path):
    base, real = _squirrel_tree(tmp_path, stub=False)
    obsoleto = str(base / "app-0.0.1" / "Discord.exe")
    assert target.resolve(obsoleto).exe == str(real)


def test_exe_normal_no_se_toca(tmp_path):
    exe = tmp_path / "Cosa.exe"
    exe.write_text("x")
    res = target.resolve(str(exe))
    assert res.exe == str(exe) and not res.changed and res.kind == "exe"


# ------------------------------------------- el comando usa el ejecutable real
def test_build_command_lanza_el_exe_real_no_el_stub(tmp_path):
    """El punto ciego: la estrategia era la correcta pero el exe lanzado, no."""
    base, real = _squirrel_tree(tmp_path)
    clone = Clone.new("t", str(base / "Discord.exe"))
    assert clone.strategy.key == "discord"          # ya funcionaba
    cmd = launcher.build_command(clone, target.resolve_exe(clone.target))
    assert cmd[0] == str(real)                      # esto es lo que fallaba
    assert "--multi-instance" in cmd


def test_build_command_no_lanza_update_exe(tmp_path):
    base, real = _squirrel_tree(tmp_path, stub=False)
    clone = Clone.new("t", str(base / "Update.exe"))
    cmd = launcher.build_command(clone, target.resolve_exe(clone.target))
    assert cmd[0] == str(real)
    assert not cmd[0].lower().endswith("update.exe")


def test_no_se_duplica_el_flag_de_perfil_del_usuario():
    """Chromium se queda con el primer --user-data-dir; el del usuario se ignoraba."""
    clone = Clone.new("t", r"C:\x\chrome.exe")
    clone.args = r'--user-data-dir="D:\mio" --incognito'
    cmd = launcher.build_command(clone, r"C:\x\chrome.exe")
    perfiles = [a for a in cmd if a.startswith("--user-data-dir")]
    assert len(perfiles) == 1
    assert perfiles[0] == r'--user-data-dir=D:\mio'
    assert "--incognito" in cmd


def test_electron_se_detecta_por_marcadores_del_runtime(tmp_path):
    """Un Electron con nombre desconocido no debe caer en la estrategia generica."""
    strategies.forget_cached()
    folder = tmp_path / "AppRara"
    folder.mkdir()
    exe = folder / "AppRara.exe"
    exe.write_text("x")
    assert strategies.resolve(str(exe)).key == "generic"
    (folder / "icudtl.dat").write_text("x")         # marcador de Chromium/Electron
    strategies.forget_cached()
    assert strategies.resolve(str(exe)).key == "electron"


# ----------------------------------------------------------------- WebView2 ---
def test_webview2_solo_se_aisla_en_clones_nuevos(tmp_path):
    """Activarlo en un clon antiguo lo desloguearia: debe quedar a su eleccion."""
    exe = tmp_path / "App.exe"
    exe.write_text("x")
    nuevo = Clone.new("nuevo", str(exe))
    assert nuevo.isolate_webview2 is True
    env = launcher.build_environment(nuevo)
    assert str(nuevo.profile_dir) in env["WEBVIEW2_USER_DATA_FOLDER"]

    antiguo = Clone(id="viejo1234567", name="viejo", target=str(exe))
    assert antiguo.isolate_webview2 is False
    env2 = launcher.build_environment(antiguo)
    assert env2.get("WEBVIEW2_USER_DATA_FOLDER") == os.environ.get(
        "WEBVIEW2_USER_DATA_FOLDER")


def test_extra_env_del_usuario_avisa_si_pisa_el_aislamiento(tmp_path):
    exe = tmp_path / "Cosa.exe"
    exe.write_text("x")
    clone = Clone.new("t", str(exe))                 # estrategia generica: redirige
    clone.extra_env = {"APPDATA": r"D:\otro"}
    avisos = []
    env = launcher.build_environment(clone, warnings=avisos)
    assert env["APPDATA"] == r"D:\otro"              # se respeta al usuario
    assert any("APPDATA" in a for a in avisos)       # pero se avisa


# ------------------------------------------------------ diagnostico de arranque
@pytest.mark.parametrize("code,esperado", [
    (0xC0000135, "DLL"),
    (740, "administrador"),
    (5, "Acceso denegado".lower()[:6]),
])
def test_los_codigos_de_salida_se_explican(code, esperado):
    assert esperado.lower() in health.explain(code).lower()


def test_los_codigos_negativos_se_normalizan():
    # Windows entrega el mismo NTSTATUS con y sin signo segun por donde pase.
    assert health.normalize(-1073741515) == 0xC0000135
    assert health.explain(-1073741515) == health.explain(0xC0000135)


def test_codigo_desconocido_no_inventa_explicacion():
    assert health.explain(1) == ""
    assert health.explain(None) == ""


# ------------------------------------------------------------------ enlaces ---
@pytest.mark.skipif(not WIN, reason="los junctions son de Windows")
def test_junction_no_cuenta_como_tamano_del_clon(tmp_path):
    """Sin filtrar el enlace, un clon 'pesaria' toda la instalacion de la app."""
    instalacion = tmp_path / "instalada"
    instalacion.mkdir()
    (instalacion / "grande.bin").write_bytes(b"x" * 200_000)

    clone = Clone.new("t", str(tmp_path / "App.exe"))
    destino = clone.profile_dir / "AppData" / "Local" / "MiApp"
    assert links.create(destino, instalacion)
    assert links.is_link(destino)
    assert not os.path.islink(destino)      # por esto no basta islink

    (clone.profile_dir / "propio.dat").write_bytes(b"y" * 1000)
    assert clone.profile_size_mb() < 0.1    # ~1 KB, no 200 KB

    assert [f.name for f in links.walk_files(clone.profile_dir)] == ["propio.dat"]
    assert links.remove_all(clone.profile_dir) == 1
    assert (instalacion / "grande.bin").exists()    # la instalacion real, intacta


@pytest.mark.skipif(not WIN, reason="los junctions son de Windows")
def test_la_instalacion_bajo_appdata_se_reengancha(tmp_path, monkeypatch):
    """Redirigir LOCALAPPDATA a una carpeta vacia le esconde a la app sus archivos."""
    local = tmp_path / "Local"
    instalacion = local / "MiApp"
    instalacion.mkdir(parents=True)
    (instalacion / "recurso.dll").write_text("necesario")
    exe = instalacion / "MiApp.exe"
    exe.write_text("x")
    monkeypatch.setenv("LOCALAPPDATA", str(local))

    clone = Clone.new("t", str(exe))
    assert "LOCALAPPDATA" in clone.strategy.env_redirect     # estrategia generica
    avisos = []
    env = launcher.build_environment(clone, resolved=target.resolve(str(exe)),
                                     warnings=avisos)
    reenganchado = os.path.join(env["LOCALAPPDATA"], "MiApp", "recurso.dll")
    assert os.path.isfile(reenganchado), "la app perderia su propio recurso"
    assert any("MiApp" in a for a in avisos)
    links.remove_all(clone.profile_dir)


# ---------------------------------------------------------------- veredicto ---
def test_verify_no_canta_victoria_sin_la_sesion(tmp_path):
    """8 archivos cualquiera no son prueba de aislamiento en una app con flag."""
    exe = tmp_path / "chrome.exe"
    exe.write_text("x")
    clone = Clone.new("t", str(exe))                 # chromium: usa --user-data-dir
    prof = clone.profile_dir / "profile"
    prof.mkdir(parents=True, exist_ok=True)
    for i in range(12):
        (prof / f"basura{i}.tmp").write_text("x")
    estado, _ = verify.state(clone)
    assert estado == verify.SHARED                   # antes decia "confirmado"

    (prof / "Local State").write_text("{}")          # ahora si es su perfil
    assert verify.state(clone)[0] == verify.ISOLATED


def test_verify_distingue_sin_datos_de_no_aislado(tmp_path):
    exe = tmp_path / "chrome.exe"
    exe.write_text("x")
    clone = Clone.new("sin abrir", str(exe))
    assert verify.state(clone)[0] == verify.UNKNOWN
