@echo off
rem Recompila AppCloner.exe (un solo archivo, sin consola). Requiere Python + PyInstaller.
cd /d "%~dp0"
python -m PyInstaller --noconfirm --clean --onefile --windowed --name AppCloner ^
  --icon "appcloner/assets/appcloner.ico" ^
  --collect-all customtkinter ^
  --add-data "appcloner/assets;appcloner/assets" ^
  appcloner_main.py
echo.
echo Ejecutable generado en: "%~dp0dist\AppCloner.exe"
pause
