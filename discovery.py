import json
import ntpath
from pathlib import Path
import socket
import subprocess
import sys
import time

import network

HOST = socket.gethostname()
PS = r"C:\Program Files\PowerShell\7\pwsh.exe"
DOCKER = r"C:\Program Files\Docker\Docker\resources\bin\docker.exe"
ROOT = Path(__file__).parent
# Only request selected fields. Environment values and command lines stay in Docker.
FORMAT = """{{json .Id}},{{json .Name}},{{json .Image}},{{json .Config.Image}},{{json .State.Status}},{{if index .State "Health"}}{{json .State.Health.Status}}{{else}}null{{end}},{{json (index .Config.Labels "com.docker.compose.project")}},{{json (index .Config.Labels "com.docker.compose.service")}},{{json (index .Config.Labels "com.docker.compose.depends_on")}},{{json .NetworkSettings.Networks}},{{json .NetworkSettings.Ports}},{{json .Mounts}},[{{range .Config.Env}}{{json (index (split . "=") 0)}},{{end}}null],{{json .RestartCount}},{{json .State.StartedAt}}"""


def run(*args):
    return subprocess.run(args, capture_output=True, check=True, timeout=20,
                          encoding="utf8", creationflags=subprocess.CREATE_NO_WINDOW).stdout


def docker():
    ids = run(DOCKER, "--context", "desktop-linux", "ps", "-aq").split()
    if not ids:
        return []
    rows = run(DOCKER, "--context", "desktop-linux", "inspect", "--type", "container",
               "--format", FORMAT, *ids)
    return [json.loads("[" + line + "]") for line in rows.splitlines()]


def docker_stats():
    output = run(DOCKER, "--context", "desktop-linux", "stats", "--no-stream",
                 "--no-trunc", "--format", "{{json .}}")
    samples = {}
    for line in output.splitlines():
        item = json.loads(line)
        if item["CPUPerc"] == "--" or item["MemPerc"] == "--":
            continue
        samples["container:" + item["ID"]] = {
            "cpu": float(item["CPUPerc"].removesuffix("%")),
            "memory": float(item["MemPerc"].removesuffix("%")),
            "usage": item["MemUsage"], "network": item["NetIO"], "io": item["BlockIO"],
        }
    return samples


KUMA_QUERY = """
const {DatabaseSync} = require('node:sqlite');
const db = new DatabaseSync('/app/data/kuma.db', {readOnly:true});
db.exec('PRAGMA query_only=ON; PRAGMA busy_timeout=2000; PRAGMA trusted_schema=OFF');
const rows = db.prepare(`
    SELECT m.id, m.name, m.parent, m.type, m.active, m.interval,
           h.status, unixepoch(h.time) AS heartbeat, h.ping
    FROM monitor m LEFT JOIN heartbeat h ON h.id=(
        SELECT id FROM heartbeat WHERE monitor_id=m.id ORDER BY id DESC LIMIT 1
    ) LIMIT 5001
`).all();
db.close();
console.log(JSON.stringify(rows));
"""


def kuma():
    rows = json.loads(run(DOCKER, "--context", "desktop-linux", "exec", "local-uptime-kuma",
                          "node", "-e", KUMA_QUERY))
    if len(rows) > 5000:
        raise ValueError("Kuma inventory exceeds collection limit")
    return rows


def monitor_state(row, now):
    if row["active"] == 0:
        return "disabled"
    if row["active"] != 1 or not row["heartbeat"] or not row["interval"]:
        return "unknown"
    age = now - row["heartbeat"]
    if age < -60 or age > 2 * row["interval"]:
        return "stale"
    return {0: "down", 1: "up", 2: "pending", 3: "maintenance"}.get(row["status"], "unknown")


def wsl():
    import winreg
    running = subprocess.run([r"C:\Windows\System32\wsl.exe", "--list", "--running", "--quiet"],
                             capture_output=True, check=True, timeout=10,
                             creationflags=subprocess.CREATE_NO_WINDOW).stdout.decode("utf-16-le")
    names = {line.strip().casefold() for line in running.lstrip("\ufeff").splitlines()}
    rows = []
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Lxss") as base:
        for index in range(winreg.QueryInfoKey(base)[0]):
            key = winreg.EnumKey(base, index)
            with winreg.OpenKey(base, key) as item:
                name = winreg.QueryValueEx(item, "DistributionName")[0]
                rows.append(dict(name=name, key=key, version=winreg.QueryValueEx(item, "Version")[0],
                                 state="Running" if name.casefold() in names else "Stopped"))
    return rows


