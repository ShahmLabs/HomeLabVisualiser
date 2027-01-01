"""Summary: Read-only deployment policy and maintenance evidence. Never acquire coordinator locks.
Description: Read coordinator timing, recovery images and current wait evidence.
Name: maintenance.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Application
Trigger: Collector import
Parameters: No CLI. Use the typed arguments of the requested operation.
Dependencies: Python and contextlib, datetime, pathlib, network, _winapi, hashlib, itertools, json, re, sqlite3, struct, subprocess, sys, tarfile, threading, time, control, discovery
Permissions: Collector user with access to deployment policy, task histories and maintenance records
Inputs: Deployment policy, task histories and maintenance records
Outputs: Review summaries and saved evidence
Logging: Collector diagnostics and caller error handling
ExitCodes: Library functions return values or raise exceptions
SideEffects: Records observations without acquiring coordinator locks
Recovery: Refresh evidence after scheduled maintenance finishes
Example: Import maintenance from the visualiser runtime
"""
from contextlib import closing
from datetime import datetime
import _winapi
import hashlib
import itertools
import json
from pathlib import Path
import re
import sqlite3
import struct
import subprocess
import sys
import tarfile
import threading
import time

import control
import discovery
from network import fresh
from network import read_config

try:
    from hlv_wal import checksum as native_checksum
except ModuleNotFoundError as exc:
    if exc.name != "hlv_wal":
        raise
    native_checksum = None

