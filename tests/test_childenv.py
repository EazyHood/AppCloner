"""Pruebas de `core/childenv`: lo que AppCloner lanza no hereda el entorno de PyInstaller.

El fallo que cierran: el .exe (un onefile de PyInstaller) pasaba a cada clon
`TCL_LIBRARY`, `TK_LIBRARY` y las `_PYI_*` apuntando a su carpeta temporal
`_MEI...`, que desaparece al cerrar AppCloner, y su directorio de DLL. Medido con
el .exe de la CI: dentro del clon, Tcl y Tk fallaban con «Can't find a usable
init.tcl» en cuanto AppCloner se cerraba.

La mayoria de las pruebas usa un entorno falso y una carpeta «_MEI» falsa: solo el
.exe tiene las de verdad, y ahi lo comprueba `--selftest` en la CI.
"""
import ast
import os
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from appcloner.core import childenv, launcher, selfupdate, winextra
from appcloner.core.model import Clone

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "packaging" / "pyi_rth_appcloner_env.py"
WIN = sys.platform == "win32"


@pytest.fixture()
def mei(tmp_path):
    """Una carpeta con la forma de la `_MEI...` de un .exe de PyInstaller."""
    d = tmp_path / "Temp" / "_MEI1234562"
    (d / "_tcl_data").mkdir(parents=True)
    (d / "_tk_data").mkdir()
    return d


def _entorno_del_exe(mei, **extra):
    """Lo que tiene el proceso del .exe tras el arranque de PyInstaller."""
    env = {
        "PATH": r"C:\Windows\system32;C:\Windows",
        "APPDATA": r"C:\Users\ana\AppData\Roaming",
        "_PYI_ARCHIVE_FILE": r"C:\Users\ana\Downloads\AppCloner.exe",
        "_PYI_APPLICATION_HOME_DIR": str(mei),
        "_PYI_PARENT_PROCESS_LEVEL": "1",
        "TCL_LIBRARY": str(mei / "_tcl_data"),
        "TK_LIBRARY": str(mei / "_tk_data"),
    }
    env.update(extra)
    return env


# ------------------------------------------------------------------ entorno ---
def test_las_variables_privadas_de_pyinstaller_no_llegan_nunca():
    base = {"_PYI_ARCHIVE_FILE": "x", "_PYI_APPLICATION_HOME_DIR": "y",
            "_PYI_PARENT_PROCESS_LEVEL": "1", "_pyi_splash_ipc": "0", "OTRA": "z"}
    # Tambien desde el codigo fuente (sin _MEIPASS): son del arranque de
    # PyInstaller, y ningun programa lanzado por AppCloner es un subproceso suyo.
    assert childenv.environment(base, bundle=None) == {"OTRA": "z"}


def test_tcl_y_tk_del_exe_no_llegan_al_hijo(mei):
    env = childenv.environment(_entorno_del_exe(mei), bundle=str(mei), originals={})
    assert "TCL_LIBRARY" not in env and "TK_LIBRARY" not in env
    assert not [k for k in env if k.startswith("_PYI_")]
    assert env["APPDATA"] == r"C:\Users\ana\AppData\Roaming"      # lo demas, intacto
    assert env["PATH"] == r"C:\Windows\system32;C:\Windows"


def test_el_tcl_library_de_la_persona_vuelve_aunque_pyinstaller_lo_pisara(mei):
    """El hook de Tk de PyInstaller pisa el valor antes de que corra la app.

    El runtime hook propio lo apunto antes; el hijo recibe el de la persona, no
    un hueco y menos la ruta del .exe.
    """
    originales = {"TCL_LIBRARY": r"C:\Tcl\lib\tcl8.6", "TK_LIBRARY": None}
    env = childenv.environment(_entorno_del_exe(mei), bundle=str(mei), originals=originales)
    assert env["TCL_LIBRARY"] == r"C:\Tcl\lib\tcl8.6"
    assert "TK_LIBRARY" not in env           # no traia TK_LIBRARY: el hijo tampoco


