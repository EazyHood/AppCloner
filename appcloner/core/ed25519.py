"""Firmas Ed25519 (RFC 8032) en Python puro: comprobar y firmar.

Por que existe este modulo y no una dependencia: la clave de AppCloner Plus se
comprueba SIN servidor. Va firmada, y la app solo lleva la clave publica, asi que
verificarla es una operacion local que funciona sin red y para siempre. Para eso
hace falta Ed25519, que la biblioteca estandar de Python no trae. Anadir
`cryptography` o `PyNaCl` por una sola verificacion al arrancar engordaria el
`.exe` y romperia la via sin `.exe` (`AppCloner.py` promete instalar dos paquetes,
no tres). Son cien lineas de aritmetica con enteros, y se pueden probar contra los
vectores del propio RFC.

Lo que SI y lo que NO es:

- Es la curva y el esquema del RFC 8032 (Ed25519 «puro», sin contexto ni prehash),
  con la ecuacion de verificacion sin cofactor: `[s]B == R + [h]A`.
- Rechaza una `s` no canonica (`s >= L`) y puntos mal codificados. Sin lo primero
  una firma valida se podria reescribir en otra distinta e igual de valida.
- NO es de tiempo constante. Para verificar da igual: todo lo que entra es
  publico. Para firmar solo se usa en la herramienta del autor, en su equipo,
  nunca detras de un servicio al que alguien pueda medirle los tiempos.

`verify` no lanza nunca con datos mal formados: devuelve False. Lo que se le pasa
viene de una caja de texto donde alguien pega una clave.
"""
from __future__ import annotations

import hashlib

_P = 2**255 - 19                                          # primo del cuerpo
_L = 2**252 + 27742317777372353535851937790883648493      # orden del subgrupo
_D = -121665 * pow(121666, _P - 2, _P) % _P               # constante de la curva
_SQRT_M1 = pow(2, (_P - 1) // 4, _P)                      # raiz cuadrada de -1


def _inv(x: int) -> int:
    return pow(x, _P - 2, _P)


def _x_from_y(y: int, odd: int) -> int | None:
    """La coordenada x del punto con esa `y` y esa paridad, o None si no existe."""
    if y >= _P:
        return None
    x2 = (y * y - 1) * _inv(_D * y * y + 1) % _P
    if x2 == 0:
        return None if odd else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P != 0:
        x = x * _SQRT_M1 % _P
    if (x * x - x2) % _P != 0:
        return None                       # `y` no esta en la curva
    if (x & 1) != odd:
        x = _P - x
    return x


# Los puntos van en coordenadas extendidas (X, Y, Z, T), con x = X/Z, y = Y/Z y
# x*y = T/Z: sumar no necesita ninguna inversion modular, que es lo caro.
_BASE_Y = 4 * _inv(5) % _P
_BASE_X = _x_from_y(_BASE_Y, 0)
_BASE = (_BASE_X, _BASE_Y, 1, _BASE_X * _BASE_Y % _P)
_NEUTRAL = (0, 1, 1, 0)


def _add(p, q):
    a = (p[1] - p[0]) * (q[1] - q[0]) % _P
    b = (p[1] + p[0]) * (q[1] + q[0]) % _P
    c = 2 * p[3] * q[3] * _D % _P
    d = 2 * p[2] * q[2] % _P
    e, f, g, h = b - a, d - c, d + c, b + a
    return (e * f % _P, g * h % _P, f * g % _P, e * h % _P)


def _mul(k: int, point):
    """`k` veces el punto (doblar y sumar)."""
    acc = _NEUTRAL
    while k > 0:
        if k & 1:
            acc = _add(acc, point)
        point = _add(point, point)
        k >>= 1
    return acc


def _same(p, q) -> bool:
    return ((p[0] * q[2] - q[0] * p[2]) % _P == 0
            and (p[1] * q[2] - q[1] * p[2]) % _P == 0)


def _encode(point) -> bytes:
    zinv = _inv(point[2])
    x = point[0] * zinv % _P
    y = point[1] * zinv % _P
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


def _decode(raw: bytes):
    if len(raw) != 32:
        return None
    y = int.from_bytes(raw, "little")
    odd = y >> 255
    y &= (1 << 255) - 1
    x = _x_from_y(y, odd)
    if x is None:
        return None
    return (x, y, 1, x * y % _P)


def _hash_int(*parts: bytes) -> int:
    return int.from_bytes(hashlib.sha512(b"".join(parts)).digest(), "little") % _L


def _expand(seed: bytes) -> tuple[int, bytes]:
    if len(seed) != 32:
        raise ValueError("la semilla de Ed25519 mide 32 bytes")
    h = hashlib.sha512(seed).digest()
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]


def public_key(seed: bytes) -> bytes:
    """Clave publica (32 bytes) que corresponde a una semilla privada de 32 bytes."""
    a, _prefix = _expand(seed)
    return _encode(_mul(a, _BASE))


def sign(seed: bytes, message: bytes) -> bytes:
    """Firma (64 bytes) de `message` con la semilla privada. Determinista."""
    a, prefix = _expand(seed)
    pub = _encode(_mul(a, _BASE))
    r = _hash_int(prefix, message)
    r_enc = _encode(_mul(r, _BASE))
    h = _hash_int(r_enc, pub, message)
    s = (r + h * a) % _L
    return r_enc + s.to_bytes(32, "little")


def verify(public: bytes, message: bytes, signature: bytes) -> bool:
    """True si `signature` es la firma de `message` hecha con la clave de `public`."""
    try:
        if len(public) != 32 or len(signature) != 64:
            return False
        a_point = _decode(bytes(public))
        r_enc = bytes(signature[:32])
        r_point = _decode(r_enc)
        if a_point is None or r_point is None:
            return False
        s = int.from_bytes(signature[32:], "little")
        if s >= _L:                       # firma maleable: se rechaza
            return False
        h = _hash_int(r_enc, bytes(public), bytes(message))
        return _same(_mul(s, _BASE), _add(r_point, _mul(h, a_point)))
    except (TypeError, ValueError):
        return False
