param(
    [Parameter(Mandatory=$true)][string]$Title,
    [Parameter(Mandatory=$true)][string]$StatePath
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$form = New-Object System.Windows.Forms.Form
$form.Text = $Title
$form.Width = 470
$form.Height = 300
$form.StartPosition = 'CenterScreen'

$panel = New-Object System.Windows.Forms.Panel
$panel.SetBounds(55, 55, 340, 145)
$panel.BackColor = [System.Drawing.Color]::FromArgb(30, 72, 140)
$panel.AccessibleName = ''
$panel.add_Paint({
    param($sender, $eventArgs)
    $font = New-Object System.Drawing.Font('Segoe UI', 25, [System.Drawing.FontStyle]::Bold)
    $brush = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::White)
    try {
        $eventArgs.Graphics.DrawString('Launch', $font, $brush, 94, 47)
    } finally {
        $brush.Dispose()
        $font.Dispose()
    }
})
$panel.add_Click({
    'activated' | Set-Content -LiteralPath $StatePath -Encoding UTF8
})
$form.Controls.Add($panel)
try { [void]$form.ShowDialog() } finally { $form.Dispose() }
