<#
.SYNOPSIS
Install or roll back the desktop release.
.DESCRIPTION
Prepare the selected runtime and switch the active installation.
.PARAMETER Portable
Use the local portable directory. Off by default.
.PARAMETER Rollback
Switch to a prior release. Off by default.
.PARAMETER StartAtLogon
Enable automatic launch. Off by default.
.PARAMETER PublishOnly
Publish a checksummed package to Program Files without changing user settings.
.PARAMETER BrokerOnly
Install only the protected broker. Off by default.
.EXAMPLE
.\Install.ps1 -WhatIf
.NOTES
Name: Install.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Dependencies: Windows, PowerShell, Python and application release files
Permissions: Installation owner with administrator access for protected operations
Inputs: Release manifest and prior installation state
Outputs: Installed application and installation metadata
Logging: Standard output and PowerShell errors
ExitCodes: Success returns normally. Unhandled errors fail the invocation.
SideEffects: Changes deployed files and requested startup settings
Recovery: Use -Rollback with a known good release
#>
[CmdletBinding(SupportsShouldProcess)]
param([switch]$Portable, [switch]$Rollback, [switch]$StartAtLogon, [switch]$BrokerOnly, [switch]$PublishOnly)
$ErrorActionPreference = 'Stop'
$files = 'server.py','homelab_mcp.py','mcp-requirements.txt','discovery.py','probe.py','environment.py','control.py','registry.py','compose.py','check_pocketrisu.py','check_pocketrisu.cjs','deployment.py','PyYAML.zip','verification.py','maintenance.py','media.py','seerr.py','connections.py','qbittorrent.py','HLV.exe','OxyPlot.dll','OxyPlot.WindowsForms.dll','OxyPlot-LICENSE.txt','Backup.ps1','Test-PhotoRecovery.py','Review-WinGetScope.ps1','Review-VhdxDrain.ps1','UpdateWatch.ps1','WindowsBroker.ps1','local_ai.py','network.py','management.py','NetworkInventory.ps1','monitoring.py','settings.py','WindowsInventory.ps1','TaskEvents.ps1','topology.mjs'
$releaseList = Join-Path $PSScriptRoot 'SHA256SUMS'
if ($Rollback -or ((Test-Path -LiteralPath $releaseList) -and
    (Select-String -LiteralPath $releaseList -Pattern '^[0-9A-F]{64}  HLV\.Collector\.exe$' -Quiet))) {
    $files += 'HLV.Collector.exe'
}
function Get-ReleaseName($hashes) {
    $bytes = [Text.Encoding]::UTF8.GetBytes(($files | ForEach-Object { "$_=$($hashes[$_])" }) -join '|')
    return 'release-' + [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)).Substring(0,16)
}

$application = 'C:\Program Files\HomeLab\HomeLabVisualiser\Application'
function Get-ReleaseFolder([string]$Version) {
    if ($Version -notmatch '^release-[A-F0-9]{16}$') { throw 'Unexpected release name.' }
    if (!$Portable -and $Version -in $state.programReleases) { return Join-Path $application $Version }
    Join-Path $root $Version
}

