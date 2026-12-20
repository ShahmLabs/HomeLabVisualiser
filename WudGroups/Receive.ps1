# Included in the pinned runner. Resolve the policy channel again for each signed click.
function Test-AiRelease {
    (Get-FileHash 'C:\Program Files\AWAC\Start-AWACController.ps1').Hash -ceq 'DEEB2FA9674463F6D4024641530C6AF05BC7AE425BA61D031D5CF9EA48F7A4C7'
}
function Get-DashboardCandidate($repos) {
    $bridge = Join-Path $maintenance 'manual-bridge'
    $worker = [IO.File]::ReadAllText("$bridge\Invoke-ManagedRequest.ps1")
    $first = $worker.IndexOf('function Test-ApprovedPlatformDigest')
    . ([scriptblock]::Create($worker.Substring($first,$worker.IndexOf('if($SelfTest)')-$first)))
    $key = [Convert]::FromHexString((Get-Content "$bridge\key\secret" -Raw).Trim())
    $claim = "$bridge\claims\$DashboardId.wud"
    $r = Read-Request (Get-Content -LiteralPath $claim -Raw | ConvertFrom-Json -AsHashtable) $key $DashboardId
    if ($r.container -in 'ollama','ollama-cpu','open-webui' -and !(Test-AiRelease)) {throw 'AI updates staged pending controller review'}
    $live = Get-ContainerInfo $r.container
    if ($live.Id -cne $r.containerId -or $live.State.Health.Status -cne 'healthy') { throw 'Container changed or unhealthy' }
    $repo = $repos[$r.container]
    $channel = if ($manual.Contains($r.container)) { ':'+$manual[$r.container].tag } elseif ($r.container -ceq 'open-webui') {':main'} else {':latest'}
    if ($r.container -ceq 'nginx-proxy-manager') {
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
