$ErrorActionPreference = 'Stop'
$target = Join-Path $env:LOCALAPPDATA 'HomelabVisualizer\app'
$python = (Get-Command python.exe).Source
if (!(Test-Path 'C:\Program Files\PowerShell\7\pwsh.exe')) { throw 'PowerShell 7 is required.' }
New-Item -ItemType Directory -Force -Path $target | Out-Null
foreach ($file in 'server.py','discovery.py','monitoring.py','settings.py','WindowsInventory.ps1','TaskEvents.ps1','index.html','app.js','style.css') {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $file) -Destination $target -Force
}
$link = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Programs')) 'Homelab Visualizer.lnk'))
$link.TargetPath = $python
$link.Arguments = '"' + (Join-Path $target 'server.py') + '"'
$link.WorkingDirectory = $target
$link.Save()
'Installed for this user. Open Homelab Visualizer from Start.'
