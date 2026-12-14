$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$adapters = Get-NetAdapter
$stats = @{}
foreach ($item in Get-NetAdapterStatistics) { $stats[$item.Name] = $item }
$namespace = 'root/StandardCimv2'
$addresses = Get-CimInstance -Namespace $namespace -ClassName MSFT_NetIPAddress
$tcp = Get-CimInstance -Namespace $namespace -ClassName MSFT_NetTCPConnection
$states = @('Unknown','Closed','Listen','SynSent','SynReceived','Established','FinWait1','FinWait2',
            'CloseWait','Closing','LastAck','TimeWait','DeleteTCB')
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
    routes = @(Get-CimInstance -Namespace $namespace -ClassName MSFT_NetRoute |
        Select-Object InterfaceIndex,DestinationPrefix,NextHop,RouteMetric,InterfaceMetric)
    states = @($tcp | Group-Object State | ForEach-Object {
        $code = [int]$_.Group[0].State
        $name = if ($code -eq 100) { 'Bound' } elseif ($code -lt $states.Length) { $states[$code] } else { 'Unknown' }
        @{Name=$name; Count=$_.Count}
    })
    udp = @(Get-CimInstance -Namespace $namespace -ClassName MSFT_NetUDPEndpoint | Group-Object LocalAddress,OwningProcess | ForEach-Object {
        $first = $_.Group[0]
        @{LocalAddress=$first.LocalAddress; OwningProcess=$first.OwningProcess
          ports=@($_.Group.LocalPort | Sort-Object -Unique)}
    })
    listeners = @($tcp | Where-Object State -eq 2 |
        Select-Object LocalAddress,LocalPort,OwningProcess,@{n='created';e={
            if ($_.CreationTime) { $_.CreationTime.ToUniversalTime().ToString('o') }
        }})
} | ConvertTo-Json -Depth 5 -Compress
