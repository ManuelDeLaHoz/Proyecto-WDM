@echo off
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Ejecuta primero INSTALAR.bat
    pause
    exit /b 1
)

echo ADVERTENCIA:
echo Esta prueba descarga una zona mucho mayor y depende del servidor Overpass.
echo Conviene ejecutar primero PROBAR_DEMO.bat.
echo.

".venv\Scripts\python.exe" main.py --mode city --onus 30 --seed 42
pause
