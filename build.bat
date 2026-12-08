@echo off
rem Compila AppCloner.exe (un solo archivo, sin consola). Requiere Python + PyInstaller.
rem Firma opcional: define APPCLONER_CERT=ruta.pfx y APPCLONER_CERT_PW=clave para firmar.
cd /d "%~dp0"
python -m PyInstaller --noconfirm --clean --onefile --windowed --name AppCloner ^
  --icon "appcloner/assets/appcloner.ico" ^
  --collect-all customtkinter ^
  --collect-all pystray ^
  --add-data "appcloner/assets;appcloner/assets" ^
  --runtime-hook "packaging/pyi_rth_appcloner_env.py" ^
  appcloner_main.py
if not "%APPCLONER_CERT%"=="" (
  echo Firmando el ejecutable...
  signtool sign /f "%APPCLONER_CERT%" /p "%APPCLONER_CERT_PW%" /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 "dist\AppCloner.exe"
)
echo.
echo Ejecutable generado en: "%~dp0dist\AppCloner.exe"
pause
