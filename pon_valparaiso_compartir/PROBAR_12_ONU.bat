@echo off
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Ejecuta primero INSTALAR.bat
    pause
    exit /b 1
)

".venv\Scripts\python.exe" main.py --mode demo --radius 1500 --onus 12 --seed 42
pause
