# Install or remove a per-user startup shortcut. This does not start Jarvis now.
param([switch]$Enable, [switch]$Disable)
$ErrorActionPreference = 'Stop'
if ($Enable -eq $Disable) { throw 'Specify exactly one of -Enable or -Disable.' }
$ProjectRoot = Split-Path $PSScriptRoot -Parent
$Python = Join-Path $ProjectRoot '.venv\Scripts\pythonw.exe'
$Startup = [Environment]::GetFolderPath('Startup')
$ShortcutPath = Join-Path $Startup 'Jarvis.lnk'
if ($Disable) {
    Remove-Item -LiteralPath $ShortcutPath -ErrorAction SilentlyContinue
    Write-Output 'Jarvis autostart removed.'
    return
}
if (-not (Test-Path -LiteralPath $Python)) { throw 'Run scripts\Install-Jarvis.ps1 first.' }
$Shell = New-Object -ComObject WScript.Shell
$Shortcut = $Shell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $Python
$Shortcut.Arguments = '-m jarvis.app.desktop_app'
$Shortcut.WorkingDirectory = $ProjectRoot
$Shortcut.Description = 'Jarvis side orb'
$Shortcut.Save()
Write-Output 'Jarvis will start at the next sign-in.'
