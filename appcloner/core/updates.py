"""Comprobacion de actualizaciones desde las releases de GitHub y descarga.

Aqui solo se PREGUNTA y se DESCARGA. Sustituir el ejecutable en marcha es otro
problema y vive en `selfupdate`.

Dos cosas que este modulo aprendio:

1. **Comparar versiones por tuplas de distinta longitud miente.** `(4, 1)` es
   menor que `(4, 1, 0)` en Python, asi que una release `v4.1` se habria visto
   como mas nueva que la version instalada `4.1.0` y la app habria ofrecido
   actualizarse a si misma en bucle. Las tuplas se rellenan a tres numeros.

2. **Una descarga sin verificar no se puede ejecutar.** Cada release publica un
   `SHA256SUMS.txt` (lo genera el CI); el `.exe` descargado se comprueba contra
   el, y si no cuadra se borra y no se instala nada. Hay que ser honesto sobre
   que protege esto: cubre una descarga corrupta o manipulada en transito, no una
   cuenta de GitHub comprometida (quien pueda publicar la release puede publicar
   tambien su hash). Para eso hace falta firmar el binario.
"""
from __future__ import annotations

import hashlib
import json
import urllib.request
from pathlib import Path

from .. import __version__

REPO = "EazyHood/AppCloner"
RELEASES_URL = f"https://github.com/{REPO}/releases/latest"
_API = f"https://api.github.com/repos/{REPO}/releases/latest"

ASSET_NAME = "AppCloner.exe"
SUMS_NAME = "SHA256SUMS.txt"

_HEADERS = {"Accept": "application/vnd.github+json", "User-Agent": "AppCloner"}


def _parse(v: str) -> tuple[int, int, int]:
    """Version a tupla de exactamente tres numeros.

    Se rellena a tres a proposito: sin ello `_parse('4.1') < _parse('4.1.0')`, y
    una release etiquetada `v4.1` se declararia mas nueva que la 4.1.0 instalada.
    """
    v = (v or "").lstrip("vV").split("-")[0].split("+")[0]
    parts: list[int] = []
    for p in v.split("."):
        try:
            parts.append(int(p))
        except ValueError:
            parts.append(0)
    parts = (parts + [0, 0, 0])[:3]
    return parts[0], parts[1], parts[2]


def is_newer(candidate: str, current: str | None = None) -> bool:
    """True si `candidate` es una version posterior a la instalada.

    `current` se lee al LLAMAR, no al importar. Con `current: str = __version__`
    el valor quedaba congelado en el argumento por defecto en el momento del
    import, de modo que cambiarlo despues no surtia efecto. En la app real da
    igual —la version no cambia en marcha— pero convierte cualquier prueba que
    finja otra version en una prueba que miente, y eso ya paso una vez.
    """
    return _parse(candidate) > _parse(current if current is not None else __version__)


def check_latest(timeout: int = 10) -> dict | None:
    """Consulta la ultima release.

    Devuelve un dict con `version`, `url` (pagina), `newer`, `current`,
    `asset_url`, `asset_size`, `sums_url` y `notes`, o None si no se pudo.
    """
    try:
        req = urllib.request.Request(_API, headers=_HEADERS)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None
    tag = data.get("tag_name") or data.get("name") or ""
    if not tag:
        return None
    assets = {a.get("name"): a for a in (data.get("assets") or [])
              if isinstance(a, dict)}
    exe = assets.get(ASSET_NAME) or {}
    sums = assets.get(SUMS_NAME) or {}
    return {
        "version": tag.lstrip("vV"),
        "tag": tag,
        "url": data.get("html_url", RELEASES_URL),
        "newer": is_newer(tag),
        "current": __version__,
        "asset_url": exe.get("browser_download_url", ""),
        "asset_size": int(exe.get("size") or 0),
        "sums_url": sums.get("browser_download_url", ""),
        "notes": (data.get("body") or "").strip(),
    }


def fetch_expected_sha256(sums_url: str, name: str = ASSET_NAME,
                          timeout: int = 15) -> str:
    """Hash esperado del asset dentro de un `SHA256SUMS.txt`, o "".

    Formato estandar de `sha256sum`: `<hash>  <nombre>`. El archivo del CI se
    genera en Windows y llega con CRLF, asi que se parte por lineas y se limpia.
    """
    if not sums_url:
        return ""
    try:
        req = urllib.request.Request(sums_url, headers={"User-Agent": "AppCloner"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read().decode("utf-8", "replace")
    except Exception:
        return ""
    for line in text.splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and parts[-1].lstrip("*").lower() == name.lower():
            h = parts[0].strip().lower()
            if len(h) == 64 and all(c in "0123456789abcdef" for c in h):
                return h
    return ""


def sha256_of(path, chunk: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def download(url: str, dest, expected_size: int = 0, on_progress=None,
             cancel=None, timeout: int = 30) -> Path:
    """Descarga `url` en `dest`. Devuelve la ruta, o lanza.

    Escribe en un `.part` y solo renombra al final: un corte a mitad no deja un
    ejecutable truncado con el nombre bueno, que es la unica forma de que algo
    intente ejecutarlo despues.
    """
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "AppCloner"})
    done = 0
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        total = expected_size or int(resp.headers.get("Content-Length") or 0)
        with open(part, "wb") as fh:
            while True:
                if cancel is not None and cancel.is_set():
                    fh.close()
                    part.unlink(missing_ok=True)
                    raise InterruptedError("descarga cancelada")
                block = resp.read(256 * 1024)
                if not block:
                    break
                fh.write(block)
                done += len(block)
                if on_progress is not None:
                    try:
                        on_progress(done, total)
                    except Exception:
                        pass
    part.replace(dest)
    return dest
