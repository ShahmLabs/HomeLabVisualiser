"""Summary: Bounded reads of the local CoreDNS and Nginx Proxy Manager configuration.
Description: Correlate local endpoints and stage DNS configuration updates.
Name: network.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Application
Trigger: Collector import
Parameters: No CLI. Use the typed arguments of the requested operation.
Dependencies: Python and collections, pathlib, probe, ctypes, difflib, hashlib, ipaddress, json, ntpath, re, secrets, socket, struct, subprocess, time
Permissions: Collector user with access to coreDNS files, proxy metadata and socket observations
Inputs: CoreDNS files, proxy metadata and socket observations
Outputs: Network graph and configuration changes
Logging: Collector diagnostics and caller error handling
ExitCodes: Library functions return values or raise exceptions
SideEffects: Can commit reviewed DNS configuration
Recovery: Restore the previous configuration and check local resolution
Example: Import network from the visualiser runtime
"""
from collections import defaultdict
import configparser
import os
import ctypes
import difflib
import hashlib
import ipaddress
import json
import ntpath
from pathlib import Path
import re
import secrets
import socket
import struct
import subprocess
import time

from probe import run

_settings = configparser.ConfigParser(interpolation=None)
_settings.read(Path(__file__).with_name("hlv.local.ini"), encoding="utf-8-sig")
_docker = Path(os.getenv("HLV_DOCKER_ROOT") or _settings.get("network", "docker_root", fallback="D:/Docker"))
CALLBACK_IP = str(ipaddress.IPv4Address(os.getenv("HLV_CALLBACK_IP") or _settings.get("network", "callback_ip", fallback="192.0.2.3")))
COREFILE = _docker / "PrivateDNS/Corefile"
PROXY_DATA = _docker / "Volumes/nginx-proxy-manager/data"
HOSTNAME = r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*"


def udp_bindings():
    read = ctypes.WinDLL("iphlpapi").GetExtendedUdpTable
    groups = defaultdict(set)
    for family,layout in ((socket.AF_INET,"=4sII"),(socket.AF_INET6,"=16sIII")):
        row = struct.Struct(layout)
        size = ctypes.c_uint32(65536)
        for _ in range(4):
            buf = ctypes.create_string_buffer(size.value)
            error = read(buf,ctypes.byref(size),False,family,1,0)  # UDP_TABLE_OWNER_PID
            if error!=122:  # ERROR_INSUFFICIENT_BUFFER if endpoints changed between calls
                break
        if error:
            raise ctypes.WinError(error)
        count, = struct.unpack_from("=I",buf)
        if 4+count*row.size>len(buf):
            raise ValueError("Incomplete UDP table")
        for index in range(count):
            raw,*scope,port,pid = row.unpack_from(buf,4+index*row.size)
            address = socket.inet_ntop(family,raw)
            if scope and scope[0]:
                # On this Windows build the DWORD already matches the interface index in CIM and netstat.
                address += "%"+str(scope[0])
            groups[address,pid].add(socket.ntohs(port & 0xffff))
    return [dict(LocalAddress=addr,OwningProcess=pid,ports=sorted(ports))
            for (addr,pid),ports in groups.items()]


def read_config(path):
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("Unexpected configuration path")
    with path.open("rb") as stream:
        data = stream.read(256 * 1024 + 1)
    if len(data) > 256 * 1024:
        raise ValueError("Configuration exceeds size limit")
    return data.decode("utf-8-sig"), hashlib.sha256(data).hexdigest()


