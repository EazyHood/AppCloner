"""Apps empaquetadas (MSIX/UWP, "de la Microsoft Store"): identidad, icono y AUMID.

Por que hace falta este modulo: una app de la Store NO es un .exe normal.

- Su ejecutable vive en `C:\\Program Files\\WindowsApps\\<paquete>\\...` y esa carpeta
  esta protegida por ACL. Lanzar el .exe crudo desde ahi puede fallar (acceso
  denegado, error 740) y, cuando arranca, lo hace SIN identidad de paquete: la app
  pierde su almacenamiento virtualizado, sus permisos declarados y sus capacidades.
  De ahi el sintoma "el clon abre pero le faltan cosas" o "el clon muere".
  La forma correcta de arrancarla es activarla por su AUMID.
- Su icono NO esta embebido en el .exe: esta declarado en `AppxManifest.xml` como
  un PNG (Square44x44Logo) con decenas de variantes de escala en disco. De ahi el
  sintoma "el clon no tiene ni el icono de la app".

Todo lo de aqui funciona sin permisos de administrador y sin pywin32: el manifiesto
y los PNG de Assets son legibles aunque la carpeta del paquete no sea navegable.

El PackageFamilyName no se puede calcular desde el manifiesto (lleva un hash del
publicador), pero el nombre de la carpeta del paquete ya lo contiene:
`microsoftcorporationii.quickassist_2.0.29.0_x64__8wekyb3d8bbwe`
                                                  ^^^^^^^^^^^^^ hash del publicador
Combinandolo con el `Identity/@Name` del manifiesto (que trae las mayusculas
correctas) sale el family name exacto, y con el `Application/@Id`, el AUMID.
"""
from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

_MANIFEST = "AppxManifest.xml"

# Variantes de icono que Windows genera para cada logo declarado. Se prefiere la
# 'unplated' (sin el cuadro de color de fondo) y el mayor targetsize disponible.
_PREFERRED_VARIANTS = (
    "targetsize-256_altform-unplated",
    "targetsize-256",
    "targetsize-96_altform-unplated",
    "targetsize-96",
    "scale-400",
    "scale-200",
)


@dataclass(frozen=True)
class Package:
    """Identidad de una app empaquetada."""

    root: Path            # carpeta del paquete (contiene AppxManifest.xml)
    identity: str         # Identity/@Name, p. ej. 'MicrosoftCorporationII.QuickAssist'
    family: str           # PackageFamilyName, '<identity>_<hash publicador>'
    app_id: str           # Application/@Id, p. ej. 'App'
    display_name: str     # nombre visible declarado
    executable: str       # ruta relativa del .exe dentro del paquete
    logo: str             # ruta relativa del logo declarado (Square44x44Logo)

    @property
    def aumid(self) -> str:
        """AppUserModelID: la forma correcta de activar la app."""
        return f"{self.family}!{self.app_id}"

    @property
    def exe_path(self) -> Path:
        return self.root / self.executable


def is_packaged_path(target: str | Path | None) -> bool:
    """True si la ruta apunta dentro del almacen de apps empaquetadas."""
    if not target:
        return False
    return "\\windowsapps\\" in f"{target}".replace("/", "\\").lower()


def package_root(target: str | Path | None) -> Path | None:
    """Carpeta del paquete que contiene a `target`, o None si no es empaquetada.

    Sube por los padres hasta encontrar el AppxManifest.xml. No basta con cortar
    en WindowsApps: el .exe puede estar en una subcarpeta del paquete.
    """
    if not is_packaged_path(target):
        return None
    try:
        p = Path(target)
        for cand in (p, *p.parents):
            if (cand / _MANIFEST).is_file():
                return cand
            if cand.name.lower() == "windowsapps":
                return None
    except OSError:
        pass
    return None


