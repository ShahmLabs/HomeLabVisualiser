"""Summary: Versioned, non-secret Compose overrides. Never change a managed workload.
Description: Review layer ownership and apply approved Compose overrides.
Name: compose.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Application
Trigger: Collector import
Parameters: No CLI. Use the typed arguments of the requested operation.
Dependencies: Python and decimal, pathlib, discovery, environment, network, settings, hashlib, json, os, re, secrets, shlex, subprocess, threading, time, control, maintenance
Permissions: Collector user with access to compose definitions and service ownership
Inputs: Compose definitions and service ownership
Outputs: Project reviews and override results
Logging: Collector diagnostics and caller error handling
ExitCodes: Library functions return values or raise exceptions
SideEffects: Can write reviewed override files
Recovery: Restore the prior override and recheck effective configuration
Example: Import compose from the visualiser runtime
"""
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import subprocess
import threading
import time

import control
import maintenance
from discovery import DOCKER, image_defaults
from environment import (ROOTS, OVERRIDES, PHOTO_OPTIONS, PHOTO_WORKERS, PREFERENCES, OLLAMA_READINGS,
                         compose_document, container_preferences, file_identity, preferences, yaml_document)
from network import read_config
from settings import sign

MAP = Path("D:/Docker/Maintenance/Canonical-Docker-Deploy/deployment-map.json")
# Reviewed webview-scroll and scene-memory scripts, in startup order.
POCKET_CURRENT_IMAGE = "sha256:8fbceeae3ebf342f918af8917e93ae79071a42095cfb4b226f48f3c63ca6f072"
POCKETRISU_IMAGES = {
    "sha256:7709b3f2300ddd17ef79e079aae99117a4efefd08230a3a18879b8e083ed03ee": (
        "fddcf8630f3dc1d7ae01b04e96192cb1a88d0ebd40b4e529c53639f95af5a25f",
        "0065bafa541406fa4ed8c6cd9c1428c8a76cb846007bacaa64ce6ace8cf52cec"),
    POCKET_CURRENT_IMAGE: (
        "0e8a9c18169c8d29cb2f05197fd4123af1b389b42f3ec09fb1e9b543cd69b7a2",
        "c2adeb88f4f8dd8b52d2b81ec6fad35a4ebe4cb8cae308c83def3866ad688343"),
}
POCKET_UPDATED_SCRIPTS = (
    POCKETRISU_IMAGES[POCKET_CURRENT_IMAGE][0],
    "cc70230c40e38acc27ba326bb1aa8c16bc88b82d8f256db77bea182642e7edba",
)
YAML_STACKS = {"local-proxy":"nginx-proxy-manager","local-webui":"open-webui","whispersubs-worker":"whispersubs-worker"}
REVIEW_PROJECTS = {
    "dashboarr": ROOTS[0]/"dashboarr"/"compose.yaml",
    "local-monitoring": ROOTS[0]/"uptime-kuma"/"compose.yaml",
    "local-databases": ROOTS[0]/"databases"/"compose.yaml",
    "local-ai": ROOTS[0]/"ollama"/"compose.yaml",
    "ollama-dynamic-router": ROOTS[0]/"ollama-dynamic-router"/"compose.yaml",
    "wud": ROOTS[0]/"wud"/"compose.yaml",
    "wud-events": ROOTS[0]/"wud"/"event-watcher"/"compose.json",
    "pocketrisu": ROOTS[0]/"pocketrisu"/"compose.yaml",
    "private-dns": ROOTS[1]/"compose.yaml",
    "rustdesk": ROOTS[2]/"compose.yaml",
}


def deployment_map():
    try:
        rows = json.loads(read_config(MAP)[0])
        if not isinstance(rows,list) or len(rows) > 128:
            raise ValueError
        projects = {}
        for item in rows:
            project = item["Project"]
            if project in projects or not isinstance(project,str):
                raise ValueError
            projects[project] = item
        return projects
    except maintenance.READ_ERRORS:
        return {}


def mapped_paths(entry,service):
    services,files = entry["Services"],entry["Files"]
    directory = Path(entry["Directory"])
    if (not isinstance(services,list) or len(services) > 128 or services.count(service) != 1
            or not isinstance(files,list) or not 1 <= len(files) <= 12):
        raise ValueError
    mapped = [Path(name) for name in files]
    if directory != mapped[0].parent or len(set(mapped)) != len(mapped):
        raise ValueError
    for i,path in enumerate(mapped):
        roots = ROOTS if i == 0 else ROOTS + OVERRIDES
        if (not any(path.is_relative_to(root) for root in roots) or ".." in path.parts or
                ":" in str(path)[2:] or path.suffix.lower() not in (".json",".yaml",".yml")):
            raise ValueError
    return mapped


def ollama_image(image,reference):
    if re.fullmatch(r"ollama/ollama(?::[\w.-]+)?(?:@sha256:[0-9a-f]{64})?",reference or ""):
        return True
    # A container recreated by immutable ID no longer names its repository.
    if reference!=image or not re.fullmatch(r"sha256:[0-9a-f]{64}",image or ""):
        return False
    try:
        result = subprocess.run([DOCKER,"--context","desktop-linux","image","inspect","--format",
                                 "{{json .RepoDigests}}",image],timeout=5,capture_output=True,
                                encoding="utf8",creationflags=subprocess.CREATE_NO_WINDOW)
        digests = json.loads(result.stdout) if result.returncode==0 else None
    except (ValueError,OSError,subprocess.SubprocessError):
        return False
    return isinstance(digests,list) and "ollama/ollama@"+image in digests


def ollama_settings(db,rows):
    """Compare Docker creation values with literal map entries without using Docker labels as read paths."""
    projects = deployment_map()
    result = {}
    for row in rows:
        if len(row)<=18 or row[4]!="running" or (row[1],row[6],row[7]) not in (
                ("/ollama","local-ai","ollama"),("/ollama-cpu","ollama-dynamic-router","ollama-cpu")):
            continue
        if not ollama_image(row[2],row[3]):
            continue
        project,service = row[6:8]
        observed = preferences(row[12],row[18],OLLAMA_READINGS)
        mapped,files = {},{}
        try:
            paths = mapped_paths(projects[project],service)
            for path in paths:
                doc = compose_document(read_config(path)[0])
                spec = doc["services"].get(service,{})
                if not isinstance(spec,dict) or "include" in doc or "extends" in spec or "env_file" in spec:
                    raise ValueError
                for key,value in spec.get("environment",{}).items():
                    if key in OLLAMA_READINGS:
                        literal = str(value) if type(value) is int else value
                        mapped[key] = literal if literal in OLLAMA_READINGS[key] else "Masked"
                        files[key] = file_identity(path)
            chain = "Same paths" if row[15] and paths==[Path(p) for p in row[15].split(",")] else "Different paths"
        except maintenance.READ_ERRORS:
            mapped,files,chain = {},{},"Unverified"
        keys = OLLAMA_READINGS.keys() & set(row[12])
        values = {key:observed.get(key,"Masked") for key in sorted(keys)}
        source = json.dumps([row[0],row[2],values,mapped,files,chain],sort_keys=True)
        result["ollama/"+service] = dict(uid="container:"+row[0],observed=values,mapped=mapped,files=files,
            fileChain=chain,canTrack=bool(keys) and keys==observed.keys(),
            source=hashlib.sha256(source.encode()).hexdigest())
        if chain!="Unverified" and keys and keys==observed.keys():
            result["ollama/"+service]["overrideChoices"] = {k:OLLAMA_READINGS[k] for k in values if mapped.get(k)!="Masked"}
    for target in ("ollama/ollama","ollama/ollama-cpu"):
        last = control.latest(db,target)
        if not last:
            continue
        plan = json.loads(last[1])
        if not plan["after"] and target not in result:
            continue
        item = result.setdefault(target,dict(observed={},mapped={},files={},fileChain="Unverified",canTrack=False))
        item["trackingVersion"] = last[0]
        if plan["after"]:
            replaced = bool(item.get("uid") and item["uid"]!=plan["uid"])
            status = ("Unavailable" if not item["canTrack"] else "Drift" if item["observed"]!=plan["after"]
                      else "Replaced" if replaced else "Matches")
            item.update(tracked=plan["after"],trackingStatus=status,replaced=replaced)
    return result


KUMA_TARGET = "compose/local-monitoring/uptime-kuma"
OLLAMA_TARGET = "compose/local-ai/ollama"
CPU_TARGET = "compose/ollama-dynamic-router/ollama-cpu"
CPU_BASE = "4d69d20acca714eaf5f91e67a55b948e5b2309b51a964e4bdaf305aaeee8046a"
CPU_HEALTH = "db26e04036a051e5344925937166619e8234edf51051ba4ad92e07f8241fa156"


def external_override(row, paths):
    return (len(paths)>1 and paths[0]==REVIEW_PROJECTS.get(row[6])
            and not any(paths[-1].is_relative_to(root) for root in ROOTS + OVERRIDES)
            and (row[6],row[7],row[1],paths[-1].name) in (
                ("local-ai","awac-gateway","/awac-gateway","compose.native-relay-image.yaml"),
                ("ollama-dynamic-router","ollama-cpu","/ollama-cpu","health.ollama-cpu.yaml")))


def source_layers(rows, mapped_files=None):
    """Compare ordered references only. Never open an extra file or infer deployment from a map."""
    projects = deployment_map()
    observed = time.time()
    result = []
    for row in rows[:128]:
        if len(row)<=15 or not row[6] or not row[7] or not row[15]:
            continue
        owner = dict(uid="container:"+row[0],owner=row[1].lstrip("/"),observedAt=observed,layers=[])
        entry = projects.get(row[6])
        if entry and row[4]=="running" and row[15].count(",")<12 and external_override(row,[Path(p) for p in row[15].split(",")]):
            owner["reviewTarget"] = service_target(row)
        if not entry:
            owner["status"] = "No verified map"
        elif row[15].count(",")>=12:
            owner["status"] = "File count limit"
        elif isinstance(entry.get("Services"),list) and row[7] not in entry["Services"]:
            owner["status"] = "Service not listed"
        else:
            try:
                mapped = mapped_paths(entry,row[7])
            except maintenance.READ_ERRORS:
                owner["status"] = "Map unverified"
            else:
                paths = [Path(name) for name in row[15].split(",")]
                owner["status"] = "Same paths" if paths==mapped else "Different paths"
                for i in range(max(len(paths),len(mapped))):
                    layer = dict(role=f"Override {i}" if i else "Base")
                    if i<len(paths):
                        layer["docker"] = file_identity(paths[i])
                    if i<len(mapped):
                        layer["mapped"] = file_identity(mapped[i])
                        if mapped_files is not None and "name" in layer["mapped"]:
                            mapped_files[layer["mapped"]["fileId"]] = str(mapped[i])
                    layer["status"] = ("Map only" if i>=len(paths) else "Docker only" if i>=len(mapped) else
                                       "Same path" if paths[i]==mapped[i] else "Different")
                    owner["layers"].append(layer)
        result.append(owner)
    return sorted(result,key=lambda item:(item["status"]=="Same paths",item["owner"]))


