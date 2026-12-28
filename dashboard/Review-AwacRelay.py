"""Summary: Deploy the reviewed AWAC chatpolicy3 relay health check on this host.
Description: Check the AWAC relay deployment and its maintenance interlock.
Name: Review-AwacRelay.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Parameters: --approve supplies the reviewed digest and --rollback requests restoration. Default is review.
Dependencies: Python on Windows and local AWAC deployment with Docker
Permissions: Operator with read access and elevated rights for approved changes
Inputs: Relay configuration and Docker status
Outputs: Review evidence or deployment result
Logging: Console output and errors
ExitCodes: 0 on success, nonzero on unhandled failure
SideEffects: Approved execution changes AWAC deployment files
Recovery: Restore the previous reviewed deployment and verify service health
Example: python Review-AwacRelay.py
"""
from contextlib import ExitStack, closing, contextmanager
import argparse
import csv
import ctypes
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time

ROOT = Path("C:/Program Files/AWAC")
STATE = ROOT/"state"
NATIVE = STATE/"native-residency"
CODE = NATIVE/"code-direct-27b-v1"
WUD = Path("D:/Docker/Maintenance/WUD-Custom-Updates")
V19 = WUD/"V19-Automatic"
DOCKER = Path("C:/Program Files/Docker/Docker/resources/bin/docker.exe")
CONTROLLER = "Custom - AWAC - Controller"
WATCHDOG = CONTROLLER+" Recovery Watchdog"
OLD = "sha256:b4b6fcdd11bf7b9cd9c745908f0c235d5eb34af1372b97a5877f0c696005426c"
NEW = "sha256:b9ee5cd142d5417814c780de00faf25e9e794078a7dd1ba072cc4783a4f08e20"
OVERRIDE = NATIVE/"compose.native-relay-image.yaml"
MANIFEST = NATIVE/"relay-image-manifest.json"
LAUNCH = ROOT/"Start-AWACController.ps1"
READY = V19/"Assert-WUDV16Readiness.ps1"
RUNNER = V19/"Invoke-WUDV19Automatic.ps1"
PACKAGE = V19/"PackageHashes.json"
PINS = {
    OVERRIDE: ("14de857de977d92c8b1a7431cae0f6145b50529f229bc016aba10c39bebde03f",
               "c4a1cbbabf305225a47509417d25fa8a6941caa5800122d75f15b4ecddcb7989"),
    MANIFEST: ("0eac0d59947299289beeb25c28ece90c73778198a19b299f654692b85c4db08c",
               "31e3d2503025c08e132874d45b166c667c623525948757d67b099e261b065bbe"),
    LAUNCH: ("3d8418e4952aad484757f5433faf4a734ffb8c0387930ab9d809f507cd785592",
             "c6ee3652ba8ec7b5d9477a1e80bc16a7582cc8a24ec514040e083ddcb654e61b"),
    READY: ("0024016224b74020a7f3419ed4764ea8bde5c2711f3861ab76135f313f1b8236",
            "42257b9a40b1df4cc08e684f98f142234ffc84565113fa1b60830068219a8250"),
    RUNNER: ("3154abc86db4a9638d608ff8faf7affd7217574b10b74ae48a2c3f6cd3327774",
             "2c560a55e27d69b62d61f0ae2139a1f1714106328e9028778a88a01b1a370e9a"),
    PACKAGE: ("8a29dc5dc46af233c4213bb2052bcb70166e4ec9db6f5cd13910a1caae02efaf",
              "ce5e81e5265918e9e5a4dd4dd32c21c1467a4f3b5d575fb6fbcb1825e648fcbc"),
}


def check(ok, label):
    if not ok:
        raise RuntimeError(label)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def project(files, destination):
    source = 1-destination
    result = {}
    for path, pins in PINS.items():
        data = files[path]
        check(digest(data)==pins[source], path.name)
        if path in (OVERRIDE, MANIFEST):
            ids = OLD,NEW
            data = data.replace(ids[source].encode(),ids[destination].encode())
        for parent in {MANIFEST:[OVERRIDE],LAUNCH:[MANIFEST],READY:[LAUNCH],RUNNER:[LAUNCH],
                       PACKAGE:[READY,RUNNER]}.get(path,[]):
            pair = PINS[parent]
            if parent!=OVERRIDE:
                pair = [s.upper() for s in pair]
            data = data.replace(pair[source].encode(),pair[destination].encode())
        check(digest(data)==pins[destination], "Unexpected projection: "+path.name)
        result[path] = data
    return result


def run(*args):
    return subprocess.run(args,check=True,capture_output=True,text=True,timeout=90,
                          creationflags=subprocess.CREATE_NO_WINDOW).stdout.strip()


def docker(*args):
    return run(DOCKER,"--context","desktop-linux",*args)


