"""Diagnostico de arranque: por que un clon se cerro nada mas abrirse.

Hasta ahora un clon que moria al instante no daba ninguna pista: el gestor lanzaba
el proceso, lo apuntaba y seguia. Si la app se cerraba un segundo despues, la
tarjeta se quedaba en "cerrado" sin explicar nada, y el usuario solo veia que "el
clon no funciona".

Aqui se vigila el arranque unos segundos y se traduce el resultado a algo que se
pueda leer y accionar. Lo importante es no confundir tres cosas distintas:

- **VIVO**: el proceso sigue en pie. Todo bien.
- **CESION** (`handoff`): salio con codigo 0 en seguida porque la app ya estaba
  abierta y le paso los argumentos a la instancia viva. Es el comportamiento
  normal de navegadores y Electron; NO es un fallo, pero si significa que el clon
  no consiguio su propia sesion y hay que decirlo.
- **MUERTE**: salio con un codigo de error. Ahi el codigo dice bastante: un
  0xC0000135 es una DLL que falta, un 740 es que la app pide permisos de
  administrador, un 5 es acceso denegado a la carpeta del ejecutable.

Los codigos negativos o enormes son NTSTATUS: Windows los entrega sin signo, asi
que el mismo valor puede llegar como 3221225781 o como -1073741515 segun por donde
pase. Se normalizan antes de buscarlos.
"""
from __future__ import annotations

import time

# NTSTATUS y errores de Win32 que de verdad aparecen al lanzar apps de escritorio.
_MEANINGS: dict[int, str] = {
    0xC0000135: "falta una DLL que la app necesita (STATUS_DLL_NOT_FOUND). "
                "Suele pasar al apuntar a un ejecutable auxiliar en vez de al principal, "
                "o si se lanza desde una carpeta distinta a la suya.",
    0xC0000142: "una DLL fallo al inicializarse (STATUS_DLL_INIT_FAILED). "
                "Habitual cuando la app no encuentra su carpeta de datos o no puede "
                "escribir en ella.",
    0xC0000005: "violacion de acceso: la app se cerro por un fallo interno.",
    0xC000007B: "arquitectura incompatible (mezcla de 32 y 64 bits).",
    0xC0000409: "desbordamiento de pila detectado por la app.",
    0xC000013A: "la app recibio una interrupcion (Ctrl+C) y termino.",
    740: "la app exige permisos de administrador para arrancar.",
    5: "acceso denegado al ejecutable o a su carpeta. Tipico de las apps de la "
       "Microsoft Store, cuyo .exe vive en una carpeta protegida.",
    2: "no se encontro el archivo indicado.",
    3: "no se encontro la ruta indicada.",
    216: "el ejecutable no es compatible con esta version de Windows.",
    1223: "se cancelo la peticion de permisos de administrador.",
}

# Estados posibles del arranque.
ALIVE = "vivo"
HANDOFF = "cesion"
DEAD = "muerto"
UNKNOWN = "desconocido"


def normalize(code: int | None) -> int | None:
    """Pasa un codigo de salida a su forma sin signo de 32 bits."""
    if code is None:
        return None
    return code & 0xFFFFFFFF if code < 0 else code


def explain(code: int | None) -> str:
    """Explicacion legible de un codigo de salida, o cadena vacia si no se conoce."""
    code = normalize(code)
    if code is None:
        return ""
    if code in _MEANINGS:
        return _MEANINGS[code]
    if code > 0xC0000000:
        return f"la app termino con un error interno de Windows (0x{code:08X})."
    return ""


def watch(proc, exe: str | None = None, seconds: float = 4.0) -> tuple[str, int | None]:
    """Vigila el arranque de un proceso recien lanzado.

    Devuelve (estado, codigo). Sondea con pausas cortas para responder rapido
    cuando la app muere en el primer segundo, que es el caso interesante, sin
    bloquear la interfaz mas de `seconds`.
    """
    if proc is None:
        return UNKNOWN, None
    waited = 0.0
    step = 0.15
    while waited < seconds:
        code = proc.poll()
        if code is not None:
            return _classify(code, exe, proc.pid), code
        time.sleep(step)
        waited += step
        step = min(step * 1.4, 0.5)     # sondeo fino al principio, mas laxo despues
    return ALIVE, None


def _classify(code: int, exe: str | None, pid: int | None) -> str:
    """Muerte real o cesion a una instancia que ya estaba abierta."""
    if normalize(code) == 0:
        from . import winproc
        if winproc.pids_for_image(exe, exclude=pid):
            return HANDOFF
        # Salir con 0 sin dejar nada corriendo tambien es un arranque fallido:
        # la app decidio no abrirse (bloqueo de instancia unica, argumento
        # rechazado). Se marca como muerte para que la UI lo cuente.
        return DEAD
    return DEAD


def message(state: str, code: int | None, name: str, strategy_hint: str = "") -> str:
    """Texto para el usuario segun el resultado del arranque."""
    from .i18n import tr
    if state == ALIVE:
        return ""
    if state == HANDOFF:
        return tr("«{name}» le paso el control a una ventana que ya estaba abierta y "
                  "se cerro. La app permite una sola instancia por sesion de Windows, "
                  "asi que este clon NO abrio su propia cuenta.\n\n"
                  "Para tener dos cuentas a la vez, cambia el modo de aislamiento del "
                  "clon a Sandboxie o a otra cuenta de Windows.").format(name=name)

    detail = explain(code)
    base = tr("«{name}» se cerro nada mas abrirse (codigo {code}).").format(
        name=name, code=normalize(code))
    parts = [base]
    if detail:
        parts.append(tr("Motivo probable: {detail}").format(detail=detail))
    if strategy_hint:
        parts.append(strategy_hint)
    parts.append(tr("Abre «Diagnostico» en la ficha del clon para ver el comando "
                    "exacto y probar arreglos."))
    return "\n\n".join(parts)