ROOT = discovery.WUD_REPORT.parent
V19 = ROOT / "V19-Automatic"
HEVC = Path("D:/Services/HEVC/State")
LEGACY_HEVC = Path("D:/Docker/Automation/Media-HEVC-Worker")
AWAC = discovery.AWAC_CONTROLLER / "state"
REVIEW = threading.Lock()
RUNNER = "8ab67148612fa8fd1d6c7261cac796f6bbc0ec227b6c027a188bc91405e99c23"
MOBILE_PACKAGES = {
    "2f31384853fff7d1747cd00cf16ef4aded9112fc1d9131f58b94d57b4a63786b": (
        "c7fe122714a38401e98fcb444bd94d2063f8ef87dde59130b72c5a35a6f77a06",
        "36923be01549423693c3133a62fd8f735d0740de826b84bd4f68d3689eb0ce1e",
        "15d98af828c69dbb6e8aed2acbb2b63b4bce94970293c0010c695aa15e56a64c",
    ),
    "2c4c50d664bc174bca191273257b54270a9ed5cf442742fdcf699fe70e9f17f2": (
        "53b8ad7f2894dcb94658bf630df755006a15ec05cb026b79a0b2d24d26916ba5",
        "36923be01549423693c3133a62fd8f735d0740de826b84bd4f68d3689eb0ce1e",
        "0400b66e611f6e8e1fa0421742d47534c7b5989418074b76f1456db370bb1449",
    ),
    "386f360a240777d268bc920aba46c6582ff154efdc65a9951c755b3d9f31c752": (
        "d49e54c614cb32daf2bbcd3d90ecfee485e616e501c24486b58fd4bc0ef2c401",
        "36923be01549423693c3133a62fd8f735d0740de826b84bd4f68d3689eb0ce1e",
        "9ac28a607147c18137e02622334981c76ce5d1f0c4580a6c3337e7a57cbd830a",
    ),
    "8637ac952f1d5e97d6a7388cbd491bef61ee1a387877a49779caf13c84f0a3d4": (
        "363e00361ea12654455dd026a1d2a7979e30888df769f168466bc443d4e3afee",
        "a385a771c6de79b2247ef922b268f7dd02cb1e6c98e380598f82776d0ef90777",
        "55cdce7b360cf8f37e31efc14a3f65aca05da3586f9727c2fa09f805b8bc0cae",
    ),
    "1401a5cc861dfba8288ecb00d356db64fc257cdc565bd9e6cc23df573e35a02d": (
        "0acb021cdc79b9f3a62f13a8b68ffa04dbc1ea88e6abe1b98ee8a6bb413c7986",
        "a385a771c6de79b2247ef922b268f7dd02cb1e6c98e380598f82776d0ef90777",
        "2e2f22f2694345c0d6d30f848afad4247a7d5bbb5f455158b10e092205d54c98",
    ),
    "fe25905d65102dee1a3fb7d393e9e27ee17b9b3a44a82ebad4d5d3dd3b5cb4f6": (
        "d995fd65cd7ec5a93cefda6ff1ba13e4283f7ac8328422fb342488746e150657",
        "ac7483e50ae5fa5cd0c0e3c11d955d26eb5ac4644998bf6200f6840a6b33e2bc",
        "296d418172cdbf2030d929fe16d5c976bbed7828cc338cbec7a3654b0d6f4947",
    ),
    "209c6b806ceac8e17669481dfbb55d707bed2e988768499ee941fa8c45ff93c9": (
        "e6af589ba3bf5247ab58c45134aae7e3686843ccd94af5a3337b6521ab0aabf8",
        "bded9fc514fe167645bd13acf60dd9b0bd714a23b5f060f4c507283da854ee0f",
        "4dd181efb3cc5e50a13a620dce410abb51690e5328bca5ccf6ffd35b91d45502",
    ),
    "9d8bddc7de26c38e3ac3564198c72f5308329dd05a9fbb9894b3ff5c21ebe9fd": (
        "6727f44c0e667cdaca1c6efd81217094f6a1a1412e3ffe831e24980cf7ebd60c",
        "bded9fc514fe167645bd13acf60dd9b0bd714a23b5f060f4c507283da854ee0f",
        "b76a2342e125e4263d9fec43843a58fc5bd167999301591b690b19ad3fba2405"),
    "d949d9261c10188d24bab99f2c78092cdb521f3be28d5b1d218219e79e7f3f8d": (
        "6727f44c0e667cdaca1c6efd81217094f6a1a1412e3ffe831e24980cf7ebd60c",
        "bded9fc514fe167645bd13acf60dd9b0bd714a23b5f060f4c507283da854ee0f",
        "291388efee7ad368dbef5cf2ebe96bc34c09a5cfe0ddab53e81738fd98514030"),
    "0d985b6e9ecc794bbd2e28c39094bf370c84168ac301bf98036c4ee184f10a71": (
        "7059cb930c34214e229098931647b0800950dcf28525a9581b673630914e98b0",
        "bded9fc514fe167645bd13acf60dd9b0bd714a23b5f060f4c507283da854ee0f",
        "1ee0ae3f121361504ba45f81f9b4ee4b06579b2ca5793ce2d2ca9034458a9b61"),
    "1cece9fa23da6124bdbad2cad1706061daf15feb0b4b401ed347a5a9238b7d76": (
        "b288edbe0e22e57715a417a295af1df1006f39e36036d4678ee6526a09e41c7e",
        "872747e55af9e4fd893281fceed65cea3d97feaa4f95562b8c88d2ac257e7799",
        "16285ef6d53d49077451883b3705ded0d12fb266efcae8856ad7a2d89437a94f"),
    "3b69dcb6c06b0b16cd26b39488c407ba8078150a032362db567c36cd37615e1a": (
        "f53770c002dc5c88e41374439f21a8a5de521b411af59deabfa2292b3b4c8d8c",
        "872747e55af9e4fd893281fceed65cea3d97feaa4f95562b8c88d2ac257e7799",
        "9e7326c855af28b3898e593866159e5d5133a44d7b440f10b5b4b17ee5c545a4"),
    "2c560a55e27d69b62d61f0ae2139a1f1714106328e9028778a88a01b1a370e9a": (
        "42257b9a40b1df4cc08e684f98f142234ffc84565113fa1b60830068219a8250",
        "872747e55af9e4fd893281fceed65cea3d97feaa4f95562b8c88d2ac257e7799",
        "ce5e81e5265918e9e5a4dd4dd32c21c1467a4f3b5d575fb6fbcb1825e648fcbc"),
    "3154abc86db4a9638d608ff8faf7affd7217574b10b74ae48a2c3f6cd3327774": (
        "0024016224b74020a7f3419ed4764ea8bde5c2711f3861ab76135f313f1b8236",
        "872747e55af9e4fd893281fceed65cea3d97feaa4f95562b8c88d2ac257e7799",
        "8a29dc5dc46af233c4213bb2052bcb70166e4ec9db6f5cd13910a1caae02efaf"),
    "7bb2f5d567fa233751580d8dde8d1511715cb158dbdd2f964035940da8728422": (
        "a55462c9d93c88da9dd5983d5e39c8889ab2740dc7488466f8f2fc7fa011f232",
        "872747e55af9e4fd893281fceed65cea3d97feaa4f95562b8c88d2ac257e7799",
        "add5fd94cd92db859d6c89e3b5de53723b8c0ef206612068f9fab69258f7b0c2"),
    "b3ef06e5ae2ffbac73b15e1caf92ca7589e1ce9ed49dee71530ff66700b44b27": (
        "b08b5a23dff48a8944d018bc189632f47d530c298b0cd01f0c080bb3ca011fc1",
        "bc94d4966d434e6af5ba3cca2115f134af6390b4dfa23cfb69254f9ab024dd72",
        "01e1a3cab04500d5b9b1b20f164fe963ce3047184c9218720e586e857657ca22"),
    "bbc000f7827f411bc4dff1a716fa6348ab255fedb372933b233990cd3eaef02c": (
        "0a319c50a1cdd4883a83642d0c9b2eae6b8afb25d81c3f43adb7311490019fef",
        "bc94d4966d434e6af5ba3cca2115f134af6390b4dfa23cfb69254f9ab024dd72",
        "92ac569d444867bc4d49b37f5b2ada406e206f118e1e7b2608d7b51769df3192"),
}
IMAGE = re.compile(r"sha256:[0-9a-f]{64}")
# V19 matches legacy task names and grouped scheduler paths separately.
TASK_LEAF = re.compile(r"AWAC|HEVC|WUD.*(?:Coordinator|Recovery|Backup|Retention)|Docker Shared Network Guard|VHDX|FinalMaintenance", re.I)
WAIT_PATHS = {("\\"+path).casefold() for path in discovery.WUD_WAITS}
WAIT_FOLDERS = ("\\homelab\\applications\\awac\\", "\\homelab\\media\\hevc\\")
MARKERS = {
    "HEVC drain request": HEVC/"MaintenanceDrain.request.json",
    "Legacy HEVC drain request": LEGACY_HEVC/"maintenance-drain.request.json",
    "HEVC coordinator stop": HEVC/"CoordinatorStop.request",
    "Legacy HEVC coordinator stop": LEGACY_HEVC/"coordinator-stop.request",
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


def lock_status(path):
    state = presence(path)
    if state!="Present":
        return state
    try:
        # Share read, write and delete. Only test the open, never read or change lock contents.
        handle = _winapi.CreateFile(str(path),_winapi.GENERIC_READ,7,0,_winapi.OPEN_EXISTING,0,0)
        _winapi.CloseHandle(handle)
        return "Readable"
    except OSError as exc:
        return {2:"Absent",3:"Absent",5:"Access denied",32:"Sharing conflict"}.get(getattr(exc,"winerror",None),"Unknown")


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


def webui_snapshot(image,wal):
    """Check the current WAL generation in memory. Accept only complete, committed 4 KiB frames."""
    if (not image.startswith(b"SQLite format 3\0\x10\x00\x02\x02") or len(image)%4096 or
            len(wal)<32+4120 or (len(wal)-32)%4120 or len(wal)>8*1024**2):
        raise ValueError
    magic,version,page = struct.unpack_from(">III",wal)
    if magic not in (0x377f0682,0x377f0683) or version!=3007000 or page!=4096:
        raise ValueError
    words = "<II" if magic==0x377f0682 else ">II"
    a = b = 0
    def checksum(block):
        nonlocal a,b
        if native_checksum is not None:
            a, b = native_checksum(bytes(block), words == "<II", a, b)
        else:
            for x,y in struct.iter_unpack(words,block):
                a = (a+x+b)&0xffffffff
                b = (b+y+a)&0xffffffff
        return struct.pack(">II",a,b)
    if checksum(wal[:24])!=wal[24:32]:
        raise ValueError
    pages = 0
    previous = None
    for offset in range(32,len(wal),4120):
        frame = wal[offset:offset+4120]
        if frame[8:16]!=wal[16:24]:
            # SQLite can leave frames from a previous checkpoint at the end of the log.
            if (int.from_bytes(wal[16:20],"big")-int.from_bytes(frame[8:12],"big"))%2**32!=1:
                raise ValueError
            if previous and previous!=frame[8:16]:
                raise ValueError
            previous = frame[8:16]
            continue
        number,pages = struct.unpack_from(">II",frame)
        if previous or not 1<=number<=3072 or pages>3072 or checksum(frame[:8]+frame[24:])!=frame[16:24]:
            raise ValueError
        end = number*4096
        if end>len(image):
            image.extend(bytes(end-len(image)))
        image[end-4096:end] = frame[24:]
        if pages:
            if len(image)<pages*4096:
                raise ValueError
            del image[pages*4096:]
    if not pages or image[28:32]!=pages.to_bytes(4,"big") or image[18:20]!=b"\x02\x02":
        raise ValueError
    # Only the isolated, merged copy uses rollback mode for sqlite3_deserialize.
    image[18:20] = b"\x01\x01"
    return image


def restore_database(image,required):
    with closing(sqlite3.connect(":memory:")) as source, closing(sqlite3.connect(":memory:")) as db:
        deadline = time.monotonic()+2
        for connection in (source,db):
            connection.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE,True)
            connection.execute("PRAGMA trusted_schema=OFF")
            connection.execute("PRAGMA temp_store=MEMORY")
            connection.set_progress_handler(lambda: time.monotonic()>=deadline,10000)
        source.execute("PRAGMA query_only=ON")
        source.deserialize(image)
        def progress(status,remaining,total):
            if time.monotonic()>=deadline or total*page_size>len(image):
                raise ValueError
        page_size = source.execute("PRAGMA page_size").fetchone()[0]
        source.backup(db,pages=128,progress=progress)
        db.execute("PRAGMA query_only=ON")
        tables = {name for _,name,kind,*_ in db.execute("PRAGMA main.table_list") if kind=="table" and name in required}
        if not required<=tables:
            return "Schema unverified"
        if db.execute("PRAGMA integrity_check(1)").fetchone()!=("ok",):
            return "Integrity check failed"
        if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
            return "Foreign key violation"
        return "In-memory restore passed"


