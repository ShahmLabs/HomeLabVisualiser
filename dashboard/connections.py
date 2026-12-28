"""Summary: Application-bound API keys protected by Windows DPAPI.
Description: Verify connection identity and handle per-application authorizations.
Name: connections.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Application
Trigger: Collector import
Parameters: No CLI. Use the typed arguments of the requested operation.
Dependencies: Python and json, os, re, secrets, time, control, settings, seerr
Permissions: Collector user with access to dPAPI-protected connection records
Inputs: DPAPI-protected connection records
Outputs: Connection status and authorization results
Logging: Collector diagnostics and caller error handling
ExitCodes: Library functions return values or raise exceptions
SideEffects: Can update protected connection records
Recovery: Reconnect under the same Windows account
Example: Import connections from the visualiser runtime
"""
import json
import os
import re
import secrets
import time

import control
import settings
import seerr

pending = {}


def connection(db,adapter, binding=None):
    row = db.execute("SELECT version,deadline,binding FROM connections WHERE target=?",(adapter.TARGET,)).fetchone()
    if not row or not row[1]:
        return dict(version=row[0] if row else 0,state="Disconnected")
    version,deadline,source = row
    stored = json.loads(source)
    local = adapter is seerr and stored.pop("containerKey",False)
    permanent = deadline==-1
    state = ("Expired" if not permanent and time.time() >= deadline else "Offline" if not binding else
             "Binding changed" if stored != binding else "Configured")
    info = dict(version=version,deadline=deadline,state=state,noExpiry=permanent)
    if local:
        info["containerKey"] = True
    changes = db.execute("""SELECT finished,json_extract(plan,'$.action') FROM control_changes
        WHERE target=? AND outcome='Verified' AND json_extract(plan,'$.scope')='connection'
        ORDER BY id DESC""",(adapter.TARGET,))
    for finished,action in changes:
        info.setdefault("changedAt",finished)
        if action=="disconnect":
            break
        if action in ("connect","relink","local"):
            info["linkedAt"] = finished
            break
    return info


def open_key(adapter,sealed,version,deadline,binding):
    data = json.loads(control.protect_token(sealed, decrypt=True))
    key = data.pop("key")
    local = adapter is seerr and isinstance(key,dict) and set(key)=={"nonce","proof"} and all(
        isinstance(key[k],str) and re.fullmatch(pattern,key[k]) for k,pattern in (("nonce","[a-f0-9]{32}"),("proof","[a-f0-9]{64}")))
    if (data != dict(target=adapter.TARGET,version=version,deadline=deadline,binding=binding)
            or deadline!=-1 and time.time() >= deadline or not local and not re.fullmatch(adapter.KEY_PATTERN,key)):
        raise ValueError
    return key


def verified_key(db,adapter,binding,docker):
    revision,deadline,sealed = db.execute(
        "SELECT version,deadline,sealed FROM connections WHERE target=?",(adapter.TARGET,)).fetchone()
    key = open_key(adapter,sealed,revision,deadline,binding)
    if adapter.endpoint(docker()) != binding:
        raise ValueError
    return key


def authorize(db,adapter,binding,values,docker):
    key = verified_key(db,adapter,binding,docker)
    return key,adapter.authenticate(binding,values,key)


def preview(db,adapter,draft,docker):
    action = draft.get("action")
    current = connection(db,adapter)
    version = current["version"]
    if action in ("local","relink") and (adapter is not seerr or set(draft)!={"action","version","days"}
            or (current.get("deadline") if action=="local" else not current.get("containerKey"))):
        raise ValueError("Check the current Seerr container reference before linking.")
    if type(draft.get("version")) is not int or draft["version"]!=version or action not in ("connect","disconnect","renew","limit","local","relink"):
        raise ValueError("Refresh the application connection before previewing")
    plan = dict(target=adapter.TARGET,scope="connection",version=version,action=action,nonce=secrets.token_hex(12),
                before="Key v"+str(version) if current.get("deadline") else "Disconnected",
                after="Disconnected",expires=int(time.time())+300)
    sealed = None
    if current.get("containerKey"):
        plan["before"] = "Container reference"
    if action in ("connect","renew","limit","local","relink"):
        key,days = draft.get("key"),draft.get("days")
        if action=="connect" and (not isinstance(key,str) or not re.fullmatch(adapter.KEY_PATTERN,key)):
            raise ValueError("Enter a valid application API key")
        if type(days) is not int or not 0 <= days <= 365:
            raise ValueError("Choose 1 to 365 days or 0 for no expiry")
        permanent = days==0
        deadline = -1 if permanent else int(time.time()) + days*86400
        if permanent:
            plan["noExpiry"] = True
        if action=="renew" and (set(draft)!={"action","version","days"} or not current.get("deadline")
                or current["deadline"]<=time.time() or not permanent and deadline<=current["deadline"]):
            raise ValueError("Renew a current connection with a later expiry. Lifetime starts today.")
        if action=="limit" and (set(draft)!={"action","version","days"} or permanent or not current.get("deadline")
                or current["deadline"]!=-1 and deadline>=current["deadline"]):
            raise ValueError("Choose a shorter lifetime for an active connection.")
        try:
            binding,values = adapter.public(docker())
            plan.update(binding=binding,deadline=deadline,after="Key v"+str(version+1))
            if action in ("local","relink"):
                if not seerr.local_supported(binding):
                    raise ValueError
                plan.update(containerKey=True,after="Container reference")
                if action=="relink":
                    plan.update(previousDeadline=current["deadline"],before=f"Container reference v{version}",
                                after=f"Container reference v{version+1}")
            elif action in ("renew","limit"):
                if current.get("containerKey"):
                    plan.update(containerKey=True,after="Container reference")
                if connection(db,adapter,binding)["state"]!="Configured":
                    raise ValueError
                plan["previousDeadline"] = current["deadline"]
                if current["deadline"]!=-1:
                    plan["expires"] = min(plan["expires"],current["deadline"])
            else:
                if current.get("deadline"):
                    adapter.authenticate(binding,values,key)
                    plan.update(replacement=True,previousDeadline=current["deadline"])
                sealed = control.protect_token(json.dumps(dict(target=adapter.TARGET,version=version+1,
                                                               deadline=deadline,binding=binding,key=key)))
                plan["candidate"] = settings.sign([plan["nonce"],sealed])
        except Exception:
            raise ValueError("Could not verify the application, replacement key or Windows protection. Saved access is unchanged.") from None
    elif not current.get("deadline"):
        raise ValueError("No stored application key")
    fingerprint = settings.sign({"connection":plan})
    pending[adapter.TARGET] = (fingerprint,sealed)
    return dict(plan=plan,fingerprint=fingerprint)


