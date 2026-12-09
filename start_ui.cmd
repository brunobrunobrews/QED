@echo off
rem Lanzador de la UI de QED: doble clic para abrirla en el navegador (http://localhost:8501).
cd /d "%~dp0"
set "QED_PYTHON=%~dp0.venv\Scripts\python.exe"
set "PYTHONUTF8=1"
set "ANTHROPIC_API_KEY="
".venv\Scripts\python.exe" -m streamlit run ui\app.py %*
if errorlevel 1 pause
