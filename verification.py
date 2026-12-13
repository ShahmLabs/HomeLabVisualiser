"""On-demand local checks with versioned, expiring evidence."""
import hashlib
import json
import re
import subprocess
import threading
import time

from discovery import graph
import settings

VERSION = 2
LOCK = threading.Lock()


def digest(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()


def installed(root):
    if not re.fullmatch("release-[A-F0-9]{16}",root.name):
        return "Unknown", "Running outside a tracked installation", None
    try:
        manifest = json.loads((root.parent/"installation.json").read_text(encoding="utf-8-sig"))
        files = manifest["releases"][root.name]
        if (manifest["product"] != "HomelabVisualizer" or manifest["active"] != root.name or
                not {"server.py","verification.py","control.py","media.py","seerr.py","app.js","index.html","style.css"} <= files.keys()):
            raise ValueError
        actual = {}
        for name in files:
            path = root/name
            if (not re.fullmatch(r"[a-zA-Z_]+\.(py|ps1|html|js|mjs|css)",name)
                    or path.resolve(strict=True) != path or path.stat().st_size > 2**20):
                raise ValueError
            actual[name] = hashlib.sha256(path.read_bytes()).hexdigest().upper()
        if actual != files:
            raise ValueError
        return "Passed",f"{len(files)} files match installation manifest",digest([root.name,files])
    except (OSError,KeyError,TypeError,AttributeError,ValueError):
        return "Failed","Installed files or manifest could not be verified",None


def workload_checks(sources):
    checks = {}
    for source,kind in (("Docker","container"),("Kuma","monitor")):
        data = sources.get(source,{})
        if data.get("error") or data.get("pending"):
            continue
        for uid,node in data.get("nodes",{}).items():
            if node["kind"] != kind:
                continue
            if kind == "container":
                state = node["state"]
                health = node.get("health")
                if state != "running":
                    status, detail = "Review",state
                elif health in ("healthy","unhealthy"):
                    status, detail = ("Passed" if health == "healthy" else "Failed"),"Docker probe · "+health
                else:
                    status, detail = "Unknown", health or "No Docker health probe"
                observed = data["observed"]
                identity = node
            else:
                status = {"up":"Passed","down":"Failed"}.get(node["state"],"Unknown")
                detail = "Kuma heartbeat · "+node["state"]
                observed = node.get("heartbeat")
                identity = {k:node.get(k) for k in ("name","check","intervalSeconds","state","hostHash","protocol","port")}
            checks[uid] = dict(name=node["name"],source=source,status=status,detail=detail,
                               observed=observed,fingerprint=digest([uid,identity]))
    return checks


def run(db, root, snapshot, probes):
    if not LOCK.acquire(blocking=False):
        raise ValueError("Verification is already running")
    try:
        sources = {}
        checks = {}
        for key in ("Docker","Kuma"):
            try:
                sources[key] = graph(key,probes[key]())
            except (OSError,subprocess.SubprocessError,KeyError,TypeError,ValueError,IndexError):
                pass
        checks.update(workload_checks(sources))
        now = time.time()
        for key in ("Docker","Kuma"):
            count = sum(row["source"] == key for row in checks.values())
            if not count:
                checks[key] = dict(name=key,source=key,status="Unknown",detail="No current observations",observed=now)
        status,detail,fingerprint = installed(root)
        checks["installation"] = dict(name="Installed files",source="Local",status=status,detail=detail,
                                      fingerprint=fingerprint,observed=now)
        integrity = db.execute("PRAGMA quick_check(1)").fetchone() == ("ok",)
        checks["database"] = dict(name="Inventory database",source="Local",status="Passed" if integrity else "Failed",
                                  detail="SQLite quick check",observed=now)
        saved = settings.read(db)
        match = saved["revision"] == snapshot.get("revision") and saved["values"] == snapshot.get("effective")
        checks["settings"] = dict(name="Monitoring settings",source="Local",status="Passed" if match else "Review",
                                  detail=f"Revision {saved['revision']} · " + ("in use" if match else "awaiting adoption"),
                                  fingerprint=digest([saved["revision"],saved["values"]]),observed=now)
        with db:
            db.execute("INSERT INTO verification(checked,version,results) VALUES(?,?,?)",
                       (now,VERSION,json.dumps(checks)))
            db.execute("DELETE FROM verification WHERE id NOT IN (SELECT id FROM verification ORDER BY id DESC LIMIT 10)")
    finally:
        LOCK.release()


def report(db, root, snapshot):
    latest = db.execute("SELECT id,checked,version,results FROM verification ORDER BY id DESC LIMIT 1").fetchone()
    if not latest:
        return dict(checks={})
    run_id,checked,version,body = latest
    checks = json.loads(body)
    now = time.time()
    current = workload_checks(snapshot["sources"])
    saved = settings.read(db)
    freshness = 2*saved["values"]["pollSeconds"]+30
    for uid,row in checks.items():
        source = snapshot["sources"].get(row["source"],{})
        if version != VERSION:
            row["invalid"] = "Check definition changed"
        elif uid == "installation" and row.get("fingerprint") != installed(root)[2]:
            row["invalid"] = "Installation changed"
        elif uid == "settings" and (row["fingerprint"] != digest([saved["revision"],saved["values"]]) or
                                    snapshot.get("revision") != saved["revision"] or snapshot.get("collectorError")):
            row["invalid"] = "Settings or adoption changed"
        elif row["source"] != "Local" and (snapshot.get("collectorError") or source.get("pending") or
                source.get("error") or now-source.get("observed",0) > freshness):
            row["invalid"] = "Collector unavailable"
        elif uid.startswith(("container:","monitor:")) and current.get(uid,{}).get("fingerprint") != row["fingerprint"]:
            row["invalid"] = "State or identity changed"
        elif now-checked > 900 or now < checked:
            row["invalid"] = "Expired"
    for uid,row in current.items():
        if uid not in checks:
            checks[uid] = dict(name=row["name"],source=row["source"],status="Unknown",
                               detail="Not checked in this run",observed=None)
    return dict(id=run_id,checked=checked,version=version,checks=checks)
