"""Summary: On-demand local checks with versioned, expiring evidence.
Description: Assess service health and produce recovery guidance from current evidence.
Name: verification.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Application
Trigger: Collector import
Parameters: No CLI. Use the typed arguments of the requested operation.
Dependencies: Python and contextlib, datetime, pathlib, discovery, base64, ctypes, hashlib, http, json, os, re, secrets, shutil, sqlite3, subprocess, sys, threading, time, xml, winreg, zipfile, zlib, control, compose, deployment, media, maintenance, network, probe, seerr, settings
Permissions: Collector user with access to installed releases, backup records and service status
Inputs: Installed releases, backup records and service status
Outputs: Verification evidence and recovery reports
Logging: Collector diagnostics and caller error handling
ExitCodes: Library functions return values or raise exceptions
SideEffects: Runs selected checks and records evidence
Recovery: Correct the affected dependency and repeat verification
Example: Import verification from the visualiser runtime
"""
import base64
import ctypes
import hashlib
import http.client
import json
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as XML
import winreg
import zipfile
import zlib
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import control
import compose
import deployment
import discovery
from discovery import graph, PS, PROBES
import media
import maintenance
import network
import probe
import seerr
import settings

VERSION = 16
LOCK = threading.Lock()
RUN_PROGRESS = {}


def digest(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()


APPLICATION = Path(r"C:\Program Files\HomeLab\HomeLabVisualiser\Application")


def installation_folder(root):
    if root.parent == APPLICATION:
        return Path(probe.shell_folder(28)) / "HomelabVisualizer"
    return root.parent


def release_manifest(root):
    folder = installation_folder(root)
    manifest = json.loads((folder/"installation.json").read_text(encoding="utf-8-sig"))
    if (root.name in manifest.get("programReleases", [])) != (root.parent == APPLICATION):
        raise ValueError("Unexpected installation location")
    return manifest


def installed(root):
    if not re.fullmatch("release-[A-F0-9]{16}",root.name):
        return "Unknown", "Running outside a tracked installation", None
    try:
        manifest = release_manifest(root)
        files = manifest["releases"][root.name]
        if (manifest["product"] != "HomelabVisualizer" or manifest["active"] != root.name or
                (root/"HLV.Collector.exe").exists()!=("HLV.Collector.exe" in files) or
                not {"server.py","verification.py","maintenance.py","control.py","registry.py","media.py","seerr.py","connections.py","qbittorrent.py","HLV.exe","OxyPlot.dll","OxyPlot.WindowsForms.dll","OxyPlot-LICENSE.txt","PyYAML.zip","Backup.ps1","Review-WinGetScope.ps1","Review-VhdxDrain.ps1","topology.mjs","check_pocketrisu.py","check_pocketrisu.cjs","deployment.py"} <= files.keys()):
            raise ValueError
        actual = {}
        for name in files:
            path = root/name
            size_limit = 2**21 if name == "HLV.exe" else 2**20
            if (not re.fullmatch(r"[a-zA-Z_]+\.(py|ps1|mjs)|Test-PhotoRecovery\.py|Review-(?:WinGetScope|VhdxDrain)\.ps1|check_pocketrisu\.cjs|HLV(?:\.Collector)?\.exe|OxyPlot(?:\.WindowsForms)?\.dll|OxyPlot-LICENSE\.txt|PyYAML\.zip|mcp-requirements\.txt",name)
                    or path.resolve(strict=True) != path or path.stat().st_size > size_limit):
                raise ValueError
            actual[name] = hashlib.sha256(path.read_bytes()).hexdigest().upper()
        if actual != files:
            raise ValueError
        return "Passed",f"{len(files)} files match installation manifest",digest([root.name,files])
    except (OSError,KeyError,TypeError,AttributeError,ValueError):
        return "Failed","Installed files or manifest could not be verified",None


LINK_CHECK = r"""
$ErrorActionPreference='Stop'
$data=[Console]::In.ReadToEnd() | ConvertFrom-Json
$shell=New-Object -ComObject WScript.Shell
$result=@{}
foreach($item in $data.links) {
    try {
        $link=$shell.CreateShortcut($item.path)
        $result[$item.id]=($link.TargetPath -eq $data.runtime -and $link.WorkingDirectory -eq $data.folder -and
            $link.Arguments -ceq $item.arguments)
    } catch { $result[$item.id]=$false }
}
$result | ConvertTo-Json -Compress
"""


def launchers(root,*,signature_only=False):
    """Check only the product links in Windows special folders or the portable root."""
    try:
        folder = installation_folder(root)
        manifest = release_manifest(root)
        portable = folder.name=="portable"
        if ((not portable and folder!=Path(probe.shell_folder(28))/"HomelabVisualizer")
                or manifest["active"]!=root.name or manifest["product"]!="HomelabVisualizer"):
            raise ValueError
        runtime = Path(sys.executable).with_name("pythonw.exe")
        name = "HLV.lnk"
        links = {"shortcut":(folder if portable else Path(probe.shell_folder(2)))/name}
        if not portable:
            links["startup"] = Path(probe.shell_folder(7))/name
        elif manifest.get("startup"):
            raise ValueError
        launched = probe.launch_link()
        via = next((k for k,v in links.items() if launched and Path(launched)==v),None)
        mode = "Background" if "--background" in sys.argv else "Dashboard"
        source = {"startup":"Startup link","shortcut":"Dashboard link"}.get(via,"Shortcut unconfirmed")
        stamps = [os.getpid(),mode,source,manifest.get("python"),runtime.is_file()]
        problems,requests = [],[]
        if not runtime.is_file() or Path(manifest["python"]).with_name("pythonw.exe")!=runtime:
            problems.append("Python runtime")
        labels = {"startup":"Startup","shortcut":"Dashboard"}
        for key,path in links.items():
            recorded = manifest.get(key)
            stamps.append(recorded)
            if not path.exists():
                stamps.append(None)
                if recorded or key=="shortcut":
                    problems.append(labels[key]+" link missing")
                continue
            if (not recorded or Path(recorded)!=path or path.resolve(strict=True)!=path
                    or not path.is_file() or path.stat().st_size>65536):
                stamps.append("unexpected")
                problems.append(labels[key]+" link unexpected")
                continue
            stamps.append(hashlib.sha256(path.read_bytes()).hexdigest())
            args = '-B "'+str(root/"server.py")+'"' + (" --background" if key=="startup" else "")
            requests.append(dict(id=key,path=str(path),arguments=args))
        signature = digest(stamps)
        if signature_only:
            return signature
        if requests:
            data = json.dumps(dict(folder=str(root),runtime=str(runtime),links=requests))
            results = json.loads(probe.run(PS,"-NoProfile","-NonInteractive","-Command",LINK_CHECK,input_text=data,timeout=6))
            for item in requests:
                if results.get(item["id"]) is not True:
                    problems.append(labels[item["id"]]+" target or arguments changed")
        state = "Portable link matches" if portable else "Dashboard and Startup links match" if manifest.get("startup") else "Dashboard link matches · Startup not configured"
        return dict(status="Failed" if problems else "Passed",detail=" · ".join(problems) if problems else state,
                    fingerprint=signature,launchMode=mode,shortcutSource=source)
    except (*maintenance.READ_ERRORS,subprocess.SubprocessError):
        if signature_only:
            return None
        return dict(status="Unknown",detail="Windows shortcut check unavailable",fingerprint=None)


ARCHIVE = re.compile(r"(?:(?:pre-release|verified)-\d+(?:\.\d+){1,3}(?:-rev\d+)?|homelab-\d{8}T\d{6}Z)\.dpapi")
ARCHIVE_MAX = settings.BACKUPS["backupCount"]["max"]


def rehearse(db):
    """Run database startup on the decrypted in-memory image, without any live collectors."""
    from server import initialize, cached_snapshot, profiles
    if any(path for _,_,path in db.execute("PRAGMA database_list")):
        raise ValueError("Restore checks require an isolated memory database")
    db.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED,0)
    db.execute("PRAGMA temp_store=MEMORY")
    db.execute("PRAGMA query_only=OFF")
    stage = "Schema"
    try:
        initialize(db)
        stage = "Recovery journal"
        if db.execute("PRAGMA user_version").fetchone()[0] or db.execute("SELECT 1 FROM sqlite_master WHERE name='receipt_audit'").fetchone():
            audit = control.ReceiptAudit(db)
            audit.writer(db)
        control.reconcile(db)
        if db.execute("SELECT 1 FROM control_changes WHERE outcome='Pending' LIMIT 1").fetchone():
            raise ValueError
        recovery = db.execute("""SELECT count(*) FROM control_changes c
            WHERE outcome='Recovery required' AND id=(SELECT max(id) FROM control_changes WHERE target=c.target)""").fetchone()[0]
        stage = "Settings"
        config = settings.read(db)
        profiles(db)
        for body, in db.execute("SELECT body FROM views"):
            if not isinstance(json.loads(body),dict):
                raise ValueError
        stage = "Saved inventory"
        restored = json.loads(cached_snapshot(db))["sources"]
        if not all(source.get("pending") is True for source in restored.values()):
            raise ValueError
        now = time.time()
        inventory = []
        for name in PROBES:
            source = restored.get(name,{})
            row = dict(source=name,status="Undated" if name in restored else "Missing")
            for key in ("observed","reported"):
                stamp = source.get(key)
                if type(stamp) in (int,float) and 0 < stamp <= now:
                    row[key] = stamp
            if "observed" in row:
                row["status"] = "Saved"
            inventory.append(row)
        inventory.sort(key=lambda row:(row.get("observed",0),row["source"]))
        stage = "Integrity after startup"
        if db.execute("PRAGMA quick_check(1)").fetchone() != ("ok",):
            raise ValueError
        result = dict(status="Review" if recovery or not restored else "Passed",
                      sources=len(restored),recovery=recovery,inventory=inventory)
        if result["status"]=="Passed":
            result["preferences"] = {k:config["values"][k] for k in config.get("storedKeys",[])}
        return result
    except (sqlite3.Error,ValueError,TypeError,KeyError,IndexError,AttributeError,OverflowError,RecursionError):
        return dict(status="Failed",stage=stage)


