[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$charts = Join-Path $env:WINDIR 'Microsoft.NET\assembly\GAC_MSIL\System.Windows.Forms.DataVisualization\v4.0_4.0.0.0__31bf3856ad364e35\System.Windows.Forms.DataVisualization.dll'
if (!(Test-Path -LiteralPath $charts)) { throw 'The .NET Framework Windows Forms chart library is required.' }
Push-Location $PSScriptRoot
try {
    $components = @{
        'Microsoft.Web.WebView2.Core.dll'='lib/net462/Microsoft.Web.WebView2.Core.dll'
        'Microsoft.Web.WebView2.WinForms.dll'='lib/net462/Microsoft.Web.WebView2.WinForms.dll'
        'WebView2Loader.dll'='runtimes/win-x64/native/WebView2Loader.dll'
        'WebView2-LICENSE.txt'='LICENSE.txt'
    }
    if (Test-Path -LiteralPath SHA256SUMS) {
        $manifest = Get-Content -LiteralPath SHA256SUMS
        foreach ($file in $components.Keys) {
            if ("$((Get-FileHash -LiteralPath $file).Hash)  $file" -notin $manifest) { throw "Invalid component $file" }
        }
    } else {
        $version = '1.0.3537.50'
        $cache = Join-Path $PSScriptRoot 'portable'
        if (!(Test-Path -LiteralPath $cache)) { New-Item -ItemType Directory -Path $cache | Out-Null }
        $package = Join-Path $cache "Microsoft.Web.WebView2.$version.nupkg"
        if (!(Test-Path -LiteralPath $package)) {
            Invoke-WebRequest -Uri "https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/$version/microsoft.web.webview2.$version.nupkg" -OutFile $package
        }
        if ((Get-FileHash -LiteralPath $package).Hash -ne '5EA526BBD728ADDA0DA4D31219267E96460494A427E4894C4E09D9F320F4B9AA') {
            throw 'WebView2 SDK checksum mismatch.'
        }
        $archive = [IO.Compression.ZipFile]::OpenRead($package)
        try {
            foreach ($file in $components.Keys) {
                $dest = Join-Path $PSScriptRoot $file
                if (Test-Path -LiteralPath $dest) {
                    if ((Get-Item -LiteralPath $dest).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Linked component $file" }
                    $inputStream = $archive.GetEntry($components[$file]).Open()
                    try { $expected = (Get-FileHash -InputStream $inputStream).Hash } finally { $inputStream.Dispose() }
                    if ((Get-FileHash -LiteralPath $dest).Hash -ne $expected) { throw "Unexpected existing component $file" }
                } else {
                    [IO.Compression.ZipFileExtensions]::ExtractToFile($archive.GetEntry($components[$file]),$dest)
                }
            }
        } finally { $archive.Dispose() }
    }
    & "$framework\csc.exe" /nologo /target:winexe /win32icon:Homelab.ico /platform:x64 /optimize+ /codepage:65001 /out:HomelabVisualizer.exe /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:System.Web.Extensions.dll /reference:System.Net.Http.dll /reference:System.Security.dll /reference:Microsoft.Web.WebView2.Core.dll /reference:Microsoft.Web.WebView2.WinForms.dll "/reference:$charts" Dashboard.cs DesktopSettings.cs DesktopBrief.cs DesktopMap.cs LocalTools.cs
    if ($LASTEXITCODE) { throw 'Desktop compilation failed.' }
} finally { Pop-Location }
