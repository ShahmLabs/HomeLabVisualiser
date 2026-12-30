[CmdletBinding()]
param([switch]$Check)
$ErrorActionPreference = 'Stop'
$source = Join-Path $PSScriptRoot 'HLV.TaskHost.exe'
$directory = 'C:\Program Files\HomeLab\Maintenance'
$launcher = Join-Path $directory 'HLV.TaskHost.exe'
$digest = '6024F0CCA57DB7B0A599B1C17119D637EDB17E521DF046AFBBA231AA5629DA51'
foreach ($folder in 'C:\Program Files','C:\Program Files\HomeLab',$directory) {
    if ((Get-Item -LiteralPath $folder).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Unexpected link in $folder" }
}
if ((Get-FileHash -LiteralPath $source).Hash -cne $digest) { throw 'Unexpected task host release.' }
if (Test-Path -LiteralPath $launcher) {
    if (((Get-Item -LiteralPath $launcher).Attributes -band [IO.FileAttributes]::ReparsePoint) -or
        (Get-FileHash -LiteralPath $launcher).Hash -cne $digest) { throw 'An unrelated or newer task host is installed.' }
}
if ((Get-FileHash -LiteralPath 'D:\Docker\Maintenance\VHDX\Maintain-Docker.ps1').Hash -cne 'B0C110B71F5EBA41BD5715EF15C48E7A31009515C255CFA64B66D8925656D828' -or
    (Get-FileHash -LiteralPath 'D:\Docker\Maintenance\VHDX\Maintain-Docker.Core.ps1').Hash -cne '16998EA83753825D3E2807DC6A3505F71C7F3FD1373B1B6976232647F6C4A674') {
    throw 'The disk maintenance scripts changed since staging.'
}
$jobs = @(
    @{Name='CheckTrayStartup';Path='\HomeLab\System\Startup\';Mode='tray';Old='C:\Program Files\PowerShell\7\pwsh.exe';Args='-NoProfile -NonInteractive -WindowStyle Hidden -File "D:\Projects\Assistant\tray-startup.ps1"'}
    @{Name='CheckHealth';Path='\HomeLab\Applications\Assistant\';Mode='health';Old='C:\Windows\System32\wscript.exe';Args='//B //NoLogo D:\Projects\Assistant\monitor.vbs'}
    @{Name='CompactVirtualDisk';Path='\HomeLab\Docker\Maintenance\';Mode='compact';Old='C:\Program Files\PowerShell\7\pwsh.exe';Args='-NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "D:\Docker\Maintenance\VHDX\Maintain-Docker.ps1"'}
)
$pending = foreach ($job in $jobs) {
    $task = Get-ScheduledTask -TaskPath $job.Path -TaskName $job.Name
    $old = $task.Actions[0]
    $level = if ($job.Mode -eq 'compact') { 'Highest' } else { 'Limited' }
    if ($task.Actions.Count -ne 1 -or $task.Principal.RunLevel -ne $level -or $task.Principal.LogonType -ne 'Interactive' -or
        $task.Principal.UserId -ine [Environment]::UserName) { throw "Unexpected account or actions for $($job.Name)." }
    if ($old.Execute -ieq $launcher -and $old.Arguments -ceq $job.Mode) { continue }
    if ($old.Execute -ine $job.Old -or $old.Arguments -cne $job.Args) { throw "The action for $($job.Name) changed since staging." }
    if ($job.Mode -eq 'compact' -and $task.State -ne 'Ready') { throw 'Disk maintenance is busy or disabled.' }
    $settings = @{Execute=$launcher;Argument=$job.Mode}
    if ($old.WorkingDirectory) { $settings.WorkingDirectory = $old.WorkingDirectory }
    $job.Action = New-ScheduledTaskAction @settings
    $job.Original = $old
    $job
}
if ($Check) { return }
if (!(Test-Path -LiteralPath $launcher)) { [IO.File]::Copy($source,$launcher,$false) }
$applied = @()
try {
    foreach ($job in $pending) {
        Set-ScheduledTask -TaskPath $job.Path -TaskName $job.Name -Action $job.Action | Out-Null
        $applied += $job
        $task = Get-ScheduledTask -TaskPath $job.Path -TaskName $job.Name
        if ($task.Actions.Count -ne 1 -or $task.Actions[0].Execute -ine $launcher -or $task.Actions[0].Arguments -cne $job.Mode) {
            throw "Task verification failed for $($job.Name)."
        }
    }
} catch {
    foreach ($job in $applied) {
        Set-ScheduledTask -TaskPath $job.Path -TaskName $job.Name -Action $job.Original -ErrorAction Continue | Out-Null
    }
    throw
}