def test_lo_apuntado_que_ya_es_del_exe_no_se_devuelve(mei):
    """Un hook propio que corriera tarde habria apuntado la ruta del .exe."""
    originales = {"TCL_LIBRARY": str(mei / "_tcl_data"), "TK_LIBRARY": None}
    env = childenv.environment(_entorno_del_exe(mei), bundle=str(mei), originals=originales)
    assert "TCL_LIBRARY" not in env


def test_un_tcl_library_que_no_es_de_appcloner_no_se_toca(mei, tmp_path):
    propio = {"TCL_LIBRARY": r"C:\Tcl\lib\tcl8.6", "TK_LIBRARY": r"C:\Tcl\lib\tk8.6"}
    assert childenv.environment(propio, bundle=str(mei)) == propio
    assert childenv.environment(propio, bundle=None) == propio
    # Que algo se llame _MEI no basta: tiene que ser el _tcl_data/_tk_data del hook.
    parecido = {"TCL_LIBRARY": str(tmp_path / "_MEIxyz" / "_tcl_data"),
                "TK_LIBRARY": str(tmp_path / "_MEI1234" / "lib")}
    assert childenv.environment(parecido, bundle=None) == parecido


@pytest.mark.parametrize("hoja", ["_tcl_data", "_tk_data", "tcl", "tk"])
def test_el_tk_de_otra_carpeta_mei_no_es_de_la_persona(tmp_path, hoja):
    """Lo que deja otro .exe de PyInstaller (o una version vieja de AppCloner).

    Caso real: esta sesion corre en un clon abierto por AppCloner 4.2 y trae
    TCL_LIBRARY hacia una _MEI ya borrada. Un AppCloner abierto desde aqui no debe
    pasarsela a sus clones, ni desde el codigo fuente ni desde el .exe.
    """
    var = "TK_LIBRARY" if "tk" in hoja else "TCL_LIBRARY"
    muerta = str(tmp_path / "Temp" / "_MEI000028382" / hoja)
    assert childenv.environment({var: muerta}, bundle=None) == {}
    otra_mei = tmp_path / "Temp" / "_MEI0000fe3c2"
    assert childenv.environment({var: muerta}, bundle=str(otra_mei), originals={}) == {}


def test_lo_apuntado_por_el_hook_tampoco_vale_si_es_de_otra_mei(mei, tmp_path):
    """El hook propio apunta lo que hereda; si era la _MEI muerta de otro, no se devuelve."""
    muerta = str(tmp_path / "Temp" / "_MEI000028382" / "_tcl_data")
    env = childenv.environment(_entorno_del_exe(mei), bundle=str(mei),
                               originals={"TCL_LIBRARY": muerta, "TK_LIBRARY": None})
    assert "TCL_LIBRARY" not in env


def test_del_path_solo_salen_las_entradas_del_exe(mei):
    sep = os.pathsep
    del_exe = [str(mei), str(mei / "sub") + "\\", f'"{mei}"']
    if WIN:
        del_exe.append(str(mei).upper())            # en Windows las rutas no distinguen
    base = {"PATH": sep.join([r"C:\Windows", *del_exe, r"D:\tools"])}
    env = childenv.environment(base, bundle=str(mei))
    assert env["PATH"] == sep.join([r"C:\Windows", r"D:\tools"])


def test_una_carpeta_que_solo_empieza_igual_no_es_la_del_exe(mei):
    vecina = str(mei) + "7"                                  # _MEI12345627
    base = {"PATH": vecina, "OTRA": str(mei) + "_copia"}
    assert childenv.environment(base, bundle=str(mei)) == base


def test_si_no_queda_nada_la_variable_desaparece(mei):
    env = childenv.environment({"QT_PLUGIN_PATH": str(mei / "plugins")}, bundle=str(mei))
    assert env == {}


def test_no_modifica_el_entorno_de_partida(mei):
    base = _entorno_del_exe(mei)
    copia = dict(base)
    childenv.environment(base, bundle=str(mei), originals={})
    assert base == copia


