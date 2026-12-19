param(
    [Parameter(Mandatory=$true)][string]$Title,
    [Parameter(Mandatory=$true)][string]$StatePath
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$form = New-Object System.Windows.Forms.Form
$form.Text = $Title
$form.Width = 520
$form.Height = 260
$form.StartPosition = 'CenterScreen'
$search = New-Object System.Windows.Forms.TextBox
$search.AccessibleName = 'Search'
$search.Name = 'Search'
$search.SetBounds(25, 25, 400, 28)
$find = New-Object System.Windows.Forms.Button
$find.Text = 'Find'
$find.AccessibleName = 'Find'
$find.SetBounds(25, 65, 110, 35)
$option = New-Object System.Windows.Forms.CheckBox
$option.Text = 'Enabled'
$option.AccessibleName = 'Enabled'
$option.SetBounds(25, 110, 160, 28)
$result = New-Object System.Windows.Forms.Label
$result.Text = 'Waiting'
$result.SetBounds(25, 150, 400, 30)
$find.Add_Click({
    $result.Text = 'Found: ' + $search.Text
    @{query=$search.Text; enabled=$option.Checked; result=$result.Text} |
        ConvertTo-Json | Set-Content -LiteralPath $StatePath -Encoding UTF8
})
$form.Controls.AddRange(@($search, $find, $option, $result))
try { [void]$form.ShowDialog() } finally { $form.Dispose() }
