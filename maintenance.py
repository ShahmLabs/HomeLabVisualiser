"""Read-only deployment policy and maintenance evidence. Never acquire coordinator locks."""
from datetime import datetime
import hashlib
import itertools
import json
from pathlib import Path
import re
import subprocess
import sys
import threading
import time

import control
import discovery
from local_ai import fresh
from network import read_config

ROOT = discovery.WUD_REPORT.parent
V19 = ROOT / "V19-Automatic"
HEVC = Path("D:/Docker/Automation/Media-HEVC-Worker")
AWAC = Path("C:/Program Files/AWAC/state")
REVIEW = threading.Lock()
RUNNER = "8ab67148612fa8fd1d6c7261cac796f6bbc0ec227b6c027a188bc91405e99c23"
IMAGE = re.compile(r"sha256:[0-9a-f]{64}")
TASKS = re.compile(r"AWAC|HEVC|WUD.*(?:Coordinator|Recovery|Backup|Retention)|Docker Shared Network Guard|VHDX|FinalMaintenance", re.I)
MARKERS = {
    "HEVC drain request": HEVC/"maintenance-drain.request.json",
    "HEVC coordinator stop": HEVC/"coordinator-stop.request",
    "AWAC backend rollback": AWAC/"backend-rollback-requested.json",
    "WUD deployment blocker": ROOT/"deployment-blocked.json",
    "WUD production approval": ROOT/"production-deployment-approved.json",
    "WUD manual bridge": ROOT/"manual-bridge"/"enabled.json",
}
LOCKS = {
    "Automatic runner": ROOT/"v19-automatic-runner.lock",
    "Registry recovery": Path("D:/Docker/Compose/wud/State/Registry-Recovery/recovery.lock"),
    "Manual bridge": ROOT/"manual-bridge"/"worker.lock",
    "Coordinator": ROOT/"coordinator.lock",
    "Managed update": ROOT/"managed-update.lock",
}
READ_ERRORS = (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError)


def policy():
    try:
        body, digest = read_config(ROOT/"update-policy.json")
        entries = json.loads(body)
        if not isinstance(entries,list) or not 0 < len(entries) <= 512:
            raise ValueError
        targets = {}
        for row in entries:
            name, project, service = row["Container"],row["Project"],row["Service"]
            if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", name) or name in targets or
                    not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,99}",project) or
                    not re.fullmatch(r"[A-Za-z0-9_.-]{0,100}",service or "") or
                    row["Mode"] not in discovery.WUD_MODES or type(row["WudExcluded"]) is not bool):
                raise ValueError
            targets[name] = dict(project=project,service=service or "",mode=row["Mode"],excluded=row["WudExcluded"])
    except READ_ERRORS:
        return dict(targets={},baseline="Unavailable",digest=None)
    try:
        baseline = json.loads(read_config(V19/"V19Baseline.json")[0])
        match = baseline["PolicySHA256"].lower() == digest
        status = "Matches V19 baseline" if match else "Differs from V19 baseline"
    except READ_ERRORS:
        status = "Baseline unavailable"
    return dict(targets=targets,baseline=status,digest=digest)


def binding(data, row):
    entry = data["targets"].get(row[1].removeprefix("/"))
    if not entry:
        return "No matching policy" if data["digest"] else "Policy unavailable"
    if entry["mode"] == "NativeAIO" and not entry["service"] and entry["excluded"]:
        return "NativeAIO · excluded by name"
    if (entry["project"],entry["service"]) != tuple(row[6:8]):
        return "Project or service mismatch"
    return entry["mode"] + (" · excluded" if entry["excluded"] else "")


def presence(path):
    try:
        if path.parent.resolve(strict=True) != path.parent:
            return "Unknown"
        try:
            path.lstat()
        except FileNotFoundError:
            return "Absent"
        return "Present" if path.resolve(strict=True) == path and path.is_file() else "Unknown"
    except READ_ERRORS:
        return "Unknown"


def attempts(root):
    folder = root/"attempt-journal"
    if folder.resolve(strict=True) != folder:
        raise ValueError
    files = list(itertools.islice(folder.iterdir(),129))
    if len(files) > 128:
        raise ValueError
    latest = {}
    unresolved = 0
    for file in files:
        if not re.fullmatch(r"[a-fA-F0-9]{64}-[a-fA-F0-9]{32}\.json",file.name):
            raise ValueError
        record = json.loads(read_config(file)[0])
        name = record["Container"]
        started = datetime.fromisoformat(record["StartedUtc"])
        receipt = Path(record["Receipt"])
        if (record["Schema"] != 1 or not started.tzinfo or started.timestamp() > time.time()+60 or
                not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}",name) or
                not IMAGE.fullmatch(record["CandidateId"]) or receipt.parent.parent != root/"managed-receipts" or
                receipt.name != "receipt.json" or not re.fullmatch(re.escape(name)+r"-\d{8}-\d{6}-\d{3}",receipt.parent.name)):
            raise ValueError
        item = dict(started=started.timestamp(),state="Unresolved")
        try:
            result = json.loads(read_config(receipt)[0])
            if (result["Container"] == name and result["Candidate"] == record["CandidateId"] and
                    result["Status"] in ("Healthy","RollbackHealthy") and IMAGE.fullmatch(result["Previous"]) and
                    result["RecoveryTag"] == "local/update-recovery:"+receipt.parent.name):
                item.update(state=result["Status"],candidate=result["Candidate"],previous=result["Previous"],
                            folder=receipt.parent)
        except READ_ERRORS:
            pass
        unresolved += item["state"] == "Unresolved"
        if name in latest and latest[name]["started"] == item["started"]:
            raise ValueError
        if name not in latest or latest[name]["started"] < item["started"]:
            latest[name] = item
    return latest,len(files),unresolved


