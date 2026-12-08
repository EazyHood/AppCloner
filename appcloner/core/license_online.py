"""Activar una clave de la tienda, sin servidor propio.

Las tiendas que entregan una clave por compra (Polar, Gumroad) exponen un
endpoint PUBLICO, sin token, pensado justo para esto: que una app de escritorio
pregunte «¿esta clave es de mi tienda?». La app se lo pregunta al activar y
guarda la respuesta. Solo vuelve a llamar al quitar la licencia de un equipo,
para liberar su activacion (Polar): ni al arrancar ni cada X dias.

Que sale del equipo, y cuando (se le dice al usuario en el dialogo):

- Solo al pulsar «Activar» o «Quitar la licencia de este equipo».
- La clave pegada, el identificador publico de la tienda, la version de
  AppCloner (en el User-Agent) y, con Polar, el nombre de este equipo, para que
  el comprador reconozca sus activaciones en su portal.

Que NO se guarda: la respuesta de la tienda trae el correo, el nombre y la
direccion de facturacion del comprador. De todo eso solo se conservan los
identificadores de la clave y de la activacion.

Contrato comprobado el 2-dic-2026 contra la documentacion y el OpenAPI de cada
tienda, y contra el endpoint real de Polar con valores inventados (404
`ResourceNotFound`, 422 con un `organization_id` mal formado):

- Polar  https://polar.sh/docs/features/benefits/validate-license-keys
- Gumroad https://gumroad.com/help/article/76-license-keys
"""
from __future__ import annotations

import http.client
import json
import platform
import urllib.error
import urllib.parse
import urllib.request

from .. import __version__
from . import plus_config as cfg

POLAR_API = "https://api.polar.sh"
_POLAR_ACTIVATE = POLAR_API + "/v1/customer-portal/license-keys/activate"
_POLAR_VALIDATE = POLAR_API + "/v1/customer-portal/license-keys/validate"
_POLAR_DEACTIVATE = POLAR_API + "/v1/customer-portal/license-keys/deactivate"
_GUMROAD_VERIFY = "https://api.gumroad.com/v2/licenses/verify"

# Gumroad no limita activaciones: solo cuenta usos. Pasado este numero la clave
# esta circulando, no instalada en los equipos de una persona.
GUMROAD_MAX_USES = 10


class OnlineError(Exception):
    """La tienda no dio la clave por buena. `code` dice por que.

    - `network`: no se pudo hablar con la tienda (sin red, tiempo agotado).
    - `not_found`: la tienda no conoce esa clave.
    - `refused`: la conoce pero no vale aqui (sin activaciones libres, reembolsada,
      desactivada).
    - `server`: respondio algo que no esta en el contrato.
    - `unavailable`: esta version no tiene tienda configurada.
    """

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def configured() -> bool:
    return cfg.provider_ready()


