"""Comprobacion de actualizaciones desde las releases de GitHub."""
from __future__ import annotations

import json
import urllib.request

from .. import __version__

REPO = "EazyHood/AppCloner"
RELEASES_URL = f"https://github.com/{REPO}/releases/latest"
_API = f"https://api.github.com/repos/{REPO}/releases/latest"


def _parse(v: str) -> tuple:
    v = (v or "").lstrip("vV").split("-")[0]
    parts = []
    for p in v.split("."):
        try:
            parts.append(int(p))
        except ValueError:
            parts.append(0)
    return tuple(parts) or (0,)


def check_latest(timeout: int = 10) -> dict | None:
    """Consulta la ultima release. Devuelve {version, url, newer} o None."""
    try:
        req = urllib.request.Request(_API, headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "AppCloner",
        })
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None
    tag = data.get("tag_name") or data.get("name") or ""
    if not tag:
        return None
    newer = _parse(tag) > _parse(__version__)
    return {"version": tag.lstrip("vV"), "url": data.get("html_url", RELEASES_URL),
            "newer": newer, "current": __version__}
