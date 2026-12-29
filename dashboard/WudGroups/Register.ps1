<#
.SYNOPSIS
Publish the approved package digest shared by all WUD dashboard triggers.
.DESCRIPTION
Install the release check once. Later releases publish a new digest under Program Files.
.EXAMPLE
Get-Help .\Register.ps1 -Full
.NOTES
Name: Register.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual review
Trigger: Developer
Parameters: Release and PreviousRelease identify the approved package transition. VerifyOnly checks the transition without installing it.
Dependencies: PowerShell 7.5 and WUD
Permissions: Deployment account with access to the protected service files
Inputs: Release SHA256, package manifest and existing task
Outputs: Protected release digest and, on migration, an updated ProcessDashboardRequests action
Logging: Standard output and errors
ExitCodes: Returns normally on success. Errors stop the caller.
SideEffects: Publishes the release after validation. Preserves the existing task principal.
Recovery: Restore the prior task XML with the corresponding package.
#>
#requires -Version 7.5
param([Parameter(Mandatory)][ValidatePattern('^[0-9A-F]{64}$')][string]$Release,
      [Parameter(Mandatory)][ValidatePattern('^[0-9A-F]{64}$')][string]$PreviousRelease,
      [switch]$VerifyOnly)
$ErrorActionPreference='Stop'
$name='ProcessDashboardRequests'
$v='D:\Docker\Maintenance\WUD-Custom-Updates\V19-Automatic'
$approval='C:\Program Files\HomeLab\WUD-dashboard.sha256'
$legacy=@'
$ErrorActionPreference='Stop'
Set-Location 'D:\Docker\Maintenance\WUD-Custom-Updates\V19-Automatic'
if ((Get-FileHash PackageHashes.json).Hash -cne '__MANIFEST__'){throw 'Unreviewed dashboard release'}
$files=Get-Content PackageHashes.json -Raw|ConvertFrom-Json -AsHashtable
foreach($file in $files.Keys){
    if ((Get-FileHash -LiteralPath $file).Hash -cne $files[$file]){throw 'Dashboard package drift'}
}
& .\Poll.ps1
'@
$validate={
    param($directory,$approved)
    $bytes=[IO.File]::ReadAllBytes("$directory\PackageHashes.json")
    if ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)) -cne $approved){throw 'Unreviewed dashboard release'}
    $files=[Text.Encoding]::UTF8.GetString($bytes)|ConvertFrom-Json -AsHashtable
    if (!$files['Poll.ps1'] -or !$files['Invoke-WUDV19Automatic.ps1']){throw 'Incomplete dashboard package'}
    foreach($file in $files.Keys){
        if ((Get-FileHash -LiteralPath "$directory\$file").Hash -cne $files[$file]){throw "Dashboard package drift: $file"}
    }
}
& $validate $v $Release
$guard=@"
`$ErrorActionPreference='Stop'
Set-Location '$v'
& {$validate} '$v' ([IO.File]::ReadAllText('$approval'))
& .\Poll.ps1
"@
$guard=$guard.Replace("`r`n","`n")
$existing=Get-ScheduledTask -TaskName $name -TaskPath '\HomeLab\Docker\WUD\'
$prior=[Text.Encoding]::Unicode.GetString([Convert]::FromBase64String(($existing.Actions.Arguments -split ' ')[-1]))
$migrate=$prior.Replace("`r`n","`n") -ceq $legacy.Replace("`r`n","`n").Replace('__MANIFEST__',$PreviousRelease)
if($existing.State -ne 'Ready' -or (!$migrate -and $prior -cne $guard)){throw 'Unexpected dashboard task'}
$python='C:\Program Files\Python313\pythonw.exe'
if ((Get-FileHash $python).Hash -cne '9C1437A2E692E9EC9D8B9EB0FD8A6432F8376510AC81B174437AD6A216C2C84B') {throw 'Hidden launcher drift'}
$prefix='-I -S -B -c "import sys,subprocess as s;sys.exit(s.call(sys.argv[1:],creationflags=s.CREATE_NO_WINDOW))" "C:\Program Files\PowerShell\7\pwsh.exe" -NoProfile -NonInteractive -EncodedCommand '
if (@($existing.Actions).Count -ne 1 -or $existing.Actions.Execute -ine $python -or
    $existing.Actions.Arguments -cne ($prefix+[Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($prior)))){throw 'Dashboard launcher drift'}
if($migrate){
    if(Test-Path -LiteralPath $approval){throw 'Dashboard release already exists'}
}elseif([IO.File]::ReadAllText($approval) -cne $PreviousRelease){throw 'Previous dashboard release mismatch'}
if($VerifyOnly){return}
if(!([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)){throw 'Publish from the authorized deployment account'}
if($migrate){
    $encoded=[Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($guard))
    $action=New-ScheduledTaskAction -Execute $python -Argument ($prefix+$encoded)
}
$tmp="$approval.$([guid]::NewGuid()).tmp"
try {
    [IO.File]::WriteAllText($tmp,$Release)
    [IO.File]::Move($tmp,$approval,!$migrate)
}finally{[IO.File]::Delete($tmp)}
if($migrate){
    try{
        Set-ScheduledTask -TaskName $name -TaskPath '\HomeLab\Docker\WUD\' -Action $action | Out-Null
    }catch{
        [IO.File]::Delete($approval)
        throw
    }
}
