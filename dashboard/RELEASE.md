# Homelab Visualizer 0.382.8

December 16, 2026 · Windows per-user preview

## Release decision

Run alongside AWAC. Its MCP and deployed controller coordinate model handoffs, ingress, training, admission gates, worker interlocks, update evidence and acceptance operations. Replacing that authority would require independent parity and safe handoff testing. This release uses the deployed read-only telemetry and status interfaces and existing Ollama gateway. It never takes over interlocks, calls MCP mutators, changes keep-alive or requests model loads or unloads.

The per-user collector has the current account's Docker permissions and binds to loopback. Optional machine preferences, two supported sign-in tasks and Jellyfin boot delay use a separate time-limited administrator process. Each change through the broker requires matching local confirmation. There is no automatic elevation or remote listener.

## 0.382.8 startup and idle memory

The collector recognizes the reviewed AWAC launcher that retries full startup checks when the gateway starts listening. The launcher and both WUD checks passed locked readiness together on December 16 at 19:05 Amman. The next cold start still needs verification.

The optional Docker cache task uses a windowless launcher. It can report smaller blocks of free memory to Windows and request 128 MiB of Open WebUI memory reclamation per idle pass. It requires healthy uptime, 15 minutes of logs showing only root checks, no established TCP connections and at least 1 GiB of free swap. Requests can take longer as pages return to RAM. Installing the Visualizer alone does not enable these changes or update AWAC Desktop.

## 0.382.7 network guard and maintenance

The Docker network guard repair now verifies the current AWAC activation records, stages the matching manifest, plan and receipt, and checks all four files after replacement. The WUD review includes its Python idle check. Both operations require an idle maintenance window. Installation only updates the Visualizer.

On December 16 the 18:00 HEVC run returned zero. The guard audit passed with 32 members. The first WUD attempt rolled back when the Python check rejected the new plan. The corrected package passed locked readiness at 18:16. Scheduled deployment and the next natural AWAC startup remain to be verified.

## 0.382.6 boot compatibility

The collector reads GPU counters directly from the NVIDIA driver while the device is awake. Discard older Docker network guard previews. AWAC verifies the deployed guard during startup. The review command now refuses a change that would break the activation plan.

## 0.382.5 restart readiness

The WUD preview and operator diagnostics recognize the reviewed low-memory AWAC host and matching launcher. The package includes separate review commands for AWAC startup, Docker cache reclamation and Docker network startup. Installation leaves these policies unchanged. Validate the AWAC launcher before reviewing WUD because its identity is pinned in both WUD checks.

## 0.382.4 shutdown handling

The collector skips launching nvidia-smi when Windows reports that the session is shutting down. This check covers only the Visualizer and cannot cancel a probe already starting.

## 0.382.3 topology keyboard navigation

With no target highlighted, Enter, Space or Shift plus an arrow first focuses the current map selection. Repeat the action to open, filter or move the highlighted group. The zoom and fit buttons now have explicit accessibility names.

## 0.382.2 maintenance checks

The sync operator review recognizes the December 16 AWAC compact controller with its matching production host. Maintenance recognizes both WUD V19 packages only when the runner, readiness script and package manifest match as a set.

Run `./Review-WudResume.ps1 -RefreshMobilePins` to preview the four reviewed identity changes in both WUD checks. Keep the switch for application and rollback. Installation does not apply the repair. The standard account can validate files. Applying needs elevated access to both scheduled tasks, an approved fingerprint, idle maintenance locks and an open WUD window. The repair leaves HEVC requests, AWAC and update policy unchanged. It restores the prior package on failed readiness. Later scheduled runs may update Open WebUI.

## 0.382.1 hotfix

The Compose lesson selects the host port after the editor opens. The Seerr exercise selects the current lifetime for replacement. The alerts instruction sits beside the button so the open menu stays clear of the text.

## 0.382 preview

PhotoPrism recovery adds an opt-in nightly backup of all indexed originals, three-copy rotation and separate measurements for database recovery, media import and application startup. A temporary client checks the detached catalog. Production routing stays unchanged.

## 0.381.1 hotfix

The CPU reader loads the reviewed FanControl dependencies separately from PowerShell. The Windows broker resets the pipe after a client disconnects. Machine and startup requests expire within 60 seconds of dispatch even if a confirmation dialog stays open. Install the matching protected broker with Install.ps1 -BrokerOnly to use the corrected session handler.

## 0.381 preview

The detached PhotoPrism rehearsal includes secondary originals and exact Nextcloud version matches. It checks media inside a new Docker volume, starts MariaDB and PhotoPrism without published ports and compares restored catalog counts. Read README.md before retaining a copy. Managed volume archives now support 192 MiB including metadata. `python -B Test-Rollback.py --postgres` exercises a disposable PostgreSQL 19 cluster above the former 96 MiB ceiling.

## 0.380 preview

Run `python -B Test-PhotoRecovery.py` with Python 3.13 to compare the latest paired PhotoPrism SQL snapshot, indexed primary originals and latest external Photos copy. Only counts are printed. `--rehearse` verifies a temporary Windows account protected recovery set on the separate disk. `--retain` offers a five-minute fingerprint review after readback. No overwrite or removal of existing backups. The set includes the SQL dump, sidecars, user assets and indexed primary media only. It excludes unrelated Nextcloud data, caches and deployment credentials.

## 0.379 preview

History now compares the journal with a signed Windows Application log checkpoint (HomelabVisualizer event 379) on startup and Run checks. It records a revision and digest outside SQLite without receipt contents. A verified newer event for the same audit key blocks writes. MCP history exposes checkpoint status. Event retention, loss of the key or log, and compromise of the Windows account remain limits. The first checkpoint establishes a baseline.

## 0.378 preview

Verification maps the local Tailscale addresses to one active Windows interface and its firewall profile. MCP reports tunnel, online and health notice status. This does not test peer reachability. Policy writes remain deferred. Run `python -B Test-Rollback.py` from the extracted package for an isolated Docker rehearsal with local redis:8 and coredns/coredns:1.15.0 images and the supported two-zone Corefile. It creates and removes its own project and uses temporary loopback DNS ports.

## 0.377 preview

After a restart the Visualizer verifies Jellyfin’s authenticated preferences and connection revision again. Everything must return the same signed binary and new running PID on two consecutive reads. Only observations are retried. This does not establish index completeness. Live service restarts need an active protected broker.

## 0.376 preview

MCP Compose review now reports the saved Nginx port override and FlareSolverr alias separately from Docker agreement and the original creation hash. When the reviewed setting is absent and the live comparison differs, filePreview contains the exact file-only preview arguments. No deployment is implied by a matching setting.

## 0.375 preview

Verification distinguishes a fresh watcher check following a natural reboot from the initial policy approval. Review-CleanupSchedule.ps1 previews a coordinated 04:20 monthly Docker cleanup and 06:30 daily HEVC start. It verifies the grouped HEVC, Docker maintenance and WUD task definitions and permissions. Run without arguments to check the current schedule or with -Restore to preview the previous 06:00 times. When changes are pending, review the fingerprint before approving. Backups and rollback use the grouped task definitions.

## 0.374 preview

Run checks verifies the Gyan user registration, three WinGet links, reviewed worker, package exclusions and next Updates run. A passing eligibility check does not clear previous task failures. The December 16 scan found Gyan 9.1 current. Windows and WinGet still reported OpenAI.ChatGPT 26.1209.5187.0 with 26.1212.2500.0 offered. Recheck after normal app exit and the next scheduled run.

## 0.373 preview

The local candidate `local/awac-relay-rp:chatpolicy3-hv373` inherits the pinned chatpolicy3 filesystem. Only Healthcheck changed. Docker marked the candidate healthy against the running gateway in a temporary read-only container sharing its network namespace. The Visualizer recognizes both exact image IDs and checks candidate timings. Deployment remains pending. AWAC must update its protected relay override, manifest and activation pin together in a maintenance window. Keep the original image and pins for rollback.

## 0.372 preview

Local AI briefs include process TCP peer categories, interface coverage and shared service counts, container network and disk throughput, packet drops and errors, and selected first findings from open incidents. Contradictory healthy probes remain visible. Names, addresses and raw incident text stay out of these facts.

## 0.371 preview

Kuma outages and latency alerts can now cite a specific earlier Docker, restart or RAM incident on a uniquely mapped container. First finding keeps the incident number and any conflicting healthy probe. The lead is marked possible and limited to the preceding 15 minutes. Top TCP also shows each process ID once.

## 0.370 preview

Host details → Top TCP lists the 20 processes with the most established sockets. Inspect a process or service to see peer address categories, shared service ownership and unambiguous local interface bindings. MCP ranks processes by Established, CloseWait, Listen or UDP. These are socket counts. Interface traffic remains aggregate and remote addresses stay out of snapshots.

## 0.369 preview

The native disk inspector compares local files by size and SHA-256 with a cancellable, low-priority scan. A selected physical drive can report SMART failure prediction and Windows reliability counters with one UAC. Elevated readback remains unverified. CPU charts accept OpenHardwareMonitor package sensors and Windows RAPL package power. The host inspector identifies the source. Missing temperature readings remain hidden.

## 0.368 preview

WSL details and MCP identify the default distribution, registered OS and default user ID when reported. Guest checks now collect kernel release, 1/5/15-minute load, runnable tasks and I/O waits using the existing unprivileged probe on running WSL 2 guests. Guest readings describe the shared VM. Stopped distributions retain registration details only.

## 0.367 preview

Media apps checks replacement keys during review and again on save. Inspect shows the source, version, local expiry, link date and subsequent lifetime changes when receipts are available. Shorten active access, including a permanent link, without re-entering the key. MCP supports shorten=true on homelab_preview_renewal. Issuing and revoking application keys stays with each provider.

## 0.366 preview

Windows Search now offers Start or Restart under Inspect and through homelab_preview_search_service. The restricted broker checks the configured Microsoft indexer, signature, binary hash, PID and active dependents before service control. Boot settings stay unchanged. Install the new protected broker with Install.ps1 -BrokerOnly to enable execution. Previous brokers remain available for their supported actions. The protected install and a live restart are deferred.

## 0.365 preview

Compose drafts check dependency cycles, duplicate environment keys, limits, health checks and ports before review. The existing-service editor keeps its own timing rules. When a previously online proxy goes offline after an upstream edit, the app verifies ownership of the failed change before restoring and rereading the prior route. Divergence and uncertain writes require inspection. Automatic restoration passed isolated API tests only.

## 0.364 preview

Managed overrides accept ports, dependencies and health checks in one layer. Registered overrides accept deploy.resources.limits.memory alongside a swap limit. Settings drafts support flat JSON and YAML alongside KEY=value.

Use Monitors → New HTTP to create a GET monitor, or Inspect to edit the name and interval of an HTTP, TCP or ping monitor. Inventory → Proxy → Inspect edits an enabled proxy host’s upstream. The native dialogs sign in for review and apply, check the current resource again and record a History receipt. Use a fresh two-factor code when needed. Never put secrets in a URL or label. Compatibility is limited to the local Kuma 2.5.9 and Nginx Proxy Manager 2.17.1 bindings. Authenticated production writes remain unverified.

## 0.363 preview

Configuration summaries identify the source and any separate runtime API. Environment details show the highest observed declaration without assuming it supplied the running value. MCP links observed files by ID and reports Windows precedence. Read-only Docker variables link to the owner’s Configuration when available. AWAC placement links to Local AI preferences. AWAC retains control of placement.

## 0.362 preview

Added hover and screen-reader descriptions for all 16 display options and seven actions. Settings help explains saving, reverting and where to manage services. Added progress feedback for administrator access, environment comparisons, Compose inputs and syntax, PhotoPrism options, notes and saved views.

On Windows the packaged 0.361 table menu opened a local license in Notepad, selected the exact file in Explorer and reached a local HTTP endpoint in the default browser (204).

## 0.361 preview

Task results include suggested checks and original codes in the desktop and MCP. Ctrl+T opens the selected task timeline or evidence when history is missing. Ctrl+Up and Ctrl+Down switch runs. Alt+1 through Alt+9 select detail tabs.

## 0.360 preview

The dashboard and inspection dialogs share status colors and keyboard menus. Copy visible rows or resolved paths, inspect source folders and explicitly open local text files. Sort by actual sizes, latency and timestamps. Ctrl+Home and Ctrl+End cross result pages. Scheduled tasks show compact dates with full timestamps on hover.

## 0.359 preview

Task verification now separates Sonarr scan completion from the watcher's Kuma push. A successful launcher can have no matching scan. A watcher reporting down is marked for review even if the push itself succeeded. The desktop and MCP use the same time-matched log categories.

## 0.358 preview

PhotoPrism recovery separates SQL copy placement from the Nextcloud originals job. Review the latest originals snapshot time, retained rank and reported source and destination disks. Same-disk or unknown placement keeps the independent-copy warning active. No automatic media hashing or backup changes.

## 0.357 preview

Windows PATH review supports literal user folders stored as REG_EXPAND_SZ with an optional final semicolon. The desktop and collector check the stored type and delimiter before editing. Cleanup, reorder and restoration preserve both. Embedded variables remain unsupported.

## 0.356 preview

Verification now ignores dashboard-only stack and control fields when comparing Docker inspections. Health, restarts and replacement containers still invalidate results. A failed direct collector read names the source for retry without storing exception text.

## 0.355 preview

Stopped containers show an inactive probe. Details and MCP retain the last Docker result separately. Only a running container contributes new health samples or changes a probe incident. Existing failures stay open until fresh recovery evidence arrives. Verification still flags stopped services for review.

## 0.354 preview

Windows performance counter queries now have individual time limits. A missing CPU reading leaves a chart gap and keeps existing CPU alerts open. Failed logical disk counters no longer discard the storage layout. Check sync separates busy pipes, missing files and read timeouts, identifies unreviewed AWAC components and flags sync log entries newer than the last scheduler event.

## 0.353 preview

Media health and Verification now identify a failed indexer by local ID when an exact match is available. Prowlarr reports an empty cooldown list separately from its health warning. WSL checks verify each running registration before and after sampling and flag usable memory above the saved limit. Docker Desktop and kali-linux passed live checks without a guest restart.

## 0.352 preview

Undo an acknowledgment from Incidents, the incident details or MCP. The dashboard refreshes immediately. The collector checks the exact incident opening and acknowledgment time before removing the review, even when a scan is in progress. Recovered incidents keep their history. PowerShell now accepts `-Days 0` for new non-expiring Seerr and qBittorrent connections.

## 0.351 preview

Managed Compose deployments recheck newly published TCP ports immediately before starting services. If another process claims a port during preparation, the collector verifies the original services and storage without issuing a Compose update. History records the conflicting port. The editor rejects host addresses embedded in long-form port numbers. Existing bindings remain eligible for reuse by their original service.

## 0.350 preview

- Forecast shows the direction of the hourly trend and counts isolated high hours bracketed by normal readings. Container memory projections require a current sample and a running Docker identity. Completed results score error and interval coverage at the precision shown to the operator.
- The topology response keeps Defender scan evidence and omits the internal scheduler polling cache.

## 0.349 preview

- Docker activity now checks replay coverage at every reconnect, including delays after sleep. A live trial captured all 26 container events in order and replay preserved the original receipt count.
- Task verification reports a skipped Defender scan separately when matching Windows events confirm a recent successful scan. Inspect Evidence for the recorded reason and Timeline for the original result. No Windows settings change.

## 0.348 preview

- Disconnecting from the collector now immediately marks Overview counts, host readings and inventory states stale. A forced exit of the portable collector preserved all 14 snapshots and passed SQLite integrity checks. After `homelab_start` restarted collection, the same window reconnected and displayed the new scan.
- A full SQLite inventory now leaves the last published readings visibly stale. The dashboard keeps the storage warning through retries. MCP reports the collector error even if activity queries also fail. An in-memory SQLite page limit reproduced the write failure, rollback and recovery without filling a physical drive.

## 0.347 preview

- Inventory offers **Read wear** on matched physical SSDs. The dashboard stays at user privileges. A one-time UAC prompt runs the embedded Windows counter reader for the selected drive. The reader checks drive identity again and keeps missing readings distinct from zero wear. The release checksums now require both embedded sensor source files.

## 0.346 preview

- In Topology, select a table row and press F6 to focus its group or individual node. The map brings offscreen selections into view without changing zoom. Press F6 again to return to the table. Offscreen checks with live inventory passed in grouped, compact and expanded layouts.

## 0.345 preview

Verification runs on first use and when evidence changes. Needs review excludes stale checks, and returning during verification rejoins the active run. Dialogs now show progress for connection, configuration and backup checks. Media backup batches show completed counts and support stopping after the current archive.

## 0.344 preview

Monitors use blue only for confirmed PC downtime and gray for missing checks. Hover over a shared interval to see how many checks and failures it contains. The Compose editor checks host port ranges and duplicate bindings across services as you type. Live availability checks remain part of deployment review and apply.

## 0.343 preview

Media connections show whether access is configured, preview the new expiration and prevent accidental shortening during renewal. Enter zero to review a connection without local expiry. The WinGet package table checks the installed ChatGPT MSIX version separately from the maintenance run result.

## 0.342 preview

Inventory and impact views now include system drivers referenced by Windows service dependencies. Drivers have separate records and no service controls. A missing driver still leaves its links partial. Compose inventory tracks whole-field environment and env_file overrides and resets without expanding editor permissions.

