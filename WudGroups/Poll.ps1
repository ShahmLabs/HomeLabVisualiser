<#
.SYNOPSIS
Claim fresh WUD dashboard requests and record their outcomes.
.DESCRIPTION
Claim pending requests and pass each valid request to the V19 runner before recording its result.
.EXAMPLE
Get-Help .\Poll.ps1 -Full
.NOTES
Name: Poll.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Scheduled
Trigger: ProcessDashboardRequests
Parameters: None. The scheduled task supplies the execution context.
Dependencies: PowerShell 7.5 and WUD
Permissions: Deployment account with access to the protected service files
Inputs: Request files and V19 runner
Outputs: Claimed files and dashboard replies
Logging: V19 report and worker output
ExitCodes: Returns normally on success. Errors stop the caller.
SideEffects: Moves requests and may start an approved deployment.
Recovery: Check the V19 report and receipt before resubmitting.
#>
#requires -Version 7.5
$ErrorActionPreference = 'Stop'
$bridge = Join-Path (Split-Path $PSScriptRoot) 'manual-bridge'
foreach ($file in Get-ChildItem -LiteralPath "$bridge\requests" -Filter '*.wud' -File) {
    $id = $file.BaseName
    if ($id -cnotmatch '^[a-f0-9]{32}$' -or $file.Length -gt 8192 -or $file.LinkType) { continue }
    $claim = "$bridge\claims\$id.wud"
    [IO.File]::Move($file.FullName,$claim)
    $status = 'Rejected'
    try {
        if ($file.LastWriteTimeUtc -gt [datetime]::UtcNow.AddSeconds(-120)) {
            $status = 'FailedOrUncertain'
            & "$PSHOME\pwsh.exe" -NoProfile -NonInteractive -File "$PSScriptRoot\Invoke-WUDV19Automatic.ps1" -DashboardId $id -Apply -ConfirmNoConcurrentMaintenance
            if ($LASTEXITCODE -eq 0) { $status = 'Healthy' }
        }
    } finally {
        $reply = "$bridge\responses\$id.wud"
        [IO.File]::WriteAllText("$reply.tmp",(@{id=$id;status=$status;stage='Dashboard';reasonCode='ReviewV19Report'}|ConvertTo-Json -Compress))
        [IO.File]::Move("$reply.tmp",$reply)
    }
}
