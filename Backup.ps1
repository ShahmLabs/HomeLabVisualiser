[CmdletBinding(DefaultParameterSetName='Backup')]
param(
    [Parameter(Mandatory)][string]$Path,
    [Parameter(ParameterSetName='Backup')][switch]$Portable,
    [Parameter(ParameterSetName='Restore',Mandatory)][string]$RestoreDirectory
)
$ErrorActionPreference = 'Stop'
$python = (Get-Command python.exe).Source
$scope = [Security.Cryptography.DataProtectionScope]::CurrentUser
$archive = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Path)
if ($RestoreDirectory) {
    $root = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($RestoreDirectory)
    if (Test-Path -LiteralPath $root) { throw 'Choose a new isolated restore directory.' }
    $data = [Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes($archive),$null,$scope)
    New-Item -ItemType Directory -Path $root | Out-Null
    $acl = Get-Acl -LiteralPath $root
    $acl.SetAccessRuleProtection($true,$false)
    $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
        [Security.Principal.WindowsIdentity]::GetCurrent().User,'FullControl','ContainerInherit,ObjectInherit','None','Allow'))
    Set-Acl -LiteralPath $root -AclObject $acl
    $db = Join-Path $root 'inventory.sqlite'
    $stream = [IO.File]::Open($db,'CreateNew','Write')
    try { $stream.Write($data) } finally { $stream.Dispose() }
} else {
    $root = if ($Portable) { Join-Path $PSScriptRoot 'portable' } else { Join-Path $env:LOCALAPPDATA 'HomelabVisualizer' }
    $db = Join-Path $root 'inventory.sqlite'
}
$encoded = @'
import base64, sqlite3, sys
from pathlib import Path
db = sqlite3.connect(Path(sys.argv[1]).as_uri()+'?mode=ro',uri=True,timeout=5)
db.execute('PRAGMA trusted_schema=OFF')
if db.execute('PRAGMA page_count').fetchone()[0]*db.execute('PRAGMA page_size').fetchone()[0] > 128*1024**2:
    sys.exit('Database exceeds 128 MiB backup budget')
copy = sqlite3.connect(':memory:')
db.backup(copy)
db.close()
if copy.execute('PRAGMA integrity_check(1)').fetchone() != ('ok',):
    sys.exit('Database integrity check failed')
for table in ('snapshot','incidents','settings','changes'):
    copy.execute('SELECT 1 FROM '+table+' LIMIT 1')
if sys.argv[2] == 'Backup':
    print(base64.b64encode(copy.serialize()).decode('ascii'))
'@ | & $python -I - $db $PSCmdlet.ParameterSetName
if ($LASTEXITCODE) { throw 'Snapshot verification failed.' }
if ($RestoreDirectory) { Get-Item -LiteralPath $db; return }
$encrypted = [Security.Cryptography.ProtectedData]::Protect([Convert]::FromBase64String($encoded),$null,$scope)
$stream = [IO.File]::Open($archive,'CreateNew','Write')
try { $stream.Write($encrypted) } finally { $stream.Dispose() }
Get-Item -LiteralPath $archive
