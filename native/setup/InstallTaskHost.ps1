[CmdletBinding()]
param([switch]$Check,[switch]$FinishSession)
$ErrorActionPreference = 'Stop'
$source = Join-Path $PSScriptRoot 'HLV.TaskHost.exe'
$directory = 'C:\Program Files\HomeLab\Maintenance'
$launcher = Join-Path $directory 'HLV.TaskHost.exe'
$digest = 'E255EC27ED871F85E70C5B7188D150B4622E8F9923ADEA44C346C61B78C125B5'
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
$sessionDir = Join-Path $directory 'Coordinator'
$owner = Join-Path $sessionDir 'HLV.Coordinator.exe'
$sessionArgs = '--with-monitor --session-owner'
$sessionPath = '\HomeLab\AI\OpenCode\'
$startup = Join-Path ([Environment]::GetFolderPath('Startup')) 'MonitorRemote.lnk'
$runtime = Join-Path $env:LOCALAPPDATA 'HomeLab\Coordinator'
$saved = Join-Path $runtime 'before-session.lnk'
if (Test-Path -LiteralPath $startup) {
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut($startup)
    if ($link.TargetPath -ine (Join-Path $runtime 'host\HLV.Coordinator.exe') -or $link.Arguments -cne '--with-monitor' -or
        (Test-Path -LiteralPath $saved)) { throw 'Display startup shortcut changed since staging.' }
}
if ($FinishSession) {
    $task = Get-ScheduledTask -TaskPath $sessionPath -TaskName MonitorSession
    if ($task.Actions.Count -ne 1 -or $task.Actions[0].Execute -ine $owner -or $task.Actions[0].Arguments -cne $sessionArgs -or
        !$task.Settings.Enabled -or !(Test-Path -LiteralPath $owner)) { throw 'The session coordinator is not registered.' }
    if (Test-Path -LiteralPath $startup) { [IO.File]::Move($startup,$saved) }
    return
}
if ((Test-Path -LiteralPath $sessionDir) -and ((Get-Item -LiteralPath $sessionDir).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
    throw 'Unexpected link at coordinator destination.'
}
$adapter = 'C:\Program Files\HomeLab\AWAC\Controller\state\Manage-AwacGamingPressure.py'
$python = 'C:\Program Files\HomeLab\AWAC\Runtime\Scripts\python.exe'
if ((Get-FileHash -LiteralPath $adapter).Hash -cne 'E107D1C8C4067B08443297445F6AE03A4F4E38ECE10FA1293545136246565CD7' -or
    (Get-FileHash -LiteralPath $python).Hash -cne '4E67D9E9A3673AA7B6219F1280D5EC3F1B6C0D5BD98EA8688C72D0CB7582D664' -or
    (Get-FileHash -LiteralPath (Join-Path $PSScriptRoot 'GpuPolicy.py')).Hash -cne 'EF1B4E36D16E2635E8509402DA6DA3E4C13FAB324B153FE663845C2ACD0E3081') {
    throw 'GPU policy or controller dependencies changed since staging.'
}
$services = @{
    'Assistant.Router.exe' = '0A556292B3D3D24B3E49862CAE8996B188046F0DA94FF8DED1D36B3CCAC493FA'
    'HomeLink.Gateway.exe' = 'D3565587C052DC8544E5E06FE4628E86C45D0005A42BC23B7A7382C748C7809F'
}
foreach ($file in $services.Keys) {
    $path = Join-Path $PSScriptRoot $file
    if ((Get-FileHash -LiteralPath $path).Hash -cne $services[$file]) { throw "Unexpected service host $file." }
    if ($Check -and !([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
            [Security.Principal.WindowsBuiltInRole]::Administrator)) {
        $info = [Diagnostics.ProcessStartInfo]::new($path,'--check')
        $info.UseShellExecute = $false
        $info.CreateNoWindow = $true
        $process = [Diagnostics.Process]::Start($info)
        if (!$process.WaitForExit(15000)) { $process.Kill(); throw "Service host check timed out for $file." }
        if ($process.ExitCode -ne 0) { throw "Service host check failed for $file." }
    }
}
$files = 'GpuPolicy.py','HLV.Coordinator.exe','HLV.Coordinator.dll','HLV.Coordinator.runtimeconfig.json','HLV.Coordinator.deps.json'
$files += $services.Keys
foreach ($file in $files) {
    $installed = Join-Path $sessionDir $file
    if ((Test-Path -LiteralPath $installed) -and ((Get-FileHash -LiteralPath $installed).Hash -cne
        (Get-FileHash -LiteralPath (Join-Path $PSScriptRoot $file)).Hash)) { throw "Different coordinator release found at $installed." }
}
$prism = Get-ScheduledTask -TaskPath '\HomeLab\Monitoring\' -TaskName RecoverPrism
if ($prism.Actions.Count -ne 1 -or $prism.Actions[0].Execute -ine (Join-Path $env:LOCALAPPDATA 'Prism-Recovery\Watch-Prism.exe') -or
    $prism.Actions[0].Arguments -or $prism.Principal.RunLevel -ne 'Limited' -or $prism.Principal.UserId -ine [Environment]::UserName) {
    throw 'Prism task changed since staging.'
}
if (!(Select-String -LiteralPath 'D:\AI\OpenCode\Workspace\watchdog\Watch-OpenCode.ps1' -SimpleMatch '[switch]$SinglePass' -Quiet)) {
    throw 'Missing OpenCode single-pass helper.'
}
$cachePath = '\HomeLab\Applications\AWAC\'
$worker = Join-Path $env:LOCALAPPDATA 'AWAC\MemoryPressure\Invoke-AwacMemoryRelief.ps1'
if ((Get-FileHash -LiteralPath $worker).Hash -cne '639AA4CBDB72E9B5C3AE180FB73F4324C2EDD479EE515EDFD730E976ECB0DB2A') {
    throw 'The cache relief worker changed since staging.'
}
$demandArgs = '-I -S -B -c "import subprocess as s,sys;sys.exit(s.call(sys.argv[1:],creationflags=s.CREATE_NO_WINDOW))" ' +
    '"C:\Program Files\PowerShell\7\pwsh.exe" -NoProfile -NonInteractive -WindowStyle Hidden -File "' + $worker + '" -OnDemand'
$dockerWorker = Join-Path $env:LOCALAPPDATA 'HomelabVisualizer\DockerCache-D1EC1F4AD8D0.ps1'
if ((Get-FileHash -LiteralPath $dockerWorker).Hash -cne 'D1EC1F4AD8D02BC79C5518F7C077D4394751C60716BC43843AF174847EADBB3B') {
    throw 'The Docker cache worker changed since staging.'
}
$dockerArgs = '-I -S -B -c "import sys,subprocess as s;sys.exit(s.call(sys.argv[1:],creationflags=s.CREATE_NO_WINDOW))" ' +
    '"C:\Program Files\PowerShell\7\pwsh.exe" -NoLogo -NoProfile -NonInteractive -File "' + $dockerWorker + '" -Run'
$assistantPath = '\HomeLab\Applications\Assistant\'
$venv = 'D:\Projects\LabMCP\.venv\Scripts\pythonw.exe'
$jobs = @(
    @{Name='StartRouter';Path=$assistantPath;Mode='';Service='Assistant.Router.exe';Old=$venv;Args='-B D:\Projects\Assistant\router.py'}
    @{Name='StartGateway';Path=$assistantPath;Mode='';Service='HomeLink.Gateway.exe';Old=$venv;Args='-B D:\Projects\Assistant\gateway.pyw'}
    @{Name='ReleaseGamingMemory';Path=$cachePath;Mode='gaming';Old='C:\Windows\System32\wscript.exe';Args='//B //NoLogo "C:\Program Files\HomeLab\AWAC\Controller\Run-AwacMemoryReliefHidden.vbs" gaming'}
    @{Name='RefreshDockerCache';Path='\HomeLab\Applications\HomeLabVisualiser\';Mode='--docker-cache';Old='C:\Program Files\Python313\pythonw.exe';Args=$dockerArgs}
    @{Name='ReleaseCacheMemory';Path=$cachePath;Mode='--cache';Old='C:\Windows\System32\wscript.exe';Args='//B //NoLogo "C:\Program Files\HomeLab\AWAC\Controller\Run-AwacMemoryReliefHidden.vbs" cache'}
    @{Name='ReleaseCacheMemoryOnDemand';Path=$cachePath;Mode='--cache-demand';Old='C:\Program Files\Python313\pythonw.exe';Args=$demandArgs}
    @{Name='CheckTrayStartup';Path='\HomeLab\System\Startup\';Mode='tray';Old='C:\Program Files\PowerShell\7\pwsh.exe';Args='-NoProfile -NonInteractive -WindowStyle Hidden -File "D:\Projects\Assistant\tray-startup.ps1"'}
    @{Name='CheckHealth';Path='\HomeLab\Applications\Assistant\';Mode='health';Old='C:\Windows\System32\wscript.exe';Args='//B //NoLogo D:\Projects\Assistant\monitor.vbs'}
    @{Name='CompactVirtualDisk';Path='\HomeLab\Docker\Maintenance\';Mode='compact';Old='C:\Program Files\PowerShell\7\pwsh.exe';Args='-NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "D:\Docker\Maintenance\VHDX\Maintain-Docker.ps1"'}
    @{Name='MonitorSession';Path=$sessionPath;Mode=$sessionArgs;Old='C:\Windows\System32\wscript.exe';Args='//B //NoLogo "D:\AI\OpenCode\Workspace\Start-OpenCodeWatchdog.vbs"'}
)
$pending = foreach ($job in $jobs) {
    $task = Get-ScheduledTask -TaskPath $job.Path -TaskName $job.Name
    $old = $task.Actions[0]
    $level = if ($job.Mode -in 'compact','gaming') { 'Highest' } else { 'Limited' }
    if ($task.Actions.Count -ne 1 -or $task.Principal.RunLevel -ne $level -or $task.Principal.LogonType -ne 'Interactive' -or
        $task.Principal.UserId -ine [Environment]::UserName) { throw "Unexpected account or actions for $($job.Name)." }
    if ($job.Mode -eq 'gaming' -and (!$task.Settings.Enabled -or $task.Settings.MultipleInstances -ne 'IgnoreNew' -or
        $task.Settings.ExecutionTimeLimit -ne 'PT2M' -or $task.Triggers.Count -ne 1 -or !$task.Triggers[0].Enabled -or
        $task.Triggers[0].Repetition.Interval -ne 'PT2M')) { throw 'Unexpected gaming task policy.' }
    if ($job.Service -and (!$task.Settings.Enabled -or $task.Settings.MultipleInstances -ne 'IgnoreNew' -or
        $task.Settings.ExecutionTimeLimit -ne 'PT0S' -or $task.Triggers.Count -ne 2 -or
        $old.WorkingDirectory -ine 'D:\AI\Assistant' -or $task.Settings.RestartCount -lt 1)) {
        throw "Unexpected service policy for $($job.Name)."
    }
    $job.Exe = if ($job.Service) { Join-Path $sessionDir $job.Service }
               elseif ($job.Mode.StartsWith('--')) { $owner }
               else { $launcher }
    if ($job.Name -eq 'MonitorSession' -and (!$task.Settings.Enabled -or $task.Triggers.Count -ne 1 -or
        $task.Triggers[0].CimClass.CimClassName -ne 'MSFT_TaskLogonTrigger' -or $task.Settings.ExecutionTimeLimit -ne 'PT0S' -or
        $task.Settings.MultipleInstances -ne 'IgnoreNew' -or $task.Settings.RestartCount -lt 1)) { throw 'Unexpected session startup policy.' }
    if ($old.Execute -ieq $job.Exe -and [string]$old.Arguments -ceq $job.Mode) { continue }
    if ($old.Execute -ine $job.Old -or $old.Arguments -cne $job.Args) { throw "The action for $($job.Name) changed since staging." }
    if ($job.Mode -eq 'compact' -and $task.State -ne 'Ready') { throw 'Disk maintenance is busy or disabled.' }
    $settings = @{Execute=$job.Exe}
    if ($job.Mode) { $settings.Argument = $job.Mode }
    if ($job.Name -eq 'MonitorSession') { $settings.WorkingDirectory = $sessionDir }
    elseif ($old.WorkingDirectory) { $settings.WorkingDirectory = $old.WorkingDirectory }
    $job.Action = New-ScheduledTaskAction @settings
    $job.Original = $old
    $job
}
if ($Check) { return }
if (!(Test-Path -LiteralPath $launcher)) { [IO.File]::Copy($source,$launcher,$false) }
[void][IO.Directory]::CreateDirectory($sessionDir)
foreach ($file in $files) {
    $installed = Join-Path $sessionDir $file
    if (!(Test-Path -LiteralPath $installed)) { [IO.File]::Copy((Join-Path $PSScriptRoot $file),$installed,$false) }
    if ((Get-FileHash -LiteralPath $installed).Hash -cne (Get-FileHash -LiteralPath (Join-Path $PSScriptRoot $file)).Hash) {
        throw "Coordinator file verification failed for $file."
    }
}
$applied = @()
try {
    foreach ($job in $pending) {
        Set-ScheduledTask -TaskPath $job.Path -TaskName $job.Name -Action $job.Action | Out-Null
        $applied += $job
        $task = Get-ScheduledTask -TaskPath $job.Path -TaskName $job.Name
        if ($task.Actions.Count -ne 1 -or $task.Actions[0].Execute -ine $job.Exe -or [string]$task.Actions[0].Arguments -cne $job.Mode) {
            throw "Task verification failed for $($job.Name)."
        }
    }
    if ($prism.Settings.Enabled) {
        Disable-ScheduledTask -InputObject $prism | Out-Null
        if ((Get-ScheduledTask -TaskPath $prism.TaskPath -TaskName RecoverPrism).Settings.Enabled) { throw 'Prism handoff failed.' }
    }
} catch {
    if ($prism.Settings.Enabled) { Enable-ScheduledTask -TaskPath $prism.TaskPath -TaskName RecoverPrism -ErrorAction Continue | Out-Null }
    foreach ($job in $applied) {
        Set-ScheduledTask -TaskPath $job.Path -TaskName $job.Name -Action $job.Original -ErrorAction Continue | Out-Null
    }
    throw
}