def webui_database(data):
    """Read only the two expected root files from the checksum-verified, uncompressed WUD archive."""
    try:
        offset,files = 0,{}
        for _ in range(512):
            if data[offset:offset+1024]==bytes(1024) and not any(data[offset:]):
                break
            entry = tarfile.TarInfo.frombuf(bytes(data[offset:offset+512]),"utf-8","strict")
            offset += 512
            if entry.type not in (tarfile.REGTYPE,tarfile.DIRTYPE) or not 0<=entry.size<=len(data)-offset:
                raise ValueError
            name = entry.name.removeprefix("./")
            if name!="." and ("\\" in name or {"",".",".."} & set(name.split("/")) or name=="webui.db-journal"):
                raise ValueError
            if name in ("webui.db","webui.db-wal"):
                if name in files or not entry.isfile() or entry.size>12*1024**2:
                    raise ValueError
                files[name] = data[offset:offset+entry.size]
            offset += (entry.size+511)//512*512
        else:
            raise ValueError
        image = webui_snapshot(files["webui.db"],files["webui.db-wal"])
        return restore_database(image,{"user","chat","auth"})
    except (*READ_ERRORS,tarfile.TarError,sqlite3.Error,OverflowError,struct.error):
        return "Unverified"


def archive(folder, budget, item=None):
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
        data = bytearray() if item and item["name"]=="open-webui" and size<=32*1024**2 else None
        with path.open("rb") as stream:
            while consumed < size:
                block = stream.read(min(size-consumed,1024**2))
                if not block:
                    return "Changed during check",consumed
                consumed += len(block)
                digest.update(block)
                if data is not None:
                    data.extend(block)
        after = path.stat()
        if ((before.st_ino,size,before.st_mtime_ns) != (after.st_ino,after.st_size,after.st_mtime_ns)
                or expected != read_config(folder/"data.sha256")[0].strip().lower()):
            return "Changed during check",size
        if digest.hexdigest()!=expected:
            return "Checksum mismatch",size
        if item and item["name"]=="open-webui":
            item["database"] = webui_database(data) if data is not None else "Outside read budget"
        return "Checksum matched",size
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
            if path.parent in (HEVC, LEGACY_HEVC):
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
    broker_names = set()
    try:
        data = control.maintenance_schedules()
        if 0 <= time.time() - data["observed"] < 90:
            broker = data["observed"]
            broker_names = {row["name"] for row in data["rows"]}
            tasks.update({row["name"]:row for row in data["rows"]})
    except (ValueError,KeyError,TypeError):
        pass
    busy = []
    for name,task in tasks.items():
        if task["state"] not in ("Running","Queued"):
            continue
        path = name.casefold()
        if not (path in WAIT_PATHS or path.startswith(WAIT_FOLDERS) or TASK_LEAF.search(name.rsplit("\\",1)[-1])):
            continue
        if task["state"] == "Running" and name in (discovery.CONTROLLER_TASK,discovery.WUD_TASK):
            continue
        protected = name in broker_names
        busy.append(dict(name=name,state=task["state"],source="Broker" if protected else "Windows",
                         observed=broker if protected else source["observed"]))
    wud = snapshot["sources"].get("WUD",{})
    reports = wud.get("automatic",[]) if fresh(snapshot,wud) and not wud.get("automaticUnavailable") else []
    waits = []
    for path in discovery.WUD_WAITS:
        if not reports or path not in reports[0]["waitingFor"]:
            continue
        # The WUD mobile host shares AWAC's leaf but is outside the coordinator's wait filter.
        leaf = path.rsplit("\\",1)[-1].casefold()
        paths = [name for name in tasks if name.rsplit("\\",1)[-1].casefold()==leaf
                 and name.casefold()!=r"\homelab\docker\wud\startmobilehost"]
        wait = dict(name=path,reportedAt=reports[0]["finished"],attempts=len(reports),
                    named=sum(path in r["waitingFor"] for r in reports),
                    state="Ambiguous" if paths else "Unavailable")
        if len(paths)==1 and paths[0].lstrip("\\").casefold()==path.casefold():
            name = paths[0]
            elevated = name in broker_names
            wait.update(state=tasks[name]["state"],source="Broker" if elevated else "Windows",
                        observed=broker if elevated else source["observed"])
            if name==discovery.MOBILE_TASK and not elevated:
                task = tasks[name]
                wait["skipNew"] = task.get("overlap")=="IgnoreNew"
                wait["unlimited"] = task.get("timeout")=="PT0S"
                try:
                    sample = json.loads(discovery.run(discovery.PS,"-NoProfile","-File",
                                                       discovery.ROOT/"TaskEvents.ps1","-Mobile",timeout=5))
                    if 1<=sample["skipped"]<=256 and 0<sample["first"]<=sample["latest"]<=time.time():
                        wait["instance"] = {k:sample[k] for k in ("skipped","first","latest")}
                except (*READ_ERRORS,subprocess.SubprocessError):
                    pass
        waits.append(wait)
    return dict(windows=source.get("observed") if current else None,broker=broker,busy=busy[:50],busyCount=len(busy),reportedWaits=waits,
                runner=tasks.get(discovery.WUD_TASK,{}).get("state","Unknown"))


