# Build a portable Windows folder. Add -IncludeModels for an offline local model bundle.
param([switch]$IncludeModels, [string]$OutputDirectory = 'dist')
$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path $PSScriptRoot -Parent
$Python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $Python)) { throw 'Run scripts\Install-Jarvis.ps1 first.' }
Set-Location $ProjectRoot
& $Python -m PyInstaller --version | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Install PyInstaller into .venv before building.' }
$Arguments = @(
    '-m', 'PyInstaller', '--noconfirm', '--clean', '--onedir', '--windowed',
    '--name', 'Jarvis', '--distpath', $OutputDirectory, '--workpath', 'build\pyinstaller',
    '--specpath', 'build', '--add-data', ((Join-Path $ProjectRoot 'src\jarvis\app\voice_orb.svg') + ';jarvis\app'),
    '--collect-all', 'resvg_py', '--collect-all', 'vosk',
    '--collect-all', 'faster_whisper', '--collect-all', 'llama_cpp',
    '--collect-all', 'pystray',
    'scripts\jarvis_desktop_entry.py'
)
& $Python @Arguments
if ($LASTEXITCODE -ne 0) { throw 'Portable Jarvis build failed.' }
$Bundle = Join-Path $OutputDirectory 'Jarvis'
Copy-Item -LiteralPath 'OPENAGENT-LICENSE.txt','README.md' -Destination $Bundle
if ($IncludeModels) {
    $ModelSource = Join-Path $ProjectRoot 'models'
    $RuntimeSource = Join-Path $ProjectRoot '.runtime\llama-cpp'
    if (-not (Test-Path -LiteralPath $ModelSource)) { throw 'Local models are missing.' }
    if (-not (Test-Path -LiteralPath (Join-Path $RuntimeSource 'llama-server.exe'))) {
        throw 'The local Qwen runtime is missing.'
    }
    $Models = Join-Path $Bundle 'models'
    New-Item -ItemType Directory -Path $Models -Force | Out-Null
    foreach ($name in 'whisper-small-en','vosk-model-small-en-us-0.15','qwen3-vl-2b') {
        Copy-Item -LiteralPath (Join-Path $ModelSource $name) -Destination $Models -Recurse -Force
    }
    $RuntimeTarget = Join-Path $Bundle '.runtime\llama-cpp'
    New-Item -ItemType Directory -Path $RuntimeTarget -Force | Out-Null
    Copy-Item -LiteralPath (Join-Path $RuntimeSource 'llama-server.exe') -Destination $RuntimeTarget -Force
    Get-ChildItem -LiteralPath $RuntimeSource -File |
        Where-Object { $_.Extension -eq '.dll' -or $_.Name -like 'LICENSE*' } |
        Copy-Item -Destination $RuntimeTarget
}
Write-Output "Portable bundle: $Bundle"
