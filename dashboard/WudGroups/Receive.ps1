<#
.SYNOPSIS
Resolve a signed dashboard request against current policy.
.DESCRIPTION
Check the controller release and match a signed dashboard request to its permitted registry image.
.EXAMPLE
Get-Help Get-DashboardCandidate -Full
.NOTES
Name: Receive.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Called by the V19 runner
Trigger: V19 dispatcher
Parameters: No script arguments. Get-DashboardCandidate receives the repository map.
Dependencies: PowerShell 7.5 and WUD
Permissions: Deployment account with access to the protected service files
Inputs: Request ID, service policy, AWAC launcher and registry digest
Outputs: Verified candidate or rejection
Logging: Standard output and errors
ExitCodes: Returns normally on success. Errors stop the caller.
SideEffects: Reads local state and registry metadata.
Recovery: Review the failed check before issuing a new request.
#>
# Included in the pinned runner. Resolve the policy channel again for each signed click.
function Test-AiRelease {
    (Get-FileHash 'C:\Program Files\HomeLab\AWAC\Controller\Start-AWACController.ps1').Hash -ceq 'D0B1FF9479028543834B241555A826886E0131CBF15A26F30B53DA427892F3C6'
}
function Read-DashboardRequest($repos) {
    $bridge = Join-Path $maintenance 'manual-bridge'
    $worker = [IO.File]::ReadAllText("$bridge\Invoke-ManagedRequest.ps1")
    $first = $worker.IndexOf('function Test-ApprovedPlatformDigest')
    . ([scriptblock]::Create($worker.Substring($first,$worker.IndexOf('if($SelfTest)')-$first)))
    $key = [Convert]::FromHexString((Get-Content "$bridge\key\secret" -Raw).Trim())
    $claim = "$bridge\claims\$DashboardId.wud"
    return Read-Request (Get-Content -LiteralPath $claim -Raw | ConvertFrom-Json -AsHashtable) $key $DashboardId
}

function Get-DashboardCandidate($repos) {
    $r = $dashboardRequest
    if (!$repos.Contains($r.container) -or ([datetimeoffset]::UtcNow - [datetimeoffset]$r.created).TotalMinutes -gt 15) {
        throw 'Dashboard target unavailable or preflight exceeded the deployment window'
    }
    $bridge = Join-Path $maintenance 'manual-bridge'
    $worker = [IO.File]::ReadAllText("$bridge\Invoke-ManagedRequest.ps1")
    $first = $worker.IndexOf('function Test-ApprovedPlatformDigest')
    . ([scriptblock]::Create($worker.Substring($first,$worker.IndexOf('if($SelfTest)')-$first)))
    if ($r.container -in 'ollama','ollama-cpu','open-webui' -and !(Test-AiRelease)) {throw 'AI updates staged pending controller review'}
    $live = Get-ContainerInfo $r.container
    if ($live.Id -cne $r.containerId) { throw 'Container changed' }
    if ($r.container -cin 'artex-scopesentry-mongo','artex-scopesentry-redis') {
        & 'C:\Program Files\HomeLab\AWAC\Runtime\Scripts\python.exe' -I -B "$PSScriptRoot\Manual.py" --check-database $r.container $r.containerId
        if ($LASTEXITCODE) { throw 'Database health check failed' }
    } elseif ($live.State.Health.Status -cne 'healthy') { throw 'Container unhealthy' }
    $repo = $repos[$r.container]
    $channel = if ($manual.Contains($r.container)) { ':'+$manual[$r.container].tag } elseif ($r.container -ceq 'open-webui') {':main'} else {':latest'}
    if ($r.container -ceq 'local-nginx-proxy-manager') {
        $current = $live.Config.Image.Split('@')[0].Split(':')[-1]
        if ($current -cnotmatch '^2\.\d+\.\d+$') {throw 'Unrecognised proxy channel'}
        if ($r.kind -ceq 'tag') {
            if ($r.remote -cnotmatch '^2\.\d+\.\d+$' -or [version]$r.remote -le [version]$current) {throw 'Unsupported proxy migration'}
            $current = $r.remote
        }
        $channel = ':'+$current
    }
    if ($r.kind -ceq 'tag' -and $manual.Contains($r.container) -and $r.remote -cne $channel.Substring(1)) { throw 'Release line change requires a migration' }
    function Resolve-Index($tag) {
        $digests = @(Read-Registry ($repo+$tag) | Where-Object {$_ -cmatch '^Digest:\s+sha256:[a-f0-9]{64}\s*$'} | ForEach-Object {($_ -split '\s+')[1]})
        if ($digests.Count -ne 1) { throw 'Ambiguous registry digest' }
        return $digests[0]
    }
    $digest = Resolve-Index $channel
    if ($r.kind -ceq 'tag') {
        if ((Resolve-Index (':'+$r.remote)) -cne $digest) { throw 'Tag differs from policy channel' }
    } elseif ($r.remote -cne $digest) {
        $index = (Read-Registry ($repo+'@'+$digest) -Raw) -join [char]10 | ConvertFrom-Json
        if (!(Test-ApprovedPlatformDigest $digest $r.remote $index)) { throw 'Digest differs from policy channel' }
    }
    $script:dashboardContainerId = $r.containerId
    return [pscustomobject]@{Container=$r.container;Source=$repo+$channel;Health='healthy';Status='DigestChangedReview';RemoteDigest=$digest}
}
