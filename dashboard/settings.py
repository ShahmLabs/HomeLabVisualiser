"""Summary: Versioned local settings for the visualizer itself. No external write targets.
Description: Validate and sign previews before applying local settings.
Name: settings.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Application
Trigger: Collector import
Parameters: No CLI. Use the typed arguments of the requested operation.
Dependencies: Python and hashlib, hmac, json, secrets, sqlite3, time
Permissions: Collector user with access to profile database, revision and requested values
Inputs: Profile database, revision and requested values
Outputs: Settings snapshots, previews and receipts
Logging: Collector diagnostics and caller error handling
ExitCodes: Library functions return values or raise exceptions
SideEffects: Updates the local settings database
Recovery: Restore previous values using a fresh preview
Example: Import settings from the visualiser runtime
"""
import hashlib
import hmac
import json
import secrets
import sqlite3
import time

BASE = {
    "pollSeconds": dict(label="Seconds between scans", default=60, min=30, max=600),
    "diskFreePercent": dict(label="Warn below free disk (%)", default=10, min=1, max=30),
}
ALERTS = {
    "cpuPercent": dict(label="Host CPU at or above (%)", default=0, min=0, max=100),
    "memoryPercent": dict(label="Host memory at or above (%)", default=0, min=0, max=100),
    "highSamples": dict(label="Consecutive high samples", default=3, min=1, max=10),
}
SCHEDULE = {
    "networkMinutes": dict(label="Network minimum gap (min)", default=0, min=0, max=30),
}
BACKUPS = {
    "backupCount": dict(label="Maximum local backups", default=50, min=1, max=200),
    "backupMiB": dict(label="Backup storage (MiB)", default=256, min=32, max=2048),
}
RETENTION = {
    "historyHours": dict(label="Chart history (hours)", default=24, min=1, max=24),
    "historyThousands": dict(label="Points per table (thousands)", default=0, min=0, max=1000),
    "historyDays": dict(label="Hourly summaries (days)", default=7, min=1, max=30),
    "historyIncidents": dict(label="Closed incidents", default=200, min=25, max=1000),
    "historyChanges": dict(label="Inventory changes", default=500, min=25, max=500),
}
MONITORING = {**BASE, **ALERTS, **SCHEDULE}
RESTARTS = {"restartCount": dict(label="Container restarts in 15 min", default=0, min=0, max=100)}
SCHEMA = {**MONITORING, **RESTARTS, **BACKUPS, **RETENTION}
LEGACY = (BASE.keys(), BASE.keys() | ALERTS.keys(), MONITORING.keys(), MONITORING.keys() | BACKUPS.keys(),
          SCHEMA.keys()-RESTARTS.keys())
SIGNING_KEY = secrets.token_bytes(32)


def initialize_settings(db):
    db.execute("""CREATE TABLE IF NOT EXISTS archive_restores(
        revision INTEGER PRIMARY KEY, source TEXT NOT NULL
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS settings(
        revision INTEGER PRIMARY KEY, approved REAL, fingerprint TEXT UNIQUE,
        previous TEXT, desired TEXT, actor TEXT
    )""")
    # Older releases validate exactly two keys in settings on every scan.
    db.execute("""CREATE TABLE IF NOT EXISTS alert_settings(
        revision INTEGER PRIMARY KEY, previous TEXT, desired TEXT
    )""")
    db.execute("""CREATE VIEW IF NOT EXISTS monitoring_history AS
        SELECT revision,approved,fingerprint,actor,
               json_patch(s.previous,coalesce(a.previous,'{}')) AS previous,
               json_patch(s.desired,coalesce(a.desired,'{}')) AS desired
        FROM settings s LEFT JOIN alert_settings a USING (revision)""")
    # Older collectors must still be able to read and validate their original five keys.
    db.execute("""CREATE TABLE IF NOT EXISTS scan_settings(
        revision INTEGER PRIMARY KEY, previous TEXT, desired TEXT
    )""")
    db.execute("""CREATE VIEW IF NOT EXISTS monitoring_revisions AS
        SELECT revision,approved,fingerprint,actor,
               json_patch(h.previous,coalesce(c.previous,'{}')) AS previous,
               json_patch(h.desired,coalesce(c.desired,'{}')) AS desired
        FROM monitoring_history h LEFT JOIN scan_settings c USING (revision)""")
    db.execute("""CREATE TABLE IF NOT EXISTS backup_settings(
        revision INTEGER PRIMARY KEY, previous TEXT, desired TEXT
    )""")
    db.execute("""CREATE VIEW IF NOT EXISTS visualizer_revisions AS
        SELECT revision,approved,fingerprint,actor,
               json_patch(m.previous,coalesce(b.previous,'{}')) AS previous,
               json_patch(m.desired,coalesce(b.desired,'{}')) AS desired
        FROM monitoring_revisions m LEFT JOIN backup_settings b USING (revision)""")
    db.execute("""CREATE TABLE IF NOT EXISTS retention_settings(
        revision INTEGER PRIMARY KEY, previous TEXT, desired TEXT
    )""")
    db.execute("""CREATE VIEW IF NOT EXISTS collector_revisions AS
        SELECT revision,approved,fingerprint,actor,
               json_patch(v.previous,coalesce(r.previous,'{}')) AS previous,
               json_patch(v.desired,coalesce(r.desired,'{}')) AS desired
        FROM visualizer_revisions v LEFT JOIN retention_settings r USING (revision)""")
    db.execute("""CREATE TABLE IF NOT EXISTS restart_settings(
        revision INTEGER PRIMARY KEY, previous TEXT, desired TEXT
    )""")
    db.execute("""CREATE VIEW IF NOT EXISTS current_revisions AS
        SELECT revision,approved,fingerprint,actor,
               json_patch(c.previous,coalesce(r.previous,'{}')) AS previous,
               json_patch(c.desired,coalesce(r.desired,'{}')) AS desired
        FROM collector_revisions c LEFT JOIN restart_settings r USING (revision)""")


