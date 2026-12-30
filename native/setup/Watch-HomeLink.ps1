param([switch]$Check)

# Independent check for the session owner. Keep the old task path for its Kuma history.
$ErrorActionPreference = 'Stop'
$dir = "$env:ProgramFiles\HomeLab\MonitorRemote"
$runtime = "$env:LOCALAPPDATA\HomeLab\Coordinator"
$coordinator = "$runtime\host\HLV.Coordinator.exe"
$sessionHost = "$env:ProgramFiles\HomeLab\Maintenance\Coordinator\HLV.Coordinator.exe"
$logs = 'D:\AI\MonitorRemote\logs'
if (!$Check) { [void][IO.Directory]::CreateDirectory($logs) }
$state = "$logs\health.json"
$history = "$logs\transitions.jsonl"
$now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
$session = [Diagnostics.Process]::GetCurrentProcess().SessionId

function Get-SessionTask {
    $scheduler = New-Object -ComObject Schedule.Service
    $scheduler.Connect()
    $task = $scheduler.GetFolder('\HomeLab\AI\OpenCode').GetTask('MonitorSession')
    $actions = $task.Definition.Actions
    if ($actions.Count -ne 1 -or $actions.Item(1).Type -ne 0 -or
        $actions.Item(1).Path -ine $sessionHost -or $actions.Item(1).Arguments -cne '--with-monitor --session-owner') {
        throw 'Unexpected HLV session action'
    }
    return $task
}

function Get-RecoveryAction($Task, [int]$Attempts) {
    if (!$Task.Enabled) { return 'session disabled' }
    if ($Task.State -ne 3) { return 'session pending' }
    if ($Attempts -ge 3) { return 'retry limit' }
    return 'start'
}

