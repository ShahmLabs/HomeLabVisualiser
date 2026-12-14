param([long]$LastRecord = 0, [long]$LastAt = 0)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$filter = @{LogName='Microsoft-Windows-TaskScheduler/Operational'; Id=100,101,102,107,110,111,118,119,200,201,203}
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
        if ($field.Name -in 'TaskName','ResultCode','InstanceId','TaskInstanceId') {
            $data[$field.Name] = $field.InnerText
        }
    }
    if (!$data.TaskName) { continue }
    @{
        task = $data.TaskName
        event = $event.Id
        record = $event.RecordId
        run = $data.InstanceId ?? $data.TaskInstanceId ?? $event.ActivityId?.ToString()
        result = $data.ResultCode
        at = ([DateTimeOffset]$event.TimeCreated).ToUnixTimeMilliseconds()
    }
    if ($overlap -and $event.RecordId -eq $LastRecord) { break }
}
ConvertTo-Json -InputObject @($rows) -Compress
