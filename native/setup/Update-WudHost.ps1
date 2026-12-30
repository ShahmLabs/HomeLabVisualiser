#Requires -Version 7.5
[CmdletBinding()]
param([switch]$Apply)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$homeLab = 'C:\Program Files\HomeLab'
$root = 'D:\Docker\Maintenance\WUD-Custom-Updates'
$folder = Join-Path $root 'V19-Automatic'
$approval = Join-Path $homeLab 'WUD-dashboard.sha256'
$manifest = Join-Path $folder 'PackageHashes.json'
$before = '0400B66E611F6E8E1FA0421742D47534C7B5989418074B76F1456DB370BB1449'
$after = '9AC28A607147C18137E02622334981C76CE5D1F0C4580A6C3337E7A57CBD830A'
# Controller 48100e9 changes diagnostics. Assistant ec7271f changes request handling.
$launcher = '28EA4040902B17314D1BE5EFE06F1B7FACBC202114B004FFA72FA4F28AD01117'
$requests = 'CF8F62C71F6E8E4FFCD19FD459F2AA966EB78AB6B4F1340187A0290F35EDC80B'
$encoding = [Text.Encoding]::Latin1
function Get-Digest([byte[]]$Bytes) {
    [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($Bytes))
}
function Assert-File($Path, $Expected) {
    if (([IO.File]::GetAttributes($Path) -band [IO.FileAttributes]::ReparsePoint) -or
        (Get-FileHash -LiteralPath $Path).Hash -cne $Expected) { throw "Unexpected file $Path" }
}
function Set-VerifiedFile($Path, [byte[]]$Bytes) {
    $temp = "$Path.$([guid]::NewGuid()).new"
    $stream = [IO.File]::Open($temp,'CreateNew','Write','None')
    try {
        try { $stream.Write($Bytes); $stream.Flush($true) } finally { $stream.Dispose() }
        [IO.File]::Replace($temp,$Path,[NullString]::Value)
    } finally { if ([IO.File]::Exists($temp)) { [IO.File]::Delete($temp) } }
}
$locks = @()
try {
    foreach ($dir in $homeLab,'D:\Docker','D:\Docker\Maintenance',$root,$folder) {
        if ([IO.File]::GetAttributes($dir) -band [IO.FileAttributes]::ReparsePoint) { throw "Unexpected link at $dir" }
    }
    if ($Apply) {
        foreach ($name in 'v19-install.lock','v19-automatic-runner.lock','coordinator.lock','managed-update.lock') {
            $locks += [IO.File]::Open((Join-Path $root $name),'Open','ReadWrite','None')
        }
    }
    $base = Join-Path $homeLab 'AWAC'
    $code = Join-Path $base 'Controller\state\native-residency\code-direct-27b-v1'
    Assert-File "$base\Controller\Start-AWACController.ps1" $launcher
    Assert-File "$code\residency_requests.py" $requests
    Assert-File "$code\residency_diagnostics.py" 'AB420776B30F8A7A4A9FC03273E144DE46216D1D17F64348C1DE5AB041F5BD26'
    Assert-File "$code\residency_runtime.py" '21834281EB44F0EEC1871C481037D1452FF996B52753041A3CCAF2869BC1EBDF'
    Assert-File "$base\Controller\state\production_host_memory.py" '7FAC6DA60BA35E4930183AE2F8535BE59C30AD48E9F51114F3680522C7B2F6C7'
    Assert-File "$base\Mobile\bridge.py" 'C19B4DD1C04EC95A4AF078E9C2F45B4583055F480F347954022A0772076D55E7'
    Assert-File "$base\Mobile\awac-mobile-host.exe" '860F29048F5C41C32F9A512F1896F0A6BE1B85E582FA989BA24BB53E1F21D98E'
    $bytes = [IO.File]::ReadAllBytes($manifest)
    $current = Get-Digest $bytes
    if ($current -cnotin $before,$after) { throw 'Unexpected WUD release.' }
    Assert-File $manifest $current
    Assert-File $approval (Get-Digest $encoding.GetBytes($current))
    $text = $encoding.GetString($bytes)
    $pins = $text | ConvertFrom-Json -AsHashtable
    foreach ($name in $pins.Keys) { Assert-File (Join-Path $folder $name) $pins[$name] }
    $protected = Get-Content -LiteralPath (Join-Path $folder 'ProtectedPins.json') -Raw | ConvertFrom-Json -AsHashtable
    foreach ($name in $protected.Keys) { Assert-File (Join-Path $root $name) $protected[$name] }
    if ($current -ceq $after) { return }

    $prior = @{}
    $changes = [ordered]@{}
    foreach ($name in 'Invoke-WUDV19Automatic.ps1','Assert-WUDV16Readiness.ps1') {
        $file = Join-Path $folder $name
        $prior[$file] = [IO.File]::ReadAllBytes($file)
        $script = $encoding.GetString($prior[$file])
        $script = $script.Replace('ECDC61B0584DDE55E71745B7DD737A066B60976CDD1E8911E6068BA12F938840',$launcher)
        $script = $script.Replace('EAC9E4849CB52B3FB37A3837C7FC050FA82945CA11C65BBE9681BBE3EEF819DB',$requests)
        $changes[$file] = $encoding.GetBytes($script)
        $text = $text.Replace($pins[$name], (Get-Digest $changes[$file]))
    }
    $prior[$manifest] = $bytes
    $changes[$manifest] = $encoding.GetBytes($text)
    if ((Get-Digest $changes[$manifest]) -cne $after) { throw 'WUD release projection failed.' }
    $prior[$approval] = $encoding.GetBytes($before)
    $changes[$approval] = $encoding.GetBytes($after)
    if (!$Apply) { return }
    $backup = Join-Path $homeLab 'Maintenance\WUD-before-host-pressure'
    [void][IO.Directory]::CreateDirectory($backup)
    foreach ($dir in (Split-Path $backup),$backup) {
        if ([IO.File]::GetAttributes($dir) -band [IO.FileAttributes]::ReparsePoint) { throw "Unexpected link at $dir" }
    }
    foreach ($file in $changes.Keys) {
        $saved = Join-Path $backup ([IO.Path]::GetFileName($file))
        if (![IO.File]::Exists($saved)) { [IO.File]::Copy($file,$saved,$false) }
        Assert-File $saved (Get-Digest $prior[$file])
    }
    $applied = @()
    try {
        foreach ($file in $changes.Keys) {
            Assert-File $file (Get-Digest $prior[$file])
            Set-VerifiedFile $file $changes[$file]
            $applied += $file
            Assert-File $file (Get-Digest $changes[$file])
        }
    } catch {
        foreach ($file in $applied) {
            Set-VerifiedFile $file $prior[$file]
            Assert-File $file (Get-Digest $prior[$file])
        }
        throw
    }
} finally { foreach ($lock in $locks) { $lock.Dispose() } }
