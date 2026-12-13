"""Versioned local settings for the visualizer itself. No external write targets."""
import hashlib
import hmac
import json
import secrets
import time

SCHEMA = {
    "pollSeconds": dict(label="Seconds between scans", default=60, min=30, max=600),
    "diskFreePercent": dict(label="Warn below free disk (%)", default=10, min=1, max=30),
}
SIGNING_KEY = secrets.token_bytes(32)


def initialize_settings(db):
    db.execute("""CREATE TABLE IF NOT EXISTS settings(
        revision INTEGER PRIMARY KEY, approved REAL, fingerprint TEXT UNIQUE,
        previous TEXT, desired TEXT, actor TEXT
    )""")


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
                        FROM settings ORDER BY revision DESC LIMIT 1""").fetchone()
    if not row:
        return dict(revision=0, values={k: rule["default"] for k, rule in SCHEMA.items()})
    revision, approved, fingerprint, previous, desired, actor = row
    return dict(revision=revision, approved=approved, fingerprint=fingerprint, actor=actor,
                previous=json.loads(previous), values=validate(json.loads(desired)))


def sign(plan):
    return hmac.new(SIGNING_KEY, json.dumps(plan, sort_keys=True).encode(), hashlib.sha256).hexdigest()


def preview(db, draft):
    current = read(db)
    values = validate(draft.get("values"))
    if draft.get("revision") != current["revision"]:
        raise ValueError("Settings changed. Reload before previewing.")
    if current["values"] == values:
        raise ValueError("No changes to preview")
    plan = dict(revision=current["revision"], before=current["values"], values=values,
                target="inventory.sqlite / settings", expires=int(time.time()) + 300)
    fingerprint = sign(plan)
    rollback = dict(plan, revision=plan["revision"]+1, before=values, values=plan["before"],
                    requires=fingerprint)
    return dict(plan=plan, fingerprint=fingerprint, rollback=dict(plan=rollback, fingerprint=sign(rollback)))


def apply(db, request):
    plan = request.get("plan")
    if not isinstance(plan, dict) or request.get("fingerprint") != sign(plan):
        raise ValueError("Invalid plan approval")
    values = validate(plan["values"])
    with db:
        db.execute("BEGIN IMMEDIATE")
        current = read(db)
        if plan["expires"] <= time.time():
            raise ValueError("Approval expired. Preview again.")
        if (current["revision"] != plan["revision"] or current["values"] != plan["before"]
                or "requires" in plan and current.get("fingerprint") != plan["requires"]):
            raise ValueError("Stale plan. Reload settings.")
        db.execute("""INSERT INTO settings(approved,fingerprint,previous,desired,actor)
                      VALUES(?,?,?,?,?)""", (time.time(), request["fingerprint"],
                      json.dumps(current["values"]), json.dumps(values), "local operator"))
        result = read(db)
        if result["values"] != values or result["fingerprint"] != request["fingerprint"]:
            raise ValueError("Settings verification failed. Transaction rolled back.")
    return result
