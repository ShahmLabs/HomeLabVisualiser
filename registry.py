"""Summary: On-demand index of the typed preferences exposed by the local adapters.
Description: Expose editable fields and evaluate adapter availability.
Name: registry.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Application
Trigger: Collector import
Parameters: No CLI. Use the typed arguments of the requested operation.
Dependencies: Python and concurrent, discovery, environment, network, json, re, subprocess, time, compose, control, deployment, local_ai, media, qbittorrent, seerr, settings, verification
Permissions: Collector user with access to collector state and adapter schemas
Inputs: Collector state and adapter schemas
Outputs: Preference registry and availability evidence
Logging: Collector diagnostics and caller error handling
ExitCodes: Library functions return values or raise exceptions
SideEffects: Queries local adapters on demand
Recovery: Refresh the affected adapter and regenerate the registry
Example: Import registry from the visualiser runtime
"""
from concurrent.futures import ThreadPoolExecutor
import json
import re
import subprocess
import time

import compose
import control
import deployment
from discovery import image_defaults
from environment import preferences, KEY, OLLAMA_READINGS, PHOTO_WORKERS, PREFERENCES, WUD_LIMITS
import local_ai
import network
from network import fresh
import media
import qbittorrent
import seerr
import settings
import verification

INPUT_RULES = {"":"Direct", "pass":"Pass through", "?":"Must be set", ":?":"Must be nonempty", "-":"Default if unset",
               ":-":"Default if unset or empty", "+":"Alternate if set", ":+":"Alternate if nonempty"}


def windows_scopes(windows, index, stale):
    scopes = windows.get("environment",{})
    names = {scope:{name.upper() for name in keys} for scope,keys in scopes.items()}
    session = index.get("session")
    typed = {r["key"]:r for r in index["rows"] if r["adapter"]=="windows" and r["scope"]=="User"}
    comparison = index.get("collectorComparison",{})
    keys = set(typed).union(session or {}, comparison, *names.values())
    rows = []
    def presence(scope, key):
        if scope not in names or stale:
            return "Unknown"
        return "Present" if key in names[scope] else "Absent"

    for key in sorted(keys):
        row = dict(key=key, owner="Windows", probe=presence("process",key), probeAt=windows.get("observed"),
                   observedAt=index.get("sessionAt"), access="Read only",collectorComparison=comparison.get(key,
                       "Both absent" if "collectorComparison" in index and session is not None else "Unknown"))
        if key in typed:
            item = typed[key]
            row.update(machine=item["machine"],user=item["user"],session=item["effective"],
                       status=item["effectiveSource"],typed=True,adapter="windows",
                       target=item["target"],access=item["access"])
        else:
            row.update(machine=presence("machine",key),user=presence("user",key),
                       session=session.get(key,"Absent") if session is not None else "Unknown",
                       status="Partial" if stale or session is None else "Name only")
            if key in control.EMPTY_OVERRIDE_KEYS and not stale and session is not None:
                try:
                    state = control.override_scopes(key)
                    row.update(state)
                    if state["user"]=="Empty" and state["machine"]!="Present" and key not in session:
                        row.update(status="Empty override",access="Remove empty",target="user/"+key)
                except OSError:
                    row["status"] = "Partial"
        rows.append(row)
    return rows


def managed_environment(db, containers):
    live = {r[0]:r for r in containers}
    managed = {}
    available = None
    for version,target,body,outcome in deployment.latest_projects(db):
        if outcome not in ("Verified","Rolled back"):
            continue
        plan = json.loads(body)
        specs = plan["after" if outcome=="Verified" else "before"]
        hashes = plan["newHashes" if outcome=="Verified" else "oldHashes"]
        origins = deployment.stack_origins(plan,prior=outcome=="Rolled back")
        for service,cid in plan["verified"]["containers"].items():
            row = live.get(cid)
            if (not row or service not in specs or row[17] or (row[6],row[7])!=(target[7:],service)
                    or row[2]!=specs[service]["id"] or not row[19] or row[19]!=hashes.get(service)):
                continue
            saved = {k:v for k,v in specs[service]["environment"].items() if v in PREFERENCES.get(k,())}
            sources = {}
            for key,origin in origins.get(service,{}).items():
                if key not in saved:
                    continue
                if "profileId" in origin:
                    if available is None:
                        available = dict(db.execute("SELECT id,name FROM profiles"))
                    origin = dict(origin,available=available.get(origin["profileId"])==origin["profile"])
                sources[key] = origin
            managed["container:"+cid] = dict(stack=target[7:],stackService=service,stackVersion=version,origins=sources,
                saved=saved,values=preferences(row[12],row[18],{k:PREFERENCES[k] for k in saved}))
    return managed


def candidate_chain(name, references):
    """Follow project input names only. A shell override can break a file cycle."""
    if name not in references:
        return "",[]
    pending = [(name,[])]
    branch = limit = None
    for _ in range(256):
        if not pending:
            break
        key,path = pending.pop()
        if key in path:
            return "Possible cycle",path+[key]
        if key not in references:
            continue
        if len(path)>=16:
            limit = path
            continue
        path = path+[key]
        nested = references[key]
        if isinstance(nested,list):
            branch = branch or path
            if len(nested)>16:
                limit = path
            pending.extend((child,path) for child in reversed(nested[:16]))
        else:
            pending.append((nested,path))
    if pending or limit:
        return "Depth limit",limit or pending[-1][1]
    if branch:
        return "Multiple inputs",branch
    return "Indirect",path+[key]


def input_preview(link,operator):
    session = link["windowsSession"]
    if link["coverage"]!="Observed" or link["rank"]!="Highest observed":
        return link["coverage"] if link["coverage"]!="Observed" else "Overridden"
    if session in ("Present","Empty"):
        source,empty = "Windows session",session=="Empty"
    elif session!="Absent":
        return "Session unknown"
    elif link.get("dependency"):
        return link["dependency"]
    elif link["candidate"] in ("Listed","Empty"):
        source,empty = "Project .env",link["candidate"]=="Empty"
    elif link["candidate"]=="No entry":
        source,empty = "Unset",False
    else:
        return "Unresolved"
    missing = source=="Unset" or empty and operator.startswith(":")
    if operator in ("-",":-") and missing:
        return "Use default"
    if operator in ("+",":+"):
        return "Empty" if missing else "Use alternate"
    if operator in ("?",":?") and missing:
        return "Required input missing"
    return "Empty in "+source if empty else source


