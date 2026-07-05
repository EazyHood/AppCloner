"""Config de pytest: datos aislados en una carpeta temporal por sesion."""
import os
import sys
import tempfile
from pathlib import Path

# Datos de prueba en temporal ANTES de importar el paquete (paths cachea la ruta).
_TMP = tempfile.mkdtemp(prefix="appcloner_pytest_")
os.environ["APPCLONER_DATA"] = _TMP
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402


@pytest.fixture()
def notepad() -> str:
    return os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "notepad.exe")
