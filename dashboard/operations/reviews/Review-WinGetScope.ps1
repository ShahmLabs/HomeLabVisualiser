<#
.SYNOPSIS
Review WinGet maintenance scope.
.DESCRIPTION
Prepare a scoped worker change and validate the approval window before deployment.
.PARAMETER Approve
Optional reviewed fingerprint.
.PARAMETER Expires
Approval expiry. Defaults to ten minutes from invocation.
.PARAMETER Rollback
Optional prior revision digest.
.PARAMETER AsJson
Emit JSON instead of the standard review.
.EXAMPLE
.\Review-WinGetScope.ps1 -AsJson
.NOTES
Name: Review-WinGetScope.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Dependencies: PowerShell 7.5 and local maintenance worker
Permissions: Maintenance account with worker access
Inputs: Maintenance worker and current configuration
Outputs: Review or applied worker change
Logging: Standard output and PowerShell errors
ExitCodes: Success returns normally. Unhandled errors fail the invocation.
SideEffects: Approved changes replace worker content
Recovery: Use the matching rollback digest and verify the restored worker
#>
#requires -Version 7.5
[CmdletBinding()]
param([string]$Approve, [datetimeoffset]$Expires=[datetimeoffset]::UtcNow.AddMinutes(10),
    [ValidatePattern('^[A-F0-9]{64}\z')][string]$Rollback, [switch]$AsJson)
$ErrorActionPreference='Stop'
$root=Join-Path $env:LOCALAPPDATA 'ShahmMaintenance'
$path=Join-Path $root 'MaintenanceWorker.ps1'
$original='178A95E4314D08332B12F29F2739D3F986E9BB1D76D97F41D3FF44CCB9092E12'
$gsudo='C:\Program Files\gsudo\Current\gsudo.exe'
$worker=if($Rollback){Join-Path $root "Backups\WinGet-$Rollback\before.ps1"}else{$path}
if((Get-FileHash -LiteralPath $worker).Hash -cne $original){throw 'Worker differs from the reviewed version'}
$body=[IO.File]::ReadAllText($worker)
$old='    $output = & winget.exe @Arguments 2>&1 | Out-String -Width 240'
$replacement=@'
    $portable = $false
    if ($Arguments.Count -ge 4 -and $Arguments[0] -eq 'upgrade' -and $Arguments[1] -eq '--id' -and
            $Arguments[2] -match '^[A-Za-z0-9][A-Za-z0-9._-]{0,99}\z' -and $Arguments[3] -eq '--exact') {
        $source = 'Microsoft.Winget.Source_8wekyb3d8bbwe'
        $key = "Software\Microsoft\Windows\CurrentVersion\Uninstall\$($Arguments[2])_$source"
        if (Test-Path -LiteralPath "HKCU:\$key") {
            $entry = Get-ItemProperty -LiteralPath "HKCU:\$key"
            $portable = $entry.WinGetPackageIdentifier -eq $Arguments[2] -and
                $entry.WinGetSourceIdentifier -eq $source -and $entry.WinGetInstallerType -eq 'portable' -and
                !(Test-Path -LiteralPath "HKLM:\$key")
        }
    }
    if ($portable) {
        Write-Log "User portable package $($Arguments[2]) scope=user"
        $exe = Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps\winget.exe'
        $output = & 'C:\Program Files\gsudo\Current\gsudo.exe' --direct --integrity Medium $exe @Arguments --scope user --source winget 2>&1 | Out-String -Width 240
    } else {
        $output = & winget.exe @Arguments 2>&1 | Out-String -Width 240
    }