def test_el_reinicio_pide_una_instancia_nueva(mei):
    env = childenv.restart_environment(_entorno_del_exe(mei), bundle=str(mei), originals={})
    assert env[childenv.RESET_VAR] == "1"
    assert not [k for k in env if k.startswith("_PYI_")]
    # La variable es SOLO para volver a abrir AppCloner: un clon no la recibe.
    assert childenv.RESET_VAR not in childenv.environment(_entorno_del_exe(mei),
                                                          bundle=str(mei), originals={})


# -------------------------------------------------------------- runtime hook ---
def test_el_runtime_hook_apunta_lo_que_traia_la_persona(monkeypatch):
    monkeypatch.setattr(sys, childenv.ORIGINALS_ATTR, None, raising=False)
    monkeypatch.setenv("TCL_LIBRARY", r"C:\Tcl\lib\tcl8.6")
    monkeypatch.delenv("TK_LIBRARY", raising=False)
    runpy.run_path(str(HOOK))
    assert getattr(sys, childenv.ORIGINALS_ATTR) == {"TCL_LIBRARY": r"C:\Tcl\lib\tcl8.6",
                                                     "TK_LIBRARY": None}


def test_hook_mas_tk_de_pyinstaller_mas_childenv_devuelven_lo_de_la_persona(mei, monkeypatch):
    """La secuencia del .exe de punta a punta, con el hook real."""
    monkeypatch.setattr(sys, childenv.ORIGINALS_ATTR, None, raising=False)
    monkeypatch.setenv("TCL_LIBRARY", r"C:\Tcl\lib\tcl8.6")
    monkeypatch.delenv("TK_LIBRARY", raising=False)
    runpy.run_path(str(HOOK))                              # 1. el propio, primero
    monkeypatch.setenv("TCL_LIBRARY", str(mei / "_tcl_data"))   # 2. pyi_rth__tkinter
    monkeypatch.setenv("TK_LIBRARY", str(mei / "_tk_data"))
    monkeypatch.setattr(childenv, "bundle_dir", lambda: str(mei))
    env = childenv.environment()                           # 3. lo que recibe el clon
    assert env["TCL_LIBRARY"] == r"C:\Tcl\lib\tcl8.6"
    assert "TK_LIBRARY" not in env


def test_las_tres_ordenes_de_compilacion_llevan_el_hook():
    """Sin el hook, el TCL_LIBRARY de la persona no llega a los clones del .exe."""
    for f in (".github/workflows/ci.yml", ".github/workflows/release.yml", "build.bat"):
        assert "packaging/pyi_rth_appcloner_env.py" in (ROOT / f).read_text(encoding="utf-8"), f


# -------------------------------------------------------------- autoprueba ---
def test_la_autoprueba_pasa_desde_el_codigo_fuente():
    assert childenv.selfcheck() == ""


def test_selftest_falla_con_codigo_2_por_stderr_y_sin_dialogo(monkeypatch, capsys):
    """Un MessageBox en la CI colgaria el paso: el fallo sale por el codigo."""
    from appcloner import __main__ as entrada
    monkeypatch.setattr(entrada, "_err", lambda _m: pytest.fail("abrio un cuadro de dialogo"))
    monkeypatch.setattr(childenv, "selfcheck", lambda: "algo falla")
    assert entrada._selftest() == 2
    assert "algo falla" in capsys.readouterr().err
    monkeypatch.setattr(childenv, "selfcheck", lambda: "")
    assert entrada._selftest() == 0


def _como_el_exe(monkeypatch, mei, originales):
    """Este proceso de pruebas, con lo que el arranque de PyInstaller deja en el .exe."""
    monkeypatch.setattr(childenv, "bundle_dir", lambda: str(mei))
    monkeypatch.setattr(sys, childenv.ORIGINALS_ATTR, originales, raising=False)
    for k, v in _entorno_del_exe(mei).items():
        if k.startswith("_PYI_") or k in ("TCL_LIBRARY", "TK_LIBRARY"):
            monkeypatch.setenv(k, v)


