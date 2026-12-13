$ErrorActionPreference = 'Stop'
$target = Join-Path $env:LOCALAPPDATA 'HomelabVisualizer\app'
foreach ($file in 'server.py','discovery.py','monitoring.py','settings.py','WindowsInventory.ps1','TaskEvents.ps1','index.html','app.js','style.css') {
    $path = Join-Path $target $file
    if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path }
}
$shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) 'Homelab Visualizer.lnk'
if (Test-Path -LiteralPath $shortcut) { Remove-Item -LiteralPath $shortcut }
'Removed application files. Local inventory retained.'
