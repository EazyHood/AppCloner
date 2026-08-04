"""Escaneo de apps instaladas para "Anadir desde apps instaladas".

Dos fuentes:
- Apps Win32: se leen los accesos directos del menu Inicio y su .exe destino.
- Apps de la Microsoft Store (MSIX/UWP): NO tienen un .lnk con ruta a .exe, asi
  que se enumeran con Get-StartApps (nombre + AUMID) y se resuelve el .exe real
  dentro de la carpeta del paquete leyendo su AppxManifest.xml. Esto es lo que
  hace que Claude (y otras apps de la Store) aparezcan y se puedan clonar: su
  .exe vive en C:\\Program Files\\WindowsApps (protegido, no navegable a mano),
  pero muchas son Electron y se aislan bien con --user-data-dir.
"""
from __future__ import annotations

import subprocess
import sys

from . import strategies, syscmd

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

_SKIP = ("uninstall", "desinstalar", "readme", "leeme", "help", "ayuda",
         "documentation", "manual", "website", "sitio web", "report", "changelog")

_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$ws = New-Object -ComObject WScript.Shell

# --- Apps Win32 (accesos directos del menu Inicio) ---
$dirs = @(
  (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'),
  (Join-Path $env:ProgramData 'Microsoft\Windows\Start Menu\Programs')
)
Get-ChildItem -Path $dirs -Recurse -Filter *.lnk | ForEach-Object {
  try {
    $s = $ws.CreateShortcut($_.FullName)
    $t = $s.TargetPath
    if ($t -and $t.ToLower().EndsWith('.exe') -and (Test-Path -LiteralPath $t)) {
      Write-Output ("EXE|{0}|{1}" -f $_.BaseName, $t)
    }
  } catch {}
}

# --- Apps de la Microsoft Store (MSIX/UWP) ---
$pkgs = @{}
Get-AppxPackage | ForEach-Object { $pkgs[$_.PackageFamilyName] = $_ }
Get-StartApps | Where-Object { $_.AppID -like '*!*' } | ForEach-Object {
  try {
    $name = $_.Name
    $fam = $_.AppID.Split('!')[0]
    $appid = $_.AppID.Split('!')[1]
    $pkg = $pkgs[$fam]
    if ($pkg -and $pkg.InstallLocation -and -not $pkg.IsFramework) {
      $man = Join-Path $pkg.InstallLocation 'AppxManifest.xml'
      if (Test-Path -LiteralPath $man) {
        [xml]$x = Get-Content -LiteralPath $man
        $app = $x.Package.Applications.Application | Where-Object { $_.Id -eq $appid } | Select-Object -First 1
        if ($app -and $app.Executable) {
          $full = Join-Path $pkg.InstallLocation $app.Executable
          if (Test-Path -LiteralPath $full) {
            Write-Output ("STORE|{0}|{1}" -f $name, $full)
          }
        }
      }
    }
  } catch {}
}
"""


def scan_installed_apps(timeout: int = 60) -> list[dict]:
    """Devuelve [{name, target, kind}] de apps Win32 y de la Store."""
    try:
        r = subprocess.run([syscmd.powershell(), "-NoProfile", "-NonInteractive", "-Command", _PS],
                           capture_output=True, text=True, timeout=timeout,
                           creationflags=NO_WINDOW)
    except (subprocess.SubprocessError, OSError):
        return []
    seen: set[str] = set()
    apps: list[dict] = []
    for line in r.stdout.splitlines():
        line = line.strip()
        if line.count("|") < 2:
            continue
        kind, name, target = line.split("|", 2)
        name, target = name.strip(), target.strip()
        if not name or not target:
            continue
        # Apps Squirrel (Discord...): el .lnk apunta a Update.exe; usar el exe real.
        target = strategies.squirrel_real_exe(target) or target
        low = name.lower()
        if any(s in low for s in _SKIP):
            continue
        tl = target.lower()
        if kind == "EXE" and "\\windows\\" in tl and "\\system32\\" in tl:
            continue  # utilidades del sistema
        key = tl
        if key in seen:
            continue
        seen.add(key)
        apps.append({"name": name, "target": target,
                     "kind": "store" if kind == "STORE" else "exe"})
    apps.sort(key=lambda a: a["name"].lower())
    return apps
