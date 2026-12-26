<#
.SYNOPSIS
Preview the Kuma collector exception for isolated OpenCode networks.
.DESCRIPTION
Preview the notes network check or migrate its working directory in the reviewed HomeLab collector.
.PARAMETER Approve
Optional SHA-256 digest returned by the preview. Omit it to preview without replacing the collector.
.EXAMPLE
.\Review-NotesNetwork.ps1
.NOTES
Name: Review-NotesNetwork.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual review
Trigger: Developer
Parameters: Approve defaults to a read-only preview when omitted.
Dependencies: PowerShell 7.5 and the local collector
Permissions: Deployment account with access to the protected service files
Inputs: Approve, current collector and Docker network layout
Outputs: Candidate digest or verified collector replacement
Logging: Standard output and errors
ExitCodes: Returns normally on success. Errors stop the caller.
SideEffects: Approval replaces the collector and preserves its previous file.
Recovery: Verify and restore the matching .original file.
#>
#requires -Version 7.5
param([string]$Approve)
$ErrorActionPreference = 'Stop'
$path = 'D:\Docker\Maintenance\Kuma-Collectors\Collect-KumaHealth.ps1'
$bytes = [IO.File]::ReadAllBytes($path)
$before = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes))
$original = '5C3034432B0E2C33681B8D8F31B3C48347B660B0FC08F8DD3D95113591E07C75'
$grouped = '780B78B9CDAF7F01D959D61F3F7F3017531E8FD3111B06FB9EBAF2396307791F'
if ($before -cnotin @($original,$grouped)) { throw 'Collector changed' }
$source = [Text.Encoding]::UTF8.GetString($bytes)
if ($before -ceq $grouped) {
    $old = 'D:\AI\OpenCode-Acceptance\notes-round$round'
    $next = $source.Replace($old,'D:\AI\OpenCode\Acceptance\notes-round$round')
} else {
    $anchor = '                                    # ARTEX uses project bridges, never the shared network.'
    if ($source.Split($anchor,[StringSplitOptions]::None).Count -ne 2) { throw 'Collector structure changed' }
    $check = @'
                                    if ($hvProject -cmatch '^oc-round([0-9]+)$') {
                                        $round = $Matches[1]
                                        $verifiedContainerCount++
                                        try {
                                            $projectDir = "D:\AI\OpenCode\Acceptance\notes-round$round"
                                            $bridge = $hvProject + '_local'
                                            $links = @($c.NetworkSettings.Networks.PSObject.Properties)
                                            $ports = @($c.HostConfig.PortBindings.PSObject.Properties)
                                            if ($hvLabels.'com.docker.compose.service' -cne 'notes' -or
                                                $hvLabels.'com.docker.compose.project.working_dir' -ine $projectDir -or
                                                $hvLabels.'com.docker.compose.project.config_files' -ine "$projectDir\compose.yaml" -or
                                                $wudKuma91ContainerName -cne "$hvProject-notes-1" -or
                                                $c.Config.Image -cne 'python:3.12-slim' -or $c.HostConfig.Privileged -ne $false -or
                                                $ports.Count -ne 1 -or $ports[0].Name -cne '8080/tcp' -or $ports[0].Value.Count -ne 1 -or
                                                $ports[0].Value[0].HostIp -cne '127.0.0.1' -or $ports[0].Value[0].HostPort -cne '48761' -or
                                                $links.Count -ne 1 -or $links[0].Name -cne $bridge -or
                                                $links[0].Value.NetworkID -cnotmatch '^[a-f0-9]{64}$') { throw 'Unexpected notes service' }
                                            $net = @(docker network inspect $links[0].Value.NetworkID | ConvertFrom-Json)[0]
                                            if ($LASTEXITCODE -or $net.Name -cne $bridge -or $net.Driver -cne 'bridge' -or
                                                $net.Labels.'com.docker.compose.project' -cne $hvProject -or
                                                $net.Labels.'com.docker.compose.network' -cne 'local' -or
                                                @($net.Containers.PSObject.Properties).Count -ne 1 -or
                                                $c.Id -cnotin $net.Containers.PSObject.Properties.Name) { throw 'Unexpected notes network' }
                                        } catch {
                                            $missing += "$wudKuma91ContainerName (notes network drift)"
                                        }
                                        continue
                                    }
'@
    $next = $source.Replace($anchor, $check + [char]10 + $anchor)
}
$null = [scriptblock]::Create($next)
$hash = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($next)))
if ($before -ceq $grouped -and $hash -cne '54E391F34AF96D4473C5B503394C5669029D6364864796AB3E0D36BC04839B35') {
    throw 'Unexpected path migration result'
}
if (!$Approve) { return $hash }
if ($Approve -cne $hash) { throw 'Collector preview mismatch' }
$temp = "$path.$hash.tmp"
$backup = "$path.$before.original"
if (Test-Path $backup) { throw 'Existing collector backup' }
[IO.File]::WriteAllText($temp,$next)
if ((Get-FileHash $path).Hash -cne $before -or (Get-FileHash $temp).Hash -cne $hash) { throw 'Collector drift' }
[IO.File]::Replace($temp,$path,$backup)
if ((Get-FileHash $path).Hash -cne $hash) { throw 'Collector verification failed' }