def test_la_autoprueba_pasa_con_un_exe_bien_compilado(monkeypatch, mei):
    _como_el_exe(monkeypatch, mei, {"TCL_LIBRARY": None, "TK_LIBRARY": None})
    assert childenv.selfcheck() == ""


def test_la_autoprueba_pide_el_hook_si_el_exe_no_lo_lleva(monkeypatch, mei):
    _como_el_exe(monkeypatch, mei, None)               # sin el atributo que deja el hook
    assert "runtime hook" in childenv.selfcheck()


def test_la_autoprueba_caza_un_hook_que_corre_tarde(monkeypatch, mei):
    _como_el_exe(monkeypatch, mei, {"TCL_LIBRARY": str(mei / "_tcl_data"), "TK_LIBRARY": None})
    assert "despues" in childenv.selfcheck()


def test_la_autoprueba_caza_una_fuga_aunque_environment_falle(monkeypatch, mei):
    """La busqueda por NOMBRE de la carpeta no depende de la logica de environment()."""
    _como_el_exe(monkeypatch, mei, {"TCL_LIBRARY": None, "TK_LIBRARY": None})
    real = childenv.environment
    monkeypatch.setattr(childenv, "environment",
                        lambda *a, **k: {**real(*a, **k), "RARA": str(mei).upper() + r"\x"})
    assert "RARA" in childenv.selfcheck()


def test_la_autoprueba_caza_que_el_valor_de_la_persona_se_pierda(monkeypatch, mei):
    _como_el_exe(monkeypatch, mei, {"TCL_LIBRARY": r"C:\Tcl\lib\tcl8.6", "TK_LIBRARY": None})
    real = childenv.environment
    monkeypatch.setattr(childenv, "environment",
                        lambda *a, **k: {k2: v for k2, v in real(*a, **k).items()
                                         if k2 != "TCL_LIBRARY"})
    assert "TCL_LIBRARY" in childenv.selfcheck()


class _Kernel32Falso:
    """Un directorio de DLL de mentira cuyo SetDllDirectoryW puede fallar."""

    def __init__(self, inicial, no_quita=False, no_restaura=False):
        self.dir, self.no_quita, self.no_restaura = inicial, no_quita, no_restaura

    def SetDllDirectoryW(self, ruta):        # noqa: N802 - nombre de la API
        if (ruta is None and self.no_quita) or (ruta is not None and self.no_restaura):
            return False
        self.dir = ruta or ""
        return True


def _dll_falsa(monkeypatch, k32):
    monkeypatch.setattr(childenv, "_kernel32", lambda: k32)
    monkeypatch.setattr(childenv, "dll_directory", lambda: k32.dir)
    monkeypatch.setattr(childenv.sys, "platform", "win32")


def test_la_autoprueba_caza_un_directorio_de_dll_que_no_se_quita(monkeypatch):
    _dll_falsa(monkeypatch, _Kernel32Falso(r"C:\x\_MEI1", no_quita=True))
    assert "directorio de DLL" in childenv.selfcheck()


def test_la_autoprueba_caza_un_directorio_de_dll_que_no_se_restaura(monkeypatch):
    _dll_falsa(monkeypatch, _Kernel32Falso(r"C:\x\_MEI1", no_restaura=True))
    assert "no se restauro" in childenv.selfcheck()


def test_la_autoprueba_pasa_con_un_directorio_de_dll_que_se_quita_y_vuelve(monkeypatch):
    k32 = _Kernel32Falso(r"C:\x\_MEI1")
    _dll_falsa(monkeypatch, k32)
    assert childenv.selfcheck() == ""
    assert k32.dir == r"C:\x\_MEI1"


def test_selftest_deja_el_motivo_en_el_informe_y_resiste_una_excepcion(monkeypatch, tmp_path):
    from appcloner import __main__ as entrada
    informe = tmp_path / "selftest.txt"
    monkeypatch.setenv("APPCLONER_SELFTEST_REPORT", str(informe))
    monkeypatch.setattr(entrada, "_err", lambda _m: pytest.fail("abrio un cuadro de dialogo"))

    def revienta():
        raise OSError("kernel32 no responde")

    monkeypatch.setattr(childenv, "selfcheck", revienta)
    assert entrada._selftest() == 2
    assert "kernel32 no responde" in informe.read_text(encoding="utf-8")