def _post(url: str, payload: dict, form: bool = False, timeout: int = 15):
    """POST y (codigo HTTP, cuerpo JSON como dict o None). Lanza `network`."""
    if form:
        data = urllib.parse.urlencode(payload).encode("utf-8")
        ctype = "application/x-www-form-urlencoded"
    else:
        data = json.dumps(payload).encode("utf-8")
        ctype = "application/json"
    req = urllib.request.Request(url, data=data, method="POST", headers={
        "Content-Type": ctype, "Accept": "application/json",
        "User-Agent": f"AppCloner/{__version__}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status, raw = resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        # Un 404 o un 403 son respuestas, no fallos de red: traen el motivo.
        status = exc.code
        try:
            raw = exc.read()
        except OSError:
            raw = b""
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as exc:
        # `HTTPException` cubre una respuesta cortada a medias (IncompleteRead) o
        # un servidor que no habla HTTP: tambien son «no se pudo hablar con la tienda».
        raise OnlineError("network", str(exc)) from exc
    try:
        body = json.loads(raw.decode("utf-8")) if raw else None
    except (ValueError, UnicodeDecodeError):
        body = None
    return status, body if isinstance(body, dict) else None


def mask(key: str) -> str:
    """La clave para ENSENAR: solo el final, como hace el portal de la tienda."""
    key = (key or "").strip()
    return ("…" + key[-6:]) if len(key) > 8 else "…"


def _device_label() -> str:
    name = (platform.node() or "PC").strip() or "PC"
    return f"{name} · AppCloner"[:80]


# ------------------------------------------------------------------- Polar ---
def _polar_activate(key: str, post) -> dict:
    org = cfg.POLAR_ORGANIZATION_ID
    status, body = post(_POLAR_ACTIVATE,
                        {"key": key, "organization_id": org, "label": _device_label()})
    if status == 200 and body:
        lk = body.get("license_key") if isinstance(body.get("license_key"), dict) else {}
        activation_id = str(body.get("id") or "")
        if cfg.POLAR_BENEFIT_ID and str(lk.get("benefit_id") or "") != cfg.POLAR_BENEFIT_ID:
            # Clave buena de la tienda, pero de OTRO producto. Se suelta la
            # activacion recien creada para no gastarle un hueco al comprador.
            _polar_deactivate(key, activation_id, post)
            raise OnlineError("not_found", "la clave es de otro producto")
        return {"kind": "polar", "key": key, "activation_id": activation_id,
                "license_key_id": str(lk.get("id") or ""),
                "display": str(lk.get("display_key") or mask(key))}
    if status == 404:
        raise OnlineError("not_found")
    if status == 403:
        # El mismo 403 tiene causas distintas: el beneficio no usa activaciones
        # (y entonces basta con validar), o la clave esta revocada, caducada o ya
        # agoto sus activaciones. Validar NO lo distingue: el servidor de Polar
        # solo mira las activaciones si se le pasa un `activation_id`, asi que una
        # clave agotada valida igual. Lo que lo distingue es `limit_activations`:
        # solo se acepta sin activacion una clave que no tiene limite.
        payload = {"key": key, "organization_id": org}
        if cfg.POLAR_BENEFIT_ID:
            payload["benefit_id"] = cfg.POLAR_BENEFIT_ID
        s2, b2 = post(_POLAR_VALIDATE, payload)
        if s2 == 200 and b2 and b2.get("status") == "granted":
            if b2.get("limit_activations"):
                raise OnlineError("refused", "sin activaciones libres")
            return {"kind": "polar", "key": key, "activation_id": "",
                    "license_key_id": str(b2.get("id") or ""),
                    "display": str(b2.get("display_key") or mask(key))}
        if s2 == 404:
            raise OnlineError("refused")
        raise OnlineError("server", f"validate HTTP {s2}")
    raise OnlineError("server", f"activate HTTP {status}")


def _polar_deactivate(key: str, activation_id: str, post) -> bool:
    if not activation_id:
        return True
    try:
        status, _body = post(_POLAR_DEACTIVATE, {
            "key": key, "organization_id": cfg.POLAR_ORGANIZATION_ID,
            "activation_id": activation_id})
    except OnlineError:
        return False
    # 404: esa activacion ya no existe. El hueco esta libre igual.
    return status in (204, 200, 404)


# ----------------------------------------------------------------- Gumroad ---
def _gumroad_activate(key: str, post) -> dict:
    status, body = post(_GUMROAD_VERIFY, {
        "product_id": cfg.GUMROAD_PRODUCT_ID, "license_key": key,
        "increment_uses_count": "true"}, form=True)
    if status == 404 or (body is not None and body.get("success") is False):
        raise OnlineError("not_found")
    if status != 200 or not body or body.get("success") is not True:
        raise OnlineError("server", f"verify HTTP {status}")
    purchase = body.get("purchase") if isinstance(body.get("purchase"), dict) else {}
    if purchase.get("refunded") or purchase.get("chargebacked") or purchase.get("disputed"):
        raise OnlineError("refused", "compra reembolsada o en disputa")
    try:
        uses = int(body.get("uses") or 0)
    except (TypeError, ValueError):
        uses = 0
    if uses > GUMROAD_MAX_USES:
        raise OnlineError("refused", f"{uses} usos")
    return {"kind": "gumroad", "key": key, "activation_id": "",
            "license_key_id": str(purchase.get("sale_id") or ""), "display": mask(key)}


# ------------------------------------------------------------------ publico ---
def activate(key: str, post=None) -> dict:
    """Valida `key` con la tienda configurada. Devuelve la ficha a guardar.

    `post` existe para las pruebas: recibe (url, payload, form=False) y devuelve
    (codigo, cuerpo). En la app se usa la red de verdad.
    """
    key = (key or "").strip()
    if not key:
        raise OnlineError("not_found")
    if not configured():
        raise OnlineError("unavailable")
    post = post or _post
    if cfg.PROVIDER == "polar":
        return _polar_activate(key, post)
    return _gumroad_activate(key, post)


def deactivate(record: dict, post=None) -> bool:
    """Libera en la tienda la activacion de este equipo.

    True si no queda nada pendiente que la app pueda hacer: con Polar, que la
    activacion quedo libre. Con una clave firmada no hay tienda, y Gumroad no
    tiene forma de devolver un uso (solo el vendedor puede reiniciar la cuenta),
    asi que tampoco hay nada que pedirle; el dialogo explica cada caso.
    """
    if (record or {}).get("kind") != "polar":
        return True
    if cfg.PROVIDER != "polar" or not cfg.provider_ready():
        return False
    return _polar_deactivate(str(record.get("key") or ""),
                             str(record.get("activation_id") or ""), post or _post)
