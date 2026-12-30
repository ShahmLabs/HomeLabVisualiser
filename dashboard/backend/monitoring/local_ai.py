"""Summary: AWAC model discovery, reviewed residency requests and scoped local inference.
Description: Select models and send scoped inference requests to local services.
Name: local_ai.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Application
Trigger: Collector import
Parameters: No CLI. Use the typed arguments of the requested operation.
Dependencies: Python and collections, pathlib, urllib, probe, network, settings, hashlib, json, math, os, re, subprocess, sys, threading, time, control
Permissions: Collector user with access to aWAC catalog, user prompt and approved settings
Inputs: AWAC catalog, user prompt and approved settings
Outputs: Model placement, preferences and generated responses
Logging: Collector diagnostics and caller error handling
ExitCodes: Library functions return values or raise exceptions
SideEffects: Requests inference and can change reviewed model residency
Recovery: Check AWAC state before retrying a request
Example: Import local_ai from the visualiser runtime
"""
from collections import Counter, OrderedDict
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

import control
from probe import run
from network import fresh, heartbeat_check, monitor_targets
from settings import SCHEMA, sign

ENDPOINTS = {"loopback": "http://127.0.0.1:11434", "https": "https://ollama.lab.home.arpa"}
TOPICS = {
    "health": "Prioritize health status, open incidents and possible gaps.",
    "dependencies": "Prioritize dependency relationships, especially shared resources.",
    "resources": "Prioritize resource measurements, reservations and contention indicators.",
    "configuration": "Prioritize configuration differences, unknown settings and gaps in Compose coverage.",
    "operations": "Find evidence relevant to operational safety, script side effects and scheduler failures.",
    "faster": "Propose a shorter monitoring delay for faster detection.",
    "lighter": "Propose a longer monitoring delay to reduce collector overhead.",
    "ram": "Propose a new container RAM alert above observed Docker memory usage.",
}
LOCK = threading.Lock()
CACHE = OrderedDict()
USAGE = Counter()
HOLDS = {
    "Gaming":"AWAC is freeing memory for a game. Retry when pressure clears.",
    "Controller":"AWAC is not ready for normal inference.",
    "Maintenance":"Maintenance or training clearance is unconfirmed.",
    "Gateway":"The gateway is busy or closed.",
    "Workload":"A workload is busy or its gate is closed.",
    "Admission":"Live AWAC admission checks did not clear.",
    "Placement":"AWAC could not confirm stable model placement.",
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request(endpoint, method, body=None):
    url = ENDPOINTS[endpoint] + "/api/" + method
    data = json.dumps(body).encode() if body else None
    req = Request(url, data=data, headers={"Content-Type": "application/json"})
    with build_opener(ProxyHandler({}), NoRedirect()).open(req, timeout=25 if data else 3) as response:
        raw = response.read(131073)
    if len(raw) > 131072:
        raise ValueError("Oversized gateway response")
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("Invalid gateway response")
    return value


def catalog(endpoint="loopback"):
    installed = request(endpoint, "tags")["models"]
    resident = request(endpoint, "ps")["models"]
    if not isinstance(installed, list) or not isinstance(resident, list):
        raise ValueError("Invalid model list")
    placements = {}
    for row in resident:
        if (type(row.get("residency_epoch")) is not int or row["residency_epoch"] < 1
                or row["name"] in placements):
            raise ValueError("Unverified AWAC placement")
        placements[row["name"]] = row
    models = {}
    for item in installed:
        name, digest = item["name"], item["digest"]
        if (not re.fullmatch(r"[\w./:-]{1,160}", name) or name in models
                or not re.fullmatch(r"[a-fA-F0-9]{64}", digest)):
            raise ValueError("Invalid model identity")
        params = item["details"]["parameter_size"]
        if not isinstance(params,str) or not re.fullmatch(r"[0-9]{1,5}(?:\.\d{1,3})?[KMBT](?:-A[0-9]{1,5}(?:\.\d{1,3})?B)?", params):
            raise ValueError("Invalid model size")
        small = bool(re.fullmatch(r"4(?:\.\d+)?B", params))
        model = dict(name=name, digest=digest, parameters=params, state="installed", eligible=False)
        quantization = item["details"].get("quantization_level")
        if isinstance(quantization,str) and re.fullmatch(r"[A-Za-z0-9_-]{1,24}",quantization):
            model["quantization"] = quantization
        row = placements.pop(name, None)
        if row:
            if row["digest"] != digest or not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", row["device"]):
                raise ValueError("Conflicting placement")
            if any(type(row.get(k)) is not int or not 0 <= row[k] < 2**53
                   for k in ("context_length", "size_vram") if row.get(k) is not None):
                raise ValueError("Invalid placement metadata")
            model.update(state="resident", device=row["device"], epoch=row["residency_epoch"],
                         context=row.get("context_length"), allocatedVRAM=row.get("size_vram"),
                         eligible=small)
        models[name] = model
    if placements:
        raise ValueError("Resident model missing from catalog")
    return list(models.values())


# Reviewed AWAC native profiles and gateway digests. A tag alone cannot verify a runner.
# The dedicated RTX profile serves Q8 weights under the same client alias as the shared 4B runner.
SOLO_4B_DIGEST = "50ce062dbe80b319b83b6abe505ef551632f48fa242c826abe8c4c994b14cc07"
COMPACT_4B_DIGEST = "04a40ecea1c4cdb586e0ce970e574db0bf619996f66c67de166bf08a95180c37"
AWAC_MODELS = {
    "runner35B": ("OS-Software/Qwen4-35B-A3B-Heretic-v3:ud-iq4_xs", "40c7bdd2fd62becb73f69e1a2b921892047deff976376091ceba6419f8064e01"),
    "runner4B": ("qwen3.5:4b-q4_K_M", "d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04"),
    "runner12B": ("gemma4-uncensored:12b-q4_k_m", "02635254d20e4732b9b2b2ae4504509195ff88e6bd9fb1fac445b20dc9416bea"),
    "runner27B": ("DavidAU/Qwen3.8-27B-Turbo-Fable-Cold-Fusion:iq4_xs", "b0ea21f0484288689102d58e3ac3f45528dd5b42441627b4cab1df027d6aa10b"),
}


def residency_client(*args):
    folder = Path("C:/Program Files/HomeLab/AWAC/Desktop/Client")
    for name,stamp in (("bridge.py","e9b6301a3a1a14122a54ed0efde994f4e0a8fc8e9cfd12f44850532a56ff3844"),
                       ("win_pipe.py","1a25c832a67cde85a3bdb695281fb437beffa108569c9fec7978f18de94630e7")):
        path = folder/name
        if path.resolve(strict=True)!=path or hashlib.sha256(path.read_bytes()).hexdigest()!=stamp:
            raise ValueError("The AWAC desktop client changed. Check the installed release.")
    timeout = 105 if args[0]=="command" else 20
    return json.loads(run(sys.executable,"-IB",str(folder/"bridge.py"),*args,timeout=timeout))


def residency_options():
    state = residency_client("observe")
    details = state.get("details",{})
    model = state.get("residency",{})
    if (not state.get("ready") or state.get("mode")!="normal" or state.get("localLease")!="None"
            or details.get("AI availability")!="Enabled" or details.get("Training lease")!="None recorded"
            or details.get("Ollama update") not in ("No transaction database","No pending intent")
            or not model.get("can_change") or model.get("stage") or model.get("blocker")):
        raise ValueError("AWAC is busy or unavailable. Check the controller before changing models.")
    actions = {}
    if model.get("state")=="loaded" and model.get("action")=="unload":
        actions["residency-unload"] = "Unload and return to normal"
        if model.get("quick_context"):
            for size in (64,128):
                if model.get("context")!=size*1024:
                    actions[f"residency-context-{size}k"] = f"Switch to {size}K context"
    elif model.get("state")=="unloaded" and model.get("action")=="load":
        if model.get("game_name") and not model.get("game_override"):
            raise ValueError("Game Mode is protecting GPU memory. Review the AWAC game controls.")
        if model.get("qwen4_available") is True:
            actions["residency-load-qwen4-64k"] = "Load 35B · 64K context"
            actions["residency-load-qwen4"] = "Load 35B · 128K context"
        if model.get("context_selection"):
            for size in (64,128):
                actions[f"residency-load-{size}k"] = f"Load 27B · {size}K context"
        else:
            actions["residency-load"] = "Load 27B"
        if model.get("rp_selection"):
            actions["residency-load-rp"] = "Load RP"
            for draft in range(1,5):
                actions[f"residency-load-rp-mtp{draft}"] = f"Load RP · MTP {draft}"
    if not actions:
        raise ValueError("AWAC has no available model changes. Refresh after the current transition.")
    current = {"normal":"Normal","rp":"RP","rp-intel":"RP · Intel","large":"35B" if model.get("qwen4") else "27B"}.get(model.get("profile"),model["state"])
    if model.get("context"):
        current += f" · {model['context']//1024}K context"
    if model.get("draft"):
        current += f" · MTP {model['draft']}"
    return dict(current=current,actions=actions)


def rp_policy_command(action, **values):
    request = dict(action=action, **values)
    script = """
import hashlib,json,sys
from pathlib import Path
path = Path('C:/Program Files/HomeLab/AWAC/Controller/win_pipe.py')
data = path.read_bytes()
if hashlib.sha256(data).hexdigest()!='1a25c832a67cde85a3bdb695281fb437beffa108569c9fec7978f18de94630e7':
    raise ValueError('Unexpected AWAC pipe client')
exec(compile(data,str(path),'exec'))
print(json.dumps(client('AWAC-Production',json.load(sys.stdin),timeout=8)))
"""
    try:
        reply = json.loads(run(sys.executable,"-IB","-c",script,input_text=json.dumps(request),timeout=12))
        if reply.get("ok") is True and isinstance(reply.get("result"),dict):
            return reply["result"]
    except (OSError,ValueError,subprocess.SubprocessError):
        pass
    raise ValueError("AWAC could not confirm the RP policy. Check controller readiness and refresh.")


def rp_policy_preview(db,request):
    state = rp_policy_command("rp-policy-read")
    if not state.get("editable"):
        raise ValueError("Return to Normal in Model profile before editing RP limits.")
    before,after = state["values"],request.get("after")
    if (not isinstance(after,dict) or set(after)!={"context","output","reserve","critical"}
            or any(type(v) is not int for v in after.values())
            or after["context"] not in (65536,131072,196608,262144)
            or not 1<=after["output"]<=16384 or not 10<=after["reserve"]<=40
            or not 2048<=after["critical"]<=8192):
        raise ValueError("Choose supported RP token and memory limits.")
    if after["critical"] >= (state["total"]*after["reserve"]+99)//100:
        raise ValueError("The critical RAM threshold must be below the loading reserve.")
    if after==before:
        raise ValueError("Change at least one RP limit before review.")
    if request.get("before")!=before:
        raise ValueError("AWAC limits changed. Reopen the editor.")
    last = control.latest(db,"awac/residency")
    plan = dict(scope="awac",target="awac/residency",action="rp-policy-set",before=before,after=after,
                version=last[0] if last else 0,expires=int(time.time())+60)
    return dict(plan=plan,fingerprint=sign({"awac":plan}))


def residency_preview(db,request):
    if request.get("action")=="rp-policy-set":
        return rp_policy_preview(db,request)
    options = residency_options()
    action = request.get("action")
    if not isinstance(action,str) or action not in options["actions"]:
        raise ValueError("The requested AWAC change is unavailable. Refresh model placement.")
    last = control.latest(db,"awac/residency")
    plan = dict(scope="awac",target="awac/residency",action=action,before=options["current"],
                after=options["actions"][action],version=last[0] if last else 0,expires=int(time.time())+60)
    return dict(plan=plan,fingerprint=sign({"awac":plan}))


def residency_apply(db,approval):
    plan = approval.get("plan")
    if not isinstance(plan,dict) or sign({"awac":plan})!=approval.get("fingerprint") or plan["expires"]<=time.time():
        raise ValueError("Invalid or expired AWAC approval.")
    with control.LOCK:
        check = residency_preview(db,plan)["plan"]
        if dict(check,expires=plan["expires"])!=plan or plan["expires"]<=time.time():
            raise ValueError("AWAC placement changed. Review a fresh preview.")
        with db:
            change = db.execute("""INSERT INTO control_changes(target,approved,fingerprint,plan,actor,outcome)
                VALUES('awac/residency',?,?,?,?,'Pending')""",
                (time.time(),approval["fingerprint"],json.dumps(plan),os.getlogin())).lastrowid
        try:
            if plan["action"]=="rp-policy-set":
                reply = rp_policy_command(plan["action"],before=plan["before"],after=plan["after"])
                if reply.get("values")!=plan["after"]:
                    raise ValueError
            elif residency_client("command",plan["action"]).get("ok") is not True:
                raise ValueError
        except (OSError,ValueError,subprocess.SubprocessError):
            control.finish(db,change,"Unknown")
            raise ValueError(f"AWAC request unconfirmed. Check model placement and receipt {change} before retrying.") from None
        control.finish(db,change,"Accepted")
        return dict(id=change,outcome="Accepted",fingerprint=approval["fingerprint"])


def placement(snapshot):
    sources = snapshot.get("sources",{})
    awac, gateway = sources.get("AWAC",{}), sources.get("Ollama",{})
    node = awac.get("nodes",{}).get("controller:AWAC",{})
    if not node or not fresh(snapshot,awac):
        return [dict(key="awacProfile",status="Stale" if node else "Unavailable",observedAt=awac.get("observed"))]
    profile, policy = node.get("profile"), node.get("policy",{})
    state = ("Memory hold" if node.get("pressureHold") else "Matches" if node.get("placementStable") else
             "Changing" if node.get("residency") in ("loading","unloading","recovering") else "Unverified")
    display = "35B" if node.get("qwen4") else "27B"
    requested = node.get("requestedProfile")
    rows = [dict(key="awacProfile",expected=display if requested=="large" else requested,
                 effective=display if profile=="large" else profile,status=state,
                 observedAt=awac["observed"])]
    if not gateway.get("nodes") or not fresh(snapshot,gateway):
        rows.append(dict(key="gatewayModels",status="Stale" if gateway.get("observed") else "Unavailable",
                         observedAt=gateway.get("observed")))
    else:
        resident = {m["name"]:m for m in gateway["nodes"].values() if m["kind"]=="model" and m["state"]=="resident"}
        expected = {}
        if state=="Matches":
            large = profile=="large"
            context = policy.get("requestedContext")
            # Compact 4B moves to Intel at 128K, but runs on CUDA at 64K.
            intel = profile=="rp-intel" or (large and context==131072)
            expected["runner4B"] = dict(device="Vulkan" if intel else "CUDA0",
                                        context=262144 if profile=="normal" else 4096 if large else 16384)
            if profile!="normal":
                key = ("runner35B" if node.get("qwen4") else "runner27B") if large else "runner12B"
                expected[key] = dict(device="CUDA0",context=context)
        for key,(name,digest) in AWAC_MODELS.items():
            if key=="runner4B" and profile=="normal":
                digest = SOLO_4B_DIGEST
            elif key=="runner4B" and profile=="large":
                digest = COMPACT_4B_DIGEST
            model, rule = resident.pop(name,None), expected.get(key)
            if not model and not rule:
                continue
            row = dict(key=key,modelName=name,expected=rule,status=state,observedAt=gateway["observed"],
                       controllerAt=awac["observed"])
            if model:
                device, context = model["device"], model.get("context")
                row.update(effective=dict(device=device,context=context),modelDigest=model["digest"],
                           identityMatches=model["digest"]==digest,quantization=model.get("quantization"))
            if state=="Matches":
                if not model or not rule:
                    row["status"] = "Not resident" if not model else "Unexpected"
                elif not row["identityMatches"] or context is None or rule["context"] is None:
                    row["status"] = "Unverified"
                elif context!=rule["context"] or not (re.fullmatch(r"Vulkan[0-9]+",device)
                        if rule["device"]=="Vulkan" else device==rule["device"]):
                    row["status"] = "Mismatch"
            rows.append(row)
        if resident:
            rows.append(dict(key="otherModels",effective=len(resident),status="Unverified",observedAt=gateway["observed"]))
    for key in ("rpRequestContext","rpMaxOutputTokens","rpRamReserveMiB","rpRamCriticalMiB"):
        if key in policy:
            row = dict(key=key,effective=policy[key],status="Reported",observedAt=awac["observed"])
            if key=="rpRamReserveMiB" and "rpRamPercent" in policy:
                row["reservePercent"] = policy["rpRamPercent"]
            rows.append(row)
    return rows


def preferences(db):
    last = control.latest(db,"assistant")
    if not last:
        return dict(version=0,values=dict(endpoint="loopback",model=None,modelDigest=None))
    return dict(version=last[0],values=json.loads(last[1])["after"])


def selection(endpoint, model):
    if not isinstance(endpoint,str) or endpoint not in ENDPOINTS:
        raise ValueError("Choose a supported AWAC gateway.")
    digest = None
    if model is not None:
        try:
            digest = next(m["digest"] for m in catalog(endpoint) if m["name"]==model and m["eligible"])
        except Exception:
            raise ValueError("Choose a resident 4B model on this gateway or clear the preference.") from None
    return dict(endpoint=endpoint,model=model,modelDigest=digest)


def preview(db, draft):
    current = preferences(db)
    values = draft.get("values")
    if (type(draft.get("version")) is not int or draft["version"]!=current["version"]
            or not isinstance(values,dict) or set(values)!={"endpoint","model"}):
        raise ValueError("Refresh the assistant settings and select a gateway and model preference.")
    after = selection(**values)
    if "modelDigest" in draft and draft["modelDigest"]!=after["modelDigest"]:
        raise ValueError("Model identity changed. Refresh the model list.")
    if after==current["values"]:
        raise ValueError("No changes to preview")
    plan = dict(target="assistant",scope="assistant",version=current["version"],before=current["values"],
                after=after,expires=int(time.time())+300)
    return dict(plan=plan,fingerprint=sign({"assistant":plan}))


def apply(db, approval):
    plan,fingerprint = approval.get("plan"),approval.get("fingerprint")
    if not isinstance(plan,dict) or fingerprint!=sign({"assistant":plan}) or plan["expires"]<=time.time():
        raise ValueError("Invalid or expired assistant approval")
    after = plan["after"]
    if selection(after["endpoint"],after["model"])!=after:
        raise ValueError("Model identity changed. Preview the new selection.")
    with db:
        db.execute("BEGIN IMMEDIATE")
        now = time.time()
        if preferences(db)!=dict(version=plan["version"],values=plan["before"]) or plan["expires"]<=now:
            raise ValueError("Stale assistant preferences. Preview again.")
        change = db.execute("""INSERT INTO control_changes(target,approved,finished,fingerprint,plan,actor,outcome)
            VALUES('assistant',?,?,?,?,?,'Verified')""",(now,now,fingerprint,json.dumps(plan),os.getlogin())).lastrowid
        if preferences(db)!=dict(version=change,values=after):
            raise ValueError("Assistant preference readback failed")
    return dict(id=change,outcome="Verified",fingerprint=fingerprint)


# Model inputs use an explicit vocabulary. No component names, raw logs, user text,
# task arguments, file contents, environment names or values cross this boundary.
KINDS = set("backup drive partition peer udp container compose service process disk host task wsl program script network image bind volume "
            "port controller monitor group proxy certificate dns listener interface route model device execution coordinator update".split())
STATES = set("running stopped exited disabled ready healthy unhealthy down up pending maintenance "
             "resident installed configured expired stale unknown paused restarting dead starting".split())
STATES.update({"ready flag set", "within validity dates", "not yet valid", "expires within 30 days"})
STATES.update({"action returned zero", "action needs review", "start failed", "terminated", "preflight blocked",
               "trial failed or withheld", "no deployment performed", "route trial passed"})
RELATIONS = {
    "runs on", "mounts", "joins", "publishes", "depends on", "instantiated by", "uses image", "located on",
    "proxies to", "hosted by", "requires service", "requires driver", "opened by", "configured on", "configured to launch", "references script",
    "path on", "matches A template", "configured certificate", "managed by", "placed on", "mentions script",
}


def brief(snapshot, uid):
    sources = snapshot["sources"]
    matches = [(key, s) for key, s in sources.items() if uid in s["nodes"]]
    if not matches:
        raise ValueError("Component no longer in inventory")
    key, source = next((pair for pair in matches if pair[0] == "Windows"), matches[0])
    node = source["nodes"][uid]
    kind = node["kind"] if node["kind"] in KINDS else "component"
    states = [v.lower() for v in (node.get("state"), node.get("health"))
              if isinstance(v, str) and v.lower() in STATES]
    available = fresh(snapshot, source)
    facts, checks, provenance = {}, {}, {}

    def add(text, check, origin=key, area="health", observed=None):
        ref = "E" + str(len(facts)+1)
        facts[ref] = text
        checks[ref] = check
        provenance[ref] = dict(source=origin, area=area,
                               observed=observed if observed is not None else sources.get(origin, source)["observed"])
        return ref

    add(kind + " / " + (", ".join(states) or "status not classified") +
        (" / stale observation" if not available else " / cached observation" if source.get("reused") else " / current observation"),
        "Compare the observation time and state with an independent application check.")
    linked = {uid: n for s in sources.values() if fresh(snapshot, s) for uid, n in s["nodes"].items()}
    for side, opposite in (("a", "b"), ("b", "a")):
        counts = Counter((e["relation"], linked[e[opposite]]["kind"], name) for name, s in sources.items()
                         if fresh(snapshot, s) for e in s["edges"]
                         if e[side] == uid and e["relation"] in RELATIONS and e[opposite] in linked)
        for (relation, other, origin), count in sorted(counts.items())[:10]:
            target = other if other in KINDS else "component"
            a, b = ("Selection", target) if side == "a" else (target, "selection")
            add(f"{a} -> {relation} -> {b} ({count}).",
                "Inspect the outgoing links for current dependencies and configuration evidence."
                if side == "a" else "Review incoming links and trace dependents before maintenance.", origin, "dependencies")
    sockets = node.get("processSockets" if kind=="service" else "sockets")
    if sockets and available and fresh(snapshot,sources.get("Network",{})):
        add(f"Hosting process snapshot: {int(sockets.get('Established',0))} established TCP sockets, "
            f"{int(sockets.get('CloseWait',0))} in close wait, {int(sockets.get('UDP',0))} UDP bindings.",
            "Check process identity and shared service hosting. Socket counts alone cannot establish traffic volume or a fault.",
            "Network","resources",sockets["observed"])
        if sockets.get("Established"):
            bound = sum(int(i["established"]) for i in sockets.get("interfaces",[]))
            add(f"TCP peers: {int(sockets.get('loopback',0))} loopback, {int(sockets.get('hostAddress',0))} host address, "
                f"{int(sockets.get('globalAddress',0))} global, {int(sockets.get('linkLocal',0))} link-local, "
                f"{int(sockets.get('otherAddress',0))} other. Local interface identified for {bound}. "
                f"Linked services: {int(sockets.get('hostedServices',0))}.",
                "Review Sockets for interface bindings. A shared process cannot attribute individual connections to one service.",
                "Network","resources",sockets["observed"])
    if kind == "monitor" and key == "Kuma" and available:
        reason = node.get("failureReason")
        stamp = node.get("heartbeat")
        if (node.get("state")=="down" and not source.get("reused") and heartbeat_check(reason)
                and stamp and 0<=source["observed"]-stamp<=2*node.get("intervalSeconds",0)):
            add("Kuma reported DOWN · "+reason+".",heartbeat_check(reason),observed=stamp)
        target = monitor_targets(snapshot).get(uid)
        if target:
            route = "through a proxy" if target["via"]=="proxy" else "by network alias"
            add(f"Possible target {route}. Docker probe {target['probe']}.",
                "Verify the target mapping. Compare the monitor route with the container probe. They can test different paths.",
                "Docker")
        if node.get("state") == "up" and type(node.get("pingMs")) is int and node["pingMs"] >= 0:
            add(f"Latest successful response took {node['pingMs']} ms.",
                "Compare with earlier heartbeats on the Monitors chart.", observed=node.get("heartbeat"))
    if available and kind=="drive" and type(node.get("averageQueue")) in (float,int):
        add(f"Physical disk averaged {node['averageQueue']:.3f} outstanding requests.",
            "Compare read and write latency across volumes sharing this device.",area="resources")
        if node.get("slowQueueSamples",0)>=2:
            add(f"Possible disk contention over {node['slowQueueSamples']} consecutive intervals.",
                "Check overlapping workloads. Process I/O totals span all devices.",area="resources")
    if kind == "backup":
        add("Backup directory observed. Contents and restore capability unverified.",
            "Review the backup receipt and the latest isolated restore test.")
        if node.get("coverage")=="Subfolder only":
            add("The originals job targets a subfolder of the PhotoPrism mount.",
                "Verify independent coverage for files outside that subfolder.")
        if node.get("sharedDrive"):
            add("Possible source mount and backup share a reported drive.",
                "Verify the backup source and an independent copy before maintenance.")
    if kind == "model" and node.get("state") == "resident":
        if type(node.get("allocatedVRAM")) is int:
            add(f"Gateway-reported VRAM allocation: {node['allocatedVRAM'] / 2**20:.0f} MiB.",
                "Compare allocation with AWAC placement. Allocation does not establish active GPU use.", area="resources")
    if kind == "controller":
        add("AWAC idle with stable placement at sample time: " + ("yes" if node.get("availableForBrief") else "no"),
            "Review AWAC admission, workload contention and maintenance status.")
    if kind == "disk" and type(node.get("Size")) is int and node["Size"] > 0 and type(node.get("FreeSpace")) is int:
        add(f"Free disk space: {100 * node['FreeSpace'] / node['Size']:.1f}%",
            "Compare free space with the warning threshold and upcoming workload needs.", area="resources")
    if kind == "container" and type(node.get("restarts")) is int:
        add(f"Container restart count: {node['restarts']}",
            "Compare the restart count with the container start time and recent incidents.")
    environment = {}
    if kind == "container" and key == "Docker" and available:
        declarations = [item for item in source.get("environment", []) if item["uid"] == uid]
        counts = Counter(check["result"] for item in declarations
                         for check in item.get("comparison", {}).values())
        if counts:
            ref = add(f"Compose preferences vs container at creation. Matches: {counts['Matches']}. "
                      f"Differences: {counts['Differs']}. Uncertain: {counts['Unknown']+counts['Partial coverage']}.",
                      "Compare the highest observed declaration with Docker. Check other overrides before staging.", area="configuration")
            environment[ref] = "compare"
        inputs = sum(len(item.get("references", {}).keys() - set(item.get("shadowed", [])))
                     for item in declarations if item.get("scope") in ("environment", "env_file"))
        if inputs:
            ref = add(f"Highest observed declarations with variable references: {inputs}. Input sources unverified.",
                      "Compare files for this container. Confirm interpolation inputs with the stack owner.",
                      area="configuration")
            environment[ref] = "compare"
        missing = sum(source.get("gaps",{}).get(uid,{}).values())
        if missing:
            ref = add(f"Skipped Compose references: {missing}. Precedence may be incomplete.",
                      "Review skipped sources with the stack owner. Do not assume the visible files are authoritative.", area="configuration")
            environment[ref] = "gaps"
    if kind == "task" and re.fullmatch(r"0x[0-9A-F]{8}", str(node.get("lastResult"))):
        add(f"Last scheduler result: {node['lastResult']}. Application outcome unverified.",
            "Match the scheduler run to an application receipt or log entry.", area="operations")
    if kind == "script" and node.get("analysis") == "PowerShell AST":
        for operation in node["operations"]:
            if operation in ("File write", "HTTP request", "Potential deletion", "Launch or dispatch",
                             "Service control", "Docker command"):
                add(f"PowerShell command category: {operation}. Execution unverified.",
                    "Check conditional branches and scheduled principals before changing the script.", area="operations")
        add(f"Static try blocks: {int(node['tryBlocks'])}.",
            "Review failure propagation and retries. A try block does not verify recovery.", area="operations")
    events = sources.get("Events")
    if kind == "coordinator" and available and not source.get("automaticUnavailable"):
        add(f"Maintenance waits timed out in {int(node['waitTimeouts'])} of {int(node['reportsChecked'])} reports.",
            "Review the coordinator reports and current maintenance owners. Earlier waits do not prove a current lock.", area="operations")
        report = next(iter(source.get("automatic",[])),{})
        if report.get("timeout"):
            duration = round(report["finished"]-report["started"])
            add(f"Latest report records a maintenance timeout. Report duration: {duration} seconds.",
                "Review the wait targets in WUD updates. Duration covers the whole report.",
                area="operations",observed=report["finished"])
            scheduler = report.get("scheduler",{})
            if re.fullmatch(r"-?\d{1,10}",str(scheduler.get("result"))):
                add(f"One retained scheduler run enclosed this report. Action result: {int(scheduler['result'])}.",
                    "Compare the run timeline with the report. Timing alone cannot identify the invocation.",
                    "Events","operations",scheduler["observed"])
            for match in report.get("overlaps",{}).values():
                add(f"A reported wait target had {int(match['runs'])} overlapping runs and {int(match['holds'])} log holds in the report window.",
                    "Check the wait task timeline. Overlap does not prove which target delayed the update.",
                    "Events","operations",match["observed"])
    if kind in ("task","execution") and events and fresh(snapshot, events):
        runs = events["runs"].get(node["name"], [])
        if runs:
            failures = sum(bool(r.get("holds")) or r["outcome"] in ("Start failed", "Terminated", "Action needs review") for r in runs)
            add(f"Retained scheduler runs: {len(runs)}. Runs needing review: {failures}.",
                "Open Task Scheduler runs and compare event IDs and completion receipts.", "Events", "operations")
            timed_out = sum(any(h["category"] == "Pipe read timeout" for h in r.get("holds",[])) for r in runs)
            if timed_out:
                add(f"Sync log pipe read timeouts overlapped {timed_out} retained runs.",
                    "Compare hold times with the scheduler actions. The log does not identify the pipe or cause.", "Events", "operations")
    if available and key=="Windows" and kind=="process":
        share = node.get("cpuPercent")
        if type(share) in (float,int) and 0<=share<=100:
            add(f"Process used {share:.2f}% of host CPU capacity over the last interval.",
                "Compare with host queue readings before inferring contention.",area="resources")
        private = node.get("privateBytes")
        if type(private) is int and private>=0:
            add(f"Private commit {private/1048576:.1f} MiB.",
                "Compare with the working set. Private commit can include nonresident pages.",area="resources")
        peers = node.get("gpu",{}).get("busyPeers")
        if type(peers) is int and peers>0:
            add(f"Other observed processes sharing the busy GPU engine: {peers}.",
                "Review GPU peers. A shared busy engine does not establish starvation.",area="resources")
    metrics = sources.get("Stats", {}) if kind == "container" else source
    ram = None
    sample = metrics.get("samples", {}).get(uid)
    if sample and fresh(snapshot, metrics):
        for field in ("cpu", "memory"):
            value = sample.get(field)
            if type(value) in (float, int) and math.isfinite(value):
                add(f"{'CPU' if field == 'cpu' else 'Memory'} usage {value:.1f}%",
                    "Compare the latest sample with the hour trend before inferring sustained pressure.",
                    "Stats" if kind == "container" else key, "resources")
        if kind=="host" and key=="Windows":
            memory = node.get("memoryCounters",{})
            commit = memory.get("commitPercent")
            if type(commit) in (float,int) and 0<=commit<=100:
                add(f"System commit is {commit:.1f}% of the commit limit.",
                    "Compare available RAM and private commitments in Top memory.",area="resources")
            low = memory.get("lowMemorySamples")
            if type(low) is int and low>=2:
                add(f"At most 10% RAM available with page reads in {low} consecutive intervals.",
                    "Check Top memory. Page reads may include mapped files and do not identify the cause.",area="resources")
            queued = node.get("queuedSamples")
            if type(queued) is int and queued>=2:
                add(f"CPU queue and multiple busy processes during {queued} consecutive high-load samples.",
                    "Review Top CPU and compare workload timing before attributing delays.",area="resources")
            activity = source.get("activity",{})
            for labels,check in (
                ({"gpu":"GPU load %","memoryBusy":"VRAM busy %","vram":"VRAM used MiB"},
                 "Compare with AWAC placement. Host GPU use alone cannot identify the owner."),
                ({"cpuTemp":"CPU °C","gpuTemp":"GPU °C","cpuPower":"CPU W","gpuPower":"GPU W"},
                 "Check the sensor history before inferring sustained load or throttling."),
                ({"download":"Receive B/s","upload":"Send B/s"},
                 "These are host interface totals. Check endpoint activity before attributing traffic.")):
                parts = [f"{label} {activity[k]:g}" for k,label in labels.items()
                         if type(activity.get(k)) in (int,float) and math.isfinite(activity[k])]
                if parts:
                    add(", ".join(parts),check,key,"resources")
        if kind == "container" and key == "Docker" and available and node.get("state") == "running":
            rates = sample.get("ioRates",{})
            transfers = [f"{k} {rates[k]:.1f}" for k in ("receive","send","read","write")
                         if type(rates.get(k)) in (int,float) and math.isfinite(rates[k]) and rates[k]>=0]
            if transfers:
                add("Container bytes/s: "+", ".join(transfers)+".",
                    "Compare network and block I/O with workload timing. One interval cannot establish saturation.",
                    "Stats","resources",rates.get("at"))
            losses = [f"{k} {rates[k]}" for k in ("rxDropped","txDropped","rxErrors","txErrors")
                      if type(rates.get(k)) is int and rates[k]>0]
            if losses:
                add("Container network changes in one interval: "+", ".join(losses)+".",
                    "Compare dropped packets and errors with host counters and monitor latency before assigning a cause.",
                    "Stats","resources",rates.get("at"))
            usage = [v for _, _, v in snapshot.get("trends", {}).get(uid, [])
                     if type(v) in (float, int) and math.isfinite(v) and v >= 0]
            cap = node.get("limits", {}).get("memory")
            policy = metrics.get("pressure", {}).get(uid, {})
            if usage:
                peak = max(usage)
                ref = add(f"Docker RAM peak: {peak:.2f}% across {len(usage)} samples in the last hour.",
                          "Compare with the current cap. Gaps or cap changes can skew this sample peak.", "Stats", "resources")
                if (len(usage) >= 6 and type(cap) is int and cap > 0 and not policy.get("after")
                        and sample.get("memory") == usage[-1] and peak <= 90):
                    low = max(60, math.ceil(peak)+5)
                    ram = dict(ref=ref, low=low, high=min(95, low+10), limit=cap, version=policy.get("version", 0))
    history = snapshot.get("summaries", {}).get(uid, {})
    for metric,label in (("used","Disk use"),("memory","Memory use"),("gpu","GPU activity")):
        p = history.get(metric,{})
        if available and time.time()-3600<p.get("end",0)<=time.time() and "lower" in p:
            add(f"{label} six-hour projection from {p['hours']} hourly averages: {p['estimate']}% "
                f"(approximate prediction interval {p['lower']} to {p['upper']}%).",
                "Compare the forecast with current readings and past errors before acting.",
                "Hourly history","resources",p["end"])
        result = history.get("forecastResults",{}).get(metric)
        if available and result and result["issued"]<result["target"]<=time.time()-3600:
            add(f"{label} recorded forecast: {result['estimate']}%, observed mean {result['actual']}% "
                f"from {result['samples']} samples, absolute error {result['error']} percentage points.",
                "Check the target hour and prediction interval. A single result cannot establish future accuracy.",
                "Hourly history","resources",result["target"]+3600)
    if history.get("checks"):
        add(f"Passing health samples: {int(history['passing'])} of {int(history['checks'])}.",
            "Review gaps and the underlying checks. Sample share is not time-based uptime.")
    config = snapshot.get("effective")
    poll_ref = None
    if config:
        poll_ref = add(f"Monitoring delay: {int(config['pollSeconds'])} seconds between scans.",
                       "Check collector duration and freshness before changing the polling interval in Settings.",
                       "Visualizer settings", "monitoring")
        if type(snapshot.get("scanMs")) is int:
            add(f"Last collection took {snapshot['scanMs']} ms.",
                "The delay starts after each round. Longer scans also affect detection time.", "Visualizer scan", "monitoring")
        if kind == "disk":
            add(f"Low space warning below {int(config['diskFreePercent'])}% free.",
                "Preview a threshold change in Settings. A lower threshold can hide warnings.", "Visualizer settings")
    incidents = [i for i in snapshot["incidents"] if i["uid"] == uid]
    onset = max((i["opened"] for i in incidents if i["ended"] is None), default=None)
    if onset is not None:
        leads = {"Container failure","Container restart alert","Container RAM alert","Container memory pressure",
                 "Readiness timeout","Dependency failure"}
        for incident in incidents:
            finding = incident.get("finding",{})
            candidate = finding.get("candidate")
            if incident["ended"] is None and candidate in leads:
                conflict = " Docker also reported a healthy probe at capture." if finding.get("contradiction") else ""
                add(f"Open incident first finding: {candidate}.{conflict}",
                    "Compare the original evidence with current checks. The first finding does not prove causation.",
                    "Incident journal","health",finding.get("captured"))
        prior = max((i.get("priorOpenings",0) for i in incidents if i["ended"] is None),default=0)
        if type(prior) is int and 0 < prior <= 200:
            add(f"Prior openings for the same check in the 24 hours before onset: {prior}.",
                "Compare previous recoveries with this occurrence. Repetition alone does not identify a cause.",
                "Incident journal")
        changes = [e["observed"] for e in snapshot.get("events", []) if e["uid"] == uid
                   and e["change"] == "configuration changed" and 0 <= onset - e["observed"] <= 900]
        if changes:
            add("Configuration changed within 15 minutes before or at the latest open incident.",
                "Compare Activity with the change receipt. Timing alone cannot establish a cause.",
                "Change journal", "configuration", max(changes))
    add(f"Retained incidents: {len(incidents)}. Open: {sum(not i['ended'] for i in incidents)}.",
        "Check collector coverage and recent incidents. Missing alerts do not establish health.", "Incident journal")
    fingerprint = hashlib.sha256(json.dumps([uid, facts, node.get("sha256"), snapshot.get("revision"), ram],
                                             sort_keys=True).encode()).hexdigest()
    return dict(facts=facts, checks=checks, provenance=provenance, fingerprint=fingerprint,
                current=available, source=key, observed=source["observed"], pollRef=poll_ref, environment=environment,
                revision=snapshot.get("revision"), ram=ram)


def generate(model, topic, context, endpoint, current):
    facts = context["facts"]
    instructions = ("Rank up to three distinct evidence IDs by relevance to the task. "
                    'Return only a JSON array of IDs like ["E2","E1"]. No prose or markdown. '
                    "Only select IDs present in the evidence. " + TOPICS[topic])
    draft = topic in ("faster", "lighter", "ram")
    if draft:
        if topic == "ram":
            limits = context["ram"]
            field, ref = "percent", limits["ref"]
            low, high = limits["low"], limits["high"]
        else:
            rule = SCHEMA["pollSeconds"]
            field, ref = "pollSeconds", context["pollRef"]
            low, high = (rule["min"], current-1) if topic == "faster" else (current+1, rule["max"])
        if low > high:
            raise ValueError("No setting in range")
        instructions = (TOPICS[topic] + f" Choose an integer between {low} and {high} inclusive. "
                        f"Return only JSON with keys {field} (integer) and citations (array of one to three "
                        f"distinct evidence IDs including {ref}). No prose or markdown.")
    body = dict(model=model, messages=[dict(role="system", content=instructions),
                                      dict(role="user", content=json.dumps(facts))],
                stream=False, think=False, options=dict(temperature=0, num_predict=64))
    response = request(endpoint, "chat", body)
    message = response["message"]
    answer = message["content"]
    if (response.get("model") != model or response.get("done") is not True
            or message.get("tool_calls") or not isinstance(answer, str) or not 1 <= len(answer) <= 1600):
        raise ValueError("Unusable local response")
    citations = json.loads(answer)
    proposal = None
    if draft:
        if not isinstance(citations, dict) or set(citations) != {field, "citations"}:
            raise ValueError("Invalid proposal")
        proposal, citations = citations[field], citations["citations"]
        if (type(proposal) is not int or not low <= proposal <= high or
                not isinstance(citations, list) or ref not in citations):
            raise ValueError("Invalid proposal")
    if (not isinstance(citations, list) or not 1 <= len(citations) <= 3
            or not all(isinstance(ref, str) and ref in facts for ref in citations)
            or len(set(citations)) != len(citations)):
        raise ValueError("Invalid evidence references")
    return dict(answer=citations, proposal=proposal)


def explain(snapshot, query, telemetry):
    topic, endpoint = query.get("topic"), query.get("endpoint")
    model = query.get("model")
    if (not all(isinstance(x, str) for x in (topic, endpoint, model))
            or topic not in TOPICS or endpoint not in ENDPOINTS):
        raise ValueError("Choose an available model, endpoint and topic")
    context = brief(snapshot, query["id"])
    if not context["current"] or context["fingerprint"] != query.get("fingerprint"):
        raise ValueError("Evidence changed or stale. Reopen the component brief.")
    poll = (snapshot.get("effective") or {}).get("pollSeconds")
    if topic == "ram" and not context["ram"]:
        raise ValueError("No RAM suggestion available for this selection.")
    if topic in ("faster", "lighter") and (not poll or poll == SCHEMA["pollSeconds"]["min" if topic == "faster" else "max"]):
        raise ValueError("No further change in that direction is supported.")
    if not LOCK.acquire(blocking=False):
        USAGE["deferred"] += 1
        raise ValueError("Another local explanation is in progress")
    try:
        reason = "The gateway model list could not be verified."
        try:
            current = catalog(endpoint)
            selected = next((m for m in current if m["name"] == model and m["eligible"]), None)
            if not selected or selected["digest"] != query.get("digest"):
                reason = "Refresh the selection. The 4B model changed or is no longer resident."
                raise ValueError("Model unavailable")
            placement = tuple(sorted((m["name"],m["digest"],m["device"],m["epoch"],m["context"])
                                     for m in current if m["state"]=="resident"))
            key = (context["fingerprint"], topic, model, placement, endpoint)
            cached = CACHE.get(key)
            if cached and time.monotonic()-cached[0] < 600 and query.get("refresh") is not True:
                USAGE["cacheHits"] += 1
                return dict(**cached[1], cached=True, created=cached[2])
            windows = snapshot["sources"].get("Windows")
            if windows and fresh(snapshot,windows):
                for host in windows["nodes"].values():
                    if host["kind"]!="host":
                        continue
                    if host.get("queuedSamples",0)>=2 or host.get("memoryCounters",{}).get("lowMemorySamples",0)>=2:
                        reason = "Windows reports sustained CPU or memory pressure. Retry after load falls."
                        raise ValueError("Busy")
            reason = "AWAC admission status is unavailable."
            status = telemetry()
            if status.get("availableForBrief") is not True:
                reason = HOLDS.get(status.get("briefHold"),reason)
                raise ValueError("Busy")
        except Exception:
            USAGE["deferred"] += 1
            raise ValueError("Deferred. "+reason) from None
        try:
            answer = generate(model, topic, context, endpoint, poll)
            if [m for m in current if m["state"] == "resident"] != [
                    m for m in catalog(endpoint) if m["state"] == "resident"]:
                raise ValueError("Placement changed")
        except Exception:
            USAGE["failed"] += 1
            raise ValueError("No verified response. Check gateway availability, placement and citations.") from None
        USAGE["verified"] += 1
        created = time.time()
        CACHE[key] = (time.monotonic(), answer, created)
        CACHE.move_to_end(key)
        if len(CACHE) > 64:
            CACHE.popitem(last=False)
        return dict(**answer, cached=False, created=created)
    finally:
        LOCK.release()