# -------------------------------------------------- donde se lanzan procesos ---
class _PopenFalso:
    """Apunta con que entorno y con que directorio de DLL se creo el proceso."""

    llamadas: list = []

    def __init__(self, cmd, **kw):
        self.pid = 4242
        _PopenFalso.llamadas.append({"cmd": cmd, "env": kw.get("env"),
                                     "dll": childenv.dll_directory()})

    def poll(self):
        return None


@pytest.fixture()
def popen_falso(monkeypatch):
    _PopenFalso.llamadas = []
    monkeypatch.setattr(subprocess, "Popen", _PopenFalso)
    return _PopenFalso.llamadas


@pytest.fixture()
def directorio_dll(tmp_path):
    """Pone un directorio de DLL como el del .exe y deja el de antes al acabar."""
    if not WIN:
        yield ""
        return
    k32 = childenv._kernel32()
    antes = childenv.dll_directory()
    k32.SetDllDirectoryW(str(tmp_path))
    try:
        yield str(tmp_path)
    finally:
        k32.SetDllDirectoryW(antes or None)


def test_un_clon_se_lanza_sin_nada_del_exe(monkeypatch, tmp_path, mei, popen_falso,
                                           directorio_dll):
    _como_el_exe(monkeypatch, mei, {"TCL_LIBRARY": None, "TK_LIBRARY": None})
    exe = tmp_path / "App.exe"
    exe.write_text("x")
    clone = Clone.new("t", str(exe))
    launcher.launch(clone)
    (llamada,) = popen_falso
    env = llamada["env"]
    assert not [k for k in env if k.upper().startswith("_PYI_")]
    assert "TCL_LIBRARY" not in env and "TK_LIBRARY" not in env
    assert env["APPCLONER_CLONE_ID"] == clone.id           # lo del clon, si
    assert llamada["dll"] == ""                            # sin el directorio de DLL...
    assert childenv.dll_directory() == directorio_dll      # ...que vuelve al acabar


def test_el_modo_cuenta_tambien_crea_el_proceso_sin_el_directorio_de_dll(
        monkeypatch, tmp_path, directorio_dll):
    from appcloner.core import accounts
    visto = {}

    def launch_as(account, password, cmd, cwd, env):
        visto.update(dll=childenv.dll_directory(), env=env)
        return 4242

    monkeypatch.setattr(accounts, "launch_as", launch_as)
    exe = tmp_path / "App.exe"
    exe.write_text("x")
    assert launcher.launch_as_account(Clone.new("t", str(exe)), "otra", "clave") == 4242
    assert visto == {"dll": "", "env": None}   # el entorno lo pone el perfil de la cuenta
    assert childenv.dll_directory() == directorio_dll


def test_el_ayudante_de_actualizacion_relanza_una_instancia_nueva(monkeypatch, tmp_path,
                                                                  popen_falso, directorio_dll):
    monkeypatch.setenv("_PYI_ARCHIVE_FILE", str(tmp_path / "AppCloner.exe"))
    monkeypatch.setenv("_PYI_PARENT_PROCESS_LEVEL", "1")
    nuevo = tmp_path / "AppCloner-9.9.9.exe"
    nuevo.write_bytes(b"nuevo")
    monkeypatch.setattr(selfupdate, "pending", lambda: {"file": str(nuevo), "version": "9.9.9"})
    monkeypatch.setattr(selfupdate, "where", lambda: tmp_path / "AppCloner.exe")
    monkeypatch.setattr(selfupdate, "can_self_update", lambda: (True, ""))
    monkeypatch.setattr(selfupdate, "update_dir", lambda: tmp_path)
    monkeypatch.setattr(selfupdate, "_pending_file", lambda: tmp_path / "pending.json")
    assert selfupdate.launch_helper(relaunch=True) is True
    (llamada,) = popen_falso
    assert llamada["env"][childenv.RESET_VAR] == "1"
    assert not [k for k in llamada["env"] if k.upper().startswith("_PYI_")]
    assert llamada["dll"] == ""
    assert childenv.dll_directory() == directorio_dll


