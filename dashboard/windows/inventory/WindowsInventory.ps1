<#
.SYNOPSIS
Collect Windows inventory.
.DESCRIPTION
Inspect local tasks and configuration and reuse matching analysis when requested.
.PARAMETER ReuseAnalysis
Read previous analysis as JSON from standard input. Off by default.
.EXAMPLE
.\WindowsInventory.ps1
.NOTES
Name: WindowsInventory.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Application
Trigger: Inventory collector
Dependencies: PowerShell 7 and Windows management cmdlets
Permissions: Local configuration read access
Inputs: Windows state and optional cached analysis
Outputs: JSON inventory
Logging: Standard output and PowerShell errors
ExitCodes: Success returns normally. Unhandled errors fail the invocation.
SideEffects: Read-only collection
Recovery: Rerun without cached analysis
#>
param([switch]$ReuseAnalysis)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$cache = if ($ReuseAnalysis) { [Console]::In.ReadToEnd() | ConvertFrom-Json -AsHashtable } else { @{} }
$scriptCache = $cache.scripts ?? @{}

function Get-WorkloadName($Process) {
    if ($Process.Name -notmatch '^(pythonw?|node|wscript|powershell|pwsh|llama-server)\.exe$') { return }
    # Only fixed labels leave the collector. Never include arguments in the snapshot.
    switch -Regex ($Process.CommandLine) {
        'Watch-OpenCode\.ps1|Start-OpenCodeWatchdog\.vbs' { return 'OpenCode watchdog' }
        'StartDocsMcpServer\.pyw' { return 'Docs MCP launcher' }
        'CompressNextcloudUploads\.ps1|upload-watch-hidden\.vbs' { return 'Nextcloud upload compression' }
        'Start-ServiceAPI\.ps1|service_api\.py' { return 'Docker service API' }
        'serviceapi_bridge\.py' { return 'Docker service bridge' }
        'Invoke-HEVCUnattended\.ps1' { return 'HEVC coordinator' }
        'Test-HEVCEncoding\.ps1' { return 'HEVC verification' }
        'HomeLabVisualiser[\\/].*server\.py' { return 'HLV backend' }
        'LabMCP[\\/].*server\.py' { return 'LabMCP' }
        'AWAC[\\/].*bridge\.py' { return 'AWAC bridge' }
        'Assistant[\\/].*router\.py' { return 'Assistant router' }
        'Assistant[\\/].*gateway\.pyw' { return 'Assistant gateway' }
        'openclaw\.mjs' { return 'OpenClaw' }
        'openclaw[\\/].*worker\.js' { return 'OpenClaw worker' }
    }
}

