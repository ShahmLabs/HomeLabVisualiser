"""Versioned, non-secret Compose overrides. Never run lifecycle commands."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import time

import control
import maintenance
from discovery import DOCKER
from environment import ROOTS, OVERRIDES, PREFERENCES, preferences
from network import read_config
from settings import sign


def bindings(rows):
    policy = maintenance.policy()
    targets = {}
    for row in rows:
        project, service = row[6:8]
        if not (re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,99}", project or "") and
                re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", service or "")):
            continue
        target = f"compose/{project}/{service}"
        if target in targets:
            targets[target] = None
            continue
        targets[target] = row
    result = {}
    for target, row in targets.items():
        if not row or not row[15] or row[4] != "running":
            continue
        values = preferences(row[12],row[18])
        if not values:
            continue
        paths = [Path(p) for p in row[15].split(",")]
        if len(paths) > 12:
            continue
        hashes = []
        for index, path in enumerate(paths):
            roots = ROOTS + OVERRIDES if index else ROOTS
            if (".." in path.parts or ":" in str(path)[2:] or path.suffix.lower() not in (".yaml",".yml",".json")
                    or not any(path.is_relative_to(root) for root in roots)):
                break
            try:
                hashes.append(read_config(path)[1])
            except (OSError, ValueError):
                break
        else:
            source = json.dumps([row[0],row[2],row[15],hashes,values,policy["digest"],policy["baseline"]],sort_keys=True)
            result[target] = dict(uid="container:"+row[0], observed=values,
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


def registry(db, rows):
    current = bindings(rows)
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
    return current


def change(draft, services):
    target, after = draft.get("target"), draft.get("values")
    if not isinstance(target,str) or not isinstance(after,dict):
        raise ValueError("Choose a single Compose service and its desired settings")
    current = services.get(target)
    if (not current or not current.get("uid") or current["source"] != draft.get("source")
            or current.get("version",0) != draft.get("version")):
        raise ValueError("Compose identity or configuration changed. Reopen Environment.")
    if any(k not in current["observed"] or v not in PREFERENCES[k] for k,v in after.items()):
        raise ValueError("Only recognized settings for this service may be staged")
    before = current.get("desired",{})
    if after == before and not (after and current.get("sourceChanged")):
        raise ValueError("No staging change to review")
    validate_override(target,after)
    return dict(target=target, scope="compose", uid=current["uid"], source=current["source"],
                policy=current["policy"],baseline=current["baseline"],
                version=current.get("version",0), observed=current["observed"], before=before,
                after=after)


def preview(db, draft, docker):
    if "changes" in draft:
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
        for item in changes:
            validate_override(item["target"],item["after"])
        services = bindings(docker())
        receipts = []
        with db:
            db.execute("BEGIN IMMEDIATE")
            now = time.time()
            for item in changes:
                target = item["target"]
                current = services.get(target)
                last = control.latest(db,target)
                if (not current or current["source"] != item["source"] or plan["expires"] <= now
                        or (last[0] if last else 0) != item["version"]):
                    raise ValueError("Stale or expired Compose plan")
                key = fingerprint
                if "changes" in plan:
                    item = dict(item,batch=fingerprint,expires=plan["expires"])
                    key = sign({"batch":fingerprint,"target":target})
                outcome = "Staged" if item["after"] else "Cleared"
                uid = db.execute("""INSERT INTO control_changes(target,approved,finished,fingerprint,plan,actor,outcome)
                    VALUES(?,?,?,?,?,?,?)""",(target,now,now,key,json.dumps(item),os.getlogin(),outcome)).lastrowid
                saved = control.latest(db,target)
                if saved[0] != uid or json.loads(saved[1]) != item:
                    raise ValueError("Override verification failed. Transaction rolled back.")
                receipts.append(dict(id=uid,target=target,outcome=outcome,fingerprint=fingerprint))
        return dict(receipts=receipts,fingerprint=fingerprint) if "changes" in plan else receipts[0]
    finally:
        control.LOCK.release()