def owner_files(entry,service,paths):
    if not entry:
        return dict(state="No verified deployment map")
    try:
        mapped = mapped_paths(entry,service)
        hashes = [read_config(path)[1] for path in mapped]
        state = ("Same files" if paths == mapped else "Map has additional layers"
                 if mapped[:len(paths)] == paths else "Different file chain")
        return dict(state=state,files=[str(p) for p in mapped],
                    digest=hashlib.sha256(json.dumps([entry,hashes],sort_keys=True).encode()).hexdigest())
    except maintenance.READ_ERRORS:
        return dict(state="Map inputs unverified")


def service_target(row):
    project,service = row[6:8]
    if (re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,99}",project or "") and
            re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}",service or "")):
        return f"compose/{project}/{service}"


def flare_migration(row,paths,hashes,owner):
    folder = ROOTS[0]/"standalone-migration"
    return (row[6:8]==["standalone-migration","flaresolverr"] and row[1]=="/flaresolverr"
            and owner["state"]=="Different file chain"
            and paths==[folder/"stage-20261123-155616"/"compose.generated.json"]
            and hashes==["00cf7513a89ca38b0e6fa0fff3c4e224bc9b54a56d26ffab50245353a47f52fd"]
            and Path(owner["files"][0])==folder/"compose.canonical.json"
            and row[19]=="b54931f13c822267a50ce298b08ba136c6f276c0755b03efaf770461608ab586")


def bindings(rows, *, review=False):
    policy = maintenance.policy()
    projects = deployment_map()
    targets = {}
    for row in rows:
        target = service_target(row)
        if not target:
            continue
        if target in targets:
            targets[target] = None
            continue
        targets[target] = row
    result = {}
    for target, row in targets.items():
        if not row or not row[15] or row[4] != "running":
            continue
        values = container_preferences(row)
        if not values and not review:
            continue
        paths = [Path(p) for p in row[15].split(",")]
        if len(paths) > 12:
            continue
        hashes = []
        external = False
        for index, path in enumerate(paths):
            roots = ROOTS + OVERRIDES if index else ROOTS
            if ".." in path.parts or ":" in str(path)[2:] or path.suffix.lower() not in (".yaml",".yml",".json"):
                break
            if not any(path.is_relative_to(root) for root in roots):
                # A Docker label can identify a gap, never grant access to a file outside the reviewed roots.
                if review and index==len(paths)-1 and external_override(row,paths):
                    external = True
                    continue
                break
            try:
                hashes.append(read_config(path)[1])
            except (OSError, ValueError):
                break
        else:
            entry = projects.get(row[6])
            project_only = external and row[7]=="awac-gateway" and entry and entry.get("Services")==["ollama"]
            # For the gateway, use only the validated project files of the listed Ollama service.
            owner = owner_files(entry,"ollama" if project_only else row[7],paths)
            if flare_migration(row,paths,hashes,owner):
                owner["state"] = "Reviewed migration"
            if (review and not entry and target in ("compose/pocketrisu/pocketrisu","compose/dashboarr/dashboarr-backend")
                    and paths==[REVIEW_PROJECTS[row[6]]]):
                owner = dict(state="Runtime file only")
                values = {}
            if external:
                if not owner.get("files") or Path(owner["files"][0])!=paths[0]:
                    continue
                owner["state"] = "Project only" if project_only else "External override"
                values = {}
            source = json.dumps([row[0],row[2],row[15],hashes,values,policy["digest"],policy["baseline"],owner],sort_keys=True)
            result[target] = dict(uid="container:"+row[0], observed=values,
                                  owner=owner,
                                  policy=maintenance.binding(policy,row),baseline=policy["baseline"],
                                  source=hashlib.sha256(source.encode()).hexdigest(),
                                  files=[str(p) for p in paths])
    return result


def document(target, values):
    return {"services": {target.split("/")[2]: {"environment": values}}}


