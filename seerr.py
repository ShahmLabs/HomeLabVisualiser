"""Seerr discovery preferences and a versioned, Windows-user scoped connection."""
import http.client
import json
import os
import re
import secrets
import time

import control
import settings

VERSION = "3.5.2"
TARGET = "connection/seerr"
FIELDS = {key:(True,False) for key in ("hideAvailable","hideRequested")}
# One pending, encrypted import. A new preview supersedes it.
pending = None


def endpoint(rows):
    matches = [r for r in rows if r[1] == "/seerr"]
    if len(matches) != 1:
        raise ValueError("Expected one Seerr container")
    row = matches[0]
    mounts = [m for m in row[11] if m["Destination"] == "/app/config"]
    ports = row[10].get("5055/tcp") or []
    if (row[4] != "running" or not re.fullmatch(r"ghcr\.io/seerr-team/seerr(?::[\w.-]+|@sha256:[a-f0-9]{64})",row[3])
            or len(mounts) != 1 or mounts[0]["Type"] != "volume" or mounts[0].get("Name") != "local-seerr-data"
            or len(ports) != 1 or ports[0]["HostIp"] != "127.0.0.1"):
        raise ValueError("Seerr container, volume or loopback mapping changed")
    return dict(uid="container:"+row[0],image=row[2],port=int(ports[0]["HostPort"]),api=1)


def request(binding, resource, token=None, changes=None):
    conn = http.client.HTTPConnection("127.0.0.1",binding["port"],timeout=3)
    try:
        headers = {"Accept":"application/json"}
        if token:
            headers["X-Api-Key"] = token
        body = None
        if changes is not None:
            if not token or resource != "settings/main" or not changes or any(
                    k not in FIELDS or type(v) is not bool for k,v in changes.items()):
                raise ValueError
            body = json.dumps(changes).encode()
            headers["Content-Type"] = "application/json"
        conn.request("POST" if body else "GET", "/api/v1/"+resource,body,headers)
        reply = conn.getresponse()
        if reply.status != 200 or reply.headers.get_content_type() != "application/json":
            raise ValueError
        raw = reply.read(131073)
        if len(raw) > 131072:
            raise ValueError
        return json.loads(raw)
    finally:
        conn.close()


def public(rows):
    binding = endpoint(rows)
    status = request(binding,"status?checkUpdateAvailable=false")
    config = request(binding,"settings/public")
    if (status.get("version") != VERSION or status.get("restartRequired") is True
            or config.get("initialized") is not True or any(type(config.get(k)) is not bool for k in FIELDS)):
        raise ValueError("Unsupported Seerr version or state")
    if type(config.get("hideBlocklisted")) is not bool:
        raise ValueError("Unexpected public settings")
    return binding, {k:config[k] for k in (*FIELDS,"hideBlocklisted")}


def connection(db, binding=None):
    row = db.execute("SELECT version,deadline,binding FROM connections WHERE target=?",(TARGET,)).fetchone()
    if not row or not row[1]:
        return dict(version=row[0] if row else 0,state="Disconnected")
    version,deadline,source = row
    state = ("Expired" if time.time() >= deadline else "Offline" if not binding else
             "Binding changed" if json.loads(source) != binding else "Configured")
    return dict(version=version,deadline=deadline,state=state)


def open_key(sealed,version,deadline,binding):
    data = json.loads(control.protect_token(sealed, decrypt=True))
    key = data.pop("key")
    if (data != dict(target=TARGET,version=version,deadline=deadline,binding=binding)
            or time.time() >= deadline or not re.fullmatch(r"[!-~]{16,256}",key)):
        raise ValueError
    return key


def authenticate(binding, values, key):
    main = request(binding,"settings/main",key)
    if not secrets.compare_digest(main.get("apiKey",""),key) or any(main.get(k) is not v for k,v in values.items()):
        raise ValueError


