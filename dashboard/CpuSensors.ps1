<#
.SYNOPSIS
Sample processor temperature and power.
.DESCRIPTION
Verify sensor libraries and publish readings until the parent exits or requests a stop.
.EXAMPLE
Use the desktop CPU sensor view
.NOTES
Name: CpuSensors.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Parameters: None
Execution: Application
Trigger: Desktop sensor launcher
Dependencies: FanControl LibreHardwareMonitorLib and Windows shared memory
Permissions: Sensor access under the desktop launcher
Inputs: Injected parent PID and stop event name
Outputs: Session CPU memory map
Logging: Launcher status
ExitCodes: 0 stop, 2 integrity failure, 3 unavailable CPU readings
SideEffects: Opens sensor handles and a temporary memory map
Recovery: Restore the reviewed sensor package and restart sampling
#>
# Embedded in the desktop binary. Only the random stop event name varies.
$ErrorActionPreference = 'Stop'
$parent = [Diagnostics.Process]::GetProcessById([int]'PARENT_PID')
$deadline = [DateTimeOffset]::UtcNow.AddHours(1)
$stop = [Threading.EventWaitHandle]::OpenExisting('Local\HomelabSensorStop-STOP_TOKEN')
$path = 'C:\Program Files (x86)\FanControl\LibreHardwareMonitorLib.dll'
$expected = '27DBFBA72E4BB9C929D7BB49836F7E60FCC22B23D2957357E944A8F2BD447E90'
for ($part=$path; $part; $part=[IO.Path]::GetDirectoryName($part)) {
    if ([IO.File]::GetAttributes($part) -band [IO.FileAttributes]::ReparsePoint) { exit 2 }
}
$file = [IO.File]::OpenRead($path)
try {
    if ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($file)) -cne $expected) { exit 2 }
    # FanControl needs AccessControl 11 while PowerShell 7.6 already uses version 10.
    $context = [Runtime.Loader.AssemblyLoadContext]::new('CpuSensors')
    $dependencies = @{
        'System.Threading.AccessControl.dll'='77B68DAB3BDFC59F897C4CBBDDAE7C5103E341F6683CD75DEA99655B7C1CF961'
        'Mono.Posix.NETStandard.dll'='BE0215D90462ADBAE5F03D6E5C3A969C9842A866B013DF7A395769C5C352FA7E'
    }
    foreach ($entry in $dependencies.GetEnumerator()) {
        $dll = [IO.Path]::Combine([IO.Path]::GetDirectoryName($path),$entry.Key)
        if ([IO.File]::GetAttributes($dll) -band [IO.FileAttributes]::ReparsePoint) { exit 2 }
        $bytes = [IO.File]::ReadAllBytes($dll)
        if ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)) -cne $entry.Value) { exit 2 }
        [void]$context.LoadFromStream([IO.MemoryStream]::new($bytes))
    }
    $library = $context.LoadFromAssemblyPath($path)
    $computer = $library.CreateInstance('LibreHardwareMonitor.Hardware.Computer')
    $computer.IsCpuEnabled = $true
    $computer.Open()
    $cpus = @($computer.Hardware.Where({$_.HardwareType -eq 'Cpu'}))
    if ($cpus.Count -ne 1) { exit 3 }
    $cpu = $cpus[0]
    $cpu.Update()
    if ($stop.WaitOne(1200)) { exit 0 }
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $map = [IO.MemoryMappedFiles.MemoryMappedFile]::CreateNew("Local\HomelabCpu-$sid",24)
    $view = $map.CreateViewAccessor()
    while (!$parent.HasExited -and [DateTimeOffset]::UtcNow -lt $deadline) {
        $cpu.Update()
        $temperature = $null
        $watts = $null
        foreach ($sensor in $cpu.Sensors) {
            if ($sensor.Name -ne 'CPU Package' -or $null -eq $sensor.Value) { continue }
            if ($sensor.SensorType -eq 'Temperature') { $temperature = $sensor.Value }
            if ($sensor.SensorType -eq 'Power') { $watts = $sensor.Value }
        }
        if ($temperature -le 0 -and $watts -le 0) { exit 3 }
        $view.Write(0,[long]0)
        $view.Write(8,[double]$temperature)
        $view.Write(16,[double]$watts)
        $view.Write(0,[DateTimeOffset]::UtcNow.ToUnixTimeSeconds())
        if ($stop.WaitOne(10000)) { break }
    }
} finally {
    if ($view) { $view.Dispose() }
    if ($map) { $map.Dispose() }
    if ($computer) { $computer.Close() }
    $file.Dispose()
    $stop.Dispose()
}
