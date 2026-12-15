# Embedded one-shot reader. Only a validated SHA-256 drive identity is substituted.
$ErrorActionPreference = 'Stop'
$env:PSModulePath = "$PSHOME\Modules"
$ns = 'root/Microsoft/Windows/Storage'
$matchesById = @(foreach ($drive in Get-CimInstance Win32_DiskDrive -OperationTimeoutSec 5) {
    $identity = [Text.Encoding]::UTF8.GetBytes("$($drive.PNPDeviceID)|$($drive.SerialNumber)")
    if ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($identity)) -ceq 'DRIVE_HASH') { $drive }
})
if ($matchesById.Count -ne 1) { exit 2 }
$drive = $matchesById[0]
$serial = "$($drive.SerialNumber)".Trim()
if (!$serial) { exit 2 }
$ssd = @(Get-CimInstance -Namespace $ns -ClassName MSFT_PhysicalDisk -Filter 'MediaType=4 AND BusType<>15 AND BusType<>16' -OperationTimeoutSec 5 |
    Where-Object { $_.DeviceId -eq "$($drive.Index)" -and "$($_.SerialNumber)".Trim() -eq $serial })
if ($ssd.Count -ne 1) { exit 2 }
# Use the same provider method as Get-StorageReliabilityCounter -PhysicalDisk.
$result = Invoke-CimMethod -Namespace $ns -ClassName PS_StorageCmdlets -MethodName GetStorageReliabilityCounter -Arguments @{PhysicalDisk=$ssd[0]} -OperationTimeoutSec 8
if ($result.ReturnValue -ne 0) { exit 3 }
$counter = @($result.StorageReliabilityCounter)
if ($counter.Count -ne 1 -or $null -eq $counter[0].Wear -or $counter[0].Wear -gt 100) { exit 3 }
# Reserve low exit codes for failed reads. Zero wear is a valid observation.
exit (1000 + [int]$counter[0].Wear)
