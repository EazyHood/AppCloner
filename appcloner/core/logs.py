"""Registro de eventos: bitacora consultable de lo que hace AppCloner."""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone

from . import paths

_MAX_LINES = 2000
# Tamano a partir del cual merece la pena recortar. Antes se leia y reescribia el
# archivo ENTERO en cada evento; con varios hilos escribiendo (crear en lote,
# restaurar, el poll de la UI) eso era a la vez lento y una via directa a perder
# lineas, porque dos recortes simultaneos se pisaban.
_TRIM_BYTES = 512 * 1024

_LOCK = threading.Lock()


def _file():
    return paths.data_dir() / "events.log"


def log(event: str, detail: str = "", clone: str = "") -> None:
    """Anade una linea al registro (jsonl). Nunca lanza."""
    try:
        rec = {"t": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "event": event, "detail": detail, "clone": clone}
        f = _file()
        with _LOCK:
            with f.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            # Solo se recorta cuando el archivo ya abulta, no en cada linea.
            if f.stat().st_size > _TRIM_BYTES:
                _trim(f)
    except OSError:
        pass


def _trim(f) -> None:
    """Recorta el registro. Debe llamarse con `_LOCK` tomado."""
    try:
        lines = f.read_text(encoding="utf-8").splitlines()
        if len(lines) > _MAX_LINES:
            # Escritura atomica: un corte a mitad dejaba el registro truncado.
            paths.write_atomic(f, "\n".join(lines[-_MAX_LINES:]) + "\n")
    except OSError:
        pass


def tail(n: int = 200) -> list[dict]:
    """Ultimos n eventos (mas recientes primero)."""
    try:
        lines = _file().read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines[-n:]:
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    out.reverse()
    return out


def clear() -> None:
    try:
        _file().unlink()
    except OSError:
        pass
