"""Herramienta del autor: emitir claves firmadas de AppCloner Plus.

No forma parte de la app ni viaja en el `.exe`. Sirve para lo que la tienda no
cubre: regalar una clave a quien traduce o reporta fallos, vender a alguien que
paga por otra via, o seguir emitiendo si un dia la tienda cierra.

    py tools/plus_keys.py init                       crea la clave de firma (una vez)
    py tools/plus_keys.py pubkey                     ensena la clave PUBLICA
    py tools/plus_keys.py issue --name "Ana Ruiz"    emite una clave y la apunta
    py tools/plus_keys.py check ACP1.xxxx.yyyy       dice si una clave vale
    py tools/plus_keys.py list                       claves emitidas

Donde vive el secreto: en `%USERPROFILE%\\.appcloner-plus\\` (o donde diga
`APPCLONER_PLUS_HOME`), nunca en el repositorio. La semilla privada se guarda
protegida con DPAPI de Windows: el archivo solo se puede abrir con la misma
cuenta de Windows en el mismo equipo, asi que copiado a otro sitio no sirve.

Si esa clave se pierde no se pierde ninguna licencia: las ya emitidas siguen
valiendo, porque la app lleva la clave publica. Se crea una nueva con
`init --new`, se ANADE su clave publica a `PUBLIC_KEYS` (sin quitar la anterior)
y se publica una version.
"""
from __future__ import annotations

import argparse
import csv
import ctypes
import os
import secrets
import sys
from ctypes import wintypes
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from appcloner.core import ed25519  # noqa: E402
from appcloner.core import license as lic  # noqa: E402

KEY_FILE = "signing-key.dpapi"
LEDGER = "emitidas.csv"
_ENTROPY = b"AppCloner Plus signing key v1"


def home() -> Path:
    override = os.environ.get("APPCLONER_PLUS_HOME")
    return Path(override) if override else Path.home() / ".appcloner-plus"


# ------------------------------------------------------------------- DPAPI ---
class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    if sys.platform != "win32":
        raise OSError("La clave de firma se protege con DPAPI: hace falta Windows.")
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    # Los bufferes se quedan en variables de ESTA funcion hasta que termina: la
    # estructura solo guarda el puntero, y un buffer recogido antes de la llamada
    # seria memoria ajena.
    data_buf = ctypes.create_string_buffer(data, len(data))
    ent_buf = ctypes.create_string_buffer(_ENTROPY, len(_ENTROPY))
    char_p = ctypes.POINTER(ctypes.c_char)
    src = _Blob(len(data), ctypes.cast(data_buf, char_p))
    ent = _Blob(len(_ENTROPY), ctypes.cast(ent_buf, char_p))
    out = _Blob()
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    # 0x1 = CRYPTPROTECT_UI_FORBIDDEN: nunca abrir un cuadro de dialogo.
    ok = fn(ctypes.byref(src), None, ctypes.byref(ent), None, None, 0x1, ctypes.byref(out))
    if not ok:
        raise OSError("DPAPI no pudo %s la clave (¿otra cuenta de Windows u otro equipo?)."
                      % ("proteger" if protect else "abrir"))
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)


# ------------------------------------------------------------------- claves ---
def load_seed() -> bytes:
    f = home() / KEY_FILE
    if not f.exists():
        raise FileNotFoundError(f"No hay clave de firma en {f}. Ejecuta 'init'.")
    seed = _dpapi(f.read_bytes(), protect=False)
    if len(seed) != 32:
        raise OSError("El archivo de la clave de firma esta danado.")
    return seed


