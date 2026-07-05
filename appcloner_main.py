"""Punto de entrada para el ejecutable empaquetado (PyInstaller).

Se usa un script de nivel superior (import absoluto del paquete) en vez de
`python -m appcloner`, porque al congelar con PyInstaller el modulo se ejecuta
como `__main__` y los imports relativos del paquete no funcionarian.
"""
import sys

from appcloner.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
