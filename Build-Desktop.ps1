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
    Restore-ChartLibrary oxyplot.core OxyPlot.dll DA767E3D8C10674E6FFA72670952D1274544B453B68E774B29F03B5160A4A034
    Restore-ChartLibrary oxyplot.windowsforms OxyPlot.WindowsForms.dll 0758B8A4C129730E4585E717D4183D48B1167A78E4955CE704D9E6CC204148B2
    & "$framework\csc.exe" /nologo /target:winexe /win32icon:Homelab.ico /platform:x64 /optimize+ /codepage:65001 /out:HomelabVisualizer.exe /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:System.Web.Extensions.dll /reference:System.Net.Http.dll /reference:System.Security.dll /reference:OxyPlot.dll /reference:OxyPlot.WindowsForms.dll Dashboard.cs DesktopCharts.cs DesktopSettings.cs DesktopBrief.cs DesktopMap.cs DesktopGraph.cs DesktopProfiles.cs DesktopViews.cs DesktopDetails.cs DesktopOperations.cs DesktopBulk.cs
    if ($LASTEXITCODE) { throw 'Desktop compilation failed.' }
} finally { Pop-Location }
