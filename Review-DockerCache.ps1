#Requires -Version 7.4
[CmdletBinding(DefaultParameterSetName='Review')]
param([Parameter(ParameterSetName='Review')][string]$Approve,
      [Parameter(ParameterSetName='Run',Mandatory)][switch]$Run)
$ErrorActionPreference='Stop'
$task='Homelab Visualizer - Docker cache'
$folder=Join-Path $env:LOCALAPPDATA 'HomelabVisualizer'
$wsl="$env:SystemRoot\System32\wsl.exe"
if ($Run) {
    $running=(& $wsl --list --running --quiet) -replace "\x00",''
    if ($LASTEXITCODE -ne 0) { throw 'Cannot determine WSL state' }
    if ('docker-desktop' -notin $running) { return }
    $vm=Get-Process vmmemWSL -ErrorAction SilentlyContinue
    if (!$vm -or $vm.WorkingSet64 -lt 6GB) { return }
    $available=[int]((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory/1024)
    $reserve=if ($available -lt 8192) { 768 } else { 1536 }
    $command=@'
set -eu
cd /sys/fs/cgroup/docker
test -w memory.reclaim
# Limit each request to estimated clean file cache. No forced swap or global cache flush.
mib=1048576
cache=$(awk '$1=="file"{f=$2} $1=="shmem" || $1=="file_dirty" || $1=="file_writeback"{keep+=$2} END{print int((f-keep)/1048576)}' memory.stat)
amount=$((cache-$1))
if test "$amount" -lt 256; then echo "idle $cache"; exit 0; fi
test "$amount" -le 768 || amount=768
before=$(cat memory.current)
echo "$((amount*mib)) swappiness=0" >memory.reclaim
echo "requested $amount cache $cache before $before after $(cat memory.current)"
'@
    $result=& $wsl -d docker-desktop --exec /bin/sh -c ($command.Replace("`r",'')) sh $reserve
    if ($LASTEXITCODE -ne 0) { throw 'Docker cache request failed' }
    "$([datetimeoffset]::Now.ToString('o')) availableMiB=$available $result" | Set-Content -LiteralPath "$folder\docker-cache-status.txt"
    return
}
$hash=(Get-FileHash -LiteralPath $PSCommandPath).Hash
$script=Join-Path $folder ("DockerCache-"+$hash.Substring(0,12)+'.ps1')
$owner=[Security.Principal.WindowsIdentity]::GetCurrent().Name
$pwsh='C:\Program Files\PowerShell\7\pwsh.exe'
$exe=Join-Path (Split-Path (Get-Command python.exe).Source) 'pythonw.exe'
if (!(Test-Path -LiteralPath $exe)) {throw 'Windowless Python is required'}
$arguments='-I -S -B -c "import sys,subprocess as s;sys.exit(s.call(sys.argv[1:],creationflags=s.CREATE_NO_WINDOW))" "'+$pwsh+'" -NoLogo -NoProfile -NonInteractive -File "'+$script+'" -Run'
$current=Get-ScheduledTask -TaskName $task -TaskPath '\' -ErrorAction SilentlyContinue
$previous=$null
if ($current) {
    $oldHash='0AA9647A3B3C1978A4C859516012C5FA1402933AF5B7628263531C69D12395A4'
    $oldScript=Join-Path $folder 'DockerCache-0AA9647A3B3C.ps1'
    $oldArguments='-NoLogo -NoProfile -NonInteractive -WindowStyle Hidden -File "'+$oldScript+'" -Run'
    if ($current.Actions.Count -ne 1 -or $current.Actions[0].Execute -ne $pwsh -or $current.Actions[0].Arguments -cne $oldArguments -or
        $current.Principal.RunLevel -ne 'Limited' -or $current.Principal.LogonType -ne 'Interactive' -or
        $current.Principal.UserId -notin $owner,$env:USERNAME -or $current.Triggers[0].Repetition.Interval -ne 'PT2M' -or
        (Get-FileHash -LiteralPath $oldScript).Hash -cne $oldHash) {throw 'Existing task is not the reviewed legacy cache job'}
    $previous=Export-ScheduledTask -InputObject $current
}
$plan=[ordered]@{task=$task;owner=$owner;script=$script;hash=$hash;exe=$exe;arguments=$arguments;minutes=2;runLevel='Limited';previous=$previous}
$fingerprint=[Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes(($plan|ConvertTo-Json -Compress))))
if (!$Approve) {return $fingerprint}
if ($Approve -cne $fingerprint) {throw 'Plan changed'}

if (!(Test-Path -LiteralPath $script)) {[IO.File]::Copy($PSCommandPath,$script)}
if ((Get-FileHash -LiteralPath $script).Hash -cne $hash) {throw 'Script mismatch'}
$action=New-ScheduledTaskAction -Execute $exe -Argument $arguments
if ($current) {
    if ($current.State -ne 'Ready') {throw 'Wait for the cache task to be idle'}
    $original=Join-Path $folder "DockerCache-$fingerprint.xml"
    [IO.File]::WriteAllText($original,$previous,[Text.Encoding]::Unicode)
    if ([IO.File]::ReadAllText($original) -cne $previous) {throw 'Task export failed'}
    Set-ScheduledTask -TaskName $task -TaskPath '\' -Action $action | Out-Null
} else {
    $principal=New-ScheduledTaskPrincipal -UserId $owner -LogonType Interactive -RunLevel Limited
    $trigger=New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Minutes 2)
    $options=New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Seconds 45) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    Register-ScheduledTask -TaskName $task -Action $action -Trigger $trigger -Settings $options -Principal $principal | Out-Null
}
try {
    $job=Get-ScheduledTask -TaskName $task -TaskPath '\'
    if ($job.Actions.Count -ne 1 -or $job.Actions[0].Execute -ne $exe -or $job.Actions[0].Arguments -cne $arguments -or
        $job.Principal.RunLevel -ne 'Limited' -or $job.Principal.LogonType -ne 'Interactive' -or
        $job.Triggers[0].Repetition.Interval -ne 'PT2M') {throw 'Task verification failed'}
    $previousRun=(Get-ScheduledTaskInfo -InputObject $job).LastRunTime
    Start-ScheduledTask -InputObject $job
    $deadline=(Get-Date).AddSeconds(48)
    do {
        Start-Sleep -Milliseconds 500
        $result=Get-ScheduledTaskInfo -InputObject $job
    } while (($result.LastRunTime -eq $previousRun -or $result.LastTaskResult -eq 267009) -and (Get-Date) -lt $deadline)
    if ($result.LastRunTime -eq $previousRun -or $result.LastTaskResult -ne 0) {throw 'Background execution failed'}
    $result | Select-Object LastRunTime,LastTaskResult,NextRunTime
} catch {
    if ($current) {Set-ScheduledTask -TaskName $task -TaskPath '\' -Action $current.Actions | Out-Null}
    throw
}