def authorize(db, binding, values, docker):
    revision,deadline,sealed = db.execute(
        "SELECT version,deadline,sealed FROM connections WHERE target=?",(TARGET,)).fetchone()
    key = open_key(sealed,revision,deadline,binding)
    if endpoint(docker()) != binding:
        raise ValueError
    authenticate(binding,values,key)
    return key


def preview(db, draft, docker):
    global pending
    action = draft.get("action")
    current = connection(db)
    version = current["version"]
    if draft.get("version") != version or action not in ("connect","disconnect"):
        raise ValueError("Refresh the Seerr connection before previewing")
    plan = dict(target=TARGET,scope="connection",version=version,action=action,nonce=secrets.token_hex(12),
                before="Key v"+str(version) if current.get("deadline") else "Disconnected",
                after="Disconnected",expires=int(time.time())+300)
    sealed = None
    if action == "connect":
        key,days = draft.get("key"),draft.get("days")
        if not isinstance(key,str) or not re.fullmatch(r"[!-~]{16,256}",key):
            raise ValueError("Enter a Seerr API key without spaces")
        if type(days) is not int or not 1 <= days <= 365:
            raise ValueError("Choose a lifetime of 1 to 365 days")
        try:
            binding,_ = public(docker())
            deadline = int(time.time()) + days*86400
            plan.update(binding=binding,deadline=deadline,after="Key v"+str(version+1))
            sealed = control.protect_token(json.dumps(dict(target=TARGET,version=version+1,
                                                           deadline=deadline,binding=binding,key=key)))
            plan["candidate"] = settings.sign([plan["nonce"],sealed])
        except Exception:
            raise ValueError("Seerr binding or Windows protection unavailable") from None
    elif not current.get("deadline"):
        raise ValueError("No stored Seerr key")
    fingerprint = settings.sign({"connection":plan})
    pending = (fingerprint,sealed)
    return dict(plan=plan,fingerprint=fingerprint)


def apply(db,approval,docker):
    global pending
    plan,fingerprint = approval.get("plan"),approval.get("fingerprint")
    if not isinstance(plan,dict) or fingerprint != settings.sign({"connection":plan}):
        raise ValueError("Invalid Seerr connection approval")
    if not control.LOCK.acquire(blocking=False):
        raise ValueError("Another change is in progress")
    try:
        candidate = pending
        if (not candidate or candidate[0] != fingerprint or plan["expires"] <= time.time()
                or plan["version"] != connection(db)["version"]):
            raise ValueError("Expired or superseded connection preview")
        pending = None
        sealed = candidate[1]
        version = plan["version"]+1
        if plan["action"] == "connect":
            try:
                if plan["candidate"] != settings.sign([plan["nonce"],sealed]):
                    raise ValueError
                key = open_key(sealed,version,plan["deadline"],plan["binding"])
                binding,values = public(docker())
                if binding != plan["binding"]:
                    raise ValueError
                if plan["expires"] <= time.time():
                    raise ValueError
                authenticate(binding,values,key)
            except Exception:
                raise ValueError("Seerr could not verify the key and binding. Connection unchanged.") from None
        with db:
            db.execute("BEGIN IMMEDIATE")
            now = time.time()
            if plan["expires"] <= now or connection(db)["version"] != plan["version"]:
                raise ValueError("Expired or stale connection plan")
            db.execute("INSERT OR REPLACE INTO connections VALUES(?,?,?,?,?)",
                       (TARGET,version,plan.get("deadline"),json.dumps(plan.get("binding")),sealed))
            if db.execute("SELECT version,sealed FROM connections WHERE target=?",(TARGET,)).fetchone() != (version,sealed):
                raise ValueError("Connection readback failed")
            change = db.execute("""INSERT INTO control_changes(target,approved,finished,fingerprint,plan,actor,outcome)
                    VALUES(?,?,?,?,?,?,'Verified')""",(TARGET,now,now,fingerprint,json.dumps(plan),os.getlogin())).lastrowid
        return dict(id=change,outcome="Verified",fingerprint=fingerprint)
    finally:
        control.LOCK.release()
