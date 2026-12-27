<#
.SYNOPSIS
Review AWAC controller changes for WUD coordination.
.DESCRIPTION
Compare proposed controller changes with the installed files and apply only the reviewed digest.
.EXAMPLE
Get-Help .\ReviewController.ps1 -Full
.NOTES
Name: ReviewController.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual review
Trigger: Developer
Parameters: Approve supplies the digest from the preview. Omit it to review the proposal.
Dependencies: PowerShell 7.5 and WUD
Permissions: Deployment account with access to the protected service files
Inputs: Approve, controller files, collector and watchdog
Outputs: Review digest or verified controller changes
Logging: Standard output and errors
ExitCodes: Returns normally on success. Errors stop the caller.
SideEffects: Approval can stop and restart the controller.
Recovery: Use the recorded backup and confirm controller and watchdog state.
#>
#requires -Version 7.5
param([string]$Approve)
$ErrorActionPreference='Stop'
$awac='C:\Program Files\HomeLab\AWAC\Controller'
$wud='D:\Docker\Maintenance\WUD-Custom-Updates'
$controller='StartController'
$watchdog='RecoverController'
$launcher="$awac\Start-AWACController.ps1"
$gate="$awac\state\boot_gate_resilient.py"
$collector='D:\Docker\Maintenance\Kuma-Collectors\Collect-KumaHealth.ps1'
$monitor='4E7C3E32FE0D05A609FFCFE1B349215130F3D74FEAF811630144D012D42D40A9'
$previous='1FB8A9AE6893065D3392CCB326903749110BCC2D74C6EFF71405689EBCB2E8CA'
$pins=@{
    $gate=$previous
    $launcher='3742D84A89395B26A002E5EB763D7E1F5AA6ACAB28F2E626E844D54DC5B382DA'
    $collector=$monitor
    "$awac\win_pipe.py"='1A25C832A67CDE85A3BDB695281FB437BEFFA108569C9FEC7978F18DE94630E7'
    "$wud\V19-Automatic\Assert-AwacIdle.py"='BDED9FC514FE167645BD13ACF60DD9B0BD714A23B5F060F4C507283DA854EE0F'
}
function Assert-Pins {foreach($p in $pins.Keys){if((Get-FileHash $p).Hash -cne $pins[$p]){throw "Changed $p"}}}
function Hash($text){[Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($text)))}
Assert-Pins
$before=[IO.File]::ReadAllText($gate)
$after=$before.Replace('actual in (REVIEWED,',"actual in (REVIEWED, '$monitor',")
$launch=[IO.File]::ReadAllText($launcher)
if($before -ceq $after -or [regex]::Matches($launch,$previous).Count -ne 2){throw 'Controller anchors changed'}
$next=$launch.Replace($previous,(Hash $after))
$digest=Hash ($next+(Get-FileHash $PSCommandPath).Hash)
Hash $after
Hash $next
$digest
if(!$Approve){return}
if($Approve -cne $digest){throw 'Approval drift'}
$python="C:\Program Files\HomeLab\AWAC\Runtime\Scripts\python.exe"
function Send-Mode($mode){
    & $python -I -B -c @"
import sys
sys.path.insert(0,r'$awac')
from win_pipe import client
try:
    r=client('AWAC-Production',{'action':'$mode'},timeout=180)
except TimeoutError:
    sys.exit(2)
sys.exit(0 if r.get('ok') and r['result'].get('ok') else 1)
"@
    # A model reload may outlast the reply. Both callers require Wait-Mode before proceeding.
    if($LASTEXITCODE -eq 2){Write-Warning "AWAC $mode timed out; checking live state";return}
    if($LASTEXITCODE){throw "AWAC rejected $mode"}
}
function Wait-Mode($mode){
    & $python -I -B -c @"
import sys,time
sys.path.insert(0,r'$awac')
from win_pipe import client
for _ in range(60):
    try:
        if client('AWAC-Production',{'action':'status'},timeout=2).get('result')==dict(mode='$mode',target=None,ready=True,fault=False):sys.exit(0)
    except (OSError,TimeoutError):pass
    time.sleep(1)
sys.exit(1)
"@
    if($LASTEXITCODE){throw "AWAC readiness timeout in $mode"}
}
function Stop-IdleController {
    Stop-ScheduledTask -TaskName $controller -TaskPath '\HomeLab\Applications\AWAC\'
    for($i=0;$i -lt 30;$i++){
        Start-Sleep 1
        if((Get-ScheduledTask -TaskName $controller -TaskPath '\HomeLab\Applications\AWAC\').State -eq 'Ready'){
            try{$lock=[IO.File]::Open("$awac\state\boot.lock",'Open','ReadWrite','None');$lock.Dispose();return}catch [IO.IOException]{}
        }
    }
    throw 'AWAC still active'
}
$runner=[IO.File]::Open("$wud\v19-automatic-runner.lock",'OpenOrCreate','ReadWrite','None')
$paused=$false
$maintenance=$false
$backup="$awac\state\wud-monitor-$digest-$(Get-Date -Format yyyyMMdd-HHmmss)"
try{
    if((Get-ScheduledTask -TaskName $controller -TaskPath '\HomeLab\Applications\AWAC\').State -ne 'Running' -or (Get-ScheduledTask -TaskName $watchdog -TaskPath '\HomeLab\Applications\AWAC\').State -notin 'Ready','Disabled'){throw 'AWAC task busy'}
    & $python -I -B "$wud\V19-Automatic\Assert-AwacIdle.py"
    if($LASTEXITCODE -or (Test-Path "$wud\deployment-blocked.json")){throw 'Maintenance blocked'}
    New-Item -ItemType Directory $backup | Out-Null
    Copy-Item $gate,$launcher -Destination $backup
    if((Get-ScheduledTask -TaskName $watchdog -TaskPath '\HomeLab\Applications\AWAC\').State -eq 'Ready'){
        Disable-ScheduledTask -TaskName $watchdog -TaskPath '\HomeLab\Applications\AWAC\'|Out-Null
        $paused=$true
    }
    Send-Mode maintenance
    $maintenance=$true
    Wait-Mode maintenance
    Assert-Pins
    Stop-IdleController
    try {
        [IO.File]::WriteAllText($gate,$after)
        [IO.File]::WriteAllText($launcher,$next)
        if((Get-FileHash $gate).Hash -cne (Hash $after) -or (Get-FileHash $launcher).Hash -cne (Hash $next)){throw 'Controller write failed'}
        Start-ScheduledTask -TaskName $controller -TaskPath '\HomeLab\Applications\AWAC\'
        Wait-Mode maintenance
        $log=Get-ChildItem "$awac\state" -Filter 'controller-run-*.log'|Sort-Object LastWriteTime -Descending|Select-Object -First 1
        if(!(Select-String -Path $log.FullName -SimpleMatch "Reviewed verified; SHA256=$monitor" -Quiet)){throw 'Collector review failed'}
    }catch{
        if((Get-ScheduledTask -TaskName $controller -TaskPath '\HomeLab\Applications\AWAC\').State -eq 'Running'){Stop-IdleController}
        Copy-Item "$backup\boot_gate_resilient.py" $gate -Force
        Copy-Item "$backup\Start-AWACController.ps1" $launcher -Force
        Start-ScheduledTask -TaskName $controller -TaskPath '\HomeLab\Applications\AWAC\'
        Wait-Mode maintenance
        throw
    }
}finally{
    try{
        if($maintenance){Send-Mode normal;Wait-Mode normal;Write-Host 'AWAC normal'}
    }finally{
        $runner.Dispose()
        if($paused){Enable-ScheduledTask -TaskName $watchdog -TaskPath '\HomeLab\Applications\AWAC\'|Out-Null}
    }
}
