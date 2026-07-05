# Changelog

## v3.0.0
Gran ampliación con 24 áreas de mejora.

- Aislamiento: modo Sandboxie-Plus, lanzar bajo otra cuenta de Windows (runas),
  y verificador de aislamiento real por clon.
- Interfaz: tercera vista (iconos), grupos con cabeceras, multiselección con
  acciones en lote, y menú contextual del clon muy ampliado.
- Primer uso: asistente de bienvenida que detecta apps y crea clones sugeridos.
- Accesibilidad: escala de la interfaz, alto contraste, reducir animaciones,
  color de acento de Windows.
- Facilidad: menú "Clonar con AppCloner" en el Explorador, papelera con
  restaurar (retención configurable), búsqueda global.
- Automatización: perfiles de arranque (grupos de clones), programar aperturas
  (Programador de tareas), acciones al cerrar, CLI (`--launch`, `--profile`, `--clone`).
- Integración con Windows: icono en la bandeja, notificaciones nativas, monitores.
- Fiabilidad: registro de eventos, copia de respaldo de `clones.json` y recuperación.
- Seguridad: PIN de acceso por clon, cifrado del perfil con EFS, clon invitado (efímero).
- Almacenamiento: tamaño en disco por clon, limpiar caché, aviso de límite.
- Copias de seguridad: exportar/restaurar un clon con su sesión en `.acbackup`.
- Auto-actualización: aviso cuando hay una nueva release en GitHub.
- Distribución: instalador Inno Setup, manifiesto winget, hook de firma de código.
- Monitoreo: RAM y nº de procesos por clon, tiempo de uso total.
- Ventanas: abrir en un monitor concreto, recordar posición/tamaño.
- Red: proxy y user-agent por clon (navegadores).
- Plantillas: crea clones desde una configuración base; guardar clon como plantilla.
- Organización: grupos, archivar, reordenar.
- Calidad: tests con pytest, CI de GitHub Actions, ruff.
- Comunidad: recetas de compatibilidad aportables, plantillas de issues.

## v2.0.0
Rediseño profesional (tema claro/oscuro/sistema), ~25 funciones, arreglo de
"a veces no abren", 6 idiomas y soporte para apps de la Microsoft Store (Claude).

## v1.0.0
Primera versión: clonado por carpeta/flags, UI oscura, empaquetado a .exe.
