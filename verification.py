"""On-demand local checks with versioned, expiring evidence."""
import hashlib
import json
import re
import shutil
import subprocess
import threading
import time

import control
from discovery import graph, PS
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
                not {"server.py","verification.py","maintenance.py","control.py","media.py","seerr.py","Backup.ps1","app.js","index.html","style.css"} <= files.keys()):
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


ARCHIVE = re.compile(r"(?:(?:pre-release|verified)-\d+(?:\.\d+){1,3}(?:-rev\d+)?|homelab-\d{8}T\d{6}Z)\.dpapi")


def archives(db,root):
    if installed(root)[0] != "Passed":
        raise ValueError("Recovery requires an active installation with matching files")
    checks = {name:(modified,size,at,json.loads(body)) for name,modified,size,at,body in
              db.execute("SELECT * FROM archive_checks")}
    rows = []
    for path in root.parent.glob("*.dpapi"):
        if not ARCHIVE.fullmatch(path.name) or not path.is_file() or path.resolve() != path:
            continue
        info = path.stat()
        row = dict(name=path.name,modified=info.st_mtime,size=info.st_size)
        prior = checks.get(path.name)
        if prior and prior[:2] == (info.st_mtime_ns,info.st_size):
            row.update(checked=prior[2],result=prior[3])
        rows.append(row)
    rows.sort(key=lambda r:r["modified"],reverse=True)
    total = sum(r["size"] for r in rows)
    capacity = db.execute("PRAGMA page_count").fetchone()[0]*db.execute("PRAGMA page_size").fetchone()[0]
    reason = None
    if capacity > 128*1024**2:
        reason = "Database exceeds the 128 MiB backup budget."
    elif len(rows) >= 50 or total+capacity+4096 > 256*1024**2:
        reason = "Local archive limit reached. Move verified copies to private storage first."
    elif shutil.disk_usage(root.parent).free < capacity+64*1024**2:
        reason = "Insufficient free space for a local archive."
    return dict(folder=str(root.parent),rows=rows[:50],count=len(rows),size=total,blocked=reason)


def backup(db,root,request):
    if not control.LOCK.acquire(blocking=False):
        raise ValueError("Wait for the current operation to finish")
    try:
        listing = archives(db,root)
        create = request == {"action":"create"}
        if create:
            if listing["blocked"]:
                raise ValueError(listing["blocked"])
            name = time.strftime("homelab-%Y%m%dT%H%M%SZ.dpapi",time.gmtime())
        else:
            name = request.get("name")
            if request.get("action") != "verify" or not any(r["name"] == name for r in listing["rows"]):
                raise ValueError("Select an existing visualizer archive")
        path = root.parent/name
        args = [PS,"-NoProfile","-NonInteractive","-File",str(root/"Backup.ps1"),"-Path",str(path)]
        options = dict(capture_output=True,check=True,timeout=45,creationflags=subprocess.CREATE_NO_WINDOW)
        if create:
            try:
                subprocess.run(args,**options)
            except (OSError,subprocess.SubprocessError):
                raise ValueError("Backup failed. Check available space and the installation folder.") from None
        info = path.stat()
        if info.st_size > 129*1024**2 or path.resolve(strict=True) != path:
            raise ValueError("Unsupported archive size or location")
        try:
            reply = subprocess.run([*args,"-VerifyOnly","-AsJson"],**options)
            result = json.loads(reply.stdout)
            with path.open("rb") as file:
                if hashlib.file_digest(file,"sha256").hexdigest().upper() != result["sha256"]:
                    raise ValueError
        except (OSError,subprocess.SubprocessError,ValueError,KeyError):
            result = dict(failed=True)
        with db:
            db.execute("INSERT OR REPLACE INTO archive_checks VALUES(?,?,?,?,?)",
                       (name,info.st_mtime_ns,info.st_size,time.time(),json.dumps(result)))
            db.execute("""DELETE FROM archive_checks WHERE name IN
                (SELECT name FROM archive_checks ORDER BY checked DESC LIMIT -1 OFFSET 50)""")
        return dict(name=name,failed=bool(result.get("failed")))
    finally:
        control.LOCK.release()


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