SYNC_READS = discovery.AWAC_CLIENT + """
import time
checks = {}
for name,pipe,action in (('status','AWAC-Production','status'),('telemetry','AWAC-Telemetry','telemetry')):
    start = time.monotonic()
    try:
        reply = client(pipe,{'action':action},timeout=3)
        data = reply.get('result')
        if reply.get('ok') is not True:
            result = 'Rejected'
        elif not isinstance(data,dict):
            result = 'Invalid reply'
        elif name=='status':
            result = ('Training' if data.get('mode')=='training' or data.get('target')=='training' else
                      'Ready' if data.get('ready') is True and data.get('fault') is False and
                      'target' in data and data['target'] is None and data.get('mode') in ('normal','maintenance')
                      else 'Review controller')
        elif data.get('WhisperSubs')=='Closed | 0 ticket(s)':
            result = 'WhisperSubs closed'
        elif str(data.get('WhisperSubs','')).startswith('Open | '):
            result = 'WhisperSubs open'
        else:
            result = 'Workload unknown'
    except TimeoutError:
        result = 'Timed out'
    except Exception:
        result = 'Unavailable'
    checks[name] = dict(result=result,durationMs=round((time.monotonic()-start)*1000),observed=time.time())
    if name=='status' and result=='Ready':
        checks[name]['normal'] = data.get('mode')=='normal'
print(json.dumps(checks))
"""


