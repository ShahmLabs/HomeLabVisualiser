# Homelab Visualizer 0.11

Windows companion to AWAC. The collector reads infrastructure state. Settings offers reviewed changes to monitoring, selected Windows preferences and four media apps. AWAC retains control of workloads, model residency and interlocks. See [release notes and test evidence](RELEASE.md) and [phase status](progress.json).

## Run

Use Windows 11 with Python 3.13 on PATH, PowerShell 7 and Docker Desktop in their standard Program Files directories. From the extracted folder run:

    python.exe server.py

For per-user installation run .\Install.ps1 -WhatIf and then .\Install.ps1 in PowerShell 7. Open Homelab Visualizer from Start. The installer checks application files against SHA256SUMS when present and records hashes, runtime, shortcut and installation scope in installation.json. The bundled hashes detect accidental changes. They do not authenticate the publisher. New installation directories grant access to the installing user, SYSTEM and Administrators. Existing directories keep their permissions. Installation registers no firewall rule or system service. Add -StartAtLogon for a per-user background shortcut in Startup. This requires a signed-in desktop session. Reopening Start connects to the same collector. Closing the browser leaves collection running.

Run .\Configure.ps1 -Start to start the installed collector without opening a browser. Use .\Configure.ps1 -Stop before switching releases. A foreground server also accepts Ctrl+C. The new installer checks the instance lock. Stop older consoles manually. Logon startup follows compatible releases and is removed when rolling back to a foreground-only version. Re-enable it with Install.ps1 -StartAtLogon after upgrading again.

Run .\Update.ps1 from the new extracted package. Run .\Update.ps1 -Rollback to switch the shortcut back to the prior verified release. This changes code only. Create an encrypted backup before upgrading. For versions before 0.5, run the old uninstaller first to remove the untracked app and shortcut. Run .\Uninstall.ps1 to remove unmodified owned files and keep the inventory. Install, Update and Uninstall support -WhatIf. Add -Portable consistently to keep installation, data and the shortcut in the package's portable subfolder. Update portable installations by extracting the new package into the same folder.

Run .\Export-Diagnostics.ps1 -OutputPath .\report.json with a new output filename for runtime versions, database size, SQLite quick check, last successful collector times, aggregate counts and settings revision. Use -Portable for portable installations. This report also checks the installed file hashes and counts stored events. It omits component names, inventory paths, operator notes and logs.

## Backup and recovery

Run .\Backup.ps1 -Path .\inventory.dpapi from a private directory with space for a new file. Use a full script path if the package is elsewhere. The visualizer may stay running. SQLite copies a consistent snapshot including the settings journal, views and monitoring data. The script checks integrity and encrypts the copy with current-user Windows DPAPI. The database budget is 128 MiB. Keep the corresponding release ZIP. A DPAPI archive depends on the original Windows user profile and its keys.

Run .\Backup.ps1 -Path .\inventory.dpapi -RestoreDirectory .\recovery to decrypt and validate in a new isolated directory. For actual restoration, stop the collector and preserve the entire current data folder first. Reinstall the corresponding release in a fresh data directory, copy the validated inventory.sqlite there before first launch and start the collector. Never combine restored databases with old WAL or SHM files. Check Settings and collector coverage after restart.

## Navigation

Overview opens on host utilization, free disk space and containers. Select a disk or service for evidence and dependencies. Sort by status, CPU or memory. Env filters the registry to that container. Open follows a configured HTTPS route in a new tab when the proxy, Docker and local DNS evidence agree. A configured route does not establish availability. Host is the initial focus for impact, map, brief and selection exports.

