# Homelab Visualizer 0.3

Read-only Windows companion to AWAC. AWAC retains all model, workload and interlock control.

## Run

Use Windows 11 with Python 3.13 on PATH, PowerShell 7 and Docker Desktop in their standard Program Files directories. From the extracted folder run:

    python.exe server.py

Or run .\Install.ps1 in PowerShell for a per-user Start menu shortcut. Stop the console with Ctrl+C before updating with the same installer or running .\Uninstall.ps1. Closing the browser alone leaves collection running. Reopen by restarting the console. Installation does not register a background service or modify AWAC. Keep the previous ZIP for manual application rollback.

Search by name, address, image, mount or environment key. Select a node to navigate incoming and outgoing links. The diagram previews six neighbors per side, with paged links below. Select an environment key to filter consumers. Trace dependents follows recorded incoming links, including Compose definitions and resource associations. It cannot establish actual outage impact, traffic, failover or readiness. A running task or container does not establish application health.

## Monitoring

Host shows Windows CPU and physical memory from CIM. Kuma lists existing monitors and links them to parent groups. A fixed Docker exec command runs a read-only Node SQLite query inside local-uptime-kuma against /app/data/kuma.db. It needs the local Node SQLite module and the matching monitor and heartbeat schema. It reads monitor names, IDs, groups, types, intervals, active flags, latest status, sample time and ping. No new health checks are issued. The collector leaves URLs, messages and credentials out of the query. A heartbeat older than two intervals or more than 60 seconds in the future is marked stale. Only a current UP sample resolves a DOWN incident. Group membership does not imply dependency or target ownership.

The Stats collector samples Docker CPU, memory, network and block I/O independently of container discovery. CPU can exceed 100% across cores. Memory percentage is relative to the container limit. Network and block counters are cumulative. CPU and memory samples are kept for 24 hours. Charts show the last hour, scaled separately to each peak. Gaps are left blank. Restart counts and start times come from Docker inspect.

The incident list groups repeated unhealthy checks, disk free space below 10%, and collector failures. A healthy check, sufficient space or successful collection closes the corresponding incident. Missing checks and failed scans leave the last symptom unresolved. Disappearance after successful discovery closes an incident without claiming recovery. Only the latest five closed records are shown alongside open incidents. JSON includes up to 200 closed records plus open incidents. No automatic remediation or external notifications run.

## Data and trust boundary

A foreground process queries the desktop-linux Docker CLI, Windows services, tasks and logical disks and the installed AWAC win_pipe client through AWAC-Telemetry. Probes run sequentially with 20-second subprocess deadlines and 60 seconds between rounds. No remote scans or model requests. Missing sources show errors and retain last known data. The browser polls every 15 seconds. Stale observations remain searchable. Check timestamps before relying on them.

GET /api/topology on the ephemeral IPv4 loopback port requires the launch bearer token. Returns sources keyed by collector with Unix observation time, nodes keyed by identity, directed edges from a to b, optional error class, and up to 200 recent lifecycle or state changes across sources. No write routes. The token moves from the launch URL fragment to session storage. Use a trusted local browser and account. There is no protection against a compromised local account. Docker access uses the current user's privileges.

The SQLite WAL database in %LOCALAPPDATA%\HomelabVisualizer stores one successful snapshot per source and the bounded change log. Uninstall retains it. With the app stopped, back up the directory before upgrades. Restore the entire saved directory with the corresponding app version. Exports and the database include internal names, paths, addresses and environment key names. Keep them private. The app does not request environment values in CLI output or collect credential contents.

## Verification and limits

Run python.exe -m unittest for the disconnected collector and container replacement fixture. Live Windows checks on 2026-12-13 observed 36 containers and 871 unique components, including AWAC controller telemetry. Chromium smoke checks covered unauthorized API rejection, search, environment key filtering, graph navigation, dependency tracing and narrow viewport overflow. Two live rounds matched 36 resource samples per round by container ID. The live Kuma count matched the existing dashboard at 81 up with 30 additional groups. Two live host samples rendered alongside the Docker trends. Offline fixtures cover repeated failures, gaps, recovery, removal and sample expiry.

This preview lacks comprehensive WSL, network and application discovery, cross-source incident correlation, configurable alert routing, AI enrichment, a settings broker, production changes and verified rollback. Installer lifecycle, long-running performance, crash recovery and reboot acceptance remain unverified. See progress.json.
