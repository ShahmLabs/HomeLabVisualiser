<#
.SYNOPSIS
Read storage wear for a selected disk.
.DESCRIPTION
Match a single drive by identity hash and report its health through the supplied memory map.
.EXAMPLE
Use the desktop drive health view
.NOTES
Name: DriveWear.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Parameters: None
Execution: Application
Trigger: Desktop drive health launcher
Dependencies: Windows Storage CIM provider and shared memory
Permissions: Read drive reliability data
Inputs: Injected drive hash and map token
Outputs: Drive health values in the caller map
Logging: Launcher status
ExitCodes: 2 ambiguous disk identity, 3 unavailable wear data, 0 success
SideEffects: Writes one shared memory result
Recovery: Refresh drive inventory and retry from the desktop
#>
# Embedded one-shot reader with a validated drive hash and random output map name.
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
$physical = @(Get-CimInstance -Namespace $ns -ClassName MSFT_PhysicalDisk -Filter 'BusType<>15 AND BusType<>16' -OperationTimeoutSec 5 |
    Where-Object { $_.DeviceId -eq "$($drive.Index)" -and "$($_.SerialNumber)".Trim() -eq $serial })
if ($physical.Count -ne 1) { exit 2 }
$map = [IO.MemoryMappedFiles.MemoryMappedFile]::OpenExisting('Local\HomelabDrive-MAP_TOKEN')
$view = $map.CreateViewAccessor(0,64)
try {
    try {
        $predictions = @(Get-CimInstance -Namespace root/wmi -ClassName MSStorageDriver_FailurePredictStatus -OperationTimeoutSec 4 |
            Where-Object { $_.Active -and $_.InstanceName -eq ($drive.PNPDeviceID + '_0') })
        if ($predictions.Count -eq 1 -and $null -ne $predictions[0].PredictFailure) {
            $view.Write(0,[long]$predictions[0].PredictFailure)
        }
    } catch {}
    $result = Invoke-CimMethod -Namespace $ns -ClassName PS_StorageCmdlets -MethodName GetStorageReliabilityCounter -Arguments @{PhysicalDisk=$physical[0]} -OperationTimeoutSec 8
    $counter = @($result.StorageReliabilityCounter)
    if ($result.ReturnValue -eq 0 -and $counter.Count -eq 1) {
        $offset = 0
        foreach ($field in 'Wear','Temperature','TemperatureMax','PowerOnHours','ReadErrorsUncorrected','WriteErrorsUncorrected','StartStopCycleCount') {
            $offset += 8
            $value = $counter[0].$field
            if ($null -eq $value -or $value -lt 0 -or $value -ge [long]::MaxValue) { continue }
            if ($field -eq 'Wear' -and ($physical[0].MediaType -ne 4 -or $value -gt 100)) { continue }
            if ($field -like 'Temperature*' -and ($value -eq 0 -or $value -gt 150)) { continue }
            $view.Write($offset,[long]$value)
        }
    }
} catch {
    if ($view.ReadInt64(0) -eq -1) { exit 3 }
} finally {
    $view.Dispose()
    $map.Dispose()
}
