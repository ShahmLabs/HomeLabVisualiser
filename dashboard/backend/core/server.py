"""Summary: Host the local dashboard API.
Description: Host the local dashboard API. Coordinate collector startup and persist the current session.
Name: server.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Application
Trigger: Desktop launcher
Parameters: --background suppresses foreground startup, off by default
Dependencies: Python, Windows and visualiser modules
Permissions: Non-elevated installation owner
Inputs: Profile configuration, service observations and local requests
Outputs: Local HTTP responses, session metadata and inventory
Logging: Collector diagnostics and standard error
ExitCodes: Nonzero for startup errors including elevation
SideEffects: Starts a local server and writes profile state
Recovery: Stop the collector through the desktop and restart as the profile owner
Example: python server.py --background
"""
from concurrent.futures import ThreadPoolExecutor, wait
import _winapi
import base64
from collections import deque
from contextlib import closing
from datetime import datetime
from functools import lru_cache, partial
import errno
import gzip
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import compose
import connections
import control
import deployment
import local_ai
import maintenance
import media
import network
import management
import qbittorrent
import registry
import seerr
import settings
import verification
from discovery import docker, volume_inventory, DOCKER, PROBES, WUD_TASK, TaskSignal, cleanup_history, wud_hevc_overlap, admission, container_logs, graph, kuma, task_events
from environment import profiles, save_profile
from probe import CollectorMeter, observe
from monitoring import acknowledge, connection_alerts, coordinator_runs, docker_activity, docker_batch, docker_notice, docker_resume, history, incident_context, initialize, record, record_links, task_runs, trend

ROOT = Path(__file__).parent
DATA = Path(os.environ["LOCALAPPDATA"]) / "HomelabVisualizer"
PROGRAM_RELEASE = ROOT.parent == verification.APPLICATION
if not PROGRAM_RELEASE and ROOT.name.startswith("release-") and (ROOT.parent / "installation.json").is_file():
    DATA = ROOT.parent
reload_settings = threading.Event()
stopping = threading.Event()
docker_changed = threading.Event()
flare_idle = deployment.FlareIdle()
stream = None
stream_status = "Starting"
TOKEN = secrets.token_urlsafe(32)
latest = b'{"sources":{},"changes":[]}'


def inventory_graph(source,rows,*,volumes=False):
    result = graph(source,rows)
    if source=="Docker":
        if volumes:
            volume_inventory(result)
        projects = compose.deployment_map()
        for row in rows:
            service = f"{row[6]}/{row[7]}"
            if service in (deployment.PHOTO_APP,deployment.PHOTO_DB):
                peer = deployment.photo_peer(row,rows,"start" if row[4]=="exited" else "restart")
                if peer and "reason" in peer:
                    result["nodes"]["container:"+row[0]]["powerBlocker"] = peer
            if service in deployment.MAPPED_RUNTIME:
                node = result["nodes"]["container:"+row[0]]
                if (deployment.single_service(row,rows) and deployment.standard_policy(row)
                        and deployment.runtime_owner(row,projects)):
                    node["mappedRuntime"] = True
                else:
                    node["runtimeBlocker"] = "Check deployment files, container identity and restart settings."
    return result


SCAN_TIMING = ("observed","waitMs","durationMs","cpuMs")


def saved_source(db, name):
    # A collector rolled back to an older release writes the plain key again.
    row = db.execute("""SELECT s.source,s.body,t.body FROM snapshot s
                        LEFT JOIN snapshot t ON t.source=s.source||'.timing'
                        WHERE s.source IN (?,?) ORDER BY s.source LIMIT 1""",
                     (name,name+".gz")).fetchone()
    if not row:
        return None
    try:
        data = json.loads(row[1] if row[0]==name else gzip.decompress(row[1]))
    except (OSError,EOFError,zlib.error) as exc:
        raise ValueError("Invalid compressed inventory") from exc
    if row[2]:
        base,timing = json.loads(row[2])
        if base==data.get("observed"):
            for key in SCAN_TIMING:
                data.pop(key,None)
            data.update(timing)
    return data


def write_snapshot(db, name, current):
    body = json.dumps(current, separators=(",", ":"))
    if name.endswith(".gz"):
        body = gzip.compress(body.encode(),compresslevel=1,mtime=0)
    db.execute("""INSERT INTO snapshot VALUES(?,?)
                  ON CONFLICT(source) DO UPDATE SET body=excluded.body
                  WHERE snapshot.body<>excluded.body""", (name,body))


def save_source(db, name, current):
    if name in ("Windows","Events"):
        db.execute("DELETE FROM snapshot WHERE source=?", (name,))
        name += ".gz"
    # Retain a complete payload for rollback. Bind timing updates to its observation.
    previous = db.execute("SELECT body FROM snapshot WHERE source=?", (name,)).fetchone()
    if previous:
        old = json.loads(gzip.decompress(previous[0]) if name.endswith(".gz") else previous[0])
        timing = {k:current[k] for k in SCAN_TIMING if k in current}
        base = old.get("observed")
        for key in SCAN_TIMING:
            old.pop(key,None)
        old.update(timing)
        if old==current:
            write_snapshot(db,name+".timing",(base,timing))
            return
    db.execute("DELETE FROM snapshot WHERE source=?", (name+".timing",))
    write_snapshot(db,name,current)


def event_probe(db):
    records = (saved_source(db,"Events") or {}).get("records",[])
    if not records:
        return task_events
    anchor = (records[0].get("record"),records[0].get("at"))
    if all(type(n) is int and n>0 for n in anchor):
        return partial(task_events,anchor)
    return task_events


