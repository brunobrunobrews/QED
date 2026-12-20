# Local launcher for the QED Harness UI (http://localhost:8501).
$root = $PSScriptRoot
$env:QED_PYTHON = ($root -replace '\\', '/') + "/.venv/Scripts/python.exe"
$env:PYTHONUTF8 = "1"
Remove-Item Env:ANTHROPIC_API_KEY -ErrorAction SilentlyContinue  # use subscription
Push-Location $root
try {
  & "$root\.venv\Scripts\python.exe" ui/server.py @args
} finally { Pop-Location }
