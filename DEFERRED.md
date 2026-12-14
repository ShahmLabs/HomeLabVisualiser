# Homelab Visualizer follow-up

Handoff for 0.152 on December 15, 2026. The installed native dashboard runs alongside AWAC. Live acceptance found 14 collectors, 36 containers and 81 Kuma monitors. All monitors were up at handoff.

The installed release passed package integrity, shortcut and MCP checks. The [release notes](RELEASE.md) describe verified features. The items below remain unverified, approval-dependent or deferred.

## Remaining verification

- Exercise full one-hour expiry during authorized Windows work. Short expiry and early termination were checked separately.
- Keep direct CPU limit editing for external stacks deferred. In a disposable Docker trial, setting CPU count to zero left the prior cap in place.

## Open operational work

| Item | Current evidence | Completion check |
| --- | --- | --- |
| SHAHM Maintenance - Updates | The December 15 01:00 run returned 1. The task runs at Highest. WinGet rejected eight user-scoped upgrades with 0x8A15007D in the matching Updates log. JetBrains Toolbox passed verification. | Separate user-scope updates from elevated work. Review the exact task changes before applying. Verify installed versions and the next scheduled run. |
| WUD automatic updates | The last eight reports name AWAC Mobile Web. The AWAC readiness check also rejected an HEVC drain. Two hold files refer to the December 8 OpenCode acceptance run. | The [resume plan](WUD-RESUME.md) needs exact approval. Confirm a scheduled preflight and its report after the change. |
| Seerr, qBittorrent and Jellyfin | All three report disconnected. Jellyfin's public identity, service socket and stored preferences were verified. | Connect through native credential entry, verify live reads and test renewal before expiry. Confirm Jellyfin session counts and runtime values before considering a service restart. Keep secrets out of MCP and exports. |
| Jellyfin startup delay | The new restricted broker is installed. No startup setting was changed. | Verify the authorized delay change and rollback in a maintenance window. |
| Docker health probes | PocketRisu and AWAC Gateway probe drafts passed their individual checks. PocketRisu had zero server archives. A temporary copy passed four SQLite checks. Offline startup with the December 12 image and updated UI scripts opened a copied database and served the patched UI. | Verify independent backup, recovery from that backup and sign-in. Obtain owner approval before either service recreation. Preserve AWAC control of its generated override. |
| CoreDNS deployment | The protected writer, automatic reload and reversal passed on an isolated copy. Both live zones passed UDP and TCP checks. | Live change and History reversal require separate exact approvals. Verify remote clients in a maintenance window. |
| Environment changes | The AWAC gateway override is protected. Its reconstructed service hash matched Docker. The original Ollama CPU Desktop override is missing. The archived CPU name and network settings reproduced its creation hash. The old DNS alias is absent from the current map. | Keep both references marked incomplete. Reconcile ownership, aliases and the CPU source chain before any recreation. Verify service health and rollback for each supported target. |

## Administration priorities

- Extend **Compose → Deploy** beyond visualizer-owned stacks. Creation, updates, overrides, non-secret inputs, direct service settings, service additions, removals, named volume retention, single-volume image upgrades and reversal passed isolated checks. Existing services have a separate runtime restart policy editor. Verify an approved production change and restoration. Existing literal JSON preferences passed isolated save and restore. Still open are live file acceptance, broader owner-managed Compose edits, multi-volume and large data migrations, independent volume backups, secret references and production acceptance under the live maintenance locks.
- Give administrators a way to change every configurable setting and manage every discovered resource. Treat read-only access as a temporary gap. Show what blocks editing and how to enable it. Preserve existing write access through upgrades and provide a direct action through the owning system when it controls the configuration.

## Outstanding acceptance and coverage

- Verify the next natural sign-in and reboot in an approved maintenance window. Check the existing startup shortcut, collector recovery and long-running resource usage under real workloads.
- Exercise Windows environment, startup task, Jellyfin and media writes with separate approvals. Verify restore after interrupted writes and across applications. The successful polling interval rollback only covers the visualizer.
- Verify workload restoration independently from encrypted settings recovery. Test notification delivery, sustained event ingestion, dropped inputs and failure recovery under load.
- Extend service and application control only where a supported API or configuration owner is established. Gaps include Nginx Proxy Manager edits, Kuma monitor edits, WUD API authorization, Windows service restarts, secret rotation and protected audit coverage. Keep firewall and Tailscale changes read-only until isolated connectivity tests pass.
- Complete environment precedence and desired-state coverage, in-guest WSL discovery, additional configuration formats and evidence for each inferred relationship.

## Optional work

- Keep AWAC as the controller. Revisit replacement only after independent testing of model handoffs, admission gates, training, worker locks and recovery.
- Keep the per-user background collector. Consider a dedicated Windows service if collection while signed out becomes necessary.
- Defer longer-range analytics until core administration workflows are complete.
- Revisit additional topology grouping, large-map rendering and the accessibility audit. Broader AI analysis, forecast validation, cross-source incident correlation, resource contention and vulnerability feeds remain open.
