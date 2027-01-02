"""Summary: Collect local inventory.
Description: Collect local inventory. Correlate Windows tasks, container events and hardware observations.
Name: discovery.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Application
Trigger: Collector import
Parameters: No CLI. Use the typed arguments of the requested operation.
Dependencies: Python and ctypes, datetime, functools, pathlib, subprocess, environment, probe, json, itertools, hmac, ntpath, os, stat, re, socket, sqlite3, threading, sys, time, winreg, xml, local_ai, network
Permissions: Collector user with access to windows and Docker inventory sources
Inputs: Windows and Docker inventory sources
Outputs: Normalized collector snapshots
Logging: Collector diagnostics and caller error handling
ExitCodes: Library functions return values or raise exceptions
SideEffects: Reads service state and invokes local collectors
Recovery: Refresh the unavailable inventory source
Example: Import discovery from the visualiser runtime
"""
import ctypes
from ctypes import wintypes
import json
from datetime import datetime, timezone
import itertools
import hmac
from functools import lru_cache
import ntpath
import os
import stat
import re
from pathlib import Path
import socket
import sqlite3
import subprocess
import threading
from subprocess import SubprocessError
import sys
import time
import winreg
import xml.etree.ElementTree as XML

from environment import WUD_IMAGE, OLLAMA_READINGS, PREFERENCES, compare_settings, compose_inventory, container_preferences, preferences
import local_ai
import network
from probe import run

HOST = socket.gethostname()
PROBE = r"C:\Program Files\HomeLab\Workers\HLV.Probe.exe"
PS = r"C:\Program Files\HomeLab\Workers\HLV.Inventory.exe"
DOCKER = r"C:\Program Files\Docker\Docker\resources\bin\docker.exe"
ROOT = Path(__file__).parent
# Export only exact matches against known non-secret preferences.
ENV_NAMES = """[{{range .Config.Env}}{{json (index (split . "=") 0)}},{{end}}null]"""
ENV_EMPTY = """[{{range .Config.Env}}{{$key := index (split . "=") 0}}{{if eq . (printf "%s=" $key)}}{{json $key}},{{end}}{{end}}null]"""
matches = " ".join(f'(eq . "{key}={value}")' for key, choices in PREFERENCES.items() for value in choices)
ENV_SELECTION = "{{range .Config.Env}}{{if or " + matches + "}}{{json .}},{{end}}{{end}}"
ollama_matches = " ".join(f'(eq . "{key}={value}")' for key,choices in OLLAMA_READINGS.items() for value in choices)
OLLAMA_SELECTION = "{{range .Config.Env}}{{if or " + ollama_matches + "}}{{json .}},{{end}}{{end}}"
OLLAMA_VALUES = '{{if eq .Name "/ollama" "/ollama-cpu"}}'+OLLAMA_SELECTION+'{{end}}'
FORMAT = """{{json .Id}},{{json .Name}},{{json .Image}},{{json .Config.Image}},{{json .State.Status}},{{if index .State "Health"}}{{json .State.Health.Status}}{{else}}null{{end}},{{json (index .Config.Labels "com.docker.compose.project")}},{{json (index .Config.Labels "com.docker.compose.service")}},{{json (index .Config.Labels "com.docker.compose.depends_on")}},{{json .NetworkSettings.Networks}},{{json .NetworkSettings.Ports}},{{json .Mounts}},""" + ENV_NAMES
FORMAT += """,{{json .RestartCount}},{{json .State.StartedAt}},{{json (index .Config.Labels "com.docker.compose.project.config_files")}},""" + ENV_EMPTY
FORMAT += """,{{json .HostConfig.Privileged}},[""" + ENV_SELECTION + OLLAMA_VALUES + "null]"
FORMAT += """,{{json (index .Config.Labels "com.docker.compose.config-hash")}},{{json .HostConfig.Memory}},{{json .HostConfig.MemorySwap}},{{json .HostConfig.RestartPolicy.Name}}"""
FORMAT += """,{{json .HostConfig.MemoryReservation}},{{json .HostConfig.NanoCpus}},{{json .HostConfig.CpuQuota}},{{json .HostConfig.CpuPeriod}},{{json .HostConfig.CpusetCpus}},{{json .State.OOMKilled}},{{json .HostConfig.PidsLimit}}"""
# Keep device IDs, driver options and host paths out of the collector.
FORMAT += """,[{{range .HostConfig.DeviceRequests}}[{{eq (json .Capabilities) `[["gpu"]]`}},{{.Count}},{{if .DeviceIDs}}true{{else}}false{{end}}],{{end}}null]"""
FORMAT += """,{{json .HostConfig.RestartPolicy.MaximumRetryCount}},{{json .HostConfig.AutoRemove}}"""

# Probe commands can contain credentials. Collect only configured timing and retry counts.
FORMAT += """,{{with (index .Config "Healthcheck")}}[{{json (index . "Interval")}},{{json (index . "Timeout")}},{{json (index . "StartPeriod")}},{{json (index . "Retries")}}]{{else}}null{{end}}"""


def probe_schedule(row,*,allow_no_grace=False):
    if len(row)<=33 or not row[33]:
        return {}
    interval,timeout,grace,retries = row[33]
    timings = dict(interval=interval,timeout=timeout)
    if grace or not allow_no_grace:
        timings["start_period"] = grace
    if not all(type(v)==int and v>0 and v%1000000000==0 for v in timings.values()) or not retries:
        return {}
    return {**{k:f"{v//1000000000}s" for k,v in timings.items()},"retries":str(retries)}


_script_analysis = {}
_task_definitions = []
_update_history = {}


def sample_gpu(resources):
    # The driver exposes the same counters without starting a child during logoff.
    nvml = ctypes.CDLL("nvml.dll", winmode=0x800)  # LOAD_LIBRARY_SEARCH_SYSTEM32
    if nvml.nvmlInit_v2():
        return
    try:
        device = ctypes.c_void_p()
        if nvml.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(device)):
            return
        activity = resources["activity"]
        rates = (ctypes.c_uint * 2)()
        memory = (ctypes.c_uint64 * 3)()
        value = ctypes.c_uint()
        if not nvml.nvmlDeviceGetUtilizationRates(device, rates):
            activity.update(gpu=rates[0], memoryBusy=rates[1])
        if not nvml.nvmlDeviceGetMemoryInfo(device, memory):
            activity["vram"] = memory[2] / 1048576
        if not nvml.nvmlDeviceGetTemperature(device, 0, ctypes.byref(value)):
            activity["gpuTemp"] = value.value
        if not nvml.nvmlDeviceGetPowerUsage(device, ctypes.byref(value)):
            activity["gpuPower"] = value.value / 1000
        if not nvml.nvmlDeviceGetPerformanceState(device, ctypes.byref(value)) and value.value < 16:
            resources["gpuState"] = f"P{value.value}"
    finally:
        nvml.nvmlShutdown()


def windows():
    global _script_analysis, _task_definitions, _update_history
    rows = json.loads(run(PS, "-NoProfile", "-File", ROOT / "WindowsInventory.ps1", "-ReuseAnalysis",
                          input_text=json.dumps(dict(scripts=_script_analysis,tasks=_task_definitions,
                                                     history=_update_history,python=PROBE))))
    _update_history = rows.get('updateWatch',{}).get('packageHistory',{})
    resources = rows["resources"]
    # SM_SHUTTINGDOWN is set while Windows tears down the user session.
    if resources.pop("awake",False) and not ctypes.windll.user32.GetSystemMetrics(0x2000):
        try:
            sample_gpu(resources)
        except (OSError, AttributeError):
            pass
    live = {"state","lastResult","missed","lastRun","nextRun","runDetails"}
    _task_definitions = [{k:v for k,v in task.items() if k not in live} for task in rows["task"]]
    # Keep only derived facts from the last inventory. The collector rechecks paths and hashes every read.
    _script_analysis = {ntpath.splitext(path)[1].lower()+":"+s["sha256"]: dict(s)
                        for path,s in rows["scripts"].items() if s["analysis"] in ("PowerShell AST","Python AST","VBScript literal paths")}
    return rows


LOG_READ = threading.Lock()
LOG_PATTERNS = [
    ("Out of memory",rb"\b(?:out of memory|oomkilled|memoryerror)\b"),
    ("Storage full",rb"\b(?:no space left on device|disk full|enospc)\b"),
    ("Permission denied",rb"\b(?:permission denied|access denied|eacces)\b"),
    ("Connection refused",rb"\b(?:connection refused|econnrefused)\b"),
    ("Connection lost",rb"\b(?:connection reset|econnreset|broken pipe)\b"),
    ("DNS lookup failed",rb"\b(?:enotfound|eai_again|no such host|name resolution failed)\b"),
    ("Certificate error",rb"\b(?:certificate verify failed|certificate has expired|unknown authority)\b"),
    ("Timeout",rb"\b(?:timed out|etimedout|timeoutexception|timeout error)\b"),
    ("HTTP server error",rb'HTTP/[123](?:\.[01])?[" ]+5\d\d\b'),
    ("Error",rb"\b(?:fatal|panic|exception|error|critical|err)\b"),
    ("Warning",rb"\b(?:warn|warning|wrn)\b"),
]
LOG_MATCH = re.compile(b"|".join(b"("+pattern+b")" for _,pattern in LOG_PATTERNS),re.I)
HEALTH_LOG = ('{{.State.Status}}{{println}}{{if .State.Health}}{{.State.Health.Status}}{{println}}{{range .State.Health.Log}}'
              '{{json .Start}} {{json .End}} {{.ExitCode}}{{println}}{{end}}{{end}}')


def log_counts(data):
    groups = {}
    lines = skipped = 0
    for line in data.split(b"\n"):
        if not line:
            continue
        stamp,_,message = line.partition(b" ")
        try:
            if not stamp.endswith(b"Z") or len(stamp)>32:
                raise ValueError
            at = datetime.fromisoformat(stamp.decode("ascii")).timestamp()
        except (ValueError,OSError,OverflowError):
            skipped += 1
            continue
        lines += 1
        hits = {match.lastindex-1 for match in LOG_MATCH.finditer(message)}
        if hits:
            label = LOG_PATTERNS[min(hits)][0]
            group = groups.setdefault(label,dict(category=label,count=0,first=at,last=at))
            group.update(count=group["count"]+1,first=min(at,group["first"]),last=max(at,group["last"]))
    return dict(lines=lines,skipped=skipped,limited=lines+skipped>=200,
                findings=sorted(groups.values(),key=lambda g:g["last"],reverse=True))


def container_logs(request,snapshot):
    uid = request.get("uid")
    if (set(request)!={"uid"} or not isinstance(uid,str) or not re.fullmatch("container:[a-f0-9]{64}",uid)
            or uid not in snapshot.get("sources",{}).get("Docker",{}).get("nodes",{})):
        raise ValueError("Select a discovered Docker container.")
    if not LOG_READ.acquire(blocking=False):
        raise ValueError("Another container log review is running. Retry shortly.")
    try:
        args = [DOCKER,"--context","desktop-linux"]
        history = run(*args,"inspect","--type","container","--format",HEALTH_LOG,uid[10:],timeout=5).strip().splitlines()
        if not history:
            raise ValueError
        state = history.pop(0)
        checks = []
        for entry in reversed(history[1:]):
            start,end,code = entry.split()
            a,b = (datetime.fromisoformat(json.loads(t)).timestamp() for t in (start,end))
            checks.append(dict(at=b,ms=round((b-a)*1000),exitCode=int(code)))
        result = dict(observed=time.time(),state=state,health=history[0] if history else "No probe",checks=checks)
        if state!="running" and history:
            result.update(lastHealth=history[0],health=None)
        # Docker uses both output streams. Bound bytes as well as the line count.
        with subprocess.Popen([*args,"logs","--timestamps","--since","1h","--tail","200",uid[10:]],
                              stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                              creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS) as child:
            watchdog = threading.Timer(6,child.kill)
            watchdog.start()
            try:
                data = child.stdout.read(524289)
                if len(data)>524288:
                    child.kill()
                    return dict(result,status="Size limit")
                if child.wait()!=0:
                    return dict(result,status="Unavailable")
            finally:
                watchdog.cancel()
        return dict(result,status="Read",**log_counts(data))
    except (SubprocessError,OSError,ValueError,OverflowError):
        raise ValueError("Docker evidence unavailable. Refresh the container and retry.") from None
    finally:
        LOG_READ.release()


def volume_inventory(result):
    command = (DOCKER, "--context", "desktop-linux", "volume", "ls")
    try:
        output = run(*command, "--format", '[{{json .Name}},{{json .Driver}},{{json .Scope}}]', timeout=5)
        listing = {name:(driver,scope) for name,driver,scope in map(json.loads,output.splitlines())}
        detached = set(run(*command, "--filter", "dangling=true", "-q", timeout=5).splitlines())
    except (OSError, SubprocessError, ValueError):
        result["volumeCoverage"] = "Mounts only"
        return
    consumers = {}
    for edge in result["edges"]:
        if edge["relation"] == "mounts" and edge["b"].startswith("volume:"):
            consumers.setdefault(edge["b"],set()).add(edge["a"])
    result["volumeCoverage"] = "Complete"
    nodes = result["nodes"]
    context = "context:desktop-linux"
    nodes[context] = dict(kind="context",name="desktop-linux")
    result["edges"].append(dict(a=context,relation="registered on",b="host:"+HOST))
    for name in sorted(listing.keys() | detached | {uid[7:] for uid in consumers}):
        uid = "volume:"+name
        node = nodes.setdefault(uid,dict(kind="volume",name=name))
        node["consumers"] = len(consumers.get(uid,()))
        if name in listing:
            result["edges"].append(dict(a=uid,relation="listed in",b=context))
            node["driver"],node["scope"] = listing[name]
        if name not in listing or (name in detached) == bool(node["consumers"]):
            node["state"] = "Recheck"
            result["volumeCoverage"] = "Changed during scan"
        else:
            node["state"] = "Unattached" if name in detached else "Referenced"