def validate_override(target, values):
    if not values:
        return
    body = document(target,values)
    args = [DOCKER, "--context", "desktop-linux", "compose", "--project-name", target.split("/")[1],
            "-f", "-", "config", "--format", "json", "--no-consistency", "--no-interpolate",
            "--no-env-resolution", "--no-path-resolution", "--no-normalize"]
    try:
        output = subprocess.run(args, input=json.dumps(body), encoding="utf8", timeout=10,
                                cwd=Path(__file__).parent, env={**os.environ, "COMPOSE_DISABLE_ENV_FILE":"1"},
                                capture_output=True, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        if json.loads(output.stdout) != body:
            raise ValueError
    except (OSError, subprocess.SubprocessError, ValueError):
        raise ValueError("Docker Compose did not verify the standalone override") from None


def registry(db, rows, *, review=False):
    current = bindings(rows,review=review)
    last = db.execute("""SELECT target,id,plan FROM control_changes WHERE id IN (
        SELECT max(id) FROM control_changes WHERE target LIKE 'compose/%' GROUP BY target)""")
    for target, version, body in last:
        plan = json.loads(body)
        item = current.setdefault(target, {})
        item.update(version=version, desired=plan["after"], previous=plan["before"],
                    sourceChanged=item.get("source") != plan["source"])
        if item.get("uid") and plan["after"]:
            item["differences"] = [k for k,v in plan["after"].items() if item["observed"].get(k) != v]
            if not item["sourceChanged"]:
                item["override"] = document(target,plan["after"])
    tracked = db.execute("""SELECT target,id,plan FROM control_changes WHERE id IN (
        SELECT max(id) FROM control_changes WHERE target LIKE 'environment/%' GROUP BY target)""")
    for target, version, body in tracked:
        plan = json.loads(body)
        service = "compose/"+target.split("/",1)[1]
        if not plan["after"] and service not in current:
            continue
        item = current.setdefault(service,{})
        item["trackingVersion"] = version
        if plan["after"]:
            replaced = bool(item.get("uid") and plan["uid"]!=item["uid"])
            status = ("Unavailable" if not item.get("uid") else "Drift" if item["observed"]!=plan["after"]
                      else "Replaced" if replaced else "Matches")
            item.update(tracked=plan["after"],trackingStatus=status,replaced=replaced)
    return current


def runner_override(db,draft,docker):
    target,values = draft.get("target"),draft.get("values")
    if (set(draft)!={"target","source","values"} or target not in ("ollama/ollama","ollama/ollama-cpu")
            or not isinstance(values,dict) or not values):
        raise ValueError("Select at least one Ollama preference for export.")
    rows = docker()
    item = ollama_settings(db,rows).get(target,{})
    if not item.get("overrideChoices") or draft["source"]!=item["source"] or any(
            v not in item["overrideChoices"].get(k,()) for k,v in values.items()):
        raise ValueError("Refresh Ollama and choose supported values for the current runner.")
    service = CPU_TARGET if target=="ollama/ollama-cpu" else OLLAMA_TARGET
    owner = bindings(rows,review=True).get(service,{})
    row = next((r for r in rows if "container:"+r[0]==item["uid"]),None)
    if not row or owner.get("uid")!=item["uid"]:
        raise ValueError("The Compose service identity is unavailable.")
    model = safe_comparison(row,owner,values)
    if set(model.get("changed",[]))!=set(values):
        raise ValueError("Only changes verified against the mapped project can be exported.")
    validate_override(service,values)
    confirmed = docker()
    if row not in confirmed or bindings(confirmed,review=True).get(service)!=owner:
        raise ValueError("Docker or the mapped project changed. Refresh before exporting.")
    return dict(override=json.dumps(document(service,values),indent=2,sort_keys=True)+"\n")


def checked_service(draft, services):
    target, after = draft.get("target"), draft.get("values")
    if not isinstance(target,str) or not isinstance(after,dict):
        raise ValueError("Choose a single Compose service and its desired settings")
    current = services.get(target)
    if (not current or not current.get("uid") or current["source"] != draft.get("source")
            or current.get("version",0) != draft.get("version")):
        raise ValueError("Compose identity or configuration changed. Reopen Environment.")
    if any(k not in current["observed"] or v not in PREFERENCES[k] for k,v in after.items()):
        raise ValueError("Only recognized settings for this service may be staged")
    return target,after,current


def project_config(project,paths,overlay=None,hashes=False,webui_input=False,replacement=None,replacement_index=0):
    args = [DOCKER,"--context","desktop-linux","compose","-p",project,"--project-directory",str(paths[0].parent)]
    if webui_input:
        if (project!="local-webui" or paths[0]!=ROOTS[0]/"open-webui"/"compose.yaml"
                or not hashes or overlay is not None or "WEBUI_SECRET_KEY" in os.environ):
            raise ValueError
        dotenv = paths[0].parent/".env"
        text,stamp = read_config(dotenv)
        if not re.fullmatch(r"WEBUI_SECRET_KEY=[A-Za-z0-9+/=_-]{1,4096}(?:\r?\n)?",text):
            raise ValueError
        args.extend(("--env-file",str(dotenv)))
    for index,path in enumerate(paths):
        args.extend(("-f","-" if index==replacement_index and replacement is not None else str(path)))
    if overlay:
        args.extend(("-f","-"))
    args.extend(("config","--no-env-resolution"))
    if (project in YAML_STACKS or project in REVIEW_PROJECTS) and not webui_input:
        args.append("--no-interpolate")
    args.extend(("--hash","open-webui" if webui_input else "*") if hashes else ("--format","json"))
    env = {k:v for k,v in os.environ.items() if not k.startswith("COMPOSE_")}
    env["COMPOSE_DISABLE_ENV_FILE"] = "1"
    body = replacement if replacement is not None else overlay if isinstance(overlay,str) else json.dumps(overlay) if overlay else ""
    result = subprocess.run(args,input=body,encoding="utf8",timeout=4 if hashes else 8,
                            env=env,cwd=Path(__file__).parent,capture_output=True,check=True,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    if len(result.stdout) > 2**20 or result.stderr.strip():
        raise ValueError
    if webui_input and (not re.fullmatch(r"open-webui [a-f0-9]{64}\n?",result.stdout) or read_config(dotenv)[1]!=stamp):
        raise ValueError
    if hashes:
        return dict(line.split() for line in result.stdout.splitlines() if line)
    model = json.loads(result.stdout)
    # With interpolation disabled Compose can change a mapping to a list on merge.
    for spec in model["services"].values():
        env = spec.get("environment")
        if isinstance(env,list):
            normalized = {}
            for entry in env:
                key,sep,value = entry.partition("=")
                if not sep or not key or key in normalized:
                    raise ValueError
                normalized[key] = value
            spec["environment"] = normalized
    return model


def kuma_history(paths,stamp):
    first = REVIEW_PROJECTS["local-monitoring"]
    if list(paths)!=[first,first.with_name("compose.security.yaml")] or not re.fullmatch("[a-f0-9]{64}",stamp or ""):
        return None
    network_copy = first.with_name("compose.yaml.bak-20261123-183705")
    memory_copy = (OVERRIDES[0].parent/"Docker-Network-Watchdog"/"Memory-Optimization-Backups"
                   /"20261126-042250-536"/"local-uptime-kuma.compose.original")
    try:
        service = "uptime-kuma"
        earlier = compose_document(read_config(network_copy)[0])["services"][service]
        limits = compose_document(read_config(memory_copy)[0])["services"][service]
        if earlier.get("networks")!=["monitoring","whispersubs-worker"] or set(limits)!={"ports","environment"}:
            return None
        # Reconstruct only the recorded fields. Neither archive is a Compose input.
        overlay = ("services:\n  uptime-kuma:\n    mem_limit: !reset null\n    memswap_limit: !reset null\n"
                   "    networks: !override [monitoring, whispersubs-worker]\n")
        if project_config("local-monitoring",paths,overlay,hashes=True).get(service)==stamp:
            return dict(fields=["mem_limit","memswap_limit","networks"],snapshot=network_copy.name)
    except (*maintenance.READ_ERRORS,subprocess.SubprocessError):
        pass
    return None


def historical_match(project,paths,service,spec,stamp,*,original=None):
    """Ask Compose to hash a small set of earlier fields. Never load an archive as a project."""
    if not stamp or not re.fullmatch("[0-9a-f]{64}",stamp):
        return None
    folder = paths[0].parent
    copies = [p/"compose.generated.json" for p in sorted(folder.glob("stage-*"))
              if re.fullmatch(r"stage-\d{8}-\d{6}",p.name)]
    cpu = (project,service)==("ollama-dynamic-router","ollama-cpu")
    proxy = (project,service)==("local-proxy","nginx-proxy-manager")
    if proxy:
        copies = [folder/"compose.yaml.bak-health-20261123-152312"]
    if cpu:
        copies = [p/"compose.yaml" for p in sorted((folder/"rename-backups").glob("ollama-cpu-*"))
                  if re.fullmatch(r"ollama-cpu-\d{8}-\d{6}",p.name)]
    if project == "homelab-media":
        copies.extend(p for p in sorted(MAP.parent.glob("compose.canonical.before-sonarr-memory-*.json"))
                      if re.fullmatch(r"compose\.canonical\.before-sonarr-memory-\d{8}-\d{6}-\d{3}\.json",p.name))
    tried = set()
    until = time.monotonic()+6
    for path in copies[:4]:
        try:
            body,digest = read_config(path)
            prior = (compose_document(body) if cpu or proxy else json.loads(body))["services"][service]
            lines = ["services:","  "+service+":"]
            fields = []
            for key in (() if cpu else ("mem_limit","memswap_limit")):
                value = prior.get(key)
                if value is not None and not re.fullmatch(r"\d{1,12}[kKmMgG]?",str(value)):
                    raise ValueError
                lines.append(f"    {key}: " + ("!reset null" if value is None else json.dumps(value)))
                if value is not None or key in spec:
                    fields.append(key)
            for identity in (False,True):
                if identity:
                    name = prior["container_name"]
                    if name == spec.get("container_name") or not re.fullmatch(r"[\w.-]{1,128}",name,re.ASCII):
                        break
                    lines.append("    container_name: "+json.dumps(name))
                    fields.append("container_name")
                    networks = prior.get("networks")
                    mapping = dict.fromkeys(networks) if isinstance(networks,list) else networks
                    if (not isinstance(mapping,dict) or mapping.keys() != spec["networks"].keys() or
                            any(not re.fullmatch(r"[\w.-]{1,128}",k,re.ASCII) for k in mapping)):
                        break
                    for config in mapping.values():
                        if config is None:
                            continue
                        aliases = config.get("aliases",[])
                        if (set(config)-{"aliases"} or not isinstance(aliases,list) or len(aliases) > 32 or
                                any(not re.fullmatch(r"[\w.-]{1,128}",a,re.ASCII) for a in aliases)):
                            raise ValueError
                    if any((v or {}).get("aliases") != (mapping[k] or {}).get("aliases")
                           for k,v in spec["networks"].items()):
                        lines.append("    networks: !override "+json.dumps(networks))
                        fields.append("networks")
                overlay = "\n".join(lines)+"\n"
                if not fields or overlay in tried:
                    continue
                if time.monotonic() >= until:
                    return None
                tried.add(overlay)
                if original is None:
                    hashes = project_config(project,paths,overlay,hashes=True)
                else:
                    # Both a replacement and an overlay would need Compose's single stdin.
                    if identity or project!="homelab-media":
                        break
                    base = json.loads(original)
                    entry = base["services"][service]
                    for key in fields:
                        if prior.get(key) is None:
                            entry.pop(key,None)
                        else:
                            entry[key] = prior[key]
                    hashes = project_config(project,paths,hashes=True,replacement=json.dumps(base))
                if hashes.get(service) == stamp:
                    return dict(snapshot=path.name if proxy else path.parent.name if cpu or path.name == "compose.generated.json" else path.stem,
                                fields=fields,digest=digest)
        except (OSError,KeyError,TypeError,ValueError,AttributeError,RecursionError,subprocess.SubprocessError):
            continue
    return None


def memory_bytes(value):
    if str(value)=="-1":
        return -1
    match = re.fullmatch(r"(\d{1,16})([kmg]?)b?",str(value).lower())
    if not match:
        raise ValueError
    return int(match[1]) * {"":1,"k":1024,"m":1024**2,"g":1024**3}[match[2]]


def alias_changes(row,model):
    """Compare configured aliases by network, excluding generated Docker DNS names."""
    spec = model["services"][row[7]]
    expected = {}
    for key,options in spec.get("networks",{}).items():
        name = model["networks"][key]["name"]
        aliases = (options or {}).get("aliases",[])
        if name in expected or not isinstance(aliases,list) or not spec.get("container_name"):
            return None
        expected[name] = aliases+[row[7],spec["container_name"]]
    if set(expected)!=set(row[9]):
        return None
    changes = []
    for name,names in expected.items():
        live = row[9][name].get("Aliases")
        if (not isinstance(live,list) or not live or len(names)+len(live)>128 or
                not all(isinstance(n,str) and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}",n)
                        for n in [name,*live,*names])):
            return None
        mapped = {alias.lower() for alias in names}
        actual = {alias.lower() for alias in live}
        for alias in sorted(actual ^ mapped):
            changes.append(dict(network=name,alias=alias,side="Docker only" if alias in actual else "Map only"))
    return changes


def compare_model(row,model,observed,hashes):
    service = row[7]
    spec = model["services"][service]
    env = spec.get("environment",{})
    ports, implicit = set(), set()
    live = {(name,p["HostIp"],p["HostPort"]) for name,items in row[10].items() for p in items or []}
    for p in spec.get("ports",[]):
        name,host = str(p["target"])+"/"+p["protocol"],str(p["published"])
        ports.add((name,p.get("host_ip") or "0.0.0.0",host))
        if not p.get("host_ip"):
            implicit.add(name)
            if (name,"::",host) in live:
                ports.add((name,"::",host))
    port_changes = {}
    for name in sorted({p[0] for p in ports ^ live}):
        if not re.fullmatch(r"\d{1,5}/(tcp|udp|sctp)",name):
            raise ValueError
        mapped = {p[2] for p in ports if p[0]==name}
        running = {p[2] for p in live if p[0]==name}
        port_changes[name] = ("Docker only" if not mapped else "Map only" if not running else
                              "Host port differs" if mapped!=running else
                              "Map omits address" if name in implicit else "Host address differs")
    ports_match = ports == live
    if port_changes and set(port_changes.values()) == {"Map omits address"}:
        ports_match = None
    def mount(kind,src,dst,ro):
        if kind=="bind" and re.match(r"^[a-zA-Z]:[\\/]",src):
            src = Path(src).as_posix().lower()
        return (kind,src,dst,ro)
    mounts = []
    for v in spec.get("volumes",[]):
        src = v["source"]
        if v["type"] == "volume":
            src = model["volumes"][src]["name"]
        mounts.append(mount(v["type"],src,v["target"],v.get("read_only",False)))
    mounted = [mount(v["Type"],v["Name"] if v["Type"] == "volume" else v["Source"],v["Destination"],not v["RW"])
               for v in row[11]]
    mounts_match = sorted(mounts)==sorted(mounted)
    if not mounts_match:
        translated = []
        for kind,src,dst,ro in mounted:
            drive = re.fullmatch(r"/run/desktop/mnt/host/([a-z])(/.+)",src) if kind=="bind" else None
            translated.append(mount(kind,drive[1]+":"+drive[2] if drive else src,dst,ro))
        if sorted(mounts)==sorted(translated):
            mounts_match = None
    networks = {model["networks"][n]["name"] for n in spec.get("networks",{})}
    changes = [{"network":name,"side":"Map only" if name in networks else "Docker only"}
               for name in sorted(networks ^ set(row[9]))
               if re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}",name)]
    image_match = None
    if spec["image"] == row[3] and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.:@/_-]{0,255}",row[3]):
        image = subprocess.run([DOCKER,"--context","desktop-linux","image","inspect","--format","{{.Id}}",row[3]],
                               timeout=5,capture_output=True,encoding="utf8",creationflags=subprocess.CREATE_NO_WINDOW)
        if image.returncode == 0 and maintenance.IMAGE.fullmatch(image.stdout.strip()):
            image_match = image.stdout.strip() == row[2]
    expected = env
    inherited = {}
    keys = sorted(k for k in row[12] if k is not None)
    if (row[6] in YAML_STACKS or row[6] in REVIEW_PROJECTS) and set(keys)-env.keys():
        defaults = image_defaults((row[2],)).get(row[2]) if image_match else None
        if defaults is None:
            expected = None
        else:
            expected = {**defaults,**env}
            inherited = {k:defaults[k] for k in observed if k not in env and defaults.get(k) in PREFERENCES[k]}
    memory = memory_bytes(spec.get("mem_limit",0)) == row[20]
    if memory:
        memory = (None if "memswap_limit" not in spec and row[21] else
                  memory_bytes(spec.get("memswap_limit",0)) == row[21])
    checks = {
        "Container name":spec.get("container_name") == row[1].removeprefix("/"),
        "Image reference":spec["image"] == row[3],
        "Local image ID":image_match,
        "Environment keys":sorted(expected) == keys if expected is not None else None,
        "Supported values":(all(expected.get(k) == v for k,v in observed.items()) if expected is not None
                            and all(expected.get(k) in PREFERENCES[k] for k in observed) else None),
        "Mounts":mounts_match,
        "Published ports":ports_match,
        "Networks":networks == set(row[9]),
        "Memory limits":memory,
        "Restart policy":spec.get("restart","no") == row[22],
        "Compose hash":hashes[service] == row[19] if row[19] and service in hashes else None,
    }
    if spec.get("env_file"):
        # Compose leaves env_file unread. Only missing explicit keys prove a difference.
        checks["Environment keys"] = False if env.keys()-set(keys) else None
    return checks,inherited,port_changes,changes


