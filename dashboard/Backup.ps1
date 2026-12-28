<#
.SYNOPSIS
Create, check or extract protected application backups.
.DESCRIPTION
Enumerate recovery destinations or process a backup under the current Windows account.
.PARAMETER Path
Required archive path outside target discovery.
.PARAMETER Targets
List eligible destinations. Off by default.
.PARAMETER PhotoRecovery
List PhotoPrism destinations with Targets. Off by default.
.PARAMETER RecoveryId
Optional destination identifier from Targets.
.PARAMETER Portable
Select portable data instead of the user installation.
.PARAMETER MaxBytes
Backup size limit, default 129 MiB.
.PARAMETER VerifyOnly
Verify the archive without extracting it.
.PARAMETER AsJson
Format the verification result as JSON.
.PARAMETER RestoreDirectory
Extract a verified archive to the supplied folder.
.EXAMPLE
.\Backup.ps1 -Targets
.NOTES
Name: Backup.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Dependencies: Windows data protection and application database
Permissions: Original Windows profile with file access
Inputs: Inventory data or protected archive
Outputs: Target list, archive, verification result or recovered database
Logging: Standard output and PowerShell errors
ExitCodes: Success returns normally. Unhandled errors fail the invocation.
SideEffects: Backup and extraction write files
Recovery: Verify the original archive and extract to a separate directory
#>
[CmdletBinding(DefaultParameterSetName='Backup')]
param(
    [Parameter(ParameterSetName='Backup',Mandatory)]
    [Parameter(ParameterSetName='Check',Mandatory)]
    [Parameter(ParameterSetName='Restore',Mandatory)][string]$Path,
    [Parameter(ParameterSetName='Targets',Mandatory)][switch]$Targets,
    [Parameter(ParameterSetName='Targets')][switch]$PhotoRecovery,
    [Parameter(ParameterSetName='Backup')][string]$RecoveryId,
    [Parameter(ParameterSetName='Backup')][switch]$Portable,
    [Parameter(ParameterSetName='Backup')][long]$MaxBytes = 129MB,
    [Parameter(ParameterSetName='Check',Mandatory)][switch]$VerifyOnly,
    [Parameter(ParameterSetName='Check')][switch]$AsJson,
    [Parameter(ParameterSetName='Restore',Mandatory)][string]$RestoreDirectory
)
$ErrorActionPreference = 'Stop'
if ($PSCmdlet.ParameterSetName -eq 'Backup' -and !$RecoveryId -and !$Portable) {
    throw 'Select the F: recovery disk before creating an archive.'
}
if ($Targets -or $RecoveryId) {
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
    $acl = [Security.AccessControl.DirectorySecurity]::new()
    $acl.SetOwner($sid)
    $acl.SetAccessRuleProtection($true,$false)
    $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
        $sid,'FullControl','ContainerInherit,ObjectInherit','None','Allow'))
    function Test-RecoveryDirectory([string]$Folder) {
        $item = Get-Item -LiteralPath $Folder -Force
        if (!$item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { return $false }
        $security = Get-Acl -LiteralPath $Folder
        return $security.GetOwner([Security.Principal.SecurityIdentifier]) -eq $sid -and
            $security.GetSecurityDescriptorSddlForm('Access') -eq $acl.GetSecurityDescriptorSddlForm('Access')
    }
    $source = Get-Partition -DriveLetter $PSScriptRoot[0] | Get-Disk
    $dockerDisk = $null
    $settingsPath = Join-Path $env:APPDATA 'Docker\settings-store.json'
    if (Test-Path -LiteralPath $settingsPath) {
        try {
            $location = (Get-Content -LiteralPath $settingsPath -Raw | ConvertFrom-Json).CustomWslDistroDir
            if ($location -match '^[A-Z]:\\' -and $location -notmatch '\.\.|/') {
                $diskFile = Get-Item -LiteralPath (Join-Path $location 'disk\docker_data.vhdx') -Force
                if ($diskFile.PSIsContainer -or ($diskFile.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw }
                for ($parent=$diskFile.Directory; $parent; $parent=$parent.Parent) {
                    if ($parent.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw }
                }
                $dockerDisk = (Get-Partition -DriveLetter $location[0]).DiskNumber
            }
        } catch { $dockerDisk = $null }
    }
    $eligible = @()
    if ($source.UniqueId -and $source.BusType -in 'NVMe','SATA','SAS','ATA') {
        foreach ($part in Get-Partition | Where-Object { $_.DriveLetter -eq 'F' -and $_.DiskNumber -ne $source.Number }) {
            $disk = $part | Get-Disk
            if (!$disk.UniqueId -or $disk.UniqueId -eq $source.UniqueId -or $disk.IsOffline -or $disk.IsReadOnly -or
                $disk.BusType -notin 'NVMe','SATA','SAS','ATA' -or $part.IsReadOnly -or $part.IsOffline) { continue }
            $volume = $part | Get-Volume
            if (!$volume.UniqueId -or $volume.DriveType -ne 'Fixed' -or $volume.FileSystem -ne 'NTFS' -or
                $volume.HealthStatus -ne 'Healthy') { continue }
            $drive = "$($part.DriveLetter):"
            $folder = if ($PhotoRecovery) { "$drive\Backups\PhotoPrism\Full" } else { "$drive\Backups\HomelabVisualizer" }
            $parent = [IO.DirectoryInfo]::new($folder).Parent
            while ($parent -and $parent.Parent) {
                if (!$parent.Exists -or ($parent.Attributes -band [IO.FileAttributes]::ReparsePoint)) { break }
                $parent = $parent.Parent
            }
            if ($parent.Parent) { continue }
            if ((Test-Path -LiteralPath $folder) -and !(Test-RecoveryDirectory $folder)) { continue }
            $identity = "$($source.UniqueId)|$($disk.UniqueId)|$($volume.UniqueId)|$folder|$sid"
            $eligible += @{
                id=[Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($identity)))
                drive=$drive; disk=$disk.Number; sourceDisk=$source.Number; dockerDisk=$dockerDisk; folder=$folder; free=$volume.SizeRemaining
            }
        }
    }
    if ($Targets) { return ConvertTo-Json -InputObject $eligible -Compress }
    $target = $eligible | Where-Object { $_.id -ceq $RecoveryId }
    if (!$target -or [IO.Path]::GetDirectoryName($Path) -cne $target.folder -or
        [IO.Path]::GetFileName($Path) -cnotmatch '^homelab-\d{8}T\d{6}Z\.dpapi$') { throw 'Recovery destination changed.' }
    if (!(Test-Path -LiteralPath $target.folder)) {
        [IO.FileSystemAclExtensions]::Create([IO.DirectoryInfo]::new($target.folder),$acl)
    }
    if (!(Test-RecoveryDirectory $target.folder)) { throw 'Check permissions on the recovery folder.' }
}
$python = (Get-Command python.exe).Source
$scope = [Security.Cryptography.DataProtectionScope]::CurrentUser
$archive = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Path)
if ($RestoreDirectory -or $VerifyOnly) {
    $file = Get-Item -LiteralPath $archive
    if ($file.Length -gt 129MB -or ($file.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Unexpected archive type or size.'
    }
    $encrypted = [IO.File]::ReadAllBytes($archive)
    $data = [Security.Cryptography.ProtectedData]::Unprotect($encrypted,$null,$scope)
    if ($data.Length -gt 128MB) { throw 'Database exceeds 128 MiB backup budget.' }
}
if ($RestoreDirectory) {
    $root = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($RestoreDirectory)
    if (Test-Path -LiteralPath $root) { throw 'Choose a new isolated restore directory.' }
    New-Item -ItemType Directory -Path $root | Out-Null
    $acl = Get-Acl -LiteralPath $root
    $acl.SetAccessRuleProtection($true,$false)
    $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
        [Security.Principal.WindowsIdentity]::GetCurrent().User,'FullControl','ContainerInherit,ObjectInherit','None','Allow'))
    Set-Acl -LiteralPath $root -AclObject $acl
    $db = Join-Path $root 'inventory.sqlite'
    $stream = [IO.File]::Open($db,'CreateNew','Write')
    try { $stream.Write($data) } finally { $stream.Dispose() }
} elseif (!$VerifyOnly) {
    $root = if ($Portable) { Join-Path $PSScriptRoot 'portable' } else { Join-Path $env:LOCALAPPDATA 'HomelabVisualizer' }
    if ((Split-Path -Leaf $PSScriptRoot) -match '^release-[A-F0-9]{16}$' -and
        (Test-Path -LiteralPath (Join-Path (Split-Path $PSScriptRoot) 'installation.json'))) {
        $root = Split-Path $PSScriptRoot
    }
    $db = Join-Path $root 'inventory.sqlite'
}
$script = @'
import base64, json, sqlite3, sys
from pathlib import Path
copy = sqlite3.connect(':memory:')
copy.execute('PRAGMA trusted_schema=OFF')
if sys.argv[1] == 'Check':
    raw = base64.b64decode(sys.stdin.buffer.readline().strip(),validate=True)
    if not raw.startswith(b'SQLite format 3\0') or raw[18:20] not in (b'\1\1',b'\2\2'):
        sys.exit('Unsupported archive')
    # sqlite3_deserialize requires rollback mode on the isolated, self-contained image.
    copy.deserialize(raw[:18]+b'\1\1'+raw[20:])
    del raw
    copy.execute('PRAGMA query_only=ON')