def graph(source, rows):
    if source in ("DNS", "Proxy"):
        return rows
    if source == "Network":
        return network.local_graph(rows)
    if source == "Events":
        return dict(nodes={}, edges=[], events=rows, observed=time.time())
    if source == "Stats":
        return dict(nodes={}, edges=[], samples=rows, observed=time.time())
    nodes, edges = {}, []

    def node(kind, name, key=None, **details):
        uid = kind + ":" + (key or name)
        nodes[uid] = dict(kind=kind, name=name, **details)
        return uid

    def edge(a, relation, b, **details):
        edges.append(dict(a=a, b=b, relation=relation, **details))

    if source == "Kuma":
        now = time.time()
        ids = {}
        for row in rows:
            kind = "group" if row["type"] == "group" else "monitor"
            ids[row["id"]] = node(kind, row["name"], str(row["id"]), state=monitor_state(row, now),
                                  check=row["type"], heartbeat=row["heartbeat"],
                                  intervalSeconds=row["interval"], pingMs=row["ping"])
        for row in rows:
            if row["parent"] in ids:
                edge(ids[row["id"]], "grouped under", ids[row["parent"]])
        return dict(nodes=nodes, edges=edges, observed=now)

    host = node("host", HOST)
    if source == "WSL":
        for row in rows:
            edge(node("wsl", **row), "registered on", host)
    elif source == "AWAC":
        edge(node("controller", "AWAC", **rows), "runs on", host)
    elif source == "Windows":
        resources = rows["resources"]
        total, free = resources["total"], resources["free"]
        sample = dict(cpu=int(resources["cpu"]), memory=round(100 * (total-free) / total, 2),
                      usage=f"{(total-free)/2**20:.2f} / {total/2**20:.2f} GiB")
        processes = {}
        for proc in rows.get("process", []):
            pid = proc["pid"]
            key = f"{HOST}:{pid}:{proc['created']}"
            uid = node("process", f"{proc['Name']} ({pid})", key, pid=pid,
                       created=proc["created"], workingSet=proc["workingSet"])
            processes[pid] = uid
            edge(uid, "runs on", host)
        for proc in rows.get("process", []):
            parent = processes.get(proc["parent"])
            if parent and proc["parent"] and nodes[parent]["created"] < proc["created"]:
                edge(processes[proc["pid"]], "started by", parent)
        for kind, items in rows.items():
            if kind in ("resources", "process", "serviceObserved"):
                continue
            for item in items:
                name = item["Name"]
                details = {k: v for k, v in item.items() if k != "Name"}
                actions = details.pop("actions", [])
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
                        edge(uid, "configured to launch" if role == "program" else "references script",
                             target, action=index)
        return dict(nodes=nodes, edges=edges, samples={host: sample}, observed=time.time())
    else:
        for cid, name, image, tag, state, health, project, service, deps, nets, ports, mounts, keys, restarts, started in rows:
            c = node("container", name.lstrip("/"), cid, state=state, health=health, tag=tag,
                     restarts=restarts, started=started, environment=sorted({key for key in keys if key}))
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
    return dict(nodes=nodes, edges=edges, observed=time.time())


AWAC = """
import json, sys
sys.path.insert(0, r'C:\\Program Files\\AWAC')
from win_pipe import client
reply = client('AWAC-Telemetry', {'action': 'telemetry'}, timeout=3)
if reply.get('ok') is not True:
    raise RuntimeError('Telemetry unavailable')
data = reply['result']
residency = data.get('Native residency') or {}
print(json.dumps({'state': data['Controller health'], 'transition': data.get('Transition'),
                  'availability': data.get('AI availability'), 'residency': residency.get('state'),
                  'profile': residency.get('profile')}))
"""


PROBES = {
    "Windows": lambda: json.loads(run(PS, "-NoProfile", "-File", ROOT / "WindowsInventory.ps1")),
    "Stats": docker_stats,
    "Network": lambda: json.loads(run(PS, "-NoProfile", "-File", ROOT / "NetworkInventory.ps1")),
    "Docker": docker,
    "Events": lambda: json.loads(run(PS, "-NoProfile", "-File", ROOT / "TaskEvents.ps1")),
    "AWAC": lambda: json.loads(run(sys.executable, "-I", "-c", AWAC)),
    "Kuma": kuma,
    "WSL": wsl,
    "Proxy": network.proxies,
    "DNS": lambda: network.dns_templates(*network.read_config(network.COREFILE)),
}