function Assert-ProgramPath([string]$Target) {
    foreach ($path in 'C:\Program Files','C:\Program Files\HomeLab','C:\Program Files\HomeLab\HomeLabVisualiser',$application,$Target) {
        if ((Test-Path -LiteralPath $path) -and ((Get-Item -LiteralPath $path -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "Linked installation path: $path"
        }
    }
}

if ($PublishOnly) {
    if ($Portable -or $StartAtLogon -or $Rollback -or $BrokerOnly) { throw 'Publish separately from user activation.' }
    $checksums = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'SHA256SUMS')
    $hashes = [ordered]@{}
    foreach ($file in $files) {
        $source = Get-Item -LiteralPath (Join-Path $PSScriptRoot $file)
        if ($source.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Linked input $file" }
        $hash = (Get-FileHash -LiteralPath $source.FullName).Hash
        if ("$hash  $file" -notin $checksums) { throw "Checksum mismatch for $file" }
        $hashes[$file] = $hash
    }
    $target = Join-Path $application (Get-ReleaseName $hashes)
    Assert-ProgramPath $target
    if (Test-Path -LiteralPath $target) { throw 'Release already published. Verify it during user activation.' }
    if (!$PSCmdlet.ShouldProcess($target,'Publish verified dashboard files')) { return }
    if (!([Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Publish the release from an elevated PowerShell session.'
    }
    $stage = Join-Path $application ([guid]::NewGuid().ToString())
    New-Item -ItemType Directory -Path $stage -Force | Out-Null
    foreach ($file in $files) {
        $destination = Join-Path $stage $file
        [IO.File]::WriteAllBytes($destination,[IO.File]::ReadAllBytes((Join-Path $PSScriptRoot $file)))
        if ((Get-FileHash -LiteralPath $destination).Hash -ne $hashes[$file]) { throw "Staging mismatch for $file" }
    }
    [IO.Directory]::Move($stage,$target)
    "Published $target. Activate from the same package in a regular PowerShell session."
    return
}

if ($BrokerOnly) {
    if ($Portable -or $Rollback -or $StartAtLogon) { throw 'Use -BrokerOnly separately from the dashboard installation.' }
    $hash = 'AD8565710BCC61E36A010CF1F8C1CB545593672568E1024639AFA9F21B836BE1'
    $source = Join-Path $PSScriptRoot 'WindowsBroker.ps1'
    $folder = 'C:\Program Files\HomeLab\HomeLabVisualiser\Broker'
    $target = Join-Path $folder ('WindowsBroker-' + $hash.Substring(0,8) + '.ps1')
    $bytes = [IO.File]::ReadAllBytes($source)
    if ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)) -cne $hash) {
        throw 'The broker does not match the reviewed release.'
    }
    foreach ($path in 'C:\Program Files','C:\Program Files\HomeLab','C:\Program Files\HomeLab\HomeLabVisualiser',$folder,$target) {
        if ((Test-Path -LiteralPath $path) -and ((Get-Item -LiteralPath $path -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'Unexpected link in broker installation path.'
        }
    }
    if (!(Test-Path -LiteralPath $target)) {
        if (!$PSCmdlet.ShouldProcess($target,"Install reviewed Windows broker $hash")) { return }
        if (!([Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
            throw 'Run the verified installer from an administrator PowerShell 7 session.'
        }
        [void][IO.Directory]::CreateDirectory($folder)
        $staged = Join-Path $folder ([IO.Path]::GetRandomFileName())
        $file = [IO.File]::Open($staged,'CreateNew','Write','None')
        try {
            try { $file.Write($bytes,0,$bytes.Length) } finally { $file.Dispose() }
            if ((Get-FileHash -LiteralPath $staged).Hash -cne $hash) { throw 'Broker staging verification failed.' }
            [IO.File]::Move($staged,$target)
        } finally {
            if (Test-Path -LiteralPath $staged) { Remove-Item -LiteralPath $staged }
        }
    }
    if ((Get-FileHash -LiteralPath $target).Hash -cne $hash) { throw 'Broker checksum mismatch. No existing file was replaced.' }
    Write-Output "Verified $target"
    return
}
$root = if ($Portable) { Join-Path $PSScriptRoot 'portable' } else { Join-Path $env:LOCALAPPDATA 'HomelabVisualizer' }
$python = (Get-Command python.exe).Source
$pythonw = Join-Path (Split-Path $python) 'pythonw.exe'
if (!(Test-Path -LiteralPath $pythonw)) { throw 'Python for Windows with pythonw.exe is required.' }
if (!(Test-Path 'C:\Program Files\PowerShell\7\pwsh.exe')) { throw 'PowerShell 7 is required.' }
$check = [Diagnostics.ProcessStartInfo]::new($python, '-I -c "import sys; sys.exit(sys.version_info < (3, 13))"')
$check.UseShellExecute = $false
$check.CreateNoWindow = $true
$versionCheck = [Diagnostics.Process]::Start($check)
try {
    $versionCheck.WaitForExit()
    if ($versionCheck.ExitCode) { throw 'Python 3.13 or later is required.' }
} finally { $versionCheck.Dispose() }

$programs = if ($Portable) { $root } else { [Environment]::GetFolderPath('Programs') }
$shortcut = Join-Path $programs 'HLV.lnk'
$manifest = Join-Path $root 'installation.json'
$startup = Join-Path ([Environment]::GetFolderPath('Startup')) 'HLV.lnk'
if ($Portable -and $StartAtLogon) { throw 'Logon startup requires a per-user installation.' }
if ((Test-Path -LiteralPath $root) -and ((Get-Item -LiteralPath $root).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
    throw 'Unexpected linked installation root.'
}

$state = @{
    product='HomelabVisualizer'; active=''; previous=''; releases=@{}
    services=@(); ports='Ephemeral IPv4 loopback'; permissions='Current user, inherited ACLs'
    shortcut=$shortcut; python=$python
}
if (Test-Path -LiteralPath $manifest) {
    $state = Get-Content -LiteralPath $manifest -Raw | ConvertFrom-Json -AsHashtable
    if ($state.shortcut -eq (Join-Path $programs 'Homelab Visualizer.lnk')) {
        $shortcut = $state.shortcut
        $startup = Join-Path ([Environment]::GetFolderPath('Startup')) 'Homelab Visualizer.lnk'
    }
    if ($state.product -ne 'HomelabVisualizer' -or $state.shortcut -ne $shortcut -or $state.active -notmatch '^release-[A-F0-9]{16}$') {
        throw 'Unexpected installation manifest.'
    }
    if (Test-Path -LiteralPath $shortcut) {
        $prior = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut)
        $owned = foreach ($version in $state.releases.Keys) {
            '-B "' + (Join-Path (Get-ReleaseFolder $version) 'server.py') + '"'
        }
        if ($prior.Arguments -notin $owned -or $prior.TargetPath -notin @($state.python,(Join-Path (Split-Path $state.python) 'pythonw.exe'))) {
            throw 'Existing shortcut has been modified. It was left untouched.'
        }
    }
} elseif ((Test-Path -LiteralPath $shortcut) -or (Test-Path -LiteralPath (Join-Path $root 'app'))) {
    throw 'Existing untracked installation or shortcut. Use its original uninstaller first. Keep inventory.sqlite.'
}

if ($StartAtLogon -or $state.startup) {
    if ($Portable) { throw 'Unexpected portable startup registration.' }
    if (Test-Path -LiteralPath $startup) {
        $existingLink = (New-Object -ComObject WScript.Shell).CreateShortcut($startup)
        $activeEntry = Join-Path (Get-ReleaseFolder $state.active) 'server.py'
        if ($state.startup -ne $startup -or $existingLink.Arguments -ne ('-B "' + $activeEntry + '" --background') -or
            $existingLink.TargetPath -ne (Join-Path (Split-Path $state.python) 'pythonw.exe')) {
            throw 'Existing startup shortcut is not owned by this installation.'
        }
    }
    $state.startup = $startup
}
if ($Rollback) {
    $release = $state.previous
    if ($release -notmatch '^release-[A-F0-9]{16}$') { throw 'No previous release recorded.' }
    $hashes = $state.releases[$release]
    # Only rollback can select releases with the old client.
    $files += 'HomelabVisualizer.exe','index.html','app.js','style.css','Microsoft.Web.WebView2.Core.dll','Microsoft.Web.WebView2.WinForms.dll','WebView2Loader.dll','WebView2-LICENSE.txt'
    if (!$hashes.Contains('server.py') -or @($hashes.Keys | Where-Object { $_ -notin $files }).Count) {
        throw 'Unexpected previous release manifest.'
    }
    $files = $hashes.Keys
    if ($state.startup -and $release -notin $state.backgroundReleases) {
        $removeStartup = Test-Path -LiteralPath $startup
        $state.Remove('startup')
    }
} else {
    $hashes = @{}
    $checksums = Join-Path $PSScriptRoot 'SHA256SUMS'
    $expected = $null
    if (Test-Path -LiteralPath $checksums) {
        $expected = @(Get-Content -LiteralPath $checksums)
        if (!$expected.Count) { throw 'Empty checksum list.' }
    } else {
        if (!$PSCmdlet.ShouldProcess($PSScriptRoot,'Build the native Windows dashboard from source')) { return }
        & (Join-Path $PSScriptRoot 'Build-Desktop.ps1')
    }
    foreach ($file in $files) {
        $hash = (Get-FileHash -LiteralPath (Join-Path $PSScriptRoot $file)).Hash
        if ($null -ne $expected -and "$hash  $file" -notin $expected) { throw "Checksum mismatch for $file" }
        $hashes[$file] = $hash
    }
    $release = Get-ReleaseName $hashes
    $state.backgroundReleases = @(($state.backgroundReleases + @($release)) | Where-Object { $_ } | Sort-Object -Unique)
}
$published = !$Portable -and (Test-Path -LiteralPath (Join-Path $application $release))
if (!$Portable -and !$Rollback -and $state.programReleases -and !$published) {
    throw 'Publish this version with -PublishOnly before activating it.'
}
if ($published -and !$Rollback) {
    $state.programReleases = @(@($state.programReleases) + $release | Where-Object { $_ } | Sort-Object -Unique)
}
$desktopName = if ($hashes.Contains('HLV.exe')) { 'HLV.exe' } else { 'HomelabVisualizer.exe' }
$linkName = if ($desktopName -eq 'HLV.exe') { 'HLV.lnk' } else { 'Homelab Visualizer.lnk' }
$newShortcut = Join-Path $programs $linkName
$newStartup = Join-Path ([Environment]::GetFolderPath('Startup')) $linkName
if ($newShortcut -ne $shortcut -and ((Test-Path -LiteralPath $newShortcut) -or
    ($state.startup -and (Test-Path -LiteralPath $newStartup)))) {
    throw 'Another shortcut already uses the requested name.'
}
$target = Get-ReleaseFolder $release
if ($release -in $state.programReleases) {
    Assert-ProgramPath $target
    if (!$published) { throw 'Missing protected release.' }
}
if (!$PSCmdlet.ShouldProcess($target, "Verify files and activate via $newShortcut")) { return }
if (!(Test-Path -LiteralPath $root)) {
    New-Item -ItemType Directory -Path $root | Out-Null
    $acl = Get-Acl -LiteralPath $root
    $acl.SetAccessRuleProtection($true, $false)
    foreach ($id in ([Security.Principal.WindowsIdentity]::GetCurrent().User.Value),'S-1-5-18','S-1-5-32-544') {
        $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
            [Security.Principal.SecurityIdentifier]::new($id),'FullControl','ContainerInherit,ObjectInherit','None','Allow'))
    }
    Set-Acl -LiteralPath $root -AclObject $acl
    $state.permissions = 'Current user, SYSTEM, Administrators'
}
if (Test-Path -LiteralPath (Join-Path $root 'instance.lock')) {
    $lock = [IO.File]::Open((Join-Path $root 'instance.lock'),'Open','ReadWrite','ReadWrite')
    try { $lock.Lock(0,1) } catch { throw 'Stop the visualizer with Configure.ps1 -Stop before updating.' }
    finally { $lock.Dispose() }
}
if ($state.active) {
    $activeExe = if ($state.releases[$state.active].Contains('HLV.exe')) { 'HLV.exe' } else { 'HomelabVisualizer.exe' }
    $dashboard = Join-Path (Get-ReleaseFolder $state.active) $activeExe
    foreach ($app in Get-Process -Name HLV,HomelabVisualizer -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $dashboard }) {
        $signal = $null
        if ($app.MainWindowHandle -eq 0 -and [Threading.EventWaitHandle]::TryOpenExisting("Local\HomelabIdleExit-$($app.Id)",[ref]$signal)) {
            try { [void]$signal.Set() } finally { $signal.Dispose() }
            if ($app.WaitForExit(3000)) { continue }
        }
        if (!$app.HasExited) { throw 'Right-click the HLV tray icon and choose Exit dashboard before updating.' }
    }
}
$existing = Test-Path -LiteralPath $target
if ($existing -and ((Get-Item -LiteralPath $target).Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Unexpected linked release.' }
if ($existing -and !$published -and !$state.releases.Contains($release)) { throw 'Release folder is not owned by this installation.' }
if (!$existing -and $Rollback) { throw 'Previous release files are missing.' }
$staging = if ($existing) { $target } else { Join-Path $root ([guid]::NewGuid().ToString()) }
if (!$existing) { New-Item -ItemType Directory -Path $staging -Force | Out-Null }
foreach ($file in $files) {
    $destination = Join-Path $staging $file
    if (!$existing) {
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot $file) -Destination $destination
    }
    if (((Get-Item -LiteralPath $destination).Attributes -band [IO.FileAttributes]::ReparsePoint) -or
        (Get-FileHash -LiteralPath $destination).Hash -ne $hashes[$file]) { throw "Verification failed for $file" }
}
if (!$existing) { [IO.Directory]::Move($staging, $target) }
$entry = Join-Path $target 'server.py'
$nextLink = Join-Path $root 'activate.lnk'
$link = (New-Object -ComObject WScript.Shell).CreateShortcut($nextLink)
$link.TargetPath = $pythonw
if ($hashes.Contains($desktopName)) { $link.IconLocation = (Join-Path $target $desktopName) + ',0' }
$link.Arguments = '-B "' + $entry + '"'
$link.WorkingDirectory = $target
$link.Save()
if ($state.startup) {
    $nextStartup = Join-Path $root 'startup.lnk'
    $background = (New-Object -ComObject WScript.Shell).CreateShortcut($nextStartup)
    $background.TargetPath = $pythonw
    $background.Arguments = '-B "' + $entry + '" --background'
    $background.WorkingDirectory = $target
    $background.Save()
}
if ($state.active -ne $release) { $state.previous = $state.active }
$state.shortcut = $newShortcut
if ($state.startup) { $state.startup = $newStartup }
$state.active = $release
$state.python = $python
$state.releases[$release] = $hashes
$nextManifest = Join-Path $root 'installation.new'
$state | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $nextManifest
[IO.File]::Move($nextManifest, $manifest, $true)
[IO.File]::Move($nextLink, $newShortcut, ($newShortcut -eq $shortcut))
if ($state.startup) { [IO.File]::Move($nextStartup, $newStartup, ($newStartup -eq $startup)) }
if ($newShortcut -ne $shortcut) {
    if (Test-Path -LiteralPath $shortcut) { Remove-Item -LiteralPath $shortcut }
    if ($state.startup -and (Test-Path -LiteralPath $startup)) { Remove-Item -LiteralPath $startup }
}
if ($removeStartup) { Remove-Item -LiteralPath $startup }
"Activated $release via $newShortcut"