def environment(snapshot, index, managed=None):
    """Compare like-for-like observations only. Never resolve interpolations from the host."""
    now = time.time()
    sources = snapshot.get("sources", {})
    lifetime = 2*(snapshot.get("effective") or {}).get("pollSeconds",60)+30
    rows, inputs, missing = [], [], list(index["missing"])
    drafts = {(index["editors"][r["target"]]["uid"],r["key"]):r for r in index["rows"]
              if r["adapter"]=="compose" and r["access"]=="Draft"}
    photo = index["editors"].get("options/"+deployment.PHOTO_SERVICE[8:],{})
    photo_fields = {env:key for key,env in deployment.PHOTO_FIELDS.items()}
    configurable = {r["containerUid"] for r in index["rows"] if r.get("containerUid") and r["access"]!="Read only"}
    ollama = {(r["containerUid"],r["key"]):r for r in index["rows"] if r["adapter"]=="ollama"}
    for name in ("Docker","Windows"):
        source = sources.get(name,{})
        age = now - source.get("observed",0)
        if snapshot.get("collectorError") or source.get("error") or source.get("pending") or not -5 <= age <= lifetime:
            if name not in missing:
                missing.append(name)

    docker = sources.get("Docker",{})
    aio = any(e["relation"]=="publishes" and e["b"]=="port:[127.0.0.1]:8080/tcp"
              and e.get("internal")=="8080/tcp"
              and docker["nodes"][e["a"]]["name"]=="nextcloud-aio-mastercontainer"
              and docker["nodes"][e["a"]].get("state")=="running"
              and docker["nodes"][e["a"]].get("tag","").startswith("ghcr.io/nextcloud-releases/all-in-one:")
              for e in docker.get("edges",[]))
    images = {e["a"]:e["b"][6:] for e in docker.get("edges",[])
              if e["relation"]=="uses image" and re.fullmatch(r"image:sha256:[0-9a-f]{64}",e["b"])}
    ollama_ids = tuple(sorted({images[uid] for uid,key in ollama if uid in images and "Docker" not in missing}))
    try:
        defaults = image_defaults(tuple(sorted(set(images.values()))[:128]),ollama_ids)
    except (OSError, subprocess.SubprocessError, ValueError):
        defaults = {}
    files = {}
    for item in docker.get("environment",[]):
        files.setdefault(item["uid"],[]).append(item)
    for uid,node in docker.get("nodes",{}).items():
        if node.get("kind") != "container":
            continue
        runtime = set(node.get("environment",[]))
        empty = set(node.get("emptyKeys",[]))
        known = docker.get("preferences",{}).get(uid,{})
        image = defaults.get(images.get(uid))
        gaps = docker.get("gaps",{}).get(uid,{})
        candidates = {k:v for item in files.get(uid,[]) if item["scope"]=="interpolation candidate"
                      for k,v in item["keys"].items()}
        dependencies = {k:v for item in files.get(uid,[]) if item["scope"]=="interpolation candidate"
                        for k,v in item.get("references",{}).items()}
        stack = (managed or {}).get(uid) if "Docker" not in missing else None
        saved = stack["saved"] if stack else {}
        if stack:
            if gaps=={"Standard input":1}:
                gaps = {}
            known = {**known,**stack["values"]}
        chain = {}
        for item in files.get(uid,[]):
            for key,value in item["keys"].items():
                rank = ("Candidate" if item["scope"]=="interpolation candidate" else
                        "Overridden" if key in item["shadowed"] else "Highest observed")
                if value not in PREFERENCES.get(key,()) and value not in ("empty","null","unresolved"):
                    value = "masked"
                declaration = dict(scope=item["scope"],path=item["path"],rank=rank,value=value)
                reference = item.get("references",{}).get(key)
                names = reference if isinstance(reference,list) else [reference]
                rules = item.get("inputRules",{}).get(key,[])
                passthrough = item["scope"]=="environment" and value in ("null","unresolved")
                if passthrough:
                    names, rules = [key], [(key,"pass")]
                if (passthrough or value=="masked") and 1 <= len(names) <= 16 and all(isinstance(k,str) and KEY.fullmatch(k) for k in names):
                    declaration["inputs"] = names
                    if len(names)==1:
                        declaration["reference"] = names[0]
                    if rank!="Candidate":
                        for name,operator in rules:
                            if name not in names or operator not in INPUT_RULES:
                                continue
                            candidate = ("Empty" if candidates.get(name)=="empty" else
                                         "Unresolved" if candidates.get(name)=="unresolved" else
                                         "Listed" if name in candidates else "Unknown" if gaps else "No entry")
                            inputs.append(dict(uid=uid,owner=node["name"],key=key,input=name,rule=INPUT_RULES[operator],operator=operator,
                                               candidate=candidate,scope=item["scope"],rank=rank,
                                               coverage="Stale" if "Docker" in missing else "Partial" if gaps else "Observed"))
                            dependency,path = candidate_chain(name,dependencies)
                            if path:
                                inputs[-1].update(dependency=dependency,inputChain=path)
                                if dependency=="Multiple inputs":
                                    inputs[-1]["branches"] = dependencies[path[-1]][:16]
                chain.setdefault(key,[]).append(declaration)
        for key in sorted(runtime | chain.keys() | (image or {}).keys() | saved.keys()):
            entries = chain.get(key,[])
            top = next((e for e in entries if e["rank"]=="Highest observed"),None)
            choices = PREFERENCES.get(key,())
            observed = ("Absent" if key not in runtime else "Empty" if key in empty else
                        known[key] if known.get(key) in choices else "Masked")
            reading = ollama.get((uid,key)) if "Docker" not in missing else None
            if reading:
                observed = reading["creation"]
            row = dict(uid=uid,key=key,owner=node["name"],observed=observed,observedAt=docker.get("observed"),access="Read only",
                       source=top["scope"] if top else "Docker" if key in runtime else ".env candidate",
                       declarations=entries,gaps=gaps)
            overridden = not top and key not in runtime and any(e["rank"]=="Overridden" for e in entries)
            if overridden:
                row["source"] = "Overridden"
            if image is not None:
                baseline = image.get(key,"Absent")
                if not reading and key in OLLAMA_READINGS and baseline in OLLAMA_READINGS[key]:
                    baseline = "Masked"
                row["imageDefault"] = baseline
                if key in image:
                    row["imageComparison"] = ("Image only" if observed=="Absent" else
                        "Masked" if "Masked" in (baseline,observed) else
                        "Matches image" if observed==baseline else "Overrides image")
                    if not top:
                        row["source"] = "Image key"
                elif key in runtime:
                    row["imageComparison"] = "Added at creation"
            if top:
                row["declared"] = top["value"]
                if "inputs" in top:
                    row["inputs"] = top["inputs"]
                if "reference" in top:
                    row["reference"] = top["reference"]
            if "Docker" in missing:
                status = "Stale"
            elif gaps:
                status = "Partial"
            elif not top:
                fallback = "No declaration" if key in runtime else "Overridden" if overridden else "Candidate"
                status = row.get("imageComparison",fallback)
            elif top["value"] in ("null","unresolved"):
                status = "Unresolved"
            elif top["value"]=="masked" and observed!="Absent":
                status = "Masked"
            elif observed=="Absent":
                status = "File only"
            elif top["value"]=="empty" or observed=="Empty":
                status = "Both empty" if top["value"]=="empty" and observed=="Empty" else "Differs"
            elif top["value"] in choices and observed in choices:
                status = "Matches" if top["value"]==observed else "Differs"
            else:
                status = "Masked"
            if status=="Partial":
                row["comparison"] = {"Matches image":"Matches image","Overrides image":"Overrides image"}.get(
                    row.get("imageComparison"),"Not compared")
                if reading and reading["status"] in ("Matches","Mismatch"):
                    row["comparison"] = "Map matches" if reading["status"]=="Matches" else "Map differs"
            row.update(status=status,review=status in ("Partial","Stale","Differs","File only","Unresolved"))
            if reading:
                row.update(mapStatus=reading["status"],mapped=reading["mapped"],
                           adapter="ollama",target=reading["target"],access=reading["access"],
                           mappedFile=reading["mappedFile"],fileChain=reading["fileChain"],comparisonAt=reading["observedAt"])
                if reading["status"]=="Mismatch":
                    row["review"] = True
                if "trackingStatus" in reading:
                    row.update(tracked=reading["tracked"],trackingStatus=reading["trackingStatus"],replaced=reading["replaced"])
                    row["review"] |= reading["trackingStatus"]!="Matches"
            draft = drafts.get((uid,key))
            if draft and draft.get("effective")==observed and status!="Stale":
                row.update(adapter="compose",target=draft["target"],access="Draft")
                if (draft["target"]==deployment.PHOTO_SERVICE and photo.get("uid")==uid
                        and key in photo_fields and photo["photoDocker"][photo_fields[key]]==observed):
                    field = photo_fields[key]
                    row["applicationOverride"] = dict(source="options.yml",key=field,stored=photo["photoValues"][field])
                if "fileValue" in draft:
                    row.update(fileValue=draft["fileValue"],fileDiffers=draft["fileDiffers"],canRecreate=draft.get("canRecreate",False))
                    row["review"] |= draft["fileDiffers"]
                for field in ("tracked","trackingStatus","replaced","savedReceipt","savedValues"):
                    if field in draft:
                        row[field] = draft[field]
                if draft.get("trackingStatus") in ("Drift","Replaced"):
                    row["review"] = True
                if "desired" in draft:
                    row["desired"] = draft["desired"]
                if draft["status"]=="Source changed":
                    row.update(status="Source changed",review=True)
            if stack:
                row.update(stack=stack["stack"],stackService=stack["stackService"],stackVersion=stack["stackVersion"])
                if key in saved:
                    result = "Masked" if observed=="Masked" else "Matches" if observed==saved[key] else "Differs"
                    row.update(source="Saved stack",declared=saved[key],status=result,review=result!="Matches")
                    if key in stack.get("origins",{}):
                        row["stackOrigin"] = stack["origins"][key]
                if choices and not draft and (key in saved or observed in choices):
                    row.update(adapter="deploy",target="deploy/"+stack["stack"],access="Edit")
            if row["access"]=="Read only":
                if status=="Stale":
                    reason = "Refresh Docker before checking the owner and its editable settings."
                elif aio and node["name"].startswith("nextcloud-aio-"):
                    row["aioConsole"] = True
                    reason = "Use Nextcloud AIO for supported settings. AIO generates the container environment."
                elif gaps:
                    reason = "Deployment sources are incomplete. Check the missing files with the stack owner."
                elif status=="Candidate" or "inputs" in row:
                    reason = "Confirm the deployment input and its consumers before changing a shared value."
                elif reading:
                    reason = "AWAC controls model placement. Check the active profile before changing runner settings."
                elif not choices:
                    reason = "No validated editor for this key. Use the stack's configuration or secret store."
                elif observed=="Masked":
                    reason = "The observed value is masked. Check the deployment source and supported choices."
                else:
                    reason = "No verified edit target. Check the service definition and current deployment owner."
                row["editGuidance"] = reason
                if uid in configurable:
                    row["configurationAvailable"] = True
            rows.append(row)

    windows = sources.get("Windows",{})
    scopes = windows_scopes(windows,index,"Windows" in missing)
    session = {}
    for row in scopes:
        value = row["session"]
        if row.get("typed"):
            value = ("Unknown" if row["status"]=="Unverified" else "Absent" if value is None else
                     "Empty" if value=="" else "Present")
        session[row["key"]] = value
    for link in inputs:
        node = docker["nodes"][link["uid"]]
        key = link["key"]
        link["windowsSession"] = session.get(link["input"].upper(),"Absent" if index.get("session") is not None else "Unknown")
        link["containerValue"] = ("Unknown" if "Docker" in missing or "environment" not in node else
                                  "Absent" if key not in node["environment"] else
                                  "Empty" if key in node.get("emptyKeys",[]) else "Present")
        link["preview"] = input_preview(link,link.pop("operator"))
        link["review"] = (link["preview"] in ("Possible cycle","Depth limit","Required input missing") or
                          link["coverage"]!="Observed" or link["rank"]=="Highest observed" and
                          (link["containerValue"] in ("Absent","Unknown") or
                           link["rule"] in ("Must be nonempty","Must be set") and
                           link["preview"] not in ("Windows session","Project .env","Empty in Windows session","Empty in Project .env")))
    supported = set()
    for item in index["rows"]:
        if item["adapter"]!="windows":
            continue
        scope,key = item["scope"],item["key"]
        supported.add((scope.lower(),key))
        status = item["status"]
        if not item["review"]:
            if scope=="Machine" and item["stored"] is not None and item["effectiveSource"]=="User":
                status = "Overridden"
            elif item["stored"] is None:
                status = "Inherited" if scope=="User" and item["effectiveSource"]=="Machine" else "Unset"
            else:
                status = "Matches" if item["stored"]==item["effective"] else "Differs"
        row = dict(item,source=scope,path=item["source"],declared=item["stored"],observed=item["effective"],
                   status=status,review=item["review"] or status=="Differs")
        rows.append(row)
    for scope,keys in windows.get("environment",{}).items():
        for key in keys:
            if (scope,key.upper()) in supported:
                continue
            stale = "Windows" in missing
            row = dict(key=key,owner="Windows",source="Probe process" if scope=="process" else scope.title(),access="Read only",
                       observedAt=windows.get("observed"),status="Stale" if stale else "Name only",review=stale)
            row["observed" if scope=="process" else "declared"] = "Masked"
            row["editGuidance"] = ("Refresh Windows before checking the variable scope." if stale else
                                   "Review PATH to change your user search order. Machine entries are separate." if key.upper()=="PATH" else
                                   "This is a process snapshot. Check the launching application and inherited scopes." if scope=="process" else
                                   "No validated editor for this key. Use Windows Environment Variables in the "+scope+" scope.")
            rows.append(row)
    sources = [dict(item,owner=docker["nodes"][item["uid"]]["name"],observedAt=docker["observed"])
               for item in docker.get("environmentFiles",[]) if item["uid"] in docker.get("nodes",{})]
    if managed and "Docker" not in missing:
        for item in sources:
            if item["status"]=="Standard input" and item["uid"] in managed:
                item.update(status="Saved stack",review=False,keys=len(managed[item["uid"]]["saved"]))
    return dict(rows=rows,inputs=inputs,files=sources,missing=missing,editors=index["editors"],broker=index["broker"],imageIds=images,
                windowsScopes=scopes)


