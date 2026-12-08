"""Instalar una version nueva encima de la que esta corriendo.

## Por que hace falta un ayudante externo

Lo evidente seria, desde dentro del propio programa, renombrar el `.exe` en
marcha y poner el nuevo en su sitio. **Medido en este PC el 2026-09-09: no es
fiable.** Dos intentos seguidos con el mismo binario dieron resultados
distintos — uno renombro y el otro fallo con `WinError 32: el proceso no puede
acceder al archivo porque esta siendo usado por otro proceso`. Y en el intento
que si renombro, el proceso viejo **acabo en codigo 1 en vez de 0** (el control,
sin tocar el archivo, salia 0): un `.exe` de PyInstaller en modo *onefile* se
relanza a si mismo como proceso hijo por su RUTA, asi que cambiarle el archivo
debajo lo rompe.

Conclusion: el que sustituye el archivo tiene que ser **otro proceso que espere a
que este muera**. Es el patron clasico de los actualizadores en Windows y aqui es
un `.ps1` corto que:

1. espera a que el PID de AppCloner desaparezca;
2. mueve el ejecutable nuevo encima del viejo, reintentando un rato;
3. escribe el resultado en un archivo que la app lee al arrancar (una
   actualizacion que falla en silencio es peor que no actualizar);
4. relanza la app, solo si se le pidio.

Si el movimiento falla, no se ha destruido nada: el ejecutable viejo sigue en su
sitio y el nuevo sigue descargado. El ayudante relanza el viejo de todas formas,
para que nadie se quede sin app por una actualizacion.

## Donde NO se actualiza solo

- **Desde el codigo fuente**: no hay ejecutable que sustituir.
- **Instalado con winget**: su copia esta bajo `WinGet\\Packages` y winget lleva
  la cuenta de lo que hay ahi. Sustituirselo por detras le desalinea el
  inventario; se avisa de usar `winget upgrade`.
- **Instalado con el instalador** (Program Files): la carpeta no es escribible
  sin permisos de administrador. La comprobacion es escribir de verdad un archivo
  de prueba junto al `.exe`, no adivinar por la ruta.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from . import childenv, paths, syscmd, updates

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

# NO se usa DETACHED_PROCESS aqui, y no es un descuido. Medido el 2026-09-09 con
# el mismo script y el mismo PowerShell, cambiando solo las banderas:
#
#     solo CREATE_NO_WINDOW   -> el testigo se escribe, salida 0
#     solo DETACHED_PROCESS   -> el testigo NO se escribe, salida 0
#
# Con DETACHED_PROCESS, `powershell.exe` se queda sin consola y **termina en 0 sin
# ejecutar el script**: un exito falso, del que solo te enteras porque el archivo
# que deberia haber escrito no esta. Lo cazo la prueba de extremo a extremo con el
# .exe real, no la revision del codigo. `CREATE_NO_WINDOW` da una consola que no
# se muestra, que es lo que hace falta, y el hijo sobrevive igual a la muerte del
# padre (en Windows los procesos hijo son independientes por defecto).

SOURCE = "source"
PORTABLE = "portable"
INSTALLED = "installed"
WINGET = "winget"

_HELPER = "aplicar-actualizacion.ps1"
_PENDING = "pending.json"
_RESULT = "result.json"


# --------------------------------------------------------------- contexto ---
def where() -> Path | None:
    """Ruta del ejecutable empaquetado, o None si se corre desde el codigo."""
    if not getattr(sys, "frozen", False):
        return None
    try:
        return Path(sys.executable).resolve()
    except OSError:
        return None


def install_kind() -> str:
    exe = where()
    if exe is None:
        return SOURCE
    low = str(exe).lower()
    if "winget" in low and "packages" in low:
        return WINGET
    if not _folder_writable(exe.parent):
        return INSTALLED
    return PORTABLE


def _folder_writable(folder: Path) -> bool:
    """True si se puede escribir en la carpeta. Se prueba, no se supone."""
    try:
        probe = folder / f".appcloner_write_{os.getpid()}"
        probe.write_text("ok", encoding="ascii")
        probe.unlink()
        return True
    except OSError:
        return False


def can_self_update() -> tuple[bool, str]:
    """(se_puede, motivo_si_no). El motivo esta escrito para mostrarlo tal cual."""
    from .i18n import tr
    kind = install_kind()
    if kind == SOURCE:
        return False, tr("Estas ejecutando AppCloner desde el codigo fuente: "
                         "actualiza con «git pull» o baja el codigo nuevo.")
    if kind == WINGET:
        return False, tr("AppCloner se instalo con winget. Actualizalo con "
                         "«winget upgrade EazyHood.AppCloner» para que winget siga "
                         "llevando la cuenta.")
    if kind == INSTALLED:
        return False, tr("La carpeta de AppCloner no es escribible (instalacion en "
                         "Program Files). Descarga la version nueva y vuelve a "
                         "pasar el instalador.")
    return True, ""


# ---------------------------------------------------------------- carpeta ---
def update_dir() -> Path:
    d = paths.data_dir() / "update"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _pending_file() -> Path:
    return update_dir() / _PENDING


def pending() -> dict | None:
    """La actualizacion descargada y verificada que espera, o None.

    Se vuelve a comprobar que el archivo existe: un `pending.json` que apunta a un
    `.exe` que ya no esta (limpieza de disco, antivirus, el usuario vaciando la
    carpeta) haria que la app prometiese una actualizacion que no puede aplicar.
    """
    try:
        data = json.loads(_pending_file().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    exe = data.get("file") or ""
    if not exe or not Path(exe).is_file():
        return None
    if not updates.is_newer(data.get("version", "")):
        # Ya se instalo (o se instalo algo mas nuevo): sobra.
        discard()
        return None
    return data


def discard() -> None:
    """Tira la actualizacion descargada (y su marca)."""
    d = update_dir()
    try:
        data = json.loads(_pending_file().read_text(encoding="utf-8"))
        f = data.get("file")
        if f:
            Path(f).unlink(missing_ok=True)
    except (OSError, json.JSONDecodeError):
        pass
    for name in (_PENDING, _HELPER):
        (d / name).unlink(missing_ok=True)


def stage(info: dict, on_progress=None, cancel=None) -> dict:
    """Descarga y VERIFICA la version nueva. Devuelve la marca de pendiente.

    Lanza `ValueError` si el hash no cuadra, y en ese caso borra el archivo: un
    ejecutable que no coincide con el hash publicado no se guarda «por si acaso».
    """
    from .i18n import tr

    url = info.get("asset_url") or ""
    if not url:
        raise ValueError(tr("La version nueva no publica un ejecutable descargable."))
    expected = updates.fetch_expected_sha256(info.get("sums_url", ""))
    if not expected:
        raise ValueError(tr("La version nueva no publica su suma SHA256; no se "
                            "instala nada sin poder comprobarla."))
    version = info.get("version", "")
    dest = update_dir() / f"AppCloner-{version or 'nueva'}.exe"
    updates.download(url, dest, expected_size=info.get("asset_size", 0),
                     on_progress=on_progress, cancel=cancel)
    got = updates.sha256_of(dest)
    if got != expected:
        dest.unlink(missing_ok=True)
        raise ValueError(tr("El archivo descargado no coincide con la suma SHA256 "
                            "publicada. No se instala."))
    mark = {"version": version, "file": str(dest), "sha256": got,
            "url": info.get("url", ""), "staged_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    paths.write_atomic(_pending_file(), json.dumps(mark, indent=2, ensure_ascii=False))
    return mark


# --------------------------------------------------------------- ayudante ---
def _ps_quote(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _helper_script(old: Path, new: Path, pid: int, result: Path,
                   relaunch: bool) -> str:
    return f"""$ErrorActionPreference = 'Continue'
