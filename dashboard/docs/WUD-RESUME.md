# HEVC and WUD change plan

The two December 8 requests pause HEVC for the AWAC 27B acceptance run. On December 14 the controller reported stable normal mode and the large model was unloaded. The protected AWAC check refused readiness because the drain request remained in place. Independently, the WUD V19 task filter treats the persistent mobile host as maintenance work.

## Scope and impact

1. Preserve the original WUD V19 runner, readiness script, package manifest and both HEVC requests in a new recovery directory under the WUD maintenance folder. Verify each copy against the reviewed hashes.
2. Update the two V19 filters and their manifest together under the existing locks. Only the running root mobile task with the reviewed action, single host process, controller and file fingerprints qualifies. Queued tasks, mismatched hosts and other busy tasks still block. The controller uses the managed-update lock for AI availability, native mode changes and model handoffs. The original AWAC readiness, policy, approval and deployment checks remain in force.
3. Archive the coordinator stop request first and the drain request last. Run the V19 readiness check under the actual managed-update lock. No application update, transcode or cleanup is launched by this procedure.

After release, existing schedules can process media, replace library files and remove eligible staging files or torrents. WUD can automatically update Open WebUI. **Restoring the holds cannot reverse jobs that have already run.** AWAC stays online. Its files, schedules and operator permissions are unchanged.

## December 15 maintenance record

At 02:22 Amman time the operator-approved change passed the locked AWAC and WUD checks. All five original hashes matched the recovery files. The installed dashboard recognized the new package and found no holds. Use `0961C32562D01D5ED74F682903845AE6BC606CFE14A7AF8CFFF8019475BF8B6C` as the original fingerprint for a reversal preview. The December 15 midnight coordinator exited successfully after acknowledging the drain. The 06:00 run passed the drain boundary and began reconciling prior commits. Its own log recorded library hash and Sonarr checks. This confirms the hold was lifted. It does not establish whether new media was encoded or whether the run finished. The separate Validation Worker is disabled. The coordinator calls the worker and verifies staged results inside its own cycle. Check the coordinator’s final log and the 07:12 WUD V19 report separately.

### Sonarr recovery watcher

After maintenance ended, the first check recorded a 20-minute grace window. The next two failed on line 126. PowerShell converted the ISO timestamp to a local DateTime, then the watcher converted it to text in a format the local date parser rejected. An isolated read of the saved state reproduced the error and verified the same UTC instant with string decoding.

At 02:28 the operator-approved repair `1EE1082AA4CAE040251C8ECB7C13B41F441147C52DC07AF772B321902904B4C0` preserved date strings in both the transition and recovery history reads. The scheduled task uses PowerShell 7.6.11, which supports `ConvertFrom-Json -DateKind String` (requires 7.5 or later). No grace period was reset.

The installed `Sonarr-Kuma-Watch.ps1` SHA-256 is `9E6A11A359C5956265C37BFB270C9EFCDD0FF1A6DE2965BAF0919CCCE6BF7C64`. Its verified original is in the watcher's `Backups` folder as `Sonarr-Kuma-Watch-7D807B23AB4DAA69975D3747792ACA4DE7B50C2A44C4CFB70AB653F7531319BF.ps1.bak`. The filename embeds the original SHA-256. Check both hashes before restoring. This file is independent of WUD reversal.

The 02:29:57 scheduled watch exited with code 0. Its log recorded a successful first-attempt Kuma push at 02:29:59 during the original grace period. The recovery worker ran at 02:33:05 and exited with code 0. At 02:33:59 the watcher reported Worker active on the first push and the saved phase returned to normal.

## Approval and verification

The December 15 read-only preview verified the running AWAC Mobile host, controller task and Q5 launcher. All 20 native modules matched the launcher's hashes. The Q5 request handler changes the default draft setting. The runtime module and the production host's managed-update lock remain unchanged. The controller reported stable RP placement and no training. These observations apply only to that preview. A new preview must verify live identities again.

Run the repository's `Review-WudResume.ps1` in an elevated PowerShell 7.5 session for a read-only preview. Recheck AWAC placement, training and maintenance activity. Use the exact returned expiration and fingerprint for `-Expires` and `-Approve` only after explicit authorization. A changed source, identity or expired plan requires a new review.

The script checks the live mobile host and a queued negative case before offering the plan. It requires an idle HEVC coordinator, the V19 runner lock and all four transaction locks. Abort on competing work. After a verified change, inspect **Check waits**, the new scheduled report and the next HEVC task result. A successful readiness check alone cannot confirm a deployment.

## Recovery

On verification failure the procedure restores the drain and stop requests first, then the original runner, readiness script and manifest. Inspect `operation.log` and `plan.json` in the fingerprint-specific recovery directory. If interrupted or marked recovery required, hold further changes until the current files are reconciled against both sets of hashes.

For a later reversal, run `./Review-WudResume.ps1 -Rollback <original-fingerprint>` with the same script and account. This read-only preview checks the original plan, successful readiness record, archived originals, current package and absence of newer HEVC requests. Review current job activity and obtain fresh approval for the reversal fingerprint. Repeat with the same `-Rollback` value and the **new** `-Expires` and `-Approve` values.

Under the same locks the reversal restores both requests before the V19 files and verifies all five hashes and the package manifest. It keeps the replaced versions and a separate log under the reversal fingerprint. Retain both recovery folders. Confirm the next coordinator check honors the pause.