def dns_templates(text, digest):
    nodes = {}
    lines = [line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    for i, line in enumerate(lines):
        match = re.fullmatch(r"template\s+IN\s+A\s+(" + HOSTNAME + r")\s*\{", line)
        if not match or i + 3 >= len(lines):
            continue
        zone = match[1]
        pattern = 'match "^[^.]+[.]' + zone.replace(".", "[.]") + '[.]$"'
        answer = re.fullmatch(r'answer "\{\{ \.Name \}\} (\d+) IN A ([\d.]+)"', lines[i+2])
        if lines[i+1] != pattern or not answer or lines[i+3] != "}":
            continue
        name = "*." + zone.lower()
        if "dns:" + name in nodes:
            raise ValueError("Conflicting address templates")
        nodes["dns:" + name] = dict(name=name, kind="dns", address=str(ipaddress.IPv4Address(answer[2])),
                                    ttl=int(answer[1]), state="configured", file="Corefile", sha256=digest)
    if not nodes:
        raise ValueError("No supported CoreDNS A templates")
    return dict(nodes=nodes, edges=[], observed=time.time())


def commit_config(path, expected, data):
    commit_configs({path:(expected,data)})


def commit_configs(changes):
    """Keep the existing NTFS file identity, owner and ACL. No nontransactional fallback."""
    import msvcrt
    import os
    from ctypes import wintypes
    if not changes or any(p.resolve(strict=True)!=p for p in changes):
        raise ValueError("Linked configuration file")
    ktm = ctypes.WinDLL("ktmw32",use_last_error=True)
    kernel = ctypes.WinDLL("kernel32",use_last_error=True)
    ktm.CreateTransaction.restype = kernel.CreateFileTransactedW.restype = wintypes.HANDLE
    invalid = wintypes.HANDLE(-1).value
    tx = ktm.CreateTransaction(None,None,0,0,0,5000,None)
    if tx in (None,invalid):
        raise ctypes.WinError(ctypes.get_last_error())
    tx = wintypes.HANDLE(tx)
    try:
        for path,(expected,data) in changes.items():
            # Read/write, no concurrent writers or renames, existing file only, never follow a final link.
            handle = kernel.CreateFileTransactedW(str(path),0xc0000000,1,None,3,0x00200000,None,tx,None,None)
            if handle == invalid:
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                fd = msvcrt.open_osfhandle(handle,os.O_RDWR|os.O_BINARY)
            except OSError:
                kernel.CloseHandle(wintypes.HANDLE(handle))
                raise
            with os.fdopen(fd,"r+b") as stream:
                info = os.fstat(fd)
                if (info.st_size>262144 or info.st_nlink!=1 or info.st_file_attributes & 0x400 or
                        hashlib.sha256(stream.read(262145)).hexdigest()!=expected):
                    raise ValueError("Configuration changed or linked")
                stream.seek(0)
                stream.write(data)
                stream.truncate()
                stream.seek(0)
                if stream.read()!=data:
                    raise ValueError("Configuration transaction readback failed")
        if not ktm.CommitTransaction(tx):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel.CloseHandle(tx)


def ttl_layout(text, digest):
    templates = dns_templates(text,digest)
    nodes = templates["nodes"]
    zones = ("home.arpa","lab.home.arpa")
    if set(nodes)!={"dns:*."+zone for zone in zones}:
        raise ValueError("Unsupported DNS zones")
    lines = text.splitlines(keepends=True)
    content = [(i,line.strip()) for i,line in enumerate(lines) if line.strip()]
    expected = []
    positions = {}
    for zone in zones:
        key = "dns:*."+zone
        node = nodes[key]
        expected.extend([zone+":53 {","errors","reload 30s 5s"])
        for kind in ("A","AAAA","HTTPS"):
            expected.extend(["template IN "+kind+" "+zone+" {",
                             'match "^[^.]+[.]'+zone.replace(".","[.]")+'[.]$"'])
            if kind=="A":
                positions[key] = len(expected)
                expected.append('answer "{{ .Name }} %d IN A %s"'%(node["ttl"],node["address"]))
            else:
                expected.append("rcode NOERROR")
            expected.append("}")
        expected.append("}")
    # Permit only the approved Interactsh forwarding zone.
    callback = [
        "callbacks.lab.home.arpa:53 {",
        "errors",
        "reload 30s 5s",
        f"forward . {CALLBACK_IP}:8053",
        "}",
    ]
    actual = [line for _,line in content]
    if actual[-len(callback):] == callback:
        expected.extend(callback)
    if [line for _,line in content]!=expected or any(c in text for c in "\v\f\x85\u2028\u2029"):
        raise ValueError("Corefile differs from the approved DNS configuration")
    return templates,{key:content[pos][0] for key,pos in positions.items()}


def ttl_patch(text, digest, uid, ttl, *, include_bytes=False):
    if type(ttl) is not int or not 0 <= ttl <= 2147483647:
        raise ValueError("Enter a TTL from 0 to 2147483647 seconds")
    templates,positions = ttl_layout(text,digest)
    nodes = templates["nodes"]
    if uid not in nodes:
        raise ValueError("Unsupported DNS zone")
    old = nodes[uid]["ttl"]
    if ttl==old:
        raise ValueError("Choose a different TTL")
    index = positions[uid]
    lines = text.splitlines(keepends=True)
    changed = lines.copy()
    changed[index] = lines[index].replace(f" {old} IN A ",f" {ttl} IN A ")
    candidate = "".join(changed)
    if dns_templates(candidate,digest)["nodes"]!={**nodes,uid:dict(nodes[uid],ttl=ttl)}:
        raise ValueError("TTL change could not be isolated")
    encoding = "utf-8" if hashlib.sha256(text.encode()).hexdigest()==digest else "utf-8-sig"
    if hashlib.sha256(text.encode(encoding)).hexdigest()!=digest:
        raise ValueError("Corefile fingerprint changed")
    if include_bytes:
        return text.encode(encoding),candidate.encode(encoding)
    return templates,dict(zone=nodes[uid]["name"],before=old,after=ttl,line=index+1,sha256=digest,
        proposedSha256=hashlib.sha256(candidate.encode(encoding)).hexdigest(),
        patch="".join(difflib.unified_diff(lines,changed,"a/Corefile","b/Corefile",n=1)))


def local_dns_answer(template, protocol, *, loopback_port=None):
    """Check one authoritative A answer on this host only, without using the system resolver."""
    address = template["address"]
    labels = ("hv-check." + template["name"][2:]).split(".")
    if (ipaddress.IPv4Address(address) not in ipaddress.IPv4Network("100.64.0.0/10")
            or sum(len(label)+1 for label in labels)>254 or any(not 1<=len(label)<=63 for label in labels)):
        raise ValueError("Unsupported local DNS template")
    question = b"".join(bytes([len(label)])+label.encode("ascii") for label in labels)+b"\0\0\1\0\1"
    tx = secrets.token_bytes(2)
    request = tx + struct.pack("!5H",0,1,0,0,0) + question
    tcp = protocol=="TCP"
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM if tcp else socket.SOCK_DGRAM) as sock:
        sock.settimeout(0.6)
        host = address if loopback_port is None else "127.0.0.1"
        sock.bind((host,0))
        sock.connect((host,53 if loopback_port is None else loopback_port))
        if tcp:
            deadline = time.monotonic()+0.6
            def read(size):
                data = b""
                while len(data)<size:
                    remaining = deadline-time.monotonic()
                    if remaining<=0:
                        raise TimeoutError
                    sock.settimeout(remaining)
                    chunk = sock.recv(size-len(data))
                    if not chunk:
                        raise ValueError("Incomplete DNS response")
                    data += chunk
                return data
            sock.sendall(struct.pack("!H",len(request))+request)
            size, = struct.unpack("!H",read(2))
            if size>1024:
                raise ValueError("Unexpected DNS message size")
            response = read(size)
        else:
            sock.sendall(request)
            response = sock.recv(1024)
    # Accept only the echoed question and a single authoritative IN A answer.
    header = tx + struct.pack("!5H",0x8400,1,1,0,0)
    answer = response[len(request):]
    if (not response.startswith(header+question) or len(answer)<16
            or answer[:-10] not in (question,b"\xc0\x0c\0\1\0\1") or answer[-6:-4]!=b"\0\4"):
        raise ValueError("Unexpected DNS answer")
    return dict(addressMatches=socket.inet_ntoa(answer[-4:])==address,ttl=struct.unpack("!I",answer[-10:-6])[0])


