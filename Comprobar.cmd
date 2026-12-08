@echo off
setlocal
cd /d "%~dp0"
if not exist "Resultados2.zip" (
    echo Coloca Resultados2.zip junto a Comprobar.cmd.
    goto error
)
if not exist ".venv\Scripts\python.exe" (
    py -3 -m venv .venv || goto error
)
".venv\Scripts\python.exe" -c "import sys, fitz, numpy, PIL; assert sys.version_info >= (3, 11)" >nul 2>&1
if errorlevel 1 (
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto error
)
for /f %%I in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss_fff"') do set "marca=%%I"
if not defined marca goto error
set "salida=Comprobacion_restauracion_%marca%"
".venv\Scripts\python.exe" verificar_restauracion.py "Resultados2.zip" "%salida%" --repeticiones 3 || goto error
explorer "%salida%"
pause
exit /b 0
:error
echo La comprobacion se detuvo. Revisa el mensaje anterior.
pause
exit /b 1