@pytest.mark.skipif(not WIN, reason="las notificaciones son de Windows")
def test_la_notificacion_tampoco_hereda_nada_del_exe(monkeypatch, popen_falso, directorio_dll):
    monkeypatch.setenv("_PYI_ARCHIVE_FILE", r"C:\x\AppCloner.exe")
    winextra.toast("titulo", "mensaje")
    (llamada,) = popen_falso
    assert llamada["env"]["APPCLONER_TOAST_TITLE"] == "titulo"
    assert "_PYI_ARCHIVE_FILE" not in llamada["env"]
    assert llamada["dll"] == ""


def _nombre(nodo) -> str:
    """`os.environ.copy` para el nodo de esa expresion; '' si no es un nombre."""
    partes = []
    while isinstance(nodo, ast.Attribute):
        partes.append(nodo.attr)
        nodo = nodo.value
    if isinstance(nodo, ast.Name):
        partes.append(nodo.id)
        return ".".join(reversed(partes))
    return ""


def _saltos_de_childenv(arbol) -> list[str]:
    """Lanzamientos que se llevarian lo del .exe, leidos del codigo (no del texto)."""
    padres = {h: p for p in ast.walk(arbol) for h in ast.iter_child_nodes(p)}

    def dentro_de_standard_dll_search(nodo) -> bool:
        while nodo in padres:
            nodo = padres[nodo]
            if isinstance(nodo, ast.With) and any(
                    isinstance(i.context_expr, ast.Call)
                    and _nombre(i.context_expr.func).endswith("standard_dll_search")
                    for i in nodo.items):
                return True
        return False

    malos = []
    for n in ast.walk(arbol):
        if isinstance(n, ast.Dict) and any(k is None and _nombre(v) == "os.environ"
                                           for k, v in zip(n.keys, n.values)):
            malos.append(f"{n.lineno}: {{**os.environ}}")
        if not isinstance(n, ast.Call):
            continue
        f = _nombre(n.func)
        if (f in ("os.startfile", "startfile", "os.system", "os.popen", "os.environ.copy")
                or f.startswith(("os.spawn", "os.exec", "webbrowser.open"))
                or f.endswith(("ShellExecuteW", "ShellExecuteA", "ShellExecuteExW"))
                or (f == "dict" and n.args and _nombre(n.args[0]) == "os.environ")):
            malos.append(f"{n.lineno}: {f}")
        elif f.endswith("Popen"):
            env = next((k.value for k in n.keywords if k.arg == "env"), None)
            if env is None or _nombre(env) == "os.environ" or not dentro_de_standard_dll_search(n):
                malos.append(f"{n.lineno}: {f} sin env limpio o fuera de standard_dll_search")
    return malos


def test_ningun_modulo_lanza_procesos_saltandose_childenv():
    """Copiar os.environ, un Popen sin `env` o ShellExecute a pelo se llevan lo del .exe.

    Se lee el codigo con `ast`: un comentario que nombre `os.startfile` no cuenta, y
    un `Popen` tiene que llevar `env=` y crearse dentro de `standard_dll_search()`.
    Los `subprocess.run` de herramientas que AppCloner espera quedan fuera a proposito
    (ver el docstring de core/childenv).
    """
    culpables = {}
    for p in (ROOT / "appcloner").rglob("*.py"):
        if p.name == "childenv.py":
            continue
        malos = _saltos_de_childenv(ast.parse(p.read_text(encoding="utf-8")))
        if malos:
            culpables[str(p.relative_to(ROOT))] = malos
    assert culpables == {}, ("usa childenv.environment() con standard_dll_search(), "
                             "childenv.shell_open() o childenv.open_url()")