def ram_status(snapshot, uid, policy, limit, running):
    rule = policy["after"]
    if not policy["version"]:
        return dict(status="Default")
    if rule and rule["limit"] != limit:
        return dict(status="Cap changed")
    if rule and not running:
        return dict(status="Stopped")
    sources = snapshot.get("sources", {})
    stats, docker = sources.get("Stats", {}), sources.get("Docker", {})
    lifetime = 2*(snapshot.get("effective") or {}).get("pollSeconds",60)+30
    if snapshot.get("collectorError") or any(source.get("pending") or source.get("error") or
            not -5 <= time.time()-source.get("observed",0) <= lifetime for source in (stats,docker)):
        return dict(status="Unverified")
    applied = stats.get("pressure",{}).get(uid,{})
    captured = docker.get("nodes",{}).get(uid,{})
    if (applied.get("version") != policy["version"] or applied.get("after") != rule or
            captured.get("limits",{}).get("memory") != limit):
        return dict(status="Awaiting scan")
    if not rule:
        return dict(status="Disabled", effective=None, sampledAt=stats["observed"])
    state = applied.get("state",{})
    if (captured.get("state") != "running" or uid not in stats.get("samples",{}) or
            state.get("threshold") != rule["threshold"] or state.get("required") != rule["required"]):
        return dict(status="No sample")
    return dict(status="Alert" if state["alert"] else "Counting" if state["count"] else "Monitoring",
                effective=rule, sampledAt=stats["observed"], consecutive=state["count"], clearBelow=state["clear"])