def task(name, action="/Query"):
    program = "C:/Windows/System32/schtasks.exe"
    if action=="/Query":
        text = run(program,action,"/TN","\\"+name,"/FO","CSV","/NH")
        return next(csv.reader([text]))[2]
    if action in ("/Enable","/Disable"):
        run(program,"/Change","/TN","\\"+name,action)
    else:
        run(program,action,"/TN","\\"+name)


def pipe(action):
    from win_pipe import client
    timeout = 300 if action in ("normal","maintenance") else 10
    reply = client("AWAC-Production",{"action":action},timeout=timeout)
    check(reply.get("ok") is True,"Controller rejected "+action)
    return reply["result"]


def ready(mode):
    status = pipe("status")
    return status==dict(mode=mode,target=None,ready=True,fault=False)


def idle(mode):
    check(ready(mode),"Controller state")
    info = pipe("native-storage-status")
    closed = mode=="maintenance"
    check(info["mode"]==mode and info["fenced"] is False,"Unexpected storage fence")
    check(info["gateway"]==dict(admitting=not closed,active=0,drained=closed),"Gateway busy")
    check(set(info["gates"])=={"photoprism","hevc","whisper"} and
          all(g["active"]==0 for g in info["gates"].values()),"Worker busy")
    for file,table in [("controller.db","ownership"),("controller.db","lease_intent"),
                       ("wud-reservations.db","reservation"),("update.db","update_intent")]:
        path = STATE/file
        if file=="update.db" and not path.exists():
            continue
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=3)) as db:
            check(not db.execute("SELECT 1 FROM "+table+" LIMIT 1").fetchone(),table+" active")


@contextmanager
def interlock():
    from win_pipe import API
    api = API()
    for attempt in range(30):
        handle = api.CreateFileW(str(WUD/"managed-update.lock"),0xC0000000,0,None,3,0x80,None)
        if handle not in (None,ctypes.c_void_p(-1).value):
            break
        time.sleep(1)
    else:
        raise RuntimeError("WUD busy")
    try:
        yield
    finally:
        api.CloseHandle(handle)


def safe(path):
    for part in (path,*path.parents):
        check(not part.lstat().st_file_attributes & 0x400,"Redirected path")
    check(path.stat().st_nlink==1,"Unexpected hard link")


def load_verifier():
    for path,pin in [(ROOT/"win_pipe.py","1a25c832a67cde85a3bdb695281fb437beffa108569c9fec7978f18de94630e7"),
                     (CODE/"residency_inputs.py","3d09d7cac66ba9f6a851b0b384043f7c68d50e13bdc8032d4925ecdf2469d6c3"),
                     (CODE/"relay_projection_image.py","4c3232ea55f46de14dc33c7b946ec8b2e9800f7119fddc56f765c10514bdae75")]:
        safe(path)
        check(digest(path.read_bytes())==pin,path.name)
    sys.path[:0] = [str(CODE),str(ROOT)]
    import relay_projection_image as relay
    relay.docker = docker
    return relay


def preflight(source):
    phase(11)
    relay = load_verifier()
    phase(12)
    for path in PINS:
        safe(path)
    files = {p:p.read_bytes() for p in PINS}
    updated = project(files,1-source)
    check(project(updated,source)==files,"Rollback mismatch")
    phase(13)
    old,new = json.loads(docker("image","inspect",OLD,NEW))
    check(old["Id"]==OLD and new["Id"]==NEW and old["RootFS"]==new["RootFS"] and
          dict(old["Config"],Healthcheck=new["Config"]["Healthcheck"])==new["Config"],"Image drift")
    phase(14)
    relay.verify(PINS[MANIFEST][source],native=True,immutable=True)
    phase(15)
    check(task(CONTROLLER)=="Running" and task(WATCHDOG) in ("Ready","Running"),"AWAC tasks")
    phase(16)
    idle("normal")
    phase(17)
    with interlock():
        pass
    return relay,files,updated


def phase(value):
    global stage
    stage = value


BROKER_HASH = "f01b6ae144c8d21bcebfea11683905814e749b1a3023f523db16f0ebdfeefc2f"
BROKER = Path("C:/Program Files/HomelabVisualizer/WindowsBroker-F01B6AE1.ps1")


