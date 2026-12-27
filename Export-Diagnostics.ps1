<#
.SYNOPSIS
Export local diagnostics.
.DESCRIPTION
Read installation and database metadata through an isolated Python invocation.
.PARAMETER Portable
Read the portable directory instead of LocalAppData. Off by default.
.PARAMETER OutputPath
New report path. Defaults to Homelab-Diagnostics.json in the working directory.
.EXAMPLE
.\Export-Diagnostics.ps1 -Portable
.NOTES
Name: Export-Diagnostics.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Dependencies: Python and SQLite
Permissions: Read profile and write output file
Inputs: Installation metadata and inventory.sqlite
Outputs: JSON diagnostics file
Logging: Standard output and PowerShell errors
ExitCodes: Success returns normally. Unhandled errors fail the invocation.
SideEffects: Creates a local report
Recovery: Choose an unused output filename and retry
#>
param([switch]$Portable, [string]$OutputPath = (Join-Path $PWD 'Homelab-Diagnostics.json'))
$ErrorActionPreference = 'Stop'
$root = if ($Portable) { Join-Path $PSScriptRoot 'portable' } else { Join-Path $env:LOCALAPPDATA 'HomelabVisualizer' }
$python = (Get-Command python.exe).Source
@'
import datetime
import gzip
import hashlib
import json
import re
from pathlib import Path
import sqlite3
import sys

root = Path(sys.argv[1])
path = root / 'inventory.sqlite'
report = dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
              python=sys.version.split()[0], sqlite=sqlite3.sqlite_version,
              installed=(root / 'installation.json').is_file(), database=path.is_file())
if report['installed']:
    manifest = json.loads((root / 'installation.json').read_text(encoding='utf-8-sig'))
    release = manifest['active']
    if re.fullmatch('release-[A-F0-9]{16}', release):
        report['release'] = release
        report['startupConfigured'] = bool(manifest.get('startup'))
        code = Path(r'C:\Program Files\HomeLab\HomeLabVisualiser\Application') if release in manifest.get('programReleases', []) else root
        files = manifest['releases'][release]
        report['nativeDashboard'] = 'HLV.exe' in files
        report['mcpAvailable'] = 'homelab_mcp.py' in files and (root/'mcp-runtime'/'Scripts'/'python.exe').is_file()
        report['filesVerified'] = bool(files) and all(
            re.fullmatch(r'[a-zA-Z_]+\.(py|ps1|html|js|mjs|css)|Test-PhotoRecovery\.py|Review-(?:WinGetScope|VhdxDrain)\.ps1|check_pocketrisu\.cjs|HLV\.exe|OxyPlot(?:\.WindowsForms)?\.dll|OxyPlot-LICENSE\.txt|PyYAML\.zip|mcp-requirements\.txt|Microsoft\.Web\.WebView2\.(Core|WinForms)\.dll|WebView2Loader\.dll|WebView2-LICENSE\.txt', name)
            and (code/release/name).is_file()
            and (code/release/name).resolve() == code/release/name
            and hashlib.sha256((code/release/name).read_bytes()).hexdigest().upper() == digest
            for name, digest in files.items())
