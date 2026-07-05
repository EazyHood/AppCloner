# AppCloner

Clonador de aplicaciones para Windows con sesiones independientes. Cada "clon"
abre la misma app con su propio inicio de sesión, aislado de los demás, para que
puedas tener varias cuentas abiertas a la vez (por ejemplo dos WhatsApp, tres
Chrome, dos Discord…).

> English: AppCloner is a Windows app cloner with isolated sessions — run the
> same app several times, each clone signed in to a different account. UI in
> Español, English, 中文, Português, Français and Deutsch.

Interfaz profesional con tema claro (por defecto), oscuro o del sistema, en 6
idiomas, y muchas funciones (ver abajo).

![AppCloner](docs/screenshot.png)

## Instalación

- Portátil: descarga `AppCloner.exe` de la [última release](https://github.com/EazyHood/AppCloner/releases/latest).
  No necesita Python ni instalación; doble clic y listo.
- Instalador: `AppCloner-Setup.exe` de la release (crea accesos directos).
- winget (cuando esté publicado): `winget install EazyHood.AppCloner`.

La primera vez, Windows SmartScreen puede pedir confirmación por ser un binario
sin firmar ("Más información" → "Ejecutar de todas formas").

## Funciones

Básico
- Crear, editar, duplicar, archivar y eliminar clones (con papelera y restaurar).
- Añadir "desde apps instaladas" (incluye apps de la Microsoft Store).
- Crear varios clones de golpe; plantillas para configuraciones repetidas.
- Vistas cuadrícula / lista / iconos; buscar, ordenar, etiquetas, grupos, favoritos.
- Accesos directos en escritorio, menú Inicio y arranque; menú "Clonar con AppCloner"
  en el Explorador.

Aislamiento
- Por carpeta (`--user-data-dir` / perfil) para navegadores y Electron.
- Por redirección de entorno para apps nativas.
- Modo Sandboxie-Plus y "otra cuenta de Windows" para las apps difíciles
  (Steam, Epic, Spotify, apps con sesión en el registro).
- Verificador que te dice si un clon se aisló de verdad.

Potencia
- Proxy y user-agent por clon (navegadores).
- PIN por clon, cifrado del perfil (EFS), clon invitado (efímero).
- Perfiles de arranque (abrir un grupo de clones con un clic), programar aperturas.
- Abrir en un monitor concreto y recordar posición/tamaño.
- Copia de seguridad de un clon (con su sesión) y restauración.
- Estadísticas: RAM, nº de procesos y tiempo de uso por clon.
- Bandeja del sistema, notificaciones nativas, aviso de actualizaciones.
- Exportar/importar toda la configuración.
- 6 idiomas y accesibilidad (escala, alto contraste, reducir animaciones).
- Atajos: Ctrl+N nuevo, Ctrl+F buscar, F5 refrescar, Ctrl+Q cerrar todos,
  Ctrl+, preferencias, Supr eliminar selección.

Ver la [tabla de compatibilidad por app](docs/COMPATIBILITY.md).

## Cómo funciona el aislamiento

No se copia ni se modifica la app original: cada clon se lanza con su propio
espacio de datos. Es comodidad para separar cuentas, no una barrera de seguridad.
Algunas apps (sesión en el registro, Store no-Electron, instancia única global)
necesitan el modo Sandboxie o una cuenta de Windows aparte; AppCloner te avisa.

Ten en cuenta los términos de uso de cada app.

## Desde el código / compilar

`pip install -r requirements.txt` y `python -m appcloner`. Para el .exe:
`pip install pyinstaller` y ejecuta `build.bat` (sale en `dist\AppCloner.exe`).
Tests: `pytest -q`. Lint: `ruff check appcloner tests`.

## Contribuir

Reportes de compatibilidad, recetas de apps y traducciones son bienvenidos: ver
[CONTRIBUTING.md](CONTRIBUTING.md).

## Apoyar

AppCloner es gratis y de código abierto (MIT). Si te resulta útil, puedes
apoyarlo con una estrella en GitHub o una donación (GitHub Sponsors / Ko-fi,
enlaces en la pestaña "Sponsor" del repo). Sin límites artificiales ni funciones
de pago: todo lo de arriba es gratis.

## Licencia

MIT. Ver [LICENSE](LICENSE).