Search by name, address, image, mount or environment key. Select a node to navigate incoming and outgoing links. The diagram previews six neighbors per side, with paged links below. Select an environment key to filter consumers. Trace dependents simulates loss or degradation without live changes. Expand a result to see one shortest recorded path and its evidence. The count includes resources as well as services. Conditional paths include drive letters inferred from file names, mounts, network membership, startup conditions and possible remaining replicas. Drive letters can traverse junctions and volume mount points. The simulation excludes stale links, parent process history, matching port numbers and group membership. The proposed maintenance order follows recorded dependencies and is withheld on cycles. It cannot establish actual outage impact, traffic, failover or readiness. A running task or container does not establish application health.

## Explore map

Use Explore map to inspect one neighborhood, follow incoming or outgoing links for two hops, or view proxy targets, Compose stacks and Docker networks together. Select a group to expand it. Large groups show up to 40 members at a time. Filter by component or stack name to narrow the set. Select a component to focus it, then Inspect to return to its evidence. The stack view shows only proxies-to and network membership links. Colored line patterns distinguish observed, configured and correlated links. They do not indicate active traffic.

Drag the background to pan or drag a node to reposition it for this session. Scroll to zoom, click the minimap to recenter, or use Fit. Arrow keys pan when the map has focus. Tab and Enter activate a node. Reset layout clears manual positions.

## Export the current graph

Filter inventory by type, state and collector in addition to text. Export captures the current selection and direct neighbors, the filtered inventory, or all components. Only links with both endpoints in scope are included. GraphML, Mermaid, standalone HTML, Markdown and JSON exports use generated IDs. Names are omitted by default. Graph structure, component types and observed states can still be identifying. The separate full monitoring JSON option includes internal names, configuration evidence, event history and metrics. Scope and data are frozen when the export dialog opens.

## Monitoring

Overview → WUD and Operations → WUD registry report read the coordinator's registry-status.json under D:/Docker/Maintenance/WUD-Custom-Updates. The report is normally generated twice a day. A file older than 14 hours is marked stale. The modification time and collector time are separate. Changes count digest and source differences only. Review also includes unverified provenance, failed checks and unrecognized results. Name matches can point to a replacement container. The report cannot establish pending update counts or authorize deployment. No WUD login, registry check or update is initiated.

Host shows Windows CPU and physical memory from CIM. Kuma lists existing monitors and links them to parent groups. A fixed Docker exec command runs a read-only Node SQLite query inside local-uptime-kuma against /app/data/kuma.db. It needs the local Node SQLite module and the matching monitor and heartbeat schema. It reads monitor names, IDs, groups, types, intervals, active flags, latest status, sample time and ping. No new health checks are issued. For HTTP and TCP checks, the in-container reader parses the configured target and returns only a hostname hash, protocol and port alongside monitor metadata. URLs, paths, query strings and credentials stay inside Kuma. A heartbeat older than two intervals or more than 60 seconds in the future is marked stale. Only a current UP sample resolves a DOWN incident. Group membership does not imply dependency or target ownership.

Endpoint matches use an exact hostname hash on a shared Docker network or a configured proxy hostname and listener port. Ambiguous matches and push checks remain unlinked. Container pages also list possible checks through a unique proxy upstream. These matches are correlations, excluded from outage simulation. They cannot verify the destination of earlier checks. Live verification v2 invalidates results when the observed hostname, port or protocol changes. Path changes are outside this check.

The Stats collector samples Docker CPU, memory, network and block I/O independently of container discovery. CPU can exceed 100% across cores. Memory percentage is relative to the container limit. Network and block counters are cumulative. CPU and memory samples are kept for 24 hours. Charts show the last hour, scaled separately to each peak. Gaps are left blank. Restart counts and start times come from Docker inspect.

The incident list groups repeated unhealthy checks, disk free space below the configured threshold (default 10%), and collector failures. A healthy check, sufficient space or successful collection closes the corresponding incident. Missing checks and failed scans leave the last symptom unresolved. Disappearance after successful discovery closes an incident without claiming recovery. Only the latest five closed records are shown alongside open incidents. JSON includes up to 200 closed records plus open incidents. Acknowledgment records operator review and leaves the symptom open. Desktop alerts are opt-in per tab, group new and recovered incidents by source and suppress repeated notifications during the selected cooldown. Mute suppresses notifications for an hour. Browser permissions, tab suspension and timer throttling can prevent delivery. There is no automated remediation.

