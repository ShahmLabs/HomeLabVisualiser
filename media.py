"""Native media UI settings. Only local, verified Docker publications are eligible."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import time
import xml.etree.ElementTree as XML

import control
import seerr
import settings

# Internal port, API version, installed version whose UI schema has been reviewed.
APPS = {
    "sonarr": (8989, 3, "4.0.20.3014"), "radarr": (7878, 3, "7.0.3.10918"),
    "lidarr": (8686, 1, "3.1.6.5079"), "prowlarr": (9696, 1, "3.1.0.5799"),
}
FIELDS = {
    "theme": ("auto", "dark", "light"), "firstDayOfWeek": tuple(range(7)),
    "showRelativeDates": (True, False), "enableColorImpairedMode": (True, False),
}
CONFIG = Path("D:/Docker/Volumes")


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def validate(values, fields=FIELDS):
    if not isinstance(values, dict) or values.keys() != fields.keys():
        raise ValueError("Expected only the supported display preferences")
    for key, choices in fields.items():
        if type(values[key]) is not type(choices[0]) or values[key] not in choices:
            raise ValueError("Unsupported display preference")
    return values


def endpoint(app, rows):
    internal, api, _ = APPS[app]
    matches = [row for row in rows if row[1] == "/local-" + app]
    if len(matches) != 1:
        raise ValueError("Container not uniquely identified")
    row = matches[0]
    mounts = [m for m in row[11] if m["Destination"] == "/config"]
    if (row[4] != "running" or not re.fullmatch(r"lscr\.io/linuxserver/"+app+r"(?::[\w.-]+|@sha256:[a-f0-9]{64})",row[3])
            or len(mounts) != 1 or mounts[0]["Type"] != "bind" or Path(mounts[0]["Source"]) != CONFIG/app):
        raise ValueError("Unsupported image, state or configuration mount")
    bindings = row[10].get(f"{internal}/tcp") or []
    if len(bindings) != 1 or bindings[0]["HostIp"] != "127.0.0.1":
        raise ValueError("Expected one IPv4 loopback publication")
    return dict(uid="container:"+row[0], image=row[2], port=int(bindings[0]["HostPort"]), api=api)


def credential(app):
    path = CONFIG/app/"config.xml"
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("Unexpected application configuration")
    with path.open("rb") as handle:
        raw = handle.read(65537)
    if len(raw) > 65536 or b"<!DOCTYPE" in raw.upper():
        raise ValueError("Unsupported application configuration")
    token = XML.fromstring(raw).findtext("ApiKey", "")
    if not re.fullmatch("[a-fA-F0-9]{32}", token):
        raise ValueError("Application credential unavailable")
    return token


def request(app, binding, resource, body=None):
    # Neither the destination nor the request path comes from a browser or model.
    connection = http.client.HTTPConnection("127.0.0.1",binding["port"],timeout=3)
    try:
        headers = {"X-Api-Key":credential(app), "Accept":"application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        connection.request("GET" if body is None else "PUT", f"/api/v{binding['api']}/{resource}",
                           json.dumps(body).encode() if body is not None else None, headers)
        response = connection.getresponse()
        if response.status != 200 or response.headers.get_content_type() != "application/json":
            raise ValueError("Application refused request")
        raw = response.read(131073)
        if len(raw) > 131072:
            raise ValueError("Application response over size limit")
        return json.loads(raw)
    finally:
        connection.close()


def read(app, rows, details=False):
    binding = endpoint(app, rows)
    status = request(app,binding,"system/status")
    version = status["version"]
    if (status["appName"].lower() != app or status["isDocker"] is not True
            or not re.fullmatch(r"\d{1,5}(?:\.\d{1,6}){2,3}", version)):
        raise ValueError("Application identity mismatch")
    config = request(app,binding,"config/ui")
    values = validate({key:config[key] for key in FIELDS})
    expected = {"id","uiLanguage","longDateFormat","shortDateFormat","timeFormat","calendarWeekColumnHeader",*FIELDS}
    if app == "radarr":
        expected.update(("movieRuntimeFormat","movieInfoLanguage"))
    if app == "lidarr":
        expected.update(f"expand{kind}ByDefault" for kind in ("Album","Single","EP","Broadcast","Other"))
    supported = (version == APPS[app][2] and config.keys() == expected and
                 type(config["id"]) is int and config["id"] == 1 and
                 all(type(v) in (str,int,bool) and len(str(v)) <= 100 for v in config.values()))
    row = dict(app=app, version=version, binding=binding, values=values, supported=supported,
               observed=time.time(), source=digest([binding,version,config]))
    if details:
        try:
            health = request(app,binding,"health")
            if isinstance(health,list):
                row["reports"] = len(health)
            if app != "prowlarr":
                queue = request(app,binding,"queue/status")
                if type(queue.get("totalCount")) is int:
                    row["queued"] = queue["totalCount"]
                    row["queueWarning"] = any(queue.get(k) is True for k in
                                              ("warnings","errors","unknownErrors","unknownWarnings"))
        except Exception:
            pass
    return row, config


def seerr_row(db,rows):
    binding,config = seerr.public(rows)
    connection = seerr.connection(db,binding)
    return dict(app="seerr", version=seerr.VERSION, binding=binding, connection=connection,
                values={k:config[k] for k in seerr.FIELDS}, hideBlocklisted=config["hideBlocklisted"],
                supported=connection["state"] == "Configured", observed=time.time(),
                source=digest([binding,seerr.VERSION,config,connection])), config


def registry(db, rows):
    def inspect(app):
        try:
            return read(app, rows, details=True)[0]
        except Exception:
            return dict(app=app, unavailable=True)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(inspect, APPS))
    try:
        results.append(seerr_row(db,rows)[0])
    except Exception:
        results.append(dict(app="seerr", unavailable=True, connection=seerr.connection(db)))
    for row in results:
        if row.get("unavailable"):
            continue
        target = "media/" + row["app"]
        last = control.latest(db,target)
        row["revision"] = last[0] if last else 0
        if last:
            row["outcome"] = last[2]
            if last[2] == "Verified":
                row["restore"] = json.loads(last[1])["before"]
        desired = db.execute("""SELECT plan FROM control_changes WHERE target=?
            AND outcome IN ('Verified','Adopted','External') ORDER BY id DESC LIMIT 1""",(target,)).fetchone()
        if desired:
            saved = json.loads(desired[0])
            if saved["action"] != "external":
                row.update(desired=saved["after"], drift=saved["after"] != row["values"])
    return dict(apps=results)


def verified_read(db, app, docker):
    try:
        row, config = seerr_row(db,docker()) if app == "seerr" else read(app,docker())
        if not row["supported"]:
            raise ValueError
        if app == "seerr":
            seerr.authorize(db,row["binding"],config,docker)
        return row, config
    except Exception:
        raise ValueError("Application unavailable or version, identity or schema unsupported") from None


def preview(db, draft, docker):
    app, action = draft.get("app"), draft.get("action")
    if not isinstance(app,str) or (app not in APPS and app != "seerr") or action not in ("set","adopt","external"):
        raise ValueError("Select a supported application and action")
    target = "media/"+app
    current, config = verified_read(db,app,docker)
    last = control.latest(db,target)
    revision = last[0] if last else 0
    if current["source"] != draft.get("source") or revision != draft.get("revision"):
        raise ValueError("Application or settings changed. Refresh and review again.")
    control.check_recovery(last, action)
    before = current["values"]
    fields = seerr.FIELDS if app == "seerr" else FIELDS
    after = validate(draft.get("values"),fields) if action == "set" else before
    if action == "set" and before == after:
        raise ValueError("No display change to preview")
    if app == "seerr" and current["connection"]["deadline"] <= time.time()+420:
        raise ValueError("Refresh the Seerr connection before planning changes")
    plan = dict(target=target, scope="media", app=app, action=action, revision=revision,
                before=before, after=after, source=current["source"], version=current["version"],
                path="/api/v1/settings/main" if app == "seerr" else f"/api/v{current['binding']['api']}/config/ui/{config['id']}",
                expires=int(time.time())+300, nonce=secrets.token_hex(12))
    return dict(plan=plan, fingerprint=settings.sign({"media":plan}))


def write(db,app,binding,before,after,docker,expires=None):
    if app == "seerr":
        key = seerr.authorize(db,binding,before,docker)
        changes = {k:after[k] for k in seerr.FIELDS if before[k] != after[k]}
        if expires and expires <= time.time():
            raise ValueError
        seerr.request(binding,"settings/main",key,changes)
    else:
        request(app,binding,"config/ui/1",after)


def apply(db, approval, docker):
    plan, fingerprint = approval.get("plan"), approval.get("fingerprint")
    if not isinstance(plan,dict) or fingerprint != settings.sign({"media":plan}):
        raise ValueError("Invalid application approval")
    if not control.LOCK.acquire(blocking=False):
        raise ValueError("A change is already in progress")
    try:
        app = plan["app"]
        current, config = verified_read(db,app,docker)
        with db:
            db.execute("BEGIN IMMEDIATE")
            last = control.latest(db,plan["target"])
            if ((last[0] if last else 0) != plan["revision"] or current["source"] != plan["source"]
                    or plan["expires"] <= time.time()):
                raise ValueError("Stale or expired application plan")
            change = db.execute("""INSERT INTO control_changes(target,approved,fingerprint,plan,actor,outcome)
                VALUES(?,?,?,?,?,'Pending')""",(plan["target"],time.time(),fingerprint,json.dumps(plan),
                                               os.getlogin())).lastrowid
        outcome = {"adopt":"Adopted","external":"External"}.get(plan["action"])
        if not outcome:
            binding = current["binding"]
            desired = {**config, **plan["after"]}
            outcome = "Recovery required"
            try:
                if verified_read(db,app,docker)[0]["source"] != plan["source"] or plan["expires"] <= time.time():
                    raise ValueError
                write(db,app,binding,config,desired,docker,plan["expires"])
                new, actual = verified_read(db,app,docker)
                if new["binding"] != binding or digest(actual) != digest(desired):
                    raise ValueError
                # Independent UI configuration read plus application response.
                if app != "seerr" and not isinstance(request(app,binding,"health"),list):
                    raise ValueError
                outcome = "Verified"
            except Exception:
                try:
                    now, observed = verified_read(db,app,docker)
                    if now["source"] == plan["source"]:
                        outcome = "Unchanged"
                    elif now["binding"] == binding and digest(observed) == digest(desired):
                        write(db,app,binding,observed,config,docker)
                        if verified_read(db,app,docker)[0]["source"] == plan["source"]:
                            outcome = "Rolled back"
                except Exception:
                    pass
                control.finish(db,change,outcome)
                raise ValueError(f"Application change not verified. Receipt {change} · {outcome}") from None
        control.finish(db,change,outcome)
        return dict(id=change,outcome=outcome,fingerprint=fingerprint)
    finally:
        control.LOCK.release()