else:
    db = sqlite3.connect(Path(sys.argv[2]).as_uri()+'?mode=ro',uri=True,timeout=5)
    db.execute('PRAGMA trusted_schema=OFF')
    if db.execute('PRAGMA page_count').fetchone()[0]*db.execute('PRAGMA page_size').fetchone()[0] > 128*1024**2:
        sys.exit('Database exceeds 128 MiB backup budget')
    db.backup(copy)
    db.close()
if copy.execute('PRAGMA integrity_check(1)').fetchone() != ('ok',):
    sys.exit('Database integrity check failed')
tables = {r[0] for r in copy.execute("SELECT name FROM sqlite_master WHERE type='table'")}
if not {'snapshot','incidents','settings','changes'} <= tables:
    sys.exit('Missing inventory tables')
if sys.argv[1] == 'Check':
    sys.path.insert(0,sys.argv[2])
    from settings import recovery_marks
    revision = copy.execute('SELECT coalesce(max(revision),0) FROM settings').fetchone()[0]
    counts = {name:copy.execute('SELECT count(*) FROM '+name).fetchone()[0]
              for name in ('snapshot','incidents','views','control_changes','profiles') if name in tables}
    from verification import rehearse
    marks = recovery_marks(copy)
    print(json.dumps(dict(revision=int(revision),counts=counts,marks=marks,startup=rehearse(copy))))
