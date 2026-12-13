[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$charts = Join-Path $env:WINDIR 'Microsoft.NET\assembly\GAC_MSIL\System.Windows.Forms.DataVisualization\v4.0_4.0.0.0__31bf3856ad364e35\System.Windows.Forms.DataVisualization.dll'
if (!(Test-Path -LiteralPath $charts)) { throw 'The .NET Framework Windows Forms chart library is required.' }
Push-Location $PSScriptRoot
try {
    & "$framework\csc.exe" /nologo /target:winexe /win32icon:Homelab.ico /platform:x64 /optimize+ /codepage:65001 /out:HomelabVisualizer.exe /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:System.Web.Extensions.dll /reference:System.Net.Http.dll /reference:System.Security.dll "/reference:$charts" Dashboard.cs DesktopSettings.cs DesktopBrief.cs DesktopMap.cs DesktopGraph.cs DesktopProfiles.cs DesktopViews.cs DesktopDetails.cs DesktopOperations.cs DesktopBulk.cs
    if ($LASTEXITCODE) { throw 'Desktop compilation failed.' }
} finally { Pop-Location }
