# Local launcher for the standalone Evangelion / MAGI-01 QED Harness UI (http://localhost:8501).
# Does not touch or overwrite the original UI (.\start_ui.ps1).
$root = $PSScriptRoot
$env:QED_PYTHON = ($root -replace '\\', '/') + "/.venv/Scripts/python.exe"
$env:PYTHONUTF8 = "1"
Remove-Item Env:ANTHROPIC_API_KEY -ErrorAction SilentlyContinue  # use subscription
Push-Location $root
try {
  & "$root\.venv\Scripts\python.exe" ui/eva/server.py @args
} finally { Pop-Location }