if path.is_file():
    db = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=3)
    db.execute('PRAGMA trusted_schema=OFF')
    report['bytes'] = sum(f.stat().st_size for f in root.glob('inventory.sqlite*') if f.is_file())
    report['integrity'] = db.execute('PRAGMA quick_check(1)').fetchone()[0] == 'ok'
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    report['counts'] = {name:db.execute('SELECT count(*) FROM '+name).fetchone()[0]
                        for name in ('samples','heartbeats','settings','incidents','changes','events','hourly','acknowledgments','views','profiles','docker_events') if name in tables}
    if 'docker_notices' in tables:
        report['dockerStream'] = dict(retainedNotices=db.execute("SELECT count(*) FROM docker_notices").fetchone()[0],
            lastNotice=db.execute("SELECT max(last_seen) FROM docker_notices").fetchone()[0],
            attempts={reason:count for reason,count in db.execute("SELECT reason,sum(occurrences) FROM docker_notices GROUP BY reason")
                      if reason in ("Stream interrupted","Invalid event","Oversized event","Docker clock ahead",
                                    "Checkpoint outside replay window","Host clock moved back")},
            lastReceipt=db.execute("SELECT max(received) FROM docker_events").fetchone()[0])
    if 'control_changes' in tables:
        report['controlChanges'] = dict(db.execute("SELECT outcome, count(*) FROM control_changes GROUP BY outcome"))
    if 'connections' in tables:
        report['storedConnections'] = db.execute("SELECT count(*) FROM connections WHERE sealed IS NOT NULL").fetchone()[0]
    if 'archive_checks' in tables:
        row = db.execute('SELECT checked,result FROM archive_checks ORDER BY checked DESC LIMIT 1').fetchone()
        if row:
            check = json.loads(row[1])
            report['lastBackupCheck'] = dict(at=row[0],passed=not check.get('failed',False))
            startup = check.get('startup',{})
            if startup.get('release')==report.get('release') and startup.get('status') in ('Passed','Review','Failed'):
                report['lastBackupCheck']['databaseStartup'] = startup['status']
    if 'maintenance_review' in tables:
        row = db.execute('SELECT body FROM maintenance_review WHERE id=1').fetchone()
        if row:
            result = json.loads(row[0])
            report['lastMaintenanceReview'] = dict(checked=result['checked'],policy=result['baseline'],
                markers=sum(item['state']=='Present' for item in result['markers'].values()),
                busyTasks=len(result['tasks']['busy']),unresolved=result.get('unresolved'),
                imageMatches=sum(item.get('recovery')=='Previous image matched' for item in result['rows']),
                checksumMatches=sum(item.get('archive')=='Checksum matched' for item in result['rows']),
                checksumFailures=sum(item.get('archive')=='Checksum mismatch' for item in result['rows']))
    if 'verification' in tables:
        latest = db.execute('SELECT checked,version,results FROM verification ORDER BY id DESC LIMIT 1').fetchone()
        if latest:
            checks = json.loads(latest[2])
            report['verificationAtRun'] = dict(checked=latest[0],version=latest[1],counts={
                label:sum(row.get('status') == label for row in checks.values())
                for label in ('Passed','Failed','Review','Unknown')})
            link = checks.get('launchers',{})
            if link:
                report['verificationAtRun']['shortcuts'] = {k:link[k] for k,allowed in (
                    ('status',('Passed','Failed','Unknown')),('launchMode',('Background','Dashboard')),
                    ('shortcutSource',('Startup link','Dashboard link','Shortcut unconfirmed'))) if link.get(k) in allowed}
    if 'samples' in tables:
        sample = db.execute("SELECT observed,cpu,memory FROM samples WHERE uid='visualizer:collector' ORDER BY observed DESC LIMIT 1").fetchone()
        if sample:
            report['collectorResources'] = dict(observed=sample[0],cpuPercent=sample[1],workingSetMiB=sample[2])
    if 'snapshot' in tables:
        saved = dict(db.execute('SELECT source,body FROM snapshot'))
        for name in ('Windows','Events'):
            if name not in saved and name+'.gz' in saved:
                saved[name] = gzip.decompress(saved[name+'.gz'])
        report['sources'] = {name:dict(lastSuccess=data.get('observed'), nodes=len(data['nodes']),
                                       links=len(data['edges']), waitMs=data.get('waitMs'), cpuMs=data.get('cpuMs'),
                                       durationMs=data.get('durationMs') if 'waitMs' in data else None)
                             for name,body in saved.items()
                             if name in ('WUD','Windows','Docker','Stats','Kuma','Events','WSL','AWAC','Ollama','Backups','Tailscale','DNS','Proxy','Network')
                             for data in [json.loads(body)]}
        row = db.execute("SELECT body FROM snapshot WHERE source='Docker'").fetchone()
        docker = json.loads(row[0]) if row else {}
        row = db.execute("SELECT body FROM snapshot WHERE source='Stats'").fetchone()
        if row:
            stats = json.loads(row[0])
            containers = [n for n in docker.get('nodes',{}).values() if n['kind']=='container']
            report['resourcesAtLastScan'] = dict(containers=len(containers), samples=len(stats['samples']),
                capped=sum(n.get('limits',{}).get('memory',0)>0 for n in containers),
                uncapped=sum(n.get('limits',{}).get('memory')==0 for n in containers),
                configuredAlerts=sum(bool(p.get('after')) for p in stats.get('pressure',{}).values()))
        if 'gaps' in docker:
            results = [check['result'] for item in docker['environment'] for check in item.get('comparison',{}).values()]
            report['environmentAtLastScan'] = dict(matches=results.count('Matches'),differences=results.count('Differs'),
                uncertain=results.count('Unknown') + results.count('Partial coverage'),skipped=docker['skipped'])
        sync = json.loads(saved['Events']).get('syncLog') if 'Events' in saved else None
        if sync:
            report['syncHoldsAtLastScan'] = {k:sync[k] for k in ('entries','timeouts','latest')
                                              if type(sync.get(k)) is int}
    if 'settings' in tables:
        report['revision'] = db.execute('SELECT coalesce(max(revision),0) FROM settings').fetchone()[0]
        source = 'visualizer_revisions' if 'backup_settings' in tables else 'monitoring_revisions' if 'scan_settings' in tables else 'monitoring_history' if 'alert_settings' in tables else 'settings'
        if 'retention_settings' in tables:
            source = 'collector_revisions'
        if 'restart_settings' in tables:
            source = 'current_revisions'
        row = db.execute('SELECT desired FROM ' + source + ' ORDER BY revision DESC LIMIT 1').fetchone()
        if row:
            report['settingsSha256'] = hashlib.sha256(row[0].encode()).hexdigest()
    if 'incidents' in tables:
        report['openIncidents'] = db.execute('SELECT count(*) FROM incidents WHERE ended IS NULL').fetchone()[0]
    db.close()
with Path(sys.argv[2]).open('x', encoding='utf8') as out:
    json.dump(report, out, indent=2)
'@ | & $python -I - $root $OutputPath
if ($LASTEXITCODE) { throw 'Diagnostic export failed. Choose a new output filename.' }
Get-Item -LiteralPath $OutputPath
