$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$adapters = Get-NetAdapter
$stats = @{}
foreach ($item in Get-NetAdapterStatistics) { $stats[$item.Name] = $item }
$addresses = Get-NetIPAddress
$tcp = Get-NetTCPConnection
@{
    interfaces = @(foreach ($adapter in $adapters) {
        $sample = $stats[$adapter.Name]
        @{
            name = $adapter.Name
            id = $adapter.InterfaceGuid
            index = $adapter.ifIndex
            state = [string]$adapter.Status
            addresses = @($addresses | Where-Object InterfaceIndex -eq $adapter.ifIndex | ForEach-Object IPAddress)
            received = $sample.ReceivedBytes
            sent = $sample.SentBytes
        }
    })
    routes = @(Get-NetRoute -PolicyStore ActiveStore |
        Select-Object InterfaceIndex,DestinationPrefix,NextHop,RouteMetric,InterfaceMetric)
    states = @($tcp | Group-Object State | Select-Object Name,Count)
    udp = @(Get-NetUDPEndpoint | Group-Object LocalAddress,OwningProcess | ForEach-Object {
        $first = $_.Group[0]
        @{LocalAddress=$first.LocalAddress; OwningProcess=$first.OwningProcess
          ports=@($_.Group.LocalPort | Sort-Object -Unique)}
    })
    listeners = @($tcp | Where-Object State -eq 'Listen' |
        Select-Object LocalAddress,LocalPort,OwningProcess,@{n='created';e={
            if ($_.CreationTime) { $_.CreationTime.ToUniversalTime().ToString('o') }
        }})
} | ConvertTo-Json -Depth 5 -Compress
