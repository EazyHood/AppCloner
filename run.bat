@echo off
rem Abre AppCloner (gestor grafico) sin ventana de consola.
cd /d "%~dp0"
where pythonw >nul 2>nul && (start "AppCloner" pythonw -m appcloner) || (start "AppCloner" python -m appcloner)
