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
    [void][Reflection.Assembly]::LoadFrom($path)
    $computer = [LibreHardwareMonitor.Hardware.Computer]::new()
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
