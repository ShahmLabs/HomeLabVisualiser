# Homelab Visualizer 0.10

December 13, 2026 · Windows per-user preview

## Release decision

Run alongside AWAC. Its MCP and deployed controller coordinate model handoffs, ingress, training, admission gates, worker interlocks, update evidence and acceptance operations. Replacing that authority would require independent parity and safe handoff testing. This release uses the deployed read-only telemetry and status interfaces and existing Ollama gateway. It never takes over interlocks, calls MCP mutators, changes keep-alive or requests model loads or unloads.

The per-user collector has the current account's Docker permissions and binds to loopback. Optional machine preference writes use a separate time-limited administrator process. Each machine change also requires a matching local confirmation. There is no automatic elevation or remote listener.

## 0.10 changes and verification

- The WUD coordinator now contributes report timestamps, per-container results, policy names and correlated links. The live report had 33 entries, 21 digest changes and one source change. This is historical evidence. The authenticated update API remains unavailable.
- Docker inspection matched 37 non-secret preferences across 22 containers. Scoped draft downloads include only changed keys and the target comment. No Compose files or workloads were modified.
- Monitoring previews include a separately signed rollback tied to the forward fingerprint. The parent must remain the current revision.
- Chromium verified report filtering, Radarr navigation, draft export at desktop and mobile sizes and the paired approval flow on isolated SQLite. The downloaded draft contained exactly the intended TZ change. Automated coverage includes report redaction, ambiguous preference rejection and mismatched rollback parents.

## Previous 0.9 changes

- Host overview with disk navigation, searchable Docker services, resource sorting, scoped environment inspection and configured HTTPS shortcuts.
- Compose override precedence, additional approved declaration roots and key-to-consumer navigation.
- Reviewed Windows environment changes, media app display preferences, drift reporting and a shared history. Native integrations are intentionally limited to specific settings and versions.
- Interruption recovery, guarded shutdown, diagnostics and read-only live acceptance for the new adapters.

## 0.9 verification

- 30 Python and 5 Node tests passed. Isolated cases include stale approvals, replay, changed source and version, conditional rollback, interrupted approval recovery, Compose precedence and masking.
- A portable upgrade from 0.8 passed 13 collector checks. All 36 Docker IDs matched, 81 Kuma monitors were observed, one model was resident and a request without authorization returned HTTP 401. A scan took 4.34 seconds. Counts and timings are workload dependent.
- Eight Windows scope and key combinations were readable. The local machine broker answered a readiness request and rejected invalid plans. The registry was unchanged. All four native apps returned compatible UI settings. Sonarr 4.0.20.3014, Radarr 7.0.3.10918, Lidarr 3.1.6.5079 and Prowlarr 3.1.0.5799 were observed.
- Desktop and 390-pixel Chromium checks covered filtering, media preview, scoped environment, exact key lookup, host map, receipts and loss of connectivity. The overview removed 17 configured links when the connection failed.
- The isolated installation adopted an observed preference locally, applied a 65-second monitoring interval, restored 60 seconds and passed file and database checks. A code rollback to 0.8 preserved revision two. The portable uninstaller retained data.
- Production write and rollback acceptance remains outstanding for monitoring, Windows and media. No production application setting, service, container, DNS or AWAC policy was changed for testing. The broker is optional and session-only. Docker environment publication, bulk writes and cross-app rollback are unavailable.

## Previous 0.8 coverage

- Component briefs with evidence IDs, opt-in AWAC reviews, placement validation and monitoring proposals.
- Script fingerprints and static operation categories, physical drive mapping, backup placement, UDP bindings and Tailscale peers.
- Environment registry with scoped, client-side draft validation. No plaintext values in the registry.
- Operations dashboards, dependency matrix, keyboard search, saved filters, notes, local incident acknowledgment and optional desktop alerts.
- Docker event ingestion, sampled check history, bounded capacity estimation, background startup, CLI, protected backups, diagnostics and release checks.

## Historical 0.8 test report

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

The WUD API required authentication. Existing Kuma checks and local coordinator reports are visible. Pending update counts are unknown. Directory presence and heartbeat labels do not prove a restore. The observed PhotoPrism root and a candidate source mount shared a reported disk. Review independent copies. Windows scripts and Compose files are analyzed within bounded allowlists. Two Compose references remained outside approved roots in the 0.9 scan, down from 42 in 0.8. No conclusion about missing keys is justified by partial coverage.

The assistant ranks scoped evidence and proposes a polling delay. It cannot read arbitrary files, invoke shell tools, chat over raw logs or apply changes. Forecasts require sufficient history. No forecast or health sample ratio is a guarantee of future availability. See progress.json for outstanding work and README.md for installation, API, recovery and rollback instructions.
