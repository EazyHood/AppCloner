"""Runtime hook propio de AppCloner para PyInstaller (va con --runtime-hook).

PyInstaller ejecuta primero los runtime hooks que se le pasan y despues los suyos
(documentacion de PyInstaller, advanced-topics, «The Bootstrap Process in Detail»,
paso 2 de «Running Python code requires several steps»: «first those specified by
the user, then any standard ones»). El suyo de Tk,
`pyi_rth__tkinter`, pone TCL_LIBRARY y TK_LIBRARY dentro de la carpeta temporal
del .exe y pisa lo que trajera la persona. Aqui se apunta lo que habia antes, para
que `appcloner/core/childenv.py` se lo devuelva a los clones en lugar de la ruta
de AppCloner, que desaparece al cerrarlo.

Solo usa `os` y `sys`: corre antes que el resto de la app. Que el atributo exista
prueba ademas que el hook va dentro del .exe; el `--selftest` de la CI lo exige.
"""
import os
import sys

sys._appcloner_original_env = {name: os.environ.get(name) for name in ("TCL_LIBRARY", "TK_LIBRARY")}