function Get-ScriptEvidence([string]$Path) {
    $full = [IO.Path]::GetFullPath($Path)
    if ($full -notmatch '^(D:\\(Docker\\(Automation|Maintenance|Compose)|Scripts)|C:\\Program Files\\AWAC)\\' -or
        $full.Substring(2).Contains(':')) { return @{analysis='Outside allowed roots'} }
    $file = [IO.FileInfo]::new($full)
    if (!$file.Exists -or $file.Attributes -band [IO.FileAttributes]::ReparsePoint) { return @{analysis='Missing or linked path'} }
    for ($part = $file.Directory; $part; $part = $part.Parent) {
        if ($part.Attributes -band [IO.FileAttributes]::ReparsePoint) { return @{analysis='Linked directory'} }
    }
    if ($file.Length -gt 262144) { return @{analysis='Over size limit'} }
    $stream = $file.OpenRead()
    try {
        if ($stream.Length -gt 262144) { return @{analysis='Over size limit'} }
        $bytes = [byte[]]::new($stream.Length)
        $stream.ReadExactly($bytes)
    } finally { $stream.Dispose() }
    $result = @{sha256=[Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)); analysis='Fingerprint only'}
    $key = $file.Extension.ToLowerInvariant() + ':' + $result.sha256
    if ($scriptCache.Contains($key)) { return $scriptCache[$key] }
    if ($file.Extension -in '.py','.pyw' -and $cache.python -and $script:pythonBudget -gt 0) {
        $script:pythonBudget--
        # Parse the exact fingerprinted bytes in isolation. Never import the target or emit its literals.
        $info = [Diagnostics.ProcessStartInfo]::new($cache.python)
        $info.UseShellExecute = $false
        $info.CreateNoWindow = $true
        $info.RedirectStandardInput = $info.RedirectStandardOutput = $info.RedirectStandardError = $true
        foreach ($arg in '-I','-S','-c') { $info.ArgumentList.Add($arg) }
        $info.ArgumentList.Add(@'
import ast, json, sys
try:
    tree = ast.parse(sys.stdin.buffer.read().decode("utf-8-sig"))
except (ValueError, SyntaxError, RecursionError):
    print('{"analysis":"Python parse error"}')
    sys.exit()
calls = [n.func for n in ast.walk(tree) if isinstance(n, ast.Call)]
categories = {"unlink":"Potential deletion", "remove":"Potential deletion", "rmtree":"Potential deletion",
              "write_text":"File write", "write_bytes":"File write", "urlopen":"HTTP request",
              "Popen":"Launch or dispatch", "system":"Launch or dispatch"}
names = {getattr(n,"attr",getattr(n,"id","")) for n in calls}
print(json.dumps(dict(analysis="Python AST",commandCount=len(calls),
    tryBlocks=sum(isinstance(n,(ast.Try,ast.TryStar)) for n in ast.walk(tree)),
    operations=sorted({categories[k] for k in names & categories.keys()}))))
'@)
        $child = [Diagnostics.Process]::Start($info)
        try {
            $child.StandardInput.BaseStream.Write($bytes)
            $child.StandardInput.Close()
            if (!$child.WaitForExit(1500)) { $child.Kill(); return $result }
            if ($child.ExitCode -eq 0) {
                $facts = $child.StandardOutput.ReadToEnd() | ConvertFrom-Json -AsHashtable
                $facts.sha256 = $result.sha256
                return $facts
            }
        } finally { $child.Dispose() }
        return $result
    }
    $encoding = [Text.UTF8Encoding]::new($false,$true)
    if ($bytes.Length -ge 2) {
        if ($bytes[0] -eq 255 -and $bytes[1] -eq 254) { $encoding = [Text.UnicodeEncoding]::new($false,$true,$true) }
        if ($bytes[0] -eq 254 -and $bytes[1] -eq 255) { $encoding = [Text.UnicodeEncoding]::new($true,$true,$true) }
    }
    try { $text = $encoding.GetString($bytes).TrimStart([char]0xfeff) }
    catch { return $result }
    if ($file.Extension -in '.vbs','.ps1') {
        $result.references = @([regex]::Matches($text, '(?i)(?:D:\\(?:Docker\\(?:Maintenance|Automation|Compose)|Scripts)|C:\\Program Files\\AWAC)\\[\w .()\\-]{1,220}\.(?:ps1|pyw?|cmd|bat|vbs)(?=["''\s]|$)') |
            ForEach-Object Value | Where-Object { !$_.Contains('..') -and $_ -ne $full } | Sort-Object -Unique | Select-Object -First 4)
        if ($file.Extension -eq '.vbs') {
            $result.analysis = 'VBScript literal paths'
            # Only describe a single literal WScript.Shell dispatch. Never retain arguments.
            $lines = @(foreach ($line in $text -split '\r?\n') {
                $code = (($line -replace '"[^"]*"', 'literal') -split "'",2)[0].Trim()
                if (!$code -or $code -match '^Rem\b') { continue }
                if ($line -match '^\s*Set\s+(\w+)\s*=\s*(?:WScript\.)?CreateObject\(\s*"WScript\.Shell"\s*\)\s*(?:''.*)?$') {
                    "shell:$($Matches[1])"
                } else { $code }
            })
            $calls = @($lines -match '\.\s*(Run|Exec)\b')
            if ($calls.Count -ne 1 -or $calls[0] -notmatch '^(?:(WScript\.Quit)\s+|(\w+)\s*=\s*|Call\s+)?(\w+)\.Run(?:\s+|\().*,\s*(True|False)\s*\)?$') { return $result }
            $quit,$variable,$shell,$wait = $Matches[1],$Matches[2],$Matches[3],$Matches[4]
            $index = [array]::IndexOf($lines,$calls[0])
            if (!$index -or $lines[0..($index-1)] -notcontains "shell:$shell" -or
                $lines -match "^(?:Set\s+)?$shell\s*=" -or $calls[0].Contains(':')) { return $result }
            $result.workerResult = if ($wait -eq 'False') { 'Does not wait' }
                elseif ($quit -or ($variable -and $index+1 -lt $lines.Count -and $lines[$index+1] -match "^WScript\.Quit\s+$variable$")) { 'Returns child exit' }
                else { 'Waits for child' }
            return $result
        }
    }
    if ($file.Extension -ne '.ps1') { return $result }
    if ($text -match '(?im)^\s*using\s+(module|assembly)\b') { return $result }
    $errors = $null
    $tree = [Management.Automation.Language.Parser]::ParseInput($text,[ref]$null,[ref]$errors)
    if ($errors.Count) { $result.analysis='PowerShell parse error'; return $result }
    $result.analysis = 'PowerShell AST'
    $commands = $tree.FindAll({param($n) $n -is [Management.Automation.Language.CommandAst]}, $true)
    $result.commandCount = $commands.Count
    $result.tryBlocks = $tree.FindAll({param($n) $n -is [Management.Automation.Language.TryStatementAst]}, $true).Count
    $result.operations = @($commands | ForEach-Object {
        switch -Regex ($_.GetCommandName()) {
            '^(Invoke-RestMethod|Invoke-WebRequest|irm|iwr|curl(\.exe)?)$' { 'HTTP request' }
            '^(Set-Content|Add-Content|Out-File|Copy-Item|Move-Item|Export-Csv)$' { 'File write' }
            '^(Remove-Item|Clear-Content|del|rm|erase)$' { 'Potential deletion' }
            '^(Start-Process|Invoke-Command|Start-Job)$' { 'Launch or dispatch' }
            '^(Start|Stop|Restart|Set)-Service$' { 'Service control' }
            '^docker(\.exe)?$' { 'Docker command' }
        }
    } | Sort-Object -Unique)
    return $result
}