def recovery_marks(db):
    """Compare local configuration without exporting names, notes or credentials."""
    queries = {
        "Monitoring": ("settings","SELECT revision,fingerprint,desired FROM settings ORDER BY revision DESC LIMIT 1"),
        "Alert settings": ("alert_settings","SELECT revision,desired FROM alert_settings ORDER BY revision DESC LIMIT 1"),
        "Change receipts": ("control_changes","SELECT id,fingerprint,outcome FROM control_changes ORDER BY id"),
        "Compose profiles": ("profiles","SELECT id,name,project,parent,settings FROM profiles ORDER BY id"),
        "Saved views": ("views","SELECT name,body FROM views ORDER BY name"),
        "Component notes": ("component_notes","SELECT uid,version,sealed FROM component_notes ORDER BY uid"),
        "Connection versions": ("connections","SELECT target,version,deadline FROM connections ORDER BY target"),
    }
    marks = dict.fromkeys(queries)
    db.execute("SAVEPOINT recovery_marks")
    try:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "backup_settings" in tables and db.execute("SELECT 1 FROM backup_settings LIMIT 1").fetchone():
            queries["Backup limits"] = ("backup_settings","SELECT desired FROM backup_settings ORDER BY revision DESC LIMIT 1")
        if "retention_settings" in tables and db.execute("SELECT 1 FROM retention_settings LIMIT 1").fetchone():
            queries["History limits"] = ("retention_settings","SELECT desired FROM retention_settings ORDER BY revision DESC LIMIT 1")
        if "restart_settings" in tables and db.execute("SELECT 1 FROM restart_settings LIMIT 1").fetchone():
            queries["Restart alerts"] = ("restart_settings","SELECT desired FROM restart_settings ORDER BY revision DESC LIMIT 1")
        if "scan_settings" in tables:
            queries["Monitoring"] = ("settings","""SELECT s.revision,fingerprint,
                CASE WHEN c.revision IS NULL THEN s.desired ELSE json_patch(s.desired,c.desired) END
                FROM settings s LEFT JOIN scan_settings c USING (revision) ORDER BY s.revision DESC LIMIT 1""")
        for section,(table,query) in queries.items():
            if table not in tables:
                continue
            try:
                mark = hashlib.sha256()
                for row in db.execute(query):
                    mark.update(json.dumps(row).encode())
                marks[section] = mark.hexdigest()
            except (sqlite3.OperationalError,TypeError):
                # Older archives may have a different set of columns.
                continue
    finally:
        db.execute("RELEASE recovery_marks")
    return marks


def validate(values):
    if not isinstance(values, dict) or values.keys() != SCHEMA.keys():
        raise ValueError("Expected only the visualizer settings")
    for key, rule in SCHEMA.items():
        value = values[key]
        if type(value) is not int or not rule["min"] <= value <= rule["max"]:
            raise ValueError(f"{key} must be an integer from {rule['min']} to {rule['max']}")
    return values


def read(db):
    row = db.execute("""SELECT revision,approved,fingerprint,previous,desired,actor
                        FROM current_revisions ORDER BY revision DESC LIMIT 1""").fetchone()
    defaults = {k: rule["default"] for k, rule in SCHEMA.items()}
    if not row:
        return dict(revision=0, values=defaults)
    revision, approved, fingerprint, previous, desired, actor = row
    def decode(body):
        values = json.loads(body)
        return validate({**defaults, **values} if values.keys() in LEGACY else values)
    return dict(revision=revision, approved=approved, fingerprint=fingerprint, actor=actor,
                previous=decode(previous), values=decode(desired),storedKeys=list(json.loads(desired)))


def sign(plan):
    return hmac.new(SIGNING_KEY, json.dumps(plan, sort_keys=True).encode(), hashlib.sha256).hexdigest()


