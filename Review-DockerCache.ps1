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
$exe='C:\Program Files\PowerShell\7\pwsh.exe'
$arguments='-NoLogo -NoProfile -NonInteractive -WindowStyle Hidden -File "'+$script+'" -Run'
$plan=[ordered]@{task=$task;owner=$owner;script=$script;hash=$hash;exe=$exe;arguments=$arguments;minutes=2;runLevel='Limited'}
$fingerprint=[Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes(($plan|ConvertTo-Json -Compress))))
if (!$Approve) {return $fingerprint}
if ($Approve -cne $fingerprint) {throw 'Plan changed'}
if (Get-ScheduledTask -TaskName $task -TaskPath '\' -ErrorAction SilentlyContinue) {throw 'Task already registered'}
if (!(Test-Path -LiteralPath $script)) {[IO.File]::Copy($PSCommandPath,$script)}
if ((Get-FileHash -LiteralPath $script).Hash -cne $hash) {throw 'Script mismatch'}
$action=New-ScheduledTaskAction -Execute $exe -Argument $arguments
$principal=New-ScheduledTaskPrincipal -UserId $owner -LogonType Interactive -RunLevel Limited
$trigger=New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Minutes 2)
$options=New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Seconds 45) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $task -Action $action -Trigger $trigger -Settings $options -Principal $principal | Out-Null
$job=Get-ScheduledTask -TaskName $task -TaskPath '\'
if ($job.Actions.Count -ne 1 -or $job.Actions[0].Execute -ne $exe -or $job.Actions[0].Arguments -cne $arguments -or
    $job.Principal.RunLevel -ne 'Limited' -or $job.Principal.LogonType -ne 'Interactive' -or
    $job.Triggers[0].Repetition.Interval -ne 'PT2M') {throw 'Task verification failed'}
Start-ScheduledTask -InputObject $job
