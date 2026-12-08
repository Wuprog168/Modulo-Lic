@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    py -3 -m venv .venv || goto error
)
".venv\Scripts\python.exe" -c "import sys, fitz, numpy, PIL; assert sys.version_info >= (3, 11)" >nul 2>&1
if errorlevel 1 (
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto error
)
".venv\Scripts\python.exe" seleccionar_respaldo.py %* || goto error
pause
exit /b 0
:error
echo La comprobacion se detuvo. Revisa el mensaje anterior.
pause
exit /b 1