def test_la_guardiana_caza_lo_que_debe_y_no_lo_que_no():
    malo = ("import os, subprocess, webbrowser\n"
            "subprocess.Popen(['x'])\n"
            "os.startfile('c')\n"
            "webbrowser.open_new_tab('u')\n"
            "e = {**os.environ}\n")
    assert len(_saltos_de_childenv(ast.parse(malo))) == 4
    bueno = ("from . import childenv\nimport subprocess\n"
             "# antes: os.startfile(x) y webbrowser.open(u)\n"
             "with childenv.standard_dll_search():\n"
             "    subprocess.Popen(['x'], env=childenv.environment())\n"
             "childenv.shell_open('c')\n")
    assert _saltos_de_childenv(ast.parse(bueno)) == []


# ------------------------------------------------------------------ open_url ---
def test_open_url_por_shellexecute_va_con_el_entorno_limpio(monkeypatch, mei, directorio_dll):
    """Lo normal en Windows: webbrowser usa os.startfile."""
    import webbrowser
    _como_el_exe(monkeypatch, mei, {"TCL_LIBRARY": None, "TK_LIBRARY": None})
    visto = {}

    class _PorDefecto:                       # hace de webbrowser.WindowsDefault
        def open(self, url):
            visto.update(url=url, pyi=os.environ.get("_PYI_ARCHIVE_FILE"),
                         dll=childenv.dll_directory())
            return True

    monkeypatch.setattr(webbrowser, "get", lambda *a: _PorDefecto())
    assert childenv.open_url("https://example.org") is True
    assert visto == {"url": "https://example.org", "pyi": None, "dll": ""}
    assert os.environ["_PYI_ARCHIVE_FILE"]                   # la app, como estaba


def test_open_url_con_browser_no_espera_al_navegador(monkeypatch, mei, popen_falso,
                                                    directorio_dll):
    """Con BROWSER, webbrowser esperaria a que se cerrase el navegador."""
    import webbrowser
    _como_el_exe(monkeypatch, mei, {"TCL_LIBRARY": None, "TK_LIBRARY": None})
    navegador = webbrowser.GenericBrowser([r"C:\nav\nav.exe", "--nueva", "%s"])
    monkeypatch.setattr(webbrowser, "get", lambda *a: navegador)
    assert childenv.open_url("https://example.org") is True
    (llamada,) = popen_falso                 # el Popen falso no espera a nada
    assert llamada["cmd"] == [r"C:\nav\nav.exe", "--nueva", "https://example.org"]
    assert not [k for k in llamada["env"] if k.startswith("_PYI_")]
    assert llamada["dll"] == ""


# ------------------------------------------------------------- ShellExecute ---
def test_el_entorno_de_la_app_se_limpia_solo_durante_el_bloque(monkeypatch, mei):
    _como_el_exe(monkeypatch, mei, {"TCL_LIBRARY": r"C:\Tcl\lib\tcl8.6", "TK_LIBRARY": None})
    antes = dict(os.environ)
    with pytest.raises(RuntimeError):
        with childenv.clean_process_environment():
            assert not [k for k in os.environ if k.startswith("_PYI_")]
            assert os.environ["TCL_LIBRARY"] == r"C:\Tcl\lib\tcl8.6"   # el de la persona
            assert "TK_LIBRARY" not in os.environ
            raise RuntimeError("ShellExecute fallo")
    assert dict(os.environ) == antes                    # todo como estaba, aunque falle


