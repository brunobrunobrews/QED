# Lanzador local de QED para Windows (no forma parte del repo original).
# Usa Git Bash (no el bash de WSL) y el Python del .venv del proyecto.
# Uso:  .\run_qed.ps1                      -> bash run.sh (problem/problem.tex)
#       .\run_qed.ps1 run_verifier.sh a b  -> otro script con argumentos
param([Parameter(ValueFromRemainingArguments = $true)] [string[]] $Rest)

$root = $PSScriptRoot
$gitBash = "C:\Program Files\Git\bin\bash.exe"
$env:QED_PYTHON = ($root -replace '\\', '/') + "/.venv/Scripts/python.exe"
$env:PYTHONUTF8 = "1"

if (-not $Rest -or $Rest.Count -eq 0) { $Rest = @("run.sh") }
$script = $Rest[0]
$args2 = @()
if ($Rest.Count -gt 1) { $args2 = $Rest[1..($Rest.Count - 1)] }

Push-Location $root
try { & $gitBash "./$script" @args2 } finally { Pop-Location }
