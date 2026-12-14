# Compatibility launcher for the shared QED harness with the EVA theme selected.
$root = $PSScriptRoot
$env:QED_PYTHON = ($root -replace '\\', '/') + "/.venv/Scripts/python.exe"
$env:PYTHONUTF8 = "1"
Remove-Item Env:ANTHROPIC_API_KEY -ErrorAction SilentlyContinue  # use subscription
Push-Location $root
try {
  & "$root\.venv\Scripts\python.exe" ui/eva/server.py @args
} finally { Pop-Location }
