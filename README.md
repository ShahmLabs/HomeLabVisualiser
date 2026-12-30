# HomeLabVisualiser

Windows dashboard and MCP server for inspecting homelab services, storage, network connections and update status.

## Choose a starting point

- **Install** from a [packaged release](https://github.com/ShahmLabs/HomeLabVisualiser/releases). Read [backup and recovery](dashboard/docs/README.md#backup-and-recovery) before changing an existing installation.
- **Develop** in [dashboard](dashboard). Start with [server.py](dashboard/backend/core/server.py) for the HTTP service, [Dashboard.cs](dashboard/desktop/Dashboard.cs) for the desktop UI or [homelab_mcp.py](dashboard/mcp/homelab_mcp.py) for MCP tools.
- **Package** from the staged directory. The build restores pinned dependencies and checks the broker and watcher hashes.

The [operator guide](dashboard/docs/README.md) includes setup, command examples, trust boundaries and verification steps. [Deployment notes](dashboard/docs/RELEASE.md) travel with the application. Keep local inventories and connection material out of Git.


The [desktop client](dashboard/desktop), [web UI](dashboard/web), [backend](dashboard/backend), [MCP server](dashboard/mcp) and [Windows collectors](dashboard/windows) share one release. Edit these sources directly. [Operations](dashboard/operations) contains installation, recovery and review scripts.

## Home Link recovery

The independent [display check](native/setup/Watch-HomeLink.ps1) verifies the HLV session, the authenticated local display status and the private gateway on port 9446. If the session is absent it can request the registered MonitorSession task up to three times in 30 minutes. A disabled or already starting task stays untouched.

Build [HomeLinkCheck.cs](native/setup/HomeLinkCheck.cs) as a .NET Framework x64 Windows application named HLV.HomeLinkCheck.exe. Place it beside Watch-HomeLink.ps1 and a local display-host.txt containing only the private DNS name. Keep this directory in the signed-in user’s local HomeLab configuration. Run the executable with `--check` to validate the routes without requesting recovery. The existing limited CheckMonitorRemote task runs this executable every two minutes and keeps its name for Kuma history. The display key stays in the protected MonitorRemote installation directory.

## Build and test

Run these commands in PowerShell 7 from the repository root. [Stage.ps1](dashboard/Stage.ps1) copies the current sources to a new temporary directory with the filenames expected by the installer. Stage again after editing. The original sources stay in place.

~~~powershell
$runtime = .\dashboard\Stage.ps1
Set-Location $runtime
.\Test-Acceptance.ps1
.\Build-Release.ps1
~~~

The ZIP is written to the staged directory. The operator guide assumes this layout.

## Faster SQLite recovery checks

The [Rust extension](native/wal) computes the running SQLite WAL checksum. Python still checks frame order, salts, page bounds and commit markers. Without the extension the same checks run in Python.

To build in an activated Python 3.11+ virtual environment with Rust installed, run these commands from the checkout root.

~~~powershell
python -m pip install maturin
python -m maturin develop --release --locked -m native/wal/Cargo.toml
$runtime = .\dashboard\Stage.ps1
Set-Location $runtime
python -m unittest test_wal
~~~

The tests use synthetic database pages. No deployed database is opened.

## Network configuration

Copy [hlv.example.ini](hlv.example.ini) to hlv.local.ini before staging. The network collector reads this file beside network.py. HLV_CALLBACK_IP and HLV_DOCKER_ROOT override its values. Local settings are excluded from the release ZIP. Set these variables on the installed host or place its own configuration beside network.py.