def backup(path,data):
    if not path.exists():
        with path.open("xb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    safe(path)
    check(path.read_bytes()==data,"Backup drift: "+path.name)


def replace(path,expected,data):
    safe(path)
    check(path.read_bytes()==expected,"Concurrent change: "+path.name)
    if expected==data:
        return
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        tmp.write(data)
        tmp.flush()
        os.fsync(tmp.fileno())
    try:
        if not ctypes.windll.kernel32.ReplaceFileW(str(path),tmp.name,None,0,None,None):
            raise ctypes.WinError()
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    check(path.read_bytes()==data,"Readback failed: "+path.name)


def wait(predicate,seconds):
    deadline = time.monotonic()+seconds
    while time.monotonic()<deadline:
        try:
            if predicate():
                return
        except (OSError,RuntimeError,subprocess.SubprocessError):
            pass
        time.sleep(2)
    raise TimeoutError("Timed out waiting for AWAC")


def stopped():
    if any(task(n)!="Disabled" for n in (CONTROLLER,WATCHDOG)):
        return False
    with (STATE/"boot.lock").open("r+b") as f:
        msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
    return True


def stop_controller():
    for name in (WATCHDOG,CONTROLLER):
        status = task(name)
        if status!="Disabled":
            task(name,"/Disable")
        if status=="Running":
            task(name,"/End")
    wait(stopped,30)


def start_controller():
    if task(CONTROLLER)=="Disabled":
        task(CONTROLLER,"/Enable")
    if task(CONTROLLER)!="Running":
        task(CONTROLLER,"/Run")
    wait(lambda:ready("maintenance"),240)
    idle("maintenance")
    if task(WATCHDOG)=="Disabled":
        task(WATCHDOG,"/Enable")
    check(task(WATCHDOG) in ("Ready","Running"),"Watchdog disabled")


def peers():
    rows = docker("ps","-a","--no-trunc","--format","{{.Names}} {{.ID}}")
    return {name:uid for name,uid in (line.split() for line in rows.splitlines()) if name!="awac-gateway"}


def recreate(relay,index):
    from residency_inputs import protect_inputs
    from win_pipe import API
    with ExitStack() as stack:
        protect = protect_inputs(API(),stack)
        for path in (*relay.BASE_FILES,*PINS):
            protect(path)
        pin = PINS[MANIFEST][index]
        relay.load_manifest(pin,immutable=True)
        docker(*relay.compose_command(True,immutable=True),"up","-d","--no-deps","--pull","never",
               "--no-build","--force-recreate","awac-gateway")
        relay.verify(pin,native=True,immutable=True)


def normal():
    try:
        pipe("normal")
    except TimeoutError:
        # A model load can outlast the reply deadline. Check the committed mode.
        pass
    wait(lambda:ready("normal"),210)


def maintenance():
    pipe("maintenance")
    wait(lambda:ready("maintenance"),150)
    idle("maintenance")


def deploy(relay,source,files,updated):
    dest = 1-source
    phase(20)
    folder = NATIVE/"rollback"/"homelab-relay-probe"
    folder.mkdir(exist_ok=True)
    for p,data in files.items():
        backup(folder/(p.name+"."+str(source)),data)
    broker = Path(__file__).with_name("WindowsBroker.ps1").read_bytes()
    check(digest(broker)==BROKER_HASH,"Wrong broker")
    backup(BROKER,broker)
    original_peers = peers()
    phase(21)
    idle("normal")
    touched = recreated = resumed = False
    try:
        maintenance()
        phase(22)
        with interlock():
            idle("maintenance")
            check(all(p.read_bytes()==b for p,b in files.items()),"Inputs changed")
            relay.verify(PINS[MANIFEST][source],native=True,immutable=True)
            phase(23)
            touched = True
            stop_controller()
            phase(24)
            for p,data in updated.items():
                replace(p,files[p],data)
            phase(25)
            recreated = True
            recreate(relay,dest)
            check(peers()==original_peers,"Unexpected container change")
        phase(26)
        start_controller()
        phase(27)
        resumed = True
        normal()
        phase(28)
        if dest:
            wait(lambda:docker("inspect","-f","{{.State.Health.Status}}","awac-gateway")=="healthy",120)
        relay.verify(PINS[MANIFEST][dest],native=True,immutable=True)
        check(all(p.read_bytes()==b for p,b in updated.items()),"Deployment changed")
    except Exception:
        failure = stage
        phase(41)
        if resumed:
            if ready("normal"):
                maintenance()
            else:
                idle("maintenance")
        if touched:
            phase(42)
            with interlock():
                stop_controller()
                phase(43)
                for path,prior in files.items():
                    current = path.read_bytes()
                    check(current in (prior,updated[path]),"Unexpected file drift")
                    replace(path,current,prior)
                phase(44)
                if recreated:
                    recreate(relay,source)
            phase(45)
            start_controller()
        phase(46)
        if ready("maintenance"):
            normal()
        check(ready("normal"),"Normal mode not restored")
        relay.verify(PINS[MANIFEST][source],native=True,immutable=True)
        phase(failure)
        raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rollback",action="store_true")
    parser.add_argument("--approve")
    args = parser.parse_args()
    source = int(args.rollback)
    relay,files,updated = preflight(source)
    proof = digest(Path(__file__).read_bytes()+b"".join(files.values())+b"".join(updated.values()))
    if sys.stdout is not None:
        print("Plan:",proof)
    if args.approve:
        check(proof==args.approve,"Approval does not match this release")
        deploy(relay,source,files,updated)


if __name__=="__main__":
    stage = 10
    try:
        main()
    except Exception:
        if sys.stderr is not None:
            raise
        sys.exit(stage)
