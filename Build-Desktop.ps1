<#
.SYNOPSIS
Build the Windows desktop application.
.DESCRIPTION
Verify OxyPlot and PyYAML downloads and embed the sensor scripts in the x64 executable.
.EXAMPLE
.\Build-Desktop.ps1
.NOTES
Name: Build-Desktop.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Dependencies: .NET Framework 4.8 compiler, WPF and Windows Forms
Permissions: Write access to the checkout
Inputs: C# sources, icon, sensor scripts and pinned packages
Outputs: HomelabVisualizer.exe and dependencies
Logging: Standard output and PowerShell errors
ExitCodes: Success returns normally. Unhandled errors fail the invocation.
SideEffects: Downloads missing packages and replaces the executable
Recovery: Restore the previous build or rebuild the previous revision
#>
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
function Restore-ChartLibrary($Package, $File, $Hash) {
    $path = Join-Path $PSScriptRoot $File
    if (!(Test-Path -LiteralPath $path)) {
        $url = "https://api.nuget.org/v3-flatcontainer/$Package/2.2.0/$Package.2.2.0.nupkg"
        $download = (Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 30).RawContentStream
        $zip = [IO.Compression.ZipArchive]::new($download, 'Read')
        try {
            $bytes = [IO.MemoryStream]::new()
            $zip.GetEntry("lib/net462/$File").Open().CopyTo($bytes)
            $bytes.Position = 0
            if ((Get-FileHash -InputStream $bytes).Hash -ne $Hash) { throw "Unexpected download for $File" }
            [IO.File]::WriteAllBytes($path,$bytes.ToArray())
        } finally { $zip.Dispose() }
    }
    if ((Get-FileHash -LiteralPath $path).Hash -ne $Hash) { throw "Unexpected local file $File" }
}
Push-Location $PSScriptRoot
try {
    $yamlHash = '79005A0D97D5DDABFEEEA4CF676AF11E647E41D81C9A7722A193022ACCDB6B7C'
    if (!(Test-Path -LiteralPath 'PyYAML.zip')) {
        $wheel = (Invoke-WebRequest -Uri 'https://files.pythonhosted.org/packages/97/c9/39d5b874e8b28845e4ec2202b5da735d0199dbe5b8fb85f91398814a9a46/pyyaml-6.0.3-cp313-cp313-win_amd64.whl').RawContentStream
        try {
            if ((Get-FileHash -InputStream $wheel).Hash -ne $yamlHash) { throw 'Unexpected PyYAML wheel' }
            [IO.File]::WriteAllBytes((Join-Path $PSScriptRoot 'PyYAML.zip'),$wheel.ToArray())
        } finally { $wheel.Dispose() }
    }
    if ((Get-FileHash -LiteralPath 'PyYAML.zip').Hash -ne $yamlHash) { throw 'Unexpected local PyYAML archive' }
    Restore-ChartLibrary oxyplot.core OxyPlot.dll DA767E3D8C10674E6FFA72670952D1274544B453B68E774B29F03B5160A4A034
    Restore-ChartLibrary oxyplot.windowsforms OxyPlot.WindowsForms.dll 0758B8A4C129730E4585E717D4183D48B1167A78E4955CE704D9E6CC204148B2
    $compiler = [Diagnostics.ProcessStartInfo]::new("$framework\csc.exe")
    $compiler.UseShellExecute = $false
    $compiler.CreateNoWindow = $true
    $compiler.WorkingDirectory = $PSScriptRoot
    $compiler.Arguments = "/nologo /target:winexe /win32icon:Homelab.ico /resource:CpuSensors.ps1 /resource:DriveWear.ps1 /platform:x64 /optimize+ /codepage:65001 /out:HomelabVisualizer.exe /reference:`"$framework\WPF\WindowsBase.dll`" /reference:`"$framework\WPF\PresentationCore.dll`" /reference:`"$framework\WPF\PresentationFramework.dll`" /reference:`"$framework\WPF\WindowsFormsIntegration.dll`" /reference:System.Xaml.dll /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:System.Web.Extensions.dll /reference:System.Net.Http.dll /reference:System.Security.dll /reference:OxyPlot.dll /reference:OxyPlot.WindowsForms.dll Dashboard.cs DesktopCharts.cs DesktopSettings.cs DesktopBrief.cs DesktopMap.cs DesktopGraph.cs DesktopProfiles.cs DesktopViews.cs DesktopDetails.cs DesktopOperations.cs DesktopBulk.cs DesktopGuide.cs"
    $build = [Diagnostics.Process]::Start($compiler)
    try {
        $build.WaitForExit()
        if ($build.ExitCode) { throw 'Desktop compilation failed.' }
    } finally { $build.Dispose() }
} finally { Pop-Location }
