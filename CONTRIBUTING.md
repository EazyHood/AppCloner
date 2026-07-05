# Contribuir a AppCloner

Gracias por tu interés. Formas de ayudar:

## Reportar compatibilidad de apps
¿Probaste una app y clona bien (o mal)? Abre un issue con la plantilla
"Compatibilidad de una app". Con eso mantenemos la [tabla de compatibilidad](docs/COMPATIBILITY.md).

## Aportar una "receta"
Puedes enseñarle a AppCloner cómo aislar una app sin recompilar: añade una receta
JSON en `appcloner/assets/recipes/` (mira `example.json`). Formato:

```json
{ "recipes": [ {
  "key": "miapp", "name": "Mi App",
  "matches": ["miapp"],
  "extra_args": ["--user-data-dir={DIR}"],
  "env_redirect": ["APPDATA", "LOCALAPPDATA"],
  "reliability": "media",
  "note": "Explica el método."
} ] }
```

Los usuarios también pueden poner recetas en `data/recipes.json` (junto a sus datos).

## Código
1. `pip install -r requirements.txt pytest ruff`
2. Ejecuta la app desde fuente: `python -m appcloner`
3. Antes de un PR: `ruff check appcloner tests` y `pytest -q` en verde.
4. Estilo: español en comentarios/UI (con traducciones), líneas ~110, sin dependencias
   pesadas nuevas sin comentarlo antes.

## Traducciones
Las cadenas de la interfaz son claves en español. Cada idioma vive en
`appcloner/assets/i18n/<código>.json`. Para añadir un idioma, crea su JSON con las
mismas claves y regístralo en `appcloner/core/i18n.py` (`LANGS`).

## Compilar el .exe
`build.bat` (requiere `pip install pyinstaller`). Sale en `dist/AppCloner.exe`.