def yaml_inputs(data,project=None):
    if not data.keys() <= {"name","services","networks","volumes"} or not isinstance(data["services"],dict) or len(data["services"])>32:
        raise ValueError
    if not data["services"] and project!="local-ai":
        raise ValueError
    supported = {"image","container_name","restart","ports","environment","volumes","networks","labels","command",
                 "mem_limit","memswap_limit","healthcheck","gpus","read_only","tmpfs","cap_drop","security_opt","depends_on"}
    if project=="private-dns":
        supported.add("logging")
    if project=="pocketrisu":
        supported.add("stop_grace_period")
    if project=="local-ai":
        supported.update(("entrypoint","pull_policy"))
    if any("$" in json.dumps(v) for k,v in data.items() if k!="services"):
        raise ValueError
    unresolved = 0
    for service,spec in data["services"].items():
        keys = spec.keys()
        if (project=="local-monitoring" and service=="uptime-kuma" and
                spec.get("build")=={"context":"./Year-Badges","dockerfile":"Dockerfile"}):
            keys = keys-{"build"}
        if project=="wud-events" and service=="watcher" and ("env_file" in keys or "build" in keys):
            folder = REVIEW_PROJECTS[project].parent
            if (spec.get("build")!={"context":folder.as_posix()} or
                    spec.get("env_file")!=[(folder/"webhook.env").as_posix(),(folder.parent/"kuma-heartbeats.env").as_posix()]):
                raise ValueError
            keys = keys-{"build","env_file"}
            unresolved += 2
        if project=="ollama-dynamic-router" and service=="ollama-router" and spec.get("build")==".":
            keys = keys-{"build"}
        if "$" in service or not keys <= supported:
            raise ValueError
        for key,value in spec.get("environment",{}).items():
            if not isinstance(value,(str,int,float)) or "$" in key:
                raise ValueError
            if isinstance(value,str) and "$" in value:
                if project=="wud" and value.endswith("$") and value.count("$")==1:
                    continue
                if project in ("wud","dashboarr") and re.fullmatch(r"\$\{[A-Za-z_][A-Za-z0-9_]*:\?[^{}$\r\n]*\}",value):
                    unresolved += 1
                    continue
                if not re.fullmatch(r"\$\{[A-Za-z_][A-Za-z0-9_]*\}",value):
                    raise ValueError
                unresolved += 1
        for key,value in spec.items():
            if key!="environment" and "$" in json.dumps(value).replace("$$",""):
                raise ValueError
    return unresolved


def read_project(project,paths):
    unresolved = 0
    for i,path in enumerate(paths):
        if project in REVIEW_PROJECTS:
            unresolved += yaml_inputs(compose_document(read_config(path)[0]),project)
            continue
        if project in YAML_STACKS:
            body = read_config(path)[0]
            if project=="local-proxy" and path==ROOTS[0]/"nginx-proxy-manager"/"compose.security.yaml":
                data = compose_document(body)
                if list(data["services"])!=["nginx-proxy-manager"] or set(data["services"]["nginx-proxy-manager"])!={"ports"}:
                    raise ValueError
            else:
                data = json.loads(body) if path.suffix.lower()==".json" else yaml_document(body)
            unresolved += yaml_inputs(data)
            continue
        if path.suffix.lower() != ".json":
            raise ValueError
        data = json.loads(read_config(path)[0])
        if (not data.keys() <= {"name","services","volumes","networks"} or
                re.search(r"\$[a-zA-Z_{]",json.dumps(data)) or len(data["services"]) > 32):
            raise ValueError
        for spec in data["services"].values():
            if (not isinstance(spec,dict) or {"extends","env_file","label_file","build","provider","develop",
                    "secrets","configs","credential_spec"} & spec.keys() or
                    i and not spec.keys() <= {"image","container_name","networks"}):
                raise ValueError
    base = project_config(project,paths)
    if base["name"] != project:
        raise ValueError
    hashes = {} if unresolved else project_config(project,paths,hashes=True)
    return base,hashes,unresolved


def alias_draft(row,base,paths,changes):
    """Verify a local, alias-only override against the complete mapped project."""
    if any(item["side"]!="Docker only" for item in changes):
        return None
    project,service = row[6:8]
    spec = base["services"][service]
    networks = dict(spec["networks"])
    additions = {}
    for key,options in networks.items():
        name = base["networks"][key]["name"]
        names = [item["alias"] for item in changes if item["network"]==name]
        if not names:
            continue
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}",key):
            return None
        for other,peer in base["services"].items():
            if other==service or key not in peer.get("networks",{}):
                continue
            aliases = (peer["networks"][key] or {}).get("aliases",[])
            if {other.lower(),peer.get("container_name","").lower(),*(a.lower() for a in aliases)}.intersection(names):
                return None
        additions[key] = dict(aliases=names)
        networks[key] = dict(options or {},aliases=(options or {}).get("aliases",[])+names)
    overlay = dict(services={service:dict(networks=additions)})
    merged = project_config(project,paths,overlay)
    expected = dict(base,services={**base["services"],service:dict(spec,networks=networks)})
    if json.dumps(merged,sort_keys=True)!=json.dumps(expected,sort_keys=True) or alias_changes(row,merged)!=[]:
        return None
    return json.dumps(overlay,indent=2,sort_keys=True)+"\n"


def pocketrisu_backups(row):
    mounts = {v["Destination"]:v for v in row[11]}
    save = mounts.get("/app/save",{})
    result = dict(saveVolume=save.get("Type")=="volume" and save.get("Name")=="pocketrisu_risuai-save",
                  storage="Unknown",restore="Unverified")
    # Compare the marker in place. Never follow a user-configured path or return file names.
    script = r"""
const fs = require('fs'), dir = '/app/backups', marker = '/app/save/__backup_path';
if (fs.realpathSync(marker)!==marker || fs.realpathSync(dir)!==dir ||
    !fs.lstatSync(marker).isFile() || fs.statSync(marker).size>256 ||
    fs.readFileSync(marker,'utf8').trim()!==dir) process.exit(1);
const d = fs.opendirSync(dir);
let count=0, pending=0, total=0, entry;
while ((entry=d.readSync())) {
    if (++total>4096) process.exit(1);
    if (!entry.isFile()) continue;
    if (/^risu-backup-\d+\.bin$/.test(entry.name)) count++;
    if (/^risu-backup-\d+\.bin\.tmp$/.test(entry.name)) pending++;
}
d.closeSync();
if (total!==count+pending) process.exit(1);
console.log(JSON.stringify([count,pending]));
"""
    try:
        run = subprocess.run([DOCKER,"--context","desktop-linux","exec","-e","NODE_OPTIONS=",row[0],
                              "/usr/local/bin/node","-e",script],timeout=5,capture_output=True,
                             encoding="ascii",creationflags=subprocess.CREATE_NO_WINDOW)
        if not run.returncode:
            count,pending = json.loads(run.stdout)
            if all(type(n) is int and 0<=n<=4096 for n in (count,pending)):
                mounted = any(path in mounts for path in ("/","/app","/app/backups"))
                result.update(storage="Mounted" if mounted else "Container only",archives=count,temporary=pending)
    except (*maintenance.READ_ERRORS,subprocess.SubprocessError):
        pass
    return result


VOLUME_CHECK = threading.Lock()
CHECK_IMAGE = "sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"


def pocketrisu_source(uid,docker):
    row = next((r for r in docker() if "container:"+r[0]==uid),None)
    if (not row or row[1]!="/local-pocketrisu" or row[4]!="running" or row[17] is not False or
            row[6:8]!=["pocketrisu","pocketrisu"] or
            row[2] not in POCKETRISU_IMAGES or
            len(row[11])!=3 or not any(m["Destination"]=="/app/save" and m["Type"]=="volume"
                and m.get("Name")=="pocketrisu_risuai-save" for m in row[11]) or not pocketrisu_scripts(row)):
        raise ValueError("PocketRisu identity, scripts or save volume changed. Review again.")
    return row


RELAY_BASE = "sha256:b4b6fcdd11bf7b9cd9c745908f0c235d5eb34af1372b97a5877f0c696005426c"
RELAY_PROBED = "sha256:b9ee5cd142d5417814c780de00faf25e9e794078a7dd1ba072cc4783a4f08e20"
PROBE_TIMING = dict(interval="60s",timeout="5s",retries=3,start_period="60s")
POCKET_PROBE = ["node","-e",
    "fetch('http://127.0.0.1:6001/',{redirect:'error',signal:AbortSignal.timeout(3000)}) "
    ".then(async r=>process.exit(r.status===200 && (await r.text()).includes('<title')?0:1)) "
    ".catch(()=>process.exit(1))"]


def isolated_checker(*,create=False,memory=512):
    return [DOCKER,"--context","desktop-linux",*(["create"] if create else ["run","--rm"]),
               "-i","--pull=never","--network=none",
               "--read-only","--cap-drop=ALL","--security-opt=no-new-privileges","--pids-limit=40",
               f"--memory={memory}m",f"--memory-swap={memory}m","--cpus=0.5","--log-driver=none",
               "--tmpfs","/work:rw,noexec,nosuid,nodev,size=256m"]


POCKET_TARGET = "compose/pocketrisu/pocketrisu"
POCKET_FILE = "bf553c60e62218224838997638eec8bd728643697ac99ab6f60c9cf77c77740c"
POCKET_CHECK = dict(test=["CMD",*POCKET_PROBE],**PROBE_TIMING)


def reviewed_scripts(image,scripts):
    original = POCKETRISU_IMAGES.get(image)
    if original and isinstance(scripts,list) and (tuple(scripts)==original or
            image==POCKET_CURRENT_IMAGE and tuple(scripts)==POCKET_UPDATED_SCRIPTS):
        return scripts
    raise ValueError("The mounted PocketRisu scripts need review before backup or startup.")


