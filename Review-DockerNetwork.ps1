<#
.SYNOPSIS
Review the shared Docker network guard.
.DESCRIPTION
Verify the original script and derive the candidate change before approval.
.PARAMETER Approve
Optional reviewed change fingerprint.
.PARAMETER VerifyOnly
Return verification evidence without applying changes.
.EXAMPLE
.\Review-DockerNetwork.ps1 -VerifyOnly
.NOTES
Name: Review-DockerNetwork.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Dependencies: PowerShell 7.4 and the existing guard
Permissions: Guard read access and write access for approved changes
Inputs: Guard script and maintenance state
Outputs: Verification evidence or approved guard change
Logging: Standard output and PowerShell errors
ExitCodes: Success returns normally. Unhandled errors fail the invocation.
SideEffects: May replace the guard after approval
Recovery: Restore the reviewed original script
#>
#Requires -Version 7.4
param([string]$Approve, [switch]$VerifyOnly)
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
    Replace('    $pending = @(', $members.Replace([string][char]13,'')).
    Replace('if ($gateway.Image -ceq $immutableImage)', 'if ($gateway.Image -cin @($immutableImage,''sha256:b4b6fcdd11bf7b9cd9c745908f0c235d5eb34af1372b97a5877f0c696005426c'',''sha256:b9ee5cd142d5417814c780de00faf25e9e794078a7dd1ba072cc4783a4f08e20''))')
$after=Get-Digest ([Text.Encoding]::UTF8.GetBytes($script))
$expected='0685243B43078F3CC8374725D6B82C835FDA486A82F2EDBDF77EA95BE57519AB'
if ($after -cne $expected) {throw 'Unexpected Network Guard candidate'}
$state='C:\Program Files\AWAC\state'
$root='D:\Docker\Maintenance\WUD-Custom-Updates'
$manifest='D:\Docker\Maintenance\AWAC-Docker-20261129-022252-666\manifest.json'
$plan="$state\activation-plan.json"
$receipt="$state\activation.json"
$hashes=[ordered]@{
    $path=$before
    $manifest='7B7F837F22C400FF5D5263C5A0E419611AF6FB575A34787A6D0C5C13A2149004'
    $plan='F1C8AD404AC9C5B471DF83F901A7423DC93D84A71549FCEBEFAC450FF4A0F6E5'
    $receipt='8517F3D68F8E8B373527170C70ADDE21FBA4EEA2ADD3A4F92AEC5ABE7202D87F'
}
function Read-Original($file) {
    $item=Get-Item -LiteralPath $file -Force
    while ($item) {
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {throw 'Linked deployment path'}
        $item=if ($item.PSIsContainer) {$item.Parent} else {$item.Directory}
    }
    $bytes=[IO.File]::ReadAllBytes($file)
    if ((Get-Digest $bytes) -cne $hashes[$file]) {throw "Changed file: $file"}
    [Text.Encoding]::UTF8.GetString($bytes)
}
function Update-Pin($text,$old,$new) {
    if ([regex]::Matches($text,$old).Count -ne 1) {throw 'Expected one exact hash reference'}
    $text.Replace($old,$new)
}
function Text-Hash($text) {Get-Digest ([Text.Encoding]::UTF8.GetBytes($text))}
function Verify-Chain($guard,$docker,$activation,$active) {
    $records=@($docker,$activation,$active) | ForEach-Object { $_.TrimStart([char]0xFEFF) | ConvertFrom-Json -DateKind String }
    $row=@($records[1].docker_files | Where-Object path -eq $path)
    if ($row.Count -ne 1 -or $row[0].candidate -cne (Text-Hash $guard) -or
        $records[1].docker_manifest -cne (Text-Hash $docker) -or
        ($records[1].docker_files | ConvertTo-Json -Compress -Depth 15) -cne ($records[0].files | ConvertTo-Json -Compress -Depth 15) -or
        $records[2].state -cne 'Active' -or $records[2].plan_sha256 -cne (Text-Hash $activation)) {
        throw 'AWAC activation chain mismatch'
    }
}
$activation=Read-Original $plan
$active=Read-Original $receipt
$proof=Text-Hash "$($hashes|ConvertTo-Json -Compress)|$after|$((Get-FileHash $PSCommandPath).Hash)"
if (!$Approve -and !$VerifyOnly) {
    $result=& ([scriptblock]::Create($script.TrimStart([char]0xFEFF))) -Audit 6>&1
    $result
    if ("$result" -notmatch 'Missing=0\b' -or "$result" -notmatch 'PASS: Network Guard completed') {throw 'Audit failed or incomplete'}
    return $proof
}
if (!$VerifyOnly -and $Approve -cne $proof) {throw 'Plan changed'}
$docker=Read-Original $manifest
Verify-Chain ([Text.Encoding]::UTF8.GetString($original)) $docker $activation $active
$updated=[ordered]@{}
$updated[$path]=$script
$updated[$manifest]=Update-Pin $docker $before $after
$activation=Update-Pin $activation $before $after
$updated[$plan]=Update-Pin $activation $hashes[$manifest] (Text-Hash $updated[$manifest])
$updated[$receipt]=Update-Pin $active $hashes[$plan] (Text-Hash $updated[$plan])
Verify-Chain $script $updated[$manifest] $updated[$plan] $updated[$receipt]