Health history shows the fraction of passing Docker and Kuma observations with equal sample weights. Missing checks, stale samples and maintenance are excluded. This is not elapsed-time availability. Seven days of hourly summaries support six-hour linear estimates for memory percentage and disk usage. Estimates need 24 completed hours, a recent last bucket and at least 80% coverage. Excessive residual spread and out-of-range estimates are suppressed. Twice the sample standard deviation of residuals describes variation, not a calibrated prediction interval.

Use Operations for full-screen health, storage, workload and filtered dashboards. The matrix maps up to 60 containers to networks, images and mounts. Ctrl+K searches commands, components, saved filters and operator notes. Store no secrets in notes. Views remain in local SQLite and encrypted backups and are excluded from topology exports and AI.

A separate Docker events client follows lifecycle and health changes. It requests up to five minutes of replay, deduplicates by timestamp, container ID and action, retains 500 entries and serves the latest 50. Event-triggered Docker refreshes reuse the other collectors' original observations. The engine's own buffer can lose events. Full scans continue after gaps. The activity panel polls each second while visible.

Operations → Live verification checks the installed files against the local installation manifest, runs SQLite quick_check, compares the saved monitoring revision with the latest scan and reads fresh Docker and Kuma results. It does not trigger health probes. The database stores ten reports. The latest is shown with its check version and time. Results expire after 15 minutes. Replaced containers, changed health states, unavailable collectors and changed installation or monitoring fingerprints require another check. Valid results apply only to the named observation. An unknown Docker probe, a green heartbeat and an application transaction are different kinds of evidence.

## Data and trust boundary

The local process queries the desktop-linux Docker CLI, Windows services, tasks and logical disks and the installed AWAC win_pipe client through AWAC-Telemetry. Up to three probes run concurrently with subprocess deadlines of at most 20 seconds each and a default of 60 seconds between rounds. SQLite writes remain serialized. No remote scans or automatic inference. Missing sources show errors and retain last known data. The visible browser checks every two seconds with If-None-Match. An unchanged snapshot returns HTTP 304 without a body. Updated snapshots support gzip. Cached observations show as stale during startup. The collector retries after 15 seconds on an unexpected failure. Click the collector count for timing and coverage. Stale observations remain searchable. Check timestamps before relying on them.

GET /api/topology on the ephemeral IPv4 loopback port requires the launch bearer token. Returns sources keyed by collector with Unix observation time, nodes keyed by identity, directed edges from a to b, optional error class, and up to 200 recent lifecycle or state changes across sources. Windows and media settings are queried separately on demand. The token moves from the launch URL fragment to session storage. Use a trusted local browser and account. There is no protection against a compromised local account. Docker access uses the current user's privileges.

The SQLite WAL database in %LOCALAPPDATA%\HomelabVisualizer stores one successful snapshot per source and the bounded change log. Uninstall retains it. With the app stopped, back up the directory before upgrades. Restore the entire saved directory with the corresponding app version. Full exports and the database include internal names, paths, addresses and environment key names. Keep them private. Docker CLI output includes only exact approved non-secret environment choices. Other values stay inside Docker. Compose and .env parsers read local files in memory and retain recognized key names and value states only. Local SQLite is ACL-protected on new installs. It is not encrypted at rest.

## Network and proxy evidence

Open Proxy routes to trace a configured root location through its CoreDNS template, matching Docker port publications, certificate and upstream. The parser reads the single-label wildcard A templates in D:/Docker/private-dns/Corefile and generated numeric proxy_host files under D:/Docker/Volumes/nginx-proxy-manager/data/nginx. It does not evaluate arbitrary regular expressions or includes. Unsupported proxy files count against coverage. Public leaves are read only from custom_ssl/npm-<number>/fullchain.pem under that data directory. The date check warns within 30 days. It does not establish trust, hostname validity, the served certificate or live reachability. No outbound probes are used.