## 0.341 preview

Failure simulations count connected peers and monitor observations separately from dependency paths. Only current replicas can provide alternatives. Maintenance order stays hidden when service evidence is incomplete. Open AWAC controller task failures show the newer controller observation when available, preserving the recorded failure.

## 0.340 preview

Grouped topology supports saved positions. Ctrl-drag between groups or use Shift with an arrow key to swap them. The grouping menu restores automatic placement. The saved order survives temporary groups. Settings can color nodes by fresh health checks and open incidents. Missing checks stay explicit.

Pointer selection follows the visible circle. When two compact nodes share a center pixel, click to zoom before selecting. The map skips offscreen nodes during pointer movement and drawing. On a 1,772-node Windows snapshot, expanded layout took 4.7–7.3 ms across five widths, previously 12.6–14.3 ms. Position checksums matched at each width. These timings cover layout only. Separate offscreen checks exercised 36 groups, 1,777 compact and expanded nodes, swapping, saving, reloading, reset and changes to group membership.

## 0.339 preview

Task verification and incident details put failed packages and unverified versions above successful updates. Installed versions come from a current portable registration or from the worker’s recorded verification. Hover over the version for its source. The collector checks portable removal failures for aliases pointing into another package folder and shares command names and package IDs through MCP. It never runs an installer or redirects a command.

The December 16 scheduled task returned 1. Nine targets matched. The FFmpeg package reported a modification, and three command aliases pointed to another distribution. A separate application remained on the older version despite installer exit zero. The native Packages tab showed both exceptions. No retry or process shutdown was requested.

## 0.338 preview

Operations → WUD updates now includes services found only by the authenticated WUD API. The table distinguishes missing registry evidence from a negative update check. MCP exposes the same per-container result. Live acceptance compares the table to the tracked and available counts. Release builds check the broker and watcher fingerprints before creating the archive.

### December 16 verification

The preceding 0.337 package passed 270 Python tests, nine JavaScript tests and 68 MCP tool checks. Installed verification recorded 155 passes and one unknown. AWAC Gateway's application APIs responded, but its pinned image has no Docker health probe. A separate live check of the 0.338 collector showed 33 registry entries and 23 API entries with 21 names in common. The two additional entries had no registry time or policy. The native table, detail view and MCP agreed on PocketRisu. Neither check started a deployment. Natural reboot, WinGet completion and the newly supported privileged service restart still require separate evidence.

## 0.337 preview

Task verification distinguishes a VBScript launcher that returns immediately from one that waits for its worker. The Scripts table and MCP show the observed launch pattern. A scheduler exit code alone cannot confirm application success.

Updates can ask an idle tray process from this release to exit. An open dashboard or active alert feed still requires manual exit. Upgrading from older releases can require **Exit dashboard** from the tray.

Inventory and MCP can preview Start and Restart for the signed Everything indexing service. Execution requires installation of the new restricted broker. The previous broker remains supported for Jellyfin, WUD and preferences.

## 0.336 preview

Operations → Collectors shows how long the local API and dashboard take to update. Collector details and MCP separate reads, unchanged polls and POST requests. Operations → Task verification compares WinGet installer results with the version reported at the time and the current user registration.

## 0.335 preview

Table links recognize local paths, network shares and HTTP(S) URLs. Clicking presents actions before anything opens. Task, container, service and monitor state labels use provider-specific values. Scheduler details retain original results. Encrypted workload backup checks report the time spent rehearsing recovery separately from production restoration.

## 0.334 preview

The native editor highlights drafts and reports Compose and input syntax locations. Popup reads now show progress. Tables offer copy and explicit open actions, with color cues for common states. Environment, Configuration and Compose reuse complete results for up to one minute within a scan. Refresh forces a new read. Compose input review now honors Windows session overrides and follows branching dependencies.

## 0.333 preview

Operations → WUD updates shows cached availability from the managed container alongside the coordinator report. Credentials stay inside WUD. Containers → Expand combines I/O and Windows host charts. Verification separates expired results and rechecks them on view. Refresh forces a run. Large Kuma histories resume in bounded batches.

## 0.332 preview

Fresh Kuma failures retain the reported reason in the incident journal and local brief. Mapped push checks can compare a single action result in the preceding 15 minutes and show disagreements. MCP monitor trends summarize all requested checks and list the last 20 failures with available reason categories.

## 0.331 preview

Overview, Containers and I/O share the CPU and RAM chart panel, shaded curves, peak labels and hover markers. Monitors defaults to one continuous 24-hour strip with hover evidence, confirmed Windows shutdown intervals and a latency graph option in Settings. Blue indicates no recorded check. A blank map click no longer selects the first group. All nodes labels each compact cluster.

## 0.330 preview

In Monitors, press F6 to inspect individual heartbeats using Left and Right. Ctrl and arrows jump to failures. Home and End go to the oldest and newest readings. Focused checks expose the time, state and available latency to accessibility tools. Down pills have a central gap and the selected position survives history refresh while the sample remains available.

## 0.329 preview

The expanded map clips straight links to the visible area before drawing and skips distant arrowheads. Focused curves can still enter the view from offscreen. An offscreen 960 × 675 check with 1,735 nodes and 2,886 links measured 114 ms versus 40 ms per deep-zoom bitmap repaint across ten draws. Node positions matched. This measures software rendering and bitmap capture on one host.

## 0.328 preview

Recent changes and component Activity retain inferred proxy, monitor and AWAC model matches across scans and restarts. Before and after details distinguish runtime replacements and port changes. MCP activity accepts either endpoint. Missing or stale inputs preserve the previous baseline.

## 0.327 preview

Local AI briefs include system and process commit evidence. Fresh Windows samples showing sustained CPU queues or low available RAM with page reads defer new inference. Matching cached explanations remain available. AWAC still controls admission and model placement.

## 0.326 preview

Windows host details show available RAM, system commit and measured page reads. Top memory compares private bytes, resident memory and changes for up to ten processes. Follow a row to the map or rank processes through MCP. Missing intervals and reused process IDs break comparisons.

## 0.325 preview

Select a topology group and choose a different grouping to drill down. Use the parent arrow or Alt+Left to return. Neighbors shows direct links outside the selected branch. Grouped connectors retain the underlying ratios or display Mixed when they differ. Arrowheads follow the curve and avoid covering captions.

## 0.324 preview

Use By kind on the topology toolbar to group by collector, host, platform or Compose stack. Private Family, Zone and Purpose labels live under Inspect → Notes. They use the same Windows account protection as the note and are searchable through Ctrl+P. Unassigned nodes remain visible.

## 0.323 preview

Run checks reports measured verification stages and follows the same request after navigation. Previous results remain labeled. Backup requests block duplicate submissions while active. The desktop reports Windows authorization separately and directs operators to History if a change times out without a receipt.

## 0.322 preview

Seventeen tour sections open the same inspection screens used for live records. Compare dependency directions and environment declarations, inspect an HTTP failure and check a sample archive. Practice ending broker access and reviewing a Seerr link without requesting elevation or entering a key. Collector and change evidence includes observation times.

## 0.321 preview

WUD V19 writes a temporary authorization before it publishes a final result. The dashboard keeps completed reports available during the authorized trial and shows the running Windows task separately. An expired unfinished report still requires review. The December 15 evening schedule completed successfully with no deployment.

## 0.320 preview

Press F6 to switch between the topology map and list. Arrows move focus, Space selects and Enter opens the focused group or component. Use Ctrl with arrows to pan, plus and minus to zoom and Home to fit. Click the amber viewport’s minimap to recenter or hide it in Settings. F1 shows the controls.

## 0.319 preview

The Alerts menu reports notification requests, Windows display callbacks and local errors. A notification error no longer reports a lost collector connection. The native Alerts lesson uses the real global mute and resume menu with delivery disabled.

## 0.318 preview

WUD distinguishes a healthy deployment receipt from an unchanged Open WebUI container. The report checks trial cleanup, image identity, coordinator exit and guard results. Incomplete success evidence needs review. The dashboard and MCP compare the latest report with a fresh Docker observation taken after completion. A later container replacement does not change the historical result. Schedule times now include seconds.

## 0.317 preview

Open Top CPU on the Windows host to see up to ten processes by measured CPU share. GPU peers lists processes reporting the same busiest WDDM engine, with the selected process highlighted. Press Enter or double-click to locate a process on the map. MCP exposes the same rankings. Local AI receives only numeric usage and pressure evidence. The collector makes no additional GPU queries.

## 0.316 preview

Storage and backups shows mounted drive letters and flags slow I/O after two consecutive intervals with an average of at least one outstanding request and mean latency of at least 20 ms over ten or more reads or writes. Inspect the physical drive for queue depth and latency. MCP and local AI evidence use the same measurements. The flag is a diagnostic hint. It generates no outage alert and cannot assign a delay to a specific process.

## 0.315 preview

History practice shows the original and restored intervals in the native approval screen and keeps both sample receipts. AI brief practice expands ranked evidence in the real viewer. It uses fictional observations and makes no model request.

## 0.314 preview

Windows and Startup training use the native dropdowns to preview removing a user override and delaying Jellyfin startup. Both lessons reject unchanged values. The guide moves below the selected row when space allows. All changes remain in the sample session.

## 0.313 preview

Container actions and search results now name the infrastructure destination Configuration. Settings opens application preferences. Search shows progress while configuration fields load and refreshes results even when the list has focus.

## 0.312 preview

Incident details and MCP status retain the first supported finding through recovery. Reported task failures and WUD waits are distinguished from possible causes. The collector checks Windows service requirements and unambiguous Compose dependencies against open failures in the preceding 15 minutes. Memory events and conflicting healthy probes remain visible. Findings expire with their incidents. Previously closed cases are never reconstructed from current topology.

## 0.311 preview

Operations → Service reliability → Inspect → Recovery shows a rehearsal order, measured backup gaps, current image identifiers and blockers for PhotoPrism and supported media apps. MCP includes the guide under assessment.recovery. Verification invalidates a scheduled media archive result when its file identity, length or modification timestamp changes. Rerun verification after updating. No production restore or application startup is inferred from a successful database check.

## 0.310 preview

The Monitors, Container resources and Configuration lessons now use the dashboard’s numeric editors. Saved views opens the inventory view picker, saves a filter in memory and reopens it against five sample containers. Training remains isolated from live settings and saved views.

## 0.309 preview

Windows scopes compares the running collector with a fresh Windows environment block. Differences sort first. A variable can also be present in only one process. The comparison is computed in memory without exporting raw values or digests. The inventory probe remains a separate presence check. MCP exposes collectorComparison in the windows view.

## 0.308 preview

Forecasts retain the first estimate for each target hour for 24 hours. Component details, MCP and local AI distinguish measured error from a reconstructed backtest. The comparison requires a completed hour with at least four readings. A result remains visible if the next forecast is withheld. Projected backup size has no independent size measurement and is excluded.

## 0.307 preview

Connections now identifies observed, configured and inferred relationships. Hover over Evidence for the collection method and timestamp. The map, impact traces, exports and MCP use the same classifications. A cached or stale endpoint affects the connection’s freshness. Raw collector snapshots retain collection methods and relationship classes. Cross-source links are recomputed when publishing the graph.

## 0.306 preview

Settings groups desktop preferences, tours and administration. Configuration retains the infrastructure registry. Guided practice spotlights the active control in each of 33 sections. Manual reads and reviewed changes show operation-specific progress while waiting. Includes the inline charts, heartbeat pills, optional GPU topology and background HV1hr-Admin session from the preceding previews.

## 0.305 preview

Monitors show green and red heartbeat pills for successful and failed checks. Pending checks are amber and maintenance is blue. Status-only monitors show the age of the first and last check. Latency charts retain the response-time line above the pills. A failure remains visible when multiple checks occupy the same slot.

## 0.304 preview

Overview and Containers expand charts in place. The time selector and Collapse stay visible while scrolling. I/O uses the active container. Host plots without samples disappear. The optional CPU-only reader uses a pinned FanControl library for up to one hour under UAC. The dashboard and collector stay unelevated. Elevated package readings still need live confirmation.

## 0.303 preview

Open the Windows Update notification incident to check restart status, policy drift and the latest package together. Windows Update links directly to the policy row. The collector matches the local installation by update ID, revision and event time. It checks up to 32 history entries while the update service is running and reuses the result for up to 15 minutes unless the event or restart status changes. No update search, installation or restart is requested.

## 0.302 preview

In Media apps, set Days to 0 for a protected key with no local expiry. Choose Extend local access to reuse a valid connection without entering its key. MCP supports the same signed renewal with days=0. Existing links retain their deadlines until individually changed. Application permissions and key rotation still apply.

## 0.301 preview

Operations → Scripts and MCP now separate direct scheduled tasks from literal path mentions. The bounded Windows collector follows nested local paths in PowerShell and VBScript, recognizes UTF-16 wrappers and counts Python calls and try blocks in an isolated parser. Operation labels reflect names in source. A mention or matching name does not establish execution.

## 0.300 preview

Inspect a service in Operations → Service reliability for measured ratios, weights and sampling windows. Error-free network intervals and independent readiness where no Docker probe exists now contribute to reliability. Current privilege, socket binds, compared preferences and recent backup evidence remain separate in the dashboard and MCP.

## 0.299 preview

Inspect a component and choose Notes to record private operator context. Ctrl+P searches component and saved view notes locally, including notes on components that have disappeared. The native client uses Windows account protection, rejects conflicting edits and keeps note content out of AI and topology exports.

## 0.298 preview

AWAC Gateway now exports its verified HTTP health check as a Dockerfile fragment for the final relay image stage. MCP includes imageProbe and retains probeDraft for comparison. The owner must still release and pin the new image. The current gateway stays online. Topology export now offers a static HTML file alongside the other four formats. Files open only at the operator’s discretion.

## 0.297 preview

Storage and backups now lists external Nextcloud originals snapshots. When the current backup job covers only a subfolder of the PhotoPrism mount, the dashboard, MCP and local AI identify the coverage gap. The collector reads directory names and job settings without traversing personal files.

## 0.296 preview

Storage and backups now pairs local and external PhotoPrism snapshots, shows retention rank and historical job checks, and flags shared source disks. Verification compares the three newest SQL pairs by SHA-256 on request. The native dashboard and MCP keep matching copies separate from restore evidence. No automatic removal or database startup.

## 0.295 preview

Storage and backups shows unattached Docker volumes and inconsistent readings separately. The collector checks stopped containers and Docker’s dangling list. Inventory and MCP show reference counts, driver and scope. Windows reports disk health on verified identities, logical disk throughput and interval latency for active physical drives. Impact includes Docker Desktop host drive paths. No volume data is read or removed.

## 0.294 preview

Containers → I/O shows synchronized traffic, block throughput, packet, drop and error charts. MCP ranks current rates and returns recent samples. Counter continuity checks reject restarts and gaps. Point and time limits cover the new history table.

## 0.293 preview

TCP listener and UDP inventory now show the matched process. The Sockets tab and MCP report sampled states for a process or a service host. Local TCP peers require unique reversed socket records and matching process identities. No remote socket addresses or application payloads are saved.

## 0.292 preview

Inventory ranks Windows processes by measured CPU, working set, I/O, GPU engine activity and dedicated allocation. Host details flag sustained CPU queue pressure. Topology links processes to their busiest active GPU engine. Use rank_processes_by in homelab_components to inspect individual metrics through MCP.

## 0.291 preview

Component details and MCP show six-hour forecasts with supporting observations, prediction intervals and a held-out error check. Disk and host memory forecasts have a separate alert scope. The new hardware and inventory series need at least 24 usable hours before estimates appear.

## 0.290 preview

PocketRisu keeps its Save data menu after the Docker probe starts. Compose review shows the current probe state and explains when History needs a fresh encrypted copy. The AWAC gateway review flags the pinned image requirement for its exported probe.

## 0.289 preview

A saved PocketRisu HTTP check can be deployed after a separate signed review. The review checks the recovery copy, client connections, project ownership and container-local changes. Backup coverage distinguishes rebuilt SQLite shared memory from save changes. Deployment preserves the named save volume and replaces only PocketRisu. Requests may be interrupted. Sign-in needs independent verification.

## 0.288 preview

Docker verification now compares inspection data before dashboard actions are added. Live comparison matched all 36 container identities. Health changes, restarts and container replacements still invalidate earlier evidence.

### December 15 verification

The preceding 0.287 package passed 249 Python tests, nine JavaScript checks, 67 MCP tool checks and live acceptance. The installed collector passed privilege, integrity, shortcut, SQLite and monitoring checks. The Docker regression reproduced false invalidation before the correction and passed afterward. A missing Docker probe still returns unknown.

## 0.287 preview

Hover over a host chart to compare the same scan across all plots, including CPU and RAM. The Overview tour includes the same expanded view with isolated example readings. On busy topology nodes the legend summarizes relationship counts and marks neighbors by direction.

The host component in MCP now reports sensor coverage, current values and historical statistics. Local AI briefs include current numeric host measurements. Hardware retention counts are visible in Settings.

## 0.286 preview

Overview and Containers now offer Expand for Windows host activity. Disk read and write charts use one line per physical drive. GPU telemetry uses an already powered NVIDIA adapter. CPU temperature and power depend on LibreHardwareMonitor. Missing sensors stay unavailable.

