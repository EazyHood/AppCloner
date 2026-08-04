"""Pruebas del motor de iconos y de la identidad de las apps empaquetadas.

Los tres fallos que cubren estas pruebas se veian todos a la vez en el sintoma
"el clon no tiene ni el icono de la app":

- `PrivateExtractIconsW` se pedia a shell32.dll, que NO la exporta: la extraccion
  nitida lanzaba AttributeError en todas las maquinas y siempre se caia al respaldo
  borroso de 32 px.
- No habia conversion PNG -> ICO, y un .lnk de Windows no dibuja un PNG.
- El icono de las apps de la Microsoft Store no esta en el .exe, sino declarado en
  su AppxManifest.xml, y nadie lo leia.
"""
import sys
import xml.etree.ElementTree as ET

import pytest

from appcloner.core import icons, msix, shortcuts
from appcloner.core.model import Clone

WIN = sys.platform == "win32"
PIL = icons._PIL

pytestmark = pytest.mark.skipif(not (WIN and PIL), reason="requiere Windows y Pillow")

NOTEPAD = r"C:\Windows\System32\notepad.exe"


# ---------------------------------------------------------------- extraccion ---
def test_privateextracticons_esta_en_user32():
    """Si se le pide a shell32 lanza AttributeError y todo el motor cae al respaldo."""
    import ctypes
    ctypes.windll.user32.PrivateExtractIconsW          # existe
    with pytest.raises(AttributeError):
        ctypes.windll.shell32.PrivateExtractIconsW     # aqui NO esta


def test_se_extrae_el_icono_grande_de_un_exe():
    img = icons.icon_image(NOTEPAD, 256)
    assert img is not None
    assert img.size == (256, 256)
    # No puede ser transparente entero: eso significaria que no hay icono.
    assert img.getchannel("A").getextrema()[1] > 0


def test_el_png_cacheado_se_regenera_si_cambia_el_exe(tmp_path):
    exe = tmp_path / "Falsa.exe"
    exe.write_text("v1")
    primero = icons._cache_path(str(exe))
    exe.write_text("v2 mas largo")            # cambia tamano y fecha
    assert icons._cache_path(str(exe)) != primero, "la cache ignoraba las actualizaciones"


def test_un_png_transparente_no_cuenta_como_icono(tmp_path):
    from PIL import Image
    vacio = tmp_path / "vacio.png"
    Image.new("RGBA", (64, 64), (0, 0, 0, 0)).save(vacio)
    assert not icons._looks_like_icon(vacio)
    lleno = tmp_path / "lleno.png"
    Image.new("RGBA", (64, 64), (10, 20, 30, 255)).save(lleno)
    assert icons._looks_like_icon(lleno)


# ----------------------------------------------------------------------- ico ---
def test_el_ico_lleva_todas_las_resoluciones(tmp_path):
    from PIL import Image
    out = tmp_path / "x.ico"
    assert icons.build_ico(icons.icon_image(NOTEPAD, 256), out) is not None
    with Image.open(out) as f:
        assert set(f.ico.sizes()) == set(icons.ICO_SIZES)


def test_pillow_descarta_los_tamanos_mayores_que_el_origen(tmp_path):
    """Por esto hay que extraer a 256 ANTES de construir el .ico."""
    from PIL import Image
    out = tmp_path / "chico.ico"
    Image.new("RGBA", (32, 32), (1, 2, 3, 255)).save(
        out, format="ICO", sizes=list(icons.ICO_SIZES))
    with Image.open(out) as f:
        assert max(s[0] for s in f.ico.sizes()) == 32


def test_el_punto_de_acento_cambia_el_icono(tmp_path):
    a = icons.ico_for(NOTEPAD)
    b = icons.ico_for(NOTEPAD, accent="#d8574e")
    assert a and b and a != b                 # archivos distintos, no se pisan
    from pathlib import Path
    assert Path(a).read_bytes() != Path(b).read_bytes()