$old = {_ps_quote(str(old))}
$new = {_ps_quote(str(new))}
$res = {_ps_quote(str(result))}
$target = {pid}
$relaunch = ${'true' if relaunch else 'false'}

# 1. Esperar a que AppCloner muera de verdad (hasta 60 s). Sin esto el mover
#    falla siempre: el .exe en marcha no se puede sobrescribir.
for ($i = 0; $i -lt 120; $i++) {{
  if (-not (Get-Process -Id $target -ErrorAction SilentlyContinue)) {{ break }}
  Start-Sleep -Milliseconds 500
}}

# 2. Mover el nuevo encima del viejo, reintentando: el antivirus puede tener el
#    archivo un momento justo despues de que el proceso salga.
$ok = $false
$err = ''
for ($i = 0; $i -lt 30; $i++) {{
  try {{
    Move-Item -LiteralPath $new -Destination $old -Force -ErrorAction Stop
    $ok = $true
    # Se limpia el error del intento anterior: el primer intento falla casi
    # siempre porque Windows aun no ha soltado el .exe que acaba de salir, y
    # dejarlo escrito haria que un exito llevase un mensaje de fallo dentro.
    $err = ''
    break
  }} catch {{
    $err = $_.Exception.Message
    Start-Sleep -Milliseconds 500
  }}
}}