def docker():
    ids = run(DOCKER, "--context", "desktop-linux", "ps", "-aq").split()
    if not ids:
        return []
    rows = run(DOCKER, "--context", "desktop-linux", "inspect", "--type", "container",
               "--format", FORMAT, *ids)
    return [json.loads("[" + line + "]") for line in rows.splitlines()]


@lru_cache(maxsize=2)
def image_defaults(ids, ollama_ids=()):
    """Read only the immutable images in the current Environment view."""
    if not ids:
        return {}
    selection = ENV_SELECTION
    if ollama_ids:
        selection += "{{if eq .Id "+" ".join(map(json.dumps,ollama_ids))+"}}"+OLLAMA_SELECTION+"{{end}}"
    fmt = ",".join(("{{json .Id}}", ENV_NAMES, ENV_EMPTY, "["+selection+"null]"))
    output = run(DOCKER, "--context", "desktop-linux", "image", "inspect", "--format", fmt, *ids)
    defaults = {}
    for line in output.splitlines():
        image, keys, empty, matches = json.loads("[" + line + "]")
        if image not in ids:
            continue
        known = preferences(keys, matches)
        if image in ollama_ids:
            known.update(preferences(keys,matches,OLLAMA_READINGS))
        defaults[image] = {
            key: known.get(key, "Empty" if key in empty and keys.count(key)==1 else "Masked")
            for key in keys if key and re.fullmatch(r"[\w.-]{1,128}", key)
        }
    return defaults


def docker_stats():
    output = run(DOCKER, "--context", "desktop-linux", "stats", "--no-stream",
                 "--no-trunc", "--format", "{{json .}}")
    samples = {}
    for line in output.splitlines():
        item = json.loads(line)
        if item["CPUPerc"] == "--" or item["MemPerc"] == "--":
            continue
        used = re.match(r"^(\d+(?:\.\d+)?)(B|KiB|MiB|GiB|TiB)\s*/",item["MemUsage"])
        samples["container:" + item["ID"]] = {
            "usedBytes": round(float(used[1])*1024**("B","KiB","MiB","GiB","TiB").index(used[2])) if used else None,
            "cpu": float(item["CPUPerc"].removesuffix("%")),
            "memory": float(item["MemPerc"].removesuffix("%")),
            "pids": int(item["PIDs"]) if str(item.get("PIDs")).isdigit() else None,
            "usage": item["MemUsage"], "network": item["NetIO"], "io": item["BlockIO"],
        }
    ids = [uid[10:] for uid in samples if re.fullmatch(r"container:[a-f0-9]{64}",uid)]
    if ids and len(ids)<=1000:
        try:
            totals = run(PROBE,"-I","-B",ROOT/"probe.py",input_text=" ".join(ids),timeout=4)
            for line in totals.splitlines():
                cid,values = json.loads(line)
                if "container:"+cid in samples:
                    samples["container:"+cid]["counters"] = values
        except (OSError,SubprocessError,ValueError):
            pass
    return samples


KUMA_QUERY = """
const {DatabaseSync} = require('node:sqlite');
const db = new DatabaseSync('/app/data/kuma.db', {readOnly:true});
db.exec('PRAGMA query_only=ON; PRAGMA busy_timeout=2000; PRAGMA trusted_schema=OFF; BEGIN');
const rows = db.prepare(`
    SELECT m.id, m.name, m.parent, m.type, m.active, m.interval,
           CASE m.type WHEN 'port' THEN m.hostname WHEN 'http' THEN m.url END AS target,
           CASE m.type WHEN 'port' THEN m.port END AS port,
           h.status, unixepoch(h.time) AS heartbeat, h.ping
    FROM monitor m LEFT JOIN heartbeat h ON h.id=(
        SELECT id FROM heartbeat WHERE monitor_id=m.id ORDER BY id DESC LIMIT 1
    ) LIMIT 5001
`).all();
const monitors = new Set(rows.filter(m=>m.type !== 'group').map(m=>m.id));
let assignments = null;
try {
    const links = db.prepare(`
        SELECT mm.monitor_id, a.id, a.active, a.strategy, a.start_date, a.end_date, a.timezone
        FROM monitor_maintenance mm LEFT JOIN maintenance a ON a.id=mm.maintenance_id
        ORDER BY mm.monitor_id, a.id LIMIT 5001
    `).all();
    if (links.length<=5000 && links.every(r=>Number.isSafeInteger(r.id) && [0,1].includes(r.active))) {
        assignments = Object.create(null);
        const date = /^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}$/;
        for (const r of links) {
            const strategy = ['manual','single','cron','recurring-interval','recurring-weekday','recurring-day-of-month'].includes(r.strategy) ? r.strategy : 'other';
            const rule = {id:r.id,enabled:!!r.active,strategy};
            if (strategy==='single' && date.test(r.start_date) && date.test(r.end_date)) {
                rule.start = r.start_date;
                rule.end = r.end_date;
                if (r.timezone==='SAME_AS_SERVER') rule.zone = 'Kuma server';
            }
            (assignments[r.monitor_id] ??= []).push(rule);
        }
    }
} catch { /* Older Kuma schemas may still provide working heartbeat data. */ }
const history = [];
const reasons = [];
const taskFailures = new Map(__TASK_LABELS__);
function failure(msg) {
    if (!msg) return null;
    const task = /^.+ failed at [0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2} · exit (-?[0-9]{1,10}) [(](0x[0-9A-Fa-f]{8})[)] · /.exec(msg);
    if (task && (Number(task[1]) >>> 0) === Number(task[2])) {
        const text = msg.slice(task[0].length).replace(/ · WUD-V19-Automatic-[0-9]{8}-[0-9]{6}-[0-9]{3}[.]json$/, '');
        const label = taskFailures.get(text);
        return 'Task result '+task[2]+(label ? ' · '+label : '');
    }
    const http = /(?:status code|HTTP)[: ]+([45][0-9]{2})(?![0-9])/i.exec(msg);
    if (http) return 'HTTP '+http[1];
    if (/ECONNREFUSED|connection refused/i.test(msg)) return 'Connection refused';
    if (/ENOTFOUND|EAI_AGAIN|getaddrinfo/i.test(msg)) return 'DNS lookup failed';
    if (/ETIMEDOUT|timed? ?out|timeout/i.test(msg)) return 'Timeout';
    if (/ECONNRESET|socket hang up/i.test(msg)) return 'Connection reset';
    if (/certificate|ERR_TLS|SSL error/i.test(msg)) return 'TLS or certificate error';
    if (/ENETUNREACH|EHOSTUNREACH/i.test(msg)) return 'Unreachable';
    if (/No heartbeat|push.*not received/i.test(msg)) return 'Missed heartbeat';
    if (/keyword.*not found/i.test(msg)) return 'Missing keyword';
    if (/task/i.test(msg) && /age/i.test(msg)) {
        const code = /result[ :=]+(0x[0-9a-f]{1,8}|[0-9]{1,10})(?![0-9a-z])/i.exec(msg);
        if (code) return 'Task result '+code[1];
    }
    return null;
}
const since = Math.floor(Date.now()/1000)-86400;
let last = Number(process.argv[1]) || 0;
const at = Number(process.argv[2]);
const resume = Number(process.argv[3]) || 0;
const matches = db.prepare('SELECT 1 FROM heartbeat WHERE id=? AND unixepoch(time)=?');
if (last && (!matches.get(last,at) || (resume && !matches.get(resume,Number(process.argv[4]))))) last = 0;
let cursor = last ? [last,at] : null;
let limited = false;
const query = db.prepare(`
    SELECT id, monitor_id, unixepoch(time) AS stamp, status, ping, CASE WHEN status=0 THEN substr(msg,1,512) END AS failure
    FROM heartbeat WHERE id > ? AND id <= ? ORDER BY id DESC LIMIT ?
`);
// Read new checks first. The optional second pair identifies the first unprocessed older check.
function readChecks(low,high,budget,live) {
    let count = 0;
    for (const item of query.iterate(low,high,budget+1)) {
        if (live && (!cursor || cursor[0]===last) && Number.isSafeInteger(item.stamp)) cursor = [item.id,item.stamp];
        if (++count > budget) {
            if (cursor && item.stamp >= since) {
                cursor.push(item.id,item.stamp);
                limited = true;
            }
            break;
        }
        if (item.stamp < since || !monitors.has(item.monitor_id) || ![0,1,2,3].includes(item.status)) continue;
        const reason = failure(item.failure);
        if (reason) reasons.push([item.monitor_id,item.stamp,reason]);
        history.push([item.monitor_id,item.stamp,item.status,Number.isFinite(item.ping) && item.ping>=0 ? item.ping : null]);
    }
    return count;
}
if (process.argv[1]!=='latest') {
    const used = readChecks(last,Number.MAX_SAFE_INTEGER,120000,true);
    if (last && resume && !limited) readChecks(0,resume,Math.min(30000,120000-used),false);
}
const {createHash,createHmac,randomBytes} = require('node:crypto');
const pushChecks = {};
if (process.argv[1]!=='latest' || process.argv[2]==='bindings') {
    try {
        for (const {id,push_token} of db.prepare("SELECT id,push_token FROM monitor WHERE type='push' LIMIT 5000").iterate()) {
            if (typeof push_token!=='string' || push_token.length<16) continue;
            const nonce = randomBytes(16).toString('hex');
            pushChecks[id] = {nonce,proof:createHmac('sha256',push_token).update(nonce).digest('hex')};
        }
    } catch { /* Optional binding evidence. */ }
}
db.close();
for (const row of rows) {
    const {target, port} = row;
    delete row.target;
    delete row.port;
    if (!target) continue;
    try {
        const url = row.type === 'http' ? new URL(target) : null;
        if (url && !['https:', 'http:'].includes(url.protocol)) continue;
        const host = (url ? url.hostname : target).toLowerCase();
        const number = Number(url ? url.port || (url.protocol === 'https:' ? 443 : 80) : port);
        if (!/^[a-z0-9_.-]{1,253}$/.test(host) || !Number.isInteger(number) || number < 1 || number > 65535) continue;
        row.hostHash = createHash('sha256').update(host).digest('hex');
        row.latencyKey = createHash('sha256').update(JSON.stringify([row.id,row.name,row.type,target,number])).digest('hex');
        row.port = number;
        row.protocol = url ? url.protocol.slice(0,-1) : 'tcp';
    } catch {}
}
console.log(JSON.stringify({rows,history,reasons,cursor,limited,assignments,pushChecks}));
""".replace("__TASK_LABELS__", json.dumps([(text, pair[0]) for text, pair in network.TASK_FAILURES.items()]))


PUSH_CONFIG = Path("D:/Docker/Maintenance/Kuma-Collectors/monitors.json")


def push_bindings(checks):
    if not checks:
        return {}
    try:
        config = json.loads(network.read_config(PUSH_CONFIG)[0])["monitors"]
        if not isinstance(config,list) or len(config)>5000:
            return {}
        seen,bindings = set(),{}
        for item in config:
            mid = item["monitor_id"]
            if type(mid) is not int or mid in seen:
                return {}
            seen.add(mid)
            kind,target = item.get("kind"),item.get("target")
            if kind not in ("container","task","service","disk") or not isinstance(target,str) or not target:
                continue
            check = checks.get(str(mid))
            token = item.get("push_token")
            if not check or not isinstance(token,str) or len(token)<16:
                continue
            proof = hmac.digest(token.encode(),check["nonce"].encode(),"sha256").hex()
            if hmac.compare_digest(check["proof"],proof):
                bindings[mid] = network.push_key(kind,target)
        return bindings
    except (OSError,ValueError,TypeError,AttributeError,KeyError,RecursionError):
        return {}


def kuma(cursor=None, *, latest_only=False, bindings=False):
    args = ("latest","bindings") if bindings else ("latest",) if latest_only else tuple(map(str,cursor)) if cursor else ()
    batch = json.loads(run(DOCKER, "--context", "desktop-linux", "exec", "local-uptime-kuma",
                           "node", "-e", KUMA_QUERY, *args))
    if len(batch["rows"]) > 5000:
        raise ValueError("Kuma inventory exceeds collection limit")
    batch["pushBindings"] = push_bindings(batch.pop("pushChecks",{}))
    return batch


AWAC_CONTROLLER = Path("C:/Program Files/HomeLab/AWAC/Controller")
SYNC_LOG = AWAC_CONTROLLER / "state/whispersubs-monitor-v15/sync.log"
SYNC_PASS = "Maintenance verified by sync log"
SYNC_TASK = r"\HomeLab\Applications\AWAC\MaintainWhisperSubsMonitoring"
UPDATE_TASK = r"\HomeLab\System\Maintenance\InstallUpdates"
UPDATE_LOGS = Path.home()/"AppData/Local/ShahmMaintenance/Logs"


PACKAGE_VERSION = re.compile(r"[vV]?\d[\w.+-]{0,63}|N-\d{1,10}-g[a-f0-9]{1,40}-\d{8}",re.ASCII)


def upgrade_versions(lines,failures):
    headers = [i for i,line in enumerate(lines) if re.fullmatch(r"Name +Id +Version +Available +Source *",line)]
    if not headers:
        return
    start = headers[0]
    columns = [lines[start].index(name) for name in ("Id","Version","Available","Source")]
    versions = {}
    for line in lines[start+2:]:
        if not line.strip() or re.fullmatch(r"\d+ upgrades? available\.",line):
            break
        name,old,new = [line[a:b].strip() for a,b in zip(columns,columns[1:])]
        if line[columns[-1]:].strip()=="winget" and all(PACKAGE_VERSION.fullmatch(v) for v in (old,new)):
            versions.setdefault(name,[]).append((old,new))
    for item in failures:
        pairs = versions.get(item["package"],[])
        if len(pairs)==1:
            item["previous"],item["target"] = pairs[0]


