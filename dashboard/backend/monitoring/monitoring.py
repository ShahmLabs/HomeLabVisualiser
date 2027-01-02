"""Summary: Record collector events.
Description: Record collector events. Derive trends, alerts and scheduler history.
Name: monitoring.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Application
Trigger: Collector import
Parameters: No CLI. Use the typed arguments of the requested operation.
Dependencies: Python and collections, datetime, statistics, math, discovery, network, settings, hashlib, json, ntpath, time, re, control
Permissions: Collector user with access to collector metrics, Docker events and task samples
Inputs: Collector metrics, Docker events and task samples
Outputs: Persisted observations and time-series reports
Logging: Collector diagnostics and caller error handling
ExitCodes: Library functions return values or raise exceptions
SideEffects: Writes monitoring data to the local database
Recovery: Restore the inventory backup if stored history is damaged
Example: Import monitoring from the visualiser runtime
"""
import hashlib
import json
import ntpath
import time
import re
from collections import defaultdict
from datetime import datetime
from statistics import linear_regression, median
from math import ceil

import control
from discovery import WUD_WAIT_LABELS, CLEANUP_PEERS, SYNC_PASS, SYNC_TASK, UPDATE_TASK, WUD_TASK, HEVC_TASK, hevc_evidence, task_result_hint, SONARR_WORKER, sonarr_evidence, VHDX_TASK, WUD_GUARD, vhdx_evidence, scheduler_records, update_failures
from discovery import UX_TASK, UX_PROGRAM, DEFENDER_TASK, defender_skip, defender_interruption
from network import fresh, heartbeat_check, monitor_targets
from settings import initialize_settings


