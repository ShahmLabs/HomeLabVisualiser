[CmdletBinding(DefaultParameterSetName='Backup')]
param(
    [Parameter(Mandatory)][string]$Path,
    [Parameter(ParameterSetName='Backup')][switch]$Portable,
    [Parameter(ParameterSetName='Backup')][long]$MaxBytes = 129MB,
    [Parameter(ParameterSetName='Check',Mandatory)][switch]$VerifyOnly,
    [Parameter(ParameterSetName='Check')][switch]$AsJson,
    [Parameter(ParameterSetName='Restore',Mandatory)][string]$RestoreDirectory
)
$ErrorActionPreference = 'Stop'
$python = (Get-Command python.exe).Source
$scope = [Security.Cryptography.DataProtectionScope]::CurrentUser
$archive = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Path)
if ($RestoreDirectory -or $VerifyOnly) {
    $file = Get-Item -LiteralPath $archive
    if ($file.Length -gt 129MB -or ($file.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Unexpected archive type or size.'
    }
    $encrypted = [IO.File]::ReadAllBytes($archive)
    $data = [Security.Cryptography.ProtectedData]::Unprotect($encrypted,$null,$scope)
    if ($data.Length -gt 128MB) { throw 'Database exceeds 128 MiB backup budget.' }
}
if ($RestoreDirectory) {
    $root = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($RestoreDirectory)
    if (Test-Path -LiteralPath $root) { throw 'Choose a new isolated restore directory.' }
    New-Item -ItemType Directory -Path $root | Out-Null
    $acl = Get-Acl -LiteralPath $root
    $acl.SetAccessRuleProtection($true,$false)
    $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
        [Security.Principal.WindowsIdentity]::GetCurrent().User,'FullControl','ContainerInherit,ObjectInherit','None','Allow'))
    Set-Acl -LiteralPath $root -AclObject $acl
    $db = Join-Path $root 'inventory.sqlite'
    $stream = [IO.File]::Open($db,'CreateNew','Write')
    try { $stream.Write($data) } finally { $stream.Dispose() }
} elseif (!$VerifyOnly) {
    $root = if ($Portable) { Join-Path $PSScriptRoot 'portable' } else { Join-Path $env:LOCALAPPDATA 'HomelabVisualizer' }
    if ((Split-Path -Leaf $PSScriptRoot) -match '^release-[A-F0-9]{16}$' -and
        (Test-Path -LiteralPath (Join-Path (Split-Path $PSScriptRoot) 'installation.json'))) {
        $root = Split-Path $PSScriptRoot
    }
    $db = Join-Path $root 'inventory.sqlite'
}
$script = @'
import base64, json, sqlite3, sys
from pathlib import Path
copy = sqlite3.connect(':memory:')
copy.execute('PRAGMA trusted_schema=OFF')
if sys.argv[1] == 'Check':
    raw = base64.b64decode(sys.stdin.buffer.readline().strip(),validate=True)
    if not raw.startswith(b'SQLite format 3\0') or raw[18:20] not in (b'\1\1',b'\2\2'):
        sys.exit('Unsupported archive')
    # sqlite3_deserialize requires rollback mode on the isolated, self-contained image.
    copy.deserialize(raw[:18]+b'\1\1'+raw[20:])
    del raw
    copy.execute('PRAGMA query_only=ON')
else:
    db = sqlite3.connect(Path(sys.argv[2]).as_uri()+'?mode=ro',uri=True,timeout=5)
    db.execute('PRAGMA trusted_schema=OFF')
    if db.execute('PRAGMA page_count').fetchone()[0]*db.execute('PRAGMA page_size').fetchone()[0] > 128*1024**2:
        sys.exit('Database exceeds 128 MiB backup budget')
    db.backup(copy)
    db.close()
if copy.execute('PRAGMA integrity_check(1)').fetchone() != ('ok',):
    sys.exit('Database integrity check failed')
tables = {r[0] for r in copy.execute("SELECT name FROM sqlite_master WHERE type='table'")}
if not {'snapshot','incidents','settings','changes'} <= tables:
    sys.exit('Missing inventory tables')
if sys.argv[1] == 'Check':
    sys.path.insert(0,sys.argv[2])
    from settings import recovery_marks
    revision = copy.execute('SELECT coalesce(max(revision),0) FROM settings').fetchone()[0]
    counts = {name:copy.execute('SELECT count(*) FROM '+name).fetchone()[0]
              for name in ('snapshot','incidents','views','control_changes','profiles') if name in tables}
    from verification import rehearse
    marks = recovery_marks(copy)
    print(json.dumps(dict(revision=int(revision),counts=counts,marks=marks,startup=rehearse(copy))))
elif sys.argv[1] == 'Backup':
    print(base64.b64encode(copy.serialize()).decode('ascii'))
'@
if ($VerifyOnly) {
    $result = [Convert]::ToBase64String($data) | & $python -I -B -S -c $script Check $PSScriptRoot
    if ($LASTEXITCODE) { throw 'Archive verification failed.' }
    $summary = $result | ConvertFrom-Json -AsHashtable
    $summary.sha256 = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($encrypted))
    if ($AsJson) { return $summary | ConvertTo-Json -Compress }
    return [pscustomobject]$summary
}
$encoded = & $python -I -c $script $PSCmdlet.ParameterSetName $db
if ($LASTEXITCODE) { throw 'Snapshot verification failed.' }
if ($RestoreDirectory) { Get-Item -LiteralPath $db; return }
$encrypted = [Security.Cryptography.ProtectedData]::Protect([Convert]::FromBase64String($encoded),$null,$scope)
if ($encrypted.LongLength -gt $MaxBytes) { throw 'Encrypted backup exceeds remaining storage.' }
$stream = [IO.File]::Open($archive,'CreateNew','Write')
try { $stream.Write($encrypted) } finally { $stream.Dispose() }
Get-Item -LiteralPath $archive
