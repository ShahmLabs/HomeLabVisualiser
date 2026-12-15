# Homelab Visualizer 0.191

For WinGet error 0x8A15007D, open the Updates incident and choose **Review repair**, or use `homelab_preview_winget_repair`. Check the file hashes and type **Updates** to confirm. Only the reviewed SHAHM worker and launcher are supported. Future runs drop elevation for user-only portable upgrades through gsudo. The task schedule and machine upgrades stay unchanged. History can restore the worker file. Check package versions after the next run.

**Check waits** lists current HEVC, AWAC and WUD holds separately from task history. **Mobile identity check** means the recognized V19 package checks the running root task, executable, controller and supporting files during preflight and locked readiness. The visualizer cannot establish that a future check will pass. Queued starts still block updates. The repository-only `Review-WudResume.ps1` is a host-specific maintenance procedure. It is excluded from the installed application and runs in preview by default.

In **Inventory**, search `port:5353` for exact local TCP and UDP port matches. Select **UDP endpoint** or **TCP listener** to compare addresses and sampled PIDs. Inspect a UDP row for the complete list. MCP returns up to 128 ports and the total count in `homelab_component`. Windows can report more than one owner of a shared UDP port. A binding alone does not establish reachability or continued process ownership.

The Network collector uses [GetExtendedUdpTable](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/nf-iphlpapi-getextendedudptable) for IPv4 and IPv6 and falls back to CIM if the read fails. The standalone PowerShell inventory still includes CIM UDP readings.

Under **Verification → Run checks**, show all results and inspect **Windows shortcuts**. The collector compares the link targets, arguments and working folders with the current release. A missing optional registration is expected when startup was never configured. Windows may identify the link used to launch the collector. Invoking a Startup link manually can give the same result as signing in. This check cannot establish whether Task Manager or policy allows automatic launch. Use `homelab_verify(run=True, local_only=True)` to refresh verification and return the local checks. Diagnostics record the last result under `verificationAtRun.shortcuts`. The separate `startupConfigured` flag reflects the installation manifest.

Select a WUD timeout on **Overview** and choose **Check waits**. The same tab is available in incident details. The check separates recognized tasks from the latest report from other busy tasks matching the scheduled runner’s five-minute wait rule. **Would wait** means running or queued at the displayed observation time. **Idle at check** cannot clear an update. Unverified runners and missing or ambiguous task readings show **Unknown**. Use `homelab_maintenance(waits_only=True)` for this check without scanning recovery archives. The first 50 busy tasks are checked for additional matches. `omitted` counts busy tasks beyond that limit. Select the WhisperSubs incident for direct access to **Check sync**.

Select a service under **Inventory → Service** and choose **Watch** to preview a local outage alert. A successful Windows scan opens an incident for a stopped, paused or missing service and clears it when running. Monitoring follows the exact service name. Review active alerts in **Settings → Service alerts** or undo a change in **History**. This never starts or stops a service.

Use **Bulk alerts** on either page to filter by display or service name. **Select shown** adds matching rows to the selection. Choose up to 16 changes and review the exact service names. Existing matches are skipped. MCP accepts 2–16 distinct `watchTarget` values from `homelab_components(kind="service")` through `homelab_preview_service_alerts`. Restoring any receipt reverses the group together. A later edit to any member blocks that reversal.

**Task account** compares the latest Windows start for WhisperSubs with AWAC’s on-disk operator list. It recognizes SYSTEM and the collector user. Other identities stay unknown. The collector records flags without saving account names or SIDs. Check sync and MCP `task.operatorCheck` verify the launcher, controller, overlay, pipe client and sync script versions before reporting a match or mismatch. The running controller may have loaded a different configuration.

**Media apps → Retries** edits failed download retries in Sonarr, Radarr or Lidarr, including the separate setting for interactive search selections. For a shared change, choose **Bulk edit → Failed downloads**. Leave a setting on its current or mixed selection to keep each app’s value. MCP accepts two or three `/retries` targets with `homelab_preview_media`. For example, `homelab_preview(target="media/sonarr/retries", values={"autoRedownloadFailedFromInteractiveSearch":false})` prepares a change. The working folders, completed download handling and polling interval are preserved. Restoring the settings cannot undo searches or replacement downloads.

**Backups · Full** means the local count or storage limit was reached. **Backups · Blocked** indicates insufficient free space or an oversized database. Open Backups for a fresh check and the reason. MCP status includes `backupCapacity` on current scans. This estimate checks file metadata, database size and free space. Archive integrity still requires **Check archive**.

**Monitors → Maintenance** shows monitors with direct Kuma rule assignments. **Inspect** lists each assigned rule and stored dates for one-time windows. An enabled rule may be outside its scheduled window. The State column reports the latest heartbeat. Select **Show all** to return. MCP exposes these assignments via `homelab_components(source="Kuma", kind="monitor", query="maintenanceRules")`. If the optional query fails or exceeds 5,000 links, assignments are unavailable and heartbeat collection continues.

In Incidents, **Open only** hides closed entries. Select an open incident and press Enter to see earlier openings for the same check in the preceding 24 hours and configuration changes observed up to 15 minutes before onset. Counts use the retained journal. A changed setting close to an outage is a lead to investigate.

For a down Kuma check or an active latency alert, the summary shows a possible container and its Docker probe when the current mapping is unique. A slow response can still pass a Docker check. MCP status includes the inferred route and probe state alongside the possible target ID. **Container** opens its resource charts. **Related** lists up to eight other confirmed open incidents on the same container or possible target. Double-click one to select it. The app keeps separate acknowledgments and recovery records and never infers an old route for a closed incident.

For a current scheduler or WUD incident, **Last evidence** shows the task event or report finish time. Other rows show the last observation. MCP separates `evidenceAt` from the scan’s `last_seen`. Under **Operations → WUD updates**, inspect **WUD automatic updates → Attempts** or call **homelab_update_reports**. Up to eight reports show known wait targets. When a single wait target has task history, **Wait task** selects it directly.

Open task incidents show a short explanation for common Windows error codes. In MCP, pass the incident's `scheduler.componentId` and `scheduler.runId` to `homelab_task_runs` for the exact timeline. `taskFailure` identifies the event record and its result. Application exit codes such as 1 or 2 stay numeric. A Windows file error alone cannot identify the missing file.

Use **Task run** or **WUD report** to switch between two open incidents when the latest report falls entirely within the current coordinator run. A match requires one complete enclosing run and a single report within it. Timing alone cannot prove causation. The incidents keep separate acknowledgments. MCP exposes the same timing evidence in **homelab_status** and **homelab_update_reports**. Pass `scheduler.componentId` and `scheduler.runId` to **homelab_task_runs** for the timeline. When events rotate out, the report retains its earlier timing match without a live timeline link.

Task overlap counts complete scheduler intervals for the named task that intersect the report window. Only holds inside that window count. The collector keeps the fullest matching observation for each report hash as events rotate. This cannot prove a cause or a current lock. Unconfirmed means no matching interval was retained. If `reportsUnavailable` is true, MCP rows may be from an earlier read.

Native Windows companion to AWAC. The collector reads infrastructure state. Settings offers reviewed changes to monitoring, selected Windows preferences and supported media apps. AWAC retains control of workloads, model residency and interlocks. See [release notes and test evidence](RELEASE.md) and [phase status](progress.json).

## Codex control over MCP

After the per-user install, run ` .\Register-Mcp.ps1 ` in PowerShell 7 with uv and Codex CLI available. This installs pinned Python wheels into the visualizer's private mcp-runtime and registers the local stdio server as **homelab**. The first setup needs package access or cached wheels. Run it again after an upgrade. Reconnect your MCP client to pick up changes. Before uninstalling or rolling back to a version without MCP, run ` .\Register-Mcp.ps1 -Remove `. Removal preserves the Python runtime. Registration supports -WhatIf.

Call **homelab_status** first. If the collector is offline, **homelab_start** verifies the active release and starts collection for the session. Some Windows hosts end child processes at disconnect. For continuous monitoring, use the independent background startup described below. Search components by source or kind, then use their IDs to inspect neighbors, measurements and evidence. **homelab_local_review** returns local evidence when the model ID is omitted. For inference, request a review explicitly with a current eligible model ID. AWAC checks admission before generation. **homelab_verify** and **homelab_maintenance** return saved checks unless run is true. Archive verification checks an existing encrypted backup in place.

Use **homelab_settings** to find an editable target and its exact keys. **homelab_environment** shows masked inventory and Compose inputs. **homelab_preview** accepts changed fields on one target. **homelab_apply** takes only the signed fingerprint in the same session and requests approval through an MCP form. Review the exact changes, expiry and impact. A decline, timeout or missing confirmation prevents submission. Check history and live evidence after submission. **homelab_preview_restore** uses the receipt ID and fingerprint and needs a new approval. Compose preference edits stay in local drafts. Use the separate deployment workflow for visualizer-owned stacks. Administrator actions still require the existing Windows broker and local confirmation.

Use **homelab_admin_status** to check the Windows broker without requesting elevation. `installed` identifies the reviewed script available under Program Files. `online` reports whether a session answered. Legacy supports machine preferences, sign-in tasks and protected schedule reads. Check `jellyfinDelayOnline` before requesting a Jellyfin change. With an active session, `homelab_admin_status(include_schedules=true)` reads up to seven protected maintenance tasks. A linked component ID opens execution history through **homelab_task_runs**. Treat missing schedules as unknown.

On an explicit operator request, **homelab_request_admin_session** provides a fixed one-hour session or a single change with `single_action=true`. Confirm the broker version, script hash and scope in the MCP client within two minutes. Windows then asks for UAC approval. A request alone does not prove startup. Check **homelab_admin_status** again if the session did not respond. Sessions never renew automatically. Close the broker console to end early. Preview machine and startup changes again after the broker comes online. Each write requires a separate signed plan and local confirmation.

Pass the same container ID to **homelab_settings** and **homelab_environment** with `component_id`. Use `key` for an exact variable name. The `layers` view returns declarations and their priority. Search for the returned file ID in this view to see other consumers without exposing the path. The `inputs` view matches input names. An observed declaration alone cannot prove what the original deployment used.

**homelab_profiles** shows inherited Compose values. **homelab_save_profile** and **homelab_remove_profile** require confirmation. Choose a project explicitly or use an empty project for a shared profile. A derived profile must use a base from its project or a shared base. **homelab_preview_compose** takes one to eight exact targets and either shared values or a profile ID. Check skipped profile keys before approval. A changed source, unsupported explicit field or unchanged target blocks the batch. Staging and restoring a batch are each one local transaction. Restoring any member includes the entire batch.

**homelab_preview_tracking** accepts an exact Windows, startup, media or Compose target. Use `adopt` to track current values or `external` to end local tracking. Review all fields on that target. Approval updates the local registry only. Tracking changes have no automatic undo. History includes the prior desired values.

Use only a trusted local MCP client that shows confirmations to the operator. The client can see inventory names and operational metadata and must never auto-answer confirmation forms. No bearer token goes into the registration. MCP cannot run arbitrary commands, accept secret values, read arbitrary files or start a browser.

## Run

Use Windows 11 with .NET Framework 4.8, Python 3.13 including pythonw.exe on PATH, PowerShell 7 and Docker Desktop in their standard Program Files directories. The native dashboard includes no browser. Releases include OxyPlot 2.2.0 and PyYAML 6.0.3 for offline use. PyYAML runs from its ZIP archive, which includes its license. The first source build downloads missing libraries from NuGet and PyPI and checks their SHA-256 hashes. Run `.\Build-Desktop.ps1` before invoking Python tests directly on a new checkout.

For per-user installation run .\Install.ps1 -WhatIf and then .\Install.ps1 in PowerShell 7. Open Homelab Visualizer from Start. The installer checks application files against SHA256SUMS when present and records hashes, runtime, shortcut and installation scope in installation.json. The bundled hashes detect accidental changes. They do not authenticate the publisher. New installation directories grant access to the installing user, SYSTEM and Administrators. Existing directories keep their permissions. Installation registers no firewall rule or system service. Add -StartAtLogon for a per-user background shortcut in Startup. This requires a signed-in desktop session. Reopening Start connects to the same collector. Closing the dashboard leaves collection running. Source installs compile the dashboard with the Windows .NET Framework C# compiler. The release ZIP includes the compiled application.

Run .\Configure.ps1 -Start to start the installed collector without opening a window. Close the desktop window and run .\Configure.ps1 -Stop before switching releases. A foreground server also accepts Ctrl+C. The new installer checks the instance lock. Stop older consoles manually. Logon startup follows compatible releases and is removed when rolling back to a foreground-only version. Re-enable it with Install.ps1 -StartAtLogon after upgrading again.

Run .\Update.ps1 from the new extracted package. Run .\Update.ps1 -Rollback to switch the shortcut back to the prior verified release. This changes code only. Create an encrypted backup before upgrading. For versions before 0.5, run the old uninstaller first to remove the untracked app and shortcut. Run .\Uninstall.ps1 to remove unmodified owned files and keep the inventory. Install, Update and Uninstall support -WhatIf. Add -Portable consistently to keep installation, data and the shortcut in the package's portable subfolder. Update portable installations by extracting the new package into the same folder.

Run .\Export-Diagnostics.ps1 -OutputPath .\report.json with a new output filename for runtime versions, database size, SQLite quick check, last successful collector times, aggregate counts and settings revision. Use -Portable for portable installations. This report also checks the installed file hashes and counts stored events. It omits component names, inventory paths, operator notes and logs.

## Backup and recovery

Through MCP, use `homelab_backups()` to check capacity, then `homelab_create_backup()` for one local copy. When capacity permits, the operator must confirm in the MCP client. The collector chooses the filename. Check both `created` and `failed`, since a new archive can fail verification. Use `homelab_check_backup(name=…)` to refresh the digest, revision and settings coverage of an existing copy.

**Backups → Other disk** checks for a healthy fixed NTFS volume on another physical disk. Supported buses are NVMe, SATA, SAS and ATA. If there is one eligible destination, it opens directly. Choose **Create backup** for the first copy. **Data folder** returns to the primary list. Both locations use the same count and storage limits, applied separately. The secondary folder is `HomelabVisualizer-Recovery` at the volume root, restricted to the current Windows user. A redirected or shared folder is ineligible.

**Review rotation** replaces the oldest checked timestamped copy on the recovery disk. In the data folder, rotation becomes available when the next copy would exceed a limit. Both locations include additional eligible copies only as needed to fit the new backup. Named release snapshots and files without a matching integrity receipt stay in place. Review every listed filename before choosing **Create and replace**. Removal is permanent. The new file needs enough free space alongside the originals. The app verifies decryption, database startup, settings and file hashes before removal. If interrupted, check the folder and Evidence for any remaining files.

For local rotation, check `replaceCount` in `homelab_backups()` and call `homelab_preview_recovery_copy()` without a disk. For either destination, check the signed `replace` list before approval. Verify `rotationComplete` and `replaced` afterwards. Ordinary local creation never removes files.

Through MCP, select an ID from `homelab_recovery_disks()`, inspect `homelab_backups(disk=…)` and call `homelab_preview_recovery_copy(disk=…)`. Approve the fingerprint with `homelab_apply` in the same session within five minutes. The app rechecks the disk identity, settings, quota and free space. Check the resulting file with `homelab_check_backup(name=…, disk=…)`. After interruption or a failed check, refresh the destination before retrying. A file may already exist.

The second disk holds a new snapshot of the live database. Preserve the Windows DPAPI profile separately. Loss of that profile can make both copies unreadable. For a selective restore from this disk, keep it connected through approval. The visualizer rechecks the disk identity, private folder and digest before applying the selected preferences. The isolated restore procedure below accepts either location.

For scheduled media backups, use `homelab_media(backup_app="sonarr")` and then `homelab_check_media_backup(app="sonarr", id=…)` with a returned ID or a list of up to eight distinct IDs. Lists return individual results and counts. Radarr, Lidarr and Prowlarr also support this check. The list returns up to 20 entries per page, newest first. Use `offset` to see older entries. In **Media apps → Health & jobs → Backups**, **Check all** checks every listed copy in sequence. **Stop** finishes the current archive and skips the rest. Checking a ZIP does not prove that a running application can restore it.

