[CmdletBinding(DefaultParameterSetName='Read')]
param(
    [switch]$Portable,
    [Parameter(ParameterSetName='Start',Mandatory)][switch]$Start,
    [Parameter(ParameterSetName='Stop',Mandatory)][switch]$Stop,
    [Parameter(ParameterSetName='Inventory',Mandatory)][switch]$Topology,
    [Parameter(ParameterSetName='Read')][switch]$Activity,
    [Parameter(ParameterSetName='Inventory')][ValidateNotNull()][hashtable]$Trend,
    [Parameter(ParameterSetName='Read')][ValidateNotNullOrEmpty()][string]$Brief,
    [Parameter(ParameterSetName='Read')][hashtable]$Explain,
    [Parameter(ParameterSetName='Registry',Mandatory)][switch]$Registry,
    [Parameter(ParameterSetName='Registry')][ValidateNotNull()][hashtable]$RamDraft,
    [Parameter(ParameterSetName='Registry')][ValidateNotNull()][hashtable]$LatencyDraft,
    [Parameter(ParameterSetName='Registry')][ValidateNotNull()][hashtable]$AssistantDraft,
    [Parameter(ParameterSetName='Environment',Mandatory)][switch]$Environment,
    [Parameter(ParameterSetName='Windows',Mandatory)][switch]$Windows,
    [Parameter(ParameterSetName='Windows')][switch]$SearchPath,
    [Parameter(ParameterSetName='Windows')][switch]$PathTools,
    [Parameter(ParameterSetName='Startup',Mandatory)][switch]$Startup,
    [Parameter(ParameterSetName='Schedules',Mandatory)][switch]$Schedules,
    [Parameter(ParameterSetName='Maintenance',Mandatory)][switch]$Maintenance,
    [Parameter(ParameterSetName='ReviewMaintenance',Mandatory)][switch]$ReviewMaintenance,
    [Parameter(ParameterSetName='StartupDraft',Mandatory)][hashtable]$StartupDraft,
    [Parameter(ParameterSetName='Media',Mandatory)][switch]$Media,
    [Parameter(ParameterSetName='Media')][hashtable]$CheckMediaBackup,
    [Parameter(ParameterSetName='Connect',Mandatory)][switch]$ConnectSeerr,
    [Parameter(ParameterSetName='ConnectTransfer',Mandatory)][switch]$ConnectQbittorrent,
    [Parameter(ParameterSetName='ConnectTransfer')]
    [Parameter(ParameterSetName='Connect')][ValidateRange(0,365)][int]$Days=90,
    [Parameter(ParameterSetName='Disconnect',Mandatory)][switch]$DisconnectSeerr,
    [Parameter(ParameterSetName='DisconnectTransfer',Mandatory)][switch]$DisconnectQbittorrent,
    [Parameter(ParameterSetName='History',Mandatory)][switch]$History,
    [Parameter(ParameterSetName='History')][ValidateLength(1,512)][string]$HistoryTarget,
    [Parameter(ParameterSetName='History')][hashtable]$RestoreReceipt,
    [Parameter(ParameterSetName='Compose',Mandatory)][switch]$Compose,
    [Parameter(ParameterSetName='Compose')][switch]$ReviewAll,
    [Parameter(ParameterSetName='ComposeDraft',Mandatory)][hashtable]$ComposeDraft,
    [Parameter(ParameterSetName='ComposeReview',Mandatory)][hashtable]$ComposeReview,
    [Parameter(ParameterSetName='Compose')][switch]$Deployments,
    [Parameter(ParameterSetName='Profiles',Mandatory)][switch]$Profiles,
    [Parameter(ParameterSetName='Verify',Mandatory)][switch]$Verify,
    [Parameter(ParameterSetName='Report',Mandatory)][switch]$Report,
    [Parameter(ParameterSetName='Backups',Mandatory)][switch]$Backups,
    [Parameter(ParameterSetName='CreateBackup',Mandatory)][switch]$CreateBackup,
    [Parameter(ParameterSetName='CheckBackup',Mandatory)][string]$CheckBackup,
    [Parameter(ParameterSetName='SaveProfile',Mandatory)][hashtable]$SaveProfile,
    [Parameter(ParameterSetName='MediaDraft',Mandatory)][hashtable]$MediaDraft,
    [Parameter(ParameterSetName='Preference',Mandatory)][hashtable]$Preference,
    [Parameter(ParameterSetName='Preview',Mandatory)][hashtable]$Preview,
    [Parameter(ParameterSetName='Preview')][ValidateSet('deploy','config','restart','memory','power','watch','dns','wsl','taskage','winget','vhdx')][string]$Adapter,
    [Parameter(ParameterSetName='Approve',Mandatory)][psobject]$Approve,
    [Parameter(ParameterSetName='Approve')][ValidateNotNullOrEmpty()][string]$ConfirmName
)
$ErrorActionPreference = 'Stop'
$root = if ($Portable) { Join-Path $PSScriptRoot 'portable' } else { Join-Path $env:LOCALAPPDATA 'HomelabVisualizer' }
$session = Join-Path $root 'session.json'
if ($Start) {
    if (([Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Start the collector from a standard PowerShell session.'
    }
    $state = Get-Content -Raw -LiteralPath (Join-Path $root 'installation.json') | ConvertFrom-Json -AsHashtable
    if ($state.product -ne 'HomelabVisualizer' -or $state.active -notmatch '^release-[A-F0-9]{16}$') { throw 'Invalid installation.' }
    $entry = Join-Path $root $state.active 'server.py'
    if ((Get-FileHash -LiteralPath $entry).Hash -ne $state.releases[$state.active]['server.py']) { throw 'Unexpected server hash.' }
    $child = Start-Process -FilePath (Get-Command python.exe).Source -ArgumentList ('-B "' + $entry + '" --background') -WindowStyle Hidden -PassThru
    for ($i=0; $i -lt 60; $i++) {
        if ((Test-Path -LiteralPath $session) -and ($child.HasExited -or
            (Get-Content -Raw -LiteralPath $session | ConvertFrom-Json).pid -eq $child.Id)) { break }
        Start-Sleep -Milliseconds 200
    }
}
if (!(Test-Path -LiteralPath $session)) { throw 'Start the installed visualizer first.' }
$instance = Get-Content -Raw -LiteralPath $session | ConvertFrom-Json
$base = 'http://127.0.0.1:' + [int]$instance.port + '/api/'
$auth = @{Authorization='Bearer ' + (ConvertTo-SecureString $instance.protected | ConvertFrom-SecureString -AsPlainText)}
function Invoke-VisualizerApi([string]$Route, $Request) {
    $options = @{Uri=$base+$Route; Headers=$auth; NoProxy=$true; MaximumRedirection=0; TimeoutSec=110}
    if ($Route -eq 'deploy/apply') { $options.TimeoutSec=240 }
    if ($Route -eq 'config/apply') { $options.TimeoutSec=900 }
    if ($null -ne $Request) {
        $options.Method = 'POST'
        $options.ContentType = 'application/json'
        $options.Body = ConvertTo-Json -InputObject $Request -Compress -Depth 16
    }
    if ($Route.EndsWith('/preview') -and $PSVersionTable.PSVersion -ge [version]'7.5') {
        # Preserve signed timestamps exactly through approval.
        return (Invoke-WebRequest @options).Content | ConvertFrom-Json -DateKind String
    }
    Invoke-RestMethod @options
}
if ($Stop) {
    Invoke-VisualizerApi 'stop' @{stop='HomelabVisualizer'} | Out-Null
    Wait-Process -Id $instance.pid -Timeout 35 -ErrorAction SilentlyContinue
    if (Get-Process -Id $instance.pid -ErrorAction SilentlyContinue) { throw 'Collector is still stopping.' }
    return
}
if ($Topology -and $null -ne $Trend) { return Invoke-VisualizerApi 'trend' $Trend }
if ($Topology) { return Invoke-VisualizerApi 'topology' }
if ($Activity) {
    if ($Brief -or $null -ne $Explain) { throw 'Use -Activity separately from -Brief and -Explain.' }
    return Invoke-VisualizerApi 'activity'
}
if ($Explain) {
    if (!$Brief -or $Explain.ContainsKey('id')) { throw 'Supply the component ID via -Brief.' }
    return Invoke-VisualizerApi 'explain' (@{id=$Brief} + $Explain)
}
if ($Brief) { return Invoke-VisualizerApi 'brief' @{id=$Brief} }
if ($Registry -and @($PSBoundParameters.Keys | Where-Object {$_ -in 'AssistantDraft','RamDraft','LatencyDraft'}).Count -gt 1) {
    throw 'Preview assistant, latency and RAM preferences separately.'
}
if ($Registry -and $null -ne $LatencyDraft) { return Invoke-VisualizerApi 'latency/preview' $LatencyDraft }
if ($Registry -and $null -ne $AssistantDraft) {
    return Invoke-VisualizerApi 'assistant/preview' $AssistantDraft
}
if ($Registry -and $null -ne $RamDraft) { return Invoke-VisualizerApi 'ram/preview' $RamDraft }
if ($Registry) { return Invoke-VisualizerApi 'registry' }
if ($Environment) { return Invoke-VisualizerApi 'environment' }
if ($Windows -and $PathTools) { return Invoke-VisualizerApi 'windows/path/tools' }
if ($Windows -and $SearchPath) { return Invoke-VisualizerApi 'windows/path' }
if ($Windows) { return Invoke-VisualizerApi 'windows' }
if ($Startup) { return Invoke-VisualizerApi 'startup' }
if ($Schedules) { return Invoke-VisualizerApi 'schedules' }
if ($Maintenance) { return Invoke-VisualizerApi 'maintenance' }
if ($ReviewMaintenance) { return Invoke-VisualizerApi 'maintenance' @{run=$true} }
if ($StartupDraft) { return Invoke-VisualizerApi 'startup/preview' $StartupDraft }
if ($CheckMediaBackup) { return Invoke-VisualizerApi 'media/check-backup' $CheckMediaBackup }
if ($Media) { return Invoke-VisualizerApi 'media' }
if ($ConnectSeerr -or $DisconnectSeerr -or $ConnectQbittorrent -or $DisconnectQbittorrent) {
    $app = if ($ConnectQbittorrent -or $DisconnectQbittorrent) { 'qbittorrent' } else { 'seerr' }
    $item = (Invoke-VisualizerApi 'media').apps | Where-Object app -eq $app
    if (!$item.connection) { throw "$app connection information unavailable." }
    $draft = @{version=$item.connection.version;action='disconnect'}
    if ($ConnectSeerr -or $ConnectQbittorrent) {
        if ($item.unavailable) { throw "$app binding unavailable." }
        $draft.action = 'connect'
        $draft.days = $Days
        $value = Read-Host "$app API key" -AsSecureString
        try { $draft.key = ConvertFrom-SecureString $value -AsPlainText } finally { $value.Dispose() }
    }
    try { return Invoke-VisualizerApi "$app/preview" $draft } finally { $draft.Remove('key') }
}
if ($Approve -and $Approve.plan.scope -cin 'deploy','restart','memory','config','power','winget','vhdx') {
    if (!$ConfirmName -or $ConfirmName -cne $Approve.plan.name) {
        throw 'Review the signed plan and supply the exact name with -ConfirmName.'
    }
    return Invoke-VisualizerApi ($Approve.plan.scope+'/apply') @{
        plan=$Approve.plan; fingerprint=$Approve.fingerprint; confirm=$ConfirmName
    }
}
if ($ConfirmName) { throw 'Use -ConfirmName only for deployment, container action, restart policy or Compose file changes and maintenance repairs.' }
if ($Approve -and $Approve.plan.scope -cin 'watch','dns','wsl','taskage') {
    return Invoke-VisualizerApi ($Approve.plan.scope+'/apply') $Approve
}
if ($Approve -and $Approve.plan.scope -eq 'connection') {
    $route = if ($Approve.plan.target -eq 'connection/qbittorrent') { 'qbittorrent/apply' } else { 'seerr/apply' }
    return Invoke-VisualizerApi $route $Approve
}
if ($RestoreReceipt -and $HistoryTarget) { throw 'Choose a target lookup or a restore preview.' }
if ($RestoreReceipt) { return Invoke-VisualizerApi 'history/preview' $RestoreReceipt }
if ($HistoryTarget) { return Invoke-VisualizerApi 'history' @{target=$HistoryTarget} }
if ($History) { return Invoke-VisualizerApi 'history' }
if ($Deployments -and $ReviewAll) { throw 'Choose -Deployments or -ReviewAll.' }
if ($Deployments) { return Invoke-VisualizerApi 'deploy' }
if ($ReviewAll) { return Invoke-VisualizerApi 'compose/survey' @{run=$true} }
if ($Compose) { return Invoke-VisualizerApi 'compose' }
if ($Profiles) { return Invoke-VisualizerApi 'profiles' }
if ($Verify) { return Invoke-VisualizerApi 'verification' @{run=$true} }
if ($Report) { return Invoke-VisualizerApi 'verification' }
if ($Backups) { return Invoke-VisualizerApi 'backups' }
if ($CreateBackup) { return Invoke-VisualizerApi 'backups' @{action='create'} }
if ($CheckBackup) { return Invoke-VisualizerApi 'backups' @{action='verify';name=$CheckBackup} }
if ($SaveProfile) { return Invoke-VisualizerApi 'profiles' $SaveProfile }
if ($ComposeDraft) { return Invoke-VisualizerApi 'compose/preview' $ComposeDraft }
if ($ComposeReview) { return Invoke-VisualizerApi 'compose/review' $ComposeReview }
if ($Adapter) { return Invoke-VisualizerApi ($Adapter.ToLowerInvariant()+'/preview') $Preview }
if ($Approve -and $Approve.plan.scope -eq 'compose') { return Invoke-VisualizerApi 'compose/apply' $Approve }
if ($Approve -and $Approve.plan.scope -eq 'assistant') { return Invoke-VisualizerApi 'assistant/apply' $Approve }
if ($MediaDraft) { return Invoke-VisualizerApi 'media/preview' $MediaDraft }
if ($Approve -and $Approve.plan.scope -eq 'media') { return Invoke-VisualizerApi 'media/apply' $Approve }
if ($Approve -and $Approve.plan.target -like 'ram/*') { return Invoke-VisualizerApi 'ram/apply' $Approve }
if ($Approve -and $Approve.plan.scope -eq 'latency') { return Invoke-VisualizerApi 'latency/apply' $Approve }
if ($Preference) { return Invoke-VisualizerApi 'windows/preview' $Preference }
if ($Approve -and $Approve.plan.scope -in 'machine','user','startup','path') { return Invoke-VisualizerApi 'windows/apply' $Approve }
if ($Approve) { return Invoke-VisualizerApi 'settings/apply' $Approve }
$current = Invoke-VisualizerApi 'settings'
if ($Preview) {
    $values = $current.values
    foreach ($name in $Preview.Keys) {
        if ($name -cnotin $current.schema.psobject.Properties.Name) { throw 'Unknown visualizer setting.' }
        $values.$name = $Preview[$name]
    }
    return Invoke-VisualizerApi 'settings/preview' @{revision=$current.revision; values=$values}
}
$current