def save_archive(row):
    args = isolated_checker()+["--volumes-from",row[0]+":ro",CHECK_IMAGE,"python","-IB","-","archive"]
    run = subprocess.run(args,input=Path(__file__).with_name("check_pocketrisu.py").read_bytes(),
                         capture_output=True,timeout=55,creationflags=subprocess.CREATE_NO_WINDOW)
    header,_,archive = run.stdout.partition(b"\n")
    if run.returncode or len(header)>1024 or not archive.startswith(b"\x1f\x8b") or len(archive)>200*1024**2:
        raise ValueError("The save files changed or failed their database checks.")
    result = json.loads(header)
    if result["databases"]!=4 or not re.fullmatch("[a-f0-9]{64}",result["manifest"]):
        raise ValueError("Save manifest unavailable.")
    reviewed_scripts(row[2],result.get("scripts"))
    return result,archive


def rehearse_save(image,manifest,archive,*,probe=False,scripts=None):
    if image not in POCKETRISU_IMAGES or not re.fullmatch("[a-f0-9]{64}",manifest):
        raise ValueError("Unrecognized recovery image or manifest.")
    # Earlier verified backups used the original pinned pair for this image.
    hashes = POCKETRISU_IMAGES[image] if scripts is None else reviewed_scripts(image,scripts)
    script = Path(__file__).with_name("check_pocketrisu.cjs").read_text(encoding="utf-8")
    args = isolated_checker(create=probe)
    if probe:
        args += ["--health-cmd","exec "+shlex.join(POCKET_PROBE)]
        for key,value in PROBE_TIMING.items():
            args += ["--health-"+key.replace("_","-"),str(value)]
    args += ["--entrypoint","/usr/bin/timeout",image,"-s","KILL","52" if probe else "42",
             "node","-e",script,"recovery",manifest,*hashes]
    docker = [DOCKER,"--context","desktop-linux","container"]
    cid = None
    def command(args):
        return subprocess.run(args,check=True,capture_output=True,timeout=12,
                              creationflags=subprocess.CREATE_NO_WINDOW).stdout.strip()
    if probe:
        created = command(args+["probe"]).decode("ascii")
        if not re.fullmatch("[0-9a-f]{64}",created):
            raise ValueError("Cannot identify the isolated probe container.")
        cid = created
        args = docker+["start","-ai",cid]
    try:
        run = subprocess.run(args,input=archive,capture_output=True,timeout=62 if probe else 50,
                             creationflags=subprocess.CREATE_NO_WINDOW)
        if run.returncode or run.stdout!=b"Verified":
            raise ValueError("Archive startup or manifest check failed. The live volume was not mounted.")
        if probe:
            codes = command(docker+["inspect","--format","{{range .State.Health.Log}}{{.ExitCode}} {{end}}",cid]).split()
            if not codes or codes[-1]!=b"0":
                raise ValueError("The archive started but Docker did not confirm the HTTP probe.")
    finally:
        if cid:
            command(docker+["rm","-f",cid])


def check_save_volume(request,docker,coverage=None):
    if set(request)!={"uid"} or not VOLUME_CHECK.acquire(blocking=False):
        raise ValueError("Select one container and wait for any active volume check.")
    try:
        row = pocketrisu_source(request["uid"],docker)
        command = isolated_checker()+["--volumes-from",row[0]+":ro"]
        try:
            run = subprocess.run(command+[CHECK_IMAGE,"python","-IB","-"],input=Path(__file__).with_name("check_pocketrisu.py").read_bytes(),
                capture_output=True,timeout=55,creationflags=subprocess.CREATE_NO_WINDOW)
            result = json.loads(run.stdout) if not run.returncode else None
        except (OSError,subprocess.SubprocessError,ValueError):
            result = None
        if not result:
            raise ValueError("Isolated checker unavailable. Verify the local Python image and Docker capacity.")
        startup = "Unverified"
        if isinstance(result,dict) and re.fullmatch("[a-f0-9]{64}",str(result.get("manifest"))):
            try:
                run = subprocess.run(command+["--entrypoint","/usr/bin/timeout",row[2],"-s","KILL","30",
                    "node","-",result["manifest"],*reviewed_scripts(row[2],result.get("scripts"))],input=Path(__file__).with_name("check_pocketrisu.cjs").read_bytes(),
                    capture_output=True,timeout=38,creationflags=subprocess.CREATE_NO_WINDOW)
                if not run.returncode and run.stdout==b"Verified":
                    startup = "Passed"
            except (OSError,ValueError,subprocess.SubprocessError):
                pass
        if not any(r[0]==row[0] and r[4]=="running" and r[13:15]==row[13:15] for r in docker()):
            raise ValueError("PocketRisu changed during verification. Review again.")
        if not isinstance(result,dict) or any(type(result.get(k)) is not int for k in ("files","bytes","databases")):
            return dict(status="Database check failed" if result=="Database check failed" else "Unverified",checked=time.time())
        report = dict(status="Passed",startup=startup,checked=time.time(),files=result["files"],bytes=result["bytes"],databases=result["databases"])
        if coverage:
            report["backup"] = coverage(result,row[2])
        return report
    finally:
        VOLUME_CHECK.release()


