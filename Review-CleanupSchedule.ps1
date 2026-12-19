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
$root=$scheduler.GetFolder('\')
function Get-ScheduleDigest([string]$Text) {
    [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($Text)))
}
function Read-Schedule([string]$Name) {
    $task=$root.GetTask($Name)
    $acl=$task.GetSecurityDescriptor(7)
    $xml=$task.Xml.Replace("    <SecurityDescriptor>$acl</SecurityDescriptor>"+[Environment]::NewLine,'')
    if (!$acl -or $task.State -ne 3 -or $task.GetInstances(0).Count) { throw "Not ready: $Name" }
    @{xml=$xml; acl=$acl; digest=Get-ScheduleDigest ($xml+'|'+$acl)}
}
$bindings=[ordered]@{
    'Custom - WUD - Managed Update Coordinator'='72E23C8AAE6AF2BF5179AEBBB6409E49148A0B6F5E22DF92B65548A4946B2F62'
    'Custom - WUD - Automatic Update Coordinator V19'='4915D7CBDAB357C7F33646B15F51548B4F3C3C79C6E98D106BE2F5B5DCDD9C97'
    'Custom - Media - HEVC Unattended Coordinator'='88C03E842511739A37576D0EE79267C7227FBEE8A5A0E00210B1B5DF5F870E7B'
    'Custom - Docker VHDX - Monthly Cleanup & Compaction'='23F64F937E5AA5B1B336E83B52A7CDD1F2A221749E06C05E1A9B0D5FC5D0838B'
}
$changes=foreach ($name in $bindings.Keys) {
    $before=Read-Schedule $name
    $time=if ($name -like '*HEVC*') {'06:30'} elseif ($name -like '*VHDX*') {'04:20'} else {''}
    $original=$before.xml
    if ($Restore -and $time) { $original=$original.Replace("T$($time):00",'T06:00:00') }
    if ((Get-ScheduleDigest ($original+'|'+$before.acl)) -cne $bindings[$name]) { throw "Changed task: $name" }
    if (!$time) { continue }
    $updated=$original.Replace('T06:00:00',"T$($time):00")
    $after=if ($Restore) { $original } else { $updated }
    if ($before.xml -ceq $after) { throw "Already at target: $name" }
    $target=Get-ScheduleDigest ($after+'|'+$before.acl)
    $definition=$scheduler.NewTask(0)
    $definition.XmlText=$after
    if ($definition.Principal.LogonType -ne 3) { throw 'Unexpected task principal' }
    [pscustomobject]@{name=$name; before=$before; xml=$after; target=$target; time=($Restore ? '06:00' : $time)}
}
$fingerprint=Get-ScheduleDigest (($changes | ForEach-Object {$_.before.digest+$_.target}) -join '|')
$changes | Select-Object name,time
if (!$Approve) { "Review fingerprint $fingerprint"; return }
if ($Approve -cne $fingerprint -or [DateTimeOffset]::Now.Offset.TotalHours -ne 3 -or (Get-Date).Hour -notin (8..20)) {
    throw 'Use the exact reviewed fingerprint between 08:00 and 21:00 Amman time'
}
$folder='C:\Program Files\HomelabVisualizer'
if ((Get-Item -LiteralPath $folder).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Linked backup folder' }
foreach ($item in $changes) {
    $null=$root.RegisterTask($item.name,$item.xml,1,$null,$null,3,$null)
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
        $null=$root.RegisterTask($item.name,$item.xml,0x34,$null,$null,3,$item.before.acl)
        $done.Push($item)
        if ((Read-Schedule $item.name).digest -cne $item.target) { throw 'Schedule readback mismatch' }
    }
} catch {
    $failed=@()
    foreach ($item in $done) {
        try {
            if ((Read-Schedule $item.name).digest -cne $item.target) { throw 'Inspect changed task' }
            $null=$root.RegisterTask($item.name,$item.before.xml,0x34,$null,$null,3,$item.before.acl)
            if ((Read-Schedule $item.name).digest -cne $item.before.digest) { throw 'Restore mismatch' }
        } catch { $failed+=$item.name }
    }
    if ($failed) { throw "Manual review needed: $failed" }
    throw
}