def portable_link_conflicts(package):
    root = Path.home()/"AppData/Local/Microsoft/WinGet"
    suffix = "_Microsoft.Winget.Source_8wekyb3d8bbwe"
    folder = root/"Packages"/(package+suffix)
    catalog = folder/(folder.name+".db")
    links = root/"Links"
    conflicts = {}
    try:
        if (not catalog.is_file() or catalog.stat().st_size>2**20 or
                catalog.resolve(strict=True)!=catalog or links.resolve(strict=True)!=links):
            return {}
        db = sqlite3.connect(catalog.as_uri()+"?mode=ro&immutable=1",uri=True)
        try:
            db.execute("PRAGMA trusted_schema=OFF")
            if not db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='portable'").fetchone():
                return {}
            rows = db.execute("SELECT filepath,symlinktarget FROM portable WHERE filetype=3 LIMIT 32").fetchall()
        finally:
            db.close()
        for path,target in rows:
            link = Path(path)
            if (link.parent!=links or not re.fullmatch(r"[\w.-]{1,80}\.exe",link.name,re.ASCII|re.I)
                    or not Path(target).is_relative_to(folder) or ".." in Path(target).parts or not link.is_symlink()):
                continue
            actual = link.readlink()
            actual = Path(str(actual).removeprefix("\\\\?\\"))
            if not actual.is_relative_to(folder.parent) or ".." in actual.parts or actual.name!=link.name:
                continue
            other = actual.relative_to(folder.parent).parts[0]
            if other.lower().endswith(suffix.lower()) and other.lower()!=folder.name.lower():
                name = other[:-len(suffix)]
                if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}",name):
                    conflicts[link.name] = name
    except (OSError,sqlite3.Error,TypeError,ValueError,RuntimeError):
        return {}
    return conflicts


def chatgpt_registration():
    # The WinGet OpenAI.ChatGPT MSIX registers under the OpenAI.Codex family.
    names = (wintypes.LPWSTR * 8)()
    buffer = ctypes.create_unicode_buffer(2048)
    count, size = wintypes.UINT(len(names)), wintypes.UINT(len(buffer))
    status = ctypes.WinDLL("kernel32").GetPackagesByPackageFamily(
        "OpenAI.Codex_2p2nqsd0c76g0", ctypes.byref(count), names, ctypes.byref(size), buffer)
    if not status and count.value == 1:
        match = re.fullmatch(r"OpenAI\.Codex_([0-9]+(?:\.[0-9]+){3})_(?:x64|arm64)__2p2nqsd0c76g0",names[0])
        if match:
            return match[1]


def user_package_versions(runs):
    # Current registrations are independent of what the worker saw at run time.
    registrations = {}
    for run in runs:
        for item in run.get("upgradeFailures",[])+run.get("upgradeChecks",[]):
            package = item["package"]
            item.pop("userVersion",None)
            if item.get("code")=="0x8A150057":
                item.pop("linkConflicts",None)
                if conflicts:=portable_link_conflicts(package):
                    item["linkConflicts"] = conflicts
                item["result"] = "Shared aliases" if conflicts else "Removal failed"
            if package == "OpenAI.ChatGPT" and package not in registrations:
                try:
                    registrations[package] = chatgpt_registration()
                except (AttributeError,OSError):
                    registrations[package] = None
            elif package not in registrations:
                registrations[package] = None
                key = (r"Software\Microsoft\Windows\CurrentVersion\Uninstall"+"\\"+
                       package+"_Microsoft.Winget.Source_8wekyb3d8bbwe")
                try:
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,key) as handle:
                        value,kind = winreg.QueryValueEx(handle,"DisplayVersion")
                    if kind==winreg.REG_SZ and PACKAGE_VERSION.fullmatch(value):
                        registrations[package] = value
                except OSError:
                    pass
            if registrations[package]:
                item["userVersion"] = registrations[package]


VHDX_TASK = r"\HomeLab\Docker\Maintenance\CompactVirtualDisk"
VHDX_LOG = Path("D:/Docker/Maintenance/VHDX/coordination.log")


def vhdx_evidence(runs):
    failed = [r for r in runs if r.get("outcome")=="Action needs review" and "durationMs" in r]
    if not failed:
        return
    try:
        if not VHDX_LOG.is_file() or VHDX_LOG.resolve(strict=True)!=VHDX_LOG:
            return
        with VHDX_LOG.open("rb") as stream:
            size = stream.seek(0,2)
            stream.seek(max(0,size-131072))
            lines = stream.read(131072).decode("utf-8-sig",errors="replace").splitlines()
        entries = [(int(datetime.strptime(line[:19],"%Y-%m-%d %H:%M:%S").timestamp()),line[22:])
                   for line in lines if line[19:22]==" | "]
    except (OSError,ValueError,OverflowError):
        return
    for run in failed:
        start,end = run["start"]//1000,run["end"]//1000
        messages = [message for at,message in entries if start<=at<=end]
        if (not messages or messages[0]!="=== COORDINATED MAINTENANCE START ===" or
                messages[-1]!="=== COORDINATED MAINTENANCE FINISHED ===" or
                messages.count(messages[0])!=1 or messages.count(messages[-1])!=1 or
                "FAILED: Watchdogs did not drain: PIDs=; tasks=Docker Desktop Autostart" not in messages or
                "Recovery tasks paused. Starting core maintenance." in messages):
            continue
        paused = {m[8:] for m in messages if m.startswith("Paused: ")}
        restored = {m[10:] for m in messages if m.startswith("Restored: ")}
        run["compaction"] = dict(blocker="Docker Desktop Autostart",paused=len(paused),
                                 restored=len(paused & restored),engineResponded="Docker Engine is responding." in messages)


SONARR_WORKER = r"\HomeLab\Media\Sonarr\RecoverMetadata"
SONARR_WATCH = r"\HomeLab\Media\Sonarr\MonitorRecovery"
SONARR_LOGS = Path("D:/Docker/Automation/Sonarr-Stall-Recovery")


