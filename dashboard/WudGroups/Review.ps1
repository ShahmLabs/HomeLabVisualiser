<#
.SYNOPSIS
Review WUD service groups and deploy a verified revision.
.DESCRIPTION
Build the proposed dashboard and worker changes for review before applying an approved release.
.EXAMPLE
Get-Help .\Review.ps1 -Full
.NOTES
Name: Review.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual review
Trigger: Developer
Parameters: Approve supplies the review digest. Verify checks the installation. ControlsOnly limits the rollout to dashboard controls. AddService registers one reviewed service in an existing group.
Dependencies: PowerShell 7.5 and WUD
Permissions: Deployment account with access to the protected service files
Inputs: Approve, Verify, ControlsOnly, policies and deployment files
Outputs: Preview digest, verification results or deployment backup
Logging: Standard output and errors
ExitCodes: Returns normally on success. Errors stop the caller.
SideEffects: Approved changes may restart WUD and alter scheduled actions.
Recovery: Use the matching release backup and verify the prior package.
#>
#requires -Version 7.5
param([string]$Approve,[switch]$Verify,[switch]$ControlsOnly,[string[]]$AddService)
$ErrorActionPreference='Stop'
$root='D:\Docker\Maintenance\WUD-Custom-Updates'
$compose='D:\Docker\Compose\wud'
$v="$root\V19-Automatic"
$run="$v\Invoke-WUDV19Automatic.ps1"
$manifest="$v\PackageHashes.json"
$runtime="$v\RuntimePins.json"
$overlay="$root\wud.managed.json"
$baseline="$compose\deployment-integrity-approved.json"
$ledger="$root\local-image-provenance.json"
$task='ProcessDashboardRequests'
function Hash([string]$body) { [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($body))) }
function Read-Text($path) { [IO.File]::ReadAllText($path) }
function Edit-One($source,$target,$replacement) {
    if ([regex]::Matches($source,[regex]::Escape($target)).Count -ne 1) {throw "Unexpected anchor $target"}
    $source.Replace($target,$replacement)
}
$expected=@{
    $manifest='B76A2342E125E4263D9FEC43843A58FC5BD167999301591B690B19AD3FBA2405'
    $baseline='F83DBFBA8E7ED6F6066BF4C7171ACC936080AFF6A0E683CAAF4F987AF8860669'
    $overlay='813DBBFCEBFB9B0B2966B54F28AABEE18B7335D8F2FE47654319E70C76D421E7'
    $ledger='5CAAC6810F2744B138F9A31B292CC463F6F147F6925EF5DCE59B5F6D04AF804A'
}
if($AddService){
    if($ControlsOnly){throw 'Select only one rollout'}
    $approval='C:\Program Files\HomeLab\WUD-dashboard.sha256'
    $enrolled=Test-Path -LiteralPath $approval
    $expected[$manifest]=if($enrolled){Read-Text $approval}else{'77634B320BE5ACACB430397D42CB9B1DE0CF6121A87A36191C44B6D320210C0E'}
    if(!$enrolled -and $Approve){throw 'Register the current reviewed dashboard package first'}
    $expected[$baseline]='C91DB47DBA2018284E081183B04B486A6526D16C5258D18C0A2510C67FFA0331'
    $expected[$overlay]='0BC870FB68736936E3C89304485E3EDC9EC8B90D54887F53902BA6BFA1405CA4'
    $expected[$ledger]='DC81DDB226561AC355431BE98DF529392C6AAB6F9E4ADD865E6A8191BEF73F5A'
}
if ((Get-FileHash $manifest).Hash -cne $expected[$manifest]){throw 'Unreviewed dashboard package'}
$pins=Read-Text $manifest | ConvertFrom-Json -AsHashtable
foreach($file in $pins.Keys){ $expected["$v\$file"]=$pins[$file] }
function Assert-Inputs {
    foreach($file in $expected.Keys){ if ((Get-FileHash $file).Hash -cne $expected[$file]) {throw "Changed $file"} }
    if ((Get-ScheduledTask -TaskName $task -TaskPath '\HomeLab\Docker\WUD\').State -notin 'Ready','Running') {throw 'Worker unavailable'}
}
Assert-Inputs
$next=[ordered]@{}
$base=Read-Text $baseline | ConvertFrom-Json -AsHashtable
$prov=Read-Text $ledger | ConvertFrom-Json -AsHashtable -DateKind String
$wud=@($prov.Images|Where-Object Container -ceq wud)
if ($wud.Count -ne 1 -or $wud[0].ImageId -cne $base.ImageId) { throw 'Image provenance drift' }
$cfg=Read-Text $overlay | ConvertFrom-Json -AsHashtable
$service=$cfg.services.wud
$rt=Read-Text $runtime | ConvertFrom-Json -AsHashtable
$dir="$root\dashboard-groups"
$groups=@('indexers','media','libraries','downloads','webui')
$oldList=ConvertTo-Json -InputObject $groups -Compress
$manual=Read-Text "$PSScriptRoot\Manual.json"|ConvertFrom-Json -AsHashtable
if($AddService){
    $installed=Read-Text "$v\Manual.json"|ConvertFrom-Json -AsHashtable
    $services=Read-Text "$v\Services.json"|ConvertFrom-Json -AsHashtable
    $pinsByService=Read-Text "$PSScriptRoot\Services.json"|ConvertFrom-Json -AsHashtable
    foreach($name in $AddService){
        if(!$manual.Contains($name) -or !$pinsByService.Contains($name) -or $installed.Contains($name) -or
           $manual[$name].group -cnotin $installed.Values.group){throw "Expected a new service in an installed manual group: $name"}
        $installed[$name]=$manual[$name]
        $services[$name]=$pinsByService[$name]
    }
    $manual=$installed
    $next["$v\Services.json"]=$services|ConvertTo-Json -Depth 8
    $next["$v\Manual.json"]=$manual|ConvertTo-Json -Depth 8
    $next["$v\Manual.py"]=Read-Text "$PSScriptRoot\Manual.py"
}
$groups+=@($manual.Values.group|Sort-Object -Unique)
$list=ConvertTo-Json -InputObject $groups -Compress
if(!$AddService){
    $service.environment=[ordered]@{}
    $base.Triggers=@($base.Triggers|Where-Object {$_ -like 'WUD_TRIGGER_COMMAND_INVENTORY_*'})
    foreach($g in $groups){
        $settings=[ordered]@{AUTO='false';INCLUDEBYDEFAULT='false';MODE='simple';TIMEOUT='3600000';CMD="node /home/node/app/Request-ManagedUpdate.cjs $g"}
        foreach($k in $settings.Keys){
            $key='WUD_TRIGGER_COMMAND_'+$g.ToUpperInvariant()+'_'+$k
            $service.environment[$key]=$settings[$k]
            $base.Triggers+="$key=$($settings[$k])"
        }
    }
}
$routeFiles=@('Route.cjs','Manual.json')
if(!$AddService){$routeFiles+=@('dist/watchers/providers/docker/Docker.js','dist/triggers/providers/command/Command.js','ui/js/386.e1d93fe4.js')}
$localBuilds=@($manual.Values | Where-Object local).Count -gt 0
if($AddService -and $localBuilds){$routeFiles+='dist/watchers/providers/docker/Docker.js'}
foreach($file in $routeFiles){
    $target="/home/node/app/$file"
    $path=Join-Path $dir (Split-Path $target -Leaf)
    if(Test-Path $path){
        $body=Read-Text $path
        $expected[$path]=$rt[$target].ToUpperInvariant()
        if((Hash $body) -ine $base.SourceHashes[$target]){throw "Drift $file"}
    }else{
        $service.volumes+=[ordered]@{type='bind';source=$path.Replace('\','/');target=$target;read_only=$true}
    }
    switch -Wildcard ($file) {
        'Route.cjs' {$body=Read-Text "$PSScriptRoot\Route.cjs"}
        'Manual.json' {$body=if($AddService){$next["$v\Manual.json"]}else{Read-Text "$PSScriptRoot\Manual.json"}}
        '*Docker.js' {
            $bytes=docker exec wud node -e "console.log(require('fs').readFileSync('$target').toString('base64'))"
            $body=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($bytes))
            if((Hash $body) -ine $rt[$target]){throw 'Watcher drift'}
            if($localBuilds -and !$body.Contains('routes.localVersion(container,')){
                $anchor='async findNewVersion(container, logContainer) {'
                $body=Edit-One $body $anchor @"
$anchor
        const routes = require('/home/node/app/Route.cjs');
        if (routes.localBuild(container)) {
            return routes.localVersion(container, getRegistry(container.image.registry.name));
        }
"@
            }
            if($AddService){break}
            $anchor="if (wudWatchLabelValue !== undefined && wudWatchLabelValue !== '') {"
            $body=Edit-One $body $anchor ("if (containerName === 'nextcloud-aio-mastercontainer') return true;"+[char]10+'    '+$anchor)
            $body=Edit-One $body 'if (wudWatchAttr !== undefined &&' "if (eventName !== 'nextcloud-aio-mastercontainer' && wudWatchAttr !== undefined &&"
            $anchor='const central = this.configuration.containerdigests?.[containerName]?.watchdigest;'
            $body=Edit-One $body $anchor ("if (require('/home/node/app/Route.cjs').fixedChannel(containerName) || containerName === 'local-nginx-proxy-manager') return true;"+[char]10+'        '+$anchor)
            $body=Edit-One $body 'const tagsCandidates = getTagCandidates(container, tags, logContainer);' "const tagsCandidates = require('/home/node/app/Route.cjs').fixedChannel(container.name) ? [] : getTagCandidates(container, tags, logContainer);"
            # AWAC pins the image ID. Keep watching the official channel even without a local tag.
            $anchor='if (isImageId) {'
            $body=Edit-One $body $anchor @"
if (isImageId && containerName === 'ollama' && image.RepoDigests?.some(d => d.startsWith('ollama/ollama@sha256:'))) {
            imageNameToParse = 'ollama/ollama:latest';
            pinnedDigest = image.RepoDigests.find(d => d.startsWith('ollama/ollama@sha256:')).split('@')[1];
        } else if (isImageId) {
"@
        }
        default { $body=Edit-One $body $oldList $list }
    }
    if($file -ne 'Manual.json'){
        $body | node --check
        if($LASTEXITCODE){throw "Invalid $file"}
    }
    $next[$path]=$body
    $base.SourceHashes[$target]=$rt[$target]=(Hash $body).ToLowerInvariant()
    $wud[0].VerifiedRuntimeSources[$target]=Hash $body
}
$next[$runtime]=$rt|ConvertTo-Json -Depth 10
$next[$ledger]=$prov|ConvertTo-Json -Depth 50
$next[$baseline]=$base|ConvertTo-Json -Depth 10
if($AddService){
    $next[$overlay]=Read-Text $overlay
    $launcher=(Get-FileHash 'C:\Program Files\HomeLab\AWAC\Controller\Start-AWACController.ps1').Hash
    $mobile='C:\Program Files\HomeLab\AWAC\Mobile\awac-mobile-host.exe'
    $expected[$mobile]='860F29048F5C41C32F9A512F1896F0A6BE1B85E582FA989BA24BB53E1F21D98E'
    foreach($path in @($run,"$v\Assert-WUDV16Readiness.ps1")){
        $body=Read-Text $path
        if(!$body.Contains("'Controller\Start-AWACController.ps1' = '$launcher'")){throw 'Controller release mismatch'}
        if(!$body.Contains("'Mobile\awac-mobile-host.exe' = '$($expected[$mobile])'")){
            $body=Edit-One $body 'EBF834B0FAB8C270B973B9C3AA25EDBD295EFDC0AE0EBE483B5CE28EF7C2DB50' $expected[$mobile]
        }
        $next[$path]=$body
    }
    if($manual.Contains('artex-scopesentry-mongo') -or $manual.Contains('artex-scopesentry-redis')){
        $next["$v\DatabaseHealth.json"]=Read-Text "$PSScriptRoot\DatabaseHealth.json"
        if(!$next[$run].Contains('--check-database')){
            $receive=Read-Text "$PSScriptRoot\Receive.ps1"
            $start=$receive.IndexOf('    if ($live.Id -cne $r.containerId)')
            $end=$receive.IndexOf('    $repo = $repos[$r.container]',$start)
            $old='    if ($live.Id -cne $r.containerId -or $live.State.Health.Status -cne ''healthy'') { throw ''Container changed or unhealthy'' }'
            $next[$run]=Edit-One $next[$run] $old $receive.Substring($start,$end-$start).TrimEnd()
            $null=[scriptblock]::Create($next[$run])
        }
    }
}else{
    $next[$overlay]=$cfg|ConvertTo-Json -Depth 10
    $launcher='D0B1FF9479028543834B241555A826886E0131CBF15A26F30B53DA427892F3C6'
    $currentLauncher='3742D84A89395B26A002E5EB763D7E1F5AA6ACAB28F2E626E844D54DC5B382DA'
    foreach($path in @($run,"$v\Assert-WUDV16Readiness.ps1")){
        $body=Edit-One (Read-Text $path) 'C9D552C1BF5173FB3DC9DA42E98CF777C6135B32F9CFDF6E1E76BCD351ACA905' "$currentLauncher','$launcher"
        $body=Edit-One $body '-cne $pins[$name]' '-cnotin @($pins[$name])'
        $body=Edit-One $body '4DDEEA12CEE6E621C99BCE4E078E37F6F59393F3AB6A970462B41121AA4F67BF' '08186829E0E91E5D5A605928509209B0E2D7A73120FD20DCE403052348FE1545'
        if ($path -eq $run){
            $anchor='    $authorizationId = ''WUD-V19-'''
            $body=Edit-One $body $anchor ('    if (!(Test-AiRelease)) { $report.Status=''AwaitingControllerReview''; return }'+[char]10+$anchor)
            $anchor="    Write-Host 'PASS: package parser, internal fingerprints and protected sources.'"
            $intake=@'
    # Validate the signed request within its two-minute intake window, before the Docker preflight.
    if ($DashboardId) {
        $allowed = Get-MediaTargets
        $allowed['open-webui'] = 'ghcr.io/open-webui/open-webui'
        $rules = Get-Content "$PSScriptRoot\Manual.json" -Raw | ConvertFrom-Json -AsHashtable
        foreach ($entry in $rules.Keys) { $allowed[$entry] = $rules[$entry].repo }
        $dashboardRequest = Read-DashboardRequest $allowed
    }
'@
            $body=Edit-One $body $anchor ($intake+[char]10+$anchor)
            $start=$body.IndexOf('function Get-DashboardCandidate')
            $end=$body.IndexOf('function Get-TrialAttempts',$start)
            $body=$body.Substring(0,$start)+(Read-Text "$PSScriptRoot\Receive.ps1")+[char]10+(Read-Text "$PSScriptRoot\Hooks.ps1")+[char]10+(Read-Text "$PSScriptRoot\..\backend\media\WudMedia.ps1")+[char]10+$body.Substring($end)
        }
        $null=[scriptblock]::Create($body)
        $next[$path]=$body
    }
    foreach($file in @('Poll.ps1','Window.py','Manual.py','Aio.py','Manual.json','Services.json','DatabaseHealth.json')){$next["$v\$file"]=Read-Text "$PSScriptRoot\$file"}
}
foreach($file in $next.Keys|Where-Object {$_ -like "$v\*"}){ $pins[(Split-Path $file -Leaf)]=Hash $next[$file] }
$next[$manifest]=$pins|ConvertTo-Json -Depth 5
$hashes=[ordered]@{}
foreach($p in $next.Keys){$hashes[$p]=Hash $next[$p]}
$preview=Hash ((ConvertTo-Json $hashes -Compress)+(Get-FileHash $PSCommandPath).Hash+(Get-FileHash "$PSScriptRoot\Register.ps1").Hash+(Get-FileHash "$PSScriptRoot\ReviewController.ps1").Hash+(Get-FileHash "$PSScriptRoot\TestRoutes.ps1").Hash)
if($ControlsOnly){$preview=Hash ($preview+'-ControlsOnly')}
$hashes[$run];$hashes["$v\Assert-WUDV16Readiness.ps1"];$hashes[$manifest];$preview
if($Approve -and $Approve -cne $preview){throw 'Preview changed'}
Assert-Inputs
if($Verify -or $Approve){
    if($AddService){
        foreach($name in $AddService){
            $audit=& 'C:\Program Files\HomeLab\AWAC\Runtime\Scripts\python.exe' -I -B "$PSScriptRoot\Manual.py" --audit $name
            if($LASTEXITCODE -or ($audit|ConvertFrom-Json -AsHashtable)[$name] -cne $services[$name]){throw "Service audit drift: $name"}
        }
    }else{
        $audit=& 'C:\Program Files\HomeLab\AWAC\Runtime\Scripts\python.exe' -I -B "$PSScriptRoot\Manual.py" --audit
        if($LASTEXITCODE -or ($audit -join [char]10) -cne $next["$v\Services.json"].Trim()){throw 'Service audit drift'}
    }
    & "$PSScriptRoot\TestRoutes.ps1" -Groups $groups -Files $next -Directory $dir
}
if(!$Approve){return}
function Assert-DeploymentWindow {
    $now=[datetimeoffset]::UtcNow.ToOffset([timespan]::FromHours(3))
    if(!$ControlsOnly -and ($now.Hour -in 3,4,5,15,16,17 -or ($now.Hour -in 2,14 -and $now.Minute -ge 45))){throw 'Reserved maintenance window'}
    if(Test-Path "$root\production-deployment-approved.json"){throw 'Deployment in progress'}
    if((Test-Path "$root\deployment-blocked.json") -or (Test-Path "$root\manual-bridge\enabled.json")){throw 'Deployment blocked'}
    if(Get-ChildItem "$root\manual-bridge\requests" -Filter '*.wud' -File){throw 'Dashboard requests pending'}
}
Assert-DeploymentWindow
if(!([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)){throw 'Elevated deployment required'}
if($ControlsOnly){
    $launcher=$currentLauncher
}elseif(!$AddService -and (Get-FileHash 'C:\Program Files\HomeLab\AWAC\Controller\Start-AWACController.ps1').Hash -cne $launcher){
    & "$PSScriptRoot\ReviewController.ps1" -Approve '9CB16CB092F14555CDEF10EC7A1E633587C03B27AA2EC54A2193967882EC397E'
}
if((Get-FileHash 'C:\Program Files\HomeLab\AWAC\Controller\Start-AWACController.ps1').Hash -cne $launcher){throw 'Controller drift'}
$argsCompose=@('compose','-p','wud','--project-directory',$compose)
foreach($file in $base.Files){$argsCompose+=@('-f',$file)}
function Start-ReviewedWud {
    docker @argsCompose up -d --no-deps --pull never --no-build --force-recreate --wait --wait-timeout 100 wud
    if($LASTEXITCODE){throw 'WUD failed to start'}
    & "$PSHOME\pwsh.exe" -NoProfile -File "$compose\Check-WUD-DeploymentIntegrity.ps1" -ReadOnly
    if($LASTEXITCODE){throw 'Runtime integrity mismatch'}
}
$backup=Join-Path $root ('before-groups-'+(Get-Date -Format yyyyMMdd-HHmmss))
$locks=[Collections.Generic.List[IO.FileStream]]::new()
$written=@()
$restart=$false
$window=0
$python='C:\Program Files\HomeLab\AWAC\Runtime\Scripts\python.exe'
try{
    foreach($f in @("$root\v19-automatic-runner.lock","$compose\State\Registry-Recovery\recovery.lock","$root\manual-bridge\worker.lock","$root\coordinator.lock","$root\managed-update.lock")){
        $locks.Add([IO.File]::Open($f,'OpenOrCreate','ReadWrite','None'))
    }
    Assert-Inputs
    Assert-DeploymentWindow
    if($ControlsOnly){
        if((Get-FileHash "$root\update-policy.json").Hash -cne (Read-Text "$v\V19Baseline.json"|ConvertFrom-Json).PolicySHA256){throw 'Policy drift'}
        & $python -I -B "$v\Assert-AwacIdle.py"
        if($LASTEXITCODE){throw 'Controller not ready'}
    }
    $live=(docker inspect wud|ConvertFrom-Json)[0]
    $config=(docker @argsCompose config --format json|ConvertFrom-Json -AsHashtable).services.wud
    if($LASTEXITCODE -or $live.Image -cne $base.ImageId -or $config.image -cne $base.ImageReference){throw 'Wrong WUD image'}
    foreach($k in $config.environment.Keys){
        if("$k=$($config.environment[$k].Replace('$$','$'))" -cnotin $live.Config.Env){throw "Compose drift $k"}
    }
    New-Item -ItemType Directory $backup | Out-Null
    Write-Host "Backup $backup"
    $db='/tmp/before-'+[guid]::NewGuid().ToString('N')+'.sqlite'
    docker exec wud node -e "const s=require('node:sqlite');s.backup(new s.DatabaseSync('/store/wud.sqlite',{readOnly:true}),'$db').then(()=>{if(new s.DatabaseSync('$db',{readOnly:true}).prepare('pragma integrity_check').get().integrity_check!=='ok')process.exit(1)})"
    if($LASTEXITCODE){throw 'Database backup failed'}
    docker cp "wud:$db" "$backup\wud.sqlite"
    if($LASTEXITCODE -or !(Get-Item "$backup\wud.sqlite").Length){throw 'Backup copy failed'}
    New-Item -ItemType Directory -Force $dir | Out-Null
    $originals=@{}
    foreach($p in $next.Keys){
        if($expected.ContainsKey($p)){
            $originals[$p]=Join-Path $backup ([IO.Path]::GetRelativePath('D:\Docker',$p))
            New-Item -ItemType Directory -Force (Split-Path $originals[$p]) | Out-Null
            Copy-Item -LiteralPath $p -Destination $originals[$p]
        }
        elseif(Test-Path $p){throw "Unexpected file $p"}
    }
    New-Item -ItemType Directory -Force "$backup\maintenance" | Out-Null
    $windowSource=if($AddService){Read-Text "$v\Window.py"}else{$next["$v\Window.py"]}
    [IO.File]::WriteAllText("$backup\maintenance\Window.py",$windowSource)
    Set-Content "$backup\maintenance\media-kuma.json" '{"wud":{"Monitors":[10,57]}}'
    $window=& $python -I -B "$backup\maintenance\Window.py" wud 0
    if($LASTEXITCODE -or $window -notmatch '^[1-9][0-9]*$'){throw 'WUD maintenance failed'}
    Assert-Inputs
    foreach($p in $next.Keys){
        $temp="$p.$PID.tmp"
        [IO.File]::WriteAllText($temp,$next[$p])
        [IO.File]::Move($temp,$p,$true)
        $written+=$p
        if((Get-FileHash $p).Hash -cne $hashes[$p]){throw 'File write mismatch'}
    }
    $restart=$true
    Start-ReviewedWud
    & "$PSScriptRoot\TestRoutes.ps1" -Groups $groups -Files $next -Directory $dir -Live
    if(!$ControlsOnly){
        & "$v\Assert-WUDV16Readiness.ps1" -ManagedLock $locks[4] -ExpectedPolicySHA256 ((Read-Text "$v\V19Baseline.json"|ConvertFrom-Json).PolicySHA256)
    }
    & "$PSScriptRoot\Register.ps1" -Release $hashes[$manifest] -PreviousRelease $expected[$manifest]
}catch{
    foreach($p in $written){
        if((Get-FileHash $p).Hash -cne $hashes[$p]){throw "Concurrent change $p"}
        if($expected.ContainsKey($p)){Copy-Item -LiteralPath $originals[$p] -Destination $p -Force}
        else{Remove-Item -LiteralPath $p}
    }
    if($restart){Start-ReviewedWud}
    throw
}finally{
    foreach($lock in $locks){$lock.Dispose()}
    if($window -match '^[1-9][0-9]*$'){
        & $python -I -B "$backup\maintenance\Window.py" wud $window
        if($LASTEXITCODE){Write-Warning 'Check expiring WUD window'}
    }
}