Mappings require matching Docker mounts and a unique alias or DNS name on a shared network. Host targets, unavailable sources and ambiguous matches remain unresolved. Select the collector count to see timestamps, errors and Windows TCP state totals. Filter by listener, interface or route to see binding scopes, process links, local addresses, active routes and counters. Interface throughput is a mean over successive observations when counters did not reset. Same-binding edges indicate matching addresses and ports only. Full exports include private network metadata.

## Windows automation and WSL

Filter by task and select a task to see its principal, triggers, timing, last scheduler result, run policy, executable actions and recognized script paths. Configured actions are separate from observed executions. The Events probe reads at most 500 recent matching Task Scheduler operational records per scan. It retains 2,000 records and shows up to six matching runs per task with durations and event IDs. Missing starts or completions leave incomplete evidence. A scheduler completion does not verify application success. A nonzero action result needs review against the program's own exit conventions. The collector never executes a discovered script or exports task arguments. Exports include principal names and paths.

Process identities include host, PID and creation time. Parent links require a strictly older process. Service links use the sampled service PID and exclude newer replacement processes. Process churn is omitted from the change log. Snapshot sampling can miss short runs. WSL discovery reads current-user registrations and the running list without starting distributions or entering them. The two PowerShell probes require a local execution policy that permits the scripts.

Operations → Task verification groups events by task and run instance. Time triggers, manual launches, startup and logon are separate evidence. An action is reported as returning zero only with matching action starts and successful finishes and a completed scheduler run. Execution entries can exist without access to task definitions. When available, a versioned result includes a fingerprint of observed registration metadata, action paths and indexed script hashes. A changed fingerprint invalidates that association. It cannot establish which bytes executed before collection. Loss of retained events closes an incident as expired evidence.

The WUD dashboard also reads up to eight automatic coordinator reports under V19-Automatic/Reports. It uses bounded filenames, timestamps, report hashes, selected outcome categories and two recognized wait targets. It does not return raw errors, approvals or commands. Open the coordinator to compare prior outcomes and inspect linked scheduler evidence. A reported timeout is historical. Confirm current ownership before any intervention.

## Storage and task evidence

Windows CIM supplies drive and partition mappings and logical disk throughput. Device IDs use hashes. A shared reported drive warrants review even if drive letters differ. The PhotoPrism backup collector lists up to 100 matching directory candidates beneath D:/Docker/Backups/PhotoPrism. Source association is inferred from the root name. Directory dates and section names cannot verify contents, integrity or restoration. Tailscale connection modes reflect the local status command. UDP bindings are grouped by address and sampled PID.

Scheduled script discovery permits literal local paths under D:/Docker/Automation, D:/Docker/Maintenance, D:/Docker/Compose, D:/Scripts and the AWAC installation. It skips linked paths and files over 256 KiB, inspects up to 64 direct scripts and 80 total, and follows one level of literal VBScript references. PowerShell AST summaries expose selected operation categories and try-block counts. Scripts are never invoked. Static references and same-hash candidates require review. No deletion is proposed.

## Environment registry

Search Windows machine, user and process keys, Docker container keys and Compose declarations. Select a key for its consumers across scopes. Sources are labeled files under D:/Docker/Compose, D:/Docker/private-dns and D:/Docker/rustdesk. Additional labeled overrides are permitted under D:/Docker/Maintenance/WUD-Custom-Updates and D:/Docker/Maintenance/Container-Renames/overrides. The parser accepts JSON, simple two-space YAML and bounded env_file references. It resolves relative paths from the first file's directory and rejects traversal and linked files.