def proxy_config(text, filename, digest):
    # Only accept the generated root location. Never evaluate variables or includes.
    def single(pattern):
        matches = re.findall(r"^[ \t]*" + pattern + r"[ \t]*;[ \t]*$", text, re.MULTILINE)
        if len(matches) != 1:
            raise ValueError("Unsupported or conflicting proxy directive")
        return matches[0]

    text = text.replace("\r\n", "\n")
    names = single(r"server_name[ \t]+([\w ._-]+)").lower().split()
    scheme = single(r"set[ \t]+\$forward_scheme[ \t]+(https?)")
    target = single(r'set[ \t]+\$server[ \t]+"(' + HOSTNAME + ')"').lower()
    port = int(single(r"set[ \t]+\$port[ \t]+(\d{1,5})"))
    if not 0 < port < 65536 or not names or not all(re.fullmatch(HOSTNAME, n) for n in names):
        raise ValueError("Invalid proxy target")
    if not re.search(r"(?m)^\s*location\s+/\s*\{[^{}]*?include\s+conf\.d/include/proxy\.conf;", text):
        raise ValueError("Unrecognized proxy location")
    listeners = re.findall(r"(?m)^[ \t]*listen[ \t]+(80|443)(?:[ \t]+ssl)?;", text)
    tls = bool(re.search(r"(?m)^\s*listen\s+443\s+ssl\s*;", text))
    cert = re.findall(r"(?m)^\s*ssl_certificate\s+/data/custom_ssl/(npm-\d+)/fullchain\.pem;", text)
    return {f"proxy:{filename}:{name}": dict(kind="proxy", name=name, upstream=target,
            listeners=list(map(int, listeners)), certificate=cert[0] if tls and len(cert) == 1 else None,
            scheme=scheme, port=port, tls=tls, file=filename, sha256=digest, state="configured")
            for name in names}


DECODE_CERTS = """
$ErrorActionPreference = 'Stop'
$certs = [Console]::In.ReadToEnd() | ConvertFrom-Json -AsHashtable
$result = @{}
foreach ($name in $certs.Keys) {
    try {
        $leaf = [Security.Cryptography.X509Certificates.X509Certificate2]::CreateFromPem($certs[$name].pem)
        $matchesByHost = @{}
        foreach ($hostname in $certs[$name].hosts) {
            try { $matchesByHost[$hostname] = $leaf.MatchesHostname($hostname,$true,$false) } catch { continue }
        }
        $result[$name] = @{
            matches = $matchesByHost
            validFrom = ([DateTimeOffset]$leaf.NotBefore).ToUnixTimeSeconds()
            expires = ([DateTimeOffset]$leaf.NotAfter).ToUnixTimeSeconds()
            sha256 = $leaf.GetCertHashString([Security.Cryptography.HashAlgorithmName]::SHA256)
        }
        $leaf.Dispose()
    } catch { continue }
}
ConvertTo-Json -InputObject $result -Compress
"""


_certificate_metadata = {}


def certificates(hosts):
    global _certificate_metadata
    leaves, digests, decoded = {}, {}, {}
    cache = _certificate_metadata
    for name in hosts:
        try:
            text, digest = read_config(PROXY_DATA / "custom_ssl" / name / "fullchain.pem")
        except (OSError, ValueError):
            continue
        key = digests[name] = (digest,tuple(sorted(hosts[name])))
        if key in cache:
            decoded[name] = cache[key]
            continue
        match = re.search(r"-----BEGIN CERTIFICATE-----[A-Za-z0-9+/=\r\n]+-----END CERTIFICATE-----", text)
        if match:
            leaves[name] = dict(pem=match[0],hosts=key[1])
    if leaves:
        try:
            result = run(r"C:\Program Files\HomeLab\Workers\HLV.Inventory.exe","-NoProfile","-Command",
                         DECODE_CERTS,input_text=json.dumps(leaves),timeout=10)
            decoded.update(json.loads(result))
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    _certificate_metadata = {digests[name]: metadata for name, metadata in decoded.items()}
    return decoded


def proxies():
    folder = PROXY_DATA / "nginx/proxy_host"
    if folder.resolve(strict=True) != folder:
        raise ValueError("Unexpected proxy directory")
    nodes, skipped = {}, 0
    for index, path in enumerate(folder.iterdir()):
        if index >= 512:
            raise ValueError("Proxy directory exceeds scan limit")
        if not re.fullmatch(r"\d+\.conf", path.name):
            continue
        text, digest = read_config(path)
        try:
            nodes.update(proxy_config(text, path.name, digest))
        except ValueError:
            skipped += 1
    hosts = defaultdict(set)
    for route in nodes.values():
        if route["certificate"]:
            hosts[route["certificate"]].add(route["name"])
    decoded = certificates(hosts)
    for route in nodes.values():
        if route["tls"]:
            leaf = decoded.get(route["certificate"],{})
            route["hostnameMatches"] = leaf.get("matches",{}).get(route["name"])
    edges = [dict(a=uid, relation="configured certificate", b="certificate:" + route["certificate"])
             for uid, route in nodes.items() if route["certificate"]]
    now = time.time()
    for name in hosts:
        metadata = {k:v for k,v in decoded.get(name, {}).items() if k!="matches"}
        state = "unknown"
        if metadata:
            remaining = metadata["expires"] - now
            if now < metadata["validFrom"]:
                state = "not yet valid"
            elif remaining <= 0:
                state = "expired"
            else:
                state = "expires within 30 days" if remaining < 30 * 86400 else "within validity dates"
        nodes["certificate:" + name] = dict(kind="certificate", name=name, state=state, **metadata)
    return dict(nodes=nodes, edges=edges, skipped=skipped + len(hosts.keys() - decoded.keys()), observed=now)


