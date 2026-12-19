<#
.SYNOPSIS
Run desktop acceptance checks.
.DESCRIPTION
Check package integrity and run Python and Node tests before optional live checks.
.PARAMETER Live
Include live inventory and service checks. Off by default.
.PARAMETER Portable
Use portable settings during live checks. Off by default.
.EXAMPLE
.\Test-Acceptance.ps1
.NOTES
Name: Test-Acceptance.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Dependencies: Python, Node and optionally the installed application and Docker
Permissions: Developer with local read access
Inputs: Release inputs, tests and optional live service data
Outputs: Test results and diagnostics
Logging: Standard output and PowerShell errors
ExitCodes: Success returns normally. Unhandled errors fail the invocation.
SideEffects: Runs test subprocesses and optionally queries running services
Recovery: Fix the failing check and rerun without -Live first
#>
[CmdletBinding()]
param([switch]$Live, [switch]$Portable)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    if (Test-Path -LiteralPath SHA256SUMS) {
        $files = @{}
        foreach ($line in Get-Content -LiteralPath SHA256SUMS) {
            if ($line -notmatch '^([0-9a-f]{64})  ([a-zA-Z0-9._-]+)$') { throw 'Invalid checksum record' }
            $hash,$file = $Matches[1],$Matches[2]
            if ($files.Contains($file) -or (Get-FileHash -LiteralPath $file).Hash -ne $hash) { throw "Invalid checksum for $file" }
            $files[$file] = $true
        }
        foreach ($file in 'server.py','homelab_mcp.py','mcp-requirements.txt','Register-Mcp.ps1','Test-Mcp.py','topology.mjs','local_ai.py','discovery.py','probe.py','environment.py','control.py','registry.py','compose.py','check_pocketrisu.py','check_pocketrisu.cjs','deployment.py','PyYAML.zip','verification.py','maintenance.py','media.py','seerr.py','connections.py','management.py','qbittorrent.py','HomelabVisualizer.exe','OxyPlot.dll','OxyPlot.WindowsForms.dll','OxyPlot-LICENSE.txt','Build-Desktop.ps1','CpuSensors.ps1','DriveWear.ps1','Dashboard.cs','DesktopCharts.cs','DesktopSettings.cs','DesktopBrief.cs','DesktopMap.cs','DesktopGraph.cs','DesktopProfiles.cs','DesktopViews.cs','DesktopDetails.cs','DesktopOperations.cs','DesktopBulk.cs','DesktopGuide.cs','Backup.ps1','Test-PhotoRecovery.py','Review-PhotoSchedule.ps1','Review-WinGetScope.ps1','Review-VhdxDrain.ps1','UpdateWatch.ps1','WindowsBroker.ps1','Install.ps1','Configure.ps1','README.md','progress.json') {
            if (!$files.Contains($file)) { throw "Missing checksum for $file" }
        }
        "Verified $($files.Count) release checksums"
    } elseif (!(Test-Path -LiteralPath 'PyYAML.zip')) {
        & .\Build-Desktop.ps1
    }
    foreach ($file in Get-ChildItem -File -Filter '*.ps1') {
        $errors = $null
        [Management.Automation.Language.Parser]::ParseFile($file.FullName,[ref]$null,[ref]$errors) | Out-Null
        if ($errors.Count) { throw "PowerShell parsing failed for $file" }
    }
    .\UpdateWatch.ps1 -Action Test
    python.exe -B -m unittest
    if ($LASTEXITCODE) { throw 'Python tests failed' }
    node.exe --test test_topology.mjs
    if ($LASTEXITCODE) { throw 'Topology tests failed' }
    if (!$Live) { return }
    $root = if ($Portable) { Join-Path $PSScriptRoot 'portable' } else { Join-Path $env:LOCALAPPDATA 'HomelabVisualizer' }
    $instance = Get-Content -Raw -LiteralPath (Join-Path $root 'session.json') | ConvertFrom-Json
    $uri = 'http://127.0.0.1:' + [int]$instance.port + '/api/topology'
    $denied = Invoke-WebRequest -NoProxy -MaximumRedirection 0 -TimeoutSec 5 -Uri $uri -SkipHttpErrorCheck
    if ($denied.StatusCode -ne 401) { throw 'Unauthorized request was not rejected' }
    $alerts = Invoke-WebRequest -NoProxy -MaximumRedirection 0 -TimeoutSec 5 -Uri ([uri]::new([uri]$uri,'/api/alerts')) -SkipHttpErrorCheck
    if ($alerts.StatusCode -ne 401) { throw 'Unauthorized incident feed request was not rejected' }
    foreach ($path in '/','/index.html','/app.js','/style.css','/topology.mjs') {
        $legacy = Invoke-WebRequest -NoProxy -MaximumRedirection 0 -TimeoutSec 5 -Uri ([uri]::new([uri]$uri,$path)) -SkipHttpErrorCheck
        if ($legacy.StatusCode -ne 404 -or [string]$legacy.Headers['Content-Type'] -notmatch 'application/json') {
            throw "Unexpected UI response on $path"
        }
    }
    $settings = .\Configure.ps1 -Portable:$Portable
    $archives = .\Configure.ps1 -Portable:$Portable -Backups
    if ($archives.limits.revision -ne $settings.revision -or
        $archives.limits.values.backupCount -ne $settings.values.backupCount -or
        $archives.limits.values.backupMiB -ne $settings.values.backupMiB -or
        ($archives.count -ge $settings.values.backupCount -and !$archives.blocked)) {
        throw 'Local backup limits disagree with the settings registry'
    }
    $windows = .\Configure.ps1 -Portable:$Portable -Windows
    $startup = .\Configure.ps1 -Portable:$Portable -Startup
    $boot = @($startup.rows | Where-Object setting -eq 'delayed')
    if ($startup.rows.Count -ne 4 -or @($startup.rows | Where-Object setting -eq 'laterSchedule').Count -ne 1 -or $startup.broker -isnot [bool] -or $startup.serviceBroker -isnot [bool] -or
        $boot.Count -ne 1 -or $boot[0].key -ne 'jellyfinDelay') { throw 'Incomplete startup inspection' }
    if ($startup.broker -and $startup.sessionMode -ne 'single') {
        $schedules = .\Configure.ps1 -Portable:$Portable -Schedules
        foreach ($row in $schedules.rows) {
            if ($row.name -notlike '\Custom - *' -or $row.lastResult -cnotmatch '^0x[0-9A-F]{8}$' -or
                ($row.psobject.Properties.Name | Where-Object { $_ -notin 'name','state','triggers','missed','lastRun','nextRun','lastResult' })) {
                throw 'Unexpected schedule fields'
            }
        }
    }
    $media = .\Configure.ps1 -Portable:$Portable -Media
    $withCopy = $media.apps | Where-Object { $_.backups.Count -gt 0 -and $_.supported } | Select-Object -First 1
    if ($withCopy) {
        $copy = $withCopy.backups[0]
        $check = .\Configure.ps1 -Portable:$Portable -Media -CheckMediaBackup @{app=$withCopy.app;id=$copy.id}
        if ($check.id -cne $copy.id -or $check.created -ne $copy.time -or $check.size -ne $copy.size -or
            $check.status -notin 'Passed','Unknown','Failed','Review') { throw 'Selected media archive changed' }
        if ($check.status -ne 'Passed') { Write-Warning "Selected archive needs review ($($check.status))" }
    }
    $compose = .\Configure.ps1 -Portable:$Portable -Compose
    $eligible = @($compose.psobject.Properties | Where-Object { $_.Value.uid })
    if (!$eligible.Count) { Write-Warning 'No uniquely bound Compose preferences.' }
    $history = .\Configure.ps1 -Portable:$Portable -History
    if ($history.integrity -ne 'Verified') { throw 'History integrity check failed' }
    if ($windows.rows.Count -ne 21 -or $null -eq $history.receipts) { throw 'Incomplete settings registry' }
    foreach ($key in 'PYTHONDONTWRITEBYTECODE','PIP_REQUIRE_VIRTUALENV','NO_COLOR','PYTHONNOUSERSITE','PYTHONSAFEPATH','PYTHONWARNDEFAULTENCODING',
                     'PIP_TIMEOUT','PIP_RETRIES','PIP_PROGRESS_BAR','COMPOSE_PARALLEL_LIMIT','COMPOSE_PROGRESS','COMPOSE_ANSI','COMPOSE_MENU') {
        $setting = @($windows.rows | Where-Object key -eq $key)
        if ($setting.Count -ne 1 -or $setting[0].target -ne "user/$key") { throw 'Unexpected Windows preference scope' }
    }
    if ($history.receipts.Count) {
        $latest = $history.receipts[0]
        $scoped = .\Configure.ps1 -Portable:$Portable -History -HistoryTarget $latest.targetKey
        if (!$scoped.receipts.Count -or $scoped.receipts.Count -gt 50 -or
            ($scoped.receipts | Where-Object { $_.targetKey -cne $latest.targetKey }) -or
            !($scoped.receipts | Where-Object { $_.id -eq $latest.id -and $_.fingerprint -ceq $latest.fingerprint })) {
            throw 'Target history does not agree with the recent change receipts.'
        }
    }
    $supported = @($media.apps | Where-Object supported)
    foreach ($app in $supported | Where-Object { !$_.connection }) {
        if ($null -eq $app.health) { Write-Warning "Health unavailable for $($app.app)"; continue }
        if ($app.health.Count -ne $app.reports) { throw 'Media health report count disagrees' }
        foreach ($report in $app.health) {
            $keys = $report.psobject.Properties.Name
            $hasId = 'indexerId' -cin $keys
            if ($report.level -notin 'error','warning','notice' -or !$report.check -or
                @($keys | Where-Object { $_ -cnotin 'level','check','indexerId','cooldownListed' }).Count -or
                ($hasId -and ($report.check -cne 'Indexer status' -or
                    ($report.indexerId -isnot [int] -and $report.indexerId -isnot [long]) -or
                    $report.indexerId -lt 1 -or $report.indexerId -gt [int]::MaxValue)) -or
                ('cooldownListed' -cin $keys -and (!$hasId -or $app.app -cne 'prowlarr' -or
                    $report.cooldownListed -isnot [bool] -or $report.cooldownListed))) {
                throw 'Unexpected media health report'
            }
        }
    }
    $intervals = @($media.apps | Where-Object { $_.rss.supported })
    foreach ($item in $intervals) {
        if ($item.rss.values.rssSyncInterval -ne $item.tasks.RssSync.interval -or
            $item.rss.task -ne $item.tasks.RssSync.id -or $item.rss.binding.uid -ne $item.binding.uid) {
            throw 'Media scheduler evidence disagrees with the settings registry'
        }
    }
    if (@($supported | Where-Object { !$_.connection }).Count -ne 4) { Write-Warning 'Some media settings are unavailable or read-only.' }
    $jf = $media.apps | Where-Object app -eq jellyfin
    if (!$jf -or $jf.unavailable) { Write-Warning 'Jellyfin stored preferences unavailable.' }
    elseif (!$jf.connection.state -or !$jf.trackingOnly -or ($jf.runtime -and
            ($jf.sessions -lt $jf.playback -or $jf.runtime.psobject.Properties.Name.Count -ne 6))) {
        throw 'Incomplete Jellyfin connection or runtime comparison'
    }
    $qb = $media.apps | Where-Object app -eq qbittorrent
    if (!$qb -or $qb.unavailable) { Write-Warning 'qBittorrent configuration unavailable.' }
    elseif (!$qb.connection.state -or ($qb.supported -and ($qb.connection.state -ne 'Configured' -or !$qb.apiVersion))) {
        throw 'Incomplete qBittorrent registry'
    }
    $seerr = $media.apps | Where-Object app -eq seerr
    if (!$seerr -or $seerr.unavailable) { Write-Warning 'Seerr public preferences unavailable.' }
    elseif ($seerr.values.hideAvailable -isnot [bool] -or $seerr.values.hideRequested -isnot [bool] -or
            $seerr.hideBlocklisted -isnot [bool] -or !$seerr.connection.state) { throw 'Incomplete Seerr registry' }
    $inventory = .\Configure.ps1 -Portable:$Portable -Topology
    $stream = .\Configure.ps1 -Portable:$Portable -Activity
    if (!$stream.status -or $null -eq $stream.notices -or $stream.notices.Count -gt 50 -or
        $null -eq $stream.events -or $stream.events.Count -gt 50 -or
        @($stream.events | Where-Object { $null -eq $_.delayMs -or !$_.received -or !$_.sequence }).Count) {
        throw 'Incomplete Docker stream evidence'
    }
    $index = .\Configure.ps1 -Portable:$Portable -Registry
    foreach ($app in $intervals) {
        $limits = $app.limits
        if (!$limits -or $limits.binding.uid -ne $app.binding.uid -or $limits.source -ne $app.rss.source) {
            throw 'Release limits and RSS were not observed from the same configuration'
        }
        foreach ($key in 'minimumAge','retention','maximumSize') {
            $field = @($index.rows | Where-Object { $_.target -eq "media/$($app.app)/limits" -and $_.key -eq $key })
            if ($field.Count -ne 1 -or $field[0].stored -ne $limits.values.$key -or
                $field[0].PSObject.Properties.Name -contains 'effective') {
                throw 'Release limits disagree with stored indexer settings'
            }
        }
    }
    foreach ($field in $index.rows) {
        if ($field.adapter -eq 'compose') {
            $expected = $compose.($field.target).uid
        } elseif ($field.adapter -eq 'ollama') {
            if ($field.owner -cnotin 'ollama','ollama-cpu' -or $field.target -cne "ollama/$($field.owner)" -or
                ($field.key -cnotlike 'OLLAMA_*' -and $field.key -cnotin 'CUDA_VISIBLE_DEVICES','HIP_VISIBLE_DEVICES','NVIDIA_VISIBLE_DEVICES') -or
                $field.access -notin 'Read only','Tracking only' -or
                $field.PSObject.Properties.Name -contains 'effective') {
                throw 'Invalid Ollama tracking scope'
            }
            $expected = ($inventory.sources.Docker.nodes.PSObject.Properties | Where-Object {
                $_.Value.kind -eq 'container' -and $_.Value.name -ceq $field.owner -and $_.Value.state -eq 'running' -and
                $_.Value.tag -cmatch '^ollama/ollama(?:[:@]|$)'
            }).Name
        } elseif ($field.adapter -in 'restart','config') {
            $service = $field.target.Split('/',2)[1]
            $edges = @($inventory.sources.Docker.edges | Where-Object {
                $_.relation -eq 'instantiated by' -and $_.a -ceq "compose:$service"
            })
            if ($edges.Count -ne 1) { throw 'Compose settings require one container instance' }
            $expected = $edges[0].b
            $node = $inventory.sources.Docker.nodes.$expected
            if ($field.adapter -eq 'config' -and $field.target.StartsWith('probes/')) {
                if ($node.kind -ne 'container' -or $field.key -notin 'interval','timeout','start_period','retries' -or
                    $field.effective -cne $node.probeSchedule.($field.key) -or $field.stored -cnotin $field.choices) {
                    throw 'Compose health timing differs from Docker or the supported choices'
                }
            } elseif ($field.target -eq 'options/standalone-migration/photoprism') {
                if ($node.name -ne 'photoprism' -or $field.key -notin 'ThumbSize','ThumbSizeUncached' -or
                    $field.stored -cnotin $field.choices -or $field.dockerDefault -cnotin $field.choices) {
                    throw 'PhotoPrism thumbnail settings lack verified defaults or supported values'
                }
            } elseif ($field.adapter -eq 'config') {
                $bytes = if ($field.key -eq 'mem_limit') { $node.limits.memory } else { $node.limits.swapTotal }
                if ($node.kind -ne 'container' -or $field.key -notin 'mem_limit','memswap_limit' -or
                    $field.effective -cne "$($bytes / 1MB)m" -or $field.stored -cnotin $field.choices) {
                    throw 'Compose memory settings disagree with Docker or the supported limits'
                }
            } elseif ($node.kind -ne 'container' -or $node.restartPolicy -cne $field.effective -or
                ($field.access -eq 'Edit' -and $node.restartTarget -cne $service)) {
                throw 'Restart policy or edit access disagrees with Docker'
            }
        } elseif ($field.adapter -eq 'ram') {
            $expected = $field.target.Substring(4)
            $node = $inventory.sources.Docker.nodes.$expected
            if ($node.kind -ne 'container' -or $field.limit -ne $node.limits.memory) {
                throw 'RAM alert identity or memory cap disagrees with Docker'
            }
        } elseif ($field.adapter -eq 'media' -and $field.owner -ne 'jellyfin') {
            $expected = ($media.apps | Where-Object app -eq $field.owner).binding.uid
        } else { $expected = $null }
        if ($field.containerUid -cne $expected) { throw 'Settings disagree with the current container binding' }
    }
    $jellyfin = $media.apps | Where-Object app -eq jellyfin
    if (!$jellyfin -or $jellyfin.unavailable) { Write-Warning 'Jellyfin settings unavailable.' }
    else {
        $stored = @($index.rows | Where-Object target -eq 'media/jellyfin')
        $resume = @($index.rows | Where-Object target -eq 'media/jellyfin/resume')
        if ($jellyfin.supported -or !$jellyfin.trackingOnly -or $stored.Count+$resume.Count -ne 6 -or
            ($resume.Count -and ($resume.Count -ne 3 -or !$jellyfin.resume -or $jellyfin.playback -ne 0)) -or
            @($resume | Where-Object { $_.key -notin 'MinResumePct','MaxResumePct','MinResumeDurationSeconds' -or
                $_.effective -ne $jellyfin.runtime.($_.key) -or $_.stored -ne $_.effective }).Count -or
            @($stored | Where-Object { $_.access -notin 'Tracking only','Read only','Adopt only' -or
                ($_.PSObject.Properties.Name -contains 'effective' -and $_.effective -ne $jellyfin.runtime.($_.key)) -or
                $_.stored -ne $jellyfin.stored.($_.key) }).Count) {
            throw 'Jellyfin stored values or tracking permissions disagree with the registry'
        }
    }
    $variables = .\Configure.ps1 -Portable:$Portable -Environment
    foreach ($ref in $variables.inputs) {
        $owner = $variables.rows | Where-Object { $_.uid -eq $ref.uid -and $_.key -ceq $ref.key }
        if (!$owner -or !($owner.declarations | Where-Object { $_.inputs -ccontains $ref.input -and $_.rank -eq $ref.rank })) {
            throw 'Compose input does not match the container declaration'
        }
    }
    if (@($variables.rows | Where-Object adapter -eq windows).Count -ne $windows.rows.Count -or
        @($variables.rows | Where-Object { $_.access -ne 'Read only' -and !$variables.editors.($_.target) }).Count -or
        @($variables.rows | Where-Object { $_.uid -and $_.adapter -ne 'ollama' -and $_.access -notin 'Read only','Draft' }).Count) {
        throw 'Environment sources disagree with approved adapter scope'
    }
    foreach ($field in $variables.rows | Where-Object adapter -eq ollama) {
        $setting = @($index.rows | Where-Object { $_.adapter -eq 'ollama' -and $_.containerUid -ceq $field.uid -and $_.key -ceq $field.key })
        if ($setting.Count -ne 1 -or $field.access -ne $setting[0].access -or $field.target -cne $setting[0].target -or
            $field.observed -cne $setting[0].creation -or $field.mapped -cne $setting[0].mapped -or $field.mapStatus -ne $(if ($setting[0].mapStatus) { $setting[0].mapStatus } else { $setting[0].status }) -or
            ($setting[0].imageComparison -and ($field.imageComparison -cne $setting[0].imageComparison -or $field.imageDefault -cne $setting[0].imageDefault))) {
            throw 'Ollama environment disagrees with the creation and deployment map comparison'
        }
    }
    if (@($index.rows | Where-Object adapter -eq windows).Count -ne $windows.rows.Count -or
        @($index.rows | Where-Object adapter -eq settings).Count -ne $settings.schema.psobject.Properties.Name.Count -or
        @($index.rows | Where-Object { $_.access -ne 'Read only' -and !$index.editors.($_.target) }).Count -or
        @($index.rows | Where-Object { $_.adapter -eq 'compose' -and $_.access -notin 'Read only','Draft' }).Count) {
        throw 'Settings index disagrees with adapter data or access policy'
    }
    if ($null -eq $inventory.scanMs -or $inventory.collectorError -or $inventory.revision -ne $settings.revision) {
        throw 'No completed scan with current settings'
    }
    foreach ($key in $settings.schema.psobject.Properties.Name) {
        if ($null -eq $inventory.effective.$key -or $inventory.effective.$key -ne $settings.values.$key) {
            throw "Scan has not adopted $key"
        }
    }
    $now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    foreach ($name in 'WUD','Windows','Network','Docker','Stats','Kuma','AWAC','Ollama','Backups','Tailscale','WSL','Proxy','DNS','Events') {
        $source = $inventory.sources.$name
        $age = $now-$source.observed
        $maxAge = 2*$settings.values.pollSeconds+30
        if ($name -eq 'Network') { $maxAge += $settings.values.networkMinutes*60 }
        if ($null -eq $source -or $source.error -or $source.pending -or $age -lt -5 -or $age -gt $maxAge) {
            throw "Unavailable or stale source $name"
        }
    }
    $wud = $inventory.sources.WUD
    if (!$wud.reported -or $now-$wud.reported -gt 50400) { throw 'WUD report is unavailable or overdue' }
    if ($wud.api.status -eq 'Connected') {
        $listed = @($wud.nodes.psobject.Properties.Value | Where-Object { $_.kind -eq 'update' -and $_.apiUpdate -in 'Available','None reported','Unknown' })
        if ($listed.Count -ne $wud.api.tracked -or @($listed | Where-Object apiUpdate -eq 'Available').Count -ne $wud.api.available) {
            throw 'WUD API totals disagree with the update table'
        }
    }
    $observed = @($inventory.sources.Docker.nodes.psobject.Properties.Name | Where-Object { $_ -like 'container:*' })
    if (@($index.rows | Where-Object adapter -eq ram).Count -ne $observed.Count) {
        throw 'RAM alert coverage disagrees with Docker'
    }
    $actual = @(& 'C:\Program Files\Docker\Docker\resources\bin\docker.exe' --context desktop-linux ps -aq --no-trunc |
        ForEach-Object { 'container:' + $_ })
    if ($LASTEXITCODE -or (Compare-Object $actual $observed)) { throw 'Docker IDs disagree with live inventory' }
    $kuma = @($inventory.sources.Kuma.nodes.psobject.Properties.Value | Where-Object kind -eq monitor)
    $chartChecks = 0
    foreach ($name in 'Windows','Stats') {
        $source = $inventory.sources.$name
        $reading = $source.samples.psobject.Properties | Select-Object -First 1
        if (!$reading) { throw "No resource sample from $name" }
        $historyData = .\Configure.ps1 -Portable:$Portable -Topology -Trend @{uid=$reading.Name;seconds=86400}
        $matching = $historyData.points.Where({ $_[0] -eq $source.observed })
        if ($matching.Count -ne 1 -or $matching[0][1] -ne $reading.Value.cpu -or $matching[0][2] -ne $reading.Value.memory) {
            throw "Chart history disagrees with the $name sample"
        }
        $chartChecks++
    }
    $heartbeat = $inventory.sources.Kuma.nodes.psobject.Properties | Where-Object {
        $_.Value.kind -eq 'monitor' -and $_.Value.state -eq 'up' -and $null -ne $_.Value.pingMs -and
        $_.Value.heartbeat -le $inventory.sources.Kuma.observed -and $_.Value.heartbeat -ge $now-1800
    } | Select-Object -First 1
    if ($heartbeat) {
        $historyData = .\Configure.ps1 -Portable:$Portable -Topology -Trend @{uid=$heartbeat.Name;seconds=3600}
        $matching = $historyData.points.Where({ $_[0] -eq $heartbeat.Value.heartbeat })
        if ($matching.Count -ne 1 -or $matching[0][1] -ne $heartbeat.Value.pingMs -or $matching[0][2] -ne 'up') {
            throw 'Chart history disagrees with the Kuma heartbeat'
        }
        $chartChecks++
    } else { Write-Warning 'No recent successful Kuma latency sample to compare.' }
    $resident = @($inventory.sources.Ollama.nodes.psobject.Properties.Value | Where-Object state -eq resident)
    $mcpPython = Join-Path $env:LOCALAPPDATA 'HomelabVisualizer\mcp-runtime\Scripts\python.exe'
    if (Test-Path -LiteralPath $mcpPython) {
        $active = (Get-Content -LiteralPath (Join-Path $root 'installation.json') -Raw | ConvertFrom-Json).active
        & $mcpPython -I -B .\Test-Mcp.py (Join-Path $root $active 'homelab_mcp.py')
        if ($LASTEXITCODE) { throw 'MCP acceptance failed.' }
    }
    [pscustomobject]@{UTC=[DateTime]::UtcNow.ToString('o'); ScanMs=$inventory.scanMs; Revision=$inventory.revision
        Collectors=$inventory.sources.psobject.Properties.Name.Count; Containers=$observed.Count
        DockerStream=$stream.status; DockerEvents=$stream.events.Count; StreamNotices=$stream.notices.Count
        Monitors=$kuma.Count; ChartChecks=$chartChecks; ResidentModels=$resident.Count; UnauthorizedStatus=$denied.StatusCode
        WudApi=$wud.api.status
        WudReportEntries=@($wud.nodes.psobject.Properties.Value | Where-Object { $_.kind -eq "update" -and $_.modified }).Count
        AutomaticReports=$wud.automatic.Count
        TaskEvidence=$inventory.sources.Events.nodes.psobject.Properties.Name.Count
        ComposeTargets=$eligible.Count
        ComposePolicyMatches=@($eligible | Where-Object { $_.Value.policy -in 'ManualRegistry','AutomaticRequestedNotEnabled','CustomSourcePending','CustomUpstream','LocalSource' }).Count
        StartupTasks=@($startup.rows | Where-Object { $_.setting -eq 'enabled' -and !$_.unavailable }).Count
        JellyfinDelayed=if ($boot[0].unavailable) { 'Unavailable' } else { $boot[0].enabled }
        ServiceBroker=$startup.serviceBroker
        StartupBroker=$startup.broker
        BrokerSchedules=if ($startup.sessionMode -eq 'single') { 'One action' } elseif ($startup.broker) { $schedules.rows.Count } else { 'Offline' }
        ComposeSettings=@($inventory.sources.Docker.environment | Where-Object comparison |
            ForEach-Object { $_.comparison.psobject.Properties.Value }).Count
        WindowsPreferences=$windows.rows.Count; MediaApps=$supported.Count; SeerrConnection=$seerr.connection.state
        RegistryFields=$index.rows.Count; RegistryMissing=$index.missing.Count
        EnvironmentRows=$variables.rows.Count; EnvironmentReview=@($variables.rows | Where-Object review).Count
        EnvironmentDrafts=@($variables.rows | Where-Object access -eq Draft).Count
        InputReferences=@($variables.inputs).Count
        QbittorrentConnection=$qb.connection.state; JellyfinConnection=$jf.connection.state
        MediaJobs=@($media.apps | ForEach-Object { if ($_.tasks) { $_.tasks.psobject.Properties.Name } }).Count
        ScheduledBackups=@($media.apps | ForEach-Object { if ($_.backups) { $_.backups } }).Count
        RssIntervals=$intervals.Count
        Receipts=$history.receipts.Count
        SkippedComposeReferences=$inventory.sources.Docker.skipped}
} finally { Pop-Location }