def _publisher_hash(folder_name: str) -> str:
    """Hash del publicador que cierra el nombre de la carpeta del paquete."""
    # <nombre>_<version>_<arch>__<hash>  (a veces <nombre>_<version>_<arch>_<res>__<hash>)
    if "__" in folder_name:
        return folder_name.rsplit("__", 1)[1]
    return ""


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _find(elem, name: str):
    """Primer descendiente cuyo nombre local coincide (ignora el namespace).

    Los manifiestos mezclan varios namespaces (uap, uap3, desktop...) y su prefijo
    cambia segun la version del SDK con que se empaqueto, asi que buscar por
    nombre cualificado es fragil.
    """
    for node in elem.iter():
        if _strip_ns(node.tag) == name:
            return node
    return None


def _attr(elem, name: str) -> str:
    """Atributo por nombre local, ignorando el namespace del atributo."""
    if elem is None:
        return ""
    if name in elem.attrib:
        return elem.attrib[name]
    for key, val in elem.attrib.items():
        if _strip_ns(key) == name:
            return val
    return ""


@lru_cache(maxsize=128)
def describe(target: str) -> Package | None:
    """Lee la identidad de la app empaquetada a la que pertenece `target`.

    Devuelve None si no es una app empaquetada o si el manifiesto no se puede leer.
    """
    root = package_root(target)
    if root is None:
        return None
    try:
        tree = ET.parse(root / _MANIFEST)
    except (ET.ParseError, OSError):
        return None
    pkg = tree.getroot()

    identity = _attr(_find(pkg, "Identity"), "Name")
    if not identity:
        return None
    family = f"{identity}_{_publisher_hash(root.name)}"

    # Se elige la <Application> cuyo Executable coincide con el .exe pedido; si no
    # coincide ninguna (p. ej. el clon apunta a un .exe auxiliar), la primera.
    wanted = ""
    try:
        wanted = str(Path(target).relative_to(root)).lower()
    except ValueError:
        pass

    apps = [n for n in pkg.iter() if _strip_ns(n.tag) == "Application"]
    if not apps:
        return None
    chosen = apps[0]
    for app in apps:
        if _attr(app, "Executable").replace("/", "\\").lower() == wanted:
            chosen = app
            break

    visual = _find(chosen, "VisualElements")
    logo = _attr(visual, "Square44x44Logo") or _attr(visual, "Square150x150Logo")
    if not logo:
        logo = _attr(_find(pkg, "Properties"), "Logo") or _attr(_find(pkg, "Logo"), "Logo")

    display = _attr(visual, "DisplayName")
    if display.startswith("ms-resource:"):
        display = ""

    return Package(
        root=root,
        identity=identity,
        family=family,
        app_id=_attr(chosen, "Id") or "App",
        display_name=display,
        executable=_attr(chosen, "Executable").replace("/", "\\"),
        logo=logo.replace("/", "\\"),
    )


def aumid(target: str) -> str | None:
    """AUMID de la app empaquetada, o None si no lo es."""
    pkg = describe(target)
    return pkg.aumid if pkg else None


def logo_files(target: str) -> list[Path]:
    """PNG de icono declarados por el paquete, del mejor al peor.

    Windows deja en disco muchas variantes de un mismo logo
    (`Foo.png`, `Foo.scale-200.png`, `Foo.targetsize-256_altform-unplated.png`...).
    El manifiesto solo nombra la base, asi que hay que resolver las variantes.
    """
    pkg = describe(target)
    if not pkg or not pkg.logo:
        return []
    base = pkg.root / pkg.logo
    folder, stem, suffix = base.parent, base.stem, base.suffix or ".png"
    try:
        if not folder.is_dir():
            return []
        cands = [f for f in folder.iterdir()
                 if f.is_file() and f.suffix.lower() == suffix.lower()
                 and (f.stem == stem or f.stem.startswith(stem + "."))]
    except OSError:
        return []

    def rank(f: Path) -> tuple[int, int]:
        variant = f.stem[len(stem):].lstrip(".")
        try:
            pref = _PREFERRED_VARIANTS.index(variant)
        except ValueError:
            pref = len(_PREFERRED_VARIANTS)
        # A igual preferencia, el archivo mas grande suele ser el de mas resolucion.
        try:
            size = f.stat().st_size
        except OSError:
            size = 0
        return (pref, -size)

    return sorted(cands, key=rank)