def pocketrisu_scripts(row):
    folder = REVIEW_PROJECTS["pocketrisu"].parent
    names = ("scene-memory.cjs","webview-scroll.cjs")
    targets = ["/app/"+name for name in names]
    binds = [v for v in row[11] if v["Type"]=="bind"]
    for name,target in zip(names,targets):
        source = (folder/name).as_posix().lower()
        allowed = {source,"/run/desktop/mnt/host/"+source.replace(":","")}
        if not any(v["Destination"]==target and not v["RW"] and
                   v["Source"].replace("\\","/").lower() in allowed for v in binds):
            return None
    try:
        def hashes():
            return [read_config(folder/name)[1] for name in names]
        before = hashes()
        result = subprocess.run([DOCKER,"--context","desktop-linux","exec",row[0],"/usr/bin/sha256sum",*targets],
                                timeout=5,capture_output=True,encoding="ascii",creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode or before!=hashes():
            return None
        lines = result.stdout.splitlines()
        if len(lines)!=2 or any(not re.fullmatch("[a-f0-9]{64}  "+re.escape(t),line) for t,line in zip(targets,lines)):
            return None
        return before==[line[:64] for line in lines]
    except (*maintenance.READ_ERRORS,subprocess.SubprocessError):
        return None


def relay_model(row,paths,probe=None):
    """Reproduce the running gateway service hash without reading AWAC files or key material."""
    project,service = row[6:8]
    first = REVIEW_PROJECTS["local-ai"]
    relay = Path("C:/Program Files/AWAC/state/native-residency/compose.native-relay-image.yaml")
    if ((project,service)!=("local-ai","awac-gateway") or paths!=(first,first.with_name("compose.stability.yaml"))
            or tuple(Path(p) for p in row[15].split(","))!=(*paths,relay)
            or row[2] not in (RELAY_BASE,RELAY_PROBED)
            or row[3]!=row[2] or not re.fullmatch("[a-f0-9]{64}",row[19] or "")):
        return None
    bind = next((m["Source"] for m in row[11] if m["Type"]=="bind" and not m["RW"]
                 and m["Destination"]=="/run/awac-key"),"")
    if not re.fullmatch(r"D:/Docker/Maintenance/AWAC-Docker-\d{8}-\d{6}-\d{3}/key\.bin",bind):
        return None
    overlay = f"""services:
  awac-gateway:
    image: {row[2]}
    command: [python, /awac/production_gateway.py, --native-port, '11437', --native-key-file, /run/native-relay/key]
    volumes: !override
      - type: bind
        source: {bind}
        target: /run/awac-key
        read_only: true
        bind: {{create_host_path: false}}
      - type: volume
        source: awac-native-relay-key
        target: /run/native-relay
        read_only: true
        volume: {{nocopy: true}}
"""
    if probe:
        overlay += "    healthcheck: "+json.dumps(probe)+"\n"
    overlay += "volumes:\n  awac-native-relay-key: {external: true, name: awac-native-relay-key-v1}\n"
    if not probe and project_config(project,paths,overlay,hashes=True).get(service)!=row[19]:
        return None
    return project_config(project,paths,overlay)


def check_probe(result,row,base,paths,command):
    project,service = row[6:8]
    probe = dict(test=["CMD",*command],**PROBE_TIMING)
    draft = {"services":{service:{"healthcheck":probe}}}
    result["probeCheck"] = "Merge unverified"
    try:
        merged = (relay_model(row,paths,probe) if service=="awac-gateway" else project_config(project,paths,draft))
        if (not merged or "healthcheck" in base["services"][service]
                or merged["services"][service].pop("healthcheck",None)!=probe or merged!=base):
            return
        result["probeCheck"] = "Unavailable"
        run = subprocess.run([DOCKER,"--context","desktop-linux","exec",row[0],*command],
                             timeout=6,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                             creationflags=subprocess.CREATE_NO_WINDOW)
        if run.returncode==0:
            result["probeCheck"] = "Passed"
            result["probeDraft"] = json.dumps(draft,indent=2)+"\n"
            if service=="awac-gateway":
                result["imageProbe"] = (
                    "# AWAC relay Dockerfile fragment for the final image stage\n"
                    f"# Tested against {row[2]}\n"
                    f"HEALTHCHECK --interval={probe['interval']} --timeout={probe['timeout']} "
                    f"--start-period={probe['start_period']} --retries={probe['retries']} "
                    f"CMD {json.dumps(command)}\n")
        elif run.returncode==1:
            result["probeCheck"] = "Failed"
    except subprocess.TimeoutExpired:
        result["probeCheck"] = "Timed out"
    except (*maintenance.READ_ERRORS,subprocess.SubprocessError):
        pass


def probe_nanoseconds(value):
    # YAML can retain 90s while Compose renders the same duration as 1m30s.
    units = {"h":3600000000000,"m":60000000000,"s":1000000000,"ms":1000000,"us":1000,"µs":1000,"ns":1}
    if not isinstance(value,str) or len(value)>64:
        return None
    parts = re.findall(r"(\d+(?:\.\d+)?)(ms|us|µs|ns|h|m|s)",value)
    if not parts or "".join(number+unit for number,unit in parts)!=value:
        return None
    return sum(Decimal(number)*units[unit] for number,unit in parts)


def ollama_override(shared):
    spec = {"networks":{"homelab-network":{"aliases":["local-ollama","ollama"]}}} if shared else {}
    spec["container_name"] = "ollama"
    return json.dumps({"services":{"ollama":spec}},indent=2).replace("\n","\r\n")


def ollama_paths(item):
    first = REVIEW_PROJECTS["local-ai"]
    paths = [first,first.with_name("compose.stability.yaml"),OVERRIDES[1]/"local-ai.rename.json"]
    if (item["owner"]["state"]!="Map has additional layers" or item["owner"]["files"]!=list(map(str,paths))
            or item["files"]!=list(map(str,paths[:2])) or paths[2].stat().st_nlink!=1):
        raise ValueError("Ollama deployment files changed. Review the deployment map.")
    return paths


def compare_project(row,item,values,cache=None):
    project,service = row[6:8]
    if project in YAML_STACKS:
        first = ROOTS[0]/YAML_STACKS[project]/"compose.yaml"
    elif project in REVIEW_PROJECTS:
        first = REVIEW_PROJECTS[project]
    elif project in ("standalone-migration","homelab-media"):
        first = ROOTS[0]/project/"compose.canonical.json"
    else:
        return dict(reason="Review with the stack owner. This project is outside the supported stacks.")
    runtime = project in ("pocketrisu","dashboarr") and item["owner"].get("state")=="Runtime file only"
    paths = tuple(Path(name) for name in (item["files"] if runtime else item["owner"].get("files",[])))
    if not paths or paths[0] != first:
        return dict(reason="The canonical project file is unavailable or unrecognized.")
    if cache is None:
        base,hashes,unresolved = read_project(project,paths)
    else:
        if paths not in cache:
            cache[paths] = read_project(project,paths)
        base,hashes,unresolved = cache[paths]
    relay = None
    if (service=="awac-gateway" and item["owner"]["state"]=="Project only"
            and not unresolved and not values and (not row[5] or row[2]==RELAY_PROBED) and row[4]=="running"):
        try:
            relay = relay_model(row,paths[:2])
        except (*maintenance.READ_ERRORS,subprocess.SubprocessError):
            pass
        if relay:
            base,hashes = relay,{service:row[19]}
    project_input = None
    # Use the project input only for a hash comparison. Model and override renders stay uninterpolated.
    if (project=="local-webui" and service=="open-webui" and unresolved==1 and set(base["services"])=={service}
            and base["services"][service].get("environment",{}).get("WEBUI_SECRET_KEY")=="${WEBUI_SECRET_KEY}"
            and re.fullmatch("[a-f0-9]{64}",row[19] or "")):
        try:
            hashes = project_config(project,paths,hashes=True,webui_input=True)
            project_input = "Reproduced" if hashes[service]==row[19] else "Different"
        except (*maintenance.READ_ERRORS,subprocess.SubprocessError):
            project_input = "Unverified"
    checks,inherited,port_changes,networks = compare_model(row,base,item["observed"],hashes)
    probe = base["services"][service].get("healthcheck") or {}
    if relay and row[2]==RELAY_PROBED:
        probe = PROBE_TIMING
    if not probe.get("disable") and probe.get("test")!=["NONE"]:
        timings = row[33] if len(row)>33 and row[33] else [None]*4
        for key,actual in zip(("interval","timeout","start_period","retries"),timings):
            if key in probe:
                expected = probe[key] if key=="retries" else probe_nanoseconds(probe[key])
                checks["Probe "+key.replace("_"," ")] = actual==expected if actual and expected else None
    if not item["observed"]:
        del checks["Supported values"]
    aliases = alias_changes(row,base)
    checks["Network aliases"] = not aliases if aliases is not None else None
    cpu = (project,service)==("ollama-dynamic-router","ollama-cpu") and item["owner"]["state"]=="External override"
    env = base["services"][service].get("environment",{})
    mapped = {k:env[k] if env.get(k) in PREFERENCES[k] else "Masked" if k in env else "Absent"
              for k in item["observed"]}
    changed = []
    if values:
        merged = project_config(project,paths,document("compose/"+project+"/"+service,values))
        changed = [k for k,v in values.items() if env.get(k) != v]
        spec = dict(base["services"][service],environment={**env,**values})
        expected = dict(base,services={**base["services"],service:spec})
        if json.dumps(expected,sort_keys=True) != json.dumps(merged,sort_keys=True):
            return dict(reason="The merged project changed outside the selected preferences.",checks=checks)
    services = base["services"]
    result = dict(checks=checks,mapped=mapped,inherited=inherited,changed=changed,siblings=len(services)-1)
    if project_input:
        result["projectInput"] = project_input
    if not unresolved or hashes:
        result["requires"] = sorted(services[service].get("depends_on",{}))
        result["usedBy"] = sorted(name for name,spec in services.items() if service in spec.get("depends_on",{}))
        if any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}",s) for s in result["requires"]+result["usedBy"]):
            raise ValueError
    if port_changes:
        result["portChanges"] = port_changes
    if networks:
        result["networkChanges"] = networks
    if (checks["Compose hash"] is False and project=="local-proxy" and service=="nginx-proxy-manager"
            and checks["Memory limits"] and cache is None):
        runtime_files = [first,first.with_name("compose.security.yaml"),first.with_name("compose.health.yaml")]
        if [Path(p) for p in item.get("files",[])]==runtime_files:
            try:
                runtime_model,_,pending = read_project(project,runtime_files)
                spec = runtime_model["services"][service]
                if not pending and all(spec.get(k)==base["services"][service].get(k) for k in ("mem_limit","memswap_limit")):
                    result["runtimeHistory"] = historical_match(project,runtime_files,service,spec,row[19])
            except (*maintenance.READ_ERRORS,subprocess.SubprocessError):
                pass
    if checks["Compose hash"] is False and (project,service)==("local-monitoring","uptime-kuma") and not unresolved:
        result["historical"] = kuma_history(paths,row[19])
    if checks["Compose hash"] is False and (cpu or project in ("standalone-migration","homelab-media")):
        result["historical"] = historical_match(project,paths,service,base["services"][service],row[19])
    if aliases:
        result["aliasChanges"] = aliases
        if cache is None and not changed and not unresolved and (item["observed"] or cpu and result.get("historical")):
            try:
                result["aliasDraft"] = alias_draft(row,base,paths,aliases)
            except (*maintenance.READ_ERRORS,subprocess.SubprocessError):
                result["aliasDraft"] = None
    notes = []
    if relay:
        result["relayHashReproduced"] = True
        if cache is None and row[2]==RELAY_BASE and all(v is True for v in checks.values()):
            test = ("import json,sys,http.client as h;"
                    "c=h.HTTPConnection('127.0.0.1',11434,timeout=3);c.request('GET','/api/tags');"
                    "r=c.getresponse();body=r.read(1048577);"
                    "sys.exit(0 if r.status==200 and len(body)<=1048576 and isinstance(json.loads(body)['models'],list) else 1)")
            check_probe(result,row,base,paths[:2],["python","-I","-B","-c",test])
    if runtime:
        notes.append("Compared with the running project's file. No deployment map entry.")
        if service=="pocketrisu" and services[service].get("healthcheck")==POCKET_CHECK:
            if not row[5]:
                result["probeSaved"] = True
                notes.append("The HTTP check is saved. Docker needs recreation before it can run.")
            if cache is None and row[4]=="running":
                checks["Mounted scripts"] = pocketrisu_scripts(row)
                result["backupStorage"] = pocketrisu_backups(row)
        if (cache is None and not unresolved and not row[5] and not values and service=="pocketrisu"
                and row[2] in POCKETRISU_IMAGES
                and set(services)=={service} and "healthcheck" not in services[service]
                and all(v is True or (k=="Mounts" and v is None) for k,v in checks.items())):
            checks["Mounted scripts"] = pocketrisu_scripts(row) if row[4]=="running" else None
            if row[4]=="running":
                result["backupStorage"] = pocketrisu_backups(row)
            if checks["Mounted scripts"]:
                check_probe(result,row,base,paths,POCKET_PROBE)
    if services[service].get("env_file") and checks["Environment keys"] is None:
        notes.append("Environment files were not read. Their keys cannot be compared.")
    if unresolved and not hashes:
        notes.append("Environment references were left unresolved. The Compose hash cannot be verified.")
    if checks["Memory limits"] is None:
        combined = "unlimited" if row[21]==-1 else f"{row[21]/2**20:g} MiB"
        if checks["Compose hash"] is True and row[20]>0 and row[21]==2*row[20]:
            checks["Memory limits"] = True
            result["memoryDefault"] = f"RAM and swap match the Docker default of {combined} combined."
        else:
            notes.append(f"RAM matches. Docker reports {combined} for RAM and swap combined. The map omits this limit.")
    if checks["Mounts"] is None:
        notes.append("Docker Desktop and Windows drive paths align after translation. The mount source is unverified.")
    if notes:
        result["reason"] = " ".join(notes)
    return result


def safe_comparison(row,item,values,cache=None):
    try:
        model = compare_project(row,item,values,cache)
        state = item["owner"]["state"]
        if model.get("relayHashReproduced"):
            model["reason"] = "Reconstructed relay matches the running Compose hash. AWAC's protected file was not read."
        elif state in ("Project only","External override"):
            note = ("The map lists Ollama only. Comparing the gateway with the local-ai project without the AWAC override."
                    if state=="Project only" else "The external override is unchecked. Comparing Docker with the mapped project only.")
            model["reason"] = (note+" "+model.get("reason","")).strip()
        return model
    except Exception:
        # Native output and parse errors can contain the complete environment.
        return dict(reason="Cannot verify the mapped project. Check its file format and Compose configuration locally.")


def comparison_status(model):
    checks = model.get("checks",{})
    failed = [k for k,v in checks.items() if v is False]
    incomplete = not checks or "reason" in model or None in checks.values()
    if failed == ["Compose hash"] and not incomplete:
        return "Hash only"
    if failed:
        return "Differs"
    return "Unverified" if incomplete else "Matches"


survey_lock = threading.Lock()


def recent_maintenance(db):
    last = maintenance.saved(db)
    return last if last and 0 <= time.time()-last["checked"] <= 90 else None


def recovery_evidence(last,item):
    if not last:
        return "Recheck",{}
    receipt = next((r for r in last["rows"] if r.get("uid")==item["uid"] and r["policy"]==item["policy"]),{})
    if not receipt.get("receipt"):
        return ("No receipt" if receipt and "attempts" in last else "Unknown"),{}
    if receipt.get("runtime")=="Different image" or receipt.get("recovery")=="Different image" or receipt.get("archive")=="Checksum mismatch":
        return "Mismatch",receipt
    if receipt.get("name")=="open-webui" and receipt.get("database")!="In-memory restore passed":
        return "Unverified",receipt
    if (receipt["receipt"] in ("Healthy","RollbackHealthy") and receipt.get("runtime")=="Matches receipt"
            and receipt.get("recovery")=="Previous image matched" and receipt.get("archive")=="Checksum matched"):
        return "Checked",receipt
    return "Unverified",receipt


