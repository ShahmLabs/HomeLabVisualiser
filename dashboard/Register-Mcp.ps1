<#
.SYNOPSIS
Manage the local Codex HomeLab registration.
.DESCRIPTION
Validate the installed release and prepare its isolated Python runtime when registering.
.PARAMETER Remove
Remove the registration instead of installing it. Off by default.
.EXAMPLE
.\Register-Mcp.ps1 -WhatIf
.NOTES
Name: Register-Mcp.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Dependencies: Codex CLI, uv and installed application
Permissions: Current profile owner
Inputs: Installation manifest, MCP entry point and requirements
Outputs: Codex registration status
Logging: Standard output and PowerShell errors
ExitCodes: Success returns normally. Unhandled errors fail the invocation.
SideEffects: May install dependencies or change the user registration
Recovery: Use -Remove to unregister or rerun to register
#>
[CmdletBinding(SupportsShouldProcess)]
param([switch]$Remove)
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:LOCALAPPDATA 'HomelabVisualizer'
$runtime = Join-Path $root 'mcp-runtime'
$python = Join-Path $runtime 'Scripts\python.exe'
$state = Get-Content -Raw -LiteralPath (Join-Path $root 'installation.json') | ConvertFrom-Json -AsHashtable
if ($state.product -ne 'HomelabVisualizer' -or $state.active -notmatch '^release-[A-F0-9]{16}$') {
    throw 'Unexpected installation manifest.'
}
$releaseRoot = if ($state.active -in $state.programReleases) { 'C:\Program Files\HomeLab\HomeLabVisualiser\Application' } else { $root }
$release = Join-Path $releaseRoot $state.active
$entry = Join-Path $release 'homelab_mcp.py'
$codex = (Get-Command codex.exe).Source
# Resolve the active release on each stdio connection, including after rollback.
$launcher = @'
import hashlib,json,re,sys
from pathlib import Path
root = Path(sys.executable).parents[2]
manifest = root / 'installation.json'
if any(p.is_symlink() or p.is_junction() for p in (root, manifest)):
    sys.exit('Linked Homelab installation')
state = json.loads(manifest.read_text(encoding='utf-8-sig'))
active = state['active']
if state['product'] != 'HomelabVisualizer' or not re.fullmatch('release-[A-F0-9]{16}', active):
    sys.exit('Invalid Homelab release')
code = Path(r'C:\Program Files\HomeLab\HomeLabVisualiser\Application') if active in state.get('programReleases', []) else root
entry = code / active / 'homelab_mcp.py'
if entry.resolve(strict=True) != entry:
    sys.exit('Linked Homelab MCP entry')
files = state['releases'][active]
if files.get('mcp-requirements.txt','').upper() != sys.argv[1]:
    sys.exit('Run Register-Mcp.ps1 for this release')
data = entry.read_bytes()
if hashlib.sha256(data).hexdigest() != files[entry.name].lower():
    sys.exit('Homelab MCP integrity check failed')
sys.argv = [str(entry), '--desktop-confirm']
exec(compile(data, str(entry), 'exec'), {'__name__':'__main__','__file__':str(entry)})
'@
$launcher = $launcher.Replace("`r","")
$requirements = $state.releases[$state.active]['mcp-requirements.txt']
$transport = $null
$existing = & $codex mcp get homelab --json 2>&1
if ($LASTEXITCODE -eq 0) {
    $transport = ($existing | ConvertFrom-Json).transport
    $owned = foreach ($id in $state.releases.Keys) {
        if ($id -match '^release-[A-F0-9]{16}$' -and $state.releases[$id].Contains('homelab_mcp.py')) {
            Join-Path $root $id 'homelab_mcp.py'
        }
    }
    $legacy = $transport.args.Count -eq 3 -and $transport.args[2] -in $owned
    $dynamic = $transport.args.Count -eq 5 -and $transport.args[2] -ceq '-c' -and
        ($transport.args[3] -ceq $launcher -or
         [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes([string]$transport.args[3]))) -cin
            '6478F93CC3ED9EDC4B6238E46006B379AFC68C8F95CBF30D4492E800787B2CB8',
            '4FAFC046A62639B60EB4D9984FE1D486F3DBB65FA6FB2E16633F2B0E8DE2D543') -and $transport.args[4] -cmatch '^[A-F0-9]{64}$'
    if ($transport.command -ne $python -or $transport.args[0] -cne '-I' -or
        $transport.args[1] -cne '-B' -or !($legacy -or $dynamic)) {
        throw 'An unrelated homelab MCP registration already exists. It was left unchanged.'
    }
} elseif ("$existing" -notmatch "No MCP server named 'homelab'") {
    throw 'Unable to inspect the Codex MCP registration.'
} elseif ($Remove) { return }

if ($Remove) {
    if ($PSCmdlet.ShouldProcess('homelab','Unregister the visualizer MCP server from Codex')) {
        & $codex mcp remove homelab
        if ($LASTEXITCODE) { throw 'Codex MCP removal failed.' }
    }
    return
}
foreach ($dir in $root,$release,$runtime) {
    if ((Test-Path -LiteralPath $dir) -and ((Get-Item -LiteralPath $dir).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Unexpected linked installation directory.'
    }
}
foreach ($name in 'homelab_mcp.py','mcp-requirements.txt') {
    $file = Get-Item -LiteralPath (Join-Path $release $name)
    if ($file.Attributes -band [IO.FileAttributes]::ReparsePoint -or
        (Get-FileHash -LiteralPath $file.FullName).Hash -ne $state.releases[$state.active][$name]) {
        throw "Verification failed for $name"
    }
}
if (!$PSCmdlet.ShouldProcess($entry,'Install the isolated MCP dependencies and register homelab in Codex')) { return }
if (!(Test-Path -LiteralPath $runtime)) {
    uv.exe venv --no-project --python $state.python $runtime
    if ($LASTEXITCODE) { throw 'Could not create the MCP runtime.' }
}
if (!(Test-Path -LiteralPath (Join-Path $runtime 'pyvenv.cfg'))) { throw 'Unexpected MCP runtime.' }
uv.exe pip install --python $python --only-binary :all: --requirement (Join-Path $release 'mcp-requirements.txt')
if ($LASTEXITCODE) { throw 'MCP dependency installation failed.' }
& $python -I -B -c 'import runpy,sys; runpy.run_path(sys.argv[1])' $entry
if ($LASTEXITCODE) { throw 'MCP server import failed.' }
if ($dynamic -and $transport.args[3] -ceq $launcher -and $transport.args[4] -eq $requirements) { 'Already registered.'; return }
& $codex mcp add homelab -- $python -I -B -c $launcher $requirements
if ($LASTEXITCODE) { throw 'Codex MCP registration failed.' }