# Store each method and relationship class once per collector snapshot.
_METHODS = {
    "Windows":"Windows inventory", "Network":"Interface and socket tables",
    "Docker":"Docker inspect", "AWAC":"Controller status", "Kuma":"Kuma database",
    "Ollama":"Local model APIs", "Backups":"Backup files and job logs",
    "Tailscale":"Tailscale status", "WSL":"WSL list and registry",
    "Proxy":"Proxy configuration", "DNS":"CoreDNS configuration",
    "Events":"Task Scheduler events", "WUD":"Coordinator report",
}
_RELATIONS = {
    "correlated": {"same container name","reported wait","coordinator task","execution of",
                   "possible monitor target","path on","same binding","matching publication",
                   "proxies to","matches A template","mentions script","possible backup of",
                   "managed by","catalog of","collector checks"},
    "configured": {"depends on","requires service","requires driver","configured on","configured certificate",
                   "references script","configured to launch","uses image","configured data disk",
                   "grouped under","registered on"},
    "observed": {"recorded on","listed in","uses firewall profile","runs on","attached to","located on","hosted by","started by","active on GPU engine",
                 "TCP peer","active on","bound on","opened by","uses interface","instantiated by",
                 "joins","mounts","publishes","placed on","active connection","known peer of","system disk"},
}


def edge_evidence(name, source):
    if source.get("edges"):
        source["method"] = _METHODS.get(name,"Unknown")
        kinds = {e["relation"] for e in source["edges"]}
        source["edgeEvidence"] = {r:level for level,relations in _RELATIONS.items() for r in kinds & relations}


def fresh(snapshot, source):
    age = time.time() - source.get("observed", 0)
    values = snapshot.get("effective") or {}
    extra = values.get("networkMinutes",0)*60 if source is snapshot.get("sources",{}).get("Network") else 0
    return not (source.get("pending") or source.get("error") or snapshot.get("collectorError")) and (
        -5 <= age <= extra + 2 * values.get("pollSeconds", 60) + 30)


def push_key(kind,name):
    if kind=="task":
        name = name.rsplit("\\",1)[-1]
    if kind!="container":
        name = name.casefold()
    return hashlib.sha256((kind+"\0"+name).encode()).hexdigest()


def push_links(snapshot):
    sources = snapshot["sources"]
    kuma = sources.get("Kuma",{})
    current = fresh(snapshot,kuma)
    matches = defaultdict(list)
    for name in ("Windows","Docker"):
        source = sources.get(name,{})
        if current and fresh(snapshot,source):
            for uid,node in source.get("nodes",{}).items():
                if node["kind"] in ("container","task","service","disk"):
                    matches[push_key(node["kind"],node["name"])].append(uid)
    evidence = defaultdict(list)
    events = sources.get("Events",{})
    if current and fresh(snapshot,events) and fresh(snapshot,sources.get("Windows",{})):
        for uid,node in events.get("nodes",{}).items():
            if node["kind"]=="execution":
                evidence[push_key("task",node["name"])].append(uid)
    for uid,node in kuma.get("nodes",{}).items():
        key = node.pop("pushKey",None)
        if not key or not current:
            continue
        targets = matches[key]
        if len(targets)==1:
            node["pushTarget"] = targets[0]
            kuma["edges"].append(dict(a=uid,b=targets[0],relation="collector checks"))
        else:
            node["mapping"] = "Ambiguous collector target" if targets else "Collector target unavailable"
            if not targets and len(evidence[key])==1:
                # Scheduler history can outlive a registration. Never create a resource edge from it.
                node["pushExecution"] = evidence[key][0]
                node["mapping"] = "Task history only"


# Only fixed diagnostic labels may cross the Kuma collector boundary.
TASK_FAILURES = {
    "Maintenance tasks active: StartMobileHost": (
        "WUD blocked by StartMobileHost", "Check the AWAC Mobile process identity and the reviewed controller and runtime hashes in WudConflicts.ps1."),
    "Maintenance tasks active: CoordinateEncoding": (
        "HEVC encoding active", "Check the running encoding job before retrying the update."),
    "Maintenance tasks active: ConvertNextcloudMedia": (
        "Nextcloud conversion active", "Wait for the Nextcloud media conversion to finish."),
    "Maintenance tasks active: CleanTorrents": (
        "Torrent cleanup active", "Check the torrent cleanup task before retrying."),
    "Maintenance tasks active: managed-update.lock busy for 30 seconds": (
        "WUD update lock busy", "Check the managed update in progress and its run log."),
    "Maintenance tasks active: coordinator.lock busy for 30 seconds": (
        "WUD coordinator lock busy", "Check the coordinator run in progress."),
    "Dashboard poll failed. Check WUD-dashboard.sha256 against PackageHashes.json and the poll log": (
        "WUD dashboard poll failed", "Compare WUD-dashboard.sha256 with PackageHashes.json and review the poll log."),
    "Home Link display ready locally. Check Tailscale Serve on 9446": (
        "Home Link remote route unavailable", "Check Tailscale Serve on 9446. The local display listener responded."),
    "Home Link display key missing or rejected": (
        "Home Link display authentication failed", "Check the display pairing on the phone and HLV."),
    "Another process owns Home Link display port 28896": (
        "Home Link port conflict", "Review the listener on TCP 28896."),
    "No valid display status from HLV on 28896": (
        "Home Link display status unavailable", "Check the HLV display listener on TCP 28896."),
    "Kuma check via Docker failed. See whispersubs-monitor-v15/sync.log": (
        "WhisperSubs Docker check failed", "Check Docker availability and whispersubs-monitor-v15/sync.log."),
    "AWAC command pipe busy. Check model transition and whispersubs-monitor-v15/sync.log": (
        "WhisperSubs waiting for AWAC", "Check the model transition and whispersubs-monitor-v15/sync.log."),
    "AWAC endpoint or command missing. Check controller startup and whispersubs-monitor-v15/sync.log": (
        "WhisperSubs cannot reach AWAC", "Check controller startup and whispersubs-monitor-v15/sync.log."),
    "WhisperSubs maintenance scope changed. Check monitors 110 and 111": (
        "WhisperSubs maintenance scope changed", "Check Kuma monitors 110 and 111 against the workload hold."),
    "Executable or script missing": (
        "Task executable or script missing", "Verify the registered command and script path."),
    "Access denied": (
        "Task access denied", "Check the task account and access to its registered action."),
    "Invalid working directory": (
        "Task working directory missing", "Check the registered working directory."),
    "Task account sign-in failed": (
        "Task account sign-in failed", "Check the scheduled task account and sign-in method."),
}
TASK_CHECKS = {label: check for label, check in TASK_FAILURES.values()}


