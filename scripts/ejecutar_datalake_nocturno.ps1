$raiz = Split-Path -Parent $PSScriptRoot
Set-Location $raiz

$python = Join-Path $raiz ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "No se encontró $python"
}

$carpetaLogs = Join-Path $raiz "logs"
New-Item -ItemType Directory -Force -Path $carpetaLogs | Out-Null

$log = Join-Path $carpetaLogs ("nocturno_" + (Get-Date -Format "yyyyMMdd") + ".log")

& $python (Join-Path $raiz "main.py") --modo-nocturno *>> $log
exit $LASTEXITCODE