SYNC_SCOPE = """
SELECT active, (id=5 AND (SELECT count(*) FROM monitor WHERE id IN (110,111)
    AND type='http' AND active=0)=2) AS paused, (
    id != 4 AND strategy='manual'
    AND NOT EXISTS (SELECT 1 FROM maintenance_status_page WHERE maintenance_id=a.id)
    AND (SELECT count(*) FROM monitor_maintenance WHERE maintenance_id=a.id)=2
    AND (SELECT count(DISTINCT m.id) FROM monitor_maintenance mm JOIN monitor m ON m.id=mm.monitor_id
         WHERE mm.maintenance_id=a.id AND ((m.id=110 AND m.name='WhisperSubs | GPU Worker Health')
           OR (m.id=111 AND m.name='WhisperSubs | Chunk Proxy Health')))=2
) AS scoped
FROM maintenance a WHERE title='AWAC - WhisperSubs exclusive GPU maintenance' LIMIT 2
"""


def verified_gpu_hold():
    try:
        record = json.loads(read_config(AWAC / "gaming-whispersubs-pause.json")[0])
        if record.get("monitors") != [110, 111]:
            return False
        worker = discovery.run(discovery.DOCKER,"--context","desktop-linux","inspect","-f",
                               "{{.Id}} {{.State.Status}} {{.State.ExitCode}} {{.State.OOMKilled}}",
                               "local-whispersubs-gpu-worker",timeout=5)
        return worker.split() == [record.get("worker"),"exited","0","false"]
    except (*READ_ERRORS,subprocess.SubprocessError):
        return False


def sync_scope(checks):
    pair = tuple(checks.get(k,{}).get("result") for k in ("status","telemetry"))
    expected = {("Ready","WhisperSubs open"):False,("Training","WhisperSubs closed"):True}.get(pair)
    result = dict(expected=expected,state="Unavailable")
    query = """
const db = new (require('node:sqlite').DatabaseSync)('/app/data/kuma.db',{readOnly:true});
db.exec('PRAGMA query_only=ON; PRAGMA busy_timeout=2000; PRAGMA trusted_schema=OFF');
console.log(JSON.stringify(db.prepare(process.argv[1]).all()));
db.close();
"""
    try:
        rows = json.loads(discovery.run(discovery.DOCKER,"--context","desktop-linux","exec","local-uptime-kuma",
                                       "node","-e",query,SYNC_SCOPE,timeout=5))
    except (OSError,ValueError,subprocess.SubprocessError):
        return result
    if not isinstance(rows,list):
        return result
    result["observed"] = time.time()
    if not rows:
        result["state"] = "Missing"
    elif len(rows)!=1 or rows[0].get("scoped")!=1 or rows[0].get("active") not in (0,1):
        result["state"] = "Check scope"
    else:
        active = bool(rows[0]["active"])
        if (pair==("Ready","WhisperSubs closed") and checks["status"].get("normal") is True
                and rows[0].get("paused")==1 and verified_gpu_hold()):
            result.update(expected=False,active=active,state="Differs" if active else "GPU hold verified")
            return result
        result.update(active=active,state="Unknown target" if expected is None else "Matches" if active==expected else "Differs")
    return result


