<#
.SYNOPSIS
Monitor the configured Windows Update policy.
.DESCRIPTION
Inspect the policy or apply a reviewed change to the protected watcher and its scheduled task.
.EXAMPLE
.\UpdateWatch.ps1 -Action Inspect
.NOTES
Name: UpdateWatch.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: PowerShell 7
Trigger: \HomeLab\Applications\HomeLabVisualiser\MonitorUpdates or dashboard action
Parameters: Action, ConfirmPlan, Expires
Dependencies: ScheduledTasks and Windows registry
Permissions: Administrator for installation and SYSTEM for scheduled checks
Inputs: Policy settings, watcher state and reviewed plan
Outputs: Policy status and task configuration
Logging: Windows registry watcher state
ExitCodes: Errors terminate the operation
SideEffects: Approved changes can register, pause or remove the scheduled check
Recovery: Inspect the policy and task before requesting another change.
#>
[CmdletBinding(SupportsShouldProcess)]
param([ValidateSet('Inspect','Enable','Pause','Remove','Check','Test')][string]$Action='Inspect',
      [string]$ConfirmPlan,[long]$Expires)
$ErrorActionPreference = 'Stop'
$expected = [ordered]@{NoAutoUpdate=0; AUOptions=3; NoAutoRebootWithLoggedOnUsers=1}
$policy = 'SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate'
$statePath = 'SOFTWARE\HomelabVisualizer\UpdateWatch'
$taskPath = '\HomeLab\Applications\HomeLabVisualiser\'
$taskName = 'MonitorUpdates'
$folder = 'C:\Program Files\HomeLab\HomeLabVisualiser\Broker'
$target = "$folder\UpdateWatch.ps1"
$program = 'C:\Program Files\PowerShell\7\pwsh.exe'
$arguments = '-NoLogo -NoProfile -NonInteractive -File "'+$target+'" -Action Check'
$machine = [Microsoft.Win32.Registry]::LocalMachine

function Read-UpdateValues($root) {
    $key = $root.OpenSubKey("$policy\AU")
    try {
        $values = [ordered]@{}
        foreach ($name in $expected.Keys) {
            $value = if ($key) { $key.GetValue($name,$null,'DoNotExpandEnvironmentNames') }
            $values[$name] = if ($null -eq $value) { 'Missing' } elseif ($value -is [int]) { $value } else { 'Unexpected type' }
        }
        return $values
    } finally { if ($key) { $key.Dispose() } }
}

function Get-UpdateConflict {
    $version = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
    if ($version.InstallationType -ne 'Client' -or [int]$version.CurrentBuildNumber -lt 22000) { return 'Review Windows version' }
    $au = $machine.OpenSubKey("$policy\AU")
    if ($au) {
        try {
            if ($au.GetValue('AlwaysAutoRebootAtScheduledTime') -or $au.GetValue('UseWUServer')) { return 'Managed update or restart deadline' }
        } finally { $au.Dispose() }
    }
    $wu = $machine.OpenSubKey($policy)
    $managed = $machine.OpenSubKey('SOFTWARE\Microsoft\PolicyManager\current\device\Update')
    try {
        if ($wu -and ($wu.GetValue('WUServer') -or $wu.GetValue('SetComplianceDeadline') -or
            $wu.GetValue('SetAutoRestartDeadline') -or $wu.GetValue('AlwaysAutoRebootAtScheduledTime'))) { return 'Managed update or restart deadline' }
        if ($managed -and ($managed.GetValueNames() -match 'AllowAutoUpdate|Deadline|Restart')) { return 'Device update policy' }
    } finally {
        if ($wu) { $wu.Dispose() }
        if ($managed) { $managed.Dispose() }
    }
    if ((Get-CimInstance Win32_ComputerSystem -Property PartOfDomain).PartOfDomain) { return 'Domain management' }
}

function Get-UpdateStatus($root) {
    $values = Read-UpdateValues $root
    $drift = @($expected.Keys | Where-Object { $values[$_] -isnot [int] -or $values[$_] -ne $expected[$_] })
    $state = $root.OpenSubKey($statePath)
    try {
        $mode = if ($state) { $state.GetValue('Mode','Unknown') } else { 'Off' }
        $last = if ($state) { $state.GetValue('Checked',0) } else { 0 }
        $report = [ordered]@{ mode=$mode; values=$values; drift=$drift; checked=$last }
        if ($state) {
            $report.reason = $state.GetValue('Reason','')
            $report.history = @($state.GetValue('History',@()) | ForEach-Object { $_ | ConvertFrom-Json -AsHashtable })
        }
        if ($mode -eq 'Enabled' -and [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()-$last -gt 1800) { $report.mode='Overdue' }
        return $report
    } finally { if ($state) { $state.Dispose() } }
}

function Invoke-UpdateCheck($root,$state,[long]$now,[string]$conflict) {
    if ($state.GetValue('Mode') -ne 'Enabled') { return }
    $state.SetValue('Checked',$now,'QWord')
    $before = Read-UpdateValues $root
    $changes = @($expected.Keys | Where-Object { $before[$_] -isnot [int] -or $before[$_] -ne $expected[$_] })
    if (!$changes.Count -and !$conflict) {
        $state.DeleteValue('Pending',$false)
        return
    }
    $signature = $before | ConvertTo-Json -Compress
    if (!$conflict -and $signature -cne $state.GetValue('Pending')) {
        $state.SetValue('Pending',$signature)
        $state.SetValue('Since',$now,'QWord')
        return
    }
    if (!$conflict -and $now-$state.GetValue('Since',$now) -lt 120) { return }
    if ($before.Values -contains 'Unexpected type') { $conflict='Unexpected registry type' }
    if ($now-$state.GetValue('Restored',0) -lt 86400) { $conflict='Repeated policy change within 24 hours' }
    $state.SetValue('Mode','Suspended')
    $state.SetValue('Reason','Interrupted check')
    $outcome = $conflict
    if (!$conflict) {
        $written = @()
        $key = $root.CreateSubKey("$policy\AU")
        try {
            foreach ($name in $changes) {
                if ($state.GetValue('Mode') -ne 'Suspended' -or $before[$name] -cne (Read-UpdateValues $root)[$name]) { throw 'Changed during review' }
                $key.SetValue($name,$expected[$name],'DWord')
                $written += $name
            }
            if ((Get-UpdateStatus $root).drift.Count) { throw 'Verification failed' }
            $outcome = 'Restored'
        } catch {
            foreach ($name in $written) {
                if ($key.GetValue($name) -ne $expected[$name]) { continue }
                if ($before[$name] -eq 'Missing') { $key.DeleteValue($name,$false) }
                else { $key.SetValue($name,$before[$name],'DWord') }
            }
            $outcome = if (((Read-UpdateValues $root) | ConvertTo-Json -Compress) -ceq $signature) { 'Rolled back' } else { 'Inspect partial rollback' }
        } finally { $key.Dispose() }
    }
    $entry = [ordered]@{at=$now;approved=$state.GetValue('Approved',$now);approval=$state.GetValue('Approval','');before=$before;after=(Read-UpdateValues $root);outcome=$outcome}
    $history = @($state.GetValue('History',@())) + @(($entry | ConvertTo-Json -Compress))
    $state.SetValue('History',[string[]]@($history | Select-Object -Last 32),'MultiString')
    $state.DeleteValue('Pending',$false)
    if ($outcome -eq 'Restored') {
        $state.SetValue('Restored',$now,'QWord')
        $state.SetValue('Reason','')
        $state.SetValue('Mode','Enabled')
    } else { $state.SetValue('Reason',$outcome) }
}

if ($Action -eq 'Test') {
    $user = [Microsoft.Win32.Registry]::CurrentUser
    $path = 'Software\HomelabVisualizer-Test-'+[guid]::NewGuid().ToString('N')
    $scratch = $user.CreateSubKey($path)
    try {
        $state = $scratch.CreateSubKey($statePath)
        $au = $scratch.CreateSubKey("$policy\AU")
        $au.SetValue('AUOptions',4)
        $au.SetValue('KeepMe',7)
        $state.SetValue('Mode','Paused')
        Invoke-UpdateCheck $scratch $state 100000 ''
        if ($state.GetValue('Checked') -or $au.GetValue('AUOptions') -ne 4) { throw 'Pause failed' }
        $state.SetValue('Mode','Enabled')
        Invoke-UpdateCheck $scratch $state 100010 ''
        Invoke-UpdateCheck $scratch $state 100020 ''
        if ($au.GetValue('AUOptions') -ne 4) { throw 'Debounce failed' }
        Invoke-UpdateCheck $scratch $state 100200 ''
        Invoke-UpdateCheck $scratch $state 100400 ''
        $report = Get-UpdateStatus $scratch
        if ($report.drift.Count -or $report.history.Count -ne 1 -or $au.GetValue('KeepMe') -ne 7) { throw 'Restoration failed' }
        $au.DeleteValue('NoAutoUpdate')
        Invoke-UpdateCheck $scratch $state 100600 ''
        Invoke-UpdateCheck $scratch $state 100800 ''
        if ($state.GetValue('Mode') -ne 'Suspended' -or $null -ne $au.GetValue('NoAutoUpdate')) { throw 'Conflict handling failed' }
        $state.SetValue('Mode','Enabled')
        Invoke-UpdateCheck $scratch $state 200000 'Managed update or restart deadline'
        if ($state.GetValue('Mode') -ne 'Suspended' -or $null -ne $au.GetValue('NoAutoUpdate')) { throw 'Management check failed' }
        'Isolated policy checks passed'
    } finally {
        if ($au) { $au.Dispose() }
        if ($state) { $state.Dispose() }
        $scratch.Dispose()
        $user.DeleteSubKeyTree($path)
    }
    return
}

if ($Action -eq 'Inspect') {
    $report = Get-UpdateStatus $machine
    $report.restartPending = Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired'
    $report.conflict = Get-UpdateConflict
    return $report
}

if ($Action -eq 'Check') {
    if ($PSCommandPath -ne $target -or ![Security.Principal.WindowsIdentity]::GetCurrent().IsSystem) { throw 'Protected watcher only.' }
    $state = $machine.OpenSubKey($statePath,$true)
    if (!$state) { throw 'Watcher unavailable.' }
    try {
        if ($state.GetValue('Hash') -cne (Get-FileHash -LiteralPath $target).Hash) { throw 'Watcher version mismatch.' }
        $conflict = Get-UpdateConflict
        if (!$conflict -and (Get-Process -Name sfc,dism,TiWorker,TrustedInstaller -ErrorAction SilentlyContinue)) { return }
        Invoke-UpdateCheck $machine $state ([DateTimeOffset]::UtcNow.ToUnixTimeSeconds()) $conflict
    } finally { $state.Dispose() }
    return
}

$hash = (Get-FileHash -LiteralPath $PSCommandPath).Hash
$current = Get-UpdateStatus $machine
$conflict = Get-UpdateConflict
if ($Action -eq 'Enable' -and $conflict) { throw $conflict }
$now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
if (!$ConfirmPlan) { $Expires = $now+300 }
if ($Expires -le $now -or $Expires -gt $now+300) { throw 'Preview expired. Review again.' }
$plan = [ordered]@{expires=$Expires;action=$Action;computer=$env:COMPUTERNAME;file=$target;sha256=$hash;task=($taskPath+$taskName)
    mode=$current.mode;before=$current.values;policy="$policy\AU";desired=$expected;intervalMinutes=10
    rollback='Pause or remove enforcement. Existing Windows policy values stay in place.'}
$body = $plan | ConvertTo-Json -Compress
$fingerprint = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($body)))
if (!$ConfirmPlan) { [ordered]@{plan=$plan;fingerprint=$fingerprint} | ConvertTo-Json -Depth 5 -Compress; return }
if ($ConfirmPlan -cne $fingerprint) { throw 'Plan changed. Preview again.' }
if (!$PSCmdlet.ShouldProcess($taskName,"$Action $fingerprint")) { return }
if (!([Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Apply the reviewed fingerprint in administrator PowerShell 7.'
}
foreach ($path in 'C:\Program Files','C:\Program Files\HomeLab','C:\Program Files\HomeLab\HomeLabVisualiser',$folder,$target) {
    if ((Test-Path -LiteralPath $path) -and ((Get-Item -LiteralPath $path -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Unexpected link in installation path.'
    }
}
function Assert-ProtectedPath([string]$path) {
    $acl = Get-Acl -LiteralPath $path
    $trusted = @('S-1-5-18','S-1-5-32-544','S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464')
    if ($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -notin $trusted) { throw 'Unexpected owner.' }
    foreach ($rule in $acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])) {
        if ($rule.AccessControlType -eq 'Allow' -and $rule.IdentityReference.Value -notin $trusted -and
            !($rule.PropagationFlags -band [Security.AccessControl.PropagationFlags]::InheritOnly) -and
            ($rule.FileSystemRights -band [Security.AccessControl.FileSystemRights]'Write,Delete,DeleteSubdirectoriesAndFiles,ChangePermissions,TakeOwnership')) {
            throw 'Unexpected installation rights.'
        }
    }
}
foreach ($path in $folder,$target) {
    if (Test-Path -LiteralPath $path) { Assert-ProtectedPath $path }
}
if ((Test-Path -LiteralPath $target) -and (Get-FileHash -LiteralPath $target).Hash -cne $hash) { throw 'Protected watcher differs.' }
$task = Get-ScheduledTask -TaskPath $taskPath | Where-Object TaskName -eq $taskName
if ($task -and ($task.Description -cne "Homelab Visualizer $hash" -or @($task.Actions).Count -ne 1 -or
    $task.Actions[0].Execute -ne $program -or $task.Actions[0].Arguments -cne $arguments)) { throw 'Unexpected task owner or action.' }
if ($task.State -eq 'Running') { throw 'Wait for the active check to finish.' }
$state = $machine.CreateSubKey($statePath)
try {
    $state.SetValue('Mode','Paused')
    if ($Action -eq 'Remove') {
        if ($task) { Unregister-ScheduledTask -InputObject $task -Confirm:$false }
        if (Test-Path -LiteralPath $target) { Remove-Item -LiteralPath $target }
        $state.SetValue('Reason','')
        $state.SetValue('Mode','Off')
    } elseif ($Action -eq 'Pause') {
        if ($task) { $null = Disable-ScheduledTask -InputObject $task }
        $state.SetValue('Reason','')
    } else {
        if (!$task) {
            [void][IO.Directory]::CreateDirectory($folder)
            Assert-ProtectedPath $folder
            if (!(Test-Path -LiteralPath $target)) { [IO.File]::Copy($PSCommandPath,$target,$false) }
            Assert-ProtectedPath $target
            if ((Get-FileHash -LiteralPath $target).Hash -cne $hash) { throw 'Protected copy mismatch.' }
            $run = New-ScheduledTaskAction -Execute $program -Argument $arguments -WorkingDirectory $folder
            $boot = New-ScheduledTaskTrigger -AtStartup
            $timer = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 10)
            $options = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 2) -MultipleInstances IgnoreNew
            $null = Register-ScheduledTask -TaskName $taskName -TaskPath $taskPath -Action $run -Trigger @($boot,$timer) -Settings $options -User SYSTEM -Description "Homelab Visualizer $hash"
        } else { $null = Enable-ScheduledTask -InputObject $task }
        $readback = Get-ScheduledTask -TaskName $taskName -TaskPath $taskPath
        if ($readback.Principal.UserId -notin ('SYSTEM','S-1-5-18','NT AUTHORITY\SYSTEM') -or
            $readback.Actions[0].Execute -ne $program -or $readback.Actions[0].WorkingDirectory -ne $folder -or
            $readback.Triggers.Repetition.Interval -notcontains 'PT10M' -or
            $readback.Actions[0].Arguments -cne $arguments -or $readback.State -eq 'Disabled' -or
            $readback.Triggers.Count -ne 2 -or (Get-FileHash -LiteralPath $target).Hash -cne $hash) { throw 'Task registration mismatch.' }
        $state.SetValue('Hash',$hash)
        $state.SetValue('Approved',$now,'QWord')
        $state.SetValue('Approval',$fingerprint)
        $state.DeleteValue('Pending',$false)
        $state.SetValue('Reason','')
        $state.SetValue('Checked',[DateTimeOffset]::UtcNow.ToUnixTimeSeconds(),'QWord')
        $state.SetValue('Mode','Enabled')
    }
} finally { $state.Dispose() }
Get-UpdateStatus $machine