Within the observed declarations, explicit environment entries take precedence over env_file entries, then later entries win. Highest observed means only the highest recognized declaration. Shell overrides, alternate project directories, resets, aliases, complex quoting and interpolation can change the result. Project .env candidates are excluded from blank templates unless a key has another source. Docker inspect shows the environment at container creation. Equality of masked values is unknown.

Select a container to export a blank template for the filtered keys or compare a UTF-8 .env file locally in the browser. Comparison is limited to 256 KiB and 512 simple entries. It checks empty and unset declarations and simple braced references within that draft. External references, cycles and duplicate keys are rejected. Select supported literal values to import into a service draft. Unselected keys keep their staged setting if one exists. Empty, unsupported, unset and referenced values remain comparison-only. The original file stays in the browser. Only supported choices can be submitted for preview or saved in a profile. Try the included .env.example. Comparison never publishes a file or recreates a container.

For containers with recognized TZ, LANG, S6_VERBOSITY or AIO_LOG_LEVEL choices, use Draft changes. Only exact, unique matches from the allowlist are visible. Choose values and review observed sources, precedence and possible interruption. The download contains explicitly selected keys and a comment identifying the container. It is a partial draft. Replacing an existing file with it can lose unrelated settings. Validate application support and ownership separately. The visualizer never publishes this draft.

### Compose overrides and profiles

Settings → Compose lists uniquely identified running services with supported choices and readable Compose files. Select Review, or use Env → Draft changes on a container. Inherit omits a key from the override. Select a value to pin it. The application compares the full proposed override with the staged revision, fingerprints the runtime identity, image ID, selected observations and labeled Compose sources, and checks the standalone JSON structure with Docker Compose. The check uses config with interpolation, env_file resolution, path resolution, normalization and whole-project consistency disabled. It never passes the underlying project files to Compose.

Preview staging and approve the exact fingerprint to store the override in local SQLite. A new check runs before writing. Download staged JSON rechecks the source and revision. Changed sources require review before export. Choose Load previous to review and restore the prior staged revision, or return all choices to Inherit to clear it. History tracks both operations. No deployment file, task, image or running container is modified. Verify the merged project, application semantics, maintenance locks and rollback readiness with the stack owner before a separate deployment.

Store up to 50 named sets of supported choices in Reusable profiles. A profile is either project-specific or available for explicit selection in any project. Save new creates an immutable entry. The base profile must exist in the same project or be shared. Explicit choices override inherited values. Removing a referenced base is blocked. Load values replaces this draft only and lists unsupported keys. Profile names are visible locally. Keep secrets out of them.

## Local assistant

Open Component brief to inspect the selected component, linked evidence, health, incidents, task or script observations and relevant metrics. Expand an evidence ID to see its source and suggested check. Choose a focus, gateway and already resident 4B model for an optional review. The selectable gateways are AWAC loopback and its HTTPS endpoint. The local catalog comes from /api/tags and /api/ps. No model tag is assumed. Missing AI does not prevent monitoring or settings edits.

Inference receives bounded facts from a fixed vocabulary and numeric observations. No names, raw files, logs, user notes or arbitrary prompts are forwarded. The chosen model name is required for routing. The assistant returns validated evidence IDs and optionally an integer polling suggestion. The browser shows the corresponding deterministic checks. Suggestions require a separate preview and approval. The model has no tools for executing commands, managing residency or applying changes. One request runs at a time. A 64-entry cache expires after ten minutes. Rank again bypasses it. Catalog reads use three-second socket timeouts and chat uses 25 seconds. Review is deferred on contention or unavailable admission. Placement changes cause rejection.

## Local settings

Host CPU and memory alerts use Windows samples. Set cpuPercent or memoryPercent to 1–100 to enable one. Both default to 0 (off). highSamples controls the consecutive readings needed (1–10, default 3). A failed or stale collection breaks a pending streak. An open alert remains until usage falls below the threshold minus five percentage points, with a minimum clearing threshold of 1%. For example, 85% opens after three high samples by default and clears below 80%. The host chart shows pending counts and active thresholds. CPU and memory share one incident on the host. Windows desktop alerts follow the existing per-tab preference.

