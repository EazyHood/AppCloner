"""Datos de venta de AppCloner Plus.

Es lo UNICO que hay que tocar al abrir la tienda o al cambiarla de sitio: el
resto del codigo pregunta aqui. Nada de esto es secreto (son identificadores
publicos y enlaces); la clave privada con la que se firman las claves no vive en
el repositorio.

Mientras `CHECKOUT_URL` este vacio, AppCloner Plus no se vende todavia: el boton
de compra lleva a la pagina que lo explica y `release_ready()` devuelve False,
que es lo que mira el flujo de publicacion para negarse a sacar una version que
ofrezca una prueba de 14 dias sin forma de comprar despues.
"""
from __future__ import annotations

import re

# Pagina que explica Plus: que abre, que sigue gratis y como se activa.
INFO_URL = "https://eazyhood.github.io/AppCloner/plus.html"

# Enlace de pago de la tienda. Vacio = todavia no se vende.
CHECKOUT_URL = ""

# Quien valida las claves que entrega la tienda: "polar", "gumroad" o "" (ninguno;
# en ese caso solo valen las claves firmadas, que no necesitan a nadie).
PROVIDER = ""

# Polar: el identificador de la organizacion impide que una clave valida de OTRA
# tienda de Polar abra AppCloner. El del beneficio hace lo mismo entre productos
# de la misma tienda; es opcional.
POLAR_ORGANIZATION_ID = ""
POLAR_BENEFIT_ID = ""

# Gumroad: identificador del producto (lo ensena el bloque «License key» al editarlo).
GUMROAD_PRODUCT_ID = ""

# Donaciones sin licencia, como hasta ahora.
DONATE_URL = "https://ko-fi.com/eazyhood"

_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)


def buy_url() -> str:
    """A donde lleva «Comprar»: la tienda si existe, y si no la pagina de Plus."""
    return CHECKOUT_URL or INFO_URL


def provider_ready() -> bool:
    """True si el proveedor elegido tiene los datos que necesita para validar."""
    if PROVIDER == "polar":
        return bool(_UUID.match(POLAR_ORGANIZATION_ID)) and (
            not POLAR_BENEFIT_ID or bool(_UUID.match(POLAR_BENEFIT_ID)))
    if PROVIDER == "gumroad":
        return bool(GUMROAD_PRODUCT_ID.strip())
    return False


def release_ready() -> tuple[bool, str]:
    """(lista, motivo) para publicar una version que anuncia Plus."""
    if not CHECKOUT_URL.startswith("https://"):
        return False, "plus_config.CHECKOUT_URL esta vacio: no habria donde comprar."
    if PROVIDER not in ("polar", "gumroad"):
        return False, "plus_config.PROVIDER esta vacio: las claves de la tienda no se podrian activar."
    if not provider_ready():
        return False, f"faltan los identificadores del proveedor «{PROVIDER}» en plus_config."
    return True, ""