**Backups** lists recognized visualizer DPAPI archives in the installation folder. **Create backup** takes a consistent copy and checks the encrypted result. **Check archive** uses the same Windows account to decrypt a selected archive into memory. It applies the [SQLite deserialize requirement](https://www.sqlite.org/c3ref/deserialize.html) for WAL headers on the memory copy only, runs integrity checks and reads the inventory tables. The app independently checks SHA-256. Press Enter for the filename, directory, counts and digest. A pass applies to the check time. Size or modification time changes hide the previous result. Opening the list checks the newest eligible archive against its saved SHA-256. **Recheck** hides recovery evidence for changed or unreadable files. **Cached** shows a previous check only.

**DB startup** reports a separate in-memory test for the active release. **Check archive** runs schema initialization, reconciles pending changes on the copy, reads the settings and saved views, rebuilds the cached inventory as pending and checks SQLite integrity again. **Review** means a change needs recovery or no recognized collector snapshots were restored. **Failed** identifies a startup stage in the details. A dash means there is no startup result for this release. The test does not start collectors, validate credentials, restore applications or replace the live database. MCP returns the result in `homelab_check_backup(name=...)` under `startup`.

After **Check archive**, press Enter and choose **Inventory**. The age of each saved reading is measured at the check time. Missing or undated readings appear first, followed by the oldest dated reading. A source report can predate the collector reading. Check again to update the ages. The isolated check duration includes decryption, startup checks and hash verification. It cannot predict full recovery time.

MCP lists the oldest and newest dated readings and the number of unknown observations under `homelab_backups` → `startup`. Use `homelab_check_backup` for the per-source `inventory` and `checkMs`. Observation and report times use Unix seconds. The archive modification time alone cannot establish inventory freshness.

The **Settings** column compares the last checked copy with the local database when Backups opens or refreshes. Press Enter and choose Settings to see which sections differ. The comparison covers the latest monitoring and alert revisions, change receipt IDs, fingerprints and outcomes, Compose profiles, saved views and connection versions with expiry dates. It skips credentials and operational samples. Earlier checks without this evidence show Recheck. Partial means at least one section could not be compared. A match cannot establish application state, credential usability or restore success.

To recover specific preferences, choose **Check archive**, press Enter on the checked copy and open **Restore**. The tab appears after a successful database startup test when stored visualizer preferences differ. Select rows with a click or Space and choose **Preview restore**. The app verifies the archive again and compares only explicitly saved scan, alert, backup and history preferences. A difference in section revisions alone does not require a restore. Omitted settings keep their current values. History records the source filename and digest. Restoring earlier limits cannot recover expired data.

With MCP, use `homelab_check_backup(name=…)` and select keys from `preferences`. Supply its name, SHA-256 and current revision to `homelab_preview_backup(name=…, sha256=…, current_revision=…, keys=["pollSeconds"])`. For a second-disk archive, pass the same `disk` ID to both calls. Approve the exact plan through `homelab_apply` to create a new settings revision. A changed file or stale settings revision blocks the operation. The live database stays in place. Credentials, applications, Compose profiles and Windows settings remain unchanged.

**Backups → Limits** shows the file count and storage budget for new local backups. Defaults are 50 archives and 256 MiB. Choose 1–200 files and 32–2048 MiB. The dashboard and `Configure.ps1 -CreateBackup` enforce both limits and require at least 64 MiB of projected free space. The standalone backup script also checks the encrypted output against its optional `-MaxBytes` argument. Use private independent storage for recovery copies.

When a limit blocks the next backup, **Preview increase** proposes enough room for one more encrypted archive using the current database size and a 4 KiB allowance. The estimate can change as inventory grows. MCP exposes `estimatedBytes` and `suggestedLimits` through **homelab_backups**. Pass the suggested values to **homelab_preview** for target `monitoring`. No increase is suggested when free space or hard limits prevent creation. After approval, create the backup separately.

Preview a change with `Configure.ps1 -Preview @{backupCount=60}` or use the native editor. Review and approve the exact plan. Settings apply immediately. History → Visualizer settings allows a restore preview of the latest revision. Reducing a limit can block new backups. It never removes or moves existing files. The newest 200 recognized archives remain available for verification. The dashboard cannot overwrite, restore or delete a live database. A memory check does not test restoration of managed applications or availability of the original Windows profile on another host.

To plan several copies, open **Backups → Limits** in the data folder. Set **Additional backups** and choose **Calculate limits**. This fills the draft using the current archive count, encrypted file sizes and estimated cost per new copy. Preview and approve the limits separately. It never schedules or creates files. Free space and database growth can change the estimate.

`homelab_backups(additional=5)` returns the estimated number of additional copies at the current limits (`availableCopies`) and at the hard limits (`maximumCopies`). A 64 MiB free space reserve applies to both. `suggestedLimits` is absent or null if the request already fits or exceeds the maximum. `blocked` describes the next backup only.

Run .\Backup.ps1 -Path .\inventory.dpapi from a private directory with space for a new file. Use a full script path if the package is elsewhere. The visualizer may stay running. SQLite copies a consistent snapshot including the settings journal, views and monitoring data. The script checks integrity and encrypts the copy with current-user Windows DPAPI. The database budget is 128 MiB. Keep the corresponding release ZIP. A DPAPI archive depends on the original Windows user profile and its keys.

Run .\Backup.ps1 -Path .\inventory.dpapi -RestoreDirectory .\recovery to decrypt and validate in a new isolated directory. For actual restoration, stop the collector and preserve the entire current data folder first. Reinstall the corresponding release in a fresh data directory, copy the validated inventory.sqlite there before first launch and start the collector. Never combine restored databases with old WAL or SHM files. Check Settings and collector coverage after restart.

## Windows dashboard

Open **Homelab Visualizer** from Start. The native window uses the existing local collector. Overview shows host trends and open incidents. Select Inspect for a summary. Ctrl+Tab switches between available detail tabs. Use Connections to inspect neighbors and Evidence for exact identifiers. In Settings, Source includes stored and desired values even when they match the effective value. Select a container for its CPU and memory or a monitor for latency. The default chart ranges are 15m, 1h, 6h and 24h. Hover over the plot to read exact values at the same local time on both resource charts. Copy saves a verified local route to the clipboard without opening it. Environment filters by container. RAM alert opens the local rule. Select an environment key to open its approved preference or local draft when available.

Choose **Find** or press **Ctrl+P** from any dashboard page. Type a service, variable, setting or Operations view. Results match all search words, including exact names and keys. For example, `radarr rss` selects the correct schedule in Settings. Use Up and Down to choose, Enter to open or Esc to cancel. Results include up to 60 matches. The first search in each dialog reads setting names from the current Settings page or requests the local registry once.

In **Containers**, select **Manage**, right-click a row or press **Shift+F10** on the grid. **All settings** shows the RAM alert, media preferences and Compose fields bound to that exact Docker ID. Open **AI brief** from the same menu or press **Ctrl+I**. Environment uses the same ID. A replacement container needs a new selection. Choose All owners or press Esc with the filter empty to leave this scope.

Inventory opens by component type and source. Click a type to open its components. Select **Count** or **Memory (MiB)** to bring the largest values to the top. Within a group, the footer shows when the source was observed. **By kind** or Escape returns to groups. Type in the grouped view to search all components, or use **Show all** for the full list.

Press Ctrl+1 through Ctrl+5 for Overview, Containers, Monitors, Incidents and Inventory. Ctrl+F filters the current table. In Inventory, filter by a readable label or paste the full Windows name or Docker mount path. Search still matches exact component names. Inspect shows raw paths where needed. Enter opens a selection, Escape clears the filter and F5 requests the latest available data. Search and column sorting cover every matching row. Above 100 matches, use Previous and Next or Ctrl+Page Up and Ctrl+Page Down. The window checks for changed snapshots every five seconds while visible. Refresh settings pages to reread their sources.

Press **Ctrl+K** for Settings. Open an owner to see its fields or start typing to search all owners by name, key or scope. Combine terms like `radarr rss`. **Needs review** goes straight to affected fields. **All fields** includes containers with only a default RAM alert. **All owners** returns to the summary. Press F5 to refresh the registry.

Windows shows which scope supplies a new session's value. Inherited means the user has no override. Overridden means the user setting takes precedence over the stored machine value. An unverified source prevents editing.

Review the target, values and fingerprint before approving any change. Load previous fills a draft for a new review. Compose edits remain local. Details shows source, impact and prior application evidence where available. Use desired requests a fresh review. Adopt observed and Stop tracking update local tracking only. Media apps includes Health & jobs and Connection where supported. PowerShell users can run `.\Configure.ps1 -Registry` for the same settings snapshot.

## Native tools

Press Ctrl+Shift+F or open Inventory → Views to load a saved selection and note. Apply filters searches by kind, source, health and text without saving. Esc clears the active view. Health uses a reported probe when available and otherwise falls back to state. Saved views remain in the local database and backups. Keep secrets out of queries and notes.

Select a container, monitor or inventory entry and click Topology map. The center opens its details. A neighbor changes focus. Busy branches group repeated links by type and relationship. Click a group to expand its members and filter the direct links table. Click a direction heading to cycle through additional links. Back or Alt+Left leaves the group before returning to the previous component. Type to search the full inventory, then press Enter to focus a result. Dashed arrows indicate possible matches. Dotted arrows distinguish configured links such as proxy routes and declared dependencies.

Operations provides a selector for schedules, event verification, maintenance evidence, workloads, WUD observations, container resources, reliability, declared dependencies, storage, scripts, recent changes and collector freshness. Read broker requests the supported administrator schedules if available. Check maintenance refreshes the saved observation. The lock rows show whether Windows allowed a shared read at the time of the check. A sharing conflict means another open handle prevented access. It does not identify the holder. Access denied indicates a permissions problem. Readable files do not guarantee that maintenance is idle. MCP returns these observations under `locks` in `homelab_maintenance(run=true)`.

Environment starts with one row per owner. **Review** filters the owners with missing evidence or value differences. Compared counts only explicit matches, differences and pairs of empty values. Open an owner to see variables. Where other values are available, single-source masked entries collapse by default. Review items and competing declarations stay visible. Search includes collapsed entries. All rows expands names without revealing values. All owners returns to the summary. **All variables** opens the complete list.

Compare files lists observed declarations across owners. Inside one container, use **Files → Compare declarations** and **Files → Show variables**. Inspect shows source paths and priority. An absent declaration, an unreadable layer and a masked value have different meanings. Compose → Bulk editor previews one supported key for two to eight services. Confirmation and restoration each require review.

**Operations → Dependencies** lists shared resources, Compose requirements and inferred proxy upstreams. Count is the number of distinct direct consumers in those relationships. Search includes every consumer and relationship, even when the row shows only a few examples. Mixed indicates both inferred and other links. A shared resource is a candidate for investigation. Its loss may have no effect on some consumers.

Choose **Trace impact** here or on the topology map, or **Impact** in Containers. Select loss or degradation, then filter by component type and select a row to see its path. The trace also follows other relationships such as service instances. Totals cover all types. Recovery steps assume the selected root is restored first. Cycles and excluded links with stale, cached or missing evidence suppress the order. No failure or recovery is performed.

**homelab_impact** lists the same dependency groups through MCP. Supply a `component_id` to simulate loss or degradation. Use `kind` to filter potential dependents, then pass a `dependent_id` without filters to read its evidence path. Counts by kind cover the whole trace.

Export saves JSON, GraphML, Markdown or Mermaid locally. The default scope includes the center and direct neighbors. The anonymous option omits names and paths. The graph structure remains visible. Choose a new filename.

Compose → Edit draft → Import .env checks a UTF-8 file up to 256 KiB in memory. Only exact supported values for that service can be selected. Profiles reads local shared and project-specific overrides. Choose a base before saving a derived profile. Load into draft changes only the matching editor fields. Preview and approve separately to stage.

Trace, export and .env import use the existing topology module through a short-lived Node.js process at `C:\Program Files\nodejs\node.exe`. Input travels over a local pipe. The selected file is parsed locally, outside the collector. These actions need Node.js. Dashboard startup and monitoring do not.

Use Compose → Review all for an on-demand comparison of running services with supported preferences. Model checks, file order and staged values are independent. Select a service and choose Check impact for its summary, field comparisons, paths and deployment requirements. Docker template saves a partial .env.example containing only supported non-secret values observed in that container. Edit draft → Check impact offers Export draft when Docker validates the proposed override and the merged model changes only the selected fields. These exports create new files for review. Neither deploys anything.

The collector serves API responses only. Earlier browser assets remain in the source repository and are excluded from the Windows package.

## Monitoring

**Operations → Container resources** opens with the largest RAM users first. Select a header to sort by CPU, RAM used, percentage, hourly peak, configured cap or alert threshold. Reserved appears when a container has a memory reservation. Filter for `Uncapped` to find containers sharing the Docker host limit. Inspect a row for Docker's usage and limit, PID count and transfer totals. The Docker limit can be smaller than the configured cap. Peaks summarize sampled percentages over the last hour, which may span gaps or changes to limits.

MCP container records include `resources` when Docker inventory and stats are current. The timestamp belongs to the stats sample. `usedBytes` converts Docker's rounded display value. A zero `capBytes` indicates no configured container cap.

**Container resources → Bulk alerts** sets a shared RAM threshold or disables alerts for selected running containers. Select shown uses the current filter. Clearing the filter preserves selections. Review skips unchanged rules. Paused rules with changed caps require individual review. One approval saves up to 50 changes together. Restoring any member previews the entire group with its original values and checks each revision and RAM cap again.

For MCP, use `homelab_settings(query="ramAlert", limit=50)` and pass 2–50 distinct editable targets to `homelab_preview_ram(targets=…, percent=85, required=3)`. Omit unchanged targets. Use zero percent to disable alerts. This only changes the visualizer's local monitoring rules.

Select a running container and choose **Manage → RAM alert**, or search for RAM alert in Settings. Choose 1–100% and 1–10 consecutive samples. The approval binds the container, cap and rule revision. High readings open a Stats incident. It clears below the threshold minus five points, with a floor of 1%. Missing samples reset a pending streak. A failed collector cannot prove recovery. A changed cap pauses that rule and a new container ID needs its own rule. Use Load previous for the same cap or set 0 to disable, then preview and approve. The container itself stays unchanged.

Settings lists saved rules by default. A container's Settings and search also include unconfigured rules. Details shows the current cap, any different saved cap and, when available, the consecutive sample count and clearing threshold. Awaiting scan means the saved rule has yet to be confirmed by current measurements. Check History for changes and restore previews.

Operations → Service reliability shows the current container identity and retained observations from 0.12 onward (seven days by default). Each available ratio has equal weight in the mean. A score needs three running-state samples and two ratios. Running counts the fraction of observations in the running state. Healthy probes counts definitive healthy or unhealthy readings while running. Restart stability compares start times and restart counters between consecutive running observations and skips collector gaps. Dependency health counts times all direct Compose dependencies reported healthy, only when each has one running instance with a definitive probe result. This measures observed probe status regardless of startup condition. A dash means no eligible observations. Check coverage and counts before comparing services. This score cannot establish continuous uptime, successful requests, integrity or recovery. Possible Kuma checks are separate evidence.

Overview → WUD and Operations → WUD updates read the coordinator's registry-status.json under D:/Docker/Maintenance/WUD-Custom-Updates. The report is normally generated twice a day. A file older than 14 hours is marked stale. The modification time and collector time are separate. Changes count digest and source differences only. Review also includes unverified provenance, failed checks and unrecognized results. Name matches can point to a replacement container. The report cannot establish pending update counts or authorize deployment. No WUD login, registry check or update is initiated.

Host shows Windows CPU and physical memory from CIM. Kuma lists existing monitors and links them to parent groups. A fixed Docker exec command runs a read-only Node SQLite query inside local-uptime-kuma against /app/data/kuma.db. It needs the local Node SQLite module and the matching monitor and heartbeat schema. It reads monitor names, IDs, groups, types, intervals, active flags, latest status, sample time and ping. No new health checks are issued. For HTTP and TCP checks, the in-container reader parses the configured target and returns only a hostname hash, protocol and port alongside monitor metadata. URLs, paths, query strings and credentials stay inside Kuma. A heartbeat older than two intervals or more than 60 seconds in the future is marked stale. Only a current UP sample resolves a DOWN incident. Group membership does not imply dependency or target ownership.

Check **Monitors** for monitor and group totals across the full inventory. The check column includes the configured interval. A push monitor can open a longer range to include its expected interval, up to the available history. Choosing a shorter range still works. A single status marker includes its time in the chart summary.

In MCP, `homelab_status()` reports `kumaAllUp` for the last scan. A true result requires a current collector, at least one monitor and every reported monitor and group up. A null result means there is no current monitor inventory. Check `monitors` and `groups` for state counts and `kumaReview` for up to ten exceptions. For individual intervals and Unix heartbeat times, use `homelab_components(source="Kuma")`.

The Monitors chart shows the distinct heartbeats the collector has observed within the configured history window (24 hours by default). The first scan imports up to 24 hours from the newest 120,000 Kuma heartbeat records, excluding groups from the resulting chart. Later scans resume from the saved record ID and timestamp. The read-only query imports time, status and response time. Historical failures never open new incidents. The strip below the latency line shows each observed check. Teal squares mean up, amber diamonds mean down, blue squares mean maintenance and triangles mean pending. Hover over a marker for the time and result. The up count includes only completed up or down checks. P95 is the 95th percentile of recorded response times for successful checks. Repeated reads of one heartbeat count once. The import may have gaps if history was purged, the read limit was reached or a monitor was inactive. Checks without a latency measurement still show their status. Use `.\Configure.ps1 -Topology -Trend @{uid=$id;seconds=3600}` with an ID from the inventory. POST `/api/trend` reads one component’s local history using `uid` and a `seconds` value of 900, 3600, 21600 or 86400.

Endpoint matches use an exact hostname hash on a shared Docker network or a configured proxy hostname and listener port. Ambiguous matches and push checks remain unlinked. Container pages also list possible checks through a unique proxy upstream. These matches are correlations, excluded from outage simulation. They cannot verify the destination of earlier checks. Live verification invalidates results when the observed hostname, port or protocol changes. Path changes are outside this check.

The Stats collector samples Docker CPU, memory, network and block I/O independently of container discovery. CPU can exceed 100% across cores. Memory percentage is relative to the container limit. Network and block counters are cumulative. CPU and memory samples are kept for 24 hours by default. Charts default to one hour. CPU scales to observed peaks. Memory uses the full percentage range. Long gaps and missing values break the line. Restart counts and start times come from Docker inspect.

The incident list groups repeated unhealthy checks, disk free space below the configured threshold (default 10%), and collector failures. A healthy check, sufficient space or successful collection closes the corresponding incident. Missing checks and failed scans leave the last symptom unresolved. Disappearance after successful discovery closes an incident without claiming recovery. Overview shows open incidents. By default, Incidents also shows up to 200 closed records. Acknowledgment records operator review and leaves the symptom open.

Use **Incidents → Alerts off** to opt into Windows notifications for the current session. Choose **All incidents** or **One source**. Notifications group openings and recoveries by source and suppress repeats for 1, 5 or 15 minutes. Clicking an alert about one incident selects it in Incidents.

Closing the dashboard releases the window and leaves an icon in the Windows notification area. Click it to reopen Overview or right-click for Incidents and **Exit dashboard**. Exit the dashboard before updating. The collector keeps running independently.

The tray icon stays idle by default. To keep notifications active, enable alerts and select **Keep alerts in tray on close**. This preserves the alert source, mutes and cooldowns until exit or sign-out. Right-click the icon to mute or resume alerts.

**Containers → Restart alert** sets one threshold for all containers. Each container ID has its own rolling 15-minute window. Zero turns alerts off. Choose 1–100 or use `homelab_preview(target="monitoring", values={"restartCount":3})` to preview a threshold of three. Approval updates the collector at the next full scan. Docker restart policies stay unchanged.

The table shows Docker’s current restart counter. Above the charts, recent activity counts increases between consecutive Docker observations. A range means an increase crossed the window boundary. Only confirmed increases open an incident. Recovery requires a running container with even the highest possible count below the threshold. A reset, interrupted evidence or changed threshold starts a new baseline and closes the old alert without claiming recovery. Out-of-memory events appear in Docker activity separately.

In MCP, `homelab_components(kind="container")` includes `restarts` and, after two comparable observations, `restartWindow`. Check freshness and the window start before using the confirmed count or upper bound. The count can miss restarts between counter resets.

**Monitors → Latency alert** sets a local threshold for an up HTTP or TCP port monitor with an identified target and a response time. **Settings → Latency alerts** lists the rules and last readings. Choose 1–60000 ms and 1–10 consecutive readings. Zero ms disables a rule. Preview and approve the change. The chart draws a dashed line when the threshold is in range. History offers a restore preview. The visualizer never changes the Kuma monitor or sends additional probes.

**Monitors → Bulk alerts** changes up to 50 local rules together. Filter by name, pick rows or use **Select shown**. Selections persist across filters. **Clear all** resets the selection. Enter the threshold and reading count or choose **Turn off alerts**. The review omits unchanged rules. For unavailable or changed targets, open the individual saved rule in Settings.

For MCP, pass 2–50 different targets from `homelab_settings(query="latencyAlert", limit=50)` to `homelab_preview_latency(targets=targets, milliseconds=500, required=3)`. Omit targets that already match. Use 0 ms to disable existing rules. The preview and apply endpoints also accept grouped changes at `/api/latency/preview` and `/api/latency/apply`. Submit a `changes` list of individual drafts for preview and the exact signed approval for apply.

The app rechecks the group and saves it in one local transaction. **History → Preview group restore** on any member restores the original rule for each selected monitor after a new approval. A later edit to any member blocks group restoration.

Each full scan uses the latest distinct heartbeat after approval. Intervening readings can be missed. History backfill never triggers alerts. Gaps, maintenance and missing readings break the pending streak. An open latency incident needs a new reading below the limit to recover. A down monitor closes the latency incident separately and follows Kuma outage handling. A changed name, type or target suspends the rule until reviewed. Select **Latency only** or **All incidents** to receive session notifications.

Use `homelab_settings(query="latencyAlert")` or filter by the monitor’s `component_id`. Pass the returned target to `homelab_preview(target=target, values={"latencyAlert":{"milliseconds":500,"required":3}})`. The signed preview identifies the monitor, target fingerprint and previous rule. PowerShell accepts `-Registry -LatencyDraft` with the editor’s uid, binding and version plus milliseconds and required.

To silence one check, select its incident and open the alerts menu. Choose the check and mute it for 15 minutes, one hour or four hours. You can also mute all checks for one hour. Resume early from the same menu. Changing sources clears mutes. After a mute, a still-open, unacknowledged issue needs a fresh reading before a reminder. Kuma maintenance also silences that check. Monitoring continues throughout. Windows notification preferences and suspension can prevent delivery. There is no automated remediation.

Minimized and tray alerts use authenticated **GET /api/alerts** every 15 seconds. The feed contains incident identity, lifecycle and acknowledgment times, outcome and the Kuma states, heartbeats and latency status required by those incidents. It returns an ETag for conditional requests. A null effective field means no usable scan. The feed never triggers infrastructure probes.

Health history shows the fraction of passing Docker and Kuma observations with equal sample weights. Missing checks, stale samples and maintenance are excluded. This is not elapsed-time availability. Hourly summaries (seven days by default) support six-hour linear estimates for memory percentage and disk usage. Estimates need 24 completed hours, a recent last bucket and at least 80% coverage. Excessive residual spread and out-of-range estimates are suppressed. Twice the sample standard deviation of residuals describes variation, not a calibrated prediction interval.

Use Operations for full-screen health, storage, workload and filtered dashboards. The matrix maps up to 60 containers to networks, images and mounts.

Store no secrets in notes. Views remain in local SQLite and encrypted backups and are excluded from topology exports and AI.

Open **Operations → Docker activity** or choose **Docker activity** from Collectors. Search by event or container. Select **Container** to open charts for a matching current Docker ID. If there is no current match, the table shows the first 12 characters of the ID. Inspect shows the full ID, Docker timestamp and receipt sequence. Delay measures the difference between source time and receipt, including replay and differences between clocks. The activity table refreshes once a second while visible.

The watcher requests up to five minutes of replay, deduplicates by timestamp, container ID and action, retains 500 events and serves the latest 50. It also retains 50 notices covering interrupted streams, malformed or oversized lines, timestamps more than five seconds ahead and checkpoints outside the replay window. A checkpoint records a completed stream window or an orderly shutdown. Repeated notices within a minute count attempts, including replay. Rejected payloads are discarded. The number of missing events is unknown. Full scans continue after gaps.

**Containers → Manage → Logs and health checks** reads the selected Docker ID on demand. The same review is available from a container incident or an incident with a possible container target. **Health checks** shows Docker’s retained probe results, including checks outside the log window. A passing probe does not rule out application errors.

**Log patterns** groups the last hour of timestamped Docker output, up to 200 lines. A line counts once under the most specific recognized pattern. Counts are hints, not incident totals. Earlier lines can be missing. Unavailable logs, skipped timestamps and results over 512 KiB are marked separately. Refresh reads again. No raw messages, probe output or Docker error strings are stored or sent to the dashboard, MCP or AI.

Use `homelab_container_logs(component_id=...)` or authenticated `POST /api/container-logs` with a discovered container `uid`. Times are Unix seconds. The dashboard uses local time.

Use **homelab_activity** to read events, stream notices or observed inventory changes over MCP. Filter by component ID to avoid matching another container that reused a name. The inventory and stream have separate sequences. Listening describes the running watcher, with no guarantee that the engine retained every event.

For a scheduler incident, pass its `componentId` to **homelab_task_runs**. You can also use a task or execution ID from inventory. Set `review_only` to find failures and sync holds. Pass a returned `runId` as `run_id` for the ordered timeline with record numbers, action results and redacted hold categories. Times are Unix seconds. The `selectedForCheck` flag identifies the run used for the current check, which can precede a run still in progress. A scheduler completion event alone does not establish application success.

**Verification → Run checks** compares installed files with the local manifest, runs SQLite quick_check, compares the saved monitoring revision with the latest scan and reads Docker, Kuma, AWAC, Ollama, DNS and proxy configuration. The database keeps ten reports. Results expire after 15 minutes. Replaced containers, changed health states, unavailable collectors and changed installation or monitoring fingerprints require another check.

Verification opens on exceptions and related checks for the same container. Search covers the whole report. Use **Show all** for the complete list. Select a result to jump to its container, monitor, DNS record or proxy route. Press Enter for the recorded evidence. From those component details, **Checks** returns to the report. New inventory scans refresh the saved report's validity without starting a new run.

In MCP, `homelab_verify()` returns exceptions with component IDs where available. Pass `component_id` to see that component's results and counts, including successes. Setting `run=true` refreshes the whole report before filtering. Invalidated checks return `status=Invalid` and retain their original `recordedStatus`.

Verification checks two local endpoints separately from Docker health. A matching container name, reviewed image ID, Compose service and loopback binding are required. The Ollama check reads the model catalog and residency list without running inference. AWAC's PocketRisu HTTP observation may be up to 45 seconds old at collection. A recent restart can leave the result unknown. An HTTP response cannot verify user sign-in or application functions. Neither result substitutes for a missing Docker probe.

**Needs review** groups a passing endpoint with its missing Docker probe. Choose **Show all** to see each result separately. When both checks are current, MCP includes the independent evidence under `endpoint` on the container row even when passing rows are filtered out.

**Containers** shows **HTTP OK** for PocketRisu and **API OK** for the AWAC gateway when current endpoint checks pass without a Docker probe. Open a container to see both sources separately. Each scan reuses the existing collector readings. MCP returns current observations in `homelab_status.endpoints`. A negative PocketRisu reading opens an AWAC incident until a positive reading arrives. Collector failures are reported separately.

#### Docker health checks for owner review

In **Compose → Review all**, inspect PocketRisu or AWAC Gateway. Individual review checks the proposed health check against the Compose model, then runs the exact command once inside the running container. **Export probe** becomes available only when the merge changes just the health check and the command succeeds. MCP returns the result in `probeCheck` and the override in `probeDraft`. A passing command does not install monitoring.

For AWAC Gateway the visualizer reconstructs the reviewed relay settings in memory using the pinned image and Docker mount metadata. It compares the service hash to Docker’s creation label. Only individual review attempts this comparison. `relayHashReproduced` cannot prove the current contents of AWAC’s protected file. The app reads neither that file nor the mounted keys. The exported draft contains only the health check.

PocketRisu requires the reviewed image, single runtime file and Compose hash. Individual review runs `/usr/bin/sha256sum` inside the running container for the two read-only scripts. Both must match the Windows files before and after the check. This script check alone cannot prove mount identity, deployment ownership or save volume recovery. Use **Save data → Verify saved backup** to check the encrypted copy separately.

Individual PocketRisu review also checks the expected save volume and server backup folder. A fixed Node command checks the path marker and counts archive and temporary filenames in `/app/backups` only. Custom paths and unreadable folders remain unknown. **Container only** means recreating the container removes that folder even if the save volume persists. The Deployment tab lists recovery steps. MCP returns `backupStorage` with the same evidence. Counts cannot establish integrity or restore success.

Choose **Save data > Check live copy** in the PocketRisu review or call `homelab_check_pocketrisu` with the container component ID. A disposable checker mounts the reviewed volumes read-only. It checks hashes against two reads, rebuilds SQLite shared memory from the copied files and runs quick checks on the four databases.

**Offline startup** uses the pinned PocketRisu image with networking disabled. A second memory copy must match the checked file names and hashes. The checker runs the two reviewed UI patches and verifies that the server opens a copied SQLite database and serves the patched page on loopback. MCP reports this as `startup`, separately from the file and database `status`. A change during the check can leave startup unverified. Neither check creates a backup, confirms sign-in or guarantees a consistent point in time across databases.

This on-demand check requires the local Python 3.12 slim image pinned in `compose.CHECK_IMAGE`. It disables networking and image pulls, limits CPU to half a core and memory to 448 MiB, and accepts up to 192 MiB of save files. Only counts and status leave the checker.

These are separate drafts for two different Compose projects. Each command passed inside its running container on December 14, 2026. The visualizer does not install them. Merge only the matching service's healthcheck into its owner's deployment source. Do not edit AWAC's generated relay override.

The gateway check verifies a model list without loading a model. A failure can also indicate an unavailable upstream.

```yaml
services:
  awac-gateway:
    healthcheck:
      test:
        - CMD
        - python
        - -I
        - -B
        - -c
        - >-
          import json,sys,http.client as h;
          c=h.HTTPConnection('127.0.0.1',11434,timeout=3);c.request('GET','/api/tags');
          r=c.getresponse();body=r.read(1048577);
          sys.exit(0 if r.status==200 and len(body)<=1048576 and isinstance(json.loads(body)['models'],list) else 1)
      interval: 60s
      timeout: 5s
      retries: 3
      start_period: 60s
```

PocketRisu checks the HTML page without signing in or following redirects.

```yaml
services:
  pocketrisu:
    healthcheck:
      test:
        - CMD
        - node
        - -e
        - >-
          fetch('http://127.0.0.1:6001/',{redirect:'error',signal:AbortSignal.timeout(3000)})
          .then(async r=>process.exit(r.status===200 && (await r.text()).includes('<title')?0:1))
          .catch(()=>process.exit(1))
      interval: 60s
      timeout: 5s
      retries: 3
      start_period: 60s
```

Before deployment, verify the resolved project differs only by the intended check, review unhealthy-state automation and preserve the previous configuration and image. Each service needs an approved recreation and a brief interruption. Verify Docker health and independent endpoint access afterward. Rollback requires restoring the previous configuration and recreating the affected service with its original image.

## Local connection expiry

For Seerr, qBittorrent and Jellyfin, the collector opens a Connections incident in the final tenth of the local key lifetime, capped at seven days. Expiry closes the warning and opens a separate incident so an acknowledged reminder cannot hide loss of access. Removing a key closes the incident as disconnected. These checks use local expiry records only.

In **Media apps → Connection**, choose the number of days from today and **Extend local access**. MCP can prepare the same approval with `homelab_preview_renewal(app="jellyfin", days=90)`. The new expiry must be later. Approval verifies the existing key against the same application before storing a new protected copy. This changes only local access. To rotate a server key, replace it in its owning application, then enter the replacement in the native connection form. Expired keys and changed instances require a new connection.

## Data and trust boundary

Under **Inventory → Service**, search by Windows service name or display name. **Needs** and **Used by** count direct links between observed Windows services. **Inspect** includes the exact name, process ID when present, running dependent count and whether the service reported accepting stop requests. This flag cannot establish permission or whether stopping is safe. **Impact** traces possible consequences without changing the service. Configured startup requirements alone cannot prove a runtime outage.

Windows CIM supplies the service inventory and Win32_DependentService links. **Partial** indicates at least one endpoint outside the observed services, such as a driver. An unavailable dependency query leaves counts unknown. Impact withholds recovery order when any reached service has incomplete evidence. Search with `homelab_components(kind="service", query="Dnscache")`, then pass the ID to `homelab_component` for direct links or `homelab_impact(component_id=…, kind="service")` for the trace. Check freshness, `serviceCoverage` and `incompleteServices` before relying on counts.

The local process queries the desktop-linux Docker CLI, Windows services, tasks and logical disks and the installed AWAC win_pipe client through AWAC-Telemetry. Up to three probes run concurrently with subprocess deadlines of at most 20 seconds each and a default of 60 seconds between rounds. PowerShell inventory jobs run one at a time to limit memory spikes. SQLite writes remain serialized. No remote scans or automatic inference. Missing sources show errors and retain last known data. The visible local view checks every two seconds with If-None-Match. An unchanged snapshot returns HTTP 304 without a body. Updated snapshots support gzip. Cached observations show as stale during startup. The collector retries after 15 seconds on an unexpected failure. Click the collector count for timing and coverage. Stale observations remain searchable. Check timestamps before relying on them.

GET /api/topology on the ephemeral IPv4 loopback port requires the launch bearer token. Returns sources keyed by collector with Unix observation time, nodes keyed by identity, directed edges from a to b, optional error class, and up to 200 recent lifecycle or state changes across sources. Windows and media settings are queried separately on demand. The native window supplies authorization directly on local API requests. Keep the Windows account private. There is no protection against a compromised local account. Docker access uses the current user's privileges.

The SQLite WAL database in %LOCALAPPDATA%\HomelabVisualizer stores one successful snapshot per source and the bounded change log. Uninstall retains it. With the app stopped, back up the directory before upgrades. Restore the entire saved directory with the corresponding app version. Full exports and the database include internal names, paths, addresses and environment key names. Keep them private. Docker CLI output includes only exact approved non-secret environment choices. Other values stay inside Docker. Compose and .env parsers read local files in memory and retain recognized key names and value states only. Local SQLite is ACL-protected on new installs. It is not encrypted at rest.

## Network and proxy evidence

Open **Inventory → Proxy route** to trace a configured root location through its CoreDNS template, matching Docker port publications, certificate and upstream. The parser reads the single-label wildcard A templates in D:/Docker/private-dns/Corefile and generated numeric proxy_host files under D:/Docker/Volumes/nginx-proxy-manager/data/nginx. It does not evaluate arbitrary regular expressions or includes. Unsupported proxy files count against coverage. Public leaves are read only from custom_ssl/npm-<number>/fullchain.pem under that data directory. The date check warns within 30 days. The hostname check compares the configured leaf's subject alternative names with each HTTPS hostname. It does not check chain trust or perform a TLS handshake.

**Settings → CoreDNS** compares each zone’s stored TTL with its last verified change. Run **Verification → Run checks** to populate the UDP and TCP column. A dash means no fresh passing check matches the current file and deployment. Drift is reported without changing DNS. In MCP use `homelab_settings(query="CoreDNS")` then `homelab_preview` with the returned zone target and `{"ttl":120}` for a 120-second preview.

**Inventory → DNS → Review TTL** previews one wildcard A record change in the recognized two-zone Corefile. Enter seconds, choose **Check DNS**, then **Save patch**. Both zones must match the running container over UDP and TCP. Proxy names are configuration matches, not observed traffic. MCP exposes the same review through `homelab_review_dns` with the ID from `homelab_components(kind="dns")`. The patch is local and may contain private addresses. For a byte-preserving rehearsal on a copy use `git -c core.autocrlf=false apply --no-index change.patch` and add `--reverse` to undo. Review again after any source edit. For live deployment choose **Review change** or use `homelab_preview_dns` and confirm the exact plan. The collector verifies a DPAPI backup, checks the file and container again, then uses an NTFS transaction. CoreDNS reloads automatically. Both zones must pass UDP and TCP checks. If verification fails, the app attempts to restore the original only while the file matches the approved change. On conflict or interruption, check History and reconcile the Corefile before further edits. After success, use History to preview a reversal.

**Verification → Run checks** also tests one wildcard A answer per supported zone on the local private CoreDNS instance. The check compares address and TTL separately over UDP and TCP. It requires the recognized image and Compose service, a read-only Corefile mount, both port publications and a local Tailscale-range address. It skips more than eight templates. Missing answers or unsupported responses stay unknown. It does not test remote clients, recursive resolvers, other record types or every name in a zone.

Use **homelab_components** with kind `dns` or `proxy`, then pass the ID to **homelab_verify**. Selecting a result in Verification also gives a direct link to its inventory table.

Mappings require matching Docker mounts and a unique alias or DNS name on a shared network. Host targets, unavailable sources and ambiguous matches remain unresolved. Select the collector count to see timestamps, errors and Windows TCP state totals. Filter by listener, interface or route to see binding scopes, process links, local addresses, active routes and counters. Interface throughput is a mean over successive observations when counters did not reset. Same-binding edges indicate matching addresses and ports only. Full exports include private network metadata.

## Windows automation and WSL

For Nginx Proxy Manager, open **Containers → Manage → Compose file** to edit the saved time zone or restart policy. The reviewed installation uses different Docker and deployment-map overrides. Preview validates both lists. The deployment map omits Docker’s restricted port bindings, so keep the proxy running until the owner reconciles the two configurations. File edits leave listeners, routes and the running container unchanged.

For a blocked Docker disk cleanup, open the incident or scheduled task and select **Conflicts**. Homelab compares the next two-hour cleanup with daily HEVC, torrent cleanup, WUD, Nextcloud and PhotoPrism job starts. When those schedules are confirmed, a suggested time maximizes the gap from those starts among whole-hour slots on the same day. Running jobs can still overlap. MCP includes the comparison in `homelab_task_runs` under `schedule.cleanupWindow`.

Under **Settings → Kuma task age**, select a linked task to change how long its last run counts as recent. MCP exposes `maxAgeMinutes` and its supported choices. Preview checks the collector version and live Kuma registration. History can restore the old limit while the file still matches. The collector reads the limit on its next run. Changing it leaves failures and schedules intact.

For a Kuma push check, open the monitor and choose **Task**, **Container**, **Service** or **Disk** to inspect its collector target. The collector compares monitor IDs and one-time proofs from the local push registrations. Push tokens stay at their respective sources. A link requires a single matching resource in current inventory. A configured check does not establish the cause of a failure. **Related** groups open alerts sharing that target. MCP returns `pushTargetId` for the linked component.

When Docker disk cleanup fails while waiting only for Docker Desktop Autostart, open **Incidents → Autostart task** to review the launcher. The collector matches a complete coordination log block to a failed scheduler run. It reports recovery task counts and whether the engine answered during recovery. These describe that run only. MCP includes `compaction` in the matching task run and incident failure.

In **Operations → Task verification**, open **HEVC Unattended Coordinator → Timeline**. The latest recognized HEVC log message has its own timestamp alongside scheduler events. A maintenance pause can end with a zero exit code. A staging check can refer to a previous commit. Neither proves a new encode. MCP returns the same message in `homelab_task_runs` as `hevcLog`.

The collector retains up to 20 scheduler events for this task separately. It requires one RunOnce log within ten seconds of a recorded start and checks the filename, process ID in the header and expected script. This is a time match. Only known labels and timestamps from the last 64 KiB are shown. Missing or ambiguous evidence leaves the scheduler record alone.

For **SHAHM Maintenance - Updates**, open **Operations → Task verification → Packages** or inspect the current incident. When the task is present, the collector also reads up to 20 scheduler events for it at startup, hourly and after event gaps. These stay separate from the busy general event stream. Select a retained run to compare failed WinGet targets with the current account’s portable package registrations. Hover over **User install** for the version before the attempt and the observation time. A dash indicates unavailable evidence. A matching version does not prove which installer changed it. MCP exposes `previous`, `target` and `userVersion` when available in `upgradeFailures` on each `homelab_task_runs` row. The collector checks local Updates reports up to 128 KiB created in the first seconds of the run. Attribution requires a unique match by time and a matching failure total. Missing evidence leaves the scheduler result alone. An elevation conflict requires a standard user session for user-scoped packages.

Open Operations → Scheduled tasks to search task names, principals, run levels, result codes and trigger text. Upcoming sorts future scheduled times. Event log only means the definition is missing from the local inventory. Scheduler results and execution events can refer to different runs. Select a name or event outcome for its evidence.

**Current schedule** shows the visible Windows task’s trigger type, start, repetition interval and run policy. It omits calendar exceptions and event filters. MCP returns the same summary in homelab_task_runs with separate Windows and event log timestamps. Task verification compares the latest reported outcome’s definition at first observation with the current definition. Partial means the collector lacks a registration fingerprint for one of those observations, including runs retained across the upgrade. Matched cannot establish what ran before the first observation.

The Windows collector computes a local digest of each readable registration, including hidden tasks. It reuses static definitions in memory only when the task list and fingerprints match. It reads run details and rechecks script files on every scan. A changed or incomplete index requires a full definition read. Collectors and homelab_status report Full or Rechecked. Registration XML stays inside the inventory process.

Read broker schedules requests a snapshot of seven specific maintenance tasks for AWAC, Dynamic Island, WhisperSubs and WUD. The optional broker returns schedule, state, missed count, times and last result only. The local view discards this supplemental snapshot after 90 seconds. A schedule alone cannot establish a matching task definition or a successful application run. No task actions or arguments are returned by this route.

Filter by task and select a task to see its principal, triggers, timing, last scheduler result, run policy, executable actions and recognized script paths. Configured actions are separate from observed executions. The Events probe reads the [Windows Event Log](https://learn.microsoft.com/en-us/windows/win32/api/winevt/nf-winevt-evtquery) newest first, stopping at the last saved record ID and timestamp or 500 matching events. A [Windows subscription](https://learn.microsoft.com/en-us/windows/win32/api/winevt/nf-winevt-evtsubscribe) requests an extra Events refresh for failed starts, terminations, launch failures and nonzero action results. After the first scan, scheduler failures can refresh the dashboard while slower inventory checks are still running. Windows signals the open dashboard or tray when a snapshot changes. Routine scans and polling continue if notifications are unavailable. A missing overlap marks a gap. It retains 2,000 records. Timeline shows one run at a time, starting with the run behind the reported outcome when available. Choose an earlier run or filter to Needs review. Missing starts or completions leave incomplete evidence. A scheduler completion does not verify application success. A nonzero action result needs review against the program's own exit conventions. The collector never executes a discovered script or exports task arguments. Exports include principal names and paths.

Process identities include host, PID and creation time. Parent links require a strictly older process. Service links use the sampled service PID and exclude newer replacement processes. Process churn is omitted from the change log. Snapshot sampling can miss short runs. WSL discovery reads current-user registrations and the running list without starting distributions or entering them. Storage and backups shows host allocation for registered WSL 2 system disks and Docker Desktop’s configured data disk. The 24-hour change compares completed hourly averages for the same file when both samples exist. Guest free space is unknown.

For Prowlarr, Sonarr, Radarr and Lidarr, **Compose file → Edit environment** offers **Preview file** and **Preview deployment** for `TZ` and `S6_VERBOSITY`. Deployment saves the canonical file and replaces only the selected service. Searches can fail during the interruption. Use the deployment preview directly while Docker and the file match. MCP supports `homelab_preview_compose_file` with `recreate=true` for this operation.

The deployment requires the reviewed service and network model, matching local image, healthy application, no queued commands, a checked scheduled backup within seven days and clear maintenance interlocks. Sonarr, Radarr and Lidarr also require empty download and import queues. Additional Compose layers must leave this service unchanged. If the creation hash differs, the original memory limits must reproduce it and current Docker limits must match the file. The service keeps its existing configuration directory. No image pull, build or dependency restart is requested. History can reverse a verified deployment if the replacement and sources still match. A failed check triggers conditional restoration. Ambiguous timeouts require inspection. Rollback cannot restore interrupted requests or application data changes.

**Compose file → Edit health check** changes the interval, timeout, startup grace and retry count of existing checks in supported canonical files. Settings compares these with Docker. The probe command stays untouched. MCP accepts individual settings under `probes/project/service` through `homelab_preview`. Durations use seconds such as `30s` and the retry count is a string. Recreating the service is a separate operation.

For supported containers, choose **Compose file → Edit memory limits** or open **Settings** and select the container. The second limit includes RAM and swap together. **Preview file** saves limits for a future recreation. **Preview Docker** changes the running container only and can apply the saved values directly. Both require approval. Existing RAM alerts pause if the running cap changes. To restore, open History while the container and source still match.

Live changes require a healthy service, verified Compose ownership, finite limits and Docker Desktop cgroup v2 readback. Before decreasing limits the editor checks for 20% or 64 MiB of RAM headroom, whichever is larger, and 32 MiB above any active swap use. A later spike can still stop a workload. The collector verifies the kernel limits, container identity and health after updating. MCP offers `homelab_preview_memory` for the live action. MCP lists both choices under `limits/project/service` and accepts the pair through `homelab_preview_compose_file` using the returned `fileTarget`.

Under **Settings → WSL 2**, preview edits to existing `.wslconfig` entries for memory (2–32 GB), swap (0–16 GB) and automatic memory reclamation. These are editor limits. The collector verifies the stored file and leaves WSL and Docker running. [WSL reads these settings at startup](https://learn.microsoft.com/en-us/windows/wsl/wsl-config). History can restore the previous values if the file still matches. MCP uses target `wsl/resources`. The two PowerShell probes require a local execution policy that permits the scripts.

**Operations → Collectors → Events** shows the notification mode. In MCP use `homelab_status().collectors.Events`. When consecutive reads overlap, `failureRead` retains the newest observed failure time and event-to-collection delay in milliseconds. A burst can produce a single observation. Full scans and the dashboard refresh interval can delay display. This measurement excludes rendering and notification delivery.

Operations → Task verification groups events by task and run instance. Time triggers, manual launches, startup and logon are separate evidence. An action is reported as returning zero only with matching action starts and successful finishes and a completed scheduler run. Execution entries can exist without access to task definitions. When available, a versioned result includes a fingerprint of observed registration metadata, action paths and indexed script hashes. A changed fingerprint invalidates that association. It cannot establish which bytes executed before collection. Loss of retained events closes an incident as expired evidence.

In **Operations → WUD updates**, **Docker now** shows the current container with the same name. **Started later** flags a start after the report file timestamp. Inspect for exact times. Use **Settings** to open the current container by ID when both sources are fresh. MCP exposes `dockerByName` in `homelab_components(source="WUD",kind="update")`. Its ID can scope `homelab_settings(component_id=…)`. A restart or replacement may separate these readings.

**Draft limits** opens a local Compose draft for the reviewed managed WUD 9.9.0 image. The visualizer accepts 1–4 simultaneous requests per public registry. Docker Hub, GitHub and LinuxServer use the HUB, GHCR and LSCR keys respectively. Docker values are from container creation. Higher limits may trigger throttling. The draft does not control pulls, watcher timing, automatic triggers or the managed update bridge.

**Edit limits** opens the saved values in the third Compose layer, `compose.bi-daily-only.yaml`. Only recognized quoted values with no later override are editable. Preview checks the complete merged model with secret references unresolved. Saving leaves the running container and local draft unchanged. The new values take effect on recreation. From MCP, use `homelab_preview_compose_file(target="compose/wud/wud",values={"WUD_REGISTRY_HUB_PUBLIC_CONCURRENCY":"2"})` to preview the file change.

Use `homelab_compose_review(target="compose/wud/wud",values={"WUD_REGISTRY_HUB_PUBLIC_CONCURRENCY":"2"})` to check a proposed change without saving. The same target and values work with `homelab_preview`. Approval stages a local override only. A different WUD image requires another review before these controls become available.

The WUD dashboard also reads up to eight automatic coordinator reports under V19-Automatic/Reports. It uses bounded filenames, timestamps, report hashes, selected outcome categories and two recognized wait targets. It does not return raw errors, approvals or commands. Open the coordinator to compare prior outcomes and inspect linked scheduler evidence. A reported timeout is historical. Confirm current ownership before any intervention.

## Maintenance review

Open Operations → Maintenance review or use the link in Settings → Compose. Choose Check maintenance to refresh the saved evidence. Configure.ps1 -ReviewMaintenance performs the same read. Use -Maintenance for the last result. The review becomes historical after 90 seconds. Check the Windows and optional broker observation times separately. The scheduled V19 wait rule is identified by the runner's file hash. Open a matching task to inspect its evidence.

Recognized tasks named in the latest WUD wait appear first after the policy. For the root AWAC Mobile Web task, the review also reads up to 256 scheduler events with ID 322. It counts consecutive skipped launches naming the same running instance. The sample covers retained events only and cannot prove continuous execution or overlap with an earlier update. The result and timestamp come from a separate scheduler observation. Inspect the row for the report time. Multiple paths with the same task name are ambiguous. MCP exposes the same comparison under `homelab_maintenance(run=True)` as `reportedWaits`, with separate `windows` and `broker` scan times. A missing task or zero busy count cannot establish readiness.

Requests can outlive the process that created them. A recognized label cannot verify the current owner. Lock file presence cannot establish ownership. AWAC gate activity is a sample. The review never clears markers, acquires coordinator locks or grants deployment clearance.

The review reads up to 128 WUD attempt journals and compares the latest receipt per container with Docker and its local recovery image. It hashes up to 256 MiB per data.tar and 512 MiB total against the adjacent checksum files. A checksum match leaves restore behavior untested. Diagnostics include aggregate results only.

For **Open WebUI**, a checked receipt also requires an in-memory database check. The reviewer reads the root database and write-ahead log from a checksum-matched plain tar. It validates [SQLite WAL checksums and commit boundaries](https://www.sqlite.org/fileformat2.html#walformat), copies the reconstructed database into a second in-memory database using SQLite's backup API and checks the user, chat and auth tables, full SQLite integrity and foreign keys. It never extracts a file to disk. Limits are 32 MiB per archive, 511 entries, 12 MiB per database, 8 MiB per log and 4 KiB pages. Unsupported layouts and ambiguous journals stay unverified. **Deployment** shows the update attempt time. Check for newer changes and test application recovery separately.

Compose staging binds the preview to the observed WUD policy digest and V19 baseline status. Review and stage again if they change or the override predates 0.16. The stack owner still controls deployment.

## Storage and task evidence

Open **AWAC - WhisperSubs Kuma Maintenance** from Incidents or Operations → Task verification and select **Check sync**. MCP exposes the same read through `homelab_sync_check()`. Each check times the visualizer account's AWAC status and telemetry requests independently, with a three-second timeout per call. It shows the last collected Windows action and counts runs with complete timing that overlap a logged pipe read timeout. A run with multiple matching timeouts counts once. Only the bounded retained history is included.

Kuma rows match the WhisperSubs label prefix. They describe monitor health independently of whether maintenance was synchronized. Check the observation times and current flags. A successful read here cannot establish which earlier operation timed out, what access the scheduled task had, or whether Kuma accepted any maintenance change. This check does not run the scheduled task or change AWAC or Kuma.

**Check sync** also reads the dedicated GPU maintenance switch directly from Kuma using a read-only SQLite query. Comparison requires one manual record with the reviewed title, exactly GPU Worker Health (110) and Chunk Proxy Health (111), and no status pages. Translation Progress appears in the name-based health list only. Training with WhisperSubs closed and zero tickets implies On. A ready controller with WhisperSubs open implies Off. Other combinations leave the target unknown. MCP exposes this comparison under `maintenance` in `homelab_sync_check`. A match between separate reads cannot establish who set the switch.

For the WhisperSubs Kuma Maintenance task, the Events collector reads up to 64 KiB and the last 180 lines of the AWAC whispersubs-monitor-v15 sync.log. Only UTC timestamps and categories are retained. The exact worker message `PASS: maintenance state verified` and categorized holds appear beside a scheduler run only when exactly one completed run spans the timestamp. **Check sync** and `homelab_sync_check` count runs with verification records independently of timeout overlaps. A logged pass records what the worker reported. Current maintenance state still requires independent verification. A concurrent hold flags the run for review even when the action returned zero. Timing cannot establish a cause or identify the affected pipe. Diagnostics include aggregate counts and the last hold time. Component briefs can use scoped counts without log text. No missing log or absence of a hold is proof of a successful sync.

Windows CIM supplies drive and partition mappings and logical disk throughput. Device IDs use hashes. A shared reported drive warrants review even if drive letters differ. The PhotoPrism backup collector lists up to 100 matching directory candidates beneath D:/Docker/Backups/PhotoPrism. Source association is inferred from the root name. Directory dates and section names cannot verify contents, integrity or restoration. Tailscale connection modes reflect the local status command. UDP bindings are grouped by address and sampled PID.

Scheduled script discovery permits literal local paths under D:/Docker/Automation, D:/Docker/Maintenance, D:/Docker/Compose, D:/Scripts and the AWAC installation. It skips linked paths and files over 256 KiB, inspects up to 64 direct scripts and 80 total, and follows one level of literal VBScript references. PowerShell AST summaries expose selected operation categories and try-block counts. Scripts are never invoked. Static references and same-hash candidates require review. No deletion is proposed.

**Check sync** is also available from WUD automatic updates when the latest attempt names the WhisperSubs task. On demand, it reads up to 576 KiB and 12,000 lines each from the current and previous sync logs. History counts distinct timestamp and category pairs. A WUD attempt can overlap several hold categories and counts once in each. A match establishes timing only. Earlier files, missing entries and activity outside the sampled logs remain unknown.

## Environment registry

In **Environment** and **Settings**, click an owner's **Access** entry to see its available controls. Read-only owners open their full list. Enter `:manage` in search to hide read-only fields, or add a search term such as `:manage OLLAMA`. Clear search to return to the regular list. MCP supports `homelab_environment(view="managed")` and `homelab_settings(managed_only=True)`. These include preview, tracking and draft actions. The access label determines what can actually change.

**Settings → Ollama or Ollama CPU → Compare** shows Docker creation values beside literal entries from the deployment map. In Environment, select a supported key and choose **Track**. Only the recognized Ollama image, project and service combinations qualify. The app compares context length, flash attention, keep alive, KV cache format, maximum loaded models, parallel requests and Vulkan when present. Recognized CUDA, HIP and NVIDIA visibility values and the Ollama listen address are also available for tracking. Unrecognized device identifiers stay masked. The comparison shows Docker’s GPU request separately. Neither a device mask nor a request proves current GPU use. MCP container inventory reports `gpuRequest` without device IDs or driver options. It ignores unrelated variables. Unrecognized creation values or duplicate keys prevent adoption.

**Track values** records a baseline for this container in the local registry after approval. A change in the recognized values shows as drift. A different container ID with matching values shows as replaced. Recheck before updating the baseline or stopping tracking. Neither operation can change the workload. These keys are unavailable for drafts and profiles.

Use `homelab_settings(target="ollama/ollama")` or `ollama/ollama-cpu`. Pass the same target to `homelab_preview_tracking` with `adopt` or `external`. In `homelab_environment`, `mapStatus` compares the current map and Docker values separately from `status` for files listed in container labels. Different file lists or an inaccessible override leave the actual deployment source uncertain. The comparison reads bounded mapped files and never substitutes them for missing label sources.

For a recognized Ollama container, Environment compares supported values against the immutable image, deployment map and Docker creation settings. A matching image value does not establish where it came from. An omitted map entry remains unverified even when the image matches. Other containers sharing the image keep Ollama-specific values masked.

The [Ollama keep-alive setting](https://docs.ollama.com/faq) can be overridden by a request. Creation values alone cannot establish live model behavior. Check **Settings → AWAC** for controller and gateway evidence.

Open Environment for one row per container and variable, or per Windows scope and variable. The table combines the last scan with live adapter checks. Use Review to see incomplete coverage, differing values and stale evidence. Filter by multiple terms such as `radarr tz`, use `=TZ` for an exact key or `@local-radarr` for an exact owner. Inspect shows the declaration chain, coverage and scan time. Same key and Same owner reset the filter. Enter opens the available editor or the evidence when read-only. Edit draft stages Compose preferences locally after review. Open a container and use **Files** to compare or export.

Select a container in Environment to compare its image defaults, highest recognized declarations and values at creation. Search **Overrides image** across owners for readable differences, including settings that match the file. A matching image value can also have been set explicitly. **Added at creation** identifies a key absent from the image. **Image only** identifies a key absent from the container. These comparisons cannot establish what a running application uses internally.

Select an editable key that differs from the image and choose **Edit draft**. **Use image** copies just the named key into the form. Preview shows the proposed pin. The pin is a literal value and will not follow later image updates. Cancel discards the edit.

The first Environment request reads up to 128 distinct Docker image IDs with the same non-secret allowlist as the container inventory. The last successful batch is cached in memory by immutable ID. If inspection fails, the image column is omitted and Inspect shows Unavailable. The API returns imageIds by container, imageDefault on covered rows and imageComparison separately from file status.

Declared is the highest recognized declaration or Windows scope value. Observed refers to Docker's creation environment, the new-process environment for supported Windows settings, or key presence in the inventory process. A dash indicates missing evidence. Dots mark masked values. Name only indicates masked Windows presence. No declaration means none was found in the inspected sources. Partial means a source was skipped. Not compared keeps protected values opaque. File-only and interpolation candidates do not prove runtime use.

Open **Environment → Source files** to review skipped inputs first. **All sources** lists each file use per container, including base files, ordered overrides, environment files and optional project inputs found during the scan. The Keys column counts recognized declarations for that container. A zero can mean a file only changes other properties. **Show variables** opens the container. For a single container use **Files → Source files**. Use **All variables → Compare files** to compare declarations across containers.

Use `homelab_environment(view="files")` for the same evidence. Filter by `component_id` or search a returned `fileId` in the files and layers views. File IDs group the recorded path across containers. A skipped filename from a Docker label cannot establish that the file still exists. The response omits full paths and file contents. Check `missing` for stale Docker evidence.

**Source files → Deployment map** compares the order of the base file and overrides recorded by Docker with the current project map. Double-click a container or choose **Compare layers** to jump to the first difference. **All containers** returns to your selection. **Show variables** opens the same container. Hover over a filename for its path ID. A matching path does not verify the file contents or the running configuration.

Use `homelab_environment(view="deployment")` for the ordered comparisons, including containers without editable preferences. Filter by component ID or search a filename or file ID. Map only and Docker only describe one position in the list. A different order can move the same file to another position. Missing service mappings remain unverified. This comparison does not open additional Compose files or replace skipped inputs with mapped files.

YAML inventory rejects duplicate keys, aliases, merges and unsupported tags. Port sequences marked `!override` do not affect the environment inventory. Deployment review remains stricter. External includes and service inheritance leave coverage partial. Other recognized declarations remain available when an environment file fails.

Search Windows machine, user and process keys, Docker container keys and Compose declarations. Select a key for its consumers across scopes. Sources are labeled files under D:/Docker/Compose, D:/Docker/private-dns and D:/Docker/rustdesk. Additional labeled overrides are permitted under D:/Docker/Maintenance/WUD-Custom-Updates and D:/Docker/Maintenance/Container-Renames/overrides. The parser accepts JSON, YAML mappings and lists and bounded env_file references. It resolves relative paths from the first file's directory and rejects traversal and linked files.

Search Environment for an input name such as `ZONE` to see declarations that use it. **Uses ZONE** identifies a standalone `$ZONE` or braced references such as `${ZONE}` and `${ZONE:-UTC}`. Compare files includes overridden references and project candidates. The collector keeps only input names and skips ambiguous, nested or escaped expressions and values with more than 16 distinct inputs. Single quotes in Compose YAML still allow interpolation. Single quotes around values in a normal env file suppress it.

Inventory recognizes [Compose environment file options](https://docs.docker.com/reference/compose-file/container-spec/#env_file) in list entries. An absent optional file is shown in Source files without marking the project incomplete. Unreadable files still count against coverage. Raw files preserve literal quotes and dollar signs and never contribute interpolation references. MCP exposes these details in `homelab_environment(view="files")`.

Inspect → **Usage** links a variable to a possible input in the same service’s project .env. From a candidate, see possible uses in services that share that candidate file. Same env file lists other services declaring the exact key through that file. Press Enter or double-click a row to focus the matching variable and container. The app does not resolve expressions or assume which file supplied the runtime value.

Within the observed declarations, explicit environment entries take precedence over env_file entries, then later entries win. Highest observed means only the highest recognized declaration. Shell overrides, alternate project directories, resets, aliases, complex quoting and interpolation can change the result. Project .env candidates are excluded from blank templates unless a key has another source. Docker inspect shows the environment at container creation. Equality of masked values is unknown.

Choose Compose vs Docker to compare the highest observed declaration for each supported preference with the container at creation. Only recognized non-secret literals are shown. Masked values, skipped inputs and unresolved expressions cannot establish a match. Select a consumer to open its registry, or expand a filename to see its path. Coverage gaps groups skipped references by container and reason. A clean comparison covers only the displayed settings.

In Environment, open a container and choose **Files → Save blank template**. The new `.env.example` contains blank assignments for valid variable names across all pages of the filtered results. Use All rows first to include collapsed names. The menu shows the key count. A project candidate by itself is excluded.

**Files → Compare local .env** works with a current Docker snapshot, even for read-only containers. Filter the table by key or reference. Checked rows stay selected when filtered. **Load selected** opens the Compose editor when a single supported service owns the selection. It does not save a draft until you review and approve it.

The **Pass through** rule identifies Compose environment entries that request a same-name input. A bare list key and a null mapping request this lookup. An explicit empty string does not. The original declaration remains available in MCP layers.

In **Environment → Inputs**, select a reference to see whether the input name exists in a new Windows session and whether the target variable was present, absent or empty when Docker created the container. MCP returns these states as `windowsSession` and `containerValue` in `homelab_environment(view="inputs")`. Presence does not establish which source won or whether two values match.

Comparison requires UTF-8 and is limited to 256 KiB and 512 simple entries. It checks empty and unset declarations and standalone or simple braced references within that draft. External references, cycles and duplicate keys are rejected. Select supported literal values to import into a service draft. Unselected keys keep their staged setting if one exists. Empty, unsupported, unset and referenced values remain comparison-only. The original file stays in the local view. Only supported choices can be submitted for preview or saved in a profile. Try the included .env.example. Comparison never publishes a file or recreates a container.

In Settings, **File + draft** means you can edit a saved Compose file or stage a local draft. **File + deploy** also offers a deployment preview with readiness checks before recreation. In MCP, use `fileTarget` from `homelab_settings` and check `canRecreate` before requesting deployment.

Seerr and FlareSolverr support **Log level** in their mapped Compose files. Choose `info`, `warn` or `error`. Raising the threshold hides less severe messages after the next recreation. Changing this setting leaves running services alone.

For containers with recognized TZ, LANG, S6_VERBOSITY or AIO_LOG_LEVEL choices, use Draft changes. Only exact, unique matches from the allowlist are visible. Choose values and review observed sources, precedence and possible interruption. The download contains explicitly selected keys and a comment identifying the container. It is a partial draft. Replacing an existing file with it can lose unrelated settings. Validate application support and ownership separately. The visualizer never publishes this draft.

**PhotoPrism** also supports indexing worker and log level drafts on the identified PhotoPrism service. Use whichever of `PHOTOPRISM_WORKERS` or `PHOTOPRISM_INDEX_WORKERS` Docker reports. Ambiguous names stay read-only. The visualizer offers `auto` and 1–16 workers, and `info`, `warning` or `error` for `PHOTOPRISM_LOG_LEVEL`. These are local editor limits. Higher indexing concurrency can increase CPU and memory use.

**Check impact → Preferences** compares Docker, the mapped project, the proposal and the current [PhotoPrism configuration](https://docs.photoprism.app/getting-started/config-options/). The CLI can read settings from `options.yml` that override environment variables. Its report cannot establish what a running process loaded at startup. Check again after the owner recreates the service. Staging never restarts PhotoPrism.

An individual review runs a fixed `photoprism config --tsv` command only for a healthy, nonprivileged container with the expected storage mount and a matching local image. Filtering inside the container allows only known log settings and explicit worker counts. Unrecognized counts, debug or trace logging and unavailable reports leave the corresponding comparison unknown. Automatic scans and fleet reviews skip the command. MCP returns `applicationConfig` separately from the Compose checks for **homelab_compose_review** and **homelab_preview** on that target.

### Deploy a managed Compose stack

Open **Compose → Deploy…**. Paste or open a UTF-8 YAML or JSON file. Use **Override** for a second services mapping and **Inputs (.env)** for referenced non-secret preferences. Select **Review deployment**. Review the exact images, container changes and network in **Plan details**, then type the project name to enable deployment. Use **Saved stacks** to edit the merged configuration. Original files stay untouched.

- Use a unique project name starting with `hv-` and one to six services. Each needs a trusted local tagged image or repository digest with a built-in health check. The plan pins the local image ID. Only use images that can run with a read-only root, 32 MiB of temporary space at `/tmp`, dropped capabilities and 128 processes.
- Use environment mappings with supported preference values such as `TZ: UTC`. A value of `${TZ}` reads TZ from the Inputs editor. Keep credentials out of every editor. The override can replace image, individual environment keys, restart, mem_limit and cpus. Set dependencies in the base as a list of service names. Compose waits for healthy dependencies.
- Memory options are 128m, 256m, 512m and 1024m. CPUs range from 0.1 to 2. Restart accepts `"no"`, `on-failure` or `unless-stopped`. Defaults are 256m, 0.5 CPU and no restart.
- Without ports the network is internal. Publishing a TCP port such as `127.0.0.1:8080:80` allows outbound bridge access. Updates preserve the isolation mode. Builds, commands, host mounts, privileged settings and external projects are rejected.

For persistent data, declare `volumes: {store: {}}` at the top level and `volumes: ["store:/data"]` under the service. Map every volume declared by the image. Each project supports up to eight active named volumes, with one service and one directory per volume. Supported paths are `/data`, `/config`, `/storage`, `/var/lib/<name>` and `/app/data`, `/app/save`, `/app/config` or `/app/storage`.

Review **Storage** for the Docker name and action. Creation requires a free name. Reuse requires matching ownership, creation time, service, directory and image ID. Removing a stack keeps its volumes. **Saved stacks → Storage retained** reloads the last configuration for review. Missing, replaced or shared storage blocks reuse. **Rollback does not undo writes to a reused volume.** Keep independent application backups because writes inside volumes survive rollback.

### Save an existing Compose file

In **Compose > Edit draft**, select supported values, then **Check impact > Save file**. Compare the current file, proposal and Docker values. Saving changes existing literal preferences in the canonical JSON for supported services in unowned-services and standalone-migration. Docker keeps the old values until a separate recreation. Check the creation hash warning before deciding to proceed. The writer verifies the full merged model, protects the original with Windows DPAPI and uses an NTFS transaction. History can restore the matching file. A local draft is independent and may need refreshing.

MCP offers `homelab_preview_compose_file(target="compose/unowned-services/kavita", values={"TZ":"UTC"})`. Review the exact plan and service name before saving. The authenticated endpoints are `POST /api/config/preview` and `POST /api/config/apply`.

### FlareSolverr idle cleanup

Choose **Containers → FlareSolverr → Manage → Enable idle cleanup**. Use the same menu to disable it. The listener stays up. Chromium starts on demand. A browser session, unexpected process or active workload prevents cleanup. The collector checks on regular scans and waits at least 90 quiet seconds. When estimated reclaimable file cache exceeds 64 MiB it requests a trim, leaving about 32 MiB of that cache. The kernel decides how much to free. The next request may need to read browser files from disk.

This optional rule uses the Docker Desktop WSL distribution's Linux root context for a fixed cgroup v2 operation on the approved container only. No Windows elevation, container restart, global cache flush or change to Docker memory limits. Reapprove after container replacement or a cleanup script change. **Deferred** means the operation was unavailable or maintenance was busy. **Last cleanup** compares the container's total cgroup memory immediately before and after the request. Docker's usage figure can differ because it excludes inactive file cache.

Use `homelab_preview(target="idle/flaresolverr", values={"enabled":true})` and approve the fingerprint through `homelab_apply`. Set `enabled` to false to stop cleanup. See `homelab_status().flareIdle` for the last measurement. History records policy changes.

### Start, stop and restart

Open **Containers → Manage** on a visualizer-deployed service or one of the nineteen existing services listed below. Choose **Restart container**, **Stop container** or **Start container**. Check the exact name, service state and impact. Starting a service can resume jobs immediately. Stopping or restarting it interrupts current work. No other service is started or stopped by the command.

On a saved stack, **Service settings** keeps the original CPU, memory, restart policy and environment editor. For a service with dependencies, start its dependencies first and wait for Docker health. Stop dependent services before stopping or restarting their dependency. The detail view names the next service. Use **Manage → Open** to select it. MCP supplies the reason and component ID in `powerBlocker`. This covers declared Compose dependencies only.

The collector rechecks Docker identity, Compose hash, start time, health and policy under maintenance locks. Stop and restart request graceful shutdown without a forced kill. A timeout can leave Docker processing the operation. Check History and Docker before retrying. After an uncertain result, wait for the approval to expire and the operation to settle, then use **Manage → Accept current state**. This records the observed state without sending another Docker command. Start and restart require a new start time and healthy Docker status for verification. A separate inverse operation can change availability but cannot recover interrupted work.

MCP lists `powerActions` on eligible containers. Use `homelab_preview_container_action(component_id=..., action="restart")` and review the signed plan before applying it. The API accepts `uid` and `action` at `POST /api/power/preview`. The signed response and exact name as `confirm` go to `POST /api/power/apply`.

### Existing container restart policies

Open **Containers**, inspect a healthy service, then choose **Manage → Restart policy**. The menu marks the current setting. Review the change and confirm the exact container name. Docker updates the running container in place. The original Compose files stay unchanged, so recreation can replace this setting. Use History to restore it while the same instance, start time and policy still match.

Eight services have runtime controls tied to the deployment map. These are Uptime Kuma, CoreDNS, PostgreSQL and Redis in local-databases, both RustDesk servers, WUD and its event watcher. Check the interruption warning before stopping or restarting them. Keep independent access when working on DNS or remote access. Other clients and jobs are not stopped automatically.

The dashboard checks the container name, project, service, single instance, policy and ordered file list. It requires no declared upstream Compose dependencies on these eight containers. A changed file or map entry invalidates the signed preview. Docker labels supply comparison data only. These controls leave the saved files unchanged.

The other supported services are Dashboarr backend, qBittorrent, PhotoPrism, FlareSolverr, Prowlarr, Sonarr, Radarr, Lidarr, Audiobookshelf, Seerr and Kavita in their observed projects. The collector rejects duplicate instances, privileged containers, custom retry counts and auto-removal. Uncertain outcomes block further changes pending recovery review.

Use the ID of a current `homelab_components(kind="container")` row with `restartTarget` in `homelab_preview_restart_policy(component_id=..., policy="unless-stopped")`. Other choices are `no`, `on-failure` and `always`. The authenticated API accepts `uid` and `policy` at `POST /api/restart/preview`. Send the signed plan, fingerprint and exact name as `confirm` to `POST /api/restart/apply` only after approval.

### Managed service settings

For a deployed stack, open its container and choose **Manage**. You can also choose **Edit** on a supported variable in Environment. Adjust CPU, memory, restart policy or environment overrides. **Use image default** removes an override. Review checks live ownership and preserves deployed image IDs even if a local tag has moved. Service recreation loses temporary data.

MCP clients can use the version from `homelab_deployments` with `homelab_preview_stack_settings(project="hv-example", service="cache", version=1, values={"TZ":"UTC","mem_limit":"256m"})`. Use null to remove a supported environment override. Changes require confirmation and the project name. Stale versions require a fresh review.

To upgrade a service with one volume, open the saved stack and change only its image. Keep its mount unchanged. Review **Storage** for the generated destination. After approval, the collector stops the service, copies its volume using the pinned offline Python checker and verifies file hashes, ownership, modes and modification times before starting the new image. Reload the saved stack after upgrading to use the new volume name. History switches back to the original volume. Later writes stay on the copy.

Allow up to 512 MiB, 10,000 entries including the root, 20 levels and 25 seconds for copying and verification. Use ordinary files and directories without links, extended attributes or set-ID bits. Failed copies cannot be reused. Both volumes are on the same Docker host. Keep an independent backup.

To add or remove services, open **Saved stacks** and edit the services mapping. Review lists additions and removals. Existing host ports cannot transfer between services in the same change. The collector verifies the new service set and its health before stopping removed containers by ID. An unexpected network member or changed ownership blocks the operation.

To remove a whole stack, select the saved stack and choose **Review removal…** before editing, or call `homelab_preview_remove_stack(project)`. Check the listed services and confirm the exact name. History can recreate the approved configuration while its pinned images remain available. Temporary data is lost.

**History → Preview restore** prepares the previous configuration. Reversing a creation removes the owned containers and network. Recreation loses temporary data. A failed check attempts rollback when ownership is still verified. On timeout, interruption or uncertain rollback, inspect Docker and the receipt before any manual recovery. Further changes to that project stay blocked.

MCP exposes `homelab_deployments` and `homelab_preview_deployment(text, override, inputs)`. Use `homelab_apply` with the returned fingerprint within five minutes. Live deployment requires both the approval form and a matching project name. The local API uses GET `/api/deploy` and POST `/api/deploy/preview` and `/api/deploy/apply`. Apply requires the signed plan, fingerprint and exact project name in `confirm`.

### Compose recreation review

**Environment → Inspect override** opens the same review directly from the owner row as **Source files → Inspect project**. When the Ollama CPU creation hash can be reproduced from an earlier name and network definition, the review can export a checked alias-only override. This does not verify the missing file.

**Environment → Source files → Inspect project** compares the AWAC gateway and Ollama CPU against project definitions when their external overrides cannot be read. The gateway is outside the map's service list. Both comparisons are read-only. The known router build context is accepted for configuration inspection only. No image build runs.

In **Compose → Review all**, filter by model result and press Enter on a service for its checks. Review includes running services without editable preferences. The count outside review covers running containers without a usable project and service label pair. Ambiguous identities and unreadable source chains remain unverified. **Inspect** opens read-only checks. Network differences identify attachments seen only in Docker or only in the deployment map. A difference can be intentional. Check with the owner before any recreation.

Call **homelab_compose_review** with `target="all"` for the same fleet comparison. Use an exact `inspectable` target for field checks and file IDs that can be looked up in **homelab_environment** layers. For example, `homelab_compose_review(target="compose/local-monitoring/uptime-kuma")` returns the available checks including `networkChanges` when applicable. The `unidentified` count is separate from the service rows. Omit `values` for `readOnly` services. For editable services, optional `values` amend the current draft for this comparison only. A null entry inherits from the map. A stale draft is excluded. No files, drafts or containers change.

Review recognizes mapped local-monitoring, local-ai, local-databases, private-dns, RustDesk and WUD inputs. For these stacks the parser accepts port-list replacements and Compose checks the original files with interpolation and environment file resolution disabled. Only Kuma's known local build declaration is accepted. No build runs. Unresolved project variables leave the Compose hash unknown. A Windows drive path matching a Docker Desktop host mount only after translation leaves mount identity unverified.

In **Check impact → Services**, compare direct requirements and dependents from Docker labels and the mapped Compose project. These are declared relationships. Application connections can exist without declarations. MCP returns `links` and `linksCompared`. A null list means unavailable labels. An empty list means no direct links were observed in the available sources.

Use **Check recovery** for the fleet or **Recheck** for one service. Both support `refresh_maintenance=true` over MCP. Reviews use maintenance evidence from the last 90 seconds. **Checked** means the running image, previous image and archive checksum matched a successful receipt for this container ID and policy. Restoration remains untested. **No receipt** means the check found no matching receipt. **Unknown** means the evidence was unavailable. **Deployment** shows which task sources were available. Marker files alone cannot establish an active lock. Deployment stays blocked even if a model matches.

**Check impact → Summary** lists aliases that appear only in Docker or only in the mapped project, grouped by network. For Docker-only aliases, the review counts possible proxy routes and Kuma monitors from current observations. These are configured links. Zero cannot rule out other clients. Unavailable counts stay unknown.

Open **Services** to see the route or monitor, its state and how it reaches the alias. Click a client name or press Enter on its row for local details. Only a proxy or direct monitor sharing the affected Docker network counts. Monitors targeting the matched proxy also appear. MCP returns up to 25 `clients` per alias and an `omitted` count when truncated. Pass each `componentId` to **homelab_component** for current evidence.

With no preference changes, **Export aliases** saves a separate `.aliases.review.json` file for owner review. It requires Docker-only differences in the alias list, resolved inputs, no observed name conflicts and a full Compose merge that changes only those aliases. MCP returns `aliasChanges` and, for one service, `aliasDraftVerified`. The draft stays local. Verify clients and other differences with the deployment owner before any recreation.

**Hash only** means the recorded Compose hash differs and every other model check passed. An earlier hash match identifies settings that reproduced that hash. It does not establish the reason for the change or prove that every application setting matches. File order and staging are separate checks.

In Compose, select a service and choose Check impact to review its staged settings. To review an unsaved proposal, choose Edit draft and then Check impact. Back preserves the form. Copy review includes local source paths. Leave all keys on Inherit to check the deployment map alone, or select preferences to examine a proposed override. Review the observed values, mapped values and proposed result. Compare source order shows which files Docker recorded at creation and which files the owner maps today. Additional project layers may only affect other services.

The owner map is D:/Docker/Maintenance/Canonical-Docker-Deploy/deployment-map.json. Staging checks its project record and mapped input hashes as well as the original Docker labels. Recheck overrides saved before 0.19. An unreadable map leaves the project unverified.

For the standalone-migration and unowned-services JSON stacks, an explicit review runs local Docker Compose config against the mapped files. It disables automatic .env loading and env_file resolution. Unrecognized overlays, external inputs and [Compose variable interpolation](https://docs.docker.com/reference/compose-file/interpolation/) are unsupported. The proposed override goes to standard input. The comparison checks the entire resolved model for unrelated changes. The local process handles private configuration in memory. The local view gets selected preferences and comparison results. No native project output, environment dump or command diagnostics are exported. Do not enable tracebacks with local variable dumps when inspecting private configuration.

The mapped **local-proxy**, **local-webui** and **whispersubs-worker** stacks also support YAML comparisons. The reviewer checks each layer and disables interpolation and environment file resolution for model and draft output. It rejects anchors, duplicate YAML keys and external file directives. Unresolved references normally leave the Compose hash unknown. A missing swap limit is distinct from a verified combined memory and swap limit.

For **Open WebUI**, if the only reference is `WEBUI_SECRET_KEY`, a separate hash-only comparison can use the mapped project's `.env` file. It requires one plain assignment, no inherited override and an unchanged file fingerprint. Compose receives the file path. The dashboard and MCP report only whether the input reproduced the running hash. A match cannot establish which input file was used historically or authorize deployment.

The Preferences tab labels supported image defaults when the local image ID matches Docker. MCP returns these under `inherited`. The `portChanges` field identifies changed container ports without returning host addresses. An omitted host address leaves the default binding uncertain. No reachability check runs.

The comparison uses selected runtime fields. A differing configuration hash needs investigation and cannot identify a specific change. Masked values, application behavior, live DNS resolution and full security settings remain unverified. Check maintenance refreshes the WUD artifact and interlock evidence used for this point-in-time report. Download review saves the comparison, target identifiers, proposed preferences and impact counts. Keep it private.

For the two JSON stacks, when a hash differs, the app checks a bounded set of local JSON snapshots. It submits selected historical RAM and swap limits, names and network aliases as [Compose merge overrides](https://docs.docker.com/reference/compose-file/merge/) to the current project's hash calculation. A matching candidate reproduces the label. It cannot establish when or how the container was deployed. The current comparison still shows the difference.

The owner script requires an explicit recreation and provides no automatic rollback. This review grants no deployment permission. No owner script, lifecycle command or file replacement runs. Resolve differences, verify backups and rollback, coordinate maintenance and obtain separate approval before any production change.

### Compose overrides and profiles

In **Compose**, select the **Tracking** link for a service. **Track values** saves the supported non-secret Docker creation values for this project and service after approval. The baseline is independent of the staged draft. On refresh, Drift means the supported keys or values changed. Replaced means the container ID changed while those values matched. Unavailable means no eligible running instance could be compared. When both identity and values changed, the comparison shows Drift and flags the replacement.

**Update baseline** adopts the new values after review. **Stop tracking** removes the comparison and preserves the receipts and drafts. **Load tracked** fills only differing keys in the draft editor when all tracked keys are still supported and the draft source is current. Review the resulting override separately. Changing the baseline invalidates pending draft approvals. No reconciliation runs automatically.

In MCP, use `homelab_settings` with the exact `compose/project/service` target. Compare `effective` (at container creation), `tracked` (baseline) and `desired` (local draft). The service-wide `trackingStatus` is separate from the draft status. Use `homelab_preview_tracking` with `action="stage_tracked"` to preview the differing tracked values as a local draft. Tracking receipts use `environment/project/service` in History. Staging receipts use the Compose target. Neither operation publishes an override or recreates a container.

In Compose → Bulk edit, choose a variable or **Saved profile** and select one to eight services. Choose Inherit to remove a single override. A saved profile includes its base choices and applies only within its project scope. The table lists changed fields, the current Docker values and the proposed overrides. Skipped keys are unsupported on that service. Unrelated overrides stay in place. Changing the selection of variable, value or profile clears all checks. Services with changed sources require individual review.

Review each diff and the shared fingerprint. The app checks every selected source and revision before committing all overrides in one local transaction. No container is recreated. History shows a receipt per target with the same approval fingerprint.

For a batch, choose Preview restoration on the result screen to review the reverse changes. Approving restoration saves new revisions only if all targets still match. Later, use Preview restore from History for the batch or Load previous on an individual service. When a source changes, review that service separately.

Settings → Compose lists uniquely identified running services with supported choices and readable Compose files. Select Review, or use Env → Draft changes on a container. Inherit omits a key from the override. Select a value to pin it. The application compares the full proposed override with the staged revision, fingerprints the runtime identity, image ID, selected observations and labeled Compose sources, and checks the standalone JSON structure with Docker Compose. The check uses config with interpolation, env_file resolution, path resolution, normalization and whole-project consistency disabled. Standalone staging validation does not read the underlying project through Compose. Review recreation performs the separate mapped project comparison.

Preview staging and approve the exact fingerprint to store the override in local SQLite. A new check runs before writing. Download staged JSON rechecks the source and revision. Changed sources require review before export. Choose Load previous to review and restore the prior staged revision, or return all choices to Inherit to clear it. History tracks both operations. No deployment file, task, image or running container is modified. Verify the merged project, application semantics, maintenance locks and rollback readiness with the stack owner before a separate deployment.

Open a service draft and choose **Profiles** to store up to 50 named sets of supported choices. Profiles belong to a project unless you select All projects. Save profile creates an immutable entry. Save derived uses an existing base in this project or a shared base. Explicit choices override inherited values. Removing a referenced base is blocked. Load into draft updates matching fields in the current editor and leaves the rest unchanged. Profile names are visible locally. Keep secrets out of them.

## Local assistant

Open **Settings → AWAC** or choose **Placement** in the controller or a model's details. **Inspect** shows the requested and observed profile, or a runner's expected device and context alongside the gateway reading. The table adds an Expected column when the values differ. RP can place the 4B runner on Intel graphics while keeping Gemma on CUDA.

Use `homelab_settings(target="awac/residency")` for the same read-only comparison. A runner match requires a stable AWAC profile, current gateway evidence, a reviewed model name and digest, a compatible device and the expected token count. The device is the gateway identifier. Physical adapter identity is outside this check. A new model build needs review. The two samples can straddle a handoff. Refresh before acting on a discrepancy.

**Reported** limits come from AWAC's RP policy even while another profile is active. The comparison reuses scheduled readings. It does not load models, issue inference requests, change AWAC settings or authorize inference.

Choose **Settings → Local assistant → Edit** or use **Save as default** in an AI brief. Preview the gateway and preferred model, then approve the exact change. A saved preference never starts a model or requests a review. If the model leaves memory or its digest changes, select it again or choose **No preference**. History offers a restore preview when the previous selection can still be verified.

In MCP, read `homelab_settings(target="assistant")` for current choices. Use `homelab_preview(target="assistant", values={"endpoint":"https","model":"<exact choice>"})` for an approval preview. Use a JSON null for the model to clear it. Pass `model_id="saved"` to **homelab_local_review** to use both saved preferences. Omitting the model ID always returns evidence only.

Use `homelab_local_review(id=component_id, topic="operations")` for observations with evidence IDs, sources, timestamps and suggested checks. This reads the local inventory without contacting the model. The WUD coordinator brief includes the latest maintenance timeout, any unique scheduler timing match and retained overlap counts. These are historical observations. A timing match cannot establish a cause.

For a ranked review, choose an eligible resident model ID from `homelab_components(kind="model")` and pass `model_id`. The gateway defaults to loopback. Set `endpoint="https"` for AWAC HTTPS or `refresh=true` to bypass the cache. Changing resident models, devices, context sizes or placement epochs invalidates the previous ranking.

In **homelab_status**, `awac.availableForBrief` describes the last current telemetry sample. Check `awac.briefHold` when unavailable and `localAI` for this collector's review counts. A stable normal, RP, RP-Intel or large profile can serve an already resident 4B model. Before a new request the collector rechecks live controller readiness, workload gates, maintenance, training and placement. AWAC retains admission control.

New RAM alert requires a current running container, an explicit memory cap, no existing active rule and at least six Docker samples in the last hour. The peak must be at most 90%. The lower bound is five percentage points above the rounded-up peak or 60%, whichever is higher. The upper bound is ten points above that minimum, capped at 95%. The result must cite the observed peak. Changes affect only the visualizer alert. Use `Configure.ps1 -Brief <component-id>` for evidence. Add `-Explain` with a hashtable of topic, endpoint, model, digest and evidence fingerprint to request a review.

Click AI brief or press Ctrl+I. The selected topic shows up to five observations. Choose All evidence to see the rest. Select an evidence ID for its timestamp and suggested check. These work with no model loaded. A model review shows its top one to three citations first. Choose a gateway and an already resident 4B model for an optional review. The selectable gateways are AWAC loopback and its HTTPS endpoint. The local catalog comes from /api/tags and /api/ps. No model tag is assumed.

For containers, choose Configuration. Select a Compose comparison or reference count and choose **Compare files**. For coverage gaps choose **Environment**. Only counts enter the brief. Environment names, values and paths stay out of model requests. Diagnostics include counts across the last Docker snapshot.

For a current Kuma monitor with a unique possible target, Health compares its check with the available Docker probe, including a single resolved proxy upstream. The link is an inference. The two checks can cover different paths. Configuration identifies a retained change on the same component up to 15 minutes before or at the latest open incident. It cannot establish causality. Inspect → Activity shows retained changes and incident times for the selected identity. Scheduled tasks and executions use their scheduler timeline.

Inference receives bounded facts from a fixed vocabulary and numeric observations. No names, raw files, logs, user notes or arbitrary prompts are forwarded. The chosen model name is required for routing. The assistant returns validated evidence IDs and optionally an integer polling or RAM alert suggestion. The local view shows the corresponding deterministic checks. Suggestions require a separate preview and approval. The model has no tools for executing commands, managing residency or applying changes. One request runs at a time. A 64-entry cache expires after ten minutes. Ask again bypasses it. Catalog reads use three-second socket timeouts and chat uses 25 seconds. Review is deferred on contention or unavailable admission. Placement changes cause rejection.

## History limits

In **Settings → Homelab Visualizer**, select **Chart history** to edit the history limits together. Inspect a field to see stored counts. The chart range follows the time limit.

| Setting | Range | Default |
|---|---|---|
| Chart history | 1–24 hours | 24 hours |
| Reading limit per table | 0–1,000,000 points in steps of 1,000 | 0 (time limit only) |
| Hourly summaries | 1–30 days plus the current hour | 7 days |
| Closed incidents | 25–1,000 | 200 |
| Inventory changes | 25–500 | 500 |

The reading limit applies separately to resource samples and monitor heartbeats. The collector expires complete groups of readings with the same timestamp. The recent changes list holds at most 200 entries. Open incidents, approval receipts, Docker lifecycle events and backup files are outside these limits.

MCP can inspect `homelab_settings(target="monitoring", query="history")` and preview `homelab_preview(target="monitoring", values={"historyHours":6})`. In PowerShell use `.\Configure.ps1 -Preview @{historyHours=6}`. Check **Expiry** in the desktop review or `historyExpiry.rows` in the signed plan. Counts can change between preview and the next scan. **Restoring a limit cannot bring back expired data.** Clients submitting the previous eight settings preserve the current history limits. Saving with an older collector that lacks these controls resets them to defaults on upgrade.

## Local settings

Host CPU and memory alerts use Windows samples. Set cpuPercent or memoryPercent to 1–100 to enable one. Both default to 0 (off). highSamples controls the consecutive readings needed (1–10, default 3). A failed or stale collection breaks a pending streak. An open alert remains until usage falls below the threshold minus five percentage points, with a minimum clearing threshold of 1%. For example, 85% opens after three high samples by default and clears below 80%. CPU and memory share one incident on the host.

In Settings → Homelab Visualizer, **Network minimum gap** controls how often to sample Windows adapters, routes, listeners and connections. Zero runs it on every regular scan. Choose 1–30 minutes to wait for the next regular scan after that interval. Startup, an explicit collector reload and recovery after a failed probe can run it sooner. This leaves host, Docker and Kuma monitoring on their existing schedules. Cached network rows keep their observation time. Cross-checks with Windows processes and Docker ports wait for the next fresh inventory.

Select the **collectors** count on Overview or Containers to open **Operations → Collectors**. The charts show the visualizer’s own CPU and RAM. Hover to compare the same scan in both charts. The summary averages the available readings in the selected window. Each chart shows the peak until it has 20 readings, then the 95th percentile. **Scan settings** opens the monitoring editor directly.

CPU is the change in backend processor time plus direct scan command CPU time, divided by elapsed time and logical processor count. Intervals run from one completed full scan to the next, including the wait and Docker refreshes in between. The first scan after startup, missing child timing and unusually long gaps leave CPU blank. RAM is the backend working set in MiB sampled at the end of each full scan. The charts exclude the dashboard, MCP client and server, Docker event listener process, indirect children and work performed by external services. Short spikes between scans can be missed.

Use `homelab_status(resource_minutes=60)` to read `collectorResources` for the last 15, 60, 360 or 1440 minutes. Check the timestamps, sample counts and freshness alongside the mean, median, P95 and peak. The local trend API uses `uid="visualizer:collector"` with points ordered by timestamp, CPU percent and working set MiB. Standard sample retention limits apply. Diagnostics include the latest stored reading and its timestamp.

Click **CPU** in the table to find the most processor-intensive checks, **Run time** for the longest elapsed checks or **Wait** for time queued for a worker. The first click puts the largest values first. Cached, pending and failed checks show dashes. MCP status reports `cpuMs`, `durationMs` and `waitMs` for current checks. Diagnostics pair the last successful measurements with their observation time.

CPU time combines the worker thread and [Windows processor time for direct child processes](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-getprocesstimes). A check using several cores can consume more CPU time than elapsed time. Short checks may register zero. Unavailable measurements are omitted. These figures exclude additional descendants, external services, GUI work and the collector’s database writes. Use them to compare individual checks. Summing rows from different scan times cannot estimate whole-host CPU usage.

The collector rechecks script and certificate file contents on each scan. Unchanged SHA-256 hashes allow it to reuse successful PowerShell analysis and public certificate metadata in memory. Certificate validity is evaluated against the current clock every time.

The monitoring revision includes the scan interval, alert thresholds and network gap. Clients sending the original five fields preserve the network gap. Versions through 0.35 ignore the new scheduling table. Saving a new revision in an older version resets the network gap to zero on upgrade. Older API clients sending only pollSeconds and diskFreePercent leave the active alert settings unchanged. Releases before 0.12 ignore the extra table. If you save a new revision using an older release, the new revision defaults to alerts off on the next upgrade.

Open Settings to edit seconds between scans (30–600) or the low disk threshold (1–30 percent). Preview the changed fields, target and expiry before approving. The approval stores a new SQLite revision and wakes the collector. Compare Saved with Last scan to verify adoption. A completed scan can include individual source failures, so check Windows freshness for disk warnings. Expand Rollback plan to review the separate fingerprint before applying. Approve rollback is available immediately after a save until the original expiry. It only works for the exact parent change. After expiry, load previous values and approve a fresh preview to restore the prior revision. Only the visualizer is affected.

GET /api/settings returns the schema, current saved revision and most recent receipt. POST /api/settings/preview with application/json and a body such as {"revision":0,"values":{"pollSeconds":90,"diskFreePercent":10}}. The server returns a signed plan valid for five minutes in the current process. POST that exact response to /api/settings/apply only after reviewing it. Both routes require the launch bearer token. Stale, invalid and replayed plans are rejected. SQLite serializes approval and records the old and new values together. The receipt verifies saved values. GET /api/topology exposes the revision and effective values used by the last scan. This local journal does not provide tamper resistance against the Windows account.

## Windows and media settings

To check one user preference temporarily, open its Windows editor and choose **Test and restore**. Review both values before approving. The app writes the test value, checks the stored value and a fresh Windows environment, then restores and checks the original under the same approval. Processes started during the test may inherit the temporary value. A conflict or interruption can require recovery. Check History for **Tested and restored**. A successful test preserves any existing restore option and desired state. This action excludes PATH and machine settings.

For MCP, use `homelab_preview_windows(values={"COMPOSE_ANSI":"auto"}, test_and_restore=True)`. Confirm that `testAndRestore` is true before approving the fingerprint. A preview alone makes no change.

Use Settings → Windows or Media apps. Review the current owner, scope, effective value and impact. Edit a target or a group of user preferences, preview the exact diff and approve the matching fingerprint within five minutes. Opening settings or previewing never changes the target. The server rechecks identity, values and revision, serializes approved Windows and media writes, journals the attempt and reads back the result. History lists the latest 50 receipts including local monitoring revisions. Protect the local account and database. These records are local evidence and can be modified by that account.

**Windows → User settings** groups preferences into Docker, Terminal, Python and pip. The pip tab controls the socket timeout in seconds, connection retries, progress display and virtual environment requirement. Zero retries disables retries. Inherit clears the user override. For a slower connection, preview `homelab_preview_windows(values={"PIP_TIMEOUT":"60","PIP_RETRIES":"5"})`. Preview, Undo edits and Inherit all cover every group. For plain Compose output without an interactive menu, preview `homelab_preview_windows(values={"COMPOSE_ANSI":"never","COMPOSE_MENU":"false"})`. The editor supports auto, never and always for formatting and true or false for the menu. See [Docker Compose environment variables](https://docs.docker.com/compose/how-tos/environment-variables/envvars/).

Choose **Windows → Compare scopes** to see one row per variable. Machine and User show the stored settings. New session shows what Windows returns from CreateEnvironmentBlock. Probe reports whether the name appeared in the inventory process at its last scan. Select **Inspect** for both timestamps. For unsupported keys, only presence and new-session emptiness are reported. A shared name alone does not prove the value or source. MCP exposes the same comparison through `homelab_environment(view="windows", key="Path")`. Omit the key to page through all names.

**Edit user** opens the preference for your account. DOCKER_CLI_HINTS, POWERSHELL_TELEMETRY_OPTOUT and DOTNET_CLI_TELEMETRY_OPTOUT also support machine scope. User-only preferences include PYTHONUTF8, PYTHONUNBUFFERED, PYTHONDONTWRITEBYTECODE, PIP_REQUIRE_VIRTUALENV and NO_COLOR. Set NO_COLOR to 1 to request plain output in compatible terminals, or remove the override. Requiring a virtual environment can prevent pip installs outside one.

**Windows → User settings** includes Docker Compose defaults. Set parallel operations to 1, 2, 4, 8 or 16 and progress output to auto, plain, tty, json or quiet. Choose **Inherit** to remove either user override. For example, `homelab_preview_windows(values={"COMPOSE_PARALLEL_LIMIT":"2","COMPOSE_PROGRESS":"plain"})` previews both together. These defaults affect new Compose CLI sessions and can affect automation run under your account. They do not change running containers.

**Windows → PATH** shows findings first. User and Machine show search order within each scope. Linked folders are reported without following the link. The dashboard reads names locally after checking each scope's fingerprint. Use `homelab_environment(view="path")` or `.\Configure.ps1 -Windows -SearchPath` for positions, counts and folder status without names.

**Tools** puts executables with multiple matches first. Read each group from top to bottom in stored order. Hover over a shortened folder or a skipped count for the details. Linked and unreadable locations can hide other matches. A file match alone cannot establish what a shell will run. Use `homelab_environment(view="tools", query="ffmpeg.exe")` or `.\Configure.ps1 -Windows -PathTools` for the same check. Omit the MCP query for all 18 tools.

Choose **User → Add folder** to append a trusted local folder after your existing entries. Review the exact folder and detected tools before applying. The picker rejects duplicate paths across both scopes, missing folders and links. The signed plan protects the name with Windows DPAPI. Use History to remove the appended entry while both PATH values still match and the folder remains available. Adding folders is available in the native dashboard only.

To reorder your PATH, open **User**, select a local folder, set **Move to** to its final position and choose **Review move**. Plan details shows the folder. Tool rows compare first confirmed user matches using the original entry numbers. Machine entries come first. Unchecked folders and other commands may affect resolution. History can reverse the move while the PATH values still match and the folder remains available.

For MCP, use the digest and positions from `homelab_environment(view="path")` with `homelab_preview(target="user/PATH", values={"moveFrom":2,"moveTo":1,"userDigest":digest})`. Reordering preserves duplicates and never changes machine entries.

**Deduplicate** or `homelab_preview(target="user/PATH", values={"removeDuplicates":true})` retains the first copy of each exact user entry. Machine entries, case variants and unique missing folders stay in place. Review requires plain absolute drive paths in both REG_SZ values, at most 128 entries each. Edits require the combined PATH to match a fresh Windows environment. Open a new sign-in session for the change to take effect. History can reconstruct the previous order from duplicate positions if both fingerprints still match. Restoration requires a separate approval.

On **User**, select an existing local folder and choose **Remove entry** to take it out of your search path without deleting files. Check the folder in **Plan details**. The preview lists recognized tools in that folder, including tools also present elsewhere. Other commands can be affected. MCP accepts `homelab_preview(target="user/PATH", values={"removeFolder":position,"userDigest":digest})`. History uses the same Windows profile to recover the encrypted entry. The folder must still be local and available. The last user entry cannot be removed.

To remove a single missing user folder, select its row and choose **Remove entry**. Check the position and local folder in Plan details. Machine entries, duplicates, links, unchecked folders and the last remaining user entry are ineligible. The collector verifies the folder is still missing before writing. No files change. The receipt protects the removed name with Windows DPAPI. Restoration from History requires the same Windows profile, unchanged PATH values and a still-missing folder.

**Review both** combines exact duplicates and one missing folder in a single user PATH change. If several folders are missing, select one first. The preview shows original positions. History restores both changes together.

For MCP, choose one number from `homelab_environment(view="path")` under `missingPositions`. Use that number and the report's `user.digest` in `homelab_preview(target="user/PATH", values={"removeMissing":position,"userDigest":digest})`. Include `removeDuplicates: true` in the same values object to combine both changes. Review and approve the exact preview separately. Folder names and the encrypted rollback data stay out of MCP.

**Windows → User settings** opens the supported preferences for your account. Choose **Inherit** to remove an override. The preview includes changed fields only. With MCP, use `homelab_preview_windows(values={"PYTHONUTF8":"1","PYTHONUNBUFFERED":"1"})` with changed keys only. Use null to remove a user override. Machine settings, unsupported values and preferences awaiting recovery cannot be included.

**Export .env** saves the explicit selections in the editor to a new file, including unsaved edits. Inherited preferences are omitted. **Import .env** loads supported overrides into the draft and leaves omitted fields alone. Use UTF-8 up to 256 KiB, one assignment such as `PYTHONUTF8=1` per line. Blank lines and whole-line # comments are allowed. Names are case-insensitive. Quoting, expressions, empty values, repeated names and unrelated variables reject the entire file. Review the draft before approving changes.

**Inherit all** clears the editable user overrides in the draft. Each Inherit option shows the machine fallback or Unset. **Undo edits** returns to the values seen when you opened the editor. Preview shows how many settings would change. Applying still requires approval.

`homelab_windows_profile()` returns explicit overrides, inherited names, recognized machine defaults and unavailable preferences separately. Pass `overrides` to `homelab_preview_windows` to merge a saved profile. Pass `values` to restore all captured editable preferences, including nulls that remove overrides. Inherited settings use the current machine defaults. Only differences enter the approval. MCP accepts typed choices and never reads a file path.

Review the stored changes and the effect on a new session. One approval covers the group. Each setting gets its own History receipt. If verification fails, the collector tries to restore its writes in reverse order while the written values still match. A concurrent change can require manual recovery. **Preview restore** on any verified member reviews the whole group. All members must still match, including machine values and revisions.

Windows → User settings also supports PYTHONNOUSERSITE to ignore user site packages, PYTHONSAFEPATH to skip automatic insertion of the script or current directory, and PYTHONWARNDEFAULTENCODING to request encoding warnings. The last two accept On or Inherit because even a nonempty zero can enable them.

For all six Python preferences the preview checks each flag separately with the collector's Python version, using only SystemRoot and that setting. The child interpreter skips site hooks. The signed plan includes the observed before and after behavior under `pythonStartup`. Apply checks the effective Windows value and repeats the startup check. A mismatch stops the change and triggers conditional rollback of any writes. Other Python installations, local imports and running applications remain untested.

Offline Windows previews include **Admin session** and **Recheck**. Start a compatible session and recheck to request a fresh plan without losing edits. Blocked media group previews also offer **Recheck**. Each change still requires approval.

Source identifies the winning scope for typed preferences. User values take priority over machine values. An unexplained or unsupported result is read-only. The approval preview shows both stored and new session effects, including a user override that leaves your own session unchanged. Plan details retains the exact strings. Existing processes keep their original environment. Sign out and back in to refresh inherited values.

In History, select a current reversible change and choose **Preview restore**. Compare the changed fields, then check the new fingerprint and expiry in Plan details. Restore uses a fresh approval. The collector reads the prior values from its own records and checks the current target and revision. A multi-service Compose receipt restores the whole batch of drafts. Monitoring, RAM alerts, Windows preferences, sign-in flags and media edits with a recorded instance can also be eligible. Replaced targets, superseded changes, tracking decisions and connection changes require separate review.

Run the desktop, collector and MCP as a standard user. For machine settings and supported startup changes, choose **Allow once** on the preview to request UAC for the restricted broker. A single request consumes that session. It expires after five minutes if unused. A one-hour session covers multiple separately approved requests. **End session** closes it early. The deadline never extends on use.

Choose **Admin session** on Windows or Startup to check availability. Select **Start 1-hour session** to request UAC under the same account. The button requires the PowerShell 7 installation under Program Files and an administrator-installed, hash-matched copy of this release's WindowsBroker.ps1 at `C:\Program Files\HomelabVisualizer\WindowsBroker-51C4BE30.ps1`. The dashboard checks the paths for links before launch. Close the broker console to finish early. Sessions do not renew automatically.

Machine preferences and supported startup changes require PowerShell 7.4 or newer and a separate temporary broker. After checking the release hashes, use `./Install.ps1 -BrokerOnly -WhatIf` to inspect the target, then `./Install.ps1 -BrokerOnly` in administrator PowerShell 7. It checks the pinned SHA-256 and adds the versioned file without replacing an existing copy, launching it or changing the dashboard installation. The next admin session uses the current broker. Check availability with .\WindowsBroker.ps1 -Check from the package. Match the fingerprint, key and values in the local prompt. Decline mismatches. The broker uses a local named pipe, accepts only three machine keys, two sign-in flags and the Jellyfin boot delay for changes and closes at timeout. It registers no service. Broker write receipts are retained under %ProgramFiles%\HomelabVisualizer\machine-changes.jsonl. The per-user uninstaller leaves the separate administrator copy and journal in place. Let the session end before replacing or removing that copy.

**Startup → Jellyfin boot delay** changes when Windows starts the automatic JellyfinServer service at the next boot. The current process keeps running. Clients may have to wait longer. Windows sets the actual timing. Only the reviewed automatic service, account, command, dependency checks and pinned NSSM and Jellyfin builds qualify. The broker sets just the [delayed startup flag](https://learn.microsoft.com/en-us/windows/win32/api/winsvc/ns-winsvc-service_delayed_auto_start_info) through [ChangeServiceConfig2W](https://learn.microsoft.com/en-us/windows/win32/api/winsvc/nf-winsvc-changeserviceconfig2w). Jellyfin media preferences remain tracking-only.

Use **homelab_settings** with target `startup/jellyfinDelay`. For **homelab_preview**, pass the same target and values `{"delayed":true}` to delay startup or `{"delayed":false}` to remove the delay. **Preview** access returns no approval fingerprint. Start the matching broker and request a new preview. The earlier WindowsBroker-FC910411.ps1 still supports the two sign-in flags and three machine keys when the current broker is absent.

Settings → Startup checks the existing Custom - Startup - Steam and Custom - Startup - JetBrains Toolbox logon tasks. It checks the account, single trigger, delay, limited run level, exact launch action and signed executable. Changes use the Windows [RegisteredTask.Enabled property](https://learn.microsoft.com/en-us/windows/win32/taskschd/registeredtask-enabled). No task is created, launched or stopped. A busy task is read-only. If the broker is offline, you can preview an idle task. Refresh after starting the broker and preview again.

Review the next sign-in effect, expiry, target and fingerprint. Request administrator approval and compare the Windows prompt with the plan. The broker rechecks the task definition, access controls, binary fingerprint and idle state. It reads the setting back and attempts a conditional reversal on verification failure. History reports the outcome. A verified flag change does not prove execution at the next sign-in. To undo a change, approve the opposite flag on an idle task. Reconcile interrupted writes only after checking the native task and broker journal.

Choose **Media apps → Preferences** to change the clock and short or long date formats for all users of one application. Sonarr, Radarr and Lidarr support calendar headings. Radarr also supports movie runtime in minutes or hours and minutes. The examples use Tuesday, 4 March 2025 at 17:30 and a 75-minute movie. The choices come from the UI bundles of the supported versions. Custom formats stay masked and unchanged. The source fingerprint covers the whole UI configuration, including fields outside the editor. Restoring an older receipt preserves newer fields it never tracked.

In **Lidarr → Preferences → Release types**, choose which albums, singles, EPs, broadcasts or other releases expand by default. Selecting a matching row in Settings opens that tab. Use `homelab_preview(target="media/lidarr", values={"expandEPByDefault":true})` for an MCP preview.

In **Media apps → Bulk edit → Display preferences**, select Sonarr, Radarr, Lidarr or Prowlarr. Set shared display preferences and review each difference. Unchanged apps drop out of the preview. One remaining app uses its individual editor's approval path. All users of each selected application see changes after reloading.

For a shared edit over MCP, use `homelab_preview_media(targets=["media/sonarr","media/radarr"], values={"theme":"dark"})`. Select two to four distinct targets with actual changes. Each must support every proposed value. Use **homelab_preview** for a single target.

If WUD is busy or either lock cannot be verified, **Review changes** still shows the differences. Use **Back** to keep your draft. Run **Review changes** again after maintenance. MCP returns `previewOnly` and `requires` without an approval fingerprint. The same restriction applies to group restoration from History.

Group changes require supported versions, readable WUD coordinator and managed update lock files and no application health errors. Lock checks are point-in-time observations. The visualizer records rollback values for every app before the first write and rechecks each full configuration, health and update activity before writing. It verifies each result and then checks the group again. The apps have separate APIs, so a partial write can occur.

On failure, processing stops. The app attempts to reverse writes in reverse order only while the exact written state still matches and maintenance permits. Check each receipt in History. **Recovery required** blocks further writes to that target until reviewed. For a successful group, choose **Preview restore** on any member to review reversing the whole group. A changed configuration, instance or receipt blocks that restore. Reload each app to verify the display.

Use `homelab_settings(target="media/radarr")` for the exact choices. For example, `homelab_preview(target="media/radarr", values={"timeFormat":"HH:mm","shortDateFormat":"YYYY-MM-DD"})` previews a 24-hour clock and year-first short dates. Applying requires separate operator approval. Reload the media application after a verified change.

Media apps displays API version evidence, health report counts and available queue counts. Only matching loopback Docker publications with the expected local config mount, image, app identity, version and UI schema are eligible for editing. The API key stays in the native config.xml and is read into memory for local requests. Theme, first weekday, relative dates and color accessibility affect all app users. The UI configuration endpoints are described in the [Sonarr](https://raw.githubusercontent.com/Sonarr/Sonarr/develop/src/Sonarr.Api.V3/openapi.json), [Radarr](https://raw.githubusercontent.com/Radarr/Radarr/develop/src/Radarr.Api.V3/openapi.json), [Lidarr](https://raw.githubusercontent.com/Lidarr/Lidarr/develop/src/Lidarr.Api.V1/openapi.json) and [Prowlarr](https://raw.githubusercontent.com/Prowlarr/Prowlarr/develop/src/Prowlarr.Api.V1/openapi.json) OpenAPI specifications. Compatibility still depends on the live version and fields.

In Settings, open **Details → History** to see the last 50 receipts for that target. In History, open a receipt and choose **Target history** to look beyond the latest 50 global changes. Search by target or approval fingerprint. Choose **All changes** or press Esc with the search empty to return. An unrelated change cannot displace a target's current restore preview. The exact receipt, current target, source and required permissions are checked again.

If a tracked application or sign-in task shows **Source changed**, check its identity before editing. Adopt observed to bind tracking to the replacement, or Stop tracking to clear the previous baseline. Both actions leave the source untouched. The app checks the service binding, application version and applicable task identity. New receipts distinguish credential renewal and qBittorrent speed mode changes from service replacement. Restore previews still require the original connection and mode.

Use Load previous after a verified change to preview a compensating change. On drift, compare the desired value to the observed one. Adopt observed records the current state locally. Stop tracking removes the local baseline for that target. Both require approval. The Tracking tab in the preview and in new History receipts shows the baseline before and after the change. Unset is a tracked absence. Not tracked means there is no baseline. A media baseline covers the entire preferences section, including every changed field listed in the preview. The app commits the tracking change and receipt together after reading back the saved state. No automatic reconciliation runs. Recheck the native app when a change fails. Failed verification triggers a conditional restore only if the written state is still identifiable. A machine readback failure can require manual recovery. Interrupted operations are marked Recovery required on startup. Review History and the original source, wait for the plan to expire, then adopt the verified observation before planning another change. Never restore a whole database to undo external writes.

### Jellyfin preferences

**Media apps → Jellyfin → Connect** accepts an existing 32-character hexadecimal API key in the native connection form. The key is optional for tracking system.xml. The collector checks the local socket against the JellyfinServer process tree before sending the key. A verified connection adds live values for the six tracked preferences and counts sessions and sessions with a current item, including paused items. No session names, titles or IDs are retained. MCP returns only numeric values, counts and timing. A zero count does not authorize a restart.

Choose Media apps → Jellyfin → Review values. Six playback, library and log preferences come from the local Windows service's system.xml. The collector verifies the configured service paths and queries the public identity of Jellyfin Server 12.4.0 on loopback port 8096. The Stored column describes the file on disk. The Live column stays unknown without a verified API connection.

**Edit resume** requires a verified API connection, matching stored and live values and no active or paused playback. Set the start and watched percentages from 0 to 100, with the start strictly lower. Minimum item duration accepts 0–86,400 seconds. The settings apply to all users. MCP exposes `media/jellyfin/resume` through `homelab_settings` and `homelab_preview` when eligible.

The approved write posts the configuration through Jellyfin's local API. The collector compares the full configuration in memory and rechecks playback before writing. It reads back the API response state and the six stored preferences. History restores the three preferences while the instance and values still match. It cannot undo playback history. The visualizer never restarts Jellyfin or writes system.xml directly.

**Track changes** records the six stored values separately. **Update baseline** accepts a new observation after drift. **Stop tracking** clears that baseline. To preview tracking from PowerShell, use

    $row = (.\Configure.ps1 -Media).apps | Where-Object app -eq jellyfin
    .\Configure.ps1 -MediaDraft @{app='jellyfin';action='adopt';revision=$row.revision;source=$row.source}

### Media jobs and backups

**Media apps → Bulk edit → Imports** compares Sonarr, Radarr and Lidarr. Select one or more apps and choose **Prefer links** or **Use copies** for eligible imports. Hard links require the same filesystem and share file contents, so editing one in place affects the other. Copies can use more disk space. The preference does not prove which method a particular import used. Custom import scripts block changes to the copy method.

Enter the minimum MB to keep free or leave it blank to preserve each app’s reserve. A higher reserve can prevent imports. The free-space column shows the lowest reading across accessible library folders, or Unknown if any reading is unavailable. Folders may share storage. The editor requires disk checks to be enabled and a positive reserve. Settings also lists each app separately. The app checks the entire media management configuration for drift and changes only the selected preferences. History restores the settings and cannot reverse imports.

MCP exposes the same readings through `homelab_media()`. For example, `homelab_preview_media(targets=["media/sonarr/imports","media/radarr/imports"], values={"minimumFreeSpaceWhenImporting":2048})` previews a shared reserve. Pass `values={"copyUsingHardlinks":false}` to request copies while keeping each reserve. Use `homelab_preview` for a single target.

In Media apps, select Sonarr, Radarr, Lidarr or Prowlarr and open Health & jobs. When an application reports a problem, Health opens first. It lists the category and severity, along with the last and next scheduled health check when available. Clear means the API returned an empty list. Unknown means the list could not be verified. A dash means there is no reading. The Jobs tab shows the last and next scheduled run and interval. A listed run alone cannot establish success. On Backups, choose a scheduled copy and click Check backup. Results apply to the selected archive at the time shown. The app never extracts files to disk or opens the live application database.

Applications can report issues independently of their container and uptime checks. A change preview records only recognized categories and severities. Other sources appear as Other check. A changed list cancels the write. A higher error count for any category during immediate readback triggers a guarded restore attempt. Health results may be cached by the application. Rerun Verification after its next scheduled check.

Use **Release limits** on Sonarr, Radarr or Lidarr to set a minimum age for new Usenet releases in minutes, Usenet retention in days or a maximum release size in MB. Retention skips older releases. Zero disables the corresponding limit. Restoring a change made before 0.39 preserves the current retention. These are stored indexer settings. The app never initiates a download to test the limits. Review the changed fields and exact target before approval. A change affects future decisions. Restoring settings cannot undo downloads already initiated.

Under **Radarr → Release limits**, set the [search offset](https://wiki.servarr.com/radarr/settings#indexers) relative to availability, prefer indexer flags or allow hardcoded subtitles. The visualizer accepts −365 to 365 days. Negative offsets start earlier, zero uses the availability date and positive offsets start later. Use `homelab_preview(target="media/radarr/limits", values={"availabilityDelay":-14})` to review a two-week advance. The existing subtitle tags stay private and unchanged.

Open **Media apps → Bulk edit → Release limits** to compare Sonarr, Radarr and Lidarr. Select the apps and enter the limits to share. A blank field preserves each app's current value. The dashboard omits unchanged apps. Review the differences and the limits and RSS revisions under **Plan details**. Applying tracks the full release settings for each changed app. The bulk form keeps Radarr’s individual options unchanged.

For MCP, `homelab_preview_media(targets=["media/sonarr/limits","media/radarr/limits"], values={"retention":30})` previews 30 days of Usenet retention on two apps. Include only targets that need a change. Use `homelab_preview` for one. Group approvals require current health and maintenance checks. If verification fails, the app attempts to undo matching writes in reverse order when safe. Review each receipt in History. Restoring any member previews the original values of the whole group.

The limits and RSS editors have separate histories but update the same native resource. A new receipt in either invalidates a pending approval in the other. Both preserve unrelated fields, verify the full configuration and check scheduler identity and interval. An uncertain write blocks further changes to that indexer resource until the operator reconciles the affected section. Use History → Preview restore to review a compensating change.

For Sonarr, Radarr and Lidarr, the RSS control affects polling of all enabled RSS indexers. It accepts whole minutes from 10 through 120. A shorter interval can cause a sync to become due immediately or increase requests. A longer interval can delay detection. The editor stays read-only if the app version, schema, scheduler identity or interval cannot be verified. Prowlarr job schedules are read-only.

Use **Media apps → Bulk edit → RSS schedules** to compare intervals and next runs. The editor starts with the first selected app's current interval. Estimated daily syncs sum 1,440 divided by each selected interval. Request counts depend on the indexers. Only changed schedules enter the approval plan.

For MCP, check `homelab_settings(query="rssSyncInterval")` and select two or three distinct targets that need a change. For example, `homelab_preview_media(targets=["media/sonarr/rss","media/radarr/rss"], values={"rssSyncInterval":60})` prepares a shared interval. Use `homelab_preview` for a single target. Keep schedule changes separate from display preferences.

The group follows the same health, maintenance, approval and receipt checks as shared display changes. The collector waits for the native scheduler to adopt each interval and rechecks the entire group. Restoring any member previews each app's own previous interval. Reversal cannot undo requests or downloads. If a scheduler fails to catch up, check each receipt for rollback or recovery status.

Preview and approve the exact application and interval. The visualizer preserves other indexer fields, polls the scheduler for adoption with a five-second deadline and verifies the configuration, task identity, interval and application response. On failure it attempts restoration only while the written configuration and task remain identifiable. Returning to a previous interval cannot reverse requests already made. Use Load previous for rollback or Load desired to review correction of drift. Display preferences have independent revisions.

The [Sonarr](https://raw.githubusercontent.com/Sonarr/Sonarr/v4.0.20.3014/src/NzbDrone.Core/Jobs/TaskManager.cs), [Radarr](https://raw.githubusercontent.com/Radarr/Radarr/v7.0.3.10918/src/NzbDrone.Core/Jobs/TaskManager.cs) and [Lidarr](https://raw.githubusercontent.com/Lidarr/Lidarr/v3.1.6.5079/src/NzbDrone.Core/Jobs/TaskManager.cs) task managers handle configuration changes asynchronously.

Verification → Run checks compares the latest scheduled ZIP per supported app with its API size and schedule. Verification v8 also reads application health independently of backups. Select a media result and choose Media apps to jump to the application. Archive verification checks ZIP entry CRCs, parses the configuration XML and uses SQLite's backup API to restore the database into a separate in-memory instance. The restored copy must pass application table, full integrity and foreign key checks within two seconds. The limits are 32 MiB stored, 128 MiB expanded, 16 ZIP entries, 48 MiB per database and 64 KiB per configuration. Unsupported journals or an interrupted check leave the result unknown. The checks cannot prove authenticity, application recovery or independent storage. Rerun after replacing a copy.

### qBittorrent

In **Media apps**, **Key needed** means no local API key is saved. Choose **Connect** for qBittorrent or Seerr. **Reconnect** is available when a key expires, an instance changes or a connection cannot be verified. **Inspect** identifies the source of the values you can see before connecting. MCP returns connection state and any expiry through `homelab_media()`. Enter keys only in the native connection form.

In Media apps select qBittorrent and open Preferences for stored queue and speed settings. These can differ from the running service. Use Connection to connect a locally supplied [API key](https://github.com/qbittorrent/qBittorrent/wiki/API-Key-Authentication-%28%E2%89%A5v5.2.0%29) on the verified loopback publication. Enter it only in the local connection form. The connection expires and is protected by user DPAPI. The adapter checks the bound instance, version and effective limits. It never lists torrents.

Review normal and alternate upload and download limits in KiB/s. Zero means unlimited. The [5.3.1 transfer controller](https://raw.githubusercontent.com/qbittorrent/qBittorrent/release-5.3.1/src/webui/api/transfercontroller.cpp) and [session implementation](https://raw.githubusercontent.com/qbittorrent/qBittorrent/release-5.3.1/src/base/bittorrent/sessionimpl.cpp) define how the limits are applied. Queue configuration and mode switching remain read-only.

### Seerr

Open Settings → Media apps → Seerr. The visualizer reads the public discovery settings for Seerr 3.5.2 on the verified local Docker publication. Hide available titles and Hide requested titles can be edited after connection. Hide blocklisted titles is read-only. The [3.5.2 API specification](https://raw.githubusercontent.com/seerr-team/seerr/v3.5.2/seerr-api.yml) lists the first two preferences and API key authentication. The [settings route](https://raw.githubusercontent.com/seerr-team/seerr/v3.5.2/server/routes/settings/index.ts) merges partial updates.

On the reviewed Seerr 3.5.2 image, choose **Media apps → Seerr → Connect**, leave the key blank and select **Review connection**. This option appears only when disconnected. MCP reports `localAvailable` and supports `homelab_preview_seerr_connection(days=90)`. A preview checks public settings only. Approval runs a fixed Node request as the node user inside the selected container. It reads Seerr’s own key from the local-seerr-data volume and verifies the authenticated loopback response against the public preferences. The key and response stay inside the container.

Windows stores a DPAPI-protected reference with a random nonce and a keyed digest. The reference expires and stops working if the key, container identity, image or port changes. After rotation remove the old connection and review a new one. Connection approval does not modify preferences. Each settings change still requires a separate signed plan.

For a Windows-managed copy instead, enter an existing Seerr API key and a lifetime of 1–365 days. The native form submits the key to the authenticated loopback server and clears the field. The server uses Windows DPAPI for the current account. It holds one encrypted candidate in memory. A new preview supersedes the old one. Review the container, port, validity period and approval fingerprint. Only approval sends the key to the local Seerr settings endpoint to verify access. It does not rotate the key in Seerr. Existing keys have broader privileges than these two settings. Protect the account and local installation.

For a manually entered key, the connections table stores its encrypted copy, binding, version and expiry. The key is bound to this Windows account, service, container ID, image ID, port, version of the connection and expiry. The API, receipts, AI and diagnostics exclude it. An expired or changed binding requires reconnecting. To rotate, obtain the replacement from Seerr and preview a replacement here. An unsuccessful replacement keeps the previous connection. Preview disconnect removes the local reference after approval, even if Seerr is offline. To revoke access in Seerr, use Seerr's own key management. Disconnecting does not erase older encrypted backups. Uninstall retains the database. Review connections after restoring a backup.

Configured means a current local reference matches this binding. Edits require a fresh authenticated check. An approved settings change posts only changed booleans to the fixed main settings route. Verification compares authenticated values with the public settings seen by clients. On disagreement, check History before retrying. The previous selections are available for a new approved rollback when the source is still supported. Neither connecting nor reading the public settings authorizes a change.

## PocketRisu recovery

Select PocketRisu in Containers, choose **Test probe**, then **Save data**. Use **Back up to disk** for a signed preview or **Verify saved backup** to start the latest verified archive offline. Initialize the private folder with a visualizer recovery copy in Backups first. The destination must be separate from the visualizer and Docker Desktop's configured WSL data disk.

The archive contains private application data and two reviewed UI scripts. The collector compresses the checked files in memory and uses Windows DPAPI for the current user with the ASCII entropy string `Homelab/PocketRisu/1`. Only encrypted bytes are written to the recovery disk. Keep the Windows profile, original Docker image and visualizer receipts for verification. The decrypted format is gzip-compressed tar. The app does not overwrite the live volume or test sign-in.

Each approval covers one exact save manifest and destination. A changed save requires a fresh preview. After decryption, a disposable container with networking disabled checks file hashes, opens a copied database and serves the patched page without mounting the live volume. Only then can the single previous copy listed for that disk be permanently removed. Failed startup keeps the previous copy available for verification. Inspect History before attempting recovery. File consistency checks do not prove a coordinated transaction across databases.

For MCP use `homelab_pocketrisu_backup(disk=..., action="preview")` with an ID from `homelab_recovery_disks`. Review the replacement list before approving. Use `action="check"` to repeat offline startup and require a successful Docker HTTP health check against the restored copy. The result applies only to that archive.

## Test a missing health probe

Select PocketRisu or AWAC Gateway in **Containers** or **Verification** and choose **Test probe**. The action appears for recognized images and port bindings without a Docker health check. It checks the proposed Compose merge and runs the reviewed HTTP command inside the selected container when prerequisites pass. An exported probe requires separate owner approval and recreation to install.

Container details count readiness observations from full scans separately from Docker health. Unknown observations and partial refreshes are excluded. For MCP, pass an endpoint's `probeTarget` from `homelab_status` to `homelab_compose_review` as `target` without values. Check `probeCheck` before using `probeDraft`.

## Saved Compose preferences

Choose **Compose** and select a service. **Base file** compares supported literal preferences with the environment recorded when Docker created the container. A dash means no eligible comparison. Overrides and application-level settings can still differ.

Select a supported variable in **Environment** or **Settings** and choose **Edit file**. From **Containers**, use **Manage → Compose file → Edit environment**. Both open the same editor as **Compose → Edit file**.

**Edit file** starts with saved values. Change a field, preview the differences and confirm the exact service name. The preview checks the merged model, including overrides. History can restore the file. **Edit draft** keeps proposed values locally. Neither action recreates the service.

In MCP, `homelab_settings` and `homelab_environment` return `fileValue` and `fileDiffers` where comparison is available. Use `review_only=true` in settings to include differences alongside other findings.

## Container restart policies

In **Settings**, choose a supported container and open **Restart policy**. **File differs** flags a difference between Docker and the base file. Overrides can change the final Compose value. **Docker only** means the base policy could not be verified. MCP exposes `effective` and `basePolicy` in `homelab_settings(query="restartPolicy")`. To preview a runtime change, use `homelab_preview(target="restart/unowned-services/kavita", values={"restartPolicy":"on-failure"})`.

Open a supported container and choose **Manage**. The Docker restart policy changes the running container's behavior. Expand **Compose file** to load the saved base policy for supported services. **Open service** selects the matching service in the Compose list. Select a policy there to review a file-only change. Docker keeps its current policy until recreation or a separate runtime change. History can restore each change independently while its checks still match.

FlareSolverr's **Edit file** changes the mapped canonical JSON only. Docker still references an older migration snapshot. The writer reconstructs the service creation hash before accepting edits to TZ, LANG, LOG_LEVEL or the restart policy. The Docker-only alias `local-flaresolverr` needs separate review before recreation.

**Manage → Compose file** also supports the saved restart policy for the eight deployment-map services listed above. A later layer that sets the same policy blocks editing, even if its value matches. The preview compares the complete merged model with interpolation and environment-file resolution disabled. Unresolved references leave the creation hash comparison unavailable. No service is restarted. Use History before making another file edit in the same project, because restoring a previous revision requires the exact file and layer fingerprints.

For Dashboarr, **Manage → Compose file** edits only the restart line in the reviewed runtime YAML. The deployment map does not list this service. A change elsewhere in the YAML blocks editing. Secret references stay unresolved. For supported services, the restart policy row in MCP settings includes `fileTarget` when a base policy is available.

For MCP, preview a file change with `homelab_preview_compose_file(target="compose/unowned-services/kavita", values={"restart":"on-failure"})`. Send the restart policy separately from environment edits. The preview checks the merged Compose model and shows the current Docker policy alongside the file value.

## PowerShell change review

Start PowerShell as a standard user. Elevated dashboard, collector and MCP launches are rejected. Use the dashboard for Windows actions that require UAC.

List managed projects with `.\Configure.ps1 -Compose -Deployments`. For example, preview a local Compose file without deploying it.

```powershell
$draft = .\Configure.ps1 -Adapter deploy -Preview @{text=(Get-Content .\compose.yaml -Raw); override=''; inputs=''}
$draft.plan | ConvertTo-Json -Depth 16
```

After reviewing the complete plan, use `.\Configure.ps1 -Approve $draft -ConfirmName '<exact name>'` for `deploy`, `config`, `power` or `restart`. Use `-Adapter power -Preview @{uid=$containerId; action='restart'}` for a live restart plan with a full `container:` ID from `-Topology`. The `restart` adapter edits policy. For `watch` and `dns` use `-Approve $draft` alone. Each adapter takes the same preview fields as its local API route.

## CLI and additional API routes

Run Configure.ps1 with no switches to read settings or with -Topology for the private snapshot. To preview, inspect and then approve a specific local revision in PowerShell use the following commands individually. Only run the last line after reviewing the exact plan. To roll back before expiry, review $draft.rollback and approve it separately with .\Configure.ps1 -Approve $draft.rollback. Approval of the forward plan alone never executes rollback.

    $draft = .\Configure.ps1 -Preview @{pollSeconds=90}
    $draft | ConvertTo-Json -Depth 5
    .\Configure.ps1 -Approve $draft

All API calls require the current launch bearer. POST requests require JSON, a loopback Host and a matching Origin when supplied. Configure.ps1 reads the DPAPI-protected session locally. Do not share session files or access tokens. Additional routes are listed below.

| Method and path | Data and behavior |
|---|---|
| GET /api/registry | Supported settings, scoped editing data, access, drift and missing adapters. A containerUid identifies the Docker instance for bound Compose, RAM alert and media rows. CLI -Registry |
| POST /api/ram/preview | Use `-Registry -RamDraft @{uid=$rule.uid;limit=$rule.limit;version=$rule.version;percent=85;required=3}` with the selected registry editor. Review the result before using -Approve. |
| GET /api/environment | Scoped key inventory with declarations, observations, coverage, review flags and supported editors. CLI -Environment |
| GET /api/compose | Current bindings, source fingerprints, observations, staged revisions, comparisons and eligible overrides. CLI -Compose |
| POST /api/compose/survey | Compare eligible services on demand with {"run":true}. CLI -Compose -ReviewAll |
| POST /api/compose/review | Single target, source, version and values as for preview. Empty values check the baseline. CLI -ComposeReview. The result cannot authorize a write |
| POST /api/compose/preview | Supply target, source, version (zero initially) and a complete values object. An empty object removes an existing override. For a batch send only changes, an array of 2–8 distinct service drafts. CLI -ComposeDraft |
| POST /api/compose/apply | Submit the exact signed preview to stage or clear a local override. CLI -Approve |
| GET or POST /api/profiles | Read with -Profiles. Use -SaveProfile with name, project (empty for shared), optional parent ID and values. To remove, supply only remove with an ID |
| GET or POST /api/verification | Read the latest report with -Report or submit {"run":true} with -Verify to run checks and save results |
| GET or POST /api/maintenance | Read the saved maintenance review or submit {"run":true} to check local evidence. POST {"check":"whispersubs"} for a separate read-only sync check without replacing the saved review |
| GET or POST /api/backups | List via -Backups. Use -CreateBackup or -CheckBackup with a listed name. POST accepts {"action":"create"}, {"action":"verify","name":"…"} or {"action":"preview","name":"…","sha256":"…","revision":2,"keys":["pollSeconds"]} with the listing's current limits.revision. Submit an approved settings preview to /api/settings/apply |
| GET /api/windows, /api/media, /api/history | Current Windows preferences, app settings or recent receipts. CLI switches -Windows, -Media and -History |
| GET /api/windows/path | Windows search order, duplicate positions and fresh-session comparison. CLI switches -Windows -SearchPath |
| POST /api/history | Last 50 receipts for one exact registry target. Use `-History -HistoryTarget 'media/sonarr/rss'` or send `{"target":"media/sonarr/rss"}`. Use the registry target or the receipt's targetKey. |
| POST /api/history/preview | Preview a compensating plan for a current receipt from -History. Use `-History -RestoreReceipt @{id=$receipt.id;fingerprint=$receipt.fingerprint}`. Only the new plan can be approved |
| GET /api/startup | Read task and service eligibility, binding, current state and broker availability with -Startup |
| GET /api/schedules | Read restricted schedule metadata on demand with -Schedules while the broker is running |
| POST /api/startup/preview | Use -StartupDraft with target, version, binding, observed boolean, action and a boolean value for set. Submit the approved preview to /api/windows/apply using -Approve |
| POST /api/windows/preview | Supply target, version, observed, action and value for set. CLI -Preference accepts a hashtable |
| POST /api/seerr/preview | Use -ConnectSeerr -Days 90 for a secure prompt or -DisconnectSeerr for removal. The API takes the connection version, action connect or disconnect, plus key and days for connect only |
| POST /api/seerr/apply | Supply the exact reviewed preview via -Approve. Five minute expiry. Never put a key in a command argument |
| POST /api/media/check-backup | Use `-Media -CheckMediaBackup @{app=$app.app;id=$app.backups[0].id}` with an app from `(.\Configure.ps1 -Media).apps`. The server resolves the selected copy against the current application, version and backup list. No file path is accepted |
| POST /api/media/preview | Supply app, revision, source, action and all editable values for set. For RSS use section "rss", revision and source from the app's rss object and values containing only rssSyncInterval. For section "limits", use revision and source from the limits object and values containing minimumAge, retention and maximumSize as nonnegative signed 32-bit integers. For a group send a changes array of distinct apps in one section, each with action set. CLI -MediaDraft accepts a hashtable |
| POST /api/media/preview (group) | Send `changes` with two to four display drafts. Each includes app, source, revision, action `set` and the complete editable values. CLI `-MediaDraft` accepts the same structure. |
| POST /api/windows/apply, /api/media/apply | Submit the exact approved preview. CLI -Approve selects the route from the signed plan. Actions are set, adopt and external |
| GET /api/activity | Docker stream state, checkpoint, recent events with delayMs, retained notices and AI counters. CLI -Activity |
| POST /api/brief | Supply id. Returns scoped facts, checks, provenance and fingerprint |
| POST /api/explain | Supply id, fingerprint, topic, endpoint, model, digest and optional refresh. Topics are health, resources, dependencies, operations, configuration, faster and lighter. Endpoint is loopback or https |
| GET /api/views | Local bookmarks and operator notes |
| POST /api/views | Save name, uid, query, kind, health, provider and note as strings. To remove use name and remove set to true |
| POST /api/acknowledge | Supply id and opened from the incident record |
| POST /api/stop | Supply stop set to HomelabVisualizer to stop only this instance |

## Verification

Run .\Test-Acceptance.ps1 with PowerShell 7, Python 3.13 and Node.js 26 for offline checks. Add -Live for authenticated comparisons with this homelab after a completed scan. Use -Portable for the portable instance. Run .\Build-Release.ps1 to build a new archive from the explicit allowlist. See RELEASE.md for observed results and outstanding gates.