# ------------------------------------------------------------ accesos directos
def test_el_lnk_apunta_su_icono_a_la_app_no_al_lanzador():
    """El fallo exacto: IconLocation acababa en pythonw.exe / AppCloner.exe."""
    clone = Clone.new("Bloc de notas", NOTEPAD)
    clone.icon = icons.extract_exe_icon(NOTEPAD)      # un PNG, como en produccion
    lanzador = shortcuts._launcher_command(clone.id)[0]
    icono = shortcuts.icon_location(clone)
    assert icono.lower() != lanzador.lower(), "vuelve a apuntar al lanzador"
    assert icono.lower().endswith((".ico", ".exe"))   # un PNG no lo dibuja Windows


def test_cada_clon_tiene_su_appusermodelid():
    a, b = Clone.new("A", NOTEPAD), Clone.new("B", NOTEPAD)
    assert shortcuts.aumid_for(a) != shortcuts.aumid_for(b)
    assert a.id in shortcuts.aumid_for(a)


# ---------------------------------------------------------------------- msix ---
def _paquete_falso(tmp_path, con_logo=True):
    """Paquete MSIX sintetico. La ruta debe contener 'WindowsApps' y el hash final."""
    root = (tmp_path / "WindowsApps" /
            "MiEmpresa.MiApp_1.2.3.0_x64__abcdefghij123")
    (root / "Assets").mkdir(parents=True)
    (root / "bin").mkdir()
    (root / "bin" / "MiApp.exe").write_text("x")
    ET.ElementTree(ET.fromstring(
        '<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10"'
        ' xmlns:uap="http://schemas.microsoft.com/appx/manifest/uap/windows10">'
        '  <Identity Name="MiEmpresa.MiApp" Version="1.2.3.0" />'
        '  <Applications>'
        '    <Application Id="App" Executable="bin\\MiApp.exe">'
        '      <uap:VisualElements DisplayName="Mi App"'
        '        Square44x44Logo="Assets\\Logo.png" />'
        '    </Application>'
        '  </Applications>'
        '</Package>')).write(root / "AppxManifest.xml", encoding="utf-8")
    if con_logo:
        from PIL import Image
        Image.new("RGBA", (44, 44), (200, 30, 30, 255)).save(root / "Assets" / "Logo.png")
        Image.new("RGBA", (256, 256), (200, 30, 30, 255)).save(
            root / "Assets" / "Logo.targetsize-256_altform-unplated.png")
    return root


def test_se_lee_la_identidad_y_el_aumid_del_manifiesto(tmp_path):
    root = _paquete_falso(tmp_path)
    pkg = msix.describe(str(root / "bin" / "MiApp.exe"))
    assert pkg is not None
    assert pkg.identity == "MiEmpresa.MiApp"
    # El family name lleva el hash del publicador, que solo esta en la carpeta.
    assert pkg.family == "MiEmpresa.MiApp_abcdefghij123"
    assert pkg.aumid == "MiEmpresa.MiApp_abcdefghij123!App"
    assert pkg.display_name == "Mi App"


def test_se_elige_la_variante_de_mayor_resolucion_del_logo(tmp_path):
    root = _paquete_falso(tmp_path)
    mejor = msix.logo_files(str(root / "bin" / "MiApp.exe"))[0]
    assert "targetsize-256_altform-unplated" in mejor.name


def test_el_icono_de_una_app_de_la_store_sale_del_manifiesto(tmp_path):
    root = _paquete_falso(tmp_path)
    exe = str(root / "bin" / "MiApp.exe")
    img = icons.icon_image(exe, 256)
    assert img is not None, "el .exe no tiene icono; hay que leer el manifiesto"
    assert img.size == (256, 256)


def test_un_exe_normal_no_se_confunde_con_un_paquete(tmp_path):
    exe = tmp_path / "Normal.exe"
    exe.write_text("x")
    assert not msix.is_packaged_path(str(exe))
    assert msix.describe(str(exe)) is None
    assert msix.aumid(str(exe)) is None