def initialize(db):
    initialize_settings(db)
    control.initialize(db)
    db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS snapshot(source TEXT PRIMARY KEY, body TEXT);
        CREATE TABLE IF NOT EXISTS changes(observed REAL, name TEXT, change TEXT);
        CREATE TABLE IF NOT EXISTS hardware(observed REAL PRIMARY KEY, body TEXT);
        CREATE TABLE IF NOT EXISTS containerIo(
            observed REAL, uid BLOB, measured REAL, receive REAL, send REAL, read REAL, write REAL,
            rxPackets REAL, txPackets REAL, rxDropped INTEGER, txDropped INTEGER, rxErrors INTEGER, txErrors INTEGER,
            PRIMARY KEY(observed,uid)
        ) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS samples(
            observed REAL, uid TEXT, cpu REAL, memory REAL, PRIMARY KEY(observed, uid)
        );
        CREATE INDEX IF NOT EXISTS sample_series ON samples(uid, observed);
        CREATE TABLE IF NOT EXISTS heartbeats(
            uid TEXT, observed INTEGER, latency REAL, state TEXT, PRIMARY KEY(uid, observed)
        ) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS heartbeat_reason(
            uid TEXT, observed INTEGER, reason TEXT, PRIMARY KEY(uid, observed)
        ) WITHOUT ROWID;
        CREATE TRIGGER IF NOT EXISTS prune_heartbeat_reason AFTER DELETE ON heartbeats WHEN OLD.state='down'
            BEGIN DELETE FROM heartbeat_reason WHERE uid=OLD.uid AND observed=OLD.observed; END;
        CREATE INDEX IF NOT EXISTS heartbeat_expiry ON heartbeats(observed);
        CREATE TABLE IF NOT EXISTS incidents(
            id INTEGER PRIMARY KEY, source TEXT, uid TEXT, name TEXT,
            symptom TEXT, opened REAL, last_seen REAL, ended REAL, outcome TEXT
        );
        CREATE UNIQUE INDEX IF NOT EXISTS active ON incidents(source, uid) WHERE ended IS NULL;
        CREATE TABLE IF NOT EXISTS incident_findings(
            incident INTEGER PRIMARY KEY, opened REAL NOT NULL, body TEXT NOT NULL
        );
        CREATE TRIGGER IF NOT EXISTS expire_finding AFTER DELETE ON incidents
        BEGIN DELETE FROM incident_findings WHERE incident=OLD.id; END;
        CREATE TABLE IF NOT EXISTS hourly(
            hour INTEGER, uid TEXT, metric TEXT, total REAL, count INTEGER, PRIMARY KEY(hour,uid,metric)
        );
        CREATE TABLE IF NOT EXISTS forecasts(
            target INTEGER, uid TEXT, metric TEXT, issued REAL, estimate REAL, low REAL, high REAL, unit TEXT,
            PRIMARY KEY(target,uid,metric)
        );
        CREATE TABLE IF NOT EXISTS acknowledgments(
            incident INTEGER PRIMARY KEY, opened REAL, acknowledged REAL
        );
        CREATE TABLE IF NOT EXISTS events(
            sequence INTEGER PRIMARY KEY AUTOINCREMENT, observed REAL, source TEXT, uid TEXT,
            name TEXT, change TEXT
        );
        CREATE TABLE IF NOT EXISTS link_baseline(source TEXT PRIMARY KEY, body TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS link_event(sequence INTEGER PRIMARY KEY, body TEXT NOT NULL);
        CREATE TRIGGER IF NOT EXISTS prune_link_event AFTER DELETE ON events
            BEGIN DELETE FROM link_event WHERE sequence=OLD.sequence; END;
        CREATE TABLE IF NOT EXISTS views(name TEXT PRIMARY KEY, body TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS component_notes(uid TEXT PRIMARY KEY, version TEXT NOT NULL, sealed TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS verification(
            id INTEGER PRIMARY KEY AUTOINCREMENT, checked REAL, version INTEGER, results TEXT
        );
        CREATE TABLE IF NOT EXISTS archive_checks(
            name TEXT PRIMARY KEY, modified INTEGER, size INTEGER, checked REAL, result TEXT
        );
        CREATE TABLE IF NOT EXISTS maintenance_review(
            id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS profiles(
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE COLLATE NOCASE NOT NULL,
            project TEXT NOT NULL, parent INTEGER, settings TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS docker_events(
            sequence INTEGER PRIMARY KEY AUTOINCREMENT, nanos INTEGER, uid TEXT, action TEXT, received REAL,
            UNIQUE(nanos,uid,action)
        );
        CREATE TABLE IF NOT EXISTS docker_notices(
            sequence INTEGER PRIMARY KEY AUTOINCREMENT, observed REAL, last_seen REAL,
            reason TEXT, occurrences INTEGER
        );
        CREATE TABLE IF NOT EXISTS docker_checkpoint(id INTEGER PRIMARY KEY, observed INTEGER);
    """)


def record_links(db, sources, config, at):
    snapshot = dict(sources=sources,effective=config)
    for source,relation,inputs in (
        ("Proxy","proxies to",("Proxy","Docker")),
        ("Kuma","possible monitor target",("Kuma","Docker","Proxy")),
        ("Ollama","managed by",("Ollama","AWAC")),
    ):
        if not all(key in sources and fresh(snapshot,sources[key]) for key in inputs):
            continue
        if "Proxy" in inputs and sources["Proxy"].get("skipped"):
            continue
        current = sources[source]
        links = {}
        for edge in current.get("edges",[]):
            if edge["relation"]!=relation:
                continue
            uid,target = edge["a"],edge["b"]
            peer = next(sources[k]["nodes"][target] for k in inputs if target in sources[k]["nodes"])
            port = edge.get("internal","")
            if source=="Kuma":
                port = str(current["nodes"][uid]["port"])
            links[uid] = dict(name=current["nodes"][uid]["name"],peer=target,
                              peerName=peer["name"],relation=relation,endpoint=port)
        prior = db.execute("SELECT body FROM link_baseline WHERE source=?",(source,)).fetchone()
        if prior:
            old = json.loads(prior[0])
            if old==links:
                continue
            for uid in sorted(old.keys() | links.keys()):
                before,after = old.get(uid),links.get(uid)
                if before and after and (before["peer"],before["endpoint"])==(after["peer"],after["endpoint"]):
                    continue
                change = "match changed" if before and after else "match found" if after else "match lost"
                seq = db.execute("INSERT INTO events(observed,source,uid,name,change) VALUES(?,?,?,?,?)",
                                 (at,source,uid,(after or before)["name"],change)).lastrowid
                db.execute("INSERT INTO link_event VALUES(?,?)",(seq,json.dumps(dict(before=before,after=after))))
        db.execute("REPLACE INTO link_baseline VALUES(?,?)",(source,json.dumps(links)))


def docker_event(db, line):
    match = re.fullmatch(r"(\d{19}) ([0-9a-f]{64}) (create|destroy|start|stop|die|restart|oom|pause|unpause|rename|"
                         r"health_status: (?:healthy|unhealthy|starting))", line.strip())
    if not match:
        raise ValueError("Unexpected lifecycle event")
    nanos, identity, action = match.groups()
    received = time.time()
    if int(nanos) > min(2**63-1,(received+5)*1e9):
        raise ValueError("Docker clock ahead")
    inserted = db.execute("""INSERT OR IGNORE INTO docker_events(nanos,uid,action,received)
                             VALUES(?,?,?,?)""", (int(nanos), "container:"+identity, action, received))
    return bool(inserted.rowcount)


def docker_batch(db,lines):
    changed = False
    rejected = defaultdict(int)
    with db:
        for line in lines:
            if len(line)>=255:
                rejected["Oversized event"] += 1
                continue
            try:
                changed |= docker_event(db,line.decode("ascii"))
            except ValueError as exc:
                rejected["Docker clock ahead" if str(exc)=="Docker clock ahead" else "Invalid event"] += 1
        if changed:
            db.execute("DELETE FROM docker_events WHERE sequence <= (SELECT sequence FROM docker_events ORDER BY sequence DESC LIMIT 1 OFFSET 500)")
    for reason,count in rejected.items():
        changed |= docker_notice(db,reason,count)
    return changed


def docker_notice(db, reason, count=1):
    # Never retain rejected output. Count repeated attempts, including replay, in a one-minute window.
    now = time.time()
    with db:
        repeat = db.execute("""UPDATE docker_notices SET occurrences=occurrences+?,last_seen=?
                               WHERE reason=? AND observed BETWEEN ? AND ?""",(count,now,reason,now-60,now))
        if repeat.rowcount:
            return False
        db.execute("INSERT INTO docker_notices(observed,last_seen,reason,occurrences) VALUES(?,?,?,?)",(now,now,reason,count))
        db.execute("DELETE FROM docker_notices WHERE sequence <= (SELECT max(sequence)-50 FROM docker_notices)")
    return True


def docker_activity(db):
    notices = [dict(sequence=seq,observed=start,lastSeen=end,reason=reason,occurrences=count)
               for seq,start,end,reason,count in db.execute("SELECT * FROM docker_notices ORDER BY last_seen DESC,sequence DESC")]
    checkpoint = db.execute("SELECT observed FROM docker_checkpoint WHERE id=1").fetchone()
    receipts = db.execute("SELECT * FROM docker_events ORDER BY sequence DESC LIMIT 500").fetchall()
    events = [dict(sequence=seq, observed=nanos/1e9, uid=uid, action=action, received=received,
                   delayMs=round(1000*(received-nanos/1e9)))
              for seq,nanos,uid,action,received in receipts[:50]]
    delays = sorted((received-nanos/1e9)*1000 for _,nanos,_,_,received in receipts if received>=nanos/1e9)
    delivery = dict(samples=len(delays),clockAhead=len(receipts)-len(delays),
                    atLeastTwoSeconds=sum(ms>=2000 for ms in delays))
    if receipts:
        delivery.update(firstReceipt=receipts[-1][4],lastReceipt=receipts[0][4])
    if delays:
        delivery.update(medianMs=round(median(delays),2),p95Ms=round(delays[ceil(.95*len(delays))-1],2),
                        peakMs=round(delays[-1],2))
    return dict(events=events,delivery=delivery,notices=notices,checkpoint=checkpoint[0] if checkpoint else None)


def docker_resume(db, now, *, continuous=False):
    prior = db.execute("SELECT observed FROM docker_checkpoint WHERE id=1").fetchone()
    if prior:
        if prior[0] < now-300:
            docker_notice(db,"Checkpoint outside replay window")
        elif prior[0] > now+5:
            docker_notice(db,"Host clock moved back")
        elif continuous:
            return max(now-300, min(prior[0],now)-1)
    return now-300


def pressure_state(value,threshold,required,prior,contiguous):
    count = prior.get("count",0) if contiguous else 0
    count = min(required,count+1) if value >= threshold else 0
    clear = max(1,threshold-5)
    alert = count == required or bool(prior.get("alert") and value >= clear)
    return dict(threshold=threshold, required=required, count=count, clear=clear, alert=alert)


def disk_latency(current,old,settings):
    elapsed = ((current.get("processTick") or 0)-(old.get("processTick") or 0))/1000
    if not old.get("processTick") or not 1<=elapsed<=2*settings["pollSeconds"]+30:
        return
    for uid,node in current["nodes"].items():
        if node["kind"]!="drive" or "io" not in node:
            continue
        io = node["io"]
        prior = old["nodes"].get(uid,{})
        before = prior.get("io",{})
        frequency = io.get("frequency")
        if not frequency or frequency!=before.get("frequency"):
            continue
        slow = False
        for op in ("read","write"):
            if any(sample.get(k) is None for sample in (io,before) for k in (op,op+"s")):
                continue
            ticks = io[op]-before[op]
            count = io[op+"s"]-before[op+"s"]
            if ticks>=0 and count>0:
                node[op+"LatencyMs"] = round(1000*ticks/frequency/count,3)
                node["intervalSeconds"] = round(elapsed,1)
                slow |= count>=10 and ticks*1000>=20*frequency*count
        if any(sample.get(k) is None for sample in (io,before) for k in ("queueTicks","clock")):
            continue
        # Both raw counters use 100 ns units. Reject clock jumps and counter resets.
        span = io["clock"]-before["clock"]
        queued = io["queueTicks"]-before["queueTicks"]
        if queued<0 or abs(span/1e7-elapsed)>elapsed*0.1:
            continue
        node["averageQueue"] = round(queued/span,3)
        node["intervalSeconds"] = round(span/1e7,1)
        node["slowQueueSamples"] = prior.get("slowQueueSamples",0)+1 if slow and queued>=span else 0


def process_activity(current,old,settings):
    host,sample = next(iter(current["samples"].items()))
    machine = current["nodes"][host]
    cores = machine.get("logicalCpus")
    if not cores:
        return
    prior = old["nodes"].get(host,{})
    elapsed = ((current.get("processTick") or 0)-(old.get("processTick") or 0))/1000
    continuous = (prior.get("logicalCpus")==cores and old.get("processTick")
                  and 1<=elapsed<=2*settings["pollSeconds"]+30)
    engines = defaultdict(list)
    busy = 0
    for uid,node in current["nodes"].items():
        if node["kind"]!="process" or not node["pid"]:
            continue
        if node.get("activeEngine"):
            engines[node["activeEngine"]].append(uid)
        before = old["nodes"].get(uid) if continuous else None
        if not before:
            continue
        if "privateBytes" in node and "privateBytes" in before:
            node["privateDelta"] = node["privateBytes"]-before["privateBytes"]
            node["intervalSeconds"] = round(elapsed,2)
        for key,rate in (("cpuTicks","cpuPercent"),("readBytes","readBps"),("writtenBytes","writeBps")):
            if key not in node or key not in before or node[key]<before[key]:
                continue
            value = (node[key]-before[key])/elapsed
            if key=="cpuTicks":
                value /= cores*100000
                if value>100:
                    continue
                busy += value>=50/cores
            node[rate] = round(value,2)
            node["intervalSeconds"] = round(elapsed,2)
    # A point-in-time queue alone does not establish sustained CPU pressure.
    if "readyThreads" in machine and sample["cpu"] is not None:
        pressure = machine["readyThreads"]>0 and sample["cpu"]>=90 and busy>=2
        machine["busyProcesses"] = busy if continuous else None
        machine["queuedSamples"] = (1+(prior.get("queuedSamples",0) if continuous else 0)) if pressure else 0
    nodes = current["nodes"]
    machine["cpuLeaders"] = sorted((uid for uid,n in nodes.items() if n["kind"]=="process" and n.get("cpuPercent",0)>0),
                                   key=lambda uid:-nodes[uid]["cpuPercent"])[:10]
    machine["memoryLeaders"] = sorted((uid for uid,n in nodes.items() if n["kind"]=="process" and n.get("privateBytes",0)>0),
                                      key=lambda uid:-nodes[uid]["privateBytes"])[:10]
    memory = machine.get("memoryCounters")
    previous = prior.get("memoryCounters")
    if memory:
        memory["commitPercent"] = round(100*memory["committedBytes"]/memory["commitLimit"],2)
        if continuous and previous and previous["physicalBytes"]==memory["physicalBytes"]:
            span = (memory["clock"]-previous["clock"])/1e7
            pages = memory["pagesIn"]-previous["pagesIn"]
            if pages>=0 and abs(span-elapsed)<=elapsed*.1:
                memory["pagesInPerSecond"] = round(pages/span,2)
                memory["intervalSeconds"] = round(span,2)
                low = memory["availableBytes"]*10<=memory["physicalBytes"] and pages>0
                memory["lowMemorySamples"] = previous.get("lowMemorySamples",0)+1 if low else 0
    for engine,owners in engines.items():
        nodes[engine]["engineOwners"] = sorted(owners,key=lambda uid:-nodes[uid]["gpu"]["enginePercent"])
        if len(owners)>1 and sum(nodes[uid]["gpu"]["enginePercent"] for uid in owners)>=90:
            for uid in owners:
                nodes[uid]["gpu"]["busyPeers"] = len(owners)-1


def host_alerts(db, current, old, settings, observations):
    uid, sample = next(iter(current["samples"].items()))
    now = current["observed"]
    contiguous = (uid in old["nodes"] and 0 < now-old["observed"] <= settings["pollSeconds"]*2 + 30
                  and not db.execute("""SELECT 1 FROM incidents WHERE source='Windows'
                      AND uid='collector:Windows' AND ended IS NULL""").fetchone())
    previous = old.get("pressure", {})
    required = settings["highSamples"]
    active = []
    pressure = current["pressure"] = {}
    changed = False
    for metric, label in (("cpu","CPU"), ("memory","Memory")):
        threshold = settings[metric+"Percent"]
        prior = previous.get(metric,{})
        same = prior.get("threshold") == threshold and prior.get("required") == required
        if prior.get("alert") and not same:
            changed = True
        if not threshold:
            continue
        if sample[metric] is None:
            if same:
                pressure[metric] = dict(prior,count=0)
            continue
        state = pressure_state(sample[metric],threshold,required,prior if same and uid in old["nodes"] else {},contiguous)
        pressure[metric] = state
        if state["alert"]:
            active.append(f"{label} {sample[metric]}% (clears below {state['clear']}%)")
    if changed:
        db.execute("""UPDATE incidents SET ended=?, outcome='Closed after threshold change'
                      WHERE source='Windows' AND uid=? AND ended IS NULL""",(now,uid))
    if sample["cpu"] is None and pressure.get("cpu",{}).get("alert"):
        if not active and not changed:
            return
        active.append("CPU alert awaiting a reading")
    observations[uid] = (current["nodes"][uid]["name"], " · ".join(active) or None)


IO_KEYS = ("receive","send","read","write","rxPackets","txPackets","rxDropped","txDropped","rxErrors","txErrors")


def container_rates(db,current,old,settings,docker):
    if not docker or docker.get("error") or docker.get("pending"):
        return
    for uid,sample in current["samples"].items():
        node = docker["nodes"].get(uid,{})
        counters = sample.get("counters")
        if not counters or node.get("state")!="running" or not node.get("started"):
            continue
        counters["started"] = node["started"]
        previous = old.get("samples",{}).get(uid,{}).get("counters",{})
        if previous.get("started")!=node["started"]:
            continue
        try:
            end = datetime.fromisoformat(counters["read"]).timestamp()
            start = datetime.fromisoformat(previous["read"]).timestamp()
            elapsed = end-start
            if (not 1<=elapsed<=2*settings["pollSeconds"]+30 or abs(current["observed"]-end)>30
                    or start<datetime.fromisoformat(node["started"]).timestamp()):
                continue
        except (ValueError,TypeError,OverflowError,OSError):
            continue
        rates = {}
        net = counters["net"]
        if net and net.keys()==previous["net"].keys():
            changes = [[a-b for a,b in zip(values,previous["net"][key])] for key,values in net.items()]
            if all(min(row)>=0 for row in changes):
                for key,values in zip(("receive","send",*IO_KEYS[4:]),zip(*changes)):
                    rates[key] = round(sum(values)/elapsed,3) if key in ("receive","send","rxPackets","txPackets") else sum(values)
        block = counters["block"]
        if block and block.keys()==previous["block"].keys():
            for op in ("read","write"):
                if all(op in v and op in previous["block"][k] for k,v in block.items()):
                    diff = [v[op]-previous["block"][k][op] for k,v in block.items()]
                    if min(diff)>=0:
                        rates[op] = round(sum(diff)/elapsed,3)
        if rates:
            sample["ioRates"] = dict(at=end,seconds=round(elapsed,3),**rates)
            db.execute("INSERT OR REPLACE INTO containerIo VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (current["observed"],bytes.fromhex(uid[10:]),end,*(rates.get(k) for k in IO_KEYS)))


def ram_alerts(db,current,old,settings,observations,docker):
    now = current["observed"]
    previous = old.get("pressure",{})
    policies = current["pressure"] = {}
    if not docker or docker.get("error") or docker.get("pending"):
        current["pressure"] = {uid:dict(item,state=dict(item.get("state") or {},count=0)) for uid,item in previous.items()}
        return
    contiguous = (0 < now-old.get("observed",0) <= settings["pollSeconds"]*2+30
                  and not db.execute("""SELECT 1 FROM incidents WHERE source='Stats'
                      AND uid='collector:Stats' AND ended IS NULL""").fetchone())
    for uid,node in docker["nodes"].items():
        if node["kind"] != "container":
            continue
        policy = control.ram_policy(db,uid)
        if not policy["version"]:
            continue
        policies[uid] = policy
        rule = policy["after"]
        last = previous.get(uid,{})
        changed = last.get("version") != policy["version"]
        applicable = rule and rule["limit"] == node.get("limits",{}).get("memory")
        if not applicable or changed:
            reason = "Closed after threshold change" if changed or not rule else "RAM limit changed"
            db.execute("""UPDATE incidents SET ended=?,outcome=? WHERE source='Stats'
                          AND uid=? AND ended IS NULL""",(now,reason,uid))
            if not applicable:
                continue
        prior = {} if changed else last.get("state") or {}
        sample = current["samples"].get(uid)
        if not sample or node["state"] != "running":
            policy["state"] = dict(prior,count=0)
            continue
        value = sample["memory"]
        state = pressure_state(value,rule["threshold"],rule["required"],prior,contiguous)
        policy["state"] = state
        symptom = f"RAM {value}% (clears below {state['clear']}%)" if state["alert"] else None
        observations[uid] = (node["name"],symptom)


def latency_alerts(db,current,old,settings):
    now = current["observed"]
    policies = current["latency"] = control.latency_rules(db)
    previous = old.get("latency",{})
    contiguous = (0 < now-old.get("observed",0) <= 2*settings["pollSeconds"]+30 and
                  not db.execute("SELECT 1 FROM incidents WHERE uid='collector:Kuma' AND ended IS NULL").fetchone())
    observations = {}
    for uid,policy in policies.items():
        node = current["nodes"].get(uid,{})
        prior = previous.get(uid,{})
        rule = policy["after"]
        changed = prior.get("version")!=policy["version"]
        if not rule and not changed:
            continue
        reason = ("Closed after threshold change" if changed else
                  "Monitor changed" if node.get("latencyKey")!=rule["binding"] else
                  "Monitor down" if node["state"]=="down" else None)
        if reason:
            db.execute("UPDATE incidents SET ended=?, outcome=? WHERE source='Latency' AND uid=? AND ended IS NULL",
                       (now,reason,uid))
        if not rule:
            continue
        if node.get("latencyKey")!=rule["binding"]:
            policy["status"] = "Monitor changed"
            continue
        stamp,ms = node["heartbeat"],node.get("pingMs")
        policy["active"] = not reason and prior.get("active",False)
        previous_stamp = policy["heartbeat"] = policy["approved"] if changed else prior.get("heartbeat",policy["approved"])
        policy["count"] = 0
        if (node["state"]!="up" or not stamp or stamp>now or type(ms) not in (int,float)
                or not 0<=ms<float("inf") or stamp<previous_stamp):
            policy["status"] = "No sample"
            continue
        if stamp==previous_stamp:
            if contiguous and prior.get("status") in ("Monitoring","Counting","Alert"):
                policy.update(count=prior["count"],status=prior["status"])
            else:
                policy["status"] = "No sample"
            continue
        policy["heartbeat"] = stamp
        if ms>=rule["milliseconds"]:
            count = prior.get("count",0) if not changed and contiguous and stamp-previous_stamp<=2*max(
                node["intervalSeconds"],settings["pollSeconds"])+30 else 0
            policy["count"] = min(count+1,rule["required"])
        alert = policy["active"] = policy["count"]>=rule["required"] or (policy["active"] and ms>=rule["milliseconds"])
        policy["status"] = "Alert" if alert else "Counting" if policy["count"] else "Monitoring"
        symptom = f"Latency {ms} ms · limit {rule['milliseconds']} ms" if alert else None
        observations[uid] = (node["name"],symptom)
    record_incidents(db,"Latency",current,observations,now)


def record(db, source, current, settings, old, docker=None):
    limit = settings["diskFreePercent"]
    now = time.time()
    observations = {}
    if "error" in current:
        observations["collector:" + source] = (source, "Collection failed · " + current["error"])
    else:
        now = current["observed"]
        observations["collector:" + source] = (source, None)
        readings = []
        if source == "Windows":
            disk_latency(current,old,settings)
            process_activity(current,old,settings)
            host_alerts(db,current,old,settings,observations)
            host = next(iter(current["samples"]))
            capacity = db.execute("PRAGMA page_count").fetchone()[0]*db.execute("PRAGMA page_size").fetchone()[0]
            readings.append((host,"inventoryBytes",capacity))
            for metric in ("gpu","download","upload"):
                value = current.get("activity",{}).get(metric)
                if type(value) in (int,float) and value>=0:
                    readings.append((host,metric,value))
            if current.get("activity"):
                db.execute("INSERT OR REPLACE INTO hardware VALUES(?,?)",(now,json.dumps(current["activity"])))
            watch = current.get("updateWatch")
            if watch:
                mode = watch["mode"]
                problem = watch.get("reason") if mode=="Suspended" else None
                if mode in ("Suspended","Overdue","Unavailable","Unknown"):
                    problem = problem or "Watcher "+mode.lower()
                elif mode!="Paused":
                    if watch.get("conflict"):
                        problem = watch["conflict"]
                    elif watch.get("drift"):
                        problem = "Policy changed · "+", ".join(watch["drift"])
                observations["policy:updates"] = ("Windows Update policy",problem)
                for entry in watch.get("history",[]):
                    body = json.dumps(entry,sort_keys=True)
                    fingerprint = hashlib.sha256(body.encode()).hexdigest()
                    db.execute("""INSERT INTO control_changes(target,approved,finished,fingerprint,plan,actor,outcome)
                                  VALUES('policy/updates',?,?,?,?,?,?) ON CONFLICT(fingerprint) DO NOTHING""",
                               (entry["approved"],entry["at"],fingerprint,body,"Update watcher",entry["outcome"]))
            watches = current["serviceWatches"] = control.service_watches(db)
            for uid in old.get("serviceWatches",{}).keys()-watches.keys():
                db.execute("""UPDATE incidents SET ended=?,outcome='Monitoring disabled'
                              WHERE source='Windows' AND uid=? AND ended IS NULL""",(now,uid))
            for uid in watches:
                service = current["nodes"].get(uid)
                if not service:
                    observations[uid] = (uid[8:],"Service missing from Windows inventory")
                elif service.get("state") in ("Running","Stopped","Paused"):
                    symptom = None if service["state"]=="Running" else "Windows service "+service["state"].lower()
                    observations[uid] = (service.get("display") or service["name"],symptom)
        if source == "Stats":
            container_rates(db,current,old,settings,docker)
            for uid,sample in current["samples"].items():
                rates = sample.get("ioRates",{})
                if "rxErrors" in rates and "txErrors" in rates:
                    readings.append((uid,"network",int(rates["rxErrors"]==rates["txErrors"]==0)))
            ram_alerts(db,current,old,settings,observations,docker)
        if source == "Docker":
            service_readings(db,current,old,settings,readings)
        if source == "Kuma":
            latency_alerts(db,current,old,settings)
            batch = current.pop("history",[])
            earliest = now - settings["historyHours"]*3600
            current["historyRead"] = len(batch)
            current["reasonHistory"] = True
            # Newest first, at most one point per second. Historical observations never drive incidents.
            states = ("down","up","pending","maintenance")
            db.executemany("INSERT OR IGNORE INTO heartbeats VALUES(?,?,?,?)", (
                ("monitor:"+str(mid), stamp, ping if status==1 else None, states[status])
                for mid,stamp,status,ping in batch if earliest <= stamp <= now
            ))
            db.executemany("INSERT OR IGNORE INTO heartbeats VALUES(?,?,?,?)", (
                (uid, node["heartbeat"], node.get("pingMs") if node["state"] == "up" else None, node["state"])
                for uid, node in current["nodes"].items()
                if node["kind"] == "monitor" and node["state"] in ("up", "down", "pending", "maintenance")
                and earliest <= node["heartbeat"] <= now
            ))
            db.executemany("""INSERT OR IGNORE INTO heartbeat_reason
                SELECT uid,observed,? FROM heartbeats WHERE uid=? AND observed=? AND state='down'""",
                ((reason,"monitor:"+str(mid),stamp) for mid,stamp,reason in current.pop("reasons",[]) if heartbeat_check(reason)))
        for uid, node in current["nodes"].items():
            if node["kind"] == "container" and node["state"]=="running" and node.get("health") in ("healthy", "unhealthy"):
                symptom = "Docker health check failed" if node["health"] == "unhealthy" else None
            elif uid == "controller:AWAC" and type(node.get("pocketRisuOnline")) is bool:
                symptom = None if node["pocketRisuOnline"] else "PocketRisu · HTTP readiness not confirmed"
            elif node["kind"] == "monitor" and node["state"] in ("down", "up"):
                symptom = "Kuma reported DOWN" if node["state"] == "down" else None
                if symptom and (reason:=db.execute("SELECT reason FROM heartbeat_reason WHERE uid=? AND observed=?",
                                                  (uid,node["heartbeat"])).fetchone()):
                    node["failureReason"] = reason[0]
                    symptom += " · "+reason[0]
            elif node["kind"] == "execution":
                if node["state"] in ("Action returned zero","Skipped · recent scan","Deferred · idle period ended","Running after restart"):
                    symptom = None
                elif node["state"] in ("Action needs review", "Terminated", "Start failed"):
                    symptom = "Scheduler · " + node["state"]
                    if node.get("restartedAfterTermination"):
                        symptom = "Scheduler · Previous run terminated, new run started"
                    if node.get("scanReview"):
                        symptom = "Sonarr · "+node["scanResult"]
                    if node.get("upgradeIssue"):
                        symptom = node["upgradeIssue"]
                else:
                    continue
            elif node["kind"] == "coordinator":
                if node["state"] in ("Preflight blocked","Trial failed or withheld","Report needs review"):
                    symptom = "WUD · " + node["state"]
                elif node["state"] in ("No deployment performed","Route trial passed"):
                    symptom = None
                else:
                    continue
            elif node["kind"] == "certificate" and node["state"] != "unknown":
                symptom = None if node["state"] == "within validity dates" else "TLS certificate " + node["state"]
            elif node["kind"]=="vhdx" and "allocatedBytes" in node:
                readings.append((uid,"allocatedBytes",node["allocatedBytes"]))
                continue
            elif node["kind"] == "disk" and node.get("Size") and node.get("FreeSpace") is not None:
                symptom = f"Under {limit}% free space" if node["FreeSpace"] / node["Size"] < limit / 100 else None
            else:
                continue
            observations[uid] = (node["name"], symptom)
            if node["kind"] in ("container", "monitor"):
                readings.append((uid, "health", int(symptom is None)))
            if node["kind"] == "disk":
                readings.append((uid, "used", 100 * (1 - node["FreeSpace"] / node["Size"])))
        readings.extend((uid, "memory", sample["memory"]) for uid, sample in current.get("samples", {}).items())
        db.executemany("""INSERT INTO hourly VALUES(?,?,?,?,1)
            ON CONFLICT(hour,uid,metric) DO UPDATE SET total=total+excluded.total, count=count+1""",
            ((int(now//3600), uid, metric, value) for uid, metric, value in readings))
        db.executemany("INSERT OR REPLACE INTO samples VALUES(?,?,?,?)", (
            (now, uid, sample["cpu"], sample["memory"])
            for uid, sample in current.get("samples", {}).items()
        ))

    record_incidents(db,source,current,observations,now,docker,limit)


def connection_alerts(db,now):
    labels = {"connection/qbittorrent":"qBittorrent","connection/seerr":"Seerr","connection/jellyfin":"Jellyfin"}
    observations = {}
    for target,deadline,issued in db.execute("""SELECT target,deadline,
            (SELECT finished FROM control_changes WHERE target=c.target AND outcome='Verified' ORDER BY id DESC LIMIT 1)
            FROM connections c WHERE deadline IS NOT NULL"""):
        if target not in labels:
            continue
        name = labels[target]
        if deadline==-1:
            symptom = None
        elif now>=deadline:
            db.execute("""UPDATE incidents SET ended=?,outcome='Expired' WHERE source='Connections'
                          AND uid=? AND ended IS NULL AND symptom='Local API access expires soon'""",(now,target))
            symptom = "Local API access expired"
        elif deadline-now<=min(7*86400,(deadline-issued)/10 if issued else 86400):
            symptom = "Local API access expires soon"
        else:
            symptom = None
        observations[target] = (name,symptom)
    record_incidents(db,"Connections",{"nodes":{}},observations,now)


def record_incidents(db,source,current,observations,now,docker=None,limit=None):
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
            if source=="Events" and current["nodes"].get(uid,{}).get("state")=="Skipped · recent scan":
                outcome = "Skipped · recent scan"
            if source=="Windows" and uid.startswith("disk:"):
                previous = db.execute("SELECT symptom FROM incidents WHERE id=?", (incident,)).fetchone()[0]
                if previous != f"Under {limit}% free space":
                    outcome = "Closed after threshold change"
            db.execute("UPDATE incidents SET ended=?, outcome=? WHERE id=?", (now, outcome, incident))
    if "error" not in current:
        for uid, incident in active.items():
            if uid.startswith("coordinator:") and current.get("automaticUnavailable"):
                continue
            if source == "Stats" and (not docker or docker.get("error") or docker.get("pending") or uid in docker["nodes"]):
                continue
            if uid not in current["nodes"]:
                outcome = ("Disconnected" if source=="Connections" else
                           "Evidence expired" if uid.startswith(("execution:","coordinator:")) else "No longer observed")
                db.execute("UPDATE incidents SET ended=?, outcome=? WHERE id=?", (now,outcome,incident))


def coordinator_runs(current, old, events):
    """Keep the fullest single observation per reported wait before scheduler history rolls off."""
    if current["automaticUnavailable"]:
        current["automatic"] = old.get("automatic",[])
        return
    previous = {r["sha256"]:r for r in old.get("automatic",[])}
    tasks = defaultdict(list)
    if not events.get("error") and not events.get("pending"):
        for name, runs in events.get("runs",{}).items():
            tasks[name.casefold()].extend(runs)
    reports = current["automatic"]
    for report in reports:
        earlier = previous.get(report["sha256"],{})
        matches = report["overlaps"] = earlier.get("overlaps",{}).copy()
        start, end = report["started"]*1000, report["finished"]*1000
        # A report has no scheduler instance ID. Keep timing evidence only for a one-to-one window.
        candidates = [run for run in tasks[WUD_TASK.casefold()] if run.get("durationMs",0)>0
                      and run["start"] <= start < end <= run["end"]]
        match = earlier.get("scheduler") if not candidates else None
        if len(candidates)==1:
            run = candidates[0]
            results = [str(e["result"]) for e in run["events"] if e["label"]==TASK_EVENTS[201]]
            match = dict(correlation=run["correlation"],start=run["start"]/1000,end=run["end"]/1000,
                         outcome=run["outcome"],observed=events["observed"])
            if len(results)==1 and re.fullmatch(r"-?\d{1,10}",results[0]):
                match["result"] = results[0]
        if match and sum(match["start"] <= r["started"] and r["finished"] <= match["end"] for r in reports)==1:
            report["scheduler"] = match.copy()
            report["scheduler"].pop("uid",None)
        for name in report["waitingFor"]:
            runs = [r for r in tasks["\\"+name.casefold()] if "durationMs" in r
                    and r["start"] <= end and r["end"] >= start]
            if not runs:
                continue
            holds = [h["category"] for r in runs for h in r.get("holds",[]) if start <= h["at"] <= end]
            prior = matches.get(name,{})
            if (len(runs),len(holds),True) > (prior.get("runs",0),prior.get("holds",0),"coveredMs" in prior):
                # Count concurrent scheduler instances only once, clipped to this report.
                cursor,covered = start,0
                for run in sorted(runs,key=lambda r:r["start"]):
                    stop = min(end,run["end"])
                    covered += max(0,stop-max(cursor,run["start"]))
                    cursor = max(cursor,stop)
                matches[name] = dict(runs=len(runs),holds=len(holds),categories=sorted(set(holds)),
                                     coveredMs=round(covered),observed=events["observed"])


def task_failure(run):
    for event in reversed(run["events"]):
        value = str(event.get("result"))
        if not re.fullmatch(r"[0-9]{1,10}",value) or not 0 < int(value) <= 0xFFFFFFFF:
            continue
        code = int(value)
        failure = dict(record=event["record"],result=value,event=event["label"])
        if 0x80070000 < code <= 0x8007FFFF:
            failure["hresult"] = f"0x{code:08X}"
            message = {2:"File not found",3:"Path not found",5:"Access denied",32:"File in use",
                       193:"Invalid executable",267:"Invalid directory",1058:"Service disabled",
                       1314:"Required privilege missing",1326:"Sign-in failed",1385:"Sign-in type denied",
                       1460:"Timed out"}.get(code & 0xffff)
            if message:
                failure["reason"] = message
            if code in (0x80070002,0x80070003) and event["label"] in ("Start failed","Action launch failed"):
                failure["check"] = "Check the scheduled executable and working folder under the task account."
        if evidence:=run.get("compaction"):
            failure.update(reason="Docker Autostart blocked cleanup",compaction=evidence,
                           check="Check the Autostart action and HEVC and WUD schedules before compaction.")
        return failure


def notification_evidence(runs, failure):
    # Event 101 can omit the instance ID. Show adjacent evidence without merging runs.
    record = failure["record"]
    pair = {e["record"]:e for run in runs for e in run["events"] if e["record"] in (record,record-1)}
    event = pair[record]
    action = event if event.get("notificationLaunch") else pair.get(record-1)
    if (not action or not action.get("notificationLaunch") or event["at"]!=action["at"]
            or event["result"]!=action["result"] or event["label"] not in ("Start failed","Action launch failed")):
        return
    failure.update(program="MusNotification.exe",actionRecord=action["record"])
    try:
        UX_PROGRAM.stat()
        failure.update(programState="Present",check="Check the next scheduled launch under the task account.")
    except FileNotFoundError:
        failure.update(programState="Missing",check="Review Windows servicing before repairing the notification task.")
    except OSError:
        failure.update(programState="Unknown",check="Verify access to the Windows notification executable.")


def heartbeat_finding(snapshot, node):
    reason = node["failureReason"]
    at = node["heartbeat"]
    check = heartbeat_check(reason)
    finding = dict(candidate=reason,confidence="Reported",at=at,basis="Kuma reported DOWN · "+reason+".",check=check)
    target = node.get("pushTarget","")
    code = re.fullmatch(r"Task result (0x[0-9a-f]{1,8}|[0-9]{1,10})",reason.partition(" · ")[0],re.I)
    if not code or not target.startswith("task:"):
        return finding
    events = snapshot["sources"].get("Events",{})
    if not fresh(snapshot,events) or events.get("reused"):
        return finding
    # A completion record alone does not imply a successful action.
    task = events.get("nodes",{}).get("execution:"+target[5:].casefold(),{})
    runs = events.get("runs",{}).get(task.get("name"),[])
    actions = [e for run in runs for e in run["events"] if e["label"]==TASK_EVENTS[201]
               and 0<=at-e["at"]/1000<=900 and re.fullmatch(r"[0-9]{1,10}",str(e.get("result")))]
    if len(actions)==1:
        event = actions[0]
        value = code[1]
        if int(value,16 if value.lower().startswith("0x") else 10)==int(event["result"]):
            finding["basis"] += f" Task event {event['record']} returned the same code within the preceding 15 minutes."
        else:
            finding["contradiction"] = f"Task event {event['record']} returned {event['result']} within the preceding 15 minutes."
    return finding


def incident_findings(snapshot, active, groups, db):
    """Keep the first supported lead, including disagreement, without reinterpreting closed cases."""
    sources = snapshot["sources"]
    docker = sources.get("Docker",{})
    windows = sources.get("Windows",{})
    pending = [r for r in active if "finding" not in r]
    if not pending:
        return
    failures = {}
    for row in active:
        source = sources.get(row["source"],{})
        if (row["source"] in ("Docker","Windows") and not source.get("reused")
                and fresh(snapshot,source) and source["observed"]==row["last_seen"]):
            failures[row["uid"]] = row
    paths = defaultdict(set)
    if failures:
        instances, required = compose_dependencies(docker)
        for service,deps in required.items():
            for dep in deps:
                if len(instances[dep])==1:
                    for uid in instances[service]:
                        paths[uid].add(instances[dep][0])
        for edge in windows.get("edges",[]):
            if edge["relation"] in ("requires service","requires driver"):
                paths[edge["a"]].add(edge["b"])
    signals = {
        "Docker": ("Container failure","Compare the container state and logs with the monitored endpoint."),
        "Restarts": ("Container restart alert","Check restart times and whether the service was ready before the heartbeat."),
        "Stats": ("Container RAM alert","Compare memory usage and limits with response times around onset."),
    }
    inserts = []
    for row in pending:
        uid,source = row["uid"],row["source"]
        owner = sources.get({"Restarts":"Docker","Latency":"Kuma"}.get(source,source),{})
        if not fresh(snapshot,owner) or owner.get("reused"):
            continue
        if row["last_seen"]!=owner["observed"] and not (source=="Latency" and row.get("evidenceAt")):
            continue
        node = owner.get("nodes",{}).get(uid,{})
        target = row.get("possibleTarget",{})
        if target and (docker.get("reused") or target["via"]=="proxy" and sources["Proxy"].get("reused")):
            continue
        if source=="Kuma" and (not node.get("heartbeat") or not 0<=owner["observed"]-node["heartbeat"]<=2*node.get("intervalSeconds",0)):
            continue
        finding = dict(captured=time.time(),confidence="Possible")
        failure = row.get("taskFailure",{})
        oom = next((e for e in row.get("dockerEvents",[]) if e["action"]=="oom"),None)
        if source=="WUD" and node.get("timeout") and node.get("waitingFor"):
            waits = [WUD_WAIT_LABELS[k] for k in node["waitingFor"] if k in WUD_WAIT_LABELS]
            if not waits:
                continue
            finding.update(candidate="Readiness timeout",confidence="Reported",at=node["finished"],
                basis="The update report named "+", ".join(waits)+".",
                check="Compare the reported wait window with task runs. A named task may have finished since then.")
        elif failure.get("reason"):
            finding.update(candidate=failure["reason"],confidence="Reported",at=row["evidenceAt"],
                basis=f"Task event {failure['record']} returned {failure['result']}.",
                check=failure.get("check","Review the task action and account before retrying."))
        elif oom and not docker.get("reused"):
            finding.update(candidate="Container memory pressure",at=oom["observed"],
                basis=f"Docker recorded an out-of-memory event before onset (event {oom['sequence']}).",
                check="Compare RAM usage, memory limits and restart times around this event.")
        else:
            affected = target.get("uid",uid)
            deps = [failures[k] for k in paths.get(affected,()) if (target or affected in failures) and k in failures
                    and k!=affected and 0<=row["opened"]-failures[k]["opened"]<=900]
            onset = min(row["opened"],row.get("evidenceAt",node.get("heartbeat") or row["opened"]))
            matches = [r for r in groups.get(affected,()) if target and r["source"] in signals
                       and not sources["Stats" if r["source"]=="Stats" else "Docker"].get("reused")
                       and 0<=onset-r["opened"]<=900]
            if matches:
                lead = max(matches,key=lambda r:(r["opened"],r["id"]))
                candidate,check = signals[lead["source"]]
                finding.update(candidate=candidate,at=lead["opened"],incident=lead["id"],
                    basis=f"Incident #{lead['id']} on the possible target opened within 15 minutes before or at onset.",
                    check=check)
            elif deps:
                dep = max(deps,key=lambda r:(r["opened"],r["id"]))
                finding.update(candidate="Dependency failure",at=dep["opened"],incident=dep["id"],
                    basis=f"{dep['name'][:100]} had a failure at onset or up to 15 minutes earlier.",
                    check="Verify the dependency path and compare logs. A startup requirement may differ from runtime use.")
            elif source=="Kuma" and node.get("state")=="down" and node.get("failureReason"):
                finding.update(heartbeat_finding(snapshot,node))
            else:
                continue
        if target:
            finding["route"] = "Possible target via "+target["via"]
            if target["probe"]=="healthy":
                finding["contradiction"] = "Docker reported a healthy container. The monitor may check a different path."
        row["finding"] = finding
        inserts.append((row["id"],row["opened"],json.dumps(finding,separators=(",",":"))))
    if db is not None and inserts:
        with db:
            db.executemany("""INSERT OR IGNORE INTO incident_findings
                SELECT id,opened,? FROM incidents WHERE id=? AND opened=? AND ended IS NULL""",
                ((body,key,opened) for key,opened,body in inserts))


def incident_context(snapshot,db=None):
    """Link open observations at scan time. Never project today's route onto closed incidents."""
    sources = snapshot["sources"]
    wud,events = sources.get("WUD",{}),sources.get("Events",{})
    coordinator = "coordinator:wud-v19"
    execution = "execution:"+WUD_TASK.casefold()
    reports = wud.get("automatic",[])
    selected = None
    if (reports and not wud.get("automaticUnavailable") and not wud.get("reused") and not events.get("reused")
            and fresh(snapshot,wud) and fresh(snapshot,events)):
        task = events.get("nodes",{}).get(execution,{})
        runs = events.get("runs",{}).get(task.get("name"),[])
        for report in reports:
            match = report.get("scheduler")
            if not match or match["observed"]!=events["observed"]:
                continue
            if any(r["correlation"]==match["correlation"] and r.get("durationMs",0)>0
                   and r["start"]/1000==match["start"] and r["end"]/1000==match["end"] for r in runs):
                match["uid"] = execution
                if report is reports[0] and task.get("correlation")==match["correlation"]:
                    selected = report
    active = [row for row in snapshot["incidents"] if row["ended"] is None]
    if not active:
        return
    targets = monitor_targets(snapshot)
    task_checks = {uid:"execution:"+n["pushTarget"][5:].casefold()
                   for uid,n in sources.get("Kuma",{}).get("nodes",{}).items()
                   if n.get("pushTarget","").startswith("task:")}
    docker = sources.get("Docker",{})
    containers = docker.get("nodes",{}) if fresh(snapshot,docker) else {}
    groups, previous, changes = defaultdict(list), defaultdict(list), defaultdict(list)
    for event in snapshot["events"]:
        if event["change"] == "configuration changed":
            changes[event["uid"]].append(event["observed"])
    for row in snapshot["incidents"]:
        if row["ended"] is not None:
            previous[row["source"],row["uid"]].append(row["opened"])
    for row in active:
        name, uid, onset = row["source"],row["uid"],row["opened"]
        source = sources.get({"Latency":"Kuma","Restarts":"Docker","Forecast":"Windows"}.get(name,name),{})
        earlier = sum(0 < onset-t <= 86400 for t in previous[name,uid])
        if earlier:
            row["priorOpenings"] = earlier
        recent = [t for t in changes[uid] if 0 <= onset-t <= 900]
        if recent:
            row["changeAt"] = max(recent)
        if not fresh(snapshot,source):
            continue
        node = source.get("nodes",{}).get(uid,{})
        if name=="Latency":
            # A repeated heartbeat keeps Alert active without advancing last_seen.
            policy = source.get("latency",{}).get(uid,{})
            stamp = node.get("heartbeat")
            if (policy.get("status")!="Alert" or node.get("state")!="up" or not stamp
                    or policy.get("heartbeat")!=stamp or not 0<=source["observed"]-stamp<=2*node.get("intervalSeconds",0)):
                continue
            row.update(evidenceAt=stamp,evidenceKind="Kuma heartbeat")
        elif source["observed"] != row["last_seen"]:
            continue
        if node.get("kind") == "execution":
            row.update(evidenceAt=node["lastEvent"],evidenceKind="Task event")
            run = next((r for r in source.get("runs",{}).get(node.get("name"),[])
                        if r["correlation"]==node.get("correlation")),None)
            if run and (failure:=task_failure(run)):
                windows = sources.get("Windows",{})
                if "compaction" in failure and fresh(snapshot,windows):
                    task = windows.get("nodes",{}).get("task:"+VHDX_TASK,{})
                    for key in ("cleanupCheck","cleanupWindow"):
                        if key in task:
                            failure[key] = task[key]
                if node.get("name")==UX_TASK:
                    notification_evidence(source["runs"][UX_TASK],failure)
                if uid == r"execution:\homelab\applications\awac\startcontroller":
                    awac = sources.get("AWAC",{})
                    controller = awac.get("nodes",{}).get("controller:AWAC",{})
                    if (fresh(snapshot,awac) and not awac.get("reused") and awac["observed"] > node["lastEvent"]
                            and controller.get("state") and type(controller.get("placementStable")) is bool):
                        failure["controllerObservation"] = dict(observed=awac["observed"],state=controller["state"],
                                                                placementStable=controller["placementStable"])
                row["taskFailure"] = failure
        elif node.get("kind") == "coordinator":
            row.update(evidenceAt=node["finished"],evidenceKind="Report finished")
        if selected and uid in (coordinator,execution):
            row["updateWindow"] = {k:selected[k] for k in ("started","finished","state","timeout")}
            groups[coordinator].append(row)
        if name=="Kuma" and node.get("state")=="down" and node.get("pushTarget") and node.get("heartbeat") and (
                0<=source["observed"]-node["heartbeat"]<=2*node.get("intervalSeconds",0)):
            row["pushTarget"] = node["pushTarget"]
            groups[task_checks.get(uid,node["pushTarget"])].append(row)
        elif name=="Events" and uid in task_checks.values() and not row.get("updateWindow"):
            groups[uid].append(row)
        elif uid in targets and (name=="Latency" or name=="Kuma" and node.get("state")=="down"):
            row["possibleTarget"] = targets[uid]
            groups[targets[uid]["uid"]].append(row)
        elif name in ("Stats","Docker","Restarts") and containers.get(uid,{}).get("kind")=="container":
            groups[uid].append(row)
    if db is not None and containers.keys() & groups.keys():
        activity = defaultdict(list)
        for seq,nanos,uid,action in db.execute("SELECT sequence,nanos,uid,action FROM docker_events ORDER BY nanos DESC,sequence DESC LIMIT 500"):
            if uid in groups and uid in containers:
                activity[uid].append(dict(sequence=seq,observed=nanos/1e9,action=action))
        for uid,events in activity.items():
            for incident in groups[uid]:
                onset = min(incident.get("evidenceAt",incident["opened"]),incident["opened"])
                nearby = [e for e in events if 0<=onset-e["observed"]<=900]
                if nearby:
                    # Preserve a memory kill even when subsequent start and health events fill the list.
                    oom = next((e for e in nearby if e["action"]=="oom"),None)
                    incident["dockerEvents"] = nearby[:2]+[oom] if oom and oom not in nearby[:3] else nearby[:3]
    incident_findings(snapshot,active,groups,db)
    for members in groups.values():
        if len(members)>1:
            for row in members:
                row["related"] = [other["id"] for other in members[:9] if other is not row][:8]


def acknowledge(db, request, *, undo=False):
    incident, opened = request.get("id"), request.get("opened")
    if type(incident) is not int or type(opened) not in (int, float) or not 0 < incident < 2**63:
        raise ValueError("Choose an open incident")
    if undo:
        stamp = request.get("acknowledged")
        if type(stamp) not in (int,float):
            raise ValueError("Choose an acknowledged incident")
        with db:
            result = db.execute("""DELETE FROM acknowledgments
                WHERE incident=? AND opened=? AND acknowledged=? AND EXISTS
                (SELECT 1 FROM incidents WHERE id=incident AND opened=acknowledgments.opened AND ended IS NULL)""",
                (incident, opened, stamp))
            if result.rowcount != 1:
                raise ValueError("Incident closed or acknowledgment changed. Refresh and try again.")
        return dict(acknowledged=None)
    now = time.time()
    with db:
        result = db.execute("""INSERT OR IGNORE INTO acknowledgments
            SELECT id, opened, ? FROM incidents WHERE id=? AND opened=? AND ended IS NULL""",
            (now, incident, opened))
        if result.rowcount != 1:
            raise ValueError("Incident closed, changed or already acknowledged")
    return dict(acknowledged=now)


def compose_dependencies(current):
    instances = defaultdict(list)
    dependencies = defaultdict(set)
    for edge in current.get("edges",[]):
        if edge["relation"] == "instantiated by":
            instances[edge["a"]].append(edge["b"])
        elif edge["relation"] == "depends on":
            dependencies[edge["a"]].add(edge["b"])
    return instances,dependencies


def service_readings(db, current, old, settings, readings):
    contiguous = (0 < current["observed"]-old.get("observed",0) <= 2*settings["pollSeconds"]+30
                  and not db.execute("""SELECT 1 FROM incidents WHERE source='Docker'
                      AND uid='collector:Docker' AND ended IS NULL""").fetchone())
    restart_observations = {}
    now = current["observed"]
    threshold = current["restartThreshold"] = settings["restartCount"]
    changed = threshold!=old.get("restartThreshold",0)
    continuous_window = contiguous and "observed" in old and now-old["observed"]<=900
    if changed or not continuous_window:
        outcome = "Closed after threshold change" if changed else "Evidence interrupted"
        db.execute("UPDATE incidents SET ended=?,outcome=? WHERE source='Restarts' AND ended IS NULL",(now,outcome))
    prior_windows = old.get("restartWindows",{})
    windows = current["restartWindows"] = {}
    instances,dependencies = compose_dependencies(current)
    for uid,node in current["nodes"].items():
        if node["kind"] != "container":
            continue
        running = node["state"] == "running"
        readings.append((uid,"running",int(running)))
        if running and node.get("health") in ("healthy","unhealthy"):
            readings.append((uid,"probe",int(node["health"] == "healthy")))
        prior = old["nodes"].get(uid)
        if contiguous and running and prior and prior["state"] == "running" and node["started"] and prior["started"]:
            stable = node["started"] == prior["started"] and node["restarts"] == prior["restarts"]
            readings.append((uid,"stable",int(stable)))
        if not continuous_window or not prior or changed:
            continue
        if prior["restarts"]>node["restarts"]:
            db.execute("UPDATE incidents SET ended=?, outcome='Counter reset' WHERE source='Restarts' AND uid=? AND ended IS NULL",
                       (now,uid))
        else:
            # A counter increase happened between scans. Only count intervals wholly inside the window.
            prior_window = prior_windows.get(uid,{})
            intervals = [r for r in prior_window.get("intervals",[]) if r[1]>now-900]
            delta = node["restarts"]-prior["restarts"]
            if delta:
                intervals.append([old["observed"],now,delta])
            count = sum(n for start,end,n in intervals if start>=now-900)
            possible = sum(n for start,end,n in intervals)
            alert = bool(threshold and count>=threshold)
            held = bool(prior_window.get("alert") and not alert and (possible>=threshold or not running))
            if intervals or held:
                windows[uid] = dict(intervals=intervals,alert=alert or held)
            since = max(now-900,prior.get("restartWindow",{}).get("since",old["observed"]))
            node["restartWindow"] = dict(count=count,possible=possible,threshold=threshold,since=since,
                                          status="Alert" if alert else "Checking recovery" if held else "Monitoring" if threshold else "Off")
            if not held and threshold:
                symptom = f"{count} restart{'s' if count!=1 else ''} in 15 min · limit {threshold}" if alert else None
                restart_observations[uid] = (node["name"],symptom)
    record_incidents(db,"Restarts",current,restart_observations,now)
    for service,required in dependencies.items():
        if any(len(instances[dep]) != 1 for dep in required):
            continue
        children = [current["nodes"][instances[dep][0]] for dep in required]
        if any(n["state"] != "running" or n.get("health") not in ("healthy","unhealthy") for n in children):
            continue
        for uid in instances[service]:
            readings.append((uid,"dependencies",int(all(n["health"] == "healthy" for n in children))))


def forecast(rows, unit="percent"):
    # Predict one hourly mean six hours beyond the latest complete bucket.
    if len(rows)<24 or len(rows)<0.8*(rows[-1][0]-rows[0][0]+1):
        return None
    x = [h-rows[0][0] for h,_ in rows]
    values = [v for _,v in rows]
    slope, intercept = linear_regression(x,values)
    horizon = x[-1]+6
    estimate = intercept+slope*horizon
    n = len(x)
    mean = sum(x)/n
    residual = sum((v-intercept-slope*t)**2 for t,v in zip(x,values))/(n-2)
    # Conservative t multiplier for >=22 residual degrees of freedom.
    spread = sum((t-mean)**2 for t in x)
    margin = 2.074*(residual*(1+1/n+(horizon-mean)**2/spread))**0.5
    percent = unit=="percent"
    if estimate<0 or (percent and estimate>100) or margin>(10 if percent else estimate*0.25):
        return None
    upper = min(100,estimate+margin) if percent else estimate+margin
    direction = "No clear trend"
    if abs(slope)>2.074*(residual/spread)**0.5 and round(slope*x[-1],2):
        direction = "Rising" if slope>0 else "Falling"
    # Only count a high hour bracketed by observed hours back inside the band.
    deviations = [v-intercept-slope*t for t,v in zip(x,values)]
    peaks = [i for i in range(1,n-1) if x[i+1]-x[i-1]==2 and deviations[i]>max(margin,0.005)
             and max(abs(deviations[i-1]),abs(deviations[i+1]))<=margin]
    return dict(start=rows[0][0]*3600,end=(rows[-1][0]+1)*3600,hours=n,unit=unit,
                direction=direction,isolatedPeaks=len(peaks),
                target=(rows[-1][0]+6)*3600,method="Hourly linear regression",
                estimate=round(estimate,2),lower=round(max(0,estimate-margin),2),upper=round(upper,2))

def summaries(db, now):
    series = defaultdict(list)
    result = {}
    hour = int(now//3600)
    for uid, metric, bucket, total, count in db.execute(
            "SELECT uid,metric,hour,total,count FROM hourly WHERE hour<=? ORDER BY hour", (hour,)):
        entry = result.setdefault(uid, {})
        if metric == "health":
            entry["passing"] = entry.get("passing", 0) + int(total)
            entry["checks"] = entry.get("checks", 0) + count
            entry.setdefault("since", bucket*3600)
        elif metric in ("running","stable","probe","dependencies","endpoint","network"):
            group = entry if metric=="endpoint" else entry.setdefault("reliability",{})
            item = group.setdefault(metric,dict(since=bucket*3600,passed=0,total=0))
            item["passed"] += int(total)
            item["total"] += count
            item["lastHour"] = bucket*3600
        elif hour-54 <= bucket < hour and (metric=="allocatedBytes" or count>=4):
            series[uid, metric].append((bucket,total/count,count))
    for (uid, metric), rows in series.items():
        if metric=="allocatedBytes":
            earlier = next((value for bucket,value,_ in reversed(rows) if bucket==hour-25),None)
            if earlier is not None and rows[-1][0]==hour-1:
                result[uid]["allocationDelta24h"] = round(rows[-1][1]-earlier)
        if rows[-1][0] != hour-1 or rows[-1][2]<4:
            continue
        unit = ("bytes/s" if metric in ("download","upload") else
                "bytes" if metric.endswith("Bytes") else "percent")
        recent = [(t,v) for t,v,c in rows if t>=hour-48 and c>=4]
        prediction = forecast(recent,unit)
        if not prediction:
            continue
        prediction["samples"] = sum(c for t,v,c in rows if t>=hour-48 and c>=4)
        # Refit as of six hours ago without using any of the subsequent readings.
        past = [(t,v) for t,v,c in rows if t<=hour-7 and c>=4]
        prior = forecast(past,unit) if past and past[-1][0]==hour-7 else None
        if prior:
            prediction["backtest"] = dict(target=prior["target"],estimate=prior["estimate"],
                                          actual=round(rows[-1][1],2),
                                          error=round(abs(prior["estimate"]-rows[-1][1]),2))
        result[uid][metric] = prediction
        if metric=="inventoryBytes":
            # Match the encrypted recovery sizing rule in verification.archive_capacity.
            backup = dict(prediction)
            for key in ("estimate","lower","upper"):
                backup[key] += 4096
            backup.pop("backtest",None)
            backup["method"] = "Inventory projection plus 4096 bytes"
            result[uid]["backupBytes"] = backup
    for entry in result.values():
        group = entry.get("reliability",{})
        if "endpoint" in entry and "probe" not in group and group:
            group["endpoint"] = entry["endpoint"]
        if len(group) >= 2 and group.get("running",{}).get("total",0) >= 3:
            for sample in group.values():
                sample["weightPercent"] = round(100/len(group),2)
            ratios = [v["passed"]/v["total"] for v in group.values()]
            entry["score"] = round(100*sum(ratios)/len(ratios),2)
    return {uid: entry for uid, entry in result.items() if entry}


def trend(db, request):
    uid, seconds = request.get("uid"), request.get("seconds")
    if (set(request) != {"uid", "seconds"} or not isinstance(uid, str)
            or not (re.fullmatch(r"io:[0-9a-f]{64}",uid) or uid in ("visualizer:collector","visualizer:hardware") or uid.startswith(("host:", "container:", "monitor:")))
            or type(seconds) is not int or seconds not in (900, 3600, 21600, 86400)):
        raise ValueError("Choose a component and a supported chart range")
    end = time.time()
    if uid.startswith("io:"):
        rows = db.execute("""SELECT * FROM containerIo WHERE uid=? AND observed BETWEEN ? AND ? ORDER BY observed""",
                          (bytes.fromhex(uid[3:]),end-seconds,end))
        return dict(end=end,points=[dict(at=row[2],**dict(zip(IO_KEYS,row[3:]))) for row in rows])
    if uid=="visualizer:hardware":
        rows = db.execute("""SELECT h.observed,h.body,s.cpu,s.memory FROM hardware h
            LEFT JOIN samples s ON s.observed=h.observed AND s.uid LIKE 'host:%'
            WHERE h.observed BETWEEN ? AND ? ORDER BY h.observed""",(end-seconds,end))
        return dict(end=end,points=[dict(at=at,cpu=cpu,memory=memory,**json.loads(body))
                                    for at,body,cpu,memory in rows])
    query = ("SELECT observed, latency, state FROM heartbeats" if uid.startswith("monitor:")
             else "SELECT observed, cpu, memory FROM samples")
    rows = db.execute(query + " WHERE uid=? AND observed BETWEEN ? AND ? ORDER BY observed",
                      (uid, end - seconds, end))
    result = dict(end=end, points=list(rows))
    if uid.startswith("monitor:"):
        result["reasons"] = {str(at):reason for at,reason in db.execute(
            "SELECT observed,reason FROM heartbeat_reason WHERE uid=? AND observed BETWEEN ? AND ?",
            (uid,end-seconds,end))}
    return result


def forecast_results(db, snapshot, estimates, now):
    hour = int(now//3600)
    db.execute("DELETE FROM forecasts WHERE issued<?",(now-86400,))
    # A current Docker inventory alone does not confirm current container memory.
    docker = snapshot["sources"].get("Docker",{})
    stats = snapshot["sources"].get("Stats",{})
    live = fresh(snapshot,docker) and fresh(snapshot,stats) and not stats.get("reused")
    for uid,entry in estimates.items():
        if uid.startswith("container:") and "memory" in entry and (
                not live or docker["nodes"].get(uid,{}).get("state")!="running"
                or stats.get("samples",{}).get(uid,{}).get("memory") is None):
            entry.pop("memory")
    # Keep the first published estimate. A later refit is not the original prediction.
    for name in ("Windows","Stats","WSL"):
        source = snapshot["sources"].get(name,{})
        if not fresh(snapshot,source) or source.get("reused"):
            continue
        ids = source.get("samples",{}) if name=="Stats" else source.get("nodes",{})
        db.executemany("INSERT OR IGNORE INTO forecasts VALUES(?,?,?,?,?,?,?,?)",(
            (p["target"]//3600,uid,key,now,p["estimate"],p["lower"],p["upper"],p["unit"])
            for uid in ids for key,p in estimates.get(uid,{}).items()
            if key!="backupBytes" and isinstance(p,dict) and p.get("end")==hour*3600 and "target" in p))
    rows = db.execute("""SELECT f.uid,f.metric,target,issued,estimate,low,high,unit,h.total/h.count,h.count
        FROM forecasts f JOIN hourly h ON h.hour=f.target AND h.uid=f.uid AND h.metric=f.metric
        WHERE f.target<? AND h.count>=4 ORDER BY f.target DESC""",(hour,))
    for uid,key,target,issued,estimate,low,high,unit,actual,count in rows:
        results = estimates.setdefault(uid,{}).setdefault("forecastResults",{})
        if key not in results:
            # Score at the precision of the published bounds, including flat intervals.
            actual = round(actual,2)
            results[key] = dict(issued=issued,target=target*3600,estimate=estimate,lower=low,upper=high,unit=unit,
                                actual=actual,samples=count,error=round(abs(estimate-actual),2),
                                withinInterval=low<=actual<=high)


def forecast_alerts(db, snapshot, estimates):
    windows = snapshot["sources"].get("Windows",{})
    if not fresh(snapshot,windows):
        return
    now = windows["observed"]
    settings = snapshot["effective"]
    active = {uid for uid, in db.execute("SELECT uid FROM incidents WHERE source='Forecast' AND ended IS NULL")}
    cooling = {uid for uid, in db.execute("SELECT uid FROM incidents WHERE source='Forecast' AND ended>?",(now-21600,))}
    observations = {}
    for uid,node in windows["nodes"].items():
        if node["kind"]=="disk":
            key,threshold,label = "used",100-settings["diskFreePercent"],"Disk use"
        elif node["kind"]=="host":
            key,threshold,label = "memory",settings["memoryPercent"],"Memory use"
        else:
            continue
        p = estimates.get(uid,{}).get(key)
        if not threshold or not p:
            if uid in active:
                db.execute("UPDATE incidents SET ended=?,outcome=? WHERE source='Forecast' AND uid=? AND ended IS NULL",
                           (now,"Evidence expired" if threshold else "Alert disabled",uid))
            continue
        warn = p["estimate"]>=threshold-2 if uid in active else uid not in cooling and p["lower"]>=threshold
        message = f"{label} forecast · {p['estimate']}% at {time.strftime('%H:%M',time.localtime(p['target']))} (threshold {threshold}%)" if warn else None
        observations[uid] = (node["name"],message)
    record_incidents(db,"Forecast",windows,observations,now)


def history(db, snapshot=None):
    now = time.time()
    estimates = summaries(db,now)
    if snapshot is not None:
        with db:
            forecast_results(db,snapshot,estimates,now)
            forecast_alerts(db,snapshot,estimates)
    trends = {}
    for uid, observed, cpu, memory in db.execute(
            "SELECT uid, observed, cpu, memory FROM samples WHERE observed >= ? ORDER BY observed",
            (now - 3600,)):
        trends.setdefault(uid, []).append([observed, cpu, memory])
    rows = db.execute("""SELECT incidents.*, acknowledged, f.body FROM incidents LEFT JOIN acknowledgments a
                         ON incidents.id=a.incident AND incidents.opened=a.opened
                         LEFT JOIN incident_findings f ON incidents.id=f.incident AND incidents.opened=f.opened
                         ORDER BY ended IS NULL DESC, coalesce(ended, last_seen) DESC""")
    keys = [c[0] for c in rows.description]
    incidents = []
    for row in rows:
        item = dict(zip(keys,row))
        if body:=item.pop("body"):
            item["finding"] = json.loads(body)
        incidents.append(item)
    return dict(trends=trends,summaries=estimates,incidents=incidents)


TRIGGERS = {107:"Time trigger", 110:"User launch", 118:"System startup", 119:"User logon"}
TASK_EVENTS = {
    **TRIGGERS,
    100: "Started", 101: "Start failed", 102: "Scheduler completed", 111: "Terminated",
    200: "Action started", 201: "Action finished", 203: "Action launch failed", 328: "Idle period ended",
}


def task_runs(current, old, windows=None):
    # The event channel also contains unrelated record IDs. Detect lost overlap
    # with the previous filtered batch instead of assuming consecutive IDs.
    batch = current.pop("events")
    prior = old.get("records", [])
    records = {(e["record"], e["at"]): e for e in prior}
    incoming = {(e["record"], e["at"]): e for e in batch}
    lost = current.pop("lostOverlap",False)
    if prior and not lost and (prior[0]["record"],prior[0]["at"]) in incoming:
        failure = next((e for key,e in incoming.items() if key not in records and
                        (e["event"] in (101,111,203) or e["event"]==201 and e["result"] not in (None,"0",0))),None)
        if failure and failure["at"]<=current["observed"]*1000:
            current["failureRead"] = dict(at=failure["at"]/1000,delayMs=round(current["observed"]*1000-failure["at"]))
        elif old.get("failureRead"):
            current["failureRead"] = old["failureRead"]
    if prior and batch and (max(e["record"] for e in batch) < prior[0]["record"] or
                            any(e["record"]==prior[0]["record"] and e["at"]!=prior[0]["at"] for e in batch)):
        records.clear()
        current["gap"] = current["observed"]
    elif lost or prior and len(batch) == 500 and records.keys().isdisjoint(incoming):
        current["gap"] = current["observed"]
    elif "gap" in old:
        current["gap"] = old["gap"]
    records.update(incoming)
    current["records"] = sorted(records.values(), key=lambda e: e["record"], reverse=True)[:2000]
    timeline = current["records"]
    known = {n["name"] for n in (windows or {}).get("nodes",{}).values() if n.get("kind")=="task"}
    for name,prefix in ((UPDATE_TASK,"upgrade"),(HEVC_TASK,"hevc"),(VHDX_TASK,"vhdx"),(WUD_GUARD,"guard"),
                        (UX_TASK,"notification"),(DEFENDER_TASK,"defender"),(SONARR_WORKER,"sonarr")):
        # The WUD guard can be hidden from the standard account while its events remain readable.
        if name==UX_TASK:
            if not old.get("notificationRecords") and not any(e["task"]==name for e in timeline):
                continue
        elif name not in known and not (name==WUD_GUARD and WUD_TASK in known):
            continue
        # Keep nightly evidence separate so frequent tasks cannot evict it or move the event cursor.
        backfill = old.get(prefix+"Records",[])
        retry = old.get(prefix+"Refresh",0)
        if current.get("gap")==current["observed"] or not current["observed"]<retry<=current["observed"]+3600:
            try:
                backfill = scheduler_records(None,task=name)
                retry = current["observed"]+3600
            except (OSError,ValueError):
                backfill = []
                retry = current["observed"]+300
        updates = {}
        if name==UPDATE_TASK and current.get("gap")!=current["observed"]:
            # The scheduler log may rotate before the next nightly run.
            cutoff = (current["observed"]-7*86400)*1000
            updates.update((e["record"],e) for e in old.get("upgradeRecords",[]) if e["at"]>=cutoff)
        updates.update((e["record"],e) for e in backfill)
        updates.update((e["record"],e) for e in timeline if e["task"]==name and
                       not (updates.get(e["record"],{}).get("notificationLaunch") or updates.get(e["record"],{}).get("defenderScan")))
        current[prefix+"Records"] = sorted(updates.values(),key=lambda e:e["record"],reverse=True)[:20]
        current[prefix+"Refresh"] = retry
        timeline = [e for e in timeline if e["task"]!=name]+current[prefix+"Records"]
    # Keep infrequent maintenance runs across hourly log rotation and high-volume task bursts.
    retained = {} if current.get("gap")==current["observed"] else old.get("cleanupRecords",{})
    current["cleanupRecords"] = {}
    cutoff = (current["observed"]-7*86400)*1000
    for name in CLEANUP_PEERS.keys() & known:
        saved = {e["record"]:e for e in retained.get(name,[]) if e["at"]>=cutoff}
        saved.update((e["record"],e) for e in timeline if e["task"]==name and e["at"]>=cutoff)
        if saved:
            recent = sorted(saved.values(),key=lambda e:e["record"],reverse=True)[:40]
            current["cleanupRecords"][name] = recent
            timeline = [e for e in timeline if e["task"]!=name]+recent
    runs = {}
    for event in timeline:
        task = event["task"].casefold()
        correlation = (event["run"] or f"record:{event['record']}").strip("{}").lower()
        run = runs.setdefault((task, correlation), dict(task=event["task"], correlation=correlation,
                                                      events=[], outcome="Incomplete evidence"))
        code = event["event"]
        run["events"].append(dict(at=event["at"], record=event["record"], result=event["result"],
                                  label=TASK_EVENTS[code]))
        if event["result"] and (hint:=task_result_hint(event["result"])):
            run["events"][-1]["resultHint"] = hint
        if event.get("defenderScan"):
            run["events"][-1]["defenderScan"] = True
        if event.get("notificationLaunch"):
            run["events"][-1]["notificationLaunch"] = True
        if code == 100:
            run["start"] = event["at"]
            if task==SYNC_TASK.casefold() and event.get("syncSystem") is True:
                run["syncSystem"] = True
            elif task==SYNC_TASK.casefold() and event.get("syncUser") is True:
                run["syncUser"] = True
        if code in TRIGGERS:
            run["trigger"] = TRIGGERS[code]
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
        if (run["outcome"]=="Action needs review" and "durationMs" in run
                and [e["label"] for e in run["events"] if e["label"] not in TRIGGERS.values()] ==
                    [TASK_EVENTS[i] for i in (100,200,201,102,328)]
                and any(e["label"]==TASK_EVENTS[201] and str(e["result"])=="2147943691" for e in run["events"])):
            run["outcome"] = "Deferred · idle period ended"
        current["runs"].setdefault(run["task"], []).append(run)
    for run in current["runs"].get(DEFENDER_TASK,[]):
        events = run["events"]
        if (run["outcome"]!="Action needs review" or "durationMs" not in run
                or [e["label"] for e in events if e["label"] not in TRIGGERS.values()] !=
                   [TASK_EVENTS[i] for i in (100,200,201,102)]):
            continue
        start,finish = [e for e in events if e["label"] in (TASK_EVENTS[200],TASK_EVENTS[201])]
        if not run["start"]<=start["at"]<=finish["at"]<=run["end"]:
            continue
        if finish.get("result")=="2147943691":
            if evidence:=defender_interruption(start["at"],finish["at"]):
                run["defenderStop"] = evidence
            continue
        if not finish.get("defenderScan"):
            continue
        prior = next((r for r in old.get("runs",{}).get(DEFENDER_TASK,[])
                      if r["correlation"]==run["correlation"] and r["events"]==events),{})
        evidence = prior.get("defenderSkip") or defender_skip(start["at"],finish["at"])
        if evidence:
            run.update(outcome="Skipped · recent scan",defenderSkip=evidence)
    records = current.pop("syncRecords")
    if records is not None:
        runs = current["runs"].get(SYNC_TASK,[])
        holds = []
        for record in records:
            passed = record["category"]==SYNC_PASS
            if not passed:
                holds.append(record)
            matches = [r for r in runs if "durationMs" in r and r["start"] <= record["at"] <= r["end"]]
            if len(matches) == 1:
                matches[0].setdefault("syncPasses" if passed else "holds",[]).append(record)
        current["syncLog"] = dict(task=SYNC_TASK,entries=len(holds),passes=len(records)-len(holds),
            timeouts=sum(h["category"] == "Pipe read timeout" for h in holds),
            latest=max((h["at"] for h in holds),default=None))
    sonarr_evidence(current["runs"])
    vhdx_evidence(current["runs"].get(VHDX_TASK,[]))
    hevc_evidence(current["runs"].get(HEVC_TASK,[]),current["observed"])
    if upgrades:=current["runs"].get(UPDATE_TASK):
        previous = old.get("runs",{}).get(UPDATE_TASK,[])
        if [r["events"] for r in previous]==[r["events"] for r in upgrades]:
            for prior,run in zip(previous,upgrades):
                for field in ("upgradeFailures","upgradeChecks"):
                    if prior.get(field):
                        run[field] = [dict(item) for item in prior[field]]
                run["packageEvidence"] = prior.get("packageEvidence",False)
        update_failures(upgrades)
    execution_evidence(current,old,windows or {})


RESIDENT_TASKS = {r"\homelab\ai\opencode\monitorsession", r"\homelab\applications\assistant\startrouter",
                  r"\homelab\applications\awac\startcontroller", r"\labmcp shared service"}


def confirmed_restart(name, latest, task):
    if (name.casefold() not in RESIDENT_TASKS or "end" in latest or latest.get("trigger")!="User launch"
            or task.get("state")!="Running" or task.get("lastResult")!="0x00041301"
            or [e["label"] for e in latest["events"]] != ["User launch","Started","Action started"]):
        return False
    try:
        return abs(datetime.fromisoformat(task["lastRun"]).timestamp() - latest["start"]/1000) < 2
    except (KeyError,ValueError,TypeError,OverflowError,OSError):
        return False


def execution_evidence(current, old, windows):
    tasks = {} if windows.get("error") else {uid.casefold():uid for uid,n in windows.get("nodes",{}).items()
                                             if n["kind"] == "task"}
    actions = defaultdict(list)
    for edge in windows.get("edges",[]):
        if edge["relation"] in ("references script","configured to launch"):
            target = edge["b"]
            actions[edge["a"]].append((edge.get("action"),target,windows["nodes"][target].get("sha256")))
    for name, runs in current["runs"].items():
        uid = "execution:" + name.casefold()
        task = tasks.get("task:" + name.casefold())
        definition = None
        if task:
            node = windows["nodes"][task]
            identity = {k:node.get(k) for k in ("principal","triggers","timeout","actionTypes","overlap","retryCount",
                                               "idleRequired","networkRequired")}
            definition = hashlib.sha256(json.dumps([identity,sorted(actions[task])],sort_keys=True).encode()).hexdigest()
        # A new in-flight run must not hide the last finished action.
        run = next((r for r in runs if "end" in r or r["outcome"] == "Action needs review"), runs[0])
        events = run["events"]
        finished = [e for e in events if e["label"] == TASK_EVENTS[201]]
        state = run["outcome"]
        if (state == "Scheduler completed" and finished and all(e["result"] in (0,"0") for e in finished)
                and len(finished) == sum(e["label"] == TASK_EVENTS[200] for e in events)):
            state = "Action returned zero"
        if (run.get("holds") or run.get("scanReview")) and state == "Action returned zero":
            state = "Action needs review"
        observed = events[-1]["at"]/1000
        previous = old.get("nodes",{}).get(uid,{})
        key = run["correlation"]
        same_run = previous.get("correlation")==key
        bound = previous.get("definition") if same_run else definition
        registration = windows["nodes"][task].get("registration") if task else None
        original = previous.get("registration") if same_run else registration
        binding = ("Unavailable" if not definition or not bound else
                   "Changed since observation" if definition!=bound or original and registration and original!=registration else
                   "Matched at observation" if original and registration else "Partial definition")
        current["nodes"][uid] = dict(kind="execution",name=name,state=state,trigger=run.get("trigger","Unknown"),
            correlation=key, lastEvent=observed, definition=bound, registration=original, binding=binding, checkVersion=3,
            failedRuns=sum(bool(r.get("holds") or r.get("scanReview")) or r["outcome"] in ("Action needs review","Start failed","Terminated") for r in runs),
            retainedRuns=len(runs), review=state in ("Action needs review","Start failed","Terminated") or
            binding == "Changed since observation")
        if (state in ("Action needs review","Terminated") and run is not runs[0]
                and "end" in run and runs[0].get("start",0)>run["end"]
                and any(e["label"]==TASK_EVENTS[111] for e in events)
                and not any(e["label"]==TASK_EVENTS[203] for e in events)
                and all(str(e["result"]) in ("0","2147943691") for e in finished)):
            if (task and finished and confirmed_restart(name,runs[0],windows["nodes"][task])
                    and not run.get("holds") and not run.get("scanReview") and not run.get("upgradeFailures")):
                current["nodes"][uid].update(state="Running after restart",review=False,
                    correlation=runs[0]["correlation"],lastEvent=runs[0]["events"][-1]["at"]/1000)
            else:
                current["nodes"][uid]["restartedAfterTermination"] = True
        if binding == "Matched at observation" and windows["nodes"][task].get("actionTypes") == ["ExecAction"]:
            targets = [windows["nodes"][target] for index,target,_ in actions[task] if index == 1]
            scripts = [n for n in targets if n["kind"] == "script" and n.get("workerResult")]
            if len(scripts) == 1 and any(n["kind"] == "program" and ntpath.basename(n["name"]).lower()
                                         in ("wscript","wscript.exe","cscript","cscript.exe") for n in targets):
                current["nodes"][uid]["workerResult"] = scripts[0]["workerResult"]
        if run.get("scanResult"):
            current["nodes"][uid].update(scanResult=run["scanResult"],scanReview=bool(run.get("scanReview")))
        if failures:=run.get("upgradeFailures"):
            count = len(failures)
            issue = f"WinGet · {count} failed upgrade"+("s" if count!=1 else "")
            if all(f["code"]=="0x8A15007D" for f in failures):
                issue = f"WinGet · {count} user package"+("s" if count!=1 else "")+" blocked by elevation"
            if len(failures)==1 and failures[0].get("linkConflicts"):
                issue = "WinGet · "+failures[0]["package"]+" removal failed · shared command aliases"
            current["nodes"][uid]["upgradeIssue"] = issue
        if task:
            current["edges"].append(dict(a=uid,b=task,relation="execution of"))
