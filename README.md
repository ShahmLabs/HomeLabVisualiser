# Homelab Visualizer 0.6

Read-only Windows companion to AWAC. AWAC retains all model, workload and interlock control.

## Run

Use Windows 11 with Python 3.13 on PATH, PowerShell 7 and Docker Desktop in their standard Program Files directories. From the extracted folder run:

    python.exe server.py

For per-user installation run .\Install.ps1 -WhatIf and then .\Install.ps1 in PowerShell 7. Open Homelab Visualizer from Start. The installer checks application files against SHA256SUMS when present and records hashes, runtime, shortcut and installation scope in installation.json. The bundled hashes detect accidental changes. They do not authenticate the publisher. This release runs in the foreground and registers no service or firewall rule. Closing the browser leaves collection running. Stop the console with Ctrl+C before switching releases.

Run .\Update.ps1 from the new extracted package. Run .\Update.ps1 -Rollback to switch the shortcut back to the prior verified release. This changes code only. Back up the stopped database separately before upgrading. For versions before 0.5, run the old uninstaller first to remove the untracked app and shortcut. Run .\Uninstall.ps1 to remove unmodified owned files and keep the inventory. All three commands support -WhatIf. Add -Portable consistently to keep installation, data and the shortcut in the package's portable subfolder. Update portable installations by extracting the new package into the same folder.

Run .\Export-Diagnostics.ps1 -OutputPath .\report.json with a new output filename for runtime versions, database size, SQLite quick check, last successful collector times, aggregate counts and settings revision. Use -Portable for portable installations. This report omits names of components, inventory paths and logs.

Search by name, address, image, mount or environment key. Select a node to navigate incoming and outgoing links. The diagram previews six neighbors per side, with paged links below. Select an environment key to filter consumers. Trace dependents follows recorded incoming links, including Compose definitions and resource associations. It cannot establish actual outage impact, traffic, failover or readiness. A running task or container does not establish application health.

## Monitoring

Host shows Windows CPU and physical memory from CIM. Kuma lists existing monitors and links them to parent groups. A fixed Docker exec command runs a read-only Node SQLite query inside local-uptime-kuma against /app/data/kuma.db. It needs the local Node SQLite module and the matching monitor and heartbeat schema. It reads monitor names, IDs, groups, types, intervals, active flags, latest status, sample time and ping. No new health checks are issued. The collector leaves URLs, messages and credentials out of the query. A heartbeat older than two intervals or more than 60 seconds in the future is marked stale. Only a current UP sample resolves a DOWN incident. Group membership does not imply dependency or target ownership.

The Stats collector samples Docker CPU, memory, network and block I/O independently of container discovery. CPU can exceed 100% across cores. Memory percentage is relative to the container limit. Network and block counters are cumulative. CPU and memory samples are kept for 24 hours. Charts show the last hour, scaled separately to each peak. Gaps are left blank. Restart counts and start times come from Docker inspect.

The incident list groups repeated unhealthy checks, disk free space below the configured threshold (default 10%), and collector failures. A healthy check, sufficient space or successful collection closes the corresponding incident. Missing checks and failed scans leave the last symptom unresolved. Disappearance after successful discovery closes an incident without claiming recovery. Only the latest five closed records are shown alongside open incidents. JSON includes up to 200 closed records plus open incidents. No automatic remediation or external notifications run.

## Data and trust boundary

A foreground process queries the desktop-linux Docker CLI, Windows services, tasks and logical disks and the installed AWAC win_pipe client through AWAC-Telemetry. Probes run sequentially with 20-second subprocess deadlines and 60 seconds between rounds. No remote scans or model requests. Missing sources show errors and retain last known data. The browser polls every 15 seconds. Stale observations remain searchable. Check timestamps before relying on them.

GET /api/topology on the ephemeral IPv4 loopback port requires the launch bearer token. Returns sources keyed by collector with Unix observation time, nodes keyed by identity, directed edges from a to b, optional error class, and up to 200 recent lifecycle or state changes across sources. Only the two visualizer settings below have write support. The token moves from the launch URL fragment to session storage. Use a trusted local browser and account. There is no protection against a compromised local account. Docker access uses the current user's privileges.

The SQLite WAL database in %LOCALAPPDATA%\HomelabVisualizer stores one successful snapshot per source and the bounded change log. Uninstall retains it. With the app stopped, back up the directory before upgrades. Restore the entire saved directory with the corresponding app version. Exports and the database include internal names, paths, addresses and environment key names. Keep them private. The app does not request environment values in CLI output or collect credential contents.

