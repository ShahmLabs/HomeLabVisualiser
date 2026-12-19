<#
.SYNOPSIS
Prepare the Docker maintenance drain candidate.
.DESCRIPTION
Validate offline script changes without starting maintenance or changing task states.
.PARAMETER Candidate
Request candidate output. Off by default.
.PARAMETER Review
Request review output. Off by default.
.PARAMETER Restore
Select restoration instead of forward changes. Off by default.
.EXAMPLE
.\Review-VhdxDrain.ps1 -Review
.NOTES
Name: Review-VhdxDrain.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Dependencies: PowerShell 7.5 and Docker maintenance scripts
Permissions: Read maintenance files
Inputs: Current coordinator and supporting files
Outputs: Digests, conflict information or candidate content
Logging: Standard output and PowerShell errors
ExitCodes: Success returns normally. Unhandled errors fail the invocation.
SideEffects: No deployment
Recovery: Discard the candidate and regenerate from verified inputs
#>
#requires -Version 7.5
# Generate and verify the candidate only. Never invoke the coordinator or change task states.
[CmdletBinding()]
param([switch]$Candidate,[switch]$Review,[switch]$Restore)
$ErrorActionPreference='Stop'
$root='D:\Docker\Maintenance\VHDX'
$path=Join-Path $root 'Maintain-Docker.ps1'
$core=Join-Path $root 'Maintain-Docker.Core.ps1'
$bytes=[IO.File]::ReadAllBytes($path)
$before=[Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes))
$expected=if($Restore){'DC49A1898824763D677995CB4FBF8C7221B0DC58FD657EE51E984BC0E707A03C'}else{'AC7879C2B76EF9BE2F33728E73C374EA958393525084523E574B0FBD6A2F8254'}
if($before -cne $expected -or
    (Get-FileHash -LiteralPath $core).Hash -cne '16998EA83753825D3E2807DC6A3505F71C7F3FD1373B1B6976232647F6C4A674'){
    throw 'Docker maintenance scripts differ from the reviewed pair.'
}
$body=[Text.Encoding]::UTF8.GetString($bytes)
if($Review){
    $task=Get-ScheduledTask -TaskPath '\' -TaskName 'Custom - Docker VHDX - Monthly Cleanup & Compaction'
    $next=($task|Get-ScheduledTaskInfo).NextRunTime
    if($task.State -ne 'Ready' -or !$task.Settings.Enabled -or !$next -or $next -le (Get-Date).AddMinutes(15) -or
        $task.Actions.Count -ne 1 -or $task.Principal.UserId -ne $env:USERNAME -or
        $task.Principal.RunLevel -ne 'Highest' -or $task.Principal.LogonType -ne 'Interactive' -or
        $task.Settings.ExecutionTimeLimit -ne 'PT2H' -or
        $task.Actions[0].Execute -ne 'C:\Program Files\PowerShell\7\pwsh.exe' -or
        $task.Actions[0].Arguments -cne '-NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "D:\Docker\Maintenance\VHDX\Maintain-Docker.ps1"'){
        throw 'Unexpected, busy or imminent maintenance task.'
    }
    if($Restore){return (@{Next=$next.ToString('o')}|ConvertTo-Json -Compress)}
}
if($Restore){throw 'Use Review for restore checks.'}
$checks=@'
function Get-DockerDesktopInstance($Task) {
    $exe='C:\Program Files\Docker\Docker\Docker Desktop.exe'
    if($Task.TaskPath -ne '\' -or $Task.TaskName -ne 'Docker Desktop Autostart' -or
        $Task.State -ne 'Running' -or $Task.Actions.Count -ne 1 -or
        $Task.Actions[0].Execute -ne $exe -or $Task.Actions[0].Arguments -or $Task.Actions[0].WorkingDirectory -or
        $Task.Settings.MultipleInstances -ne 'IgnoreNew' -or $Task.Principal.UserId -ne $env:USERNAME -or
        $Task.Principal.RunLevel -ne 'Limited' -or $Task.Principal.LogonType -ne 'Interactive'){
        throw 'Unexpected Docker autostart definition or state.'
    }
    $scheduler=New-Object -ComObject Schedule.Service
    $scheduler.Connect()
    $instances=$scheduler.GetFolder('\').GetTask($Task.TaskName).GetInstances(0)
    if($instances.Count -ne 1){throw 'Expected one Docker autostart instance.'}
    $instance=$instances.Item(1)
    $hostProcess=Get-Process -Id $instance.EnginePID -ErrorAction Stop
    $signature=Get-AuthenticodeSignature -LiteralPath $exe
    if($instance.State -ne 4 -or $instance.CurrentAction -ne $exe -or $hostProcess.Path -ne $exe -or
        $signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notlike 'CN=Docker Inc, *'){
        throw 'Docker Desktop host could not be verified.'
    }
    "$($instance.InstanceGuid)/$($hostProcess.Id)/$($hostProcess.StartTime.Ticks)"
}

function Get-DockerMaintenanceConflicts {
    $now=Get-Date
    foreach($name in 'Custom - Media - HEVC Unattended Coordinator','Custom - WUD - Automatic Update Coordinator V19','Custom - WUD - Managed Update Coordinator',
        'Custom - Media - HEVC Torrent Cleanup','Custom - Nextcloud Originals - External Verified Backup','Custom - PhotoPrism Backup - External Verified Snapshot'){
        $task=Get-ScheduledTask -TaskPath '\' -TaskName $name -ErrorAction Stop
        $next=($task|Get-ScheduledTaskInfo -ErrorAction Stop).NextRunTime
        if($task.State -ne 'Ready' -or !$task.Settings.Enabled -or !$next -or $next -le $now.AddHours(2) -or
            !$task.Triggers.Count -or ($task.Triggers | Where-Object {
                $_.CimClass.CimClassName -ne 'MSFT_TaskDailyTrigger' -or $_.DaysInterval -ne 1 -or
                !$_.Enabled -or $_.EndBoundary -or $_.RandomDelay -or $_.Repetition.Interval
            })){ $name }
    }
}

function Assert-DockerMaintenanceWindow {
    $conflicts=@(Get-DockerMaintenanceConflicts)
    if($conflicts.Count){throw "Maintenance overlap: $($conflicts -join ', ')"}
}
'@
$start=@'
        Assert-DockerMaintenanceWindow
        $desktop=Get-ScheduledTask -TaskName 'Docker Desktop Autostart' -TaskPath '\' -ErrorAction Stop
        $desktopIdentity=Get-DockerDesktopInstance $desktop
        Log 'Waiting for existing watchdog executions after preventing new launches.'
'@
$wait=@'
                if ($name -eq 'Docker Desktop Autostart') {
                    if ($null -eq $t -or $t.Count -ne 1 -or $t.Settings.Enabled -ne $false -or
                        (Get-DockerDesktopInstance $t) -cne $desktopIdentity) {
                        throw 'Docker autostart was re-enabled or its instance changed.'
                    }
                } elseif ($t -and $t.State -in @('Running','Queued')) { $name }
'@
$nl=if($body.Contains("`r`n")){"`r`n"}else{"`n"}
$edits=@(
    @('function Get-ActiveWatchdogs {', ($checks+$nl+$nl+'function Get-ActiveWatchdogs {')),
    @("        Log 'Waiting for existing watchdog executions after preventing new launches.'",$start),
    @('                if ($t -and $t.State -in @(''Running'',''Queued'')) { $name }',$wait),
    @('        $coreStarted=$true',('        Assert-DockerMaintenanceWindow'+$nl+'        $coreStarted=$true'))
)
foreach($edit in $edits){
    if($body.Split($edit[0]).Count -ne 2){throw 'Unexpected coordinator layout.'}
    $body=$body.Replace($edit[0],$edit[1].ReplaceLineEndings($nl))
}
$null=[scriptblock]::Create($body)
if($Candidate){return $body}
. ([scriptblock]::Create($checks))
$hostId=Get-DockerDesktopInstance (Get-ScheduledTask -TaskName 'Docker Desktop Autostart' -TaskPath '\')
if($Review){
    return (@{Next=$next.ToString('o');Candidate=[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($body))}|ConvertTo-Json -Compress)
}
[pscustomobject]@{
    Before=$before
    After=[Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($body)))
    DesktopVerified=[bool]$hostId
    Conflicts=@(Get-DockerMaintenanceConflicts)
    Status='Offline review only'
}