'@
if($body.Split($old).Count -ne 2){throw 'Unexpected WinGet call site'}
$candidate=$body.Replace($old,$replacement.ReplaceLineEndings([Environment]::NewLine))
$null=[scriptblock]::Create($candidate)
function Get-TextHash([string]$Value) {
    [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($Value)))
}
$before=$original
$after=Get-TextHash $candidate
if($Rollback){$before,$after=$after,$before; $candidate=$body}
function Assert-WorkerReady {
    $task=Get-ScheduledTask -TaskName 'InstallUpdates' -TaskPath '\HomeLab\System\Maintenance\'
    if($task.State -ne 'Ready' -or $task.Actions.Count -ne 1 -or
        $task.Principal.UserId -ne $env:USERNAME -or $task.Principal.RunLevel -ne 'Highest' -or
        $task.Principal.LogonType -ne 'Interactive' -or $task.Actions[0].Execute -ne "$env:SystemRoot\System32\wscript.exe" -or
        $task.Actions[0].Arguments -ne '//B //Nologo "D:\Scripts\Maintenance\Start-SystemMaintenanceHidden.vbs" Updates' -or
        (Get-FileHash -LiteralPath 'D:\Scripts\Maintenance\Start-SystemMaintenanceHidden.vbs').Hash -cne 'D112137D36E89D89B873AF77F2E8B54294A45D7DC7E86747B6E85E4EC1CD8486' -or
        (Get-FileHash -LiteralPath $path).Hash -cne $before){throw 'Worker or task changed or busy'}
}
Assert-WorkerReady
$plan=[ordered]@{
    path=$path;before=$before;after=$after;rollback=$Rollback;expires=$Expires.ToString('o')
    review=(Get-FileHash -LiteralPath $PSCommandPath).Hash
    gsudo=(Get-FileHash -LiteralPath $gsudo).Hash
    launcher=(Get-FileHash -LiteralPath 'D:\Scripts\Maintenance\Start-SystemMaintenanceHidden.vbs').Hash
}
$id=Get-TextHash ($plan|ConvertTo-Json -Compress)
$dir=Join-Path $root "Backups\WinGet-$id"
if(!$Approve){
    $preview=[pscustomobject]@{Fingerprint=$id;Before=$before;After=$after}
    if($AsJson){return ($preview|ConvertTo-Json -Compress)}
    return [pscustomobject]@{Fingerprint=$id;Expires=$plan.expires;Backup=$dir;Before=$before;After=$after}
}
$remaining=($Expires-[datetimeoffset]::UtcNow).TotalSeconds
if($Approve -cne $id -or $remaining -le 0 -or $remaining -gt 600){throw 'Wrong or expired plan'}
$lock=[IO.File]::Open("$root\WinGetScope.lock",'OpenOrCreate','ReadWrite','None')
try {
$null=New-Item -ItemType Directory -Path $dir
$record=Join-Path $dir 'plan.json'
$plan.actor=[Security.Principal.WindowsIdentity]::GetCurrent().Name
$plan.appliedAt=[datetimeoffset]::UtcNow.ToString('o')
$plan.fingerprint=$id
$plan.outcome='Pending'
$plan|ConvertTo-Json|Set-Content -LiteralPath $record
$backup=Join-Path $dir 'before.ps1'
Copy-Item -LiteralPath $path -Destination $backup
$new=Join-Path $dir 'new.ps1'
[IO.File]::WriteAllText($new,$candidate)
if((Get-FileHash -LiteralPath $backup).Hash -cne $before -or (Get-FileHash -LiteralPath $new).Hash -cne $after -or
    (Get-FileHash -LiteralPath $gsudo).Hash -cne $plan.gsudo -or $Expires -le [datetimeoffset]::UtcNow){throw 'Stale plan'}
Assert-WorkerReady
$previous=Join-Path $dir 'replaced.ps1'
[IO.File]::Replace($new,$path,$previous)
try {
    if((Get-FileHash -LiteralPath $path).Hash -cne $after -or (Get-FileHash -LiteralPath $previous).Hash -cne $before){throw 'Unexpected worker version'}
    $null=[scriptblock]::Create([IO.File]::ReadAllText($path))
    $plan.outcome='File verified'
} catch {
    $plan.outcome='Recovery required'
    if((Get-FileHash -LiteralPath $path).Hash -ceq $after){
        $priorHash=(Get-FileHash -LiteralPath $previous).Hash
        [IO.File]::Replace($previous,$path,"$dir\rejected.ps1")
        if((Get-FileHash -LiteralPath $path).Hash -ceq $priorHash){$plan.outcome='Rolled back'}
    }
    throw
} finally { $plan|ConvertTo-Json|Set-Content -LiteralPath $record }
$plan.outcome
} finally { $lock.Dispose() }
