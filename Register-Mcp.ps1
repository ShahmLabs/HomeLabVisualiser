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
$release = Join-Path $root $state.active
$entry = Join-Path $release 'homelab_mcp.py'
$codex = (Get-Command codex.exe).Source
$transport = $null
$existing = & $codex mcp get homelab --json 2>&1
if ($LASTEXITCODE -eq 0) {
    $transport = ($existing | ConvertFrom-Json).transport
    $owned = foreach ($id in $state.releases.Keys) {
        if ($id -match '^release-[A-F0-9]{16}$' -and $state.releases[$id].Contains('homelab_mcp.py')) {
            Join-Path $root $id 'homelab_mcp.py'
        }
    }
    if ($transport.command -ne $python -or $transport.args.Count -ne 3 -or
        $transport.args[0] -cne '-I' -or $transport.args[1] -cne '-B' -or $transport.args[2] -notin $owned) {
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
if ($transport -and $transport.args[2] -eq $entry) { 'Already registered.'; return }
& $codex mcp add homelab -- $python -I -B $entry
if ($LASTEXITCODE) { throw 'Codex MCP registration failed.' }