def recovery_images():
    output = discovery.run(discovery.DOCKER,"--context","desktop-linux","image","ls","--no-trunc",
                           "--filter","reference=local/update-recovery:*","--format","{{.Tag}} {{.ID}}")
    return dict(line.split() for line in output.splitlines() if line)


def archive(folder, budget):
    path = folder/"data.tar"
    consumed = 0
    try:
        expected = read_config(folder/"data.sha256")[0].strip().lower()
        if not re.fullmatch(r"[0-9a-f]{64}",expected) or presence(path) != "Present":
            return "Unavailable",0
        before = path.stat()
        size = before.st_size
        if not 0 < size <= min(budget,256*1024**2):
            return "Outside read budget",0
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            while consumed < size:
                block = stream.read(min(size-consumed,1024**2))
                if not block:
                    return "Changed during check",consumed
                consumed += len(block)
                digest.update(block)
        after = path.stat()
        if ((before.st_ino,size,before.st_mtime_ns) != (after.st_ino,after.st_size,after.st_mtime_ns)
                or expected != read_config(folder/"data.sha256")[0].strip().lower()):
            return "Changed during check",size
        return ("Checksum matched" if digest.hexdigest() == expected else "Checksum mismatch"),size
    except READ_ERRORS:
        return "Unavailable",consumed


def markers():
    rows = {}
    for label,path in MARKERS.items():
        state = presence(path)
        item = rows[label] = dict(state=state)
        if state != "Present":
            continue
        try:
            item["modified"] = path.stat().st_mtime
            if path.parent == HEVC:
                text = read_config(path)[0]
                known = (json.loads(text).get("owner") == "OpenCode acceptance" if path.suffix == ".json"
                         else text.startswith("OpenCode acceptance"))
                if known:
                    item["label"] = "OpenCode acceptance"
        except READ_ERRORS:
            pass
    return rows


def task_evidence(snapshot):
    source = snapshot["sources"].get("Windows",{})
    current = fresh(snapshot,source)
    tasks = {n["name"]:n for n in source.get("nodes",{}).values() if n["kind"] == "task"} if current else {}
    broker = None
    try:
        data = control.maintenance_schedules()
        if 0 <= time.time() - data["observed"] < 90:
            broker = data["observed"]
            tasks.update({row["name"]:row for row in data["rows"]})
    except (ValueError,KeyError,TypeError):
        pass
    busy = []
    for name,task in tasks.items():
        leaf = name.split("\\")[-1]
        if task["state"] not in ("Running","Queued") or not TASKS.search(leaf):
            continue
        if task["state"] == "Running" and name in (r"\Custom - AWAC - Controller",discovery.WUD_TASK):
            continue
        busy.append(dict(name=name,state=task["state"]))
    return dict(windows=source.get("observed") if current else None,broker=broker,busy=busy[:50],
                runner=tasks.get(discovery.WUD_TASK,{}).get("state","Unknown"))


def review(snapshot, docker):
    if not REVIEW.acquire(blocking=False):
        raise ValueError("A maintenance review is already in progress.")
    try:
        report = dict(checked=time.time(),markers=markers(),locks={k:presence(p) for k,p in LOCKS.items()},
                      tasks=task_evidence(snapshot))
        try:
            runner = read_config(V19/"Invoke-WUDV19Automatic.ps1")[1]
            report["runnerMatches"] = runner == RUNNER
        except READ_ERRORS:
            report["runnerMatches"] = False
        try:
            status = json.loads(discovery.run(sys.executable,"-I","-c",discovery.AWAC,"review"))
            report["gates"] = status["gates"]
        except (OSError,ValueError,KeyError,subprocess.SubprocessError):
            report["gates"] = {}
        data = policy()
        report.update(baseline=data["baseline"],policyCount=len(data["targets"]))
        try:
            latest,count,unresolved = attempts(ROOT)
            report.update(attempts=count,unresolved=unresolved)
        except READ_ERRORS:
            latest = {}
        try:
            images = recovery_images() if latest else {}
        except (ValueError,OSError,subprocess.SubprocessError):
            images = None
        try:
            containers = {row[1].removeprefix("/"):row for row in docker()}
        except (ValueError,OSError,subprocess.SubprocessError):
            containers = {}
        rows = []
        budget = 512*1024**2
        for name in sorted(set(containers) | set(latest)):
            row = containers.get(name)
            item = dict(name=name,policy=binding(data,row) if row else "Container unavailable")
            rows.append(item)
            if row:
                item.update(uid="container:"+row[0],state=row[4],health=row[5])
            attempt = latest.get(name)
            if not attempt:
                continue
            item.update(receipt=attempt["state"],started=attempt["started"])
            if not attempt.get("folder"):
                continue
            folder = attempt["folder"]
            expected = attempt["candidate"] if attempt["state"] == "Healthy" else attempt["previous"]
            image = images.get(folder.name) if images is not None else None
            item["runtime"] = "Unknown" if not row else "Matches receipt" if row[2] == expected else "Different image"
            item["recovery"] = ("Unknown" if images is None else "Tag missing" if not image else
                                "Previous image matched" if image == attempt["previous"] else "Different image")
            item["archive"],size = archive(folder,budget)
            budget -= size
            item["bytes"] = size
        report.update(rows=rows,finished=time.time())
        return report
    finally:
        REVIEW.release()


def run(db,snapshot,docker):
    report = review(snapshot,docker)
    with db:
        db.execute("INSERT OR REPLACE INTO maintenance_review VALUES(1,?)",(json.dumps(report),))
    return report


def saved(db):
    row = db.execute("SELECT body FROM maintenance_review WHERE id=1").fetchone()
    return json.loads(row[0]) if row else {}