Monitors display status-only checks as stepped charts. Topology adds direction arrows and keys. Direct ratios count distinct peers for the same relationship. Group ratios count distinct endpoints in a bundle.

Text editor accepts KEY=value drafts in mapped base file and monitoring settings forms. Apply draft returns to the existing review workflow.

## 0.285 preview

Jellyfin links use MediaBrowser authorization on the verified local connection. A settings save accepts HTTP 200 or 204 and still requires an independent configuration readback.

## 0.284 preview

- Training runs in the native dashboard with a guide at the bottom. All 32 sections use fictional data. Chart ranges, map links and the Compose editor are interactive. Operations are simulated. Offscreen exercises covered each section, the full tour, pause, resume and return to a selected draft.
- History, MCP and backup rehearsal check a Windows-protected integrity seal over configuration receipts and monitoring revisions. The first launch establishes a baseline. A mismatch blocks controlled changes. A previous version writing to this database can invalidate the seal.

## 0.283 preview

- Grouped Compose reviews hide rows where the file, proposal and Docker agree. Recovery still shows every field. MCP health timing guidance now accounts for other edits in the same review.

## 0.282 preview

- **Compose → Deploy → Existing** and MCP can save supported settings across mapped files in one NTFS transaction. The review includes each file and both hashes. This operation leaves running containers untouched.
- The local API now accepts signed Compose plans up to 64 KiB. The previous 4 KiB cap could reject grouped changes before verification.
- Isolated checks exercised a second-file conflict, encrypted recovery copies, full model verification, interrupted receipt recovery, History restoration and rollback after failed verification.

## 0.281 preview

- **Compose → Deploy → Existing** and MCP support sequential replacement of reviewed media services in a single canonical file. The review lists the order, backup evidence and service hashes. Each replacement can interrupt requests.
- Isolated checks with substituted Docker operations covered second-service failure, reverse rollback, interrupted deployment, partial recovery and grouped History restoration. Production replacement still needs a maintenance window.

## 0.280 preview

- Native dialogs now open help and training for the action being reviewed, including when launched from another page. Compose deployment help follows all four tabs.
- Offscreen checks covered the help button, F1 help event, a sample lesson and return to the selected text in an unsaved Compose draft. All 32 sections passed together and individually.

## 0.279 preview

- Docker activity now groups events already available in one pipe read into a single SQLite transaction. A split line is assembled across reads with bounded memory. The first complete record can be committed immediately.
- In an isolated disk-backed replay, 5,000 generated lifecycle records plus 250 duplicates and 25 invalid records took 108 ms, down from 2,848 ms. The latest 500 records matched exactly, all 25 rejections were counted and SQLite integrity passed. A separate Windows pipe check received one event in 1.49 ms with the writer still open. The subsequent 5,000-record burst had a P95 receipt delay of 90.45 ms for the retained 500 records. These are generated workload measurements.
- The native Docker activity view and MCP now summarize measured receipt delay separately from stream interruptions.

## 0.278 preview

- Existing Compose imports support up to six services with one shared canonical file. The desktop and MCP show each service and field before a single atomic save. Recreation remains a separate per-service action for grouped edits.
- A Sonarr and Radarr preview checked eight files and five unchanged services. With writes redirected to memory and isolated History, an interrupted receipt was reconciled, both pending deployments were recovered and the original bytes were restored. No production file was saved and no container was replaced.

## 0.277 preview

- Compose → Deploy → Existing accepts one registered service override in YAML or JSON. Start from the supported values in the saved file or open a separate document. Managed project imports stay separate.
- Desktop and MCP reuse the signed file and recreation previews. Existing service imports reject additional services and unsupported fields. Recreation remains limited to reviewed media services.

## 0.276 preview

- PhotoPrism supports drafts and reviewed file changes for WebDAV indexing delay, RAW presets and on-demand thumbnails. Individual reviews compare the saved preferences with PhotoPrism's own configuration. File changes take effect after a separate recreation.
- The native editor groups PhotoPrism preferences by purpose. MCP uses literal seconds for the delay, with `-1` to disable it, and lowercase boolean strings for the toggles.

## 0.275 preview

- Environment details explain how to investigate missing deployment sources, shared inputs, masked values and Windows process snapshots. MCP returns the same guidance. Existing edit permissions and masking remain unchanged.

## 0.274 preview

- Practice changing chart ranges in Overview, reading container memory and reviewing slow HTTPS checks. Topology map lets you follow a sample proxy to its API and database.
- All 32 sections passed sequential and independent native exercises, including a pause and resume during the full tour. Visual checks covered the CPU spike, response times and configured connections. Mixed-DPI displays still need verification.
- During 58 live scans on December 15 the collector averaged 65.1 MiB working set. The 54 CPU intervals averaged 0.23% of host capacity. These readings describe the collector process during routine operation and upgrades.

## 0.273 preview

- Model identity checks follow the reviewed AWAC weight profile. The normal 4B runner uses Q8 weights and the roleplay 12B model uses Q5 weights despite their client aliases. The gateway reported both expected digests. Only the 4B runner was resident.
- Settings compares Ollama creation values with immutable image defaults independently of deployment map coverage. Four fields matched the live images without a matching declaration in the map.
- Containers and MCP retain the reason and timestamp for deferred FlareSolverr cache cleanup. The approved cleanup command and workload checks are unchanged.

## 0.272 preview

- The desktop offers a guided tour on first interactive launch. Use Settings → Tours to replay, resume or choose one of 32 sections. Open contextual help with ? or F1.
- Training uses a separate sample grid and fictional services. The full sequence, standalone sections, pause, resume, navigation and five value exercises passed offscreen. Coverage is section-level. The examples do not reproduce every production editor.
- The native dashboard uses charcoal surfaces, a deeper sidebar and high-contrast primary buttons. Windows Update details distinguish stored policy, the latest observed KB installation event and restart status.

## 0.271 preview

- Seerr in-container references support no expiry. Choose zero days when linking or relinking. A different binding or rotated key still invalidates access. Entered API keys retain their existing time limits.
- Update watcher setup checks membership in the built-in administrators role. The dashboard verifies the corrected protected script hash before offering pause, resume or removal.
- WUD schedule verification accepts the exact current access descriptor when Windows includes a copy in registered XML. The original binding, runner, account and schedule checks remain in force. The reconstructed rollback task matched the protected backup.

## 0.270 preview

- Windows Update shows observed policy, restart evidence and drift in Windows, Incidents and MCP. Correction receipts appear in History.
- UpdateWatch.ps1 supports an optional, separately approved protected task. The isolated registry check passed restoration, pause, repeat conflict and management conflict tests. Protected installation and a real scheduled correction have not been verified.
- The watcher leaves the notification task, Windows system files and restart execution alone.

## 0.269 preview

- Compose imports accept ordinary project names or derive one from the first service. Review shows the new hv- project and any TCP ports restricted to loopback. Updating a saved project requires its explicit managed name.
- Imports support simple long-form named volumes and TCP mappings, version 2 and 3 headers and CPU and memory limits under deploy.resources.limits. Existing image, probe, environment and storage checks still apply.
- A disposable Redis 8 import with isolated History passed under live maintenance locks. Docker reported 128 MiB, 0.75 CPU and healthy status. Redis answered PING on the assigned loopback port. Removal was verified and the retained trial volume was deleted.

## 0.268 preview

- Prowlarr, Sonarr, Radarr and Lidarr support reviewed deployment of saved memory limits or restart policies. All eight live previews passed. Production recreation is still pending.
- Compose inputs estimate new-session precedence and flag possible file cycles. Active incidents show preceding Docker events for the same container or possible monitor target.
- Docker cleanup review checks quarter-hour starts, midnight crossings and WUD triggers with seconds. It identifies HEVC timing conflicts without changing scheduled tasks.
- A managed Seerr backup can now be checked against SQLite and started offline. A disposable copy passed after removal of the original trial volume. Damaged database and WAL files failed verification.
- Inventory adds Windows firewall profiles and exact-port rule counts. Tailscale peers distinguish active connections from idle membership.

## 0.267 preview

- Settings → WSL 2 can preview a logical processor limit or reset to Default. The app verifies the saved file. A cold start is required for runtime changes. Isolated tests verified insertion, reset and exact History restoration.
- Verification checks running WSL 2 registrations and compares Docker Desktop CPU and memory totals with its guest. A live check found 24 logical processors on both sides. The other distribution was stopped, so its running state remains untested.
- Windows Update incidents identify a failed MusNotification.exe launch and show the current System32 file state. An adjacent start failure must match the same task, millisecond and result. These checks leave Windows tasks unchanged.

## 0.266 preview

- Choose **Expand** on the topology map to separate every node. The layout places connected components close together, limits the influence of shared hosts and fits within a 3:1 aspect ratio. Zoom in to see names, select a node to trace connections, or switch back to **Compact** or **Group by kind**.
- A live snapshot with 1,734 nodes had 1,734 distinct positions across three window sizes. All nodes fit within the map. At 1370 × 880 the median link length fell from 16.1 grid steps in a type-ordered layout to 7.6.

## 0.265 preview

- The native Topology map opens with a compact square overview. Filter by kind, search the inventory, expand to individual nodes and follow direct links. The map uses the existing collector snapshot and opens no browser.
- An offscreen Windows check rendered 1,713 components and 2,770 resolved links. Filtering returned 36 containers. Direct links and the return to All connections passed.

## 0.264 preview

Saved stacks and MCP offer a reversible Shared Network Guard repair. Installation leaves the external Kuma collector unchanged. Review and apply the repair separately.

## 0.263 preview

Healthy managed PostgreSQL 19 databases can remain online during encrypted backups. Approval covers the fast checkpoint, source identity, credential version, destination and rotation. The app verifies offline recovery before removing a previous copy.

## 0.262 preview

PostgreSQL 19 volume backups now verify page checksums and answer a query in an isolated temporary instance before rotation. The same check runs on demand after the source stack is removed.

## 0.261 preview

Managed Compose stacks support combined RAM and swap limits in the base file, override, service editor and MCP. Review shows normalized sizes. Verification checks explicit combined limits against Docker.

## 0.260 preview

Deploy saved combines successive environment and health timing edits for Prowlarr, Sonarr, Radarr and Lidarr. Each review covers one service and lists its save receipts. Rollback preserves edits to other services.

## 0.259 preview

Nginx Proxy Manager and PhotoPrism MariaDB have separate controls for live Docker and saved Compose memory limits. MariaDB also supports file edits for locale, restart policy and health timings. Both services retain their existing ownership checks.

## 0.258 preview

Saved stacks and MCP can restore a verified volume backup into a new private stack after the original service and volumes are gone. A signed review covers the source receipt, pinned image and fresh destination. Recovery leaves the original stack untouched.

## 0.257 preview

Managed services can back up their named volumes after a clean stop. The new workflow uses the existing private recovery disks and signed rotation process, verifies a detached file restore and checks offline startup for the reviewed standalone Redis snapshot format.

## 0.256 preview

Ollama CPU review can save the existing Docker alias to the mapped Compose file. The plan verifies the complete model including the router and health override. The change leaves the running service and AWAC untouched.

## 0.255 preview

Apply environment changes and resets to selected services of a managed Compose stack in one deployment. Other service settings stay local to the original selection. The native dashboard and MCP use the same signed plan and History entry.

## 0.254 preview

The dashboard and MCP support starting and restarting the pinned JellyfinServer service through WindowsBroker-AD29A650. The standard per-user upgrade leaves the protected broker untouched. Administrator installation and a live service trial are pending.

## 0.253 preview

Saved stacks and MCP can reconcile an interrupted Compose deployment after its approval expires. Review checks project ownership, hashes, runtime settings, health and storage again before recording the matching state in History. Recovery never runs Compose up or removes storage.

## 0.252 preview

WUD diagnostics distinguish the collector’s access from the elevated coordinator’s checks and compare recent WhisperSubs finishes with the proposed half-minute offset. The HEVC overlap warning now follows a running task. The WhisperSubs operator check recognizes the reviewed Q5 launcher and validates its monitoring overlay. No task or policy changes.

## 0.251 preview

Compose startup now accounts for each service on the longest dependency chain. Stack removal stops clients before their dependencies and requests graceful shutdown. The dashboard and MCP allow longer requests for deployment and rollback. A three-service Redis trial took 52 seconds to deploy and Docker recorded three clean exits in reverse order.

## 0.250 preview

The existing PhotoPrism and MariaDB pair now enforces shutdown and startup order in the dashboard and MCP. MariaDB supports runtime restart policy changes and guarded container actions on the reviewed installation. Live verification checked identity and previews only. Neither service was interrupted.

## 0.249 preview

Managed Compose deployments now record where each environment preference came from. Inspect a variable in Environment or query it through MCP. Service edits and History restoration preserve unchanged sources. Older receipts identify profile consumers only where explicitly recorded.

## 0.248 preview

New PostgreSQL 19 volumes can use a project-specific Windows credential with the reviewed image. The approval shows the credential address. Initialization runs once with networking disabled. A disposable database rejected an incorrect password and retained a row after removal and restoration.

## 0.247 preview

Compose supports a fixed Node.js HTTP check for images without curl. The Seerr preset checks the local app-data route with 45 seconds of startup grace. A disposable stack passed two healthy starts with its original data volume. Fresh PostgreSQL 19 initialization still needs a secret source and writable runtime directory.

## 0.246 preview

Save and derive profiles from Inputs in the native Compose deployment editor. The picker shows only shared profiles and those matching the current project. Review inherited values and overrides side by side. Profiles remain separate from the deployed stack.

## 0.245 preview

WUD V19 has a schedule editor in Operations, Settings and MCP. Both daily triggers move together. Existing brokers retain their capabilities. The new protected broker is required for writes. The release does not install it automatically, change a task, or run updates. Windows validation and reverse XML comparison passed. Elevated registration, readback and restoration await a maintenance window.

## 0.244 preview

WUD shows measured task overlap for retained runs and flags possible conflicts between the next HEVC and WUD starts. When multiple tasks were named, HEVC runs opens the coordinator history directly. MCP exposes coveredMs and schedule.hevcRisk in update reports. No scheduled tasks change.

## 0.243 preview

Nginx Proxy Manager health timings are editable through Settings, Compose and MCP. The preview checks the Docker and deployment map file orders separately. Save changes only the health override. The proxy owner must recreate the service to use new timings.

## 0.242 preview

In Environment, click the PhotoPrism app size to edit the saved thumbnail override. Edit file and Edit draft still target Compose. MCP exposes the saved options.yml value under applicationOverride. The running process may use earlier values.

## 0.241 preview

Native dropdowns, long option lists, number inputs, scrollable panels, tables and text editors use Windows dark controls. Checked menus use the dashboard selection color. Keyboard and wheel interaction stay native.

## 0.240 preview
Managed Compose deployments can use a shared or project-specific environment profile. Select it in Inputs or Override. Only services with explicit matching references receive values. Plan details and MCP list the consumers. Opening a new base document clears the selection. Saved stacks retain resolved values.

## 0.239 preview
For Prowlarr, Sonarr, Radarr and Lidarr, the Compose editor combines time zone and s6 log verbosity with health timings. **Preview file** keeps the service running. **Preview deployment** checks the application, jobs, queue, backup and service identity before offering one replacement. MCP accepts changed environment keys and all four timing values together through `homelab_preview_compose_file`. History restores the combined settings together.

## 0.238 preview
Use **Settings → PhotoPrism → PhotoPrism options** or **Thumbnail sizes** in the container’s file menu to edit the two existing pixel limits in options.yml. MCP uses `homelab_preview` with target `options/standalone-migration/photoprism` and keys `ThumbSize` and `ThumbSizeUncached`. The editor requires the reviewed image and storage mount. It verifies PhotoPrism configuration before and after saving. The running process may need a restart to pick up changes. Saving does not restart PhotoPrism or rebuild thumbnails. History can restore the matching file.

## 0.237 preview
WUD timeout incidents show the next scheduled attempt when Windows confirms it. Select **Check waits** from Overview or Incidents to compare the earlier timeout with current task states. **Open task** goes to the coordinator in Scheduled tasks. MCP update reports include the current schedule separately from past runs.

## 0.236 preview
PhotoPrism now shows the indexing schedule and separate pixel limits for prebuilt and on-demand thumbnails. Edit existing values in the Compose file or stage a draft. Compare Docker with PhotoPrism configuration in Preferences before deployment. Settings in options.yml can override the environment.

## 0.235 preview
Monitor groups show direct member states and identify down checks. Search Monitors by group. Docker cleanup shows the installed coordinator repair separately from the previous task result.

## 0.234 preview
Edit saved health timings for Redis, PostgreSQL, CoreDNS, the WUD event watcher and both RustDesk services. The editor preserves existing probe commands and omitted startup grace. Review messages distinguish WUD memory changes from registry request limits and clarify file-only changes when a creation hash is unavailable.

## 0.233 preview
Eight additional mapped services support separate live Docker and saved Compose memory limits through the dashboard and MCP. Settings identifies the source layer. Saved changes preserve unrelated fields, comments and unresolved inputs.

## 0.232 preview
Edit local TCP ports directly in managed service settings or through `homelab_preview_stack_settings`. Review shows each binding. Duplicate host ports and unavailable new ports block deployment.

## 0.231 preview
Compose review and MCP now compare configured health check timings and retries individually against the running container. Equivalent units compare equally. The collector continues to exclude probe commands.

