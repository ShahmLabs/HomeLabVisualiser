# Embedded in the pinned V19 runner. Reuse its transaction locks, private stage and scan.

<#
.SYNOPSIS
Process eligible media updates under the V19 transaction locks.
.DESCRIPTION
The V19 runner embeds this function to compare media containers with the
registry scan, dispatch approved updates and verify each running image.
.EXAMPLE
Get-Help Invoke-MediaUpdates -Full

Inspect the function after the runner has loaded it.
.NOTES
Name: WudMedia.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Called by the V19 runner
Trigger: V19 dispatcher
Parameters: None. The runner supplies the policy, private stage and report.
Dependencies: PowerShell 7.5 and WUD
Permissions: Deployment account with access to the protected service files
Inputs: V19 policy, registry scan, signed request and lock state
Outputs: Per-service status in the V19 report
Logging: V19 report and worker output
ExitCodes: Returns normally on success. Errors stop the caller.
SideEffects: Can deploy an approved image and open a service maintenance window.
Recovery: Inspect the receipt and use the verified recovery image and data.
#>
function Get-MediaTargets {
    return [ordered]@{
        'local-prowlarr' = 'lscr.io/linuxserver/prowlarr'
        'local-sonarr' = 'lscr.io/linuxserver/sonarr'
        'local-radarr' = 'lscr.io/linuxserver/radarr'
        'local-lidarr' = 'lscr.io/linuxserver/lidarr'
        'local-audiobookshelf' = 'ghcr.io/advplyr/audiobookshelf'
        'kavita' = 'ghcr.io/kareadita/kavita'
        'qbittorrent' = 'lscr.io/linuxserver/qbittorrent'
    }
}

