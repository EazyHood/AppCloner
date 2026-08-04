"""Copia de seguridad de un clon completo (config + sesion) en un .zip.

Empaqueta la configuracion del clon y toda su carpeta de perfil, para moverlo a
otro PC o guardarlo. Restaurar recrea el clon con un id nuevo y su sesion.
"""
from __future__ import annotations

import json
import os
import zipfile
from dataclasses import asdict
from pathlib import Path

from . import paths
from .model import Clone


def _safe_extract_path(dest: Path, rel: str) -> Path | None:
    """Ruta final segura dentro de `dest`, o None si el miembro escapa (zip-slip).

    Rechaza rutas absolutas, unidades y '..' que saldrian de la carpeta destino.
    """
    dest_res = dest.resolve()
    out = (dest / rel).resolve()
    if out == dest_res or str(out).startswith(str(dest_res) + os.sep):
        return out
    return None


def backup_clone(clone: Clone, zip_path) -> None:
    """Guarda config + carpeta de perfil del clon en `zip_path`."""
    zip_path = Path(zip_path)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("clone.json", json.dumps(asdict(clone), ensure_ascii=False, indent=2))
        root = clone.profile_dir
        if root.exists():
            for f in root.rglob("*"):
                if f.is_file():
                    try:
                        z.write(f, "profile/" + str(f.relative_to(root)).replace("\\", "/"))
                    except OSError:
                        continue


def restore_clone(zip_path, store) -> Clone | None:
    """Restaura un clon desde un .zip al almacen `store`. Devuelve el clon."""
    import uuid
    from datetime import datetime, timezone

    zip_path = Path(zip_path)
    try:
        with zipfile.ZipFile(zip_path) as z:
            data = json.loads(z.read("clone.json").decode("utf-8"))
            kwargs = {k: data[k] for k in Clone.__dataclass_fields__ if k in data}
            clone = Clone(**kwargs)
            clone.id = uuid.uuid4().hex[:12]           # id nuevo para no colisionar
            clone.name = f"{clone.name} (restaurado)"
            clone.created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            clone.shortcut_path = clone.start_menu_path = clone.startup_path = None
            clone.last_pid = None
            dest = paths.profile_path(clone.id)
            for member in z.namelist():
                if member.startswith("profile/") and not member.endswith("/"):
                    rel = member[len("profile/"):]
                    out = _safe_extract_path(dest, rel)
                    if out is None:
                        continue   # miembro malicioso (ruta fuera del perfil): se ignora
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(z.read(member))
    except (OSError, KeyError, zipfile.BadZipFile, json.JSONDecodeError):
        return None
    store.add(clone)
    return clone