# 3. Dejar constancia: una actualizacion que falla en silencio es peor que
#    ninguna. La app lee este archivo al arrancar y lo cuenta.
$payload = [ordered]@{{ ok = $ok; error = $err; at = (Get-Date).ToString('s') }}
$payload | ConvertTo-Json | Set-Content -LiteralPath $res -Encoding UTF8

# 4. Volver a abrir la app si se pidio. Si el movimiento fallo se abre la vieja:
#    nadie debe quedarse sin app por una actualizacion.
if ($relaunch -and (Test-Path -LiteralPath $old)) {{
  Start-Process -FilePath $old
}}
"""


def launch_helper(relaunch: bool = True) -> bool:
    """Lanza el ayudante que sustituira el .exe cuando este proceso termine.

    Devuelve False si no habia nada verificado que instalar. Quien llama debe
    cerrar la app justo despues: el ayudante espera a que muera.
    """
    mark = pending()
    exe = where()
    if not mark or exe is None:
        return False
    ok, _why = can_self_update()
    if not ok:
        return False
    d = update_dir()
    script = d / _HELPER
    result = d / _RESULT
    result.unlink(missing_ok=True)
    # UTF-8 CON BOM a proposito: Windows PowerShell 5.1 lee un .ps1 sin BOM como
    # ANSI, y una ruta con acentos o con otro alfabeto (C:\Users\Jose\...) llegaria
    # corrupta y el mover fallaria por «no existe».
    script.write_text(_helper_script(exe, Path(mark["file"]), os.getpid(), result,
                                     relaunch), encoding="utf-8-sig")
    try:
        # El ayudante vuelve a abrir ESTE mismo .exe cuando AppCloner ya se cerro.
        # Con las _PYI_* heredadas, PyInstaller lo tomaria por un subproceso de la
        # instancia cerrada y buscaria su carpeta temporal, ya borrada: hay que pedir
        # una instancia nueva (ver core/childenv.restart_environment).
        with childenv.standard_dll_search():
            subprocess.Popen(
                [syscmd.powershell(), "-NoProfile", "-NonInteractive",
                 "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
                 "-File", str(script)],
                creationflags=NO_WINDOW, close_fds=True, cwd=str(d),
                env=childenv.restart_environment())
    except OSError:
        return False
    # La marca se quita ya: el ayudante tiene la ruta y, si algo sale mal, el
    # arranque siguiente no debe volver a intentar lo mismo en bucle.
    _pending_file().unlink(missing_ok=True)
    return True


def take_result() -> dict | None:
    """Resultado del ultimo ayudante, y lo consume. None si no hay ninguno."""
    f = update_dir() / _RESULT
    try:
        data = json.loads(f.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return None
    finally:
        f.unlink(missing_ok=True)
    return data if isinstance(data, dict) else None


def cleanup() -> None:
    """Restos de actualizaciones viejas: descargas a medias y el .ps1 gastado."""
    d = update_dir()
    keep = ""
    mark = pending()
    if mark:
        keep = mark.get("file", "")
    for f in d.glob("*"):
        try:
            if f.name in (_PENDING, _RESULT):
                continue
            if str(f) == keep:
                continue
            if f.suffix in (".part", ".exe", ".ps1"):
                f.unlink(missing_ok=True)
        except OSError:
            pass
