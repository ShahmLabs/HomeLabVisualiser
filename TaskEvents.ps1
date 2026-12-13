$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$filter = @{LogName='Microsoft-Windows-TaskScheduler/Operational'; Id=100,101,102,107,110,111,118,119,200,201,203}
$events = Get-WinEvent -FilterHashtable $filter -MaxEvents 500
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
}
ConvertTo-Json -InputObject @($rows) -Compress