def sync_history(wud):
    logs = [discovery.sync_records(previous=previous,history=True) for previous in (True,False)]
    now = time.time()
    # Rotation can put the same record in both reads. Count distinct timestamp/category pairs.
    entries = sorted({(r["at"]/1000,r["category"]) for log in logs if log for r in log if 0<r["at"]<=now*1000})
    result = dict(filesRead=sum(log is not None for log in logs),entries=len(entries))
    if not entries:
        return result
    passes = [at for at,category in entries if category==discovery.SYNC_PASS]
    timeouts = [at for at,category in entries if category=="Pipe read timeout"]
    result.update(first=entries[0][0],latest=entries[-1][0],lastResult=entries[-1][1],
                  passes=len(passes),timeouts=len(timeouts))
    if passes:
        result["lastPass"] = passes[-1]
    if not (wud.get("automaticUnavailable") or wud.get("error") or wud.get("pending")):
        waits = [r for r in wud.get("automatic",[]) if discovery.SYNC_TASK[1:] in r["waitingFor"]]
        if waits:
            holds = [{category for at,category in entries if r["started"]<=at<=r["finished"]
                      and category!=discovery.SYNC_PASS} for r in waits]
            result.update(reportedWaits=len(waits),waitsWithHold=sum(bool(h) for h in holds),
                          waitCategories={key:sum(key in h for h in holds) for key in sorted(set.union(*holds))})
    return result


def sync_operator_check(runs):
    latest = max((r for r in runs if "start" in r),key=lambda r:r["start"],default={})
    flag = "syncSystem" if latest.get("syncSystem") else "syncUser"
    if not latest.get(flag):
        return dict(state="Account unknown")
    result = dict(state="Policy unverified",account="SYSTEM" if flag=="syncSystem" else "Collector user",
                  started=latest["start"]/1000,
                  timedOutRuns=sum(r.get(flag,False) and
                      any(h["category"]=="Pipe read timeout" for h in r.get("holds",[])) for r in runs))
    root = discovery.SYNC_LOG.parents[2]
    try:
        operators = json.loads(read_config(root/"state/config.pending.json")[0])["operators"]
        if not isinstance(operators,list) or not operators or not all(isinstance(s,str) and
                re.fullmatch(r"S-1-5-(?:21-(?:\d+-){3}\d+|18)",s) for s in operators):
            return result
        sid = "S-1-5-18" if flag=="syncSystem" else discovery.collector_identity()[1]
        result["listedOnDisk"] = sid in operators
        # Only interpret operator membership for reviewed versions of both ends of the sync.
        changed = []
        launcher = read_config(root/"Start-AWACController.ps1")[1]
        compact = launcher=="4d5fcd1835ae305e1ca0c1f48977fa4a75c0b49373db76bb461f136efb87bb81"
        policy = launcher in ("5a6fad78fd610831f7ccf940ab43b2effb5aaac9c647d92d86f773d7c5c3fff0",
                              "f0990fc7b8e53dcfb0dbc92e551fb59d845a2b4964a2d0ce4aa47c5aff3afc45")
        native = launcher=="cfe98800deb41767d1b5c34d75e55202c39f908321acd69fedc2c8a39ceab799"
        paced = launcher=="d33c267cbfa3a59ad35d1d076f6adea06f99d432fe5938bdcb099830f1ad1b6e"
        hlv = paced or launcher in ("fc9a92221b80f16bec4548ed24047c2843ea7affb247ea141fbdda3580c12b7f",
                           "54d42898ec56c300c96597c584fc2bd61919cef863974c5487da51d36d30abc7",
                           "ba0fa57bec59ee725d6d7f44638470e3e2ff29c74821a8e28588630c1f85c22b")
        pressure = hlv or launcher in ("28ea4040902b17314d1be5efe06f1b7facbc202114b004ffa72fa4f28ad01117",
                                "00410cc73b8fe41cc6c4bf6fe69441e21d43dbca4ef76f5a11246c06f05ca482")
        memory = pressure or native or policy or launcher in ("fab1e7a1459f1864b2577e4f81532eb83bced30e840c2eacd638f6221e1b3b18",
                              "000bf42a4af0f8f686966ee810950092dbc2ab430f3eb471cf21df7786f8c69d",
                              "3d8418e4952aad484757f5433faf4a734ffb8c0387930ab9d809f507cd785592",
                              "c6ee3652ba8ec7b5d9477a1e80bc16a7582cc8a24ec514040e083ddcb654e61b")
        if memory or compact or launcher=="06c7c559da7d2cb6831ed489b672f1ad4b71a9646522b291e6880cf760f0f358":
            if (read_config(root/"monitoring_production.py")[1]!="094b54d6b28fbda99ac41ca37968d2202a19b88c3c248d5a9a6c939f0cadb80f" or
                    read_config(root/"state/monitoring_ollama.py")[1]!="a104a016f78cb84964f632cf9e3731387dd728a6d4b46d74a28bda6f0adece34"):
                changed.append("Monitoring overlay")
        elif launcher!="f09c2f1b8c142fd5720099cccd96d3f1fff266cb4dcb5002ede943f1f95bcf72":
            changed.append("Controller launcher")
        for path,expected in (
            (root/("state/production_host_hlv.py" if hlv else "state/production_host_memory.py" if memory else "state/production_host_acceptance.py"),
             "07711664e7414af3bb7f60cfaf75011e87d73944669cc5e9b1abcebed9dc28b7" if paced else
             "f3155ea119e46f1174c9e6dcf13cbca38ab64cfff5b95c051a3f5e4c49223d16" if hlv else
             "7fac6da60ba35e4930183ae2f8535be59c30ad48e9f51114f3680522c7b2f6c7" if pressure else
             "64f208df9724be369cc8cfe22a0ed884fb818b1638dc5ffc51e8b48d3940d36f" if native else
             "851ff1357f7528c54beeab86b0fca39d381205d807dcee71e0e27807a22486b5" if policy else
             "215ce86bc52e10d1003085a71117e2c977752db7465a519cd72f08eb38671d79" if memory else
             "480a05b30577e0a997c64444e9e5376d890e11bf631586b3364a1adbabedf4bd" if compact else
             "e4a50ea935f92a3b9bc6b60639435b372e052830172eb266d4fc01ab14160c39"),
            (root/"production_host.py","b9475ec184d288573adcf0fe5e8a4c866aef21492d312954be7367c79b730036"),
            (root/"win_pipe.py","1a25c832a67cde85a3bdb695281fb437beffa108569c9fec7978f18de94630e7")):
            if read_config(path)[1]!=expected:
                changed.append(path.name)
        sync = read_config(discovery.SYNC_LOG.parent/"KumaSync.py")[1]
        if sync!="e0f3d3e866316a54772d613713100ade2bc729bf8acc19313a268751116d681a" and not (
                pressure and sync=="ce9311d89460baed15bdb856e653eb8934d28789d6fd39c5c4c9bcd676197ffa"):
            changed.append("KumaSync.py")
        if changed:
            result["unreviewed"] = changed
            return result
        result["state"] = "Listed on disk" if result["listedOnDisk"] else "Operator mismatch"
    except (*READ_ERRORS,subprocess.SubprocessError):
        pass
    return result


