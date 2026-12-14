param([switch]$SkipUdp)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$namespace = 'root/StandardCimv2'
$adapters = Get-CimInstance -Namespace $namespace -ClassName MSFT_NetAdapter -Filter 'Hidden=FALSE' -Property Name,
    InterfaceGuid,InterfaceIndex,InterfaceOperationalStatus,InterfaceAdminStatus,OperationalStatusDownMediaDisconnected,
    OperationalStatusDownDefaultPortNotAuthenticated,OperationalStatusDownLowPowerState
$stats = @{}
foreach ($item in Get-CimInstance -Namespace $namespace -ClassName MSFT_NetAdapterStatisticsSettingData -Property InstanceID,ReceivedBytes,SentBytes) {
    if ($item.InstanceID) { $stats[$item.InstanceID] = $item }
}
function Get-InterfaceState($adapter) {
    switch ($adapter.InterfaceOperationalStatus) {
        1 { 'Up' }
        2 {
            if ($adapter.InterfaceAdminStatus -eq 2) { return 'Disabled' }
            $reasons = @(
                if ($adapter.OperationalStatusDownDefaultPortNotAuthenticated) { 'Not Authenticated' }
                if ($adapter.OperationalStatusDownMediaDisconnected) { 'Disconnected' }
                if ($adapter.OperationalStatusDownLowPowerState) { 'Low Power State' }
            )
            if ($reasons.Count) { $reasons -join ', ' } else { 'Down' }
        }
        3 { 'Testing' }
        5 { 'Dormant' }
        6 { 'Not Present' }
        7 { 'Lower Layer Down' }
        default { 'Unknown' }
    }
}
$addresses = Get-CimInstance -Namespace $namespace -ClassName MSFT_NetIPAddress -Property InterfaceIndex,IPAddress
$tcp = Get-CimInstance -Namespace $namespace -ClassName MSFT_NetTCPConnection -Property State,LocalAddress,LocalPort,OwningProcess,CreationTime
$states = @('Unknown','Closed','Listen','SynSent','SynReceived','Established','FinWait1','FinWait2',
            'CloseWait','Closing','LastAck','TimeWait','DeleteTCB')
@{
    interfaces = @(foreach ($adapter in $adapters) {
        $sample = $stats[$adapter.InterfaceGuid]
        @{
            name = $adapter.Name
            id = $adapter.InterfaceGuid
            index = $adapter.InterfaceIndex
            state = Get-InterfaceState $adapter
            addresses = @(foreach ($address in $addresses) {
                if ($address.InterfaceIndex -eq $adapter.InterfaceIndex) { $address.IPAddress }
            })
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
    udp = @(if (!$SkipUdp) {
        Get-CimInstance -Namespace $namespace -ClassName MSFT_NetUDPEndpoint -Property LocalAddress,LocalPort,OwningProcess |
            Group-Object LocalAddress,OwningProcess | ForEach-Object {
                $first = $_.Group[0]
                @{LocalAddress=$first.LocalAddress; OwningProcess=$first.OwningProcess
                  ports=@($_.Group.LocalPort | Sort-Object -Unique)}
            }
    })
    listeners = @($tcp | Where-Object State -eq 2 |
        Select-Object LocalAddress,LocalPort,OwningProcess,@{n='created';e={
            if ($_.CreationTime) { $_.CreationTime.ToUniversalTime().ToString('o') }
        }})
} | ConvertTo-Json -Depth 5 -Compress
