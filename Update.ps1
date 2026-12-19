<#
.SYNOPSIS
Update or roll back an installation.
.DESCRIPTION
Delegate to Install.ps1 and forward the portable, rollback and preview options.
.PARAMETER Portable
Use the portable installation. Off by default.
.PARAMETER Rollback
Restore the previous release. Off by default.
.EXAMPLE
.\Update.ps1 -WhatIf
.NOTES
Name: Update.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Dependencies: Install.ps1 and packaged release files
Permissions: Installation owner
Inputs: Selected installation and release
Outputs: Updated installation
Logging: Standard output and PowerShell errors
ExitCodes: Success returns normally. Unhandled errors fail the invocation.
SideEffects: May switch active release
Recovery: Run with -Rollback to return to the previous release
#>
[CmdletBinding(SupportsShouldProcess)]
param([switch]$Portable, [switch]$Rollback)
$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'Install.ps1') -Portable:$Portable -Rollback:$Rollback -WhatIf:$WhatIfPreference
