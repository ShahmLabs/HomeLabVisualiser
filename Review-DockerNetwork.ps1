#Requires -Version 7.4
param([string]$Approve)
$ErrorActionPreference='Stop'
$path='D:\Scripts\Docker\Ensure-DockerSharedNetwork.ps1'
$before='2DA0106FEE0E2E46DD699A396EF33D67DE1BC1927DED38581BA8AEF0A6C8BA02'
$original=[IO.File]::ReadAllBytes($path)
function Get-Digest([byte[]]$bytes) { [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)) }
if ((Get-Digest $original) -cne $before) {throw 'Network Guard changed'}
$members=@'
    # Compose manages these attachments. Never reconnect them by name.
    foreach ($project in 'dashboarr','pocketrisu') {
        $name=if ($project -eq 'dashboarr') {'dashboarr-backend'} else {'local-pocketrisu'}
        if ($name -notin $members) {continue}
        $labels=(Invoke-DockerBounded -Arguments @('inspect','--type','container',$name,'--format','{{json .Config.Labels}}')) | ConvertFrom-Json -AsHashtable
        $service=if ($project -eq 'dashboarr') {$name} else {$project}
        if ($labels['com.docker.compose.project'] -ceq $project -and
            $labels['com.docker.compose.service'] -ceq $service -and
            $labels['com.docker.compose.project.config_files'] -ieq "D:\Docker\Compose\$project\compose.yaml") {
            $approved += $name
        }
    }

    $pending = @(
'@
$script=[Text.Encoding]::UTF8.GetString($original).Replace('AddMinutes(3)','AddMinutes(7)').
    Replace('    $pending = @(', $members).
    Replace('if ($gateway.Image -ceq $immutableImage)', 'if ($gateway.Image -cin @($immutableImage,''sha256:b4b6fcdd11bf7b9cd9c745908f0c235d5eb34af1372b97a5877f0c696005426c'',''sha256:b9ee5cd142d5417814c780de00faf25e9e794078a7dd1ba072cc4783a4f08e20''))')
$after=Get-Digest ([Text.Encoding]::UTF8.GetBytes($script))
$proof=Get-Digest ([Text.Encoding]::UTF8.GetBytes("$path|$before|$after|$((Get-FileHash $PSCommandPath).Hash)"))
if ($Approve -and $Approve -cne $proof) {throw 'Plan changed'}
$result=& ([scriptblock]::Create($script.TrimStart([char]0xFEFF))) -Audit 6>&1
$result
if ("$result" -notmatch 'Missing=0\b' -or "$result" -notmatch 'PASS: Network Guard completed') {throw 'Audit failed or incomplete'}
$activation='C:\Program Files\AWAC\state\activation-plan.json'
$plan=Get-Content -LiteralPath $activation -Raw | ConvertFrom-Json
$pin=@($plan.docker_files | Where-Object { $_.path -eq $path })
if ($pin.Count -ne 1 -or $pin[0].candidate -cne $after) {
    throw 'AWAC requires a coordinated activation plan for the new guard. No files changed.'
}
if (!$Approve) {return $proof}
if ((Get-FileHash $path).Hash -cne $before) {throw 'Concurrent edit'}
$tmp=$path+'.'+[guid]::NewGuid()
try {
    [IO.File]::WriteAllText($tmp,$script)
    if ((Get-FileHash $tmp).Hash -cne $after) {throw 'Staging failed'}
    [IO.File]::Replace($tmp,$path,"$path.$before.bak")
    if ((Get-FileHash $path).Hash -cne $after) {throw 'Deployment mismatch'}
} finally {if (Test-Path -LiteralPath $tmp) {Remove-Item -LiteralPath $tmp}}
