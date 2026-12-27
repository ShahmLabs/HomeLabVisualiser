<#
.SYNOPSIS
Collect network inventory.
.DESCRIPTION
Serialize Windows network observations for the local collector.
.PARAMETER SkipUdp
Omit UDP endpoint collection. Off by default.
.EXAMPLE
.\NetworkInventory.ps1 -SkipUdp
.NOTES
Name: NetworkInventory.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Application
Trigger: Inventory collector
Dependencies: Windows network cmdlets
Permissions: Read local network information
Inputs: Local interfaces and endpoints
Outputs: JSON report
Logging: Standard output and PowerShell errors
ExitCodes: Success returns normally. Unhandled errors fail the invocation.
SideEffects: Read-only collection
Recovery: Retry after network services are available
#>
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
function Get-FirewallSummary {
    try {
        $policy = New-Object -ComObject HNetCfg.FwPolicy2
        $profiles = @(foreach ($id in 1,2,4) {
            @{
                id=$id
                name=@{1='Domain';2='Private';4='Public'}[$id]
                active=[bool]($policy.CurrentProfileTypes -band $id)
                enabled=$policy.FirewallEnabled($id)
                blockAll=$policy.BlockAllInboundTraffic($id)
                inbound=@('Block','Allow')[$policy.DefaultInboundAction($id)]
                outbound=@('Block','Allow')[$policy.DefaultOutboundAction($id)]
                allowRules=0
                blockRules=0
            }
        })
        try {
            $categories = @(foreach ($entry in Get-CimInstance -Namespace $namespace -ClassName MSFT_NetConnectionProfile -ErrorAction Stop) {
                if ($entry.NetworkCategory -in 0,1,2) {
                    @{index=$entry.InterfaceIndex; profile=@('Public','Private','Domain')[[int]$entry.NetworkCategory]}
                }
            })
        } catch { $categories = @() }
        $ports = @{}
        foreach ($rule in $policy.Rules) {
            if (!$rule.Enabled -or $rule.Direction -ne 1) { continue }
            $key = if ($rule.Action -eq 1) { 'allowRules' } else { 'blockRules' }
            $mask = $rule.Profiles
            foreach ($profile in $profiles) {
                if ($mask -band $profile.id) { $profile[$key]++ }
            }
            if ($rule.Protocol -ne 6 -or !($mask -band $policy.CurrentProfileTypes)) { continue }
            foreach ($port in ($rule.LocalPorts -split ',')) {
                if ($port.Trim() -notmatch '^[0-9]{1,5}$') { continue }
                $number = $port.Trim()
                if (!$ports.ContainsKey($number)) { $ports[$number]=@{allowRules=0;blockRules=0} }
                $ports[$number][$key]++
            }
        }
        return @{profiles=$profiles;ports=$ports;categories=$categories}
    } catch {
        return @{unavailable=$true}
    }
}
$addresses = Get-CimInstance -Namespace $namespace -ClassName MSFT_NetIPAddress -Property InterfaceIndex,InterfaceAlias,IPAddress
$tcp = Get-CimInstance -Namespace $namespace -ClassName MSFT_NetTCPConnection -Property State,LocalAddress,LocalPort,RemoteAddress,RemotePort,OwningProcess,CreationTime
$states = @('Unknown','Closed','Listen','SynSent','SynReceived','Established','FinWait1','FinWait2',
            'CloseWait','Closing','LastAck','TimeWait','DeleteTCB')
$report = @{
    firewall = Get-FirewallSummary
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
    }
    foreach ($group in $addresses | Group-Object InterfaceIndex) {
        $first = $group.Group[0]
        if ($first.InterfaceIndex -notin $adapters.InterfaceIndex) {
            @{
                name = $first.InterfaceAlias
                id = "ip-$($first.InterfaceIndex)"
                index = $first.InterfaceIndex
                state = 'Unknown'
                addresses = @($group.Group.IPAddress)
            }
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
}
# Recheck process creation after both socket tables. The collector pairs these with its earlier Windows scan.
$report.owners = @(try {
    foreach ($proc in Get-CimInstance Win32_Process -Property ProcessId,CreationDate) {
        if ($proc.ProcessId -and $proc.CreationDate) {
            @{pid=$proc.ProcessId; created=$proc.CreationDate.ToUniversalTime().ToString('o')}
        }
    }
} catch {})
$report.connections = @(foreach ($s in $tcp) {
    if ($s.State -in 3,4,5,8 -and $s.OwningProcess) {
        @{pid=$s.OwningProcess; state=$states[[int]$s.State]; address=$s.LocalAddress; port=$s.LocalPort
          peer=$s.RemoteAddress; peerPort=$s.RemotePort}
    }
})
$report | ConvertTo-Json -Depth 5 -Compress