def sonarr_evidence(tasks):
    for task,file in ((SONARR_WORKER,"recovery.log"),(SONARR_WATCH,"kuma-watch.log")):
        runs = [r for r in tasks.get(task,[]) if "durationMs" in r]
        if not runs:
            continue
        path = SONARR_LOGS/file
        try:
            if path.resolve(strict=True)!=path or not path.is_file():
                continue
            with path.open("rb") as stream:
                offset = max(0,stream.seek(0,2)-65536)
                stream.seek(offset)
                lines = stream.read(65536).splitlines()[int(offset>0):]
        except (OSError,ValueError):
            continue
        first_scan = None
        for line in lines:
            if line[19:21]!=b"Z ":
                continue
            message = line[21:]
            if task==SONARR_WORKER:
                label = {b"Starting mode=AUTO-METADATA":"Scan started",
                         b"Recovery run complete.":"Scan completed"}.get(message)
            else:
                push = re.fullmatch(rb"PUSH status=(up|down) attempt=\d+ message=(.*)",message)
                if not push:
                    continue
                label = "Reported up" if push[1]==b"up" else "Reported down"
                if push[1]==b"down" and push[2]==b"Recovery worker log heartbeat older than 35 minutes":
                    label = "Scan stale (>35 min)"
            if not label:
                continue
            try:
                at = int(datetime.strptime(line[:20].decode("ascii"),"%Y-%m-%d %H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())*1000
            except (ValueError,OverflowError,OSError):
                continue
            if label=="Scan started" and first_scan is None:
                first_scan = at
            # Worker logs are UTC with whole-second precision.
            matches = [r for r in runs if r["start"]//1000<=at//1000<=r["end"]//1000]
            if len(matches)==1 and len(matches[0].get("sonarrLog",[]))<3:
                matches[0].setdefault("sonarrLog",[]).append(dict(at=at,label=label))
        for run in runs:
            labels = [entry["label"] for entry in run.get("sonarrLog",[])]
            if task==SONARR_WATCH and len(labels)==1:
                run.update(scanResult=labels[0],scanReview=labels[0]!="Reported up")
            elif task==SONARR_WORKER:
                if labels==["Scan started","Scan completed"]:
                    run["scanResult"] = "Scan completed"
                elif first_scan is not None and first_scan<run["start"] and not labels:
                    run["scanResult"] = "No matching scan"


HEVC_TASK = r"\HomeLab\Media\HEVC\CoordinateEncoding"
HEVC_LOGS = Path("D:/Services/HEVC/Logs/Unattended")


def hevc_evidence(runs,observed):
    starts = [r for r in runs if "start" in r]
    if not starts:
        return
    matches = {}
    windows = {}
    for run in starts:
        start = run["start"]//1000
        end = min(start+10,int(run.get("end",observed*1000)//1000))
        for second in range(start,end+1):
            first = datetime.fromtimestamp(second)
            windows.setdefault(first.strftime("%Y%m%d-%H%M%S"),[]).append((run,first))
    try:
        for path in HEVC_LOGS.glob("Run-????????-??????-*.log"):
            match = re.fullmatch(r"Run-(\d{8}-\d{6})-(\d{1,10})\.log",path.name)
            if match and len(windows.get(match[1],[]))==1:
                run,first = windows[match[1]][0]
                matches.setdefault(run["correlation"],[]).append((path,first,match[2]))
    except OSError:
        return
    for run in starts:
        files = matches.get(run["correlation"],[])
        if len(files)!=1:
            continue
        path,first,pid = files[0]
        try:
            if not path.is_file() or path.resolve(strict=True)!=path:
                continue
            with path.open("rb") as stream:
                header = stream.readline(512).decode("utf-8-sig").rstrip()
                prefix = f"[{first}] Start mode=RunOnce pid={pid} script="
                if header not in (prefix + r"D:\Services\HEVC\Workers\Invoke-HEVCUnattended.ps1",
                                  prefix + r"D:\Docker\Automation\Media-HEVC-Worker\Invoke-Media-HEVC-Unattended.ps1"):
                    continue
                size = stream.seek(0,2)
                stream.seek(max(0,size-65536))
                lines = stream.read(65536).decode("utf-8",errors="replace").splitlines()
            for i in range(len(lines)-1,-1,-1):
                line = lines[i]
                entry = re.fullmatch(r"\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\] (.+)",line)
                if not entry:
                    continue
                at = int(datetime.fromisoformat(entry[1]).timestamp())*1000
                if at<first.timestamp()*1000:
                    break
                if at>run.get("end",observed*1000):
                    continue
                if entry[2] in ("progress=continue","progress=end"):
                    # Only join consecutive fields from the same FFmpeg report.
                    prefix = "["+entry[1]+"] "
                    block = lines[i-4:i]
                    if len(block)!=4 or not all(s.startswith(prefix) for s in block):
                        break
                    sample = re.fullmatch(r"out_time=(\d{2,3}:[0-5]\d:[0-5]\d)\.\d{6} dup_frames=\d+ drop_frames=\d+ speed=(\d{1,5}(?:\.\d{1,4})?)x",
                                          " ".join(s[len(prefix):] for s in block))
                    if sample:
                        run["hevc"] = dict(at=at,label="FFmpeg sample" if entry[2]=="progress=continue" else "FFmpeg pass ended",
                                           mediaTime=sample[1],speed=float(sample[2]))
                    break
                label = next((label for prefix,label in (
                    ("DRAINED: ","Maintenance pause"),("SKIPPED: ","Run skipped"),("FAILED: ","Worker failed"),
                    ("RUN COMPLETE: ","Run complete"),("QUEUE EMPTY: ","Queue empty"),
                    ("GRACEFUL STOP: ","Stopped at boundary"),("CYCLE ","Cycle started"),
                    ("New validated episode file ID ","Staging validated"),("APPENDED COMMITTED history ID ","Commit recorded"),
                    ("CHILD COMPLETE: ","Child exited"),("STAGING ID ","Staging checked"),
                    ("ALREADY COMMITTED history ID ","Prior commit checked")) if entry[2].startswith(prefix)),None)
                if label:
                    run["hevc"] = dict(at=at,label=label)
                    break
        except (OSError,ValueError,OverflowError):
            continue


def update_failures(runs):
    for run in runs:
        if run["outcome"] not in ("Action needs review","Scheduler completed") or "durationMs" not in run or run.get("packageEvidence"):
            continue
        matches = []
        for second in range(run["start"]//1000,min(run["start"]//1000+6,run["end"]//1000+1)):
            path = UPDATE_LOGS/datetime.fromtimestamp(second).strftime("Updates-%Y-%m-%d_%H-%M-%S.log")
            try:
                if not path.is_file() or path.resolve(strict=True)!=path:
                    continue
                with path.open("rb") as stream:
                    data = stream.read(131073)
                if len(data)>131072:
                    continue
                lines = data.decode("utf-8-sig").splitlines()
                first,_,begin = lines[0].partition(" ")
                last,_,end = lines[-1].partition(" ")
                total = re.fullmatch(r"Upgrade failures: ([1-9]\d?)",end)
                if begin!="Starting Updates" or (not total and run["outcome"]!="Scheduler completed" and
                        not re.fullmatch(r"Verification incomplete: [1-9]\d?",end)):
                    continue
                a,b = datetime.fromisoformat(first),datetime.fromisoformat(last)
                if not a.tzinfo or not b.tzinfo or int(a.timestamp())!=second:
                    continue
                start,finish = int(a.timestamp()*1000),int(b.timestamp()*1000)
                if not run["start"]<=start<=finish<=run["end"] or sum(
                        other["start"]<=start<=other["end"] for other in runs if "durationMs" in other)!=1:
                    continue
                failures,checks = [],{}
                for line in lines:
                    verified = re.fullmatch(r"(\S+) Verification ([A-Za-z0-9][A-Za-z0-9._-]{0,99}): installed=(\S+) target=(\S+)",line)
                    if verified and verified[2] in checks:
                        stamp = datetime.fromisoformat(verified[1])
                        if not stamp.tzinfo or not a<=stamp<=b or not all(PACKAGE_VERSION.fullmatch(v) for v in verified.groups()[2:]):
                            break
                        checks[verified[2]].update(installed=verified[3],target=verified[4],
                            result="Target matched" if verified[3]==verified[4] else "Target differs")
                    match = re.fullmatch(r"(\S+) Package ([A-Za-z0-9][A-Za-z0-9._-]{0,99}) exit=(-?\d{1,10})",line)
                    if match:
                        stamp = datetime.fromisoformat(match[1])
                        if not stamp.tzinfo or not a<=stamp<=b or not -2**31<=int(match[3])<2**32:
                            break
                        if match[2] in checks or len(checks)+len(failures)>=100:
                            break
                        if int(match[3]):
                            failures.append(dict(package=match[2],code=f"0x{int(match[3]) & 0xffffffff:08X}"))
                        else:
                            checks[match[2]] = dict(package=match[2],code="0x00000000",result="Exit 0 only")
                else:
                    if total and len(failures)!=int(total[1]):
                        continue
                    if not total:
                        failures = []
                    upgrade_versions(lines,failures)
                    matches.append((failures,list(checks.values())))
            except (OSError,ValueError,OverflowError,IndexError):
                continue
        if len(matches)==1:
            failures,checks = matches[0]
            if failures:
                run["upgradeFailures"] = failures
            if checks:
                run["upgradeChecks"] = checks
            run["packageEvidence"] = True
    user_package_versions(runs)


def sync_records(*, previous=False, history=False):
    path = SYNC_LOG.with_suffix(".previous.log") if previous else SYNC_LOG
    limit = 576*1024 if history else 65536
    try:
        if path.resolve(strict=True) != path or not path.is_file():
            return None
        with path.open("rb") as stream:
            start = max(0,stream.seek(0,2)-limit)
            stream.seek(start)
            lines = stream.read(limit).splitlines()[int(start>0):]
    except (OSError,ValueError):
        return None
    result = []
    for line in lines[-12000 if history else -180:]:
        stamp,_,message = line.partition(b" ")
        passed = message==b"PASS: maintenance state verified"
        if not stamp.endswith(b"+00:00") or not (passed or message.startswith(b"HOLD: ")):
            continue
        try:
            at = int(datetime.fromisoformat(stamp.decode("ascii")).timestamp()*1000)
        except (ValueError,OverflowError,OSError):
            continue
        reason = message[6:]
        if passed:
            category = SYNC_PASS
        elif reason == b"Pipe read timeout":
            category = "Pipe read timeout"
        elif reason.startswith(b"[WinError 231]"):
            category = "Pipe busy"
        elif reason.startswith(b"[WinError 2]"):
            category = "File not found"
        else:
            category = "Other hold"
        result.append(dict(at=at,category=category))
    return result


def monitor_state(row, now):
    if row["active"] == 0:
        return "disabled"
    if row["active"] != 1 or not row["heartbeat"] or not row["interval"]:
        return "unknown"
    age = now - row["heartbeat"]
    if age < -60 or age > 2 * row["interval"]:
        return "stale"
    return {0: "down", 1: "up", 2: "pending", 3: "maintenance"}.get(row["status"], "unknown")


def virtual_disk(folder,filename):
    # Read host metadata only. Do not attach a disk or wake a distribution.
    folder = folder.removeprefix("\\\\?\\")
    if (not re.fullmatch(r"[A-Za-z]:\\[^:/]+",folder) or ".." in Path(folder).parts
            or not re.fullmatch(r"[\w .-]+\.vhdx",filename,re.I) or os.path.isreserved(filename)):
        raise ValueError
    path = Path(folder)/filename
    kernel = ctypes.WinDLL("kernel32",use_last_error=True)
    if kernel.GetDriveTypeW(path.anchor)!=3:
        raise ValueError
    for part in [*reversed(path.parents),path]:
        info = part.lstat()
        if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError
    if not stat.S_ISREG(info.st_mode):
        raise ValueError
    result = dict(hostVolume=path.drive.upper(),fileBytes=info.st_size,state="Present",
                  identity=f"{info.st_dev}:{info.st_ino}:{info.st_birthtime_ns}")
    high = wintypes.DWORD()
    kernel.GetCompressedFileSizeW.restype = wintypes.DWORD
    ctypes.set_last_error(0)
    low = kernel.GetCompressedFileSizeW(str(path),ctypes.byref(high))
    if low!=0xffffffff or not ctypes.get_last_error():
        result["allocatedBytes"] = (high.value<<32)+low
    return result


def wsl():
    running = run(r"C:\Windows\System32\wsl.exe","--list","--running","--quiet",timeout=10,encoding=None).decode("utf-16-le")
    names = {line.strip().casefold() for line in running.lstrip("\ufeff").splitlines()}
    rows = []
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Lxss") as base:
        try:
            default = winreg.QueryValueEx(base,"DefaultDistribution")[0]
        except OSError:
            default = None
        for index in range(winreg.QueryInfoKey(base)[0]):
            key = winreg.EnumKey(base, index)
            with winreg.OpenKey(base, key) as item:
                name = winreg.QueryValueEx(item, "DistributionName")[0]
                row = dict(name=name,key=key,version=winreg.QueryValueEx(item,"Version")[0],
                           state="Running" if name.casefold() in names else "Stopped")
                if isinstance(default,str) and default:
                    row["defaultDistribution"] = key.casefold()==default.casefold()
                for field,label in (("Flavor","flavor"),("OsVersion","osVersion"),("DefaultUid","defaultUid")):
                    try:
                        value = winreg.QueryValueEx(item,field)[0]
                    except OSError:
                        continue
                    if (field=="DefaultUid" and type(value) is int and 0<=value<2**32-1 or
                            field!="DefaultUid" and isinstance(value,str) and re.fullmatch(r"[A-Za-z0-9._+ -]{1,80}",value)):
                        row[label] = value
                rows.append(row)
                if row["version"]!=2:
                    continue
                try:
                    row["systemDisk"] = virtual_disk(winreg.QueryValueEx(item,"BasePath")[0],
                                                     winreg.QueryValueEx(item,"VhdFileName")[0])
                except (OSError,ValueError,TypeError,AttributeError):
                    row["diskStatus"] = "Registration or disk unavailable"
                if name=="docker-desktop":
                    try:
                        settings = Path(os.environ["APPDATA"])/"Docker"/"settings-store.json"
                        data = json.loads(network.read_config(settings)[0])
                        row["dataDisk"] = virtual_disk(data["CustomWslDistroDir"]+r"\disk","docker_data.vhdx")
                    except (OSError,ValueError,TypeError,KeyError,AttributeError):
                        row["dataStatus"] = "Configured data disk unavailable"
    return rows


WUD_REPORT = Path("D:/Docker/Maintenance/WUD-Custom-Updates/registry-status.json")
WUD_AUTOMATIC = WUD_REPORT.parent/"V19-Automatic"/"Reports"
WUD_GUARD = r"\HomeLab\Docker\WUD\MonitorScanAge"
WUD_TASK = r"\HomeLab\Docker\WUD\CoordinateAutomaticUpdates"
MOBILE_TASK = r"\HomeLab\Applications\AWAC\StartMobileHost"
CONTROLLER_TASK = r"\HomeLab\Applications\AWAC\StartController"
WUD_WAIT_LABELS = {
    MOBILE_TASK[1:]: "AWAC Mobile Web",
    SYNC_TASK[1:]: "WhisperSubs Kuma sync",
    HEVC_TASK[1:]: "HEVC coordinator",
    VHDX_TASK[1:]: "Docker disk compaction",
    r"HomeLab\Docker\Maintenance\MaintainStorage": "Docker storage maintenance",
    WUD_TASK[1:]: "WUD automatic updates",
    r"HomeLab\Docker\WUD\CoordinateManagedUpdates": "WUD managed updates",
    r"HomeLab\Docker\WUD\MaintainRecoveryRetention": "WUD recovery retention",
    r"HomeLab\Docker\WUD\RecoverRegistry": "WUD registry recovery",
    r"HomeLab\Docker\WUD\MaintainDatabaseBackups": "WUD database retention",
    r"HomeLab\Docker\WUD\BackupDatabase": "WUD database backup",
    r"HomeLab\Docker\Networking\MaintainSharedNetwork": "Docker shared network",
    CONTROLLER_TASK[1:]: "AWAC controller",
    r"HomeLab\Applications\AWAC\WaitForStartup": "AWAC startup",
    r"HomeLab\Applications\AWAC\RecoverController": "AWAC controller recovery",
    r"HomeLab\Applications\AWAC\ObserveMemory": "AWAC memory observer",
    r"HomeLab\Applications\AWAC\ReleaseGamingMemory": "HLV gaming memory relief",
    r"HomeLab\Applications\AWAC\ReleaseCacheMemory": "HLV cache relief",
    r"HomeLab\Applications\DynamicIslandStatus\PublishAWACStatus": "AWAC status",
    r"HomeLab\Media\HEVC\SendNotifications": "HEVC notifications",
    r"HomeLab\Media\HEVC\CleanTorrents": "HEVC torrent cleanup",
    r"HomeLab\Media\HEVC\ValidateEncoding": "HEVC validation",
    r"HomeLab\Media\HEVC\MaintainStaging": "HEVC staging retention",
    r"HomeLab\Media\HEVC\ConvertNextcloudMedia": "Nextcloud media conversion",
}
WUD_WAITS = tuple(WUD_WAIT_LABELS)
# Older receipts contain the former root task names. New runs report scheduler leaves.
WAIT_NAMES = {"AWAC-Mobile-Web": MOBILE_TASK[1:],
              "Custom - AWAC - WhisperSubs Kuma Maintenance": SYNC_TASK[1:],
              "Custom - Media - HEVC Unattended Coordinator": HEVC_TASK[1:]}
WAIT_NAMES.update({path.rsplit("\\", 1)[-1]: path for path in WUD_WAITS})
WUD_STATES = {
    "RegistryCheckFailed": "Registry check failed",
    "CheckFailed": "Check failed",
    "LocalDigestUnavailable": "Local digest unavailable",
    "SourceInputsUnresolved": "Source inputs unresolved",
    "SourceBaselineRequired": "Source baseline required",
    "Unresolved": "Unresolved",
    "DigestChangedReview": "Digest changed",
    "ObservedSourceChanged": "Source changed",
    "UpstreamUnchanged": "Upstream unchanged",
    "ObservedSourceUnchanged_BuildProvenanceUnverified": "Build unverified",
}
WUD_MODES = {"CustomSourcePending", "ManualRegistry", "NativeAIO", "LocalSource",
             "AutomaticRequestedNotEnabled", "CustomUpstream"}


def trial_result(doc):
    """Check V19 terminal evidence without retaining authorization material or paths."""
    after = doc.get("AfterOpenWebUI")
    attempts = doc.get("Attempts")
    if not isinstance(after,dict) or not isinstance(attempts,list):
        return None
    cid,image = after.get("Id"),after.get("ImageId")
    if not (isinstance(cid,str) and re.fullmatch("[0-9a-f]{64}",cid)
            and isinstance(image,str) and re.fullmatch("sha256:[0-9a-f]{64}",image)
            and after.get("State")=="running" and after.get("Health")=="healthy"
            and type(doc.get("CoordinatorExit")) is int and doc["CoordinatorExit"]==0
            and doc.get("BreakerPresent") is False and doc.get("UnrelatedContainerChanges")==[]
            and doc.get("ProductionApprovalPresentAfter") is False and doc.get("BridgeEnabledMarkerPresentAfter") is False):
        return None
    if doc["Status"]=="NoDeploymentPerformed":
        before = doc.get("BeforeOpenWebUI")
        if attempts or not isinstance(before,dict) or before.get("Id")!=cid or before.get("ImageId")!=image:
            return None
    elif doc["Status"]=="AutomaticRouteTrialPassed":
        if len(attempts)!=1 or not isinstance(attempts[0],dict):
            return None
        receipt = attempts[0]
        if (receipt.get("Container")!="open-webui" or receipt.get("IdentityMatches") is not True
                or receipt.get("Status")!="Healthy" or receipt.get("CandidateId")!=image):
            return None
    else:
        return None
    media_count = doc.get("MediaUpdates",0)
    if type(media_count) is not int or media_count < 0:
        return None
    if "MediaUpdates" in doc:
        media = doc.get("Media")
        if not isinstance(media,dict) or set(media)!={"local-sonarr","local-prowlarr","local-radarr","local-lidarr",
                                                    "local-audiobookshelf","kavita","qbittorrent"}:
            return None
        changed = [ref for ref in media.values() if ref!="Current"]
        if len(changed)!=media_count or any(not isinstance(ref,str) or not re.fullmatch(
                r"[a-z0-9./_-]+@sha256:[0-9a-f]{64}",ref) for ref in changed):
            return None
    return dict(container="container:"+cid,image="image:"+image,attempts=len(attempts)+media_count)


def automatic_reports():
    if WUD_AUTOMATIC.resolve(strict=True) != WUD_AUTOMATIC:
        raise ValueError("Linked report root")
    files = list(itertools.islice(WUD_AUTOMATIC.glob("WUD-V19-Automatic-*.json"),513))
    if len(files) > 512:
        raise ValueError("Unbounded report directory")
    reports = []
    for path in sorted(files,reverse=True)[:8]:
        if not re.fullmatch(r"WUD-V19-Automatic-\d{8}-\d{6}-\d{3}\.json",path.name):
            continue
        body,digest = network.read_config(path)
        doc = json.loads(body)
        if doc["Schema"] != 1 or doc["Apply"] is not True or doc["TrialOnly"] is not False:
            continue
        start = datetime.fromisoformat(doc["StartedUtc"])
        if not reports and doc.get("Status")=="TrialAuthorized" and "FinishedUtc" not in doc:
            # V19 publishes the authorization before replacing it with the terminal report.
            expires = datetime.fromisoformat(doc["ExpiresUtc"])
            if start.tzinfo and expires.tzinfo and start.timestamp() <= time.time() < expires.timestamp():
                continue
            raise ValueError("Invalid or expired coordinator trial")
        end = datetime.fromisoformat(doc["FinishedUtc"])
        if not start.tzinfo or not end.tzinfo or start > end or end.timestamp() > time.time()+60:
            raise ValueError("Invalid coordinator timestamps")
        states = {"PreflightBlocked":"Preflight blocked","TrialFailedOrWithheld":"Trial failed or withheld",
                  "AutomaticRouteTrialPassed":"Route trial passed","NoDeploymentPerformed":"No deployment performed"}
        state = states.get(doc["Status"], "Unrecognized result")
        evidence = {}
        if type(doc.get("StageRemoved")) is bool:
            evidence["stageRemoved"] = doc["StageRemoved"]
        if state in ("Route trial passed","No deployment performed"):
            trial = trial_result(doc)
            if trial:
                evidence["trial"] = trial
                if trial["attempts"]:
                    state = "Route trial passed"
            if not trial or not evidence.get("stageRemoved"):
                state = "Report needs review"
        error = doc.get("Error")
        timeout = isinstance(error,str) and error.startswith("Maintenance wait expired:")
        waits = error.partition(":")[2].strip().split(", ") if timeout else []
        waits = [WAIT_NAMES.get(item, item.lstrip("\\")) for item in waits]
        reports.append(dict(state=state,started=start.timestamp(),finished=end.timestamp(),file=path.name,
                            sha256=digest,timeout=timeout,waitingFor=[name for name in WUD_WAITS if name in waits],**evidence))
    return reports


WUD_QUERY = r"""
(async () => {
  const {WUD_AUTH_ADMIN_USER:user, WUD_AUTH_ADMIN_PASSWORD:password} = process.env;
  if (!user || !password) return console.log('null');
  const response = await fetch('http://127.0.0.1:10432/api/containers', {
    headers: {Authorization:'Basic ' + Buffer.from(user + ':' + password).toString('base64')},
    redirect:'error', signal:AbortSignal.timeout(3000)
  });
  if (!response.ok) return console.log(response.status);
  const rows = await response.json();
  if (!Array.isArray(rows) || rows.length > 512) throw Error();
  console.log(JSON.stringify(rows.map(r => [r.name, r.error ? null : r.updateAvailable])));
})().catch(() => process.exitCode = 1);
"""


def wud_api():
    args = (DOCKER,"--context","desktop-linux")
    fmt = '{{.Id}} {{.Image}} {{index .Config.Labels "com.docker.compose.project"}} {{index .Config.Labels "com.docker.compose.service"}}'
    try:
        uid, image, project, service = run(*args,"inspect","--type","container","--format",fmt,"wud",timeout=4).split()
        if (image,project,service)!=(WUD_IMAGE,"wud","wud") or not re.fullmatch("[a-f0-9]{64}",uid):
            return "Unverified", {}
        rows = json.loads(run(*args,"exec",uid,"node","-e",WUD_QUERY,timeout=6))
        if rows in (401,403):
            return "Access denied", {}
        if not isinstance(rows,list) or len(rows)>512:
            return "Unavailable", {}
        flags = {}
        for name,available in rows:
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}",name) or name in flags:
                return "Ambiguous", {}
            flags[name] = "Available" if available is True else "None reported" if available is False else "Unknown"
        return "Connected", flags
    except (OSError,SubprocessError,ValueError,TypeError,RecursionError):
        return "Unavailable", {}


def wud():
    modified = WUD_REPORT.stat().st_mtime
    body, _ = network.read_config(WUD_REPORT)
    if WUD_REPORT.stat().st_mtime != modified or modified > time.time()+60:
        raise ValueError("Unstable report timestamp")
    try:
        reports = automatic_reports()
    except (ValueError,TypeError,OSError,KeyError,RecursionError):
        reports = None
    return modified, json.loads(body), reports, wud_api()


def update_report(modified, rows, reports=(), api=("Unavailable",{})):
    status, flags = api
    if not isinstance(rows, list) or not 0 < len(rows) <= 512:
        raise ValueError("Unsupported coordinator report")
    nodes = {}
    for row in rows:
        name = row["Container"]
        uid = "update:" + name
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", name) or uid in nodes:
            raise ValueError("Ambiguous report entry")
        state = "Check failed" if row.get("Error") else WUD_STATES.get(row["Status"], "Unknown result")
        mode = row["Mode"] if row["Mode"] in WUD_MODES else "Unknown policy"
        nodes[uid] = dict(kind="update", name=name, state=state, policy=mode, modified=modified,
                          apiUpdate=flags.get(name,"Unlisted" if status=="Connected" else "Unavailable"),
                          review=state != "Upstream unchanged" or mode == "Unknown policy")
    if status=="Connected":
        for name,available in flags.items():
            if "update:"+name not in nodes:
                nodes["update:"+name] = dict(kind="update",name=name,state="Not in report",
                    apiUpdate=available,review=available!="None reported")
    if reports:
        last = reports[0]
        nodes["coordinator:wud-v19"] = dict(kind="coordinator",name="WUD automatic updates",**last,
            waitTimeouts=sum(r["timeout"] for r in reports),reportsChecked=len(reports),
            review=last["state"] not in ("Route trial passed","No deployment performed"))
    return dict(nodes=nodes, edges=[], observed=time.time(), reported=modified,
                api=dict(status=status,tracked=len(flags),available=list(flags.values()).count("Available")) if status=="Connected" else dict(status=status),
                automatic=reports or [], automaticUnavailable=reports is None)


PHOTO_OWNER = Path("D:/Docker/Maintenance/PhotoPrismBackup")
PHOTO_EXTERNAL = Path("F:/Backups/PhotoPrism")


def photo_policy():
    try:
        config = json.loads(network.read_config(PHOTO_OWNER/"config.json")[0])
        if Path(config["ExternalRoot"])!=PHOTO_EXTERNAL:
            return {},False
        keep = {"External":config["ExternalRetention"]}
        volume = ctypes.create_unicode_buffer(64)
        kernel = ctypes.WinDLL("kernel32")
        matches = (kernel.GetDriveTypeW(PHOTO_EXTERNAL.anchor)==3 and
                   kernel.GetVolumeNameForVolumeMountPointW(PHOTO_EXTERNAL.anchor,volume,len(volume)) and
                   volume.value.casefold()==config["ExpectedVolumeUniqueId"].casefold())
        return keep,bool(matches)
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return {},False


def photo_receipts(text):
    receipts = {}
    for block in text.split("=== BACKUP STARTED ===")[1:]:
        match = re.search(r"Verifying external SHA256 checksums\.\n[\d :\-]+ \| Verified (\d{1,9}) files\.",block)
        success = re.search(r"(?m)^([\d :\-]{19}) \| SUCCESS: F:\\Backups\\PhotoPrism\\(auto-\d{8}-\d{6})$",block)
        if match and success and match.end()<success.start() and "=== BACKUP FINISHED ===" in block[success.end():]:
            receipts[success[2]] = dict(verifiedFiles=int(match[1]),verifiedLocalTime=success[1])
    return receipts


def photo_sql(path):
    file = path/"database"/"photoprism.sql"
    if file.resolve(strict=True)!=file:
        raise ValueError("Redirected dump")
    info = file.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("Invalid dump")
    return file,[info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns]


def photo_copies(root,keep,receipts):
    if root.resolve(strict=True)!=root:
        raise ValueError("Unexpected backup root")
    candidates = list(itertools.islice(root.iterdir(),101))
    if len(candidates)>100:
        raise ValueError("Backup enumeration limit")
    rows = []
    for path in sorted(candidates,reverse=True):
        if not re.fullmatch(r"auto-\d{8}-\d{6}",path.name) or not path.is_dir() or path.resolve(strict=True)!=path:
            continue
        sections = [name for name in ("database","storage","deployment")
                    if (path/name).is_dir() and (path/name).resolve()==path/name]
        row = dict(name="PhotoPrism external / "+path.name,path=str(path),snapshotName=path.name,location="External",
                   sections=sections,modified=path.stat().st_mtime,state="Present",
                   integrity="Unknown",restoreTest="Unknown")
        if keep:
            row.update(keep=keep,rank=len(rows)+1)
            if len(rows)>=keep:
                row["state"] = "Over limit"
        if path.name in receipts:
            row.update(receipts[path.name],integrity="Job reported SHA256 match")
        try:
            _,identity = photo_sql(path)
            row.update(sqlIdentity=identity,sqlBytes=identity[2])
            checksum = path/"database"/"photoprism.sql.sha256"
            if checksum.resolve(strict=True)==checksum and checksum.stat().st_size<=68:
                value = checksum.read_text(encoding="ascii").strip().lower()
                if re.fullmatch("[0-9a-f]{64}",value):
                    row["sqlSha256"] = value
        except (OSError,ValueError):
            pass
        if len(sections)!=3 or row.get("sqlBytes",0)<1024 or not row.get("sqlSha256"):
            row["state"] = "Review"
        rows.append(row)
    return rows


def originals_copies():
    root = Path("F:/Backups/Nextcloud-Originals")
    if root.resolve(strict=True)!=root:
        raise ValueError("Unexpected originals root")
    candidates = list(itertools.islice(root.iterdir(),101))
    if len(candidates)>100:
        raise ValueError("Originals enumeration limit")
    script,_ = network.read_config(PHOTO_OWNER/"Backup-NextcloudOriginals.ps1")
    source = re.search(r"(?m)^\$s='([A-Za-z]:\\[^'\r\n]+)';\$r='F:\\Backups\\Nextcloud-Originals';",script)
    if not source or not re.search(r"(?m)^& robocopy\.exe \$s \$t /E ",script):
        return []
    rows = []
    for path in sorted(candidates,reverse=True):
        if not re.fullmatch(r"files-\d{8}-\d{6}",path.name) or path.resolve(strict=True)!=path or not path.is_dir():
            continue
        try:
            stamp = datetime.strptime(path.name,"files-%Y%m%d-%H%M%S").timestamp()
        except ValueError:
            continue
        rows.append(dict(name="Nextcloud originals / "+path.name,path=str(path),originals=True,
                         sourceFolder=source[1],namedAt=stamp,state="Present",integrity="Unknown",restoreTest="Unknown"))
        rows[-1].update(keep=1,rank=len(rows))
    return rows


def backups():
    keep,matched = photo_policy()
    try:
        log = PHOTO_OWNER/"Logs"/"backup.log"
        if log.resolve(strict=True)!=log or not log.is_file():
            raise ValueError
        with log.open("rb") as stream:
            stream.seek(max(0,os.fstat(stream.fileno()).st_size-131072))
            receipts = photo_receipts(stream.read(131072).decode("utf8","replace").replace("\r\n","\n"))
    except (OSError,ValueError):
        receipts = {}
    external = []
    if matched:
        try:
            external = photo_copies(PHOTO_EXTERNAL,keep.get("External"),receipts)
        except (OSError,ValueError):
            matched = False
    originals = []
    if matched:
        try:
            originals = originals_copies()
        except (OSError,ValueError):
            pass
    return external+originals


def tailscale():
    data = json.loads(run(r"C:\Program Files\Tailscale\tailscale.exe", "status", "--json"))
    if data["BackendState"] != "Running":
        raise ValueError("Tailscale unavailable")
    peers = [dict(name=p["HostName"], key=p["ID"], addresses=p["TailscaleIPs"],
                 state="Online" if p["Online"] else "Offline",
                 connection=("Direct" if p.get("CurAddr") else "Peer relay" if p.get("PeerRelay") else "DERP relay" if p.get("Relay") else "Unknown")
                 if p.get("Active") else "No active connection reported")
            for p in data["Peer"].values()]
    return dict(peers=peers,online=data["Self"]["Online"],tun=data["TUN"],
                addresses=data["Self"]["TailscaleIPs"],warnings=len(data.get("Health") or []))



CLEANUP_PEERS = {
    HEVC_TASK: "HEVC",
    WUD_TASK: "WUD V19",
    r"\HomeLab\Docker\WUD\CoordinateManagedUpdates": "Managed updates",
    r"\HomeLab\Media\HEVC\CleanTorrents": "Torrent cleanup",
    r"\HomeLab\Services\Nextcloud\BackupOriginals": "Nextcloud backup",
    r"\HomeLab\Services\PhotoPrism\BackupSnapshot": "PhotoPrism backup",
}


def cleanup_check(nodes,now):
    blockers = []
    for name,label in CLEANUP_PEERS.items():
        peer = nodes.get("task:"+name,{})
        state = peer.get("state")
        if state in ("Running","Queued"):
            job = dict(task=label,reason=state)
            if state=="Running" and peer.get("lastRun"):
                job["lastRun"] = peer["lastRun"]
            blockers.append(job)
            continue
        try:
            if state!="Ready" or not peer.get("registration") or not peer.get("dailyFixed") or not peer.get("schedule"):
                raise ValueError
            start = datetime.fromisoformat(peer["nextRun"]).astimezone()
            if start<=now:
                raise ValueError
            if start.timestamp()-now.timestamp()<=7200:
                blockers.append(dict(task=label,reason="Starts within 2 h",nextRun=peer["nextRun"]))
        except (KeyError,TypeError,ValueError,OverflowError,OSError):
            blockers.append(dict(task=label,reason="Schedule unverified"))
    return dict(checked=len(CLEANUP_PEERS),durationMinutes=120,blockers=blockers)


def cleanup_slot(minute):
    def clock(value):
        return f"{value//60%24:02}:{value%60:02}"
    return clock(minute)+"–"+clock(minute+120)


def cleanup_window(nodes):
    cleanup = nodes.get("task:"+VHDX_TASK,{})
    if not cleanup:
        return
    now = datetime.now().astimezone()
    cleanup["cleanupCheck"] = cleanup_check(nodes,now)
    if not cleanup.get("registration") or cleanup.get("state")!="Ready" or cleanup.get("timeout")!="PT2H":
        return
    try:
        next_run = datetime.fromisoformat(cleanup["nextRun"]).astimezone()
        if next_run<=now or next_run.second or next_run.microsecond or next_run.utcoffset()!=now.utcoffset():
            return
        starts = []
        for name,label in CLEANUP_PEERS.items():
            peer = nodes["task:"+name]
            if (not peer.get("registration") or not peer.get("dailyFixed") or not peer.get("schedule")
                    or peer["state"] not in ("Ready","Running","Queued")):
                return
            for trigger in peer["schedule"]:
                start = datetime.fromisoformat(trigger["start"]).astimezone()
                if start>now or start.microsecond:
                    return
                starts.append((start.hour*3600+start.minute*60+start.second,label))
    except (KeyError,ValueError,TypeError,OverflowError,OSError):
        return
    second = next_run.hour*3600+next_run.minute*60
    overlaps = sorted(((at-second)%86400,label,at) for at,label in starts if (at-second)%86400<7200)
    # Compare trigger times only. An earlier coordinator can still be running.
    review = dict(nextRun=cleanup["nextRun"],durationMinutes=120,
                  overlaps=[dict(task=label,time=f"{at//3600:02}:{at//60%60:02}"+(f":{at%60:02}" if at%60 else "")) for _,label,at in overlaps],
                  basis="Local scheduled starts only. Recheck running jobs before maintenance.")
    slots = []
    for minute in range(0,1440,15):
        point = minute*60
        if next_run.replace(hour=minute//60,minute=minute%60)<=now:
            continue
        margin = min(min((point-at)%86400,(at-point)%86400-7200) for at,_ in starts)
        if margin>=60:
            slots.append((margin//60,minute))
    if slots:
        review["minuteSlots"] = sorted(slots,key=lambda slot:-slot[0])
        review["candidateCount"] = len(slots)
        margin,minute = review["minuteSlots"][0]
        review.update(candidate=cleanup_slot(minute),marginMinutes=margin)
        # A running job can already disprove today's apparent gap between triggers.
        start = now.replace(hour=minute//60,minute=minute%60,second=0,microsecond=0)
        if start<=now:
            for job in cleanup["cleanupCheck"]["blockers"]:
                if job["reason"]!="Running" or not job.get("lastRun"):
                    continue
                try:
                    since = datetime.fromisoformat(job["lastRun"]).astimezone()
                except (ValueError,TypeError,OverflowError,OSError):
                    continue
                if since<=now and since.timestamp()<start.timestamp()+7200:
                    review.setdefault("observedOverlap",[]).append(job["task"])
    cleanup["cleanupWindow"] = review


def wud_hevc_overlap(nodes,events):
    """Compare the current or next HEVC start with recent completed durations."""
    worker = nodes.get("task:"+HEVC_TASK,{})
    update = nodes.get("task:"+WUD_TASK,{})
    if update.get("state")!="Ready" or worker.get("state") not in ("Ready","Running"):
        return
    try:
        check = datetime.fromisoformat(update["nextRun"]).timestamp()
        now = time.time()
        if check<=now:
            return
        active = False
        if worker["state"]=="Running" and worker.get("lastRun"):
            start = datetime.fromisoformat(worker["lastRun"]).timestamp()
            active = now-7*86400<=start<=now
        if not active:
            start = datetime.fromisoformat(worker["nextRun"]).timestamp()
            if not now<start<=check:
                return
    except (KeyError,TypeError,ValueError,OverflowError,OSError):
        return
    runs = [r for r in events.get("runs",{}).get(HEVC_TASK,[]) if r.get("durationMs",0)>0
            and now-7*86400<=r["start"]/1000<r["end"]/1000<=now]
    overlaps = [r for r in runs if start+r["durationMs"]/1000>check]
    if overlaps:
        longest = max(overlaps,key=lambda r:r["durationMs"])
        return dict(start=start,active=active,update=check,completed=len(runs),overlaps=len(overlaps),
                    longestMs=longest["durationMs"],sampleStart=longest["start"]/1000)


def cleanup_history(nodes,events):
    window = nodes.get("task:"+VHDX_TASK,{}).get("cleanupWindow",{})
    slots = window.pop("minuteSlots",[]) or [(m,h*60) for m,h in window.pop("slots",[])]
    if not slots or not events:
        return
    observed = events["observed"]
    spans = []
    for name,label in CLEANUP_PEERS.items():
        for run in events.get("runs",{}).get(name,[]):
            if not run.get("durationMs") or not observed-7*86400<=run["start"]/1000<run["end"]/1000<=observed:
                continue
            start = datetime.fromtimestamp(run["start"]/1000)
            end = datetime.fromtimestamp(run["end"]/1000)
            midnight = start.replace(hour=0,minute=0,second=0,microsecond=0)
            spans.append((label,(start-midnight).total_seconds(),(end-midnight).total_seconds(),start,end))
    window.update(historyAt=observed,completedRuns=len(spans),jobsWithHistory=len({s[0] for s in spans}),
                  peerCount=len(CLEANUP_PEERS))
    if events.get("gap",0)>observed-7*86400:
        window["historyGap"] = events["gap"]
    if not spans:
        return
    # Project each task's longest observed duration onto its other daily starts.
    estimates = []
    for name,label in CLEANUP_PEERS.items():
        duration = max((finish-begin for job,begin,finish,_,_ in spans if job==label),default=0)
        if duration>0:
            for trigger in nodes["task:"+name].get("schedule",[]):
                start = datetime.fromisoformat(trigger["start"]).astimezone()
                estimates.append((label,start.hour*3600+start.minute*60+start.second,duration))
    coordinated = None
    for index,(margin,minute) in enumerate(slots):
        point = minute*60
        projected = sorted({job for job,at,duration in estimates if (point-at)%86400<duration})
        conflicts = {}
        for label,begin,finish,start,end in spans:
            # Compare the same local clock hours, including jobs crossing midnight.
            if (begin<point+7200 and finish>point) or finish>point+86400 or begin+86400<point+7200:
                if label not in conflicts or start.timestamp()>conflicts[label]["start"]:
                    conflicts[label] = dict(task=label,start=start.timestamp(),end=end.timestamp())
        if coordinated is None and set(projected)|set(conflicts)=={"HEVC"}:
            starts = [at for job,at,duration in estimates if job=="HEVC" and (point-at)%86400<duration]
            if len(starts)==1:
                at = starts[0]
                coordinated = dict(time=cleanup_slot(minute),trigger=f"{at//3600:02}:{at//60%60:02}",
                                   previousDay=at>point,marginMinutes=margin)
        if index==0:
            if not conflicts and not projected:
                return
            if conflicts:
                window["recentOverlap"] = list(conflicts.values())
            if projected:
                window["projectedOverlap"] = projected
        elif not conflicts and not projected:
            if all(nodes["task:"+name].get("state")=="Ready" for name in CLEANUP_PEERS):
                window["alternative"] = dict(time=cleanup_slot(minute),marginMinutes=margin)
            return
    window["noGapAtObservedDurations"] = True
    if coordinated:
        window["coordinateHevc"] = coordinated


TASK_RESULT_HINTS = {
    0x80070001: "Windows reported an incorrect function. Check which action ran and its supported arguments.",
    0x80070002: "File missing. Check the program path, script and working folder under the task account.",
    0x80070003: "Path missing. Check the working folder and whether the task account can see the drive.",
    0x80070005: "Access denied. Check the task account's permissions on the program and its input files.",
    0x80070032: "Unsupported request. Check the action type and whether it supports this Windows version.",
    0x800700B7: "Already exists. Check the destination and overlapping runs before retrying.",
    0x800710E0: "Windows refused a request. Compare the trigger, task conditions and overlapping runs in the timeline.",
    0x80040154: "Class not registered. Check the COM handler and the owning application's installation.",
    0x80040111: "Class unavailable. Check the COM handler version and registration for the task account.",
}


def task_result_hint(result):
    try:
        code = int(str(result),0)
    except ValueError:
        return None
    if 0<code<=255:
        return f"Exit {code} is application-specific. Check the action and its log at the run time."
    return TASK_RESULT_HINTS.get(code)


def task_trigger(text):
    # The scheduler can omit start boundaries and return an unnamed trigger class.
    match = re.fullmatch(r"([A-Za-z]{0,48}) enabled=(True|False|) start=([0-9T.Z:+-]{0,48}) repeat=([P0-9DTHMS.]{0,32})",text)
    if not match:
        return dict(kind="Unknown")
    kind,enabled,start,repeat = match.groups()
    return dict(kind=kind or "Other",enabled=enabled=="True" if enabled else None,start=start or None,repeat=repeat or None)


def graph(source, rows):
    if source == "WUD":
        return update_report(*rows)
    if source in ("DNS", "Proxy"):
        return rows
    if source == "Network":
        result = network.local_graph(rows)
        for uid,node in result["nodes"].items():
            if node["kind"]=="interface":
                result["edges"].append(dict(a=uid,relation="attached to",b="host:"+HOST))
            if node["kind"]=="firewall" and "active" in node:
                result["edges"].append(dict(a=uid,relation="active on" if node["active"] else "configured on",b="host:"+HOST))
        return result
    if source == "Events":
        return dict(nodes={}, edges=[], events=rows["events"], syncRecords=rows.get("syncRecords"),
                    lostOverlap=rows.get("lostOverlap",False), observed=time.time())
    if source == "Stats":
        return dict(nodes={}, edges=[], samples=rows, observed=time.time())
    nodes, edges = {}, []

    def node(kind, name, key=None, **details):
        uid = kind + ":" + (key or name)
        nodes[uid] = dict(kind=kind, name=name, **details)
        return uid

    def edge(a, relation, b, **details):
        edges.append(dict(a=a, b=b, relation=relation, **details))

    if source in ("Backups", "Tailscale"):
        for row in rows["peers"] if source=="Tailscale" else rows:
            uid = node("backup" if source == "Backups" else "peer", **row)
            if source=="Tailscale":
                edge(uid,"active connection" if row.get("connection") in ("Direct","Peer relay","DERP relay") else "known peer of","host:"+HOST)
        result = dict(nodes=nodes, edges=edges, observed=time.time())
        if source=="Tailscale":
            result["local"] = {k:rows[k] for k in ("online","tun","addresses","warnings")}
        return result

    if source == "Ollama":
        catalog = node("catalog", "AWAC model catalog", "AWAC")
        for row in rows:
            uid = node("model", **row)
            edge(uid, "listed in", catalog)
            if row.get("device"):
                edge(uid, "placed on", node("device", row["device"]), epoch=row["epoch"])
        return dict(nodes=nodes, edges=edges, observed=time.time())

    if source == "Kuma":
        now = time.time()
        ids = {}
        batch = rows if isinstance(rows,dict) else dict(rows=rows)
        assignments = batch.get("assignments")
        rows = batch["rows"]
        for row in rows:
            kind = "group" if row["type"] == "group" else "monitor"
            ids[row["id"]] = node(kind, row["name"], str(row["id"]), state=monitor_state(row, now),
                                  check=row["type"], heartbeat=row["heartbeat"],
                                  intervalSeconds=row["interval"], pingMs=row["ping"])
            if row["type"]=="push" and row["id"] in batch.get("pushBindings",{}):
                nodes[ids[row["id"]]]["pushKey"] = batch["pushBindings"][row["id"]]
            if assignments and str(row["id"]) in assignments:
                nodes[ids[row["id"]]]["maintenanceRules"] = assignments[str(row["id"])]
            if row.get("hostHash"):
                nodes[ids[row["id"]]].update(hostHash=row["hostHash"], port=row["port"], protocol=row["protocol"])
                if row.get("latencyKey"):
                    nodes[ids[row["id"]]]["latencyKey"] = row["latencyKey"]
        for row in rows:
            if row["parent"] in ids:
                child,parent = ids[row["id"]],ids[row["parent"]]
                edge(child,"grouped under",parent)
                group = nodes[parent]
                if group["kind"]=="group" and child!=parent:
                    nodes[child]["groupName"] = group["name"]
                    counts = group.setdefault("childStates",{})
                    state = nodes[child]["state"]
                    counts[state] = counts.get(state,0)+1
                    if state=="down":
                        group.setdefault("downChildren",[]).append(nodes[child]["name"])
        return dict(nodes=nodes, edges=edges, observed=now, assignmentsAvailable=assignments is not None, cursor=batch.get("cursor"),
                    history=batch.get("history",[]), reasons=batch.get("reasons",[]), limited=batch.get("limited",False))

    host = node("host", HOST)
    if source == "WSL":
        for row in rows:
            info = dict(row)
            system = info.pop("systemDisk",None)
            data = info.pop("dataDisk",None)
            uid = node("wsl", **info)
            edge(uid, "registered on", host)
            for disk,label,role,relation in ((system,row["name"]+" system","WSL registration","system disk"),
                                             (data,"Docker data","Docker Desktop settings","configured data disk")):
                if disk:
                    meta = dict(disk)
                    key = meta.pop("identity")
                    edge(uid,relation,node("vhdx",label,key,role=role,**meta))
    elif source == "AWAC":
        edge(node("controller", "AWAC", **rows), "runs on", host)
    elif source == "Windows":
        resources = rows["resources"]
        total, free = resources["total"], resources["free"]
        cpu = resources.get("cpu")
        sample = dict(cpu=cpu if type(cpu) is int and 0<=cpu<=100 else None, memory=round(100 * (total-free) / total, 2),
                      usage=f"{(total-free)/2**20:.2f} / {total/2**20:.2f} GiB")
        nodes[host].update({k:resources[k] for k in ("logicalCpus","readyThreads","gpuState","cpuTempSource","cpuPowerSource") if resources.get(k) is not None})
        memory = resources.get("memoryCounters")
        if memory and all(type(memory.get(k)) is int and memory[k]>=0
                          for k in ("availableBytes","committedBytes","commitLimit","pagesIn","clock")) and memory["commitLimit"]:
            nodes[host]["memoryCounters"] = dict(memory,physicalBytes=total*1024)
        processes = {}
        for proc in rows.get("process", []):
            pid = proc["pid"]
            key = f"{HOST}:{pid}:{proc['created']}"
            uid = node("process", f"{proc['Name']} ({pid})", key, pid=pid,
                       created=proc["created"], workingSet=proc["workingSet"])
            if pid:
                nodes[uid].update({k:proc[k] for k in ("workload","handles","privateBytes","readBytes","writtenBytes","cpuTicks","gpu")
                                   if proc.get(k) is not None})
            processes[pid] = uid
            edge(uid, "runs on", host)
            gpu = nodes[uid].get("gpu",{})
            if gpu.get("engineId") and gpu.get("enginePercent"):
                adapter,index = gpu["engineId"].rsplit("_eng_",1)
                device = adapter.split("_")[1][-4:]
                label = f"GPU {device} · {gpu['engine']} engine {index}"
                engine = node("gpuEngine",label,HOST+":"+gpu["engineId"],engine=gpu["engine"],adapter=adapter)
                nodes[uid]["activeEngine"] = engine
                edge(uid,"active on GPU engine",engine)
        for proc in rows.get("process", []):
            parent = processes.get(proc["parent"])
            if parent and proc["parent"] and nodes[parent]["created"] < proc["created"]:
                edge(processes[proc["pid"]], "started by", parent)
        for kind, items in rows.items():
            if kind in ("resources", "process", "processTick", "serviceObserved", "serviceLinks", "scripts", "environment", "storage", "taskRead", "updateWatch"):
                continue
            for item in items:
                name = item["Name"]
                details = {k: v for k, v in item.items() if k != "Name"}
                actions = details.pop("actions", [])
                if kind=="task":
                    details["schedule"] = [task_trigger(t) for t in item.get("triggers",[])]
                    if hint:=task_result_hint(item.get("lastResult")):
                        details["resultHint"] = hint
                uid = node(kind, name, **details)
                edge(uid, "runs on" if kind != "disk" else "attached to", host)
                if kind == "service" and item.get("pid") and item["pid"] in processes:
                    process = processes[item["pid"]]
                    if nodes[process]["created"] <= rows["serviceObserved"]:
                        edge(uid, "hosted by", process)
                for index, action in enumerate(actions, 1):
                    for role, path in action.items():
                        if not path:
                            continue
                        key = ntpath.normcase(ntpath.normpath(path))
                        if not ntpath.isabs(path):
                            key = uid + ":" + key
                        target = node(role, path, key)
                        if role == "script":
                            nodes[target].update(rows.get("scripts", {}).get(path, {"analysis": "Not indexed"}))
                        edge(uid, "configured to launch" if role == "program" else "references script",
                             target, action=index)
        services = {n["name"].casefold():uid for uid,n in nodes.items() if n["kind"] in ("service","driver")}
        links = rows.get("serviceLinks")
        for uid in services.values():
            nodes[uid]["serviceCoverage"] = "Unavailable" if links is None else "Observed"
            if links is not None:
                nodes[uid].update(requires=0,dependents=0,runningDependents=0,otherRequirements=0,otherDependents=0)
        for consumer,required in sorted({(r["consumer"].casefold(),r["required"].casefold()) for r in links or []}):
            a,b = services.get(consumer),services.get(required)
            if a and b:
                edge(a,"requires "+nodes[b]["kind"],b)
                nodes[a]["requires"] += 1
                nodes[b]["dependents"] += 1
                if nodes[a].get("state")=="Running":
                    nodes[b]["runningDependents"] += 1
            elif a or b:
                # A failed driver read must leave the affected service partial.
                nodes[a or b]["serviceCoverage"] = "Partial"
                nodes[a or b]["otherRequirements" if a else "otherDependents"] += 1
        storage = rows.get("storage") or {}
        drives, partitions = {}, {}
        for item in storage.get("drives", []):
            drive = node("drive", item["model"], item["id"], Size=item["size"], state=item["status"])
            if item.get("physical") is True:
                nodes[drive]["physical"] = True
            if item.get("ssd") is True:
                nodes[drive]["ssd"] = True
            if item.get("io"):
                nodes[drive]["io"] = item["io"]
            if item.get("health") in (0,1,2,5):
                nodes[drive]["health"] = {0:"Healthy",1:"Warning",2:"Unhealthy",5:"Unknown"}[item["health"]]
            drives[item["index"]] = drive
            edge(drive, "attached to", host)
        for item in storage.get("partitions", []):
            drive = drives.get(item["DiskIndex"])
            if drive:
                part = node("partition", item["Name"], drive + ":" + str(item["StartingOffset"]), Size=item["Size"])
                partitions[item["Name"]] = (part, drive)
                edge(part, "located on", drive)
        for item in storage.get("volumes", []):
            uid = "disk:" + item["disk"]
            if item["partition"] in partitions:
                part, drive = partitions[item["partition"]]
                letters = nodes[drive].setdefault("letters",[])
                if item["disk"] not in letters:
                    letters.append(item["disk"])
                if uid in nodes:
                    nodes[uid]["driveId"] = drive
                    edge(uid, "located on", part)
        for item in storage.get("counters", []):
            uid = "disk:" + item["Name"]
            if uid in nodes:
                nodes[uid].update(readBytesPerSecond=item["DiskReadBytesPersec"],
                                  writeBytesPerSecond=item["DiskWriteBytesPersec"])
        cleanup_window(nodes)
        for item in nodes.values():
            item.pop("dailyFixed",None)
        nodes[host]["storageMapping"] = "Windows CIM" if storage else "Unavailable"
        indexed = {ntpath.normcase(ntpath.normpath(path)): data for path,data in rows.get("scripts",{}).items()}
        scripts = [uid for uid,n in nodes.items() if n["kind"]=="script"]
        for uid in scripts:
            for path in nodes[uid].pop("references", []):
                key = ntpath.normcase(ntpath.normpath(path))
                target = "script:" + key
                if target not in nodes:
                    nodes[target] = dict(kind="script", name=path, **indexed.get(key, {"analysis": "Not indexed"}))
                    scripts.append(target)
                if target != uid:
                    edge(uid, "mentions script", target)
        callers = {}
        for link in edges:
            if link["relation"] in ("references script","mentions script"):
                callers.setdefault(link["b"],set()).add(link["a"])
        for uid in scripts:
            sources = callers.get(uid,set())
            nodes[uid]["directTasks"] = sum(nodes[key]["kind"]=="task" for key in sources)
            nodes[uid]["mentionedBy"] = len(sources)-nodes[uid]["directTasks"]
        environment = {scope: sorted(k for k in keys if re.fullmatch(r"[\w().-]{1,128}", k))
                       for scope, keys in rows.get("environment", {}).items()}
        duplicates = {}
        for uid, item in nodes.items():
            if item.get("sha256"):
                duplicates.setdefault(item["sha256"], []).append(uid)
        for matches in duplicates.values():
            if len(matches) > 1:
                for uid in matches:
                    nodes[uid]["identicalScripts"] = [nodes[other]["name"] for other in matches if other != uid]
        return dict(nodes=nodes, edges=edges, samples={host: sample}, activity=resources.get("activity",{}), environment=environment, observed=time.time(),
                    offline=resources.get("offline",[]),processTick=rows.get("processTick"),taskRead=rows.get("taskRead","Full"),updateWatch=rows.get("updateWatch",{}))
    else:
        for row in rows:
            cid, name, image, tag, state, health, project, service, deps, nets, ports, mounts, keys, restarts, started = row[:15]
            c = node("container", name.lstrip("/"), cid, state=state, health=health, tag=tag,
                     restarts=restarts, started=started, environment=sorted({key for key in keys if key and re.fullmatch(r"[\w.-]{1,128}", key)}))
            if state!="running" and health:
                nodes[c].update(lastHealth=health,health=None)
            if len(row) > 15:
                nodes[c].update(emptyKeys=sorted(k for k in row[16] if k in nodes[c]["environment"] and keys.count(k)==1),
                                privileged=row[17])
            if len(row) >= 30:
                nodes[c].update(restartPolicy=row[22], oomKilled=row[28],
                                limits=dict(memory=row[20], swapTotal=row[21], reservation=row[23],
                                            nanoCpus=row[24], quota=row[25], period=row[26], cpus=row[27], pids=row[29]))
            if schedule:=probe_schedule(row,allow_no_grace=True):
                nodes[c]["probeSchedule"] = schedule
            if len(row)>30:
                requests = row[30][:-1]
                nodes[c]["gpuRequest"] = ("None" if not requests else "All" if requests==[[True,-1,False]] else
                                          "Selected" if all(gpu and (count>0 or ids) for gpu,count,ids in requests) else "Unclassified")
            edge(c, "runs on", host)
            edge(c, "uses image", node("image", image))
            if project and service:
                s = node("compose", project + "/" + service, declared=True)
                edge(s, "instantiated by", c)
                for dep in (deps or "").split(","):
                    if dep:
                        target = project + "/" + dep.split(":")[0]
                        if "compose:" + target not in nodes:
                            node("compose", target, declared=True)
                        edge(s, "depends on", "compose:" + target, condition=dep)
            for network_name, config in (nets or {}).items():
                edge(c, "joins", node("network", network_name, config.get("NetworkID")),
                     address=config.get("IPAddress"), aliases=sorted(set(config.get("Aliases") or []) | set(config.get("DNSNames") or [])))
            for port, bindings in (ports or {}).items():
                for binding in bindings or []:
                    endpoint = f"[{binding['HostIp']}]:{binding['HostPort']}/{port.split('/')[-1]}"
                    edge(c, "publishes", node("port", endpoint), internal=port)
            for mount in mounts or []:
                path = mount.get("Name") or mount.get("Source")
                if path:
                    edge(c, "mounts", node(mount["Type"], path),
                         destination=mount["Destination"], writable=mount["RW"])
    entries, gaps, files = compose_inventory([r for r in rows if len(r) > 15])
    skipped = sum(sum(reasons.values()) for reasons in gaps.values())
    values = {"container:"+r[0]: container_preferences(r) for r in rows if len(r) > 18}
    compare_settings(entries,nodes,values)
    return dict(nodes=nodes, edges=edges, observed=time.time(), environment=entries, skipped=skipped,
                preferences=values, choices=PREFERENCES, gaps=gaps, environmentFiles=files)


AWAC_CLIENT = f"""
import json, sys
sys.path.insert(0, {str(AWAC_CONTROLLER)!r})
from win_pipe import client
"""

AWAC = AWAC_CLIENT + """
reply = client('AWAC-Telemetry', {'action': 'telemetry'}, timeout=3)
if reply.get('ok') is not True:
    raise RuntimeError('Telemetry unavailable')
data = reply['result']
residency = data.get('Native residency') or {}
workloads = {k: data.get(k) == 'Open | 0 ticket(s)'
             for k in ('WhisperSubs', 'HEVC encoding', 'PhotoPrism', 'Nextcloud')}
maintenance = 'Kuma: Maintenance inactive' in data.get('Monitoring', '')
hold = next((reason for ready,reason in (
    (data.get('Controller health') == 'Ready flag set' and data.get('Transition') == 'Committed normal'
     and data.get('AI availability') == 'Enabled', 'Controller'),
    (data.get('Training lease') == 'None recorded' and maintenance, 'Maintenance'),
    (data.get('Ollama', '').startswith('Gateway Open | 0 active | not drained |'), 'Gateway'),
    (all(workloads.values()), 'Workload')) if not ready), None)
summary = {}
if (not hold and 'admission' in sys.argv) or 'review' in sys.argv:
    status = client('AWAC-Production', {'action':'status'}, timeout=3)
    storage = client('AWAC-Production', {'action':'native-storage-status'}, timeout=3)
    control, state = status['result'], storage['result']
    gates = state['gates']
    if 'review' in sys.argv and status['ok'] is True and storage['ok'] is True:
        for name in ('photoprism','hevc','whisper','gateway'):
            gate = state['gateway'] if name == 'gateway' else gates.get(name,{})
            closed = gate.get('closed')
            if name == 'gateway':
                if type(gate.get('admitting')) is not bool or type(gate.get('drained')) is not bool:
                    continue
                closed = gate['drained'] or not gate['admitting']
            if type(closed) is bool and type(gate.get('active')) is int and 0 <= gate['active'] < 1000000:
                summary[name] = dict(active=gate['active'],closed=closed)
    idle = (status['ok'] is True and storage['ok'] is True
            and control['mode'] == state['mode'] == 'normal' and control['ready'] is True
            and control['fault'] is False and control['target'] is None and state['fenced'] is False
            and state['gateway'] == {'admitting': True, 'active': 0, 'drained': False}
            and {'hevc','whisper','photoprism'} <= gates.keys()
            and all(gate == {'closed': False, 'active': 0} for gate in gates.values()))
    if not idle and not hold:
        hold = 'Admission'
policy = {name:residency[key] for key,name in (
    ('context','requestedContext'), ('rp_request_context','rpRequestContext'),
    ('rp_max_output_tokens','rpMaxOutputTokens'), ('rp_ram_reserve_mib','rpRamReserveMiB'),
    ('rp_ram_critical_mib','rpRamCriticalMiB'))
    if type(residency.get(key)) is int and 0 < residency[key] < 2**31}
if type(residency.get('rp_ram_percent')) is int and 0 < residency['rp_ram_percent'] <= 100:
    policy['rpRamPercent'] = residency['rp_ram_percent']
print(json.dumps({'briefHold': hold, 'state': data['Controller health'], 'gates': summary,
                  'pocketRisuOnline': residency.get('pocketrisu_online') if type(residency.get('pocketrisu_online')) is bool else None,
                  'qwen4': residency.get('qwen4') is True,
                  'policy': policy, 'pressureHold': residency.get('pressure_hold') is True,
                  'desired': residency.get('desired'), 'target': residency.get('target'),
                  'stable': (residency.get('can_change') is True and not residency.get('pressure_hold')
                             and not residency.get('stage') and not residency.get('blocker')
                             and not residency.get('rp_frontend_cleanup_pending')),
                  'workloads': [k + (' · idle / open' if v else ' · busy, closed or unknown') for k,v in workloads.items()],
                  'maintenance': 'Kuma inactive' if maintenance else 'Active or unknown',
                  'training': 'None recorded' if data.get('Training lease') == 'None recorded' else 'Reserved or unknown',
                  'transition': data.get('Transition'),
                  'availability': data.get('AI availability'), 'residency': residency.get('state'),
                  'profile': residency.get('profile')}))
"""


def gaming_relief(path, now):
    try:
        sample = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(sample, dict) or type(sample.get("at")) is not int or not 0 <= now - sample["at"] <= 360:
        return None
    # AWAC also holds Whisper for a large resident model outside games.
    if sample.get("gaming") is False and sample.get("large") is True and sample.get("stage") == "Whisper paused":
        return None
    if sample.get("stage") in ("Observing", "Return to 4B", "Waiting for 4B", "Waiting for idle workloads",
                               "Waiting for idle Whisper", "Whisper paused", "Recovering"):
        return sample["stage"]
    return None


def awac(*args):
    status = json.loads(run(PROBE, "-I", "-c", AWAC, *args))
    # AWAC also routes the small model in committed dual-runner profiles.
    desired, target = status.pop("desired"), status.pop("target")
    profile, state = status.get("profile"), status.get("residency")
    if target in ("normal","rp","large") and type(desired) is bool and desired == (target!="normal"):
        status["requestedProfile"] = target
    stable = status.pop("stable") and (
        (state=="unloaded" and desired is False and target==profile=="normal") or
        (state=="loaded" and desired is True and (
            (target=="rp" and profile in ("rp","rp-intel")) or target==profile=="large")))
    relief = gaming_relief(Path(r"C:\ProgramData\HomeLab\AWAC\gaming-pressure.json"), time.time())
    if relief:
        status["pressureHold"] = True
        status["briefHold"] = status["briefHold"] or "Gaming"
        status.setdefault("workloads", []).append("Gaming memory relief · " + relief)
    status["placementStable"] = stable
    if not stable and not status["briefHold"]:
        status["briefHold"] = "Placement"
    status["availableForBrief"] = status["briefHold"] is None
    return status


def admission():
    return awac("admission")


SCHEDULER_LOG = "Microsoft-Windows-TaskScheduler/Operational"
DEFENDER_TASK = r"\Microsoft\Windows\Windows Defender\Windows Defender Scheduled Scan"
UX_TASK = r"\Microsoft\Windows\UpdateOrchestrator\USO_UxBroker"
UX_PROGRAM = Path(r"C:\Windows\System32\MusNotification.exe")


class TaskSignal:
    """Wake the normal cursor reader for failures. Missed signals are covered by full scans."""
    def __init__(self):
        self.api = ctypes.WinDLL("wevtapi",use_last_error=True)
        self.api.EvtSubscribe.restype = wintypes.HANDLE
        self.kernel = ctypes.WinDLL("kernel32",use_last_error=True)
        self.kernel.CreateEventW.restype = wintypes.HANDLE
        self.signal = wintypes.HANDLE(self.kernel.CreateEventW(None,False,False,None))
        self.subscription = None

    def subscribe(self):
        if self.signal and not self.subscription:
            query = ("*[System[EventID=101 or EventID=111 or EventID=203] or "
                     "(System[EventID=201] and EventData[Data[@Name='ResultCode']!=0])]")
            self.subscription = wintypes.HANDLE(self.api.EvtSubscribe(
                None,self.signal,SCHEDULER_LOG,query,None,None,None,1))
            # The first EvtNext arms notifications. Drain until ERROR_NO_MORE_ITEMS on every wake.
            if self.subscription:
                self.kernel.SetEvent(self.signal)
                self.changed()  # The full scan immediately following subscription covers queued records.

    def changed(self):
        if not self.subscription or self.kernel.WaitForSingleObject(self.signal,0)!=0:
            return False
        batch = (wintypes.HANDLE*64)()
        count = wintypes.DWORD()
        changed = False
        for _ in range(8):
            if not self.api.EvtNext(self.subscription,len(batch),batch,0,0,ctypes.byref(count)):
                if ctypes.get_last_error()!=259:
                    self.api.EvtClose(self.subscription)
                    self.subscription = None
                return changed
            for handle in batch[:count.value]:
                self.api.EvtClose(wintypes.HANDLE(handle))
            changed = True
        self.kernel.SetEvent(self.signal)
        return True

    def close(self):
        if self.subscription:
            self.api.EvtClose(self.subscription)
        if self.signal:
            self.kernel.CloseHandle(self.signal)


@lru_cache(maxsize=1)
def collector_identity():
    identity = run(PS,"-NoProfile","-NonInteractive","-Command",
                   "$i=[Security.Principal.WindowsIdentity]::GetCurrent(); $i.Name; $i.User.Value",
                   timeout=5).splitlines()
    name,sid = identity
    if not name or not re.fullmatch(r"S-1-5-21-(?:\d+-){3}\d+",sid):
        raise ValueError("Unsupported collector account")
    return name.casefold(),sid


def task_event(xml):
    root = XML.fromstring(xml)
    system = root.find("{*}System")
    fields = {e.get("Name"):e.text for e in root.findall("{*}EventData/{*}Data")}
    task = fields.get("TaskName")
    if not task:
        return None
    created = datetime.fromisoformat(system.find("{*}TimeCreated").attrib["SystemTime"])
    if not created.tzinfo:
        raise ValueError("Undated scheduler event")
    correlation = system.find("{*}Correlation")
    activity = correlation.get("ActivityID") if correlation is not None else None
    row = dict(task=task,event=int(system.findtext("{*}EventID")),record=int(system.findtext("{*}EventRecordID")),
               run=fields.get("InstanceId") or fields.get("TaskInstanceId") or (activity.strip("{}").lower() if activity else None),
               result=fields.get("ResultCode"),at=int(created.timestamp())*1000+created.microsecond//1000)
    if (row["event"]==203 and task.casefold()==UX_TASK.casefold() and row["result"]=="2147942402"
            and (fields.get("ActionName") or "").casefold() in (
                r"%systemroot%\system32\musnotification.exe",str(UX_PROGRAM).casefold())):
        row["notificationLaunch"] = True
    if (row["event"]==201 and task==DEFENDER_TASK and row["result"] in ("2","2147942402")
            and re.fullmatch(r"C:\\ProgramData\\Microsoft\\Windows Defender\\Platform\\[\d.-]+\\MpCmdRun\.exe",
                             fields.get("ActionName") or "", re.I)):
        row["defenderScan"] = True
    if row["event"]==100 and task.casefold()==SYNC_TASK.casefold():
        context = (fields.get("UserContext") or "").casefold()
        if context in (r"nt authority\system","s-1-5-18"):
            row["syncSystem"] = True
        elif context:
            try:
                name,sid = collector_identity()
                if context in (name,sid.casefold()):
                    row["syncUser"] = True
            except (OSError,SubprocessError,ValueError):
                pass
    return row


def scheduler_records(anchor,*,task=None):
    ids = (100,101,102,107,110,111,118,119,200,201,203,328)
    query = "*[System["+" or ".join(f"EventID={n}" for n in ids)+"]]"
    if task in (UPDATE_TASK,HEVC_TASK,VHDX_TASK,WUD_GUARD,UX_TASK,DEFENDER_TASK,SONARR_WORKER):
        query += f"[EventData[Data[@Name='TaskName']='{task}']]"
    return event_records(SCHEDULER_LOG,query,task_event,20 if task else 500,anchor,allow_empty=bool(task))


def event_records(channel,query,parse,limit,anchor=None,*,allow_empty=True):
    api = ctypes.WinDLL("wevtapi",use_last_error=True)
    api.EvtQuery.restype = wintypes.HANDLE
    handle = wintypes.HANDLE(api.EvtQuery(None,channel,query,0x201))  # Channel path, newest first
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        rows = []
        buffer = ctypes.create_unicode_buffer(65536)
        event = wintypes.HANDLE()
        count,used,properties = wintypes.DWORD(),wintypes.DWORD(),wintypes.DWORD()
        deadline = time.monotonic()+18
        for _ in range(limit):
            if time.monotonic()>deadline:
                raise TimeoutError("Scheduler read timed out")
            if not api.EvtNext(handle,1,ctypes.byref(event),2000,0,ctypes.byref(count)):
                error = ctypes.get_last_error()
                if error==259 and (rows or allow_empty):  # ERROR_NO_MORE_ITEMS
                    break
                raise ctypes.WinError(error)
            try:
                if not api.EvtRender(None,event,1,ctypes.sizeof(buffer),buffer,ctypes.byref(used),ctypes.byref(properties)):
                    raise ctypes.WinError(ctypes.get_last_error())
                row = parse(buffer.value)
            finally:
                api.EvtClose(event)
            if row:
                rows.append(row)
                if (row["record"],row["at"])==anchor:
                    break
        return rows
    finally:
        api.EvtClose(handle)


def defender_events():
    def parse(xml):
        root = XML.fromstring(xml)
        system = root.find("{*}System")
        fields = {e.get("Name"):e.text for e in root.findall("{*}EventData/{*}Data")}
        created = datetime.fromisoformat(system.find("{*}TimeCreated").attrib["SystemTime"])
        if not created.tzinfo:
            raise ValueError("Undated scan event")
        return dict(record=int(system.findtext("{*}EventRecordID")),at=int(created.timestamp()*1000),
                    event=system.findtext("{*}EventID"),scan=fields.get("Scan ID"),
                    trigger=fields.get("Scan Trigger Index"),reason=fields.get("Stop Reason"),
                    index=fields.get("Stop Reason Index"),kind=fields.get("Scan Parameters"))

    channel = "Microsoft-Windows-Windows Defender/Operational"
    query = "*[System[EventID=1000 or EventID=1001 or EventID=1002]]"
    try:
        return event_records(channel,query,parse,40)
    except (OSError,ValueError,KeyError,XML.ParseError):
        return []


def defender_interruption(start,end):
    rows = defender_events()
    # Defender can log the stop just after Task Scheduler records the action exit.
    starts = [r for r in rows if r["event"]=="1000" and start<=r["at"]<=min(start+1000,end)
              and r["trigger"]=="55" and r["kind"]=="Quick Scan" and r["scan"]]
    if len(starts)!=1:
        return None
    begin = starts[0]
    for stop in rows:
        if (stop["event"]=="1002" and stop["scan"]==begin["scan"] and stop["index"]=="3"
                and stop["reason"]=="RPC connection rundown" and begin["at"]<=stop["at"]
                and abs(stop["at"]-end)<=1000):
            evidence = dict(startRecord=begin["record"],stopRecord=stop["record"],reason=stop["reason"])
            for done in rows:
                if (done["event"]=="1001" and done["scan"] and done["scan"]!=begin["scan"]
                        and done["kind"]=="Quick Scan" and any(r["event"]=="1000" and r["scan"]==done["scan"]
                        and stop["at"]<r["at"]<=done["at"] for r in rows)):
                    evidence["laterCompleted"] = done["at"]/1000
                    break
            return evidence


def defender_skip(start,end):
    rows = [r for r in defender_events() if start<=r["at"]<=end]
    if len(rows)!=2:
        return None
    stop,begin = rows
    if (begin["event"]=="1000" and begin["trigger"]=="55" and begin["scan"] and begin["scan"]==stop["scan"]
            and begin["at"]<=stop["at"] and stop["event"]=="1002" and stop["index"]=="4"
            and stop["reason"]=="Scheduled scan was skipped because the last successful scan was within the last 7 days"):
        return dict(startRecord=begin["record"],stopRecord=stop["record"],reason=stop["reason"])


def task_events(anchor=None):
    events = scheduler_records(anchor)
    lost = bool(anchor) and not any((e["record"],e["at"]) == anchor for e in events)
    return dict(events=events, syncRecords=sync_records(), lostOverlap=lost)


def network_inventory():
    args = (PS, "-NoProfile", "-File", ROOT / "NetworkInventory.ps1")
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f0Z")
    try:
        udp = network.udp_bindings()
    except (OSError,ValueError):
        rows = json.loads(run(*args))
    else:
        rows = json.loads(run(*args,"-SkipUdp"))
        rows["udp"] = udp
    rows["socketStart"] = started
    return rows


PROBES = {
    "Windows": windows,
    "Stats": docker_stats,
    "Events": task_events,
    "Network": network_inventory,
    "Docker": docker,
    "AWAC": awac,
    "Kuma": kuma,
    "Ollama": local_ai.catalog,
    "Backups": backups,
    "WUD": wud,
    "Tailscale": tailscale,
    "WSL": wsl,
    "Proxy": network.proxies,
    "DNS": lambda: network.dns_templates(*network.read_config(network.COREFILE)),
}
