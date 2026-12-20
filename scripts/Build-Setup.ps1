param([string]$Directory = 'dist\v0.1.1')
$ErrorActionPreference = 'Stop'
$Compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$App = (Get-FileHash (Join-Path $Directory 'Jarvis-App.zip') -Algorithm SHA256).Hash
$Vision = (Get-FileHash (Join-Path $Directory 'Jarvis-Vision.zip') -Algorithm SHA256).Hash
$Manifest = Join-Path $Directory 'Payload.cs'
$Output = Join-Path $Directory 'Jarvis-Setup-0.1.1-x64.exe'
"internal static class Payload { public const string App = ""$App"", Vision = ""$Vision""; }" |
    Set-Content -LiteralPath $Manifest -Encoding ASCII
& $Compiler /nologo /target:winexe /platform:x64 /optimize+ "/out:$Output" /reference:System.IO.Compression.FileSystem.dll /reference:System.IO.Compression.dll /reference:Microsoft.CSharp.dll $Manifest (Join-Path $PSScriptRoot 'WindowsSetup.cs')
if ($LASTEXITCODE) { throw 'Failed to compile setup' }
Get-FileHash -LiteralPath $Output,(Join-Path $Directory 'Jarvis-App.zip'),(Join-Path $Directory 'Jarvis-Vision.zip') |
    ForEach-Object { "$($_.Hash.ToLower())  $(Split-Path -Leaf $_.Path)" } |
    Set-Content -LiteralPath (Join-Path $Directory 'SHA256SUMS.txt') -Encoding ASCII