elif sys.argv[1] == 'Backup':
    print(base64.b64encode(copy.serialize()).decode('ascii'))
'@
if ($VerifyOnly) {
    $result = [Convert]::ToBase64String($data) | & $python -I -B -S -c $script Check $PSScriptRoot
    if ($LASTEXITCODE) { throw 'Archive verification failed.' }
    $summary = $result | ConvertFrom-Json -AsHashtable
    $summary.sha256 = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($encrypted))
    if ($AsJson) { return $summary | ConvertTo-Json -Depth 5 -Compress }
    return [pscustomobject]$summary
}
$encoded = & $python -I -c $script $PSCmdlet.ParameterSetName $db
if ($LASTEXITCODE) { throw 'Snapshot verification failed.' }
if ($RestoreDirectory) { Get-Item -LiteralPath $db; return }
$encrypted = [Security.Cryptography.ProtectedData]::Protect([Convert]::FromBase64String($encoded),$null,$scope)
if ($encrypted.LongLength -gt $MaxBytes) { throw 'Encrypted backup exceeds remaining storage.' }
if ($RecoveryId -and (!(Test-RecoveryDirectory $target.folder) -or
    [IO.DriveInfo]::new($target.drive).AvailableFreeSpace -lt $encrypted.LongLength+64MB)) {
    throw 'Recovery destination unavailable or full.'
}
$stream = [IO.File]::Open($archive,'CreateNew','Write')
try { $stream.Write($encrypted); $stream.Flush($true) } finally { $stream.Dispose() }
Get-Item -LiteralPath $archive