def sync_check(snapshot):
    if not REVIEW.acquire(blocking=False):
        raise ValueError("A maintenance check is already in progress.")
    try:
        try:
            checks = json.loads(discovery.run(discovery.PROBE,"-I","-c",SYNC_READS,timeout=10))
        except (OSError,ValueError,subprocess.SubprocessError):
            checks = {key:dict(result="Unavailable") for key in ("status","telemetry")}
        scope = sync_scope(checks)
    finally:
        REVIEW.release()
    sources = snapshot["sources"]
    events = sources.get("Events",{})
    uid = "execution:"+discovery.SYNC_TASK.casefold()
    node = events.get("nodes",{}).get(uid,{})
    runs = events.get("runs",{}).get(node.get("name"),[])
    timed = [r for r in runs if "durationMs" in r]
    task = dict(current=bool(node) and fresh(snapshot,events),observed=events.get("observed"),lastEvent=node.get("lastEvent"),
                outcome=node.get("state","Unknown"),binding=node.get("binding","Unavailable"),retained=len(runs),timed=len(timed),
                gap=events.get("gap"),logAvailable="syncLog" in events)
    if task["logAvailable"]:
        by_reason = {}
        for run in timed:
            for reason in {h["category"] for h in run.get("holds",[])}:
                by_reason[reason] = by_reason.get(reason,0)+1
        task["holdRuns"] = sum(bool(r.get("holds")) for r in timed)
        task["holdCategories"] = by_reason
        task["timeouts"] = by_reason.get("Pipe read timeout",0)
        if "passes" in events["syncLog"]:
            passed = [r for r in timed if r.get("syncPasses")]
            task["passRuns"] = len(passed)
            if passed:
                task["lastPass"] = max(e["at"] for r in passed for e in r["syncPasses"])/1000
    if task["current"]:
        task["operatorCheck"] = sync_operator_check(runs)
    kuma = sources.get("Kuma",{})
    monitors = [dict(name=n["name"].split(" | ",1)[1][:120] if "://" not in n["name"] else "Monitor",
                     state=n["state"],heartbeat=n.get("heartbeat"))
                for n in kuma.get("nodes",{}).values() if n["kind"]=="monitor" and n["name"].startswith("WhisperSubs | ")]
    history = sync_history(sources.get("WUD",{}))
    if task["lastEvent"] and history.get("latest"):
        history["newerThanTask"] = history["latest"]>task["lastEvent"]
    return dict(checked=time.time(),reads=checks,task=task,maintenance=scope,history=history,
                kuma=dict(current=fresh(snapshot,kuma),observed=kuma.get("observed"),total=len(monitors),
                          up=sum(m["state"]=="up" for m in monitors),rows=sorted(monitors,key=lambda m:m["state"]=="up")[:20]))


def runner_matches():
    try:
        runner = read_config(V19/"Invoke-WUDV19Automatic.ps1")[1]
        if runner==RUNNER:
            return "Standard"
        if runner in MOBILE_PACKAGES and MOBILE_PACKAGES[runner]==(
                read_config(V19/"Assert-WUDV16Readiness.ps1")[1],
                read_config(V19/"Assert-AwacIdle.py")[1],read_config(V19/"PackageHashes.json")[1]):
            return "Mobile identity check"
    except READ_ERRORS:
        pass
    return None


