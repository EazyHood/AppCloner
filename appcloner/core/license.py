"""AppCloner Plus: la licencia de apoyo y su prueba de 14 dias.

Que es Plus: un pago unico que sostiene el desarrollo y abre tres funciones
NUEVAS (copias automaticas, atajos globales y organizar ventanas). Nada de lo
que ya era gratis pasa a ser de pago: este modulo solo lo consultan esas tres
funciones, y todo lo demas ni sabe que existe.

Una sola caja para pegar la clave, dos clases de clave:

1. **Clave firmada** — `ACP1.<datos>.<firma>`. Los datos van firmados con
   Ed25519 y la app solo lleva la clave PUBLICA, asi que se comprueba aqui mismo:
   sin servidor, sin red y sin caducar aunque la tienda cierre. Se vuelve a
   comprobar en cada arranque, de modo que editar el archivo a mano no sirve.
2. **Clave de la tienda** — la que entrega la pasarela al pagar. Se comprueba
   contra su endpoint publico (`license_online`) al activarla, y se guarda el
   resultado. Solo se vuelve a hablar con la tienda al quitarla de un equipo,
   para liberar su activacion: ni al arrancar ni cada X dias.

Lo que esto NO es: una proteccion anticopia. El codigo es publico y quien quiera
quitar la comprobacion puede hacerlo. Es la manera de que quien apoya el proyecto
reciba algo a cambio, y de que la app no tenga que preguntarle nada a nadie para
saberlo.

Por que la caducidad no existe: es un pago unico. Una licencia que caduca obliga
a decidir que pasa con el reloj del equipo, con quien lo mueve y con quien paga y
no tiene red; ninguna de esas respuestas mejora un producto de este tamano.
"""
from __future__ import annotations

import base64
import binascii
import json
import re
import time
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone

from . import ed25519, paths
from . import license_online as online

PRODUCT = "AppCloner Plus"
TRIAL_DAYS = 14
TOKEN_PREFIX = "ACP1"

# Las funciones que abre Plus. Lo que no este aqui es gratis.
FEATURES = ("autobackup", "hotkeys", "layouts")

# Claves publicas (hex) contra las que se comprueban las claves firmadas. Es una
# LISTA a proposito: si un dia hay que cambiar la clave de firma, la nueva se
# ANADE y la vieja se queda, o todas las licencias ya emitidas dejarian de valer
# con la siguiente actualizacion. La privada no esta en el repositorio.
PUBLIC_KEYS: tuple[str, ...] = (
    "723409cc493e9473648dc42efaca57eddf90599b287d0995ec4912e197fb2be6",   # 2026-12
)

_KINDS = ("signed", "polar", "gumroad")


class LicenseError(Exception):
    """La clave no se pudo activar. `code` lo explica (la interfaz lo traduce).

    `empty`, `format`, `signature`, `product` para las claves firmadas, los de
    `license_online.OnlineError` para las de la tienda, y `locked` cuando otro
    programa no deja escribir ni borrar el archivo de la licencia.
    """

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class License:
    kind: str                 # signed | polar | gumroad
    key: str                  # la clave tal como se activo
    holder: str = ""          # a nombre de quien (solo en las firmadas)
    serial: str = ""          # numero de la clave (solo en las firmadas)
    issued: str = ""          # fecha de emision (solo en las firmadas)
    display: str = ""         # la clave para ensenar, enmascarada
    activation_id: str = ""   # activacion de este equipo en la tienda (Polar)
    activated: str = ""       # cuando se activo aqui


@dataclass(frozen=True)
class Status:
    """En que punto esta Plus en este equipo."""

    state: str                # licensed | trial | trial_over | free
    license: License | None = None
    trial_days_left: int = 0

    @property
    def active(self) -> bool:
        return self.state in ("licensed", "trial")


# ------------------------------------------------------------ clave firmada ---
def clean_key(text: str) -> str:
    """Lo que la persona pego, sin lo que anade el correo al copiarlo.

    Una clave firmada mide unos 250 caracteres y el cliente de correo la parte en
    varias lineas; tambien llega entre comillas o entre < >. Ninguna clave lleva
    espacios por dentro, asi que se quitan todos.
    """
    out = "".join((text or "").split())
    return out.strip("\"'<>«»`")


def looks_signed(key: str) -> bool:
    return key[:len(TOKEN_PREFIX) + 1].upper() == TOKEN_PREFIX + "."


_B64URL = re.compile(r"[A-Za-z0-9_-]+")