def apply(db,adapter,approval,docker):
    plan,fingerprint = approval.get("plan"),approval.get("fingerprint")
    if not isinstance(plan,dict) or plan.get("target") != adapter.TARGET or fingerprint != settings.sign({"connection":plan}):
        raise ValueError("Invalid application connection approval")
    if not control.LOCK.acquire(blocking=False):
        raise ValueError("Another change is in progress")
    try:
        candidate = pending.get(adapter.TARGET)
        if (not candidate or candidate[0] != fingerprint or plan["expires"] <= time.time()
                or plan["version"] != connection(db,adapter)["version"]):
            raise ValueError("Expired or superseded connection preview")
        del pending[adapter.TARGET]
        sealed = candidate[1]
        version = plan["version"]+1
        if plan["action"] in ("connect","renew","limit","local","relink"):
            try:
                if plan["action"] in ("local","relink"):
                    binding,values = adapter.public(docker())
                    if adapter is not seerr or binding!=plan["binding"] or plan["expires"]<=time.time():
                        raise ValueError
                    key = seerr.local_request(binding,values)
                elif plan["action"] in ("renew","limit"):
                    original, = db.execute("SELECT sealed FROM connections WHERE target=? AND version=? AND deadline=?",
                        (adapter.TARGET,plan["version"],plan["previousDeadline"])).fetchone()
                    key = open_key(adapter,original,plan["version"],plan["previousDeadline"],plan["binding"])
                if plan["action"] in ("local","relink","renew","limit"):
                    sealed = control.protect_token(json.dumps(dict(target=adapter.TARGET,version=version,
                        deadline=plan["deadline"],binding=plan["binding"],key=key)))
                elif plan["candidate"] != settings.sign([plan["nonce"],sealed]):
                    raise ValueError
                key = open_key(adapter,sealed,version,plan["deadline"],plan["binding"])
                binding,values = adapter.public(docker())
                if binding != plan["binding"]:
                    raise ValueError
                if plan["expires"] <= time.time():
                    raise ValueError
                adapter.authenticate(binding,values,key)
            except Exception:
                raise ValueError("Application could not verify the key and binding. Connection unchanged.") from None
        with db:
            db.execute("BEGIN IMMEDIATE")
            now = time.time()
            if plan["expires"] <= now or connection(db,adapter)["version"] != plan["version"]:
                raise ValueError("Expired or stale connection plan")
            source = plan.get("binding")
            if plan.get("containerKey"):
                source = dict(source,containerKey=True)
            db.execute("INSERT OR REPLACE INTO connections VALUES(?,?,?,?,?)",
                       (adapter.TARGET,version,plan.get("deadline"),json.dumps(source),sealed))
            if db.execute("SELECT version,sealed FROM connections WHERE target=?",(adapter.TARGET,)).fetchone() != (version,sealed):
                raise ValueError("Connection readback failed")
            change = db.execute("""INSERT INTO control_changes(target,approved,finished,fingerprint,plan,actor,outcome)
                    VALUES(?,?,?,?,?,?,'Verified')""",(adapter.TARGET,now,now,fingerprint,json.dumps(plan),os.getlogin())).lastrowid
        return dict(id=change,outcome="Verified",fingerprint=fingerprint)
    finally:
        control.LOCK.release()