def init(new: bool = False) -> str:
    """Crea la clave de firma. Devuelve la clave publica en hex."""
    folder = home()
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / KEY_FILE
    if f.exists():
        if not new:
            raise FileExistsError(
                f"Ya hay una clave de firma en {f}. Con 'init --new' se guarda la "
                "anterior con fecha y se crea otra; hay que ANADIR la publica nueva "
                "a PUBLIC_KEYS sin quitar la vieja.")
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        f.rename(folder / f"signing-key-{stamp}.dpapi.old")
    seed = secrets.token_bytes(32)
    tmp = f.with_suffix(".tmp")
    tmp.write_bytes(_dpapi(seed, protect=True))
    tmp.replace(f)
    readme = folder / "LEEME.txt"
    if not readme.exists():
        readme.write_text(
            "Clave de firma de las licencias de AppCloner Plus.\n\n"
            "signing-key.dpapi  semilla privada, protegida con DPAPI: solo se abre con\n"
            "                   esta cuenta de Windows en este equipo. NO se sube a\n"
            "                   ningun sitio ni se copia a carpetas compartidas.\n"
            "emitidas.csv       claves emitidas a mano (fecha, numero, a nombre de quien).\n\n"
            "Se usa con: py tools\\plus_keys.py  (en el repositorio de AppCloner).\n"
            "Si se pierde, las licencias ya emitidas siguen valiendo; ver la cabecera\n"
            "de tools\\plus_keys.py para crear una nueva.\n", encoding="utf-8")
    return ed25519.public_key(seed).hex()


def pubkey() -> str:
    return ed25519.public_key(load_seed()).hex()


def issue(name: str, note: str = "", today: str = "") -> str:
    """Emite una clave a nombre de `name` y la apunta en el registro."""
    name = " ".join((name or "").split())
    if not name:
        raise ValueError("Hace falta --name: a nombre de quien va la clave.")
    seed = load_seed()
    serial = "P-" + secrets.token_hex(4).upper()
    issued = today or date.today().isoformat()
    token = lic.build_token(seed, name, serial, issued)
    # Antes de entregarla se comprueba con la clave publica de ESTA semilla: una
    # clave que el propio emisor no puede leer no debe salir.
    lic.parse_signed(token, public_keys=(ed25519.public_key(seed).hex(),))
    ledger = home() / LEDGER
    fresh = not ledger.exists()
    with ledger.open("a", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        if fresh:
            w.writerow(["fecha", "numero", "nombre", "nota"])
        w.writerow([issued, serial, name, note])
    return token


def issued() -> list[dict]:
    ledger = home() / LEDGER
    if not ledger.exists():
        return []
    with ledger.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def check(token: str) -> str:
    """Texto con el veredicto: contra la app y contra la clave local."""
    token = lic.clean_key(token)
    lines = []
    try:
        got = lic.parse_signed(token)
        lines.append(f"La app la ACEPTA: {got.serial} · {got.holder} · {got.issued}")
    except lic.LicenseError as exc:
        lines.append(f"La app la RECHAZA ({exc.code}).")
    try:
        local = pubkey()
        try:
            lic.parse_signed(token, public_keys=(local,))
            lines.append("Firmada con la clave de firma de este equipo.")
        except lic.LicenseError:
            lines.append("NO esta firmada con la clave de firma de este equipo.")
        if local not in lic.PUBLIC_KEYS:
            lines.append("OJO: la clave publica de este equipo no esta en PUBLIC_KEYS "
                         "(appcloner/core/license.py): la app no aceptara lo que emitas.")
    except (OSError, FileNotFoundError):
        pass
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Claves firmadas de AppCloner Plus.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init", help="crea la clave de firma")
    p.add_argument("--new", action="store_true", help="sustituye una clave existente")
    sub.add_parser("pubkey", help="ensena la clave publica")
    p = sub.add_parser("issue", help="emite una clave")
    p.add_argument("--name", required=True, help="a nombre de quien")
    p.add_argument("--note", default="", help="nota para el registro (pedido, motivo)")
    p = sub.add_parser("check", help="comprueba una clave")
    p.add_argument("token")
    sub.add_parser("list", help="claves emitidas")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "init":
            public = init(new=args.new)
            print("Clave de firma creada en", home())
            print("Clave PUBLICA (va en PUBLIC_KEYS de appcloner/core/license.py):")
            print(public)
        elif args.cmd == "pubkey":
            print(pubkey())
        elif args.cmd == "issue":
            print(issue(args.name, args.note))
        elif args.cmd == "check":
            print(check(args.token))
        elif args.cmd == "list":
            rows = issued()
            for r in rows:
                print(f"{r.get('fecha', '')}  {r.get('numero', '')}  {r.get('nombre', '')}  {r.get('nota', '')}")
            print(f"{len(rows)} claves emitidas.")
    except (OSError, ValueError, FileNotFoundError, FileExistsError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
