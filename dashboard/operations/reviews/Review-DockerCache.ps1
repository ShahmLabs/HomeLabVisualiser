<#
.SYNOPSIS
Review Docker cache maintenance.
.DESCRIPTION
Preview the scheduled worker or run its idle checks and cache maintenance.
.PARAMETER Approve
Optional reviewed schedule fingerprint.
.PARAMETER Run
Execute maintenance instead of reviewing registration. Off by default.
.EXAMPLE
.\Review-DockerCache.ps1
.NOTES
Name: Review-DockerCache.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Scheduled
Trigger: \HomeLab\Applications\HomeLabVisualiser\RefreshDockerCache
Dependencies: PowerShell 7.4, Docker Desktop, WSL and Task Scheduler
Permissions: Desktop user with Docker access
Inputs: Worker identity, Docker state and cache usage
Outputs: Task review or cache maintenance result
Logging: Standard output and PowerShell errors
ExitCodes: Success returns normally. Unhandled errors fail the invocation.
SideEffects: Can register the worker or release idle cache
Recovery: Restore the prior task export. Cache repopulates on demand.
#>
#Requires -Version 7.4
[CmdletBinding(DefaultParameterSetName='Review')]
param([Parameter(ParameterSetName='Review')][string]$Approve,
      [Parameter(ParameterSetName='Run',Mandatory)][switch]$Run)
$ErrorActionPreference='Stop'
$taskPath='\HomeLab\Applications\HomeLabVisualiser\'
$task='RefreshDockerCache'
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
    # The root GET is Kuma. Any other activity, missing history or startup skips WebUI.
    $idle='skip'
    $docker='C:\Program Files\Docker\Docker\resources\bin\docker.exe'
    $web=& $docker --context desktop-linux inspect --format '{{.Id}} {{index .Config.Labels "com.docker.compose.project"}} {{.State.Health.Status}} {{.State.StartedAt}}' open-webui 2>$null
    if ($LASTEXITCODE -eq 0 -and $web -match '^([a-f0-9]{64}) local-webui healthy (\S+)$' -and
        [datetimeoffset]::Parse($Matches[2]) -lt [datetimeoffset]::UtcNow.AddMinutes(-15)) {
        $cid=$Matches[1]
        $history=@(& $docker --context desktop-linux logs --since 15m --tail 64 $cid 2>&1)
        if ($LASTEXITCODE -eq 0 -and $history.Count -ge 12 -and $history.Count -lt 64 -and
            !($history -notmatch ' - "GET / HTTP/1\.[01]" 200\s*$')) { $idle=$cid }
    }
    $command=@'
set -eu
cd /sys/fs/cgroup/docker
test -w memory.reclaim
# Report smaller free blocks to Windows even when the guest is fragmented.
order=/sys/module/page_reporting/parameters/page_reporting_order
if test -w "$order" && test "$(cat "$order")" = 5; then echo 2 > "$order"; fi
mib=1048576
if test "$2" != skip && test -d "$2"; then
    (
        cd "$2"
        pid=$(head -1 cgroup.procs)
        test -n "$pid" && test "$(cat /proc/$pid/comm)" = python3 || exit 0
        awk '$4=="01" {busy=1} END{exit busy}' /proc/$pid/net/tcp /proc/$pid/net/tcp6 || exit 0
        anon=$(awk '$1=="anon"{print int($2/1048576)}' memory.stat)
        swap=$(cat memory.swap.current)
        free=$(awk '$1=="SwapFree:"{print $2}' /proc/meminfo)
        if test "$anon" -ge 448 && test "$swap" -le $((256*mib)) && test "$free" -ge 1048576; then
            echo "$((128*mib)) swappiness=max" > memory.reclaim || echo "webui reclaim incomplete"
            echo "webui idle swap before $swap after $(cat memory.swap.current)"
        fi
    )
fi
# Avoid repeatedly targeting mapped binaries and shared memory across active services.
cache=$(awk '$1=="file"{f=$2} $1=="file_mapped" || $1=="shmem"{if($2>mapped)mapped=$2} $1=="file_dirty" || $1=="file_writeback"{keep+=$2} END{print int((f-mapped-keep)/1048576)}' memory.stat)
amount=$((cache-$1))
if test "$amount" -lt 256; then echo "idle $cache"; exit 0; fi
test "$amount" -le 768 || amount=768
before=$(cat memory.current)
echo "$((amount*mib)) swappiness=0" >memory.reclaim
echo "requested $amount cache $cache before $before after $(cat memory.current)"
'@
    $result=& $wsl -d docker-desktop --exec /bin/sh -c ($command.Replace("`r",'')) sh $reserve $idle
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
$current=Get-ScheduledTask -TaskName $task -TaskPath $taskPath -ErrorAction SilentlyContinue
$previous=$null
if ($current) {
    $oldHash='0AA9647A3B3C1978A4C859516012C5FA1402933AF5B7628263531C69D12395A4'
    $oldScript=Join-Path $folder 'DockerCache-0AA9647A3B3C.ps1'
    $oldArguments='-NoLogo -NoProfile -NonInteractive -WindowStyle Hidden -File "'+$oldScript+'" -Run'
    $oldExe=$pwsh
    if ($current.Actions[0].Execute -eq $exe) {
        $oldExe=$exe
        $oldHash='D7D4A832847B7A1D5E034096A1F70213769B47979553146134ADD4B3352643A3'
        $oldScript=Join-Path $folder 'DockerCache-D7D4A832847B.ps1'
        $oldArguments=$arguments.Replace($script,$oldScript)
    }
    if ($current.Actions.Count -ne 1 -or $current.Actions[0].Execute -ne $oldExe -or $current.Actions[0].Arguments -cne $oldArguments -or
        $current.Principal.RunLevel -ne 'Limited' -or $current.Principal.LogonType -ne 'Interactive' -or
        $current.Principal.UserId -notin $owner,$env:USERNAME -or $current.Triggers[0].Repetition.Interval -ne 'PT2M' -or
        (Get-FileHash -LiteralPath $oldScript).Hash -cne $oldHash) {throw 'Existing task is not the reviewed legacy cache job'}
    $previous=Export-ScheduledTask -InputObject $current
}
$plan=[ordered]@{task=$taskPath+$task;owner=$owner;script=$script;hash=$hash;exe=$exe;arguments=$arguments;minutes=2;runLevel='Limited';previous=$previous}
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
    Set-ScheduledTask -TaskName $task -TaskPath $taskPath -Action $action | Out-Null
} else {
    $principal=New-ScheduledTaskPrincipal -UserId $owner -LogonType Interactive -RunLevel Limited
    $trigger=New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Minutes 2)
    $options=New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Seconds 45) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    Register-ScheduledTask -Description "HomeLabVisualiser | $script | Every two minutes as $owner | Check idle Docker cache with Docker Desktop and WSL | Check Task Scheduler history and retry on the next interval." -TaskPath $taskPath -TaskName $task -Action $action -Trigger $trigger -Settings $options -Principal $principal | Out-Null
}
try {
    $job=Get-ScheduledTask -TaskName $task -TaskPath $taskPath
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
    if ($current) {Set-ScheduledTask -TaskName $task -TaskPath $taskPath -Action $current.Actions | Out-Null}
    throw
}