def _b64d(part: str) -> bytes:
    # `urlsafe_b64decode` IGNORA los caracteres que no son del alfabeto: sin este
    # filtro, «ab#cd» y «abcd» serian la misma clave.
    if not _B64URL.fullmatch(part):
        raise ValueError("no es base64url")
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def build_token(seed: bytes, holder: str, serial: str, issued: str = "") -> str:
    """Emite una clave firmada. La usa la herramienta del autor, no la app.

    Esta aqui, junto al lector, para que el formato tenga una sola definicion y
    las pruebas emitan claves con una semilla propia. Sin la semilla privada no
    sirve de nada.
    """
    payload = json.dumps({
        "v": 1, "p": "plus", "id": str(serial), "n": str(holder),
        "d": issued or date.today().isoformat(),
    }, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"{TOKEN_PREFIX}.{_b64e(payload)}.{_b64e(ed25519.sign(seed, payload))}"


def parse_signed(token: str, public_keys=None) -> License:
    """Comprueba una clave firmada y devuelve su licencia, o lanza LicenseError."""
    parts = token.split(".")
    if len(parts) != 3 or parts[0].upper() != TOKEN_PREFIX:
        raise LicenseError("format")
    try:
        payload = _b64d(parts[1])
        signature = _b64d(parts[2])
    except (binascii.Error, ValueError) as exc:
        raise LicenseError("format") from exc
    # Primero la firma y despues el contenido: no se interpreta ni una letra de
    # algo que no venga firmado. La firma cubre los bytes TAL CUAL llegaron; si
    # se volviera a serializar el JSON, dos textos distintos darian por buena la
    # misma firma.
    keys = PUBLIC_KEYS if public_keys is None else public_keys
    good = False
    for hexkey in keys:
        try:
            pub = bytes.fromhex(hexkey)
        except ValueError:
            continue
        if ed25519.verify(pub, payload, signature):
            good = True
            break
    if not good:
        raise LicenseError("signature")
    try:
        data = json.loads(payload.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise LicenseError("format") from exc
    if not isinstance(data, dict) or data.get("v") != 1:
        raise LicenseError("format")
    if data.get("p") != "plus":
        raise LicenseError("product")
    serial = str(data.get("id") or "")[:40]
    return License(kind="signed", key=token, holder=str(data.get("n") or "")[:80],
                   serial=serial, issued=str(data.get("d") or "")[:10],
                   display=serial or online.mask(token))


# ------------------------------------------------------------------ almacen ---
def _file():
    return paths.data_dir() / "license.json"


_cache: tuple | None = None       # (huella del archivo, License | None)


def _stamp():
    try:
        st = _file().stat()
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def _read_record() -> dict | None:
    f = _file()
    for cand in (f, f.with_suffix(f.suffix + ".bak")):
        try:
            if cand.exists():
                rec = json.loads(cand.read_text(encoding="utf-8"))
                if isinstance(rec, dict):
                    return rec
        except (OSError, ValueError):
            continue
    return None


def _from_record(rec: dict | None) -> License | None:
    if not rec or rec.get("kind") not in _KINDS:
        return None
    key = str(rec.get("key") or "")
    if not key:
        return None
    activated = str(rec.get("activated") or "")
    if rec["kind"] == "signed":
        try:
            lic = parse_signed(key)
        except LicenseError:
            return None
        return replace(lic, activated=activated)
    return License(kind=rec["kind"], key=key,
                   display=str(rec.get("display") or online.mask(key)),
                   activation_id=str(rec.get("activation_id") or ""),
                   activated=activated)


def current() -> License | None:
    """La licencia activa en este equipo, o None.

    Una clave firmada se vuelve a comprobar cada vez (cuesta unos milisegundos y
    se recuerda mientras el archivo no cambie). Una de la tienda se da por buena
    con lo guardado al activarla: no se llama a nadie al arrancar.
    """
    global _cache
    stamp = _stamp()
    if _cache is not None and _cache[0] == stamp:
        return _cache[1]
    lic = _from_record(_read_record()) if stamp is not None else None
    _cache = (stamp, lic)
    return lic


def _forget_cache() -> None:
    global _cache
    _cache = None


# En Windows, un archivo que otro tiene abierto no se deja borrar ni sustituir:
# el antivirus que lo revisa justo despues de leerlo, o el gestor leyendolo en
# otro hilo. Dura milisegundos; se reintenta un rato corto.
_RETRY_SECONDS = 2.0


def _retrying(action) -> bool:
    """Hace `action()` reintentando mientras Windows diga que el archivo esta en uso."""
    deadline = time.monotonic() + _RETRY_SECONDS
    while True:
        try:
            action()
            return True
        except FileNotFoundError:
            return True
        except PermissionError:
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.05)


def _save(record: dict) -> None:
    text = json.dumps(record, indent=2, ensure_ascii=False)
    if not _retrying(lambda: paths.write_atomic(_file(), text)):
        raise LicenseError("locked")


def stored_kind() -> str:
    """Tipo de la licencia guardada en este equipo ("signed", "polar", "gumroad") o "".

    Lee la ficha aunque ya no valga: quitarla o sustituirla tiene que avisar a la
    tienda igual, y el dialogo decide con esto si la espera va en otro hilo.
    """
    return str((_read_record() or {}).get("kind") or "")


def activation_goes_online(text: str) -> bool:
    """True si activar `text` hablara con la tienda.

    Una clave de la tienda, siempre. Una firmada, solo cuando sustituye a una de
    Polar: `activate` libera por red la activacion de la anterior.
    """
    key = clean_key(text)
    if not looks_signed(key):
        return True
    previous = _read_record() or {}
    return previous.get("kind") == "polar" and previous.get("key") != key


def activate(text: str, post=None) -> License:
    """Activa la clave pegada por el usuario. Devuelve la licencia o lanza.

    Solo las claves de la tienda tocan la red, y solo aqui.
    """
    key = clean_key(text)
    if not key:
        raise LicenseError("empty")
    previous = _read_record()
    if looks_signed(key):
        parse_signed(key)                     # lanza si no vale
        record = {"kind": "signed", "key": key}
    else:
        if previous and previous.get("key") == key and previous.get("kind") in ("polar", "gumroad"):
            # La misma clave otra vez: ya esta activada aqui. Volver a pedirlo
            # gastaria otra activacion del comprador sin darle nada.
            lic = current()
            if lic is not None:
                return lic
        try:
            record = online.activate(key, post)
        except online.OnlineError as exc:
            raise LicenseError(exc.code, exc.detail) from exc
    record["activated"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    _save(record)
    _forget_cache()
    if previous and previous.get("kind") == "polar" and previous.get("key") != key:
        # Se cambio de clave: la activacion de la anterior ya no se usa aqui.
        try:
            online.deactivate(previous, post)
        except Exception:      # noqa: BLE001 - liberar es de cortesia, no puede romper
            pass
    lic = current()
    if lic is None:            # no deberia: se acaba de escribir
        raise LicenseError("format")
    return lic


def remove(post=None) -> bool:
    """Quita la licencia de este equipo. True si ademas se libero en la tienda.

    Sirve para mudarse de PC: libera la activacion (Polar) para usarla en el
    nuevo. Si no hay red, la licencia se quita igual y el hueco se libera desde
    el portal de la tienda. Lanza `LicenseError("locked")` si otro programa no
    deja borrar el archivo: la licencia sigue puesta, y hay que decirlo.
    """
    record = _read_record()
    freed = True
    if record:
        try:
            freed = online.deactivate(record, post)
        except Exception:      # noqa: BLE001
            freed = False
    f = _file()
    gone = [_retrying(cand.unlink) for cand in (f, f.with_suffix(f.suffix + ".bak"))]
    _forget_cache()
    if not all(gone):
        # Mejor decirlo que dar la licencia por quitada con el archivo ahi.
        raise LicenseError("locked")
    return freed


# ------------------------------------------------------------------- prueba ---
def _today() -> date:
    """Fecha del calendario de la persona, no la de Greenwich.

    Con UTC, en Colombia la prueba vencia a las 19:00 del dia 13 mientras la
    ventana decia «1 dia». Con la fecha local, «1 dia» es hoy, y vence a
    medianoche.
    """
    return date.today()


def trial_days_left(settings, today: date | None = None) -> int | None:
    """Dias de prueba que quedan; 0 si se acabo; None si nunca se empezo."""
    raw = str(settings.get("plus_trial_started") or "")
    if not raw:
        return None
    try:
        started = date.fromisoformat(raw[:10])
    except ValueError:
        return 0                  # un valor roto no regala otra prueba
    used = ((today or _today()) - started).days
    # Un reloj atrasado da dias negativos: cuentan como cero dias usados, no
    # como una prueba mas larga que la que hay.
    return max(0, TRIAL_DAYS - max(0, used))


def start_trial(settings, today: date | None = None) -> bool:
    """Empieza la prueba de Plus. False si ya se habia usado."""
    if str(settings.get("plus_trial_started") or ""):
        return False
    settings.set("plus_trial_started", (today or _today()).isoformat())
    return True


def status(settings, today: date | None = None) -> Status:
    lic = current()
    if lic is not None:
        return Status("licensed", lic)
    left = trial_days_left(settings, today)
    if left is None:
        return Status("free")
    if left > 0:
        return Status("trial", None, left)
    return Status("trial_over")


def active(settings, today: date | None = None) -> bool:
    """True si las funciones de Plus estan abiertas (licencia o prueba en curso)."""
    return status(settings, today).active