## 0.230 preview

Docker cleanup conflicts now include completed runs after a competing job stops. The dashboard and MCP distinguish recorded overlap from estimated risk based on repeated daily starts. Coverage shows how many jobs have usable history. The collector retains bounded scheduler evidence across normal log rotation.

## 0.229 preview

Managed Compose services now support editing health schedules and startup dependencies through Manage and MCP. Docker timing values are checked after deployment. The preview includes automatic startup grace for longer intervals. Compose also accepts dependencies written with `condition: service_healthy`.

## 0.228 preview

A managed Compose service can upgrade its image with multiple named volumes. Storage shows each source, destination and mount. MCP lists the pairs in `migration.copies`. The checker shares its existing resource limits across the set. A two-volume Redis trial preserved both markers during upgrade and restore. A second trial rejected a link in the second volume, rolled back to the healthy service and blocked reuse of both copies.

## 0.227 preview

PocketRisu’s live check compares the save snapshot and image with the latest verified backup and rechecks its encrypted file checksum. A difference offers an update on the same disk. MCP returns the result in `backup`. Closing the review keeps the previous copy. Recovery accepts the original and updated PocketRisu script pairs for the reviewed image. Both passed isolated HTTP startup checks.

## 0.226 preview

PocketRisu review now offers Save probe after the home page check passes. MCP supports the same file change. The preview checks the container, mounted scripts, save volume and exact Compose model. History can reverse the edit. Docker health monitoring starts only after separate recreation.

## 0.225 preview

FlareSolverr’s Compose file menu and MCP now offer to preserve the live local-flaresolverr alias in the canonical file. The preview checks the four layers and rejects name conflicts. An isolated copy passed a transactional save and exact History reversal. The live files and network remain unchanged.

## 0.224 preview

In Operations → Scheduled tasks, select Protected tasks to read seven maintenance schedules. With no active session, the dashboard offers to start the Windows broker and reads the schedules once it connects. You can close the prompt without requesting elevation. One-time access stays reserved for its original change.

## 0.223 preview

Monitors opens the task age editor for eight registered push checks, including the WUD scheduled scan. A matching historical execution can be inspected separately when Windows hides the task definition. MCP exposes the history and settings links. PowerShell now accepts the Docker cleanup repair adapter.

## 0.222 preview

Docker cleanup incidents can preview a fixed coordinator repair with encrypted History restoration. The Conflicts view flags a running job that crossed today's proposed window. Neither preview nor installation starts maintenance. The repair leaves scheduling to the operator.

## 0.221 preview

Environment variables now have direct actions for inspection, editing, tracking and deployment review. Owners with incomplete sources show available map or image comparisons while keeping the coverage warning. MCP can group source gaps by container.

## 0.220 preview

Compose → Deploy can insert `env_file: .env` for the selected service. The native app and MCP resolve the supplied non-secret inputs, defaults and environment overrides before review. A disposable Redis stack verified each layer at runtime and was removed with its network.

## 0.219 preview

Settings and MCP can review qBittorrent queueing and the three active transfer caps independently of speed limits. Only changed queue fields go to the API. The adapter discards unrelated preferences. A network-isolated copy of the installed image accepted changes and restoration on disk and through the API. Live editing requires a local connection.

## 0.218 preview

- Click **Access** on a Settings row to open the corresponding editor, file, deployment review or details. Supported media preferences link to the native connection form when access is missing. MCP reports the connection route separately from edit permission.

## 0.217 preview

- Relink a Seerr container reference after a key rotation in one review. Verification happens before replacement. Older connection versions cannot disconnect the new reference.
- MCP can preview removing local Seerr, Jellyfin and qBittorrent access while the application is offline. The server credential and older backups stay unchanged.

## 0.216 preview

- Docker previews now tolerate brief managed update conflicts. During a live conflict the write precheck rejected immediately and preview succeeded after 8.02 seconds. Persistent conflicts still block review.
- Isolated HTTP and PostgreSQL probes reached healthy as 999:999 with networking disabled. The checks used temporary startup commands and RAM-backed storage. Redis service editing and reversal preserved its health check and non-root identity through recreation. The test used an in-memory receipt database.

## 0.215 preview

- Compose projects now accept non-root numeric user and group IDs. **Add probe** inserts a loopback HTTP, Redis or PostgreSQL check for images without a built-in check. The review shows the command and timings.
- An isolated Redis service reached healthy as 999:999 with a read-only root and no published ports. Reversal removed its container and network. HTTP and PostgreSQL runtime behavior depends on the selected image and was not exercised against live applications.

## 0.214 preview

- Docker disk cleanup incidents and task details now distinguish current blockers from next month's schedule conflicts. The current check covers six tasks and flags missing schedule evidence. No tasks are rescheduled.

## 0.213 preview

- Review empty Windows user entries together from Compare scopes or MCP. Search narrows the group. History restores the group together after checking each receipt. Added Flutter and three more NPU Git names. Nonempty values remain masked.

## 0.212 preview

- Change Docker restart policies for Open WebUI and both WhisperSubs workers from Containers, Settings or MCP. The review checks the container identity, file chain and health. Power actions and file changes remain with the workload owner.

## 0.211 preview

An FFmpeg message written after a scheduler observation no longer hides the last complete sample within that run's observation window.

## 0.210 preview

**Check waits** adds timestamped HEVC progress and WhisperSubs sync evidence for tasks named in the WUD timeout. FFmpeg samples use a single report from a uniquely matched scheduler run. Paths, filenames and free-form log text stay out of the result. The existing maintenance checks still govern updates.

## 0.209 preview

**Windows → Compare scopes** distinguishes empty user entries from absent variables for seven development directory settings. The native dashboard and MCP support reviewed cleanup and History restore. Neither action changes directories or machine settings.

## 0.208 preview

MCP now offers **homelab_end_admin_session** for a current Windows broker session. It asks for confirmation, checks the expiry, mode and installed script, then requests shutdown through the existing broker client. It never launches an elevated process. Reconnect MCP clients to load the new tool.

## 0.207 preview

The sidebar distinguishes rotation from a full backup folder with no eligible copies. MCP status estimates how many copies need replacement using file metadata and integrity receipts. The rotation preview verifies the selected files before approval. No automatic deletion occurs.

## 0.206 preview

Environment now opens service settings directly from the owner list for managed Compose containers. It compares supported saved overrides against Docker creation values and uses the restored settings after rollback. Masked values stay hidden. The editor verifies the container identity against the current deployment before opening.

## 0.205 preview

Check waits now includes current WUD lock access in the dashboard and MCP. Compose previews recheck once after a brief sharing conflict. Persistent conflicts, missing files and permission failures include separate guidance. Writes still require exclusive access on the first attempt.

## 0.204 preview

Managed Compose imports accept `KEY=value` lists alongside mappings. Base and override files can use different forms. The override replaces only the keys it sets. Duplicate keys within a layer, bare names that would inherit host values and unsupported preferences are rejected before deployment. The dashboard and MCP use the same parser.

## 0.203 preview

Codex now resolves the installed release on each MCP connection and checks the server file against the installation manifest. Run `Register-Mcp.ps1` once to migrate an older registration, then reconnect after updates or rollbacks. Changes to pinned dependencies require registration again. Existing sessions continue using their original code. This update only changes registration and release documentation. The 0.202 dashboard and collector can stay installed.

## 0.202 preview

Overview now groups linked task reports and shows the number of reports beside each open status. Search expands the individual reports. Incidents, acknowledgments, alerts and MCP retain separate records.

## 0.201 preview

History and MCP can reconcile interrupted Compose changes without applying them again. A fresh review distinguishes the original file, a saved change awaiting deployment and a completed replacement. Approval records the result. Conflicting evidence blocks recovery.

## 0.200 preview

Settings and Environment show pending media saves with a direct deployment preview. MCP includes the receipt and saved values on changed settings. Verified saves for different services in the same Compose file remain available independently. Rollback preserves later edits to neighboring services.

## 0.199 preview

The Compose file menu and MCP can deploy the last verified environment or health timing save for Prowlarr, Sonarr, Radarr or Lidarr. Review compares the rollback values, saved settings and Docker. The service must still be healthy and idle with a verified backup. A newer edit or changed container invalidates the preview.

## 0.198 preview

WUD reports, maintenance review and MCP recognize the HEVC coordinator when the automatic updater names it in a maintenance timeout. Other unrecognized task names remain private. A busy task alone does not establish the cause of an earlier failure.

## 0.197 preview

Prowlarr, Sonarr, Radarr and Lidarr support immediate health timing deployment through the native dashboard and MCP. The deployment checks the current timings, application health, outstanding jobs, backup and maintenance state. It verifies the replacement’s timings and checks that neighboring container identities stayed unchanged.

## 0.196 preview

Settings and MCP can adopt a CoreDNS TTL or stop tracking one zone. Both zones must pass UDP and TCP checks. Only the affected zone can clear an interrupted save after approval expiry. Tracking leaves the Corefile unchanged.

## 0.195 preview

FlareSolverr details and MCP show how much file cache the idle policy estimates it can reclaim. Both reuse existing scans without starting Chromium or changing cleanup permissions.

## 0.194 preview

WSL resources and Kuma task limits support tracking, drift review and recovery after interrupted file saves. Verification adds an on-demand comparison of Docker Desktop and WSL guest memory, with saved limits and a direct link to settings.

## 0.193 preview

Nginx Proxy Manager now supports signed previews for start, stop, restart and Docker restart policy. The proxy identity check recognizes the original Compose file list and the later rename. The Compose review separates earlier memory settings that reproduce the Docker creation hash from the current deployment map’s port mismatch. Proxy recreation remains blocked.

## 0.192 preview

Nginx Proxy Manager’s Compose menu and MCP can preview and save the missing security override in the deployment map. The repair changes one file reference. It retains the rename and health overrides, verifies the effective listener configuration against Docker and leaves the running proxy alone. History reversal requires the original container and unchanged files. Proxy recreation remains disabled.

## 0.191 preview

Nginx Proxy Manager supports saved time zone and restart policy changes in the shared Compose file. Both override lists must match the reviewed files. Preview verifies that only the selected setting changes in both resolved configurations. History checks all four files before reversal. Proxy recreation remains unavailable because the deployment map omits the port override.

## 0.190 preview

The Docker disk cleanup incident and current schedule show conflicting start times and a possible alternative. The calculation requires registered, fixed daily schedules for six other tasks. Check active jobs before maintenance. The dashboard leaves Windows schedules unchanged.

## 0.189 preview

Seven linked Kuma task checks support maximum age changes in Settings and MCP. Signed previews bind the collector file and registration. History stores the old and new limits and file hashes without recording push tokens. Verification covers the saved limit. The next scheduled collector run evaluates the task.

## 0.188 preview

Kuma push checks link to the configured Windows task, service, disk or Docker container. The dashboard and MCP show related open incidents and direct navigation to the corresponding resource. Renamed checks can match by registration. Ambiguous targets remain unlinked.

## 0.187 preview

Docker disk cleanup incidents now identify a confirmed Autostart wait, task restoration counts and engine recovery from the coordinator log. Open the corresponding scheduled task directly from the incident. The release makes no changes to Docker maintenance.

## 0.186 preview

Task verification and MCP now show matched HEVC worker messages alongside scheduler events. Maintenance pauses, staging checks and completed runs remain distinct. Media filenames and raw log messages stay out of the inventory.

## 0.185 preview

Sonarr, Radarr and Lidarr import settings now include the hard-link preference alongside free-space reserves. Use Settings for one app or Media apps → Bulk edit → Imports for several. MCP supports both. Changing the preference affects future imports. History cannot undo imports.

## 0.184 preview

Settings now distinguishes saved file edits from drafts and immediate deployment options. MCP exposes the file target and deployment support. Seerr and FlareSolverr support saved log levels. Both passed live previews and isolated file changes with byte-for-byte restoration through History.

## 0.183 preview

The Updates incident and MCP can preview a repair for user-scoped portable WinGet upgrades. Approval replaces only the verified worker file and saves a backup. History can restore the file. No task starts during repair. File restoration cannot reverse later package installations.

## 0.182 preview

Sonarr, Radarr and Lidarr join Prowlarr in the environment deployment editor. The preview checks the current Docker caps separately from the original Compose hash. Deployments verify bind folders, local image identity, application health and transfer queues. The rollback uses the reviewed file with current memory limits.

## 0.181 preview

Prowlarr environment edits can now include a targeted deployment. File-only preview remains the default. The approval shows the pinned image, backup time and service hashes. The app checks the replacement through Docker and the Prowlarr API, verifies neighboring container IDs and records the replacement for History.

## 0.180 preview

The memory editor offers separate Docker and file previews. Live changes verify Linux cgroup usage and limits before updating Docker, then check container identity, health and kernel limits. History supports reversal while the same container, configuration and safety checks still match.

## 0.179 preview

Edit existing Compose health-check timing from the container menu, Settings or MCP. Preview compares file values with Docker and validates the merged project. History restores the original units. The collector omits probe commands.

## 0.178 preview

Edit existing RAM and combined RAM plus swap limits in verified canonical Compose files. The editor compares saved and running limits. Preview checks every Compose layer and the full merged model. History can restore the file while its identity and layers still match. Docker retains its current limits until recreation.

## 0.177 preview

Settings and MCP can preview and save WSL 2 resource limits with an encrypted recovery copy and History restoration. The editor preserves custom kernel entries and comments. It verifies the saved configuration without restarting WSL or claiming the limits are active.

## 0.176 preview

Storage and backups separates Docker data from the Docker Desktop system disk and maps registered WSL 2 disks to Windows volumes. Disk details and MCP expose file length, allocated bytes and the change over 24 hours once comparable history exists. Discovery reads local metadata without mounting disks or starting distributions.

## 0.175 preview

Jellyfin preferences now offer a direct connection action and a gated playback progress editor. The dashboard and MCP can preview changes to resume thresholds and minimum duration when the local API and file agree and no playback is active. Write and restore were tested with simulated API responses. Live acceptance still requires a Jellyfin key.

## 0.174 preview

**Operations → WUD updates** separates **Edit limits** for the saved registry settings from **Draft limits** for local staging. Compose, Settings, Environment and MCP also support saving the three reviewed public registry limits. History restores the exact override while the service and other layers still match.

## 0.173 preview

Save restart policies for Uptime Kuma, CoreDNS, PostgreSQL, Redis, both RustDesk services, WUD and its event watcher from **Containers → Manage → Compose file** or MCP. The file preview checks all layers and the other services in the project. Docker's running policy is a separate control.

## 0.172 preview

Windows PATH now offers **User → Add folder** with a native picker, a tool check and a reversible preview. The machine PATH stays unchanged. The signed plan and History retain only a protected copy of the new folder name.

## 0.171 preview

Scheduler failures can reach the dashboard during a slow inventory scan. The full scan resumes from the latest event record to avoid replaying failures. A local Windows event wakes the dashboard or tray after publication. Polling remains available if the signal is missed.

## 0.170 preview

Seerr can use its existing key inside the verified local container. Review access from the native connection form or MCP. The key stays inside Seerr. Windows stores an expiring, encrypted reference. Replacing the key or container requires a new connection.

## 0.169 preview

Review failed WinGet updates per scheduled run in Operations. Compare the requested version with the current account’s WinGet registration, even after the original incident closes. MCP task history includes the same evidence. The collector does not run installers.

## 0.168 preview

Inspect recent Docker health checks and log patterns from Containers, related incidents or MCP. Reads run on demand. The dashboard shows grouped matches and probe timings without exposing raw messages or probe output.

## 0.167 preview

The native Manage menu and MCP now support start, stop, restart and runtime restart policies for eight additional mapped services. Stop and restart previews name the interruption risk for each service. Changes to the deployment map entry or file contents invalidate the preview. These actions do not edit Compose files.

## 0.166 preview

Remove an existing local folder from your user PATH in Windows or MCP. Review recognized tools in the folder before applying. History can restore the encrypted entry at its original position. No folders or files are deleted.

## 0.165 preview

Move a local folder within the Windows user PATH from the native User tab or MCP. Review changes to the first confirmed user match for checked tools. Apply rechecks tool precedence and PATH fingerprints. History supports a reverse move. Folder names stay local to the Windows review.

## 0.164 preview

**Containers → Manage → Compose file** now supports FlareSolverr's mapped file and Dashboarr's runtime YAML. FlareSolverr also supports saved time zone and locale changes. A file edit leaves Docker running with its current settings.

## 0.163 preview

FlareSolverr can release idle file cache while keeping its listener online. Enable or disable cleanup from **Containers → Manage** or MCP. The policy is off by default and bound to the approved container, image and cleanup script.

## 0.162 preview

Settings and MCP now compare Docker restart policies with available Compose base values. **Needs review** includes mismatches. Editing the runtime policy leaves the Compose file unchanged.

## 0.161 preview

**Edit file** opens saved Compose values directly from Environment and Settings. For supported containers, choose **Manage → Compose file → Edit environment**. Saving still requires a preview and leaves the running container unchanged.

## 0.160 preview

PocketRisu’s **Verify saved backup** now checks both offline startup and Docker’s HTTP probe in an isolated container. The dashboard and MCP report both results. The live container and its health settings stay unchanged.

## 0.159 preview

