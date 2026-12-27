<#
.SYNOPSIS
Review HEVC and Docker maintenance timing.
.DESCRIPTION
Compare registered definitions with the reviewed schedule and present a fingerprint before changing timing.
.PARAMETER Restore
Select prior timing. Off by default.
.PARAMETER Approve
Optional reviewed fingerprint. Omit for inspection.
.EXAMPLE
.\Review-CleanupSchedule.ps1
.NOTES
Name: Review-CleanupSchedule.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Dependencies: PowerShell 7.5 and Task Scheduler
Permissions: Read tasks and elevate for changes
Inputs: Registered XML and reviewed definitions
Outputs: Schedule review or approved timing change
Logging: Standard output and PowerShell errors
ExitCodes: Success returns normally. Unhandled errors fail the invocation.
SideEffects: Approval may change triggers without launching jobs
Recovery: Review the restore option before applying the prior schedule
#>
#requires -Version 7.5
# Run without parameters for a read-only review. This never starts either job.
[CmdletBinding()]
param([switch]$Restore,[string]$Approve)
$ErrorActionPreference='Stop'
$scheduler=New-Object -ComObject Schedule.Service
$scheduler.Connect()
function Get-ScheduleDigest([string]$Text) {
    [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($Text)))
}
function Read-Schedule([string]$Name) {
    $group=$scheduler.GetFolder([IO.Path]::GetDirectoryName($Name))
    $task=$group.GetTask([IO.Path]::GetFileName($Name))
    if ($task.Path -cne $Name) { throw "Unexpected task path: $Name" }
    $acl=$task.GetSecurityDescriptor(7)
    $xml=$task.Xml.Replace("    <SecurityDescriptor>$acl</SecurityDescriptor>"+[Environment]::NewLine,'')
    if (!$acl -or $task.State -ne 3 -or $task.GetInstances(0).Count) { throw "Not ready: $Name" }
    @{xml=$xml; acl=$acl; digest=Get-ScheduleDigest ($xml+'|'+$acl)}
}
$bindings=[ordered]@{
    '\HomeLab\Docker\WUD\CoordinateManagedUpdates'='1870AD10CACE4298503217B0360A3EB3707150F4A98D369CB7ACEEEA2D4491D4'
    '\HomeLab\Docker\WUD\CoordinateAutomaticUpdates'='F60ED6A88518C0EA8D597956A394F9ADC4B1C395D128B8A3AE61343ECA100EF2'
    '\HomeLab\Media\HEVC\CoordinateEncoding'='261D8B6FD1A9A55246D3E41B70AEFE3403F2AFFFFF3ABC8A1A24F561C87D2D6D'
    '\HomeLab\Docker\Maintenance\CompactVirtualDisk'='0CE1C4436590D3A6E2000C3ABC65FE14ABAD201F655077A2C7EE641E13CD0644'
}
$changes=foreach ($name in $bindings.Keys) {
    $before=Read-Schedule $name
    $leaf=[IO.Path]::GetFileName($name)
    $time=switch ($leaf) {
        'CoordinateEncoding' { '06:30' }
        'CompactVirtualDisk' { '04:20' }
        default { '' }
    }
    $original=$before.xml
    if ($time) { $original=$original.Replace("T$($time):00",'T06:00:00') }
    if ((Get-ScheduleDigest ($original+'|'+$before.acl)) -cne $bindings[$name]) { throw "Changed task: $name" }
    if (!$time) { continue }
    $updated=$original.Replace('T06:00:00',"T$($time):00")
    if ($before.xml -cne $original -and $before.xml -cne $updated) { throw "Inconsistent timing: $name" }
    $after=if ($Restore) { $original } else { $updated }
    if ($before.xml -ceq $after) { continue }
    $target=Get-ScheduleDigest ($after+'|'+$before.acl)
    $definition=$scheduler.NewTask(0)
    $definition.XmlText=$after
    if ($definition.Principal.LogonType -ne 3) { throw 'Unexpected task principal' }
    [pscustomobject]@{
        name=$name; leaf=$leaf; group=$scheduler.GetFolder([IO.Path]::GetDirectoryName($name))
        before=$before; xml=$after; target=$target; time=($Restore ? '06:00' : $time)
    }
}
if (!$changes) {
    if ($Approve) { throw 'No pending changes for this approval' }
    'All reviewed schedules are already at the requested times.'
    return
}
$fingerprint=Get-ScheduleDigest (($changes | ForEach-Object {$_.before.digest+$_.target}) -join '|')
$changes | Select-Object name,time
if (!$Approve) { "Review fingerprint $fingerprint"; return }
if ($Approve -cne $fingerprint -or [DateTimeOffset]::Now.Offset.TotalHours -ne 3 -or (Get-Date).Hour -notin (8..20)) {
    throw 'Use the exact reviewed fingerprint between 08:00 and 21:00 Amman time'
}
$folder='C:\Program Files\HomeLab\HomeLabVisualiser'
if ((Get-Item -LiteralPath $folder).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Linked backup folder' }
foreach ($item in $changes) {
    $null=$item.group.RegisterTask($item.leaf,$item.xml,1,$null,$null,3,$null)
    $backup=Join-Path $folder ('Schedule-'+$item.before.digest+'.xml')
    if (![IO.File]::Exists($backup)) {
        $file=[IO.File]::Open($backup,'CreateNew','Write','None')
        try { $file.Write([Text.Encoding]::Unicode.GetBytes($item.before.xml)) } finally { $file.Dispose() }
    }
    if ([IO.File]::ReadAllText($backup,[Text.Encoding]::Unicode) -cne $item.before.xml) { throw 'Backup mismatch' }
}
$done=[Collections.Stack]::new()
try {
    foreach ($item in $changes) {
        if ((Read-Schedule $item.name).digest -cne $item.before.digest) { throw 'Schedule changed' }
        $null=$item.group.RegisterTask($item.leaf,$item.xml,0x34,$null,$null,3,$item.before.acl)
        $done.Push($item)
        if ((Read-Schedule $item.name).digest -cne $item.target) { throw 'Schedule readback mismatch' }
    }
} catch {
    $failed=@()
    foreach ($item in $done) {
        try {
            if ((Read-Schedule $item.name).digest -cne $item.target) { throw 'Inspect changed task' }
            $null=$item.group.RegisterTask($item.leaf,$item.before.xml,0x34,$null,$null,3,$item.before.acl)
            if ((Read-Schedule $item.name).digest -cne $item.before.digest) { throw 'Restore mismatch' }
        } catch { $failed+=$item.name }
    }
    if ($failed) { throw "Manual review needed: $failed" }
    throw
}