def heartbeat_check(reason):
    if not isinstance(reason,str):
        return None
    if re.fullmatch(r"HTTP [45][0-9]{2}",reason):
        return "Compare the expected HTTP status with proxy and application logs at the heartbeat time."
    code, separator, detail = reason.partition(" · ")
    if re.fullmatch(r"Task result (?:0[xX][0-9a-fA-F]{1,8}|[0-9]{1,10})",code):
        if separator:
            return TASK_CHECKS.get(detail)
        return "Compare the task action result and run log with the push check. A push may repeat an older result."
    return {
        "Connection refused":"Check the listener, published port and service state from the monitor network.",
        "DNS lookup failed":"Check the hostname and resolver used by the monitor.",
        "Timeout":"Compare response times with the check timeout and look for service delays.",
        "TLS or certificate error":"Check certificate validity, hostname and trust from the monitor.",
        "Missed heartbeat":"Check the sender schedule, last successful run and push interval.",
        "Missing keyword":"Compare the configured keyword with the response body.",
        "Connection reset":"Check the upstream service and proxy logs for a closed connection.",
        "Unreachable":"Check the route and interface from the monitor network.",
    }.get(reason)


def monitor_targets(snapshot):
    """Resolve only one current candidate per monitor, optionally through one proxy."""
    sources = snapshot["sources"]
    kuma, docker, proxy = (sources.get(name,{}) for name in ("Kuma","Docker","Proxy"))
    if not fresh(snapshot,kuma) or not fresh(snapshot,docker):
        return {}
    targets, upstreams = defaultdict(set), defaultdict(set)
    for edge in kuma["edges"]:
        if edge["relation"] == "possible monitor target":
            targets[edge["a"]].add(edge["b"])
    if fresh(snapshot,proxy):
        for edge in proxy["edges"]:
            if edge["relation"] == "proxies to":
                upstreams[edge["a"]].add(edge["b"])
    result = {}
    for uid, matches in targets.items():
        if len(matches) != 1:
            continue
        target = next(iter(matches))
        indirect = proxy.get("nodes",{}).get(target,{}).get("kind") == "proxy"
        if indirect:
            if len(upstreams[target]) != 1:
                continue
            target = next(iter(upstreams[target]))
        candidate = docker["nodes"].get(target,{})
        if candidate.get("kind") == "container":
            probe = candidate.get("health")
            result[uid] = dict(uid=target,via="proxy" if indirect else "alias",
                               probe=probe if probe in ("healthy","unhealthy","starting") else "unconfirmed")
    return result


def alias_consumers(snapshot,uid,changes):
    """Match configured clients on the network losing the alias. Traffic remains unknown."""
    sources = snapshot["sources"]
    docker,proxy,kuma = (sources.get(k,{}) for k in ("Docker","Proxy","Kuma"))
    if not fresh(snapshot,docker) or not fresh(snapshot,proxy):
        return
    members = defaultdict(set)
    for edge in docker["edges"]:
        if edge["relation"]=="joins":
            members[edge["b"]].add(edge["a"])
    owners = {e["a"]:e["b"] for e in proxy["edges"] if e["relation"]=="configured on"}
    observers = {key for key,node in docker["nodes"].items()
                 if node.get("kind")=="container" and node["name"]=="local-uptime-kuma"}
    for item in changes:
        name = item["alias"]
        networks = {e["b"] for e in docker["edges"] if e["a"]==uid and e["relation"]=="joins"
                    and docker["nodes"][e["b"]]["name"]==item["network"]
                    and name in {a.lower() for a in e.get("aliases",[])}}
        if item["side"]!="Docker only" or len(networks)!=1:
            continue
        peers = members[networks.pop()]
        routes = {e["a"] for e in proxy["edges"] if e["relation"]=="proxies to" and e["b"]==uid
                  and owners.get(e["a"]) in peers and proxy["nodes"][e["a"]]["upstream"]==name}
        item["proxyRoutes"] = len(routes)
        clients = [(route,proxy["nodes"][route],name) for route in sorted(routes)]
        if fresh(snapshot,kuma):
            digest = hashlib.sha256(name.encode()).hexdigest()
            monitors = {e["a"]:e["b"] for e in kuma["edges"] if e["relation"]=="possible monitor target"
                and (e["b"] in routes or e["b"]==uid and observers & peers and kuma["nodes"][e["a"]].get("hostHash")==digest)}
            item["monitors"] = len(monitors)
            for monitor,target in sorted(monitors.items()):
                via = name if target==uid else proxy["nodes"][target]["name"]
                clients.append((monitor,kuma["nodes"][monitor],via))
        item["clients"] = [dict(uid=key,kind=node["kind"],name=node["name"],state=node["state"],via=via)
                           for key,node,via in clients[:25]]
        if len(clients)>25:
            item["omitted"] = len(clients)-25


