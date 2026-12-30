#requires -Version 7.5
[CmdletBinding()]
param([switch]$Check)
$ErrorActionPreference = 'Stop'
$dir = 'C:\ProgramData\HomeLab\AWAC\whispersubs-monitor-v15'
$module = Join-Path $dir 'KumaSync.py'
$monitor = Join-Path $dir 'HlvKumaMonitor.py'
$payload = Join-Path $PSScriptRoot 'KumaSync.py'
$controllerHash = 'E0F3D3E866316A54772D613713100ADE2BC729BF8ACC19313A268751116D681A'
$previousMonitorHash = 'CE9311D89460BAED15BDB856E653EB8934D28789D6FD39C5C4C9BCD676197FFA'
$priorTimerHash = 'D227B086B45B9B53C471F67694D1243A7965AAEBD4EFBB3257E8BE8E1B1CC3E5'
$monitorHash = '4A02EF69351F7B33D4C7D9DAD73C7126AE4C4EDE67BA1A7A45320C5D5BE0E845'

function Get-RegularHash($file) {
    if ([IO.File]::GetAttributes($file) -band [IO.FileAttributes]::ReparsePoint) { throw "Linked file: $file" }
    (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash
}
$state = 'C:\Program Files\HomeLab\AWAC\Controller\state'
if ([IO.Directory]::ResolveLinkTarget('C:\ProgramData\HomeLab\AWAC',$true).FullName -ine $state) {
    throw 'Unexpected AWAC state target'
}
foreach ($folder in 'C:\ProgramData\HomeLab',$state,$dir) {
    if ([IO.File]::GetAttributes($folder) -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected monitor directory link' }
}
if ((Get-RegularHash $payload) -cne $monitorHash) { throw 'Unexpected HLV monitor build' }
if ((Get-RegularHash "$dir\KumaRPC.js") -cne '361BC4634BDF36D3CF17CBC69394716A859FEEC3B50FBB38855DB65512CC1E81') {
    throw 'Unrecognized Kuma RPC helper'
}
$installed = Get-RegularHash $module
if ($installed -cne $controllerHash -and
    ($installed -cne $previousMonitorHash -or (Get-RegularHash "$module.before-hlv") -cne $controllerHash)) {
    throw 'Unrecognized AWAC module or rollback copy'
}
if ([IO.File]::Exists($monitor) -and (Get-RegularHash $monitor) -cnotin $previousMonitorHash,$priorTimerHash,$monitorHash) { throw 'Unexpected HLV monitor file' }
$path = '\HomeLab\Applications\AWAC\'
$name = 'MaintainWhisperSubsMonitoring'
$task = Get-ScheduledTask -TaskPath $path -TaskName $name
$python = 'C:\Program Files\HomeLab\AWAC\Runtime\Scripts\python.exe'
$oldArgs = '-I "' + $module + '"'
$newArgs = '-I "' + $monitor + '"'
if (@($task.Actions).Count -ne 1 -or $task.Actions[0].Execute -ine $python -or
    $task.Actions[0].Arguments -cnotin $oldArgs,$newArgs -or $task.Actions[0].WorkingDirectory) {
    throw 'Monitoring task changed'
}
if ($Check) { return }

# The controller imports the original module by exact hash. Only the timer runs HLV's copy.
if (![IO.File]::Exists($monitor)) {
    [IO.File]::Copy($payload,$monitor,$false)
} elseif ((Get-RegularHash $monitor) -cin $previousMonitorHash,$priorTimerHash) {
    $prior = Get-RegularHash $monitor
    $temp = "$monitor.$([guid]::NewGuid()).new"
    try {
        [IO.File]::Copy($payload,$temp,$false)
        if ((Get-RegularHash $temp) -cne $monitorHash -or (Get-RegularHash $monitor) -cne $prior) {
            throw 'Monitor changed during upgrade'
        }
        [IO.File]::Replace($temp,$monitor,[NullString]::Value)
    } finally { if ([IO.File]::Exists($temp)) { [IO.File]::Delete($temp) } }
}
if ((Get-RegularHash $monitor) -cne $monitorHash) { throw 'HLV monitor verification failed' }
if ($installed -ceq $previousMonitorHash) {
    $temp = "$module.$([guid]::NewGuid()).new"
    try {
        [IO.File]::Copy("$module.before-hlv",$temp,$false)
        if ((Get-RegularHash $temp) -cne $controllerHash -or (Get-RegularHash $module) -cne $previousMonitorHash) {
            throw 'Controller helper changed during restoration'
        }
        [IO.File]::Replace($temp,$module,[NullString]::Value)
    } finally { if ([IO.File]::Exists($temp)) { [IO.File]::Delete($temp) } }
}
if ((Get-RegularHash $module) -cne $controllerHash) { throw 'Controller helper verification failed' }
if ($task.Actions[0].Arguments -ceq $oldArgs) {
    $action = New-ScheduledTaskAction -Execute $python -Argument $newArgs
    Set-ScheduledTask -TaskPath $path -TaskName $name -Action $action | Out-Null
}
if ((Get-ScheduledTask -TaskPath $path -TaskName $name).Actions[0].Arguments -cne $newArgs) {
    throw 'Monitoring task update failed'
}
