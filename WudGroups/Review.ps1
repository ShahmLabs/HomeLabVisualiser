#requires -Version 7.5
param([string]$Approve)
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
$task='Custom - WUD - Dashboard Requests'
function Hash([string]$body) { [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($body))) }
function Read-Text($path) { [IO.File]::ReadAllText($path) }
function Edit-One($source,$target,$replacement) {
    if ([regex]::Matches($source,[regex]::Escape($target)).Count -ne 1) {throw "Unexpected anchor $target"}
    $source.Replace($target,$replacement)
}
$expected=@{
    $manifest='291388EFEE7AD368DBEF5CF2EBE96BC34C09A5CFE0DDAB53E81738FD98514030'
    $baseline='F7B91D6CDD972F9D391894B9E2EFB5C3699C01A7E109C3F4D4957EB3B839BEA1'
    $overlay='76135BE587E46FF52EF5F3E508F7E093A1AE872D788D46C0EB4C2B25B0EF8BC7'
    $ledger='B7ED716B0C38F1033525CFCDF807E01F279348C739866ADD8D35BB1DFE4EB000'
}
$pins=Read-Text $manifest | ConvertFrom-Json -AsHashtable
foreach($file in $pins.Keys){ $expected["$v\$file"]=$pins[$file] }
function Assert-Inputs {
    foreach($file in $expected.Keys){ if ((Get-FileHash $file).Hash -cne $expected[$file]) {throw "Changed $file"} }
    if (Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue) {throw 'Worker already installed'}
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
$list=ConvertTo-Json -InputObject $groups -Compress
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
foreach($file in @('Route.cjs','Request-ManagedUpdate.cjs','dist/triggers/associatedTriggers.js','dist/triggers/providers/command/Command.js','ui/js/386.e1d93fe4.js')){
    $target="/home/node/app/$file"
    $path=Join-Path $dir (Split-Path $target -Leaf)
    if($file -ne 'Route.cjs'){
        $bytes=docker exec wud node -e "console.log(require('fs').readFileSync('$target').toString('base64'))"
        $body=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($bytes))
        if((Hash $body) -ine $base.SourceHashes[$target]){throw "Drift $file"}
    }
    switch -Wildcard ($file) {
        'Route.cjs' {$body=Read-Text "$PSScriptRoot\Route.cjs"}
        'Request-ManagedUpdate.cjs' {
            $body=Edit-One $body "!['local-sonarr','local-prowlarr','qbittorrent'].includes(c.name)" "process.argv.length!==3||require('./Route.cjs').route(c)!==process.argv[2]||c.isSnoozed||c.isCoolingDown"
            $body=$body.Replace("id+'.json'","id+'.wud'")
        }
        '*associatedTriggers.js' {
            $i=$body.IndexOf('if (id === "command.managedupdate")')
            $j=$body.IndexOf('let isAssociated;', $i)
            $body=$body.Substring(0,$i)+@'
const routes = require('../../Route.cjs');
        const grouped = type === 'command' && routes.groups.includes(name);
        if (grouped && routes.route(container) !== name) return;
'@.TrimEnd()+[char]10+$body.Substring($j)
            $body=Edit-One $body 'isAssociated = trigger.configuration' 'isAssociated = grouped || trigger.configuration'
        }
        '*Command.js' { $body=Edit-One $body 'this.name === "managedupdate"' "$list.includes(this.name)" }
        'ui/*' { $body=Edit-One $body 'this.selectedTrigger?.name==="managedupdate"' "$list.includes(this.selectedTrigger?.name)" }
    }
    $body | node --check
    if($LASTEXITCODE){throw "Invalid $file"}
    $next[$path]=$body
    $service.volumes+=[ordered]@{type='bind';source=$path.Replace('\','/');target=$target;read_only=$true}
    $base.SourceHashes[$target]=$rt[$target]=(Hash $body).ToLowerInvariant()
    $wud[0].VerifiedRuntimeSources[$target]=Hash $body
}
$next[$runtime]=$rt|ConvertTo-Json -Depth 10
$next[$ledger]=$prov|ConvertTo-Json -Depth 50
$next[$baseline]=$base|ConvertTo-Json -Depth 10
$next[$overlay]=$cfg|ConvertTo-Json -Depth 10
$body=Read-Text $run
$body=Edit-One $body '[switch]$ScheduledRun)' '[switch]$ScheduledRun,[ValidatePattern(''^[a-f0-9]{32}$'')][string]$DashboardId)'
$body=Edit-One $body "[Environment]::GetFolderPath('Desktop')" 'Join-Path $PSScriptRoot ''Reports'''
$start=$body.IndexOf('# Embedded in the pinned V19 runner.')
$end=$body.IndexOf('function Get-TrialAttempts',$start)
$body=$body.Substring(0,$start)+(Read-Text "$PSScriptRoot\Receive.ps1")+[char]10+(Read-Text "$PSScriptRoot\Hooks.ps1")+[char]10+(Read-Text "$PSScriptRoot\..\WudMedia.ps1")+[char]10+$body.Substring($end)
$anchor='Save-StageText ''Invoke-WUDManagedUpdates-GuardedTrial.ps1'' $dispatcherText'
$body=Edit-One $body $anchor ('Save-StageText ''Window.py'' ([IO.File]::ReadAllText("$PSScriptRoot\Window.py"))'+[char]10+'    $dispatcherText = Add-WindowHooks $dispatcherText'+[char]10+'    '+$anchor)
$anchor='$authorizationId = ''WUD-V19-'''
$branch=@'
if ($DashboardId) {
        $report.DashboardId=$DashboardId
        Close-TransactionLocks
        $trialStarted=$true
        Invoke-MediaUpdates
        if ($report.MediaUpdates -ne 1) { throw 'No verified dashboard update' }
        $report.Status='DashboardVerified'
        return
    }
'@
$body=Edit-One $body $anchor ($branch+[char]10+'    '+$anchor)
$null=[scriptblock]::Create($body)
$next[$run]=$body
foreach($file in @('Poll.ps1','Window.py')){$next["$v\$file"]=Read-Text "$PSScriptRoot\$file"}
foreach($file in @($run,$runtime,"$v\Poll.ps1","$v\Window.py")){ $pins[(Split-Path $file -Leaf)]=Hash $next[$file] }
$next[$manifest]=$pins|ConvertTo-Json -Depth 5
$hashes=[ordered]@{}
foreach($p in $next.Keys){$hashes[$p]=Hash $next[$p]}
$preview=Hash ((ConvertTo-Json $hashes -Compress)+(Get-FileHash $PSCommandPath).Hash)
$hashes[$run];$hashes[$manifest];$preview
if(!$Approve){return}
if($Approve -cne $preview){throw 'Preview changed'}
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
$python='C:\Program Files\AWAC\.venv\Scripts\python.exe'
try{
    foreach($f in @("$root\v19-automatic-runner.lock","$compose\State\Registry-Recovery\recovery.lock","$root\manual-bridge\worker.lock","$root\coordinator.lock","$root\managed-update.lock")){
        $locks.Add([IO.File]::Open($f,'OpenOrCreate','ReadWrite','None'))
    }
    Assert-Inputs
    if((Test-Path "$root\deployment-blocked.json") -or (Test-Path "$root\manual-bridge\enabled.json")){throw 'Deployment blocked'}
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
    foreach($p in $next.Keys){
        if($expected.ContainsKey($p)){Copy-Item -LiteralPath $p -Destination $backup}
        elseif(Test-Path $p){throw "Unexpected file $p"}
    }
    Copy-Item "$PSScriptRoot\Window.py" $backup
    Set-Content "$backup\media-kuma.json" '{"wud":{"Monitors":[10,57]}}'
    $window=& $python -I -B "$backup\Window.py" wud 0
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
    $user=[Security.Principal.WindowsIdentity]::GetCurrent().Name
    $action=New-ScheduledTaskAction -Execute 'C:\Program Files\Python313\pythonw.exe' -Argument ('-I -S -B -c "import sys,subprocess as s;sys.exit(s.call(sys.argv[1:],creationflags=s.CREATE_NO_WINDOW))" "C:\Program Files\PowerShell\7\pwsh.exe" -NoProfile -NonInteractive -File "'+$v+'\Poll.ps1"')
    $trigger=New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 1)
    $principal=New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    $settings=New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Hours 2) -MultipleInstances IgnoreNew
    Register-ScheduledTask -TaskName $task -Action $action -Trigger $trigger -Principal $principal -Settings $settings | Out-Null
}catch{
    foreach($p in $written){
        if((Get-FileHash $p).Hash -cne $hashes[$p]){throw "Concurrent change $p"}
        if($expected.ContainsKey($p)){Copy-Item (Join-Path $backup (Split-Path $p -Leaf)) $p -Force}
        else{Remove-Item -LiteralPath $p}
    }
    if($restart){Start-ReviewedWud}
    throw
}finally{
    foreach($lock in $locks){$lock.Dispose()}
    if($window -match '^[1-9][0-9]*$'){
        & $python -I -B "$backup\Window.py" wud $window
        if($LASTEXITCODE){Write-Warning 'Check expiring WUD window'}
    }
}
