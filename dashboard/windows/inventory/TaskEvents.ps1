<#
.SYNOPSIS
Read scheduler events or mobile host status.
.DESCRIPTION
Return records since a cursor or inspect AWAC mobile activity.
.PARAMETER LastRecord
Previous event record ID. Defaults to zero.
.PARAMETER LastAt
Previous event timestamp in Unix milliseconds. Defaults to zero.
.PARAMETER Mobile
Summarize skipped mobile launches. Off by default.
.PARAMETER MobileAccess
Report visible host and controller state. Off by default.
.EXAMPLE
.\TaskEvents.ps1 -MobileAccess
.NOTES
Name: TaskEvents.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Application
Trigger: Inventory collector
Dependencies: PowerShell 7, ScheduledTasks and Windows event log
Permissions: Read Task Scheduler events and process metadata
Inputs: Operational log or AWAC process and task state
Outputs: JSON event rows or mobile status when available
Logging: Standard output and PowerShell errors
ExitCodes: Success returns normally. Unhandled errors fail the invocation.
SideEffects: Read-only inspection
Recovery: Omit cursor values to collect recent events again
#>
param([long]$LastRecord = 0, [long]$LastAt = 0, [switch]$Mobile, [switch]$MobileAccess)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
if ($MobileAccess) {
    $hosts = @(Get-Process -Name awac-mobile-host -ErrorAction SilentlyContinue)
    $pathState = 'Unavailable'
    if ($hosts.Count -gt 1) { $pathState = 'Multiple' }
    elseif ($hosts.Count -eq 1 -and $hosts[0].Path) {
        $pathState = $hosts[0].Path -ieq 'C:\Program Files\HomeLab\AWAC\Mobile\awac-mobile-host.exe' ? 'Matches' : 'Mismatch'
    }
    $task = Get-ScheduledTask -TaskPath '\HomeLab\Applications\AWAC\' -TaskName 'StartController' -ErrorAction SilentlyContinue
    $state = !$task ? 'Unavailable' : ($task.State -eq 'Running' ? 'Running' : 'Not running')
    @{host=$pathState; controller=$state} | ConvertTo-Json -Compress
    return
}
if ($Mobile) {
    $filter = @{LogName='Microsoft-Windows-TaskScheduler/Operational'; Id=322; TaskName='\HomeLab\Applications\AWAC\StartMobileHost'}
    $count = 0
    foreach ($event in Get-WinEvent -FilterHashtable $filter -MaxEvents 256) {
        $fields = ([xml]$event.ToXml()).Event.EventData.Data
        $id = ($fields | Where-Object Name -eq 'TaskInstanceId').InnerText
        if (!$id -or ([guid]$id) -eq [guid]::Empty) { break }
        $at = ([DateTimeOffset]$event.TimeCreated).ToUnixTimeSeconds()
        if (!$count) { $instance = $id; $latest = $at }
        if ($instance -ne $id) { break }
        $first = $at
        $count++
    }
    if ($count) { @{skipped=$count; first=$first; latest=$latest} | ConvertTo-Json -Compress }
    return
}
$filter = @{LogName='Microsoft-Windows-TaskScheduler/Operational'; Id=100,101,102,107,110,111,118,119,200,201,203,328}
$limit = if ($LastRecord -gt 0) { 128 } else { 500 }
while ($true) {
    $events = @(Get-WinEvent -FilterHashtable $filter -MaxEvents $limit)
    $overlap = $false
    if ($LastRecord -gt 0) {
        foreach ($item in $events) {
            if ($item.RecordId -eq $LastRecord -and ([DateTimeOffset]$item.TimeCreated).ToUnixTimeMilliseconds() -eq $LastAt) {
                $overlap = $true
                break
            }
        }
    }
    if ($overlap -or $events.Count -lt $limit -or $limit -eq 500) { break }
    $limit = 500
}
$rows = foreach ($event in $events) {
    $data = @{}
    foreach ($field in ([xml]$event.ToXml()).Event.EventData.Data) {
        if ($field.Name -in 'TaskName','ResultCode','InstanceId','TaskInstanceId','UserContext') {
            $data[$field.Name] = $field.InnerText
        }
    }
    if (!$data.TaskName) { continue }
    $row = @{
        task = $data.TaskName
        event = $event.Id
        record = $event.RecordId
        run = $data.InstanceId ?? $data.TaskInstanceId ?? $event.ActivityId?.ToString()
        result = $data.ResultCode
        at = ([DateTimeOffset]$event.TimeCreated).ToUnixTimeMilliseconds()
    }
    if ($event.Id -eq 100 -and $data.TaskName -eq '\HomeLab\Applications\AWAC\MaintainWhisperSubsMonitoring' -and
        $data.UserContext -in 'NT AUTHORITY\SYSTEM','S-1-5-18') {
        $row.syncSystem = $true
    }
    $row
    if ($overlap -and $event.RecordId -eq $LastRecord) { break }
}
ConvertTo-Json -InputObject @($rows) -Compress
