@echo off
rem Local launcher for the standalone Evangelion / MAGI-01 QED Harness UI: double-click to open http://localhost:8501.
cd /d "%~dp0"
set "QED_PYTHON=%~dp0.venv\Scripts\python.exe"
set "PYTHONUTF8=1"
set "ANTHROPIC_API_KEY="
".venv\Scripts\python.exe" ui\eva\server.py %*
if errorlevel 1 pause
