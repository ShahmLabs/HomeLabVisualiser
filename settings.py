"""Versioned local settings for the visualizer itself. No external write targets."""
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
MONITORING = {**BASE, **ALERTS, **SCHEDULE}
SCHEMA = {**MONITORING, **BACKUPS}
LEGACY = (BASE.keys(), BASE.keys() | ALERTS.keys(), MONITORING.keys())
SIGNING_KEY = secrets.token_bytes(32)


def initialize_settings(db):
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


def recovery_marks(db):
    """Compare local configuration without exporting names, notes or credentials."""
    queries = {
        "Monitoring": ("settings","SELECT revision,fingerprint,desired FROM settings ORDER BY revision DESC LIMIT 1"),
        "Alert settings": ("alert_settings","SELECT revision,desired FROM alert_settings ORDER BY revision DESC LIMIT 1"),
        "Change receipts": ("control_changes","SELECT id,fingerprint,outcome FROM control_changes ORDER BY id"),
        "Compose profiles": ("profiles","SELECT id,name,project,parent,settings FROM profiles ORDER BY id"),
        "Saved views": ("views","SELECT name,body FROM views ORDER BY name"),
        "Connection versions": ("connections","SELECT target,version,deadline FROM connections ORDER BY target"),
    }
    marks = dict.fromkeys(queries)
    db.execute("SAVEPOINT recovery_marks")
    try:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "backup_settings" in tables and db.execute("SELECT 1 FROM backup_settings LIMIT 1").fetchone():
            queries["Backup limits"] = ("backup_settings","SELECT desired FROM backup_settings ORDER BY revision DESC LIMIT 1")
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
                        FROM visualizer_revisions ORDER BY revision DESC LIMIT 1""").fetchone()
    defaults = {k: rule["default"] for k, rule in SCHEMA.items()}
    if not row:
        return dict(revision=0, values=defaults)
    revision, approved, fingerprint, previous, desired, actor = row
    def decode(body):
        values = json.loads(body)
        return validate({**defaults, **values} if values.keys() in LEGACY else values)
    return dict(revision=revision, approved=approved, fingerprint=fingerprint, actor=actor,
                previous=decode(previous), values=decode(desired))


def sign(plan):
    return hmac.new(SIGNING_KEY, json.dumps(plan, sort_keys=True).encode(), hashlib.sha256).hexdigest()


def preview(db, draft):
    current = read(db)
    values = draft.get("values")
    if isinstance(values,dict) and (values.keys() in LEGACY or values.keys()==BACKUPS.keys()):
        values = {**current["values"], **values}
    validate(values)
    if draft.get("revision") != current["revision"]:
        raise ValueError("Settings changed. Reload before previewing.")
    if current["values"] == values:
        raise ValueError("No changes to preview")
    plan = dict(revision=current["revision"], before=current["values"], values=values,
                target="inventory.sqlite / settings + alert_settings + scan_settings + backup_settings", expires=int(time.time()) + 300)
    fingerprint = sign(plan)
    rollback = dict(plan, revision=plan["revision"]+1, before=values, values=plan["before"],
                    requires=fingerprint)
    return dict(plan=plan, fingerprint=fingerprint, rollback=dict(plan=rollback, fingerprint=sign(rollback)))


def apply(db, request):
    plan = request.get("plan")
    if not isinstance(plan, dict) or request.get("fingerprint") != sign(plan):
        raise ValueError("Invalid plan approval")
    values = validate(plan.get("values"))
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
        result = read(db)
        if result["values"] != values or result["fingerprint"] != request["fingerprint"]:
            raise ValueError("Settings verification failed. Transaction rolled back.")
    return result