def monitor_links(kuma, docker, proxy, memberships, aliases):
    if not kuma or kuma.get("error") or kuma.get("pending"):
        return
    direct = defaultdict(set)
    routes = defaultdict(set)
    observers = [uid for uid,item in docker["nodes"].items()
                 if item.get("kind") == "container" and item["name"] == "local-uptime-kuma"]
    if len(observers) == 1:
        for (network,alias), owners in aliases.items():
            if network in memberships[observers[0]]:
                direct[hashlib.sha256(alias.encode()).hexdigest()].update(owners)
    if not proxy.get("error") and not proxy.get("pending"):
        for uid,route in proxy.get("nodes",{}).items():
            if route["kind"] == "proxy":
                for port in route["listeners"]:
                    host = hashlib.sha256(route["name"].lower().encode()).hexdigest()
                    routes[host,port].add(uid)
    for uid,monitor in kuma["nodes"].items():
        host = monitor.get("hostHash")
        if not host:
            continue
        targets = direct[host] | routes[host,monitor["port"]]
        if len(targets) == 1:
            target = targets.pop()
            monitor["mapping"] = "Shared network alias" if target in direct[host] else "Proxy hostname and port"
            kuma["edges"].append(dict(a=uid,b=target,relation="possible monitor target"))
        else:
            monitor["mapping"] = "Ambiguous target" if targets else "No local match"


def dependencies(sources):
    """Group shared resources and upstreams by distinct direct consumers."""
    resources = {"joins","mounts","uses image","path on","configured on","matches A template",
                 "configured certificate","references script","configured to launch","placed on"}
    upstreams = {"depends on","proxies to","requires service","requires driver"}
    consumers = defaultdict(set)
    relations = defaultdict(set)
    collectors = defaultdict(set)
    for name, source in sources.items():
        for edge in source.get("edges",[]):
            relation = edge["relation"]
            if relation not in resources and relation not in upstreams:
                continue
            uid = edge["b"]
            consumers[uid].add(edge["a"])
            relations[uid].add(relation)
            collectors[uid].add(name)
    return [dict(uid=uid,consumers=sorted(users),relations=sorted(relations[uid]),collectors=sorted(collectors[uid]))
            for uid,users in consumers.items() if len(users)>1 or relations[uid] & upstreams]


def host_drive(path):
    host = re.fullmatch(r"/run/desktop/mnt/host/([a-zA-Z])(/.*)?",path)
    if host:
        return host[1].upper()+":"
    return ntpath.splitdrive(path)[0].upper() if ntpath.isabs(path) else ""


