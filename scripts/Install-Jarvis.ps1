# Install Jarvis into a project-local virtual environment.
$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path $PSScriptRoot -Parent
Set-Location $ProjectRoot
if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed.' }
}
& '.\.venv\Scripts\python.exe' -m pip install -e '.[windows,voice,browser,local]' --extra-index-url 'https://abetlen.github.io/llama-cpp-python/whl/cpu'
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }

