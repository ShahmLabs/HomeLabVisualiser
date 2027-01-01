param(
    [Parameter(Mandatory)][string]$Payload,
    [Parameter(Mandatory)][ValidatePattern('^[a-fA-F0-9]{64}$')][string]$InstalledHash,
    [Parameter(Mandatory)][ValidatePattern('^[a-fA-F0-9]{64}$')][string]$ReleaseHash,
    [switch]$UpdateOnly,
    [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$dir = 'C:\Program Files\HomeLab\Maintenance\Coordinator'
$live = Join-Path $dir 'HLV.Coordinator.dll'
$marker = Join-Path $dir 'wings.enabled'
$status = Join-Path $env:LOCALAPPDATA 'HomeLab\Coordinator\status.json'
$session = Get-ScheduledTask -TaskPath '\HomeLab\AI\OpenCode\' -TaskName MonitorSession
$legacy = Get-ScheduledTask -TaskPath '\HomeLab\Applications\AWAC\' -TaskName PterodactylGameMode
function Assert-Digest($path,$expected) {
    if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $expected) { throw "Unexpected digest for $path" }
}
Assert-Digest $live $InstalledHash
Assert-Digest $Payload $ReleaseHash
if ((Test-Path -LiteralPath $marker -PathType Leaf) -ne $UpdateOnly.IsPresent) { throw 'Unexpected HLV game policy ownership' }
$expectedLegacyState = if ($UpdateOnly) { 'Disabled' } else { 'Ready' }
if ($session.Actions.Count -ne 1 -or $session.Actions.Execute -ine "$dir\HLV.Coordinator.exe" -or
    $session.Actions.Arguments -cne '--with-monitor --session-owner' -or $session.State -ne 'Running' -or
    $session.Principal.RunLevel -ne 'Limited' -or $legacy.Principal.RunLevel -ne 'Limited' -or
    $legacy.Actions.Count -ne 1 -or $legacy.Actions.Execute -ine 'C:\Program Files\Python313\pythonw.exe' -or
    $legacy.Actions.Arguments -cne '-I -B "D:\Docker\Compose\pterodactyl\awac.py"' -or $legacy.State -ne $expectedLegacyState) {
    throw 'The session owner or previous game task has changed or is busy.'
}
$before = Get-Content -LiteralPath $status -Raw | ConvertFrom-Json
if ($before.gaming -or ((Get-Date).ToUniversalTime() - [datetime]$before.at).TotalSeconds -gt 180 -or
    !$before.checks.'Host/Assistant router'.Up -or !$before.checks.'Host/Windows tasks'.Up -or
    !$before.checks.'Task/Applications/AWAC/PterodactylGameMode'.Up) { throw 'Wait for a healthy, non-gaming coordinator cycle.' }
if ($CheckOnly) { 'Preflight passed'; return }
if (!([Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Approval required' }

function Stop-Owner {
    if ((Get-ScheduledTask -TaskPath $session.TaskPath -TaskName $session.TaskName).State -eq 'Ready') { return }
    Stop-ScheduledTask -InputObject $session
    for ($i=0; $i -lt 40; $i++) {
        if ((Get-ScheduledTask -TaskPath $session.TaskPath -TaskName $session.TaskName).State -eq 'Ready') { return }
        Start-Sleep -Milliseconds 500
    }
    throw 'Session owner did not stop'
}
$staged = "$live.$([guid]::NewGuid().ToString('N')).stage"
$backup = "$live.$InstalledHash.bak"
if (Test-Path -LiteralPath $backup) { throw 'Existing backup requires review' }
$disabled = $stopped = $replaced = $enabled = $false
try {
    [IO.File]::Copy($Payload,$staged,$false)
    Assert-Digest $staged $ReleaseHash
    if (!$UpdateOnly) {
        Disable-ScheduledTask -InputObject $legacy | Out-Null
        $disabled = $true
    }
    if (Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | Where-Object CommandLine -Like '*pterodactyl\awac.py*') {
        throw 'Old game task is still active'
    }
    $stopped = $true
    Stop-Owner
    Assert-Digest $live $InstalledHash
    [IO.File]::Replace($staged,$live,$backup)
    $replaced = $true
    Assert-Digest $live $ReleaseHash
    if (!$UpdateOnly) {
        [IO.File]::Open($marker,'CreateNew','Write','None').Dispose()
        $enabled = $true
    }
    $started = [datetime]::UtcNow
    Start-ScheduledTask -InputObject $session
    for ($i=0; $i -lt 60; $i++) {
        Start-Sleep -Seconds 2
        $current = Get-Content -LiteralPath $status -Raw | ConvertFrom-Json
        $wing = $current.checks.'Task/Applications/AWAC/PterodactylGameMode'
        if ([datetime]$current.at -gt $started -and $wing.Up -and $wing.Detail -like 'HLV CPU policy:*' -and
            $current.checks.'Host/AWAC residency'.Up -and $current.checks.'Host/Docker inventory'.Up) {
            'HLV policy verified'
            return
        }
    }
    throw 'No healthy HLV policy heartbeat'
} catch {
    if ($replaced) {
        Stop-Owner
        if ($enabled) { Remove-Item -LiteralPath $marker }
        Assert-Digest $backup $InstalledHash
        [IO.File]::Replace($backup,$live,"$staged.failed")
    }
    if ($disabled) { Enable-ScheduledTask -InputObject $legacy | Out-Null }
    if ($stopped) { Start-ScheduledTask -InputObject $session }
    throw
} finally {
    if (Test-Path -LiteralPath $staged) { Remove-Item -LiteralPath $staged }
}