function Invoke-MediaUpdates {
    $targets = Get-MediaTargets
    $report.Media = [ordered]@{}
    foreach ($path in @('manual-bridge\worker.lock','coordinator.lock')) {
        $heldLocks.Add((Open-TransactionLock (Join-Path $maintenance $path)))
    }
    Assert-ProtectedSources
    Assert-Context
    $monitorPath = Join-Path $maintenance 'kuma-verification-policy.json'
    if ((Get-Sha256 $monitorPath) -cne '3D0B56D61B59B1AE92672FC9DDA12817760C53FBD68B08965C7E0509564A55A2') { throw 'Kuma policy changed' }
    $monitors = Get-Content $monitorPath -Raw | ConvertFrom-Json -AsHashtable
    $monitors['local-radarr'] = @{Monitors=@(67,21,22);RecoveryTimeoutSeconds=840}
    $monitors['local-lidarr'] = @{Monitors=@(102,103);RecoveryTimeoutSeconds=840}
    $monitors['local-audiobookshelf'] = @{Monitors=@(104,105);RecoveryTimeoutSeconds=840}
    $monitors['kavita'] = @{Monitors=@(106,107);RecoveryTimeoutSeconds=840}
    Save-StageText 'media-kuma.json' ($monitors | ConvertTo-Json -Depth 5)
    $dispatcher = [IO.File]::ReadAllText((Join-Path $maintenance 'Invoke-WUDManagedUpdates.ps1'))
    $mapping = @'
$safeTargets=@{
 'local-audiobookshelf'=@{Path='D:\Docker\Volumes\audiobookshelf';Mount='/config';Url='https://audiobookshelf.lab.home.arpa/healthcheck';Codes=@('200')}
 'local-radarr'=@{Path='D:\Docker\Volumes\radarr';Mount='/config';Url='https://radarr.lab.home.arpa';Codes=@('200','302','401','403')}
 'local-lidarr'=@{Path='D:\Docker\Volumes\lidarr';Mount='/config';Url='https://lidarr.lab.home.arpa';Codes=@('200','302','401','403')}
 'kavita'=@{Path='D:\Docker\Volumes\kavita';Mount='/kavita/config';Url='https://kavita.lab.home.arpa';Codes=@('200','302')}
'@
    $dispatcher = Replace-Exact $dispatcher '$safeTargets=@{' $mapping 1
    $mountGuard = @'
 $expectedPath = $t.Path
 if ($name -eq 'local-audiobookshelf') {
    $expectedPath = Join-Path $t.Path 'config'
    $metadata = @($c.Mounts | Where-Object Destination -CEQ '/metadata')
    $children = @(Get-ChildItem -LiteralPath $t.Path -Force)
    if ($children.Count -ne 2 -or $metadata.Count -ne 1 -or !$metadata[0].RW -or $metadata[0].Type -ne 'bind' -or
        $metadata[0].Source -ine (Join-Path $t.Path 'metadata')) { throw 'Audiobookshelf data layout changed' }
 }
 if($m.Count -ne 1 -or $m[0].Type -ne 'bind' -or -not $m[0].RW -or [IO.Path]::GetFullPath($m[0].Source) -ne [IO.Path]::GetFullPath($expectedPath)){throw 'Application mount mismatch'}
'@
    $dispatcher = Replace-Exact $dispatcher ' if($m.Count -ne 1 -or $m[0].Type -ne ''bind'' -or -not $m[0].RW -or [IO.Path]::GetFullPath($m[0].Source) -ne [IO.Path]::GetFullPath($t.Path)){throw ''Application mount mismatch''}' $mountGuard 1
    $dispatcher = Replace-Exact $dispatcher 'if($name -in @(''local-sonarr'',''local-prowlarr''))' 'if($name -in @(''local-sonarr'',''local-prowlarr'',''local-radarr'',''local-lidarr''))' 1
    $dispatcher = Replace-Exact $dispatcher 'if($name -eq ''local-sonarr'')' 'if($name -in @(''local-sonarr'',''local-radarr''))' 1
    $dispatcher = Replace-Exact $dispatcher 'Join-Path $root ''kuma-verification-policy.json''' 'Join-Path $PSScriptRoot ''media-kuma.json''' 3
    $dispatcher = Replace-Exact $dispatcher 'Join-Path $root ''production-deployment-approved.json''' 'Join-Path $PSScriptRoot ''media-approval.json''' 1
    # Keep additional services out of the legacy journal whose parser accepts only four names.
    $journal = Join-Path $maintenance 'media-attempt-journal'
    if ([IO.Directory]::CreateDirectory($journal).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Invalid media journal' }
    $dispatcher = Replace-Exact $dispatcher '$j.Container -notin @(''local-sonarr'',''local-prowlarr'',''qbittorrent'',''open-webui'')' '(!$safeTargets.ContainsKey($j.Container))' 1
    $dispatcher = Replace-Exact $dispatcher 'foreach($f in Get-ChildItem -LiteralPath $journal -File -Force)' 'foreach($f in Get-ChildItem -LiteralPath @($journal,(Join-Path $root ''media-attempt-journal'')) -File -Force)' 1
    $dispatcher = Replace-Exact $dispatcher '$file=Join-Path (Join-Path $root ''attempt-journal'')' '$file=Join-Path (Join-Path $root $(if($name -in ''local-radarr'',''local-lidarr'',''local-audiobookshelf'',''kavita''){''media-attempt-journal''}else{''attempt-journal''}))' 1
    $dispatcher = Add-WindowHooks $dispatcher
    $gate = @'
 if ('__LIVE__' -and $old.Id -cne '__LIVE__') {throw 'Dashboard target changed'}
 if ($approvalHash -cne '__HASH__' -or $approval.ManualCandidates.Count -ne 1 -or $approval.ManualCandidates[0].Container -cne $Container -or $approval.ManualCandidates[0].CandidateImage -cne $CandidateImage -or $expiry -le [datetimeoffset]::UtcNow) {throw 'Expired or mismatched media candidate'}
 & (Join-Path $PSScriptRoot 'Assert-WUDV16Readiness.ps1') -ManagedLock $lock -ExpectedPolicySHA256 '__POLICY__'
 $idle = Join-Path $root 'Assert-MediaWorkloadIdle.ps1'
 if ((Get-FileHash $idle).Hash -cne 'D169B6024EF7722D817BD604361A93836991B5DAD85D54EB979273C3FC317076') {throw 'Workload check changed'}
 & $idle -Service $Container
 if ($expiry -le [datetimeoffset]::UtcNow -or (Get-ManagedContainerInspect $Container).Id -cne $old.Id) {throw 'Media approval expired or service changed during readiness'}
'@
    $reserve = 'Reserve-ManagedAttempt $Container $CandidateImage $new.Id $approvalHash (Join-Path $dir ''receipt.json'')'
    $dispatcher = Replace-Exact $dispatcher $reserve ($gate.Replace('__POLICY__',$policyHash)+[char]10+$reserve) 1
    $dispatcher = Replace-Exact $dispatcher '$lock=[IO.File]::Open((Join-Path $root ''managed-update.lock''),''OpenOrCreate'',''ReadWrite'',''None'')' ('function Open-TransactionLock {' + ${function:Open-TransactionLock}.ToString() + '}' + [char]10 + '$lock=Open-TransactionLock (Join-Path $root ''managed-update.lock'')') 1
    $scan = Join-Path $maintenance 'registry-status.json'
    $identity = ''
    if ($DashboardId) {
        $targets['open-webui'] = 'ghcr.io/open-webui/open-webui'
        $manual = Get-Content "$PSScriptRoot\Manual.json" -Raw | ConvertFrom-Json -AsHashtable
        foreach ($entry in $manual.Keys) { $targets[$entry]=$manual[$entry].repo }
        $inventory = Get-DashboardCandidate $targets
        $identity = $script:dashboardContainerId
        $targets = @{$inventory.Container=$targets[$inventory.Container]}
    } else {
        if ((Get-Item $scan).LastWriteTimeUtc -lt [datetime]::UtcNow.AddHours(-2)) {throw 'Stale media inventory'}
        $inventory = Get-Content $scan -Raw | ConvertFrom-Json
    }
    . (Join-Path $PSScriptRoot 'RegistryRetry.ps1')
    $pull = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'ImmutablePull.ps1'))
    $pull = Replace-Exact $pull '$Candidate -cnotmatch ''^ghcr\.io/open-webui/open-webui@sha256:[a-f0-9]{64}$''' '$Candidate -cne $expectedImage' 1
    . ([scriptblock]::Create($pull))
    foreach ($name in $targets.Keys) {
        $repo = $targets[$name]
        $row = @($inventory | Where-Object Container -CEQ $name)
        $special = $DashboardId -and $manual.Contains($name)
        $channel = if ($special) {$row[0].Source.Substring($repo.Length)} elseif ($name -ceq 'open-webui') {':main'} else {':latest'}
        if ($row.Count -ne 1 -or $row[0].Source -cne ($repo+$channel) -or $row[0].Health -cne 'healthy') {throw "Invalid media inventory for $name"}
        if ($row[0].Status -ceq 'UpstreamUnchanged') { $report.Media[$name]='Current'; continue }
        if ($row[0].Status -cne 'DigestChangedReview' -or $row[0].RemoteDigest -cnotmatch '^sha256:[a-f0-9]{64}$') {throw "Unverified candidate for $name"}
        $expectedImage = $repo+'@'+$row[0].RemoteDigest
        $live = Get-ContainerInfo $name
        if ($live.Image -ceq $row[0].RemoteDigest) { $report.Media[$name]='Current'; continue }
        Invoke-V19ImmutablePull $expectedImage
        if ($special) {
            $guard = Open-TransactionLock (Join-Path $maintenance 'managed-update.lock')
            try {
                & "$PSScriptRoot\Assert-WUDV16Readiness.ps1" -ManagedLock $guard -ExpectedPolicySHA256 $policyHash
                # AWAC takes the same lock inside its authenticated mode and update commands.
                if ($name -ceq 'ollama') { $guard.Dispose() }
                $python = 'C:\Program Files\HomeLab\AWAC\Runtime\Scripts\python.exe'
                & $python -I -B "$PSScriptRoot\Manual.py" $name $identity $row[0].Source $row[0].RemoteDigest $DashboardId
                if ($LASTEXITCODE) { throw "Manual update withheld or rolled back for $name" }
                $report.Media[$name]=$expectedImage
                Write-Report
                continue
            } finally { $guard.Dispose() }
        }
        $approval = @{Schema=1;Enabled=$true;ExpiresUtc=[datetimeoffset]::UtcNow.AddMinutes(15).ToString('o')
            AutomaticOpenWebUI=$false;ManualCandidates=@(@{Container=$name;CandidateImage=$expectedImage})}
        Save-StageText 'media-approval.json' ($approval | ConvertTo-Json -Compress -Depth 4)
        $hash = Get-Sha256 (Join-Path $stageRoot 'media-approval.json')
        Save-StageText 'media-dispatch.ps1' ($dispatcher.Replace('__HASH__',$hash).Replace('__LIVE__',$identity))
        $file = Join-Path $stageRoot 'media-dispatch.ps1'
        Assert-Parser $file
        $report.Media[$name]='Pending'
        Write-Report
        & (Join-Path $PSHOME 'pwsh.exe') -NoProfile -NonInteractive -File $file -Action Deploy -Container $name -CandidateImage $expectedImage -ConfirmDeploy | Out-Host
        if ($LASTEXITCODE -ne 0) { $report.Media[$name]='Failed or deferred'; throw "Media dispatcher stopped at $name" }
        $current = Get-ContainerInfo $name
        $imageId = Invoke-WudDocker @('image','inspect','--format','{{.Id}}',$expectedImage)
        if ($current.Image -cne $imageId -or $current.State.Health.Status -cne 'healthy' -or ($DashboardId -and $current.Id -ceq $identity)) { throw "Media verification failed for $name" }
        $report.Media[$name]=$expectedImage
        Write-Report
    }
    $report.MediaUpdates = @($report.Media.Values | Where-Object { $_ -match '@sha256:' }).Count
    Write-Host "Media updates verified: $($report.MediaUpdates)"
}
