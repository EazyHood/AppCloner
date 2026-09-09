"""Pruebas de la actualizacion automatica.

Lo importante aqui no es la aritmetica de versiones (aunque tambien, porque el
relleno a tres numeros arregla un bucle real), sino **el ayudante de PowerShell**:
es el unico que toca el ejecutable, y el motivo de que exista es que renombrar el
`.exe` en marcha desde dentro se midio como inestable. Un ayudante que no se
prueba de verdad es una actualizacion que falla el dia que hace falta.
"""
import json
import os
import subprocess
import sys
import threading
import time
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

import pytest

from appcloner.core import selfupdate, updates


# --------------------------------------------------------------- versiones ---
def test_version_compare_pads_to_three_numbers():
    # La trampa: sin rellenar, (4, 1) < (4, 1, 0) y una release «v4.1» se veria
    # como mas nueva que la 4.1.0 instalada, ofreciendo actualizar en bucle.
    assert not updates.is_newer("v4.1", "4.1.0")
    assert not updates.is_newer("4.1.0", "v4.1")
    assert updates.is_newer("4.2", "4.1.0")
    assert updates.is_newer("v5.0.0", "4.9.9")
    assert not updates.is_newer("4.0.0", "4.1.0")


def test_version_compare_ignores_suffixes():
    assert not updates.is_newer("4.1.0-beta1", "4.1.0")
    assert updates.is_newer("4.2.0-rc1", "4.1.0")
    assert updates.is_newer("v4.2.0+win", "4.1.0")


def test_current_version_is_read_when_called_not_when_imported(monkeypatch):
    """El argumento por defecto congelaba la version en el import.

    Con `current: str = __version__` el valor quedaba fijado al importar el
    modulo, asi que una prueba que fingiera otra version seguia comparando contra
    la real y pasaba diciendo lo contrario de lo que creia medir. Paso de verdad
    verificando la release v4.2.0.
    """
    monkeypatch.setattr(updates, "__version__", "9.0.0")
    assert not updates.is_newer("8.9.9")
    assert updates.is_newer("9.0.1")
    monkeypatch.setattr(updates, "__version__", "1.0.0")
    assert updates.is_newer("8.9.9")


def test_version_compare_survives_garbage():
    assert updates._parse("") == (0, 0, 0)
    assert updates._parse("v4.x.2") == (4, 0, 2)


# ------------------------------------------------------------ hash y sumas ---
def test_expected_sha256_read_from_a_sums_file(tmp_path):
    exe = tmp_path / "AppCloner.exe"
    exe.write_bytes(b"contenido de prueba" * 100)
    digest = updates.sha256_of(exe)
    # Formato de sha256sum, con CRLF como lo genera el CI en Windows.
    sums = tmp_path / "SHA256SUMS.txt"
    sums.write_bytes(f"{digest}  AppCloner.exe\r\n".encode("ascii"))
    got = updates.fetch_expected_sha256(sums.as_uri())
    assert got == digest


def test_expected_sha256_rejects_a_wrong_name_or_bad_hash(tmp_path):
    sums = tmp_path / "SHA256SUMS.txt"
    sums.write_text("aa  OtroPrograma.exe\n", encoding="ascii")
    assert updates.fetch_expected_sha256(sums.as_uri()) == ""
    sums.write_text("nopeanope  AppCloner.exe\n", encoding="ascii")
    assert updates.fetch_expected_sha256(sums.as_uri()) == ""
    assert updates.fetch_expected_sha256("") == ""


