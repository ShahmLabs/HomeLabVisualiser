#Requires -Version 7.4
[CmdletBinding(DefaultParameterSetName='Server')]
param(
    [Parameter(ParameterSetName='Client')][switch]$Client,
    [Parameter(ParameterSetName='Check')][switch]$Check,
    [Parameter(ParameterSetName='Server')][ValidateRange(1,480)][int]$Minutes=60
)
$ErrorActionPreference = 'Stop'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$name = 'HomelabVisualizer.Preferences.' + $identity.User.Value
$encoding = [Text.UTF8Encoding]::new($false,$true)
function Read-BrokerMessage($Connection, [int]$Timeout) {
    $buffer = [byte[]]::new(1024)
    $cancel = [Threading.CancellationTokenSource]::new($Timeout)
    try {
        $length = $Connection.ReadAsync($buffer,0,$buffer.Length,$cancel.Token).GetAwaiter().GetResult()
        if (!$length -or $length -ge $buffer.Length) { throw 'Invalid message' }
        return $encoding.GetString($buffer,0,$length)
    } finally { $cancel.Dispose() }
}
if ($Client -or $Check) {
    $connection = [IO.Pipes.NamedPipeClientStream]::new('.',$name,'InOut','Asynchronous','Identification')
    try {
        $connection.Connect(1500)
        $body = if ($Check) { 'status' } else { [Console]::In.ReadToEnd() }
        $connection.Write($encoding.GetBytes($body))
        $reply = Read-BrokerMessage $connection 80000
        $connection.Write($encoding.GetBytes('ack'))
        $reply
    } finally { $connection.Dispose() }
    return
}
if (!([Security.Principal.WindowsPrincipal]::new($identity)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Start WindowsBroker.ps1 from an administrator PowerShell 7 session.'
}
$folder = Join-Path ([Environment]::GetFolderPath('ProgramFiles')) 'HomelabVisualizer'
if (!(Test-Path -LiteralPath $folder)) { New-Item -ItemType Directory -Path $folder | Out-Null }
if ((Get-Item -LiteralPath $folder).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected linked broker folder' }
$journal = Join-Path $folder 'machine-changes.jsonl'
$allow = @{DOCKER_CLI_HINTS=@('false','true'); POWERSHELL_TELEMETRY_OPTOUT=@('0','1'); DOTNET_CLI_TELEMETRY_OPTOUT=@('0','1')}
function Write-BrokerReceipt($Plan, [string]$Outcome) {
    $record = @{utc=[DateTime]::UtcNow.ToString('o'); operator=$identity.User.Value; outcome=$Outcome
                key=$Plan.key; before=$Plan.before; after=$Plan.after; fingerprint=$Plan.fingerprint}
    [IO.File]::AppendAllText($journal, ($record | ConvertTo-Json -Compress) + [Environment]::NewLine, $encoding)
}
function Test-MachinePreference($Registry, $Key, $Value) {
    $stored = $Registry.GetValue($Key,$null,'DoNotExpandEnvironmentNames')
    if ($null -eq $stored) { return $null -eq $Value }
    return $Registry.GetValueKind($Key) -eq 'String' -and $null -ne $Value -and $stored -ceq $Value
}
function Invoke-MachinePreference([string]$Body) {
    if ($Body -ceq 'status') { return 'Ready' }
    $plan = ConvertFrom-Json -InputObject $Body -AsHashtable -Depth 3
    if ($plan -isnot [Collections.IDictionary] -or $plan.Count -ne 5 -or
        !$plan.Contains('before') -or !$plan.Contains('after') -or $plan.key -isnot [string] -or
        $plan.key -cnotin $allow.Keys -or $plan.fingerprint -isnot [string] -or
        $plan.fingerprint -cnotmatch '\A[a-f0-9]{64}\z' -or $plan.expires -isnot [long] -or
        $plan.expires -gt [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()+300) { return 'Rejected' }
    foreach ($value in $plan.before,$plan.after) {
        if ($null -ne $value -and ($value -isnot [string] -or $value -cnotin $allow[$plan.key])) { return 'Rejected' }
    }
    if ($plan.before -ceq $plan.after -or $plan.expires -le [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()) { return 'Rejected' }
    $registry = [Microsoft.Win32.Registry]::LocalMachine.OpenSubKey('SYSTEM\CurrentControlSet\Control\Session Manager\Environment',$true)
    try {
        if (!(Test-MachinePreference $registry $plan.key $plan.before)) { return 'Stale' }
        if ((Test-Path -LiteralPath $journal) -and (Select-String -LiteralPath $journal -SimpleMatch $plan.fingerprint -Quiet)) { return 'Replay' }
        $old = $plan.before ?? '(unset)'
        $new = $plan.after ?? '(unset)'
        $message = "Change machine-wide environment preference for future sessions?" + [Environment]::NewLine +
                   "$($plan.key)   $old  →  $new" + [Environment]::NewLine + "Match this fingerprint with the reviewed plan" +
                   [Environment]::NewLine + $plan.fingerprint
        $answer = (New-Object -ComObject WScript.Shell).Popup($message,60,'Homelab Visualizer · Machine approval',0x134)
        if ($answer -ne 6) { return 'Declined' }
        if ($plan.expires -le [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() -or
            !(Test-MachinePreference $registry $plan.key $plan.before)) { return 'Stale' }
        Write-BrokerReceipt $plan 'Pending'
        try {
            if ($null -eq $plan.after) { $registry.DeleteValue($plan.key) }
            else { $registry.SetValue($plan.key,$plan.after,'String') }
            $registry.Flush()
            if (!(Test-MachinePreference $registry $plan.key $plan.after)) { throw 'Readback failed' }
            Write-BrokerReceipt $plan 'Verified'
            return 'Verified'
        } catch {
            if (Test-MachinePreference $registry $plan.key $plan.after) {
                if ($null -eq $plan.before) { $registry.DeleteValue($plan.key) }
                else { $registry.SetValue($plan.key,$plan.before,'String') }
                $registry.Flush()
            }
            $outcome = if (Test-MachinePreference $registry $plan.key $plan.before) { 'Restored' } else { 'Recovery required' }
            Write-BrokerReceipt $plan $outcome
            return $outcome
        }
    } finally { $registry.Dispose() }
}
$security = [IO.Pipes.PipeSecurity]::new()
$security.SetAccessRuleProtection($true,$false)
$security.AddAccessRule([IO.Pipes.PipeAccessRule]::new([Security.Principal.SecurityIdentifier]::new('S-1-5-2'),'FullControl','Deny'))
$security.AddAccessRule([IO.Pipes.PipeAccessRule]::new($identity.User,'ReadWrite','Allow'))
$security.AddAccessRule([IO.Pipes.PipeAccessRule]::new([Security.Principal.SecurityIdentifier]::new('S-1-5-32-544'),'FullControl','Allow'))
$server = [IO.Pipes.NamedPipeServerStreamAcl]::Create($name,'InOut',1,'Message','Asynchronous',1024,1024,$security)
$limit = [Threading.CancellationTokenSource]::new([TimeSpan]::FromMinutes($Minutes))
try {
    "Waiting for local preference approvals for up to $Minutes minutes."
    while (!$limit.IsCancellationRequested) {
        try {
            $server.WaitForConnectionAsync($limit.Token).GetAwaiter().GetResult() | Out-Null
            $result = Invoke-MachinePreference (Read-BrokerMessage $server 3000)
            $server.Write($encoding.GetBytes($result))
            Read-BrokerMessage $server 2000 | Out-Null
        } catch {
            if (!$limit.IsCancellationRequested) { Write-Warning 'Preference request failed or timed out.' }
        } finally {
            if ($server.IsConnected) { $server.Disconnect() }
        }
    }
} finally { $server.Dispose(); $limit.Dispose() }
