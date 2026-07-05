"""Registro de eventos: bitacora consultable de lo que hace AppCloner."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from . import paths

_MAX_LINES = 2000


def _file():
    return paths.data_dir() / "events.log"


def log(event: str, detail: str = "", clone: str = "") -> None:
    """Anade una linea al registro (jsonl). Nunca lanza."""
    try:
        rec = {"t": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "event": event, "detail": detail, "clone": clone}
        f = _file()
        with f.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        _trim()
    except OSError:
        pass


def _trim() -> None:
    f = _file()
    try:
        lines = f.read_text(encoding="utf-8").splitlines()
        if len(lines) > _MAX_LINES:
            f.write_text("\n".join(lines[-_MAX_LINES:]) + "\n", encoding="utf-8")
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