def scan(db, probes=PROBES, prior=None, *, routine=False, meter=None, task_signal=None, on_failure=None):
    start = time.monotonic()
    config = settings.read(db) if prior is None else dict(values=prior["effective"], revision=prior["revision"])
    sources = {}
    minutes = (config["values"] or {}).get("networkMinutes",0)
    if routine and minutes and "Network" in probes:
        previous = saved_source(db,"Network")
        if previous and not db.execute("""SELECT 1 FROM incidents
                WHERE uid='collector:Network' AND ended IS NULL""").fetchone():
            if 0 <= time.time()-previous["observed"] < minutes*60:
                sources["Network"] = dict(previous,reused=True)
                probes = {name:probe for name,probe in probes.items() if name!="Network"}
    interruptible = on_failure and task_signal and task_signal.subscription and probes.get("Events") is task_events
    if probes.get("Kuma") is kuma:
        saved = db.execute("""SELECT json_extract(body,'$.cursor'),json_extract(body,'$.limited')
                              FROM snapshot WHERE source='Kuma' AND json_extract(body,'$.reasonHistory')=1""").fetchone()
        cursor = json.loads(saved[0]) if saved and saved[0] else []
        if len(cursor)==(4 if saved and saved[1] else 2) and all(type(n) is int and n>0 for n in cursor):
            probes = dict(probes, Kuma=partial(kuma,cursor))
    # Serialize the Windows and Network PowerShell jobs. Scheduler queries use the native event API.
    with ThreadPoolExecutor(max_workers=1) as inventory, ThreadPoolExecutor(max_workers=2) as pool:
        pending = {}
        for source, probe in probes.items():
            if source=="Events" and probe is task_events:
                if interruptible:
                    continue
                probe = event_probe(db)
            worker = inventory if source in ("Windows", "Network") else pool
            build = partial(inventory_graph,volumes=True) if source=="Docker" and probe is docker else inventory_graph
            pending[source] = worker.submit(observe, source, probe, time.monotonic(), build, meter)
        if interruptible:
            next_read = start
            while wait(pending.values(),timeout=0.25).not_done:
                if time.monotonic()>=next_read and task_signal.changed():
                    on_failure()
                    next_read = time.monotonic()+1
            # A failure read may have advanced the cursor while the other probes were busy.
            pending["Events"] = pool.submit(observe,"Events",event_probe(db),time.monotonic(),inventory_graph,meter)
    if prior is not None:
        for name, previous in prior["sources"].items():
            if name in probes:
                continue
            sources[name] = saved_source(db,name) or dict(nodes={}, edges=[])
            if previous.get("error"):
                sources[name]["error"] = previous["error"]
            if previous.get("reused"):
                sources[name]["reused"] = True
    # Join resource samples to the same scan's Docker identity and limits.
    for source in sorted(pending,key=lambda name: name in ("Stats","WUD")):
        future = pending[source]
        previous = saved_source(db,source)
        old = previous or dict(nodes={}, edges=[])
        try:
            current = future.result()
            if source=="Windows":
                verification.cleanup_coordinator(current["nodes"])
            if source == "Network" and previous:
                network.rates(current, old)
            if source == "Events":
                task_runs(current,old,sources.get("Windows"))
                current["failureUpdates"] = "Subscribed" if task_signal and task_signal.subscription else "Polling"
            if source == "WUD":
                coordinator_runs(current,old,sources.get("Events",{}))
        except Exception as exc:
            sources[source] = dict(old, error=type(exc).__name__)
            with db:
                record(db, source, sources[source], config["values"], old)
            continue
        with db:
            record(db, source, current, config["values"], old, sources.get("Docker"))
            if previous:
                for uid in old["nodes"].keys() | current["nodes"].keys():
                    if uid.startswith(("process:","gpuEngine:")):
                        continue
                    before, after = old["nodes"].get(uid), current["nodes"].get(uid)
                    if not before or not after:
                        change = "added" if not before else "removed"
                    elif (before.get("kind")=="task" and before.get("registration") and after.get("registration")
                          and before["registration"]!=after["registration"]):
                        change = "task definition changed"
                    elif (any(before.get(k) != after.get(k) for k in ("sha256", "environment", "emptyKeys", "digest"))
                          or "limits" in before and "limits" in after and
                          any(before.get(k) != after.get(k) for k in ("limits","restartPolicy"))):
                        change = "configuration changed"
                    elif any(before.get(k) != after.get(k) for k in ("state", "health")):
                        change = "state changed"
                    else:
                        continue
                    db.execute("INSERT INTO changes VALUES(?,?,?)",
                               (current["observed"], (after or before)["name"], change))
                    db.execute("INSERT INTO events(observed,source,uid,name,change) VALUES(?,?,?,?,?)",
                               (current["observed"], source, uid, (after or before)["name"], change))
            network.edge_evidence(source,current)
            save_source(db,source,current)
        sources[source] = current
    with db:
        db.execute("BEGIN IMMEDIATE")
        if prior is None:
            connection_alerts(db,time.time())
            for uid,endpoint in verification.endpoint_checks(sources).items():
                if endpoint["status"] in ("Passed","Review"):
                    db.execute("""INSERT INTO hourly VALUES(?,?,'endpoint',?,1)
                        ON CONFLICT(hour,uid,metric) DO UPDATE SET total=total+excluded.total, count=count+1""",
                        (int(endpoint["observed"]//3600),uid,int(endpoint["status"]=="Passed")))
        if meter is not None and prior is None:
            cpu,working_set = meter.sample(config["values"]["pollSeconds"])
            db.execute("INSERT OR REPLACE INTO samples VALUES(?, 'visualizer:collector', ?, ?)",(time.time(),cpu,working_set))
        if config["revision"] == db.execute("SELECT coalesce(max(revision),0) FROM settings").fetchone()[0]:
            settings.history_expiry(db,config["values"],prune=True)
    space = prior.get("backupCapacity") if prior is not None else None
    if prior is None and (PROGRAM_RELEASE or DATA==ROOT.parent):
        try:
            space = verification.archive_capacity(db,DATA,config)
        except (OSError,RuntimeError,sqlite3.Error):
            space = None
    duration = prior["scanMs"] if prior is not None else round((time.monotonic() - start) * 1000)
    scanned_at = prior.get("scannedAt") if prior is not None else time.time()
    return encode_snapshot(db, sources, config, duration, scanned_at, space)


def encode_snapshot(db, sources, config, duration=None, scanned_at=None, space=None):
    network.correlate(sources)
    containers = sources.get("Docker",{}).get("nodes",{})
    for uid,sample in sources.get("Stats",{}).get("samples",{}).items():
        counters = sample.pop("counters",{})
        node = containers.get(uid,{})
        if node.get("state")!="running" or counters.get("started")!=node.get("started"):
            sample.pop("ioRates",None)
    if containers:
        def add_power(node,target):
            if target not in (deployment.PHOTO_DB,deployment.PHOTO_APP):
                node.pop("powerBlocker",None)
            if node.get("state") in ("running","exited") and (node.get("health") or node.get("lastHealth")) and not node.get("privileged"):
                last = control.latest(db,"power/"+target)
                node["powerActions"] = (["adopt"] if last and last[2]=="Recovery required" else
                                        ["start"] if node["state"]=="exited" else ["restart","stop"])

        for edge in sources["Docker"].get("edges",[]):
            if edge["relation"]=="instantiated by":
                node = containers[edge["b"]]
                if edge["a"].removeprefix("compose:") not in deployment.RESTART_SERVICES and not node.get("mappedRuntime"):
                    continue
                if not node.get("privileged") and node.get("restartPolicy") in deployment.POLICIES:
                    if node.get("health")=="healthy" and node.get("state")=="running":
                        node["restartTarget"] = edge["a"][8:]
                    service = edge["a"][8:]
                    if service in deployment.RESTART_SERVICES or deployment.MAPPED_RUNTIME[service][1] is not None:
                        add_power(node,service)
                        if node.get("powerBlocker") and service in (deployment.PHOTO_APP,deployment.PHOTO_DB):
                            node["powerActions"] = [a for a in node.get("powerActions",[]) if a=="adopt"
                                                    or service==deployment.PHOTO_APP and a=="stop"]
        for _,target,body,status in deployment.latest_projects(db):
            if status in ("Verified","Rolled back"):
                plan = json.loads(body)
                specs = plan["after" if status=="Verified" else "before"]
                ids = plan["verified"]["containers"]
                members = {s:containers.get("container:"+cid,{}) for s,cid in ids.items()}
                states = {s:(n.get("state"),n.get("health")) for s,n in members.items()}
                for service,node in members.items():
                    if not node:
                        continue
                    node.update(stack=target[7:],stackService=service)
                    add_power(node,target[7:]+"/"+service)
                    for action in list(node.get("powerActions",[])):
                        blocker = deployment.power_blocker(specs,states,service,action)
                        if blocker:
                            node["powerActions"].remove(action)
                            node["powerBlocker"] = dict(blocker,uid="container:"+ids[blocker["service"]])
    report = sources.get("WUD", {})
    coordinator = report.get("nodes",{}).get("coordinator:wud-v19")
    if coordinator:
        for name in [WUD_TASK] + ["\\"+task for task in coordinator["waitingFor"] if task!=WUD_TASK[1:]]:
            task = "task:" + name
            if task not in sources.get("Windows",{}).get("nodes",{}):
                task = "execution:" + name.casefold()
                if task not in sources.get("Events",{}).get("nodes",{}):
                    continue
            if name==WUD_TASK and task.startswith("task:"):
                coordinator["taskUid"] = task
            report["edges"].append(dict(a="coordinator:wud-v19",b=task,
                                        relation="coordinator task" if name == WUD_TASK else "reported wait"))
    for uid, node in sources.get("Docker", {}).get("nodes", {}).items():
        if node["kind"] != "container":
            continue
        update = "update:"+node["name"]
        if update in report.get("nodes", {}):
            edge = dict(a=update,relation="same container name",b=uid)
            try:
                started = datetime.fromisoformat(node["started"])
                if started.tzinfo and started.year>1970 and "modified" in report["nodes"][update]:
                    edge["startedAfterReport"] = started.timestamp()>report["nodes"][update]["modified"]
            except (KeyError,TypeError,ValueError,OverflowError,OSError):
                pass
            report["edges"].append(edge)
    models = sources.get("Ollama", {})
    controller = sources.get("AWAC", {})
    if ("controller:AWAC" in controller.get("nodes", {}) and not controller.get("error")
            and not models.get("error")):
        if "catalog:AWAC" in models.get("nodes", {}):
            models["edges"].append(dict(a="catalog:AWAC", relation="catalog of", b="controller:AWAC"))
        for uid, model in models.get("nodes", {}).items():
            if model["kind"] == "model" and model["state"] == "resident":
                models["edges"].append(dict(a=uid, relation="managed by", b="controller:AWAC"))
    if "Events" in sources:
        for key in ("records","cleanupRecords","hevcRecords","hevcRefresh","vhdxRecords","vhdxRefresh","guardRecords","guardRefresh","notificationRecords","notificationRefresh","defenderRecords","defenderRefresh","upgradeRecords","upgradeRefresh"):
            sources["Events"].pop(key,None)
    changes = db.execute("SELECT * FROM changes ORDER BY rowid DESC LIMIT 200").fetchall()
    if scanned_at is not None:
        with db:
            record_links(db,sources,config["values"],time.time())
    events = [dict(sequence=seq, observed=at, source=source, uid=uid, name=name, change=change,
                   **(json.loads(body) if body else {}))
              for seq, at, source, uid, name, change, body in db.execute(
                  "SELECT e.*,l.body FROM events e LEFT JOIN link_event l USING(sequence) ORDER BY e.sequence DESC LIMIT 200")]
    snapshot = dict(sources=sources, dependencies=network.dependencies(sources), effective=config["values"], revision=config["revision"],
                    scanMs=duration, scannedAt=scanned_at, changes=changes, events=events)
    snapshot.update(history(db,snapshot))
    snapshot["apiTimings"] = api_timings()
    snapshot["flareIdle"] = flare_idle.status.copy()
    snapshot["backupCapacity"] = space
    snapshot["endpoints"] = verification.endpoint_checks(sources)
    for uid,endpoint in snapshot["endpoints"].items():
        samples = snapshot["summaries"].get(uid,{}).get("endpoint")
        if samples:
            endpoint["samples"] = samples
    network.push_links(snapshot)
    for name,source in sources.items():
        network.edge_evidence(name,source)
    snapshot["taskAges"] = registry.task_age_editors(db,snapshot)
    scheduler = sources.get("Events",{})
    cleanup_history(sources.get("Windows",{}).get("nodes",{}),
                    scheduler if network.fresh(snapshot,scheduler) else None)
    windows = sources.get("Windows",{})
    if coordinator:
        coordinator.pop("hevcRisk",None)
        coordinator.pop("dockerCheck",None)
        trial = coordinator.get("trial")
        engine = sources.get("Docker",{})
        if (trial and network.fresh(snapshot,report) and network.fresh(snapshot,engine)
                and engine["observed"]>=coordinator["finished"]):
            target = containers.get(trial["container"])
            if not target or target.get("name")!="open-webui":
                check = "Reported container absent"
            elif not any(edge["a"]==trial["container"] and edge["relation"]=="uses image"
                         and edge["b"]==trial["image"] for edge in engine["edges"]):
                check = "Image unconfirmed"
            elif target.get("state")!="running" or target.get("health")!="healthy":
                check = "Health unconfirmed"
            else:
                check = "Healthy match"
            coordinator["dockerCheck"] = check
    if coordinator and network.fresh(snapshot,windows) and network.fresh(snapshot,scheduler):
        overlap = wud_hevc_overlap(windows["nodes"],scheduler)
        if overlap:
            coordinator["hevcRisk"] = overlap
    incident_context(snapshot,db)
    return json.dumps(snapshot, separators=(",", ":")).encode()


def cached_snapshot(db):
    sources = {name: dict(data, pending=True) for name in PROBES
               if (data := saved_source(db,name)) is not None}
    if sources:
        return encode_snapshot(db, sources, dict(values=None, revision=None))
    return b'{"sources":{},"changes":[]}'


@lru_cache(maxsize=1)
def compressed(body):
    return gzip.compress(body, compresslevel=3, mtime=0)


@lru_cache(maxsize=2)
def etag(body):
    return 'W/"' + hashlib.sha256(body).hexdigest() + '"'


@lru_cache(maxsize=1)
def alert_feed(body):
    snapshot = json.loads(body)
    if snapshot.get("collectorError") or snapshot.get("effective") is None:
        return b'{"effective":null}'
    fields = ("id","uid","source","opened","last_seen","ended","outcome","acknowledged")
    incidents = [{k:r.get(k) for k in fields} for r in snapshot["incidents"]]
    kuma = snapshot["sources"].get("Kuma",{})
    ids = {r["uid"] for r in incidents if r["source"] in ("Kuma","Latency")}
    nodes = {uid:dict(state=n.get("state"),heartbeat=n.get("heartbeat"))
             for uid,n in kuma.get("nodes",{}).items() if uid in ids}
    latency = {uid:dict(status=item.get("status")) for uid,item in kuma.get("latency",{}).items() if uid in ids}
    return json.dumps(dict(effective=True,incidents=incidents,sources=dict(Kuma=dict(nodes=nodes,latency=latency))),
                      separators=(",",":")).encode()


def consume_docker(db, pipe):
    # Commit complete records from one pipe read without waiting for another event.
    tail = b""
    while not stopping.is_set():
        chunk = pipe.read1(8192)
        if not chunk and not tail:
            return
        lines = (tail+chunk).split(b"\n")
        if chunk:
            # Keep only enough of an unfinished line to identify an oversized record.
            tail = lines.pop()[:255]
        if lines and docker_batch(db,lines):
            docker_changed.set()
        if not chunk:
            return


def watch_docker():
    global stream, stream_status
    args = [DOCKER, "--context", "desktop-linux", "events", "--filter", "type=container",
            "--format", "{{.TimeNano}} {{.Actor.ID}} {{.Action}}"]
    for action in ("create", "destroy", "start", "stop", "die", "restart", "oom", "pause", "unpause", "rename", "health_status"):
        args.extend(["--filter", "event="+action])
    continuous = False
    while not stopping.is_set():
        try:
            with closing(sqlite3.connect(DATA / "inventory.sqlite")) as db:
                now = int(time.time())
                since = docker_resume(db,now,continuous=continuous)
                until = now+300
                with subprocess.Popen([*args, "--since", str(since), "--until", str(until)], stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW) as process:
                    stream = process
                    watchdog = threading.Timer(315,process.terminate)
                    watchdog.start()
                    try:
                        stream_status = "Listening"
                        consume_docker(db,process.stdout)
                        if not stopping.is_set():
                            process.wait(timeout=2)
                    finally:
                        watchdog.cancel()
                        if process.poll() is None:
                            process.terminate()
                        stream = None
                if stopping.is_set() or (process.returncode == 0 and time.time() >= until-1):
                    with db:
                        db.execute("REPLACE INTO docker_checkpoint VALUES(1,?)",(min(int(time.time()),until),))
                    continuous = True
                    continue
        except (OSError, ValueError, sqlite3.Error, subprocess.TimeoutExpired):
            pass
        if stopping.is_set():
            return
        stream_status = "Disconnected · possible event gap"
        continuous = False
        try:
            with closing(sqlite3.connect(DATA / "inventory.sqlite")) as db:
                if docker_notice(db,"Stream interrupted"):
                    docker_changed.set()
        except sqlite3.Error:
            pass
        stopping.wait(15)


incident_lock = threading.Lock()
pending_reviews = {}


def review_incident(db, request, *, undo=False):
    with incident_lock:
        result = acknowledge(db,request,undo=undo)
        pending_reviews[request["id"],request["opened"]] = result["acknowledged"]
        publish_locked(latest)
        return result


def publish(body):
    with incident_lock:
        publish_locked(body)
        # A scan already in progress may have read the previous acknowledgment.
        pending_reviews.clear()


def publish_locked(body):
    global latest
    if pending_reviews:
        snapshot = json.loads(body)
        for row in snapshot.get("incidents",[]):
            key = row["id"],row["opened"]
            if key in pending_reviews:
                row["acknowledged"] = pending_reviews[key]
        body = json.dumps(snapshot,separators=(",",":")).encode()
    latest = body
    # The notification carries no inventory or credentials. The client still authenticates every read.
    name = "Local\\HomelabData-"+hashlib.sha256(str(DATA).upper().encode()).hexdigest()[:24]
    try:
        event = _winapi.OpenEventW(2,False,name)  # EVENT_MODIFY_STATE
        if not event:
            return
        try:
            _winapi.SetEvent(event)
        finally:
            _winapi.CloseHandle(event)
    except OSError:
        pass  # Dashboard closed or running in a different Windows session.


def collection_failure(body, exc):
    failed = json.loads(body)
    full = (isinstance(exc, sqlite3.Error) and getattr(exc, "sqlite_errorcode", None) == sqlite3.SQLITE_FULL
            or isinstance(exc, OSError) and exc.errno == errno.ENOSPC)
    failed["collectorError"] = "Storage full" if full else type(exc).__name__
    return json.dumps(failed).encode()


def collect():
    startup = True
    while not stopping.is_set():
        try:
            DATA.mkdir(exist_ok=True)
            with closing(sqlite3.connect(DATA / "inventory.sqlite")) as db, closing(TaskSignal()) as tasks:
                initialize(db)
                audit.writer(db,collector=True)
                if startup:
                    publish(cached_snapshot(db))
                meter = CollectorMeter()
                def publish_failure():
                    publish(scan(db,{"Events":task_events},json.loads(latest),meter=meter,task_signal=tasks))
                routine = False
                while not stopping.is_set():
                    reload_settings.clear()
                    docker_changed.clear()
                    tasks.subscribe()
                    flare_idle.tick(db)
                    publish(scan(db,routine=routine,meter=meter,task_signal=tasks,
                                 on_failure=publish_failure if meter.previous else None))
                    audit.checkpoint_history(db)
                    deadline = time.monotonic() + settings.read(db)["values"]["pollSeconds"]
                    while not stopping.is_set() and time.monotonic() < deadline:
                        if reload_settings.wait(min(0.5, max(0, deadline-time.monotonic()))):
                            break
                        changed = {}
                        if tasks.changed():
                            changed["Events"] = task_events
                        if docker_changed.is_set():
                            docker_changed.clear()
                            changed["Docker"] = PROBES["Docker"]
                        if changed:
                            publish(scan(db, changed, json.loads(latest), meter=meter,task_signal=tasks))
                            if reload_settings.wait(1):
                                break
                    routine = not reload_settings.is_set()
        except Exception as exc:
            startup = False
            publish(collection_failure(latest, exc))
            stopping.wait(15)


def save_note(db,request):
    uid,version,sealed = (request.get(k) for k in ("uid","version","sealed"))
    if (set(request)!={"uid","version","sealed"} or not isinstance(uid,str) or ":" not in uid or not 1<=len(uid)<=1024
            or not isinstance(version,str) or not isinstance(sealed,str) or len(sealed)>10240):
        raise ValueError("Invalid component note")
    if sealed and not base64.b64decode(sealed,validate=True).startswith(bytes.fromhex("01000000d08c9ddf0115d1118c7a00c04fc297eb")):
        raise ValueError("Expected a Windows-protected note")
    with db:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute("SELECT version FROM component_notes WHERE uid=?",(uid,)).fetchone()
        if version!=(current[0] if current else ""):
            raise ValueError("Note changed elsewhere. Copy your edits and reopen Notes.")
        if not sealed:
            db.execute("DELETE FROM component_notes WHERE uid=?",(uid,))
            return {"version":""}
        if not current and db.execute("SELECT count(*) FROM component_notes").fetchone()[0]>=1000:
            raise ValueError("Remove an old note first. Limit 1,000.")
        version = secrets.token_hex(16)
        db.execute("INSERT OR REPLACE INTO component_notes VALUES(?,?,?)",(uid,version,sealed))
    return {"version":version}


def save_view(db, request):
    name = request.get("name")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
        raise ValueError("Enter a view name of up to 80 characters")
    name = name.strip()
    with db:
        db.execute("BEGIN IMMEDIATE")
        if request.get("remove") is True:
            db.execute("DELETE FROM views WHERE name=?", (name,))
            return {"removed": True}
        fields = {"query": 128, "kind": 40, "health": 80, "provider": 40, "uid": 512, "note": 512}
        if any(not isinstance(request.get(k), str) or len(request[k]) > size for k, size in fields.items()):
            raise ValueError("Invalid or oversized view")
        if db.execute("SELECT count(*) FROM views").fetchone()[0] >= 50:
            raise ValueError("Remove a saved view first. Limit 50.")
        body = json.dumps({k: request[k] for k in fields})
        if not db.execute("INSERT OR IGNORE INTO views VALUES(?,?)", (name, body)).rowcount:
            raise ValueError("That view name is already in use")
    return {"saved": True}


def latency_monitors():
    return graph("Kuma",kuma(latest_only=True))["nodes"]


def watch_nodes():
    snapshot = json.loads(latest)
    source = snapshot.get("sources",{}).get("Windows",{})
    return source.get("nodes",{}) if network.fresh(snapshot,source) else {}


def restore_preview(db,request,docker):
    # A receipt identifies the change. Never take the old values or write target from the client.
    receipt_id = request.get("id")
    if type(receipt_id) is not int or not 0 < receipt_id < 2**63:
        raise ValueError("Select a receipt from History.")
    receipt = next((r for r in control.receipts(db,receipt_id=receipt_id) if r["restore"] and
                    request==dict(id=r["id"],fingerprint=r["fingerprint"])),None)
    if not receipt:
        raise ValueError("Select a current reversible receipt. Refresh History.")
    route,version = receipt["restore"],receipt["id"]
    if route=="settings":
        return settings.preview(db,dict(revision=version,values=receipt["before"]))
    body = db.execute("SELECT plan FROM control_changes WHERE id=?",(version,)).fetchone()
    plan = json.loads(body[0])
    if route=="config":
        return deployment.file_preview(db,None,plan)
    if route=="memory":
        return deployment.memory_preview(db,dict(uid=plan["identity"]["uid"],values=plan["before"]),plan)
    if route=="restart":
        return deployment.restart_preview(db,dict(uid=plan["identity"]["uid"],policy=plan["before"]),plan)
    if route=="deploy":
        return deployment.preview(db,dict(restore=plan["name"]))
    if route=="guard":
        return verification.guard_preview(db,{},restore=True)
    if route=="vhdx":
        return verification.vhdx_preview(db,{},restore=True)
    if route=="winget":
        return verification.winget_preview(db,{},plan)
    if route=="taskage":
        return verification.taskage_preview(db,dict(uid=plan["uid"],version=version,sha256=plan["proposedSha256"],values=plan["before"]))
    if route=="wsl":
        return verification.wsl_preview(db,dict(version=version,sha256=plan["proposedSha256"],values=plan["before"]))
    if route=="dns":
        return verification.dns_preview(db,dict(uid=plan["uid"],sha256=plan["proposedSha256"],ttl=plan["before"]))
    if route=="path":
        return control.path_preview(db,dict(target=plan["target"],version=version,action="set",
                                            machine=plan["machine"],user=plan["after"]),plan)
    if route in ("latency","ram","watch"):
        def previous(i,item):
            if route=="watch":
                if control.latest(db,item["target"])[0]!=i:
                    raise ValueError("A service alert changed. Review the group again.")
                return dict(target=item["target"],enabled=bool(item["before"]))
            if route=="ram":
                prior = item["before"] or {}
                if prior.get("limit",item["limit"])!=item["limit"]:
                    raise ValueError("The original RAM cap no longer matches. Review a new alert.")
                return dict(uid=item["uid"],limit=item["limit"],version=i,
                            percent=prior.get("threshold",0),required=prior.get("required",3))
            return dict(uid=item["uid"],version=i,**(item["before"] or dict(milliseconds=0,required=1)))
        draft = previous(version,plan)
        if "batch" in plan:
            changes = [previous(i,json.loads(body)) for i,body in db.execute("""SELECT id,plan FROM control_changes
                WHERE target LIKE ? AND json_extract(plan,'$.batch')=? ORDER BY id""",(route+"/%",plan["batch"]))]
            if len(changes)!=plan["batchSize"]:
                raise ValueError("Incomplete alert group. Review History.")
            draft = dict(changes=changes)
        if route=="watch":
            return control.watch_preview(db,draft,watch_nodes())
        if route=="ram":
            return control.ram_preview(db,draft,docker)
        return control.latency_preview(db,draft,latency_monitors())
    if route=="assistant":
        prior = plan["before"]
        return local_ai.preview(db,dict(version=version,modelDigest=prior["modelDigest"],
                                        values=dict(endpoint=prior["endpoint"],model=prior["model"])))
    if route=="compose":
        def reversal(revision,item):
            return dict(target=item["target"],source=item["source"],version=revision,values=item["before"])
        if "batch" in plan:
            members = db.execute("""SELECT id,plan FROM control_changes WHERE target LIKE 'compose/%'
                                  AND json_extract(plan,'$.batch')=? ORDER BY id""",(plan["batch"],))
            draft = dict(changes=[reversal(i,json.loads(p)) for i,p in members])
        else:
            draft = reversal(version,plan)
        return compose.preview(db,draft,docker)
    if route=="media":
        if "batch" in plan:
            members = [(i,json.loads(p)) for i,p in db.execute("""SELECT id,plan FROM control_changes
                WHERE target LIKE 'media/%' AND outcome='Verified' AND json_extract(plan,'$.batch')=? ORDER BY id""",
                (plan["batch"],))]
            if len(members)!=plan["batchSize"]:
                raise ValueError("Incomplete media receipt group. Review History.")
            changes = []
            for i,member in members:
                change = dict(app=member["app"],source=member["afterSource"],revision=i,action="set",values=member["before"])
                if "section" in member:
                    change["section"] = member["section"]
                changes.append(change)
            return media.preview(db,dict(changes=changes),docker)
        section = plan.get("section")
        current,_ = media.verified_read(db,plan["app"],docker,section)
        if plan["app"] in media.APPS:
            for key in current["values"].keys() - plan["after"].keys():
                plan["before"][key] = plan["after"][key] = current["values"][key]
        if media.instance(current)!=plan["instance"] or current["values"]!=plan["after"]:
            raise ValueError("Application identity or preferences changed. Review the current settings.")
        return media.preview(db,dict(app=plan["app"],section=section,source=current["source"],
            revision=version,action="set",values=plan["before"]),docker)
    if route=="windows" and plan.get("emptyOverride") and "batch" not in plan:
        return control.empty_override_preview(db,[plan["target"]],[(version,plan)])
    def reverse_preference(i,item):
        return dict(target=item["target"],version=i,action="set",observed=item["after"],value=item["before"])
    draft = reverse_preference(version,plan)
    if route=="startup":
        return control.startup_preview(db,dict(draft,binding=plan["binding"]))
    if "batch" in plan:
        members = [(i,json.loads(p)) for i,p in db.execute("""SELECT id,plan FROM control_changes
            WHERE target LIKE 'user/%' AND outcome='Verified' AND json_extract(plan,'$.batch')=? ORDER BY id""",
            (plan["batch"],))]
        if len(members)!=plan["batchSize"]:
            raise ValueError("Incomplete Windows receipt group. Review History.")
        if plan.get("emptyOverride"):
            return control.empty_override_preview(db,[p["target"] for _,p in members],members)
        review = control.preview(db,dict(changes=[reverse_preference(i,p) for i,p in members]))
        for (_,item),change in zip(members,review["plan"]["changes"]):
            if change["source"]["machine"]!=item["source"]["machine"]:
                raise ValueError("Machine override changed. Review both scopes before restoring.")
        return review
    review = control.preview(db,draft)
    if review["plan"]["source"] != {**plan["source"],plan["scope"]:plan["after"]}:
        raise ValueError("Windows override changed. Review both scopes before restoring.")
    return review


# No route, request body, headers or component identifiers enter timing history.
API_TIMES = deque(maxlen=1024)


def api_timings():
    now = time.monotonic()
    rows = [row for row in API_TIMES.copy() if now-900<=row[0]<=now]
    result = dict(observed=time.time(),windowSeconds=900,limit=API_TIMES.maxlen)
    for group in ("read","post","unchanged"):
        values = sorted(ms for _,kind,ms,_ in rows if kind==group)
        if values:
            result[group] = dict(samples=len(values),peakMs=values[-1],
                                 errors=sum(failed for _,kind,_,failed in rows if kind==group))
            if len(values)>=20:
                result[group]["p95Ms"] = values[(95*len(values)-1)//100]
    return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def authorized(self):
        valid = secrets.compare_digest(self.headers.get("Authorization", "").encode(),
                                       ("Bearer " + TOKEN).encode())
        if valid:
            self.api_start = time.monotonic()
        return valid

    def send_response(self, code, message=None):
        started = getattr(self,"api_start",None)
        if started is not None:
            self.api_start = None
            now = time.monotonic()
            group = "unchanged" if code==304 else "read" if self.command=="GET" else "post"
            API_TIMES.append((now,group,round((now-started)*1000,2),code>=400))
        super().send_response(code,message)

    def local_host(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def do_POST(self):
        if not self.local_host() or self.headers.get("Origin") not in (
                None, f"http://127.0.0.1:{self.server.server_port}"):
            return self.send_error(403)
        if not self.authorized():
            return self.send_error(401)
        if self.path not in ("/api/settings/preview", "/api/settings/apply", "/api/brief", "/api/explain",
                             "/api/assistant/preview", "/api/assistant/apply",
                             "/api/awac/options", "/api/awac/policy", "/api/awac/preview", "/api/awac/apply",
                             "/api/acknowledge", "/api/unacknowledge", "/api/stop", "/api/notes", "/api/views", "/api/profiles", "/api/verification",
                             "/api/compose/preview", "/api/compose/apply", "/api/compose/review", "/api/compose/survey",
                             "/api/deploy/syntax", "/api/deploy/profiles", "/api/deploy/preview", "/api/deploy/apply",
                             "/api/power/preview", "/api/power/apply",
                             "/api/idle/preview", "/api/idle/apply",
                             "/api/restart/preview", "/api/restart/apply",
                             "/api/memory/preview", "/api/memory/apply",
                             "/api/config/preview", "/api/config/apply",
                             "/api/compose/runner-override", "/api/compose/check-save", "/api/compose/save-backup", "/api/deploy/backup",
                             "/api/guard/preview", "/api/guard/apply",
                             "/api/vhdx/preview", "/api/vhdx/apply",
                             "/api/winget/preview", "/api/winget/apply",
                             "/api/wsl/preview", "/api/wsl/apply",
                             "/api/taskage/preview", "/api/taskage/apply",
                             "/api/dns/review", "/api/dns/preview", "/api/dns/apply",
                             "/api/ram/preview", "/api/ram/apply",
                             "/api/latency/preview", "/api/latency/apply",
                             "/api/watch/preview", "/api/watch/apply",
                             "/api/startup/preview", "/api/service/preview", "/api/service/apply", "/api/management/preview", "/api/management/apply", "/api/maintenance", "/api/history", "/api/history/preview",
                             "/api/seerr/preview", "/api/seerr/apply", "/api/backups",
                             "/api/qbittorrent/preview", "/api/qbittorrent/apply",
                             "/api/jellyfin/preview", "/api/jellyfin/apply",
                             "/api/windows/preview", "/api/windows/apply", "/api/media/preview", "/api/media/apply",
                             "/api/media/check-backup", "/api/trend", "/api/container-logs"):
            return self.send_error(404)
        if self.headers.get("Content-Type") != "application/json":
            return self.send_error(415)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            limit = (65536 if self.path in ("/api/config/preview","/api/config/apply","/api/deploy/syntax","/api/deploy/profiles","/api/deploy/preview","/api/deploy/apply","/api/latency/apply","/api/ram/apply","/api/watch/preview","/api/watch/apply") else 32768 if self.path in ("/api/media/apply","/api/management/apply") else
                     16384 if self.path in ("/api/notes","/api/compose/preview","/api/compose/apply","/api/latency/preview","/api/ram/preview") else 4096)
            if not 0 < size <= limit:
                return self.send_error(413)
            request = json.loads(self.rfile.read(size))
            if not isinstance(request, dict):
                raise ValueError("Expected an object")
            if self.path == "/api/stop":
                if request != {"stop": "HomelabVisualizer"}:
                    raise ValueError("Expected explicit stop")
                if not control.LOCK.acquire(blocking=False):
                    raise ValueError("Change in progress. Wait for the receipt before stopping.")
                stopping.set()
                reload_settings.set()
                try:
                    self.respond(b'{"stopping":true}')
                finally:
                    self.server.shutdown()
                return
            if self.path == "/api/deploy/syntax":
                return self.respond(json.dumps(deployment.draft_syntax(request)).encode())
            if self.path == "/api/container-logs":
                return self.respond(json.dumps(container_logs(request,json.loads(latest))).encode())
            if self.path in ("/api/brief", "/api/explain"):
                if not isinstance(request.get("id"), str):
                    raise ValueError("Choose a component")
                snapshot = json.loads(latest)
                if self.path == "/api/brief":
                    result = local_ai.brief(snapshot, request["id"])
                    with closing(sqlite3.connect(DATA / "inventory.sqlite")) as db:
                        result["preferences"] = local_ai.preferences(db)
                else:
                    result = local_ai.explain(snapshot, request, admission)
                return self.respond(json.dumps(result).encode())
            with closing(sqlite3.connect(DATA / "inventory.sqlite")) as db:
                if self.path.endswith(("/apply","/preview","/backup","/save-backup")) or self.path=="/api/backups":
                    audit.writer(db)
                if self.path == "/api/trend":
                    result = trend(db, request)
                elif self.path == "/api/verification":
                    if request != {"run": True}:
                        raise ValueError("Expected a verification request")
                    audit.checkpoint_history(db,refresh=True)
                    verification.run(db,ROOT,json.loads(latest),PROBES)
                    result = verification.report(db,ROOT,json.loads(latest))
                elif self.path == "/api/maintenance":
                    if request == {"check":"whispersubs"}:
                        result = maintenance.sync_check(json.loads(latest))
                    elif request == {"check":"waits"}:
                        result = maintenance.wait_check(json.loads(latest))
                    elif request == {"run":True}:
                        result = maintenance.run(db,json.loads(latest),PROBES["Docker"])
                    else:
                        raise ValueError("Expected a maintenance review request")
                elif self.path == "/api/history":
                    target = request.get("target")
                    if set(request)!={"target"} or not isinstance(target,str) or not 1 <= len(target) <= 512:
                        raise ValueError("Choose one settings target.")
                    result = audit.history(db,target)
                elif self.path == "/api/history/preview":
                    result = restore_preview(db,request,PROBES["Docker"])
                elif self.path == "/api/awac/policy":
                    result = local_ai.rp_policy_command("rp-policy-read")
                elif self.path == "/api/awac/options":
                    result = local_ai.residency_options()
                elif self.path == "/api/awac/preview":
                    result = local_ai.residency_preview(db,request)
                elif self.path == "/api/awac/apply":
                    result = local_ai.residency_apply(db,request)
                elif self.path == "/api/assistant/preview":
                    result = local_ai.preview(db,request)
                elif self.path == "/api/assistant/apply":
                    result = local_ai.apply(db,request)
                elif self.path == "/api/watch/preview":
                    result = control.watch_preview(db,request,watch_nodes())
                elif self.path == "/api/watch/apply":
                    result = control.watch_apply(db,request,watch_nodes())
                    reload_settings.set()
                elif self.path == "/api/latency/preview":
                    result = control.latency_preview(db,request,latency_monitors())
                elif self.path == "/api/latency/apply":
                    result = control.latency_apply(db,request,latency_monitors())
                    reload_settings.set()
                elif self.path == "/api/ram/preview":
                    result = control.ram_preview(db,request,PROBES["Docker"])
                elif self.path == "/api/ram/apply":
                    result = control.ram_apply(db,request,PROBES["Docker"])
                    reload_settings.set()
                elif self.path == "/api/compose/survey":
                    if request != {"run":True}:
                        raise ValueError("Expected a Compose review request")
                    result = compose.survey(db,PROBES["Docker"])
                elif self.path == "/api/guard/preview":
                    result = verification.guard_preview(db,request)
                elif self.path == "/api/guard/apply":
                    result = verification.apply_config(db,request,"guard",verification.GUARD_SCRIPT)
                elif self.path == "/api/vhdx/preview":
                    result = verification.vhdx_preview(db,request)
                elif self.path == "/api/vhdx/apply":
                    result = verification.apply_config(db,request,"vhdx",verification.VHDX_SCRIPT)
                elif self.path == "/api/winget/preview":
                    result = verification.winget_preview(db,request)
                elif self.path == "/api/winget/apply":
                    result = verification.winget_apply(db,request)
                elif self.path == "/api/taskage/preview":
                    result = verification.taskage_preview(db,request)
                elif self.path == "/api/taskage/apply":
                    result = verification.taskage_apply(db,request)
                elif self.path == "/api/wsl/preview":
                    result = verification.wsl_preview(db,request)
                elif self.path == "/api/wsl/apply":
                    result = verification.wsl_apply(db,request)
                elif self.path == "/api/dns/review":
                    result = verification.review_dns(request)
                elif self.path == "/api/dns/preview":
                    result = verification.dns_preview(db,request)
                elif self.path == "/api/dns/apply":
                    result = verification.dns_apply(db,request)
                elif self.path == "/api/config/preview":
                    result = deployment.file_preview(db,request)
                elif self.path == "/api/config/apply":
                    result = deployment.file_apply(db,request)
                    docker_changed.set()
                elif self.path == "/api/power/preview":
                    result = deployment.power_preview(db,request)
                elif self.path == "/api/power/apply":
                    result = deployment.power_apply(db,request)
                    docker_changed.set()
                elif self.path == "/api/idle/preview":
                    result = deployment.idle_preview(db,request)
                elif self.path == "/api/idle/apply":
                    result = deployment.idle_apply(db,request)
                    reload_settings.set()
                elif self.path == "/api/memory/preview":
                    result = deployment.memory_preview(db,request)
                elif self.path == "/api/memory/apply":
                    result = deployment.runtime_apply(db,request,"memory")
                elif self.path == "/api/restart/preview":
                    result = deployment.restart_preview(db,request)
                elif self.path == "/api/restart/apply":
                    result = deployment.restart_apply(db,request)
                    docker_changed.set()
                elif self.path == "/api/deploy/profiles":
                    result = deployment.project_profiles(db,request)
                elif self.path == "/api/deploy/preview":
                    result = deployment.preview(db,request,root=ROOT)
                elif self.path == "/api/deploy/apply":
                    result = deployment.apply(db,request,root=ROOT)
                    docker_changed.set()
                elif self.path == "/api/compose/runner-override":
                    result = compose.runner_override(db,request,PROBES["Docker"])
                elif self.path == "/api/compose/review":
                    result = compose.review(db,request,PROBES["Docker"])
                    result["fileEditable"] = bool(result.get("override") and deployment.canonical_service(
                        result["target"],result["policy"],result["fileChain"]))
                    if result.get("aliasDraft") and result["health"]=="healthy" and deployment.canonical_service(
                            result["target"],result["policy"],result["fileChain"]):
                        service = result["target"].split("/")[-1]
                        if (service in deployment.FILE_ALIASES and result["model"]["aliasChanges"]==[
                                dict(network="homelab-network",alias="local-"+service,side="Docker only")]):
                            result["aliasKey"] = deployment.FILE_ALIASES[service][0]
                    if result["model"].get("aliasChanges"):
                        network.alias_consumers(json.loads(latest),result["uid"],result["model"]["aliasChanges"])
                elif self.path == "/api/compose/check-save":
                    result = compose.check_save_volume(request,PROBES["Docker"],
                        lambda live,image: verification.pocket_coverage(db,ROOT,live,image))
                elif self.path in ("/api/compose/save-backup","/api/deploy/backup"):
                    result = verification.workload_backup(db,ROOT,request,PROBES["Docker"],stack=self.path=="/api/deploy/backup")
                elif self.path == "/api/compose/preview":
                    result = compose.preview(db, request, PROBES["Docker"])
                elif self.path == "/api/compose/apply":
                    result = compose.apply(db, request, PROBES["Docker"])
                elif self.path == "/api/backups":
                    result = verification.backup(db,ROOT,request)
                elif self.path.startswith(("/api/seerr/","/api/qbittorrent/","/api/jellyfin/")):
                    adapter = {"seerr":seerr,"qbittorrent":qbittorrent,"jellyfin":media.Jellyfin}[self.path.split("/")[2]]
                    action = connections.preview if self.path.endswith("/preview") else connections.apply
                    result = action(db,adapter,request,PROBES["Docker"])
                elif self.path == "/api/media/check-backup":
                    result = verification.selected_backup(request,PROBES["Docker"])
                elif self.path == "/api/media/preview":
                    result = media.preview(db, request, PROBES["Docker"])
                elif self.path == "/api/media/apply":
                    result = media.apply(db, request, PROBES["Docker"])
                elif self.path in ("/api/management/preview","/api/management/apply"):
                    result = management.manage(db,request,self.path.endswith("/apply"))
                elif self.path == "/api/service/preview":
                    result = media.service_preview(db,request)
                elif self.path == "/api/service/apply":
                    result = media.service_apply(db,request)
                elif self.path == "/api/startup/preview":
                    result = control.startup_preview(db, request)
                elif self.path == "/api/windows/preview":
                    result = control.preview(db, request)
                elif self.path == "/api/windows/apply":
                    result = control.apply(db, request)
                    reload_settings.set()
                elif self.path == "/api/notes":
                    result = save_note(db,request)
                elif self.path == "/api/views":
                    result = save_view(db, request)
                elif self.path == "/api/profiles":
                    result = dict(profiles=save_profile(db,request))
                elif self.path in ("/api/acknowledge","/api/unacknowledge"):
                    result = review_incident(db,request,undo=self.path=="/api/unacknowledge")
                elif self.path.endswith("/preview"):
                    result = settings.preview(db, request)
                else:
                    if not control.LOCK.acquire(blocking=False):
                        raise ValueError("Wait for the current operation before changing visualizer settings.")
                    try:
                        result = settings.apply(db, request, root=ROOT)
                    finally:
                        control.LOCK.release()
                    reload_settings.set()
                if self.path.endswith(('/apply','/backup','/save-backup')):
                    audit.checkpoint_history(db)
        except (ValueError, RecursionError) as exc:
            return self.respond(json.dumps({"error": str(exc)}).encode(), status=400)
        except (sqlite3.Error, OSError, subprocess.SubprocessError):
            return self.send_error(503)
        self.respond(json.dumps(result).encode())

    def do_GET(self):
        if not self.local_host():
            return self.send_error(403)
        if self.path in ("/api/topology", "/api/alerts", "/api/settings", "/api/notes", "/api/views", "/api/activity", "/api/windows", "/api/windows/path", "/api/environment",
                         "/api/media", "/api/history", "/api/compose", "/api/profiles", "/api/verification", "/api/windows/path/tools",
                         "/api/verification/progress", "/api/backups", "/api/startup", "/api/schedules", "/api/maintenance", "/api/registry", "/api/deploy"):
            if not self.authorized():
                return self.send_error(401)
            if self.path == "/api/verification/progress":
                return self.respond(json.dumps(verification.RUN_PROGRESS).encode())
            if self.path == "/api/schedules":
                try:
                    return self.respond(json.dumps(control.maintenance_schedules()).encode())
                except ValueError as exc:
                    return self.respond(json.dumps({"error":str(exc)}).encode(), status=503)
            if self.path in ("/api/topology","/api/alerts"):
                body = latest if self.path=="/api/topology" else alert_feed(latest)
                tag = etag(body)
                if self.headers.get("If-None-Match") == tag:
                    self.send_response(304)
                    self.send_header("ETag", tag)
                    self.end_headers()
                    return
                if self.path=="/api/alerts":
                    return self.respond(body,tag=tag)
                use_gzip = "gzip" in {v.strip().lower() for v in self.headers.get("Accept-Encoding", "").split(",")}
                return self.respond(compressed(body) if use_gzip else body, tag=tag, encoded=use_gzip)
            try:
                with closing(sqlite3.connect(DATA / "inventory.sqlite")) as db:
                    if self.path == "/api/activity":
                        return self.respond(json.dumps(dict(docker_activity(db),status=stream_status,apiTimings=api_timings(),
                            ai=dict(local_ai.USAGE),busy=local_ai.LOCK.locked())).encode())
                    if self.path in ("/api/registry","/api/environment"):
                        index = registry.read(db, PROBES["Docker"], json.loads(latest), self.path=="/api/environment")
                        return self.respond(json.dumps(index).encode())
                    if self.path == "/api/backups":
                        return self.respond(json.dumps(verification.archives(db,ROOT)).encode())
                    if self.path == "/api/deploy":
                        return self.respond(json.dumps(dict(deployment.projects(db),networkGuard=verification.guard_status())).encode())
                    if self.path == "/api/maintenance":
                        return self.respond(json.dumps(maintenance.saved(db)).encode())
                    if self.path == "/api/compose":
                        return self.respond(json.dumps(deployment.compose_settings(db, PROBES["Docker"]())).encode())
                    if self.path == "/api/verification":
                        return self.respond(json.dumps(verification.report(db,ROOT,json.loads(latest))).encode())
                    if self.path == "/api/media":
                        try:
                            containers = PROBES["Docker"]()
                        except (OSError,subprocess.SubprocessError):
                            containers = []
                        return self.respond(json.dumps(media.registry(db,containers,PROBES["Docker"])).encode())
                    if self.path == "/api/startup":
                        return self.respond(json.dumps(control.startup_registry(db)).encode())
                    if self.path in ("/api/windows/path","/api/windows/path/tools"):
                        return self.respond(json.dumps(control.path_report(db,tools=self.path.endswith("/tools"))).encode())
                    if self.path == "/api/windows":
                        return self.respond(json.dumps(control.registry(db)).encode())
                    if self.path == "/api/history":
                        return self.respond(json.dumps(audit.history(db)).encode())
                    if self.path == "/api/profiles":
                        return self.respond(json.dumps(dict(profiles=profiles(db))).encode())
                    if self.path == "/api/notes":
                        notes = {uid:dict(version=v,sealed=s) for uid,v,s in db.execute("SELECT uid,version,sealed FROM component_notes")}
                        return self.respond(json.dumps(dict(notes=notes)).encode())
                    if self.path == "/api/views":
                        rows = db.execute("SELECT name,body FROM views ORDER BY name COLLATE NOCASE")
                        return self.respond(json.dumps([dict(name=k, **json.loads(v)) for k,v in rows]).encode())
                    return self.respond(json.dumps(dict(schema=settings.SCHEMA, **settings.read(db))).encode())
            except (sqlite3.Error, OSError, subprocess.SubprocessError, ValueError):
                return self.send_error(503)
        return self.respond(b'{"error":"Not found"}',status=404)

    def respond(self, body, status=200, tag=None, encoded=False):
        self.send_response(status)
        if tag:
            self.send_header("ETag", tag)
            self.send_header("Vary", "Accept-Encoding")
        if encoded:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; object-src 'none'")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def open_window(background=False):
    if background and not PROGRAM_RELEASE and ROOT.parent!=Path(os.environ["LOCALAPPDATA"])/"HomelabVisualizer":
        return
    desktop = ROOT/"HLV.exe"
    if not desktop.is_file():
        raise RuntimeError("Run Build-Desktop.ps1 first or use --background for collection only")
    if (PROGRAM_RELEASE or DATA == ROOT.parent) and verification.installed(ROOT)[0] != "Passed":
        raise RuntimeError("Unable to verify installed application files")
    subprocess.Popen([desktop,"--tray"] if background else [desktop],cwd=ROOT,close_fds=True)


def launch():
    background = "--background" in sys.argv
    if verification.collector_elevated():
        message = "Start HLV from the Start menu without Run as administrator."
        if not background and sys.stderr is None:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None,message,"HLV",0x30)
        raise SystemExit(message)
    DATA.mkdir(exist_ok=True)
    session = DATA / "session.json"
    with (DATA / "instance.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            open_window(background)
            return
        session.unlink(missing_ok=True)
        serve(session, background)


def serve(session, background):
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        with closing(sqlite3.connect(DATA / "inventory.sqlite")) as db:
            initialize(db)
            global audit
            audit = control.ReceiptAudit(db)
            audit.checkpoint_history(db,refresh=True)
            if audit.valid(db):
                audit.writer(db)
                control.reconcile(db)
                audit.checkpoint_history(db)
        watcher = threading.Thread(target=watch_docker, daemon=True)
        watcher.start()
        worker = threading.Thread(target=collect, daemon=True)
        worker.start()
        try:
            draft = session.with_suffix(".new")
            draft.write_text(json.dumps(dict(port=server.server_port, protected=control.protect_token(TOKEN), pid=os.getpid())))
            draft.replace(session)
            open_window(background)
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stopping.set()
            reload_settings.set()
            active_stream = stream
            if active_stream and active_stream.poll() is None:
                active_stream.terminate()
            watcher.join(3)
            session.unlink(missing_ok=True)
            worker.join(25)


if __name__ == "__main__":
    host = ROOT/"HLV.Collector.exe"
    if PROGRAM_RELEASE and host.is_file() and not verification.collector_elevated():
        if verification.installed(ROOT)[0] != "Passed":
            raise RuntimeError("Unable to verify collector release")
        subprocess.Popen([host] + (["--background"] if "--background" in sys.argv else []),
                         cwd=ROOT,close_fds=True,creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        launch()
