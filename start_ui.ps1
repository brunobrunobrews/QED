# Local launcher for the QED Harness UI (http://localhost:8501).
# Pass --legacy to launch the previous Streamlit UI instead.
$root = $PSScriptRoot
$env:QED_PYTHON = ($root -replace '\\', '/') + "/.venv/Scripts/python.exe"
$env:PYTHONUTF8 = "1"
Remove-Item Env:ANTHROPIC_API_KEY -ErrorAction SilentlyContinue  # use subscription
Push-Location $root
try {
  if ($args -contains "--legacy") {
    $rest = $args | Where-Object { $_ -ne "--legacy" }
    & "$root\.venv\Scripts\python.exe" -m streamlit run ui/app.py @rest
  } else {
    & "$root\.venv\Scripts\python.exe" ui/server.py @args
  }
} finally { Pop-Location }