function ConvertFrom-MonitorState([string]$json) {
    try { $record = $json | ConvertFrom-Json }
    catch [ArgumentException] { return }
    if ($record.tries -isnot [array]) { return }
    foreach ($stamp in $record.tries) {
        if ($stamp -isnot [long] -or $stamp -gt $now) { return }
    }
    return $record
}
function Get-MonitorHost {
    Get-Process -Name HLV.Coordinator -ErrorAction SilentlyContinue | Where-Object {
        $_.SessionId -eq $session -and ($_.Path -eq $coordinator -or $_.Path -eq $sessionHost) -and
            ($_.CommandLine -match '(?:^|\s)"?--with-monitor"?(?:\s|$)')
    }
}
function Test-MonitorRoute([string]$uri) {
    try {
        $r = Invoke-WebRequest $uri -NoProxy -MaximumRedirection 0 -TimeoutSec 4 -SkipHttpErrorCheck
        return $r.StatusCode -eq 401
    } catch { return $false }
}
function Get-MonitorStatusState($Response) {
    if ($Response.StatusCode -in 401,403) { return 'auth failed' }
    if ($Response.StatusCode -ne 200) { return 'status unavailable' }
    try { $status = ConvertFrom-Json -InputObject $Response.Content -NoEnumerate -AsHashtable -ErrorAction Stop }
    catch { return 'invalid status' }
    if ($status -isnot [System.Collections.IDictionary] -or $status.power -isnot [string] -or $status.power -cnotin 'on','off','dim','unknown' -or
        $status.version -isnot [long] -or $status.version -lt 0 -or $status.changes -isnot [array]) {
        return 'invalid status'
    }
    return 'ready'
}
$guard = [IO.File]::Open("$logs\watch.lock",'OpenOrCreate','ReadWrite','None')
try {
    $prior = $null
    if (Test-Path $state) {
        $prior = ConvertFrom-MonitorState (Get-Content $state -Raw)
    }
    if ($null -eq $prior -and (Test-Path $history)) {
        $rows = @(Get-Content $history -Tail 4)
        for ($i = $rows.Count - 1; $i -ge 0; $i--) {
            $prior = ConvertFrom-MonitorState $rows[$i]
            if ($null -ne $prior) { break }
        }
    }
    $tries = @($prior.tries | Where-Object { $_ -gt ($now - 1800) })
    $action = 'none'
    $hostState = 'missing'
    $processes = @(Get-MonitorHost)
    if (!$processes.Count -and !$Check) {
        # A collision on the display port must not block recovery of the rest of HLV.
        try {
            $owner = Get-SessionTask
            $hostState = Get-RecoveryAction $owner $tries.Count
            if ($hostState -eq 'start') {
                $tries += $now
                $action = 'start'
                [void]$owner.Run($null)
                Start-Sleep -Seconds 2
                $processes = @(Get-MonitorHost)
            }
        } catch { $hostState = 'start failed' }
    }
    if ($processes.Count -gt 1) { $hostState='duplicate' }
    elseif ($processes.Count -eq 1) {
        $hostState = 'unresponsive'
        # Query just the listener without importing the full NetTCPIP module on every check.
        $owner = Get-CimInstance -Namespace root/StandardCimv2 -ClassName MSFT_NetTCPConnection -Filter "State=2 AND LocalAddress='127.0.0.1' AND LocalPort=28896" -ErrorAction SilentlyContinue
        if ($owner -and $owner.OwningProcess -ne $processes[0].Id) { $hostState='port conflict' }
        elseif ($owner -and (Test-MonitorRoute 'http://127.0.0.1:28896/status')) {
            $hostState = 'auth failed'
            try {
                $key = (Get-Content "$dir\remote.key" -Raw).Trim()
                $hostState = 'status unavailable'
                $r = Invoke-WebRequest http://127.0.0.1:28896/status -SkipHttpErrorCheck -Headers @{Authorization="Bearer $key"} -TimeoutSec 4 -NoProxy -MaximumRedirection 0
                $hostState = Get-MonitorStatusState $r
            } catch { }
        }
    }
    $route = 'unchecked'
    if ($hostState -eq 'ready') {
        $route = 'missing host'
        $monitorHost = (Get-Content -LiteralPath "$PSScriptRoot\display-host.txt" -Raw -ErrorAction SilentlyContinue)?.Trim()
        if ($monitorHost -and $monitorHost -match '^[a-zA-Z0-9.-]+$') {
            $route = if (Test-MonitorRoute "https://$($monitorHost):9446/home-link/display/status") { 'reachable' }
                     else { 'unreachable' }
        }
    }
    if ($Check) {
        [void](Get-SessionTask)
        if ($hostState -ne 'ready' -or $route -ne 'reachable') { throw "Home Link $hostState. Route $route." }
        return
    }
    $entry = [ordered]@{time=$now; local=$hostState; route=$route; action=$action; tries=$tries; pid=@($processes.Id)}
    $entry | ConvertTo-Json | Set-Content "$state.tmp"
    Move-Item -LiteralPath "$state.tmp" -Destination $state -Force
    if ($hostState -ne $prior.local -or $route -ne $prior.route -or $action -ne 'none') {
        if ((Test-Path $history) -and (Get-Item $history).Length -gt 512KB) {
            Move-Item -LiteralPath $history -Destination "$history.1" -Force
        }
        $entry | ConvertTo-Json -Compress | Add-Content $history
        if ($prior -or $hostState -ne 'ready' -or $route -ne 'reachable') {
            Add-Type -AssemblyName System.Windows.Forms
            $icon = [Windows.Forms.NotifyIcon]::new()
            try {
                $icon.Icon = [Drawing.SystemIcons]::Information
                $icon.Visible = $true
                $message = "Host $hostState. Tailscale $route."
                if ($action -eq 'start') { $message = "Host restart attempted. $message" }
                $icon.ShowBalloonTip(7000,'Home Link',$message,[Windows.Forms.ToolTipIcon]::Info)
                Start-Sleep -Seconds 8
            } finally { $icon.Dispose() }
        }
    }
    if ($hostState -ne 'ready' -or $route -ne 'reachable') { exit 1 }
} finally { $guard.Dispose() }
