# HEVC and WUD change plan

The two December 8 requests pause HEVC for the AWAC 27B acceptance run. On December 14 the controller reported stable normal mode and the large model was unloaded. The protected AWAC check refused readiness because the drain request remained in place. Independently, the WUD V19 task filter treats the persistent mobile host as maintenance work.

## Scope and impact

1. Preserve the original WUD V19 runner, readiness script, package manifest and both HEVC requests in a new recovery directory under the WUD maintenance folder. Verify each copy against the reviewed hashes.
2. Update the two V19 filters and their manifest together under the existing locks. Only the running root mobile task with the reviewed action, single host process, controller and file fingerprints qualifies. Queued tasks, mismatched hosts and other busy tasks still block. The controller uses the managed-update lock for AI availability, native mode changes and model handoffs. The original AWAC readiness, policy, approval and deployment checks remain in force.
3. Archive the coordinator stop request first and the drain request last. Run the V19 readiness check under the actual managed-update lock. No application update, transcode or cleanup is launched by this procedure.

After release, existing schedules can process media, replace library files and remove eligible staging files or torrents. WUD can automatically update Open WebUI. **Restoring the holds cannot reverse jobs that have already run.** AWAC stays online. Its files, schedules and operator permissions are unchanged.

## Approval and verification

The December 15 read-only preview verified the running AWAC Mobile host, controller task and Q5 launcher. All 20 native modules matched the launcher's hashes. The Q5 request handler changes the default draft setting. The runtime module and the production host's managed-update lock remain unchanged. The controller reported stable RP placement and no training. These observations apply only to that preview. A new preview must verify live identities again.

Run the repository's `Review-WudResume.ps1` in an elevated PowerShell 7.5 session for a read-only preview. Recheck AWAC placement, training and maintenance activity. Use the exact returned expiration and fingerprint for `-Expires` and `-Approve` only after explicit authorization. A changed source, identity or expired plan requires a new review.

The script checks the live mobile host and a queued negative case before offering the plan. It requires an idle HEVC coordinator, the V19 runner lock and all four transaction locks. Abort on competing work. After a verified change, inspect **Check waits**, the new scheduled report and the next HEVC task result. A successful readiness check alone cannot confirm a deployment.

## Recovery

On verification failure the procedure restores the drain and stop requests first, then the original runner, readiness script and manifest. Inspect `operation.log` and `plan.json` in the fingerprint-specific recovery directory. If interrupted or marked recovery required, hold further changes until the current files are reconciled against both sets of hashes.

For a later reversal, run `./Review-WudResume.ps1 -Rollback <original-fingerprint>` with the same script and account. This read-only preview checks the original plan, successful readiness record, archived originals, current package and absence of newer HEVC requests. Review current job activity and obtain fresh approval for the reversal fingerprint. Repeat with the same `-Rollback` value and the **new** `-Expires` and `-Approve` values.

Under the same locks the reversal restores both requests before the V19 files and verifies all five hashes and the package manifest. It keeps the replaced versions and a separate log under the reversal fingerprint. Retain both recovery folders. Confirm the next coordinator check honors the pause.
