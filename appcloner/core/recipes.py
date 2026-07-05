"""Recetas de compatibilidad ampliables por la comunidad.

Ademas de las estrategias integradas, el usuario (o un PR en el repo) puede
aportar recetas en `data/recipes.json` o en `assets/recipes/*.json`: reglas
extra que dicen como aislar apps concretas por el nombre de su .exe, sin tener
que recompilar. Tambien alimentan las sugerencias de "apps populares".
"""
from __future__ import annotations

import json
from functools import lru_cache

from . import paths
from .strategies import Strategy

# Apps populares que se ofrecen como sugerencia en el primer uso / plantillas.
POPULAR = [
    {"name": "Google Chrome", "exe": "chrome.exe"},
    {"name": "Microsoft Edge", "exe": "msedge.exe"},
    {"name": "Mozilla Firefox", "exe": "firefox.exe"},
    {"name": "Brave", "exe": "brave.exe"},
    {"name": "WhatsApp", "exe": "WhatsApp.exe"},
    {"name": "Telegram", "exe": "Telegram.exe"},
    {"name": "Discord", "exe": "Discord.exe"},
    {"name": "Slack", "exe": "slack.exe"},
    {"name": "Signal", "exe": "Signal.exe"},
    {"name": "Claude", "exe": "Claude.exe"},
]


def _extra_recipes() -> list[dict]:
    files = []
    user = paths.data_dir() / "recipes.json"
    if user.exists():
        files.append(user)
    try:
        adir = paths.resource("appcloner/assets/recipes")
        import os
        if os.path.isdir(adir):
            for name in os.listdir(adir):
                if name.endswith(".json"):
                    files.append(paths.resource(f"appcloner/assets/recipes/{name}"))
    except OSError:
        pass
    recipes: list[dict] = []
    for f in files:
        try:
            raw = json.loads(open(f, encoding="utf-8").read())
            recipes.extend(raw.get("recipes", []))
        except (OSError, json.JSONDecodeError):
            continue
    return recipes


@lru_cache(maxsize=1)
def user_strategies() -> tuple:
    """Estrategias construidas desde recetas aportadas (se anaden a las integradas)."""
    out = []
    for r in _extra_recipes():
        try:
            out.append(Strategy(
                key="recipe:" + r["key"],
                name=r.get("name", r["key"]),
                matches=tuple(m.lower() for m in r.get("matches", [])),
                extra_args=tuple(r.get("extra_args", [])),
                env_redirect=tuple(r.get("env_redirect", [])),
                reliability=r.get("reliability", "media"),
                note=r.get("note", ""),
                warn=r.get("warn", ""),
            ))
        except (KeyError, TypeError):
            continue
    return tuple(out)
