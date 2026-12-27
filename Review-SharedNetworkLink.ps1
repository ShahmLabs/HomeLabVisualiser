<#
.SYNOPSIS
Verify the ARTEX bridge membership check before updating Kuma.
.DESCRIPTION
Check the pinned collector and preview the isolated bridge check before deployment.
.PARAMETER Approve
Optional SHA-256 digest returned by the preview. Omit it to preview without replacing the collector.
.EXAMPLE
.\Review-SharedNetworkLink.ps1
.NOTES
Name: Review-SharedNetworkLink.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual review
Trigger: Developer
Dependencies: PowerShell 7.5 and the local collector
Permissions: Deployment account with access to the protected service files
Inputs: Approve, collector source and Docker bridge identity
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
$before = 'FB761A06EAEDC560EC0EBA346A600D99D82B5F577BD9D143B373DA1F073E959A'
if ((Get-FileHash $path).Hash -cne $before) { throw 'Collector changed' }
$source = [IO.File]::ReadAllText($path)
$anchor = '                                            if ($links.Count -ne $layout[$service].Count)'
$check = @'
                                            if ($service -ceq 'artex' -and $network -cin $links.Name) {
                                                $shared = $c.NetworkSettings.Networks.$network
                                                if ($shared.NetworkID -cnotmatch '^[a-f0-9]{64}$') { throw 'Invalid shared network ID' }
                                                $sharedBridge = @(docker network inspect $network | ConvertFrom-Json)[0]
                                                if ($LASTEXITCODE -or $sharedBridge.Id -cne $shared.NetworkID -or
                                                    $sharedBridge.Driver -cne 'bridge' -or $c.Id -cnotin $sharedBridge.Containers.PSObject.Properties.Name) {
                                                    throw 'Shared network drift'
                                                }
                                                $links = @($links | Where-Object Name -cne $network)
                                            }
'@
$next = $source.Replace('ARTEX uses project bridges, never the shared network.', 'Only the application may also join the shared bridge.').
    Replace($anchor, $check.Replace("`r",'') + [char]10 + $anchor)
$null = [scriptblock]::Create($next)
$hash = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($next)))
if (!$Approve) { return $hash }
if ($Approve -cne $hash) { throw 'Collector preview mismatch' }
$temp = "$path.$hash.tmp"
$backup = "$path.$before.original"
if (Test-Path $backup) { throw 'Existing collector backup' }
[IO.File]::WriteAllText($temp,$next)
if ((Get-FileHash $path).Hash -cne $before -or (Get-FileHash $temp).Hash -cne $hash) { throw 'Collector drift' }
[IO.File]::Replace($temp,$path,$backup)
if ((Get-FileHash $path).Hash -cne $hash) { throw 'Collector verification failed' }
