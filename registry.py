"""On-demand index of the typed preferences exposed by the local adapters."""
from concurrent.futures import ThreadPoolExecutor
import json
import subprocess
import time

import compose
import control
from environment import PREFERENCES
import media
import qbittorrent
import seerr
import settings


def read(db, docker, snapshot):
    rows, editors, missing = [], {}, []

    def field(adapter, target, key, owner, scope, source, impact, editor, **values):
        row = dict(adapter=adapter, target=target, key=key, owner=owner, scope=scope,
                   source=source, impact=impact, observedAt=time.time(), **values)
        if editor is None:
            row["access"] = "Read only"
        elif target not in editors:
            # Carry only data used by the matching preview form. Exclude connection and job records.
            keys = {
                "settings": ("values","schema","previous","revision"),
                "compose": ("uid","version","source","observed","policy","baseline","previous","sourceChanged"),
                "windows": ("version","target","scope","user","machine","choices"),
                "startup": ("version","target","binding","enabled","idle","sourceChanged"),
                "media": ("app","section","supported","source","revision","values"),
            }[adapter]
            editors[target] = {k:editor[k] for k in (*keys,"outcome","desired","restore") if k in editor}
        rows.append(row)
        return row

    config = settings.read(db)
    config["schema"] = settings.SCHEMA
    for key, rule in settings.SCHEMA.items():
        value = config["values"][key]
        current = (snapshot.get("effective") or {}).get(key)
        ready = not snapshot.get("collectorError") and config["revision"] == snapshot.get("revision") and current == value
        row = field("settings","monitoring",key,"Visualizer","Monitoring","inventory.sqlite",
                    "Collector reload",config,stored=value,desired=value,status="Current" if ready else "Awaiting scan",**rule)
        if current is not None:
            row["effective"] = current

    with ThreadPoolExecutor(max_workers=1) as pool:
        tasks = pool.submit(control.startup_state)
        try:
            windows = control.registry(db)["rows"]
        except OSError:
            windows = []
            missing.append("Windows")
        for item in windows:
            scope = item["scope"]
            valid = all(item[s] != control.UNKNOWN for s in ("user","machine","effective"))
            overridden = scope == "machine" and item["user"] is not None
            row = field("windows",item["target"],item["key"],"Windows",scope.title(),
                        ("HKCU" if scope == "user" else "HKLM") + "\\" + control.SCOPES[scope][1],
                        "New processes only",item if valid else None,stored=item[scope],effective=item["effective"],
                        process=item["process"],label=item["label"],choices=item["choices"],
                        precedence="User overrides machine" if overridden else "User, then machine")
            if not valid:
                row["status"] = "Unverified"
        try:
            containers = docker()
        except (OSError, subprocess.SubprocessError, ValueError):
            missing.append("Docker")
            containers = None
        if containers is not None:
            for target,item in sorted(compose.registry(db,containers).items()):
                staged = item.get("desired",{})
                observed = item.get("observed",{})
                for key in sorted(observed.keys() | staged.keys()):
                    if key not in PREFERENCES:
                        continue
                    state = "Unavailable" if key not in observed else "Staged" if key in staged else "No draft"
                    row = field("compose",target,key,target[8:],"Compose",item.get("files",[]),
                                "Local draft only. Deployment requires recreation by the stack owner.",
                                item if key in observed else None,choices=PREFERENCES[key],status=state)
                    if key in observed:
                        row["effective"] = observed[key]
                    if key in staged:
                        row["desired"] = staged[key]
            for app in media.registry(db,containers,docker)["apps"]:
                if app.get("unavailable"):
                    missing.append(app["app"])
                    continue
                for item in [app] + ([app["rss"]] if "rss" in app else []):
                    name = item["app"]
                    rss = item.get("section") == "rss"
                    target = "media/"+name+("/rss" if rss else "")
                    version = item["binding"]["api"]
                    source = f"/api/v{version}/config/" + ("indexer" if rss else "ui")
                    rules = media.RSS_FIELDS if rss else media.FIELDS
                    if name == "seerr":
                        source, rules = "/api/v1/settings/public", seerr.FIELDS
                    if name == "qbittorrent":
                        source, rules = str(qbittorrent.FILE), qbittorrent.FIELDS
                    stored = item.get("stored",item.get("values",{}))
                    for key in sorted(stored.keys() | item.get("values",{}).keys()):
                        if key not in rules and not (name == "qbittorrent" and key in ("downloads","uploads","active","queue")):
                            continue
                        edit = item["supported"] and key in rules
                        row = field("media",target,key,name,"RSS" if rss else "Application",source,
                                    "Indexer schedule" if rss else "All transfers" if name=="qbittorrent" else "All users",
                                    item if edit else None,**({"stored":stored[key]} if key in stored else {}))
                        row["observedAt"] = item["observed"]
                        if key in rules:
                            if rss or name=="qbittorrent":
                                row.update(min=rules[key][0],max=rules[key][-1])
                            else:
                                row["choices"] = rules[key]
                        if rss:
                            row["effective"] = item["effective"]
                        elif name=="qbittorrent" and key in item.get("values",{}):
                            row["effective"] = item["values"][key]
                            row["runtimeSource"] = "/api/v2/transfer/getSpeedLimits"
                        if item.get("unverified"):
                            row["status"] = "Unverified"
                        elif "effective" in row and "stored" in row and row["effective"] != row["stored"]:
                            row["status"] = "Mismatch"
        try:
            state = control.startup_registry(db,tasks.result())
        except (OSError,ValueError):
            state = dict(rows=[],broker=False)
            missing.append("Startup")
        for item in state["rows"]:
            available = not item.get("unavailable")
            row = field("startup",item["target"],"enabled",item["title"],"Sign-in",item.get("name","Task Scheduler"),
                        "Next sign-in",item if available else None,choices=[True,False],
                        **({"stored":item["enabled"]} if available else {"status":"Unavailable"}))
            if available and not item["idle"]:
                row["busy"] = True

    history = {}
    for row in rows:
        adapter, target = row["adapter"],row["target"]
        editor = editors.get(target,{})
        if "desired" in editor and adapter != "compose" and "access" not in row:
            desired = editor["desired"]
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
        row["review"] = row["status"] in ("Drift","Pending","Recovery required","Source changed",
                                         "Mismatch","Unavailable","Unverified","Awaiting scan")
        if adapter == "settings":
            if config.get("approved"):
                row.update(lastApplied=row["stored"],appliedAt=config["approved"])
        elif adapter != "compose":
            if target not in history:
                history[target] = db.execute("""SELECT plan,finished FROM control_changes WHERE target=? AND outcome='Verified'
                                                ORDER BY id DESC LIMIT 1""",(target,)).fetchone()
            last = history[target]
            if last:
                applied = json.loads(last[0])["after"]
                if adapter != "media" or row["key"] in applied:
                    row.update(lastApplied=applied[row["key"]] if adapter=="media" else applied,appliedAt=last[1])
        row["access"] = ("Read only" if "access" in row or row["status"] in ("Unavailable","Pending") else
                         "Draft" if adapter=="compose" else "Adopt only" if row["status"]=="Recovery required" else
                         "Tracking only" if row.get("busy") or row["status"]=="Source changed" or
                         (adapter=="startup" or row["scope"]=="Machine") and not state["broker"]
                         else "Edit")
    return dict(rows=rows,editors=editors,missing=missing,broker=state["broker"])
