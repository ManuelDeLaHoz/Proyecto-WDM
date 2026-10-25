$ErrorActionPreference = "Stop"

Write-Host ""
Write-Host "==============================================" -ForegroundColor Cyan
Write-Host " INSTALADOR - PROTOTIPO PON VALPARAISO"
Write-Host "==============================================" -ForegroundColor Cyan
Write-Host ""

# Buscar Python
$pythonCmd = $null

if (Get-Command py -ErrorAction SilentlyContinue) {
    $pythonCmd = "py"
}
elseif (Get-Command python -ErrorAction SilentlyContinue) {
    $pythonCmd = "python"
}

if (-not $pythonCmd) {
    Write-Host "No se encontro Python instalado." -ForegroundColor Yellow
    Write-Host ""
    Write-Host "Intentando instalar Python 3.10 con winget..."

    if (Get-Command winget -ErrorAction SilentlyContinue) {
        winget install -e --id Python.Python.3.10

        Write-Host ""
        Write-Host "Python fue solicitado mediante winget."
        Write-Host "CIERRA esta ventana, abre nuevamente INSTALAR.bat y continua."
        Read-Host "Presiona Enter para cerrar"
        exit 0
    }
    else {
        Write-Host ""
        Write-Host "No se encontro winget." -ForegroundColor Red
        Write-Host "Instala Python 3.10 o 3.11 desde https://www.python.org/downloads/"
        Write-Host "IMPORTANTE: marca 'Add Python to PATH' durante la instalacion."
        Read-Host "Presiona Enter para cerrar"
        exit 1
    }
}

Write-Host "Python encontrado:" -ForegroundColor Green
& $pythonCmd --version

Write-Host ""
Write-Host "[1/3] Creando entorno virtual..."

if (-not (Test-Path ".venv")) {
    & $pythonCmd -m venv .venv
}

Write-Host ""
Write-Host "[2/3] Actualizando pip..."
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip

Write-Host ""
Write-Host "[3/3] Instalando librerias..."
& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt

Write-Host ""
Write-Host "==============================================" -ForegroundColor Green
Write-Host " INSTALACION COMPLETADA"
Write-Host "==============================================" -ForegroundColor Green
Write-Host ""
Write-Host "Ahora ejecuta PROBAR_DEMO.bat"
Write-Host ""

Read-Host "Presiona Enter para cerrar"
