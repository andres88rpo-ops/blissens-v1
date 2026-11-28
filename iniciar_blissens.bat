@echo off
title Blissens Odontologia - Iniciando aplicacion
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Creando entorno virtual e instalando dependencias...
    python -m venv .venv
    if errorlevel 1 (
        echo Error: Asegurate de tener Python instalado y agregado al PATH.
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\pip.exe" install -r requirements.txt
)

echo Iniciando Blissens en http://localhost:8501 ...
".venv\Scripts\streamlit.exe" run app.py
pause