Open **Manage** from the Containers toolbar or right-click a row. The same menu is available with Shift+F10. RAM alerts and AI briefs moved into Manage. The Compose submenu loads on demand and links to the matching service.

## 0.158 preview

**Containers → Manage** now includes start, stop and restart for verified visualizer stacks. The menu links to blocking dependencies. MCP lists the same available actions. A two-service Redis trial confirmed startup order, shutdown order, restart and a settings preview after startup.

## 0.157 preview

Start, stop and restart eleven supported Compose services through **Containers → Manage** and MCP. The dashboard requests the exact container name and checks the live instance again before applying. An isolated Redis container passed all three operations and replay rejection. Live homelab services were left running.

## 0.156 preview

Open scheduler incidents now show common Windows failure reasons next to the code. MCP links fresh incidents to the selected run and reports the failing event record. The dashboard suggests what to check for missing files and folders during task launch.

## 0.155 preview

Windows user settings now has separate Python and pip tabs. Edit pip timeout, retries and progress output from the dashboard or MCP. Retry counts remain numeric in previews and History. Existing sessions keep their current environment.

## 0.154 preview

Check waits recognizes the deployed WUD V19 runner, readiness script and manifest for the AWAC Q5 controller. Earlier blocked runs remain visible until a new scheduled report arrives.

## 0.153 preview

PocketRisu recovery supports an encrypted save archive on a second disk. A detached startup rehearsal passed with 70 files and four databases. An isolated rotation check rejected changed input and retained the previous copy after a failed startup. A production archive requires exact approval.

## 0.152 preview

Containers and Verification offer a direct probe test for eligible PocketRisu and AWAC Gateway containers. Both live command tests passed. The revised PocketRisu image and its two matching script hashes passed isolated startup with four copied databases. Neither container was recreated. Endpoint sample counts remain separate from Docker reliability scores.

## 0.151 preview

Compose compares the base file with Docker for supported literal preferences. Edit file starts from saved values and previews only changed fields. Settings, Environment and MCP expose individual file differences. Local drafts remain independent.

## 0.150 preview

Container settings now show the Docker restart policy separately from the canonical Compose file. Nine services passed live file previews. An isolated save and History restore verified byte preservation and stale approval rejection. FlareSolverr has a different file chain and remains excluded from file edits.

Environment links Windows PATH directly to review and container variables without an editor to their available source files.

## 0.149 preview

The dashboard, collector and MCP refuse elevated startup. Local verification checks the collector's Windows token. Start normally and use the restricted broker for a single Windows action or a session of up to one hour.

PowerShell now previews deployments, Compose file edits, restart policies, service alerts and DNS changes. Docker approvals require the exact name from the signed preview.

## 0.148 preview

Windows approval offers one action or a one-hour admin session. The reviewed broker enforces the time limit and supports early termination. The dashboard, collector and MCP run under the ordinary account. The broker is installed separately.

Compose impact review offers a canonical file save for supported existing preferences. Nine services passed read-only candidate checks. An isolated file passed encrypted backup, transactional save, stale rejection and History restoration. No live service was recreated.

## 0.147 preview

The container Settings menu and MCP can change the Docker restart policy for 11 existing Compose services. The dashboard checks the container ID, start time, health and current policy before and after a change. An isolated Redis rehearsal passed update, replay rejection and History restoration without a restart. Production policy changes remain untested.

## 0.146 preview

Managed containers now offer **Manage** for CPU, memory, restart policy and supported environment overrides. The editor keeps deployed image IDs pinned. An isolated Redis service passed inventory matching, changes, stale version rejection, volume readback and History restoration. A separate unsuccessful recreation triggered automatic rollback.

## 0.145 preview

Incidents now explain failed WinGet upgrades when a matching report identifies the affected packages. The native Packages tab and MCP task history show package IDs and exit codes. This release leaves task settings and installed packages unchanged.

## 0.144 preview

Compose can upgrade a single-volume service using a verified copy. Review the source and destination in Storage or the MCP preview. In an isolated Redis rehearsal the upgraded image read the original marker, and History restored the previous image with the original marker intact after a write to the copy.

## 0.143 preview

Compose supports managed named volumes. The dashboard and MCP show which storage will be created, reused or retained. Removing a stack preserves named volumes. History and Saved stacks can restore the pinned configuration. Rollback cannot undo changes inside a volume. In two isolated Docker rehearsals, a marker survived container replacement, stack removal and recovery by each route.

## 0.142 preview

Edit a saved Compose stack to add or remove services. The collector verifies the new services before stopping the exact containers selected for removal. Review removal prepares an entire stack for removal. History can restore its configuration. An isolated two-service rehearsal preserved the original container ID across addition, removal and restoration.

## 0.141 preview

Close the dashboard to leave an idle notification-area launcher. Click to reopen or right-click to exit. Continued alert polling remains optional.

Compose → Deploy accepts stateless hv- projects from YAML or JSON, optional overrides and non-secret inputs. Review image IDs and runtime changes before confirming the project name. Use Saved stacks to edit and History to reverse. An isolated Redis project passed creation, update, reversal, forced verification failure and cleanup. Existing owner-managed services stay on their original deployment paths.

## 0.140 preview

PocketRisu save checks now start the pinned server on a second matching memory copy. The check verifies both local UI patches and an open SQLite database with no external network access. The original volume stays read-only for both checks. A durable backup is still required before recreation.

## 0.139 preview

Environment and MCP now trace same-name Compose inputs for bare list entries and null values. Explicit empty strings remain distinct. Standard dotenv files support trailing comments on quoted and unquoted values. Raw files preserve literal text.

## 0.138 preview

Local API connections now raise expiry reminders. Media apps and MCP can preview a longer lifetime without reentering the current key. Reauthorization checks the saved identity and live application. Expired connections require new credentials.

## 0.137 preview

Environment shows Windows input and Docker variable presence separately. Compose inventory now follows optional and raw env files, recognizes single-quoted YAML references and handles standalone dollar references. Local file checks detect cycles involving those references.

## 0.136 preview

Select multiple Windows services in Inventory or Settings to review outage alerts together. MCP supports the same action. History can reverse the entire group after checking that each member still matches.

## 0.135 preview

PocketRisu Compose review and MCP now support on-demand save volume checks. The checker verifies a temporary memory copy and the SQLite databases without interrupting the service.

## 0.134 preview

Settings and MCP show CoreDNS TTLs by zone. A changed file value is compared with the last verified change for that zone. Fresh UDP and TCP evidence appears separately. Select a zone to review an edit.

## 0.133 preview

The native dashboard and MCP can prepare one wildcard A record TTL change. Approval binds the reviewed file, container and proxy matches. The collector verifies both zones after automatic reload and attempts rollback on failure. History supports a separately approved reversal. Live deployment remains untested on the production file.

## 0.132 preview

Open an external override from the Environment owner list. Ollama CPU can compare Docker’s creation hash with its earlier name and networks and export an alias-only draft after checking the rendered project. Backups distinguishes full retention from insufficient space and shows how many copies a rotation would replace.

## 0.131 preview

Jellyfin supports an optional local API connection for comparing six live preferences with system.xml and checking aggregate playback counts. The desktop and MCP retain file tracking without a key. Live authentication still needs operator verification.

## 0.130 preview

Check waits shows current HEVC, AWAC and WUD holds alongside the sampled task states. The original V19 wait rule and the reviewed mobile identity check are distinguished by file hashes. Installing the visualizer does not modify WUD or resume HEVC.

## 0.129 preview

DNS details and MCP can check current wildcard A answers, preview a TTL edit and export a reversible Corefile patch. The review rejects changed files and unsupported directives. Deployment remains external.

## 0.128 preview

Check sync and MCP now recognize starts under the collector user. Timeout counts for the task account exclude runs under other identities. The comparison also checks the installed AWAC launcher and controller overlay.

## 0.127 preview

### Live WhisperSubs sync repair

The scheduled Kuma maintenance task timed out reading AWAC as SYSTEM. The existing AWAC operator passed both status and telemetry reads. An approved Windows task change switched only the principal to that operator using S4U with the existing highest run level. The minute trigger, action and access control list were preserved. AWAC stayed online and its operator list was unchanged. This host repair is separate from installation.

Two consecutive scheduled runs logged verified maintenance passes for monitors 110 and 111. Check sync reported a zero exit code and the expected maintenance state. Its account check only recognizes SYSTEM, so it reports the operator as unknown. Verify the principal in Task Scheduler and use the latest completed run and matching log entry to distinguish recovery from retained timeouts.

### Inventory

Inventory supports exact port searches, separate TCP and UDP columns, and UDP port details. In one live comparison all 159 stable UDP bindings matched Windows netstat, including 11 scoped IPv6 bindings. Three paired network scans had median elapsed times of 1,694 ms with CIM and 1,303 ms with the native UDP table. Median CPU time was 1,188 ms in both samples.

## 0.126 preview

Media apps shows when Seerr or qBittorrent needs a key. Connect or reconnect from the list or the inspection window. MCP reports the connection state and expiry without exposing credentials.

## 0.125 preview

Test and restore checks one Windows user preference under a single signed approval. History records the result. The native editor and MCP both reject a temporary request if the collector returns a permanent change.

## 0.124 preview

Native and MCP backup reviews now identify older copies to replace after verification. The recovery disk rotates on subsequent backups. Local rotation is available at the configured limits. Approval applies only to the reviewed files and hashes.

## 0.123 preview

Check waits now lists additional busy tasks and flags missing Windows or broker readings. It also opens for WUD timeouts with no recognized task names.

## 0.122 preview

Windows user settings now fit in three groups with one shared preview. Docker Compose terminal formatting and the interactive menu are editable through the native app and MCP.

## 0.121 preview

Scheduler failures can trigger an Events refresh between full scans. Routine reads use Windows Event Log APIs directly and retain the existing cursor and gap checks. Windows inventory reuses task registrations within each scan.

On December 14, all selected fields matched the PowerShell reader on 500 retained events and 22 incremental events. One 22-record comparison took 4 ms with the native reader and 631 ms with PowerShell. Two separate failure notifications reached the standalone reader in 764 and 911 ms. These samples do not establish sustained performance or dashboard delivery time.

## 0.120 preview

Verification checks the actual dashboard and configured Startup shortcuts against the active release and runtime. It invalidates results when the collector session or shortcuts change. Diagnostics distinguish the configured startup preference from the last shortcut check. The launch source does not establish a natural sign-in.

## 0.119 preview

Review the minimum free space for imports across Sonarr, Radarr and Lidarr. The desktop and MCP show the lowest reported free space across each app’s library folders. Individual and shared changes require active space checks, matching settings and a WUD lock check. History can restore the previous reserves. No import is triggered for verification.

## 0.118 preview

Overview opens Check waits for the WUD incident and Check sync for WhisperSubs. Check waits compares the latest reported task names with scheduler readings and a verified runner. MCP supports the same focused review without reading backup archives. No tasks or update policies change.

## 0.117 preview

Windows PATH review can remove exact user duplicates and one confirmed missing user folder together. One preview lists the original positions and one History receipt can restore the order. MCP accepts both options in the same request. Machine PATH and files stay unchanged.

## 0.116 preview

Individual Compose review tests the proposed HTTP probe inside PocketRisu and AWAC Gateway before enabling export. The gateway review reproduces Docker’s service hash from the known relay layout without opening AWAC’s protected override or mounted keys. The desktop and MCP distinguish an on-demand test from installed Docker health. Both deployments still require owner approval and verified recovery.

## 0.115 preview

Watch individual Windows services from Inventory or MCP. The desktop lists watched services first. Settings shows active rules, including missing services. Failed scans and pending states cannot clear an outage. History can reverse a rule change without modifying Windows.

## 0.114 preview

The native dashboard and MCP offer one, four or eight hours for a new admin session. Each change still requires separate confirmation. Install.ps1 -BrokerOnly verifies and installs the versioned broker without overwriting previous files or starting a session.

## 0.113 preview

Check sync compares the WhisperSubs task's recorded SYSTEM identity with AWAC's on-disk operator list for reviewed builds. Maintenance review shows when Task Scheduler skipped new AWAC Mobile Web launches because an instance was already running. Both checks are read-only and available through MCP.

## 0.112 preview

Maintenance checks the Open WebUI archive by restoring SQLite in memory. Verification uses the same integrity, foreign key and schema checks on Sonarr, Radarr, Lidarr and Prowlarr backups. Media apps can check all listed copies in sequence and stop between archives. MCP accepts up to eight IDs per request. Application startup and deployment rollback remain untested.

## 0.111 preview

Windows preference previews now show how the collector's Python interpreter responds to each supported Python flag. Apply and rollback repeat the startup check using the effective value. No interpreter checks run during background scans.

## 0.110 preview

Click Access in Environment or Settings to open the selected owner's controls. Search with `:manage` to hide read-only entries. MCP adds the managed environment view and a managed_only settings filter.

## 0.109 preview

Containers and MCP status show independent endpoint checks for PocketRisu and AWAC Gateway on every scan. A negative PocketRisu reading opens an incident. Neither container needs restarting for this monitoring.

## 0.108 preview

Backups checks the newest eligible SHA-256 when the list loads. Older successful checks are labeled Cached. Changed or unreadable files lose their recovery evidence on a digest mismatch. Limits can calculate space for several additional copies in the dashboard and MCP without changing retention.

## 0.107 preview

Container resources ranks RAM usage and shows the highest sampled percentage over the past hour. Bulk alerts applies a shared local RAM rule to up to 50 selected containers in one transaction. History restores each previous rule as a group after a new approval. MCP exposes current resource readings and `homelab_preview_ram`. Docker limits remain unchanged.

## 0.106 preview

Maintenance review compares the latest WUD waits with separately dated Windows and broker observations. Check sync summarizes current and previous WhisperSubs logs on demand, including the latest recorded pass and hold categories during WUD attempts. MCP exposes these findings through maintenance and sync check. A timing match cannot identify the cause of a failed update.

## 0.105 preview

Windows user preferences show the machine fallback for each inherited value. Inherit all and Undo edits work on the draft. Preview counts pending changes. MCP profiles include inherited nulls for restoring captured preferences.

Environment compares recognized Ollama settings across the image, deployment map and Docker creation values. Values stay masked for unrelated containers sharing the image.

## 0.104 preview

PocketRisu probe export now requires both mounted scripts to match their Windows copies. Individual Compose review separates the save volume from the server backup folder. The dashboard and MCP flag archives that container recreation would discard and list recovery steps. The review never initiates a backup, restore or restart.

## 0.103 preview

Ollama settings show Docker GPU requests alongside recognized device masks and listen addresses. A request describes container configuration. Actual model placement can differ. MCP inventory includes the request without device IDs.

Maintenance distinguishes WUD file sharing conflicts from missing locks and access errors. It leaves the lock files untouched.

## 0.102 preview

Sonarr, Radarr and Lidarr support individual and grouped failed download retry settings in the desktop and MCP. Live previews were declined without writes. Reverse rollback was tested with isolated application responses. Local backup capacity warnings now appear in the navigation and MCP status.

## 0.101 preview

**Monitors → Maintenance** filters direct Kuma assignments and shows one-time dates alongside the latest heartbeat state. **Check sync** compares the dedicated GPU maintenance switch with AWAC readings and reports worker verification separately from scheduler timeouts. The dashboard keeps disabled action labels readable in dark mode.

## 0.100 preview

Windows user settings and MCP can preview Compose parallelism and progress output together. Active Kuma latency alerts link to a possible container and related incidents when the current route resolves to one target. Repeated heartbeats retain the original sample time.

## 0.99 preview

Verification pairs missing Docker probes with current independent endpoint observations. Compose review can export a checked PocketRisu HTTP probe through the desktop or MCP. The runtime file is compared separately because PocketRisu has no deployment map entry. No container is recreated.

## 0.98 preview

Windows user preferences include Python import paths, user site packages and encoding warnings. Blocked Windows and media comparisons can be checked again directly from the preview. Rechecking never applies the draft.

## 0.97 preview

The native dashboard uses a dark theme across charts, tables, topology and editors. Windows controls system dialogs.

Source files links two external overrides to read-only project comparisons. The original file gaps remain visible. MCP exposes reviewTarget in the deployment view for use with homelab_compose_review.

## 0.96 preview

Media bulk edits and group restores remain reviewable when the WUD coordinator or managed update lock is unavailable. The desktop shows the affected check. MCP returns the sanitized field comparison and no approval fingerprint. A fresh preview is required after maintenance. The app rechecks the approval deadline after checking the locks.

Isolated checks covered blocked comparisons, refusal to apply an earlier comparison after clearance, partial failure and conditional rollback. Live media writes remain untested.

## 0.95 preview

Backups shows the age of saved inventory separately from archive integrity and settings coverage. A checked copy lists the collector readings saved in SQLite and the underlying report time when present. The measured check duration covers decryption, isolated database verification and digest confirmation. Application recovery time remains unknown.

A local encrypted archive had 14 dated readings from about ten hours before the check despite matching all six settings sections. A fresh portable archive passed the same check. Missing and future-dated observations were exercised in isolation.

## 0.94 preview

Windows → PATH → Tools lists confirmed file positions for 18 common executables. The check runs only when requested. The native dashboard resolves folder labels locally. MCP and the CLI return positions and counts without folder names.

The live check covered 27 machine and 22 user entries. WSL, FFmpeg and FFprobe each had two regular file matches. Linked locations were skipped. No programs were launched by the check and no PATH values changed.

