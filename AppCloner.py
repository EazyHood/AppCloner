#!/usr/bin/env python3
"""AppCloner sin `.exe`: **doble clic en este archivo**.

Para quien no puede bajar el ejecutable — el navegador lo bloquea, el antivirus
lo borra, SmartScreen avisa de un binario sin firmar, o la red de la oficina no
deja descargar `.exe`. Aqui solo hacen falta Python y este archivo dentro de la
carpeta del proyecto.

Que hace, en orden:

1. comprueba que la version de Python sirve;
2. mira si faltan `customtkinter` o `pillow` y, **preguntando primero**, las
   instala con pip (`pystray` es opcional: solo aporta el icono de la bandeja);
3. esconde la consola negra antes de abrir la ventana;
4. arranca AppCloner pasandole los mismos argumentos que reciba.

Todo error acaba en un cuadro de dialogo, nunca en una consola que se cierra de
golpe: al hacer doble clic, un `Traceback` que desaparece en un parpadeo no le
dice nada a nadie.

No instala nada por su cuenta ni toca el sistema: el pip va con `--user`, dentro
de la carpeta del usuario.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

MIN_PY = (3, 10)

# (modulo que se importa, especificacion para pip, obligatorio)
DEPS = [
    ("customtkinter", "customtkinter>=5.2.2,<6", True),
    ("PIL", "pillow>=10.0,<12", True),
    ("pystray", "pystray>=0.19,<0.20", False),
]

ROOT = Path(__file__).resolve().parent
IS_WIN = sys.platform == "win32"

MB_OK, MB_YESNO = 0x0, 0x4
MB_ICONERROR, MB_ICONWARN, MB_ICONINFO = 0x10, 0x30, 0x40
IDYES = 6


# ------------------------------------------------------------------ dialogos --
def _silent() -> bool:
    """True para escribir en la consola en vez de abrir cuadros de dialogo.

    `APPCLONER_NO_DIALOGS=1` existe para las pruebas y para el CI: un
    `MessageBoxW` es modal y bloquearia la tanda esperando un clic que nadie va a
    dar (y, en un PC en uso, aparece encima de lo que este haciendo su dueno).
    """
    return os.environ.get("APPCLONER_NO_DIALOGS", "") not in ("", "0")


def _box(title: str, text: str, flags: int) -> int:
    """Cuadro de dialogo del sistema. Si no hay, cae a la consola."""
    if IS_WIN and not _silent():
        try:
            import ctypes
            return int(ctypes.windll.user32.MessageBoxW(0, text, title, flags))
        except Exception:
            pass
    try:
        print(f"\n{title}\n{'-' * len(title)}\n{text}\n")
    except Exception:
        pass
    return 0


def error(text: str) -> None:
    _box("AppCloner", text, MB_OK | MB_ICONERROR)


def info(text: str) -> None:
    _box("AppCloner", text, MB_OK | MB_ICONINFO)


def confirm(text: str) -> bool:
    if not IS_WIN or _silent():
        try:
            return input(f"{text} [s/N] ").strip().lower() in ("s", "si", "sí", "y", "yes")
        except (EOFError, KeyboardInterrupt, OSError):
            # OSError incluye el caso de pytest, que captura stdin: sin entrada
            # posible la respuesta es «no», nunca instalar por silencio.
            return False
    return _box("AppCloner", text, MB_YESNO | MB_ICONWARN) == IDYES


# ------------------------------------------------------------------ consola --
def hide_console() -> None:
    """Esconde la consola que abre `python.exe` al hacer doble clic.

    Solo se esconde la consola PROPIA: se compara el proceso dueno de la ventana
    con el nuestro. Sin esa comprobacion, lanzar el script desde una terminal
    existente le escondia al usuario la terminal en la que estaba trabajando.
    """
    if not IS_WIN:
        return
    try:
        import ctypes
        from ctypes import wintypes
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if not hwnd:
            return                                   # ya sin consola (pythonw)
        pid = wintypes.DWORD()
        ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value != os.getpid():
            return                                   # la terminal es de otro
        ctypes.windll.user32.ShowWindow(hwnd, 0)      # SW_HIDE
    except Exception:
        pass


# --------------------------------------------------------------- dependencias --
def missing() -> list[tuple[str, str, bool]]:
    out = []
    for mod, spec, required in DEPS:
        try:
            __import__(mod)
        except Exception:
            out.append((mod, spec, required))
    return out


def pip_install(specs: list[str]) -> tuple[bool, str]:
    """Instala con pip en la carpeta del usuario. Devuelve (ok, salida)."""
    base = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check"]
    intentos = [base + ["--user"] + specs, base + specs]
    salida = ""
    for cmd in intentos:
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        except (OSError, subprocess.SubprocessError) as exc:
            salida = str(exc)
            continue
        salida = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
        if r.returncode == 0:
            return True, salida
        # En un entorno virtual `--user` no vale y pip lo dice; se reintenta sin el.
        if "--user" not in cmd:
            break
    return False, salida[-1500:]


def ensure_deps() -> bool:
    falta = missing()
    if not falta:
        return True
    obligatorias = [(m, s) for m, s, req in falta if req]
    opcionales = [(m, s) for m, s, req in falta if not req]
    if not obligatorias and opcionales:
        return True                     # sin bandeja, pero la app funciona

    nombres = ", ".join(m for m, _s in obligatorias)
    if not confirm(
            f"AppCloner necesita instalar {len(obligatorias)} paquete(s) de Python "
            f"para poder abrirse:\n\n    {nombres}\n\n"
            f"Se instalaran con pip en tu carpeta de usuario, sin tocar el resto "
            f"del sistema.\n\n¿Instalarlos ahora?"):
        info("No se instalo nada. AppCloner necesita esos paquetes para abrirse.\n\n"
             "Tambien puedes instalarlos tu con:\n\n"
             "    python -m pip install --user -r requirements.txt")
        return False

    specs = [s for _m, s in obligatorias] + [s for _m, s in opcionales]
    ok, salida = pip_install(specs)
    if not ok:
        # Reintento solo con lo obligatorio: si el que falla es pystray (que
        # necesita compilar en algunos Python), la app puede abrirse igual.
        ok, salida = pip_install([s for _m, s in obligatorias])
    if not ok:
        error("No se pudieron instalar los paquetes.\n\n"
              "Prueba a mano en una consola:\n\n"
              "    python -m pip install --user -r requirements.txt\n\n"
              f"Ultima salida de pip:\n{salida}")
        return False
    # pip escribio en site-packages despues de arrancar este proceso: hay que
    # invalidar la cache de importacion o el import siguiente sigue fallando.
    import importlib
    importlib.invalidate_caches()
    aun = [m for m, _s, req in missing() if req]
    if aun:
        error("Los paquetes se instalaron pero Python todavia no los ve: "
              f"{', '.join(aun)}.\n\nCierra esta ventana y vuelve a abrir "
              "AppCloner.py.")
        return False
    return True


# ---------------------------------------------------------------------- main --
def main() -> int:
    if sys.version_info < MIN_PY:
        error(f"AppCloner necesita Python {MIN_PY[0]}.{MIN_PY[1]} o mas nuevo.\n\n"
              f"Tienes {sys.version.split()[0]} en:\n{sys.executable}\n\n"
              "Descarga Python en python.org y vuelve a intentarlo.")
        return 2

    if not (ROOT / "appcloner" / "__main__.py").is_file():
        error("Este archivo tiene que quedarse DENTRO de la carpeta de AppCloner, "
              "junto a la carpeta «appcloner».\n\n"
              f"Se busco en:\n{ROOT}\n\n"
              "Si bajaste el codigo en un .zip, descomprimelo entero y ejecuta el "
              "AppCloner.py que hay dentro.")
        return 3

    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

    if not ensure_deps():
        return 4

    try:
        from appcloner.__main__ import main as run
    except Exception as exc:                       # noqa: BLE001
        import traceback
        error(f"AppCloner no se pudo cargar:\n\n{exc}\n\n{traceback.format_exc()[-1200:]}")
        return 5

    # Solo se esconde la consola cuando ya se sabe que la app puede cargar: si
    # falla antes, el mensaje tiene que quedar a la vista.
    hide_console()
    try:
        return int(run() or 0)
    except SystemExit as exc:
        return int(exc.code or 0)
    except Exception as exc:                       # noqa: BLE001
        import traceback
        error(f"AppCloner se cerro por un error:\n\n{exc}\n\n"
              f"{traceback.format_exc()[-1200:]}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
