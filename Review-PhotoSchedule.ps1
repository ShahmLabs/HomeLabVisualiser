<#
.SYNOPSIS
Review daily PhotoPrism recovery verification.
.DESCRIPTION
Prepare the proposed interactive schedule and validate approval before registering it.
.PARAMETER Approve
Optional schedule fingerprint. Omit for review.
.EXAMPLE
.\Review-PhotoSchedule.ps1
.NOTES
Name: Review-PhotoSchedule.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Dependencies: PowerShell 7.5, Task Scheduler and installed recovery checker
Permissions: Interactive installation owner
Inputs: Recovery checker and current task registration
Outputs: Preview or registered verification task
Logging: Standard output and PowerShell errors
ExitCodes: Success returns normally. Unhandled errors fail the invocation.
SideEffects: May register a daily task
Recovery: Remove only the registration created for this checker
#>
#Requires -Version 7.5
[CmdletBinding()]
param([string]$Approve)
$ErrorActionPreference='Stop'
$root=Join-Path $env:LOCALAPPDATA 'HomelabVisualizer'
$state=Get-Content -LiteralPath (Join-Path $root 'installation.json') -Raw -ErrorAction Stop | ConvertFrom-Json -AsHashtable
if ($state.active -notmatch '^release-[A-F0-9]{16}$') { throw 'Invalid installation' }
$releaseRoot = if ($state.active -in $state.programReleases) { 'C:\Program Files\HomeLab\HomeLabVisualiser\Application' } else { $root }
$release=Join-Path $releaseRoot $state.active
$script=Join-Path $release 'Test-PhotoRecovery.py'
$python=Join-Path $root 'mcp-runtime\Scripts\pythonw.exe'
foreach ($file in 'Test-PhotoRecovery.py','Backup.ps1','settings.py','discovery.py','verification.py') {
    if ((Get-FileHash -LiteralPath (Join-Path $release $file) -ErrorAction Stop).Hash -cne $state.releases[$state.active][$file]) {
        throw "Installed file changed: $file"
    }
}
$targets=& (Join-Path $release 'Backup.ps1') -Targets -PhotoRecovery | ConvertFrom-Json
$dest=@($targets | Where-Object { $_.folder -eq 'F:\Backups\PhotoPrism\Full' -and $null -ne $_.dockerDisk -and $_.disk -ne $_.dockerDisk })
if ($dest.Count -ne 1 -or $dest[0].id -cnotmatch '^[A-F0-9]{64}$') { throw 'Recovery disk unavailable' }
$disk=$dest[0].id
$taskPath='\HomeLab\Applications\HomeLabVisualiser\'
$taskName='VerifyPhotoPrismRecovery'
$owner=[Security.Principal.WindowsIdentity]::GetCurrent().Name
$action=New-ScheduledTaskAction -Execute $python -Argument ('-B "' + $script + '" --nightly '+$disk)
$principal=New-ScheduledTaskPrincipal -UserId $owner -LogonType Interactive -RunLevel Limited
$trigger=New-ScheduledTaskTrigger -Daily -At '00:35'
$options=New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 2)
$job=New-ScheduledTask -Action $action -Trigger $trigger -Settings $options -Principal $principal -Description 'HomeLabVisualiser | Test-PhotoRecovery.py | Daily 00:35 as signed-in owner | Verify Nextcloud files and PhotoPrism recovery before rotation | Requires Docker Desktop | Check Task Scheduler history and retain the prior pair on failure.'
if (Get-ScheduledTask -TaskName $taskName -TaskPath $taskPath -ErrorAction SilentlyContinue) { throw 'A task already exists. No change made.' }
$plan=[ordered]@{
    task=$taskPath+$taskName; user=$owner; daily='00:35'; scope='Interactive, limited, catch up missed starts'
    folder=$dest[0].folder; disk=$disk; script=$script; scriptHash=$state.releases[$state.active]['Test-PhotoRecovery.py']
    python=$python; pythonHash=(Get-FileHash -LiteralPath $python).Hash
    originals='F:\Backups\Nextcloud-Originals'; firstRun='Start immediately'; keep=1
    rotation='Remove the prior archive and older verified Nextcloud snapshots after checking the new pair'
}
$json=$plan | ConvertTo-Json -Compress
$fingerprint=[Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($json)))
$json
if (!$Approve) { "Review fingerprint $fingerprint"; return }
if ($Approve -cne $fingerprint) { throw 'Review the current schedule first' }
Register-ScheduledTask -TaskName $taskName -TaskPath $taskPath -InputObject $job | Out-Null
$readback=Get-ScheduledTask -TaskName $taskName -TaskPath $taskPath
if ($readback.Actions.Count -ne 1 -or $readback.Actions[0].Execute -ne $python -or
    $readback.Actions[0].Arguments -cne $action.Arguments -or $readback.Principal.RunLevel -ne 'Limited' -or
    $readback.Principal.LogonType -ne 'Interactive' -or $readback.Triggers.Count -ne 1 -or
    $readback.Triggers[0].StartBoundary -notmatch 'T00:35:00' -or $readback.Triggers[0].DaysInterval -ne 1) {
    throw 'Inspect registered task before running. Readback mismatch.'
}
Start-ScheduledTask -InputObject $readback