## 0.93 preview

WUD updates links report entries to settings for current Docker namesakes. It distinguishes report time from current health and flags later starts. Registry limits stages per-registry request concurrency on the verified managed image. Schedules, update policies and triggers are unchanged.

The live check matched 33 reported names to 33 current containers. Docker and the mapped Compose files agreed on all three request limits. An isolated stage and restore passed. The live MCP preview was declined. Unresolved inputs and mount translation still prevent verification of the entire WUD deployment.

## 0.92 preview

Select individual preferences directly from a checked second-disk backup. The review and receipt identify the source folder. A disconnected or replaced disk blocks approval even when the data folder contains a file with the same name and hash. Isolated tests exercised selection, refusal after disconnect and rollback.

## 0.91 preview

The native Backups page and MCP can preview and verify a new DPAPI backup on a separate fixed disk. Each location has a separate capacity check. Creating a secondary copy requires approval of an exact destination. The primary archive limit stays in place.

Checked physical disk selection, rejected stale and altered plans, declined an MCP preview, inspected the native review and exercised encrypted backup, hash verification and database startup in a private portable test folder. A separate disk still depends on the source Windows profile for decryption.

## 0.90 preview

Radarr release settings now include availability offset, indexer flags and hardcoded subtitles. Lidarr has a separate Release types tab for five expansion defaults. The native editor and MCP use the same typed values, approvals and recovery checks. Older receipts preserve preferences they did not track.

Verified native tab selection and draft retention, version-matched live reads, and single and grouped MCP previews with approval declined. Isolated Radarr writes and restores preserved the subtitle tags. Live writes to both applications remain unverified.

## 0.89 preview

Compose review now covers services without editable environment preferences. Filter by comparison result in the native dashboard, inspect network membership differences and check recovery separately. MCP reports inspection availability and read-only status. Write access is unchanged.

The live review listed 28 services, including 14 read-only entries, with eight other running containers outside the labeled service list. Kuma and Ollama each had a network in the deployment map that Docker did not report attached. This observation alone cannot establish a fault or authorize reconnecting a network. No owner scripts or lifecycle commands ran.

## 0.88 preview

Windows user settings can load and save explicit overrides as a local .env file. **homelab_windows_profile** exposes the same supported choices for reuse through MCP. Profiles omit inherited values. Imported preferences stay in the editor until reviewed and approved.

Windows PATH supports separate previews for duplicates and one missing user folder. Removed folder names are protected with Windows DPAPI for rollback. Live tests declined the signed previews and checked that both PATH values stayed unchanged. An isolated registry fixture exercised removal, protected restoration and refusal when a folder reappeared. A production registry write remains untested.

## 0.87 preview

Recover selected monitoring preferences from a checked encrypted backup in the Windows dashboard or with **homelab_preview_backup**. The signed preview identifies the source archive. Applying it checks the digest again and records a reversible settings revision. Recovery is available even when the local archive quota is full.

An isolated portable installation restored two of four differing preferences from an encrypted archive, recorded the source in History and reversed the change. A separate MCP test declined a restore containing a history limit. Regression checks cover file replacement after preview and rollback without the source file. Live application and full-database recovery remain unproven.

## 0.86 preview

**Check sync** in the WhisperSubs maintenance incident and task details compares Windows task results, timed runs with overlapping log timeouts, current AWAC reads and Kuma monitor health. The same check is available through **homelab_sync_check**. It runs on demand and leaves the saved maintenance review intact.

The live visualizer read both AWAC interfaces and saw three matching Kuma monitors up while the scheduler action still needed review. The cause of the earlier timeouts is unconfirmed. Isolated checks exercised a partial task history and a timed-out controller read with successful telemetry.

## 0.85 preview

MCP now reports the installed Windows broker and active capabilities, reads protected maintenance schedules during a session and supports an operator-confirmed request for a 60-minute session. The launcher accepts no executable path, command or duration from callers. Per-change approvals still apply.

The installed legacy script matched its reviewed hash. The live MCP decline test stopped before UAC. Isolated checks covered a changed script, an intervening session, fixed launch arguments and schedule links. Elevated launch and protected schedule retrieval remain unverified on the live host.

## 0.84 preview

Monitors shows Kuma group health and individual check intervals. Push charts widen their default range for infrequent reports and show the last heartbeat when a shorter window has no points. MCP exposes monitor and group counts, a current all-up result, exceptions and heartbeat timing. No new probes run in the background.

Live checks found 81 monitors and 30 groups up. Three WUD push monitors use 25-hour intervals. The native chart showed the daily report on the 24-hour view and retained its last reported time after switching to one hour. The other two open incidents concerned Windows task execution and WUD preflight.

## 0.83 preview

**Media apps → Bulk edit → Release limits** compares Usenet age, retention and maximum release size across Sonarr, Radarr and Lidarr. The native editor and MCP share a signed preview and a group restore. Blank fields in the editor preserve each app's existing limits. Use zero to disable a filter.

Live MCP verification declined a three-app preview and confirmed all nine settings and History stayed unchanged. A second preview stopped when the WUD maintenance lock check failed. A later preview succeeded. Isolated tests applied and restored distinct limits, preserved schedules and rejected a restore after an RSS change. Production writes remain untested.

## 0.82 preview

Verification v7 compares local wildcard DNS responses over UDP and TCP and checks each HTTPS route against its configured certificate. Both zones returned the expected address and 60-second TTL on both protocols. The configured leaf covered all 18 hostnames and was within its validity dates. Remote DNS, live TLS and chain trust remain untested. Corefile and proxy configuration remain read-only.

DNS and proxy inventory tables link to the checks in the native dashboard. MCP accepts either component ID in homelab_verify. Invalid evidence now returns status Invalid with the earlier result in recordedStatus.

## 0.81 preview

Settings, Environment and MCP now compare and track Ollama container creation settings. Six values on Ollama and four on Ollama CPU matched the deployment map. Both file chains differed. The Docker label for Ollama CPU referenced an unavailable override. The separate AWAC gateway override remained inaccessible.

Both live MCP tracking previews were declined. An isolated database recorded and released both baselines using real Docker readings. Fixtures covered replacement, drift, duplicate keys, a masked map value and stale approvals. No Ollama settings, AWAC policies or Compose files changed.

## 0.80 preview

Monitors and Settings now support grouped latency alerts. MCP adds `homelab_preview_latency`. The app verifies all changes together and records one receipt per monitor. History names the monitor and identifies group restores.

The live MCP review covered 30 eligible monitors and was declined. All stored rules remained unchanged. An isolated in-memory database saved and restored a group using those 30 current targets. Fixtures also covered different prior settings, duplicate targets, changed monitor identity and a later edit blocking group restoration. Live alert writes and notification delivery remain unverified.

## 0.79 preview

Open WebUI matched all 12 Compose checks with the mapped project input. An isolated language preference preview changed only `LANG`. The dashboard and MCP omit the secret and the comparison digest.

The archive from the December 8 update passed the SQLite quick check in memory with its committed log entries. A truncated log and a modified frame both left the database unverified in fixtures. The update date and archive result are available in the deployment review. No application restore, deployment or service recreation was performed.

## 0.78 preview

Media apps and MCP can review RSS schedules together across Sonarr, Radarr and Lidarr. The live three-app preview was declined. Stored and scheduled intervals remained 120, 120 and 15 minutes, respectively.

Fixtures exercised different original intervals, restore from a group receipt, a changed release-limits revision and reverse-order rollback after a scheduler failed to adopt an interval. Live writes and rollback remain unverified.

## 0.77 preview

Verification v6 groups exceptions with related results and adds component filters to MCP. Earlier results require a fresh run. The live gateway catalog and residency requests succeeded. AWAC reported the PocketRisu HTTP responder online. Both Docker health checks remained unknown because neither container has a Docker health probe.

The native verification view supports filtering, opening the matching component and returning to a saved check. Tests cover stale Docker evidence, a changed binding and a recent restart.

## 0.76 preview

Settings and MCP compare AWAC's requested and active profile with the Ollama gateway. Live RP readings matched the reviewed Qwen 4B and Gemma 12B model digests, CUDA device and contexts of 16,384 and 262,144 tokens. Four RP limits were reported by the controller. The visualizer keeps these fields read-only.

Fixture coverage includes the RP Intel fallback, mismatched device, changed digest, an active handoff and stale data. No live handoff or policy change was requested.

## 0.75 preview

Windows session alerts can continue in the system tray after the dashboard closes. This is opt-in. Minimized and tray checks use a compact incident feed. Exit alerts from the tray before upgrading.

An isolated native session verified both close modes, form disposal, a second polling interval, mute, resume and exit. With two live incidents, the feed measured 435 bytes against 991,508 bytes for uncompressed topology. A repeated conditional read returned HTTP 304. Visible Windows notification delivery and natural incident recovery still require observation.

## 0.74 preview

PhotoPrism now supports local Compose drafts for worker count and log level. An individual review compares Docker settings with the application's configuration report. The installed CLI reported two configured indexing workers and info logging. A three-worker, warning-level proposal passed the full Docker Compose merge check. No draft was saved and no service was recreated.

## 0.73 preview

Media apps → Bulk edit and **homelab_preview_media** support shared display preferences across Sonarr, Radarr, Lidarr and Prowlarr. Each application gets a receipt under one approval fingerprint. A group restore requires a new approval.

Isolated tests exercised group writes and restoration, stale sources, replay, a timeout after a write, a concurrent edit during recovery and a maintenance conflict. Live acceptance covers previews and declined confirmation only. Production media writes, rollback and display refresh remain unverified.

## 0.72 preview

Compose → Check impact → Services identifies possible clients of Docker-only aliases. Open a route or monitor in the native dashboard or inspect its component ID over MCP. The check now excludes clients on other networks when the same container has the same alias on multiple networks. This case is covered by the network regression test. Configured links cannot establish live traffic.

## 0.71 preview

Compose → Review all now checks network aliases and shows recovery evidence separately from configuration matches. Check impact identifies possible proxy and Kuma clients. Export aliases saves an owner review file only when Docker Compose verifies that the merge preserves every other field.

Of 14 running services reviewed, three differed, eight differed only by hash and two remained unverified. PhotoPrism matched the selected model checks but had extra mapped files and no matching receipt. Four recovery checks passed and ten services lacked matching receipts. Docker Compose verified alias additions for Kavita and FlareSolverr. One proxy route and two monitors were associated with local-kavita. No service was recreated.

## 0.70 preview

Compose now tracks supported Docker environment values independently of staged overrides. Open the Tracking column to compare current, tracked and staged values, review an update or load differences into the draft editor. MCP supports the same tracking decisions and draft previews. Tracking starts off and requires approval per service.

The live registry offered 22 supported values across 14 services. A Sonarr preview returned only its time zone and s6 verbosity. An in-memory check changed a copy of the observed container identity and time zone, verified drift, staged only the differing key and cleared tracking without losing the draft. Tests also covered stale approvals and unavailable services. No live baseline, file or workload changed.

## 0.69 preview

Environment → Source files → Deployment map and the MCP environment tool now compare Compose paths in order, including read-only containers. Select a container to see both files at each position. Matching basenames from different directories have distinct path IDs.

Of 28 live containers with Compose file labels, 13 matched the mapped order, 12 differed, two lacked verified maps and one service was absent from its project map. The ollama-cpu label and map name different health overrides. Both existing gaps in environment coverage remain visible. No deployment or AWAC settings changed.

## 0.68 preview

Open a scheduled task or linked run and choose **Current schedule**. Task verification now flags definition changes and incomplete comparisons alongside the outcome. MCP exposes the schedule and Windows observation time separately from the event timeline. Changes to registration fields such as private command arguments can now be detected without returning their contents.

On this host, the Windows collector returned matching static task details for 252 registrations and matching evidence for 62 scripts. One paired warm read took 2.68 seconds and 1.64 CPU seconds, compared with 3.42 seconds and 2.33 CPU seconds on 0.67. The cold read took 4.40 seconds. Changing a cached fingerprint forced a full read. No Windows tasks were edited.

## 0.67 preview

The Containers page shows recent restart activity beside the selected container’s charts. **Restart alert** opens a single setting shared by the fleet. MCP exposes the same threshold, counter and per-container evidence. The Docker activity stream also accepts out-of-memory events.

All 36 live containers supplied comparable readings after two scans. The native and MCP previews left alerts off. Isolated checks covered simultaneous health incidents, counter resets, partial intervals, collection gaps, stopped containers, recovery, threshold changes, out-of-memory event parsing and compatibility with older monitoring revisions. No workload was restarted to test this release.

## 0.66 preview

**Windows → PATH** reviews search order and previews removal of later exact duplicates in the user scope. The native dashboard shows folder names locally. MCP, the API and change receipts use counts, fingerprints and positions for review and restoration.

The live review matched 27 machine and 22 user entries against a new Windows environment. Both previews selected user entry 12 as a copy of entry 5. The unique missing folder and a machine link stayed in place. Registry writes were mocked for cleanup, reconstruction, replay rejection, source drift and rollback after failed verification. No live PATH change was approved.

## 0.65 preview

**Latency alert** on Monitors opens a per-check rule beside the Kuma chart. Windows and MCP use the same signed previews and receipt history. Slow responses have their own incidents and notification filter. Uptime and downtime continue to come from Kuma.

The local inventory exposed 30 eligible HTTP and port monitors. Native and MCP previews left rules off. Isolated tests covered save, replay rejection, duplicate heartbeats, maintenance, missing latency, recovery, an outage, disabling, restoration and a changed monitor target. No live thresholds were set.

## 0.64 preview

Select the collector count to see the visualizer’s CPU and RAM trends and open scan settings. MCP reports usage statistics over the selected window. Each full scan records one sample under the existing history limits.

Two routine intervals on the portable preview measured 0.3089% and 0.2970% of host CPU capacity for the backend and its direct scan commands. Three backend working set samples ranged from 55.48 to 58.03 MiB. This short run does not establish total system impact, idle behavior or gaming performance.

## 0.63 preview

**Local assistant** saves an AWAC gateway and preferred resident model for manual reviews. The native dashboard and MCP share approved selections and History. Previews bind the model name to its digest and reject changes before saving or restoring. A saved selection leaves AWAC workload control unchanged.

Native and MCP previews matched the resident 4B model on the HTTPS gateway. Saving, clearing, replay rejection and restoration were exercised in an isolated database. Installed preferences were left unchanged.

## 0.62 preview

**Backups** now separates archive integrity, settings coverage and database startup. Startup checks use the current release in memory and expire on upgrade. A full archive list can preview the smallest estimated capacity increase for another backup. Approval of that change does not create a backup or remove existing files.

The latest installed archive and a new portable archive each rebuilt 14 cached sources with no interrupted changes. Isolated tests covered interrupted work, invalid inventory and stale startup evidence. These checks do not prove that external applications can be restored.

## 0.61 preview

The assistant accepts a stable AWAC profile that already serves a resident 4B model alongside a larger model. It still checks live admission and rejects changes in resident placement. MCP can return cited local evidence with no inference, select either gateway, request a fresh ranking and report review counts. Deferrals distinguish model discovery, placement, gateway and controller checks.

A portable review used the existing 4B model with the 12B model still resident under AWAC's RP profile. One attempt initially deferred. A later request ranked the WUD coordinator evidence and its repeat used the cache. Both placements stayed at epoch 550. No model lifecycle, workload or maintenance command was issued. The RP-Intel and large profile cases were checked in isolation only.

## 0.60 preview

**Windows → Edit user settings** and **homelab_preview_windows** group changes to the eight supported per-user preferences. The collector records and checks the previous settings before writing, verifies stored and new-session values, and attempts conditional reversal on failure. Windows registry writes occur in sequence. History can review a whole group from any member receipt.

Machine and startup changes can be reviewed offline without issuing an approval fingerprint. A live broker is required at preview and submission. On this host the machine Docker CLI hints preview correctly retained the user override. The MCP client declined the group change. Isolated checks covered successful restoration, stale input, failure during the second write and a competing edit. No live Windows environment changes were applied.

## 0.59 preview

The native Collectors table, MCP status and diagnostics now separate CPU time from elapsed and queued time. Network collection queries adapter data directly by interface ID. Windows collection reuses task folders within each scan. The polling interval is unchanged.

On this host, paired live reads matched 8 interfaces, 64 routes, 93 TCP listeners, 302 service configurations, 373 service links, 252 task definitions and 62 script evidence records. Process and UDP membership changed between observations. Two warm network samples used 1.61–1.95 CPU seconds before and 1.00–1.22 after the query changes.

Full 14-source scans in separate Windows jobs used an in-memory database and the local MCP Python environment. Two warm 0.58 scans used 5.27 and 5.44 CPU seconds. With 0.59 accounting enabled, two warm scans used 4.70 and 5.02 CPU seconds, of which 4.37 and 4.78 were attributed to individual checks. At one scan per minute on 24 logical processors, the latter job totals project to 0.33–0.35% of machine CPU for scan work. These short observations exclude external services, continuous event handling, desktop work and inference. They do not establish sustained idle or gaming overhead.

## 0.58 preview

WUD incidents can open the matching coordinator task and return to the report. MCP provides direct run IDs while the timeline remains available. This uses time windows and the exact scheduled task name. A new portable installation with no retained coordinator run correctly omitted the link. Tests cover ambiguous time windows, cached observations and event rotation.

