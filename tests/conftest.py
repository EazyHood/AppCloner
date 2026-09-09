"""Config de pytest: datos aislados en una carpeta temporal por sesion."""
import os
import sys
import tempfile
from pathlib import Path

# Datos de prueba en temporal ANTES de importar el paquete (paths cachea la ruta).
_TMP = tempfile.mkdtemp(prefix="appcloner_pytest_")
os.environ["APPCLONER_DATA"] = _TMP

# Nada de cuadros de dialogo del sistema durante las pruebas. `MessageBoxW` es
# MODAL: bloquea la tanda esperando un clic que nadie va a dar y, en un PC en uso,
# aparece encima de lo que su dueno este haciendo. Paso de verdad el 2026-09-09,
# probando el lanzador: una prueba en proceso llamo al dialogo real y dejo un
# cuadro colgado en pantalla. Se pone aqui, para TODA la suite, y no solo en el
# fichero que lo necesitaba.
os.environ["APPCLONER_NO_DIALOGS"] = "1"

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402


@pytest.fixture()
def notepad() -> str:
    return os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "notepad.exe")
