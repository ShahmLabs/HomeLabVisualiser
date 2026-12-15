# Homelab Visualizer follow-up

Handoff for 0.180 on December 15, 2026. The installed native dashboard runs alongside AWAC. Live acceptance found 14 collectors, 36 containers and 81 Kuma monitors. All monitors were up at handoff.

The installed release passed package integrity, shortcut and MCP checks. The [release notes](RELEASE.md) describe verified features. The items below remain unverified, approval-dependent or deferred.

## Remaining verification

- Exercise full one-hour expiry during authorized Windows work. Short expiry and early termination were checked separately.
- Keep direct CPU limit editing for external stacks deferred. In a disposable Docker trial, setting CPU count to zero left the prior cap in place.

## Open operational work

| Item | Current evidence | Completion check |
| --- | --- | --- |
| SHAHM Maintenance - Updates | The December 15 01:00 run returned 1. The task runs at Highest. WinGet rejected eight user-scoped upgrades with 0x8A15007D in the matching Updates log. JetBrains Toolbox passed verification. All eight user registrations still matched the old versions at 04:05. [Review-WinGetScope.ps1](Review-WinGetScope.ps1) matched all eight portable registrations and excluded Toolbox. An elevated parent launched a verified medium-integrity child and found Atuin with a user-scoped WinGet list at 04:41. A separate copy passed file replacement and byte-for-byte rollback. The live worker is unchanged. | Review the exact worker patch. No task or schedule change. Verify user registrations and the next scheduled run. File rollback cannot undo package installations. |
| WUD automatic updates | December 15 at 02:22 Amman time, the [approved change](WUD-RESUME.md) archived both HEVC holds and updated the V19 package. All five originals and the new package were verified. AWAC and locked readiness passed. | Check the 06:00 HEVC coordinator result and the 07:12 WUD report. The previous blocked report remains historical evidence. |
| Seerr, qBittorrent and Jellyfin | All three report disconnected. Jellyfin's public identity, service socket and stored preferences were verified. | Seerr now supports an in-container reference. Connection, renewal, edit, restoration and rotation rejection passed with an isolated test endpoint in the pinned image. Verify an approved live connection and renewal. qBittorrent and Jellyfin still require native credential entry. Jellyfin resume editing passed simulated API checks for drift, active playback, writes and restoration. Verify the three resume preferences against an authenticated server and check playback before any service restart. Keep secrets out of MCP and exports. |
| Jellyfin startup delay | The new restricted broker is installed. No startup setting was changed. | Verify the authorized delay change and rollback in a maintenance window. |
| Docker health probes | Ten canonical services passed live timing previews. Saving and restoring timing passed on an isolated FlareSolverr copy. Production recreation remains open. Both proposed new probe commands passed. Docker also recorded a successful HTTP check against the detached PocketRisu restore. The December 15 encrypted PocketRisu copy on disk 1 contains 70 save files and four databases. The receipt hash matched the file. Both the creation check and a separate MCP check opened a restored database and served the patched UI with networking disabled and the live volume detached. | Verify sign-in separately. Obtain owner approval before either service recreation. Preserve AWAC control of its generated override. The copy requires the original Windows profile and pinned image. |
| Windows Update notification | Task Scheduler recorded USO_UxBroker action launch failure 0x80070002 at 02:05 on December 15 for MusNotification.exe. | The file is absent from System32 on build 26300.10248. Confirm servicing ownership before considering repairs. Verify a subsequent natural run. |
| CoreDNS deployment | The protected writer, automatic reload and reversal passed on an isolated copy. Both live zones passed UDP and TCP checks. | Live change and History reversal require separate exact approvals. Verify remote clients in a maintenance window. |
| Environment changes | The AWAC gateway override is protected. Its reconstructed service hash matched Docker. The original Ollama CPU Desktop override is missing. The archived CPU name and network settings reproduced its creation hash. The old DNS alias is absent from the current map. | Keep both references marked incomplete. Reconcile ownership, aliases and the CPU source chain before any recreation. Verify service health and rollback for each supported target. |

## Administration priorities

- Extend **Compose → Deploy** beyond visualizer-owned stacks. Creation, updates, overrides, non-secret inputs, direct service settings, service additions, removals, named volume retention, single-volume image upgrades and reversal passed isolated checks. Verified visualizer stacks and nineteen existing services support start, stop and restart. Eight deployment-map services passed live saved-policy previews. Redis and the WUD registry limits override passed isolated file editing, stale override rejection and exact History restoration. Existing services have a separate runtime restart policy editor. Verify lifecycle actions in a production maintenance window. Verify an approved production change and restoration. Nine canonical services passed live memory limit previews. A separate FlareSolverr copy passed save, conflicting override rejection and exact History restore. All nine passed live Docker memory previews. An isolated container with a substituted ownership binding passed a real Docker memory change and History restore with kernel readback and no restart. Live production changes and recreation remain untested. FlareSolverr JSON and Dashboarr restart-only YAML passed isolated save and restore. Preserve the Docker-only local-flaresolverr alias before recreation. Dashboarr still lacks a deployment map entry. Still open are live file acceptance, broader owner-managed Compose edits, multi-volume and large data migrations, independent volume backups, secret references and production acceptance under the live maintenance locks.
- Give administrators a way to change every configurable setting and manage every discovered resource. Treat read-only access as a temporary gap. Show what blocks editing and how to enable it. Preserve existing write access through upgrades and provide a direct action through the owning system when it controls the configuration.

## Outstanding acceptance and coverage

- Verify the next natural sign-in and reboot in an approved maintenance window. Check the existing startup shortcut, collector recovery and long-running resource usage under real workloads.
- Exercise Windows environment, startup task, Jellyfin and media writes with separate approvals. Verify restore after interrupted writes and across applications. The successful polling interval rollback only covers the visualizer.
- Verify workload restoration independently from encrypted settings recovery. Test notification delivery, sustained event ingestion, dropped inputs and failure recovery under load.
- Extend service and application control only where a supported API or configuration owner is established. Gaps include Nginx Proxy Manager edits, Kuma monitor edits, WUD API authorization, Windows service restarts, secret rotation and protected audit coverage. Keep firewall and Tailscale changes read-only until isolated connectivity tests pass.
- Complete environment precedence and desired-state coverage, in-guest WSL discovery and verification of active resource limits after the next cold start, additional configuration formats and evidence for each inferred relationship.

## Optional work

- Keep AWAC as the controller. Revisit replacement only after independent testing of model handoffs, admission gates, training, worker locks and recovery.
- Keep the per-user background collector. Consider a dedicated Windows service if collection while signed out becomes necessary.
- Defer longer-range analytics until core administration workflows are complete.
- Revisit additional topology grouping, large-map rendering and the accessibility audit. Broader AI analysis, forecast validation, cross-source incident correlation, resource contention and vulnerability feeds remain open.