def history_expiry(db, values, *, prune=False):
    """Count and expire with the same predicates. Keep complete timestamp groups together."""
    now = time.time()
    counts = {}
    def expire(table, condition, arg):
        verb = "DELETE" if prune else "SELECT count(*)"
        result = db.execute(f"{verb} FROM {table} WHERE {condition}", (arg,))
        if not prune:
            counts[table] = result.fetchone()[0]

    limit = values["historyThousands"]*1000
    for table in ("samples","heartbeats","hardware","containerIo"):
        cutoff = now - values["historyHours"]*3600
        if limit:
            overflow = db.execute(f"SELECT observed FROM {table} ORDER BY observed DESC LIMIT 1 OFFSET ?",(limit,)).fetchone()
            if overflow and overflow[0]>=cutoff:
                expire(table,"observed <= ?",overflow[0])
                continue
        expire(table,"observed < ?",cutoff)
    expire("hourly","hour < ?",int(now//3600)-24*values["historyDays"])
    expire("incidents","""id IN (SELECT id FROM incidents WHERE ended IS NOT NULL
           ORDER BY ended DESC,id DESC LIMIT -1 OFFSET ?)""",values["historyIncidents"])
    expire("events","sequence <= (SELECT sequence FROM events ORDER BY sequence DESC LIMIT 1 OFFSET ?)",values["historyChanges"])
    expire("changes","rowid <= (SELECT rowid FROM changes ORDER BY rowid DESC LIMIT 1 OFFSET ?)",min(200,values["historyChanges"]))
    if prune:
        db.execute("DELETE FROM acknowledgments WHERE incident NOT IN (SELECT id FROM incidents)")
    else:
        return dict(estimatedAt=int(now),rows=counts,
                    warning="Limits apply on the next scan. Restoring limits cannot recover expired history.")


def preview(db, draft, *, archive=None):
    current = read(db)
    values = draft.get("values")
    if isinstance(values,dict) and values.keys() in (*LEGACY,BACKUPS.keys(),RETENTION.keys(),RESTARTS.keys()):
        values = {**current["values"], **values}
    validate(values)
    if draft.get("revision") != current["revision"]:
        raise ValueError("Settings changed. Reload before previewing.")
    if current["values"] == values:
        raise ValueError("No changes to preview")
    plan = dict(revision=current["revision"], before=current["values"], values=values,
                target="inventory.sqlite / settings + alert_settings + scan_settings + backup_settings + retention_settings + restart_settings", expires=int(time.time()) + 300)
    if any(values[k]!=current["values"][k] for k in RETENTION):
        plan["historyExpiry"] = history_expiry(db,values)
    if archive:
        plan["archive"] = archive
    fingerprint = sign(plan)
    rollback = dict(plan, revision=plan["revision"]+1, before=values, values=plan["before"],
                    requires=fingerprint)
    rollback.pop("archive",None)
    if "historyExpiry" in plan:
        rollback["historyExpiry"] = history_expiry(db,rollback["values"])
    return dict(plan=plan, fingerprint=fingerprint, rollback=dict(plan=rollback, fingerprint=sign(rollback)))


def apply(db, request, *, root=None):
    plan = request.get("plan")
    if not isinstance(plan, dict) or request.get("fingerprint") != sign(plan):
        raise ValueError("Invalid plan approval")
    values = validate(plan.get("values"))
    if "archive" in plan:
        from verification import check_archive_digest, recovery_disk
        source = plan["archive"]
        if root is None:
            raise ValueError("Archive location required")
        folder = root.parent
        if "disk" in source:
            from pathlib import Path
            disk = recovery_disk(root,source["disk"])
            if disk["folder"] != source["folder"]:
                raise ValueError("Recovery folder changed. Preview again.")
            folder = Path(disk["folder"])
        check_archive_digest(folder/source["name"],source["sha256"])
    with db:
        db.execute("BEGIN IMMEDIATE")
        current = read(db)
        if plan["expires"] <= time.time():
            raise ValueError("Approval expired. Preview again.")
        if (current["revision"] != plan["revision"] or current["values"] != plan["before"]
                or "requires" in plan and current.get("fingerprint") != plan["requires"]):
            raise ValueError("Stale plan. Reload settings.")
        def pair(keys):
            return tuple(json.dumps({k: row[k] for k in keys}) for row in (current["values"],values))
        change = db.execute("""INSERT INTO settings(approved,fingerprint,previous,desired,actor)
                            VALUES(?,?,?,?,?)""", (time.time(), request["fingerprint"],
                            *pair(BASE), "local operator"))
        db.execute("INSERT INTO alert_settings VALUES(?,?,?)", (change.lastrowid,*pair(ALERTS)))
        db.execute("INSERT INTO scan_settings VALUES(?,?,?)", (change.lastrowid,*pair(SCHEDULE)))
        db.execute("INSERT INTO backup_settings VALUES(?,?,?)", (change.lastrowid,*pair(BACKUPS)))
        db.execute("INSERT INTO retention_settings VALUES(?,?,?)", (change.lastrowid,*pair(RETENTION)))
        db.execute("INSERT INTO restart_settings VALUES(?,?,?)", (change.lastrowid,*pair(RESTARTS)))
        if "archive" in plan:
            db.execute("INSERT INTO archive_restores VALUES(?,?)",(change.lastrowid,json.dumps(source)))
        result = read(db)
        if result["values"] != values or result["fingerprint"] != request["fingerprint"]:
            raise ValueError("Settings verification failed. Transaction rolled back.")
    return result