function Get-TaskIndex($scheduler,$registrations) {
    # Read hidden tasks as well. XML can contain private action arguments and stays in this process.
    try {
        $folders = [Collections.Generic.Queue[object]]::new()
        $folders.Enqueue($scheduler.GetFolder('\'))
        $items = [Collections.Generic.Dictionary[string,string]]::new([StringComparer]::Ordinal)
        while ($folders.Count) {
            $folder = $folders.Dequeue()
            foreach ($sub in $folder.GetFolders(0)) { $folders.Enqueue($sub) }
            foreach ($task in $folder.GetTasks(1)) {
                $xml = $task.Xml
                if (!$xml) { return $null }
                $fingerprint = [Security.Cryptography.SHA256]::HashData([Text.Encoding]::Unicode.GetBytes($xml))
                $items.Add($task.Path,[Convert]::ToHexString($fingerprint))
                $registrations.Add($task.Path,$task)
            }
        }
        return $items
    } catch { $registrations.Clear(); return $null }
}

function Get-TaskDefinitions {
    foreach ($task in Get-ScheduledTask) {
        @{
            Name = $task.TaskPath + $task.TaskName
            state = [string]$task.State
            principal = $task.Principal.UserId
            runLevel = [string]$task.Principal.RunLevel
            logonType = [string]$task.Principal.LogonType
            catchUp = $task.Settings.StartWhenAvailable
            overlap = [string]$task.Settings.MultipleInstances
            timeout = $task.Settings.ExecutionTimeLimit
            networkRequired = $task.Settings.RunOnlyIfNetworkAvailable
            idleRequired = $task.Settings.RunOnlyIfIdle
            retryCount = $task.Settings.RestartCount
            dailyFixed = !($task.Triggers | Where-Object {
                $_.CimClass.CimClassName -ne 'MSFT_TaskDailyTrigger' -or $_.DaysInterval -ne 1 -or
                !$_.Enabled -or $_.EndBoundary -or $_.RandomDelay -or $_.Repetition.Interval
            })
            triggers = @(foreach ($trigger in $task.Triggers) {
                $kind = $trigger.CimClass.CimClassName -replace '^MSFT_Task','' -replace 'Trigger$',''
                "$kind enabled=$($trigger.Enabled) start=$($trigger.StartBoundary) repeat=$($trigger.Repetition.Interval)"
            })
            actionTypes = @(foreach ($action in $task.Actions) { $action.CimClass.CimClassName -replace '^MSFT_Task','' })
            actions = @(foreach ($action in $task.Actions) {
                if (!$action.Execute) { continue }
                $entry = @{program=$action.Execute.Trim('"')}
                # Keep only a literal local script path. Never export the argument string.
                if ([IO.Path]::GetFileName($entry.program) -match '(?i)^(pwsh|powershell|wscript|cscript|pythonw?|cmd)(\.exe)?$' -and
                    $action.Arguments -notmatch '(?i)(^|\s)-(c|command|encodedcommand)(\s|$)' -and
                    $action.Arguments -match '(?i)^(?:[^"]*?\s)?(?:-file\s+)?(?:"([a-z]:\\[^"\r\n]+\.(?:ps1|py|cmd|bat|vbs|js))"|([a-z]:\\[^\s"]+\.(?:ps1|py|cmd|bat|vbs|js)))(?:\s|$)') {
                    $entry.script = $Matches[1] ?? $Matches[2]
                }
                $entry
            })
        }
    }
}

$os = Get-CimInstance Win32_OperatingSystem
$scheduler = New-Object -ComObject Schedule.Service
$scheduler.Connect()
$registrations = @{}
$index = Get-TaskIndex $scheduler $registrations
$reuse = $ReuseAnalysis -and $index -and $cache.tasks.Count -eq $index.Count -and
    !($cache.tasks | Where-Object { !$_.registration -or $_.registration -cne $index[$_.Name] })
if ($reuse) {
    $tasks = $cache.tasks
} else {
    $tasks = @(Get-TaskDefinitions)
    # Only bind a definition when its registration matched on both sides of the CIM read.
    if ($index) {
        $registrations.Clear()
        $confirmed = Get-TaskIndex $scheduler $registrations
        foreach ($item in $tasks) {
            $digest = $index[$item.Name]
            if ($digest -and $confirmed -and $confirmed[$item.Name] -ceq $digest) { $item.registration = $digest }
        }
    }
}
$states = 'Unknown','Disabled','Queued','Ready','Running'
$folders = @{}
foreach ($item in $tasks) {
    try {
        $info = $registrations[$item.Name]
        if (!$info) {
            $dir = [IO.Path]::GetDirectoryName($item.Name)
            if (!$folders.ContainsKey($dir)) { $folders[$dir] = $scheduler.GetFolder($dir) }
            $info = $folders[$dir].GetTask([IO.Path]::GetFileName($item.Name))
        }
        if ($reuse) { $item.state = $states[[int]$info.State] ?? 'Unknown' }
        $item.lastResult = '0x{0:X8}' -f [int]$info.LastTaskResult
        $item.missed = $info.NumberOfMissedRuns
        $last = $info.LastRunTime
        $next = $info.NextRunTime
        if ($last.Year -gt 1900) { $item.lastRun = $last.ToString('o') }
        if ($next.Year -gt 1900) { $item.nextRun = $next.ToString('o') }
    } catch {
        $item.Remove('registration')
        if (!$item.state) { $item.state = 'Unknown' }
        $item.runDetails = 'Unavailable'
    }
}
$pythonBudget = 4
$scripts = @{}
foreach ($action in $tasks.actions) {
    if (!$action.script -or $scripts.Contains($action.script) -or $scripts.Count -ge 64) { continue }
    try { $scripts[$action.script] = Get-ScriptEvidence $action.script }
    catch { $scripts[$action.script] = @{analysis='Analysis unavailable'} }
}
$paths = [Collections.Generic.Queue[string]]::new()
foreach ($ref in @($scripts.Values.references | Sort-Object -Unique)) { $paths.Enqueue($ref) }
while ($paths.Count) {
    $path = $paths.Dequeue()
    if (!$path -or $scripts.Contains($path) -or $scripts.Count -ge 80) { continue }
    try {
        $scripts[$path] = Get-ScriptEvidence $path
        foreach ($ref in $scripts[$path].references) { $paths.Enqueue($ref) }
    }
    catch { $scripts[$path] = @{analysis='Analysis unavailable'} }
}
$cpu = try { Get-CimInstance Win32_PerfFormattedData_PerfOS_Processor -Filter "Name='_Total'" -OperationTimeoutSec 2 } catch { $null }
$activity = @{}
try {
    $interfaces = @(Get-CimInstance Win32_PerfFormattedData_Tcpip_NetworkInterface -OperationTimeoutSec 2)
    if ($interfaces.Count) {
        $activity.download = ($interfaces | Measure-Object BytesReceivedPersec -Sum).Sum
        $activity.upload = ($interfaces | Measure-Object BytesSentPersec -Sum).Sum
    }
} catch {}
try {
    foreach ($disk in Get-CimInstance Win32_PerfFormattedData_PerfDisk_PhysicalDisk -OperationTimeoutSec 2) {
        if ($disk.Name -match '^(\d+)(?: [A-Za-z]:)*$') {
            $activity["read $($disk.Name)"] = $disk.DiskReadBytesPersec
            $activity["write $($disk.Name)"] = $disk.DiskWriteBytesPersec
        }
    }
} catch {}
$tempSource = $powerSource = $null
foreach ($provider in 'LibreHardwareMonitor','OpenHardwareMonitor') {
    if ($activity.cpuTemp -and $activity.cpuPower) { break }
    try {
        $package = @(Get-CimInstance -Namespace "root/$provider" -ClassName Sensor -Filter "Name='CPU Package'" -OperationTimeoutSec 2)
        $temps = @($package.Where({$_.SensorType -eq 'Temperature' -and $_.Value -gt 0 -and $_.Value -lt 150}))
        $powers = @($package.Where({$_.SensorType -eq 'Power' -and $_.Value -gt 0 -and $_.Value -lt 1500}))
        if (!$activity.cpuTemp -and $temps.Count -eq 1) { $activity.cpuTemp = $temps[0].Value; $tempSource = $provider }
        if (!$activity.cpuPower -and $powers.Count -eq 1) { $activity.cpuPower = $powers[0].Value; $powerSource = $provider }
    } catch {}
}
if (!$activity.cpuPower) {
    try {
        $meters = @(Get-CimInstance Win32_PerfFormattedData_PowerMeterCounter_EnergyMeter -OperationTimeoutSec 2 |
            Where-Object Name -Match '^RAPL_Package[0-9]+_PKG$')
        if ($meters.Count -eq 1 -and $meters[0].Power -gt 0 -and $meters[0].Power -lt 1500000) {
            $activity.cpuPower = $meters[0].Power / 1000
            $powerSource = 'Windows RAPL'
        }
    } catch {}
}
if (!$activity.cpuTemp -or !$activity.cpuPower) {
    $cpuMap = $cpuView = $null
    try {
        $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
        $cpuMap = [IO.MemoryMappedFiles.MemoryMappedFile]::OpenExisting("Local\HomelabCpu-$sid",[IO.MemoryMappedFiles.MemoryMappedFileRights]::Read)
        $cpuView = $cpuMap.CreateViewAccessor(0,24,[IO.MemoryMappedFiles.MemoryMappedFileAccess]::Read)
        $stamp = $cpuView.ReadInt64(0)
        $temp = $cpuView.ReadDouble(8)
        $watts = $cpuView.ReadDouble(16)
        $age = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()-$stamp
        if ($age -ge 0 -and $age -le 20 -and $stamp -eq $cpuView.ReadInt64(0)) {
            if (!$activity.cpuTemp -and $temp -gt 0 -and $temp -lt 150) { $activity.cpuTemp = $temp; $tempSource = 'CPU reader' }
            if (!$activity.cpuPower -and $watts -gt 0 -and $watts -lt 1500) { $activity.cpuPower = $watts; $powerSource = 'CPU reader' }
        }
    } catch {} finally {
        if ($cpuView) { $cpuView.Dispose() }
        if ($cpuMap) { $cpuMap.Dispose() }
    }
}
# Query the NVIDIA driver only when Windows already reports a single powered NVIDIA adapter.
$awake = $false
try {
    $cards = @(Get-CimInstance Win32_PnPEntity -Filter "PNPClass='Display' AND Name LIKE 'NVIDIA%'")
    if ($cards.Count -eq 1) {
        $power = (Invoke-CimMethod -InputObject $cards[0] -MethodName GetDeviceProperties -Arguments @{
            devicePropertyKeys=[string[]]@('DEVPKEY_Device_PowerData')
        }).deviceProperties.Data
        $awake = $power.Length -ge 8 -and [BitConverter]::ToUInt32($power,4) -eq 1
    }
} catch {}
$gpuOwners = @{}
$gpuObserved = [datetime]::UtcNow
if ($awake) {
    # WDDM exposes per-process allocations and individual engine counters. Engines overlap.
    try {
        foreach ($m in Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUProcessMemory -OperationTimeoutSec 2 -Property Name,DedicatedUsage) {
            if ($m.Name -match '^pid_(\d+)_luid_' -and $null -ne $m.DedicatedUsage) {
                $ownerId = [uint32]$Matches[1]
                $gpuOwners[$ownerId] ??= @{}
                $gpuOwners[$ownerId].dedicatedBytes += $m.DedicatedUsage
            }
        }
    } catch {}
    try {
        foreach ($engine in Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine -OperationTimeoutSec 2 -Property Name,UtilizationPercentage) {
            if ($engine.Name -match '^pid_(\d+)_luid_(0x\w+_0x\w+_phys_\d+)_eng_(\d+)_engtype_(\w+)$' -and
                $null -ne $engine.UtilizationPercentage -and $engine.UtilizationPercentage -le 100) {
                $ownerId = [uint32]$Matches[1]
                $gpuOwners[$ownerId] ??= @{}
                $gpu = $gpuOwners[$ownerId]
                if ($null -eq $gpu.enginePercent -or $engine.UtilizationPercentage -gt $gpu.enginePercent) {
                    $gpu.enginePercent = $engine.UtilizationPercentage
                    if ($gpu.enginePercent) {
                        $gpu.engine = $Matches[4]
                        $gpu.engineId = "$($Matches[2])_eng_$($Matches[3])"
                    }
                }
            }
        }
    } catch {}
}
$memory = try {
    $counters = Get-CimInstance Win32_PerfRawData_PerfOS_Memory -OperationTimeoutSec 2 -Property AvailableBytes,CommittedBytes,CommitLimit,PagesInputPerSec,Timestamp_Sys100NS -ErrorAction Stop
    @{availableBytes=$counters.AvailableBytes; committedBytes=$counters.CommittedBytes; commitLimit=$counters.CommitLimit
      pagesIn=$counters.PagesInputPerSec; clock=$counters.Timestamp_Sys100NS}
} catch { $null }
$readyThreads = try { (Get-CimInstance Win32_PerfFormattedData_PerfOS_System -OperationTimeoutSec 2 -Property ProcessorQueueLength).ProcessorQueueLength } catch { $null }
$diskHealth = try { Get-CimInstance -Namespace root/Microsoft/Windows/Storage -ClassName MSFT_Disk -Property Number,SerialNumber,HealthStatus } catch { $null }
$physicalDisks = try { Get-CimInstance -Namespace root/Microsoft/Windows/Storage -ClassName MSFT_PhysicalDisk -Filter 'BusType<>15 AND BusType<>16' -Property DeviceId,SerialNumber,MediaType } catch { $null }
$timers = try { Get-CimInstance Win32_PerfRawData_PerfDisk_PhysicalDisk -OperationTimeoutSec 2 } catch { $null }
$storage = try {
    @{
        drives = @(Get-CimInstance Win32_DiskDrive | ForEach-Object {
            $identity = [Text.Encoding]::UTF8.GetBytes("$($_.PNPDeviceID)|$($_.SerialNumber)")
            $index = $_.Index
            $serial = "$($_.SerialNumber)".Trim()
            $health = $diskHealth | Where-Object { $_.Number -eq $index -and $serial -and "$($_.SerialNumber)".Trim() -eq $serial }
            $physical = @($physicalDisks | Where-Object { $_.DeviceId -eq "$index" -and $serial -and "$($_.SerialNumber)".Trim() -eq $serial })
            $timer = $timers | Where-Object { $_.Name -match "^$index( |$)" }
            $io = if ($timer) {
                @{queueTicks=$timer.AvgDiskQueueLength; clock=$timer.Timestamp_Sys100NS
                  frequency=$timer.Frequency_PerfTime; read=$timer.AvgDisksecPerRead; reads=$timer.AvgDisksecPerRead_Base
                  write=$timer.AvgDisksecPerWrite; writes=$timer.AvgDisksecPerWrite_Base}
            }
            @{index=$index; model=$_.Model; size=$_.Size; status=$_.Status; health=$health.HealthStatus; io=$io; physical=($physical.Count -eq 1); ssd=($physical.Count -eq 1 -and $physical[0].MediaType -eq 4)
              id=[Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($identity))}
        })
        partitions = @(Get-CimInstance Win32_DiskPartition | Select-Object Name,DiskIndex,StartingOffset,Size)
        volumes = @(Get-CimInstance Win32_LogicalDiskToPartition | ForEach-Object {
            @{disk=$_.Dependent.DeviceID; partition=$_.Antecedent.DeviceID}
        })
        counters = @(try {
            Get-CimInstance Win32_PerfFormattedData_PerfDisk_LogicalDisk -OperationTimeoutSec 2 |
                Select-Object Name,DiskReadBytesPersec,DiskWriteBytesPersec
        } catch {})
    }
} catch { $null }
$serviceLinks = $null
$linkedDrivers = @{}
try {
    $serviceLinks = @(foreach ($link in Get-CimInstance Win32_DependentService -Property Antecedent,Dependent) {
        if (!$link.Dependent.Name -or !$link.Antecedent.Name) { throw 'Incomplete service dependency' }
        foreach ($endpoint in $link.Dependent,$link.Antecedent) {
            if ($endpoint.CimClass.CimClassName -eq 'Win32_SystemDriver') { $linkedDrivers[$endpoint.Name] = $true }
        }
        @{consumer=$link.Dependent.Name; required=$link.Antecedent.Name}
    })
} catch { $serviceLinks = $null }
$watch = try { & (Join-Path $PSScriptRoot 'UpdateWatch.ps1') } catch { @{ mode='Unavailable' } }
if ($watch.mode -notin 'Unavailable','Off') {
    try {
        $watch.approved = Get-ItemPropertyValue -LiteralPath 'HKLM:\SOFTWARE\HomelabVisualizer\UpdateWatch' -Name Approved
        $watch.boot = ([DateTimeOffset]$os.LastBootUpTime).ToUnixTimeSeconds()
    } catch { $watch.Remove('approved') }
}
try {
    $filter = @{LogName='System'; ProviderName='Microsoft-Windows-WindowsUpdateClient'; Id=43,19,20}
    foreach ($record in Get-WinEvent -FilterHashtable $filter -MaxEvents 50) {
        $fields = ([xml]$record.ToXml()).Event.EventData.Data
        $title = $fields.Where({$_.Name -eq 'updateTitle'}).'#text'
        if ([string]$title -match '\bKB[0-9]{6,9}\b') {
            $watch.lastPackage = @{kb=$Matches[0]; record=$record.RecordId
                at=([DateTimeOffset]$record.TimeCreated).ToUnixTimeSeconds()
                event=@{43='Installation started';19='Installed';20='Installation failed'}[[int]$record.Id]}
            break
        }
    }
} catch { $watch.eventUnavailable = $true }
# A start event may be the last entry until reboot. Read local history only while the agent is running.
if ($watch.lastPackage.event -eq 'Installation started') {
    $now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    $prior = $cache.history
    $package = $watch.lastPackage
    if ($prior.record -eq $package.record -and $prior.started -eq $package.at -and
        $prior.restartPending -eq $watch.restartPending -and $now -ge $prior.checked -and $now -lt $prior.checked+900) {
        $watch.packageHistory = $prior
    } else {
        try {
            if ((Get-Service wuauserv).Status -eq 'Running') {
                $id = [guid]$fields.Where({$_.Name -eq 'updateGuid'}).'#text'
                $revision = [int]$fields.Where({$_.Name -eq 'updateRevisionNumber'}).'#text'
                $searcher = (New-Object -ComObject Microsoft.Update.Session).CreateUpdateSearcher()
                $searcher.Online = $false
                $history = @{record=$package.record; started=$package.at; checked=$now
                    restartPending=$watch.restartPending; result='No matching installation in recent history'}
                foreach ($entry in $searcher.QueryHistory(0,32)) {
                    if ($entry.Operation -ne 1 -or $id -ne $entry.UpdateIdentity.UpdateID -or
                        $revision -ne $entry.UpdateIdentity.RevisionNumber) { continue }
                    $at = [DateTimeOffset]::new([datetime]::SpecifyKind($entry.Date,'Utc')).ToUnixTimeSeconds()
                    if ($at -lt $package.at) { break }
                    $history.at = $at
                    $history.code = '0x{0:X8}' -f $entry.HResult
                    $history.result = switch ([int]$entry.ResultCode) {
                        0 { 'Not started' }
                        1 { if ($history.code -eq '0x80242014') { 'Awaiting post-restart completion' } else { 'In progress' } }
                        2 { 'Succeeded' }
                        3 { 'Completed with errors' }
                        4 { 'Failed' }
                        5 { 'Aborted' }
                        default { 'Unknown' }
                    }
                    break
                }
                $watch.packageHistory = $history
            }
        } catch { $watch.historyUnavailable = $true }
    }
}
# Only paired shutdown and startup records establish a host downtime window.
$offline = @()
if ($os.LastBootUpTime -gt (Get-Date).AddDays(-1)) {
  try {
    $boundary = $null
    $powerFilter = @{LogName='System'; ProviderName='Microsoft-Windows-Kernel-General'; Id=12,13}
    foreach ($event in Get-WinEvent -FilterHashtable $powerFilter -MaxEvents 32 -ErrorAction Stop) {
        $stamp = ([datetimeoffset]$event.TimeCreated).ToUnixTimeSeconds()
        if ($event.Id -eq 12) {
            if ($stamp -lt [datetimeoffset]::UtcNow.AddDays(-1).ToUnixTimeSeconds()) { break }
            $boundary = $stamp
        } elseif ($boundary -and $stamp -lt $boundary) {
            $offline += @{start=$stamp; end=$boundary}
            $boundary = $null
        }
    }
  } catch { $offline = @() }
}
@{
    updateWatch = $watch
    storage = $storage
    resources = @{offline=$offline; cpuTempSource=$tempSource; cpuPowerSource=$powerSource; memoryCounters=$memory; logicalCpus=[Environment]::ProcessorCount; readyThreads=$readyThreads; activity=$activity; awake=$awake; cpu=$cpu.PercentProcessorTime; total=$os.TotalVisibleMemorySize; free=$os.FreePhysicalMemory}
    serviceObserved = [datetime]::UtcNow.ToString('o')
    serviceLinks = $serviceLinks
    driver = @(if ($serviceLinks -and $linkedDrivers.Count) {
        try {
            foreach ($driver in Get-CimInstance Win32_SystemDriver -Property Name,DisplayName,State,StartMode -ErrorAction Stop) {
                if ($linkedDrivers.ContainsKey($driver.Name)) {
                    @{Name=$driver.Name; display=$driver.DisplayName; state=$driver.State; start=$driver.StartMode}
                }
            }
        } catch { }
    })
    service = @(foreach ($service in Get-CimInstance Win32_Service -Property Name,DisplayName,State,StartMode,DelayedAutoStart,ProcessId,AcceptStop) {
        @{Name=$service.Name; display=$service.DisplayName; state=$service.State; start=$service.StartMode
          delayed=$service.DelayedAutoStart; pid=$service.ProcessId; acceptsStop=$service.AcceptStop}
    })
    processTick = [Environment]::TickCount64
    process = @(foreach ($process in Get-CimInstance Win32_Process -Property Name,CommandLine,ProcessId,ParentProcessId,CreationDate,WorkingSetSize,PrivatePageCount,HandleCount,UserModeTime,KernelModeTime,ReadTransferCount,WriteTransferCount) {
        if (!$process.CreationDate) { continue }
        $created = $process.CreationDate.ToUniversalTime()
        $item = @{Name=$process.Name; pid=$process.ProcessId; parent=$process.ParentProcessId
          created=$created.ToString('o'); workingSet=$process.WorkingSetSize; privateBytes=$process.PrivatePageCount; handles=$process.HandleCount
          readBytes=$process.ReadTransferCount; writtenBytes=$process.WriteTransferCount}
        $workload = Get-WorkloadName $process
        if ($workload) { $item.workload = $workload }
        if ($null -ne $process.UserModeTime -and $null -ne $process.KernelModeTime) {
            $item.cpuTicks = $process.UserModeTime + $process.KernelModeTime
        }
        if ($created -le $gpuObserved -and $gpuOwners.ContainsKey($process.ProcessId)) {
            $item.gpu = $gpuOwners[$process.ProcessId]
        }
        $item
    })
    task = $tasks
    taskRead = if ($reuse) { 'Rechecked' } else { 'Full' }
    scripts = $scripts
    environment = @{
        machine = @([Microsoft.Win32.Registry]::LocalMachine.OpenSubKey('SYSTEM\CurrentControlSet\Control\Session Manager\Environment').GetValueNames())
        user = @(foreach ($key in [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment')) { if ($key) { $key.GetValueNames() } })
        process = @([Environment]::GetEnvironmentVariables().Keys)
    }
    disk = @(Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | Select-Object @{n='Name';e={$_.DeviceID}},Size,FreeSpace,FileSystem)
} | ConvertTo-Json -Depth 6 -Compress
