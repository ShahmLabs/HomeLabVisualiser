# HomeLabVisualiser

Windows dashboard and MCP server for inspecting homelab services, storage, network connections and update status.

## Choose a starting point

- **Install** from a [packaged release](https://github.com/ShahmLabs/HomeLabVisualiser/releases). Read [backup and recovery](dashboard/README.md#backup-and-recovery) before changing an existing installation.
- **Develop** in [dashboard](dashboard). Start with [server.py](dashboard/server.py) for the HTTP service, [Dashboard.cs](dashboard/Dashboard.cs) for the desktop UI or [homelab_mcp.py](dashboard/homelab_mcp.py) for MCP tools.
- **Package** from the dashboard directory. [Build-Release.ps1](dashboard/Build-Release.ps1) expects the pinned desktop dependencies and PyYAML archive beside the sources. Keep the broker and update watcher line endings intact because the installer verifies their hashes.

The [operator guide](dashboard/README.md) includes setup, command examples, trust boundaries and verification steps. [Deployment notes](dashboard/RELEASE.md) travel with the application. Keep local inventories and connection material out of Git.

## Faster SQLite recovery checks

The [Rust extension](native/wal) computes the running SQLite WAL checksum. Python still checks frame order, salts, page bounds and commit markers. Without the extension the same checks run in Python.

To build in an activated Python 3.11+ virtual environment with Rust installed, run these commands from the checkout root.

~~~powershell
python -m pip install maturin
python -m maturin develop --release --locked -m native/wal/Cargo.toml
cd dashboard
python -m unittest test_wal
~~~

The tests use synthetic database pages. No deployed database is opened.