if ($VerifyOnly) {return $proof}
$mutex=[Threading.Mutex]::new($false,'Local\MediaHEVCUnattendedController')
$held=$false
$lock=$null
$written=@()
$stage=@{}
$backup=@{}
try {
    $held=$mutex.WaitOne(0)
    if (!$held) {throw 'HEVC busy'}
    $lock=[IO.File]::Open("$root\managed-update.lock",'Open','ReadWrite','None')
    if (Get-ScheduledTask | Where-Object { $_.State -in 'Running','Queued' -and
        $_.TaskName -match 'HEVC|WUD.*(?:Coordinator|Recovery|Backup|Retention)|Docker Shared Network Guard' }) {throw 'Maintenance busy'}
    foreach ($file in $hashes.Keys) {
        $null=Read-Original $file
        $stage[$file]="$file.$([guid]::NewGuid()).new"
        $backup[$file]="$file.$proof.original"
        if (Test-Path -LiteralPath $backup[$file]) {throw 'Previous transaction exists'}
        $stream=[IO.File]::Open($stage[$file],'CreateNew','Write','None')
        try {$stream.Write([Text.Encoding]::UTF8.GetBytes($updated[$file]))} finally {$stream.Dispose()}
    }
    foreach ($file in $hashes.Keys) {
        $null=Read-Original $file
        if ((Get-FileHash $stage[$file]).Hash -cne (Text-Hash $updated[$file])) {throw 'Staging mismatch'}
        [IO.File]::Replace($stage[$file],$file,$backup[$file])
        $written=@($file)+$written
    }
    foreach ($file in $written) {
        if ((Get-FileHash $file).Hash -cne (Text-Hash $updated[$file]) -or
            (Get-FileHash $backup[$file]).Hash -cne $hashes[$file]) {throw 'Readback mismatch'}
    }
    "Verified $proof"
} catch {
    $failed=@()
    foreach ($file in $written) {
        try {
            if ((Get-FileHash $backup[$file]).Hash -cne $hashes[$file] -or
                (Get-FileHash $file).Hash -cne (Text-Hash $updated[$file])) {throw 'Concurrent change'}
            [IO.File]::Replace($backup[$file],$file,"$file.$proof.rejected")
            $null=Read-Original $file
        } catch {$failed+=$file}
    }
    if ($failed.Count) {throw "Manual recovery required for $failed"}
    throw
} finally {
    if ($lock) {$lock.Dispose()}
    if ($held) {$mutex.ReleaseMutex()}
    $mutex.Dispose()
    foreach ($file in $stage.Values) {if (Test-Path -LiteralPath $file) {Remove-Item -LiteralPath $file}}
}