def recovery_disks(root):
    if installed(root)[0] != "Passed":
        raise ValueError("Verify the installation before checking recovery disks.")
    try:
        reply = subprocess.run([PS,"-NoProfile","-NonInteractive","-File",str(root/"Backup.ps1"),"-Targets"],
                               capture_output=True,check=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
        return json.loads(reply.stdout)
    except (OSError,subprocess.SubprocessError,ValueError):
        raise ValueError("Cannot verify recovery disks or private folder permissions.") from None


def recovery_disk(root,disk_id):
    disk = next((d for d in recovery_disks(root) if d["id"]==disk_id),None)
    if not disk:
        raise ValueError("Recovery disk changed or unavailable. Select a separate fixed disk.")
    return disk


def archive_files(folder):
    for path in folder.glob("*.dpapi"):
        if ARCHIVE.fullmatch(path.name) and path.is_file() and path.resolve()==path:
            yield path,path.stat()


def archives(db,root,disk=None,*,additional=1,check_latest=True):
    if installed(root)[0] != "Passed":
        raise ValueError("Recovery requires an active installation with matching files")
    folder = Path(disk["folder"]) if disk else root.parent
    prefix = disk["id"]+"/" if disk else ""
    if disk and folder.resolve()!=folder:
        raise ValueError("Recovery location changed. Refresh the disk list.")
    checks = {name:(modified,size,at,json.loads(body)) for name,modified,size,at,body in
              db.execute("SELECT * FROM archive_checks")}
    current = settings.recovery_marks(db)
    config = settings.read(db)
    rows = []
    for path,info in archive_files(folder):
        row = dict(name=path.name,modified=info.st_mtime,size=info.st_size)
        prior = checks.get(prefix+path.name)
        if prior and prior[:2] == (info.st_mtime_ns,info.st_size):
            result = prior[3]
            if result.get("startup",{}).get("release") != root.name:
                result.pop("startup",None)
            startup = result.get("startup",{})
            stored = startup.pop("preferences",{})
            if stored and startup.get("status")=="Passed" and not result.get("failed"):
                row["preferences"] = {k:dict(current=config["values"][k],saved=v) for k,v in stored.items()
                                      if k in settings.SCHEMA and v!=config["values"][k]}
            saved = result.pop("marks",{})
            row.update(checked=prior[2],result=result)
            if not result.get("failed") and saved:
                row["coverage"] = {key:"Unknown" if not value or not saved.get(key) else
                                   "Matches" if saved[key]==value else "Differs" for key,value in current.items()}
        rows.append(row)
    rows.sort(key=lambda r:r["modified"],reverse=True)
    for row in rows[:ARCHIVE_MAX]:
        result = row.get("result")
        if not result or result.get("failed"):
            continue
        row["digestStatus"] = "Cached"
        if check_latest and result.get("sha256"):
            check_latest = False
            try:
                check_archive_digest(folder/row["name"],result["sha256"])
                row["digestStatus"] = "Matches"
            except ValueError:
                row["digestStatus"] = "Recheck"
                for key in ("result","preferences","coverage"):
                    row.pop(key,None)
    space = archive_capacity(db,folder,config,[r["size"] for r in rows],disk,additional=additional)
    replace = rotation_candidates(space,rows)
    if replace:
        space["replace"] = replace
    space["limits"] = dict(revision=config["revision"],schema=settings.BACKUPS,values=space["limits"])
    return dict(folder=str(folder),rows=rows[:ARCHIVE_MAX],**space)


def rotation_candidates(space,rows):
    replace = []
    if space["blocked"] in ("Backup count limit reached.","Next backup exceeds the storage limit."):
        # Keep named release snapshots and files without an integrity receipt.
        size = space["size"] + space["estimatedBytes"]
        for row in reversed(rows):
            checksum = row.get("result",{}).get("sha256")
            if not row["name"].startswith("homelab-") or not checksum or row["result"].get("failed"):
                continue
            replace.append(dict(name=row["name"],size=row["size"],sha256=checksum))
            size -= row["size"]
            if len(rows)-len(replace)<space["limits"]["backupCount"] and size<=space["limits"]["backupMiB"]*1024**2:
                return replace
    return []


def archive_capacity(db,folder,config,sizes=None,disk=None,*,additional=1):
    if type(additional) is not int or not 1<=additional<=ARCHIVE_MAX:
        raise ValueError("Choose 1–200 additional backups.")
    files = None
    if sizes is None:
        files = list(archive_files(folder))
        sizes = [info.st_size for _,info in files]
    total = sum(sizes)
    capacity = db.execute("PRAGMA page_count").fetchone()[0]*db.execute("PRAGMA page_size").fetchone()[0]
    limits = {key:config["values"][key] for key in settings.BACKUPS}
    count, budget = limits["backupCount"], limits["backupMiB"]*1024**2
    estimate = capacity+4096
    free = shutil.disk_usage(folder.parent if disk else folder).free-64*1024**2
    maximum = max(0,min(ARCHIVE_MAX-len(sizes),free//estimate,
                        (settings.BACKUPS["backupMiB"]["max"]*1024**2-total)//estimate))
    if capacity>128*1024**2:
        maximum = 0
    available = max(0,min(maximum,count-len(sizes),(budget-total)//estimate))
    suggested = None
    reason = None
    if capacity > 128*1024**2:
        reason = "Database exceeds the 128 MiB backup budget."
    elif free < estimate:
        reason = "Insufficient free space for an archive."
    elif len(sizes)>=count or total+estimate>budget:
        reason = "Backup count limit reached." if len(sizes)>=count else "Next backup exceeds the storage limit."
    if not disk and available<additional<=maximum:
        suggested = dict(backupCount=max(count,len(sizes)+additional),
                         backupMiB=max(limits["backupMiB"],(total+additional*estimate+1048575)//1048576))
    space = dict(count=len(sizes),size=total,blocked=reason,estimatedBytes=estimate,suggestedLimits=suggested,
                 availableCopies=available,maximumCopies=maximum,limits=limits)
    if files is not None and not disk:
        space["replaceCount"] = 0
        if reason and free>=estimate and capacity<=128*1024**2:
            # Estimate from metadata only. Planning and rotation both recheck file contents.
            receipts = {(name,modified,size):checksum for name,modified,size,checksum in db.execute(
                """SELECT name,modified,size,json_extract(result,'$.sha256') FROM archive_checks
                   WHERE name LIKE 'homelab-%' AND NOT coalesce(json_extract(result,'$.failed'),0)""")}
            rows = [dict(name=p.name,size=s.st_size,result=dict(sha256=receipts.get((p.name,s.st_mtime_ns,s.st_size))))
                    for p,s in sorted(files,key=lambda f:f[1].st_mtime,reverse=True)]
            space["replaceCount"] = len(rotation_candidates(space,rows))
    return space


def check_archive_digest(path, expected):
    try:
        if path.stat().st_size <= 129*1024**2 and path.resolve(strict=True)==path:
            with path.open("rb") as file:
                if hashlib.file_digest(file,"sha256").hexdigest().upper()==expected:
                    return
    except OSError:
        pass
    raise ValueError("Archive changed or unavailable. Check it again.")


# Run only in the pinned, networkless checker. Rebuild the archive from detached
# tmpfs and compare its digest, including file contents and Linux metadata.
VOLUME_ARCHIVE = r"""
import hashlib,io,json,os,shutil,signal,stat,sys,tarfile
from pathlib import Path
signal.alarm(75)
roots=json.loads(sys.argv[1])
restore=sys.argv[2] not in ("save","seerr")
persistent=sys.argv[2]=="restore"
postgres=sys.argv[2]=="postgres"
base=Path("/work") if restore else Path("/")
limit=192*1024**2
files=total=count=0
if restore:
    raw=sys.stdin.buffer.read(limit+1)
    if len(raw)>limit: raise ValueError()
    metadata=[]
    if postgres:
        prefix=[next(iter(roots)),"19","docker"]
        path=base
        for part in prefix:
            path=path/part
            path.mkdir(mode=0o700)
            os.chown(path,999,999)
    with tarfile.open(fileobj=io.BytesIO(raw),mode="r:") as archive:
        for item in archive:
            parts=item.name.split("/")
            if postgres:
                if (item.uid,item.gid)!=(999,999): raise ValueError()
                parts=prefix+item.name.removeprefix("./").split("/")
            if (parts[0] not in roots or any(p in ("",".","..") for p in parts)
                    or len(parts)>21 or len(metadata)>=10000 or item.mode & 0o6000):
                raise ValueError()
            path=base.joinpath(*parts)
            if item.isdir():
                if persistent and len(parts)==1:
                    if not path.is_mount() or any(path.iterdir()): raise ValueError()
                else:
                    path.mkdir()
            elif item.isfile():
                with archive.extractfile(item) as src,path.open("xb") as dst:
                    shutil.copyfileobj(src,dst)
            else:
                raise ValueError()
            metadata.append((path,item))
    for path,item in reversed(metadata):
        os.chown(path,item.uid,item.gid)
        os.chmod(path,item.mode)
        ns=int(item.mtime)*10**9 if postgres else int(item.pax_headers["homelab.mtime_ns"])
        os.utime(path,ns=(ns,ns))
    expected=hashlib.sha256(raw).digest()
    del raw,archive,metadata

buf=io.BytesIO()
def add(path,name,depth):
    global files,total,count
    st=path.lstat()
    if sys.argv[2]=="seerr" and stat.S_ISLNK(st.st_mode) and str(path) in (
            "/app/config/logs/seerr.log","/app/config/logs/.machinelogs.json"):
        return
    count+=1
    if (depth>20 or count>10000 or st.st_mode & 0o6000 or os.listxattr(path,follow_symlinks=False)
            or not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode) and st.st_nlink==1)):
        raise ValueError()
    item=out.gettarinfo(str(path),name)
    item.uname=item.gname=""
    item.mtime=st.st_mtime_ns//10**9
    item.pax_headers={"homelab.mtime_ns":str(st.st_mtime_ns)}
    if item.isdir():
        out.addfile(item)
        for child in sorted(path.iterdir()):
            add(child,name+"/"+child.name,depth+1)
    elif item.isfile():
        files+=1
        total+=item.size
        if buf.tell()+item.size>limit: raise ValueError()
        with path.open("rb") as data: out.addfile(item,data)
    else: raise ValueError()
with tarfile.open(fileobj=buf,mode="w:") as out:
    for key,path in sorted(roots.items()):
        source=base/key if restore else Path(path)
        if not restore and not os.statvfs(source).f_flag & os.ST_RDONLY: raise ValueError()
        add(source,key,0)
if buf.tell()>limit: raise ValueError()
if restore and not postgres:
    if hashlib.sha256(buf.getbuffer()).digest()!=expected: raise ValueError()
    print("Verified")
else:
    print(files,total,flush=True)
    sys.stdout.buffer.write(buf.getbuffer())
"""


def volume_archive(roots,*,uid=None,archive=None,destination=None,postgres=False,seerr_logs=False):
    args = compose.isolated_checker(memory=1024)+["--cap-add=DAC_OVERRIDE"]
    if uid:
        args += ["--volumes-from",uid+":ro"]
    else:
        args += ["--cap-add=CHOWN","--cap-add=FOWNER"]
    if destination:
        for key in roots:
            args += ["--mount",f"type=volume,volume-nocopy,src={destination}_{key},dst=/work/{key}"]
    args += [compose.CHECK_IMAGE,"python","-IB","-c",VOLUME_ARCHIVE,json.dumps(roots),
             ("seerr" if seerr_logs else "save") if uid else "restore" if destination else "postgres" if postgres else "check"]
    run = subprocess.run(args,input=archive or b"",capture_output=True,timeout=90,creationflags=subprocess.CREATE_NO_WINDOW)
    if run.returncode:
        raise ValueError("Volume check failed. Check size, file types and Docker availability.")
    if not uid and not postgres:
        if run.stdout.strip()!=b"Verified":
            raise ValueError("The detached restore did not match the archive.")
        return
    header,_,data = run.stdout.partition(b"\n")
    files,size = map(int,header.split())
    if not files or not data or len(data)>192*1024**2:
        raise ValueError("The volumes are empty or exceed the 192 MiB archive limit.")
    return dict(files=files,bytes=size,manifest=hashlib.sha256(data).hexdigest()),data


REDIS_IMAGE = "sha256:4764ce37931aac77c0d033680b339b19b4a4a81772204d268947cb851212d0ac"


def redis_startup(archive,roots):
    import io
    import tarfile
    with tarfile.open(fileobj=io.BytesIO(archive),mode="r:") as tar:
        files = [entry for entry in tar if entry.isfile()]
        if len(files)!=1 or files[0].name!=next(iter(roots))+"/dump.rdb":
            return False
        rdb = tar.extractfile(files[0]).read()
    script = """
set -eu
cd /data
cat > dump.rdb
redis-server --dir /data --dbfilename dump.rdb --save '' --appendonly no --bind 127.0.0.1 --logfile /data/check.log &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
for i in $(seq 1 60); do
    kill -0 "$pid"
    if [ "$(redis-cli -h 127.0.0.1 ping 2>/dev/null)" = PONG ]; then
        redis-cli -h 127.0.0.1 shutdown nosave
        wait "$pid"
        echo Verified
        exit 0
    fi
    sleep 0.2
done
exit 1
"""
    args = compose.isolated_checker()+["--user","999:999","--tmpfs","/data:rw,noexec,nosuid,nodev,size=256m,uid=999,gid=999",
                                      "--entrypoint","sh",REDIS_IMAGE,"-c",script]
    run = subprocess.run(args,input=rdb,capture_output=True,timeout=22,creationflags=subprocess.CREATE_NO_WINDOW)
    if run.returncode or run.stdout.strip()!=b"Verified":
        raise ValueError("Redis could not load the saved database in isolation.")
    return True


def seerr_startup(archive):
    # volume_archive has already rejected links, traversal and unexpected roots.
    script = """
cd /app/config
tar -xf - --strip-components=1 2>/dev/null
test -s settings.json && test -s db/db.sqlite3 || exit 1
node -e '
const fs=require("node:fs");
const {DatabaseSync}=require("node:sqlite");
JSON.parse(fs.readFileSync("settings.json","utf8"));
const db=new DatabaseSync("db/db.sqlite3",{readOnly:true});
const rows=db.prepare("PRAGMA integrity_check").all();
if(rows.length!==1 || rows[0].integrity_check!=="ok") process.exit(1);
db.prepare("SELECT 1 FROM media LIMIT 1").get();
db.close();'
cd /app
NODE_ENV=production node dist/index.js >/dev/null 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
node -e '
const check = async () => {
 for(let i=0;i<90;i++){
 try {
 const r=await fetch("http://127.0.0.1:5055/api/v1/status/appdata",{signal:AbortSignal.timeout(1000)});
 if(r.status===200){ await r.json();process.exit(0) }
 }catch{}
 await new Promise(resolve=>setTimeout(resolve,350));
 }
 process.exit(1)
}
check()'
kill "$pid"
wait "$pid" || true
echo Verified
"""
    args = compose.isolated_checker()+["--user","1000:1000",
        "--tmpfs","/app/config:rw,noexec,nosuid,nodev,size=256m,uid=1000,gid=1000",
        "--tmpfs","/tmp:rw,noexec,nosuid,nodev,size=32m,uid=1000,gid=1000",
        "--entrypoint","sh",seerr.LOCAL_IMAGE,"-ec",script]
    run = subprocess.run(args,input=archive,capture_output=True,timeout=55,creationflags=subprocess.CREATE_NO_WINDOW)
    if run.returncode or run.stdout.strip()!=b"Verified":
        raise ValueError("Seerr could not verify the saved SQLite database and start offline.")


def postgres_startup(archive):
    # volume_archive already proved the manifest and excluded links and unsafe paths.
    script = """
set -eu
cd /var/lib/postgresql
tar --warning=no-unknown-keyword --strip-components=1 --no-same-owner -xf -
test "$(cat "$PGDATA/PG_VERSION")" = 19
test ! -e "$PGDATA/postmaster.pid"
if [ ! -f "$PGDATA/backup_label" ]; then pg_checksums --check -D "$PGDATA" >/dev/null; fi
echo 'local postgres postgres peer' > /tmp/pg_hba.conf
pg_ctl -s -w -t 15 -l /tmp/start.log -o "-h '' -k /tmp -c hba_file=/tmp/pg_hba.conf" start
trap 'pg_ctl -s -m immediate stop || true' EXIT
test "$(psql -X -w -h /tmp -U postgres -d postgres -Atqc 'SELECT 1')" = 1
pg_ctl -s -w -t 10 -m fast stop
trap - EXIT
pg_checksums --check -D "$PGDATA" >/dev/null
echo Verified
"""
    args = compose.isolated_checker()+["--user","999:999","--tmpfs","/tmp:rw,noexec,nosuid,nodev,size=8m,uid=999,gid=999",
            "--tmpfs","/var/lib/postgresql:rw,noexec,nosuid,nodev,size=320m,uid=999,gid=999",
            "--entrypoint","sh",deployment.POSTGRES19,"-c",script]
    run = subprocess.run(args,input=archive,capture_output=True,timeout=45,creationflags=subprocess.CREATE_NO_WINDOW)
    if run.returncode or run.stdout.strip()!=b"Verified":
        raise ValueError("PostgreSQL failed offline checksums, startup, local query or shutdown.")


def postgres_snapshot(cid,password,roots):
    script = """
test "$PGDATA" = /var/lib/postgresql/19/docker
test "$(ls -A /var/lib/postgresql)" = 19
test "$(ls -A /var/lib/postgresql/19)" = docker
test -z "$(ls -A "$PGDATA/pg_tblspc")"
IFS= read -r password
PGPASSWORD="$password" timeout 55 pg_basebackup -w -h 127.0.0.1 -U postgres -D - -Ft -X fetch --checkpoint=fast --no-manifest | head -c 201326593
"""
    args = [deployment.DOCKER,"--context","desktop-linux","exec","-i","--user","999:999",cid,
            "bash","-eo","pipefail","-c",script]
    run = subprocess.run(args,input=password.encode()+b"\n",capture_output=True,timeout=65,creationflags=subprocess.CREATE_NO_WINDOW)
    if run.returncode or not 0<len(run.stdout)<=192*1024**2:
        raise ValueError("PostgreSQL online backup failed. Check credentials, replication access and the 192 MiB limit.")
    return volume_archive(roots,archive=run.stdout,postgres=True)


def stack_snapshot(db,project,service):
    version,specs,plan = deployment.state(db,project)
    spec = specs.get(service,{})
    if not spec.get("volumes"):
        raise ValueError("Choose an active managed service with named volumes.")
    cid = plan["verified"]["containers"][service]
    row,_ = deployment.managed_service(db,project,service,"container:"+cid,"backup")
    roots = dict(entry.split(":") for entry in spec["volumes"])
    info = dict(volumes=roots,project=project,service=service,stackVersion=version,
                stackOwner=hashlib.sha256(plan["owner"].encode()).hexdigest(),
                uid="container:"+cid,image=row[2],started=row[14])
    if (row[4:6]==["running","healthy"] and row[2]==deployment.POSTGRES19
            and spec.get("x-homelab-init")=="postgres" and list(roots.values())==["/var/lib/postgresql"]):
        target = f"HomelabVisualizer/{project}/{service}/{next(iter(roots))}"
        written,_ = deployment.postgres_credential(target)
        return dict(info,online="pg_basebackup",credential=target,credentialVersion=written,maxBytes=192*1024**2),None
    if row[4]!="exited" or deployment.cli("inspect","--type","container","--format",
            "{{.State.ExitCode}} {{.State.OOMKilled}}",cid)!="0 false":
        raise ValueError("Stop the service cleanly before backing up its volumes.")
    if row[2]==seerr.LOCAL_IMAGE and list(roots.values())==["/app/config"]:
        info["seerrLogs"] = "Skip generated log symlinks only. Keep log files."
    details,data = volume_archive(roots,uid=cid,seerr_logs="seerrLogs" in info)
    if deployment.managed_service(db,project,service,"container:"+cid,"backup")[0]!=row:
        raise ValueError("The service changed during backup.")
    return dict(info,**details),data


def workload_crypt(data,*,decrypt=False,stack=False):
    # Binary pipes keep the unsealed save out of command arguments and host files.
    method = "Unprotect" if decrypt else "Protect"
    script = """$ErrorActionPreference='Stop'
$buffer=[IO.MemoryStream]::new()
[Console]::OpenStandardInput().CopyTo($buffer)
$bytes=[Security.Cryptography.ProtectedData]::METHOD($buffer.ToArray(),[Text.Encoding]::ASCII.GetBytes('Homelab/PocketRisu/1'),'CurrentUser')
[Console]::OpenStandardOutput().Write($bytes,0,$bytes.Length)
""".replace("METHOD",method).replace("PocketRisu","Stack" if stack else "PocketRisu")
    run = subprocess.run([PS,"-NoProfile","-NonInteractive","-Command",script],input=data,
                         capture_output=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
    if run.returncode or not run.stdout:
        raise ValueError("Backup encryption check failed. Use the original Windows profile.")
    return run.stdout


def pocket_disk(root,disk_id):
    disk = recovery_disk(root,disk_id)
    folder = Path(disk["folder"])
    if (disk.get("dockerDisk") in (None,disk["disk"]) or not folder.is_dir()
            or folder.resolve(strict=True)!=folder):
        raise ValueError("Choose an initialized private recovery folder on a different disk from Docker.")
    return disk


def pocket_read(path,prefix="pocketrisu",suffix="risu"):
    if (path.resolve(strict=True)!=path or path.stat().st_nlink!=1 or
            not re.fullmatch(re.escape(prefix)+r"-\d{8}T\d{6}Z\."+suffix,path.name) or path.stat().st_size>201*1024**2):
        raise ValueError("Recovery copy changed or unavailable.")
    return path.read_bytes()


def pocket_content(sealed):
    """Read a pre-contentManifest backup in memory. Only SQLite's rebuildable -shm index is transient."""
    import io,tarfile
    entries,indexes = {},set()
    with tarfile.open(fileobj=io.BytesIO(workload_crypt(sealed,decrypt=True)),mode="r:gz") as archive:
        total = 0
        for member in archive:
            if not member.name.startswith("save/"):
                continue
            name = member.name[5:].encode("utf-8","surrogateescape")
            total += member.size
            if total>192*1024**2 or name in entries or len(entries)>=4096:
                raise ValueError
            if member.isdir():
                entries[name] = b""
            elif member.isfile():
                with archive.extractfile(member) as stream:
                    header = stream.read(16)
                    if header==b"SQLite format 3\0":
                        indexes.add(name+b"-shm")
                    digest = hashlib.sha256(header)
                    while chunk:=stream.read(1024**2):
                        digest.update(chunk)
                    entries[name] = digest.digest()
            else:
                raise ValueError
    if len(indexes)!=4:
        raise ValueError
    content = hashlib.sha256()
    for name,value in sorted(entries.items()):
        if name not in indexes or not value:
            content.update(name+b"\0"+value)
    return content.hexdigest()


def pocket_coverage(db,root,live,image):
    """Compare this save snapshot to the newest verified copy without exposing file names or live hashes."""
    record = db.execute("""SELECT id,finished,plan FROM control_changes
        WHERE target LIKE 'recovery/pocketrisu/%' AND outcome='Verified' ORDER BY id DESC LIMIT 1""").fetchone()
    if not record:
        return dict(status="No verified copy")
    result = dict(status="Unverified",receipt=record[0],saved=record[1])
    try:
        old = json.loads(record[2])
        disk = pocket_disk(root,old["disk"])
        if disk["folder"]!=old["folder"] or disk["disk"]!=old["destinationDisk"]:
            return result
        path = Path(disk["folder"])/old["after"]
        if path.parent!=Path(disk["folder"]):
            return result
        sealed = pocket_read(path)
        if hashlib.sha256(sealed).hexdigest()!=old["sha256"]:
            return result
        result.update(disk=old["disk"],files=old["files"],bytes=old["bytes"],checksum="Passed")
        if old["image"]!=image:
            result["status"] = "Image differs"
        elif re.fullmatch("[a-f0-9]{64}",live.get("manifest","")):
            previous = old.get("scripts",list(compose.POCKETRISU_IMAGES.get(image,())))
            result["scriptsMatch"] = previous==live.get("scripts")
            matches = live["manifest"]==old["manifest"]
            if not matches and re.fullmatch("[a-f0-9]{64}",live.get("contentManifest","")):
                matches = live["contentManifest"]==(old.get("contentManifest") or pocket_content(sealed))
                if matches:
                    result["indexChanged"] = True
            result["status"] = ("Save differs" if not matches else
                                "Matches" if result["scriptsMatch"] else "Scripts differ")
    except (ValueError,OSError,KeyError,TypeError):
        pass
    return result


def volume_source(db,root,receipt):
    if type(receipt) is not int or not 0<receipt<2**63:
        raise ValueError("Choose a verified volume backup.")
    row = db.execute("""SELECT target,plan FROM control_changes WHERE id=? AND target LIKE 'recovery/hv-%'
                        AND outcome='Verified'""",(receipt,)).fetchone()
    if not row or control.latest(db,row[0])[0]!=receipt:
        raise ValueError("The backup changed. Refresh saved stacks.")
    saved = json.loads(row[1])
    project,service = saved["project"],saved["service"]
    prefix = project+"."+service
    disk = pocket_disk(root,saved["disk"])
    if (row[0]!="recovery/"+prefix+"/"+disk["id"] or disk["folder"]!=saved["folder"]
            or disk["disk"]!=saved["destinationDisk"] or Path(saved["name"]).name!=saved["name"]):
        raise ValueError("Recovery disk or backup path changed.")
    source = db.execute("""SELECT plan,outcome FROM control_changes WHERE id=? AND target=?""",
                        (saved["stackVersion"],"deploy/"+project)).fetchone()
    if not source or source[1] not in ("Verified","Rolled back"):
        raise ValueError("Original deployment receipt unavailable.")
    prior = json.loads(source[0])
    spec = prior["after" if source[1]=="Verified" else "before"].get(service,{})
    if (hashlib.sha256(prior["owner"].encode()).hexdigest()!=saved["stackOwner"]
            or "container:"+prior["verified"]["containers"].get(service,"")!=saved["uid"]
            or spec.get("id")!=saved["image"] or not saved["volumes"]
            or dict(entry.split(":") for entry in spec["volumes"])!=saved["volumes"]):
        raise ValueError("The deployment and volume receipts do not agree.")
    sealed = pocket_read(Path(disk["folder"])/saved["name"],prefix,"hvvol")
    if hashlib.sha256(sealed).hexdigest()!=saved["sha256"]:
        raise ValueError("The encrypted volume backup changed.")
    archive = workload_crypt(sealed,decrypt=True,stack=True)
    if hashlib.sha256(archive).hexdigest()!=saved["manifest"]:
        raise ValueError("Volume manifest mismatch.")
    proof = {k:saved[k] for k in ("project","service","stackVersion","volumes","files","bytes","destinationDisk",
                                 "name","sha256","manifest","image")}
    proof.update(receipt=receipt,checker=compose.CHECK_IMAGE,omittedPorts=spec.get("ports",[]),
                 omittedDependencies=spec.get("depends_on",[]))
    return proof,dict(spec,image=spec["id"],ports=[],depends_on=[],restart="no"),archive


def workload_backup(db,root,request,docker,*,stack=False):
    action = request.get("action")
    plan = request.get("plan")
    prefix,suffix,scope = "pocketrisu","risu","pocket"
    if stack:
        source = plan if action=="store" and isinstance(plan,dict) else request
        project,service = source.get("project"),source.get("service")
        if (not isinstance(project,str) or not re.fullmatch(deployment.NAME,project)
                or not isinstance(service,str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,31}",service)):
            raise ValueError("Choose a managed project and service.")
        prefix,suffix,scope = project+"."+service,"hvvol","volume"

    def rehearse(record,sealed,probe=False):
        archive = workload_crypt(sealed,decrypt=True,stack=stack)
        if stack:
            if hashlib.sha256(archive).hexdigest()!=record["manifest"]:
                raise ValueError("The volume manifest changed.")
            volume_archive(record["volumes"],archive=archive)
            if record.get("image")==seerr.LOCAL_IMAGE and list(record["volumes"].values())==["/app/config"]:
                seerr_startup(archive)
                return "Seerr passed"
            if (record.get("image")==REDIS_IMAGE and list(record["volumes"].values())==["/data"]
                    and redis_startup(archive,record["volumes"])):
                return "Redis passed"
            if record.get("image")==deployment.POSTGRES19 and list(record["volumes"].values())==["/var/lib/postgresql"]:
                postgres_startup(archive)
                return "PostgreSQL passed"
            return "Untested"
        elif probe:
            compose.rehearse_save(record["image"],record["manifest"],archive,probe=True,scripts=record.get("scripts"))
        else:
            compose.rehearse_save(record["image"],record["manifest"],archive,scripts=record["scripts"])

    if action not in ("plan","store","check") or not control.LOCK.acquire(blocking=False):
        raise ValueError("Choose a recovery action while no other change is running.")
    try:
        disk = pocket_disk(root,request.get("disk"))
        folder = Path(disk["folder"])
        target = "recovery/"+prefix+"/"+disk["id"]
        last = control.latest(db,target)
        if action!="check":
            control.check_recovery(last,"set")
        verified = db.execute("SELECT plan,finished FROM control_changes WHERE target=? AND outcome='Verified' ORDER BY id DESC LIMIT 1",
                              (target,)).fetchone()
        old = json.loads(verified[0]) if verified else None
        previous = None
        if old:
            if not isinstance(old.get("after"),str) or Path(old["after"]).name!=old["after"]:
                raise ValueError("Invalid recovery receipt.")
            previous = folder/old["after"]
            sealed = pocket_read(previous,prefix,suffix)
            if hashlib.sha256(sealed).hexdigest()!=old["sha256"]:
                raise ValueError("The last verified recovery copy changed.")
        if action=="check":
            if not old:
                raise ValueError("No verified copy for this workload on this disk.")
            started = time.monotonic()
            startup = rehearse(old,sealed,probe=True)
            timing = dict(rehearsalSeconds=round(time.monotonic()-started,3),savedAt=verified[1],checked=time.time())
            if stack:
                return dict(name=previous.name,sha256=old["sha256"],files=old["files"],bytes=old["bytes"],
                            volumes=old["volumes"],fileRestore="Passed",startup=startup,**timing)
            return dict(name=previous.name,sha256=old["sha256"],startup="Passed",dockerProbe="Passed",**timing)
        if disk["free"]<300*1024**2:
            raise ValueError("Keep at least 300 MiB free for the new copy.")
        fp = request.get("fingerprint")
        if action=="store" and (not isinstance(plan,dict) or fp!=settings.sign({scope:plan}) or
                plan["expires"]<=time.time() or plan["disk"]!=disk["id"]):
            raise ValueError("Recovery approval changed or expired.")
        deployment.check_locks()
        if not compose.VOLUME_CHECK.acquire(blocking=False):
            raise ValueError("A save check is already running.")
        try:
            if stack:
                info,archive = stack_snapshot(db,project,service)
                if old and old.get("stackOwner")!=info["stackOwner"]:
                    raise ValueError("The previous backup belongs to a different project owner. Keep it on disk.")
            else:
                uid = request.get("uid") if action=="plan" else plan["uid"]
                row = compose.pocketrisu_source(uid,docker)
                info,archive = compose.save_archive(row)
                if compose.pocketrisu_source(uid,docker)[13:15]!=row[13:15]:
                    raise ValueError("PocketRisu restarted. Review again.")
                info = dict(info,uid=uid,image=row[2],started=row[14])
        finally:
            compose.VOLUME_CHECK.release()
        state = dict(target=target,disk=disk["id"],folder=str(folder),sourceDisk=disk["dockerDisk"],
                     destinationDisk=disk["disk"],version=last[0] if last else 0,
                     before=previous.name if previous else None,replace=[dict(name=previous.name,sha256=old["sha256"],
                     size=len(sealed))] if old else [],**info)
        if action=="plan":
            name = time.strftime(prefix+"-%Y%m%dT%H%M%SZ."+suffix,time.gmtime())
            size = info["maxBytes"] if info.get("online") else len(archive)
            plan = dict(state,after=name,name=name,estimatedBytes=size+1024,expires=int(time.time())+300)
            return dict(plan=plan,fingerprint=settings.sign({scope:plan}))
        if plan.get("online")!=info.get("online") or any(plan.get(k)!=v for k,v in state.items()):
            raise ValueError("Save data, disk or container changed. Review the new copy.")
        if info.get("online"):
            # Only an approved write may request a checkpoint. Bind the source at
            # review time and record the actual archive digest after capture.
            if not compose.VOLUME_CHECK.acquire(blocking=False):
                raise ValueError("A save check is already running.")
            try:
                written,password = deployment.postgres_credential(info["credential"])
                if written!=info["credentialVersion"] or time.time()>=plan["expires"]:
                    raise ValueError("Credential changed or approval expired. Review again.")
                deployment.check_locks()
                details,archive = postgres_snapshot(info["uid"][10:],password,info["volumes"])
                if stack_snapshot(db,project,service)[0]!=info:
                    raise ValueError("PostgreSQL changed during backup.")
                plan = dict(plan,**details)
            finally:
                compose.VOLUME_CHECK.release()
        path = folder/plan["after"]
        encrypted = workload_crypt(archive,stack=stack)
        sha = hashlib.sha256(encrypted).hexdigest()
        deployment.check_locks()
        destination = pocket_disk(root,plan["disk"])
        if (destination["folder"]!=str(folder) or destination["dockerDisk"]!=plan["sourceDisk"]
                or time.time()>=plan["expires"] or path.exists()):
            raise ValueError("Destination changed or approval expired.")
        with db:
            rid = db.execute("""INSERT INTO control_changes(target,approved,fingerprint,plan,actor,outcome)
                VALUES(?,?,?,?,?,'Pending')""",(target,time.time(),fp,json.dumps(dict(plan,sha256=sha)),os.getlogin())).lastrowid
        outcome = "Recovery required"
        try:
            with path.open("xb") as stream:
                stream.write(encrypted)
                stream.flush()
                os.fsync(stream.fileno())
            saved = pocket_read(path,prefix,suffix)
            if saved!=encrypted:
                raise ValueError
            started = time.monotonic()
            startup = rehearse(plan,saved)
            elapsed = time.monotonic()-started
            if previous:
                pocket_disk(root,plan["disk"])
                if (hashlib.sha256(pocket_read(previous,prefix,suffix)).hexdigest()!=plan["replace"][0]["sha256"]
                        or pocket_read(path,prefix,suffix)!=encrypted):
                    raise ValueError
                previous.unlink()
            outcome = "Verified"
        except (OSError,ValueError,subprocess.SubprocessError):
            pass
        control.finish(db,rid,outcome)
        result = dict(id=rid,outcome=outcome,name=path.name,sha256=sha,fingerprint=fp)
        if outcome=="Verified":
            result["rehearsalSeconds"] = round(elapsed,3)
            if stack:
                result.update(fileRestore="Passed",startup=startup)
        return result
    finally:
        control.LOCK.release()


def backup(db,root,request):
    action = request.get("action")
    if action=="disks":
        return dict(disks=recovery_disks(root))
    if not control.LOCK.acquire(blocking=False):
        raise ValueError("Wait for the current operation to finish")
    try:
        disk = None
        if action=="capacity" and request.keys()=={"action","additional"}:
            return archives(db,root,additional=request["additional"])
        if request.get("disk") or action=="list":
            if action not in ("list","plan","store","verify","preview"):
                raise ValueError("Unsupported recovery disk operation")
            disk = recovery_disk(root,request.get("disk"))
        elif "disk" in request and (action not in ("plan","store") or request["disk"]!=""):
            raise ValueError("Invalid recovery disk")
        listing = archives(db,root,disk,check_latest=action=="list")
        if action=="list":
            return dict(listing,disk=disk)
        create = request == {"action":"create"} or action in ("plan","store")
        preview = action=="preview"
        replace = listing.get("replace",[]) if action in ("plan","store") else []
        if create:
            if listing["blocked"] and not replace:
                raise ValueError(listing["blocked"])
            if not disk:
                raise ValueError("Select the F: recovery disk to create a backup.")
            name = time.strftime("homelab-%Y%m%dT%H%M%SZ.dpapi",time.gmtime())
            if action in ("plan","store"):
                state = dict(disk=disk["id"] if disk else "",folder=listing["folder"],replace=replace,
                             revision=listing["limits"]["revision"],release=root.name,
                             count=listing["count"],size=listing["size"],settings=digest(settings.recovery_marks(db)))
                if disk:
                    state.update(sourceDisk=disk["sourceDisk"],destinationDisk=disk["disk"])
                for old in replace:
                    check_archive_digest(Path(listing["folder"])/old["name"],old["sha256"])
                if action=="plan":
                    plan = dict(state,name=name,expires=int(time.time())+300,estimatedBytes=listing["estimatedBytes"])
                    return dict(plan=plan,fingerprint=settings.sign({"recoveryCopy":plan}))
                plan = request.get("plan")
                if (not isinstance(plan,dict) or request.get("fingerprint")!=settings.sign({"recoveryCopy":plan})
                        or plan["expires"]<=time.time() or any(plan[k]!=v for k,v in state.items())):
                    raise ValueError("Recovery plan changed or expired. Preview again.")
                name = plan["name"]
        else:
            name = request.get("name")
            row = next((r for r in listing["rows"] if r["name"]==name),None)
            if not row or request.get("action") not in ("verify","preview"):
                raise ValueError("Select an existing visualizer archive")
            if preview:
                keys = request.get("keys")
                if (not isinstance(keys,list) or not keys or len(keys)>len(settings.SCHEMA)
                        or not all(isinstance(k,str) and k in row.get("preferences",{}) for k in keys)
                        or len(set(keys))!=len(keys) or request.get("sha256")!=row["result"]["sha256"]
                        or request.get("revision")!=listing["limits"]["revision"]):
                    raise ValueError("Check this archive and select changed preferences from the current revision.")
        path = Path(listing["folder"])/name
        args = [PS,"-NoProfile","-NonInteractive","-File",str(root/"Backup.ps1"),"-Path",str(path)]
        options = dict(capture_output=True,check=True,timeout=45,creationflags=subprocess.CREATE_NO_WINDOW)
        if create:
            try:
                remaining = listing["limits"]["values"]["backupMiB"]*1024**2-listing["size"]+sum(r["size"] for r in replace)
                target = ["-RecoveryId",disk["id"]] if disk else []
                subprocess.run([*args,"-MaxBytes",str(remaining),*target],**options)
            except (OSError,subprocess.SubprocessError):
                if disk:
                    raise ValueError("Cannot confirm backup creation. Refresh the recovery disk and check the file before retrying.") from None
                raise ValueError("Backup failed. Check available space and the installation folder.") from None
        info = path.stat()
        if info.st_size > 129*1024**2 or path.resolve(strict=True) != path:
            raise ValueError("Unsupported archive size or location")
        try:
            started = time.monotonic()
            reply = subprocess.run([*args,"-VerifyOnly","-AsJson"],**options)
            result = json.loads(reply.stdout)
            check_archive_digest(path,result["sha256"])
            result["startup"]["checkMs"] = round((time.monotonic()-started)*1000)
            result["startup"]["release"] = root.name
        except (OSError,subprocess.SubprocessError,ValueError,KeyError):
            result = dict(failed=True)
        if preview:
            startup = result.get("startup",{})
            if (result.get("sha256")!=request["sha256"] or startup.get("status")!="Passed" or
                    any(startup.get("preferences",{}).get(k)!=row["preferences"][k]["saved"] for k in keys)):
                raise ValueError("Archive verification changed. Check it again.")
            values = settings.read(db)["values"]
            values.update({k:startup["preferences"][k] for k in keys})
            source = dict(name=name,sha256=result["sha256"],revision=result["revision"])
            if disk:
                source.update(disk=disk["id"],folder=disk["folder"])
            return settings.preview(db,dict(revision=request["revision"],values=values),archive=source)
        key = disk["id"]+"/"+name if disk else name
        if action=="store":
            result["fingerprint"] = request["fingerprint"]
        elif not create:
            prior = row.get("result",{})
            if prior.get("fingerprint") and result.get("sha256") and prior.get("sha256")==result["sha256"]:
                result.update({k:prior[k] for k in ("fingerprint","replaced","rotationComplete") if k in prior})
        removed = []
        if (replace and result.get("startup",{}).get("status")=="Passed" and result.get("marks") and
                all(result["marks"].values()) and digest(result["marks"])==plan["settings"]):
            try:
                if disk:
                    recovery_disk(root,disk["id"])
                check_archive_digest(path,result["sha256"])
                for old in replace:
                    previous = path.parent/old["name"]
                    check_archive_digest(previous,old["sha256"])
                    previous.unlink()
                    removed.append(old["name"])
            except (ValueError,OSError):
                pass
        if replace:
            result.update(replaced=removed,rotationComplete=len(removed)==len(replace))
        with db:
            prefix = disk["id"]+"/" if disk else ""
            db.executemany("DELETE FROM archive_checks WHERE name=?",[(prefix+n,) for n in removed])
            db.execute("INSERT OR REPLACE INTO archive_checks VALUES(?,?,?,?,?)",
                       (key,info.st_mtime_ns,info.st_size,time.time(),json.dumps(result)))
            db.execute("""DELETE FROM archive_checks WHERE name IN
                (SELECT name FROM archive_checks ORDER BY checked DESC LIMIT -1 OFFSET ?)""",(ARCHIVE_MAX,))
        return dict(name=name,failed=bool(result.get("failed")),sha256=result.get("sha256"),
                    **{k:result[k] for k in ("fingerprint","replaced","rotationComplete") if k in result},
                    startup=result.get("startup",{}).get("status"))
    finally:
        control.LOCK.release()


def endpoint_checks(sources):
    docker = sources.get("Docker",{})
    if docker.get("error") or docker.get("pending"):
        return {}
    endpoints = {}
    for name,project,port,source,images in (
        ("awac-gateway","local-ai/awac-gateway",11434,"Ollama",(compose.RELAY_BASE,compose.RELAY_PROBED)),
        ("local-pocketrisu","pocketrisu/pocketrisu",6001,"AWAC",compose.POCKETRISU_IMAGES)):
        matches = [(uid,n) for uid,n in docker.get("nodes",{}).items() if n["kind"]=="container" and n["name"]==name]
        if len(matches)!=1:
            continue
        uid,node = matches[0]
        if node["state"]!="running" or node.get("privileged") is not False:
            continue
        edges = docker["edges"]
        if ([e["a"] for e in edges if e["relation"]=="instantiated by" and e["b"]==uid]!=["compose:"+project]
                or [e["b"] for e in edges if e["relation"]=="uses image" and e["a"]==uid] not in (["image:"+image] for image in images)
                or [e["b"] for e in edges if e["relation"]=="publishes" and e["a"]==uid
                    and e["internal"]==f"{port}/tcp"]!=[f"port:[127.0.0.1]:{port}/tcp"]):
            continue
        data = sources.get(source,{})
        observed = data.get("observed")
        status,detail = "Unknown",source+" observation unavailable"
        if observed and not data.get("error") and not data.get("pending"):
            try:
                started = datetime.fromisoformat(node["started"]).timestamp()
            except (KeyError,TypeError,ValueError,OverflowError,OSError):
                started = observed
            # AWAC's HTTP sample may predate the telemetry read by up to 45 seconds.
            if observed-started <= (45 if source=="AWAC" else 0):
                detail = "Waiting for a post-start sample"
            elif source=="Ollama":
                if any(n["kind"]=="model" for n in data["nodes"].values()):
                    status,detail = "Passed","Catalog and residency APIs responded"
            else:
                online = data["nodes"].get("controller:AWAC",{}).get("pocketRisuOnline")
                if type(online) is bool:
                    status,detail = ("Passed","HTTP responder online") if online else ("Review","HTTP readiness not confirmed")
        endpoints[uid] = dict(name=name,source=source,status=status,detail=detail,observed=observed)
        if not node.get("health"):
            endpoints[uid]["probeTarget"] = "compose/"+project
    return endpoints


def dns_binding(docker, address):
    ids = [uid for uid,node in docker.get("nodes",{}).items()
           if node["kind"]=="container" and node["name"]=="private-coredns"]
    if len(ids)!=1 or docker.get("error") or docker.get("pending"):
        return None
    uid, = ids
    node = docker["nodes"][uid]
    edges = docker["edges"]
    if (node.get("privileged") is not False or node["state"]!="running" or node.get("health")!="healthy"
            or [e["a"] for e in edges if e["b"]==uid and e["relation"]=="instantiated by"]!=["compose:private-dns/coredns"]
            or [e["b"] for e in edges if e["a"]==uid and e["relation"]=="uses image"]!=
               ["image:sha256:72ac66121c747b7cb5fc9034e7f3e93454a01094630f54e3b08e972ce937802d"]
            or [(e["b"],e["writable"]) for e in edges if e["a"]==uid and e["relation"]=="mounts"
                and e["destination"]=="/Corefile"]!=[("bind:"+str(network.COREFILE),False)]):
        return None
    for protocol in ("tcp","udp"):
        port = f"port:[{address}]:53/{protocol}"
        if [(e["a"],e["internal"]) for e in edges if e["relation"]=="publishes" and e["b"]==port]!=[(uid,"53/"+protocol)]:
            return None
    return [uid,node["started"],node["restarts"]]


def review_dns(request, *, tracking=False):
    if set(request)!={"uid","sha256","ttl"} or not isinstance(request["uid"],str):
        raise ValueError("Select one DNS template")
    text,digest = network.read_config(network.COREFILE)
    if request["sha256"]!=digest:
        raise ValueError("Corefile changed. Refresh inventory and review again.")
    uid = request["uid"]
    if tracking:
        dns,positions = network.ttl_layout(text,digest)
        node = dns["nodes"].get(uid)
        if not node or type(request["ttl"]) is not int or request["ttl"]!=node["ttl"]:
            raise ValueError("Refresh the observed DNS TTL before tracking.")
        result = dict(zone=node["name"],before=node["ttl"],after=node["ttl"],line=positions[uid]+1,
                      sha256=digest,proposedSha256=digest,routes=[],skipped=0)
    else:
        dns,result = network.ttl_patch(text,digest,uid,request["ttl"])
    if not LOCK.acquire(blocking=False):
        raise ValueError("Verification is already running")
    try:
        docker = graph("Docker",PROBES["Docker"]())
        checks = dns_checks({"Docker":docker,"DNS":dns},probe=True)
        for check in checks.values():
            if check["status"]!="Passed":
                raise ValueError(check["name"]+" · "+check["detail"])
        proxy = dict(nodes={},skipped=0) if tracking else network.proxies()
        result["routes"] = sorted(n["name"] for n in proxy["nodes"].values() if n["kind"]=="proxy"
                                  and "dns:*."+n["name"].partition(".")[2]==uid)
        result["skipped"] = proxy["skipped"]
        result["checked"] = checks[uid]["observed"]
        result["binding"] = checks[uid]["fingerprint"]
        result["answers"] = checks[uid]["answers"]
        if network.read_config(network.COREFILE)[1]!=digest:
            raise ValueError("Corefile changed during review")
        return result
    finally:
        LOCK.release()


VHDX_SCRIPT = discovery.VHDX_LOG.with_name("Maintain-Docker.ps1")
VHDX_ORIGINAL = "dc49a1898824763d677995cb4fbf8c7221b0dc58fd657ee51e984bc0e707a03c"
VHDX_CURRENT = "b0c110b71f5eba41bd5715ef15c48e7a31009515c255cfa64b66d8925656d828"
VHDX_REPAIRED = "70cd58d53cc139933a308650703505fbf70c0e25c3b203c6c05394b80dc95187"


def cleanup_coordinator(nodes):
    check = nodes.get("task:"+discovery.VHDX_TASK,{}).get("cleanupCheck")
    if check is None:
        return
    try:
        stamp = network.read_config(VHDX_SCRIPT)[1]
        check["coordinator"] = {VHDX_ORIGINAL:"Original",VHDX_REPAIRED:"Repaired",VHDX_CURRENT:"Current"}.get(stamp,"Changed")
    except (OSError,ValueError):
        check["coordinator"] = "Unavailable"


def vhdx_plan(db,restore=False):
    target = "maintenance/vhdx"
    last = control.latest(db,target)
    control.check_recovery(last,"set")
    before,after = (VHDX_REPAIRED,VHDX_ORIGINAL) if restore else (VHDX_ORIGINAL,VHDX_REPAIRED)
    args = [PS,"-NoProfile","-NonInteractive","-File",str(Path(__file__).with_name("Review-VhdxDrain.ps1")),"-Review"]
    try:
        text,stamp = network.read_config(VHDX_SCRIPT)
        if stamp!=before:
            raise ValueError
        report = json.loads(subprocess.run(args+(["-Restore"] if restore else []),check=True,timeout=20,
                            capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW).stdout)
        if restore:
            if not last or last[2]!="Verified":
                raise ValueError
            candidate = bytes.fromhex(control.protect_token(json.loads(last[1])["recovery"],decrypt=True))
        else:
            candidate = base64.b64decode(report["Candidate"],validate=True)
        if hashlib.sha256(candidate).hexdigest()!=after:
            raise ValueError
    except (OSError,ValueError,KeyError,subprocess.SubprocessError):
        raise ValueError("Check the Docker cleanup scripts and task. Repair needs the reviewed versions, a verified Desktop host and an idle cleanup task at least 15 minutes from launch.") from None
    modes = ("Root task names","Grouped tasks and both HEVC drain paths")
    plan = dict(scope="vhdx",target=target,name="Docker cleanup",action="restore" if restore else "set",
                key="Maintenance checks",before=modes[int(restore)],after=modes[int(not restore)],nextRun=report["Next"],
                sha256=before,proposedSha256=after,version=last[0] if last else 0)
    return plan,text.encode("utf8"),candidate


def vhdx_preview(db,request,restore=False):
    if request!={}:
        raise ValueError("The Docker cleanup repair has no editable inputs.")
    plan = vhdx_plan(db,restore)[0]
    plan.update(expires=int(time.time())+300,nonce=secrets.token_hex(12))
    return dict(plan=plan,fingerprint=settings.sign({"vhdx":plan}))


WINGET_TARGET = "maintenance/winget"


def worker_review(expires,rollback="",approve=""):
    args = [PS,"-NoProfile","-NonInteractive","-File",str(Path(__file__).with_name("Review-WinGetScope.ps1")),
            "-AsJson","-Expires",datetime.fromtimestamp(expires,timezone.utc).isoformat()]
    if rollback:
        args.extend(["-Rollback",rollback])
    if approve:
        args.extend(["-Approve",approve])
    try:
        reply = subprocess.run(args,check=True,timeout=20,capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
        if not approve:
            return json.loads(reply.stdout)
        if reply.stdout.strip()!=b"File verified":
            raise ValueError("Worker verification failed.")
    except (OSError,subprocess.SubprocessError,ValueError):
        raise ValueError("Check the Updates task, worker and launcher. Repair requires the reviewed versions and an idle task.") from None


def winget_preview(db,request,restore=None):
    if request!={}:
        raise ValueError("The Updates repair has no editable inputs.")
    last = control.latest(db,WINGET_TARGET)
    control.check_recovery(last,"set")
    rollback = restore["workerFingerprint"] if restore else ""
    expires = int(time.time())+300
    review = worker_review(expires,rollback)
    before,after = "Elevated worker","Standard user"
    if restore:
        if review["Before"]!=restore["proposedSha256"] or review["After"]!=restore["sha256"]:
            raise ValueError("The worker no longer matches this receipt.")
        before,after = after,before
    plan = dict(scope="winget",target=WINGET_TARGET,name="Updates",action="restore" if restore else "set",
                key="User portable upgrades",before=before,after=after,sha256=review["Before"],
                proposedSha256=review["After"],workerFingerprint=review["Fingerprint"],rollbackId=rollback,
                version=last[0] if last else 0,expires=expires,nonce=secrets.token_hex(12))
    return dict(plan=plan,fingerprint=settings.sign({"winget":plan}))


def winget_apply(db,request):
    plan,fp = request.get("plan"),request.get("fingerprint")
    if (not isinstance(plan,dict) or not isinstance(fp,str) or request.get("confirm")!="Updates"
            or not secrets.compare_digest(fp,settings.sign({"winget":plan})) or plan["expires"]<=time.time()):
        raise ValueError("Invalid or expired Updates approval.")
    if not control.LOCK.acquire(blocking=False):
        raise ValueError("Another change is being verified")
    try:
        last = control.latest(db,WINGET_TARGET)
        control.check_recovery(last,"set")
        if (last[0] if last else 0)!=plan["version"] or worker_review(plan["expires"],plan["rollbackId"])["Fingerprint"]!=plan["workerFingerprint"]:
            raise ValueError("The Updates worker changed. Preview again.")
        with db:
            change = db.execute("""INSERT INTO control_changes(target,approved,fingerprint,plan,actor,outcome)
                VALUES(?,?,?,?,?,'Pending')""",(WINGET_TARGET,time.time(),fp,json.dumps(plan),os.getlogin())).lastrowid
        outcome = "Recovery required"
        try:
            worker_review(plan["expires"],plan["rollbackId"],plan["workerFingerprint"])
            outcome = "Verified"
        except ValueError:
            try:
                path = Path(os.environ["LOCALAPPDATA"])/"ShahmMaintenance"/"MaintenanceWorker.ps1"
                if hashlib.sha256(path.read_bytes()).hexdigest().upper()==plan["sha256"]:
                    outcome = "Unchanged"
            except OSError:
                pass
        control.finish(db,change,outcome)
        return dict(id=change,target=WINGET_TARGET,fingerprint=fp,outcome=outcome)
    finally:
        control.LOCK.release()


TASK_AGE_LIMITS = {
    87: (r"\HomeLab\Services\Nextcloud\BackupOriginals",(1440,2160,2880,4320,5760)),
    88: (r"\HomeLab\Services\PhotoPrism\BackupSnapshot",(1440,2160,2880,4320,5760)),
    89: (r"\HomeLab\Docker\Maintenance\CompactVirtualDisk",(44640,46080,50400,57600,66000)),
    90: (r"\HomeLab\Docker\Networking\RecoverNetwork",(15,30,60,120,180)),
    93: (r"\HomeLab\Docker\Networking\RecoverNetwork",(15,30,60,120,180)),
    94: (r"\HomeLab\Docker\Maintenance\CompactVirtualDisk",(44640,46080,50400,57600,66000)),
    96: (r"\HomeLab\Docker\WUD\VerifyScanFreshness",(20,30,60,120,180,360,720,1440)),
    97: (r"\HomeLab\Services\Nextcloud\MaintainLifecycle",(720,1440,2160,2880,4320)),
}
COLLECTOR_SHA256 = "7cc7db2d868f3ebe9958dc42eec84b880d6e4812b8497cb789e1cea31431a8f1"


PRE_ARTEX_GUARD_SHA256 = "cacf00a1ec227c062a97d3adbf1f737de3ed22931dab8c52bccd2997c7fb2e46"
GUARD_SHA256 = "5c3034432b0e2c33681b8d8f31b3c48347b660b0fc08f8dd3d95113591e07c75"
GUARD_SCRIPT = discovery.PUSH_CONFIG.with_name("Collect-KumaHealth.ps1")
GUARD_BLOCK = r"""
# A Visualizer network must be owned by the same Compose project as every member.
$hvLabels = $c.Config.Labels
$hvOwner = $hvLabels.'io.homelab.visualizer.owner'
$hvProject = $hvLabels.'com.docker.compose.project'
if ($null -ne $hvOwner -or $hvProject -clike 'hv-*') {
    $verifiedContainerCount++
    try {
        $hvService = $hvLabels.'com.docker.compose.service'
        $hvName = $hvProject + '_default'
        $hvNetworks = @($c.NetworkSettings.Networks.PSObject.Properties)
        if ([string]$hvOwner -cnotmatch '^[a-f0-9]{32}$' -or $hvProject -cnotmatch '^hv-[a-z][a-z0-9-]{0,31}$' -or
            [string]$hvService -cnotmatch '^[a-z][a-z0-9-]{0,31}$' -or $wudKuma91ContainerName -cne "$hvProject-$hvService-1" -or
            $hvNetworks.Count -ne 1 -or $hvNetworks[0].Name -cne $hvName -or
            $c.HostConfig.NetworkMode -cne $hvName -or $c.HostConfig.Privileged -ne $false -or
            $c.HostConfig.ReadonlyRootfs -ne $true -or 'ALL' -notin $c.HostConfig.CapDrop -or
            $c.Config.Image -cne $c.Image -or $c.Image -cnotmatch '^sha256:[0-9a-f]{64}$') { throw 'Container drift' }
        $hvId = $hvNetworks[0].Value.NetworkID
        if ([string]$hvId -cnotmatch '^[a-f0-9]{64}$') { throw 'Invalid network ID' }
        if (-not $hvInspected.ContainsKey($hvId)) {
            $hvJson = docker network inspect $hvId 2>$null
            if ($LASTEXITCODE -ne 0) { throw 'Network unavailable' }
            $hvInspected[$hvId] = @((($hvJson -join "`n") | ConvertFrom-Json))[0]
        }
        $hvNet = $hvInspected[$hvId]
        if ($hvNet.Id -cne $hvId -or $hvNet.Name -cne $hvName -or $hvNet.Driver -cne 'bridge' -or
            $hvNet.Labels.'io.homelab.visualizer.owner' -cne $hvOwner -or
            $hvNet.Labels.'com.docker.compose.project' -cne $hvProject -or
            $hvNet.Labels.'com.docker.compose.network' -cne 'default' -or
            $c.Id -cnotin $hvNet.Containers.PSObject.Properties.Name) { throw 'Network drift' }
        $hvPublished = $false
        foreach ($hvMember in $hvNet.Containers.PSObject.Properties) {
            $hvPeer = $containers[$hvMember.Value.Name]
            if ($hvPeer.Id -cne $hvMember.Name -or $hvPeer.Config.Labels.'io.homelab.visualizer.owner' -cne $hvOwner -or
                $hvPeer.Config.Labels.'com.docker.compose.project' -cne $hvProject) { throw 'Unexpected member' }
        }
        foreach ($hvPeer in $containers.Values) {
            if ($hvPeer.Config.Labels.'com.docker.compose.project' -cne $hvProject) { continue }
            if ($hvPeer.Config.Labels.'io.homelab.visualizer.owner' -cne $hvOwner) { throw 'Foreign project member' }
            foreach ($hvPort in $hvPeer.HostConfig.PortBindings.PSObject.Properties) {
                foreach ($hvBinding in $hvPort.Value) {
                    if ($hvBinding.HostIp -cne '127.0.0.1') { throw 'Unexpected binding' }
                    $hvPublished = $true
                }
            }
        }
        if ($hvNet.Internal -ne (-not $hvPublished)) { throw 'Isolation changed' }
    } catch {
        $missing += "$wudKuma91ContainerName (Visualizer network drift)"
    }
    continue
}
# ARTEX uses project bridges, never the shared network.
if ($hvProject -eq 'artex' -or $wudKuma91ContainerName -like 'artex-*') {
    $verifiedContainerCount++
    try {
        $service = $hvLabels.'com.docker.compose.service'
        $layout = @{
            'artex' = @('artex_default','artex_runner-net','capture-net')
            'artex-runner' = @('artex_runner-net')
            'postgres' = @('artex_default')
        }
        if ($hvProject -cne 'artex' -or $service -cnotin $layout.Keys -or
            $wudKuma91ContainerName -cne "artex-$service-1" -or $c.HostConfig.Privileged -ne $false) { throw 'Service drift' }
        $links = @($c.NetworkSettings.Networks.PSObject.Properties)
        if ($links.Count -ne $layout[$service].Count) { throw 'Network count changed' }
        foreach ($link in $links) {
            $artexNetworkId = $link.Value.NetworkID
            if ($link.Name -cnotin $layout[$service] -or $artexNetworkId -cnotmatch '^[a-f0-9]{64}$') { throw 'Unexpected bridge' }
            if (-not $hvInspected.ContainsKey($artexNetworkId)) {
                $artexJson = docker network inspect $artexNetworkId 2>$null
                if ($LASTEXITCODE -ne 0) { throw 'Bridge unavailable' }
                $hvInspected[$artexNetworkId] = @(($artexJson -join "`n") | ConvertFrom-Json)[0]
            }
            $bridge = $hvInspected[$artexNetworkId]
            if ($bridge.Id -cne $artexNetworkId -or $bridge.Name -cne $link.Name -or $bridge.Driver -cne 'bridge' -or
                $bridge.Internal -ne ($link.Name -ne 'artex_default') -or
                $bridge.Labels.'com.docker.compose.project' -cne 'artex' -or
                $bridge.Labels.'com.docker.compose.network' -cne ($link.Name -creplace '^artex_', '') -or
                $c.Id -cnotin $bridge.Containers.PSObject.Properties.Name) { throw 'Bridge drift' }
            foreach ($member in $bridge.Containers.PSObject.Properties) {
                $peer = $containers[$member.Value.Name]
                $peerService = $peer.Config.Labels.'com.docker.compose.service'
                if ($peer.Id -cne $member.Name -or $peer.Config.Labels.'com.docker.compose.project' -cne 'artex' -or
                    $link.Name -cnotin $layout[$peerService]) { throw 'Unexpected peer' }
            }
        }
        foreach ($port in $c.HostConfig.PortBindings.PSObject.Properties) {
            foreach ($binding in $port.Value) {
                if ($service -cne 'artex' -or $port.Name -cnotin @('8787/tcp','8788/tcp') -or
                    $binding.HostIp -cne '127.0.0.1' -or "$($binding.HostPort)/tcp" -cne $port.Name) { throw 'Port drift' }
            }
        }
    } catch {
        $missing += "$wudKuma91ContainerName (ARTEX isolation drift)"
    }
    continue
}
"""


def guard_candidate(text):
    marker = " "*36+"# AWAC disposable context benchmark:"
    init = " "*32+"$verifiedContainerCount = 0\n"
    block = "".join(" "*36+line+"\n" for line in GUARD_BLOCK.strip().splitlines())
    return text.replace(init,init+" "*32+"$hvInspected = @{}\n").replace(marker,block+marker).encode()


def guard_status():
    try:
        stamp = network.read_config(GUARD_SCRIPT)[1]
    except (OSError,ValueError):
        return "Unavailable"
    # Display-only fingerprints. The repair and task-age actions have separate approvals.
    return {
        COLLECTOR_SHA256:"Shared only", PRE_ARTEX_GUARD_SHA256:"Stack isolation",
        GUARD_SHA256:"Stack isolation",
        "cf0ea224076edb69544681621ba20d62133990959ff62b862d9ada3e62c7ffff":"OpenCode path pending",
        "422a7b741e5b55279f79c5662e5498cfe33b3e21a4c786fbc93ba6931148cfbf":"OpenCode path pending",
        "f702d0c3b046354a0a0a99905960c2d12978f9bceffad850436794d665376afa":"Stack isolation",
    }.get(stamp,"Changed")


def guard_plan(db,restore=False):
    target = "maintenance/guard"
    last = control.latest(db,target)
    control.check_recovery(last,"set")
    text,stamp = network.read_config(GUARD_SCRIPT)
    before,after = (GUARD_SHA256,COLLECTOR_SHA256) if restore else (COLLECTOR_SHA256,GUARD_SHA256)
    if restore and stamp==PRE_ARTEX_GUARD_SHA256:
        before = stamp
    if stamp!=before or GUARD_SCRIPT.stat().st_nlink!=1:
        raise ValueError("Check the collector version. Only the reviewed Shared Network Guard can be changed.")
    if restore:
        if not last or last[2]!="Verified":
            raise ValueError("The original collector backup is unavailable.")
        candidate = zlib.decompress(bytes.fromhex(control.protect_token(json.loads(last[1])["recovery"],decrypt=True)))
    else:
        candidate = guard_candidate(text)
    if hashlib.sha256(candidate).hexdigest()!=after:
        raise ValueError("Collector verification failed.")
    modes = ("Shared network required","Verify managed stack isolation")
    plan = dict(scope="guard",target=target,name="Network guard",action="restore" if restore else "set",
                key="Managed stacks",before=modes[int(restore)],after=modes[int(not restore)],
                sha256=before,proposedSha256=after,version=last[0] if last else 0)
    return plan,text.encode(),candidate


def guard_preview(db,request,restore=False):
    if request!={}:
        raise ValueError("The network guard repair has no editable inputs.")
    plan = guard_plan(db,restore)[0]
    plan.update(expires=int(time.time())+300,nonce=secrets.token_hex(12))
    return dict(plan=plan,fingerprint=settings.sign({"guard":plan}))


def taskage_layout():
    path = discovery.PUSH_CONFIG
    if network.read_config(path.with_name("Collect-KumaHealth.ps1"))[1] not in (COLLECTOR_SHA256,PRE_ARTEX_GUARD_SHA256,GUARD_SHA256):
        raise ValueError("Kuma collector changed.")
    text,stamp = network.read_config(path)
    data = json.loads(text)
    items = data.get("monitors") if isinstance(data,dict) else None
    spans = list(re.finditer(r'(?m)^      "max_age_hours": ([0-9]+(?:\.[0-9]+)?),\r?$',text))
    if not isinstance(items,list) or len(items)!=len(spans):
        raise ValueError("Unsupported collector layout.")
    limits,seen = {},set()
    for item,match in zip(items,spans):
        mid = item.get("monitor_id") if isinstance(item,dict) else None
        if type(mid) is not int or mid in seen:
            raise ValueError("Ambiguous collector registration.")
        seen.add(mid)
        if mid not in TASK_AGE_LIMITS or item.get("kind")!="task":
            continue
        task,choices = TASK_AGE_LIMITS[mid]
        for minutes in choices:
            if (item.get("target")==task and match[1]==str(minutes/60).removesuffix(".0")
                    and item.get("max_age_hours")==minutes/60):
                limits["monitor:"+str(mid)] = (mid,minutes,match,item)
    return limits,text,stamp,data


def taskage_binding(mid):
    batch = discovery.kuma(latest_only=True,bindings=True)
    if batch["pushBindings"].get(mid)!=network.push_key("task",TASK_AGE_LIMITS[mid][0]):
        raise ValueError("Kuma registration changed.")
    for row in batch["rows"]:
        if row["id"]==mid and row["type"]=="push":
            return row["name"]
    raise ValueError("Kuma push monitor unavailable.")


def file_tracking(db,last,plan):
    if plan["action"] not in ("adopt","external") or plan["before"]!=plan["after"]:
        raise ValueError("Review the current file values before changing tracking.")
    control.review_tracking(db,plan,last)
    return plan,None,None


def taskage_plan(db,request):
    uid = request.get("uid")
    limits,text,stamp,data = taskage_layout()
    if not isinstance(uid,str) or uid not in limits:
        raise ValueError("Unsupported collector task.")
    mid,minutes,match,item = limits[uid]
    target = "taskage/"+uid
    last = control.latest(db,target)
    request = request.copy()
    action = request.pop("action","set")
    control.check_recovery(last,action)
    version = last[0] if last else 0
    after = request.get("values")
    if request!=dict(uid=uid,version=version,sha256=stamp,values=after):
        raise ValueError("Collector settings changed. Refresh and preview again.")
    value = after.get("maxAgeMinutes") if isinstance(after,dict) else None
    if action!="set" and type(value) is int:
        return file_tracking(db,last,dict(target=target,scope="taskage",action=action,uid=uid,name=taskage_binding(mid),
                                          version=version,before=dict(maxAgeMinutes=minutes),after=after,sha256=stamp))
    if type(value) is not int or value not in TASK_AGE_LIMITS[mid][1] or value==minutes or len(after)!=1:
        raise ValueError("Choose a different supported task age.")
    encoding = "utf-8" if hashlib.sha256(text.encode()).hexdigest()==stamp else "utf-8-sig"
    original = text.encode(encoding)
    hours = str(value/60).removesuffix(".0")
    candidate = (text[:match.start(1)]+hours+text[match.end(1):]).encode(encoding)
    item["max_age_hours"] = value/60
    if hashlib.sha256(original).hexdigest()!=stamp or len(candidate)>262144 or json.loads(candidate)!=data:
        raise ValueError("Cannot safely change this task age.")
    plan = dict(target=target,scope="taskage",action="set",uid=uid,name=taskage_binding(mid),version=version,
                before=dict(maxAgeMinutes=minutes),after=after,sha256=stamp,proposedSha256=hashlib.sha256(candidate).hexdigest())
    return plan,original,candidate


def taskage_preview(db,request):
    plan = taskage_plan(db,request)[0]
    plan.update(expires=int(time.time())+300,nonce=secrets.token_hex(12))
    return dict(plan=plan,fingerprint=settings.sign({"taskage":plan}))


WSL_CONFIG = Path.home()/".wslconfig"
WSL_TARGET = "wsl/resources"
WSL_CHOICES = {"processors":["Default"]+[str(n) for n in range(1,(os.cpu_count() or 1)+1)],
               "memory":[f"{n}GB" for n in range(2,33)],
               "swap":[f"{n}GB" for n in range(17)],
               "autoMemoryReclaim":["disabled","gradual","dropCache"]}


def wsl_layout(text):
    section,seen,positions,values = "",set(),{},{}
    insert = None
    lines = text.splitlines(keepends=True)
    for i,line in enumerate(lines):
        item = line.partition("#")[0].strip()
        if not item or item.startswith(";"):
            continue
        if re.fullmatch(r"\[[\w.-]+\]",item):
            section = item.lower()
            if section in seen:
                raise ValueError("Duplicate WSL section")
            seen.add(section)
            if section=="[wsl2]" and line.endswith("\n"):
                insert = i+1
            continue
        match = re.fullmatch(r"[ \t]*([\w.-]+)[ \t]*=[ \t]*([^#\r\n]*?)[ \t]*(?:#[^\r\n]*)?\r?\n?",line)
        if not match or not section:
            raise ValueError("Unsupported WSL syntax")
        for key,choices in WSL_CHOICES.items():
            if match[1].lower()!=key.lower():
                continue
            expected = "[experimental]" if key=="autoMemoryReclaim" else "[wsl2]"
            if section!=expected or key in positions or match[2] not in choices or match[2]=="Default":
                raise ValueError("Unsupported or duplicate WSL resource setting")
            positions[key] = (i,*match.span(2))
            values[key] = match[2]
    if insert is not None and "processors" not in values:
        values["processors"] = "Default"
        positions["processors"] = (insert,None,None)
    if not values:
        raise ValueError("No supported resource limits")
    return values,lines,positions


def wsl_plan(db,request):
    last = control.latest(db,WSL_TARGET)
    request = request.copy()
    action = request.pop("action","set")
    control.check_recovery(last,action)
    text,stamp = network.read_config(WSL_CONFIG)
    version = last[0] if last else 0
    before,lines,positions = wsl_layout(text)
    after = request.get("values")
    if request!=dict(version=version,sha256=stamp,values=after):
        raise ValueError("WSL settings changed. Refresh and preview again.")
    if action!="set":
        return file_tracking(db,last,dict(target=WSL_TARGET,scope="wsl",action=action,version=version,
                                          before=before,after=after,sha256=stamp,path=str(WSL_CONFIG)))
    tracked = control.tracked_plan(db,WSL_TARGET)
    if isinstance(after,dict) and before.get("processors")=="Default" and "processors" not in after:
        after = dict(after,processors="Default")
    if tracked and tracked["after"].keys()-{"processors"}!=before.keys()-{"processors"}:
        raise ValueError("WSL resource keys changed. Adopt the current settings or stop tracking before editing.")
    if (not isinstance(after,dict) or after.keys()!=before.keys() or after==before or
            any(v not in WSL_CHOICES[k] for k,v in after.items())):
        raise ValueError("Choose a different supported WSL resource setting.")
    for key,(i,start,end) in positions.items():
        if start is None:
            continue
        if key=="processors" and after[key]=="Default":
            if "#" in lines[i]:
                raise ValueError("Keep the commented processor entry or edit it in .wslconfig.")
            lines[i] = ""
        else:
            lines[i] = lines[i][:start]+after[key]+lines[i][end:]
    if before.get("processors")=="Default" and after["processors"]!="Default":
        index = positions["processors"][0]
        newline = "\r\n" if lines[index-1].endswith("\r\n") else "\n"
        lines.insert(index,"processors="+after["processors"]+newline)
    if wsl_layout("".join(lines))[0]!=after:
        raise ValueError("Cannot preserve the WSL section layout.")
    encoding = "utf-8" if hashlib.sha256(text.encode()).hexdigest()==stamp else "utf-8-sig"
    original = text.encode(encoding)
    candidate = "".join(lines).encode(encoding)
    prior = json.loads(last[1]) if last and last[2]=="Verified" else {}
    if (prior.get("proposedSha256")==stamp and prior.get("before")==after and prior.get("recovery")
            and before.get("processors")=="Default" and after.get("processors","Default")!="Default"):
        # Restore the exact position, casing and spacing of a removed processor entry.
        candidate = bytes.fromhex(control.protect_token(prior["recovery"],decrypt=True))
        if hashlib.sha256(candidate).hexdigest()!=prior["sha256"] or wsl_layout(candidate.decode("utf-8-sig"))[0]!=after:
            raise ValueError("WSL backup does not match the requested configuration.")
    if hashlib.sha256(original).hexdigest()!=stamp or max(len(original),len(candidate))>16383:
        raise ValueError("Cannot safely back up this WSL configuration.")
    plan = dict(target=WSL_TARGET,scope="wsl",action="set",version=version,before=before,after=after,
                sha256=stamp,proposedSha256=hashlib.sha256(candidate).hexdigest(),path=str(WSL_CONFIG))
    return plan,original,candidate


def wsl_preview(db,request):
    plan = wsl_plan(db,request)[0]
    plan.update(expires=int(time.time())+300,nonce=secrets.token_hex(12))
    return dict(plan=plan,fingerprint=settings.sign({"wsl":plan}))


def wsl_apply(db,request):
    return apply_config(db,request,"wsl",WSL_CONFIG)


def taskage_apply(db,request):
    return apply_config(db,request,"taskage",discovery.PUSH_CONFIG)


def apply_config(db,request,scope,path):
    plan,fp = request.get("plan"),request.get("fingerprint")
    if (not isinstance(plan,dict) or not isinstance(fp,str) or not secrets.compare_digest(fp,settings.sign({scope:plan}))
            or plan["expires"]<=time.time()):
        raise ValueError("Invalid or expired configuration approval")
    if not control.LOCK.acquire(blocking=False):
        raise ValueError("Another change is being verified")
    try:
        draft = dict(version=plan["version"],sha256=plan["sha256"],values=plan["after"],action=plan["action"])
        if scope=="guard":
            if request.get("confirm")!="Network guard":
                raise ValueError("Confirm the Shared Network Guard change.")
            checked,original,candidate = guard_plan(db,plan["action"]=="restore")
        elif scope=="vhdx":
            if request.get("confirm")!="Docker cleanup":
                raise ValueError("Confirm the Docker cleanup coordinator change.")
            checked,original,candidate = vhdx_plan(db,plan["action"]=="restore")
        elif scope=="wsl":
            checked,original,candidate = wsl_plan(db,draft)
        else:
            checked,original,candidate = taskage_plan(db,dict(draft,uid=plan["uid"]))
        if dict(checked,expires=plan["expires"],nonce=plan["nonce"])!=plan:
            raise ValueError("Configuration changed. Preview again.")
        receipt = plan
        if scope in ("wsl","vhdx","guard") and plan["action"]=="set":
            # The collector's hex encoding exceeds the SecureString length limit.
            backup = zlib.compress(original) if scope=="guard" else original
            sealed = control.protect_token(backup.hex())
            if bytes.fromhex(control.protect_token(sealed,decrypt=True))!=backup:
                raise ValueError("Configuration backup verification failed.")
            receipt = dict(plan,recovery=sealed)
        # Collector receipts retain only the reversible scalar and hashes, never push tokens.
        if time.time()>=plan["expires"]:
            raise ValueError("Configuration approval expired.")
        with db:
            change = db.execute("""INSERT INTO control_changes(target,approved,fingerprint,plan,actor,outcome)
                VALUES(?,?,?,?,?,'Pending')""",(plan["target"],time.time(),fp,json.dumps(receipt),os.getlogin())).lastrowid
            if "tracking" in plan:
                outcome = control.apply_tracking(db,plan,change)
                return dict(id=change,target=plan["target"],fingerprint=fp,outcome=outcome)
        outcome = "Recovery required"
        try:
            network.commit_config(path,plan["sha256"],candidate)
            text,stamp = network.read_config(path)
            if stamp==plan["proposedSha256"]:
                if scope in ("vhdx","guard"):
                    outcome = "Verified"
                elif scope=="wsl":
                    if wsl_layout(text)[0]==plan["after"]:
                        outcome = "Verified"
                else:
                    limits,_,stored,_ = taskage_layout()
                    mid,minutes,_,_ = limits[plan["uid"]]
                    if stored==stamp and minutes==plan["after"]["maxAgeMinutes"] and taskage_binding(mid)==plan["name"]:
                        outcome = "Verified"
        except (OSError,ValueError,KeyError,RuntimeError,subprocess.SubprocessError):
            pass
        if outcome!="Verified":
            try:
                stamp = network.read_config(path)[1]
                if stamp==plan["sha256"]:
                    outcome = "Unchanged"
                elif stamp==plan["proposedSha256"]:
                    network.commit_config(path,stamp,original)
                    if network.read_config(path)[1]==plan["sha256"]:
                        outcome = "Rolled back"
            except (OSError,ValueError):
                pass
        control.finish(db,change,outcome)
        return dict(id=change,target=plan["target"],fingerprint=fp,outcome=outcome)
    finally:
        control.LOCK.release()


DNS_TARGET = "dns/Corefile"


def dns_preview(db,request):
    last = control.latest(db,DNS_TARGET)
    request = request.copy()
    action = request.pop("action","set")
    if action not in ("set","adopt","external"):
        raise ValueError("Unknown DNS action")
    control.check_recovery(last,action)
    if last and last[2]=="Recovery required" and json.loads(last[1])["uid"]!=request.get("uid"):
        raise ValueError("Adopt the interrupted DNS zone first.")
    review = review_dns(request) if action=="set" else review_dns(request,tracking=True)
    if review["skipped"] or review["before"]>2147483647:
        raise ValueError("DNS deployment needs complete proxy coverage and a reversible TTL.")
    if action=="set":
        media.check_updates()
    plan = {key:review[key] for key in ("before","after","sha256","proposedSha256","binding","line")}
    plan.update(routeCount=len(review["routes"]),routesDigest=digest(review["routes"]))
    plan.update(target=DNS_TARGET,scope="dns",action=action,uid=request["uid"],name=review["zone"],
                key=review["zone"]+" TTL (s)",path=str(network.COREFILE),version=last[0] if last else 0,
                expires=int(time.time())+300,nonce=secrets.token_hex(12))
    control.review_tracking(db,plan,last)
    return dict(plan=plan,fingerprint=settings.sign({"dns":plan}))


def dns_reloaded(plan,expected):
    # Wait for CoreDNS's own 30 s reload cycle and 5 s jitter. Never restart the container.
    text,stamp = network.read_config(network.COREFILE)
    if stamp!=expected:
        return False
    dns = network.dns_templates(text,stamp)
    uid = plan["uid"]
    template = dns["nodes"][uid]
    deadline = time.monotonic()+39
    while time.monotonic()<deadline:
        try:
            if network.local_dns_answer(template,"UDP")["ttl"]==template["ttl"]:
                docker = graph("Docker",PROBES["Docker"]())
                binding = dns_binding(docker,template["address"])
                if not binding or digest([plan["sha256"],binding])!=plan["binding"]:
                    return False
                checks = dns_checks({"Docker":docker,"DNS":dns},probe=True)
                if all(c["status"]=="Passed" for c in checks.values()):
                    return network.read_config(network.COREFILE)[1]==expected
        except (OSError,ValueError):
            pass
        time.sleep(1)
    return False


def dns_apply(db,request):
    plan = request.get("plan")
    fingerprint = request.get("fingerprint")
    if (not isinstance(plan,dict) or not isinstance(fingerprint,str) or
            not secrets.compare_digest(fingerprint,settings.sign({"dns":plan})) or plan["expires"]<=time.time()):
        raise ValueError("Invalid or expired DNS approval")
    if not control.LOCK.acquire(blocking=False):
        raise ValueError("Another change is being verified")
    try:
        current = dns_preview(db,dict(action=plan["action"],uid=plan["uid"],sha256=plan["sha256"],ttl=plan["after"]))["plan"]
        if dict(current,expires=plan["expires"],nonce=plan["nonce"])!=plan:
            raise ValueError("DNS settings, routes or container changed. Preview again.")
        receipt = plan
        if "tracking" not in plan:
            text,stamp = network.read_config(network.COREFILE)
            original,candidate = network.ttl_patch(text,stamp,plan["uid"],plan["after"],include_bytes=True)
            if stamp!=plan["sha256"] or hashlib.sha256(candidate).hexdigest()!=plan["proposedSha256"]:
                raise ValueError("Corefile changed before approval")
            sealed = control.protect_token(original.hex())
            if bytes.fromhex(control.protect_token(sealed,decrypt=True))!=original:
                raise ValueError("DNS backup verification failed")
            receipt = dict(plan,recovery=sealed)
        with db:
            db.execute("BEGIN IMMEDIATE")
            if time.time()>=plan["expires"] or network.read_config(network.COREFILE)[1]!=plan["sha256"]:
                raise ValueError("DNS approval expired or Corefile changed")
            change = db.execute("""INSERT INTO control_changes(target,approved,fingerprint,plan,actor,outcome)
                VALUES(?,?,?,?,?,'Pending')""",(DNS_TARGET,time.time(),fingerprint,
                json.dumps(receipt),os.getlogin())).lastrowid
            if "tracking" in plan:
                outcome = control.apply_tracking(db,plan,change)
                return dict(id=change,target=DNS_TARGET,fingerprint=fingerprint,outcome=outcome)
        try:
            with maintenance.LOCKS["Coordinator"].open("rb"), maintenance.LOCKS["Managed update"].open("rb"):
                outcome = deploy_dns(plan,original,candidate)
        except OSError:
            outcome = "Unchanged"
        control.finish(db,change,outcome)
        return dict(id=change,target=DNS_TARGET,fingerprint=fingerprint,outcome=outcome)
    finally:
        control.LOCK.release()


def deploy_dns(plan,original,candidate):
    stamp = plan["sha256"]
    try:
        network.commit_config(network.COREFILE,stamp,candidate)
    except (OSError,ValueError):
        return "Unchanged"
    try:
        if dns_reloaded(plan,plan["proposedSha256"]):
            return "Verified"
    except (OSError,ValueError,KeyError,subprocess.SubprocessError):
        pass
    try:
        # The transaction checks the exact candidate under its write lock before restoring.
        network.commit_config(network.COREFILE,plan["proposedSha256"],original)
        if dns_reloaded(plan,stamp):
            return "Restored"
    except (OSError,ValueError,KeyError,subprocess.SubprocessError):
        pass
    return "Recovery required"


def dns_checks(sources, probe=False):
    checks = {}
    templates = sources.get("DNS",{}).get("nodes",{})
    if not templates or len(templates)>8:
        if probe:
            checks["DNS"] = dict(name="CoreDNS",source="DNS",status="Unknown",observed=time.time(),
                                 detail="Template inventory unavailable" if not templates else "Over eight templates")
        return checks
    for uid,node in templates.items():
        binding = dns_binding(sources.get("Docker",{}),node["address"])
        row = checks[uid] = dict(name=node["name"],source="DNS",status="Unknown",observed=None,
                                 ttl=node["ttl"],fingerprint=digest([node["sha256"],binding]),
                                 detail="Not checked in this run")
        if not probe:
            continue
        row["observed"] = time.time()
        if not binding:
            row["detail"] = "CoreDNS deployment unverified"
            continue
        results = row["answers"] = {}
        for protocol in ("UDP","TCP"):
            try:
                answer = network.local_dns_answer(node,protocol)
                matches = answer["addressMatches"] and answer["ttl"]==node["ttl"]
                results[protocol] = dict(answer,status="Passed" if matches else "Failed")
            except (ValueError,OSError):
                results[protocol] = dict(status="Unknown")
        states = {r["status"] for r in results.values()}
        row["status"] = "Failed" if "Failed" in states else "Unknown" if "Unknown" in states else "Passed"
        row["detail"] = (f"UDP and TCP match · TTL {node['ttl']} s" if row["status"]=="Passed" else
                         " · ".join(p+" "+r["status"].lower() for p,r in results.items()))
    return checks


def certificate_checks(sources):
    proxy = sources.get("Proxy",{})
    nodes = proxy.get("nodes",{})
    checks = {}
    for uid,route in nodes.items():
        if route["kind"]!="proxy" or not route["tls"]:
            continue
        leaf = nodes.get("certificate:"+str(route.get("certificate")),{})
        dates = leaf.get("state","unknown")
        matches = route.get("hostnameMatches")
        if matches is False:
            status,detail = "Failed","Hostname mismatch"
        elif dates in ("not yet valid","expired"):
            status,detail = "Failed","Certificate "+dates
        elif matches is not True or dates=="unknown":
            status,detail = "Unknown","Certificate check unavailable"
        elif dates=="expires within 30 days":
            status,detail = "Review","Expires within 30 days"
        else:
            status,detail = "Passed","Hostname and dates match"
        checks[uid] = dict(name=route["name"],source="Proxy",observed=proxy.get("observed"),
                           status=status,detail=detail,hostnameMatches=matches,expires=leaf.get("expires"),
                           validFrom=leaf.get("validFrom"),fingerprint=digest([route["sha256"],matches,leaf]))
    return checks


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
                # These fields are added after inspection and are absent from a direct Docker probe.
                derived = {"restartWindow","restartTarget","mappedRuntime","runtimeBlocker",
                           "stack","stackService","powerActions","powerBlocker"}
                identity = {k:v for k,v in node.items() if k not in derived}
            else:
                status = {"up":"Passed","down":"Failed"}.get(node["state"],"Unknown")
                detail = "Kuma heartbeat · "+node["state"]
                observed = node.get("heartbeat")
                identity = {k:node.get(k) for k in ("name","check","intervalSeconds","state","hostHash","protocol","port")}
            checks[uid] = dict(name=node["name"],source=source,status=status,detail=detail,
                               observed=observed,fingerprint=digest([uid,identity]))
    for uid,row in endpoint_checks(sources).items():
        checks["endpoint:"+uid] = dict(row,container=uid,
            fingerprint=digest([checks[uid]["fingerprint"],row["status"],row["detail"]]))
    checks.update(certificate_checks(sources))
    return checks


def check_contents(app,archive):
    name = app+".db"
    if archive.getinfo(name).file_size > 48*1024**2 or archive.getinfo("config.xml").file_size > 65536:
        return "Unknown","Database or configuration exceeds the in-memory check budget"
    try:
        config = archive.read("config.xml").decode("utf-8-sig")
        if "<!" in config or "\0" in config:
            return "Unknown","Unsupported configuration XML"
        root = XML.fromstring(config)
        if root.tag!="Config" or not len(root):
            return "Failed","Missing application configuration"
    except (XML.ParseError,UnicodeError):
        return "Failed","Unreadable configuration XML"
    image = archive.read(name)
    if len(image)<100 or not image.startswith(b"SQLite format 3\x00"):
        return "Failed","Invalid SQLite header"
    if image[18:20]!=b"\x01\x01" or any(f.filename.lower().startswith(name+"-") for f in archive.infolist()):
        return "Unknown","Database requires a separate journal check"
    # Never open an archived path or issue SQL supplied by the archive.
    try:
        required = {"sonarr":"Series","radarr":"Movies","lidarr":"Artists","prowlarr":"Applications"}[app]
        result = maintenance.restore_database(image,{"Config","VersionInfo","ScheduledTasks",required})
        if result=="Schema unverified":
            return "Review","Expected application tables not found"
        if result!="In-memory restore passed":
            return "Failed",result
    except (sqlite3.Error,ValueError) as exc:
        if getattr(exc,"sqlite_errorname","") in ("SQLITE_CORRUPT","SQLITE_NOTADB"):
            return "Failed","Unreadable SQLite database"
        return "Unknown","Database check interrupted or unsupported"
    return "Passed","ZIP, XML and database restore passed · App startup untested"


def media_archive(app,name):
    if app not in media.APPS or not re.fullmatch(app+r"_backup_v[0-9.]{3,32}_\d{4}\.\d{2}\.\d{2}_\d{2}\.\d{2}\.\d{2}\.zip",name):
        raise ValueError
    path = media.CONFIG/app/"Backups"/"scheduled"/name
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError
    info = path.stat()
    return path,info.st_size,digest([app,name,info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns])


def media_archive_current(app,row):
    try:
        return media_archive(app,row["archive"])[2]==row["archiveStamp"]
    except (KeyError,ValueError,OSError,RuntimeError,TypeError):
        return False


def check_zip(app,record,*,evidence=None):
    name = record["name"]
    try:
        path,size,stamp = media_archive(app,name)
    except (ValueError,OSError,RuntimeError):
        return "Unknown","Backup path unverified"
    if size != record["size"]:
        return "Review","File size differs from application"
    if size > 32*1024**2:
        return "Unknown","Archive exceeds 32 MiB limit"
    try:
        with zipfile.ZipFile(path) as archive:
            files = archive.infolist()
            if (len(files) > 16 or sum(f.file_size for f in files) > 128*1024**2 or
                    any(f.flag_bits & 1 or f.compress_type not in (zipfile.ZIP_DEFLATED,zipfile.ZIP_STORED) for f in files)):
                return "Unknown","Unsupported ZIP or over 128 MiB expanded"
            for required in (app+".db","config.xml"):
                if ([f.filename for f in files if f.filename.lower()==required]!=[required] or
                        archive.getinfo(required).file_size==0):
                    return "Failed","Missing or ambiguous database or configuration"
            if archive.testzip() is not None:
                return "Failed","ZIP entry failed CRC check"
            result = check_contents(app,archive)
    except (zipfile.BadZipFile,EOFError,zlib.error):
        return "Failed","Corrupt ZIP"
    identity = dict(archive=name,archiveStamp=stamp)
    if not media_archive_current(app,identity):
        return "Review","Archive changed during check"
    if evidence is not None:
        evidence.update(identity)
    return result


def selected_backup(request,docker):
    app = request.get("app")
    if (request.keys()!={"app","id"} or not isinstance(app,str) or app not in media.APPS
            or not isinstance(request["id"],str) or not re.fullmatch("[a-f0-9]{64}",request["id"])):
        raise ValueError("Choose a scheduled application backup")
    if not LOCK.acquire(blocking=False):
        raise ValueError("Verification is already running")
    try:
        binding = media.endpoint(app,docker())
        version = media.identity(app,binding)
        matches = [b for b in media.scheduled_backups(app,binding) if media.digest([binding,version,b])==request["id"]]
        if len(matches)!=1 or version!=media.APPS[app][2]:
            raise ValueError
        record = matches[0]
        status,detail = check_zip(app,record)
        if media.endpoint(app,docker())!=binding:
            raise ValueError
        return dict(app=app,id=request["id"],created=record["time"],size=record["size"],
                    status=status,detail=detail,checked=time.time())
    except Exception:
        raise ValueError("Application or backup unavailable or changed. Refresh Media apps.") from None
    finally:
        LOCK.release()


def media_checks(rows):
    checks = {}
    for app in media.APPS:
        item = checks["backup:"+app] = dict(name=app.title()+" backup",source="Media",
            observed=time.time(),status="Unknown",detail="Application or archive unavailable")
        health = checks["health:"+app] = dict(name=app.title()+" health",source="Media",
            observed=time.time(),status="Unknown",detail="Application health unavailable")
        try:
            binding = media.endpoint(app,rows)
            health["container"] = item["container"] = binding["uid"]
            if media.identity(app,binding) != media.APPS[app][2]:
                health["detail"] = item["detail"] = "Unsupported application version"
                continue
            try:
                reports = media.health(app,binding,details=True)
                if reports:
                    first = reports[0]
                    label = f"Indexer #{first['indexerId']}" if "indexerId" in first else first["check"]
                    health.update(status="Failed" if first["level"]=="error" else "Review",
                                  detail=label+" · "+first["level"]+(f" (+{len(reports)-1})" if len(reports)>1 else ""))
                else:
                    health.update(status="Passed",detail="No issues reported")
            except ValueError:
                pass
            copies = media.scheduled_backups(app,binding)
            if not copies:
                item.update(status="Review",detail="No scheduled backup listed")
                continue
            latest = copies[0]
            item["created"] = latest["time"]
            item["retained"] = len(copies)
            if len(copies)>1 and latest["time"]>copies[1]["time"]:
                item["lastGapSeconds"] = latest["time"]-copies[1]["time"]
            status,detail = check_zip(app,latest,evidence=item)
            item.update(status=status,detail=detail)
            if status == "Passed":
                interval = media.tasks(app,binding)["Backup"]["interval"]
                if not interval or not 0 <= time.time()-latest["time"] <= interval*60:
                    item.update(status="Review",detail="Check schedule and age · "+detail)
        except Exception:
            if item["status"] == "Passed":
                item.update(status="Review",detail="Schedule unknown · "+item["detail"])
    return checks


def wsl_fingerprint(node):
    try:
        stamp = network.read_config(WSL_CONFIG)[1]
    except (OSError,ValueError):
        stamp = None
    return digest([node.get("name"),node.get("version"),node.get("state"),stamp])


def wsl_resources(snapshot):
    source = snapshot["sources"].get("WSL",{})
    if not network.fresh(snapshot,source):
        return {}
    checks = {}
    for uid,node in source.get("nodes",{}).items():
        if (node.get("kind"),node.get("version"),node.get("state"))!=("wsl",2,"Running"):
            continue
        name = node["name"]
        docker = name=="docker-desktop"
        row = dict(name=("Docker Desktop" if docker else name)+" · WSL 2 resources",source="WSL",
                   observed=time.time(),status="Unknown",fingerprint=wsl_fingerprint(node),
                   detail="Guest resource check unavailable")
        checks[uid] = row
        try:
            try:
                text,stamp = network.read_config(WSL_CONFIG)
                saved = wsl_layout(text)[0]
                modified = WSL_CONFIG.stat().st_mtime
            except FileNotFoundError:
                saved,modified,stamp = {},0,None
            if digest([name,2,"Running",stamp])!=row["fingerprint"]:
                continue
            if docker:
                engine = probe.run(discovery.DOCKER,"--context","desktop-linux","info",
                                   "--format","{{.OperatingSystem}}|{{.MemTotal}}|{{.KernelVersion}}|{{.NCPU}}",timeout=5).strip()
                os_name,total,kernel,cpus = engine.split("|")
                if os_name!="Docker Desktop" or "WSL2" not in kernel.upper():
                    raise ValueError
            def still_running():
                return any(r["name"]==name and r["version"]==2 and r["state"]=="Running" and r["key"]==uid[4:]
                           for r in discovery.wsl())
            if not still_running():
                raise ValueError
            reading = probe.run(r"C:\Windows\System32\wsl.exe","-d",name,"--user","nobody","--exec",
                                "/bin/cat","/proc/meminfo","/proc/stat","/proc/sys/kernel/osrelease","/proc/loadavg",timeout=5)
            memory = {k:int(v)*1024 for k,v in re.findall(r"(?m)^(MemTotal|MemAvailable|SwapTotal|SwapFree):\s+(\d+) kB$",reading)}
            processors = len(re.findall(r"(?m)^cpu\d+\s",reading))
            boot, = re.findall(r"(?m)^btime (\d+)$",reading)
            if (not 0<=memory["MemAvailable"]<=memory["MemTotal"] or not 0<=memory["SwapFree"]<=memory["SwapTotal"]
                    or not 0<int(boot)<=time.time() or not processors
                    or not still_running() or wsl_fingerprint(node)!=row["fingerprint"]):
                raise ValueError
            row.update(guest=dict(memoryBytes=memory["MemTotal"],availableBytes=memory["MemAvailable"],
                                  swapBytes=memory["SwapTotal"],freeSwapBytes=memory["SwapFree"],boot=int(boot),
                                  processors=processors,configured=saved))
            release = re.search(r"(?m)^(\d+\.\d+\.[a-zA-Z0-9._+-]{1,100})$",reading)
            if release:
                row["guest"]["kernel"] = release[1]
            load = re.search(r"(?m)^(\d+\.\d+) (\d+\.\d+) (\d+\.\d+) (\d+)/(\d+) \d+$",reading)
            if load:
                row["guest"].update(loadAverage=[float(v) for v in load.groups()[:3]],runnable=int(load[4]),tasks=int(load[5]))
            blocked = re.search(r"(?m)^procs_blocked (\d+)$",reading)
            if blocked:
                row["guest"]["blocked"] = int(blocked[1])
            if docker:
                row["guest"].update(engineBytes=int(total),engineProcessors=int(cpus))
            if docker and int(cpus)!=processors:
                row.update(status="Review",detail="Docker and guest processor counts differ")
            elif docker and int(total)!=memory["MemTotal"]:
                row.update(status="Review",detail="Docker and guest memory totals differ")
            elif modified>=int(boot):
                row.update(status="Review",detail="Settings file changed since guest startup")
            elif saved.get("processors","Default")!="Default" and int(saved["processors"])!=processors:
                row.update(status="Review",detail="Guest processor count differs from the saved limit")
            elif "memory" in saved and memory["MemTotal"]>int(saved["memory"][:-2])*2**30:
                row.update(status="Review",detail="Usable guest memory exceeds the saved limit")
            elif "swap" in saved and int(saved["swap"][:-2])*2**30!=memory["SwapTotal"]:
                row.update(status="Review",detail="Guest swap differs from the saved limit")
            else:
                row.update(status="Passed",detail="Docker and guest memory and CPU counts agree" if docker else "Shared WSL 2 resources observed")
        except (OSError,ValueError,KeyError,subprocess.SubprocessError):
            pass
    return checks


def collector_elevated():
    # GetCurrentProcessToken pseudo-handle and TokenElevation information class.
    value, size = ctypes.c_uint(), ctypes.c_uint()
    if not ctypes.windll.advapi32.GetTokenInformation(ctypes.c_void_p(-4),20,ctypes.byref(value),
                                                      ctypes.sizeof(value),ctypes.byref(size)):
        raise ctypes.WinError()
    return bool(value.value)


def photo_dump_digest(root,name,identity):
    folder = root/name
    file,actual = discovery.photo_sql(folder)
    if actual!=identity or not 1024<=actual[2]<=64*1024**2:
        raise ValueError
    sha = hashlib.sha256()
    with file.open("rb") as stream:
        info = os.fstat(stream.fileno())
        if (info.st_dev,info.st_ino)!=(actual[0],actual[1]):
            raise ValueError
        remaining = actual[2]
        while remaining:
            block = stream.read(min(1024**2,remaining))
            if not block:
                raise ValueError
            sha.update(block)
            remaining -= len(block)
        if stream.read(1) or discovery.photo_sql(folder)[1]!=identity:
            raise ValueError
    return sha.digest()


def photo_checks(snapshot,compare=False):
    source = snapshot["sources"].get("Backups",{})
    copies = {}
    for uid,node in source.get("nodes",{}).items():
        name = node.get("snapshotName","")
        if node.get("location")=="External" and re.fullmatch(r"auto-\d{8}-\d{6}",name):
            copies[name] = (uid,node)
    checks = {}
    if not copies or source.get("error") or source.get("pending"):
        return checks
    matched = compare and discovery.photo_policy()[1]
    for name in sorted(copies,reverse=True)[:3]:
        uid,node = copies[name]
        identity = node.get("sqlIdentity")
        expected = node.get("sqlSha256")
        row = checks[uid] = dict(name="PhotoPrism SQL · "+name[5:],source="Backups",status="Unknown",
                                 observed=time.time(),fingerprint=digest([identity,expected]),
                                 detail="The SQL checksum and matching external volume are required")
        if not matched or not identity or not expected:
            continue
        try:
            external = photo_dump_digest(discovery.PHOTO_EXTERNAL,name,identity)
        except (OSError,ValueError):
            row["detail"] = "Dump unavailable, changed or outside 1 KiB to 64 MiB"
            continue
        if external.hex()==expected:
            row.update(status="Passed",detail="SQL matches saved SHA256 · Restore untested")
        else:
            row.update(status="Failed",detail="SQL checksum mismatch · Check the backup job")
    return checks


def tailscale_policy(snapshot):
    sources = snapshot["sources"]
    local,tail = (sources.get(k,{}) for k in ("Network","Tailscale"))
    info = tail.get("local")
    if not info or not network.fresh(snapshot,tail) or not network.fresh(snapshot,local):
        return "Unknown","Refresh Tailscale and Windows network inventory"
    if not info["online"] or not info["tun"] or info["warnings"]:
        return "Review",f"Tailscale online {info['online']} · tunnel {info['tun']} · health notices {info['warnings']}"
    nodes = local["nodes"]
    adapters = [k for k,n in nodes.items() if n["kind"]=="interface" and n["state"]=="Up"
                and set(n.get("addresses") or []) & set(info["addresses"] or [])]
    profiles = {e["b"] for e in local["edges"] if e["relation"]=="uses firewall profile" and e["a"] in adapters}
    if len(adapters)!=1 or len(profiles)!=1:
        return "Unknown","No unique active firewall profile for the local Tailscale addresses"
    profile = nodes[profiles.pop()]
    detail = f"Tailscale online · {profile['name']} firewall {profile['state']} · default inbound {profile['inbound']}"
    if profile["blockAll"]:
        return "Review",detail+" · all inbound blocked"
    return ("Passed" if profile["enabled"] and profile["inbound"]=="Block" else "Review"),detail


def watcher_boot(watch):
    approved,boot,checked = (watch.get(key) for key in ("approved","boot","checked"))
    if not all(type(t) is int and 0<t<=time.time() for t in (approved,boot,checked)):
        return "Unknown","Missing or inconsistent watcher timestamps"
    if watch.get("mode")!="Enabled" or watch.get("conflict") or watch.get("drift")!=[]:
        return "Review","Check watcher status and Windows Update policy"
    if boot<=approved:
        return "Unknown","Waiting for a natural restart after watcher approval"
    if checked<=boot or time.time()-checked>1800:
        return "Review","No recent watcher check after boot"
    return "Passed","Watcher checked after boot and all three policy values match"


def ffmpeg_policy(task):
    """Check eligibility separately from the outcome of the last scheduled run."""
    root = Path.home()/"AppData/Local"
    source = "Microsoft.Winget.Source_8wekyb3d8bbwe"
    folder = "Gyan.FFmpeg_"+source
    key = "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\"+folder
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,key) as handle:
            package,origin,kind,version = (winreg.QueryValueEx(handle,k)[0] for k in
                ("WinGetPackageIdentifier","WinGetSourceIdentifier","WinGetInstallerType","DisplayVersion"))
        if (package,origin,kind)!=("Gyan.FFmpeg",source,"portable") or not discovery.PACKAGE_VERSION.fullmatch(version):
            return "Review","Gyan user portable registration changed"
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,key):
                return "Review","Machine registration prevents the user-only upgrade path"
        except FileNotFoundError:
            pass
        for name in ("ffmpeg.exe","ffprobe.exe","ffplay.exe"):
            link = root/"Microsoft/WinGet/Links"/name
            target = link.resolve(strict=True)
            if not link.is_symlink() or not target.is_relative_to(root/"Microsoft/WinGet/Packages"/folder) or target.name!=name:
                return "Review",name+" does not link to Gyan"
        worker = root/"ShahmMaintenance/MaintenanceWorker.ps1"
        if network.read_config(worker)[1]!="72e0a0ee8af02c6e7834631991326471a431e1507c312269530b820d7dd43bf6":
            return "Unknown","Maintenance worker changed. Recheck its user upgrade path."
        pins = subprocess.check_output([root/"Microsoft/WindowsApps/winget.exe","pin","list","--disable-interactivity"],
            timeout=8,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW).decode("utf-8","replace")
    except (OSError,ValueError,TypeError,subprocess.SubprocessError):
        return "Unknown","Could not verify Gyan registration, links, worker or pins"
    if not re.search(r"(?m)^Name\s+Id\s+Version\s+Source\s+Pin type\s*$",pins):
        return "Unknown","WinGet pin output not recognized"
    if re.search(r"(?i)\sGyan\.FFmpeg\s",pins) or not re.search(r"(?im)\syt-dlp\.FFmpeg\s+.*\bwinget\s+(Pinning|Blocking)\s*$",pins):
        return "Review","Expected yt-dlp.FFmpeg pinned and Gyan.FFmpeg unpinned"
    if task.get("state") not in ("Ready","Running") or not task.get("nextRun"):
        return "Review","Updates task has no confirmed next run"
    return "Passed",f"Gyan {version} eligible · 3 links verified · yt-dlp.FFmpeg pinned · next run {task['nextRun'][:16]}"


def run(db, root, snapshot, probes):
    global RUN_PROGRESS
    if not LOCK.acquire(blocking=False):
        raise ValueError("Verification is already running")
    try:
        sources = {}
        checks = {}
        failed_reads = set()
        collectors = [key for key in ("Docker","Kuma","AWAC","Ollama","DNS","Proxy") if key in probes]
        total = len(collectors) + sum(key in probes for key in ("Backups","WSL","DNS")) + 4

        def stage(label):
            global RUN_PROGRESS
            RUN_PROGRESS = dict(stage=label, completed=RUN_PROGRESS.get("completed",-1)+1, total=total)

        for key in collectors:
            stage("Checking "+key)
            try:
                rows = probes[key]()
                sources[key] = graph(key,rows)
                if key == "Docker":
                    checks.update(media_checks(rows))
            except (OSError,http.client.HTTPException,subprocess.SubprocessError,KeyError,TypeError,ValueError,IndexError,RuntimeError):
                failed_reads.add(key)
        stage("Checking workload health")
        checks.update(workload_checks(sources))
        if "Backups" in probes:
            stage("Comparing PhotoPrism backups")
            checks.update(photo_checks(snapshot,compare=True))
        if "WSL" in probes:
            stage("Checking WSL resources")
            checks.update(wsl_resources(snapshot))
        if "DNS" in probes:
            stage("Testing DNS responses")
            checks.update(dns_checks(sources,probe=True))
        now = time.time()
        if "Proxy" in probes and ("Proxy" not in sources or sources["Proxy"].get("skipped")):
            checks["Proxy"] = dict(name="Proxy files",source="Proxy",status="Unknown",observed=now,
                                   detail="Some route or certificate files unavailable")
        for key in ("Docker","Kuma"):
            count = sum(row["source"] == key for row in checks.values())
            if not count:
                checks[key] = dict(name=key,source=key,status="Unknown",detail="No current observations",observed=now)
        stage("Checking installation and privileges")
        status,detail,fingerprint = installed(root)
        elevated = collector_elevated()
        checks["privileges"] = dict(name="Collector privileges",source="Local",observed=now,
            status="Failed" if elevated else "Passed",fingerprint=digest([os.getpid(),elevated]),
            detail="Restart from a standard Windows session" if elevated else "Standard user · no elevation")
        checks["installation"] = dict(name="Installed files",source="Local",status=status,detail=detail,
                                      fingerprint=fingerprint,observed=now)
        if status=="Passed":
            checks["launchers"] = dict(name="Windows shortcuts",source="Local",observed=time.time(),**launchers(root))
        windows = snapshot.get("sources",{}).get("Windows",{})
        if "Tailscale" in snapshot["sources"]:
            status,detail = tailscale_policy(snapshot)
            checks["tailscalePolicy"] = dict(name="Tailscale firewall profile",source="Tailscale",
                                              observed=snapshot["sources"]["Tailscale"].get("observed"),status=status,detail=detail)
        watch = windows.get("updateWatch",{})
        if watch.get("mode") not in (None,"Off"):
            status,detail = watcher_boot(watch)
            checks["watcherBoot"] = dict(name="Update watcher after boot",source="Windows",observed=windows.get("observed"),
                                         status=status,detail=detail)
        updates = windows.get("nodes",{}).get("task:"+discovery.UPDATE_TASK)
        if updates:
            status,detail = ffmpeg_policy(updates)
            checks["ffmpeg"] = dict(name="FFmpeg update eligibility",source="Windows",observed=time.time(),
                                    status=status,detail=detail)
        stage("Checking inventory and settings")
        integrity = db.execute("PRAGMA quick_check(1)").fetchone() == ("ok",)
        checks["database"] = dict(name="Inventory database",source="Local",status="Passed" if integrity else "Failed",
                                  detail="SQLite quick check",observed=now)
        saved = settings.read(db)
        match = saved["revision"] == snapshot.get("revision") and saved["values"] == snapshot.get("effective")
        checks["settings"] = dict(name="Monitoring settings",source="Local",status="Passed" if match else "Review",
                                  detail=f"Revision {saved['revision']} · " + ("in use" if match else "awaiting adoption"),
                                  fingerprint=digest([saved["revision"],saved["values"]]),observed=now)
        for row in checks.values():
            if row["source"] in failed_reads and row["status"]=="Unknown":
                row["readFailed"] = True
                row["detail"] = row["source"]+" read failed"
        stage("Saving verification results")
        with db:
            db.execute("INSERT INTO verification(checked,version,results) VALUES(?,?,?)",
                       (now,VERSION,json.dumps(checks)))
            db.execute("DELETE FROM verification WHERE id NOT IN (SELECT id FROM verification ORDER BY id DESC LIMIT 10)")
    finally:
        RUN_PROGRESS = {}
        LOCK.release()


def recovery_guide(snapshot,uid,service,images):
    docker = snapshot["sources"]["Docker"]
    nodes = docker["nodes"]
    name = nodes[uid].get("name")
    backup = service.get("backup")
    if not backup and name not in ("photoprism","photoprism-mariadb"):
        return
    steps = []
    guide = dict(steps=steps,restore="Unknown",recoveryTime="Unmeasured",images={})
    if backup and backup.get("app") in media.APPS:
        name = backup["app"]
        guide.update(observed=backup["observed"],source="Media")
        if uid in images:
            guide["images"][name] = images[uid]
        if backup["status"]!="Passed" or not backup.get("archive") or backup.get("created") is None:
            guide["blocker"] = "Select and verify an intact, recent scheduled archive before a restore trial."
            return guide
        guide.update(archive=backup["archive"],created=backup["created"],retained=backup.get("retained"),
                     lastGapSeconds=backup.get("lastGapSeconds"))
        steps.extend([
            "Preserve the live configuration. Copy the checked ZIP to independent storage and verify the copy.",
            f"Prepare {name.title()} {media.APPS[name][2]} with an empty configuration volume. Block outbound traffic and exclude live media and downloads.",
            f"Restore {name}.db and config.xml together in the isolated volume. Keep credentials private.",
            "Start the isolated app. Check database migration, login, settings and scheduled jobs against the saved inventory.",
        ])
    elif name in ("photoprism","photoprism-mariadb"):
        copies = snapshot["sources"].get("Backups",{})
        if not network.fresh(snapshot,copies) or copies.get("reused"):
            return
        guide.update(observed=copies["observed"],source="Backups")
        for cid,image in images.items():
            role = nodes.get(cid,{}).get("name")
            if role in ("photoprism","photoprism-mariadb"):
                guide["images"][role] = image
        rows = list(copies.get("nodes",{}).values())
        external = sorted((r for r in rows if r.get("location")=="External"),key=lambda r:r["snapshotName"],reverse=True)
        originals = max((r for r in rows if r.get("originals")),key=lambda r:r.get("namedAt",0),default={})
        fresh_disks = network.fresh(snapshot,snapshot["sources"].get("Windows",{}))
        guide.update(retained=len(external),originals=originals.get("coverage","Unknown"),
                     originalsDisks=originals.get("copyDisks","Unknown") if fresh_disks else "Unknown")
        if originals:
            guide["originalsNamedAt"] = originals.get("namedAt")
        pair = service.get("sqlPair",{})
        candidate = external[0] if external else {}
        if candidate:
            guide.update(archive=candidate["snapshotName"],copyDisks=candidate.get("copyDisks","Unknown") if fresh_disks else "Unknown")
            try:
                times = [datetime.strptime(r["verifiedLocalTime"],"%Y-%m-%d %H:%M:%S").timestamp() for r in external[:2]]
                guide["jobCompleted"] = times[0]
                if len(times)==2 and times[0]>times[1]:
                    guide["lastGapSeconds"] = times[0]-times[1]
            except (KeyError,ValueError,OverflowError,OSError):
                pass
        if (not external or pair.get("status")!="Passed" or pair.get("snapshotName")!=guide["archive"]
                or set(candidate.get("sections",[]))!={"database","storage","deployment"}):
            guide["blocker"] = "Verify a matching external SQL copy, storage and deployment files together before a trial."
            return guide
        if guide["originals"]!="Root matches" or guide["originalsDisks"]!="Different":
            guide["blocker"] = "Full recovery needs an independent copy of the entire originals mount. SQL alone cannot restore media."
        steps.extend([
            "Confirm the external disk identity. Preserve live volumes and verify the selected copy against the job receipt.",
            "Import a copy of the checked SQL dump into an empty isolated MariaDB instance. Check the schema and record counts.",
            "Restore matching storage and deployment files into isolated volumes. Attach a verified originals copy read-only.",
            "Start PhotoPrism against the isolated database with external jobs disabled. Test login, media counts, thumbnails and playback.",
        ])
    else:
        return
    steps.append("Record elapsed time and any missing data. Keep production unchanged until rollback and cutover are approved.")
    return guide


def service_assessments(snapshot,checks):
    docker = snapshot["sources"].get("Docker",{})
    if not network.fresh(snapshot,docker):
        return {}
    nodes = docker.get("nodes",{})
    images = {e["a"]:e["b"][6:] for e in docker.get("edges",[]) if e["relation"]=="uses image"
              and re.fullmatch(r"image:sha256:[0-9a-f]{64}",e["b"])}
    services = {uid:dict(privileged=n.get("privileged"),dockerSocket=False,
                         preferences=dict(matches=0,differs=0,unknown=0))
                for uid,n in nodes.items() if n["kind"]=="container"}
    for edge in docker.get("edges",[]):
        if edge["relation"]=="mounts" and edge["a"] in services:
            mount = nodes.get(edge["b"],{})
            if mount.get("kind")=="bind" and mount.get("name","").replace("\\","/") in (
                    "/var/run/docker.sock","/run/docker.sock","/run/host-services/docker.proxy.sock"):
                services[edge["a"]]["dockerSocket"] = True
    for row in docker.get("environment",[]):
        if row.get("uid") not in services:
            continue
        counts = services[row["uid"]]["preferences"]
        for field in row.get("comparison",{}).values():
            counts[{"Matches":"matches","Differs":"differs"}.get(field["result"],"unknown")] += 1
    for key,check in checks.items():
        uid = check.get("container")
        if uid not in services or check.get("invalid") or check.get("source")!="Media":
            continue
        if key.startswith(("backup:","health:")):
            services[uid][key.split(":")[0]] = {k:check[k] for k in ("status","detail","observed","created","archive","retained","lastGapSeconds") if k in check}
            if key.startswith("backup:"):
                services[uid]["backup"]["app"] = key[7:]
    backups = snapshot["sources"].get("Backups",{})
    if network.fresh(snapshot,backups):
        for edge in backups.get("edges",[]):
            if edge["relation"]!="possible backup of" or edge["b"] not in services:
                continue
            node = backups["nodes"].get(edge["a"],{})
            check = checks.get(edge["a"],{})
            if (node.get("location")=="External" and node.get("rank")==1 and
                    check.get("source")=="Backups" and not check.get("invalid")):
                services[edge["b"]]["sqlPair"] = dict(snapshotName=node.get("snapshotName"),
                    **{k:check[k] for k in ("status","observed","detail")})
    for uid,service in services.items():
        guide = recovery_guide(snapshot,uid,service,images)
        if guide:
            service["recovery"] = guide
    return services


def report(db, root, snapshot):
    latest = db.execute("SELECT id,checked,version,results FROM verification ORDER BY id DESC LIMIT 1").fetchone()
    if not latest:
        return dict(checks={},services=service_assessments(snapshot,{}))
    run_id,checked,version,body = latest
    checks = json.loads(body)
    now = time.time()
    current = workload_checks(snapshot["sources"])
    current.update(dns_checks(snapshot["sources"]))
    current.update(photo_checks(snapshot))
    saved = settings.read(db)
    freshness = 2*saved["values"]["pollSeconds"]+30
    for uid,row in checks.items():
        source = snapshot["sources"].get("Docker" if row["source"] == "Media" else row["source"],{})
        if version != VERSION:
            row["invalid"] = "Check definition changed"
        elif uid == "privileges" and row["fingerprint"]!=digest([os.getpid(),collector_elevated()]):
            row["invalid"] = "Collector session changed"
        elif uid == "installation" and row.get("fingerprint") != installed(root)[2]:
            row["invalid"] = "Installation changed"
        elif uid == "launchers" and row.get("fingerprint") != launchers(root,signature_only=True):
            row["invalid"] = "Shortcut or collector session changed"
        elif uid == "settings" and (row["fingerprint"] != digest([saved["revision"],saved["values"]]) or
                                    snapshot.get("revision") != saved["revision"] or snapshot.get("collectorError")):
            row["invalid"] = "Settings or adoption changed"
        elif row["source"] != "Local" and (snapshot.get("collectorError") or source.get("pending") or
                source.get("error") or not -5<=now-source.get("observed",0)<=freshness):
            row["invalid"] = "Collector unavailable"
        elif uid=="tailscalePolicy" and tailscale_policy(snapshot)!=(row["status"],row["detail"]):
            row["invalid"] = "Tailscale or firewall evidence changed"
        elif uid=="watcherBoot" and watcher_boot(source.get("updateWatch",{}))!=(row["status"],row["detail"]):
            row["invalid"] = "Watcher or boot evidence changed"
        elif row["source"]=="Backups" and current.get(uid,{}).get("fingerprint")!=row["fingerprint"]:
            row["invalid"] = "Backup pair changed"
        elif uid.startswith("backup:") and row["source"]=="Media" and "archiveStamp" in row and not media_archive_current(uid[7:],row):
            row["invalid"] = "Checked archive changed or disappeared"
        elif uid.startswith("wsl:") and row["fingerprint"]!=wsl_fingerprint(source.get("nodes",{}).get(uid,{})):
            row["invalid"] = "WSL registration, state or settings changed"
        elif row.get("source")=="Media" and row.get("container") and (
                row["container"] not in current or
                checks.get(row["container"],{}).get("fingerprint")!=current[row["container"]].get("fingerprint")):
            row["invalid"] = "Application state or identity changed"
        elif row.get("container") and row["container"] not in current:
            row["invalid"] = "Application container changed"
        elif uid.startswith(("endpoint:","dns:")) and not -5<=now-snapshot["sources"].get("Docker",{}).get("observed",0)<=freshness:
            row["invalid"] = "Docker observation stale"
        elif row.get("readFailed"):
            row["invalid"] = row["source"]+" read failed · retry"
        elif uid.startswith("dns:") and current.get(uid,{}).get("fingerprint") != row["fingerprint"]:
            row["invalid"] = "Corefile or DNS deployment changed"
        elif uid.startswith("proxy:") and current.get(uid,{}).get("fingerprint") != row["fingerprint"]:
            row["invalid"] = "Route or certificate changed"
        elif uid.startswith(("container:","monitor:","endpoint:")) and current.get(uid,{}).get("fingerprint") != row["fingerprint"]:
            row["invalid"] = "State or identity changed"
        elif now-checked > 900 or now < checked:
            row["invalid"] = "Expired"
    for uid,row in current.items():
        if uid not in checks:
            checks[uid] = dict(name=row["name"],source=row["source"],status="Unknown",
                               detail="Not checked in this run",observed=None,container=row.get("container"))
    affected = {row.get("container") or uid for uid,row in checks.items()
                if row.get("invalid") or row["status"]!="Passed"}
    for uid,row in checks.items():
        row["review"] = (row.get("container") or uid) in affected
        endpoint = checks.get("endpoint:"+uid)
        if (endpoint and endpoint.get("container")==uid and row["detail"]=="No Docker health probe"
                and not row.get("invalid") and not endpoint.get("invalid")):
            row["endpoint"] = {k:endpoint[k] for k in ("source","status","detail","observed")}
    return dict(id=run_id,checked=checked,version=version,checks=checks,services=service_assessments(snapshot,checks))
