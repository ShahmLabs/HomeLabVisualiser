# Homelab Visualizer follow-up

Working list for 0.129. Reconcile this list against the original plan and installed system at handoff.

## Open operational work

| Item | Current evidence | Completion check |
| --- | --- | --- |
| WUD automatic updates | The last eight reports name AWAC Mobile Web. Both the five-minute wait and the locked readiness check match this continuously running task. The mobile bridge can change AWAC state. | Review mutual exclusion for every mobile command before proposing a scoped change. Keep AWAC running. Verify a scheduled preflight and its report. |
| Seerr and qBittorrent | The installed adapters have no authenticated connection. | Connect through local credential entry and verify live reads. Keep secrets out of MCP and exports. |
| Jellyfin startup delay | The active legacy Windows broker lacks the new action. | Approve a current broker fingerprint, verify the protected task and rehearse rollback. |
| CoreDNS deployment | Both zones passed UDP and TCP checks. Patch application and reversal were verified on a copy. | Verify a protected writer, reload, answers and rollback before enabling live edits. |
| Environment changes | Some Compose values remain draft-only. Two Compose references were skipped in live acceptance. | Reconcile the source files and effective values before enabling deployment. Verify service health and rollback for each supported target. |

## Optional work

- Keep AWAC as the controller. Revisit replacement only after independent testing of model handoffs, admission gates, training, worker locks and recovery.
- Keep the per-user background collector. Consider a dedicated Windows service if collection while signed out becomes necessary.
- Defer longer-range analytics until core administration workflows are complete.
