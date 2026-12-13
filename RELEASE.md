# Homelab Visualizer 0.8

December 13, 2026 · Windows per-user preview

## Release decision

Run alongside AWAC. Its MCP and deployed controller coordinate model handoffs, ingress, training, admission gates, worker interlocks, update evidence and acceptance operations. Replacing that authority would require independent parity and safe handoff testing. This release uses the deployed read-only telemetry and status interfaces and existing Ollama gateway. It never takes over interlocks, calls MCP mutators, changes keep-alive or requests model loads or unloads.

The backend combines periodic snapshots with Docker event refresh, a bounded SQLite history and bearer-authenticated loopback API. The browser renders observed and configured relationships, simulations and masked comparisons. Production workload writes remain unavailable. The per-user collector has the current account's Docker permissions. There is no elevated broker or remote listener.

## Changes from 0.7

- Component briefs with evidence IDs, opt-in AWAC reviews, placement validation and monitoring proposals.
- Script fingerprints and static operation categories, physical drive mapping, backup placement, UDP bindings and Tailscale peers.
- Environment registry with scoped, client-side draft validation. No plaintext values in the registry.
- Operations dashboards, dependency matrix, keyboard search, saved filters, notes, local incident acknowledgment and optional desktop alerts.
- Docker event ingestion, sampled check history, bounded capacity estimation, background startup, CLI, protected backups, diagnostics and release checks.

## Test report

| Check | Evidence and limits |
|---|---|
| Offline | 21 Python tests and 5 Node tests passed. Includes stale and missing data, malformed AI responses, contention, cache refresh, changed placement, injected content, approvals, replay, restoration, key masking, cycles, incidents and forecasts. |
| Live inventory | 13 current collectors, 36 Docker IDs compared to Docker Desktop, 81 Kuma monitors, 18 proxy routes, two WSL registrations, two Tailscale peers, four reported drives, three candidate backup directories. Counts vary with workload. |
| Local inference | Both gateway paths returned cited rankings using the installed resident qwen3.5:4b-q4_K_M. A lighter monitoring request produced a 120-second proposal from a 60-second baseline. The preview left revision zero unchanged. No placement change was observed. |
| Browser | Headless Chromium on desktop and at 390 pixels. Verified saved view reload, matrix filtering, stack navigation, scoped draft masking and reference display, backup warning, workload coordination and AI preview. A draft marker was absent from rendered output and request bodies. |
| Deployment | Per-user background startup, current-user ACL, authenticated CLI, HTTP 401 without launch authorization, duplicate launch, update lock and portable approval and restore. An isolated upgrade from the 0.7 ZIP switched back to the previous release and uninstalled. Encrypted snapshots of portable and running data passed isolated SQLite integrity checks. |
| Performance | One installed dashboard loaded in 120 ms with an existing snapshot. Full scans observed around four to six seconds. In 75 one-second samples, the Python backend alone used 0.007% mean machine CPU, 0% median, 0.065% P95 and 0.195% peak. Working set median 48.35 MiB, P95 and peak 48.98 MiB. These figures exclude child processes, the browser, Docker and inference. |
| Unverified | No new production settings revision, reboot, natural sign-in, workload disruption, packet capture, restore of production workloads, long-duration trend accuracy, aggregate CPU baseline, idle GPU wakeup measurement or external reachability test. The Docker event client connected without a qualifying natural event during inspection. Desktop notification delivery has not been live-tested. |

## Operating limits

The WUD API required authentication. Existing Kuma checks are visible, pending update counts are unknown. Directory presence and heartbeat labels do not prove a restore. The observed PhotoPrism root and a candidate source mount shared a reported disk. Review independent copies. Windows scripts and Compose files are analyzed within bounded allowlists. There were 42 skipped Compose references in one live scan. No conclusion about missing keys is justified by partial coverage.

The assistant ranks scoped evidence and proposes a polling delay. It cannot read arbitrary files, invoke shell tools, chat over raw logs or apply changes. Forecasts require sufficient history. No forecast or health sample ratio is a guarantee of future availability. See progress.json for outstanding work and README.md for installation, API, recovery and rollback instructions.
