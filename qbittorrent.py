"""Summary: Loopback qBittorrent transfer and queue limits. No torrent list or native file writes.
Description: Authenticate locally and manage selected queue and transfer preferences.
Name: qbittorrent.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Application
Trigger: Collector import
Parameters: No CLI. Use the typed arguments of the requested operation.
Dependencies: Python and configparser, pathlib, urllib, network, http, json, re, time
Permissions: Collector user with access to loopback endpoint and selected queue limits
Inputs: Loopback endpoint and selected queue limits
Outputs: Validated queue settings
Logging: Collector diagnostics and caller error handling
ExitCodes: Library functions return values or raise exceptions
SideEffects: Can update transfer limits through the application API
Recovery: Reapply the previous queue limits
Example: Import qbittorrent from the visualiser runtime
"""
from configparser import RawConfigParser
import http.client
import json
from pathlib import Path
import re
import time
from urllib.parse import urlencode

from network import read_config

TARGET = "connection/qbittorrent"
KEY_PATTERN = r"qbt_[A-Za-z0-9]{28}"
ROOT = Path("D:/Docker/Volumes/qbittorrent")
FILE = ROOT/"qBittorrent"/"qBittorrent.conf"
VERSION = "5.3.1"
API = "2.16.2"
LIMITS = {"dl_limit":"GlobalDLSpeedLimit","up_limit":"GlobalUPSpeedLimit",
          "alt_dl_limit":"AlternativeGlobalDLSpeedLimit","alt_up_limit":"AlternativeGlobalUPSpeedLimit"}
FIELDS = {k:range(2**21) for k in LIMITS}
QUEUE = {"queue":"queueing_enabled","downloads":"max_active_downloads",
         "uploads":"max_active_uploads","active":"max_active_torrents"}
QUEUE_FIELDS = {k:([True,False] if k=="queue" else range(1,10000)) for k in QUEUE}


def queue_values(binding,key):
    preferences = json.loads(request(binding,key,"app/preferences"))
    values = {k:preferences[name] for k,name in QUEUE.items()}
    if any(type(values[k]) is not type(rule[0]) or values[k] not in rule for k,rule in QUEUE_FIELDS.items()):
        raise ValueError
    return values


def endpoint(rows):
    row, = [r for r in rows if r[1] == "/qbittorrent"]
    mount, = [m for m in row[11] if m["Destination"] == "/config"]
    port, = row[10]["9432/tcp"]
    if (row[4] != "running" or not re.fullmatch(r"lscr\.io/linuxserver/qbittorrent@sha256:[a-f0-9]{64}",row[3])
            or mount["Type"] != "bind" or Path(mount["Source"]) != ROOT or port["HostIp"] != "127.0.0.1"
            or port["HostPort"] != "9432"):
        raise ValueError
    return dict(uid="container:"+row[0],image=row[2],port=9432,api=2)


def stored():
    parser = RawConfigParser(delimiters=("=",), strict=True)
    parser.optionxform = str
    parser.read_string(read_config(FILE)[0])
    session = parser["BitTorrent"]
    if parser.defaults():
        raise ValueError
    result = {}
    for key,name in {**LIMITS,"downloads":"MaxActiveDownloads","uploads":"MaxActiveUploads",
                     "active":"MaxActiveTorrents","queue":"QueueingSystemEnabled"}.items():
        value = session.get("Session\\"+name)
        if value is None:
            continue
        if key == "queue" and value in ("true","false"):
            result[key] = value == "true"
        elif key != "queue" and re.fullmatch(r"-?\d{1,7}",value):
            result[key] = int(value)
        else:
            raise ValueError
    return result


def public(rows):
    return endpoint(rows),stored()


def request(binding,key,path,values=None):
    conn = http.client.HTTPConnection("127.0.0.1",binding["port"],timeout=3)
    try:
        headers = {"Authorization":"Bearer "+key,"Referer":f"http://127.0.0.1:{binding['port']}/"}
        body = None
        if values is not None:
            if path == "app/setPreferences":
                if not values or not values.keys() <= QUEUE.keys() or any(
                        type(v) is not type(QUEUE_FIELDS[k][0]) or v not in QUEUE_FIELDS[k] for k,v in values.items()):
                    raise ValueError
                body = urlencode({"json":json.dumps({QUEUE[k]:v for k,v in values.items()})})
            elif (path == "transfer/setSpeedLimits" and values.keys() == FIELDS.keys() and
                  all(type(v) is int and v in FIELDS[k] for k,v in values.items())):
                body = urlencode({k:v*1024 for k,v in values.items()})
            else:
                raise ValueError
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        conn.request("POST" if body else "GET","/api/v2/"+path,body,headers)
        response = conn.getresponse()
        data = response.read(16385)
        if response.status != 200 or len(data) > 16384:
            raise ValueError
        return data.decode("utf8").strip()
    finally:
        conn.close()


def authenticate(binding,values,key):
    if (request(binding,key,"app/version") not in (VERSION,"v"+VERSION)
            or request(binding,key,"app/webapiVersion") != API):
        raise ValueError
    limits = json.loads(request(binding,key,"transfer/getSpeedLimits"))
    mode = request(binding,key,"transfer/speedLimitsMode")
    info = json.loads(request(binding,key,"transfer/info"))
    if (mode not in ("0","1") or limits.keys() != LIMITS.keys() or
            any(type(v) is not int or v % 1024 or v//1024 not in FIELDS[k] for k,v in limits.items())):
        raise ValueError
    prefix = "alt_" if mode == "1" else ""
    for direction in ("dl","up"):
        if (info[direction+"_rate_limit"] != limits[prefix+direction+"_limit"]
                or type(info[direction+"_info_speed"]) is not int or info[direction+"_info_speed"] < 0):
            raise ValueError
    return dict(values={k:v//1024 for k,v in limits.items()},alternative=mode=="1",
                down=info["dl_info_speed"],up=info["up_info_speed"])


def write(binding,key,before,after,expires):
    if expires and expires <= time.time():
        raise ValueError
    if after.keys() == QUEUE.keys():
        request(binding,key,"app/setPreferences",{k:v for k,v in after.items() if before[k]!=v})
    else:
        request(binding,key,"transfer/setSpeedLimits",after)
    deadline = time.monotonic()+6
    while True:
        disk = stored()
        if all(disk.get(k) == value for k,value in after.items() if before[k] != value):
            return
        if time.monotonic() >= deadline:
            raise ValueError
        time.sleep(.4)
