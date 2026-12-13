$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8

function Get-TaskInventory {
    $scheduler = New-Object -ComObject Schedule.Service
    $scheduler.Connect()
    foreach ($task in Get-ScheduledTask) {
        $item = @{
            Name = $task.TaskPath + $task.TaskName
            state = [string]$task.State
            principal = $task.Principal.UserId
            overlap = [string]$task.Settings.MultipleInstances
            timeout = $task.Settings.ExecutionTimeLimit
            networkRequired = $task.Settings.RunOnlyIfNetworkAvailable
            idleRequired = $task.Settings.RunOnlyIfIdle
            retryCount = $task.Settings.RestartCount
            triggers = @(foreach ($trigger in $task.Triggers) {
                $kind = $trigger.CimClass.CimClassName -replace '^MSFT_Task','' -replace 'Trigger$',''
                "$kind enabled=$($trigger.Enabled) start=$($trigger.StartBoundary) repeat=$($trigger.Repetition.Interval)"
            })
            actionTypes = @($task.Actions | ForEach-Object { $_.CimClass.CimClassName -replace '^MSFT_Task','' })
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
        try {
            $folder = $scheduler.GetFolder(($task.TaskPath -replace '(?<=.)\\$',''))
            $info = $folder.GetTask($task.TaskName)
            $item.lastResult = '0x{0:X8}' -f [int]$info.LastTaskResult
            $item.missed = $info.NumberOfMissedRuns
            if ($info.LastRunTime.Year -gt 1900) { $item.lastRun = $info.LastRunTime.ToString('o') }
            if ($info.NextRunTime.Year -gt 1900) { $item.nextRun = $info.NextRunTime.ToString('o') }
        } catch {
            $item.runDetails = 'Unavailable'
        }
        $item
    }
}

$os = Get-CimInstance Win32_OperatingSystem
$cpu = Get-CimInstance Win32_PerfFormattedData_PerfOS_Processor -Filter "Name='_Total'"
@{
    resources = @{cpu=$cpu.PercentProcessorTime; total=$os.TotalVisibleMemorySize; free=$os.FreePhysicalMemory}
    serviceObserved = [datetime]::UtcNow.ToString('o')
    service = @(Get-CimInstance Win32_Service -Property Name,State,StartMode,ProcessId |
        Select-Object Name,@{n='state';e={$_.State}},@{n='start';e={$_.StartMode}},@{n='pid';e={$_.ProcessId}})
    process = @(Get-CimInstance Win32_Process -Property Name,ProcessId,ParentProcessId,CreationDate,WorkingSetSize |
        Where-Object CreationDate | Select-Object Name,@{n='pid';e={$_.ProcessId}},@{n='parent';e={$_.ParentProcessId}},
            @{n='created';e={$_.CreationDate.ToUniversalTime().ToString('o')}},@{n='workingSet';e={$_.WorkingSetSize}})
    task = @(Get-TaskInventory)
    disk = @(Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | Select-Object @{n='Name';e={$_.DeviceID}},Size,FreeSpace)
} | ConvertTo-Json -Depth 6 -Compress
