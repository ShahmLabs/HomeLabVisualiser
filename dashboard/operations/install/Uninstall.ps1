<#
.SYNOPSIS
Remove managed desktop installation files.
.DESCRIPTION
Check release hashes and retain locally modified files.
.PARAMETER Portable
Target portable files instead of the user installation. Off by default.
.EXAMPLE
.\Uninstall.ps1 -WhatIf
.NOTES
Name: Uninstall.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Dependencies: PowerShell and installation manifest
Permissions: Installation owner
Inputs: Current installation state and file digests
Outputs: Removal results and retained-file warnings
Logging: Standard output and PowerShell errors
ExitCodes: Success returns normally. Unhandled errors fail the invocation.
SideEffects: Removes managed files
Recovery: Reinstall the saved release and restore verified data
#>
[CmdletBinding(SupportsShouldProcess)]
param([switch]$Portable)
$ErrorActionPreference = 'Stop'
$root = if ($Portable) { Join-Path $PSScriptRoot 'portable' } else { Join-Path $env:LOCALAPPDATA 'HomelabVisualizer' }
$manifest = Join-Path $root 'installation.json'
if (!(Test-Path -LiteralPath $manifest)) { 'No tracked installation.'; return }
$state = Get-Content -LiteralPath $manifest -Raw | ConvertFrom-Json -AsHashtable
$programs = if ($Portable) { $root } else { [Environment]::GetFolderPath('Programs') }
$desktopName = if ($state.releases[$state.active].Contains('HLV.exe')) { 'HLV.exe' } else { 'HomelabVisualizer.exe' }
$linkName = if ($desktopName -eq 'HLV.exe') { 'HLV.lnk' } else { 'Homelab Visualizer.lnk' }
$shortcut = Join-Path $programs $linkName
if ($state.product -ne 'HomelabVisualizer' -or $state.shortcut -ne $shortcut -or $state.active -notmatch '^release-[A-F0-9]{16}$') {
    throw 'Unexpected installation manifest.'
}
$releaseRoot = if ($state.active -in $state.programReleases) { 'C:\Program Files\HomeLab\HomeLabVisualiser\Application' } else { $root }
if (!$PSCmdlet.ShouldProcess($root, 'Remove owned application files and shortcut, keeping data')) { return }
if (!$Portable -and (Get-ScheduledTask -TaskPath '\HomeLab\Applications\HomeLabVisualiser\' -TaskName 'VerifyPhotoPrismRecovery' -ErrorAction SilentlyContinue)) {
    throw 'Remove the PhotoPrism Recovery schedule first. Retained archives will remain on disk.'
}
if (Get-Process -Name HLV,HomelabVisualizer -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq (Join-Path $releaseRoot $state.active $desktopName) }) {
    throw 'Right-click the HLV tray icon and choose Exit dashboard before uninstalling.'
}
if ((Get-Item -LiteralPath $root).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected linked installation root.' }
if (Test-Path -LiteralPath (Join-Path $root 'instance.lock')) {
    $lock = [IO.File]::Open((Join-Path $root 'instance.lock'),'Open','ReadWrite','ReadWrite')
    try { $lock.Lock(0,1) } catch { throw 'Stop the visualizer with Configure.ps1 -Stop before uninstalling.' }
    finally { $lock.Dispose() }
}
$startup = Join-Path ([Environment]::GetFolderPath('Startup')) $linkName
if (!$Portable -and $state.startup -eq $startup -and (Test-Path -LiteralPath $startup)) {
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut($startup)
    $entry = Join-Path $releaseRoot $state.active 'server.py'
    if ($link.Arguments -eq ('-B "' + $entry + '" --background') -and
        $link.TargetPath -eq (Join-Path (Split-Path $state.python) 'pythonw.exe')) {
        Remove-Item -LiteralPath $startup
    } else { Write-Warning 'Modified startup link retained.' }
}
if (Test-Path -LiteralPath $shortcut) {
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut)
    $entry = Join-Path $releaseRoot $state.active 'server.py'
    if ($link.Arguments -eq ('-B "' + $entry + '"') -and $link.TargetPath -in @($state.python,(Join-Path (Split-Path $state.python) 'pythonw.exe'))) {
        Remove-Item -LiteralPath $shortcut
    } else { Write-Warning 'Modified shortcut retained.' }
}
foreach ($release in $state.releases.Keys) {
    if ($release -notmatch '^release-[A-F0-9]{16}$') { throw 'Invalid release path.' }
    if ($release -in $state.programReleases) { Write-Warning "Protected release retained: $release"; continue }
    $target = Join-Path $root $release
    if (!(Test-Path -LiteralPath $target)) { continue }
    if ((Get-Item -LiteralPath $target).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected linked directory.' }
    foreach ($file in $state.releases[$release].Keys) {
        if ($file -notin ('server.py','homelab_mcp.py','mcp-requirements.txt','discovery.py','probe.py','environment.py','control.py','registry.py','compose.py','check_pocketrisu.py','check_pocketrisu.cjs','deployment.py','PyYAML.zip','verification.py','maintenance.py','media.py','seerr.py','connections.py','qbittorrent.py','HLV.exe','HLV.Collector.exe','HomelabVisualizer.exe','OxyPlot.dll','OxyPlot.WindowsForms.dll','OxyPlot-LICENSE.txt','Microsoft.Web.WebView2.Core.dll','Microsoft.Web.WebView2.WinForms.dll','WebView2Loader.dll','WebView2-LICENSE.txt','Backup.ps1','Test-PhotoRecovery.py','Review-WinGetScope.ps1','Review-VhdxDrain.ps1','UpdateWatch.ps1','WindowsBroker.ps1','local_ai.py','network.py','management.py','NetworkInventory.ps1','monitoring.py','settings.py','WindowsInventory.ps1','TaskEvents.ps1','index.html','app.js','topology.mjs','style.css')) { throw 'Unexpected file name.' }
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