def file_tracking(db,target,last,editor):
    tracked = control.tracked_plan(db,target)
    if tracked:
        desired = tracked["after"]
        if target==verification.WSL_TARGET and "processors" in editor["values"] and "processors" not in desired:
            desired = dict(desired,processors="Default")
        editor.update(desired=desired,drift=editor["values"]!=desired)
        if desired.keys()!=editor["values"].keys():
            editor["sourceChanged"] = True
    if last and last[2] in ("Pending","Recovery required"):
        editor["outcome"] = last[2]
        return dict(status=last[2])
    return {} if tracked else dict(status="Configured")


def task_age_editors(db,snapshot):
    sources = snapshot.get("sources",{})
    kuma = sources.get("Kuma",{})
    monitors = kuma.get("nodes",{})
    if (not fresh(snapshot,kuma) or not fresh(snapshot,sources.get("Windows",{})) or
            not any(n.get("pushTarget","").startswith("task:") for n in monitors.values())):
        return {}
    try:
        limits,_,stamp,_ = verification.taskage_layout()
    except (ValueError,OSError,RecursionError):
        return {}
    editors = {}
    for uid,(mid,minutes,_,_) in limits.items():
        task,choices = verification.TASK_AGE_LIMITS[mid]
        if monitors.get(uid,{}).get("pushTarget","").removeprefix("task:").lstrip("\\")!=task:
            continue
        target = "taskage/"+uid
        last = control.latest(db,target)
        editor = dict(uid=uid,version=last[0] if last else 0,sha256=stamp,
                      values=dict(maxAgeMinutes=minutes),choices=dict(maxAgeMinutes=choices))
        editor.update(file_tracking(db,target,last,editor))
        editors[uid] = editor
    return editors


def wsl_settings(db,field):
    target = verification.WSL_TARGET
    try:
        text,stamp = network.read_config(verification.WSL_CONFIG)
        values = verification.wsl_layout(text)[0]
    except FileNotFoundError:
        return
    except (OSError,ValueError):
        field("wsl",target,"resources","WSL 2","Resources",".wslconfig",
              "Check file access, duplicate keys and supported whole GB limits.",None,status="Unavailable")
        return
    last = control.latest(db,target)
    editor = dict(version=last[0] if last else 0,sha256=stamp,values=values,choices=verification.WSL_CHOICES)
    status = file_tracking(db,target,last,editor)
    for key,value in values.items():
        field("wsl",target,key,"WSL 2","Resources",".wslconfig",
              "Applies to all WSL 2 distributions at the next cold start. No restart.",editor,
              stored=value,choices=verification.WSL_CHOICES[key],**status)


def dns_settings(db,snapshot,field):
    sources = snapshot.get("sources",{})
    last = control.latest(db,verification.DNS_TARGET)
    if not last and "DNS" not in sources:
        return
    try:
        dns,positions = network.ttl_layout(*network.read_config(network.COREFILE))
    except (OSError,ValueError):
        dns,positions = {"nodes":{}},{}
    checks = verification.dns_checks(dict(sources,DNS=dns))
    previous = {}
    if fresh(snapshot,sources.get("Docker",{})):
        for version,body in db.execute("SELECT version,results FROM verification ORDER BY id DESC LIMIT 10"):
            report = json.loads(body)
            if any(item.get("source")=="DNS" for item in report.values()):
                if version==verification.VERSION:
                    previous = report
                break
    blocked = last and last[2] in ("Pending","Recovery required")
    for zone in ("*.home.arpa","*.lab.home.arpa"):
        uid = "dns:"+zone
        node = dns["nodes"].get(uid)
        recovering = blocked and last[2]=="Recovery required" and json.loads(last[1])["uid"]==uid
        editable = node and node["ttl"]<=2147483647 and (not blocked or recovering)
        tracked = control.tracked_plan(db,verification.DNS_TARGET,uid)
        editor = dict(node,uid=uid,outcome=last[2] if blocked else "") if editable else None
        if editor and tracked:
            editor.update(desired=tracked["after"],drift=node["ttl"]!=tracked["after"])
        row = field("dns","dns/"+zone,"ttl",zone,"CoreDNS",str(network.COREFILE),
                    "Wildcard A answers · automatic reload",editor,
                    dnsUid=uid,min=0,max=2147483647)
        applied = db.execute("""SELECT json_extract(plan,'$.after'),finished FROM control_changes
            WHERE target=? AND outcome='Verified' AND json_extract(plan,'$.uid')=? ORDER BY id DESC LIMIT 1""",
            (verification.DNS_TARGET,uid)).fetchone()
        if tracked:
            row["desired"] = tracked["after"]
        if applied:
            row.update(lastApplied=applied[0],appliedAt=applied[1])
        if node:
            row.update(stored=node["ttl"],line=positions[uid]+1)
            probe = previous.get(uid,{})
            if probe.get("fingerprint")==checks[uid]["fingerprint"] and probe.get("observed") and fresh(snapshot,probe):
                if probe["status"]=="Passed":
                    row.update(effective=node["ttl"],effectiveSource="UDP and TCP",checkedAt=probe["observed"])
                elif probe["status"]=="Failed":
                    row["status"] = "Mismatch"
        if blocked:
            row["status"] = last[2]
        elif not node:
            row["status"] = "Unavailable"
        elif tracked and node["ttl"]!=tracked["after"]:
            row["status"] = "Drift"
        elif "status" not in row:
            row["status"] = "Matches" if "effective" in row else "Configured"


def restart_settings(db,containers,services,field):
    projects = None
    for row in containers:
        service = f"{row[6]}/{row[7]}"
        if not deployment.single_service(row,containers):
            continue
        if service in deployment.MAPPED_RUNTIME:
            if projects is None:
                projects = compose.deployment_map()
            if not deployment.runtime_owner(row,projects):
                continue
        elif service not in deployment.RESTART_SERVICES:
            continue
        uid = "container:"+row[0]
        policy = row[22]
        if not deployment.standard_policy(row):
            continue
        target = "restart/"+service
        item = services.get("compose/"+service,{})
        base = item.get("fileRestartPolicy") if item.get("uid")==uid else None
        status = "Docker only" if base is None else "Matches" if base==policy else "File differs"
        impact = "Changes Docker restart behavior immediately. The service keeps running. Recreation can reset the policy."
        editor = dict(uid=uid,policy=policy,basePolicy=base)
        if row[4:6]!=["running","healthy"]:
            status,editor,impact = "Blocked",None,"Wait for the container to be running and healthy."
        for key in (target,"power/"+service):
            last = control.latest(db,key)
            if last and last[2] in ("Pending","Recovery required"):
                status,editor,impact = last[2],None,"Check the unfinished container change in History."
                break
        saved = {}
        if editor and base and base!=policy and item.get("savedValues")=={"restart":base}:
            saved = dict(savedReceipt=item["savedReceipt"],savedValues=item["savedValues"])
        field("restart",target,"restartPolicy",row[1].lstrip("/"),"Docker","Docker inspect",impact,editor,
              containerUid=uid,effective=policy,basePolicy=base,status=status,choices=deployment.POLICIES,**saved)