# ---------------------------------------------------------------- descarga ---
@pytest.fixture()
def servidor(tmp_path):
    """Servidor HTTP local sirviendo `tmp_path` (para no salir a internet)."""
    cwd = os.getcwd()
    os.chdir(tmp_path)
    httpd = HTTPServer(("127.0.0.1", 0), SimpleHTTPRequestHandler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()
    os.chdir(cwd)


def test_download_writes_a_part_file_first(tmp_path, servidor):
    (tmp_path / "AppCloner.exe").write_bytes(b"MZ" + b"x" * 500000)
    dest = tmp_path / "bajado" / "AppCloner.exe"
    updates.download(f"{servidor}/AppCloner.exe", dest)
    assert dest.is_file() and dest.stat().st_size == 500002
    # Nada de `.part` sobrante: solo se renombra al terminar.
    assert not list(dest.parent.glob("*.part"))


def test_download_can_be_cancelled(tmp_path, servidor):
    (tmp_path / "grande.bin").write_bytes(b"y" * 3_000_000)
    dest = tmp_path / "grande.bin"
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(InterruptedError):
        updates.download(f"{servidor}/grande.bin", tmp_path / "out" / "g.bin",
                         cancel=cancel)
    assert not (tmp_path / "out" / "g.bin").exists()
    assert not list((tmp_path / "out").glob("*.part")) if (tmp_path / "out").exists() else True
    assert dest.exists()


def test_stage_refuses_a_download_whose_hash_does_not_match(tmp_path, servidor):
    (tmp_path / "AppCloner.exe").write_bytes(b"MZ" + b"a" * 1000)
    sums = tmp_path / "SHA256SUMS.txt"
    sums.write_text("0" * 64 + "  AppCloner.exe\n", encoding="ascii")
    info = {"version": "9.9.9", "asset_url": f"{servidor}/AppCloner.exe",
            "sums_url": f"{servidor}/SHA256SUMS.txt", "asset_size": 1002, "url": ""}
    with pytest.raises(ValueError):
        selfupdate.stage(info)
    assert selfupdate.pending() is None
    # Y el ejecutable que no cuadra NO se queda guardado «por si acaso».
    assert not list(selfupdate.update_dir().glob("AppCloner-9.9.9.exe"))


def test_stage_refuses_when_the_release_publishes_no_sums(tmp_path, servidor):
    (tmp_path / "AppCloner.exe").write_bytes(b"MZ")
    info = {"version": "9.9.9", "asset_url": f"{servidor}/AppCloner.exe",
            "sums_url": "", "url": ""}
    with pytest.raises(ValueError):
        selfupdate.stage(info)


def test_stage_then_pending_roundtrip(tmp_path, servidor):
    payload = b"MZ" + b"n" * 20000
    (tmp_path / "AppCloner.exe").write_bytes(payload)
    digest = updates.sha256_of(tmp_path / "AppCloner.exe")
    (tmp_path / "SHA256SUMS.txt").write_bytes(
        f"{digest}  AppCloner.exe\r\n".encode("ascii"))
    seen = []
    info = {"version": "9.9.9", "asset_url": f"{servidor}/AppCloner.exe",
            "sums_url": f"{servidor}/SHA256SUMS.txt", "asset_size": len(payload),
            "url": "https://example.invalid"}
    mark = selfupdate.stage(info, on_progress=lambda d, t: seen.append((d, t)))
    assert mark["sha256"] == digest and mark["version"] == "9.9.9"
    assert seen and seen[-1][0] == len(payload)

    got = selfupdate.pending()
    assert got and got["file"] == mark["file"]

    # Si el .exe descargado desaparece, `pending` NO debe seguir prometiendolo.
    Path(mark["file"]).unlink()
    assert selfupdate.pending() is None
    selfupdate.discard()


def test_pending_is_dropped_when_it_is_not_newer(tmp_path, servidor):
    payload = b"MZ" + b"v" * 100
    (tmp_path / "AppCloner.exe").write_bytes(payload)
    digest = updates.sha256_of(tmp_path / "AppCloner.exe")
    (tmp_path / "SHA256SUMS.txt").write_bytes(
        f"{digest}  AppCloner.exe\r\n".encode("ascii"))
    info = {"version": "0.0.1", "asset_url": f"{servidor}/AppCloner.exe",
            "sums_url": f"{servidor}/SHA256SUMS.txt", "url": ""}
    selfupdate.stage(info)
    # Descargada, pero mas vieja que la instalada: no se ofrece ni se guarda.
    assert selfupdate.pending() is None


# ---------------------------------------------------------- contexto/negativa --
def test_running_from_source_refuses_to_self_update():
    assert selfupdate.install_kind() == selfupdate.SOURCE
    can, why = selfupdate.can_self_update()
    assert not can and why
    # Y sin ejecutable no hay nada que lanzar.
    assert selfupdate.launch_helper() is False


def test_folder_writable_is_measured_not_guessed(tmp_path):
    assert selfupdate._folder_writable(tmp_path) is True
    assert selfupdate._folder_writable(tmp_path / "no" / "existe") is False


# ----------------------------------------------------------------- ayudante ---
@pytest.mark.skipif(sys.platform != "win32", reason="el ayudante es de Windows")
def test_helper_replaces_the_exe_after_the_process_dies(tmp_path):
    """La prueba que justifica todo el modulo.

    Se simula la app con un proceso que duerme, se lanza el ayudante con su PID,
    y se comprueba que (a) NO sustituye nada mientras el proceso vive y (b) si lo
    hace en cuanto muere, dejando constancia del resultado.
    """
    from appcloner.core import syscmd

    viejo = tmp_path / "AppCloner.exe"
    viejo.write_bytes(b"VERSION VIEJA")
    nuevo = tmp_path / "AppCloner-9.9.9.exe"
    nuevo.write_bytes(b"VERSION NUEVA")
    result = tmp_path / "result.json"

    # Un proceso que hace de AppCloner en marcha.
    victima = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        creationflags=0x08000000)
    try:
        script = tmp_path / "helper.ps1"
        script.write_text(
            selfupdate._helper_script(viejo, nuevo, victima.pid, result, False),
            encoding="utf-8-sig")
        helper = subprocess.Popen(
            [syscmd.powershell(), "-NoProfile", "-NonInteractive",
             "-ExecutionPolicy", "Bypass", "-File", str(script)],
            creationflags=0x08000000)

        # (a) mientras la «app» vive, el ejecutable no se toca
        time.sleep(2.5)
        assert viejo.read_bytes() == b"VERSION VIEJA"
        assert nuevo.exists()
        assert helper.poll() is None, "el ayudante no deberia haber terminado aun"
    finally:
        victima.terminate()
        victima.wait(timeout=30)

    # (b) muerta la «app», el ayudante sustituye y deja constancia
    helper.wait(timeout=90)
    assert viejo.read_bytes() == b"VERSION NUEVA"
    assert not nuevo.exists(), "el ejecutable nuevo se mueve, no se copia"
    data = json.loads(result.read_text(encoding="utf-8-sig"))
    assert data["ok"] is True and not data["error"]