def activate(aumid_str: str, args: str = "") -> int | None:
    """Activa una app empaquetada por su AUMID. Devuelve el PID, o None si fallo.

    Usa `IApplicationActivationManager::ActivateApplication` via ctypes+COM. Frente
    a `explorer.exe shell:AppsFolder\\<aumid>` tiene la ventaja decisiva de
    DEVOLVER EL PID: sin el, el gestor no puede saber si el clon sigue abierto,
    ni cerrarlo, ni contar su tiempo de uso.

    ADVERTENCIA IMPORTANTE sobre el aislamiento: la app la arranca un servicio del
    sistema, no este proceso, asi que NO hereda el bloque de entorno del clon. La
    redireccion de APPDATA/LOCALAPPDATA no le llega. Solo aislan los flags de linea
    de comandos (`--user-data-dir` y compania). Quien llama debe advertirlo en vez
    de dar por bueno un aislamiento que no existe.
    """
    if sys.platform != "win32" or not aumid_str:
        return None
    import ctypes
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                    ("Data3", wintypes.WORD), ("Data4", ctypes.c_byte * 8)]

    ole32 = ctypes.windll.ole32
    ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    ole32.CLSIDFromString.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(GUID)]
    ole32.CoCreateInstance.argtypes = [ctypes.POINTER(GUID), ctypes.c_void_p, wintypes.DWORD,
                                       ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]

    clsid, iid = GUID(), GUID()
    if ole32.CLSIDFromString("{45BA127D-10A8-46EA-8AB7-56EA9078943C}", ctypes.byref(clsid)):
        return None
    if ole32.CLSIDFromString("{2E941141-7F97-4756-BA1D-9DECDE894A3D}", ctypes.byref(iid)):
        return None

    COINIT_APARTMENTTHREADED, CLSCTX_LOCAL_SERVER = 0x2, 0x4
    hr_init = ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
    try:
        mgr = ctypes.c_void_p()
        if ole32.CoCreateInstance(ctypes.byref(clsid), None, CLSCTX_LOCAL_SERVER,
                                  ctypes.byref(iid), ctypes.byref(mgr)) or not mgr:
            return None
        try:
            # vtable: [0]QueryInterface [1]AddRef [2]Release [3]ActivateApplication
            vtbl = ctypes.cast(mgr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
            proto = ctypes.WINFUNCTYPE(
                ctypes.c_long, ctypes.c_void_p, wintypes.LPCWSTR, wintypes.LPCWSTR,
                wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))
            activate_fn = proto(vtbl[3])
            pid = wintypes.DWORD()
            AO_NONE = 0
            if activate_fn(mgr, aumid_str, args or None, AO_NONE, ctypes.byref(pid)):
                return None
            return int(pid.value) or None
        finally:
            release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(
                ctypes.cast(mgr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents[2])
            release(mgr)
    except Exception:
        return None
    finally:
        # Solo se deshace la inicializacion si la hizo esta llamada.
        if hr_init in (0, 1):
            ole32.CoUninitialize()


# Nota sobre permisos, comprobada en Windows 11 como usuario normal:
# `C:\Program Files\WindowsApps` NO se puede ENUMERAR sin permisos de
# administrador (PermissionError / WinError 5), pero SI se puede LEER cualquier
# ruta conocida dentro de ella (el AppxManifest.xml y los PNG de Assets). Por eso
# el descubrimiento de apps de la Store sigue haciendose con Get-StartApps /
# Get-AppxPackage en `appscan.py` (que si funcionan sin admin), y este modulo se
# encarga de la identidad y el icono a partir de una ruta ya conocida.
