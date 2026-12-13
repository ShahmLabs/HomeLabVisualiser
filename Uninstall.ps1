[CmdletBinding(SupportsShouldProcess)]
param([switch]$Portable)
$ErrorActionPreference = 'Stop'
$root = if ($Portable) { Join-Path $PSScriptRoot 'portable' } else { Join-Path $env:LOCALAPPDATA 'HomelabVisualizer' }
$manifest = Join-Path $root 'installation.json'
if (!(Test-Path -LiteralPath $manifest)) { 'No tracked installation.'; return }
$state = Get-Content -LiteralPath $manifest -Raw | ConvertFrom-Json -AsHashtable
$programs = if ($Portable) { $root } else { [Environment]::GetFolderPath('Programs') }
$shortcut = Join-Path $programs 'Homelab Visualizer.lnk'
if ($state.product -ne 'HomelabVisualizer' -or $state.shortcut -ne $shortcut -or $state.active -notmatch '^release-[A-F0-9]{16}$') {
    throw 'Unexpected installation manifest.'
}
if (!$PSCmdlet.ShouldProcess($root, 'Remove owned application files and shortcut, keeping data')) { return }
if (Test-Path -LiteralPath $shortcut) {
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut)
    $entry = Join-Path $root $state.active 'server.py'
    if ($link.Arguments -eq ('-B "' + $entry + '"') -and $link.TargetPath -eq $state.python) {
        Remove-Item -LiteralPath $shortcut
    } else { Write-Warning 'Modified shortcut retained.' }
}
foreach ($release in $state.releases.Keys) {
    if ($release -notmatch '^release-[A-F0-9]{16}$') { throw 'Invalid release path.' }
    $target = Join-Path $root $release
    if (!(Test-Path -LiteralPath $target)) { continue }
    if ((Get-Item -LiteralPath $target).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected linked directory.' }
    foreach ($file in $state.releases[$release].Keys) {
        if ($file -notin ('server.py','discovery.py','environment.py','local_ai.py','network.py','NetworkInventory.ps1','monitoring.py','settings.py','WindowsInventory.ps1','TaskEvents.ps1','index.html','app.js','topology.mjs','style.css')) { throw 'Unexpected file name.' }
        $path = Join-Path $target $file
        if (!(Test-Path -LiteralPath $path)) { continue }
        if ((Get-FileHash -LiteralPath $path).Hash -eq $state.releases[$release][$file]) {
            Remove-Item -LiteralPath $path
        } else { Write-Warning "Modified file retained at $path" }
    }
    if (!(Get-ChildItem -LiteralPath $target -Force)) { [IO.Directory]::Delete($target) }
}
Remove-Item -LiteralPath $manifest
'Removed tracked files. Local inventory retained.'