## Network and proxy evidence

Open Proxy routes to trace a configured root location through its CoreDNS template, matching Docker port publications, certificate and upstream. The parser reads the single-label wildcard A templates in D:/Docker/private-dns/Corefile and generated numeric proxy_host files under D:/Docker/Volumes/nginx-proxy-manager/data/nginx. It does not evaluate arbitrary regular expressions or includes. Unsupported proxy files count against coverage. Public leaves are read only from custom_ssl/npm-<number>/fullchain.pem under that data directory. The date check warns within 30 days. It does not establish trust, hostname validity, the served certificate or live reachability. No outbound probes are used.

Mappings require matching Docker mounts and a unique alias or DNS name on a shared network. Host targets, unavailable sources and ambiguous matches remain unresolved. Select the collector count to see timestamps, errors and Windows TCP state totals. Filter by listener, interface or route to see binding scopes, process links, local addresses, active routes and counters. Interface throughput is a mean over successive observations when counters did not reset. Same-binding edges indicate matching addresses and ports only. Exports include private network metadata.

## Windows automation and WSL

Filter by task and select a task to see its principal, triggers, timing, last scheduler result, run policy, executable actions and recognized script paths. Configured actions are separate from observed executions. The Events probe reads at most 500 recent matching Task Scheduler operational records per scan. It retains 2,000 records and shows up to six matching runs per task with durations and event IDs. Missing starts or completions leave incomplete evidence. A scheduler completion does not verify application success. A nonzero action result needs review against the program's own exit conventions. The collector never executes a discovered script or exports task arguments. Exports include principal names and paths.

Process identities include host, PID and creation time. Parent links require a strictly older process. Service links use the sampled service PID and exclude newer replacement processes. Process churn is omitted from the change log. Snapshot sampling can miss short runs. WSL discovery reads current-user registrations and the running list without starting distributions or entering them. The two PowerShell probes require a local execution policy that permits the scripts.

## Local settings

Open Settings to edit seconds between scans (30–600) or the low disk threshold (1–30 percent). Preview the changed fields, target and expiry before approving. The approval stores a new SQLite revision and wakes the collector. Compare Saved with Last scan to verify adoption. A completed scan can include individual source failures, so check Windows freshness for disk warnings. Load previous values, preview and approve to restore the prior revision as a new change. Only the visualizer is affected.

GET /api/settings returns the schema, current saved revision and most recent receipt. POST /api/settings/preview with application/json and a body such as {"revision":0,"values":{"pollSeconds":90,"diskFreePercent":10}}. The server returns a signed plan valid for five minutes in the current process. POST that exact response to /api/settings/apply only after reviewing it. Both routes require the launch bearer token. Stale, invalid and replayed plans are rejected. SQLite serializes approval and records the old and new values together. The receipt verifies saved values. GET /api/topology exposes the revision and effective values used by the last scan. This local journal does not provide tamper resistance against the Windows account.

## Verification and limits

Run python.exe -m unittest for the disconnected collector and container replacement fixture. Live Windows checks on 2026-12-13 observed 36 containers and over 1,500 unique components in one snapshot, including AWAC controller telemetry. Chromium smoke checks covered unauthorized API rejection, search, environment key filtering, graph navigation, dependency tracing and narrow viewport overflow. Two live rounds matched 36 resource samples per round by container ID. The live Kuma count matched the existing dashboard at 81 up with 30 additional groups. Two live host samples rendered alongside the Docker trends. An isolated browser session applied and restored a polling change, with subsequent scans confirming both revisions. A live browser check opened the Kuma inventory task, verified its script link and expanded a correlated scheduler run. Two WSL registrations matched the local inventory. All 18 generated routes matched a wildcard template, 17 resolved to a unique Docker alias and one was a host target. Offline fixtures cover PID reuse, overlapping runs, replay, repeated failures, gaps, recovery, removal and sample expiry.

This preview lacks comprehensive WSL, network and application discovery, cross-source incident correlation, configurable alert routing, AI enrichment, a settings broker, production changes and verified rollback. Isolated portable checks verified dry run, repeat installation, switching releases, rollback, diagnostic export and inventory retention through uninstall. Default Start menu deployment, long-running performance, crash recovery and reboot acceptance remain unverified. See progress.json.
