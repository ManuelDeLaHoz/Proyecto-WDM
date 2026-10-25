@echo off
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo.
    echo ERROR: El proyecto aun no esta instalado.
    echo Ejecuta primero INSTALAR.bat
    echo.
    pause
    exit /b 1
)

echo.
echo ==============================================
echo  PRUEBA DEMO - PON VALPARAISO
echo ==============================================
echo.
echo Esta prueba usa:
echo - OpenStreetMap
echo - OLT de prueba en la UTFSM
echo - Radio de 1500 m
echo - 5 ONU sinteticas
echo.
echo La primera descarga requiere Internet.
echo.

".venv\Scripts\python.exe" main.py --mode demo --radius 1500 --onus 5 --seed 42

echo.
echo Si termino correctamente, revisa la carpeta outputs.
echo.
pause
