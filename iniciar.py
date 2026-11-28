"""Lanzador multiplataforma de Blissens (evita bloqueos de archivos .bat en Windows 11)."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent
VENV_DIR = ROOT / ".venv"
PY = VENV_DIR / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")

if not PY.exists():
    print("Creando entorno virtual e instalando dependencias...")
    subprocess.check_call([sys.executable, "-m", "venv", str(VENV_DIR)])
    subprocess.check_call([str(PY), "-m", "pip", "install", "--upgrade", "pip"])
    subprocess.check_call([str(PY), "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")])

print("Iniciando Blissens en http://localhost:8501 ...")
subprocess.call([str(PY), "-m", "streamlit", "run", str(ROOT / "app.py")])
