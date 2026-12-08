@echo off
setlocal
cd /d "%~dp0"
set "python=.venv\Scripts\python.exe"
if not exist "%python%" (
    py -3.11 -m venv .venv || goto fallo
)
"%python%" -c "import cv2,fitz,numpy,PIL,PySide6.QtWidgets,tkinter" >nul 2>&1
if errorlevel 1 (
    echo Instalando dependencias de Python...
    "%python%" -m pip install opencv-python PyMuPDF numpy Pillow PySide6 || goto fallo
)
"%python%" interfaz.py %*
if errorlevel 1 goto fallo
exit /b 0

:fallo
echo Revisa el mensaje de arriba.
pause
exit /b 1