def read(db, docker, snapshot, variables_only=False):
    rows, editors, missing = [], {}, []
    media_sources = {}
    media_connections = {}

    def field(adapter, target, key, owner, scope, source, impact, editor, **values):
        row = dict(adapter=adapter, target=target, key=key, owner=owner, scope=scope,
                   source=source, impact=impact, observedAt=time.time(), **values)
        if editor and adapter in ("config","compose") and key in editor.get("savedValues",{}):
            current = row.get("effective") if adapter=="config" else editor["observed"].get(key)
            if current!=editor["savedValues"][key]:
                row.update(savedReceipt=editor["savedReceipt"],savedValues=editor["savedValues"])
        if editor is None:
            row["access"] = "Read only"
        elif target not in editors:
            # Carry only data used by the matching preview form. Exclude connection and job records.
            keys = {
                "settings": ("values","schema","previous","revision"),
                "assistant": ("values","version","choices","digests"),
                "latency": ("uid","version","after","binding","canEnable"),
                "watch": ("uid","version"),
                "taskage": ("uid","version","sha256","values","choices"),
                "wsl": ("version","sha256","values","choices"),
                "dns": ("uid","name","sha256","ttl"),
                "ollama": ("uid","source","observed","mapped","overrideChoices","fileChain","canTrack","trackingVersion","tracked","trackingStatus","replaced"),
                "config": ("uid","source","version","fileMemory","memoryChoices","runningMemory","fileProbe","probeChoices","runningProbe","deployProbe",
                           "photoValues","photoChoices","photoDocker"),
                "restart": ("uid","policy","basePolicy"),
                "ram": ("uid","limit","version","before","after","running"),
                "compose": ("uid","version","source","observed","policy","baseline","previous","sourceChanged","fileValues","portOverride"),
                "windows": ("version","target","scope","user","machine","choices"),
                "path": ("version","target","user","machine","duplicates"),
                "startup": ("version","target","binding","enabled","idle","sourceChanged","setting","brokerReady"),
                "media": ("app","section","supported","source","revision","values","formats","customFormats","trackingOnly","version","sourceChanged"),
            }[adapter]
            editors[target] = {k:editor[k] for k in (*keys,"outcome","desired","drift","restore") if k in editor}
            if adapter in ("compose","config") and editor.get("deployProbe") and not target.startswith("limits/"):
                editors[target].update({k:editor[k] for k in ("fileValues","observed","fileProbe","probeChoices","runningProbe","deployProbe") if k in editor})
            if target=="media/jellyfin" and "runtime" in editor:
                editors[target].update({k:editor[k] for k in ("runtime","sessions","playback","checked")})
        rows.append(row)
        return row

    if not variables_only:
        dns_settings(db,snapshot,field)
        wsl_settings(db,field)
        config = settings.read(db)
        config["schema"] = settings.SCHEMA
        retained = {}
        if snapshot.get("effective"):
            samples = dict(samples=db.execute("SELECT count(*) FROM samples").fetchone()[0],
                           hardware=db.execute("SELECT count(*) FROM hardware").fetchone()[0],
                           containerIo=db.execute("SELECT count(*) FROM containerIo").fetchone()[0],
                           heartbeats=db.execute("SELECT count(*) FROM heartbeats").fetchone()[0])
            retained = dict(historyHours=samples,historyThousands=samples,
                            historyDays=dict(hourly=db.execute("SELECT count(*) FROM hourly").fetchone()[0]),
                            historyIncidents=dict(incidents=db.execute("SELECT count(*) FROM incidents WHERE ended IS NOT NULL").fetchone()[0]),
                            historyChanges=dict(events=db.execute("SELECT count(*) FROM events").fetchone()[0]))
        for key, rule in settings.SCHEMA.items():
            value = config["values"][key]
            current = (snapshot.get("effective") or {}).get(key)
            ready = not snapshot.get("collectorError") and config["revision"] == snapshot.get("revision") and current == value
            impact = "Zero checks every scan. Longer gaps delay network changes." if key=="networkMinutes" else "Collector reload"
            if key=="restartCount":
                impact = "Alert on Docker restart counter increases per container in 15 minutes. Zero disables alerts. No restart policy changes."
            if key in settings.BACKUPS:
                impact = "Limits new backups immediately. Existing archives are kept."
                ready = True
                current = value
            scope = "Backups" if key in settings.BACKUPS else "Monitoring"
            if key in settings.RETENTION:
                scope = "History"
                impact = "The next scan expires older rows. Open incidents, receipts and backups are kept."
                if key=="historyThousands":
                    impact = "Separate limits for resource samples, container I/O, hardware readings and monitor heartbeats. Zero uses the time limit alone."
            row = field("settings","monitoring",key,"Visualizer",scope,"inventory.sqlite",
                        impact,config,stored=value,desired=value,status="Current" if ready else "Awaiting scan",**rule)
            if key in retained:
                row["retained"] = retained[key]
            if current is not None:
                row["effective"] = current

        assistant = local_ai.preferences(db)
        saved = assistant["values"]
        ollama = snapshot.get("sources",{}).get("Ollama",{})
        current = fresh(snapshot,ollama)
        models = {n["name"]:n["digest"] for n in ollama.get("nodes",{}).values() if current and n.get("eligible")}
        assistant["digests"] = models
        assistant["choices"] = dict(endpoint=list(local_ai.ENDPOINTS),model=[None,*models])
        for key,choices in assistant["choices"].items():
            state = "Current"
            if key=="model" and saved["model"] is not None:
                state = ("Unverified" if not current else "Not resident" if saved["model"] not in models else
                         "Mismatch" if models[saved["model"]]!=saved["modelDigest"] else "Current")
            row = field("assistant","assistant",key,"Local assistant","AI brief","inventory.sqlite",
                        "Default selection for manual reviews. No model loads or automatic inference.",assistant,
                        stored=saved[key],choices=choices,status=state)
            if key=="model":
                row["modelDigest"] = saved["modelDigest"]

        rp_effects = {
            "rpRequestContext": "AWAC sets the RP context window for the prompt and response together.",
            "rpMaxOutputTokens": "AWAC caps each RP response. A request can ask for fewer tokens.",
            "rpRamReserveMiB": "AWAC calculates the free RAM needed to load RP from total physical memory.",
            "rpRamCriticalMiB": "AWAC blocks loading or releases RP when free RAM falls below this threshold.",
        }
        for evidence in local_ai.placement(snapshot):
            key = evidence["key"]
            runner = key.startswith("runner")
            scope = "RP policy" if key.startswith("rp") else "Placement"
            origin = "Ollama gateway" if runner or key in ("gatewayModels","otherModels") else "AWAC telemetry"
            impact = ("AWAC controls model placement. Gateway readings can change during a handoff." if runner else
                      rp_effects[key]+" Changing profiles keeps this limit." if key in rp_effects else
                      "AWAC manages the profile. RP can move the 4B model to Intel graphics.")
            row = field("awac","awac/residency",key,"AWAC",scope,origin,impact,None)
            row.update(evidence)
            if scope=="RP policy":
                row.pop("access")

        path = control.path_report(db)
        row = field("path","user/PATH","PATH","Windows","User",r"HKCU\Environment",
                    "Reorder user folders, remove exact repeats or remove a missing entry. New sessions only.",
                    path if path.get("matches") and (path["status"] in ("Duplicates","Missing folder","Recovery required") or
                            path["status"]=="Current" and path["user"]["count"]>1) else None,
                    stored=path.get("user",{}).get("count"),duplicates=len(path["duplicates"]),status=path["status"])
        if path.get("matches"):
            row["sessionEntries"] = path["machine"]["count"]+path["user"]["count"]

        windows = snapshot.get("sources",{}).get("Windows",{})
        for uid,version in control.service_watches(db).items():
            service = windows.get("nodes",{}).get(uid)
            state = service.get("state","Unknown") if service else "Missing"
            status = ("Stale" if not fresh(snapshot,windows) else
                      "Awaiting scan" if windows.get("serviceWatches",{}).get(uid)!=version else
                      "Alert" if state in ("Stopped","Paused","Missing") else state)
            row = field("watch","watch/"+uid[8:],"enabled",uid[8:],"Windows service","inventory.sqlite",
                        "Local outage alert by service name. No Windows changes.",dict(uid=uid,version=version),
                        stored=True,serviceState=state,status=status)
            row["observedAt"] = windows.get("observed")

        kuma = snapshot.get("sources",{}).get("Kuma",{})
        current = fresh(snapshot,kuma)
        monitors = kuma.get("nodes",{})
        for uid,editor in task_age_editors(db,snapshot).items():
            status = {"status":editor["status"]} if "status" in editor else {}
            field("taskage","taskage/"+uid,"maxAgeMinutes",monitors[uid]["name"],"Kuma collector","monitors.json",
                  "Next collector run. Higher limits delay overdue alerts. Task results stay unchanged.",editor,
                  monitorUid=uid,stored=editor["values"]["maxAgeMinutes"],choices=editor["choices"]["maxAgeMinutes"],**status)
        rules = control.latency_rules(db)
        uids = {uid for uid,node in monitors.items() if node.get("latencyKey")}
        targets = uids | {k for k,p in rules.items() if p["after"]}
        for uid in sorted(targets,key=lambda k:monitors.get(k,{}).get("name","").casefold()):
            policy = rules.get(uid,dict(version=0,after=None))
            node = monitors.get(uid,{})
            rule = policy["after"]
            binding = node.get("latencyKey")
            measured = kuma.get("latency",{}).get(uid,{})
            ready = bool(current and binding and node.get("state")=="up" and node.get("pingMs") is not None)
            editor = dict(policy,uid=uid,binding=binding,canEnable=ready) if ready or rule else None
            status = ("Stale" if not current else "Monitor changed" if rule and rule["binding"]!=binding else
                      "Default" if not policy["version"] else "Awaiting scan" if measured.get("version")!=policy["version"]
                      else measured.get("status","Disabled"))
            row = field("latency","latency/"+uid,"latencyAlert",node.get("name",policy.get("name")),"Kuma",
                        "inventory.sqlite","Local alert from distinct sampled heartbeats. Kuma stays unchanged.",editor,
                        monitorUid=uid,stored=rule,status=status)
            row["observedAt"] = kuma.get("observed")
            if ready:
                row.update(pingMs=node["pingMs"],heartbeat=node["heartbeat"])
            if policy["version"]:
                row.update(desired=rule,lastApplied=rule,appliedAt=policy["approved"])
            if status in ("Monitoring","Counting","Alert","Disabled"):
                row.update(effective=rule,consecutive=measured.get("count",0))

    with ThreadPoolExecutor(max_workers=1) as pool:
        tasks = pool.submit(control.startup_state)
        try:
            report = control.registry(db, include_session=variables_only)
            windows = report["rows"]
        except OSError:
            report = {}
            windows = []
            missing.append("Windows")
        for item in windows:
            scope = item["scope"]
            origin = item["effectiveSource"]
            valid = origin != "Unverified"
            precedence = {"User":"The user value takes priority over the machine setting.",
                          "Machine":"The user value is unset. New sessions inherit the machine value.",
                          "Unset":"Neither Windows scope sets this variable.",
                          "Unverified":"The stored values cannot explain the new session value."}[origin]
            row = field("windows",item["target"],item["key"],"Windows",scope.title(),
                        ("HKCU" if scope == "user" else "HKLM") + "\\" + control.SCOPES[scope][1],
                        "New processes only",item if valid else None,stored=item[scope],effective=item["effective"],
                        process=item["process"],machine=item["machine"],user=item["user"],label=item["label"],choices=item["choices"],
                        precedence=precedence,effectiveSource=origin)
            if not valid:
                row["status"] = "Unverified"
        try:
            containers = docker()
        except (OSError, subprocess.SubprocessError, ValueError):
            missing.append("Docker")
            containers = None
        if containers is not None:
            runners = compose.ollama_settings(db,containers)
            runner_ids = {item["uid"] for item in runners.values() if item.get("uid")}
            images = {"container:"+r[0]:r[2] for r in containers if "container:"+r[0] in runner_ids
                      and re.fullmatch(r"sha256:[0-9a-f]{64}",r[2] or "")}
            defaults = {}
            if images and not variables_only:
                ids = tuple(sorted(set(images.values())))
                try:
                    defaults = image_defaults(ids,ids)
                except (OSError,subprocess.SubprocessError,ValueError):
                    pass
            for target,service in runners.items():
                observed,mapped,tracked = service["observed"],service["mapped"],service.get("tracked",{})
                for key in sorted(observed.keys() | mapped.keys() | tracked.keys()):
                    actual = observed.get(key,"Absent" if service.get("uid") else "Unavailable")
                    expected = mapped.get(key,"Unavailable" if service["fileChain"]=="Unverified" else "No declaration")
                    status = ("Unverified" if actual in ("Masked","Unavailable") or expected in ("Masked","Unavailable","No declaration")
                              else "Matches" if actual==expected else "Mismatch")
                    row = field("ollama",target,key,target.split("/")[1],"Ollama","Docker and deployment map",
                                "Creation values alone cannot establish active model settings. AWAC controls placement.",
                                service if service["canTrack"] or tracked else None,containerUid=service.get("uid"),
                                creation=actual,mapped=expected,mappedFile=service["files"].get(key),status=status,
                                fileChain=service["fileChain"])
                    default = defaults.get(images.get(service.get("uid")),{}).get(key)
                    if default in OLLAMA_READINGS.get(key,()) and actual in OLLAMA_READINGS[key]:
                        comparison = "Matches image" if actual==default else "Overrides image"
                        row.update(imageDefault=default,imageComparison=comparison)
                        if expected=="No declaration":
                            row.update(mapStatus=status,status=comparison,source="Docker and image defaults")
                    if tracked:
                        row.update(tracked=tracked.get(key),trackingStatus=service["trackingStatus"],replaced=service["replaced"])
            services = deployment.compose_settings(db,containers)
            if deployment.PHOTO_SERVICE in services:
                try:
                    photo = deployment.photo_editor(db,containers,services[deployment.PHOTO_SERVICE])[0]
                except (ValueError,OSError,KeyError,TypeError,AttributeError,RecursionError):
                    missing.append("PhotoPrism options.yml")
                else:
                    for key,value in photo["photoValues"].items():
                        field("config","options/"+deployment.PHOTO_SERVICE[8:],key,"photoprism","PhotoPrism options",
                              str(deployment.PHOTO_PATH),"Overrides Docker. Preview checks PhotoPrism configuration. No restart.",
                              photo,containerUid=photo["uid"],stored=value,choices=photo["photoChoices"][key],
                              dockerDefault=photo["photoDocker"][key],status="Saved override")
            if not variables_only:
                restart_settings(db,containers,services,field)
                for target,item in services.items():
                    for key,value in item.get("fileProbe",{}).items():
                        running = item["runningProbe"][key]
                        field("config","probes/"+target[8:],key,target.split("/")[-1],"Health check",
                              item["owner"]["files"][item.get("probeLayer",0)],"Save for later or replace this service now. Requests may fail during restart." if item["deployProbe"] else
                              "Timings apply on recreation. Longer intervals can delay detection.",
                              item,containerUid=item["uid"],stored=value,effective=running,choices=item["probeChoices"][key],canRecreate=item["deployProbe"],
                              status="Matches" if value==running else "File differs")
                    for key,value in item.get("fileMemory",{}).items():
                        running = item["runningMemory"][key]
                        field("config","limits/"+target[8:],key,target.split("/")[-1],"Compose limits",
                              item["owner"]["files"][item.get("memoryLayer",0)],"Saved limits apply on recreation. Lower limits can stop the service.",
                              item,containerUid=item["uid"],stored=value,effective=running,choices=item["memoryChoices"],
                              status="Matches" if value==running else "File differs")
            for target,item in sorted(services.items()):
                staged = item.get("desired",{})
                observed = item.get("observed",{})
                tracked = item.get("tracked",{})
                for key in sorted(observed.keys() | staged.keys() | tracked.keys()):
                    if key not in PREFERENCES:
                        continue
                    state = "Unavailable" if key not in observed else "Staged" if key in staged else "No draft"
                    impact = ("Edit the saved Compose file or stage a draft. Docker keeps its current value until recreation."
                              if key in item.get("fileValues",{}) else
                              "Local draft only. Deployment requires recreation by the stack owner.")
                    if key in PHOTO_WORKERS:
                        impact += " Indexing concurrency can affect CPU and memory. Check PhotoPrism config."
                    elif key=="PHOTOPRISM_AUTO_INDEX":
                        impact += " Delay after WebDAV uploads. Disabling this leaves scheduled indexing unchanged."
                    elif key=="PHOTOPRISM_THUMB_UNCACHED":
                        impact += " Generating missing thumbnails on demand can increase CPU and memory use."
                    elif key=="PHOTOPRISM_RAW_PRESETS":
                        impact += " Applying custom presets can slow RAW conversion."
                    elif key=="PHOTOPRISM_LOG_LEVEL":
                        impact += " Filters application logs. Check PhotoPrism config."
                    elif key=="PHOTOPRISM_INDEX_SCHEDULE":
                        impact += " Longer intervals delay indexing new photos."
                    elif key.startswith("PHOTOPRISM_THUMB_SIZE"):
                        impact += " PhotoPrism options.yml can override the pixel limit. Check the app configuration."
                    elif key in WUD_LIMITS:
                        impact += " Simultaneous registry requests. Higher limits can trigger rate limiting."
                    row = field("compose",target,key,target[8:],"Compose",item.get("files",[]),
                                impact,
                                item if key in observed else None,choices=PREFERENCES[key],status=state,
                                containerUid=item.get("uid"))
                    if key in observed:
                        row["effective"] = observed[key]
                    if key in item.get("fileValues",{}):
                        row.update(fileValue=item["fileValues"][key],fileDiffers=key in item["fileDifferences"])
                        row["canRecreate"] = (key in ("TZ","S6_VERBOSITY") and target.startswith("compose/unowned-services/")
                                              and target.split("/")[-1] in deployment.MEDIA_MODELS)
                        if target==deployment.PROXY and item.get("portOverride")=="Omitted":
                            row["impact"] = "Shared base file only. The deployment map omits Docker's port override. Recreation is disabled."
                        if row["canRecreate"]:
                            row["impact"] = "Save for later or preview deployment to replace this service now. Requests may fail during restart."
                        if row["fileDiffers"]:
                            row["status"] = "File differs"
                    if key in staged:
                        row["desired"] = staged[key]
                    if key in tracked:
                        row["tracked"] = tracked[key]
                    if tracked:
                        row.update(trackingStatus=item["trackingStatus"],replaced=item["replaced"])
        if not variables_only:
            for container in containers or []:
                if len(container) <= 20 or type(container[20]) is not int:
                    continue
                uid = "container:"+container[0]
                running, limit = container[4]=="running", container[20]
                policy = control.ram_policy(db,uid)
                editor = dict(policy,uid=uid,limit=limit,running=running) if running or policy["after"] else None
                row = field("ram","ram/"+uid,"ramAlert",container[1].lstrip("/"),"Monitoring","inventory.sqlite",
                            "Local alert only. Changing the container RAM cap pauses this rule.",editor,
                            containerUid=uid,limit=limit,stored=policy["after"],default=None,
                            **ram_status(snapshot,uid,policy,limit,running))
                if policy["version"]:
                    row["desired"] = policy["after"]
            for app in media.registry(db,containers or [],docker)["apps"]:
                if app.get("unavailable"):
                    if containers is not None or app["app"]=="jellyfin":
                        missing.append(app["app"])
                    continue
                if "connection" in app:
                    connection = app["connection"]
                    if connection["state"]!="Configured" or app.get("unverified"):
                        link = {k:app[k] for k in ("app","localAvailable","unverified") if k in app}
                        link["connection"] = {k:connection[k] for k in ("state","version","deadline","containerKey","noExpiry") if k in connection}
                        if app["app"]!="jellyfin":
                            link["binding"] = {"port":app["binding"]["port"]}
                        media_connections[app["app"]] = link
                if app.get("trackingOnly"):
                    for key,value in app["stored"].items():
                        section = "resume" if key in media.RESUME_FIELDS else "library"
                        if section in app:
                            editor = app[section]
                            target = "media/jellyfin/"+section
                            media_sources[target] = editor
                            bounds = media.JELLYFIN_SECTIONS[section][key]
                            field("media",target,key,"jellyfin",section.title(),"/System/Configuration",
                                  "Changes playback progress rules for all users. Requires no active playback." if section=="resume" else
                                  "Sets the library scan delay and log retention. Shorter retention can permanently remove older entries.",
                                  editor,stored=value,effective=editor["values"][key],min=bounds[0],max=bounds[-1])
                            continue
                        row = field("media","media/jellyfin",key,"jellyfin","Application",str(media.JELLYFIN_CONFIG),
                                    "Tracks the stored value. Review playback and live values in Jellyfin preferences.",app,stored=value,trackingOnly=True)
                        if key in app.get("runtime",{}):
                            row["effective"] = app["runtime"][key]
                        row["observedAt"] = app["observed"]
                    continue
                for item in [app] + [app[k] for k in (*media.INDEXER_FIELDS,*media.CONFIG_SECTIONS,"queueSettings") if k in app]:
                    name = item["app"]
                    section = item.get("section")
                    target = "media/"+name+("/"+section if section else "")
                    media_sources[target] = item
                    version = item["binding"]["api"]
                    source = f"/api/v{version}/config/" + media.CONFIG_SECTIONS.get(section,"indexer" if section else "ui")
                    rules = media.setting_rules(item)
                    for key in item.get("customFormats",[]):
                        field("media",target,key,name,"Application",source,
                              "Unrecognized format. Preserved when editing other preferences.",None,
                              containerUid=item["binding"].get("uid"),status="Custom format",stored="Masked")
                    if name == "seerr":
                        source, rules = "/api/v1/settings/public", seerr.FIELDS
                    if name == "qbittorrent":
                        source = str(qbittorrent.FILE)
                    stored = item.get("stored",item.get("values",{}))
                    for key in sorted(stored.keys() | item.get("values",{}).keys()):
                        if key not in rules:
                            continue
                        edit = item["supported"]
                        scope = {"queue":"Queue","rss":"RSS","limits":"Release limits","retries":"Failed downloads","imports":"Imports"}.get(section,"Application")
                        impact = {"minimumAge":"Delay new Usenet releases. Zero disables the delay.",
                                  "copyUsingHardlinks":"Prefer hard links for eligible imports. Copies use more space. Linked files share content.",
                                  "minimumFreeSpaceWhenImporting":"Free space to keep in MB. A higher reserve can block imports.",
                                  "autoRedownloadFailed":"Search for replacements after failed downloads.",
                                  "autoRedownloadFailedFromInteractiveSearch":"Retry failed downloads selected through interactive search.",
                                  "retention":"Skip Usenet releases older than this many days. Zero removes the age limit.",
                                  "maximumSize":"Skip larger releases. Zero removes the size limit.",
                                  "availabilityDelay":"Days from movie availability. Negative starts earlier, positive starts later.",
                                  "preferIndexerFlags":"Give priority to releases with special indexer flags.",
                                  "allowHardcodedSubs":"Allow releases with embedded, non-removable subtitles. Subtitle tags stay unchanged."}.get(key)
                        row = field("media",target,key,name,scope,source,
                                    impact or ("Indexer schedule" if section=="rss" else "All transfers" if name=="qbittorrent" else "All users"),
                                    item if edit else None,containerUid=item["binding"].get("uid"),
                                    **({"stored":stored[key]} if key in stored else {}))
                        row["observedAt"] = item["observed"]
                        if section=="queue":
                            row["impact"] = "Changing the queue can start or pause transfers immediately."
                        if (section or name=="qbittorrent") and type(rules[key][0]) is int:
                            row.update(min=rules[key][0],max=rules[key][-1])
                        else:
                            row["choices"] = rules[key]
                        if section=="rss":
                            row["effective"] = item["effective"]
                        elif name=="qbittorrent" and key in item.get("values",{}):
                            row["effective"] = item["values"][key]
                            row["runtimeSource"] = "/api/v2/app/preferences" if section=="queue" else "/api/v2/transfer/getSpeedLimits"
                        if item.get("unverified"):
                            row["status"] = "Unverified"
                        elif item.get("blockedBy"):
                            other = "rss" if section=="limits" else "limits"
                            row.update(status="Blocked",blockingTarget=f"media/{name}/{other}",
                                       impact="Review indexer receipt "+str(item["blockedBy"])+" in History.")
                        elif "effective" in row and "stored" in row and row["effective"] != row["stored"]:
                            row["status"] = "Mismatch"
        try:
            state = control.startup_registry(db,tasks.result())
        except (OSError,ValueError):
            state = dict(rows=[],broker=False)
            missing.append("Startup")
        for item in ([] if variables_only else state["rows"]):
            available = not item.get("unavailable")
            delay = item["setting"] == "delayed"
            wud = item["setting"]=="laterSchedule"
            row = field("startup",item["target"],item["setting"],"Jellyfin" if delay else item["title"],
                        "Daily updates" if wud else "Boot" if delay else "Sign-in",item.get("name","JellyfinServer" if delay else "Task Scheduler"),
                        "Amman time. True runs at 10:32:30 and 22:32:30. False runs at 07:12 and 19:12. Future updates may restart Open WebUI." if wud else
                        "Delay automatic startup at next boot" if delay else "Next sign-in",item if available else None,choices=[True,False],
                        **({"stored":item["enabled"]} if available else {"status":"Unavailable"}))
            if available:
                row.update(brokerReady=item["brokerReady"],busy=not item["idle"])
                if delay:
                    row["serviceState"] = item["state"]

    history = {}
    for row in rows:
        adapter, target = row["adapter"],row["target"]
        editor = editors.get(target,{})
        if adapter=="media" and row["owner"] in media_connections:
            app = row["owner"]
            if (app=="seerr" and row["key"] in seerr.FIELDS or app=="qbittorrent" and row["key"] in (*qbittorrent.FIELDS,*qbittorrent.QUEUE)
                    or app=="jellyfin" and row["key"] in media.JELLYFIN_FIELDS):
                link = media_connections[app]
                state_name = link["connection"]["state"]
                row.update(connectionAction="Connect" if state_name=="Disconnected" else "Reconnect",
                           connectionState="Unverified" if link.get("unverified") else state_name)
                if not row.get("trackingOnly"):
                    row.setdefault("status",state_name)
        if "desired" in editor and adapter != "compose" and "access" not in row:
            desired = editor["desired"]
            if not isinstance(desired,dict) or row["key"] in desired:
                row["desired"] = desired[row["key"]] if isinstance(desired,dict) else desired
        if editor.get("outcome") in ("Pending","Recovery required"):
            row["status"] = editor["outcome"]
        elif editor.get("sourceChanged") and row.get("status") != "Unavailable":
            row["status"] = "Source changed"
        if "status" not in row:
            if "desired" in row:
                row["status"] = "Matches" if row["desired"] == row.get("stored",row.get("effective")) else "Drift"
            else:
                row["status"] = row.get("access","External")
        row["review"] = row.get("trackingStatus") in ("Drift","Replaced","Unavailable") or row["status"] in ("Drift","Pending","Recovery required","Source changed","Duplicates","Missing folder",
                                         "Mismatch","Unavailable","Unverified","Overrides image","Awaiting scan","Blocked",
                                         "Cap changed","No sample","Stopped","Alert","Not resident","Monitor changed","Stale",
                                         "Unexpected","Memory hold","File differs")
        if adapter == "settings":
            if config.get("approved") and row["key"] in config["storedKeys"]:
                row.update(lastApplied=row["stored"],appliedAt=config["approved"])
        elif adapter == "ram":
            if "sampledAt" in row:
                row.update(lastApplied=row["effective"],appliedAt=row["sampledAt"])
        elif adapter not in ("compose","latency","awac","ollama","dns","config"):
            if target not in history:
                last = db.execute("""SELECT plan,finished FROM control_changes WHERE target=? AND outcome='Verified'
                                     ORDER BY id DESC LIMIT 1""",(target,)).fetchone()
                history[target] = None
                if last:
                    verified = json.loads(last[0])
                    if adapter=="media":
                        same = target in media_sources and not media.owner_changed(verified,media_sources[target])
                    elif adapter=="startup":
                        same = verified.get("binding") == editor.get("binding")
                    elif adapter=="restart":
                        same = verified["identity"]["uid"]==row["containerUid"]
                    else:
                        same = True
                    if same:
                        history[target] = verified["after"],last[1]
            last = history[target]
            if last:
                applied = last[0]["count"] if adapter=="path" else last[0]
                if adapter not in ("media","assistant","wsl","taskage") or row["key"] in applied:
                    row.update(lastApplied=applied[row["key"]] if adapter in ("media","assistant","wsl","taskage") else applied,appliedAt=last[1])
        if adapter=="windows" and row["scope"]=="Machine":
            row["brokerReady"] = state["broker"]
        row["access"] = ("Read only" if "access" in row or row["status"] in ("Unavailable","Pending") else
                         "Draft" if adapter=="compose" else "Adopt only" if row["status"]=="Recovery required" else
                         "Track + export" if adapter=="ollama" and row["key"] in editors.get(row["target"],{}).get("overrideChoices",{}) else
                         "Tracking only" if adapter=="ollama" or row.get("trackingOnly") or row.get("busy") or row["status"]=="Source changed" else
                         "Preview" if row.get("brokerReady") is False
                         else "Edit")
    index = dict(rows=rows,editors=editors,missing=missing,broker=state["broker"],mediaConnections=media_connections)
    if variables_only:
        index.update(session=report.get("session"),sessionAt=report.get("observed"),collectorComparison=report.get("collectorComparison",{}))
        result = environment(snapshot,index,managed_environment(db,containers) if containers else None)
        sources = {s["uid"] for s in result["files"]}
        result["mappedFiles"] = {}
        result["deployment"] = [item for item in compose.source_layers(containers or [],result["mappedFiles"]) if item["uid"] in sources]
        return result
    return index