## 0.57 preview

Compose impact now compares direct service declarations and provides a one-click maintenance refresh in the dashboard and MCP. Live PhotoPrism review matched all 11 configuration checks. Its deployment map had an additional layer and no corresponding update receipt was available. Open WebUI retained an unverified comparison because of unresolved inputs. Neither review staged or deployed changes.

## 0.56 preview

Startup and MCP can preview a change to the JellyfinServer delayed startup flag. The live read found the service running with the delay off. JetBrains Toolbox also allowed a preview. The busy Steam task allowed tracking only. Offline previews cannot become approvals when the broker starts.

The per-user update leaves the administrator installation unchanged. The previous broker still handles its original settings. The new broker is required for service changes. Service change and reversal were exercised with an isolated adapter. Live writes and next-boot timing remain unverified.

## 0.55 preview

Inventory → Service now distinguishes delayed automatic startup and shows direct Windows service dependencies. Impact traces in the native dashboard and MCP include configured dependencies and withhold restoration steps when the service evidence is incomplete. This release adds read-only service inspection. It does not start, stop or reconfigure services.

## 0.54 preview

The native editor and MCP support date and clock formats across the four connected media applications. Sonarr, Radarr and Lidarr also offer calendar headings. Radarr includes movie runtime formatting. The editor shows examples for each choice. Unrecognized formats are masked and preserved. Older receipts restore only the settings they covered.

## 0.53 preview

Environment → Source files and MCP show which container uses each Compose layer, how many keys were recognized and which inputs were skipped. A malformed environment file no longer hides later files. YAML inventory now uses the bundled reader, supports different indentation and handles port list replacements independently of environment settings. The approved folders and deployment permissions are unchanged.

## 0.52 preview

MCP can now request an encrypted local backup with operator confirmation and check individual scheduled media archives by ID. The collector enforces the same capacity limits as the desktop. Local checks return the verified revision, file digest and settings coverage when available.

## 0.51 preview

Settings → Homelab Visualizer now controls local chart history, hourly summaries, closed incidents and inventory changes. The dashboard and MCP report retained counts. A signed preview estimates how many records would expire on the next scan. Restoring previous limits cannot recover expired data. Existing installations keep their previous limits by default.

## 0.50 preview

Compose comparisons cover the mapped Nginx Proxy Manager, Open WebUI and WhisperSubs worker YAML projects. The desktop and MCP show inherited image preferences and distinguish changes in host bindings from missing map values. Secret references remain unresolved and their project hashes stay unverified. The release bundles the pinned YAML reader for offline use.

## 0.49 preview

MCP now supports read-only Compose fleet comparisons and per-service impact reviews with unsaved preferences. Local file paths and override documents stay out of the MCP response. The native dashboard and MCP distinguish a Compose hash difference from other model differences. Unknown checks prevent the narrower classification.

## 0.48 preview

Incidents and WUD updates now distinguish report times from scan times. The desktop and read-only MCP tool `homelab_update_reports` show automatic attempts and retained task overlaps. Unreadable reports no longer close an open coordinator incident. The registry remains available independently. No scheduler, AWAC or WUD changes are made.

## 0.47 preview

Operations → Dependencies now follows Compose service IDs and groups shared resources and proxy upstreams. The native app and MCP can trace potential effects of loss or degradation, filter dependents by type and inspect evidence for an individual path. Traces distinguish inferred proxy mappings from confirmed outages and withhold recovery steps for cycles or incomplete paths.

The local topology module accepts a UTF-8 byte order mark on the Windows input pipe. This fixes a native failure that could also affect exports and environment file review. A regression check sends a marked request through the Node.js process.

## 0.46 preview

Windows and Environment now offer a side-by-side scope comparison, also available from MCP. Unsupported keys remain masked. The comparison separates the latest inventory probe from the on-demand new-session check and marks stale scope evidence unknown. The new user preferences cover Python bytecode, pip virtual environments and plain terminal output. The machine broker still accepts only its three original preferences.

## 0.45 preview

The read-only MCP tool `homelab_task_runs` follows a scheduled task or incident to its retained runs and chronological events. It includes redacted hold categories, action results, Windows HRESULTs where applicable and gaps in event coverage. Run IDs belong to the selected task. The live acceptance check follows a retained execution to its timeline when one is available.

The dashboard and MCP status now report the completion time of the last full collection. Docker event refreshes retain that timestamp. Individual checks keep their own observation times.

## 0.44 preview

Operations and MCP distinguish elapsed probe time from queue delay. Windows inventory, task events and network inventory share one worker. Two other workers handle the remaining sources. Successful script analysis and public certificate metadata are reused in memory only after a fresh content hash match. Network inventory queries the local Windows CIM providers directly for addresses, routes and sockets.

In a short on-host comparison with live probes and an in-memory inventory database, the 0.43 routine scan took 6.68 seconds and consumed 6.06 CPU seconds across the process tree. Two 0.44 routine scans took 5.82 and 5.63 seconds, consuming 5.22 and 4.41 CPU seconds. The first 0.44 scan took 6.30 seconds. All 62 script results matched between cold and warm reads. The network comparison matched 8 interfaces with addresses, 64 routes and 93 TCP listeners. UDP groups and TCP states varied between reads. These samples do not establish long-running or gaming performance.

## 0.43 preview

Docker activity is available in Operations, from Collectors, through MCP and via Configure.ps1 -Activity. The watcher continues past invalid input and retains bounded notices without storing rejected lines. Interrupted streams are retried with replay. Event delays include clock differences and replay time. Existing events are preserved.

Isolated checks covered malformed input followed by valid events, oversized lines, clock skew, replay duplicates and an expired checkpoint. A live sample contained 16 previously recorded lifecycle events. The test did not restart containers or disconnect Docker.

## 0.42 preview

The 22 MCP tools now include profile management, multi-service Compose staging and drift tracking. Settings, environment variables and declaration layers can be filtered by the same container ID. File IDs connect declarations across services without exposing local paths. History includes the approved values and changes to tracking. A batch restore covers every member.

Live reads found 274 environment declarations and six Compose input references. Two services had overrides outside the accepted source directories. Their coverage remains partial. The MCP acceptance client also checks that a declined two-service request shows the exact targets and staged values when two suitable services are available.

## 0.41 preview

The optional **homelab** stdio MCP server connects Codex to the existing per-user collector. It offers 17 scoped tools for live inspection, maintenance and backup checks, local model reviews, acknowledgment and signed single-target changes. It adds no network listener. The live MCP acceptance client declines the confirmation prompt and checks replay rejection. The desktop works without the SDK.

Environment now traces Compose input names to their consumers and shows whether the observed declaration requires a value. Check a selected local file or export a blank, commented input template for one service. No expressions are evaluated. Deployment inputs remain unverified.

An isolated MCP client changed its own scan interval from 60 to 65 seconds, verified the effective value, restored the receipt and verified 60 again. The installed collector stayed at revision 2. Live checks saw 36 running containers, 81 up monitors and two Docker health checks with no probe. AWAC deferred a requested local review. The last encrypted archive matched six tracked sections. The current 50-archive limit prevents creating another one.

## 0.40 preview

Inventory groups components by type and source. Search across the inventory from the group list or narrow the open group. Processes, services, scheduled tasks, containers and monitors show fields specific to the selection. Saved views and full component search remain available. The grouping uses the current snapshot and adds no background polling.

## 0.39 preview

Media apps and Verification now show application health separately from Docker probes and Kuma monitors. Health & jobs highlights reported problems and keeps raw messages and URLs out of check results and change plans. The live review found indexer status warnings in Lidarr and Prowlarr. Sonarr and Radarr returned empty lists.

Release limits includes Usenet retention in days. Existing age and size receipts preserve current retention. Isolated checks covered a changed health report before write, new errors after write, rollback, unresolved recovery and older receipts. Live checks used reads and previews only.

## 0.38 preview

Backups shows current usage and both limits. Choose Limits to preview a change without editing the scan schedule. Defaults stay at 50 files and 256 MiB. Lowering a limit keeps existing archives. New managed backups stop at either limit. The encrypted length is checked before writing.

In an isolated installation, creating and restoring an encrypted backup succeeded. A smaller byte budget prevented the output file from being created. A separate fixture retained all 51 archives through limit changes and a restore from History.

For current scheduler incidents with a matched run, Last seen refers to the last event of that run. Inspect shows the Windows message for a Win32 HRESULT. Timeline keeps the original decimal value in the result tooltip. An error description does not identify the failing file or establish root cause.

## 0.37 preview

Environment compares image defaults, file declarations and Docker creation values. Search for **Overrides image** and select **Edit draft** to copy a supported image value into a single key. This creates a proposed literal pin. Deployment stays with the stack owner.

A live read covered 36 containers using 34 image IDs. Of 351 keys present in both an image and its container, 19 readable values matched and one differed. The other 331 remained masked. Two external Compose overrides still have partial coverage. Matching values alone cannot identify which source supplied them.

## 0.36 preview

With the installed dashboard visible, 125 one-second samples across routine monitoring on 24 logical processors measured 1.04% average machine CPU for the app and observed children. Median was 0.52%, P95 was 4.21% and peak was 9.06%. Dashboard working set was 136 MiB median, 146 MiB P95 and 146 MiB peak. The collector including observed children was 102 MiB median, 265 MiB P95 and 318 MiB peak. Short-lived processes can escape sampling. This was a routine sample, with no controlled idle, gaming or inference comparison.

Monitors starts with up to 24 hours of read-only Kuma history and resumes from a local checkpoint. The collector reads up to 120,000 recent records. The chart shows status for checks without latency. Earlier failures stay in history.

Task Scheduler reads stop at the last matching record ID and timestamp. Timeline focuses on one run with an optional Needs review filter. Operations → Collectors shows duration and labels cached network observations.

In Settings, choose Homelab Visualizer to set a minimum gap between routine network inventories. Zero preserves the existing schedule. Other collectors keep their normal intervals. Older releases can read the original monitoring and alert fields.

The portable preview identified a sync hold with a pipe read timeout and a blocked WUD preflight. Neither service was changed. A two-service Compose preview was reviewed without saving. Performance under sustained gaming and inference workloads remains unverified.

## 0.35 preview

Compose → Bulk edit accepts a saved profile or a single variable for one to eight selected services. Compare proposed changes with staged settings and Docker values. The editor preserves unrelated overrides, shows skipped fields and excludes changed sources. Approval saves local drafts only.

Environment → Inspect → Usage connects variables to possible project inputs and other declarations in the same env file. Press Enter on a link to focus the related variable. The collector recognizes multiple braced input names in a single value. It leaves the actual source unverified.

Offline verification covered project isolation, draft merging, atomic rollback and input masking. The historical inventory contained 561 variable rows and no reference lists. Reference navigation logic was checked with fixtures. Desktop interaction, installation and live acceptance remain pending.

## 0.34 preview

Monitors shows observed Kuma checks below the latency line. Hover over a marker to read the result and time. The selected range shows the number of successful checks and P95 response time. Gaps stay blank.

In Incidents, choose Open only or inspect a failure to review earlier occurrences, recent changes and related incidents. Possible Docker targets require a single current route. A disagreement between the Docker probe and Kuma remains visible. The local AI brief uses the same evidence.

Enable session alerts to mute individual checks for 15 minutes, one hour or four hours. A fresh observation is required for a reminder after a mute. Selecting a notification for one incident opens its row.

Offline checks covered notification decisions and chart hover selection. Historical replay identified 19 possible alias routes and eight possible proxy routes in one saved snapshot. Installation, desktop interactions, Windows notification delivery and live acceptance remain unverified for this version.

## 0.33 preview

Tracking previews and new receipts show the saved baseline before and after adoption or removal. The app verifies the receipt and baseline together before committing. Review a changed application or sign-in task identity before editing its tracked settings.

Settings and Environment can open the selected target's History. A current restore receipt remains available after more than 50 unrelated changes. The preview still checks the original fingerprint and reads the current target. Blocked media settings link to the related indexer history.

Live acceptance now compares scoped history with the global receipt list. Installation, live acceptance, desktop interactions and production writes remain unverified for this version.

## 0.32 preview

Open a container in Environment and choose Files. Compare a local .env file with Docker, filter the results by key or reference, or save blank assignments for the filtered keys. Read-only containers support comparison. Loading approved choices into a Compose draft still requires one identified target and a separate review before saving.

Backups shows integrity, last check time and settings differences separately. Enter opens the per-section comparison and evidence. Archive checks compare monitoring and alert revisions, change receipts, profiles, views and connection versions. An older encrypted workspace archive passed in-memory verification. This check did not restore the application or change the running installation.

Native interaction checks and live acceptance remain pending for this preview.

## 0.31 preview

Settings opens by owner. Search goes straight to fields. Needs review lists fields with missing evidence or changes to check. Container settings include RAM alerts and the latest collector reading. Windows environment previews show which scope supplies a new session's value and block edits when the source cannot be verified.

Environment can locate simple Compose inputs by name while keeping values and fallback text masked. The configuration brief counts references for the selected container and links to Compare files. No extra model call is required.

Installation, native window interactions and live collector comparisons remain pending for this preview. Compose deployment is still controlled by the stack owner.

## 0.30.1 preview

Topology groups busy branches and filters direct links to the selected group. An offline check grouped 941 host links from a saved snapshot into eight branches and verified the membership count for each. The CLI can read scoped chart samples. Live acceptance now compares chart data with the collector's host, Docker and available heartbeat observations. These live comparisons and window interactions are still pending.

## 0.30 preview

Overview and Containers share four chart ranges and a synchronized time cursor. Monitors shows observed Kuma latency and failed checks for the selected monitor. History starts at upgrade for heartbeats. OxyPlot 2.2.0 runs inside the Windows Forms dashboard. Its two .NET Framework libraries and license are bundled. No browser or additional service is required.

The component summary prioritizes open issues and measurements for the selected component type. Activity keeps the sequence of changes, incidents and acknowledgments separate from raw fields. AI briefs initially show up to five observations for the chosen topic. Full evidence remains available. A current and unambiguous route can connect a Kuma check with a possible Docker probe. Nearby configuration changes are evidence to investigate.

The desktop compiled. Offscreen chart rendering used saved host samples and separate isolated latency cases. Inventory and AI checks covered lookup scope, duplicate heartbeats, missing readings, ambiguous targets and time bounds. Interactive window checks, deployment, live history collection and resource measurements for this version are pending. Prior measurements below refer to earlier builds.

## 0.29 changes and verification

Sonarr, Radarr and Lidarr expose stored release size and Usenet age limits through Media apps and Settings. Each installation reported no size cap and no delay. The native Sonarr preview compared a one-minute delay with the stored value. CLI previews covered an 8192 MB proposal for all three apps. All were discarded. Isolated checks exercised signed changes, recovery, rollback and rejection of stale approvals across the shared indexer configuration. No live indexer write or download was requested.

The native backup tab checked two different Sonarr copies. All 16 scheduled archives across Sonarr, Radarr, Lidarr and Prowlarr passed the selected-copy checks via the CLI. SQLite, configuration and ZIP failures were exercised on isolated inputs. These checks establish evidence of readability and internal consistency only. A full application restore remains untested.

## 0.28 changes and verification

Ctrl+P searches local component names, settings, variables and views. The native container inspector links to settings and environment entries using the exact Docker instance. The registry identified 27 media and 22 Compose fields with container bindings. Selecting Radarr showed only its seven fields. The RSS editor opened with the recorded 120-minute interval and was canceled.

Environment grouped 731 entries under 37 owners. The 16 partial entries came from two services with paths outside the permitted roots. These are coverage gaps. They do not establish configuration drift. Testing covered opening both owner and variable lists, returning to the summary, comparing files, finding a collapsed key while keeping its value masked and opening settings from a container. No service settings or approval records changed.

## 0.27 changes and verification

Settings identifies stored and effective values. Windows preferences use readable labels and retain exact variable search. Startup shows delays in minutes. The Windows and Startup pages can check the installed administrator broker and offer a timed session. The installed copy matched the pinned hash and was offline. The UAC launch and privileged changes were not exercised.

Approval previews compare changed fields. History can rebuild eligible reversals from local receipts and current observations. The isolated restore of the two real monitoring receipts offered only the latest revision. Both the desktop and CLI previewed a return to 65 seconds. The installed scan interval stayed at 60 seconds.

Jellyfin reported version 12.4.0. The native review displayed six stored settings, and the local tracking preview was canceled. No Jellyfin preferences were changed. Media writes, startup changes and live deployment of Compose drafts remain outside this verification.

## 0.26 changes and verification

The Windows dashboard shows open incidents below host trends. Summary separates the immediate state from connections, file provenance and task timelines. Settings shows one effective value per row. Source retains the underlying representations. The package omits the earlier HTML, JavaScript client and stylesheet. The collector returns JSON 404 responses on the old UI routes. The graph module still runs locally on demand.

Portable checks covered inspection of a real scheduler hold, service navigation, masked environment values, media jobs and Compose comparisons. Of 14 eligible services, ten had creation hashes matching earlier settings, one matched all compared fields and three could not be verified. A historical match does not establish current limits or authorize deployment. The Prowlarr test exported only the selected timezone in the override and two current preferences in the template. No live change was staged or applied.

