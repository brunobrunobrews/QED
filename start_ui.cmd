@echo off
rem Local launcher for the QED Harness UI: double-click to open http://localhost:8501.
cd /d "%~dp0"
set "QED_PYTHON=%~dp0.venv\Scripts\python.exe"
set "PYTHONUTF8=1"
set "ANTHROPIC_API_KEY="
".venv\Scripts\python.exe" ui\server.py %*
if errorlevel 1 pause