def survey(db,docker):
    if not survey_lock.acquire(blocking=False):
        raise ValueError("A Compose review is already running.")
    try:
        rows = docker()
        live = {"container:"+row[0]:row for row in rows}
        services = registry(db,rows,review=True)
        cache,results = {},[]
        until = time.monotonic()+70
        for target,item in sorted(services.items()):
            if not item.get("uid"):
                continue
            model = (safe_comparison(live[item["uid"]],item,{},cache) if time.monotonic()<until
                     else dict(reason="Review time limit reached. Check this service separately."))
            results.append(dict(target=target,model=model,fileChain=item["owner"]["state"],
                                readOnly=not item["observed"]))
        cache.clear()
        confirmed = docker()
        current = registry(db,confirmed,review=True)
        last = recent_maintenance(db)
        for result in results:
            target = result["target"]
            item = services[target]
            if current.get(target) != item or live[item["uid"]] not in confirmed:
                result.update(model=dict(reason="Service changed during review. Refresh and retry."),fileChain="Unknown",status="Unverified")
                continue
            result["recoveryEvidence"],receipt = recovery_evidence(last,item)
            if "database" in receipt:
                result["database"] = receipt["database"]
            result["status"] = comparison_status(result["model"])
            if result["readOnly"]:
                result["draft"] = dict(target=target,inspect=True,source=item["source"])
                continue
            result["draft"] = dict(target=target,version=item.get("version",0),source=item["source"],
                                   values={} if item.get("sourceChanged") else item.get("desired",{}))
            result["staged"] = ("Stale" if item.get("sourceChanged") else "Inherit" if not item.get("desired")
                                else "Differs" if item.get("differences") else "Matches")
        listed = {result["target"] for result in results}
        unidentified = 0
        for row in confirmed:
            if row[4]!="running":
                continue
            target = service_target(row)
            if not target:
                unidentified += 1
                continue
            if target in listed:
                continue
            listed.add(target)
            results.append(dict(target=target,status="Unverified",fileChain="Unknown",readOnly=True,
                                model=dict(reason="No unique running instance with readable Compose sources. Check Environment → Source files.")))
        return dict(checked=time.time(),maintenanceChecked=last["checked"] if last else None,
                    deployable=False,unidentified=unidentified,rows=results)
    finally:
        survey_lock.release()


def service_links(rows, row, model):
    project,service = row[6:8]
    peers = {}
    requires,consumers = set(),set()
    for peer in rows:
        if peer[6]!=project:
            continue
        name = peer[7]
        needs = {dep.split(":",1)[0] for dep in (peer[8] or "").split(",") if dep}
        if not all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}",s or "") for s in [name,*needs]):
            return None
        peers.setdefault(name,[]).append(peer)
        if name==service:
            requires.update(needs)
        if service in needs:
            consumers.add(name)
    links = []
    for relation,observed in (("requires",requires),("usedBy",consumers)):
        mapped = model.get(relation)
        for name in sorted(observed.union(mapped or [])):
            instances = peers.get(name,[])
            link = dict(relation=relation,service=name,instances=len(instances),docker=name in observed,
                        mapped=name in mapped if mapped is not None else None)
            if len(instances)==1:
                link.update(state=instances[0][4],health=instances[0][5] or "Unknown")
            links.append(link)
    return links


# The complete configuration stays inside PhotoPrism. No parameters come from the draft.
PHOTO_CONFIG = r"""/opt/photoprism/bin/photoprism config --tsv 2>/dev/null |
/usr/bin/awk -F '\t' 'NF==2 && (($1=="index-workers" && $2~/^[1-9][0-9]? \(configured\)$/) ||
    ($1=="log-level" && $2~/^(info|warning|error)$/) ||
    ($1=="index-schedule" && $2~/^@every [0-9]+[mh]$/) ||
    (($1=="thumb-size" || $1=="thumb-size-uncached") && $2~/^[0-9]+$/) ||
    ($1=="auto-index" && $2~/^(-1|60|300|600|900|1800|3600)$/) ||
    (($1=="debug" || $1=="trace" || $1=="thumb-uncached" || $1=="raw-presets") && $2~/^(true|false)$/)) {print $1 "\t" $2}'"""


def photo_config(row,item,model):
    observed = item["observed"]
    keys = sorted(observed.keys() & PHOTO_OPTIONS.keys())
    if not keys:
        return None
    report = dict(status="Unavailable",values={},differences=[],unknown=keys)
    storage = [m for m in row[11] if m.get("Destination")=="/photoprism/storage"]
    if (not re.fullmatch("[0-9a-f]{64}",row[0]) or row[17] is not False or row[5]!="healthy"
            or model.get("checks",{}).get("Local image ID") is not True
            or len(storage)!=1 or storage[0].get("Type")!="bind"
            or Path(storage[0].get("Source",""))!=Path("D:/Docker/Volumes/photoprism")):
        return report
    try:
        output = subprocess.run([DOCKER,"--context","desktop-linux","exec","-e","BASH_ENV=",row[0],
            "/bin/bash","--noprofile","--norc","-o","pipefail","-c",PHOTO_CONFIG],
            stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            encoding="ascii",timeout=8,check=True,creationflags=subprocess.CREATE_NO_WINDOW)
        lines = output.stdout.splitlines()
        options = dict(line.split("\t") for line in lines)
        if len(options)!=len(lines):
            return report
    except (OSError,ValueError,subprocess.SubprocessError):
        return report
    values = {}
    for key in keys:
        if key in PHOTO_WORKERS:
            match = re.fullmatch(r"([1-9][0-9]?) \(configured\)",options.get("index-workers",""))
            value = match[1] if match else None
        else:
            if key=="PHOTOPRISM_LOG_LEVEL" and (options.get("debug")!="false" or options.get("trace")!="false"):
                continue
            value = options.get(key.removeprefix("PHOTOPRISM_").lower().replace("_","-"))
        if value in PHOTO_OPTIONS[key]:
            values[key] = value
    different = [k for k,v in values.items() if observed[k]!=v]
    unknown = [k for k in keys if k not in values]
    return dict(status="Differs" if different else "Partial" if unknown and values else "Unavailable" if unknown else "Matches",
                values=values,differences=different,unknown=unknown)


