# Launch the desktop interface from the project environment.
$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path $PSScriptRoot -Parent
Set-Location $ProjectRoot
$Python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $Python)) {
    throw 'Run scripts\Install-Jarvis.ps1 first.'
}
& $Python -m jarvis.app.desktop_app
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

