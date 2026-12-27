"""Summary: Native media preferences and verified application configuration.
Description: Verify service identity and apply reviewed media settings.
Name: media.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Application
Trigger: Collector import
Parameters: No CLI. Use the typed arguments of the requested operation.
Dependencies: Python and collections, concurrent, datetime, pathlib, network, probe, hashlib, http, json, os, re, secrets, time, xml, connections, control, maintenance, qbittorrent, seerr, settings
Permissions: Collector user with access to media configuration and backup references
Inputs: Media configuration and backup references
Outputs: Settings previews and verification results
Logging: Collector diagnostics and caller error handling
ExitCodes: Library functions return values or raise exceptions
SideEffects: Can update application configuration
Recovery: Use the verified pre-change backup for the affected service
Example: Import media from the visualiser runtime
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import time
import xml.etree.ElementTree as XML

import connections
import control
import maintenance
from network import read_config
from probe import run
import qbittorrent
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
FORMATS = {
    "timeFormat": ("h(:mm)a","HH:mm"),
    "shortDateFormat": ("MMM D YYYY","DD MMM YYYY","MM/D/YYYY","MM/DD/YYYY","DD/MM/YYYY","YYYY-MM-DD"),
    "longDateFormat": ("dddd, MMMM D YYYY","dddd, D MMMM YYYY"),
    "calendarWeekColumnHeader": ("ddd M/D","ddd MM/DD","ddd D/M","ddd DD/MM"),
    "movieRuntimeFormat": ("hoursMinutes","minutes"),
}
CONFIG = Path("D:/Docker/Volumes")
RSS_APPS = ("sonarr","radarr","lidarr")
RSS_FIELDS = {"rssSyncInterval": tuple(range(10,121))}
RETRY_FIELDS = {"autoRedownloadFailed":(True,False),"autoRedownloadFailedFromInteractiveSearch":(True,False)}
IMPORT_FIELDS = {"minimumFreeSpaceWhenImporting": range(1,2**31), "copyUsingHardlinks": (True,False)}
CONFIG_SECTIONS = {"retries":"downloadclient","imports":"mediamanagement"}
INDEXER_FIELDS = {"rss": RSS_FIELDS, "limits": {"minimumAge": range(2**31), "retention": range(2**31),
                                               "maximumSize": range(2**31)}}
RADARR_OPTIONS = {"availabilityDelay":range(-365,366), "preferIndexerFlags":(True,False),
                  "allowHardcodedSubs":(True,False)}
LIDARR_EXPAND = {f"expand{kind}ByDefault":(True,False) for kind in ("Album","Single","EP","Broadcast","Other")}
JELLYFIN_CONFIG = Path("D:/Services/Jellyfin/Data/config/system.xml")
RESUME_FIELDS = {"MinResumePct":range(101),"MaxResumePct":range(101),"MinResumeDurationSeconds":range(86401)}
JELLYFIN_SECTIONS = {"resume":RESUME_FIELDS,
                     "library":{"LibraryMonitorDelay":range(1,86401),"LogFileRetentionDays":range(1,3651),
                                "ActivityLogRetentionDays":range(1,3651)}}
JELLYFIN_FIELDS = tuple(key for fields in JELLYFIN_SECTIONS.values() for key in fields)


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def validate(values, fields=FIELDS):
    if not isinstance(values, dict) or values.keys() != fields.keys():
        raise ValueError("Expected only the supported application settings")
    for key, choices in fields.items():
        if type(values[key]) is not type(choices[0]) or values[key] not in choices:
            raise ValueError("Unsupported application setting")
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
        accepted = response.status == 200 or (body is not None and response.status == 202)
        if not accepted or response.headers.get_content_type() != "application/json":
            raise ValueError("Application refused request")
        limit = 524288 if resource=="indexer" and body is None else 131072
        raw = response.read(limit+1)
        if len(raw) > limit:
            raise ValueError("Application response over size limit")
        return json.loads(raw)
    finally:
        connection.close()


def identity(app,binding):
    status = request(app,binding,"system/status")
    version = status["version"]
    if (status["appName"].lower() != app or status["isDocker"] is not True
            or not re.fullmatch(r"\d{1,5}(?:\.\d{1,6}){2,3}", version)):
        raise ValueError("Application identity mismatch")
    return version


def timestamp(value):
    date = datetime.fromisoformat(value)
    if not date.tzinfo:
        raise ValueError
    return date.timestamp()


def tasks(app,binding):
    result = {}
    rows = request(app,binding,"system/task")
    if not isinstance(rows,list) or len(rows) > 100:
        raise ValueError
    for item in rows:
        name = item["taskName"]
        interval = item["interval"]
        if (not re.fullmatch("[A-Za-z][A-Za-z0-9]{0,63}",name) or name in result or
                type(interval) is not int or not 0 <= interval <= 525600 or type(item["id"]) is not int):
            raise ValueError
        last = timestamp(item["lastExecution"])
        duration = re.fullmatch(r"(\d{2}):([0-5]\d):([0-5]\d(?:\.\d{1,7})?)",item.get("lastDuration") or "")
        seconds = None
        if duration:
            hours,minutes,secs = duration.groups()
            seconds = int(hours)*3600+int(minutes)*60+float(secs)
        result[name] = dict(id=item["id"],interval=interval,last=last,next=timestamp(item["nextExecution"]),
                            seconds=seconds)
    return result


def scheduled_backups(app,binding):
    rows = request(app,binding,"system/backup")
    if not isinstance(rows,list) or len(rows) > 256:
        raise ValueError
    scheduled = []
    for item in rows:
        if item["type"] != "scheduled":
            continue
        if type(item["size"]) is not int or item["size"] < 0:
            raise ValueError
        scheduled.append(dict(time=timestamp(item["time"]),size=item["size"],name=item["name"]))
    return sorted(scheduled,key=lambda row:row["time"],reverse=True)


def rss_settings(app,binding,version,jobs):
    config = request(app,binding,"config/indexer")
    expected = {"id","minimumAge","retention","maximumSize","rssSyncInterval"}
    valid = all(type(config.get(k)) is int for k in expected)
    if app == "radarr":
        expected.update(("preferIndexerFlags","availabilityDelay","allowHardcodedSubs","whitelistedHardcodedSubs"))
        valid = (valid and type(config.get("availabilityDelay")) is int and
                 all(type(config.get(k)) is bool for k in ("preferIndexerFlags","allowHardcodedSubs")) and
                 isinstance(config.get("whitelistedHardcodedSubs"),str) and len(config["whitelistedHardcodedSubs"]) <= 256)
    job = jobs["RssSync"]
    minutes = config["rssSyncInterval"]
    if type(minutes) is not int:
        raise ValueError
    supported = (valid and config.keys() == expected and config["id"] == 1 and version == APPS[app][2]
                 and minutes in RSS_FIELDS["rssSyncInterval"])
    return dict(app=app,section="rss",binding=binding,version=version,values=dict(rssSyncInterval=minutes),
                task=job["id"],effective=job["interval"],observed=time.time(),
                supported=supported and job["interval"] == minutes,
                source=digest([binding,version,config,job["id"],job["interval"]])),config


def retry_settings(app,binding,version):
    config = request(app,binding,"config/downloadclient")
    expected = {"id","downloadClientWorkingFolders","enableCompletedDownloadHandling",*RETRY_FIELDS}
    if app=="radarr":
        expected.add("checkForFinishedDownloadInterval")
        if type(config.get("checkForFinishedDownloadInterval")) is not int:
            raise ValueError
    if (app not in RSS_APPS or version!=APPS[app][2] or config.keys()!=expected
            or type(config["id"]) is not int or config["id"]!=1
            or not isinstance(config["downloadClientWorkingFolders"],str)
            or type(config["enableCompletedDownloadHandling"]) is not bool):
        raise ValueError
    values = validate({k:config[k] for k in RETRY_FIELDS},RETRY_FIELDS)
    return dict(app=app,section="retries",binding=binding,version=version,values=values,supported=True,
                observed=time.time(),source=digest([binding,version,config])),config


def import_settings(app,binding,version):
    config = request(app,binding,"config/mediamanagement")
    expected = {"id","recycleBin","recycleBinCleanupDays","downloadPropersAndRepacks","deleteEmptyFolders",
                "fileDate","rescanAfterRefresh","setPermissionsLinux","chmodFolder","chownGroup",
                "skipFreeSpaceCheckWhenImporting","useScriptImport","scriptImportPath",
                "importExtraFiles","extraFileExtensions","enableMediaInfo",*IMPORT_FIELDS}
    expected.update({
        "sonarr": {"autoUnmonitorPreviouslyDownloadedEpisodes","createEmptySeriesFolders","episodeTitleRequired"},
        "radarr": {"autoUnmonitorPreviouslyDownloadedMovies","createEmptyMovieFolders","autoRenameFolders","pathsDefaultStatic"},
        "lidarr": {"autoUnmonitorPreviouslyDownloadedTracks","createEmptyArtistFolders","watchLibraryForChanges","allowFingerprinting"}
    }[app])
    if (version!=APPS[app][2] or config.keys()!=expected or type(config["id"]) is not int or config["id"]!=1
            or any(type(v) not in (bool,str,int) for v in config.values())):
        raise ValueError
    values = validate({k:config[k] for k in IMPORT_FIELDS},IMPORT_FIELDS)
    return dict(app=app,section="imports",binding=binding,version=version,values=values,
                supported=config["skipFreeSpaceCheckWhenImporting"] is False,
                observed=time.time(),source=digest([binding,version,config])),config


def setting_rules(row):
    section = row.get("section")
    if row["app"]=="qbittorrent":
        return qbittorrent.QUEUE_FIELDS if section=="queue" else qbittorrent.FIELDS
    if section=="imports":
        return IMPORT_FIELDS
    if section=="retries":
        return RETRY_FIELDS
    if section == "limits" and row["app"] == "radarr":
        return {**INDEXER_FIELDS["limits"], **RADARR_OPTIONS}
    if section:
        return INDEXER_FIELDS[section]
    fields = {**FIELDS, **row.get("formats",{})}
    if row["app"] == "lidarr":
        fields.update(LIDARR_EXPAND)
    return fields


def release_limits(rss,config):
    row = {key:rss[key] for key in ("app","binding","version","task","observed","source")}
    row["section"] = "limits"
    rules = setting_rules(row)
    values = {k:config[k] for k,choices in rules.items()
              if type(config.get(k)) is type(choices[0]) and config[k] in choices}
    return dict(row,values=values,supported=rss["supported"] and values.keys()==rules.keys())


def indexer_evidence(app,binding,message):
    prefix = "Indexers unavailable due to failures: "
    if not isinstance(message,str) or not message.startswith(prefix):
        return {}
    result = {}
    try:
        # Only an exact, unambiguous match may cross the API boundary as a local ID.
        indexes = request(app,binding,"indexer")
        matches = [i["id"] for i in indexes if i["name"] and prefix+i["name"]==message]
        if len(matches)!=1 or type(matches[0]) is not int or not 0<matches[0]<2**31:
            return {}
        result["indexerId"] = matches[0]
        if app=="prowlarr":
            statuses = request(app,binding,"indexerstatus")
            if isinstance(statuses,list) and all(type(row["indexerId"]) is int for row in statuses):
                if not any(row["indexerId"]==matches[0] for row in statuses):
                    result["cooldownListed"] = False
    except (OSError,http.client.HTTPException,ValueError,TypeError,KeyError):
        pass
    return result


def health(app,binding,*,details=False):
    # Messages, URLs and unrecognized source names may contain private configuration.
    checks = {"IndexerStatusCheck":"Indexer status","IndexerCheck":"Indexers",
              "DownloadClientCheck":"Download client","DownloadClientStatusCheck":"Download client status",
              "RootFolderCheck":"Root folder","DiskSpaceCheck":"Disk space","UpdateCheck":"Updates"}
    levels = ("error","warning","notice")
    try:
        rows = request(app,binding,"health")
        if not isinstance(rows,list) or len(rows)>64:
            raise ValueError
        result = []
        checked_indexer = False
        for row in rows:
            if row["type"] not in levels or not isinstance(row["source"],str) or not row["source"]:
                raise ValueError
            item = dict(level=row["type"],check=checks.get(row["source"],"Other check"))
            if details and row["source"]=="IndexerStatusCheck" and not checked_indexer:
                checked_indexer = True
                item.update(indexer_evidence(app,binding,row.get("message")))
            result.append(item)
        return sorted(result,key=lambda r:(levels.index(r["level"]),r["check"]))
    except Exception:
        raise ValueError("Application health unavailable. Refresh Media apps before editing.") from None


def check_errors(app,binding,baseline):
    def errors(rows):
        return Counter(r["check"] for r in rows if r["level"]=="error")
    if errors(health(app,binding)) - errors(baseline):
        raise ValueError("Application reported new errors")


def read(app, rows, details=False):
    binding = endpoint(app, rows)
    version = identity(app,binding)
    config = request(app,binding,"config/ui")
    values = validate({key:config[key] for key in FIELDS})
    expected = {"id","uiLanguage","longDateFormat","shortDateFormat","timeFormat","calendarWeekColumnHeader",*FIELDS}
    if app == "radarr":
        expected.update(("movieRuntimeFormat","movieInfoLanguage"))
    if app == "lidarr":
        expected.update(LIDARR_EXPAND)
    supported = (version == APPS[app][2] and config.keys() == expected and
                 type(config["id"]) is int and config["id"] == 1 and
                 all(type(v) in (str,int,bool) and len(str(v)) <= 100 for v in config.values()))
    row = dict(app=app, version=version, binding=binding, values=values, supported=supported,
               observed=time.time(), source=digest([binding,version,config]))
    if supported:
        formats = {k:v for k,v in FORMATS.items() if k in config and
                   not (app=="prowlarr" and k=="calendarWeekColumnHeader")}
        row["formats"] = {k:v for k,v in formats.items() if config[k] in v}
        row["customFormats"] = sorted(formats.keys()-row["formats"].keys())
        values.update({k:config[k] for k in row["formats"]})
        if app=="lidarr":
            values.update(validate({k:config[k] for k in LIDARR_EXPAND},LIDARR_EXPAND))
    if details:
        if app in RSS_APPS and version==APPS[app][2]:
            try:
                row["retries"],_ = retry_settings(app,binding,version)
            except Exception:
                pass
            try:
                row["imports"],_ = import_settings(app,binding,version)
                roots = request(app,binding,"rootfolder")
                if roots and all(r.get("accessible") is True and type(r.get("freeSpace")) is int
                                 and r["freeSpace"]>=0 for r in roots):
                    row["imports"]["leastFreeBytes"] = min(r["freeSpace"] for r in roots)
            except Exception:
                pass
        try:
            row["tasks"] = tasks(app,binding)
            if app in RSS_APPS:
                row["rss"],indexer = rss_settings(app,binding,version,row["tasks"])
                row["limits"] = release_limits(row["rss"],indexer)
        except Exception:
            pass
        try:
            row["backups"] = [dict(time=b["time"],size=b["size"],id=digest([binding,version,b]))
                              for b in scheduled_backups(app,binding)]
        except Exception:
            pass
        try:
            row["health"] = health(app,binding,details=supported)
            row["reports"] = len(row["health"])
        except ValueError:
            row["health"] = None
        try:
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
    connection = connections.connection(db,seerr,binding)
    return dict(app="seerr", version=seerr.VERSION, binding=binding, connection=connection,
                localAvailable=seerr.local_supported(binding),values={k:config[k] for k in seerr.FIELDS}, hideBlocklisted=config["hideBlocklisted"],
                supported=connection["state"] == "Configured", observed=time.time(),
                source=digest([binding,seerr.VERSION,config,connection])), config


def transfer_row(db,rows,docker,include_queue=False):
    binding,disk = qbittorrent.public(rows)
    connection = connections.connection(db,qbittorrent,binding)
    item = dict(app="qbittorrent",binding=binding,connection=connection,stored=disk,
                supported=False,observed=time.time())
    if include_queue:
        queue = dict(item,section="queue",stored={k:disk[k] for k in qbittorrent.QUEUE if k in disk})
        item["queueSettings"] = queue
    if connection["state"] != "Configured":
        return item, None
    try:
        key,live = connections.authorize(db,qbittorrent,binding,disk,docker)
    except Exception:
        item["unverified"] = True
        return item, None
    if include_queue:
        try:
            limits = qbittorrent.queue_values(binding,key)
            queue.update(values=limits,version=qbittorrent.VERSION,supported=queue["stored"]==limits,
                         source=digest([binding,connection,"queue",limits]))
        except Exception:
            queue["unverified"] = True
    values = live["values"]
    matches = all(disk.get(k,v) == v for k,v in values.items())
    item.update(live,version=qbittorrent.VERSION,apiVersion=qbittorrent.API,supported=matches,
                source=digest([binding,connection,values,live["alternative"]]))
    return item,values


def jellyfin_file():
    import winreg
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r"SYSTEM\CurrentControlSet\Services\JellyfinServer\Parameters") as key:
        if (Path(winreg.QueryValueEx(key,"Application")[0]) != Path("C:/Program Files/Jellyfin/Server/jellyfin.exe")
                or winreg.QueryValueEx(key,"AppParameters")[0].strip() != f'--service --datadir "{JELLYFIN_CONFIG.parent.parent}"'):
            raise ValueError
    return read_config(JELLYFIN_CONFIG)


def jellyfin_row():
    text,stamp = jellyfin_file()
    if "<!" in text:
        raise ValueError
    root = XML.fromstring(text)
    if root.tag != "ServerConfiguration":
        raise ValueError
    stored = {}
    for name in JELLYFIN_FIELDS:
        nodes = root.findall(name)
        if len(nodes)!=1 or len(nodes[0]) or not re.fullmatch(r"[0-9]{1,9}",nodes[0].text or ""):
            raise ValueError
        stored[name] = int(nodes[0].text)
    if not stored["MinResumePct"] <= stored["MaxResumePct"] <= 100:
        raise ValueError
    # The public endpoint verifies availability and build only. No runtime settings or key are requested.
    conn = http.client.HTTPConnection("127.0.0.1",8096,timeout=2)
    try:
        conn.request("GET","/System/Info/Public")
        reply = conn.getresponse()
        if reply.status!=200 or reply.headers.get_content_type()!="application/json":
            raise ValueError
        payload = reply.read(16385)
        if len(payload)>16384:
            raise ValueError
        info = json.loads(payload)
    finally:
        conn.close()
    if (info.get("ProductName")!="Jellyfin Server" or info.get("Version")!="12.4.0"
            or info.get("StartupWizardCompleted") is not True or not re.fullmatch("[0-9a-f]{32}",info.get("Id",""))):
        raise ValueError
    return dict(app="jellyfin",version=info["Version"],supported=False,trackingOnly=True,
                binding=dict(service=digest([info["Id"],str(JELLYFIN_CONFIG)])),
                observed=time.time(),source=digest([info["Id"],info["Version"],str(JELLYFIN_CONFIG),stamp]),
                stored=stored,values=stored)


def desired_values(db,target):
    saved = control.tracked_plan(db,target)
    return saved["after"] if saved else None


def other_indexer_change(db,app,section):
    # Both editors update the same native indexer resource.
    other = "limits" if section=="rss" else "rss"
    return control.latest(db,f"media/{app}/{other}")


class Jellyfin:
    TARGET = "connection/jellyfin"
    KEY_PATTERN = r"[a-fA-F0-9]{32}"

    @staticmethod
    def public(rows):
        item = jellyfin_row()
        return dict(item["binding"],uid="service:JellyfinServer",port=8096),item["stored"]

    @staticmethod
    def endpoint(rows):
        return Jellyfin.public(rows)[0]

    @staticmethod
    def authenticate(binding,values,key,*,internal=False,change=None):
        # Bind all requests to the same verified loopback socket. Never follow redirects or reconnect.
        conn = http.client.HTTPConnection("127.0.0.1",8096,timeout=3)
        try:
            conn.connect()
            conn.auto_open = False
            port = conn.sock.getsockname()[1]
            owner = run(maintenance.discovery.PS,"-NoProfile","-NonInteractive","-Command",r"""
                $ErrorActionPreference='Stop'
                $s=Get-CimInstance Win32_Service -Filter "Name='JellyfinServer'"
                $p=Get-CimInstance Win32_Process -Filter "Name='jellyfin.exe' AND ParentProcessId=$($s.ProcessId)"
                $tcp=Get-NetTCPConnection -LocalAddress 127.0.0.1 -RemoteAddress 127.0.0.1 -LocalPort 8096 -RemotePort """+str(port)+r""" -State Established
                if($s.State -eq 'Running' -and $s.PathName -eq '"C:\Program Files\Jellyfin\Server\nssm.exe"' -and
                    @($p).Count -eq 1 -and @($tcp).Count -eq 1 -and $tcp.OwningProcess -eq $p.ProcessId){'Verified'}
            """,timeout=5)
            if owner.strip()!="Verified" or Jellyfin.endpoint(None)!=binding:
                raise ValueError
            headers = {"Authorization": 'MediaBrowser Client="Homelab Visualizer", Device="Windows", '
                       'DeviceId="HomelabVisualizer", Version="1.0", Token="'+key+'"'}
            def fetch(path):
                conn.request("GET",path,headers=headers)
                reply = conn.getresponse()
                if reply.status!=200:
                    raise ValueError
                body = reply.read(1048577)
                if len(body)>1048576:
                    raise ValueError
                return json.loads(body)
            config = fetch("/System/Configuration")
            if not isinstance(config,dict) or any(type(config.get(k)) is not int for k in JELLYFIN_FIELDS):
                raise ValueError
            sessions = fetch("/Sessions")
            if not isinstance(sessions,list) or any(not isinstance(s,dict) or not s.get("Id") for s in sessions):
                raise ValueError
            live = dict(runtime={k:config[k] for k in JELLYFIN_FIELDS},
                        playback=sum(s.get("NowPlayingItem") is not None for s in sessions),
                        sessions=len(sessions),checked=time.time())
            if change is not None:
                before,after,expires,section = change
                if (live["playback"] or live["runtime"]!=values or digest(config)!=digest(before)
                        or digest(fetch("/System/Configuration"))!=digest(before)
                        or {**config,**{k:after[k] for k in JELLYFIN_SECTIONS[section]}}!=after
                        or expires and time.time()>=expires):
                    raise ValueError
                conn.request("POST","/System/Configuration",json.dumps(after,allow_nan=False).encode(),
                             {**headers,"Content-Type":"application/json"})
                if conn.getresponse().status not in (200,204):
                    raise ValueError
            return (live,config) if internal else live
        finally:
            conn.close()


def jellyfin_live(db,item):
    binding = dict(item["binding"],uid="service:JellyfinServer",port=8096)
    key = connections.verified_key(db,Jellyfin,binding,lambda:None)
    live,config = Jellyfin.authenticate(binding,item["stored"],key,internal=True)
    item.update(live)
    if live["playback"] or live["runtime"]!=item["stored"]:
        return config
    for section,fields in JELLYFIN_SECTIONS.items():
        values = {k:config[k] for k in fields}
        if any(v not in fields[k] for k,v in values.items()):
            continue
        if section=="resume" and values["MinResumePct"]>=values["MaxResumePct"]:
            continue
        item[section] = dict(app="jellyfin",section=section,supported=True,values=values,
                              binding=binding,version=item["version"],connection=item["connection"],
                              source=digest([binding,item["version"],item["connection"]["version"],config]),
                              observed=live["checked"])
    return config


def service_status(name):
    if name=="WSearch":
        return control.startup_state(search=True)
    return control.startup_state(True) if name=="Everything" else control.startup_state()


def connected_jellyfin(db,item):
    binding = dict(item["binding"],uid="service:JellyfinServer",port=8096)
    item["connection"] = connections.connection(db,Jellyfin,binding)
    if item["connection"]["state"]!="Configured":
        raise ValueError
    jellyfin_live(db,item)


def service_preview(db,request):
    if not isinstance(request,dict):
        raise ValueError("Choose a Windows service and action.")
    name = request.get("service","JellyfinServer")
    keys = {"WSearch":"search","Everything":"everything","JellyfinServer":"jellyfin"}
    if not isinstance(name,str) or name not in keys or request.get("action") not in ("start","restart") or set(request)-{"action","service"}:
        raise ValueError("Choose Start or Restart for a supported Windows service.")
    state = service_status(name)
    service = next((r for r in state["rows"] if r.get("name")==name),{})
    restart = request["action"]=="restart"
    if (service.get("state")!=("Running" if restart else "Stopped") or
            type(service.get("pid")) is not int or bool(service["pid"])!=restart):
        raise ValueError(f"{name} service state or installation changed. Refresh Windows services.")
    target = "service/"+name
    last = control.latest(db,target)
    if last and (last[2]=="Pending" or last[2]=="Recovery required" and time.time()<=json.loads(last[1])["expires"]):
        raise ValueError("Check the previous service request and wait for its expiry.")
    plan = dict(scope="service",target=target,name=name,key=keys[name]+"Service",
                version=last[0] if last else 0,binding=service["binding"],action=request["action"],
                before=service["pid"],after="Running",expires=int(time.time())+300,nonce=secrets.token_hex(12))
    if restart and name=="JellyfinServer":
        try:
            item = jellyfin_row()
            connected_jellyfin(db,item)
        except Exception:
            raise ValueError("Connect Jellyfin in Media apps to verify playback before restarting.") from None
        if item["playback"] or item["runtime"]!=item["stored"]:
            raise ValueError("Playback is active or stored preferences differ from Jellyfin. Review Media apps.")
        plan.update(source=item["source"],connectionVersion=item["connection"]["version"],playback=0)
    if not state.get(keys[name]+"Broker"):
        return dict(plan=dict(plan,previewOnly=True,requires=f"Install or start the {name} service broker and review again."))
    return dict(plan=plan,fingerprint=settings.sign({"service":plan}))


def service_apply(db,approval):
    plan,fp = approval.get("plan"),approval.get("fingerprint")
    if not isinstance(plan,dict) or plan.get("previewOnly") or settings.sign({"service":plan})!=fp:
        raise ValueError("Review the signed service request first.")
    if not control.LOCK.acquire(blocking=False):
        raise ValueError("Another change is in progress.")
    try:
        fresh = service_preview(db,dict(action=plan["action"],service=plan["name"]))["plan"]
        if dict(fresh,nonce=plan["nonce"],expires=plan["expires"])!=plan or time.time()>=plan["expires"]:
            raise ValueError("Service approval expired or state changed. Review again.")
        with db:
            rid = db.execute("""INSERT INTO control_changes(target,approved,fingerprint,plan,actor,outcome)
                VALUES(?,?,?,?,?,'Pending')""",(plan["target"],time.time(),fp,json.dumps(plan),os.getlogin())).lastrowid
        outcome = "Recovery required"
        try:
            if control.write_machine(dict(plan,checked=int(time.time())),fp) is False:
                outcome = "Unchanged"
                return dict(id=rid,outcome=outcome,fingerprint=fp)
            deadline = time.monotonic()+25
            while True:
                try:
                    jellyfin = plan["name"]=="JellyfinServer"
                    item = jellyfin_row() if jellyfin else {}
                    if jellyfin and plan["action"]=="restart":
                        if item["source"]!=plan["source"]:
                            break
                        connected_jellyfin(db,item)
                        if item["connection"]["version"]!=plan["connectionVersion"] or item["runtime"]!=item["stored"]:
                            break
                    state = service_status(plan["name"])
                    service = next(r for r in state["rows"] if r.get("name")==plan["name"])
                    if service["binding"]!=plan["binding"]:
                        break
                    if service["state"]=="Running" and service["pid"] and service["pid"]!=plan["before"]:
                        if plan["name"]=="Everything":
                            # A service can report Running and immediately exit during initialization.
                            time.sleep(1)
                            second = service_status(plan["name"])
                            if service!=next(r for r in second["rows"] if r.get("name")==plan["name"]):
                                break
                        outcome = "Verified"
                        break
                except Exception:
                    pass
                if time.monotonic()>=deadline:
                    break
                time.sleep(1)
        finally:
            control.finish(db,rid,outcome)
        return dict(id=rid,outcome=outcome,fingerprint=fp)
    finally:
        control.LOCK.release()


def registry(db, rows, docker=None):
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
        results.append(dict(app="seerr", unavailable=True, connection=connections.connection(db,seerr)))
    try:
        results.append(transfer_row(db,rows,docker,include_queue=True)[0])
    except Exception:
        results.append(dict(app="qbittorrent",unavailable=True,connection=connections.connection(db,qbittorrent)))
    try:
        item = jellyfin_row()
        binding = dict(item.get("binding",{}),uid="service:JellyfinServer",port=8096)
        item["connection"] = connections.connection(db,Jellyfin,binding)
        if item["connection"]["state"]=="Configured":
            try:
                jellyfin_live(db,item)
            except Exception:
                item["unverified"] = True
        results.append(item)
    except Exception:
        results.append(dict(app="jellyfin",unavailable=True,connection=connections.connection(db,Jellyfin)))
    for row in results + [r[k] for r in results for k in (*INDEXER_FIELDS,*CONFIG_SECTIONS,*JELLYFIN_SECTIONS,"queueSettings") if k in r]:
        if row.get("unavailable") or "values" not in row:
            continue
        section = row.get("section")
        target = "media/" + row["app"] + ("/"+section if section else "")
        last = control.latest(db,target)
        row["revision"] = last[0] if last else 0
        if last:
            row["outcome"] = last[2]
            if last[2] == "Verified" and not owner_changed(json.loads(last[1]),row):
                row["restore"] = json.loads(last[1])["before"]
        if section in INDEXER_FIELDS:
            other = other_indexer_change(db,row["app"],section)
            if other and other[2] in ("Pending","Recovery required") and row.get("outcome")!="Recovery required":
                row.update(supported=False,blockedBy=other[0])
        saved = control.tracked_plan(db,target)
        if saved:
            observed = row["values"]
            if row["app"] in APPS:
                # Older receipts only track the fields available at the time.
                observed = {k:v for k,v in observed.items() if k in saved["after"]}
            row.update(desired=saved["after"], drift=saved["after"] != observed,
                       sourceChanged=owner_changed(saved,row))
    return dict(apps=results)


def verified_read(db, app, docker, section=None):
    try:
        if app == "jellyfin":
            item = jellyfin_row()
            if section in JELLYFIN_SECTIONS:
                binding = dict(item["binding"],uid="service:JellyfinServer",port=8096)
                item["connection"] = connections.connection(db,Jellyfin,binding)
                if item["connection"]["state"]!="Configured":
                    raise ValueError
                config = jellyfin_live(db,item)
                return item[section],config
            return item,None
        if app == "qbittorrent":
            row,config = transfer_row(db,docker(),docker,include_queue=section=="queue")
            if section=="queue":
                row = row["queueSettings"]
                config = row["values"]
        elif section in CONFIG_SECTIONS:
            binding = endpoint(app,docker())
            reader = retry_settings if section=="retries" else import_settings
            row,config = reader(app,binding,identity(app,binding))
        elif section in INDEXER_FIELDS:
            binding = endpoint(app,docker())
            version = identity(app,binding)
            row,config = rss_settings(app,binding,version,tasks(app,binding))
            if section=="limits":
                row = release_limits(row,config)
        else:
            row, config = seerr_row(db,docker()) if app == "seerr" else read(app,docker())
        if not row["supported"]:
            raise ValueError
        if app == "seerr":
            connections.authorize(db,seerr,row["binding"],config,docker)
        return row, config
    except Exception:
        raise ValueError("Application unavailable or version, identity or schema unsupported") from None


def instance(row):
    return digest([row.get(key) for key in ("binding","version","connection","alternative","task")])


def owner_fingerprint(row):
    # Credential rotation and transfer mode changes do not replace the service.
    return digest([row.get(key) for key in ("binding","version","task")])


def owner_changed(saved,row):
    if "ownerFingerprint" in saved:
        return saved["ownerFingerprint"] != owner_fingerprint(row)
    return saved.get("instance") != instance(row)


def preview(db, draft, docker, *, group_member=False):
    if "changes" in draft:
        changes = draft["changes"]
        if not isinstance(changes,list) or not 2<=len(changes)<=len(APPS) or not all(isinstance(c,dict) for c in changes):
            raise ValueError("Choose two to four different apps.")
        section = changes[0].get("section")
        apps = RSS_APPS if section else APPS
        keys = {"app","action","revision","source","values"}
        if section:
            keys.add("section")
        if (set(draft)!={"changes"} or section not in (None,*INDEXER_FIELDS,*CONFIG_SECTIONS)
                or any(set(c)!=keys or c.get("section")!=section
                       or c["action"]!="set" or not isinstance(c["app"],str) or c["app"] not in apps for c in changes)
                or len({c["app"] for c in changes})!=len(changes)):
            raise ValueError("Choose different apps. Use separate plans for different settings sections.")
        items = [preview(db,c,docker,group_member=True)["plan"] for c in changes]
        if any(h["level"]=="error" for item in items for h in item["health"]):
            raise ValueError("Review application health errors before changing multiple apps.")
        plan = dict(scope="media",action="set",changes=items)
        if section:
            plan["section"] = section
        try:
            check_updates()
        except ValueError as exc:
            return dict(plan=dict(plan,previewOnly=True,requires=str(exc)))
        plan["expires"] = min(i["expires"] for i in items)
        return dict(plan=plan,fingerprint=settings.sign({"media":plan}))
    app, action = draft.get("app"), draft.get("action")
    if not isinstance(app,str) or (app not in APPS and app not in ("seerr","qbittorrent","jellyfin")) or action not in ("set","adopt","external"):
        raise ValueError("Select a supported application and action")
    section = draft.get("section")
    jellyfin = app=="jellyfin" and isinstance(section,str) and section in JELLYFIN_SECTIONS
    if app=="jellyfin" and not jellyfin and (action=="set" or "values" in draft):
        raise ValueError("Choose connected Jellyfin playback or library settings.")
    queue = app=="qbittorrent" and section=="queue"
    if not jellyfin and not queue and section is not None and (not isinstance(section,str) or section not in (*INDEXER_FIELDS,*CONFIG_SECTIONS) or app not in RSS_APPS):
        raise ValueError("Unsupported settings section")
    target = "media/"+app+("/"+section if section else "")
    current, config = verified_read(db,app,docker,section)
    last = control.latest(db,target)
    revision = last[0] if last else 0
    if current["source"] != draft.get("source") or revision != draft.get("revision"):
        raise ValueError("Application or settings changed. Refresh and review again.")
    control.check_recovery(last, action)
    before = current["values"]
    fields = {"seerr":seerr.FIELDS,"qbittorrent":qbittorrent.FIELDS}.get(app)
    values = draft.get("values")
    if queue:
        fields = qbittorrent.QUEUE_FIELDS
    if jellyfin:
        fields = JELLYFIN_SECTIONS[section]
    if action=="set" and app in APPS:
        fields = setting_rules(current)
        # Older group restores can omit app-specific preferences.
        previous = INDEXER_FIELDS.get(section) if section else {**FIELDS,**current["formats"]}
        if previous and isinstance(values,dict) and (values.keys()==previous.keys() or (not section and values.keys()==FIELDS.keys())):
            values = {**before,**values}
        if section=="imports" and isinstance(values,dict) and values.keys()=={"minimumFreeSpaceWhenImporting"}:
            values = {**before,**values}
    after = validate(values,fields) if action == "set" else before
    if section=="imports" and after["copyUsingHardlinks"]!=before["copyUsingHardlinks"] and config["useScriptImport"] is not False:
        raise ValueError("Custom import scripts control the copy method.")
    if action == "set" and before == after:
        raise ValueError("No settings change to preview")
    if "connection" in current and not current["connection"].get("noExpiry") and current["connection"]["deadline"] <= time.time()+420:
        raise ValueError("Refresh the API connection before planning changes")
    plan = dict(target=target, scope="media", app=app, action=action, revision=revision,
                before=before, after=after, source=current["source"], version=current["version"],instance=instance(current),
                ownerFingerprint=owner_fingerprint(current),expires=int(time.time())+300, nonce=secrets.token_hex(12))
    saved = control.tracked_plan(db,target)
    if jellyfin:
        if section=="resume" and action=="set" and after["MinResumePct"]>=after["MaxResumePct"]:
            raise ValueError("Choose a start percentage below the watched percentage.")
        plan.update(section=section,path="/System/Configuration")
    elif app=="jellyfin":
        baseline = saved["after"] if saved else {}
        plan.update(path=str(JELLYFIN_CONFIG),before=baseline,after=before if action=="adopt" else {},trackingOnly=True)
    elif queue:
        plan.update(section=section,path="/api/v2/app/setPreferences")
    elif app == "qbittorrent":
        plan.update(path="/api/v2/transfer/setSpeedLimits",alternative=current["alternative"])
    elif app == "seerr":
        plan.update(path="/api/v1/settings/main")
    elif section in CONFIG_SECTIONS:
        plan.update(section=section,path=f"/api/v{current['binding']['api']}/config/{CONFIG_SECTIONS[section]}/1",
                    afterSource=digest([current["binding"],current["version"],{**config,**after}]))
    elif section:
        other = other_indexer_change(db,app,section)
        if action=="set" and other and other[2] in ("Pending","Recovery required"):
            raise ValueError(f"Review indexer receipt {other[0]} in History before editing.")
        plan.update(section=section,task=current["task"],relatedRevision=other[0] if other else 0,
                    path=f"/api/v{current['binding']['api']}/config/indexer/1")
        if action=="set":
            expected = {**config,**after}
            plan["afterSource"] = digest([current["binding"],current["version"],expected,
                                          current["task"],expected["rssSyncInterval"]])
    else:
        plan["path"] = f"/api/v{current['binding']['api']}/config/ui/{config['id']}"
        plan["afterSource"] = digest([current["binding"],current["version"],{**config,**after}])
    if action=="set" and app in APPS:
        plan["health"] = health(app,current["binding"])
    control.review_tracking(db,plan,last,bool(saved and owner_changed(saved,current)))
    if section=="imports" and action=="set" and not group_member:
        try:
            check_updates()
        except ValueError as exc:
            return dict(plan=dict(plan,previewOnly=True,requires=str(exc)))
    return dict(plan=plan, fingerprint=settings.sign({"media":plan}))


def write(db,app,binding,before,after,docker,expires=None,section=None):
    if app=="jellyfin" and section in JELLYFIN_SECTIONS:
        key = connections.verified_key(db,Jellyfin,binding,lambda:None)
        item = jellyfin_row()
        Jellyfin.authenticate(binding,item["stored"],key,change=(before,after,expires,section))
    elif app == "qbittorrent":
        key,live = connections.authorize(db,qbittorrent,binding,None,docker)
        disk = qbittorrent.stored()
        if section=="queue":
            if qbittorrent.queue_values(binding,key) != before or any(disk.get(k)!=v for k,v in before.items()):
                raise ValueError
        elif live["values"] != before or any(disk.get(k,v) != v for k,v in before.items()):
            raise ValueError
        qbittorrent.write(binding,key,before,after,expires)
    elif app == "seerr":
        key,_ = connections.authorize(db,seerr,binding,before,docker)
        changes = {k:after[k] for k in seerr.FIELDS if before[k] != after[k]}
        if expires and expires <= time.time():
            raise ValueError
        if isinstance(key,dict):
            seerr.local_request(binding,before,key,changes,expires or time.time()+15)
        else:
            seerr.request(binding,"settings/main",key,changes)
    elif section in CONFIG_SECTIONS:
        request(app,binding,f"config/{CONFIG_SECTIONS[section]}/1",after)
    elif section in INDEXER_FIELDS:
        request(app,binding,"config/indexer/1",after)
    else:
        request(app,binding,"config/ui/1",after)


def wait_for_interval(app,binding,task,minutes):
    # The native scheduler handles configuration changes asynchronously.
    deadline = time.monotonic()+5
    while True:
        job = tasks(app,binding)["RssSync"]
        if job["id"] != task:
            raise ValueError
        if job["interval"] == minutes:
            return
        if time.monotonic() >= deadline:
            raise ValueError
        time.sleep(.4)


def check_updates():
    # WUD opens these existing files with FileShare.None during updates.
    for key in ("Coordinator","Managed update"):
        state = maintenance.lock_status(maintenance.LOCKS[key])
        if state!="Readable":
            advice = {"Sharing conflict":"Wait for the file to be released.",
                      "Access denied":"Check read permissions with the owner.",
                      "Absent":"Check the WUD installation."}.get(state,"Check maintenance.")
            raise ValueError(f"WUD {key.lower()} lock · {state}. {advice} Preview again.")


def rollback_write(db,plan,binding,config,docker,group=False):
    app,section = plan["app"],plan.get("section")
    desired = {**config, **plan["after"]}
    outcome = "Recovery required"
    try:
        if section in INDEXER_FIELDS:
            if endpoint(app,docker()) != binding or identity(app,binding) != plan["version"]:
                raise ValueError
            now,observed = rss_settings(app,binding,plan["version"],tasks(app,binding))
            if (now["task"] != plan["task"] or
                    now["effective"] not in (config["rssSyncInterval"],desired["rssSyncInterval"])):
                raise ValueError
        else:
            now, observed = verified_read(db,app,docker,section)
        if now["source"] == plan["source"]:
            outcome = "Unchanged"
        elif now["binding"] == binding and digest(observed) == digest(desired):
            if group or section=="imports":
                check_updates()
            write(db,app,binding,observed,config,docker,section=section)
            if section == "rss":
                wait_for_interval(app,binding,plan["task"],config["rssSyncInterval"])
            if verified_read(db,app,docker,section)[0]["source"] == plan["source"]:
                if app in APPS:
                    check_errors(app,binding,plan["health"])
                outcome = "Rolled back"
    except Exception:
        pass
    return outcome


def apply_group(db,plan,fingerprint,docker):
    items = plan["changes"]
    section = plan.get("section")
    def ready(item):
        row,config = verified_read(db,item["app"],docker,section)
        if (row["source"]!=item["source"] or health(item["app"],row["binding"])!=item["health"]
                or plan["expires"]<=time.time()):
            raise ValueError("Media settings or health changed, or the review expired.")
        check_updates()
        if plan["expires"]<=time.time():
            raise ValueError("Media settings or health changed, or the review expired.")
        return row["binding"],config

    for item in items:
        ready(item)
    receipts = []
    with db:
        db.execute("BEGIN IMMEDIATE")
        for item in items:
            target = item["target"]
            last = control.latest(db,target)
            if section in INDEXER_FIELDS:
                other = other_indexer_change(db,item["app"],section)
                if (other[0] if other else 0)!=item["relatedRevision"]:
                    raise ValueError("Related indexer settings changed. Preview again.")
            if (last[0] if last else 0)!=item["revision"]:
                raise ValueError("A media receipt changed. Review the group again.")
            saved = json.dumps(dict(item,batch=fingerprint,batchSize=len(items)))
            key = settings.sign(dict(batch=fingerprint,target=target))
            change = db.execute("""INSERT INTO control_changes(target,approved,fingerprint,plan,actor,outcome)
                VALUES(?,?,?,?,?,'Pending')""",(target,time.time(),key,saved,os.getlogin())).lastrowid
            if control.latest(db,target)!=(change,saved,"Pending"):
                raise ValueError("Cannot verify the media rollback record.")
            receipts.append(dict(id=change,target=target,outcome="Cancelled before write",fingerprint=fingerprint))
    attempted = []
    failed = None
    try:
        for item,receipt in zip(items,receipts):
            app = item["app"]
            binding,config = ready(item)
            attempted.append((item,receipt,binding,config))
            write(db,app,binding,config,{**config,**item["after"]},docker,section=section)
            if section=="rss":
                wait_for_interval(app,binding,item["task"],item["after"]["rssSyncInterval"])
            if verified_read(db,app,docker,section)[0]["source"]!=item["afterSource"]:
                raise ValueError
            check_errors(app,binding,item["health"])
        for item in items:
            app = item["app"]
            row,_ = verified_read(db,app,docker,section)
            if row["source"]!=item["afterSource"]:
                raise ValueError
            check_errors(app,row["binding"],item["health"])
        for receipt in receipts:
            receipt["outcome"] = "Verified"
    except Exception:
        failed = app
        for item,receipt,binding,previous in reversed(attempted):
            receipt["outcome"] = rollback_write(db,item,binding,previous,docker,group=True)
    with db:
        db.executemany("UPDATE control_changes SET outcome=?,finished=? WHERE id=? AND outcome='Pending'",
                       [(r["outcome"],time.time(),r["id"]) for r in receipts])
        if any(control.latest(db,r["target"])[2]!=r["outcome"] for r in receipts):
            raise ValueError("Media receipts could not be verified. Check History.")
    if failed:
        summary = ", ".join(f"#{r['id']} {r['outcome']}" for r in receipts)
        raise ValueError(f"Stopped at {failed}. History · {summary}")
    return dict(receipts=receipts,fingerprint=fingerprint)


def apply(db, approval, docker):
    plan, fingerprint = approval.get("plan"), approval.get("fingerprint")
    if isinstance(plan,dict) and plan.get("previewOnly"):
        raise ValueError("Preview only. Check WUD maintenance and preview again.")
    if not isinstance(plan,dict) or fingerprint != settings.sign({"media":plan}):
        raise ValueError("Invalid application approval")
    if not control.LOCK.acquire(blocking=False):
        raise ValueError("A change is already in progress")
    try:
        if "changes" in plan:
            return apply_group(db,plan,fingerprint,docker)
        app = plan["app"]
        section = plan.get("section")
        current, config = verified_read(db,app,docker,section)
        with db:
            db.execute("BEGIN IMMEDIATE")
            last = control.latest(db,plan["target"])
            if section in INDEXER_FIELDS:
                other = other_indexer_change(db,app,section)
                if (other[0] if other else 0) != plan["relatedRevision"]:
                    raise ValueError("Related indexer settings changed. Preview again.")
            if ((last[0] if last else 0) != plan["revision"] or current["source"] != plan["source"]
                    or plan["expires"] <= time.time()):
                raise ValueError("Stale or expired application plan")
            change = db.execute("""INSERT INTO control_changes(target,approved,fingerprint,plan,actor,outcome)
                VALUES(?,?,?,?,?,'Pending')""",(plan["target"],time.time(),fingerprint,json.dumps(plan),
                                               os.getlogin())).lastrowid
            if plan["action"] != "set":
                outcome = control.apply_tracking(db,plan,change)
                return dict(id=change,outcome=outcome,fingerprint=fingerprint)
        if plan["action"] == "set":
            binding = current["binding"]
            desired = {**config, **plan["after"]}
            try:
                if app in APPS and health(app,binding) != plan["health"]:
                    raise ValueError
                if section=="imports":
                    check_updates()
                if verified_read(db,app,docker,section)[0]["source"] != plan["source"] or plan["expires"] <= time.time():
                    raise ValueError
            except Exception:
                control.finish(db,change,"Cancelled before write")
                raise ValueError(f"Source or health changed, unavailable or expired. Receipt {change} · No write attempted") from None
            try:
                write(db,app,binding,config,desired,docker,plan["expires"],section)
                if section == "rss":
                    wait_for_interval(app,binding,plan["task"],desired["rssSyncInterval"])
                new, actual = verified_read(db,app,docker,section)
                if new["binding"] != binding or new.get("task") != plan.get("task") or digest(actual) != digest(desired):
                    raise ValueError
                if app in APPS:
                    check_errors(app,binding,plan["health"])
                outcome = "Verified"
            except Exception:
                outcome = rollback_write(db,plan,binding,config,docker)
                control.finish(db,change,outcome)
                raise ValueError(f"Application change not verified. Receipt {change} · {outcome}") from None
        control.finish(db,change,outcome)
        return dict(id=change,outcome=outcome,fingerprint=fingerprint)
    finally:
        control.LOCK.release()