@pytest.mark.skipif(sys.platform != "win32", reason="el ayudante es de Windows")
def test_the_flags_used_to_spawn_the_helper_actually_run_it(tmp_path):
    """Las banderas importan mas de lo que parece, y el fallo es silencioso.

    Con `DETACHED_PROCESS`, `powershell.exe` se queda sin consola y **termina en 0
    sin ejecutar el script**. Salida 0 y nada hecho: no hay forma de notarlo salvo
    mirando si el trabajo se hizo. Aqui van las dos mitades — la buena, que tiene
    que escribir el testigo, y el control negativo, que documenta por que no se
    usa DETACHED. Si Windows cambiara y DETACHED empezara a funcionar, esta prueba
    lo dira en vez de dejar la explicacion del modulo envejecer sola.
    """
    from appcloner.core import syscmd

    def corre(flags, nombre):
        d = tmp_path / nombre
        d.mkdir()
        testigo = d / "testigo.txt"
        script = d / "s.ps1"
        script.write_text(
            "Start-Sleep -Milliseconds 200\n"
            f"Set-Content -LiteralPath '{testigo}' -Value 'vivo' -Encoding UTF8\n",
            encoding="utf-8-sig")
        p = subprocess.Popen(
            [syscmd.powershell(), "-NoProfile", "-NonInteractive",
             "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
             "-File", str(script)],
            creationflags=flags, close_fds=True, cwd=str(d))
        p.wait(timeout=90)
        for _ in range(30):
            if testigo.exists():
                break
            time.sleep(0.2)
        return testigo.exists()

    assert corre(selfupdate.NO_WINDOW, "buena"), \
        "las banderas que usa selfupdate no llegan a ejecutar el script"
    DETACHED_PROCESS = 0x00000008
    assert not corre(DETACHED_PROCESS, "control"), \
        ("DETACHED_PROCESS ya no rompe PowerShell: revisar el comentario de "
         "selfupdate.py, que lo da por medido")


@pytest.mark.skipif(sys.platform != "win32", reason="el ayudante es de Windows")
def test_helper_leaves_the_old_exe_intact_if_it_cannot_replace_it(tmp_path):
    """Si el nuevo no esta, no se destruye el viejo y el resultado dice que fallo."""
    from appcloner.core import syscmd

    viejo = tmp_path / "AppCloner.exe"
    viejo.write_bytes(b"VERSION VIEJA")
    nuevo = tmp_path / "no-existe.exe"
    result = tmp_path / "result.json"
    script = tmp_path / "helper.ps1"
    # PID de un proceso que ya no existe: el ayudante no espera.
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait(timeout=30)
    script.write_text(selfupdate._helper_script(viejo, nuevo, dead.pid, result, False),
                      encoding="utf-8-sig")
    subprocess.run([syscmd.powershell(), "-NoProfile", "-NonInteractive",
                    "-ExecutionPolicy", "Bypass", "-File", str(script)],
                   creationflags=0x08000000, timeout=120)
    assert viejo.read_bytes() == b"VERSION VIEJA"
    data = json.loads(result.read_text(encoding="utf-8-sig"))
    assert data["ok"] is False and data["error"]


@pytest.mark.skipif(sys.platform != "win32", reason="el ayudante es de Windows")
def test_helper_handles_paths_with_non_ascii(tmp_path):
    """Una ruta con acentos: el .ps1 va con BOM justo por esto.

    PowerShell 5.1 lee un .ps1 sin BOM como ANSI y la ruta llegaria corrupta, con
    lo que el movimiento fallaria por «no existe» sin motivo aparente.
    """
    from appcloner.core import syscmd

    carpeta = tmp_path / "José y Ñoño"
    carpeta.mkdir()
    viejo = carpeta / "AppCloner.exe"
    viejo.write_bytes(b"VIEJA")
    nuevo = carpeta / "nueva.exe"
    nuevo.write_bytes(b"NUEVA")
    result = carpeta / "result.json"
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait(timeout=30)
    script = carpeta / "helper.ps1"
    script.write_text(selfupdate._helper_script(viejo, nuevo, dead.pid, result, False),
                      encoding="utf-8-sig")
    subprocess.run([syscmd.powershell(), "-NoProfile", "-NonInteractive",
                    "-ExecutionPolicy", "Bypass", "-File", str(script)],
                   creationflags=0x08000000, timeout=120)
    assert viejo.read_bytes() == b"NUEVA"
    assert json.loads(result.read_text(encoding="utf-8-sig"))["ok"] is True
