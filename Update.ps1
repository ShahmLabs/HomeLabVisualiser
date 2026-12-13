[CmdletBinding(SupportsShouldProcess)]
param([switch]$Portable, [switch]$Rollback)
$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'Install.ps1') -Portable:$Portable -Rollback:$Rollback -WhatIf:$WhatIfPreference