@pytest.mark.skipif(not WIN, reason="ShellExecute es de Windows")
def test_shellexecute_hereda_el_entorno_de_la_app_y_el_bloque_lo_limpia(monkeypatch, tmp_path,
                                                                       directorio_dll):
    """Lo que `os.startfile` (y `webbrowser.open`) crea es hijo de AppCloner.

    Control: sin el bloque, el hijo recibe las _PYI_* y el directorio de DLL.
    Con el bloque, nada. El hijo se abre oculto (SW_HIDE): no se ve ninguna ventana.
    """
    import json
    import time
    monkeypatch.setenv("_PYI_ARCHIVE_FILE", r"C:\x\AppCloner.exe")
    # Una DLL que solo esta en el directorio de DLL del padre (el fixture lo apunta aqui).
    shutil.copy(os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                             "System32", "version.dll"), tmp_path / "appcloner_sonda_shell.dll")
    sonda = tmp_path / "sonda.py"
    sonda.write_text(
        "import ctypes, json, os, sys\n"
        "try:\n"
        "    ctypes.WinDLL('appcloner_sonda_shell.dll', winmode=0); dll = 'encontrada'\n"
        "except OSError:\n"
        "    dll = 'no'\n"
        "json.dump({'pyi': os.environ.get('_PYI_ARCHIVE_FILE'), 'dll': dll},\n"
        "          open(sys.argv[1], 'w'))\n", encoding="utf-8")

    # Otra carpeta de trabajo: la actual tambien entra en la busqueda estandar de DLL.
    trabajo = tmp_path / "trabajo"
    trabajo.mkdir()

    def abre(nombre):
        salida = tmp_path / nombre
        os.startfile(sys.executable, "open", f'-I "{sonda}" "{salida}"', str(trabajo), 0)
        for _ in range(300):
            if salida.exists() and salida.stat().st_size:
                time.sleep(0.1)
                return json.loads(salida.read_text())
            time.sleep(0.1)
        pytest.fail("la sonda no escribio nada")

    control = abre("control.json")
    assert control == {"pyi": r"C:\x\AppCloner.exe", "dll": "encontrada"}, \
        "control: ShellExecute ya no pasa al hijo el entorno ni el directorio de DLL de la app"
    with childenv.clean_process_environment():
        limpio = abre("limpio.json")
    assert limpio == {"pyi": None, "dll": "no"}
    assert os.environ["_PYI_ARCHIVE_FILE"] == r"C:\x\AppCloner.exe"     # la app, como estaba
    assert childenv.dll_directory() == directorio_dll


# ------------------------------------------------- el mecanismo, en Windows ---
@pytest.mark.skipif(not WIN, reason="SetDllDirectoryW es de Windows")
def test_el_directorio_de_dll_se_hereda_y_standard_dll_search_lo_corta(tmp_path,
                                                                       directorio_dll):
    """Por que existe `standard_dll_search`, medido en vez de supuesto.

    Un hijo carga por la busqueda ESTANDAR una DLL que solo esta en el directorio
    que puso el padre con SetDllDirectoryW. Fuera del bloque la encuentra (eso le
    pasaba a cada clon con tcl86t.dll o libcrypto-3.dll del _MEI de AppCloner);
    dentro, no. Si Windows dejara de heredarlo, el control lo dira.
    """
    sonda = "appcloner_sonda_childenv.dll"
    shutil.copy(os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                             "System32", "version.dll"), tmp_path / sonda)
    hijo = [sys.executable, "-I", "-c",
            "import ctypes, sys\n"
            "try:\n"
            f"    ctypes.WinDLL({sonda!r}, winmode=0); print('encontrada')\n"
            "except OSError:\n"
            "    print('no')\n"]

    def corre():
        return subprocess.run(hijo, capture_output=True, text=True, timeout=60).stdout.strip()

    assert corre() == "encontrada", "control: el hijo ya no hereda el directorio de DLL"
    with childenv.standard_dll_search():
        p = subprocess.Popen(hijo, stdout=subprocess.PIPE, text=True)
    assert p.communicate(timeout=60)[0].strip() == "no"
    assert childenv.dll_directory() == directorio_dll


@pytest.mark.skipif(not WIN, reason="SetDllDirectoryW es de Windows")
def test_standard_dll_search_restaura_aunque_algo_falle_y_admite_anidarse(directorio_dll):
    with pytest.raises(RuntimeError):
        with childenv.standard_dll_search():
            with childenv.standard_dll_search():
                assert childenv.dll_directory() == ""
            raise RuntimeError("fallo al lanzar")
    assert childenv.dll_directory() == directorio_dll
