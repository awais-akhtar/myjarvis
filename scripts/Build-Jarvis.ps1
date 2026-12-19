# Build a portable Windows folder. Add -IncludeModels for an offline local model bundle.
param([switch]$IncludeModels)
$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path $PSScriptRoot -Parent
$Python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $Python)) { throw 'Run scripts\Install-Jarvis.ps1 first.' }
Set-Location $ProjectRoot
& $Python -m PyInstaller --version | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Install PyInstaller into .venv before building.' }
$Arguments = @(
    '-m', 'PyInstaller', '--noconfirm', '--clean', '--onedir', '--windowed',
    '--name', 'Jarvis', '--distpath', 'dist', '--workpath', 'build\pyinstaller',
    '--specpath', 'build', '--add-data', ((Join-Path $ProjectRoot 'src\jarvis\app\voice_orb.svg') + ';jarvis\app'),
    '--collect-all', 'resvg_py', '--collect-all', 'vosk',
    '--collect-all', 'faster_whisper', '--collect-all', 'llama_cpp',
    '--collect-all', 'pystray', 'scripts\jarvis_desktop_entry.py'
)
& $Python @Arguments
if ($LASTEXITCODE -ne 0) { throw 'Portable Jarvis build failed.' }
$Bundle = Join-Path $ProjectRoot 'dist\Jarvis'
if ($IncludeModels) {
    $ModelSource = Join-Path $ProjectRoot 'models'
    $RuntimeSource = Join-Path $ProjectRoot '.runtime\llama-cpp'
    if (-not (Test-Path -LiteralPath $ModelSource)) { throw 'Local models are missing.' }
    if (-not (Test-Path -LiteralPath (Join-Path $RuntimeSource 'llama-server.exe'))) {
        throw 'The local Qwen runtime is missing.'
    }
    Copy-Item -LiteralPath $ModelSource -Destination (Join-Path $Bundle 'models') -Recurse -Force
    $RuntimeTarget = Join-Path $Bundle '.runtime\llama-cpp'
    New-Item -ItemType Directory -Path $RuntimeTarget -Force | Out-Null
    Copy-Item -LiteralPath (Join-Path $RuntimeSource 'llama-server.exe') -Destination $RuntimeTarget -Force
}
Write-Output "Portable bundle: $Bundle"