Windows notifications are off by default. The scope, mute and test controls were exercised in a portable session. Delivery of a natural incident and recovery remains unverified. The Windows administrator broker was offline. Seerr and qBittorrent had no active application connections. Runtime Compose deployment remains with the stack owner.

## 0.25 changes and verification

Windows now supports impact traces, scoped graph exports, saved inventory views, local notes, Compose profiles and selective environment imports. Optional local analysis reuses the topology module through Node.js on demand. No browser is launched.

The live private model network had two direct and three indirect candidates, all conditional. A two-hop path showed both source timestamps. A native anonymous JSON export contained three components and two links without the original names or paths. The helper exited after the request. In an isolated installation, a saved health filter reopened the matching Radarr row, Escape reset inventory and a derived project profile loaded both an inherited and an explicit override into an unsaved draft. The example file passed the local parser with only the supported time zone eligible for that service. No live overrides were staged.

## 0.24 changes and verification

Topology and Operations are native dashboard pages. AI brief, environment file comparison and multi-service staging use Windows controls. The build no longer downloads or packages WebView2. Older releases remain eligible for verified rollback. Names and units are formatted for display. Search still accepts original names.

Checked a live network hop, return navigation, exact container lookup, task results, unavailable broker, maintenance evidence and time zone comparison. Previewed two Compose overrides for Radarr and Sonarr then backed out. The portable journal stayed empty. Verified portable rollback, reactivation and removal. The local gateway deferred an inference during testing. The evidence viewer and bounded RAM proposal validation work independently of gateway availability.

Native coverage still excludes some earlier client features including trace simulation, graph export, saved filters and profile import. The collector remains local. There is no automatic service deployment.

## 0.23 changes and verification

Native Environment combines runtime evidence with file precedence and Windows scope. Inspect shows source order, coverage and exact-key and owner filters. Compose and its editor now offer a read-only Check impact action. Unsupported stacks show their limitations. The comparison cannot deploy changes.

A live scan returned 731 scoped variables, including 22 draftable Docker preferences and eight Windows preferences. Three machine preferences allowed tracking only while the broker was offline. Sixteen rows had partial coverage across two containers whose recorded overlays were outside the reader's allowed roots. One overlay was inaccessible to the current account and the other was missing. No ownership or access rules were changed.

Verified a Radarr lookup, cancellation, Windows details and an 18-row exact TZ search. The native comparison found a Compose hash mismatch. A separate unsaved UTC proposal through PowerShell changed only TZ in the model, with six siblings unchanged. Docker recorded two files and the deployment map listed eight. No receipt was created.

## 0.22.2 changes

The native table exposes up to 100 results at a time to Windows accessibility clients. Search and sorting cover the full inventory. Checked Next, Ctrl+Page Up and a search returning 94 of 1,686 components across pages. During automated inspection of Inventory and Topology, the previous installed dashboard peaked at 934 MiB of working set. The updated portable dashboard peaked at 142 MiB. These single-run process measurements exclude the separate collector and WebView2 processes. The two installations used different amounts of saved history.

## 0.22.1 changes

Inventory shows Docker mount names with their parent folders. Original paths remain searchable and visible in Inspect. Topology opens with the filter focused. Before the first live scan, the charts use the default sampling interval if none is available.

Resource check on 0.22 with Overview visible and no renderer or UI inspection attached, over 81.5 seconds on 24 logical processors, measured 0.0056% average host CPU for the dashboard alone. Private working set was 49.9 MiB median and 71.1 MiB peak. Automated accessibility inspection can impose much higher CPU costs. This sample excludes the collector.

## 0.22 changes

Ctrl+K searches a single native registry of monitoring, Windows, sign-in, media and Compose settings. Use Review to filter drift and unavailable evidence. Media schedules, backups and protected connection entry are native. Signed review remains mandatory for writes. Compose remains draft-only.

The dashboard copies verified service addresses. Advanced tools render locally in an on-demand WebView2 window with external navigation blocked. The standalone browser launcher has been removed. Windows task and folder labels are formatted for display while original identifiers remain available for inspection and matching.

Checked the live map in an isolated installation. Six renderer processes were associated with the tool while open and none remained after closing. This count describes one workstation. Checked media jobs and a blank local credential form without submitting credentials.

## 0.21.1 changes and verification

Fixed a focus conflict that could interrupt the Environment shortcut when leaving a filtered container table. Checked the direct transition from Radarr to its masked keys and the local TZ draft. Use 0.21.1 in place of 0.21.

On this workstation the 0.21 desktop window used a median 45 MiB of private working set and averaged 0.007% of machine CPU during a 75-second sample. The collector and observed children used a median 48 MiB, peaked at 132 MiB and averaged 0.55% CPU. The sample included API checks. Short-lived processes may escape sampling. These results describe one session.

## 0.21 changes and verification

Start opens a single native Windows Forms dashboard. Overview and Containers plot real host and per-container samples with the Windows chart library. Common inventory, incident, environment, preference, history, verification and backup actions run natively. Advanced views open the existing web tools on demand. The native process stops polling when minimized and exits when closed. The collector continues and serializes the three PowerShell inventory jobs.

Checked filtering, container trends, environment navigation and a monitoring preview with cancellation. Browser checks opened the topology, operations, environment comparison, brief, media jobs and bulk editor directly. All 62 Python tests and six Node tests passed. No managed runtime configuration changed during these checks.

qBittorrent now shows stored limits. Its API and Seerr need separate operator-provided keys for live editing. Only isolated adapter tests exercised transfer writes and recovery. Runtime Compose deployment remains gated.

## Previous 0.20 changes and verification

Overview → Resources compares sampled use and Docker limits, including containers with no explicit cap. The live scan found 22 capped containers and 14 uncapped. One 12 GiB cap exceeded the 9.706 GiB denominator Docker reported. Alerts use the reported percentage and bind to a container ID and configured cap. Diagnostic exports include coverage and policy counts.

One of 11 supported Compose services matched the current project hash. Earlier limits reproduced six labels. Including older names or network aliases reproduced the remaining four. This evidence leaves the current differences visible. No deployment history is inferred.

Desktop and narrow Chromium checks covered sorting, filtering, navigation, alert approval and restoration in an isolated database. The installed alert settings remain unchanged. All 61 Python and six Node checks passed, including cap drift, identity replacement, missing samples and history comparison with private fields excluded.

## Previous 0.19 changes and verification

Compose → Review recreation compares Docker with the mapped project and tests proposed preferences against the full merged model on two supported JSON stacks. Downloadable reviews include a scoped handoff for the owner. The app cannot recreate a running service. Staging approvals now include the deployment map inputs. Review existing staged overrides again.

Live mapping found four matching file lists, seven with additional mapped layers and three different chains. Eleven services supported full model comparison. The proposed preference changes left their sibling definitions unchanged. The selected runtime fields matched apart from ten differing Compose configuration hashes. The cause remains unverified. Three YAML projects retained owner review only.

Desktop and narrow Chromium checks covered Radarr, maintenance evidence, download, invalidation on edit, staging preview and the Open WebUI restriction. All 59 Python and six Node checks passed. Tests cover errors containing private data, an unrelated merged change and an owner file change after preview. No deployment or image pull was performed.

## Previous 0.18 changes and verification

Settings → Media apps → Jobs and backups shows native schedules, backup history and eligible RSS interval controls. Separate revisions track RSS and display preferences. Media writes now accept HTTP 202 and still require readback. A conflict detected before writing cancels the operation without attempting reversal.

Live reads showed 42 jobs and 16 scheduled backup records across Sonarr, Radarr, Lidarr and Prowlarr. The first three reported matching configured and scheduled intervals of 120, 120 and 15 minutes. Verification checked the latest archive per app. All four passed the size, required entry and ZIP CRC checks. Their contents were never restored.

Desktop and 390 px Chromium checks covered the media list, Sonarr preview, editing after preview, archive evidence, switching sections and read-only Prowlarr jobs. All 58 Python and six Node checks passed. Isolated tests covered accepted responses, scheduler disagreement, rollback, concurrent edits and ZIP corruption. No live media setting was changed. qBittorrent returned HTTP 403 on its local Web API. Its settings remain unavailable.

## Previous 0.17 changes and verification

Settings → Compose → Bulk edit supports explicitly selected services with a shared non-secret preference. Preview staging and restoration separately. Each approval covers the full set of local changes. Running containers stay under their stack owner.

Chromium checks used real Docker bindings and an isolated registry. Eleven services exposed a supported time zone. Selection, editing the selection, approval, receipts and restoration worked for Radarr and Sonarr. The suite covers duplicate selection, a changed second image, transaction rollback and replay. No live service or deployment file was modified.

## Previous 0.16 changes and verification

Operations → Maintenance review checks coordinator evidence, AWAC gates and local recovery files on demand. Compose previews show the WUD policy and V19 baseline comparison. A changed policy invalidates pending approvals. Older staged overrides need a fresh review.

The live review found 33 policy entries and five journal attempts. The four latest receipts matched the running images, previous image tags and archive checksums. No workload restore was attempted. The observed AWAC-Mobile-Web task matched the V19 wait rule. Two HEVC requests labeled OpenCode acceptance remained in place. Their ownership and continued need are unverified.

Chromium checks covered desktop and 390 px layouts, task and container links, filtering and a Radarr staging preview. All 53 Python and six Node checks passed, including mismatched receipts, archive corruption, read limits and policy changes between preview and approval.

## Previous 0.15 changes and verification

Operations → Scheduled tasks combines Windows definitions and event evidence, with filters for upcoming, missed, sign-in and other runs. An optional broker read returned all seven restricted maintenance schedules on this host. WhisperSubs Kuma Maintenance had a one-minute trigger and its latest result was 0x00000001. The reason for its sync timeouts remains unknown.

Settings → Startup supports the next sign-in flag on two named tasks. User and administrator inspection agreed on both task fingerprints. The running Steam task stayed read-only. JetBrains Toolbox was disabled and an enable preview was reviewed without applying it. The broker rejected a stale binding and an unsupported key. Chromium checks covered desktop and 390 px layouts, filtering, evidence links and approval previews. All 51 Python and six Node checks passed. Task writes and reversal were tested with isolated adapter responses. Real task writes, sign-in execution and reboot acceptance remain unverified.

## Previous 0.14 changes and verification

Environment → Compose vs Docker compares supported declarations with the environment Docker recorded at creation. Coverage gaps lists skipped references per consumer. The local assistant can prioritize those observations and link to the filtered registry. It receives counts only for this part of the review.

Live Chromium checks covered both views at desktop and 390 px widths, filtering by service, selecting a key across scopes, opening source paths and returning from an AWAC-ranked Radarr brief. The observed 19 declarations across 12 containers matched. Two overrides outside the configured roots remained unread. A match cannot establish which input supplied the runtime value. The app does not recreate containers.

The installed 0.13 upgrade passed 118 checks with two unknown Docker probes, and the in-app encrypted backup passed an independent restore. Both monitoring receipts were preserved. Revision 2 kept the 60-second interval.

## Previous 0.13 changes and verification

Ctrl+K opens individual settings sections, operations dashboards, application preferences, container environments and key consumers. Chromium checks covered keyboard selection and a 390 px viewport.

Media apps reads Seerr discovery preferences on the verified loopback service. An operator can connect an existing API key with a time limit and Windows account protection. The live 3.5.2 service returned public preferences. Authenticated edits, connection expiry and rollback were tested in isolation. The live instance remains disconnected.

Settings → Recovery creates protected visualizer backups and checks SQLite integrity in memory. A portable upgrade from 0.12.1 passed all 47 Python and six Node tests and live acceptance with 14 current collectors. The encrypted copy restored into a separate directory. A damaged copy and an out-of-folder request were rejected. Rolling the portable app back to 0.12.1 and forward again retained verification history. This check covers the visualizer database only.

## Previous 0.12.1 changes and verification

Task verification shows redacted sync holds alongside matching WhisperSubs scheduler runs. Diagnostics include a count and latest timestamp. Local briefs include scoped scheduler and maintenance report counts. No AWAC code or state was modified by the visualizer.

All 45 Python and six Node tests passed. Chromium showed nine retained time-triggered runs overlapping nine pipe read timeouts in a live sample. The resident local model ranked that evidence through the AWAC gateway. This does not establish which interface timed out or why WUD maintenance waits expired. No remediation ran.

The installed 0.12 release passed 118 of 120 live checks. Two containers had no Docker health probe. All 14 collectors were current. The encrypted backup passed an isolated restore. Existing production monitoring revision 2 remained at 60 seconds with host alerts off.

## Previous 0.12 changes and verification

- Environment → Compare .env imports explicitly selected supported literals into one service draft. Compose deployment remains with the stack owner.
- Settings → Monitoring adds optional host CPU and memory alerts, consecutive sample counts and separate clearing thresholds. Both alerts start disabled. Older versions ignore these fields. A new revision written by an older version will have both alerts disabled on upgrade.
- Operations → Service reliability lists sample coverage and ratios by Docker ID. Possible Kuma matches are separate, contextual links. Verification v2 includes the observed monitor hostname hash, protocol and port. Older reports require a rerun.
- All 43 Python and six Node tests passed. Chromium checks at desktop and 390 px covered selective import, redaction, downloads, monitoring approval and rollback, service filtering and navigation to monitor evidence. A live scan identified 19 shared-network alias matches and nine proxy matches. Two host-address checks remained unlinked.
- An isolated upgrade from 0.11 opened a memory incident using a live Windows sample. Diagnostics confirmed file and database integrity. Rolling back the application to 0.11 and upgrading again preserved the threshold. Disabling the threshold closed the incident with the reason recorded. Portable uninstallation retained the database.
- Production changes to applications, Windows preferences and Compose workloads remain untested. Reliability history starts on upgrade. Unknown coverage and gaps are excluded from the score. Longer observation, reboot, recovery and workload acceptance remain open.

## Previous 0.11 changes and verification

Settings now supports staged Compose overrides with explicit approvals, source checks and rollback. Profiles support shared defaults and project overrides. Operations includes live verification and separate scheduler evidence. WUD automatic reports are linked to the tasks named in recognized maintenance waits.

- The portable candidate passed 39 Python tests and five Node tests. An upgrade from 0.10 preserved a saved profile and staged Radarr override through a rollback to 0.10 and an upgrade back to 0.11. Clearing the override and uninstalling succeeded. The prior release cannot manage the new local records.
- A live sample found 14 eligible Compose targets. Docker Compose 5.7.1 validated the standalone override. Chromium on desktop and at 390 pixels verified the service-only export, profile inheritance, unsupported key handling, receipts, task navigation and verification filters.
- Verification found 19 installed files matching the manifest. All three local checks, 34 Docker health checks and 81 Kuma heartbeats passed. Two Docker containers lacked health probes. Counts reflect the sample.
- The eight latest WUD automatic reports showed preflight waits expiring. Time-triggered WhisperSubs maintenance actions also returned a nonzero result. This does not establish a root cause. Neither coordinator nor AWAC was modified. The default account can read some task events without visibility into their definitions.
- Staging is local. Live Compose deployment, service restarts, reboot acceptance, application-specific recovery and Windows or media production writes remain unverified.

## Previous 0.10 changes and verification

Installed on December 13 with per-user logon startup retained. All 35 release checksums matched. All 33 Python and five Node tests passed. The installed live check matched 36 Docker IDs, 81 Kuma monitors, one resident model, eight supported Windows preferences, four compatible media apps and 14 collectors. Unauthorized inventory access returned 401. Installed Chromium opened a populated dashboard in 145 ms. Cold launch and sign-in timings remain unmeasured.

### Approved live monitoring change

The owner approved the forward and rollback fingerprints together. Saved and effective values matched at each step. Revision 1 moved the interval from 60 to 65 seconds and the scan took 4.183 seconds. Revision 2 restored 60 seconds and the scan took 3.990 seconds. The low-space threshold stayed at 10%. Docker and monitor IDs, model residency, supported Windows observations, app configuration fingerprints, proxy and DNS fingerprints matched before, during and after the change. The installed History showed both receipts. A current-user DPAPI backup restored to isolated storage passed SQLite integrity validation with revision 2 and all 14 collector snapshots.

### Resource sample

On this 24-logical-CPU host, 78 one-second Windows counter samples during normal use gave the following results. CPU is a percentage of total machine capacity. Host CPU includes unrelated activity.

| Metric | Mean | Median | P95 | Peak |
|---|---:|---:|---:|---:|
| Host CPU | 13.941% | 12.103% | 27.703% | 34.025% |
| Backend CPU | 0.010% | 0% | 0.064% | 0.254% |
| Backend working set | 53.82 MiB | 52.99 MiB | 55.04 MiB | 55.04 MiB |

Short-lived children can escape one-second sampling. A separate full scan in an isolated Windows job with an in-memory database covered 24 processes, including the test process. It collected 14 sources in 4.24 seconds and used 8.31 CPU seconds, or 8.16% of machine capacity during the scan. At one scan per minute this single observation projects to 0.58% CPU for scan work. It excludes external service costs, background event handling, browser work and inference. A controlled idle baseline, gaming and GPU measurements remain open.

### Collector and interface coverage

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
- Production write and rollback acceptance was outstanding for monitoring, Windows and media at 0.9. No production media application setting, service, container, DNS or AWAC policy was changed for testing. The broker is optional and session-only. Docker environment publication, bulk writes and cross-app rollback are unavailable.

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
