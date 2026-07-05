# Tabla de compatibilidad

Cómo se comportan las apps al clonarlas. ¿Probaste otra? Abre un issue de
"Compatibilidad" y la añadimos.

Leyenda del método:
- Carpeta = aislamiento por `--user-data-dir` / `-profile` / redirección de entorno (fiable, sin admin).
- Sandboxie / Cuenta = necesita el modo Sandboxie o una cuenta de Windows aparte.

| App | Método | Aislamiento | Notas |
|-----|--------|-------------|-------|
| Chrome / Edge / Brave / Vivaldi | Carpeta (`--user-data-dir`) | Fiable | Cada carpeta = sesión totalmente separada |
| Opera / Opera GX | Carpeta (`--user-data-dir`) | Con matices | Apunta a `opera.exe`, no a `launcher.exe` |
| Firefox | Carpeta (`-profile -no-remote`) | Fiable | |
| Telegram | Carpeta (`-workdir`) | Fiable | |
| Discord | Carpeta (`--multi-instance --user-data-dir`) | Fiable | Apunta al `Discord.exe` con versión |
| Signal | Carpeta (`--user-data-dir`) | Fiable | |
| Slack | Carpeta (`--user-data-dir`) | Con matices | La versión de la Store no; usa la instalada |
| WhatsApp | Carpeta / Store | Limitado | Electron sí; la de la Store necesita cuenta aparte |
| Microsoft Teams | Carpeta / MSIX | Limitado | Clásico sí; el nuevo (ms-teams) no |
| Claude Desktop (Store) | Carpeta (`--user-data-dir`) | Fiable | Es Electron; se lanza su .exe real de WindowsApps |
| Spotify | Sandboxie / Cuenta | Limitado | Instancia única global |
| Steam | Sandboxie / Cuenta | Limitado | Bloqueo global; 1 cuenta activa por cliente |
| Epic Games | Sandboxie / Cuenta | Limitado | Instancia única, sin flag de perfil |
| App de Electron genérica | Carpeta (`--user-data-dir`) | Con matices | Puede requerir un flag de multi-instancia propio |
| App nativa genérica | Carpeta (entorno) | Con matices | Falla si usa rutas fijas o el registro (HKCU) |

Para las de "Sandboxie / Cuenta", AppCloner ofrece esos modos en la ventana de
edición del clon (sección Aislamiento).