def correlate(sources):
    docker = sources.get("Docker", {})
    dns = sources.get("DNS", {})
    proxy = sources.get("Proxy", {})
    local = sources.get("Network", {})
    windows = sources.get("Windows", {})
    backups = sources.get("Backups", {})
    if not backups.get("error") and not windows.get("error"):
        originals = {}
        if not docker.get("error"):
            for edge in docker.get("edges",[]):
                if (edge["relation"]!="mounts" or edge.get("destination")!="/photoprism/originals"
                        or docker["nodes"][edge["a"]]["name"]!="photoprism"):
                    continue
                mount = docker["nodes"][edge["b"]]
                if mount["kind"]=="bind":
                    originals[edge["a"]] = ntpath.normcase(ntpath.normpath(mount["name"]))
        for uid, backup in backups.get("nodes", {}).items():
            if backup.get("originals"):
                folder = ntpath.normcase(ntpath.normpath(backup["sourceFolder"]))
                for cid,root in originals.items():
                    if folder==root or folder.startswith(root.rstrip("\\")+"\\"):
                        backups["edges"].append(dict(a=uid,relation="possible backup of",b=cid))
                        backup["coverage"] = "Subfolder only" if folder!=root else "Root matches"
                        if folder!=root:
                            backup["state"] = "Partial"
            disk = "disk:" + ntpath.splitdrive(backup["path"])[0].upper()
            if disk in windows.get("nodes", {}):
                backups["edges"].append(dict(a=uid, relation="path on", b=disk))
                origin = windows["nodes"][disk].get("driveId")
                if backup.get("originals"):
                    source = windows["nodes"].get("disk:"+host_drive(backup["sourceFolder"]),{}).get("driveId")
                    if origin and source:
                        backup["copyDisks"] = "Same" if origin==source else "Different"
                        if origin==source:
                            backup["sharedDrive"] = "Same reported disk as the originals job source."
                    continue
                for cid, service in docker.get("nodes", {}).items():
                    if docker.get("error") or service["kind"] != "container" or service["name"] not in ("photoprism","photoprism-mariadb"):
                        continue
                    backups["edges"].append(dict(a=uid, relation="possible backup of", b=cid))
                    for edge in docker["edges"]:
                        if edge["a"] != cid or edge["relation"] != "mounts":
                            continue
                        mount = docker["nodes"][edge["b"]]
                        if mount["kind"]!="bind":
                            continue
                        volume = "disk:" + host_drive(mount["name"])
                        if origin and origin == windows["nodes"].get(volume, {}).get("driveId"):
                            backup["sharedDrive"] = "Same reported disk as a PhotoPrism mount. Verify independent copies."
    if windows and not windows.get("error"):
        host = next((uid for uid,n in windows["nodes"].items() if n["kind"]=="host"),None)
        events = sources.get("Events",{})
        if host and not events.get("error"):
            for uid,node in events.get("nodes",{}).items():
                if node["kind"]=="execution":
                    events["edges"].append(dict(a=uid,relation="recorded on",b=host))
        disks = {node["name"].upper(): uid for uid, node in windows["nodes"].items() if node["kind"] == "disk"}
        wsl = sources.get("WSL",{})
        if not wsl.get("error"):
            for uid,node in wsl.get("nodes",{}).items():
                disk = disks.get(node.get("hostVolume"))
                if node["kind"]=="vhdx" and disk:
                    wsl["edges"].append(dict(a=uid,relation="path on",b=disk))
        for source in (windows, docker):
            if source.get("error"):
                continue
            for uid, node in source.get("nodes", {}).items():
                if node["kind"] not in ("script", "program", "bind"):
                    continue
                disk = disks.get(host_drive(node["name"]))
                if disk:
                    source["edges"].append(dict(a=uid, relation="path on", b=disk))
    evidence = local.pop("socketEvidence",None)
    if local and not local.get("error") and not local.get("reused") and not local.get("pending"):
        processes = {p["pid"]: uid for uid, p in windows.get("nodes", {}).items()
                     if p["kind"] == "process" and not windows.get("error") and not windows.get("pending")}
        if evidence is not None:
            processes = {r["pid"]:processes[r["pid"]] for r in evidence["owners"] if r["pid"] in processes
                         and windows["nodes"][processes[r["pid"]]]["created"]==r["created"]}
            for r in evidence["owners"]:
                if r["pid"] in processes:
                    sockets = dict(r["counts"],observed=local["observed"])
                    sockets["interfaces"] = [dict(name=local["nodes"]["interface:"+key]["name"],established=count)
                                             for key,count in r.get("interfaces",{}).items()]
                    windows["nodes"][processes[r["pid"]]]["sockets"] = sockets
            hosted = defaultdict(int)
            for edge in windows.get("edges",[]):
                if edge["relation"]=="hosted by":
                    hosted[edge["b"]] += 1
                    owner = windows["nodes"][edge["b"]]
                    if "sockets" in owner:
                        windows["nodes"][edge["a"]]["processSockets"] = owner["sockets"]
            for uid,total in hosted.items():
                if "sockets" in windows["nodes"][uid]:
                    windows["nodes"][uid]["sockets"]["hostedServices"] = total
            for a,b,count in evidence["pairs"]:
                if a in processes and b in processes:
                    for left,right in ((a,b),(b,a)):
                        local["edges"].append(dict(a=processes[left],relation="TCP peer",b=processes[right],connections=count))
        for uid, node in local["nodes"].items():
            if node["kind"] not in ("listener","udp"):
                continue
            owner = processes.get(node["pid"])
            if owner and (evidence is not None or node.get("created") and windows["nodes"][owner]["created"] <= node["created"]):
                local["edges"].append(dict(a=uid, relation="opened by", b=owner))
                node["owner"] = owner
            if node["kind"]=="udp":
                continue
            port = "port:" + node["name"]
            if port in docker.get("nodes", {}) and not docker.get("error"):
                local["edges"].append(dict(a=uid, relation="same binding", b=port))
    if docker.get("error") or not docker:
        return
    providers = defaultdict(set)
    memberships = defaultdict(set)
    aliases = defaultdict(set)
    publications = {}
    for e in docker["edges"]:
        uid = e["a"]
        if e["relation"] == "mounts":
            path = ntpath.normcase(docker["nodes"][e["b"]]["name"])
            if path == ntpath.normcase(COREFILE) and e["destination"] == "/Corefile":
                providers["DNS"].add(uid)
            if path == ntpath.normcase(PROXY_DATA) and e["destination"] == "/data":
                providers["Proxy"].add(uid)
        elif e["relation"] == "joins":
            memberships[uid].add(e["b"])
            for alias in e.get("aliases") or []:
                aliases[e["b"], alias.lower()].add(uid)
        elif e["relation"] == "publishes":
            publications[uid, e["b"]] = e["internal"]

    if dns.get("error"):
        dns = {}
    if len(providers["DNS"]) == 1:
        owner = next(iter(providers["DNS"]))
        for uid in dns.get("nodes", {}):
            dns["edges"].append(dict(a=uid, relation="configured on", b=owner))
    if not docker.get("pending"):
        monitor_links(sources.get("Kuma"),docker,proxy,memberships,aliases)
    if proxy.get("error"):
        return
    owner = next(iter(providers["Proxy"])) if len(providers["Proxy"]) == 1 else None
    for uid, route in proxy.get("nodes", {}).items():
        if route["kind"] != "proxy":
            continue
        if not owner:
            route["mapping"] = "Proxy mount unverified"
            continue
        proxy["edges"].append(dict(a=uid, relation="configured on", b=owner))
        dns_id = "dns:*." + route["name"].partition(".")[2]
        template = dns.get("nodes", {}).get(dns_id)
        if template:
            proxy["edges"].append(dict(a=uid, relation="matches A template", b=dns_id))
            route["address"] = template["address"]
            for port in route["listeners"]:
                binding = f"port:[{template['address']}]:{port}/tcp"
                if publications.get((owner, binding)) == f"{port}/tcp":
                    proxy["edges"].append(dict(a=uid, relation="matching publication", b=binding))
        targets = set()
        for network in memberships[owner]:
            targets.update(aliases[network, route["upstream"]])
        if len(targets) == 1:
            route["mapping"] = "Unique alias on shared Docker network"
            proxy["edges"].append(dict(a=uid, relation="proxies to", b=targets.pop(),
                                       internal=f"{route['scheme']} port {route['port']}"))
        elif route["upstream"] == "host.docker.internal" and not targets:
            route["mapping"] = "Docker host target, process unverified"
        else:
            route["mapping"] = "Ambiguous alias" if targets else "No shared Docker alias"


