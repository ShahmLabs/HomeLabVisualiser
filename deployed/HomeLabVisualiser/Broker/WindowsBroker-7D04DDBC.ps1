<#
.SYNOPSIS
Handle reviewed Windows administration requests.
.DESCRIPTION
Serve a time-limited session and verify the requested operation before applying changes.
.EXAMPLE
Get-Help .\WindowsBroker.ps1 -Full
.NOTES
Name: WindowsBroker.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: PowerShell 7.4 or later
Trigger: Dashboard or MCP operator request
Parameters: Client, Check, Startup, Everything, Search, EndSession, Minutes, SingleAction
Dependencies: Local Windows services, registry and named pipes
Permissions: Standard client and elevated broker
Inputs: Validated local requests and current system settings
Outputs: Operation result or session status
Logging: machine-changes.jsonl in the broker directory
ExitCodes: Errors terminate the operation
SideEffects: Approved requests can modify services and machine settings
Recovery: Check the broker journal and current settings before retrying.
#>
#Requires -Version 7.4
[CmdletBinding(DefaultParameterSetName='Server')]
param(
    [Parameter(ParameterSetName='Client')][switch]$Client,
    [Parameter(ParameterSetName='Check')][switch]$Check,
    [Parameter(ParameterSetName='Startup')][switch]$Startup,
    [Parameter(ParameterSetName='Startup')][switch]$Everything,
    [Parameter(ParameterSetName='Startup')][switch]$Search,
    [Parameter(ParameterSetName='End')][switch]$EndSession,
    [Parameter(ParameterSetName='Server')][ValidateRange(1,60)][int]$Minutes=60,
    [Parameter(ParameterSetName='Server')][switch]$SingleAction
)
$ErrorActionPreference = 'Stop'
$startedAt = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$name = 'HomelabVisualizer.Preferences.' + $identity.User.Value
$encoding = [Text.UTF8Encoding]::new($false,$true)
$startupTasks = @{
    steam = @{title='Steam'; publisher='Valve Corp.'; delay='PT1M'; arguments='-silent'
              path=Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'Steam\steam.exe'}
    toolbox = @{title='JetBrains Toolbox'; publisher='JetBrains s.r.o.'; delay='PT2M'; arguments='--minimize'
                path=Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'JetBrains\Toolbox\bin\jetbrains-toolbox.exe'}
}
function Get-EverythingService {
    $service = Get-CimInstance Win32_Service -Filter "Name='Everything'"
    $path = 'C:\Program Files\Everything\Everything.exe'
    $config = Get-ItemProperty -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Services\Everything'
    if ($service.Name -cne 'Everything' -or $service.StartMode -ne 'Auto' -or $service.StartName -ne 'LocalSystem' -or
        $service.ServiceType -ne 'Own Process' -or $service.PathName -cne ('"'+$path+'" -svc') -or
        $config.ImagePath -cne $service.PathName -or $config.Type -ne 16 -or $config.Start -ne 2 -or
        $config.ObjectName -ne 'LocalSystem' -or $service.State -notin 'Running','Stopped' -or
        ($service.State -eq 'Running' -and !$service.AcceptStop) -or
        (Get-Service -Name Everything -ErrorAction Stop).DependentServices.Count) { throw 'Unsupported Everything service' }
    foreach ($entry in 'C:\Program Files','C:\Program Files\Everything',$path) {
        if ((Get-Item -LiteralPath $entry).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected service link' }
    }
    $signature = Get-AuthenticodeSignature -LiteralPath $path
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.GetNameInfo('SimpleName',$false) -cne 'voidtools PTY LTD') {
        throw 'Unexpected Everything publisher'
    }
    @{name='Everything'; path=$path; state=$service.State; pid=$service.ProcessId; binding=(Get-FileHash -LiteralPath $path).Hash}
}
function Get-SearchService {
    $service = Get-CimInstance Win32_Service -Filter "Name='WSearch'"
    $path = 'C:\Windows\System32\SearchIndexer.exe'
    $config = Get-ItemProperty -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Services\WSearch'
    if ($service.Name -cne 'WSearch' -or $service.StartMode -ne 'Auto' -or $service.StartName -ne 'LocalSystem' -or
        $service.ServiceType -ne 'Own Process' -or $service.PathName -ne "$path /Embedding" -or
        $config.ImagePath -ne $service.PathName -or $config.Type -ne 16 -or $config.Start -ne 2 -or
        $config.ObjectName -ne 'LocalSystem' -or $service.State -notin 'Running','Stopped' -or
        ($service.State -eq 'Running' -and !$service.AcceptStop) -or
        ((Get-Service -Name WSearch -ErrorAction Stop).DependentServices | Where-Object Status -ne 'Stopped')) {
        throw 'Unsupported Windows Search configuration or active dependents'
    }
    foreach ($entry in 'C:\Windows','C:\Windows\System32',$path) {
        if ((Get-Item -LiteralPath $entry).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected service link' }
    }
    $signature = Get-AuthenticodeSignature -LiteralPath $path
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.GetNameInfo('SimpleName',$false) -cne 'Microsoft Windows') {
        throw 'Unexpected SearchIndexer publisher'
    }
    @{name='WSearch'; path=$path; state=$service.State; pid=$service.ProcessId; binding=(Get-FileHash -LiteralPath $path).Hash}
}
function Get-JellyfinDelay {
    $service = Get-CimInstance Win32_Service -Filter "Name='JellyfinServer'"
    $root = 'HKLM:\SYSTEM\CurrentControlSet\Services\JellyfinServer'
    $config = Get-ItemProperty -LiteralPath $root
    $app = Get-ItemProperty -LiteralPath "$root\Parameters"
    $folder = 'C:\Program Files\Jellyfin\Server'
    if ($service.Name -cne 'JellyfinServer' -or $service.StartMode -ne 'Auto' -or
        $service.ServiceType -ne 'Own Process' -or $service.StartName -ne 'NT Authority\NetworkService' -or
        $service.PathName -ne ('"' + $folder + '\nssm.exe"') -or $config.Start -ne 2 -or
        $config.Group -or $config.DependOnService -or $config.DependOnGroup -or
        (Get-Service -Name JellyfinServer).DependentServices.Count -ne 0 -or
        $config.DelayedAutoStart -notin 0,1 -or $service.DelayedAutoStart -isnot [bool] -or
        $service.DelayedAutoStart -ne [bool]$config.DelayedAutoStart -or
        $app.Application -ne "$folder\jellyfin.exe" -or $app.AppDirectory -ne $folder -or
        $app.AppParameters -cne '--service --datadir "D:\Services\Jellyfin\Data"') { throw 'Unsupported Jellyfin service' }
    $build = @{
        'nssm.exe'='EEE9C44C29C2BE011F1F1E43BB8C3FCA888CB81053022EC5A0060035DE16D848'
        'jellyfin.exe'='921EA7E511B514708B8FEEBD4CDC09AC8FBFE1F70A326416206422B3A0F3C7F6'
    }
    foreach ($exe in $build.Keys) {
        $file = Get-Item -LiteralPath "$folder\$exe" -Force
        for ($part = $file; $part; $part = $part -is [IO.FileInfo] ? $part.Directory : $part.Parent) {
            if ($part.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Linked application' }
        }
        if ($file.Length -gt 128MB -or (Get-FileHash -LiteralPath $file.FullName).Hash -ne $build[$exe]) {
            throw 'Unreviewed Jellyfin build'
        }
    }
    $body = $service.Name,$service.PathName,$service.StartName,$app.Application,$app.AppParameters,
            $build['nssm.exe'],$build['jellyfin.exe'] -join '|'
    $binding = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($encoding.GetBytes($body)))
    @{key='jellyfinDelay'; title='Jellyfin boot delay'; name=$service.Name; binding=$binding
      enabled=$service.DelayedAutoStart; pid=$service.ProcessId; idle=($service.State -in 'Running','Stopped'); state=$service.State
      delay='Next boot'; publisher='Jellyfin 12.4.0'; path=$app.Application}
}
function Get-WudSchedule {
    $title = 'Custom - WUD - Automatic Update Coordinator V19'
    $scheduler = New-Object -ComObject Schedule.Service
    $scheduler.Connect()
    $root = $scheduler.GetFolder('\')
    $task = $root.GetTask($title)
    $acl = $task.GetSecurityDescriptor(7)
    if (!$acl) { throw 'Missing WUD permissions.' }
    # Registration can echo the ACL in XML. Only normalize an exact copy of the live descriptor.
    $echo = "    <SecurityDescriptor>$acl</SecurityDescriptor>" + [Environment]::NewLine
    $xml = $task.Xml.Replace($echo,'')
    $early = @('07:12:00','19:12:00')
    $late = @('10:32:30','22:32:30')
    $shifted = $xml.Contains('T10:32:30+03:00')
    $original = $xml
    $candidate = $xml
    $clear = $true
    $now = [DateTimeOffset]::Now
    if ($now.Offset.TotalHours -ne 3) { throw 'Review the local time zone.' }
    for ($i=0;$i -lt 2;$i++) {
        $original = $original.Replace($late[$i],$early[$i])
        $candidate = $candidate.Replace($early[$i],$late[$i])
        foreach ($clock in $early[$i],$late[$i]) {
            if ([Math]::Abs(($now.TimeOfDay-[TimeSpan]::Parse($clock)).TotalMinutes) -lt 20) { $clear = $false }
        }
    }
    if ($shifted) { $candidate = $original }
    # Bind the complete registered XML, allowing only this user's SID and one exact pair of times.
    $normalized = $original.Replace($identity.User.Value,'USER')
    $digest = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($encoding.GetBytes($normalized)))
    $runner = 'D:\Docker\Maintenance\WUD-Custom-Updates\V19-Automatic\Invoke-WUDV19Automatic.ps1'
    $runnerHash = (Get-FileHash -LiteralPath $runner).Hash
    if ($digest -cne '59296F1E2BAE2266A9BB12787B8C84F4D4FC96F74D2E5C76651F35BE02364B02' -or
        $task.Path -cne ('\'+$title) -or ([xml]$xml).Task.Principals.Principal.UserId -cne $identity.User.Value -or
        $runnerHash -cnotin @('B3EF06E5AE2FFBAC73B15E1CAF92CA7589E1CE9ED49DEE71530FF66700B44B27',
            '3154ABC86DB4A9638D608FF8FAF7AFFD7217574B10B74AE48A2C3F6CD3327774',
            '2C560A55E27D69B62D61F0AE2139A1F1714106328E9028778A88A01B1A370E9A',
            '3B69DCB6C06B0B16CD26B39488C407BA8078150A032362DB567C36CD37615E1A',
            '1CECE9FA23DA6124BDBAD2CAD1706061DAF15FEB0B4B401ED347A5A9238B7D76')) {
        throw 'Unrecognized WUD schedule or runner.'
    }
    $times = $shifted ? $late : $early
    if (!$xml.Contains('T'+$times[0]+'+03:00') -or !$xml.Contains('T'+$times[1]+'+03:00')) { throw 'Mixed WUD schedule.' }
    $binding = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($encoding.GetBytes($original+'|'+$acl)))
    $next = @($times | ForEach-Object {
        $at = $now.Date.Add([TimeSpan]::Parse($_))
        if ($at -le $now.DateTime) { $at = $at.AddDays(1) }
        $at
    } | Sort-Object)[0]
    $idle = $clear -and $task.State -eq 3 -and !$task.GetInstances(0).Count
    @{key='wudLater'; title='WUD automatic updates'; name=$title; binding=$binding; enabled=$shifted
      requiresGuard=($runnerHash -ceq '1CECE9FA23DA6124BDBAD2CAD1706061DAF15FEB0B4B401ED347A5A9238B7D76')
      requiresRpPolicy=($runnerHash -ceq '3B69DCB6C06B0B16CD26B39488C407BA8078150A032362DB567C36CD37615E1A')
      requiresRelayProbe=($runnerHash -ceq '2C560A55E27D69B62D61F0AE2139A1F1714106328E9028778A88A01B1A370E9A')
      requiresRunner27=($runnerHash -ceq '3154ABC86DB4A9638D608FF8FAF7AFFD7217574B10B74AE48A2C3F6CD3327774')
      idle=$idle; state=($idle ? 'Ready' : 'Busy or near trigger'); delay=($times -join ' / ')
      publisher='WUD V19'; path=$runner; nextMatches=($task.NextRunTime -eq $next)
      task=@{root=$root;xml=$xml;candidate=$candidate;acl=$acl}}
}
function Get-StartupSetting([string]$Key) {
    if ($Key -ceq 'wudLater') { return Get-WudSchedule }
    if ($Key -ceq 'jellyfinDelay') { return Get-JellyfinDelay }
    $rule = $startupTasks[$Key]
    $name = 'Custom - Startup - ' + $rule.title
    $scheduler = New-Object -ComObject Schedule.Service
    $scheduler.Connect()
    $task = $scheduler.GetFolder('\').GetTask($name)
    $definition = $task.Definition
    $xml = [xml]$task.Xml
    $trigger = $definition.Triggers.Item(1)
    $action = $definition.Actions.Item(1)
    if ($task.Path -cne ('\' + $name) -or $xml.Task.version -ne '1.3' -or
        $xml.Task.Principals.Principal.UserId -ne $identity.User.Value -or
        $definition.Principal.RunLevel -ne 0 -or $definition.Principal.LogonType -ne 3 -or
        $definition.Settings.Hidden -or $definition.Settings.StartWhenAvailable -or
        $definition.Settings.DeleteExpiredTaskAfter -or $definition.Settings.MultipleInstances -ne 2 -or
        $definition.Triggers.Count -ne 1 -or $trigger.Type -ne 9 -or !$trigger.Enabled -or
        $trigger.UserId -ne $identity.Name -or $trigger.Delay -cne $rule.delay -or
        $trigger.Repetition.Interval -or $trigger.StartBoundary -or $trigger.EndBoundary -or
        $definition.Actions.Count -ne 1 -or $action.Type -ne 0 -or $action.Path -ne $rule.path -or
        $action.Arguments -cne $rule.arguments -or $action.WorkingDirectory) { throw 'Unsupported task identity' }
    $file = Get-Item -LiteralPath $rule.path -Force
    if ($file.Length -gt 128MB) { throw 'Unexpected executable size' }
    for ($part = $file; $part; $part = $part -is [IO.FileInfo] ? $part.Directory : $part.Parent) {
        if ($part.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Linked application' }
    }
    $hash = (Get-FileHash -LiteralPath $rule.path).Hash
    $sig = Get-AuthenticodeSignature -LiteralPath $rule.path
    if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.GetNameInfo('SimpleName',$false) -cne $rule.publisher -or
        $hash -ne (Get-FileHash -LiteralPath $rule.path).Hash) { throw 'Unverified application' }
    # Remove only the flag being changed. All other task XML, ACL and binary must match after a toggle.
    $flag = $xml.Task.Settings.SelectSingleNode("*[local-name()='Enabled']")
    if ($flag) { [void]$flag.ParentNode.RemoveChild($flag) }
    $body = $xml.OuterXml + '|' + $task.GetSecurityDescriptor(7) + '|' + $hash
    $binding = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($encoding.GetBytes($body)))
    $enabled = [bool]$task.Enabled
    $state = $task.State
    $idle = $state -eq ($enabled ? 3 : 1) -and $task.GetInstances(0).Count -eq 0
    if ($definition.Settings.Enabled -ne $enabled) { throw 'Inconsistent setting' }
    @{key=$Key; title=$rule.title; name=$name; binding=$binding; enabled=$enabled; idle=$idle
      delay=$rule.delay; publisher=$rule.publisher; path=$rule.path; task=$task}
}
function Read-BrokerMessage($Connection, [int]$Timeout, [int]$Limit=1024) {
    $buffer = [byte[]]::new($Limit)
    $cancel = [Threading.CancellationTokenSource]::new($Timeout)
    try {
        $length = $Connection.ReadAsync($buffer,0,$buffer.Length,$cancel.Token).GetAwaiter().GetResult()
        if (!$length -or $length -ge $buffer.Length) { throw 'Invalid message' }
        return $encoding.GetString($buffer,0,$length)
    } finally { $cancel.Dispose() }
}
if ($Startup) {
    $rows = if ($Search) { Get-SearchService } elseif ($Everything) { Get-EverythingService } else {
        foreach ($key in @($startupTasks.Keys | Sort-Object) + 'jellyfinDelay' + 'wudLater') {
            try {
                $item = Get-StartupSetting $key
                $item.Remove('task')
                $item
            } catch {
                $title = $key -ceq 'jellyfinDelay' ? 'Jellyfin boot delay' : $key -ceq 'wudLater' ? 'WUD automatic updates' : $startupTasks[$key].title
                @{key=$key; title=$title; unavailable=$true}
            }
        }
    }
    $online = $false
    $pipe = [IO.Pipes.NamedPipeClientStream]::new('.',$name,'InOut','Asynchronous','Identification')
    try {
        $pipe.Connect(150)
        $pipe.Write($encoding.GetBytes('startup-status'))
        $reply = Read-BrokerMessage $pipe 1500
        if ($reply -cmatch '^Ready\+delay(?:\+wud(?:\+jellyfin(?:\+everything(?:\+search(?:\+runner27(?:\+probe(?:\+rp)?)?)?)?)?)?)?\|(\d{10})\|(single|session)$') {
            $expires = [long]$Matches[1]
            $mode = $Matches[2]
            $online = $expires -gt [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
        } else { $online = $reply -cin 'Ready','Ready+delay' }
        $pipe.Write($encoding.GetBytes('ack'))
    } catch { $online = $false } finally { $pipe.Dispose() }
    $wud = $rows | Where-Object { $_.key -ceq 'wudLater' -and !$_.unavailable }
    @{rows=@($rows); broker=$online; serviceBroker=($online -and ($expires -or $reply -ceq 'Ready+delay'))
      wudBroker=($online -and $wud -and $reply.StartsWith('Ready+delay+wud') -and (!$wud.requiresRunner27 -or $reply.Contains('+runner27')) -and (!$wud.requiresRelayProbe -or $reply.Contains('+runner27+probe')) -and (!$wud.requiresGuard -or $reply.Contains('+runner27+probe+rp+guard|')) -and (!$wud.requiresRpPolicy -or $reply.Contains('+runner27+probe+rp')))
      jellyfinBroker=($online -and $reply.StartsWith('Ready+delay+wud+jellyfin'))
      everythingBroker=($online -and $reply.StartsWith('Ready+delay+wud+jellyfin+everything'))
      searchBroker=($online -and $reply.StartsWith('Ready+delay+wud+jellyfin+everything+search')); sessionExpires=$expires; sessionMode=$mode} | ConvertTo-Json -Depth 4 -Compress
    return
}
if ($Client -or $Check -or $EndSession) {
    $connection = [IO.Pipes.NamedPipeClientStream]::new('.',$name,'InOut','Asynchronous','Identification')
    try {
        $connection.Connect(1500)
        $body = if ($Check) { 'status' } elseif ($EndSession) { 'end-session' } else { [Console]::In.ReadToEnd() }
        $connection.Write($encoding.GetBytes($body))
        $reply = Read-BrokerMessage $connection 80000 8192
        $connection.Write($encoding.GetBytes('ack'))
        $reply
    } finally { $connection.Dispose() }
    return
}
if (!([Security.Principal.WindowsPrincipal]::new($identity)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Start WindowsBroker.ps1 from an administrator PowerShell 7 session.'
}
$folder = Join-Path ([Environment]::GetFolderPath('ProgramFiles')) 'HomeLab\HomeLabVisualiser\Broker'
foreach ($parent in 'C:\Program Files','C:\Program Files\HomeLab','C:\Program Files\HomeLab\HomeLabVisualiser') {
    if ((Get-Item -LiteralPath $parent -Force -ErrorAction Stop).Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw 'Unexpected linked broker parent'
    }
}
if (!(Test-Path -LiteralPath $folder)) { New-Item -ItemType Directory -Path $folder | Out-Null }
if ((Get-Item -LiteralPath $folder).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected linked broker folder' }
$journal = Join-Path $folder 'machine-changes.jsonl'
$allow = @{DOCKER_CLI_HINTS=@('false','true'); POWERSHELL_TELEMETRY_OPTOUT=@('0','1'); DOTNET_CLI_TELEMETRY_OPTOUT=@('0','1')}
function Write-BrokerReceipt($Plan, [string]$Outcome) {
    $record = @{utc=[DateTime]::UtcNow.ToString('o'); operator=$identity.User.Value; outcome=$Outcome
                key=$Plan.key; before=$Plan.before; after=$Plan.after; fingerprint=$Plan.fingerprint}
    if ($Plan.binding) { $record.binding = $Plan.binding }
    [IO.File]::AppendAllText($journal, ($record | ConvertTo-Json -Compress) + [Environment]::NewLine, $encoding)
}
function Test-MachinePreference($Registry, $Key, $Value) {
    $stored = $Registry.GetValue($Key,$null,'DoNotExpandEnvironmentNames')
    if ($null -eq $stored) { return $null -eq $Value }
    return $Registry.GetValueKind($Key) -eq 'String' -and $null -ne $Value -and $stored -ceq $Value
}
function Test-StartupState($Item,$Plan,[bool]$Value) {
    return $Item.binding -ceq $Plan.binding -and $Item.idle -and $Item.enabled -eq $Value
}
function Set-StartupFlag($Item,[bool]$Value) {
    if ($Item.key -ceq 'wudLater') {
        $data = $Item.task
        if (!$Item.idle -or $Item.enabled -eq $Value) { throw 'Unexpected WUD state' }
        # TASK_VALIDATE_ONLY, then update the same task without adding ACEs or firing registration triggers.
        $null = $data.root.RegisterTask($Item.name,$data.candidate,1,$null,$null,3,$null)
        $backup = Join-Path $folder ('WUD-'+$Item.binding+'-'+[int]$Item.enabled+'.xml')
        if (![IO.File]::Exists($backup)) {
            $out = [IO.File]::Open($backup,'CreateNew','Write','None')
            try { $out.Write([Text.Encoding]::Unicode.GetBytes($data.xml)) } finally { $out.Dispose() }
        }
        if ((Get-Item -LiteralPath $backup).Attributes -band [IO.FileAttributes]::ReparsePoint -or
            [IO.File]::ReadAllText($backup,[Text.Encoding]::Unicode) -cne $data.xml) { throw 'WUD backup mismatch' }
        $fresh = Get-WudSchedule
        if (!$fresh.idle -or $fresh.binding -cne $Item.binding -or $fresh.enabled -ne $Item.enabled) { throw 'WUD changed' }
        $null = $data.root.RegisterTask($Item.name,$data.candidate,0x34,$null,$null,3,$data.acl)
        return
    }
    if ($Item.key -cne 'jellyfinDelay') { $Item.task.Enabled = $Value; return }
    if (!('JellyfinStartup' -as [type])) {
        Add-Type -TypeDefinition @'
using System.Runtime.InteropServices;
public static class JellyfinStartup {
    [DllImport("advapi32.dll", SetLastError=true, ExactSpelling=true)]
    static extern bool ChangeServiceConfig2W(SafeHandle service, uint level, ref int flag);
    public static void SetDelay(SafeHandle service, int flag) {
        // SERVICE_CONFIG_DELAYED_AUTO_START_INFO contains one Win32 BOOL.
        if (!ChangeServiceConfig2W(service, 3, ref flag))
            throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
    }
}
'@
    }
    $service = [System.ServiceProcess.ServiceController]::new('JellyfinServer')
    try {
        $handle = $service.ServiceHandle
        try { [JellyfinStartup]::SetDelay($handle,[int]$Value) } finally { $handle.Dispose() }
    } finally { $service.Dispose() }
}
function Invoke-StartupPreference($Plan) {
    if ($Plan.Count -ne 6 -or ($Plan.key -cnotin $startupTasks.Keys -and $Plan.key -cnotin 'jellyfinDelay','wudLater') -or $Plan.binding -isnot [string] -or
        $Plan.binding -cnotmatch '\A[A-F0-9]{64}\z' -or $Plan.before -isnot [bool] -or
        $Plan.after -isnot [bool] -or $Plan.before -eq $Plan.after) { return 'Rejected' }
    $item = Get-StartupSetting $Plan.key
    if (!(Test-StartupState $item $Plan $Plan.before) -or ($Plan.key -ceq 'wudLater' -and !$item.nextMatches)) { return 'Stale' }
    $verb = $Plan.after ? 'Enable' : 'Disable'
    $question = $Plan.key -ceq 'jellyfinDelay' ?
        "$verb delayed startup for Jellyfin at next boot on $env:COMPUTERNAME? No restart. Clients may have to wait." :
        "$verb at next sign-in for $($identity.Name)?"
    if ($Plan.key -ceq 'wudLater') {
        $times = $Plan.after ? '10:32:30 and 22:32:30' : '07:12 and 19:12'
        $question = "Move both WUD updates to $times Amman time? Open WebUI may restart during future updates. No task starts now."
    }
    $message = $question + [Environment]::NewLine +
               "$($item.name) · $($item.publisher)" + [Environment]::NewLine + $item.path +
               [Environment]::NewLine + "Match the plan fingerprint" + [Environment]::NewLine + $Plan.fingerprint
    $answer = (New-Object -ComObject WScript.Shell).Popup($message,60,'Homelab Visualizer · Startup approval',0x134)
    if ($answer -ne 6) { return 'Declined' }
    $item = Get-StartupSetting $Plan.key
    if (!(Test-StartupState $item $Plan $Plan.before) -or ($Plan.key -ceq 'wudLater' -and !$item.nextMatches) -or (Test-Expired) -or
        $Plan.expires -le [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()) { return 'Stale' }
    Write-BrokerReceipt $Plan 'Pending'
    $outcome = 'Recovery required'
    $changed = $false
    try {
        Set-StartupFlag $item $Plan.after
        $changed = $true
        $verified = Get-StartupSetting $Plan.key
        if ((Test-StartupState $verified $Plan $Plan.after) -and ($Plan.key -cne 'wudLater' -or $verified.nextMatches)) {
            Write-BrokerReceipt $Plan 'Verified'
            return 'Verified'
        }
    } catch {}
    try {
        $current = Get-StartupSetting $Plan.key
        if ($changed -and (Test-StartupState $current $Plan $Plan.after)) { Set-StartupFlag $current $Plan.before }
        $restored = Get-StartupSetting $Plan.key
        if ((Test-StartupState $restored $Plan $Plan.before) -and ($Plan.key -cne 'wudLater' -or $restored.nextMatches)) { $outcome = 'Restored' }
    } catch {}
    Write-BrokerReceipt $Plan $outcome
    return $outcome
}
function Get-MaintenanceSchedules {
    $scheduler = New-Object -ComObject Schedule.Service
    $scheduler.Connect()
    $root = $scheduler.GetFolder('\')
    $tasks = @('AWAC - WhisperSubs Kuma Maintenance','AWAC - Controller Recovery Watchdog',
               'AWAC - Memory Observer','Dynamic Island - AWAC ReadOnly Status','WUD - Scan Staleness Monitor',
               'WhisperSubs - Translation Progress','WhisperSubs - AI Subtitle Quality Review')
    $rows = foreach ($title in $tasks) {
        $taskName = 'Custom - ' + $title
        try {
            $task = $root.GetTask($taskName)
            if ($task.Path -cne ('\' + $taskName)) { continue }
            $triggers = $task.Definition.Triggers
            $item = @{
                name=$task.Path
                state=@('Unknown','Disabled','Queued','Ready','Running')[$task.State]
                missed=$task.NumberOfMissedRuns
                lastResult='0x{0:X8}' -f [int]$task.LastTaskResult
                triggers=@(foreach ($trigger in $triggers | Select-Object -First 6) {
                    $kind = switch ($trigger.Type) {
                        0 {'Event'} 1 {'Time'} 2 {'Daily'} 3 {'Weekly'} 4 {'Monthly'}
                        8 {'Boot'} 9 {'Logon'} default {'Other'}
                    }
                    $repeat = $trigger.Repetition.Interval
                    if ($repeat -cnotmatch '\AP[0-9DTHMS.]{1,24}\z') { $repeat = '' }
                    "$kind enabled=$($trigger.Enabled) repeat=$repeat"
                })
            }
            if ($task.LastRunTime.Year -gt 1900) { $item.lastRun = $task.LastRunTime.ToString('o') }
            if ($task.NextRunTime.Year -gt 1900) { $item.nextRun = $task.NextRunTime.ToString('o') }
            $item
        } catch { continue }
    }
    return @{observed=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds(); rows=@($rows); expected=$tasks.Count} |
        ConvertTo-Json -Depth 4 -Compress
}
function Test-Expired {
    return $limit.IsCancellationRequested -or [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() -ge $expires
}
function Get-ManagedService($Key) {
    if ($Key -ceq 'searchService') { return Get-SearchService }
    if ($Key -ceq 'everythingService') { return Get-EverythingService }
    if ($Key -ceq 'jellyfinService') { return Get-JellyfinDelay }
    throw 'Unsupported service'
}
function Invoke-ManagedService($Plan) {
    if ($Plan.Count -ne 7 -or $Plan.binding -isnot [string] -or $Plan.before -isnot [long] -or
        $Plan.before -lt 0 -or $Plan.after -isnot [string] -or $Plan.after -cne 'Running' -or
        $Plan.checked -isnot [long]) { return 'Rejected' }
    $item = Get-ManagedService $Plan.key
    $state = $Plan.before ? 'Running' : 'Stopped'
    if ($item.binding -cne $Plan.binding -or $item.state -cne $state -or $item.pid -ne $Plan.before) { return 'Stale' }
    $question = $Plan.before ? "Restart JellyfinServer (PID $($item.pid))? New streams may be interrupted." :
                               "Start JellyfinServer? This makes the server available to clients."
    if ($Plan.key -ceq 'searchService') {
        $question = $Plan.before ? "Restart Windows Search (PID $($item.pid))? Indexing and searches may pause." : "Start Windows Search indexing?"
    }
    if ($Plan.key -ceq 'everythingService') {
        $question = $Plan.before ? "Restart Everything (PID $($item.pid))? Indexing may be interrupted." : "Start the Everything indexing service?"
    }
    $message = $question + [Environment]::NewLine + $item.path + [Environment]::NewLine +
               "Match the plan fingerprint" + [Environment]::NewLine + $Plan.fingerprint
    if ((New-Object -ComObject WScript.Shell).Popup($message,15,('Homelab Visualizer · '+$item.name),0x134) -ne 6) { return 'Declined' }
    $item = Get-ManagedService $Plan.key
    $now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    if ((Test-Expired) -or $now -ge $Plan.expires -or $Plan.checked -gt $now -or $now - $Plan.checked -gt 15 -or
        $item.binding -cne $Plan.binding -or $item.state -cne $state -or $item.pid -ne $Plan.before) { return 'Stale' }
    $service = [System.ServiceProcess.ServiceController]::new($item.name)
    try {
        Write-BrokerReceipt $Plan 'Pending'
        if ($Plan.before) {
            $service.Stop($false)
            $service.WaitForStatus('Stopped',[TimeSpan]::FromSeconds(25))
        }
        $stopped = Get-ManagedService $Plan.key
        if ($stopped.state -cne 'Stopped' -or $stopped.binding -cne $Plan.binding) { throw 'Service changed' }
        $service.Start()
        $service.WaitForStatus('Running',[TimeSpan]::FromSeconds(20))
        $started = Get-ManagedService $Plan.key
        if ($started.state -cne 'Running' -or !$started.pid -or $started.pid -eq $Plan.before -or
            $started.binding -cne $Plan.binding) { throw 'Service not verified' }
        Write-BrokerReceipt $Plan 'Verified'
        return 'Verified'
    } catch {
        Write-BrokerReceipt $Plan 'Recovery required'
        return 'Recovery required'
    } finally { $service.Dispose() }
}
function Invoke-MachinePreference([string]$Body) {
    if (Test-Expired) { return 'Stale' }
    if ($Body -ceq 'end-session') { $limit.Cancel(); return 'Ended' }
    if ($Body -ceq 'status') { return 'Ready' }
    if ($Body -ceq 'startup-status') { return "Ready+delay+wud+jellyfin+everything+search+runner27+probe+rp+guard|$expires|$mode" }
    if ($Body -ceq 'schedules') {
        if ($SingleAction) { return 'Rejected' }
        return Get-MaintenanceSchedules
    }
    $plan = ConvertFrom-Json -InputObject $Body -AsHashtable -Depth 3
    if ($plan -isnot [Collections.IDictionary] -or
        !$plan.Contains('before') -or !$plan.Contains('after') -or $plan.key -isnot [string] -or
        $plan.fingerprint -isnot [string] -or
        $plan.fingerprint -cnotmatch '\A[a-f0-9]{64}\z' -or $plan.expires -isnot [long] -or
        $plan.expires -le [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() -or
        $plan.expires -gt [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()+300) { return 'Rejected' }
    if ((Test-Path -LiteralPath $journal) -and (Select-String -LiteralPath $journal -SimpleMatch $plan.fingerprint -Quiet)) { return 'Replay' }
    if ($plan.key -cin 'jellyfinService','everythingService','searchService') { return Invoke-ManagedService $plan }
    if ($plan.Contains('binding')) { return Invoke-StartupPreference $plan }
    if ($plan.Count -ne 5 -or $plan.key -cnotin $allow.Keys) { return 'Rejected' }
    foreach ($value in $plan.before,$plan.after) {
        if ($null -ne $value -and ($value -isnot [string] -or $value -cnotin $allow[$plan.key])) { return 'Rejected' }
    }
    if ($plan.before -ceq $plan.after -or $plan.expires -le [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()) { return 'Rejected' }
    $registry = [Microsoft.Win32.Registry]::LocalMachine.OpenSubKey('SYSTEM\CurrentControlSet\Control\Session Manager\Environment',$true)
    try {
        if (!(Test-MachinePreference $registry $plan.key $plan.before)) { return 'Stale' }
        $old = $plan.before ?? '(unset)'
        $new = $plan.after ?? '(unset)'
        $message = "Change machine-wide environment preference for future sessions?" + [Environment]::NewLine +
                   "$($plan.key)   $old  →  $new" + [Environment]::NewLine + "Match this fingerprint with the reviewed plan" +
                   [Environment]::NewLine + $plan.fingerprint
        $answer = (New-Object -ComObject WScript.Shell).Popup($message,60,'Homelab Visualizer · Machine approval',0x134)
        if ($answer -ne 6) { return 'Declined' }
        if ((Test-Expired) -or $plan.expires -le [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() -or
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
$mode = if ($SingleAction) { 'single' } else { 'session' }
if ($SingleAction) { $Minutes = [Math]::Min($Minutes,5) }
$expires = $startedAt + $Minutes * 60
$remaining = [Math]::Max(0L,$expires - [DateTimeOffset]::UtcNow.ToUnixTimeSeconds())
$limit = [Threading.CancellationTokenSource]::new([TimeSpan]::FromSeconds($remaining))
try {
    "Waiting for local preference approvals for up to $Minutes minutes."
    while (!$limit.IsCancellationRequested) {
        $server.WaitForConnectionAsync($limit.Token).GetAwaiter().GetResult() | Out-Null
        try {
            $message = Read-BrokerMessage $server 3000
            try { $result = Invoke-MachinePreference $message }
            finally {
                if ($SingleAction -and $message -cnotin 'status','startup-status','schedules') { $limit.Cancel() }
            }
            $server.Write($encoding.GetBytes($result))
            Read-BrokerMessage $server 2000 | Out-Null
        } catch {
            if (!$limit.IsCancellationRequested) { Write-Warning 'Preference request failed or timed out.' }
        } finally {
            # A broken pipe reports IsConnected=false but still needs Disconnect before reuse.
            $server.Disconnect()
        }
    }
} catch [OperationCanceledException] {
    if (!$limit.IsCancellationRequested) { throw }
} finally { $server.Dispose(); $limit.Dispose() }