The monitoring revision includes both the original settings and the alert settings. Older API clients sending only pollSeconds and diskFreePercent leave the active alert settings unchanged. Releases before 0.12 ignore the extra table. If you save a new revision using an older release, the new revision defaults to alerts off on the next upgrade.

Open Settings to edit seconds between scans (30–600) or the low disk threshold (1–30 percent). Preview the changed fields, target and expiry before approving. The approval stores a new SQLite revision and wakes the collector. Compare Saved with Last scan to verify adoption. A completed scan can include individual source failures, so check Windows freshness for disk warnings. Expand Rollback plan to review the separate fingerprint before applying. Approve rollback is available immediately after a save until the original expiry. It only works for the exact parent change. After expiry, load previous values and approve a fresh preview to restore the prior revision. Only the visualizer is affected.

GET /api/settings returns the schema, current saved revision and most recent receipt. POST /api/settings/preview with application/json and a body such as {"revision":0,"values":{"pollSeconds":90,"diskFreePercent":10}}. The server returns a signed plan valid for five minutes in the current process. POST that exact response to /api/settings/apply only after reviewing it. Both routes require the launch bearer token. Stale, invalid and replayed plans are rejected. SQLite serializes approval and records the old and new values together. The receipt verifies saved values. GET /api/topology exposes the revision and effective values used by the last scan. This local journal does not provide tamper resistance against the Windows account.

## Windows and media settings

Use Settings → Windows or Media apps. Review the current owner, scope, effective value and impact. Edit one target, preview the exact diff and approve the matching fingerprint within five minutes. Opening settings or previewing never changes the target. The server rechecks identity, values and revision, serializes approved Windows and media writes, journals the attempt and reads back the result. History lists the latest 50 receipts including local monitoring revisions. Protect the local account and database. These records are local evidence and can be modified by that account.

Windows supports DOCKER_CLI_HINTS, POWERSHELL_TELEMETRY_OPTOUT and DOTNET_CLI_TELEMETRY_OPTOUT at machine and user scopes. PYTHONUTF8 and PYTHONUNBUFFERED are user-only. Only the listed string choices and removal are supported. The fresh session estimate uses Windows CreateEnvironmentBlock. User values override machine values. Existing processes keep their original environment. Sign out and back in to refresh inherited values.

Machine changes require PowerShell 7.4 or newer and a separate temporary broker. After checking the release hashes, an administrator can copy WindowsBroker.ps1 to an administrator-controlled directory and run it there in an elevated interactive terminal under the same account with -Minutes 60. Check availability with .\WindowsBroker.ps1 -Check from the package. Match the fingerprint, key and values in the local prompt. Decline mismatches. The broker uses a local named pipe, accepts only three machine keys and closes at timeout. It registers no service. Machine write receipts are retained under %ProgramFiles%\HomelabVisualizer\machine-changes.jsonl. The per-user uninstaller leaves the separate administrator copy and journal in place. Let the session end before replacing or removing that copy.

