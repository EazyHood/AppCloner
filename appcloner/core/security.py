"""Seguridad: PIN de acceso y cifrado del perfil con EFS de Windows.

- PIN: se guarda solo un hash PBKDF2 con sal (nunca el PIN en claro). Sirve de
  puerta para abrir clones marcados como bloqueados. No es cifrado de disco.
- Cifrado real: se usa EFS de Windows (`cipher /e`), que cifra la carpeta con la
  clave de la cuenta del usuario. Nadie con otra cuenta puede leerla. Sin libs.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import subprocess
import sys

from . import paths, syscmd

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
_ITER = 200_000


# ----------------------------------------------------------------------- PIN
def _pin_file():
    return paths.data_dir() / "pin.json"


def set_pin(pin: str) -> None:
    import json
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, _ITER)
    _pin_file().write_text(json.dumps({
        "salt": base64.b64encode(salt).decode(),
        "hash": base64.b64encode(dk).decode(),
    }), encoding="utf-8")


def has_pin() -> bool:
    return _pin_file().exists()


def clear_pin() -> None:
    try:
        _pin_file().unlink()
    except OSError:
        pass


def verify_pin(pin: str) -> bool:
    import json
    try:
        data = json.loads(_pin_file().read_text(encoding="utf-8"))
        salt = base64.b64decode(data["salt"])
        expected = base64.b64decode(data["hash"])
    except (OSError, ValueError, KeyError):
        return False
    dk = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, _ITER)
    return hmac.compare_digest(dk, expected)


# -------------------------------------------------------------- cifrado EFS
def encrypt_folder(folder) -> bool:
    """Cifra una carpeta con EFS (clave de la cuenta de Windows). True si OK."""
    return _cipher(["/e", "/s:" + str(folder)])


def decrypt_folder(folder) -> bool:
    return _cipher(["/d", "/s:" + str(folder)])


def _cipher(args) -> bool:
    if sys.platform != "win32":
        return False
    try:
        r = subprocess.run([syscmd.system32("cipher.exe")] + args, capture_output=True,
                           text=True, timeout=120, creationflags=NO_WINDOW)
        return r.returncode == 0
    except (subprocess.SubprocessError, OSError):
        return False