def review(db,draft,docker):
    rows = docker()
    inspect = draft.get("inspect") is True
    services = registry(db,rows,review=inspect)
    if inspect:
        target = draft.get("target")
        item = services.get(target) if isinstance(target,str) else None
        if (set(draft)-{"target","inspect","source","uid"} or not item or not item.get("uid") or item["observed"] or
                draft.get("uid",item["uid"])!=item["uid"] or
                draft.get("source",item["source"])!=item["source"]):
            raise ValueError("Choose a current read-only Compose service with readable files.")
        draft = dict(target=target,values={},source=item["source"],version=item.get("version",0))
    target,values,item = checked_service(draft,services)
    row = next(r for r in rows if "container:"+r[0] == item["uid"])
    model = safe_comparison(row,item,values)
    native = photo_config(row,item,model)
    export = None
    if values and model.get("changed"):
        validate_override(target,values)
        export = json.dumps(document(target,values),indent=2,sort_keys=True)+"\n"
    confirmed = docker()
    checked_service(draft,registry(db,confirmed,review=inspect))
    links = service_links(confirmed,row,model)
    if next(r for r in confirmed if r[0] == row[0]) != row or links != service_links(rows,row,model):
        raise ValueError("Docker state changed during review. Refresh and check again.")
    alias_export = model.pop("aliasDraft",None)
    if alias_export:
        for other in confirmed:
            if other[0]==row[0]:
                continue
            for change in model["aliasChanges"]:
                network = other[9].get(change["network"],{})
                if change["alias"] in {a.lower() for a in (network.get("Aliases") or [])+(network.get("DNSNames") or [])}:
                    alias_export = None
    template = f"# {target[8:]}\n# Current Docker preferences only. Partial template for review.\n"
    template += "".join(f"{key}={value}\n" for key,value in sorted(item["observed"].items()))
    report = dict(target=target,uid=item["uid"],checked=time.time(),source=item["source"],version=item.get("version",0),
                  policy=item["policy"],baseline=item["baseline"],observed=item["observed"],values=values,
                  health=row[5] or "Unknown",image=row[2],fileChain=item["owner"]["state"],layers=len(item["owner"].get("files",[])),
                  runtimeLayers=len(item["files"]),files=item["files"],mappedFiles=item["owner"].get("files",[]),
                  model=model,status=comparison_status(model),deployable=False,readOnly=inspect,
                  override=export,aliasDraft=alias_export,probeDraft=model.pop("probeDraft",None),
                  imageProbe=model.pop("imageProbe",None),template=None if inspect else template,
                  links=links,linksCompared=links is not None and "requires" in model,
                  restrictions=["No verified deployment route. A tested rollback and separate approval are required."])
    if target==KUMA_TARGET and model.get("historical"):
        report["steps"] = ["The creation hash matches the earlier network list without memory limits.",
                           "The original network list included the worker network and omitted RustDesk."]
        if (inspect and row[4:6]==["running","healthy"] and not row[17] and report["fileChain"]=="Same files"
                and model["checks"].get("Memory limits") is True
                and model.get("networkChanges")==[dict(network="whispersubs-worker_default",side="Map only")]):
            report["networkKey"] = "workerNetwork"
            report["steps"].append("Review the worker network entry before deployment. The file edit keeps current limits and RustDesk.")
    if (target==OLLAMA_TARGET and inspect and row[4:6]==["running","healthy"] and not row[17]
            and set(row[9])=={"awac-ollama-private"}
            and model.get("networkChanges")==[dict(network="homelab-network",side="Map only")]):
        try:
            if read_config(ollama_paths(item)[2])[0]==ollama_override(True):
                report.update(networkEditable=True,networkKey="sharedNetwork")
                report["steps"] = ["Review local-ai.rename.json. It adds homelab-network on the next deployment.",
                                   "Preview removal of the shared network. Docker stays on the private AWAC network."]
        except maintenance.READ_ERRORS:
            pass
    if (target==CPU_TARGET and alias_export and model.get("historical") and row[5]=="healthy"
            and model["aliasChanges"]==[dict(network="homelab-network",alias="local-ollama-cpu",side="Docker only")]):
        path = REVIEW_PROJECTS[row[6]]
        paths = [path,path.with_name("compose.health.yaml")]
        if (report["mappedFiles"]==list(map(str,paths)) and read_config(path)[1]==CPU_BASE
                and read_config(paths[1])[1]==CPU_HEALTH):
            report.update(aliasEditable=True,aliasKey="cpuAlias")
    if target==POCKET_TARGET and model.get("probeSaved"):
        saved = db.execute("SELECT id,plan,outcome FROM control_changes WHERE target='config/pocketrisu' ORDER BY id DESC LIMIT 1").fetchone()
        if saved and saved[2]=="Verified":
            prior = json.loads(saved[1])
            if (prior.get("uid")==item["uid"] and prior.get("after")=={"httpProbe":"Enabled"} and
                    not prior.get("recreate") and prior.get("proposed")==read_config(REVIEW_PROJECTS["pocketrisu"])[1]):
                report["savedReceipt"] = saved[0]
                report["restrictions"] = ["Deployment requires a matching backup, an empty backup folder and no active clients."]
    if target==POCKET_TARGET and report["probeDraft"] and read_config(REVIEW_PROJECTS["pocketrisu"])[1]==POCKET_FILE:
        report["probeEditable"] = True
    if report["fileChain"] in ("Project only","External override"):
        report["runtimeFileIds"] = [file_identity(Path(p))["fileId"] for p in report["files"]]
        report["files"] = [*item["files"][:-1],Path(item["files"][-1]).name+" (unchecked)"]
    if native:
        report["applicationConfig"] = native
        if native["status"]!="Matches":
            report["restrictions"].append("Check PhotoPrism configuration overrides before changing Docker preferences.")
    if report["fileChain"]!="Same files":
        report["restrictions"].append("Confirm deployment file order with the stack owner.")
    if report["status"]!="Matches":
        report["restrictions"].append("Resolve configuration differences or missing evidence.")
    if target=="compose/wud/wud":
        report["restrictions"].append("Registry request limits only. WUD owns update scheduling and the managed update bridge.")
    if model.get("aliasChanges"):
        report["restrictions"].append("Verify clients of changed network aliases before recreation.")
    if model.get("networkChanges"):
        report["restrictions"].append("Confirm network membership with the owner. Recreation may change service reachability.")
    if row[5]!="healthy":
        report["restrictions"].append("Service health is not confirmed.")
    if report["linksCompared"] and any(link["docker"]!=link["mapped"] for link in links):
        report["restrictions"].append("Review differences in direct Compose dependencies.")
    if model.get("relayHashReproduced"):
        report["restrictions"].append("AWAC checks the Docker probe against its pinned image. A Compose-only probe fails that check.")
        report["steps"] = [
            "Confirm the live file chain with AWAC. The reconstructed hash does not verify the protected file on disk.",
            "Build and pin the relay through AWAC. Update its image manifest, override and activation pin together. Preserve the prior release for rollback.",
            "Schedule a gateway interruption only after checking active clients and AWAC maintenance clearance.",
            "After approved deployment, verify Docker health, the model list and AWAC routing. On failure restore the original relay through AWAC."]
    elif "backupStorage" in model and row[5]:
        report["steps"] = [
            "Check the live save against the encrypted copy before using History to remove the probe.",
            "If the save differs, create and verify a fresh encrypted copy. Close clients before replacement."]
    elif "backupStorage" in model:
        storage = model["backupStorage"]
        if storage["storage"]=="Container only":
            report["restrictions"].append("Recreation discards the container's backup folder. Keep a verified export outside Docker.")
        if storage.get("temporary"):
            report["restrictions"].append("Temporary backup files found. Confirm no export is in progress.")
        report["steps"] = [
            "Preserve the original Compose file, scripts and pinned image. Confirm maintenance clearance with the owner.",
            "Export through PocketRisu to independent storage. Quiesce writes before a full save volume snapshot.",
            "Verify recovery in isolation before approval. An application export alone does not prove volume recovery.",
            "After approval, recreate only PocketRisu with the probe. Check Docker health, HTTP access and saved data.",
            "If verification fails, remove the override and recreate with the original image and volume. Recheck access and data."]
    elif model.get("changed") and target=="compose/wud/wud":
        report["steps"] = ["Review per-registry request limits with the WUD owner. Higher concurrency can increase throttling.",
                           "Preserve the watcher schedule, excluded services, trigger policy and managed update bridge.",
                           "The running WUD coordinator cannot deploy this draft through the visualizer."]
    elif model.get("changed"):
        report["steps"] = [
            "Reconcile source and runtime differences with the owner. Verify maintenance clearance, current image and a restorable data backup.",
            f"After separate approval, recreate only {row[6]}/{row[7]} with the reviewed override. Keep dependencies and the local image unchanged.",
            "Check the replacement image ID, requested values, mounts, ports, health and affected applications.",
            "On failure, stop and use the owner's verified recovery procedure. Recheck the original image, configuration and service health."]
    last = recent_maintenance(db)
    report["recoveryEvidence"],receipt = recovery_evidence(last,item)
    if last:
        report["maintenance"] = dict(checked=last["checked"],busy=len(last["tasks"]["busy"]),
            windows=last["tasks"].get("windows"),broker=last["tasks"].get("broker"),
            markers=[k for k,v in last["markers"].items() if v["state"] == "Present"],
            unknownMarkers=[k for k,v in last["markers"].items() if v["state"] == "Unknown"],
            **{k:receipt[k] for k in ("receipt","started","runtime","recovery","archive","database") if k in receipt})
        if last["tasks"]["busy"]:
            report["restrictions"].append("Review active maintenance tasks.")
        if not last["tasks"].get("broker") or not last["tasks"].get("windows"):
            report["restrictions"].append("Maintenance task coverage is incomplete.")
        if report["recoveryEvidence"]=="No receipt":
            report["restrictions"].append("No update receipt for this container and policy.")
        elif "database" in receipt and receipt["database"]!="In-memory restore passed":
            report["restrictions"].append("Verify the archived Open WebUI database and write-ahead log before recovery.")
        elif report["recoveryEvidence"]!="Checked":
            report["restrictions"].append("Verify the update receipt, running image, recovery image and archive checksum.")
    else:
        report["restrictions"].append("Refresh maintenance evidence.")
    return report


def change(draft, services):
    target,after,current = checked_service(draft,services)
    tracking_version = current.get("trackingVersion",0)
    if draft.get("trackingVersion",tracking_version)!=tracking_version:
        raise ValueError("Tracking changed. Reload the service.")
    before = current.get("desired",{})
    if after == before and not (after and current.get("sourceChanged")):
        raise ValueError("No staging change to review")
    validate_override(target,after)
    return dict(target=target, scope="compose", uid=current["uid"], source=current["source"],
                policy=current["policy"],baseline=current["baseline"],fileChain=current["owner"]["state"],
                version=current.get("version",0), observed=current["observed"], before=before,
                after=after, trackingVersion=tracking_version)


def tracking_change(draft, services):
    service,action = draft.get("target"),draft.get("action")
    current = services.get(service) if isinstance(service,str) else None
    if (not current or draft.keys()!={"target","action","source","trackingVersion"} or
            action not in ("adopt","external") or current.get("source")!=draft["source"] or
            current.get("trackingVersion",0)!=draft["trackingVersion"]):
        raise ValueError("Compose source or tracking changed. Refresh the service.")
    before = current.get("tracked",{})
    after = current.get("observed",{}) if action=="adopt" else {}
    if action=="adopt" and (not after or not current.get("canTrack",True)):
        raise ValueError("No supported Docker values available to track")
    change = dict(before=before,after=after)
    if current.get("replaced"):
        change["sourceChanged"] = True
    if before==after and not current.get("replaced"):
        raise ValueError("No tracking change to review")
    ollama = service.startswith("ollama/")
    return dict(target=service if ollama else "environment/"+service[8:],scope="ollama" if ollama else "environment",action=action,uid=current.get("uid"),
                source=current.get("source"),version=draft["trackingVersion"],observed=current.get("observed"),
                before=before,after=after,tracking=change)


def preview(db, draft, docker):
    if "action" in draft:
        services = ollama_settings if str(draft.get("target")).startswith("ollama/") else registry
        plan = tracking_change(draft,services(db,docker()))
    elif "changes" in draft:
        items = draft["changes"]
        if (draft.keys() != {"changes"} or not isinstance(items,list) or not 2 <= len(items) <= 8
                or not all(isinstance(item,dict) and isinstance(item.get("target"),str) for item in items)
                or len({item["target"] for item in items}) != len(items)):
            raise ValueError("Choose 2 to 8 distinct Compose services")
        services = registry(db,docker())
        plan = dict(scope="compose", changes=[change(item,services) for item in items])
    else:
        plan = change(draft,registry(db,docker()))
    plan.update(expires=int(time.time())+300, nonce=secrets.token_hex(12))
    return dict(plan=plan, fingerprint=sign({"compose":plan}))


def apply(db, approval, docker):
    plan, fingerprint = approval.get("plan"), approval.get("fingerprint")
    if not isinstance(plan,dict) or fingerprint != sign({"compose":plan}):
        raise ValueError("Invalid Compose approval")
    changes = plan.get("changes",[plan])
    if not control.LOCK.acquire(blocking=False):
        raise ValueError("A change is already in progress")
    try:
        tracking = plan["scope"] in ("environment","ollama")
        if not tracking:
            for item in changes:
                validate_override(item["target"],item["after"])
        services = ollama_settings(db,docker()) if plan["scope"]=="ollama" else bindings(docker())
        receipts = []
        with db:
            db.execute("BEGIN IMMEDIATE")
            now = time.time()
            for item in changes:
                target = item["target"]
                current = services.get("compose/"+target.split("/",1)[1] if plan["scope"]=="environment" else target)
                last = control.latest(db,target)
                if not tracking:
                    baseline = control.latest(db,"environment/"+target[8:])
                    if (baseline[0] if baseline else 0)!=item.get("trackingVersion",0):
                        raise ValueError("Stale Compose baseline. Preview again.")
                if ((current or {}).get("source") != item["source"] or plan["expires"] <= now
                        or (last[0] if last else 0) != item["version"]):
                    raise ValueError("Stale or expired Compose plan")
                key = fingerprint
                if "changes" in plan:
                    item = dict(item,batch=fingerprint,expires=plan["expires"])
                    key = sign({"batch":fingerprint,"target":target})
                outcome = "Staged" if item["after"] else "Cleared"
                if tracking:
                    outcome = "Adopted" if item["after"] else "External"
                uid = db.execute("""INSERT INTO control_changes(target,approved,finished,fingerprint,plan,actor,outcome)
                    VALUES(?,?,?,?,?,?,?)""",(target,now,now,key,json.dumps(item),os.getlogin(),outcome)).lastrowid
                saved = control.latest(db,target)
                if saved[0] != uid or json.loads(saved[1]) != item:
                    raise ValueError("Override verification failed. Transaction rolled back.")
                receipts.append(dict(id=uid,target=target,outcome=outcome,fingerprint=fingerprint))
        return dict(receipts=receipts,fingerprint=fingerprint) if "changes" in plan else receipts[0]
    finally:
        control.LOCK.release()