Media apps displays API version evidence, health report counts and available queue counts. Only matching loopback Docker publications with the expected local config mount, image, app identity, version and UI schema are eligible for editing. The API key stays in the native config.xml and is read into memory for local requests. Theme, first weekday, relative dates and color accessibility affect all app users. The UI configuration endpoints are described in the [Sonarr](https://raw.githubusercontent.com/Sonarr/Sonarr/develop/src/Sonarr.Api.V3/openapi.json), [Radarr](https://raw.githubusercontent.com/Radarr/Radarr/develop/src/Radarr.Api.V3/openapi.json), [Lidarr](https://raw.githubusercontent.com/Lidarr/Lidarr/develop/src/Lidarr.Api.V1/openapi.json) and [Prowlarr](https://raw.githubusercontent.com/Prowlarr/Prowlarr/develop/src/Prowlarr.Api.V1/openapi.json) OpenAPI specifications. Compatibility still depends on the live version and fields.

Use Load previous after a verified change to preview a compensating change. On drift, compare the desired value to the observed one. Adopt observed records the current state locally. Mark externally managed ends tracking for that target. Both require approval. No automatic reconciliation runs. Recheck the native app when a change fails. Failed verification triggers a conditional restore only if the written state is still identifiable. A machine readback failure can require manual recovery. Interrupted operations are marked Recovery required on startup. Review History and the original source, wait for the plan to expire, then adopt the verified observation before planning another change. Never restore a whole database to undo external writes.

## CLI and additional API routes

Run Configure.ps1 with no switches to read settings or with -Topology for the private snapshot. To preview, inspect and then approve a specific local revision in PowerShell use the following commands individually. Only run the last line after reviewing the exact plan. To roll back before expiry, review $draft.rollback and approve it separately with .\Configure.ps1 -Approve $draft.rollback. Approval of the forward plan alone never executes rollback.

    $draft = .\Configure.ps1 -Preview @{pollSeconds=90}
    $draft | ConvertTo-Json -Depth 5
    .\Configure.ps1 -Approve $draft

All API calls require the current launch bearer. POST requests require JSON, a loopback Host and a matching Origin when supplied. Configure.ps1 reads the DPAPI-protected session locally. Do not share the launch URL or browser session. Additional routes are listed below.

| Method and path | Data and behavior |
|---|---|
| GET /api/compose | Current bindings, source fingerprints, observations, staged revisions, comparisons and eligible overrides. CLI -Compose |
| POST /api/compose/preview | Supply target, source, version (zero initially) and a values object. An empty object removes an existing override. CLI -ComposeDraft |
| POST /api/compose/apply | Submit the exact signed preview to stage or clear a local override. CLI -Approve |
| GET or POST /api/profiles | Read with -Profiles. Use -SaveProfile with name, project (empty for shared), optional parent ID and values. To remove, supply only remove with an ID |
| GET or POST /api/verification | Read the latest report with -Report or submit {"run":true} with -Verify to run checks and save results |
| GET /api/windows, /api/media, /api/history | Current Windows preferences, app settings or recent receipts. CLI switches -Windows, -Media and -History |
| POST /api/windows/preview | Supply target, version, observed, action and value for set. CLI -Preference accepts a hashtable |
| POST /api/media/preview | Supply app, revision, source, action and all four values for set. CLI -MediaDraft accepts a hashtable |
| POST /api/windows/apply, /api/media/apply | Submit the exact approved preview. CLI -Approve selects the route from the signed plan. Actions are set, adopt and external |
| GET /api/activity | Docker stream state, recent events and AI counters |
| POST /api/brief | Supply id. Returns scoped facts, checks, provenance and fingerprint |
| POST /api/explain | Supply id, fingerprint, topic, endpoint, model, digest and optional refresh. Topics are health, resources, dependencies, operations, faster and lighter. Endpoint is loopback or https |
| GET /api/views | Local bookmarks and operator notes |
| POST /api/views | Save name, uid, query, kind, health, provider and note as strings. To remove use name and remove set to true |
| POST /api/acknowledge | Supply id and opened from the incident record |
| POST /api/stop | Supply stop set to HomelabVisualizer to stop only this instance |

## Verification

Run .\Test-Acceptance.ps1 with PowerShell 7, Python 3.13 and Node.js 26 for offline checks. Add -Live for authenticated comparisons with this homelab after a completed scan. Use -Portable for the portable instance. Run .\Build-Release.ps1 to build a new archive from the explicit allowlist. See RELEASE.md for observed results and outstanding gates.