def sync_timing(events):
    # Compare observed execution with the half-minute offset in the reviewed WUD schedule.
    end = events["observed"]*1000
    runs = [r for r in events.get("runs",{}).get(discovery.SYNC_TASK,[]) if r.get("durationMs",0)>0
            and end-3600000<=r["start"]<r["end"]<=end]
    if runs:
        offsets = [r["end"]-r["start"]//60000*60000 for r in runs]
        return dict(completed=len(runs),beforeHalf=sum(n<=30000 for n in offsets),
                    latestFinishMs=max(offsets),observed=events["observed"])


def mobile_access():
    try:
        data = json.loads(discovery.run(discovery.PS,"-NoProfile","-File",discovery.ROOT/"TaskEvents.ps1",
                                        "-MobileAccess",timeout=6))
        if (data["host"] in ("Matches","Mismatch","Unavailable","Multiple") and
                data["controller"] in ("Running","Not running","Unavailable")):
            return dict(host=data["host"],controller=data["controller"])
    except (*READ_ERRORS,subprocess.SubprocessError):
        pass
    return dict(host="Unavailable",controller="Unavailable")


def wait_check(snapshot):
    if not REVIEW.acquire(blocking=False):
        raise ValueError("A maintenance check is already in progress.")
    try:
        wud = snapshot["sources"].get("WUD",{})
        reports = wud.get("automatic",[])
        if not reports or wud.get("automaticUnavailable") or not fresh(snapshot,wud):
            raise ValueError("No current WUD report. Refresh and check again.")
        tasks = task_evidence(snapshot)
        mode = runner_matches()
        matched = bool(mode)
        waits = tasks["reportedWaits"]
        events = snapshot["sources"].get("Events",{})
        for wait in waits:
            if wait["name"]==discovery.SYNC_TASK[1:]:
                records = discovery.sync_records()
                if records and records[-1]["at"]<=time.time()*1000:
                    wait["syncLog"] = dict(at=records[-1]["at"]/1000,result=records[-1]["category"])
            if wait["name"]==discovery.HEVC_TASK[1:] and fresh(snapshot,events):
                runs = events.get("runs",{}).get(discovery.HEVC_TASK,[])
                if runs and (log:=runs[0].get("hevc")):
                    wait["hevcLog"] = dict(log,at=log["at"]/1000)
            if not matched or "observed" not in wait or wait["state"] not in ("Running","Queued","Ready","Disabled"):
                wait["rule"] = "Unknown"
            elif wait["state"]=="Running" and wait["name"] in (discovery.CONTROLLER_TASK[1:],discovery.WUD_TASK[1:]):
                wait["rule"] = "Allowed while running"
            elif mode=="Mobile identity check" and wait.get("skipNew") and wait.get("unlimited") and wait["state"]=="Running":
                wait["rule"] = mode
            else:
                wait["rule"] = "Would wait" if wait["state"] in ("Running","Queued") else "Idle at check"
        identified = {w["name"].casefold() for w in waits if "observed" in w}
        others = []
        for task in tasks["busy"]:
            leaf = task["name"].rsplit("\\",1)[-1]
            if task["name"].lstrip("\\").casefold() not in identified:
                rule = "Would wait" if matched else "Unknown"
                if mode=="Mobile identity check" and task["name"]==discovery.MOBILE_TASK and task["state"]=="Running":
                    rule = mode
                others.append(dict(task,name=leaf[:120],rule=rule))
        extra = {}
        if mode=="Mobile identity check" and any(t["rule"]==mode for t in waits+others):
            extra["mobileAccess"] = mobile_access()
        if fresh(snapshot,events) and (timing:=sync_timing(events)):
            extra["syncTiming"] = timing
        return dict(checked=time.time(),reportedAt=reports[0]["finished"],runnerMatches=matched,**extra,
                    mobileGuard=mode=="Mobile identity check",locks={k:lock_status(p) for k,p in LOCKS.items()},
                    holds=[dict(name=k,**v) for k,v in markers().items() if v["state"]!="Absent"],
                    reportedWaits=waits,otherBusy=others,omitted=tasks["busyCount"]-len(tasks["busy"]),
                    windows=tasks["windows"],broker=tasks["broker"])
    finally:
        REVIEW.release()


def review(snapshot, docker):
    if not REVIEW.acquire(blocking=False):
        raise ValueError("A maintenance review is already in progress.")
    try:
        report = dict(checked=time.time(),markers=markers(),locks={k:lock_status(p) for k,p in LOCKS.items()},
                      tasks=task_evidence(snapshot))
        mode = runner_matches()
        report["runnerMatches"] = bool(mode)
        report["mobileGuard"] = mode=="Mobile identity check"
        try:
            status = json.loads(discovery.run(discovery.PROBE,"-I","-c",discovery.AWAC,"review"))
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
            item["archive"],size = archive(folder,budget,item)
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