def socket_observations(rows):
    # Keep only per-owner counts and exact local pairs. Remote endpoints never enter the snapshot.
    started = rows["socketStart"]
    identities = {p["pid"]:p["created"] for p in rows["owners"] if p["created"]<=started}
    counts,tuples = defaultdict(lambda:defaultdict(int)),defaultdict(list)
    bindings = defaultdict(set)
    interfaces = defaultdict(lambda:defaultdict(int))
    def address(value):
        ip = ipaddress.ip_address(value)
        return getattr(ip,"ipv4_mapped",None) or ip
    for item in rows["interfaces"]:
        for value in item["addresses"]:
            try:
                bindings[address(value)].add(item["id"])
            except ValueError:
                continue
    for sock in rows["listeners"]:
        counts[sock["OwningProcess"]]["Listen"] += 1
    for sock in rows.get("udp",[]):
        counts[sock["OwningProcess"]]["UDP"] += len(sock["ports"])
    for sock in rows["connections"]:
        pid = sock["pid"]
        counts[pid][sock["state"]] += 1
        if sock["state"]!="Established":
            continue
        try:
            local,remote = (address(sock[k]) for k in ("address","peer"))
        except ValueError:
            continue
        scope = ("loopback" if remote.is_loopback else "hostAddress" if remote in bindings else
                 "linkLocal" if remote.is_link_local else "globalAddress" if remote.is_global and not remote.is_multicast
                 else "otherAddress")
        counts[pid][scope] += 1
        if len(bindings.get(local,()))==1:
            interfaces[pid][next(iter(bindings[local]))] += 1
        tuples[local,sock["port"],remote,sock["peerPort"]].append(pid)
    pairs = defaultdict(int)
    for (addr,port,peer,other),owners in tuples.items():
        reverse = tuples.get((peer,other,addr,port),[])
        if len(owners)==len(reverse)==1 and owners[0]<reverse[0]:
            pairs[owners[0],reverse[0]] += 1
    return dict(owners=[dict(pid=pid,created=identities[pid],counts=totals,interfaces=interfaces[pid])
                        for pid,totals in counts.items() if pid in identities],
                pairs=[[a,b,count] for (a,b),count in pairs.items() if a in identities and b in identities])


def local_graph(rows):
    nodes, edges, interfaces = {}, [], {}
    firewall = rows.get("firewall",{})
    if firewall.get("unavailable"):
        nodes["firewall:unknown"] = dict(kind="firewall",name="Windows Firewall",state="Unavailable")
    for profile in firewall.get("profiles",[]):
        uid = "firewall:"+profile["name"]
        nodes[uid] = dict(kind="firewall",state="Enabled" if profile["enabled"] else "Disabled",**profile)
    for item in rows["interfaces"]:
        uid = "interface:" + item["id"]
        interfaces[item["index"]] = uid
        nodes[uid] = dict(kind="interface", **item)
    for entry in firewall.get("categories",[]):
        adapter = interfaces.get(entry["index"])
        profile = "firewall:"+entry["profile"]
        if adapter and profile in nodes and nodes[profile]["active"]:
            edges.append(dict(a=adapter,relation="uses firewall profile",b=profile))
    for route in rows["routes"]:
        index = route["InterfaceIndex"]
        prefix, hop = route["DestinationPrefix"], route["NextHop"]
        uid = f"route:{index}:{prefix}:{hop}"
        nodes[uid] = dict(kind="route", name=f"{prefix} via {hop}", **route)
        if index in interfaces:
            edges.append(dict(a=uid, relation="uses interface", b=interfaces[index]))
    for sock in rows["listeners"]:
        addr, port, pid = sock["LocalAddress"], sock["LocalPort"], sock["OwningProcess"]
        ip = ipaddress.ip_address(addr)
        name = f"[{addr}]:{port}/tcp"
        uid = f"listener:{name}:{pid}"
        scope = "All local addresses" if ip.is_unspecified else "Loopback" if ip.is_loopback else "Specific address"
        nodes[uid] = dict(kind="listener", name=name, state="Listen", pid=pid, address=addr, port=port,
                          scope=scope, created=sock.get("created"))
        if counts:=firewall.get("ports",{}).get(str(port)):
            nodes[uid]["portRules"] = counts
        for item in rows["interfaces"]:
            if addr in item["addresses"]:
                edges.append(dict(a=uid, relation="bound on", b=interfaces[item["index"]]))
    for sock in rows.get("udp", []):
        addr, pid = sock["LocalAddress"], sock["OwningProcess"]
        uid = f"udp:{addr}:{pid}"
        nodes[uid] = dict(kind="udp", name=f"[{addr}] UDP · PID {pid}", pid=pid, address=addr,
                          ports=sock["ports"], state="Bound")
        for item in rows["interfaces"]:
            if addr in item["addresses"]:
                edges.append(dict(a=uid, relation="bound on", b=interfaces[item["index"]]))
    data = dict(nodes=nodes, edges=edges, observed=time.time(),
                tcp={item["Name"]: item["Count"] for item in rows["states"]})
    if "socketStart" in rows:
        data["socketEvidence"] = socket_observations(rows)
    return data


def rates(current, old):
    elapsed = current["observed"] - old["observed"]
    if elapsed <= 0:
        return
    for uid, item in current["nodes"].items():
        previous = old["nodes"].get(uid)
        if item["kind"] != "interface" or not previous:
            continue
        for field in ("received", "sent"):
            a, b = previous.get(field), item.get(field)
            if a is not None and b is not None and b >= a:
                item[field + "Mbps"] = round((b-a) * 8 / elapsed / 1_000_000, 4)
