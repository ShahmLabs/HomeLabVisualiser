#requires -Version 7.5
#requires -RunAsAdministrator
$ErrorActionPreference='Stop'
$name='Custom - WUD - Dashboard Requests'
$v='D:\Docker\Maintenance\WUD-Custom-Updates\V19-Automatic'
$manifest='B76A2342E125E4263D9FEC43843A58FC5BD167999301591B690B19AD3FBA2405'
$guard=@'
$ErrorActionPreference='Stop'
Set-Location 'D:\Docker\Maintenance\WUD-Custom-Updates\V19-Automatic'
if ((Get-FileHash PackageHashes.json).Hash -cne '__MANIFEST__'){throw 'Unreviewed dashboard release'}
$files=Get-Content PackageHashes.json -Raw|ConvertFrom-Json -AsHashtable
foreach($file in $files.Keys){
    if ((Get-FileHash -LiteralPath $file).Hash -cne $files[$file]){throw 'Dashboard package drift'}
}
& .\Poll.ps1
'@
if ((Get-FileHash "$v\PackageHashes.json").Hash -cne $manifest){throw 'Deployment drift'}
$existing=Get-ScheduledTask -TaskName $name -TaskPath '\'
if($existing.State -ne 'Ready' -or $existing.Actions.Arguments -notlike "*$v\Poll.ps1*"){throw 'Unexpected dashboard task'}
$python='C:\Program Files\Python313\pythonw.exe'
if ((Get-FileHash $python).Hash -cne '9C1437A2E692E9EC9D8B9EB0FD8A6432F8376510AC81B174437AD6A216C2C84B') {throw 'Hidden launcher drift'}
$encoded=[Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($guard.Replace('__MANIFEST__',$manifest)))
$action=New-ScheduledTaskAction -Execute $python -Argument ('-I -S -B -c "import sys,subprocess as s;sys.exit(s.call(sys.argv[1:],creationflags=s.CREATE_NO_WINDOW))" "C:\Program Files\PowerShell\7\pwsh.exe" -NoProfile -NonInteractive -EncodedCommand '+$encoded)
$principal=New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Highest
Set-ScheduledTask -TaskName $name -Action $action -Principal $principal | Out-Null
Start-ScheduledTask -TaskName $name
Start-Sleep 4
Get-ScheduledTaskInfo -TaskName $name | Format-List LastRunTime,LastTaskResult
