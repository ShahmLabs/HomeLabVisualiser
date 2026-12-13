import time

from settings import initialize_settings


def initialize(db):
    initialize_settings(db)
    db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS snapshot(source TEXT PRIMARY KEY, body TEXT);
        CREATE TABLE IF NOT EXISTS changes(observed REAL, name TEXT, change TEXT);
        CREATE TABLE IF NOT EXISTS samples(
            observed REAL, uid TEXT, cpu REAL, memory REAL, PRIMARY KEY(observed, uid)
        );
        CREATE TABLE IF NOT EXISTS incidents(
            id INTEGER PRIMARY KEY, source TEXT, uid TEXT, name TEXT,
            symptom TEXT, opened REAL, last_seen REAL, ended REAL, outcome TEXT
        );
        CREATE UNIQUE INDEX IF NOT EXISTS active ON incidents(source, uid) WHERE ended IS NULL;
    """)


def record(db, source, current, limit):
    now = time.time()
    observations = {}
    if "error" in current:
        observations["collector:" + source] = (source, "Collection failed · " + current["error"])
    else:
        now = current["observed"]
        observations["collector:" + source] = (source, None)
        for uid, node in current["nodes"].items():
            if node["kind"] == "container" and node.get("health") in ("healthy", "unhealthy"):
                symptom = "Docker health check failed" if node["health"] == "unhealthy" else None
            elif node["kind"] == "monitor" and node["state"] in ("down", "up"):
                symptom = "Kuma reported DOWN" if node["state"] == "down" else None
            elif node["kind"] == "certificate" and node["state"] != "unknown":
                symptom = None if node["state"] == "within validity dates" else "TLS certificate " + node["state"]
            elif node["kind"] == "disk" and node.get("Size") and node.get("FreeSpace") is not None:
                symptom = f"Under {limit}% free space" if node["FreeSpace"] / node["Size"] < limit / 100 else None
            else:
                continue
            observations[uid] = (node["name"], symptom)
        db.executemany("INSERT OR REPLACE INTO samples VALUES(?,?,?,?)", (
            (now, uid, sample["cpu"], sample["memory"])
            for uid, sample in current.get("samples", {}).items()
        ))

    active = dict(db.execute("SELECT uid,id FROM incidents WHERE source=? AND ended IS NULL", (source,)))
    for uid, (name, symptom) in observations.items():
        incident = active.pop(uid, None)
        if symptom:
            if incident:
                db.execute("UPDATE incidents SET last_seen=?, symptom=?, name=? WHERE id=?",
                           (now, symptom, name, incident))
            else:
                db.execute("""INSERT INTO incidents(source, uid, name, symptom, opened, last_seen)
                              VALUES(?,?,?,?,?,?)""", (source, uid, name, symptom, now, now))
        elif incident:
            outcome = "Recovered"
            if uid.startswith("disk:"):
                previous = db.execute("SELECT symptom FROM incidents WHERE id=?", (incident,)).fetchone()[0]
                if previous != f"Under {limit}% free space":
                    outcome = "Closed after threshold change"
            db.execute("UPDATE incidents SET ended=?, outcome=? WHERE id=?", (now, outcome, incident))
    if "error" not in current:
        for uid, incident in active.items():
            if uid not in current["nodes"]:
                db.execute("UPDATE incidents SET ended=?, outcome='No longer observed' WHERE id=?",
                           (now, incident))


def history(db):
    now = time.time()
    with db:
        db.execute("DELETE FROM samples WHERE observed < ?", (now - 86400,))
        db.execute("""DELETE FROM incidents WHERE id IN (
            SELECT id FROM incidents WHERE ended IS NOT NULL ORDER BY ended DESC LIMIT -1 OFFSET 200
        )""")
    trends = {}
    for uid, observed, cpu, memory in db.execute(
            "SELECT uid, observed, cpu, memory FROM samples WHERE observed >= ? ORDER BY observed",
            (now - 3600,)):
        trends.setdefault(uid, []).append([observed, cpu, memory])
    rows = db.execute("""SELECT * FROM incidents
                         ORDER BY ended IS NULL DESC, coalesce(ended, last_seen) DESC""")
    keys = [c[0] for c in rows.description]
    return dict(trends=trends, incidents=[dict(zip(keys, row)) for row in rows])


TASK_EVENTS = {
    100: "Started", 101: "Start failed", 102: "Scheduler completed", 111: "Terminated",
    200: "Action started", 201: "Action finished", 203: "Action launch failed",
}


def task_runs(current, old):
    # The event channel also contains unrelated record IDs. Detect lost overlap
    # with the previous filtered batch instead of assuming consecutive IDs.
    batch = current.pop("events")
    prior = old.get("records", [])
    records = {(e["record"], e["at"]): e for e in prior}
    incoming = {(e["record"], e["at"]): e for e in batch}
    if prior and batch and max(e["record"] for e in batch) < prior[0]["record"]:
        records.clear()
        current["gap"] = current["observed"]
    elif prior and len(batch) == 500 and records.keys().isdisjoint(incoming):
        current["gap"] = current["observed"]
    elif "gap" in old:
        current["gap"] = old["gap"]
    records.update(incoming)
    current["records"] = sorted(records.values(), key=lambda e: e["record"], reverse=True)[:2000]
    runs = {}
    for event in current["records"]:
        task = event["task"].casefold()
        correlation = (event["run"] or f"record:{event['record']}").strip("{}").lower()
        run = runs.setdefault((task, correlation), dict(task=event["task"], correlation=correlation,
                                                      events=[], outcome="Incomplete evidence"))
        code = event["event"]
        run["events"].append(dict(at=event["at"], record=event["record"], result=event["result"],
                                  label=TASK_EVENTS[code]))
        if code == 100:
            run["start"] = event["at"]
        if code in (101, 102, 111):
            run["end"] = event["at"]
            run["outcome"] = TASK_EVENTS[code]
        if code == 203 or (code == 201 and event["result"] not in (None, "0", 0)):
            run["outcome"] = "Action needs review"
    current["runs"] = {}
    for run in runs.values():
        run["events"].reverse()
        if "start" not in run and run["outcome"] == "Scheduler completed":
            run["outcome"] = "Completion only"
        if "start" in run and "end" in run:
            elapsed = run["end"] - run["start"]
            if elapsed >= 0:
                run["durationMs"] = elapsed
            else:
                run["outcome"] = "Clock discrepancy"
        current["runs"].setdefault(run["task"], []).append(run)
