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
$expected=if($Restore){'70CD58D53CC139933A308650703505FBF70C0E25C3B203C6C05394B80DC95187'}else{'DC49A1898824763D677995CB4FBF8C7221B0DC58FD657EE51E984BC0E707A03C'}
if($before -cne $expected -or
    (Get-FileHash -LiteralPath $core).Hash -cne '16998EA83753825D3E2807DC6A3505F71C7F3FD1373B1B6976232647F6C4A674'){
    throw 'Docker maintenance scripts differ from the reviewed pair.'
}
$body=[Text.Encoding]::UTF8.GetString($bytes)
if($Review){
    $task=Get-ScheduledTask -TaskPath '\HomeLab\Docker\Maintenance\' -TaskName 'CompactVirtualDisk'
    $next=($task|Get-ScheduledTaskInfo).NextRunTime
    $action=$task.Actions[0]
    $hostPath='C:\Program Files\HomeLab\Maintenance\HLV.TaskHost.exe'
    $namedHost=$action.Execute -ieq $hostPath -and $action.Arguments -ceq 'compact' -and
        (Get-FileHash -LiteralPath $hostPath).Hash -ceq '6024F0CCA57DB7B0A599B1C17119D637EDB17E521DF046AFBBA231AA5629DA51'
    $original=$action.Execute -ieq 'C:\Program Files\PowerShell\7\pwsh.exe' -and
        $action.Arguments -ceq '-NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "D:\Docker\Maintenance\VHDX\Maintain-Docker.ps1"'
    if($task.State -ne 'Ready' -or !$task.Settings.Enabled -or !$next -or $next -le (Get-Date).AddMinutes(15) -or
        $task.Actions.Count -ne 1 -or $task.Principal.UserId -ne $env:USERNAME -or
        $task.Principal.RunLevel -ne 'Highest' -or $task.Principal.LogonType -ne 'Interactive' -or
        $task.Settings.ExecutionTimeLimit -ne 'PT2H' -or
        !($original -or $namedHost)){
        throw 'Unexpected, busy or imminent maintenance task.'
    }
    if($Restore){return (@{Next=$next.ToString('o')}|ConvertTo-Json -Compress)}
}
if($Restore){throw 'Use Review for restore checks.'}
# The approved coordinator already verifies Docker Desktop and schedule overlap.
# Only change task addressing and the HEVC drain check.
$tasks = @{
    'Custom - Docker Network - Recovery Watchdog' = '\HomeLab\Docker\Networking\RecoverNetwork'
    'Docker Shared Network Guard' = '\HomeLab\Docker\Networking\MaintainSharedNetwork'
    'Shahm Docker Boot Watchdog' = '\HomeLab\Docker\MonitorBoot'
    'Custom - Media - HEVC Unattended Coordinator' = '\HomeLab\Media\HEVC\CoordinateEncoding'
    'Custom - Media - HEVC Torrent Cleanup' = '\HomeLab\Media\HEVC\CleanTorrents'
    'Custom - WUD - Automatic Update Coordinator V19' = '\HomeLab\Docker\WUD\CoordinateAutomaticUpdates'
    'Custom - WUD - Managed Update Coordinator' = '\HomeLab\Docker\WUD\CoordinateManagedUpdates'
    'Custom - Nextcloud Originals - External Verified Backup' = '\HomeLab\Services\Nextcloud\BackupOriginals'
    'Custom - PhotoPrism Backup - External Verified Snapshot' = '\HomeLab\Services\PhotoPrism\BackupSnapshot'
    'Custom - AWAC - Controller' = '\HomeLab\Applications\AWAC\StartController'
    'Custom - Ollama - 4B Residency Guard' = '\HomeLab\AI\Ollama\Monitor4BResidency'
    'Custom - Ollama - Inference Readiness' = '\HomeLab\AI\Ollama\VerifyInferenceReadiness'
    'Custom - Kuma - Host and Docker Health Collector' = '\HomeLab\Monitoring\Kuma\CollectHealth'
}
$body=$body.Replace("-TaskName 'Custom - AWAC - Controller'", "-TaskPath '\HomeLab\Applications\AWAC\' -TaskName 'StartController'")
foreach($entry in $tasks.GetEnumerator()){
    $body=$body.Replace("'$($entry.Key)'","'$($entry.Value)'")
}
$body=$body.Replace("-TaskPath '\' -TaskName `$name",'-TaskName $name')
$body=$body -creplace '-TaskName (\$(?:name|Name|n))\b', '-TaskPath (Get-MaintenanceTaskFolder $1) -TaskName ($1.Split(''\'')[-1])'
$helpers=@'
function Get-MaintenanceTaskFolder([string]$Name) {
    if (!$Name.Contains('\')) { return '\' }
    $Name.Substring(0,$Name.LastIndexOf('\')+1)
}

function Test-ExternalDrain {
    (Test-Path -LiteralPath 'D:\Services\HEVC\State\MaintenanceDrain.request.json' -ErrorAction Stop) -or
        (Test-Path -LiteralPath 'D:\Docker\Automation\Media-HEVC-Worker\maintenance-drain.request.json' -ErrorAction Stop)
}

'@
$body=$body.Replace("    `$drain='D:\Docker\Automation\Media-HEVC-Worker\maintenance-drain.request.json'",'')
$body=$body.Replace('Test-Path -LiteralPath $drain','Test-ExternalDrain')
$body=$body.Replace("Test-Path -LiteralPath 'D:\Docker\Automation\Media-HEVC-Worker\maintenance-drain.request.json'",'Test-ExternalDrain')
$body=$body.Replace('function Get-DockerDesktopInstance', $helpers.ReplaceLineEndings("`r`n")+"`r`nfunction Get-DockerDesktopInstance")
$header=@'
<#
.SYNOPSIS
Coordinate Docker disk maintenance and restore the previously running services.
.DESCRIPTION
Check competing schedules, pause watchdogs, verify Desktop identity and call the maintenance core.
.PARAMETER DryRun
Check the core without pausing watchdogs or compacting storage.
.EXAMPLE
.\Maintain-Docker.ps1 -DryRun
.NOTES
Name: Maintain-Docker.ps1
Component: Docker
Maintainer: HomeLab
Execution: Elevated PowerShell 7
Trigger: \HomeLab\Docker\Maintenance\CompactVirtualDisk
Dependencies: ScheduledTasks, Docker Desktop and Maintain-Docker.Core.ps1
Permissions: Administrator running as the Docker Desktop user
Inputs: Task state, maintenance windows, model residency and HEVC drain requests
Outputs: Maintenance result and recovery status
Logging: coordination.log
ExitCodes: 0 on success, nonzero on failed checks, maintenance or recovery
SideEffects: Live runs interrupt Docker and can compact its virtual disk
Recovery: Review the coordination log, watchdog state and service health before retrying.
#>
'@
$body=$header.ReplaceLineEndings("`r`n")+"`r`n"+$body
$null=[scriptblock]::Create($body)
if($Candidate){return $body}
# Load only the inspection functions. Never evaluate the coordinator's main block.
$start=$body.IndexOf('function Get-MaintenanceTaskFolder')
$end=$body.IndexOf('function Get-ActiveWatchdogs')
if($start -lt 0 -or $end -le $start){throw 'Unexpected coordinator layout.'}
. ([scriptblock]::Create($body.Substring($start,$end-$start)))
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
