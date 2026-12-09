# Lanzador local de la UI de QED para Windows (no forma parte del repo original).
# Abre http://localhost:8501 en tu navegador.
$root = $PSScriptRoot
$env:QED_PYTHON = ($root -replace '\\', '/') + "/.venv/Scripts/python.exe"
$env:PYTHONUTF8 = "1"
Remove-Item Env:ANTHROPIC_API_KEY -ErrorAction SilentlyContinue  # usar la suscripción
Push-Location $root
try { & "$root\.venv\Scripts\python.exe" -m streamlit run ui/app.py @args } finally { Pop-Location }
