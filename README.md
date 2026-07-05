# AppCloner

Clonador de aplicaciones para Windows con sesiones independientes. Cada "clon"
abre la misma app con su propio inicio de sesion, aislado de los demas, para que
puedas tener varias cuentas abiertas a la vez (por ejemplo dos WhatsApp, tres
Chrome, dos Discord...).

> English: AppCloner is a Windows app cloner with isolated sessions — run the
> same app several times, each clone signed in to a different account. The UI is
> available in Español, English, 中文, Português, Français and Deutsch (switch it
> from the sidebar).

Interfaz profesional con tema claro (por defecto), oscuro o del sistema, y en
6 idiomas: español, ingles, chino, portugues, frances y aleman (selector en la
barra lateral; por defecto usa el idioma de Windows).

![AppCloner](docs/screenshot.png)

## Funciones

- Crear, editar, duplicar y eliminar clones; crear varios de golpe.
- Anadir clones "desde apps instaladas" (detecta las del menu Inicio).
- Vista en cuadricula o lista; buscar, ordenar (manual/nombre/recientes/mas
  usados), etiquetas y filtro por etiqueta, favoritos fijados arriba, reordenar.
- Abrir, detener un clon, y "Cerrar todo"; indicador de "en ejecucion" (fiable
  incluso tras reiniciar el gestor).
- Accesos directos en escritorio, menu Inicio y arranque de Windows; se
  mantienen solos (se actualizan al renombrar, se borran al eliminar).
- Ficha de detalles por clon (tamano en disco, veces abierto, ultima vez,
  comando de lanzamiento con "copiar"), notas, variables de entorno propias.
- Reiniciar sesion, reubicar la app, exportar/importar la configuracion.
- Atajos: Ctrl+N nuevo, Ctrl+F buscar, F5 refrescar, Ctrl+Q cerrar todos.
- Interfaz en 6 idiomas (es/en/zh/pt/fr/de) con deteccion del idioma de Windows.

## Ejecutable (.exe) — sin requisitos

Compila un unico `AppCloner.exe` que NO necesita Python ni nada instalado:
ejecuta `build.bat` (requiere Python + `pip install -r requirements.txt` +
`pip install pyinstaller`). Queda en `dist\AppCloner.exe`; haz doble clic y
listo. Puedes copiarlo/moverlo a donde quieras; sus datos se crean en una
carpeta `data` junto al .exe. Windows SmartScreen puede pedir confirmacion la
primera vez por ser un ejecutable sin firmar ("Mas informacion" -> "Ejecutar de
todas formas").

## Como usar

1. Ejecuta `dist\AppCloner.exe` (o, desde el codigo, `run.bat` / `python -m appcloner`).
2. Pulsa "Nuevo clon", ponle un nombre y elige la app (.exe) que quieres duplicar.
3. AppCloner detecta la app y elige el mejor metodo de aislamiento.
4. Deja marcada la casilla "Crear acceso directo en el escritorio" (activada por
   defecto) para que el clon aparezca como icono en tu escritorio; asi lo abres
   directamente con doble clic, sin pasar por el gestor.
5. Pulsa "Abrir" en la tarjeta del clon. Inicia sesion con la cuenta que quieras.
6. Crea mas clones de la misma app para mas cuentas. Cada uno recuerda su sesion.

El acceso directo se mantiene solo: si renombras el clon se actualiza, y si lo
eliminas (o desmarcas la casilla) se borra. Tambien puedes crearlo o quitarlo
despues desde el menu (⋯) de la tarjeta, junto con editar, duplicar, abrir su
carpeta de datos, reiniciar la sesion o eliminar el clon.

## Como funciona el aislamiento

No se copia ni se modifica la app original. Cada clon se lanza con su propio
espacio de datos:

- Navegadores (Chrome, Edge, Brave, Vivaldi, Opera) y Firefox: se usa el flag
  oficial de perfil (`--user-data-dir` / `-profile`). Aislamiento fiable.
- Apps de Electron (Discord, Slack, WhatsApp, Signal, Teams clasico, Telegram):
  se usa su flag de carpeta de datos; Discord ademas con `--multi-instance`.
- Otras apps de escritorio: se redirige el entorno (APPDATA / LOCALAPPDATA /
  TEMP) a carpetas propias del clon. Funciona con la mayoria de apps que guardan
  la sesion como archivos.

La ventana "Nuevo clon" te dice, para la app elegida, si el aislamiento es
fiable, tiene matices o es limitado.

## Limitaciones (importante)

Este es un aislamiento por espacio de usuario, sin permisos de administrador. No
es una barrera de seguridad; es comodidad para separar sesiones. Algunas apps no
se pueden clonar solo con este metodo:

- Apps que guardan la sesion en el Registro de Windows (HKCU).
- Apps de la Microsoft Store (UWP): WhatsApp Store, Teams nuevo, Spotify Store.
- Apps de instancia unica global: Steam, Epic Games, Spotify.

Para esas, la via robusta es una cuenta de Windows aparte o un sandbox
(Sandboxie-Plus / Windows Sandbox). AppCloner te avisa cuando una app cae en
estos casos.

Ten en cuenta los terminos de uso de cada app: en algunos juegos o servicios,
usar varias sesiones a la vez puede ir contra sus normas.

## Datos

Todo lo de cada clon (perfil aislado, iconos, config) vive en la carpeta `data/`
junto a la app. El boton "Carpeta de datos" de la barra lateral la abre.

## Requisitos

Para usar `dist\AppCloner.exe`: ninguno (ni Python).

Solo para ejecutar desde el codigo o recompilar: Python 3.10+ con `customtkinter`
y `pillow` (`pip install -r requirements.txt`), y `pyinstaller` para el .exe.
