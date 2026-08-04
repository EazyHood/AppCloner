"""Papelera de clones: borrado reversible con retencion (por defecto 30 dias).

Al eliminar un clon no se borra al instante: su configuracion y su carpeta de
perfil se mueven a `data/trash/<id>/`. Se puede restaurar mientras no se purgue,
y se purga automaticamente lo mas viejo que el limite de dias.
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from . import paths


def _trash_dir() -> Path:
    d = paths.data_dir() / "trash"
    d.mkdir(parents=True, exist_ok=True)
    return d


def send_to_trash(clone_dict: dict) -> bool:
    """Guarda la config del clon y mueve su carpeta de perfil a la papelera.

    Devuelve True si el perfil quedo a salvo en la papelera. Si no se pudo
    mover ni copiar (p. ej. archivos bloqueados por el clon en ejecucion), NO
    se destruye el origen: se deja el perfil donde esta y se devuelve False,
    para que el gestor avise en vez de perder la sesion sin remedio.
    """
    cid = clone_dict.get("id")
    if not cid:
        return False
    dest = _trash_dir() / cid
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True, exist_ok=True)
    meta = {"clone": clone_dict,
            "deleted_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    (dest / "clone.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False),
                                     encoding="utf-8")
    profile = paths.profile_path(cid)
    if not profile.exists():
        return True
    try:
        shutil.move(str(profile), str(dest / "profile"))
        return True
    except (OSError, shutil.Error):
        pass
    # El move fallo (p. ej. carpeta bloqueada): intentar copiar sin borrar el origen.
    try:
        shutil.copytree(profile, dest / "profile", dirs_exist_ok=True)
    except (OSError, shutil.Error):
        return False   # ni mover ni copiar: se preserva el perfil original intacto
    shutil.rmtree(profile, ignore_errors=True)
    return True


def list_trash() -> list[dict]:
    """Lista los clones en la papelera: [{clone, deleted_at}] mas recientes primero."""
    out = []
    for d in _trash_dir().iterdir():
        f = d / "clone.json"
        if f.is_file():
            try:
                meta = json.loads(f.read_text(encoding="utf-8"))
                meta["_dir"] = str(d)
                out.append(meta)
            except (OSError, json.JSONDecodeError):
                continue
    out.sort(key=lambda m: m.get("deleted_at", ""), reverse=True)
    return out


def restore(clone_id: str) -> dict | None:
    """Restaura un clon de la papelera. Devuelve su dict de config o None."""
    d = _trash_dir() / clone_id
    f = d / "clone.json"
    if not f.is_file():
        return None
    try:
        meta = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    prof_backup = d / "profile"
    if prof_backup.exists():
        target = paths.profile_path(clone_id)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        try:
            shutil.move(str(prof_backup), str(target))
        except (OSError, shutil.Error):
            pass
    shutil.rmtree(d, ignore_errors=True)
    return meta.get("clone")


def delete_forever(clone_id: str) -> None:
    shutil.rmtree(_trash_dir() / clone_id, ignore_errors=True)


def purge_old(days: int = 30) -> int:
    """Borra definitivamente lo que lleve mas de `days` dias en la papelera."""
    if days <= 0:
        return 0
    now = datetime.now(timezone.utc)
    purged = 0
    for meta in list_trash():
        try:
            dt = datetime.fromisoformat(meta.get("deleted_at", ""))
        except ValueError:
            continue
        if (now - dt).days >= days:
            shutil.rmtree(meta["_dir"], ignore_errors=True)
            purged += 1
    return purged
