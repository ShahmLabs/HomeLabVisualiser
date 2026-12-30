# Build the optional host for the protected HomeLab Python 3.13 installation.
param([Parameter(Mandatory)][string]$Destination)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$llvm = 'C:\Program Files\LLVM\bin'
$python = 'C:\Program Files\Python313'
[void][IO.Directory]::CreateDirectory($Destination)
Push-Location -LiteralPath $Destination
try {
    & "$llvm\llvm-rc.exe" /fo Collector.res "$PSScriptRoot\Collector.rc"
    & "$llvm\clang-cl.exe" /nologo /O2 /W3 /MT /Brepro -fuse-ld=lld "/I$python\include" /FeHLV.Collector.exe "$PSScriptRoot\Collector.c" Collector.res /link /subsystem:windows "/libpath:$python\libs" /delayload:python313.dll delayimp.lib shell32.lib python313.lib
} finally {
    Pop-Location
}
