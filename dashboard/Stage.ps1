# Assemble the flat runtime expected by the installed scripts.
[CmdletBinding()]
param([string]$Destination = (Join-Path ([IO.Path]::GetTempPath()) ('HomeLabVisualiser-' + [guid]::NewGuid())))
$ErrorActionPreference = 'Stop'
$target = New-Item -ItemType Directory -Path $Destination
$folders = @(
    'desktop'
    'web'
    'tests'
    'packaging'
    'windows/inventory'
    'windows/broker'
    'operations/reviews'
    'operations/install'
    'operations/recovery'
    'mcp'
    'backend/media'
    'backend/network'
    'backend/containers'
    'backend/monitoring'
    'backend/core'
    'docs'
)
foreach ($folder in $folders) {
    $source = Join-Path $PSScriptRoot $folder
    foreach ($file in Get-ChildItem -LiteralPath $source -File -Force) {
        if ($file.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Linked input $file" }
        [IO.File]::Copy($file.FullName, (Join-Path $target.FullName $file.Name))
    }
}
$settings = Join-Path $PSScriptRoot '../hlv.local.ini'
if (Test-Path -LiteralPath $settings) { Copy-Item -LiteralPath $settings -Destination $target.FullName }
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'WudGroups') -Destination $target.FullName -Recurse
$target.FullName
