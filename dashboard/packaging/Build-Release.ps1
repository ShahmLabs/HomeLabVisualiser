<#
.SYNOPSIS
Create a desktop release ZIP.
.DESCRIPTION
Check broker and watcher hashes, build the desktop and package files with a checksum manifest.
.PARAMETER NamedCollector
Build HLV.Collector.exe for the protected Python 3.13 installation with LLVM.
.PARAMETER OutputPath
New ZIP path. Defaults to HLV-0.382.8.zip beside the script.
.EXAMPLE
.\Build-Release.ps1 -OutputPath .\Release.zip
.NOTES
Name: Build-Release.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Dependencies: Build-Desktop.ps1 and Get-FileHash
Permissions: Write access to source and destination
Inputs: Release inputs listed in this script
Outputs: ZIP and SHA-256 digest
Logging: Standard output and PowerShell errors
ExitCodes: Success returns normally. Unhandled errors fail the invocation.
SideEffects: Rebuilds desktop and creates a release archive
Recovery: Fix invalid inputs and build to a new file
#>
[CmdletBinding()]
param([string]$OutputPath = (Join-Path $PSScriptRoot 'HLV-0.382.8.zip'), [switch]$NamedCollector)
$ErrorActionPreference = 'Stop'
$files = @(
    'Dashboard.cs','DesktopCharts.cs','DesktopSettings.cs','DesktopBrief.cs','DesktopMap.cs','DesktopGraph.cs','DesktopProfiles.cs','DesktopViews.cs','DesktopDetails.cs','DesktopOperations.cs','DesktopBulk.cs','DesktopGuide.cs','Build-Desktop.ps1','Homelab.ico','HLV.exe','OxyPlot.dll','OxyPlot.WindowsForms.dll','OxyPlot-LICENSE.txt',
    'Backup.ps1','Review-WinGetScope.ps1','Review-VhdxDrain.ps1','Review-CleanupSchedule.ps1','Review-WudResume.ps1','Review-DockerNetwork.ps1','Review-NotesNetwork.ps1','Review-AwacMemory.py','Review-DockerCache.ps1','Configure.ps1','Install.ps1','Update.ps1','Uninstall.ps1','Export-Diagnostics.ps1',
    'WindowsInventory.ps1','CpuSensors.ps1','DriveWear.ps1','UpdateWatch.ps1','WindowsBroker.ps1','NetworkInventory.ps1','TaskEvents.ps1','Test-Acceptance.ps1','Test-Rollback.py','Test-PhotoRecovery.py','Review-PhotoSchedule.ps1','Test-Mcp.py','Register-Mcp.ps1','Build-Release.ps1',
    'control.py','registry.py','compose.py','check_pocketrisu.py','check_pocketrisu.cjs','deployment.py','PyYAML.zip','verification.py','maintenance.py','media.py','seerr.py','connections.py','qbittorrent.py','test_control.py',
    'topology.mjs','server.py','homelab_mcp.py','mcp-requirements.txt','discovery.py','probe.py','environment.py',
    'local_ai.py','monitoring.py','network.py','management.py','settings.py','test_inventory.py','test_local_ai.py',
    'test_network.py','test_interactsh_dns_layout.py','test_settings.py','test_topology.mjs','README.md','progress.json','RELEASE.md','.env.example'
)
$destination = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputPath)
if (Test-Path -LiteralPath $destination) { throw 'Choose a new output ZIP.' }
$brokerHash = (Get-FileHash -LiteralPath (Join-Path $PSScriptRoot 'WindowsBroker.ps1')).Hash
$watchHash = (Get-FileHash -LiteralPath (Join-Path $PSScriptRoot 'UpdateWatch.ps1')).Hash
foreach ($file in 'Install.ps1','DesktopSettings.cs','homelab_mcp.py') {
    $source = Get-Content -LiteralPath (Join-Path $PSScriptRoot $file) -Raw
    if (!$source.Contains($brokerHash)) { throw "Broker SHA-256 mismatch in $file" }
    if ($file -eq 'DesktopSettings.cs' -and !$source.Contains($watchHash)) { throw 'Update watcher SHA-256 mismatch' }
}
& (Join-Path $PSScriptRoot 'Build-Desktop.ps1')
if ($NamedCollector) {
    & (Join-Path $PSScriptRoot 'Build-Collector.ps1') -Destination $PSScriptRoot
    $files += 'HLV.Collector.exe','Collector.c','Collector.rc','Build-Collector.ps1'
}
$archive = [IO.Compression.ZipFile]::Open($destination,'Create')
try {
    $checksums = foreach ($file in $files) {
        $path = Join-Path $PSScriptRoot $file
        $item = Get-Item -LiteralPath $path
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Linked input $file" }
        [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive,$path,$file) | Out-Null
        (Get-FileHash -LiteralPath $path).Hash + '  ' + $file
    }
    $writer = [IO.StreamWriter]::new($archive.CreateEntry('SHA256SUMS').Open())
    try { $writer.WriteLine($checksums -join [Environment]::NewLine) } finally { $writer.Dispose() }
} finally { $archive.Dispose() }
Get-FileHash -LiteralPath $destination
