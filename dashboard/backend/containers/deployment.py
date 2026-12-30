"""Summary: Docker Compose projects managed through signed local plans.
Description: Plan Compose operations and execute approved runtime changes.
Name: deployment.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Application
Trigger: Collector import
Parameters: No CLI. Use the typed arguments of the requested operation.
Dependencies: Python and contextlib, pathlib, compose, discovery, environment, settings, _winapi, hashlib, json, os, re, secrets, socket, subprocess, time, control, maintenance, network
Permissions: Collector user with access to docker project identifiers and signed plans
Inputs: Docker project identifiers and signed plans
Outputs: Deployment status and health evidence
Logging: Collector diagnostics and caller error handling
ExitCodes: Library functions return values or raise exceptions
SideEffects: Can restart workloads or change resource limits
Recovery: Restore known good project settings and verify stack health
Example: Import deployment from the visualiser runtime
"""
import _winapi
import hashlib
from contextlib import ExitStack
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import time

import control
import compose as mapping
import maintenance
import network
from compose import CHECK_IMAGE
from discovery import DOCKER, docker, probe_schedule
from environment import compose_document, declarations, preferences, profiles, PREFERENCES, WUD_LIMITS
from settings import sign

OWNER = "io.homelab.visualizer.owner"
NAME = r"hv-[a-z][a-z0-9-]{0,31}"
PHOTO_APP = "standalone-migration/photoprism"
PHOTO_DB = "standalone-migration/photoprism-mariadb"
RESTART_SERVICES = {
    "dashboarr/dashboarr-backend",
    "standalone-migration/qbittorrent",PHOTO_APP,"standalone-migration/flaresolverr",
    "homelab-media/prowlarr","homelab-media/sonarr","homelab-media/radarr","homelab-media/lidarr",
    "homelab-media/audiobookshelf","homelab-media/seerr","homelab-media/kavita",
}
MAPPED_RUNTIME = {
    PHOTO_DB: ("photoprism-mariadb","PhotoPrism will lose database access. Active transactions may roll back."),
    # No interruption notice means policy changes only. The workload owner controls power.
    "local-webui/open-webui": ("open-webui",None),
    "whispersubs-worker/whisper-subs-worker": ("local-whispersubs-gpu-worker",None),
    "whispersubs-worker/whisper-chunk-proxy": ("local-whispersubs-chunk-proxy",None),
    "local-proxy/nginx-proxy-manager": ("local-nginx-proxy-manager","All proxied sites may become unavailable. Active connections will close."),
    "local-monitoring/uptime-kuma": ("local-uptime-kuma","Kuma checks and notifications will pause."),
    "private-dns/coredns": ("private-coredns","Clients using this DNS server may lose name resolution."),
    "local-databases/postgres": ("databases-postgres-1","Database connections will close. In-flight transactions may roll back."),
    "local-databases/redis": ("databases-redis-1","Clients will disconnect. Unsaved data may be lost."),
    "rustdesk/hbbs": ("rustdesk-hbbs","Remote clients may lose rendezvous and reconnect access."),
    "rustdesk/hbbr": ("rustdesk-hbbr","Relayed remote sessions may disconnect."),
    "wud/wud": ("wud","Image checks and update triggers will pause."),
    "wud-events/watcher": ("wud-test-discord-watcher","Update notifications may be missed."),
}
POLICIES = ("no","on-failure","unless-stopped","always")


def cli(*args,body="",timeout=8):
    env = {k:v for k,v in os.environ.items() if not k.startswith("COMPOSE_")}
    env["COMPOSE_DISABLE_ENV_FILE"] = "1"
    return subprocess.run([DOCKER,"--context","desktop-linux",*args],input=body,encoding="utf8",
        env=env,cwd=Path(__file__).parent,timeout=timeout,check=True,capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW).stdout.strip()


IDLE_TARGET = "idle/flaresolverr"
IDLE_SCRIPT = r"""set -eu
cd "/sys/fs/cgroup/docker/$1" || exit 1
idle() {
  init=0; app=0
  for pid in $(cat cgroup.procs); do
    case "$(cat "/proc/$pid/comm")" in
      dumb-init) init=$((init+1));;
      python|python3) app=$((app+1));;
      Xvfb) ;;
      *) return 1;;
    esac
  done
  test "$init" = 1 && test "$app" = 1
}
idle || { echo busy; exit 0; }
cpu=$(awk '$1=="usage_usec" {print $2}' cpu.stat)
cache=$(awk '$1=="file" {f=$2} $1=="shmem" || $1=="file_mapped" || $1=="file_dirty" || $1=="file_writeback" {keep+=$2} END {print f-keep}' memory.stat)
before=$(cat memory.current)
if test "$cache" -gt 67108864 && test "$2" -gt 0 && test "$cpu" -ge "$2" && test "$((cpu-$2))" -lt 500000; then
  idle || { echo busy; exit 0; }
  echo "$((cache-33554432)) swappiness=0" >memory.reclaim || exit 2
  echo "trim $before $(cat memory.current)"
  exit 0
fi
echo "$cpu $cache $before $(cat memory.current)"
"""


def idle_policy(db):
    last = control.latest(db,IDLE_TARGET)
    if last and last[2]=="Verified":
        plan = json.loads(last[1])
        if plan["after"]=="On":
            return last[0],plan["identity"]
    return (last[0] if last else 0),None


def idle_identity():
    fmt = ('{{.Id}} {{.Image}} {{.Name}} {{index .Config.Labels "com.docker.compose.project"}} '
           '{{index .Config.Labels "com.docker.compose.service"}} {{.State.Status}} {{.State.Health.Status}} {{.HostConfig.Privileged}}')
    info = cli("container","inspect","--format",fmt,"flaresolverr",timeout=4).split()
    if (info[2:]!=["/flaresolverr","standalone-migration","flaresolverr","running","healthy","false"]
            or not re.fullmatch("[0-9a-f]{64}",info[0]) or not re.fullmatch("sha256:[0-9a-f]{64}",info[1])):
        raise ValueError("Select the running, healthy FlareSolverr service.")
    return dict(uid="container:"+info[0],image=info[1],script=hashlib.sha256(IDLE_SCRIPT.encode()).hexdigest())


def idle_preview(db,request):
    if set(request)!={"enabled","uid"} or type(request["enabled"]) is not bool:
        raise ValueError("Choose a FlareSolverr container and idle policy.")
    version,old = idle_policy(db)
    current = idle_identity() if request["enabled"] else old
    if not current or current["uid"]!=request["uid"] or (request["enabled"] and old==current):
        raise ValueError("Refresh the container and idle policy before changing it.")
    plan = dict(target=IDLE_TARGET,scope="idle",name="flaresolverr",identity=current,version=version,
                before="Off" if not old else "On" if old==current else "Suspended",
                after="On" if request["enabled"] else "Off",expires=int(time.time())+300,nonce=secrets.token_hex(12))
    return dict(plan=plan,fingerprint=sign({"idle":plan}))


def idle_apply(db,approval):
    plan = approval.get("plan")
    if not isinstance(plan,dict) or sign({"idle":plan})!=approval.get("fingerprint"):
        raise ValueError("Approve the current idle policy.")
    with control.LOCK, db:
        preview = idle_preview(db,dict(enabled=plan["after"]=="On",uid=plan["identity"]["uid"]))
        if dict(preview["plan"],nonce=plan["nonce"],expires=plan["expires"])!=plan or time.time()>=plan["expires"]:
            raise ValueError("Idle policy changed or expired.")
        now = time.time()
        rid = db.execute("""INSERT INTO control_changes(target,approved,finished,fingerprint,plan,actor,outcome)
            VALUES(?,?,?,?,?,?,'Verified')""",(IDLE_TARGET,now,now,approval["fingerprint"],json.dumps(plan),os.getlogin())).lastrowid
    return dict(id=rid,target=IDLE_TARGET,fingerprint=approval["fingerprint"],outcome="Verified")


class FlareIdle:
    def __init__(self):
        self.version = self.cpu = self.since = 0
        self.status = dict(state="Off")

    def tick(self,db):
        version,identity = idle_policy(db)
        if self.version!=version:
            self.version,self.cpu,self.since = version,0,0
            self.status = dict(state="Watching" if identity else "Off")
        if not identity:
            return
        state = self.status
        state.pop("reclaimableBytes",None)
        state.pop("totalBytes",None)
        state.update(uid=identity["uid"],checked=time.time())
        stage = "Container identity or health"
        try:
            if not control.LOCK.acquire(blocking=False):
                state["state"] = "Change in progress"
                self.cpu = 0
                return
            try:
                if idle_policy(db)!=(version,identity) or idle_identity()!=identity:
                    state["state"] = "Suspended"
                    self.cpu = 0
                    return
                now = time.monotonic()
                baseline = self.cpu if now-self.since>=90 else 0
                if baseline:
                    stage = "Maintenance lock"
                    check_locks()
                stage = "WSL memory check"
                result = subprocess.run([r"C:\Windows\System32\wsl.exe","-d","docker-desktop","--exec",
                    "/bin/sh","-c",IDLE_SCRIPT,"sh",identity["uid"][10:],str(baseline)],
                    capture_output=True,check=True,timeout=5,creationflags=subprocess.CREATE_NO_WINDOW).stdout.split()
            finally:
                control.LOCK.release()
            if result==[b"busy"]:
                state["state"] = "Busy"
                self.cpu = 0
            elif len(result)==3 and result[0]==b"trim":
                before,after = map(int,result[1:])
                state.update(state="Idle",lastTrim=time.time(),beforeBytes=before,afterBytes=after)
                self.cpu = 0
            else:
                cpu,cache,_,total = map(int,result)
                state.update(reclaimableBytes=max(0,cache),totalBytes=total)
                if not self.cpu or baseline or cpu<self.cpu or cpu-self.cpu>=500000:
                    self.cpu,self.since = cpu,now
                state["state"] = "Idle" if cache<=64*1024**2 else "Watching"
        except (OSError,ValueError,subprocess.SubprocessError) as exc:
            self.cpu = 0
            if stage=="Maintenance lock" and isinstance(exc,ValueError):
                stage = str(exc)
            elif isinstance(exc,subprocess.TimeoutExpired):
                stage += " timed out"
            elif stage=="WSL memory check" and isinstance(exc,subprocess.CalledProcessError):
                stage = "Kernel declined cache reclaim" if exc.returncode==2 else "WSL memory check failed"
            state.update(state="Deferred",lastDeferred=state["checked"],deferredReason=stage)


STACK_TIMING = dict(interval=("5s","10s","15s","30s","45s","60s","90s","120s","180s","300s"),
                    timeout=("3s","5s","10s","15s"),retries=tuple(range(1,11)),
                    start_period=("15s","30s","45s","60s"))


def stack_health(check):
    if (not isinstance(check,dict) or set(check)-STACK_TIMING.keys()-{"test"}
            or any(check[k] not in choices for k,choices in STACK_TIMING.items() if k in check)
            or type(check.get("retries",3)) is not int):
        raise ValueError("Use supported health check timings and a whole retry count.")
    result = {"interval":"5s","timeout":"3s","retries":3,**check}
    interval = int(result["interval"][:-1])
    if int(result["timeout"][:-1])>interval:
        raise ValueError("Health timeout cannot exceed the check interval.")
    if interval>15:
        # Docker checks frequently during startup even with a long steady-state interval.
        result.setdefault("start_period","15s")
    return result


# Only this reviewed image receives bootstrap input. Its data layout and UID are image-specific.
POSTGRES19 = "sha256:bb6e70add742cd868fb62cb3b2f67d1dd2bdd2b65a521e778420748753687c60"


def postgres_credential(target):
    import ctypes as c
    from ctypes import wintypes as w

    class Credential(c.Structure):
        _fields_ = [("flags",w.DWORD),("kind",w.DWORD),("target",w.LPWSTR),("comment",w.LPWSTR),
                    ("written",w.FILETIME),("size",w.DWORD),("blob",c.c_void_p),("persist",w.DWORD),
                    ("count",w.DWORD),("attributes",c.c_void_p),("alias",w.LPWSTR),("user",w.LPWSTR)]

    item = c.POINTER(Credential)()
    api = c.windll.advapi32
    if not api.CredReadW(target,1,0,c.byref(item)):
        raise ValueError(f"Add a Windows generic credential named {target} for user postgres.")
    try:
        data = item.contents
        if data.user=="postgres" and 32<=data.size<=256 and data.size%2==0:
            password = c.wstring_at(data.blob,data.size//2)
            if re.fullmatch(r"[!-~]{16,128}",password):
                return f"{data.written.dwHighDateTime:08x}{data.written.dwLowDateTime:08x}",password
        raise ValueError(f"Use postgres and 16–128 printable ASCII characters without spaces for {target}.")
    finally:
        api.CredFree(item)


def init_postgres(plan,key,password):
    record = plan["storage"][key]
    if plan["volumeActions"][key]!="Create" or not record.get("created") or record["image"]!=POSTGRES19:
        raise IdentityConflict("PostgreSQL requires a new verified volume.")
    check_storage(plan,plan["live"]["containers"])
    volume = plan["name"]+"_"+key
    cli("run","--rm","--pull","never","--network","none","--user","999:999","--read-only",
        "--security-opt","no-new-privileges:true","--cap-drop","ALL","--memory","256m","--pids-limit","64",
        "--mount","type=volume,src="+volume+",dst=/var/lib/postgresql","-i","--entrypoint","sh",POSTGRES19,
        "-ec","""initdb --auth=scram-sha-256 --pwfile=/dev/stdin
              echo 'host all all all scram-sha-256' >> "$PGDATA/pg_hba.conf" """,body=password,timeout=45)
    del record["incomplete"]


def service_probe(check):
    stack_health(check)
    if "test" not in check:
        return ()
    test = check["test"]
    if test in (["CMD","redis-cli","-e","-h","127.0.0.1","ping"],
                ["CMD","pg_isready","-h","127.0.0.1"]):
        return tuple(test)
    if (isinstance(test,list) and test and test[:-1] in (
            ["CMD","curl","-q","-fsS","-o","/dev/null","--noproxy","*"],
            ["CMD","node","-e","require('http').get(process.argv[1],r=>process.exit(r.statusCode===200?0:1)).on('error',()=>process.exit(1))"])
            and isinstance(test[-1],str) and (match:=re.fullmatch(
                r"http://127\.0\.0\.1:([1-9][0-9]{0,4})/(?:health|healthz|ready|readyz|status|api/health|api/v1/status/appdata)?",test[-1]))
            and int(match[1])<=65535):
        return tuple(test)
    raise ValueError("Use an approved loopback healthcheck.test for HTTP, Redis or PostgreSQL.")


def image_id(ref,targets=(),test=()):
    if not isinstance(ref,str) or not re.fullmatch(r"[a-z0-9][a-z0-9._/-]{0,150}(?::[A-Za-z0-9_.-]{1,64}|@sha256:[a-f0-9]{64})",ref):
        raise ValueError("Use a local image with an explicit tag or repository digest.")
    try:
        uid,volumes,probe = json.loads(cli("image","inspect","--format",
            '[{{json .Id}},{{json (index .Config "Volumes")}},{{json (index .Config "Healthcheck")}}]',ref))
    except (subprocess.SubprocessError,OSError,ValueError):
        raise ValueError("Cannot inspect a local image. Pull and review it first.") from None
    if test:
        if probe:
            raise ValueError("Keep the image health check. Remove the service healthcheck.")
    elif not probe or (probe.get("Test") or [""])[0] not in ("CMD","CMD-SHELL"):
        raise ValueError("This image needs a loopback healthcheck.test for HTTP, Redis or PostgreSQL.")
    if set(volumes or {})-set(targets):
        raise ValueError("Map every image volume to a named project volume. Anonymous storage is unsupported.")
    return uid


def mounts(services):
    return {key:(service,path) for service,spec in services.items()
            for key,path in (entry.split(":") for entry in spec.get("volumes",[]))}


def document(name,services):
    result = dict(name=name,services=services)
    if volumes:=mounts(services):
        result["volumes"] = {key:{} for key in volumes}
    return result


def managed_name(base):
    if not isinstance(base,dict):
        raise ValueError("Choose a Compose document.")
    services = base.get("services")
    name = base.get("name",next(iter(services),None) if isinstance(services,dict) else None)
    if not isinstance(name,str):
        raise ValueError("Set a project name or define a service.")
    name = name if name.startswith("hv-") else "hv-"+name
    if not re.fullmatch(NAME,name):
        raise ValueError("Use a project name starting with a lowercase letter and containing only letters, digits and hyphens.")
    return name


def project_profiles(db,request):
    text,inputs = request.get("text"),request.get("inputs","")
    if not all(isinstance(v,str) and len(v)<=16384 for v in (text,inputs)):
        raise ValueError("Use documents up to 16 KiB each.")
    try:
        base = compose_document(text)
        name = managed_name(base)
    except (ValueError,TypeError,RecursionError,OverflowError):
        name = None
    if not isinstance(name,str) or not re.fullmatch(NAME,name):
        raise ValueError("Set a valid hv- project name in Compose before choosing a profile.")
    result = dict(project=name,profiles=[p for p in profiles(db) if p["project"] in ("",name)])
    try:
        values = declarations(inputs.splitlines())
        if any(v not in PREFERENCES.get(k,()) for k,v in values.items()):
            raise ValueError
        result["values"] = values
    except ValueError:
        result["errorInputs"] = "Use unique, supported non-secret KEY=value lines to save a profile."
    return result


def deployment_profile(db,uid):
    if type(uid) is int:
        for profile in profiles(db):
            if profile["id"]==uid:
                return profile
    raise ValueError("Choose a current environment profile.")


def stack_memory(spec):
    spec.setdefault("mem_limit","256m")
    for key in MEMORY_KEYS:
        if key not in spec:
            continue
        try:
            size = mapping.memory_bytes(spec[key])
        except ValueError:
            raise ValueError("Use a memory size such as 512m or 1g.") from None
        value = f"{size//1048576}m"
        if size%1048576 or value not in MEMORY_CHOICES:
            raise ValueError("Choose a supported memory limit between 128 MiB and 8 GiB.")
        spec[key] = value
    if "memswap_limit" in spec:
        memory_limits(spec)


def import_limits(layer):
    if not isinstance(layer,dict):
        return
    if "deploy" in layer:
        deploy = layer.pop("deploy")
        resources = deploy.get("resources") if isinstance(deploy,dict) else None
        limits = resources.get("limits") if isinstance(resources,dict) else None
        if (not isinstance(limits,dict) or not limits or set(limits)-{"memory","cpus"}
                or len(resources)!=1 or len(deploy)!=1):
            raise ValueError("Only deploy.resources.limits.memory and cpus are supported.")
        for key,value in limits.items():
            field = "mem_limit" if key=="memory" else key
            if field in layer:
                raise ValueError("Specify each limit once per file.")
            layer[field] = value
    if isinstance(layer.get("cpus"),str) and re.fullmatch(r"[0-2](?:\.[0-9]{1,9})?",layer["cpus"]):
        layer["cpus"] = float(layer["cpus"])


def import_port(entry):
    if isinstance(entry,dict):
        if (set(entry)-{"host_ip","target","published","protocol"} or entry.get("protocol","tcp")!="tcp"
                or entry.get("host_ip","127.0.0.1")!="127.0.0.1"):
            raise ValueError("Use TCP ports bound to 127.0.0.1.")
        return f"127.0.0.1:{entry.get('published')}:{entry.get('target')}"
    if not isinstance(entry,str):
        raise ValueError("Specify host and container TCP ports.")
    entry = entry.removesuffix("/tcp")
    return "127.0.0.1:"+entry if entry.count(":")==1 else entry


def import_ports(entries, published):
    if not isinstance(entries,list) or len(entries)>4:
        raise ValueError("Use a list of up to four port mappings per service.")
    ports = [import_port(entry) for entry in entries]
    for port in ports:
        match = re.fullmatch(r"127\.0\.0\.1:([1-9]\d{3,4}):([1-9]\d{0,4})",port,re.ASCII)
        if not match or not 1024<=int(match[1])<=65535 or int(match[2])>65535:
            raise ValueError("Use loopback TCP ports with host 1024–65535 and target 1–65535, such as 8080:80.")
        if match[1] in published:
            raise ValueError("Duplicate host port. Use a different host port for each binding.")
        published.add(match[1])
    return ports


def environment_entries(fields):
    if isinstance(fields,list):
        pairs = {}
        for line in fields:
            if not isinstance(line,str) or "=" not in line:
                raise ValueError("Use explicit KEY=value entries. Host environment inheritance is disabled.")
            key,value = line.split("=",1)
            if key in pairs:
                raise ValueError("Duplicate environment key in the same layer.")
            pairs[key] = value
        fields = pairs
    if not isinstance(fields,dict):
        raise ValueError("Use an environment mapping or a list of KEY=value entries.")
    return fields


def draft_syntax(request):
    """Report locations only. Parser messages may contain credentials or file content."""
    text,kind = request.get("text"),request.get("kind")
    if kind=="settings" and isinstance(text,str) and len(text)<=16384:
        try:
            values = compose_document(text)
        except (ValueError,TypeError,RecursionError,OverflowError):
            return dict(error="Check JSON or YAML syntax and duplicate keys.")
        if not isinstance(values,dict) or not all(isinstance(k,str) and type(v) in (str,int,bool) and
                not any(c in str(v) for c in "\r\n") for k,v in values.items()):
            return dict(error="Use a flat mapping with text, whole numbers or booleans.")
        return dict(values=values)
    if not isinstance(text,str) or len(text)>16384 or kind not in ("compose","inputs","existing","override"):
        raise ValueError("Use one Compose or input document up to 16 KiB.")
    if kind=="inputs":
        seen = set()
        for number,line in enumerate(text.splitlines(),1):
            try:
                keys = declarations([line])
            except ValueError:
                return dict(line=number,error="Check the input name and quotes.")
            if seen.intersection(keys):
                return dict(line=number,error="Duplicate input name.")
            seen.update(keys)
    elif text.strip():
        try:
            document = compose_document(text)
        except (ValueError,TypeError,RecursionError,OverflowError) as exc:
            mark = getattr(exc.__cause__,"problem_mark",None)
            line = mark.line+1 if mark else getattr(exc,"lineno",0)
            return dict(line=line,error="Check indentation, quotes and duplicate keys.")
        if not isinstance(document,dict) or not isinstance(document.get("services"),dict):
            return dict(line=0,error="Expected a services mapping.")
        services = document["services"]
        if not 1<=len(services)<=6:
            return dict(line=0,error="Use one to six services.")
        published = set()
        try:
            for name,spec in services.items():
                if not isinstance(spec,dict):
                    return dict(line=0,error="Every service needs a settings mapping.")
                if "ports" in spec:
                    import_ports(spec["ports"],published)
                if "environment" in spec:
                    environment_entries(spec["environment"])
                import_limits(spec)
                deps = spec.get("depends_on",[])
                if (not isinstance(deps,(list,dict)) or not all(isinstance(d,str) for d in deps)
                        or name in deps or len(set(deps))!=len(deps)):
                    return dict(line=0,error="Use unique dependencies on other services.")
                if kind!="existing" and "healthcheck" in spec:
                    service_probe(spec["healthcheck"])
            if kind=="compose":
                stack_schedule(services)
        except ValueError as exc:
            return dict(line=0,error=str(exc))
    return {}


def parse(text,override="",inputs="",*,profile=None,consumers=None,origins=None,imported=None):
    if consumers is None:
        consumers = {}
    if not all(isinstance(v,str) and len(v)<=16384 for v in (text,override,inputs)):
        raise ValueError("Use documents up to 16 KiB each.")
    try:
        base = compose_document(text)
        extra = compose_document(override) if override.strip() else {"services":{}}
        values = declarations(inputs.splitlines())
    except (ValueError,TypeError,RecursionError,OverflowError):
        raise ValueError("Check the YAML, duplicate keys and input file syntax.") from None
    name = managed_name(base)
    if imported is not None and base.get("name")!=name:
        imported["project"] = name
    base["name"] = name
    if "version" in base and re.fullmatch(r"[23](?:\.[0-9]+)?",str(base["version"])):
        del base["version"]
    if (set(base)-{"name","services","volumes"} or
            not isinstance(base.get("services"),dict) or not 1<=len(base["services"])<=6):
        raise ValueError("Use name: hv-<stack> and one to six services.")
    if profile and profile["project"] not in ("",base["name"]):
        raise ValueError("Select a shared profile or one belonging to this project.")
    services = base["services"]
    volumes = base.get("volumes",{})
    if (not isinstance(volumes,dict) or len(volumes)>8 or any(
            not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}",k) or v not in (None,{}) for k,v in volumes.items())):
        raise ValueError("Declare up to eight local named volumes without external names or driver options.")
    attached = set()
    if (not isinstance(extra,dict) or set(extra)!={"services"} or not isinstance(extra["services"],dict)
            or not extra["services"].keys()<=services.keys()):
        raise ValueError("Overrides must reference services in this file.")
    used = set()
    published = set()
    for name,spec in services.items():
        patch = extra["services"].get(name,{})
        import_limits(spec)
        import_limits(patch)
        common = {"image","environment","env_file","restart","mem_limit","memswap_limit","cpus"}
        if (not re.fullmatch(r"[a-z][a-z0-9-]{0,31}",name) or not isinstance(spec,dict) or not isinstance(patch,dict)
                or set(spec)-common-{"ports","depends_on","volumes","user","healthcheck","x-homelab-init"} or set(patch)-common-{"ports","healthcheck","depends_on"}):
            raise ValueError("Use image, environment, env_file, restart, mem_limit, memswap_limit and cpus. Keep volumes and user in the base. Add ports, dependencies or a health check in one layer only.")
        if "user" in spec and (not isinstance(spec["user"],str) or not re.fullmatch(r"[1-9][0-9]{0,5}:[1-9][0-9]{0,5}",spec["user"])):
            raise ValueError('Use a quoted non-root UID:GID such as "999:999".')
        for field in ("ports","healthcheck","depends_on"):
            if field in patch and field in spec:
                raise ValueError(f"Declare {field} in only one layer to avoid ambiguous merges.")
        paths = set()
        if not isinstance(spec.get("volumes",[]),list):
            raise ValueError("List mounts as volume:/data.")
        for index,entry in enumerate(spec.get("volumes",[])):
            if isinstance(entry,dict) and set(entry)=={"type","source","target"} and entry["type"]=="volume":
                entry = spec["volumes"][index] = f"{entry['source']}:{entry['target']}"
            key,_,path = entry.partition(":") if isinstance(entry,str) else ("","","")
            if (key not in volumes or key in attached or path in paths or
                    not re.fullmatch(r"/(?:data|config|storage|var/lib/[a-z0-9_-]+|app/(?:data|save|config|storage))",path)):
                raise ValueError("Use one named volume per data directory and one service per volume.")
            paths.add(path)
            attached.add(key)
        env = {}
        sources = {}
        inherited = set()
        # Resolve the supplied document before either explicit environment layer.
        for layer in (spec,patch):
            if "env_file" in layer:
                source = layer.pop("env_file")
                if source not in (".env","./.env",[".env"],["./.env"]) or not values:
                    raise ValueError("Use env_file: .env and supply non-secret settings in Inputs (.env).")
                if any(v not in PREFERENCES.get(k,()) for k,v in values.items()):
                    raise ValueError("Use only supported non-secret values in env_file.")
                env.update(values)
                sources.update({k:dict(source="Inputs (.env)",layer="env_file") for k in values})
                used.update(values)
        for layer in (spec,patch):
            fields = environment_entries(layer.get("environment",{}))
            for key,value in fields.items():
                inherited.discard(key)
                origin = dict(source="Literal",layer="Compose" if layer is spec else "Override")
                ref = re.fullmatch(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?:(:-|-)([^{}$]+))?\}",value) if isinstance(value,str) else None
                if ref:
                    fallback = ref[3]
                    if ref[1]!=key or (fallback is not None and fallback not in PREFERENCES.get(key,())):
                        raise ValueError("Use a matching input name and a supported non-secret default.")
                    if key in values:
                        used.add(key)
                        value = values[key]
                        origin["source"] = "Inputs (.env)"
                    elif profile and key in profile["effective"]:
                        inherited.add(key)
                        origin.update(source="Profile",profile=profile["name"],profileId=profile["id"],
                                      inherited=key not in profile["values"])
                        value = profile["effective"][key]
                    else:
                        value = fallback
                        origin["source"] = "Default"
                    if ref[2]==":-" and value=="empty":
                        value = fallback
                        inherited.discard(key)
                        origin = dict(source="Default",layer=origin["layer"])
                if type(value) is int:
                    value = str(value)
                if value not in PREFERENCES.get(key,()):
                    raise ValueError("Use supported non-secret environment preferences and explicit values.")
                env[key] = value
                sources[key] = origin
        if origins is not None and sources:
            origins[name] = sources
        if inherited:
            consumers[name] = sorted(inherited)
        spec.update(patch)
        spec["environment"] = env
        deps = spec.get("depends_on",[])
        if "ports" in spec:
            mapped = import_ports(spec["ports"],published)
            if imported is not None and mapped!=spec["ports"]:
                imported.setdefault("loopback",[]).append(name)
            spec["ports"] = mapped
        if isinstance(deps,dict):
            if any(rule!={"condition":"service_healthy"} for rule in deps.values()):
                raise ValueError("Managed dependencies must wait for service_healthy.")
            spec["depends_on"] = deps = list(deps)
        if (not isinstance(deps,list) or not all(isinstance(d,str) and d!=name and d in services for d in deps)
                or len(deps)!=len(set(deps))):
            raise ValueError("Use unique dependencies on other services in this project.")
        stack_memory(spec)
        if (spec.setdefault("restart","no") not in ("no","unless-stopped","on-failure")
                or type(spec.setdefault("cpus",0.5)) not in (float,int) or not 0.1<=spec["cpus"]<=2):
            raise ValueError("Use 0.1–2 CPUs and a supported restart policy.")
        spec["cpus"] = int(spec["cpus"]) if spec["cpus"] in (1,2) else spec["cpus"]
        test = service_probe(spec["healthcheck"]) if "healthcheck" in spec else ()
        spec["id"] = image_id(spec.get("image"),paths,test)
        if "x-homelab-init" in spec and (spec["x-homelab-init"]!="postgres" or spec["id"]!=POSTGRES19
                or paths!={"/var/lib/postgresql"} or spec.get("user")!="999:999"
                or test!=("CMD","pg_isready","-h","127.0.0.1")):
            raise ValueError("PostgreSQL initialization needs the reviewed postgres:19 image, user 999:999, one /var/lib/postgresql volume and the readiness probe.")
    if attached!=volumes.keys():
        raise ValueError("Remove unused volume declarations. Existing data is retained.")
    if profile and not consumers:
        raise ValueError("No service uses this profile. Reference a profile key such as ${TZ} or clear the profile.")
    if used!=values.keys():
        raise ValueError("Use each input in env_file or reference it by the same environment key.")
    return base["name"],services


def model(name,owner,services):
    specs = {}
    for key,item in services.items():
        spec = {k:v for k,v in item.items() if k not in ("id","depends_on")}
        spec.update(image=item["id"],labels={OWNER:owner},read_only=True,cap_drop=["ALL"],
                    security_opt=["no-new-privileges:true"],pids_limit=128,pull_policy="never",
                    tmpfs=["/tmp:rw,noexec,nosuid,nodev,size=32m"],
                    healthcheck=stack_health(item.get("healthcheck",{})),
                    depends_on={d:{"condition":"service_healthy"} for d in item.get("depends_on",[])})
        if spec.pop("x-homelab-init",None)=="postgres":
            spec["tmpfs"].append("/run/postgresql:rw,noexec,nosuid,nodev,size=4m,uid=999,gid=999,mode=0700")
        specs[key] = spec
    network = {"labels":{OWNER:owner},"internal":not any(v.get("ports") for v in services.values())}
    result = dict(name=name,services=specs,networks={"default":network})
    if volumes:=mounts(services):
        result["volumes"] = {key:dict(external=True,name=name+"_"+key) for key in volumes}
    return json.dumps(result,sort_keys=True)


def compose(name,body,*args,timeout=8):
    return cli("compose","--project-name",name,"-f","-",*args,body=body,timeout=timeout)


def hashes(name,body):
    try:
        return dict(line.split() for line in compose(name,body,"config","--hash","*").splitlines())
    except (subprocess.SubprocessError,ValueError):
        raise ValueError("Docker Compose rejected the model. Check dependencies and resource settings.") from None


class IdentityConflict(ValueError):
    """A competing change makes both forward writes and rollback unsafe."""


def current(name,owner,allowed):
    rows = [r for r in docker() if r[6]==name]
    net = cli("network","ls","--no-trunc","--filter","name=^"+name+"_default$","--format","{{.ID}}")
    if net and (not re.fullmatch("[a-f0-9]{64}",net) or cli("network","inspect",net,"--format",
            '{{index .Labels "'+OWNER+'"}}')!=owner):
        raise IdentityConflict("A different owner controls the project network.")
    ids = {}
    for r in rows:
        key = r[7]
        mounted = {(m["Type"],m.get("Name"),m["Destination"],m["RW"]) for m in r[11] if m["Type"]!="tmpfs"}
        if (not any(key in specs and r[2]==specs[key]["id"] and r[19]==expected.get(key) and
                    mounted=={("volume",name+"_"+v,p,True) for v,(s,p) in mounts(specs).items() if s==key}
                    for specs,expected in allowed)
                or r[17] or key in ids or
                cli("inspect","--type","container","--format",'{{index .Config.Labels "'+OWNER+'"}}',r[0])!=owner):
            raise IdentityConflict("Unexpected service, identity, mount or ownership. Inspect Docker before continuing.")
        ids[key] = r[0]
    if net:
        members = cli("network","inspect",net,"--format",'{{range $id, $_ := .Containers}}{{$id}} {{end}}')
        if set(members.split())-set(ids.values()):
            raise IdentityConflict("Another container is using this project network.")
    return rows,ids,net


def verify(name,owner,specs,expected):
    rows,ids,net = current(name,owner,[(specs,expected)])
    if bool(net)!=bool(specs):
        raise ValueError("Project network changed.")
    verify_services(name,rows,specs,expected)
    return dict(containers=ids,network=net)


def verify_services(name,rows,specs,expected):
    if {r[7] for r in rows}!=specs.keys():
        raise ValueError("The expected service list changed.")
    for row in rows:
        spec = specs[row[7]]
        ports = [binding["HostIp"]+":"+binding["HostPort"]+":"+target.split("/")[0]
                 for target,bindings in (row[10] or {}).items() for binding in bindings or []]
        if "memswap_limit" in spec and row[21]!=mapping.memory_bytes(spec["memswap_limit"]):
            raise ValueError("Docker RAM and swap limit differs from the approved setting.")
        if spec.get("healthcheck",{}).keys() & STACK_TIMING.keys():
            timing = stack_health(spec["healthcheck"])
            live = row[33] if len(row)>33 else None
            if (not live or live[3]!=timing["retries"] or any(
                    live[i]!=int(timing[k][:-1])*1000000000 for i,k in enumerate(("interval","timeout","start_period")) if k in timing)):
                raise ValueError("Docker health check timings differ from the approved settings.")
        if sorted(ports)!=sorted(spec.get("ports",[])) or set(row[9])!={name+"_default"}:
            raise ValueError("Port bindings or network membership changed.")
    if any(r[2]!=specs[r[7]]["id"] or r[19]!=expected[r[7]] or
                r[4:6]!=["running","healthy"] or r[20]!=int(specs[r[7]]["mem_limit"][:-1])*1024**2
                or r[24]!=round(specs[r[7]]["cpus"]*1e9) or r[22]!=specs[r[7]]["restart"] or
                not set(k+"="+v for k,v in specs[r[7]]["environment"].items())<=set(r[18]) for r in rows):
        raise ValueError("Project identity, health or runtime settings differ from the approved state.")


def state(db,name,*,for_power=False):
    last = control.latest(db,"deploy/"+name)
    if not last:
        return 0,{},None
    version,body,result = last
    if result not in ("Verified","Rolled back"):
        raise ValueError("Unfinished deployment. Reconcile the project and receipt before retrying.")
    plan = json.loads(body)
    specs = plan["after" if result=="Verified" else "before"]
    if not for_power:
        for key in specs:
            control.check_recovery(control.latest(db,f"power/{name}/{key}"),"set")
    return version,specs,plan


def stack_origins(plan,*,prior=False):
    if not plan:
        return {}
    if prior:
        return plan.get("beforeOrigins",{})
    if "origins" in plan:
        return plan["origins"]
    # Older receipts only recorded the final profile consumers.
    profile = plan.get("profile",{})
    return {service:{key:dict(source="Profile",profile=profile["name"],profileId=profile["id"])
                     for key in keys} for service,keys in profile.get("consumers",{}).items()}


def latest_projects(db):
    return db.execute("""SELECT id,target,plan,outcome FROM control_changes WHERE id IN
            (SELECT MAX(id) FROM control_changes WHERE target LIKE 'deploy/%' GROUP BY target) ORDER BY target""")


def projects(db):
    rows = []
    for version,target,body,status in latest_projects(db):
        plan = json.loads(body)
        item = dict(name=target[7:],status=status,version=version)
        if status in ("Verified","Rolled back"):
            specs = plan["after" if status=="Verified" else "before"]
            active = mounts(specs)
            if specs:
                item["containers"] = plan["verified"]["containers"]
                item["origins"] = stack_origins(plan,prior=status=="Rolled back")
            item["retained"] = sorted(item["name"]+"_"+key for key,record in plan.get("storage",{}).items()
                                      if record.get("created") and key not in active)
            if not specs:
                if not item["retained"]:
                    continue
                item["status"] = "Storage retained"
                specs = plan["before"] or plan["after"]
            services = {k:{f:v for f,v in s.items() if f!="id"} for k,s in specs.items()}
            if item["status"]=="Storage retained":
                for key,spec in services.items():
                    spec["image"] = specs[key]["id"]
            item["text"] = json.dumps(document(item["name"],services),indent=2)
        rows.append(item)
    backups = []
    for rid,finished,body in db.execute("""SELECT id,finished,plan FROM control_changes WHERE id IN
            (SELECT MAX(id) FROM control_changes WHERE target LIKE 'recovery/hv-%' AND outcome='Verified'
             GROUP BY target) ORDER BY finished DESC"""):
        saved = json.loads(body)
        backups.append(dict(receipt=rid,saved=finished,**{k:saved[k] for k in
                            ("project","service","volumes","disk","destinationDisk","files","bytes","name")}))
    return dict(projects=rows,preferences=PREFERENCES,healthChoices=STACK_TIMING,memoryChoices=MEMORY_CHOICES,volumeBackups=backups)


def edit_service(before,request,version):
    service = request["service"]
    changes = request["values"]
    if type(request["version"])!=int or request["version"]!=version:
        raise ValueError("The saved stack changed. Reload it before editing.")
    if not isinstance(service,str) or service not in before or not isinstance(changes,dict) or not changes:
        raise ValueError("Select a deployed service and change at least one setting.")
    current = before[service]
    env = current["environment"].copy()
    updated = dict(current,environment=env)
    for key,value in changes.items():
        if key=="memswap_limit" and value is None:
            updated.pop(key,None)
        elif key in ("cpus","mem_limit","memswap_limit","restart","depends_on","ports"):
            updated[key] = value
        elif key in STACK_TIMING:
            check = dict(updated.get("healthcheck",{}))
            if value is None:
                check.pop(key,None)
            else:
                check[key] = value
            if check:
                updated["healthcheck"] = check
            else:
                updated.pop("healthcheck",None)
        elif key in PREFERENCES and value is None:
            env.pop(key,None)
        elif key in PREFERENCES and value in PREFERENCES[key]:
            env[key] = value
        else:
            raise ValueError("Use supported service settings and environment choices.")
    if changes.keys() & set(MEMORY_KEYS):
        stack_memory(updated)
    if "healthcheck" in updated:
        service_probe(updated["healthcheck"])
    return {**before,service:updated}


def validate_saved(name,services):
    if services:
        pinned = {k:dict(s,image=s["id"]) for k,s in services.items()}
        clean = {k:{f:v for f,v in s.items() if f!="id"} for k,s in pinned.items()}
        if parse(json.dumps(document(name,clean)))[1]!=pinned:
            raise ValueError("Cannot validate the saved configuration.")


def check_storage(plan,ids,create=False,*,recover=False):
    for key in plan["volumeActions"]:
        record = plan["storage"][key]
        volume = plan["name"]+"_"+key
        if not record.get("created"):
            if cli("volume","ls","--filter","name=^"+volume+"$","--format","{{.Name}}"):
                if not recover:
                    raise IdentityConflict("The planned volume name is already in use. Choose another volume.")
            elif create:
                cli("volume","create","--driver","local","--label",OWNER+"="+plan["owner"],
                    "--label",OWNER+".binding="+record["binding"],volume)
            else:
                continue
        try:
            details = cli("volume","inspect","--format",
                '[{{json .Driver}},{{json .Options}},{{json .CreatedAt}},{{json .Labels}}]',volume)
            driver,options,created,labels = json.loads(details)
        except (subprocess.SubprocessError,ValueError):
            raise IdentityConflict("Cannot verify project storage. Check Docker volumes before continuing.") from None
        if (driver!="local" or options or not created or not isinstance(labels,dict)
                or labels.get(OWNER)!=plan["owner"] or labels.get(OWNER+".binding")!=record["binding"]
                or created!=record.get("created",created)):
            raise IdentityConflict("Volume ownership or identity changed. Inspect storage before continuing.")
        users = cli("ps","-aq","--no-trunc","--filter","volume="+volume).split()
        if any(uid!=ids.get(record["service"]) for uid in users):
            raise IdentityConflict("A different container is attached to a project volume.")
        record["created"] = created


def migration(before,after,storage):
    desired = mounts(after)
    for key,(service,path) in mounts(before).items():
        if desired.get(key)!=(service,path) or before[service]["id"]==after[service]["id"]:
            continue
        spec = after[service]
        original = dict(spec,image=before[service]["image"],id=before[service]["id"])
        if before!={**after,service:original}:
            raise ValueError("Change only one service image. Keep all its mounts unchanged.")
        copies = {}
        volumes = []
        for entry in spec["volumes"]:
            source,directory = entry.split(":")
            record = storage.get(source,{})
            if (not record.get("created") or record.get("image")!=original["id"]
                    or record.get("service")!=service or record.get("path")!=directory):
                raise IdentityConflict("The original volume does not match its receipt.")
            dest = source[:22]+"-"+secrets.token_hex(4)
            if dest in storage or dest in desired or dest in copies:
                raise ValueError("Volume name collision. Preview again.")
            copies[dest] = source
            volumes.append(dest+":"+directory)
        spec["volumes"] = volumes
        result = dict(service=service,copies=copies,checker=CHECK_IMAGE)
        if len(copies)==1:
            result.update(source=source,dest=dest)
        return result
    return {}


def stack_recovery(db,request):
    name,rid = request.get("recover"),request.get("version")
    if (set(request)!={"recover","version"} or not isinstance(name,str) or not re.fullmatch(NAME,name)
            or type(rid) is not int):
        raise ValueError("Select the interrupted stack and its version.")
    last = control.latest(db,"deploy/"+name)
    if not last or last[0]!=rid or last[2]!="Recovery required":
        raise ValueError("Refresh saved stacks and select the current interrupted deployment.")
    control.check_recovery(last,"adopt")
    prior = json.loads(last[1])
    for key in prior["before"].keys()|prior["after"].keys():
        control.check_recovery(control.latest(db,f"power/{name}/{key}"),"set")
    sides = [(prior["before"],prior["oldHashes"]),(prior["after"],prior["newHashes"])]
    rows,ids,net = current(name,prior["owner"],sides)
    observed = {r[7]:r[19] for r in rows}
    matches = [(specs,expected,result) for (specs,expected),result in zip(sides,("Rolled back","Verified"))
               if observed==expected and bool(specs)==bool(net)]
    if len(matches)!=1:
        raise ValueError("Docker must match exactly one complete deployment. Check partial or ambiguous changes.")
    specs,expected,result = matches[0]
    original = prior["live"]
    if net and original["network"] and net!=original["network"] or any(
            original["containers"].get(k)!=uid for k,uid in ids.items()
            if prior["oldHashes"].get(k)==prior["newHashes"].get(k)):
        raise IdentityConflict("The network or an unchanged container was replaced.")
    validate_saved(name,specs)
    if specs and hashes(name,model(name,prior["owner"],specs))!=expected:
        raise ValueError("Compose model changed.")
    verify_services(name,rows,specs,expected)
    check_storage(prior,ids,recover=True)
    for key in mounts(specs):
        volume = prior["storage"][key]
        if not volume.get("created") or volume.get("incomplete"):
            raise ValueError("Missing volume or incomplete initialization or migration. Inspect storage first.")
    return dict(prior,action="reconcile",resolution=result,recoveryReceipt=rid,
                verified=dict(containers=ids,network=net),expires=int(time.time())+300,nonce=secrets.token_hex(12))


def preview(db,request,*,root=None):
    if "recover" in request:
        plan = stack_recovery(db,request)
        return dict(plan=plan,fingerprint=sign({"deploy":plan}))
    profile = None
    consumers = {}
    origins = {}
    imported = {}
    undo = "restore" in request
    remove = "remove" in request
    edit = "project" in request
    backup = None
    if "backupReceipt" in request:
        import verification
        name = request.get("name","hv-restore-"+secrets.token_hex(4))
        if set(request)-{"backupReceipt","name"} or not isinstance(name,str) or not re.fullmatch(NAME,name):
            raise ValueError("Choose a new hv- project for the restored service.")
        if control.latest(db,"deploy/"+name):
            raise ValueError("Choose a new project name. Existing volumes cannot be overwritten.")
        backup,spec,archive = verification.volume_source(db,root,request["backupReceipt"])
        after = {backup["service"]:spec}
        validate_saved(name,after)
        verification.volume_archive(backup["volumes"],archive=archive)
    elif edit:
        name = request["project"]
        if (set(request)-{"environmentPeers"}!={"project","service","version","values"}
                or not isinstance(name,str) or not re.fullmatch(NAME,name)):
            raise ValueError("Choose a saved project, service and version.")
    elif undo or remove:
        name = request.get("remove" if remove else "restore")
        if len(request)!=1 or not isinstance(name,str) or not re.fullmatch(NAME,name):
            raise ValueError("Choose a visualizer project.")
    else:
        if "text" not in request or set(request)-{"text","override","inputs","profileId"}:
            raise ValueError("Select a Compose file.")
        if request.get("profileId") is not None:
            profile = deployment_profile(db,request["profileId"])
        name,after = parse(request["text"],request.get("override",""),request.get("inputs",""),
                           profile=profile,consumers=consumers,origins=origins,imported=imported)
    version,before,last = state(db,name)
    if version and "project" in imported:
        raise ValueError(f"An imported file cannot replace a saved project. Use name: {name} explicitly to update it.")
    if backup and version:
        raise ValueError("The destination stack changed. Review again.")
    previous_origins = stack_origins(last,prior=last and before==last["before"])
    if edit:
        after = edit_service(before,request,version)
        origins = {service:fields.copy() for service,fields in previous_origins.items()}
        peers = request.get("environmentPeers",[])
        values = {k:v for k,v in request["values"].items() if k in PREFERENCES}
        if (not isinstance(peers,list) or len(peers)>=len(before) or
                any(not isinstance(p,str) or p not in before or p==request["service"] for p in peers)
                or len(set(peers))!=len(peers) or peers and not values):
            raise ValueError("Choose other services in this stack and at least one environment change.")
        for service in peers:
            after = edit_service(after,dict(service=service,version=version,values=values),version)
        for service in [request["service"],*peers]:
            for key in values:
                if key not in after[service]["environment"]:
                    origins.get(service,{}).pop(key,None)
                elif after[service]["environment"][key]!=before[service]["environment"].get(key):
                    origins.setdefault(service,{})[key] = dict(source="Service settings")
        validate_saved(name,after)
    elif remove:
        if not before:
            raise ValueError("Choose a deployed visualizer project.")
        after = {}
    elif undo:
        if not last:
            raise ValueError("No previous deployment found.")
        after = last["before"]
        origins = stack_origins(last,prior=True)
        validate_saved(name,after)
    validate_saved(name,before)
    if before==after:
        raise ValueError("No deployment changes found.")
    if before and after and any(v.get("ports") for v in before.values())!=any(v.get("ports") for v in after.values()):
        raise ValueError("Keep the same network isolation mode when editing a stack.")
    ports = {p.split(":")[1]:k for k,s in before.items() for p in s.get("ports",[])}
    for key,spec in after.items():
        for port in spec.get("ports",[]):
            if ports.setdefault(port.split(":")[1],key)!=key:
                raise ValueError("Choose a different host port. Another service uses this one.")
    owner = last["owner"] if last else secrets.token_hex(16)
    storage = last.get("storage",{}) if last else {}
    copy = migration(before,after,storage)
    previous,desired = mounts(before),mounts(after)
    actions = {}
    for key in sorted(previous.keys()|desired.keys()):
        if key in previous and key not in storage:
            raise IdentityConflict("Missing storage receipt. Reconcile the project before editing.")
        if key not in desired:
            actions[key] = "Retain"
            continue
        service,path = desired[key]
        binding = dict(service=service,path=path,image=after[service]["id"])
        if key in storage and storage[key].get("incomplete"):
            raise ValueError("Incomplete volume. Use a fresh volume name or retry the upgrade from the original volume.")
        if key in storage and any(storage[key].get(k)!=v for k,v in binding.items()):
            raise ValueError("Volume is bound to another service, directory or image. Review data migration first.")
        if key not in storage:
            if len(storage)>=32:
                raise ValueError("Project storage history is full. Review retained volumes before allocating more.")
            storage[key] = dict(binding,binding=secrets.token_hex(16))
        actions[key] = "Reuse" if storage[key].get("created") else "Create"
    for dest in copy.get("copies",{}):
        actions[dest] = "Copy"
        storage[dest]["incomplete"] = True
    waves,_ = stack_schedule(before)
    _,wait = stack_schedule(after)
    old = hashes(name,model(name,owner,before)) if before else {}
    new = hashes(name,model(name,owner,after)) if after else {}
    live = verify(name,owner,before,old)
    if last and live!=last["verified"]:
        raise ValueError("Live resources changed outside this dashboard.")
    plan = dict(target="deploy/"+name,name=name,scope="deploy",version=version,owner=owner,
                storage=storage,volumeActions=actions,migration=copy,beforeOrigins=previous_origins,origins=origins,
                action="Remove" if remove else "Restore" if undo else "Update" if before else "Create",
                added=sorted(after.keys()-before.keys()),removed=sorted(before.keys()-after.keys()),before=before,after=after,
                startupSeconds=wait,stopOrder=[group for wave in reversed(waves) if (group:=[k for k in wave if k not in after])],
                oldHashes=old,newHashes=new,live=live,expires=int(time.time())+300,nonce=secrets.token_hex(12))
    if imported:
        plan["imported"] = imported
    if backup:
        plan.update(action="Restore copy",volumeBackup=backup)
    for key,(service,_) in desired.items():
        if backup:
            actions[key] = "Restore"
            storage[key]["incomplete"] = True
        elif actions[key]=="Create" and after[service]["id"]==POSTGRES19:
            if after[service].get("x-homelab-init")!="postgres":
                raise ValueError("For a new postgres:19 volume, add x-homelab-init: postgres to the service.")
            target = f"HomelabVisualizer/{name}/{service}/{key}"
            written = postgres_credential(target)[0]
            plan.setdefault("postgresInit",{})[key] = dict(target=target,version=written)
            storage[key]["incomplete"] = True
    if profile:
        plan["profile"] = dict(id=profile["id"],name=profile["name"],project=profile["project"],consumers=consumers)
    plan["healthTimings"] = {}
    for side in ("before","after"):
        plan["healthTimings"][side] = {key:{k:v for k,v in stack_health(spec.get("healthcheck",{})).items() if k in STACK_TIMING}
                                       for key,spec in plan[side].items()}
    ready(plan,preview=True)
    check_storage(plan,live["containers"])
    return dict(plan=plan,fingerprint=sign({"deploy":plan}))


class PortConflict(ValueError):
    pass


def check_ports(plan):
    def published(side):
        return {int(p.split(":")[1]) for s in plan[side].values() for p in s.get("ports",[])}
    for port in published("after")-published("before"):
        try:
            with socket.socket() as sock:
                sock.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
                sock.bind(("127.0.0.1",port))
        except OSError:
            raise PortConflict(f"Local TCP port {port} is unavailable. Choose another host port.") from None


def ready(plan,*,preview=False):
    check_ports(plan)
    if plan.get("migration"):
        if plan["migration"]["checker"]!=CHECK_IMAGE or cli("image","inspect","--format","{{.Id}}",CHECK_IMAGE)!=CHECK_IMAGE:
            raise ValueError("The pinned local volume checker is unavailable.")
    images = {(s["id"],tuple(v.split(":")[1] for v in s.get("volumes",[])),
               service_probe(s["healthcheck"]) if "healthcheck" in s else ())
              for side in ("before","after") for s in plan[side].values()}
    for uid,targets,test in images:
        if image_id(uid,targets,test)!=uid:
            raise ValueError("An approved image is unavailable.")
    check_locks(preview=preview)


def check_locks(locks=None,*,preview=False):
    for label,path in maintenance.LOCKS.items():
        if locks is not None:
            try:
                handle = _winapi.CreateFile(str(path),_winapi.GENERIC_READ,0,0,_winapi.OPEN_EXISTING,0,0)
            except OSError:
                raise ValueError(f"{label} lock unavailable. Review again when idle.") from None
            locks.callback(_winapi.CloseHandle,handle)
            continue
        status = maintenance.lock_status(path)
        if status=="Sharing conflict" and preview:
            # The managed update lock can stay busy for several seconds each minute.
            # Poll only that file, then recheck the whole set without another wait.
            retries = 25 if label=="Managed update" else 1
            for attempt in range(retries):
                time.sleep(.4)
                if attempt+1==retries or maintenance.lock_status(path)!="Sharing conflict":
                    break
            return check_locks()
        if status!="Readable":
            advice = {"Sharing conflict":"Check WUD maintenance and preview again when idle.",
                      "Access denied":"Check the file permissions with the WUD owner.",
                      "Absent":"Check the WUD installation."}.get(status,"Check the WUD lock file.")
            raise ValueError(f"WUD {label.lower()} lock · {status}. {advice}")


COPY_SCRIPT = """
import hashlib, os, shutil, signal, stat, sys
from pathlib import Path
signal.alarm(25)
count = total = 0
def copy(src, dst, depth):
    global count, total
    count += 1
    info = src.lstat()
    mode = info.st_mode
    if depth>20 or count>10000 or mode & 0o6000 or os.listxattr(src,follow_symlinks=False):
        raise ValueError()
    if stat.S_ISDIR(mode):
        if depth:
            dst.mkdir()
        for child in src.iterdir():
            copy(child,dst/child.name,depth+1)
    elif stat.S_ISREG(mode) and info.st_nlink==1:
        total += info.st_size
        if total>512*1024*1024:
            raise ValueError()
        with src.open('rb') as reader, dst.open('xb') as writer:
            shutil.copyfileobj(reader,writer)
        with src.open('rb') as a, dst.open('rb') as b:
            if hashlib.file_digest(a,'sha256').digest()!=hashlib.file_digest(b,'sha256').digest():
                raise ValueError()
    else:
        raise ValueError()
    os.chown(dst,info.st_uid,info.st_gid)
    os.chmod(dst,stat.S_IMODE(mode))
    os.utime(dst,ns=(info.st_atime_ns,info.st_mtime_ns))
    check = dst.lstat()
    if (check.st_mode,check.st_uid,check.st_gid,check.st_mtime_ns)!=(mode,info.st_uid,info.st_gid,info.st_mtime_ns):
        raise ValueError()
for i in range(int(sys.argv[1])):
    source, dest = Path('/source'+str(i)), Path('/dest'+str(i))
    if not os.statvfs(source).f_flag & os.ST_RDONLY or any(dest.iterdir()):
        raise ValueError()
    copy(source,dest,0)
print('verified')
"""


def copy_volume(plan):
    copy = plan["migration"]
    ids = plan["live"]["containers"]
    uid = ids[copy["service"]]
    pairs = copy["copies"]
    mount = "type=volume,volume-nocopy,src="+plan["name"]+"_"
    args = []
    for i,(dest,source) in enumerate(pairs.items()):
        args.extend(["--mount",mount+source+f",dst=/source{i},readonly","--mount",mount+dest+f",dst=/dest{i}"])
    cli("container","stop","--timeout","-1",uid,timeout=35)
    check_storage(plan,ids)
    def stopped():
        return cli("container","inspect","--format","{{.State.Running}} {{.State.ExitCode}} {{.RestartCount}}",uid)
    state = stopped()
    if not state.startswith("false 0 "):
        raise ValueError("The service did not stop cleanly.")
    result = cli("run","--rm","-i","--pull=never","--network=none","--read-only","--cap-drop=ALL",
        "--cap-add=CHOWN","--cap-add=DAC_OVERRIDE","--cap-add=FOWNER","--security-opt=no-new-privileges",
        "--pids-limit=12","--memory=128m","--memory-swap=128m","--cpus=0.5","--log-driver=none",
        *args,CHECK_IMAGE,"python","-IB","-",str(len(pairs)),body=COPY_SCRIPT,timeout=34)
    if result!="verified" or stopped()!=state:
        raise ValueError("Cannot verify a consistent copy.")
    for dest in pairs:
        del plan["storage"][dest]["incomplete"]


def stack_schedule(services):
    # Independent services start together. Each dependent waits for its slowest prerequisite.
    finish = {}
    waves = []
    while len(finish)<len(services):
        wave = sorted(key for key,spec in services.items() if key not in finish
                      and all(dep in finish for dep in spec.get("depends_on",[])))
        if not wave:
            raise ValueError("Check for a missing service or a dependency cycle.")
        waves.append(wave)
        for key in wave:
            spec = services[key]
            timing = stack_health(spec.get("healthcheck",{}))
            startup = timing.get("start_period",timing["interval"])
            budget = max(25,int(startup[:-1])+int(timing["timeout"][:-1])+5)
            finish[key] = budget+max((finish[d] for d in spec.get("depends_on",[])),default=0)
    return waves,max(finish.values(),default=0)


def transition(plan,reverse=False):
    name,owner = plan["name"],plan["owner"]
    specs,expected = (plan["before"],plan["oldHashes"]) if reverse else (plan["after"],plan["newHashes"])
    allowed = [(plan["before"],plan["oldHashes"]),(plan["after"],plan["newHashes"])]
    _,ids,net = current(name,owner,allowed)
    if not reverse and dict(containers=ids,network=net)!=plan["live"]:
        raise IdentityConflict("Resource identity changed before deployment.")
    check_storage(plan,ids)
    retiring = {key:uid for key,uid in ids.items() if key not in specs}
    if specs:
        body = model(name,owner,specs)
        if hashes(name,body)!=expected:
            raise ValueError("Compose model changed.")
        _,wait = stack_schedule(specs)
        if not reverse:
            check_ports(plan)
        compose(name,body,"up","-d","--wait","--wait-timeout",str(wait),"--timeout","-1","--no-build","--pull","never",timeout=wait+11)
        if retiring:
            rows,updated,network = current(name,owner,allowed)
            if network!=net or {k:i for k,i in updated.items() if k not in specs}!=retiring:
                raise IdentityConflict("Resources changed before service removal.")
            verify_services(name,[r for r in rows if r[7] in specs],specs,expected)
    if retiring:
        waves,_ = stack_schedule(plan["after" if reverse else "before"])
        for wave in reversed(waves):
            group = [retiring[key] for key in wave if key in retiring]
            if group:
                cli("container","stop","--timeout","-1",*group,timeout=35)
        cli("container","rm",*retiring.values())
    if not specs and net:
        cli("network","rm",net)
    live = verify(name,owner,specs,expected)
    check_storage(plan,live["containers"])
    return live


def apply(db,approval,*,root=None):
    plan,fp = approval.get("plan"),approval.get("fingerprint")
    if not isinstance(plan,dict) or sign({"deploy":plan})!=fp or approval.get("confirm")!=plan["name"]:
        raise ValueError("Confirm the exact project and fingerprint.")
    if not control.LOCK.acquire(blocking=False):
        raise ValueError("Change in progress.")
    try:
        name = plan["name"]
        if plan["action"]=="reconcile":
            with ExitStack() as locks,db:
                check_locks(locks)
                checked = stack_recovery(db,dict(recover=name,version=plan["recoveryReceipt"]))
                db.execute("BEGIN IMMEDIATE")
                if (dict(checked,expires=plan["expires"],nonce=plan["nonce"])!=plan or time.time()>=plan["expires"]
                        or control.latest(db,plan["target"])[0]!=plan["recoveryReceipt"]):
                    raise ValueError("Recovery evidence changed or expired. Review again.")
                now = time.time()
                uid = db.execute("""INSERT INTO control_changes(target,approved,finished,fingerprint,plan,actor,outcome)
                    VALUES(?,?,?,?,?,?,?)""",(plan["target"],now,now,fp,json.dumps(plan),os.getlogin(),plan["resolution"])).lastrowid
            return dict(id=uid,target=plan["target"],fingerprint=fp,outcome=plan["resolution"])
        ready(plan)
        if "volumeBackup" in plan:
            import verification
            proof,spec,archive = verification.volume_source(db,root,plan["volumeBackup"]["receipt"])
            if (proof!=plan["volumeBackup"] or proof["checker"]!=CHECK_IMAGE or plan["version"] or
                    plan["after"]!={proof["service"]:spec} or plan["volumeActions"]!=dict.fromkeys(proof["volumes"],"Restore")):
                raise ValueError("The backup or destination changed. Review again.")
        with ExitStack() as locks:
            check_locks(locks)
            if (state(db,name)[:2]!=(plan["version"],plan["before"]) or
                    verify(name,plan["owner"],plan["before"],plan["oldHashes"])!=plan["live"] or
                    time.time()>=plan["expires"]):
                raise ValueError("Stale or expired deployment. Preview again.")
            check_storage(plan,plan["live"]["containers"])
            if "profile" in plan:
                source = plan["profile"]
                current = deployment_profile(db,source["id"])
                if (current["project"]!=source["project"] or current["name"]!=source["name"] or
                        any(current["effective"].get(key)!=plan["after"][service]["environment"][key]
                            for service,keys in source["consumers"].items() for key in keys)):
                    raise ValueError("Environment profile changed. Preview the deployment again.")
            passwords = {}
            for key,reference in plan.get("postgresInit",{}).items():
                written,passwords[key] = postgres_credential(reference["target"])
                if written!=reference["version"]:
                    raise ValueError("PostgreSQL credential changed. Preview again.")
            with db:
                uid = db.execute("""INSERT INTO control_changes(target,approved,fingerprint,plan,actor,outcome)
                    VALUES(?,?,?,?,?,'Pending')""",(plan["target"],time.time(),fp,json.dumps(plan),os.getlogin())).lastrowid
            outcome = "Recovery required"
            record = json.loads(json.dumps(plan))
            try:
                check_storage(record,plan["live"]["containers"],create=True)
                if "volumeBackup" in plan:
                    verification.volume_archive(proof["volumes"],archive=archive,destination=name)
                    check_storage(record,{})
                    for key in proof["volumes"]:
                        del record["storage"][key]["incomplete"]
                for key in plan.get("postgresInit",{}):
                    init_postgres(record,key,passwords.pop(key))
                if record.get("migration"):
                    copy_volume(record)
                record["verified"] = transition(record)
                outcome = "Verified"
            except subprocess.TimeoutExpired:
                record["failure"] = "Timeout. Docker state uncertain."
            except IdentityConflict as exc:
                record["failure"] = str(exc)
            except (OSError,ValueError,subprocess.SubprocessError) as exc:
                record["failure"] = "Verification failed" if isinstance(exc,ValueError) else "Docker command failed"
                try:
                    if isinstance(exc,PortConflict):
                        # Storage preparation can outlast a free port. No Compose write ran.
                        record["failure"] = str(exc)
                        live = verify(name,record["owner"],record["before"],record["oldHashes"])
                        if live!=record["live"]:
                            raise IdentityConflict("Original services changed.")
                        check_storage(record,live["containers"])
                        record["verified"] = live
                    else:
                        record["verified"] = transition(record,True)
                    outcome = "Rolled back"
                except (OSError,ValueError,subprocess.SubprocessError):
                    pass
            with db:
                db.execute("UPDATE control_changes SET finished=?,outcome=?,plan=? WHERE id=?",
                           (time.time(),outcome,json.dumps(record),uid))
            return dict(id=uid,target=plan["target"],fingerprint=fp,outcome=outcome)
    finally:
        control.LOCK.release()


def power_blocker(specs,states,key,action):
    if action in ("stop","restart"):
        for other,spec in specs.items():
            if key in spec.get("depends_on",[]) and states[other][0]!="exited":
                return dict(service=other,reason=f"Stop {other} first. It depends on {key}.")
    if action in ("start","restart"):
        for dep in specs[key].get("depends_on",[]):
            if states[dep]!=("running","healthy"):
                return dict(service=dep,reason=f"Start {dep} and wait for a healthy check before starting {key}.")


def managed_service(db,name,key,uid,action):
    version,specs,plan = state(db,name,for_power=True)
    if key not in specs or "container:"+plan["verified"]["containers"].get(key,"")!=uid:
        raise IdentityConflict("Select a service from the last verified deployment.")
    if action!="adopt":
        for service in specs:
            if service!=key:
                control.check_recovery(control.latest(db,f"power/{name}/{service}"),"set")
    expected = plan["newHashes" if specs==plan["after"] else "oldHashes"]
    rows,ids,net = current(name,plan["owner"],[(specs,expected)])
    if dict(containers=ids,network=net)!=plan["verified"]:
        raise IdentityConflict("Stack resources changed. Check ownership and the saved deployment.")
    check_storage(plan,ids)
    services = {r[7]:r for r in rows}
    blocker = power_blocker(specs,{r[7]:(r[4],r[5]) for r in rows},key,action)
    if blocker:
        raise ValueError(blocker["reason"])
    return services[key],version


def single_service(row,rows):
    return (row and len(row)>=33 and row[17] is False and re.fullmatch(r"[a-f0-9]{64}",row[19] or "")
            and sum(r[6:8]==row[6:8] for r in rows)==1)


def standard_policy(row):
    return row[22] in POLICIES and row[31]==0 and row[32] is False


def photo_peer(row,rows,action):
    service = f"{row[6]}/{row[7]}"
    if service==PHOTO_DB and action in ("stop","restart"):
        peer,reason = "photoprism","Stop PhotoPrism before interrupting its database."
    elif service==PHOTO_APP and action in ("start","restart"):
        peer,reason = "photoprism-mariadb","Start MariaDB and wait for a healthy check before starting PhotoPrism."
    else:
        return None
    other = next((r for r in rows if r[6:8]==[row[6],peer]),None)
    if not single_service(other,rows) or other[1]!="/"+peer:
        return dict(service=peer,reason=f"Verify the identity of {peer} before continuing.")
    result = dict(service=peer,uid="container:"+other[0])
    ready = other[4]=="exited" if service==PHOTO_DB else other[4:6]==["running","healthy"]
    if not ready:
        result["reason"] = reason
    return result


# Reviewed Compose inputs before the WUD image-only layers. A base edit needs review.
WUD_BASES = {
    "local-databases": (
        "57b88e1e4b9219793e9bf1b8ed92752c7289a37762326c7c1d3dac936aaacc70",
        "32cf1862978d796915e4f8a07414093590b764bf34540c1cd1d58cf8f6577d51"),
    "local-proxy": (
        "d8bb73edb05a50ea7718db8045f9e764a0e9df77d84cd1cc5319de6448c8b949",
        "e182b0b9708d99861a7c99046e9c512b1b04b75398b0ebe1a60ef9e55b803a3e",
        "826f45227ba7f361f0afe247bcf07a667e467f13c6d1842e35c95dad01bbb34f",
        "853898b276bf04cb6dc1b344378f2ec02c2ede6efe798fd6f251802f8ed24557"),
    "standalone-migration": (
        "0fab7e9caf5935f916788201afefddb487082522c68c0592676cfea276b931a3",
        "92cfd7bec0aa7a4d3cfb235f3ff6884ec6a19fe9e25f29e5288daaf3aa4ddce7",
        "7184853b3e1f09b52f12db8a10ffc9029576916d75a2d48599fd4a4f0ebcbca4"),
}


@lru_cache(maxsize=16)
def runtime_hashes(project,files,digest):
    # digest includes the deployment map entry and every file hash.
    return mapping.project_config(project,files,hashes=True)


def wud_owner(row,paths,owner,entry):
    project,service = row[6:8]
    files = tuple(map(Path,owner["files"]))
    base = WUD_BASES[project]
    if (len(paths)<=len(base) or list(files[:len(paths)])!=paths or
            tuple(network.read_config(p)[1] for p in files[:len(base)])!=base):
        return None
    folders = {"local-databases":"databases","local-proxy":"nginx-proxy-manager",
               "standalone-migration":"standalone-migration"}
    if files[0].parent!=mapping.ROOTS[0]/folders[project]:
        return None
    if project=="standalone-migration":
        if len(row[11] or [])!=1:
            return None
        mount = row[11][0]
        if (mount["Type"]!="volume" or not mount["RW"] or mount["Destination"]!="/var/lib/mysql"
                or not mount.get("Name")):
            return None
    selected = None
    for i,path in enumerate(files[len(base):],len(base)):
        if path.name!="candidate.json" or path.parent.parent!=mapping.OVERRIDES[0]/"managed-receipts":
            return None
        layer = json.loads(network.read_config(path)[0])
        if layer.keys()!={"services"} or len(layer["services"])!=1:
            return None
        name,spec = next(iter(layer["services"].items()))
        if name not in entry["Services"] or spec.keys()!={"image"}:
            return None
        image = spec["image"]
        if not re.fullmatch(r"[A-Za-z0-9._:/-]+@sha256:[0-9a-f]{64}",image):
            return None
        if name==service:
            if i>=len(paths):  # An unapplied update to this service is a real conflict.
                return None
            selected = path,image
    if selected is None or selected[1]!=row[3] or selected[1].split("@")[1]!=row[2]:
        return None
    receipt = json.loads(network.read_config(selected[0].with_name("receipt.json"))[0])
    if (receipt.get("Status")!="Healthy" or receipt.get("Container")!=row[1][1:]
            or receipt.get("Candidate")!=row[2]):
        return None
    if runtime_hashes(project,files,owner["digest"]).get(service)!=row[19]:
        # The recorded NPM hash includes the retired Artex network. Only accept the
        # reviewed image and base layers after Docker reports the shared network.
        if (project!="local-proxy" or len(files)!=5 or set(row[9])!={"homelab-network"} or
                row[19]!="d2a0e7c3d475b679d11e601e4822b2f29c5b1ce0b037a0d68973b2b517002533" or
                row[3]!="jc21/nginx-proxy-manager:2.17.1@sha256:d2af7b6fd844a03d20a4db93d0ec78391d66a87d71682ea84865bbb2493ad7de"):
            return None
    return owner["digest"]


def runtime_owner(row,projects):
    service = f"{row[6]}/{row[7]}"
    if row[1]!="/"+MAPPED_RUNTIME[service][0] or not row[15] or row[8]:
        return None
    paths = [Path(p) for p in row[15].split(",")]
    owner = mapping.owner_files(projects.get(row[6]),row[7],paths)
    if (service in (PHOTO_DB,"local-proxy/nginx-proxy-manager","local-databases/redis") and
            any(Path(file).name=="candidate.json" for file in owner.get("files",()))):
        try:
            return wud_owner(row,paths,owner,projects[row[6]])
        except (*maintenance.READ_ERRORS,subprocess.SubprocessError):
            return None
    if service==PHOTO_DB:
        # Docker still labels this instance with the pre-rename migration document.
        folder = mapping.ROOTS[0]/row[6]
        if (paths!=[folder/"stage-20261123-155616"/"compose.generated.json"]
                or row[19]!="7ed3569dea1240aee47b01ea554465493637e74e7b4365dea5c96a8db68dcdc3"
                or row[2]!="sha256:f4054da26e3a9dd6c8b5cc97363e544408b15c0fb369d7359c25dc04826eb6e1"
                or owner["state"]!="Different file chain" or len(row[11] or [])!=1):
            return None
        try:
            mapped = list(map(Path,owner["files"]))
            mount = row[11][0]
            if (mapped[0]!=folder/"compose.canonical.json" or mount["Type"]!="volume" or not mount["RW"]
                    or network.read_config(paths[0])[1]!="00cf7513a89ca38b0e6fa0fff3c4e224bc9b54a56d26ffab50245353a47f52fd"):
                return None
            spec = json.loads(network.read_config(mapped[0])[0])["services"][row[7]]
            if (spec["image"]!=row[3] or spec["container_name"]!=row[7] or spec.get("depends_on")
                    or mount["Destination"]!="/var/lib/mysql" or not mount.get("Name")
                    or spec["volumes"]!=[dict(type="volume",source=mount["Name"],target="/var/lib/mysql",read_only=False)]
                    or any(row[7] in json.loads(network.read_config(p)[0])["services"] for p in mapped[1:])):
                return None
            return owner["digest"]
        except maintenance.READ_ERRORS:
            return None
    if "compose/"+service==PROXY:
        # This container was renamed in place. Docker still records its original three files.
        if (row[2]!="sha256:04a9d0835560b9719ab577275f84fe1f713298a1c1e2bdefa034b87f10e062e1"
                or row[19]!="872389d496f6dbe99ffb10dc344d058a7a1476d7706d7e234476a3aafb5a8252"
                or projects.get(row[6],{}).get("Services")!=[row[7]]):
            return None
        try:
            chain = proxy_files(dict(files=paths,owner=owner))
            proxy_probe(chain)
            proxy_settings(network.read_config(chain[0])[0])
            return owner.get("digest")
        except maintenance.READ_ERRORS:
            return None
    return owner.get("digest") if owner["state"]=="Same files" else None


def service_state(uid,db=None,action=None,rows=None):
    if rows is None:
        rows = docker()
    row = next((r for r in rows if "container:"+r[0]==uid),None)
    if not single_service(row,rows):
        raise ValueError("Select a supported, single-instance Compose service.")
    version = None
    service = f"{row[6]}/{row[7]}"
    if service in MAPPED_RUNTIME:
        if MAPPED_RUNTIME[service][1] is None and action!="policy":
            raise ValueError("Only the Docker restart policy is available for this service.")
        owner = runtime_owner(row,mapping.deployment_map())
        if not owner:
            raise ValueError("Container name, dependencies or deployment files changed. Review the deployment map.")
    elif service not in RESTART_SERVICES:
        if db is None or not re.fullmatch(NAME,row[6] or ""):
            raise ValueError("Choose a supported service or a verified visualizer deployment.")
        row,version = managed_service(db,row[6],row[7],uid,action)
    if not standard_policy(row):
        raise ValueError("Custom retry limits and auto-removal require the Compose owner.")
    identity = dict(uid=uid,name=row[1].lstrip("/"),image=row[2],config=row[19],started=row[14],
                    restarts=row[13],target=f"restart/{row[6]}/{row[7]}")
    if peer:=photo_peer(row,rows,action):
        if "reason" in peer:
            raise ValueError(peer["reason"])
        identity["peer"] = peer["uid"]
    if service in MAPPED_RUNTIME:
        identity.update(ownerDigest=owner,interruption=MAPPED_RUNTIME[service][1])
    if version is not None:
        identity["deployment"] = version
    return identity,row[22],row[4],row[5]


def restart_state(uid):
    identity,policy,state,health = service_state(uid,action="policy")
    return identity,policy,(state,health)==("running","healthy")


def power_plan(db,uid,action):
    identity,policy,state,health = service_state(uid,db,action)
    target = "power/"+identity["target"].split("/",1)[1]
    if action!="adopt":
        control.check_recovery(control.latest(db,identity["target"]),"set")
    last = control.latest(db,target)
    control.check_recovery(last,action)
    if state not in ("running","exited") or health not in ("healthy","unhealthy","starting"):
        raise ValueError("Wait for a running or stopped service with a Docker health check.")
    if action=="adopt":
        if not last or last[2]!="Recovery required" or state=="running" and health=="starting":
            raise ValueError("Only a settled, interrupted operation can be reconciled.")
    elif action not in (("start",) if state=="exited" else ("stop","restart")):
        raise ValueError("The container state changed. Refresh before choosing another action.")
    before = "Stopped" if state=="exited" else "Running / "+health
    after = {"start":"Running / healthy","stop":"Stopped","restart":"Restarted / healthy","adopt":before}[action]
    return dict(target=target,scope="power",name=identity["name"],identity=identity,policy=policy,
                version=last[0] if last else 0,action=action,before=before,after=after)


def power_preview(db,request):
    if set(request)!={"uid","action"} or request["action"] not in ("start","stop","restart","adopt"):
        raise ValueError("Select a container and a supported operation.")
    check_locks(preview=True)
    plan = power_plan(db,**request)
    plan.update(expires=int(time.time())+300,nonce=secrets.token_hex(12))
    return dict(plan=plan,fingerprint=sign({"power":plan}))


def run_power(db,plan):
    action,identity = plan["action"],plan["identity"]
    if action=="adopt":
        return "Adopted"
    uid = identity["uid"]
    # Never escalate a slow shutdown to SIGKILL. A timeout needs fresh evidence.
    options = [] if action=="start" else ["--timeout","-1"]
    cli("container",action,*options,uid[10:],timeout=35)
    if action!="stop":
        deadline = time.monotonic()+(80 if "deployment" in identity else 45)
        while cli("container","inspect","--format","{{.State.Health.Status}}",uid[10:])=="starting":
            if time.monotonic()>=deadline:
                return "Recovery required"
            time.sleep(1)
    observed,policy,state,health = service_state(uid,db,action)
    if policy!=plan["policy"] or dict(observed,started=identity["started"],restarts=identity["restarts"])!=identity:
        return "Recovery required"
    if action=="stop":
        if state=="exited" and observed==identity:
            return "Verified"
    elif state=="running" and health=="healthy" and observed["started"]!=identity["started"] and observed["restarts"]==0:
        return "Verified"
    return "Recovery required"


def power_apply(db,approval):
    plan,fp = approval.get("plan"),approval.get("fingerprint")
    if not isinstance(plan,dict) or sign({"power":plan})!=fp or approval.get("confirm")!=plan["name"]:
        raise ValueError("Confirm the exact container and fingerprint.")
    if not control.LOCK.acquire(blocking=False):
        raise ValueError("Change in progress.")
    try:
        with ExitStack() as locks:
            check_locks(locks)
            expected = power_plan(db,plan["identity"]["uid"],plan["action"])
            if dict(expected,expires=plan["expires"],nonce=plan["nonce"])!=plan or time.time()>=plan["expires"]:
                raise ValueError("Stale or expired operation. Preview again.")
            record = json.dumps(plan)
            with db:
                rid = db.execute("""INSERT INTO control_changes(target,approved,fingerprint,plan,actor,outcome)
                    VALUES(?,?,?,?,?,'Pending')""",(plan["target"],time.time(),fp,record,os.getlogin())).lastrowid
            outcome = "Recovery required"
            try:
                if control.latest(db,plan["target"])==(rid,record,"Pending"):
                    outcome = run_power(db,plan)
            except (OSError,ValueError,subprocess.SubprocessError):
                pass
            with db:
                db.execute("UPDATE control_changes SET finished=?,outcome=? WHERE id=?",(time.time(),outcome,rid))
            return dict(id=rid,target=plan["target"],fingerprint=fp,outcome=outcome)
    finally:
        control.LOCK.release()


MEMORY_KEYS = ("mem_limit","memswap_limit")
MEMORY_CHOICES = tuple(f"{n}m" for n in (*range(128,1025,64),*range(1152,3073,128),4096,6144,8192))


def memory_choices(target):
    return ("64m",*MEMORY_CHOICES) if target in ("compose/rustdesk/hbbs","compose/rustdesk/hbbr") else MEMORY_CHOICES


def memory_limits(spec,target=None):
    values = {key:spec.get(key) for key in MEMORY_KEYS}
    if (any(v not in memory_choices(target) for v in values.values()) or
            mapping.memory_bytes(values["mem_limit"])>mapping.memory_bytes(values["memswap_limit"])):
        raise ValueError("Choose a supported RAM limit and a combined RAM and swap limit at least as large.")
    return values


PROBE_CHOICES = dict(interval=("15s","30s","45s","60s","90s","120s","180s","300s"),
                     timeout=("3s","5s","10s","15s","20s","30s"),
                     start_period=("10s","15s","20s","30s","45s","60s","90s","120s","180s","300s"),
                     retries=tuple(map(str,range(1,11))))


MAPPED_PROBES = {"local-databases":"compose.yaml","private-dns":"private-dns.health.json",
                 "rustdesk":"rustdesk.health.json","wud-events":"compose.health.yaml"}
MAPPED_TIMINGS = dict(PROBE_CHOICES,interval=("10s",*PROBE_CHOICES["interval"]),
                      timeout=("3s","5s","7s","10s","15s","20s","30s"),
                      start_period=("10s","15s","20s","30s","40s","45s","60s","90s","120s","180s","300s"))


def probe_values(check,options=PROBE_CHOICES):
    if not check.get("test") or check.get("disable") or type(check.get("retries"))!=int:
        raise ValueError
    result = {}
    for key,choices in options.items():
        raw = str(check[key])
        value = raw.removesuffix("000000000ns")+"s" if raw.endswith("000000000ns") else raw
        if value not in choices:
            raise ValueError
        result[key] = value
    if int(result["timeout"][:-1])>int(result["interval"][:-1]):
        raise ValueError
    return result


def set_probe(check,values,options=PROBE_CHOICES):
    if (values.keys()!=options.keys() or any(v not in options[k] for k,v in values.items())
            or int(values["timeout"][:-1])>int(values["interval"][:-1])):
        raise ValueError("Choose supported health timings with timeout no longer than the interval.")
    for key,value in values.items():
        if key=="retries":
            check[key] = int(value)
        else:
            check[key] = value[:-1]+"000000000ns" if check[key].endswith("ns") else value


FLARE_NETWORKS = {"Omitted":["homelab-network"],"Included":{"homelab-network":{"aliases":["local-flaresolverr"]}}}


KAVITA_NETWORKS = {"Omitted":{"homelab-network":{}},"Included":{"homelab-network":{"aliases":["local-kavita"]}}}
FILE_ALIASES = {"flaresolverr":("flareAlias",FLARE_NETWORKS),"kavita":("kavitaAlias",KAVITA_NETWORKS)}


def running_alias(row,rows):
    alias = "local-"+row[7]
    key = "cpuAlias" if row[7]=="ollama-cpu" else FILE_ALIASES[row[7]][0]
    for peer in rows:
        net = peer[9].get("homelab-network",{})
        if peer[0]!=row[0] and any(a.lower()==alias for a in
                                   (net.get("Aliases") or [])+(net.get("DNSNames") or [])):
            raise ValueError(f"Another container uses {alias}.")
    if alias not in (row[9].get("homelab-network",{}).get("Aliases") or []):
        raise ValueError(f"Docker no longer has the {alias} alias.")
    return {key:"Included"}


MEDIA_ENV = {"TZ","S6_VERBOSITY"}


def probe_part(values):
    return {k:v for k,v in values.items() if k in PROBE_CHOICES}


def media_fields(keys):
    return (keys=={"restart"} or keys==set(MEMORY_KEYS) or
            bool(keys) and (keys<=MEDIA_ENV or PROBE_CHOICES.keys()<=keys<=PROBE_CHOICES.keys()|MEDIA_ENV))


def current_probe(row,item,keys):
    return {**probe_schedule(row,allow_no_grace="start_period" not in keys),
            **{k:item["observed"][k] for k in keys & MEDIA_ENV}}


def patch_preferences(original,service,values):
    data = json.loads(original)
    def encode():
        return json.dumps(data,indent=2,ensure_ascii=False).replace("\n","\r\n").encode()
    if encode()!=original:
        raise ValueError("The file format changed. Refusing to rewrite unrelated text.")
    spec = data["services"][service]
    if values.keys() in ({"flareAlias"},{"kavitaAlias"}):
        key,networks = FILE_ALIASES.get(service,(None,{}))
        after = values.get(key)
        before = "Omitted" if after=="Included" else "Included"
        if after not in networks or spec.get("networks")!=networks[before]:
            raise ValueError("Check the service network configuration.")
        spec["networks"] = networks[after]
        return {key:before},encode()
    if values.keys() & PROBE_CHOICES.keys():
        check = spec["healthcheck"]
        before = probe_values(check)
        timings = probe_part(values)
        if before==timings:
            raise ValueError("Health timings already match the file.")
        set_probe(check,timings)
        if timings==values:
            return before,encode()
        if service not in MEDIA_MODELS or not media_fields(values.keys()):
            raise ValueError("Unsupported combined health check and environment edit.")
        env = {k:v for k,v in values.items() if k in MEDIA_ENV}
        prior,candidate = patch_preferences(encode(),service,env)
        return {**prior,**before},candidate
    if values.keys()==set(MEMORY_KEYS):
        before = memory_limits(spec)
        if before==memory_limits(values):
            raise ValueError("Memory limits already match the file.")
        spec.update(values)
        return before,encode()
    if values.keys()=={"restart"}:
        old = spec.get("restart")
        if old not in POLICIES or values["restart"] not in POLICIES or old==values["restart"]:
            raise ValueError("Choose a different supported restart policy for the Compose file.")
        spec["restart"] = values["restart"]
        return {"restart":old},encode()
    env = spec["environment"]
    prior = {}
    for key,value in values.items():
        if value not in PREFERENCES.get(key,()):
            raise ValueError("Choose a supported environment preference.")
        if isinstance(env,list):
            indexes = [i for i,entry in enumerate(env) if entry.partition("=")[0]==key]
            if len(indexes)!=1:
                raise ValueError("Expected one existing environment value.")
            old = env[indexes[0]].partition("=")[2]
            env[indexes[0]] = key+"="+value
        else:
            old = env.get(key)
            env[key] = value
        if old not in PREFERENCES[key]:
            raise ValueError("Only supported literal values can be changed.")
        prior[key] = old
    if prior==values:
        raise ValueError("The file already has these settings.")
    return prior,encode()


def canonical_service(target,policy,chain):
    return (target[8:] in RESTART_SERVICES and target.split("/")[1] in ("homelab-media","standalone-migration")
            and policy=="ManualRegistry"
            and (chain in ("Same files","Map has additional layers") or
                 chain=="Reviewed migration" and target=="compose/standalone-migration/flaresolverr"))


def verify_flare_migration(db,row,paths,original,model):
    # Reconstruct the creation hash in memory. Never pass the migration archive to Compose.
    data = json.loads(original)
    spec = data["services"]["flaresolverr"]
    def verified_edit(key,values):
        receipt = db.execute("""SELECT plan FROM control_changes WHERE target='config/standalone-migration'
            AND outcome='Verified' AND json_extract(plan,'$.name')='flaresolverr'
            AND json_extract(plan,?) IS NOT NULL ORDER BY id DESC LIMIT 1""",("$.after."+key,)).fetchone()
        saved = json.loads(receipt[0]) if receipt else {}
        if saved.get("uid")!="container:"+row[0] or saved["after"]!=values:
            raise ValueError
        return saved["running"]

    if [mapping.memory_bytes(spec[k]) for k in MEMORY_KEYS]!=row[20:22]:
        receipt = db.execute("""SELECT plan FROM control_changes WHERE target='memory/standalone-migration/flaresolverr'
            AND outcome='Verified' ORDER BY id DESC LIMIT 1""").fetchone()
        live = json.loads(receipt[0]) if receipt else {}
        if not (live and live["identity"]["uid"]=="container:"+row[0] and live["identity"]["saved"]==memory_limits(spec)
                and [mapping.memory_bytes(live["after"][k]) for k in MEMORY_KEYS]==row[20:22]):
            running = verified_edit("mem_limit",memory_limits(spec))
            if [mapping.memory_bytes(running[k]) for k in MEMORY_KEYS]!=row[20:22]:
                raise ValueError
    if (spec["container_name"]!=row[1].lstrip("/") or spec["image"]!=row[3] or
            spec["restart"] not in POLICIES or not isinstance(spec["environment"],list)):
        raise ValueError
    for key in MEMORY_KEYS:
        del spec[key]
    schedule = probe_schedule(row)
    if schedule and probe_values(spec["healthcheck"])!=schedule:
        if verified_edit("interval",probe_values(spec["healthcheck"]))!=schedule:
            raise ValueError
        set_probe(spec["healthcheck"],schedule)
    included = spec["networks"]==FLARE_NETWORKS["Included"]
    if included:
        spec["networks"] = FLARE_NETWORKS["Omitted"]
    spec.update(container_name="local-flaresolverr",restart="unless-stopped")
    env = spec["environment"]
    for key,initial in (("TZ","Asia/Amman"),("LANG","C.UTF-8"),("LOG_LEVEL","info")):
        matches = [i for i,line in enumerate(env) if line.partition("=")[0]==key]
        if len(matches)!=1 or env[matches[0]].partition("=")[2] not in PREFERENCES[key]:
            raise ValueError
        env[matches[0]] = key+"="+initial
    hashes = mapping.project_config(row[6],paths,hashes=True,replacement=json.dumps(data))
    expected = [] if included else [dict(network="homelab-network",alias="local-flaresolverr",side="Docker only")]
    if hashes.get(row[7])!=row[19] or mapping.alias_changes(row,model)!=expected:
        raise ValueError


DASHBOARR = "compose/dashboarr/dashboarr-backend"


def dashboarr_policy(raw):
    # Check the entire reviewed YAML with only the policy normalized. Never resolve credentials.
    pattern = rb'(?m)^    restart: (unless-stopped|always|on-failure|"no")(?=\r?$)'
    matches = re.findall(pattern,raw)
    normalized = re.sub(pattern,b"    restart: unless-stopped",raw)
    if len(matches)!=1 or hashlib.sha256(normalized).hexdigest()!="df575b707934fa161ce114c23793a9d448c0746bd61f24c5d7f56810b8cbab73":
        raise ValueError("Dashboarr YAML changed. Review the file before editing its restart policy.")
    return matches[0].decode().strip('"')


def mapped_fields(text,service,*nested):
    import yaml
    try:
        node = yaml.compose(text,Loader=yaml.SafeLoader)
        for key in ("services",service,*nested):
            node = {k.value:v for k,v in node.value}[key]
        return {k.value:v for k,v in node.value}
    except yaml.YAMLError:
        raise ValueError("Cannot locate literal service settings.") from None


def mapped_values(text,service,values,options=None):
    doc = compose_document(text)
    spec = doc["services"][service]
    if options:
        fields = mapped_fields(text,service,"healthcheck")
        spec = spec["healthcheck"]
        before = probe_values(spec,options)
        updated = spec.copy()
        set_probe(updated,values,options)
    else:
        fields = mapped_fields(text,service)
        before = {k:spec[k] for k in MEMORY_KEYS}
        updated = values
    if before==values:
        raise ValueError("Settings already match.")
    for key in sorted(before,key=lambda k:fields[k].start_mark.index,reverse=True):
        start,end = fields[key].start_mark.index,fields[key].end_mark.index
        raw = text[start:end]
        if raw not in (str(spec[key]),json.dumps(spec[key])):
            raise ValueError
        replacement = json.dumps(updated[key]) if raw.startswith('"') else str(updated[key])
        text = text[:start]+replacement+text[end:]
    spec.update(updated)
    if compose_document(text)!=doc:
        raise ValueError
    return before,text.encode()


def mapped_restart(text,service,policy=None):
    doc = compose_document(text)
    old = doc["services"][service]["restart"]
    if old not in POLICIES:
        raise ValueError
    node = mapped_fields(text,service)["restart"]
    start,end = node.start_mark.index,node.end_mark.index
    is_json = text.lstrip().startswith("{")
    if text[start:end]!=(json.dumps(old) if is_json or old=="no" else old):
        raise ValueError
    if policy is None:
        return old
    if policy not in POLICIES or policy==old:
        raise ValueError
    changed = text[:start]+(json.dumps(policy) if is_json or policy=="no" else policy)+text[end:]
    doc["services"][service]["restart"] = policy
    if compose_document(changed)!=doc:
        raise ValueError
    return {"restart":old},changed.encode()


def wud_limits(text,values):
    doc = compose_document(text)
    env = doc["services"]["wud"]["environment"]
    before = {}
    for key,value in values.items():
        if value not in WUD_LIMITS.get(key,()) or env.get(key) not in WUD_LIMITS[key]:
            raise ValueError
        before[key] = env[key]
        pattern = rf'(?m)^      {key}: "{env[key]}"(?=\r?$)'
        text,count = re.subn(pattern,f'      {key}: "{value}"',text)
        if count!=1:
            raise ValueError
        env[key] = value
    if not values or before==values or compose_document(text)!=doc:
        raise ValueError
    return before,text.encode()


PROXY = "compose/local-proxy/nginx-proxy-manager"
PROXY_LAYERS = (
    "ee07007dcfee15ee542220368fedce255052ae3701eade3864b3304bd09b37da",
    "826f45227ba7f361f0afe247bcf07a667e467f13c6d1842e35c95dad01bbb34f",
    "6fb5ea747913d54fc25bb068cb72c6424ece844344f40490bff81b3ad2d2a85e",
)


def proxy_probe(paths,stamps=None):
    # Pin the command, ports and rename even after a timing change.
    text,digest = network.read_config(paths[2])
    layers = stamps[1:] if stamps else [network.read_config(paths[1])[1],digest,network.read_config(paths[3])[1]]
    if tuple(layers)!=(PROXY_LAYERS[0],digest,PROXY_LAYERS[2]) or hashlib.sha256(text.encode()).hexdigest()!=digest:
        raise ValueError("Proxy overrides changed.")
    service = "nginx-proxy-manager"
    saved = probe_values(compose_document(text)["services"][service]["healthcheck"])
    original = dict(interval="30s",timeout="10s",start_period="60s",retries="3")
    if saved!=original:
        _,normalized = mapped_values(text,service,original,PROBE_CHOICES)
        digest = hashlib.sha256(normalized).hexdigest()
    if digest!=PROXY_LAYERS[1]:
        raise ValueError("Unexpected proxy health check.")
    return saved


def proxy_settings(text,values=None):
    service = "nginx-proxy-manager"
    policy = mapped_restart(text,service)
    spec = compose_document(text)["services"][service]
    limits = memory_limits(spec)
    tz = spec["environment"]["TZ"]
    if tz not in PREFERENCES["TZ"]:
        raise ValueError
    normalized = text.replace("      TZ: "+tz,"      TZ: Asia/Amman").replace(
        "    restart: "+('"no"' if policy=="no" else policy),"    restart: unless-stopped")
    original = dict(mem_limit="512m",memswap_limit="1024m")
    if limits!=original:
        normalized = mapped_values(normalized,service,original)[1].decode()
    if hashlib.sha256(normalized.encode()).hexdigest()!="c617f0b9e1a1ff61032b18079f9ce9ed4589f0b20673885a314c7db6e54f407a":
        raise ValueError
    if values is None:
        return tz,policy,limits
    if values.keys()==set(MEMORY_KEYS):
        return mapped_values(text,service,memory_limits(values))
    if values.keys()=={"restart"}:
        return mapped_restart(text,service,values["restart"])
    if values.keys()!={"TZ"} or values["TZ"] not in PREFERENCES["TZ"] or values["TZ"]==tz:
        raise ValueError
    return {"TZ":tz},text.replace("      TZ: "+tz,"      TZ: "+values["TZ"]).encode()


def proxy_files(item):
    # The runtime adds a restricted port override. The deployment map adds a rename instead.
    folder = mapping.ROOTS[0]/"nginx-proxy-manager"
    base,security,health = (folder/name for name in ("compose.yaml","compose.security.yaml","compose.health.yaml"))
    rename = mapping.OVERRIDES[1]/"local-proxy.rename.json"
    if ([Path(p) for p in item["files"]]!=[base,security,health] or
            [Path(p) for p in item["owner"]["files"]] not in ([base,health,rename],[base,security,health,rename])):
        raise ValueError
    return [base,security,health,rename]


def file_services(db,rows):
    services = mapping.registry(db,rows)
    projects = mapping.deployment_map()
    for row in rows:
        project,service = row[6:8]
        name = f"{project}/{service}"
        if name==PHOTO_DB:
            item = services.get("compose/"+name,{})
            digest = item.get("owner",{}).get("digest")
            if (digest and item.get("uid")=="container:"+row[0] and item.get("policy")=="ManualRegistry"
                    and single_service(row,rows) and standard_policy(row) and row[4:6]==["running","healthy"]
                    and not row[17] and runtime_owner(row,projects)==digest):
                item["verifiedDatabase"] = True
            continue
        if "compose/"+name==PROXY and PROXY in services:
            item = services[PROXY]
            if (item.get("uid")!="container:"+row[0] or row[1]!="/nginx-proxy-manager" or
                    row[3:6]!=["jc21/nginx-proxy-manager:2.17.1","running","healthy"] or row[17] or
                    not single_service(row,rows) or not standard_policy(row) or "TZ" not in item["observed"]):
                continue
            try:
                paths = proxy_files(item)
                if paths[0].stat().st_nlink!=1:
                    continue
                saved_probe = proxy_probe(paths)
                tz,policy,limits = proxy_settings(network.read_config(paths[0])[0])
                item.update(fileValues={"TZ":tz},fileRestartPolicy=policy,
                            portOverride="Included" if len(item["owner"]["files"])==4 else "Omitted",
                            fileDifferences=["TZ"] if tz!=item["observed"]["TZ"] else [])
                if not row[23] and not row[28] and all(type(v)==int and v>0 and v%1048576==0 for v in row[20:22]):
                    running = {k:f"{v//1048576}m" for k,v in zip(MEMORY_KEYS,row[20:22])}
                    item.update(memoryLayer=0,fileMemory=limits,runningMemory=memory_limits(running),memoryChoices=MEMORY_CHOICES)
                running = probe_schedule(row)
                if running and paths[2].stat().st_nlink==1:
                    item.update(probeLayer=list(map(Path,item["owner"]["files"])).index(paths[2]),fileProbe=saved_probe,
                                runningProbe=running,probeChoices=PROBE_CHOICES,deployProbe=False)
            except maintenance.READ_ERRORS:
                pass
            continue
        if (name not in MAPPED_RUNTIME or MAPPED_RUNTIME[name][1] is None or project not in mapping.REVIEW_PROJECTS or
                not single_service(row,rows) or not standard_policy(row) or row[4:6]!=["running","healthy"]):
            continue
        digest = runtime_owner(row,projects)
        if not digest:
            continue
        try:
            paths = mapping.mapped_paths(projects[project],service)
            if paths[0]!=mapping.REVIEW_PROJECTS[project] or paths[0].stat().st_nlink!=1:
                continue
            limits = {}
            memory_layers = []
            probe_layers = []
            for i,path in enumerate(paths):
                text,stamp = network.read_config(path)
                doc = compose_document(text)
                mapping.yaml_inputs(doc,project)
                spec = doc["services"].get(service,{})
                if "healthcheck" in spec:
                    probe_layers.append((i,spec["healthcheck"]))
                if spec.keys() & set(MEMORY_KEYS):
                    memory_layers.append((i,spec))
                if name=="wud/wud":
                    env = doc["services"].get(service,{}).get("environment",{})
                    if (i==2 and path==paths[0].with_name("compose.bi-daily-only.yaml") and
                            path.stat().st_nlink==1 and hashlib.sha256(text.encode()).hexdigest()==stamp):
                        limits = {k:env[k] for k,choices in WUD_LIMITS.items() if env.get(k) in choices
                                  and re.search(rf'(?m)^      {k}: "{env[k]}"(?=\r?$)',text)}
                    elif i>2:
                        for key in env:
                            limits.pop(key,None)
                if i==0:
                    if len(text.encode())>32000 or hashlib.sha256(text.encode()).hexdigest()!=stamp:
                        raise ValueError
                    policy = mapped_restart(text,service)
                elif "restart" in doc["services"].get(service,{}):
                    raise ValueError
        except maintenance.READ_ERRORS:
            continue
        target = "compose/"+name
        uid = "container:"+row[0]
        if target not in services:
            source = hashlib.sha256(json.dumps([uid,row[2],row[19],digest]).encode()).hexdigest()
            services[target] = dict(uid=uid,source=source,observed={},policyOnly=True,
                                    owner=dict(state="Same files",files=[str(p) for p in paths]))
        item = services[target]
        if item.get("uid")==uid and item["owner"].get("files")==[str(p) for p in paths]:
            item.update(mappedPolicy=True,fileRestartPolicy=policy)
            if len(probe_layers)==1 and project in MAPPED_PROBES:
                index,check = probe_layers[0]
                running = probe_schedule(row,allow_no_grace=True)
                if (paths[index]==paths[0].with_name(MAPPED_PROBES[project]) and isinstance(check,dict)
                        and running and running.keys()==check.keys() & MAPPED_TIMINGS.keys()):
                    choices = {k:MAPPED_TIMINGS[k] for k in running}
                    try:
                        item.update(probeLayer=index,fileProbe=probe_values(check,choices),runningProbe=running,
                                    probeChoices=choices,deployProbe=False)
                    except (ValueError,KeyError):
                        pass
            if (len(memory_layers)==1 and memory_layers[0][0]==(1 if project=="local-monitoring" else 0)
                    and not row[23] and not row[28] and
                    all(type(v)==int and v>0 and v%1048576==0 for v in row[20:22])):
                index,spec = memory_layers[0]
                running = {k:f"{v//1048576}m" for k,v in zip(MEMORY_KEYS,row[20:22])}
                try:
                    item.update(memoryLayer=index,fileMemory=memory_limits(spec,target),
                                runningMemory=memory_limits(running,target),memoryChoices=memory_choices(target))
                except ValueError:
                    pass
            saved = {k:v for k,v in limits.items() if k in item["observed"]}
            if saved:
                item.update(fileValues=saved,fileLayer=2,fileDifferences=[k for k,v in saved.items() if item["observed"][k]!=v])
    path = mapping.REVIEW_PROJECTS["dashboarr"]
    row = next((r for r in rows if r[6:8]==["dashboarr","dashboarr-backend"]),None)
    if not single_service(row,rows) or row[1]!="/dashboarr-backend" or row[4]!="running" or row[15]!=str(path):
        return services
    if not projects or "dashboarr" in projects:
        return services
    try:
        text,stamp = network.read_config(path)
        policy = dashboarr_policy(text.encode())
        if (hashlib.sha256(text.encode()).hexdigest()!=stamp or path.stat().st_nlink!=1
                or compose_document(text)["services"][row[7]]["image"]!=row[3]):
            return services
    except maintenance.READ_ERRORS:
        return services
    source = hashlib.sha256(json.dumps([row[0],row[2],row[19],stamp]).encode()).hexdigest()
    services[DASHBOARR] = dict(uid="container:"+row[0],source=source,observed={},policyOnly=True,
                               fileRestartPolicy=policy,owner=dict(state="Runtime file only",files=[str(path)]))
    return services


def compose_settings(db,rows):
    services = file_services(db,rows)
    pending = saved_media(db) if db is not None else {}
    files = {}
    runtime = {"container:"+r[0]:r for r in rows}
    for target,item in services.items():
        if not item.get("verifiedDatabase") and not canonical_service(target,item.get("policy"),item.get("owner",{}).get("state")):
            continue
        _,project,service = target.split("/")
        path = mapping.ROOTS[0]/project/"compose.canonical.json"
        if Path(item["owner"]["files"][0])!=path:
            continue
        try:
            if path not in files:
                files[path] = json.loads(network.read_config(path)[0])["services"]
            spec = files[path][service]
            policy = spec.get("restart")
            if policy in POLICIES:
                item["fileRestartPolicy"] = policy
            env = spec.get("environment",{})
            if isinstance(env,list):
                env = preferences([entry.partition("=")[0] for entry in env],env)
            saved = {k:env[k] for k in item["observed"] if env.get(k) in PREFERENCES[k]}
            if saved:
                item["fileValues"] = saved
                item["fileDifferences"] = [k for k,v in saved.items() if item["observed"][k]!=v]
            row = runtime.get(item.get("uid"))
            if not row or row[5]!="healthy" or row[17]:
                continue
            if item["owner"]["state"]=="Reviewed migration" or target=="compose/homelab-media/kavita":
                alias_key,options = FILE_ALIASES[service]
                for state,networks in options.items():
                    if spec.get("networks")==networks:
                        item[alias_key] = state
            if target in pending:
                receipt,plan,current = pending[target]
                running = (current_probe(row,item,plan["after"].keys()) if "interval" in plan["after"] else
                           {"restart":row[22]} if "restart" in plan["after"] else
                           {k:f"{v//1048576}m" for k,v in zip(MEMORY_KEYS,row[20:22])} if "mem_limit" in plan["after"] else
                           item["observed"])
                if (plan["uid"]==item["uid"] and current==network.read_config(path)[1]
                        and all(running.get(k)==v for k,v in plan["before"].items())):
                    item.update(savedReceipt=receipt,savedValues=plan["after"])
            if schedule:=probe_schedule(row):
                try:
                    item.update(fileProbe=probe_values(spec["healthcheck"]),probeChoices=PROBE_CHOICES,runningProbe=schedule)
                    item["deployProbe"] = project=="homelab-media" and service in MEDIA_MODELS and item["fileProbe"]==schedule
                except (ValueError,KeyError,AttributeError):
                    pass
            if all(v>0 and v%1048576==0 for v in row[20:22]):
                item.update(fileMemory=memory_limits(spec),memoryChoices=MEMORY_CHOICES,
                            runningMemory={k:f"{v//1048576}m" for k,v in zip(MEMORY_KEYS,row[20:22])})
        except (OSError,KeyError,ValueError,TypeError,AttributeError):
            continue
    return services


def compose_probe(entries):
    result = {}
    for key,value in entries.items():
        if key=="retries":
            result[key] = int(value)
        else:
            minutes,seconds = divmod(int(value[:-1]),60)
            result[key] = (f"{minutes}m" if minutes else "")+f"{seconds}s"
    return result


def matching_probe(row,service):
    schedule = probe_schedule(row)
    return (schedule.keys()==PROBE_CHOICES.keys() and all(v in PROBE_CHOICES[k] for k,v in schedule.items())
            and all(service.get("healthcheck",{}).get(k)==v for k,v in compose_probe(schedule).items()))


# Reset editable fields to their reviewed values before checking the rest of the model.
MEDIA_RAM_MIB = {"prowlarr":(512,1024),"sonarr":(640,896),"radarr":(384,896),"lidarr":(384,896)}
MEDIA_MODELS = {
    "prowlarr":"6bca5db5389c9765b656504b96087d2c4d191589408aae549e792a90472bab88",
    "sonarr":"2ed00091a8b0eb83355307b4e187447166fb5e6bf1f2113d57a4fe1ee1936645",
    "radarr":"270dec2e879d6ea0110921b431eeb51fe06baffdffea3ac4d1824d445df52376",
    "lidarr":"eccce50221ec9bee5a23638396f112d75c65d2650e9600b75e060331f49afbd1",
}


def media_check(app,rows,model,expected):
    import media
    binding = media.endpoint(app,rows)
    row = next(r for r in rows if "container:"+r[0]==binding["uid"])
    if (not single_service(row,rows) or not standard_policy(row) or row[6:8]!=["homelab-media",app]
            or row[5]!="healthy" or row[8] or row[23] or row[28] or mapping.alias_changes(row,model)!=[]
            or mapping.service_links(rows,row,{})!=[]):
        raise ValueError("Service health, ownership or dependencies changed.")
    env = model["services"][app]["environment"]
    observed = preferences(row[12],row[18])
    checks = mapping.compare_model(row,model,observed,{app:expected})[0]
    if (not matching_probe(row,model["services"][app]) or not all(v is True for v in checks.values())
            or any(observed.get(k)!=env[k] for k in ("TZ","S6_VERBOSITY"))
            or media.identity(app,binding)!=media.APPS[app][2] or media.health(app,binding)!=[]):
        raise ValueError("Docker, the mapped model or application health does not match.")
    return binding


def media_idle(app,binding):
    import media
    jobs = media.request(app,binding,"command")
    if not isinstance(jobs,list) or any(j.get("status") not in ("completed","failed","aborted","cancelled") for j in jobs):
        raise ValueError("Wait for application jobs to finish.")
    if app in media.RSS_APPS:
        queue = media.request(app,binding,"queue?page=1&pageSize=1")
        if type(queue.get("totalRecords")) is not int or queue["totalRecords"]!=0 or queue.get("records")!=[]:
            raise ValueError("Wait for an empty download and import queue.")


def media_sources(service,image):
    for mount in service["volumes"]:
        path = Path(mount["source"])
        if mount["type"]!="bind" or not path.is_dir() or path.resolve(strict=True)!=path:
            raise ValueError("A media or configuration folder is missing or redirected.")
    if cli("image","inspect","--format","{{.Id}}",service["image"])!=image:
        raise ValueError("The local image reference changed.")


def media_plan(db,plan,rows,paths,model,candidate,previous,prior_file=None):
    import media
    from verification import check_zip
    app = plan["name"]
    if (app not in MEDIA_MODELS or plan["serviceTarget"]!="compose/homelab-media/"+app
            or plan["fileChain"] not in ("Same files","Map has additional layers")
            or not media_fields(plan["after"].keys()) or plan["before"].keys()!=plan["after"].keys()
            or plan["before"]!=plan["running"]):
        raise ValueError("Recreation requires matching media service files and current Docker settings.")
    for prefix in ("power","memory","restart"):
        control.check_recovery(control.latest(db,prefix+"/homelab-media/"+app),"set")
    if any(m["state"]!="Absent" for m in maintenance.markers().values()):
        raise ValueError("Wait for maintenance requests to clear.")
    service = model["services"][app]
    normalized = dict(service,environment=dict(service["environment"],TZ="Asia/Amman",S6_VERBOSITY="1"),
                      restart="unless-stopped")
    normalized.update({k:str(n*1048576) for k,n in zip(MEMORY_KEYS,MEDIA_RAM_MIB[app])})
    normalized["healthcheck"] = dict(service.get("healthcheck",{}),interval="1m0s",timeout="10s",start_period="1m30s",retries=3)
    if media.digest(dict(service=normalized,networks=model["networks"]))!=MEDIA_MODELS[app]:
        raise ValueError("The reviewed application model changed. Use file preview only.")
    original = dict(service)
    if service.get("restart") not in POLICIES:
        raise ValueError("Check the Compose restart policy.")
    limits = {k:f"{mapping.memory_bytes(service[k])//1048576}m" for k in MEMORY_KEYS}
    if any(str(mapping.memory_bytes(v))!=service[k] for k,v in memory_limits(limits).items()):
        raise ValueError("Check the Compose memory limits.")
    if "restart" in plan["before"]:
        original["restart"] = plan["before"]["restart"]
    if "mem_limit" in plan["before"]:
        original.update({k:str(mapping.memory_bytes(v)) for k,v in memory_limits(plan["before"]).items()})
        memory_usage(plan["uid"],plan["before"],plan["after"])
    if "interval" in plan["before"]:
        original["healthcheck"] = {**service["healthcheck"],**compose_probe(probe_part(plan["before"]))}
    original["environment"] = {**service["environment"],**{k:v for k,v in plan["before"].items() if k in MEDIA_ENV}}
    base = dict(model,services={**model["services"],app:original})
    row = next(r for r in rows if "container:"+r[0]==plan["uid"])
    if plan["fileChain"]!="Same files":
        active_paths = list(map(Path,row[15].split(",")))
        if prior_file is not None and active_paths[0]!=paths[0]:
            raise ValueError("The runtime file no longer matches the saved source.")
        runtime = mapping.project_config(row[6],active_paths,replacement=prior_file)
        if runtime["services"][app]!=original or runtime["networks"]!=base["networks"]:
            raise ValueError("The additional deployment layers change this service.")
    historical = None
    if previous!=row[19]:
        historical = mapping.historical_match(row[6],paths,app,original,row[19],original=prior_file)
        if not historical or set(historical["fields"])!={"mem_limit","memswap_limit"}:
            raise ValueError("The creation hash cannot be explained by earlier memory limits.")
    media_sources(service,row[2])
    binding = media_check(app,rows,base,row[19])
    if binding["uid"]!=plan["uid"]:
        raise ValueError("Container changed.")
    media_idle(app,binding)
    backups = media.scheduled_backups(app,binding)
    if (not backups or not 0<=time.time()-backups[0]["time"]<=7*86400 or check_zip(app,backups[0])[0]!="Passed"):
        raise ValueError("A verified scheduled backup from the last seven days is required.")
    new_hash = mapping.project_config("homelab-media",paths,hashes=True,replacement=candidate.decode())[app]
    if new_hash in (previous,row[19]) or not re.fullmatch("[0-9a-f]{64}",new_hash):
        raise ValueError("Cannot prove the proposed Compose change.")
    return dict(previous=previous,creation=row[19],historical=historical,proposed=new_hash,image=row[2],
                started=row[14],backup=backups[0]["time"],backupId=media.digest(backups[0]),peers=project_peers(rows,app))


def project_peers(rows,app):
    return sorted(r[0] for r in rows if r[6]=="homelab-media" and r[7]!=app)


def compose_up_one(project,paths,service):
    files = [part for path in paths for part in ("-f",str(path))]
    cli("compose","-p",project,"--project-directory",str(paths[0].parent),*files,
        "up","-d","--no-deps","--no-build","--pull","never","--wait","--wait-timeout","65",service,timeout=85)


def recreate_media(plan,paths,stamps,operation,reverse=False):
    app = plan["name"]
    proof = plan["recreate"]
    expected = proof["previous" if reverse else "proposed"]
    with ExitStack() as locks:
        for path in paths:
            handle = _winapi.CreateFile(str(path),_winapi.GENERIC_READ,1,0,_winapi.OPEN_EXISTING,0,0)
            locks.callback(_winapi.CloseHandle,handle)
        if [network.read_config(p)[1] for p in paths]!=stamps:
            raise ValueError("Compose layers changed.")
        model,hashes,_ = mapping.read_project("homelab-media",paths)
        rows = docker()
        targets = [r for r in rows if r[6:8]==["homelab-media",app] or r[1]=="/local-"+app]
        if (hashes[app]!=expected or project_peers(rows,app)!=proof["peers"] or len(targets)>1 or
                any(r[6:8]!=["homelab-media",app] or r[2]!=proof["image"] or
                    r[19] not in (proof["creation"],proof["previous"],proof["proposed"]) for r in targets)):
            raise ValueError("Deployment identity changed.")
        if not reverse and (not targets or "container:"+targets[0][0]!=plan["uid"] or targets[0][14]!=proof["started"]
                            or targets[0][4:6]!=["running","healthy"]):
            raise ValueError("Service changed before recreation.")
        if not reverse and (time.time()>=plan["expires"] or
                            any(m["state"]!="Absent" for m in maintenance.markers().values())):
            raise ValueError("Approval expired or maintenance started.")
        media_sources(model["services"][app],proof["image"])
        if not reverse:
            import media
            binding = media.endpoint(app,rows)
            service = model["services"][app]
            if (binding["uid"]!=plan["uid"] or targets[0][19]!=proof["creation"]
                    or targets[0][20:22]!=[mapping.memory_bytes(plan["before"].get(k,service[k])) for k in MEMORY_KEYS]
                    or targets[0][22]!=plan["before"].get("restart",service.get("restart","no"))
                    or ("interval" in plan["before"] and probe_schedule(targets[0])!=probe_part(plan["before"]))):
                raise ValueError("Service changed before recreation.")
            if "mem_limit" in plan["before"]:
                memory_usage(plan["uid"],plan["before"],plan["after"])
            media_idle(app,binding)
            if time.time()>=plan["expires"]:
                raise ValueError("Approval expired before recreation.")
        operation["attempted"] = True
        compose_up_one("homelab-media",paths,app)
        rows = docker()
        binding = media_check(app,rows,model,expected)
        if "mem_limit" in plan["before"]:
            memory_usage(binding["uid"],plan["before" if reverse else "after"])
        if (project_peers(rows,app)!=proof["peers"] or binding["image"]!=proof["image"]
                or not reverse and binding["uid"]==plan["uid"]):
            raise ValueError("Could not verify the replacement and siblings.")
        return binding["uid"]


def proxy_map_plan(db,draft,item,row,restore):
    key = "config/local-proxy/map"
    last = control.latest(db,key)
    control.check_recovery(last,"set")
    paths = proxy_files(item)
    included = item["portOverride"]=="Included"
    before = dict(portOverride=item["portOverride"])
    after = dict(portOverride="Omitted" if included else "Included")
    if included and not restore:
        raise ValueError("Use History to preview a reversal of the proxy deployment map.")
    if draft.get("recreate") or draft["values"]!=after:
        raise ValueError("Choose the available proxy map correction without recreation.")
    stamps = [network.read_config(p)[1] for p in paths]
    proxy_probe(paths,stamps)
    proxy_settings(network.read_config(paths[0])[0])
    text,stamp = network.read_config(mapping.MAP)
    original = text.encode()
    if len(original)>32000 or hashlib.sha256(original).hexdigest()!=stamp or mapping.MAP.stat().st_nlink!=1:
        raise ValueError("Cannot safely back up the deployment map.")
    def unique(pairs):
        if len(dict(pairs))!=len(pairs):
            raise ValueError("Ambiguous deployment map.")
        return dict(pairs)
    entries = json.loads(text,object_pairs_hook=unique)
    entry, = [e for e in entries if e["Project"]=="local-proxy"]
    short = [paths[0],*paths[2:]]
    current,proposed = (paths,short) if included else (short,paths)
    if (entry.get("Services")!=[row[7]] or mapping.mapped_paths(entry,row[7])!=current
            or mapping.deployment_map().get("local-proxy")!=entry):
        raise ValueError("Proxy map ownership changed.")
    # Change just one literal list entry. Keep every other project's bytes intact.
    newline = "\r\n" if "\r\n" in text else "\n"
    line = "      "+json.dumps(str(paths[1]))+","+newline
    anchor = "      "+json.dumps(str(paths[2]))+","
    old,new = (line+anchor,anchor) if included else (anchor,line+anchor)
    candidate = text.replace(old,new).encode()
    entry["Files"] = list(map(str,proposed))
    if text.count(old)!=1 or json.loads(candidate)!=entries or len(candidate)>32000:
        raise ValueError("Unexpected deployment map format.")
    digest = hashlib.sha256(candidate).hexdigest()
    layers = hashlib.sha256(json.dumps(stamps).encode()).hexdigest()
    if included or restore:
        prior = json.loads(last[1]) if last and last[2]=="Verified" else {}
        if (prior.get("proposed")!=stamp or prior.get("sha256")!=digest or prior.get("layers")!=layers
                or prior.get("uid")!=item["uid"] or prior.get("after")!=before or (restore and prior!=restore)):
            raise ValueError("Only the exact, unchanged map receipt can be reversed.")
    project = row[6]
    fixed = mapping.project_config(project,paths)
    hashes = mapping.project_config(project,paths,hashes=True)
    checks,_,ports,networks = mapping.compare_model(row,fixed,item["observed"],hashes)
    if (any(v is not True for k,v in checks.items() if k!="Compose hash") or ports or networks or
            mapping.alias_changes(row,fixed)!=[]):
        raise ValueError("The corrected proxy model does not match the running service.")
    missing = mapping.project_config(project,short)
    spec = missing["services"][row[7]]
    bindings = fixed["services"][row[7]]["ports"]
    if spec["ports"]==bindings:
        raise ValueError("Proxy ports already match.")
    model = missing if included else fixed
    if dict(spec,ports=bindings)!=fixed["services"][row[7]] or dict(missing,services=fixed["services"])!=fixed:
        raise ValueError("The override would change more than the published ports.")
    if [network.read_config(p)[1] for p in paths]!=stamps or network.read_config(mapping.MAP)[1]!=stamp:
        raise ValueError("Deployment files changed during comparison.")
    plan = dict(target=key,serviceTarget=PROXY,scope="config",name=row[7],uid=item["uid"],path=str(mapping.MAP),
                version=last[0] if last else 0,draftVersion=item.get("version",0),source=item["source"],
                sha256=stamp,proposed=digest,layers=layers,before=before,after=after,running=dict(portOverride="Included"),
                fileChain="Deployment map",creationMatches=checks["Compose hash"],siblings=0)
    if not plan["creationMatches"]:
        plan["historical"] = mapping.historical_match(project,paths,row[7],fixed["services"][row[7]],row[19])
    return plan,original,candidate,[*paths,mapping.MAP],model,[*stamps,stamp]


def saved_media(db):
    # Walk verified edits backwards in memory. Stop at any gap in the shared file's history.
    saves,closed,resolved = {},set(),set()
    path = mapping.ROOTS[0]/"homelab-media"/"compose.canonical.json"
    data = None
    for rid,body,outcome in db.execute("""SELECT id,plan,outcome FROM control_changes
            WHERE target='config/homelab-media' ORDER BY id DESC LIMIT 50"""):
        if rid in resolved:
            continue
        plan = json.loads(body)
        if plan.get("action")=="reconcile":
            resolved.add(plan["recoveryReceipt"])
        if outcome=="Unchanged":
            continue
        if outcome!="Verified":
            break
        try:
            if data is None:
                text,current = network.read_config(path)
                data = text.encode()
            if plan["path"]!=str(path) or hashlib.sha256(data).hexdigest()!=plan["proposed"]:
                break
            parts = plan.get("members",[plan])
            if "savedReceipt" not in plan:
                for part in parts:
                    actual,data = patch_preferences(data,part["name"],part["before"])
                    if actual!=part["after"]:
                        raise ValueError
                if hashlib.sha256(data).hexdigest()!=plan["sha256"]:
                    break
            for plan in parts:
                name = plan["name"]
                if name in MEDIA_MODELS and name not in closed:
                    latest = saves.get(name)
                    if ("recreate" in plan or not media_fields(plan["after"].keys()) or
                            latest and (not media_fields(plan["after"].keys()|latest["after"].keys()) or
                                        any(plan[k]!=latest[k] for k in ("uid","layers","serviceTarget")))):
                        closed.add(name)
                    elif latest is None:
                        saves[name] = dict(plan,savedReceipts=[rid])
                    else:
                        # Walk back to Docker's original values, keeping the newest edit to each field.
                        latest["before"].update(plan["before"])
                        latest["after"] = {**plan["after"],**latest["after"]}
                        latest["running"] = {**plan["running"],**latest["running"]}
                        latest["savedReceipts"].append(rid)
            if closed.issuperset(MEDIA_MODELS):
                break
        except (OSError,ValueError,TypeError,KeyError,AttributeError):
            break
    pending = {}
    for plan in saves.values():
        before,after = plan["before"],plan["after"]
        if before!=plan["running"] or before==after:
            continue
        # A reverted timing edit drops the whole group. A real change needs all four timings.
        keys = {k for k in (MEDIA_ENV|{"restart"}) & before.keys() if before[k]!=after[k]}
        if "mem_limit" in before:
            keys.update(MEMORY_KEYS)
        if probe_part(before)!=probe_part(after):
            keys.update(PROBE_CHOICES)
        for field in ("before","after","running"):
            plan[field] = {k:v for k,v in plan[field].items() if k in keys}
        pending[plan["serviceTarget"]] = plan["savedReceipts"][0],plan,current
    return pending


def pocket_runtime(rows,expected,*,idle=False):
    targets = [r for r in rows if r[6]=="pocketrisu" or r[1]=="/local-pocketrisu"]
    if len(targets)!=1:
        raise ValueError("Check PocketRisu project ownership.")
    row = mapping.pocketrisu_source("container:"+targets[0][0],lambda:rows)
    enabled = expected==POCKET_HASH["Enabled"]
    if (not single_service(row,rows) or len(row)<34 or row[19]!=expected or row[2]!=mapping.POCKET_CURRENT_IMAGE
            or row[15]!=str(mapping.REVIEW_PROJECTS["pocketrisu"]) or row[22]!="always"
            or row[10]!={"6001/tcp":[{"HostIp":"127.0.0.1","HostPort":"6001"}]}
            or set(row[9])!={"homelab-network","pocketrisu_default"} or not standard_policy(row)
            or not any(m["Destination"]=="/app/save" and m["RW"] for m in row[11])
            or row[5]!=("healthy" if enabled else None)
            or (probe_schedule(row)!=dict(mapping.PROBE_TIMING,retries="3") if enabled else row[33] is not None)):
        raise ValueError("PocketRisu image, health, mounts, ports or networks changed.")
    if enabled:
        # Compare the command locally. Avoid returning the container's command in diagnostics.
        if json.loads(cli("inspect","--format","{{json .Config.Healthcheck.Test}}",row[0]))!=mapping.POCKET_CHECK["test"]:
            raise ValueError("PocketRisu health command changed.")
    if idle:
        storage = mapping.pocketrisu_backups(row)
        changes = cli("diff",row[0]).splitlines()
        if any(not re.fullmatch(r"[AC] (?:/app(?:/(?:save|backups|scene-memory\.cjs|webview-scroll\.cjs|dist"
                                r"(?:/index\.html|/assets(?:/(?:scene|reading)-[0-9a-f]{16}\.js)?)?))?"
                                r"|/tmp(?:/node-compile-cache(?:/[\w./-]+)?)?)",change) for change in changes):
            raise ValueError("PocketRisu has unexpected container-local changes. Preserve them before deployment.")
        if storage.get("storage")!="Container only" or storage.get("archives")!=0 or storage.get("temporary")!=0:
            raise ValueError("Check and preserve the container backup directory before replacement.")
        try:
            cli("exec",row[0],"node","-e",
                "for(const f of ['tcp','tcp6']) for(const l of require('fs').readFileSync('/proc/net/'+f,'utf8').split('\\n'))"
                "{const a=l.trim().split(/\\s+/);if(a[1]?.endsWith(':'+Number(6001).toString(16))&&a[3]==='01')process.exit(1)}")
        except subprocess.CalledProcessError:
            raise ValueError("Close active PocketRisu clients and check for an idle HTTP listener.") from None
    cli("exec",row[0],*mapping.POCKET_PROBE)
    return row


POCKET_HASH = {"Absent":"0fd037e4a25bd9a5a56a3f860269bf1ba4bab7bae1aac21019aaa447459663f6",
               "Enabled":"163180fed2a073f341f804f8714098fb15deb2ab8663a588bad09f8e42c5d64a"}


def pocket_deployment(db,rows,draft,restore):
    import verification
    last = control.latest(db,"config/pocketrisu")
    path = mapping.REVIEW_PROJECTS["pocketrisu"]
    if not last or last[2]!="Verified" or path.stat().st_nlink!=1:
        raise ValueError("Select the latest verified PocketRisu save.")
    prior = json.loads(last[1])
    if restore:
        if prior!=restore or not prior.get("appliedUid"):
            raise ValueError("The deployed PocketRisu receipt changed.")
    elif (type(draft.get("savedReceipt")) is not int or draft["savedReceipt"]!=last[0] or
          draft.get("recreate") is not True or draft.get("values")!={"httpProbe":"Enabled"} or
          prior.get("recreate") or prior["after"]!=draft["values"]):
        raise ValueError("Select the saved PocketRisu probe in Compose review.")
    text,stamp = network.read_config(path)
    anchor = "    stop_grace_period: 30s\r\n"
    block = "    healthcheck: "+json.dumps(mapping.POCKET_CHECK)+"\r\n"
    base = text.replace(anchor+block,anchor)
    if (stamp!=prior["proposed"] or hashlib.sha256(base.encode()).hexdigest()!=mapping.POCKET_FILE or
            base.replace(anchor,anchor+block)!=text and base!=text):
        raise ValueError("The PocketRisu file no longer matches the saved version.")
    before,after = (prior["after"],prior["before"]) if restore else (prior["before"],prior["after"])
    old,new = [base if v["httpProbe"]=="Absent" else base.replace(anchor,anchor+block) for v in (before,after)]
    previous,proposed = (POCKET_HASH[v["httpProbe"]] for v in (before,after))
    if (mapping.project_config("pocketrisu",[path],replacement=old,hashes=True)!={"pocketrisu":previous} or
            mapping.project_config("pocketrisu",[path],replacement=new,hashes=True)!={"pocketrisu":proposed}):
        raise ValueError("PocketRisu Compose identity changed.")
    model = mapping.project_config("pocketrisu",[path],replacement=new)
    row = pocket_runtime(rows,previous,idle=True)
    uid = "container:"+row[0]
    item = mapping.registry(db,rows,review=True).get(mapping.POCKET_TARGET,{})
    if (item.get("owner",{}).get("state")!="Runtime file only" or item.get("uid")!=uid
            or prior.get("appliedUid",prior["uid"])!=uid):
        raise ValueError("PocketRisu has been replaced since the receipt.")
    report = mapping.check_save_volume({"uid":uid},docker,
        lambda live,image: verification.pocket_coverage(db,Path(__file__).parent,live,image))
    backup = report.get("backup",{})
    if report.get("startup")!="Passed" or backup.get("status")!="Matches":
        raise ValueError("Choose Save data and verify a current encrypted PocketRisu backup before deployment.")
    scripts = [network.read_config(path.with_name(name))[1] for name in ("webview-scroll.cjs","scene-memory.cjs")]
    proof = dict(creation=previous,previous=previous,proposed=proposed,image=row[2],started=row[14],
                 scripts=mapping.reviewed_scripts(row[2],scripts),
                 backupId=backup["receipt"],backup=backup["saved"])
    plan = dict(target="config/pocketrisu",scope="config",name="pocketrisu",serviceTarget=mapping.POCKET_TARGET,
                path=str(path),uid=uid,version=last[0],source=item["source"],draftVersion=item.get("version",0),
                fileChain="Runtime file only",siblings=0,layers=prior["layers"],before=before,after=after,running=before,
                sha256=hashlib.sha256(old.encode()).hexdigest(),proposed=hashlib.sha256(new.encode()).hexdigest(),
                recreate=proof)
    if not restore:
        plan.update(savedReceipt=last[0],savedReceipts=[last[0]])
    return plan,old.encode(),new.encode(),[path],model,[stamp]


def recreate_pocket(plan,paths,stamps,operation,reverse=False):
    proof = plan["recreate"]
    expected = proof["previous" if reverse else "proposed"]
    with ExitStack() as locks:
        for path in (paths[0],paths[0].with_name("scene-memory.cjs"),paths[0].with_name("webview-scroll.cjs")):
            handle = _winapi.CreateFile(str(path),_winapi.GENERIC_READ,1,0,_winapi.OPEN_EXISTING,0,0)
            locks.callback(_winapi.CloseHandle,handle)
        if (network.read_config(paths[0])[1]!=stamps[0] or
                [network.read_config(paths[0].with_name(name))[1] for name in ("webview-scroll.cjs","scene-memory.cjs")]!=proof["scripts"] or
                mapping.project_config("pocketrisu",paths,hashes=True)!={"pocketrisu":expected}):
            raise ValueError("PocketRisu Compose file changed.")
        rows = docker()
        if reverse:
            targets = [r for r in rows if r[6]=="pocketrisu" or r[1]=="/local-pocketrisu"]
            if len(targets)>1 or any(r[2]!=proof["image"] or r[19] not in (proof["previous"],proof["proposed"])
                                    or r[6:8]!=["pocketrisu","pocketrisu"] for r in targets):
                raise ValueError("Review the interrupted PocketRisu replacement.")
        else:
            row = pocket_runtime(rows,proof["previous"],idle=True)
            if ("container:"+row[0]!=plan["uid"] or row[14]!=proof["started"] or time.time()>=plan["expires"]
                    or any(m["state"]!="Absent" for m in maintenance.markers().values())):
                raise ValueError("PocketRisu changed, approval expired or maintenance started.")
        operation["attempted"] = True
        compose_up_one("pocketrisu",paths,"pocketrisu")
        for attempt in range(12):
            try:
                row = pocket_runtime(docker(),expected)
                break
            except (ValueError,subprocess.CalledProcessError):
                if attempt==11:
                    raise
                time.sleep(1)
        uid = "container:"+row[0]
        if not reverse and uid==plan["uid"]:
            raise ValueError("PocketRisu was not replaced.")
        if mapping.check_save_volume({"uid":uid},docker).get("status")!="Passed":
            raise ValueError("PocketRisu database verification failed after replacement.")
        return uid


def pocket_probe_plan(db,rows,draft,restore):
    if (restore and "recreate" in restore) or (draft and draft.get("recreate")):
        return pocket_deployment(db,rows,draft,restore)
    item = mapping.registry(db,rows,review=True).get(mapping.POCKET_TARGET,{})
    path = mapping.REVIEW_PROJECTS["pocketrisu"]
    if (item.get("owner",{}).get("state")!="Runtime file only" or item["files"]!=[str(path)]
            or path.stat().st_nlink!=1 or not restore and (draft.get("source")!=item["source"]
            or draft.get("version")!=item.get("version",0) or draft.get("values")!={"httpProbe":"Enabled"}
            or draft.get("recreate") or "savedReceipt" in draft)):
        raise ValueError("Reopen the PocketRisu review and choose Save probe without recreation.")
    row = mapping.pocketrisu_source(item["uid"],lambda:rows)
    if not single_service(row,rows) or row[5] or row[19]!="0fd037e4a25bd9a5a56a3f860269bf1ba4bab7bae1aac21019aaa447459663f6":
        raise ValueError("PocketRisu or its active health check changed.")
    last = control.latest(db,"config/pocketrisu")
    control.check_recovery(last,"set")
    text,stamp = network.read_config(path)
    original = text.encode()
    anchor = "    stop_grace_period: 30s\r\n"
    block = "    healthcheck: "+json.dumps(mapping.POCKET_CHECK)+"\r\n"
    enabled = block in text
    base = text.replace(anchor+block,anchor)
    if (hashlib.sha256(original).hexdigest()!=stamp or hashlib.sha256(base.encode()).hexdigest()!=mapping.POCKET_FILE
            or (enabled and not restore) or base.count(anchor)!=1):
        raise ValueError("The PocketRisu file differs from the reviewed version.")
    candidate = base if enabled else base.replace(anchor,anchor+block)
    proposed = hashlib.sha256(candidate.encode()).hexdigest()
    if restore and (restore["uid"]!=item["uid"] or restore["proposed"]!=stamp or restore["sha256"]!=proposed):
        raise ValueError("PocketRisu changed since the last save.")
    model,hashes,missing = mapping.read_project("pocketrisu",[path])
    spec = model["services"]["pocketrisu"]
    if missing or set(model["services"])!={"pocketrisu"} or spec["image"]!=row[3]:
        raise ValueError("Check PocketRisu image and ownership.")
    if enabled:
        if spec.pop("healthcheck",None)!=mapping.POCKET_CHECK:
            raise ValueError("The saved probe changed.")
    else:
        result = {}
        mapping.check_probe(result,row,model,[path],mapping.POCKET_PROBE)
        if result.get("probeCheck")!="Passed" or hashes.get("pocketrisu")!=row[19]:
            raise ValueError("The live PocketRisu probe or Compose identity check failed.")
        spec["healthcheck"] = mapping.POCKET_CHECK
    if mapping.project_config("pocketrisu",[path],replacement=candidate)!=model:
        raise ValueError("Only the reviewed HTTP probe can change.")
    layers = hashlib.sha256(json.dumps([[str(path)],[]]).encode()).hexdigest()
    plan = dict(target="config/pocketrisu",serviceTarget=mapping.POCKET_TARGET,scope="config",name="pocketrisu",
                uid=item["uid"],path=str(path),version=last[0] if last else 0,draftVersion=item.get("version",0),
                source=item["source"],sha256=stamp,proposed=proposed,layers=layers,fileChain="Runtime file only",
                before=dict(httpProbe="Enabled" if enabled else "Absent"),after=dict(httpProbe="Absent" if enabled else "Enabled"),
                running=dict(httpProbe="Absent"),creationMatches=hashes.get("pocketrisu")==row[19],siblings=0)
    return plan,original,candidate.encode(),[path],model,[stamp]


PHOTO_SERVICE = "compose/"+PHOTO_APP
PHOTO_TARGET = "config/photoprism/options"
PHOTO_PATH = Path("D:/Docker/Volumes/photoprism/config/options.yml")
PHOTO_FIELDS = {"ThumbSize":"PHOTOPRISM_THUMB_SIZE","ThumbSizeUncached":"PHOTOPRISM_THUMB_SIZE_UNCACHED"}
PHOTO_IMAGE = "sha256:9409cf8e5a6ebcbe3170d14537556cbc20997aaa307096d6eeedbfc5eeef6719"


def photo_options(row,item):
    mounts = [m for m in row[11] if m["Destination"].startswith("/photoprism/storage")]
    if (row[1]!="/photoprism" or row[2]!=PHOTO_IMAGE or row[4:6]!=["running","healthy"] or row[17]
            or row[6:8]!=["standalone-migration","photoprism"] or item["uid"]!="container:"+row[0]
            or len(mounts)!=1 or mounts[0]["Destination"]!="/photoprism/storage" or not mounts[0]["RW"]
            or mounts[0]["Type"]!="bind" or Path(mounts[0]["Source"])!=PHOTO_PATH.parent.parent
            or PHOTO_PATH.stat().st_nlink!=1):
        raise ValueError("Check the PhotoPrism image, storage mount and health.")
    text,stamp = network.read_config(PHOTO_PATH)
    if len(text)>16000 or hashlib.sha256(text.encode()).hexdigest()!=stamp:
        raise ValueError("Unexpected PhotoPrism options format.")
    doc = mapping.yaml_document(text)
    values = {}
    for key,env in PHOTO_FIELDS.items():
        if (type(doc.get(key)) is not int or str(doc[key]) not in PREFERENCES[env]
                or item["observed"].get(env) not in PREFERENCES[env]
                or sum(k.casefold()==key.casefold() for k in doc)!=1
                or not re.search(rf"(?m)^{key}: {doc[key]}(?=\r?$)",text)):
            raise ValueError("Expected explicit thumbnail limits in PhotoPrism options.")
        values[key] = str(doc[key])
    return text,stamp,values


def check_photo_options(row,item,values):
    model = mapping.safe_comparison(row,item,{})
    config = mapping.photo_config(row,item,model)
    if not config or any(config["values"].get(env)!=values[key] for key,env in PHOTO_FIELDS.items()):
        raise ValueError("PhotoPrism configuration does not confirm the thumbnail limits.")


def photo_editor(db,rows,item):
    row = next((r for r in rows if "container:"+r[0]==item["uid"]),None)
    if not single_service(row,rows):
        raise ValueError("Check the PhotoPrism service instance.")
    text,stamp,before = photo_options(row,item)
    last = control.latest(db,PHOTO_TARGET)
    editor = dict(uid=item["uid"],source=hashlib.sha256((item["source"]+stamp).encode()).hexdigest(),
                  version=last[0] if last else 0,photoValues=before,
                  photoChoices={k:PREFERENCES[v] for k,v in PHOTO_FIELDS.items()},
                  photoDocker={k:item["observed"][v] for k,v in PHOTO_FIELDS.items()})
    return editor,row,text,stamp,last


def photo_plan(db,rows,item,draft,restore):
    editor,row,text,stamp,last = photo_editor(db,rows,item)
    control.check_recovery(last,"set")
    source,version,before = editor["source"],editor["version"],editor["photoValues"]
    if restore:
        if restore["uid"]!=item["uid"] or restore["proposed"]!=stamp or restore["path"]!=str(PHOTO_PATH):
            raise ValueError("The PhotoPrism file or container changed.")
        values = restore["before"]
    else:
        if (draft.get("source")!=source or draft.get("version")!=version or draft.get("recreate")
                or draft.get("savedReceipt") is not None):
            raise ValueError("Refresh PhotoPrism settings before saving options.yml.")
        values = draft["values"]
    if (not values or not values.keys()<=PHOTO_FIELDS.keys() or
            any(v not in PREFERENCES[PHOTO_FIELDS[k]] for k,v in values.items())):
        raise ValueError("Choose supported PhotoPrism thumbnail sizes.")
    after = dict(before,**values)
    if before==after or int(after["ThumbSize"])>int(after["ThumbSizeUncached"]):
        raise ValueError("Change a limit and keep on-demand size at least as large as prebuilt size.")
    candidate = text
    for key,value in after.items():
        candidate = re.sub(rf"(?m)^{key}: {before[key]}(?=\r?$)",f"{key}: {value}",candidate)
    if mapping.yaml_document(candidate)!=dict(mapping.yaml_document(text),**{k:int(v) for k,v in after.items()}):
        raise ValueError("Unexpected change to PhotoPrism options.")
    proposed = hashlib.sha256(candidate.encode()).hexdigest()
    if restore and proposed!=restore["sha256"]:
        raise ValueError("Cannot restore the original options exactly.")
    check_photo_options(row,item,before)
    paths = [PHOTO_PATH]
    layers = hashlib.sha256(json.dumps([[str(PHOTO_PATH)],[]]).encode()).hexdigest()
    plan = dict(target=PHOTO_TARGET,serviceTarget=PHOTO_SERVICE,scope="config",name="photoprism",uid=item["uid"],
                path=str(PHOTO_PATH),version=version,draftVersion=version,source=source,sha256=stamp,proposed=proposed,
                layers=layers,before=before,after=after,running=editor["photoDocker"],
                fileChain="PhotoPrism options.yml",siblings=0)
    return plan,text.encode(),candidate.encode(),paths,(row,item),[stamp]


def kuma_network_edit(text,restore):
    aligned = "      - monitoring\n      - rustdesk_default\n"
    extended = "      - monitoring\n      - whispersubs-worker\n      - rustdesk_default\n"
    before,after = (aligned,extended) if restore else (extended,aligned)
    if text.count(before)!=1:
        raise ValueError("Review the current Kuma service network list.")
    return text.replace(before,after)


def network_file_plan(db,rows,draft,restore,target):
    kuma = target==mapping.KUMA_TARGET
    field = "workerNetwork" if kuma else "sharedNetwork"
    live = {"homelab-network","rustdesk_default"} if kuma else {"awac-ollama-private"}
    item = mapping.registry(db,rows,review=True).get(target)
    row = next((r for r in rows if item and "container:"+r[0]==item.get("uid")),None)
    if (not single_service(row,rows) or row[4:6]!=["running","healthy"] or set(row[9])!=live
            or not restore and (draft.get("source")!=item["source"] or draft.get("version")!=item.get("version",0)
            or draft.get("values")!={field:"Omitted"} or draft.get("recreate") or "savedReceipt" in draft)):
        raise ValueError("Review the healthy service and its current networks before a file-only save.")
    project,service = row[6:8]
    key = "config/"+project+"/"+service
    last = control.latest(db,key)
    control.check_recovery(last,"set")
    if kuma:
        first = mapping.REVIEW_PROJECTS[project]
        paths = [first,first.with_name("compose.security.yaml")]
        if (item["owner"]["state"]!="Same files" or item["files"]!=list(map(str,paths)) or first.stat().st_nlink!=1):
            raise ValueError("Kuma deployment files changed. Review the current file order.")
        index = 0
        original = network.read_config(first)[0].encode()
        candidate = kuma_network_edit(original.decode(),bool(restore))
    else:
        paths = mapping.ollama_paths(item)
        index = 2
        original = mapping.ollama_override(not restore).encode()
        candidate = mapping.ollama_override(bool(restore))
    stamps = [network.read_config(p)[1] for p in paths]
    proposed = hashlib.sha256(candidate.encode()).hexdigest()
    layers = hashlib.sha256(json.dumps([list(map(str,paths)),stamps[:index]+stamps[index+1:]]).encode()).hexdigest()
    if (hashlib.sha256(original).hexdigest()!=stamps[index] or restore and
            (restore["uid"]!=item["uid"] or restore["proposed"]!=stamps[index] or restore["sha256"]!=proposed
             or restore["layers"]!=layers or not last or last[2]!="Verified" or json.loads(last[1])!=restore)):
        raise ValueError("The Compose files or receipt changed. Review the current network settings.")
    current,hashes,unresolved = mapping.read_project(project,paths)
    revised = mapping.project_config(project,paths,replacement=candidate,replacement_index=index)
    aligned,extended = (current,revised) if restore else (revised,current)
    if not restore and not kuma:
        hashes = mapping.project_config(project,paths,replacement=candidate,replacement_index=index,hashes=True)
    checks,_,ports,networks = mapping.compare_model(row,aligned,item["observed"],hashes)
    expected = json.loads(json.dumps(aligned))
    attachments = expected["services"][service]["networks"]
    if kuma:
        history = mapping.kuma_history(paths,row[19])
        if not history or attachments!={"monitoring":None,"rustdesk_default":None}:
            raise ValueError("Cannot verify Kuma's original network list and current attachments.")
        checks.pop("Compose hash")
        attachments["whispersubs-worker"] = None
        if extended["networks"]["whispersubs-worker"]["name"]!="whispersubs-worker_default":
            raise ValueError("The worker network changed.")
    else:
        attachments["homelab-network"] = {"aliases":["local-ollama","ollama"]}
        if mapping.alias_changes(row,aligned)!=[]:
            raise ValueError("Ollama's private network aliases changed.")
    if (unresolved or any(v is not True for v in checks.values()) or ports or networks or extended!=expected
            or [network.read_config(p)[1] for p in paths]!=stamps):
        raise ValueError("Cannot match Docker with only the reviewed network change.")
    plan = dict(target=key,serviceTarget=target,scope="config",name=service,uid=item["uid"],path=str(paths[index]),
                version=last[0] if last else 0,draftVersion=item.get("version",0),source=item["source"],
                sha256=stamps[index],proposed=proposed,layers=layers,fileChain=item["owner"]["state"],
                before={field:"Omitted" if restore else "Included"},after={field:"Included" if restore else "Omitted"},
                running={field:"Omitted"},creationMatches=not kuma and bool(restore),siblings=len(current["services"])-1)
    if kuma:
        plan["historical"] = history
    return plan,original,candidate.encode(),paths,revised,stamps


def cpu_alias_plan(db,rows,draft,restore):
    project,service = "ollama-dynamic-router","ollama-cpu"
    path = mapping.REVIEW_PROJECTS[project]
    paths = [path,path.with_name("compose.health.yaml")]
    item = mapping.registry(db,rows,review=True).get(mapping.CPU_TARGET,{})
    owner = item.get("owner",{})
    if (owner.get("state")!="External override" or owner.get("files")!=list(map(str,paths))
            or path.stat().st_nlink!=1 or not restore and (draft.get("source")!=item["source"]
            or draft.get("version")!=item.get("version",0) or draft.get("values")!={"cpuAlias":"Included"}
            or draft.get("recreate") or "savedReceipt" in draft)):
        raise ValueError("Review the current Ollama CPU deployment map and choose Save alias without recreation.")
    row = next((r for r in rows if "container:"+r[0]==item["uid"]),None)
    if (not single_service(row,rows) or row[4:6]!=["running","healthy"]
            or probe_schedule(row)!=dict(interval="60s",timeout="15s",start_period="90s",retries="3")
            or row[19]!="1e6255657735eac8ff58271bd7800e79c0b95c30654a8f534b267321c9ed6bc4"
            or row[2]!="sha256:ccc42bcd3d5fcf7ab0d532b300382154e1a4da56fc666bdb313b78ebdd912754"):
        raise ValueError("Ollama CPU health or identity changed.")
    running = running_alias(row,rows)
    last = control.latest(db,"config/"+project)
    control.check_recovery(last,"set")
    text,stamp = network.read_config(path)
    health = network.read_config(paths[1])[1]
    anchor = "          - ollama-cpu\n"
    both = anchor+"          - local-ollama-cpu\n"
    base = text.replace(both,anchor) if restore else text
    if (hashlib.sha256(text.encode()).hexdigest()!=stamp or hashlib.sha256(base.encode()).hexdigest()!=mapping.CPU_BASE
            or health!=mapping.CPU_HEALTH or base.count(anchor)!=1):
        raise ValueError("The mapped router files changed. Review Compose again.")
    candidate = base if restore else base.replace(anchor,both)
    proposed = hashlib.sha256(candidate.encode()).hexdigest()
    layers = hashlib.sha256(json.dumps([list(map(str,paths)),[health]]).encode()).hexdigest()
    if restore and (restore["uid"]!=item["uid"] or restore["proposed"]!=stamp or restore["sha256"]!=proposed
                    or restore["layers"]!=layers):
        raise ValueError("Ollama CPU changed since the alias save.")
    model = mapping.project_config(project,paths)
    revised = mapping.project_config(project,paths,replacement=candidate)
    plain,aliased = (revised,model) if restore else (model,revised)
    if mapping.alias_changes(row,aliased)!=[]:
        raise ValueError("The saved alias would not reproduce Docker networking.")
    expected = json.loads(json.dumps(plain))
    expected["services"][service]["networks"]["homelab-network"]["aliases"].append("local-ollama-cpu")
    if expected!=aliased:
        raise ValueError("Only the Ollama CPU network alias can change.")
    plan = dict(target="config/"+project,serviceTarget=mapping.CPU_TARGET,scope="config",name=service,
                uid=item["uid"],path=str(path),version=last[0] if last else 0,draftVersion=item.get("version",0),
                source=item["source"],sha256=stamp,proposed=proposed,layers=layers,fileChain="External override",
                before=dict(cpuAlias="Included" if restore else "Omitted"),after=dict(cpuAlias="Omitted" if restore else "Included"),
                running=running,creationMatches=False,siblings=len(model["services"])-1)
    return plan,text.encode(),candidate.encode(),paths,revised,[stamp,health]


def existing_override(request,services):
    text = request.get("override")
    recreate = request.get("recreate",False)
    if (request.keys()-{"override","recreate"} or type(recreate) is not bool
            or not isinstance(text,str) or len(text)>16384):
        raise ValueError("Supply one Compose override up to 16 KiB.")
    try:
        doc = mapping.yaml_document(text)
    except (ValueError,TypeError,RecursionError,OverflowError):
        raise ValueError("Check the override syntax and duplicate keys.") from None
    if (not isinstance(doc,dict) or doc.keys()!={"name","services"} or not isinstance(doc["name"],str)
            or not isinstance(doc["services"],dict) or not 1<=len(doc["services"])<=6):
        raise ValueError("Specify the exact project name and one to six existing services.")
    drafts = []
    for name,spec in doc["services"].items():
        if not isinstance(name,str):
            raise ValueError("Use a registered service name.")
        item = services.get(f"compose/{doc['name']}/{name}",{})
        import_limits(spec)
        groups = [spec]
        if item.get("mappedPolicy") and isinstance(spec,dict) and spec:
            if recreate or not spec.keys()<={"restart","healthcheck","environment",*MEMORY_KEYS}:
                raise ValueError("Use Review file for mapped restart, health, memory or registry settings.")
            groups = [{k:spec[k]} for k in ("restart","healthcheck","environment") if k in spec]
            if spec.keys() & set(MEMORY_KEYS):
                groups.append({k:spec[k] for k in MEMORY_KEYS if k in spec})
        for group in groups:
            draft = override_service(doc["name"],name,group,services,recreate)
            values = draft["values"]
            if item.get("mappedPolicy") and (values=={"restart":item.get("fileRestartPolicy")} or
                    values==item.get("fileMemory") or values==item.get("fileProbe") or values==item.get("fileValues")):
                continue
            drafts.append(draft)
    if not drafts:
        raise ValueError("The selected settings already match the saved files.")
    return drafts


def override_service(project,service,spec,services,recreate):
    target = f"compose/{project}/{service}"
    item = services.get(target)
    if "/" in project or "/" in service or not item or not item.get("uid"):
        raise ValueError("Select a registered project and service with a verified file editor.")
    if not isinstance(spec,dict) or not spec:
        raise ValueError("The service must specify settings to change.")
    if spec.keys()=={"restart"} or spec.keys()==set(MEMORY_KEYS):
        values = spec
    elif spec.keys()<={"environment","healthcheck"}:
        values = environment_entries(spec.get("environment",{}))
        if ("environment" in spec and not values or
                any(v not in (WUD_LIMITS if target=="compose/wud/wud" else PREFERENCES).get(k,()) for k,v in values.items())):
            raise ValueError("Use supported literal environment preferences only. Quote numbers and booleans.")
        if "healthcheck" in spec:
            check = spec["healthcheck"]
            if (not isinstance(check,dict) or "interval" not in check or not check.keys()<=PROBE_CHOICES.keys()
                    or type(check.get("retries")) is not int):
                raise ValueError("Specify health timings and an integer retry count. Leave the test command unchanged.")
            values.update(check,retries=str(check["retries"]))
    else:
        raise ValueError("Use environment or health timings, a restart policy alone, or both memory limits. Omit unrelated fields.")
    if not all(isinstance(v,str) for v in values.values()):
        raise ValueError("Use literal strings for settings. Quote restart policy 'no'.")
    return dict(target=target,source=item["source"],version=item.get("version",0),values=values,recreate=recreate)


def mapped_file_plan(db,drafts,rows,services,restore):
    # Each field group must first pass its existing single-file ownership and Compose checks.
    members,originals,edits = [],{},{}
    for draft in drafts:
        target = draft["target"]
        _,project,name = target.split("/")
        item = services.get(target,{})
        if not item.get("mappedPolicy") or draft.get("recreate"):
            raise ValueError("Only registered file changes can be grouped across deployment layers.")
        part,raw,edited,chain,model,hashes = file_plan(db,draft,snapshot=(rows,services))
        path = Path(part["path"])
        if not members:
            paths,stamps = chain,hashes
            combined = mapping.project_config(project,paths)
        elif (chain!=paths or hashes!=stamps or part["target"]!=members[0]["target"]
              or part["version"]!=members[0]["version"]):
            raise ValueError("Choose services with the same project, override order and revision.")
        changes = part["after"]
        spec = combined["services"][name]
        updated = model["services"][name]
        if path in edits:
            text = edits[path].decode()
            if "restart" in changes:
                before,edited = mapped_restart(text,name,changes["restart"])
            elif changes.keys()<=WUD_LIMITS.keys():
                before,edited = wud_limits(text,changes)
            else:
                before,edited = mapped_values(text,name,changes,item["probeChoices"] if "interval" in changes else None)
            if before!=part["before"] or originals[path]!=raw:
                raise ValueError("Overlapping Compose edits.")
        originals[path],edits[path] = raw,edited
        if changes.keys()<=WUD_LIMITS.keys():
            spec["environment"] = updated["environment"]
        elif "interval" in changes:
            spec["healthcheck"] = updated["healthcheck"]
        else:
            spec.update({k:updated[k] for k in changes})
        members.append(part)
    files = [dict(path=str(p),sha256=stamps[i],proposed=hashlib.sha256(edits[p]).hexdigest())
             for i,p in enumerate(paths) if p in edits]
    layers = hashlib.sha256(json.dumps([(str(p),None if p in edits else stamps[i])
                                        for i,p in enumerate(paths)]).encode()).hexdigest()
    if restore and (restore["layers"]!=layers or restore["fileChanges"]!=[
            dict(path=f["path"],sha256=f["proposed"],proposed=f["sha256"]) for f in files]
            or [m["uid"] for m in restore["members"]]!=[m["uid"] for m in members]):
        raise ValueError("The services or deployment layers changed. Review the project again.")
    for m in members:
        m["proposed"] = next(f["proposed"] for f in files if f["path"]==m["path"])
    first = members[0]
    plan = dict(target=first["target"],scope="config",serviceTarget="compose/"+project,name=project,
                version=first["version"],path=files[0]["path"],layers=layers,fileChain=first["fileChain"],
                sha256=files[0]["sha256"],proposed=files[0]["proposed"],members=members,fileChanges=files,
                siblings=len(combined["services"])-len({m["name"] for m in members}),
                creationMatches=all(m["creationMatches"] for m in members))
    for field in ("before","after","running"):
        plan[field] = {m["name"]+"/"+key:v for m in members for key,v in m[field].items()}
    return plan,originals,edits,paths,combined,stamps


def shared_file_plan(db,drafts,rows,services,restore=None):
    if services.get(drafts[0]["target"],{}).get("mappedPolicy"):
        return mapped_file_plan(db,drafts,rows,services,restore)
    # Prove every service edit independently against the same input, then verify the combined model.
    members = []
    for draft in drafts:
        target = draft["target"]
        _,project,name = target.split("/")
        if project not in ("homelab-media","standalone-migration"):
            raise ValueError("Group only file changes in a shared canonical project.")
        part,raw,edited,chain,model,hashes = file_plan(db,draft,snapshot=(rows,services))
        if Path(part["path"])!=chain[0] or chain[0]!=mapping.ROOTS[0]/project/"compose.canonical.json":
            raise ValueError("Each service must use the same canonical base file.")
        if not members:
            paths,stamps,original,candidate,combined = chain,hashes,raw,edited,model
        else:
            if paths!=chain or stamps!=hashes or raw!=original or part["version"]!=members[0]["version"]:
                raise ValueError("The services do not share the same file revision and override order.")
            before,candidate = patch_preferences(candidate,name,part["after"])
            if before!=part["before"]:
                raise ValueError("The service changed during review.")
            combined["services"][name] = model["services"][name]
        members.append(part)
    if (mapping.project_config(project,paths,replacement=candidate.decode())!=combined
            or [network.read_config(p)[1] for p in paths]!=stamps):
        raise ValueError("The shared override changed unrelated settings or the files changed during review.")
    proposed = hashlib.sha256(candidate).hexdigest()
    for part in members:
        part["proposed"] = proposed
    first = members[0]
    if restore and (restore["sha256"]!=proposed or restore["proposed"]!=stamps[0] or restore["layers"]!=first["layers"]
                    or [m.get("appliedUid",m["uid"]) for m in restore["members"]]!=[m["uid"] for m in members]
                    or any("recreate" in old and old["recreate"]["proposed"]!=new["recreate"]["creation"]
                           for old,new in zip(restore["members"],members))):
        raise ValueError("A service or shared file changed. Review the current project.")
    plan = dict(target=first["target"],scope="config",serviceTarget="compose/"+project,name=project,
                version=first["version"],path=first["path"],layers=first["layers"],fileChain=first["fileChain"],
                sha256=stamps[0],proposed=proposed,members=members,siblings=len(combined["services"])-len(members),
                creationMatches=all(m["creationMatches"] for m in members))
    deploy = [m for m in members if "recreate" in m]
    if deploy:
        hashes = mapping.project_config(project,paths,hashes=True,replacement=candidate.decode())
        if any(hashes[m["name"]]!=m["recreate"]["proposed"] for m in deploy):
            raise ValueError("Combined settings changed a reviewed service hash.")
        plan["recreate"] = dict(order=[m["name"] for m in deploy])
    for field in ("before","after","running"):
        plan[field] = {m["name"]+"/"+key:v for m in members for key,v in m[field].items()}
    return plan,original,candidate,paths,combined,stamps


def file_plan(db,draft,restore=None,*,snapshot=None):
    if restore and "members" in restore:
        rows = docker()
        services = file_services(db,rows)
        drafts = []
        for member in restore["members"]:
            target = member["serviceTarget"]
            item = services.get(target,{})
            drafts.append(dict(target=target,source=item.get("source"),version=item.get("version",0),
                               values=member["before"],recreate="recreate" in member))
        return shared_file_plan(db,drafts,rows,services,restore)
    target = restore["serviceTarget"] if restore else draft.get("target")
    requested = restore["before"] if restore else draft.get("values")
    if target==mapping.OLLAMA_TARGET or (target==mapping.KUMA_TARGET and isinstance(requested,dict) and "workerNetwork" in requested):
        return network_file_plan(db,docker(),draft,restore,target)
    if target==mapping.CPU_TARGET:
        return cpu_alias_plan(db,docker(),draft,restore)
    if target==mapping.POCKET_TARGET:
        return pocket_probe_plan(db,docker(),draft,restore)
    saved = draft.get("savedReceipt") if draft else None
    if saved is not None:
        if not isinstance(draft.get("target"),str):
            raise ValueError("Choose a saved Compose service.")
        rid,prior,current_hash = saved_media(db).get(draft["target"],(None,None,None))
        if (type(saved) is not int or rid!=saved or draft.get("recreate") is not True or restore
                or draft.get("target")!=prior["serviceTarget"] or draft.get("values")!=prior["after"]):
            raise ValueError("Select the latest verified save for this service and its exact settings.")
        restore = prior
    if snapshot is None:
        rows = docker()
        services = file_services(db,rows)
    else:
        rows,services = snapshot
    if draft and "override" in draft:
        drafts = existing_override(draft,services)
        if len(drafts)>1:
            return shared_file_plan(db,drafts,rows,services)
        draft = drafts[0]
    if (restore and restore["target"]==PHOTO_TARGET or not restore and draft.get("target")==PHOTO_SERVICE
            and isinstance(draft.get("values"),dict) and draft["values"].keys() & PHOTO_FIELDS.keys()):
        if PHOTO_SERVICE not in services:
            raise ValueError("PhotoPrism is unavailable.")
        return photo_plan(db,rows,services[PHOTO_SERVICE],draft,restore)
    if restore:
        target = restore["serviceTarget"]
        current = services.get(target,{})
        draft = dict(target=target,values=restore["before"],source=current.get("source"),version=current.get("version",0))
    policy = isinstance(draft.get("values"),dict) and draft["values"].keys()=={"restart"}
    memory = isinstance(draft.get("values"),dict) and draft["values"].keys()==set(MEMORY_KEYS)
    probe = isinstance(draft.get("values"),dict) and "interval" in draft["values"]
    port_map = isinstance(draft.get("values"),dict) and draft["values"].keys()=={"portOverride"}
    alias = isinstance(draft.get("values"),dict) and draft["values"].keys() in ({"flareAlias"},{"kavitaAlias"})
    target,values,item = mapping.checked_service(dict(draft,values={}) if policy or memory or probe or port_map or alias else draft,services)
    if alias:
        values = draft["values"]
        alias_key = next(iter(values))
        if (target not in ("compose/standalone-migration/flaresolverr","compose/homelab-media/kavita")
                or target.endswith("/flaresolverr") and item["owner"]["state"]!="Reviewed migration"
                or alias_key!=FILE_ALIASES[target.split("/")[-1]][0] or draft.get("recreate")
                or values[alias_key]!=("Omitted" if restore else "Included")):
            raise ValueError("Only the reviewed live alias can be saved. Use History to restore it.")
    if port_map:
        if target!=PROXY or not item.get("portOverride"):
            raise ValueError("The reviewed proxy map is unavailable.")
        row = next(r for r in rows if "container:"+r[0]==item["uid"])
        return proxy_map_plan(db,draft,item,row,restore)
    mapped_probe = probe and "probeLayer" in item
    if probe:
        if mapped_probe and draft.get("recreate"):
            raise ValueError("Save the health timings for the next owner-managed recreation.")
        values = draft["values"]
        if values.keys()!=(item["probeChoices"] if mapped_probe else PROBE_CHOICES).keys():
            env = {k:v for k,v in values.items() if k in MEDIA_ENV}
            if (mapped_probe or target not in {"compose/homelab-media/"+app for app in MEDIA_MODELS}
                    or not media_fields(values.keys())):
                raise ValueError("Choose all configured health timings.")
            mapping.checked_service(dict(draft,values=env),services)
    if memory:
        values = memory_limits(draft["values"],target)
    _,project,service = target.split("/")
    yaml_policy = target==DASHBOARR and item.get("policyOnly") and policy
    mapped_policy = policy and item.get("mappedPolicy")
    mapped_memory_edit = memory and "memoryLayer" in item
    limits = target=="compose/wud/wud" and not policy and item.get("fileLayer")==2 and values.keys()<=item["fileValues"].keys()
    mapped_edit = limits or mapped_policy or mapped_memory_edit or mapped_probe
    proxy = target==PROXY and "fileRestartPolicy" in item
    if not (proxy or mapped_edit or yaml_policy or item.get("verifiedDatabase")
            or canonical_service(target,item.get("policy"),item["owner"]["state"])):
        raise ValueError("No verified canonical file writer for this service.")
    row = next(r for r in rows if "container:"+r[0]==item["uid"])
    if probe and not probe_schedule(row,allow_no_grace=mapped_probe):
        raise ValueError("Docker health timings are unavailable.")
    if memory and not all(v>0 and v%1048576==0 for v in row[20:22]):
        raise ValueError("Check the current Docker memory limits.")
    if row[5]!="healthy" or row[17]:
        raise ValueError("Check container health and ownership before changing its file.")
    if policy:
        values = draft["values"]
        if row[22] not in POLICIES or values["restart"] not in POLICIES:
            raise ValueError("Choose a supported restart policy.")
    key = "config/"+project
    last = control.latest(db,key)
    control.check_recovery(last,"set")
    paths = proxy_files(item) if proxy else [Path(p) for p in item["owner"]["files"]]
    index = (item["probeLayer"] if mapped_probe else item["memoryLayer"] if mapped_memory_edit else
             item["fileLayer"] if limits else 0)
    path = paths[index]
    if proxy:
        if mapped_probe:
            path = Path(item["owner"]["files"][index])
            index = paths.index(path)
        expected = mapping.ROOTS[0]/"nginx-proxy-manager"/("compose.health.yaml" if mapped_probe else "compose.yaml")
    elif mapped_probe:
        expected = mapping.REVIEW_PROJECTS[project].with_name(MAPPED_PROBES[project])
    elif mapped_memory_edit:
        expected = mapping.REVIEW_PROJECTS[project]
        if index==1 and project=="local-monitoring":
            expected = expected.with_name("compose.security.yaml")
    elif limits:
        expected = mapping.REVIEW_PROJECTS["wud"].with_name("compose.bi-daily-only.yaml")
    else:
        expected = mapping.REVIEW_PROJECTS[project] if yaml_policy or mapped_policy else mapping.ROOTS[0]/project/"compose.canonical.json"
    if path!=expected or path.stat().st_nlink!=1:
        raise ValueError("Choose the original canonical Compose file.")
    try:
        stamps = [network.read_config(p)[1] for p in paths]
        original = network.read_config(path)[0].encode()
        if len(original)>32000 or hashlib.sha256(original).hexdigest()!=stamps[index]:
            raise ValueError
        if proxy:
            proxy_probe(paths,stamps)
            if mapped_probe:
                before,candidate = mapped_values(original.decode(),service,values,PROBE_CHOICES)
            else:
                before,candidate = proxy_settings(original.decode(),values)
            mapped = [Path(p) for p in item["owner"]["files"]]
            resolved,unresolved = mapping.project_config(project,mapped),0
            service_spec = resolved["services"][service]
            if mapped_probe:
                field = service_spec["healthcheck"]
                if probe_values(field)!=before:
                    raise ValueError
                set_probe(field,values)
            else:
                field = service_spec if policy or memory else service_spec["environment"]
                if any(field.get(k)!=v for k,v in before.items()):
                    raise ValueError
                field.update(values)
            if mapping.project_config(project,mapped,replacement=candidate.decode(),replacement_index=mapped.index(path))!=resolved:
                raise ValueError
            model = mapping.project_config(project,paths[:3])
            hashes = mapping.project_config(project,paths[:3],hashes=True)
        elif mapped_edit:
            if mapped_memory_edit or mapped_probe:
                before,candidate = mapped_values(original.decode(),service,values,item["probeChoices"] if mapped_probe else None)
            elif limits:
                before,candidate = wud_limits(original.decode(),values)
            else:
                before,candidate = mapped_restart(original.decode(),service,values["restart"])
            model,hashes,unresolved = mapping.read_project(project,paths)
        elif yaml_policy:
            before = {"restart":dashboarr_policy(original)}
            if before==values:
                raise ValueError
            literal = '"no"' if values["restart"]=="no" else values["restart"]
            candidate = re.sub(rb'(?m)^    restart: [^\r\n]+',b"    restart: "+literal.encode(),original)
            if dashboarr_policy(candidate)!=values["restart"]:
                raise ValueError
            model,hashes,unresolved = mapping.project_config(project,paths),{},0
        else:
            before,candidate = patch_preferences(original,service,values)
            model,hashes,unresolved = mapping.read_project(project,paths)
        if item["owner"]["state"]=="Reviewed migration":
            verify_flare_migration(db,row,paths,original,model)
        spec = model["services"][service]
        settings = spec["healthcheck"] if probe else spec if policy or memory else spec["environment"]
        def normalized(entries):
            if mapped_probe:
                return dict(entries,retries=int(entries["retries"]))
            if probe:
                return compose_probe(probe_part(entries))
            return {k:str(mapping.memory_bytes(v)) for k,v in entries.items()} if memory and not mapped_memory_edit else entries
        if alias:
            networks = KAVITA_NETWORKS if service=="kavita" else {"Omitted":{"homelab-network":None},"Included":FLARE_NETWORKS["Included"]}
            if unresolved or spec["networks"]!=networks[before[alias_key]]:
                raise ValueError
            if not restore:
                changes = mapping.alias_changes(row,model)
                if (changes!=[dict(network="homelab-network",alias="local-"+service,side="Docker only")]
                        or not mapping.alias_draft(row,model,paths,changes)):
                    raise ValueError
            spec["networks"] = networks[values[alias_key]]
        else:
            if (unresolved and not mapped_edit) or any(settings.get(k)!=v for k,v in normalized(before).items()):
                raise ValueError
            settings.update(normalized(values))
            if probe:
                for k in values.keys() & MEDIA_ENV:
                    if spec["environment"].get(k)!=before[k]:
                        raise ValueError
                    spec["environment"][k] = values[k]
        runtime = paths[:3] if proxy else paths
        if mapping.project_config(project,runtime,replacement=candidate.decode(),replacement_index=index)!=model:
            raise ValueError
        if stamps!=[network.read_config(p)[1] for p in paths]:
            raise ValueError
    except (*maintenance.READ_ERRORS,subprocess.SubprocessError):
        raise ValueError("Cannot verify the exact file edit across all Compose layers. Check format, values and overrides.") from None
    layer_names = [str(p) for p in paths] if proxy else item["owner"]["files"]
    layers = hashlib.sha256(json.dumps([layer_names,stamps[:index]+stamps[index+1:]],sort_keys=True).encode()).hexdigest()
    proposed = hashlib.sha256(candidate).hexdigest()
    recreate = bool(restore.get("recreate")) if restore else draft.get("recreate") is True
    if saved is not None and (current_hash!=stamps[index] or patch_preferences(candidate,service,prior["after"])[1]!=original):
        raise ValueError("Cannot isolate the saved change from later edits.")
    if restore and ((saved is None and (restore["proposed"]!=stamps[index] or restore["sha256"]!=proposed)) or restore["path"]!=str(path) or
                    restore["layers"]!=layers or restore.get("appliedUid",restore["uid"])!=item["uid"]):
        raise ValueError("The service or its Compose files changed. Review the current configuration.")
    plan = dict(target=key,serviceTarget=target,scope="config",name=service,uid=item["uid"],path=str(path),
                version=last[0] if last else 0,draftVersion=item.get("version",0),source=item["source"],
                sha256=stamps[index],proposed=proposed,layers=layers,before=before,after=values,
                running=(running_alias(row,rows) if alias else current_probe(row,item,values.keys()) if probe else
                         {k:f"{v//1048576}m" for k,v in zip(MEMORY_KEYS,row[20:22])} if memory else
                         {"restart":row[22]} if policy else {k:item["observed"][k] for k in values}),fileChain=item["owner"]["state"],
                creationMatches=None if mapped_edit and not hashes else hashes.get(service)==row[19],siblings=len(model["services"])-1)
    if proxy:
        if recreate:
            raise ValueError("Reconcile the proxy port override with the deployment map before recreation.")
        plan["portOverride"] = item["portOverride"]
        plan["mappedModel"] = hashlib.sha256(json.dumps(resolved,sort_keys=True).encode()).hexdigest()
    prior_file = None
    if saved is not None:
        # The inverse patch above proved the exact pre-save bytes and all unchanged layers.
        if plan["running"]!=values or before!=prior["after"]:
            raise ValueError("Saved settings or running values changed.")
        original,candidate = candidate,original
        prior_file = original.decode()
        model = mapping.project_config(project,paths)
        hashes = mapping.project_config(project,paths,hashes=True,replacement=prior_file)
        plan.update(savedReceipt=saved,savedReceipts=prior["savedReceipts"],before=values,after=before,sha256=proposed,proposed=stamps[index],
                    creationMatches=hashes.get(service)==row[19])
        recreate = True
    if recreate:
        if restore and saved is None and restore["recreate"]["proposed"]!=row[19]:
            raise ValueError("The deployed service configuration changed.")
        try:
            plan["recreate"] = media_plan(db,plan,rows,paths,model,candidate,hashes.get(service),prior_file)
        except ValueError:
            raise
        except Exception:
            raise ValueError("Service readiness unavailable. Verify application health and backup access.") from None
    return plan,original,candidate,paths,model,stamps


def file_recovery(db,request):
    rid = request.get("recoveryReceipt")
    if type(rid) is not int or not 0<rid<2**63 or set(request)!={"recoveryReceipt","fingerprint"}:
        raise ValueError("Select an interrupted Compose receipt.")
    record = db.execute("""SELECT target,plan,outcome FROM control_changes
        WHERE id=? AND fingerprint=? AND target LIKE 'config/%'""",(rid,request["fingerprint"])).fetchone()
    if not record or record[2]!="Recovery required" or control.latest(db,record[0])[0]!=rid:
        raise ValueError("Refresh History and select the current interrupted change.")
    control.check_recovery((rid,*record[1:]),"adopt")
    prior = json.loads(record[1])
    rows = docker()
    pocket = prior["serviceTarget"]==mapping.POCKET_TARGET
    inspect = pocket or prior["serviceTarget"] in (mapping.CPU_TARGET,mapping.OLLAMA_TARGET) or "workerNetwork" in prior["after"]
    services = mapping.registry(db,rows,review=True) if inspect else file_services(db,rows)
    if "members" in prior:
        members = prior["members"]
        replacements = {m["uid"].removeprefix("container:"):(services.get(m["serviceTarget"],{}).get("uid") or "").removeprefix("container:")
                        for m in members if "recreate" in m}
        evidence = [recover_member(m,rows,services,record[0],rid,request,False,members,replacements) for m in members]
        first,_,paths,stamps = evidence[0]
        result = dict(first)
        if any(chain!=paths or hashes!=stamps for _,_,chain,hashes in evidence):
            raise ValueError("The shared file evidence changed. Check each service.")
        result.update({key:prior[key] for key in ("members","name","serviceTarget","before","after","running","siblings","creationMatches")})
        result.pop("uid")
        if "fileChanges" in prior:
            if any(e[0]["resolution"]!=first["resolution"] for e in evidence):
                raise ValueError("The files disagree. Check every deployment layer before recovery.")
            result.update({k:prior[k] for k in ("path","sha256","proposed","layers","fileChanges")})
            result["observed"] = stamps[paths.index(Path(prior["path"]))]
        if replacements:
            result["deployment"] = True
            result["pendingServices"] = [m["name"] for m,e in zip(members,evidence) if e[0]["fileOnly"]]
            result["fileOnly"] = bool(result["pendingServices"])
            result["running"] = {}
            result["members"] = []
            for member,(state,_,_,_) in zip(members,evidence):
                recovered = dict(member)
                if state["fileOnly"] or state["resolution"]=="Unchanged":
                    recovered.pop("recreate",None)
                elif "recreate" in recovered:
                    recovered["appliedUid"] = state["uid"]
                result["members"].append(recovered)
                result["running"].update({member["name"]+"/"+k:v for k,v in state["running"].items()})
        return result,prior,paths,stamps
    return recover_member(prior,rows,services,record[0],rid,request,pocket)


def recover_member(prior,rows,services,target,rid,request,pocket,members=None,replacements=None):
    item = services.get(prior["serviceTarget"],{})
    row = next((r for r in rows if "container:"+r[0]==item.get("uid")),None)
    deployed_pocket = pocket and "recreate" in prior
    if pocket and not deployed_pocket:
        mapping.pocketrisu_source(prior["uid"],lambda:rows)
    if not single_service(row,rows) or row[7]!=prior["name"] or (not deployed_pocket and row[4:6]!=["running",None if pocket else "healthy"]):
        raise ValueError("Check the original Compose service and its health.")
    proxy = prior["serviceTarget"]==PROXY
    paths = proxy_files(item) if proxy else list(map(Path,item["files"] if pocket else item["owner"]["files"]))
    photo = target==PHOTO_TARGET
    if photo:
        _,_,values = photo_options(row,item)
        check_photo_options(row,item,values)
        paths = [PHOTO_PATH]
    if "portOverride" in prior["after"]:
        paths.append(mapping.MAP)
    path = Path(prior["path"])
    if path not in paths or path.stat().st_nlink!=1:
        raise ValueError("The saved Compose file location changed.")
    stamps = [network.read_config(p)[1] for p in paths]
    index = paths.index(path)
    stamp = stamps[index]
    original = {m["path"]:m["sha256"] for m in members or []}
    others = [original.get(str(p),stamps[i]) for i,p in enumerate(paths) if i!=index]
    identity = others if path==mapping.MAP else [list(map(str,paths)),others]
    if hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()!=prior["layers"]:
        raise ValueError("Compose overrides changed. Review the files before recovery.")
    if stamp not in (prior["sha256"],prior["proposed"]):
        raise ValueError("The file matches neither reviewed version. Check the file and backup.")
    saved = stamp==prior["proposed"]
    proof = prior.get("recreate")
    waiting = bool(proof and saved and item["uid"]==prior["uid"] and row[19]==proof["creation"])
    if deployed_pocket:
        expected = proof["proposed" if saved and not waiting else "previous"]
        if expected!=row[19] or row[2]!=proof["image"]:
            raise ValueError("PocketRisu and its Compose file disagree. Check the replacement before recovery.")
        pocket_runtime(rows,expected)
        if mapping.check_save_volume({"uid":item["uid"]},docker).get("status")!="Passed":
            raise ValueError("PocketRisu databases need review.")
    elif proof:
        model,hashes,unresolved = mapping.read_project(row[6],paths)
        expected = proof["proposed" if saved else "previous"]
        if (unresolved or hashes[row[7]]!=expected or row[2]!=proof["image"]
                or project_peers(rows,row[7])!=sorted((replacements or {}).get(cid,cid) for cid in proof["peers"])
                or (row[19]!=expected and not waiting and not (not saved and item["uid"]==prior["uid"] and row[19]==proof["creation"]))):
            raise ValueError("Deployment and file disagree. Verify the container, image and neighboring services.")
        if waiting:
            # The save completed but Compose never replaced the original container.
            original = network.read_config(path)[0].encode()
            for part in members or [prior]:
                _,original = patch_preferences(original,part["name"],part["before"])
            if hashlib.sha256(original).hexdigest()!=prior["sha256"]:
                raise ValueError("The original service file could not be reconstructed.")
            model = mapping.project_config(row[6],paths,replacement=original.decode())
        media_sources(model["services"][row[7]],row[2])
        media_check(row[7],rows,model,row[19])
    elif item["uid"]!=prior["uid"]:
        raise ValueError("The original container was replaced. Check Docker before recovery.")
    keys = prior["after"].keys()
    if "sharedNetwork" in keys and set(row[9])!={"awac-ollama-private"}:
        raise ValueError("Check the private Ollama network before recovery.")
    if "workerNetwork" in keys and set(row[9])!={"homelab-network","rustdesk_default"}:
        raise ValueError("Check Kuma's current networks before recovery.")
    running = ({"workerNetwork":"Omitted"} if "workerNetwork" in keys else
               {"sharedNetwork":"Omitted"} if "sharedNetwork" in keys else
               {k:item["observed"][v] for k,v in PHOTO_FIELDS.items()} if photo else
               {"httpProbe":"Enabled" if row[5]=="healthy" else "Absent"} if pocket else running_alias(row,rows) if keys & {"flareAlias","cpuAlias","kavitaAlias"} else
               current_probe(row,item,keys) if "interval" in keys else
               {k:f"{v//1048576}m" for k,v in zip(MEMORY_KEYS,row[20:22])} if keys==set(MEMORY_KEYS) else
               {"restart":row[22]} if "restart" in keys else {"portOverride":"Included"} if "portOverride" in keys else
               {k:item["observed"].get(k) for k in keys})
    if running!=(prior["after"] if saved and proof and not waiting else prior["running"]):
        raise ValueError("Running settings changed. Review Docker before recovery.")
    result = dict(target=target,scope="config",action="reconcile",name=row[7],serviceTarget=prior["serviceTarget"],
                  recoveryReceipt=rid,receiptFingerprint=request["fingerprint"],uid=item["uid"],path=str(path),
                  sha256=prior["sha256"],proposed=prior["proposed"],layers=prior["layers"],fileChain=prior["fileChain"],
                  before=prior["before"],after=prior["after"],observed=stamp,fileOnly=waiting,
                  resolution="Verified" if saved and not (waiting and "savedReceipt" in prior) else "Unchanged",
                  running=running,siblings=prior["siblings"],deployment=bool(proof))
    return result,prior,paths,stamps


def reconcile_file(db,plan,fp):
    checked,prior,paths,stamps = file_recovery(db,dict(recoveryReceipt=plan["recoveryReceipt"],fingerprint=plan["receiptFingerprint"]))
    if dict(checked,expires=plan["expires"],nonce=plan["nonce"])!=plan:
        raise ValueError("Recovery evidence changed. Review again.")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if (time.time()>=plan["expires"] or control.latest(db,plan["target"])[0]!=plan["recoveryReceipt"]
                or [network.read_config(p)[1] for p in paths]!=stamps):
            raise ValueError("Recovery expired or the Compose files changed.")
        receipt = dict(plan)
        if "members" in plan:
            order = [m["name"] for m in plan["members"] if "recreate" in m]
            if order:
                receipt["recreate"] = dict(order=order)
        elif "recreate" in prior and not plan["fileOnly"]:
            receipt.update(recreate=prior["recreate"],appliedUid=plan["uid"])
        if "savedReceipt" in prior:
            receipt["savedReceipt"] = prior["savedReceipt"]
        now = time.time()
        rid = db.execute("""INSERT INTO control_changes(target,approved,finished,fingerprint,plan,actor,outcome)
            VALUES(?,?,?,?,?,?,?)""",(plan["target"],now,now,fp,json.dumps(receipt),os.getlogin(),plan["resolution"])).lastrowid
    return dict(id=rid,target=plan["target"],fingerprint=fp,outcome=plan["resolution"])


def file_preview(db,draft,restore=None):
    if draft and "override" in draft and (restore or draft.keys()-{"override","recreate"}):
        raise ValueError("Review existing service overrides separately.")
    check_locks(preview=True)
    plan = file_recovery(db,draft)[0] if draft and "recoveryReceipt" in draft else file_plan(db,draft,restore)[0]
    plan.update(expires=int(time.time())+300,nonce=secrets.token_hex(12))
    return dict(plan=plan,fingerprint=sign({"config":plan}))


def recheck_file(db,plan):
    draft = dict(target=plan["serviceTarget"],values=plan["after"],source=plan["source"],version=plan["draftVersion"])
    if "recreate" in plan:
        draft["recreate"] = True
    if "savedReceipt" in plan:
        draft["savedReceipt"] = plan["savedReceipt"]
    rollback = None
    if (plan["serviceTarget"]==mapping.POCKET_TARGET and "recreate" in plan and "savedReceipt" not in plan or
            plan["after"].get("workerNetwork")=="Included" or plan["after"].get("sharedNetwork")=="Included" or plan["after"].get("cpuAlias")=="Omitted" or plan["after"].get("portOverride")=="Omitted" or plan["after"].get("flareAlias")=="Omitted" or plan["after"].get("kavitaAlias")=="Omitted"
            or plan["after"].get("httpProbe")=="Absent"):
        last = control.latest(db,plan["target"])
        if not last or last[0]!=plan["version"]:
            raise ValueError("The configuration receipt changed.")
        rollback = json.loads(last[1])
    return file_plan(db,draft,rollback)


def deploy_members(plan,paths,stamps,operation,reverse=False):
    # Only substitute IDs returned by a verified replacement in this operation.
    replacements = operation.setdefault("replacements",{})
    attempted = operation.setdefault("members",[])
    members = reversed(attempted) if reverse else (m for m in plan["members"] if "recreate" in m)
    for member in members:
        proof = member["recreate"]
        peers = sorted(replacements.get(cid,cid) for cid in proof["peers"])
        step = dict(member,expires=plan["expires"],recreate=dict(proof,peers=peers))
        state = {"attempted":False}
        try:
            uid = recreate_media(step,paths,stamps,state,reverse=reverse)
        finally:
            if state["attempted"] and not reverse:
                attempted.append(member)
                operation["attempted"] = True
        replacements[member["uid"].removeprefix("container:")] = uid.removeprefix("container:")
        if not reverse:
            member["appliedUid"] = uid


def file_apply(db,approval):
    plan,fp = approval.get("plan"),approval.get("fingerprint")
    if not isinstance(plan,dict) or sign({"config":plan})!=fp or approval.get("confirm")!=plan["name"]:
        raise ValueError("Confirm the exact service and fingerprint.")
    if not control.LOCK.acquire(blocking=False):
        raise ValueError("Change in progress.")
    try:
        with ExitStack() as locks:
            check_locks(locks)
            if plan.get("action")=="reconcile":
                return reconcile_file(db,plan,fp)
            if "members" in plan:
                rows = docker()
                drafts = [dict(target=m["serviceTarget"],values=m["after"],source=m["source"],version=m["draftVersion"],
                               recreate="recreate" in m)
                          for m in plan["members"]]
                reviewed = shared_file_plan(db,drafts,rows,file_services(db,rows))
            else:
                reviewed = recheck_file(db,plan)
            checked,original,candidate,paths,model,stamps = reviewed
            if dict(checked,nonce=plan["nonce"],expires=plan["expires"])!=plan:
                raise ValueError("The file or service changed. Preview again.")
            grouped = "fileChanges" in plan
            backup = original if grouped else {Path(plan["path"]):original}
            copies = {str(p):control.protect_token(data.hex()) for p,data in backup.items()}
            sealed = copies if grouped else copies[plan["path"]]
            if (any(bytes.fromhex(control.protect_token(copies[str(p)],decrypt=True))!=data for p,data in backup.items())
                    or time.time()>=plan["expires"]):
                raise ValueError("Backup verification failed or approval expired.")
            if [network.read_config(p)[1] for p in paths]!=stamps:
                raise ValueError("Compose files changed while preparing recovery.")
            with db:
                rid = db.execute("""INSERT INTO control_changes(target,approved,fingerprint,plan,actor,outcome)
                    VALUES(?,?,?,?,?,'Pending')""",(plan["target"],time.time(),fp,
                    json.dumps(dict(plan,recovery=sealed)),os.getlogin())).lastrowid
            outcome = "Recovery required"
            path = Path(checked["path"])
            for change in plan.get("fileChanges",[plan]):
                stamps[paths.index(Path(change["path"]))] = change["proposed"]
            operation = {"attempted":False}
            applied_uid = None
            try:
                if grouped:
                    network.commit_configs({Path(f["path"]):(f["sha256"],candidate[Path(f["path"])]) for f in plan["fileChanges"]})
                elif "savedReceipt" not in plan:
                    network.commit_config(path,plan["sha256"],candidate)
                runtime = paths[:3] if plan["serviceTarget"]==PROXY else paths
                if "mappedModel" in plan:
                    mapped = paths if plan["portOverride"]=="Included" else [paths[0],*paths[2:]]
                    saved = mapping.project_config(model["name"],mapped)
                    if hashlib.sha256(json.dumps(saved,sort_keys=True).encode()).hexdigest()!=plan["mappedModel"]:
                        raise ValueError("Proxy deployment map changed.")
                if "portOverride" in plan["after"]:
                    runtime = mapping.mapped_paths(mapping.deployment_map()[model["name"]],plan["name"])
                    expected = paths[:4] if plan["after"]["portOverride"]=="Included" else [paths[0],*paths[2:4]]
                    if runtime!=expected:
                        raise ValueError("Unexpected saved proxy file list.")
                if plan["target"]==PHOTO_TARGET:
                    row,item = model
                    check_photo_options(row,item,plan["after"])
                    if network.read_config(path)[1]==plan["proposed"]:
                        outcome = "Verified"
                elif (mapping.project_config(model["name"],runtime)==model and
                        [network.read_config(p)[1] for p in paths]==stamps):
                    if "recreate" in plan:
                        if "members" in plan:
                            deploy_members(dict(checked,expires=plan["expires"]),paths,stamps,operation)
                        else:
                            replace = recreate_pocket if plan["serviceTarget"]==mapping.POCKET_TARGET else recreate_media
                            applied_uid = replace(plan,paths,stamps,operation)
                    outcome = "Verified"
            except subprocess.TimeoutExpired:
                if operation["attempted"]:
                    control.finish(db,rid,"Recovery required")
                    return dict(id=rid,target=plan["target"],fingerprint=fp,outcome="Recovery required")
            except Exception:
                pass
            if outcome!="Verified" and grouped:
                try:
                    files = plan["fileChanges"]
                    def matches(field):
                        return all(network.read_config(Path(f["path"]))[1]==f[field] for f in files)
                    if matches("sha256"):
                        outcome = "Unchanged"
                    elif matches("proposed"):
                        network.commit_configs({Path(f["path"]):(f["proposed"],original[Path(f["path"])]) for f in files})
                        if matches("sha256"):
                            outcome = "Rolled back"
                except Exception:
                    pass
            elif outcome!="Verified":
                try:
                    stamp = network.read_config(path)[1]
                    unchanged = plan["proposed"] if "savedReceipt" in plan else plan["sha256"]
                    if stamp==unchanged and not operation["attempted"]:
                        outcome = "Unchanged"
                    elif stamp==plan["proposed"]:
                        network.commit_config(path,stamp,original)
                        if network.read_config(path)[1]==plan["sha256"]:
                            if operation["attempted"]:
                                stamps[0] = plan["sha256"]
                                if "members" in plan:
                                    deploy_members(dict(checked,expires=plan["expires"]),paths,stamps,operation,reverse=True)
                                else:
                                    replace = recreate_pocket if plan["serviceTarget"]==mapping.POCKET_TARGET else recreate_media
                                    replace(plan,paths,stamps,operation,reverse=True)
                            outcome = "Rolled back"
                except Exception:
                    pass
            if outcome=="Verified" and "members" in plan and "recreate" in plan:
                db.execute("UPDATE control_changes SET plan=json_set(plan,'$.members',json(?)) WHERE id=?",
                           (json.dumps(checked["members"]),rid))
            if applied_uid:
                db.execute("UPDATE control_changes SET plan=json_set(plan,'$.appliedUid',?) WHERE id=?",(applied_uid,rid))
            control.finish(db,rid,outcome)
            return dict(id=rid,target=plan["target"],fingerprint=fp,outcome=outcome)
    finally:
        control.LOCK.release()


def restart_preview(db,request,restore=None):
    if set(request)!={"uid","policy"} or request["policy"] not in POLICIES:
        raise ValueError("Select a container and restart policy.")
    identity,before,healthy = restart_state(request["uid"])
    last = control.latest(db,identity["target"])
    control.check_recovery(control.latest(db,identity["target"].replace("restart/","power/",1)),"set")
    control.check_recovery(last,"set")
    if not healthy or before==request["policy"]:
        raise ValueError("Choose a different policy on a running, healthy container.")
    if restore and (identity!=restore["identity"] or before!=restore["after"]):
        raise ValueError("The container or its policy changed since the receipt.")
    check_locks(preview=True)
    plan = dict(target=identity["target"],scope="restart",name=identity["name"],identity=identity,
                version=last[0] if last else 0,before=before,after=request["policy"],
                expires=int(time.time())+300,nonce=secrets.token_hex(12))
    return dict(plan=plan,fingerprint=sign({"restart":plan}))


def memory_state(db,uid):
    rows = docker()
    identity,policy,state,health = service_state(uid,rows=rows)
    row = next(r for r in rows if "container:"+r[0]==uid)
    target = "compose/"+identity["target"].split("/",1)[1]
    if target[8:] in MAPPED_RUNTIME and target[8:]!=PHOTO_DB:
        item = file_services(db,rows).get(target,{})
        if item.get("uid")!=uid or "memoryLayer" not in item or state!="running":
            raise ValueError("Check mapped service health, ownership and explicit memory limits.")
        identity.update(target="memory/"+target[8:],source=item["source"],policy=policy,saved=item["fileMemory"])
        return identity,item["runningMemory"],health=="healthy"
    item = (file_services(db,rows) if target[8:]==PHOTO_DB else mapping.bindings(rows)).get(target,{})
    if (item.get("uid")!=uid or not (item.get("verifiedDatabase") or canonical_service(target,item.get("policy"),item["owner"]["state"]))
            or row[23] or row[28] or state!="running" or not re.fullmatch("[0-9a-f]{64}",row[0])
            or any(type(v)!=int or v<=0 or v%1048576 for v in row[20:22])):
        raise ValueError("Select a running canonical service with explicit limits and no reservation or OOM event.")
    path = mapping.ROOTS[0]/row[6]/"compose.canonical.json"
    if Path(item["owner"]["files"][0])!=path:
        raise ValueError("The canonical Compose file is unavailable.")
    try:
        saved = memory_limits(json.loads(network.read_config(path)[0])["services"][row[7]])
    except maintenance.READ_ERRORS:
        raise ValueError("Cannot verify the saved memory limits.") from None
    identity.update(target="memory/"+target[8:],source=item["source"],policy=policy,saved=saved)
    values = memory_limits({k:f"{v//1048576}m" for k,v in zip(MEMORY_KEYS,row[20:22])})
    return identity,values,health=="healthy"


def memory_usage(uid,current,desired=None):
    # cgroup v2 exposes swap separately. Docker accepts the combined limit.
    cid = uid.removeprefix("container:")
    if not re.fullmatch("[0-9a-f]{64}",cid):
        raise ValueError("Invalid container ID.")
    paths = [f"/sys/fs/cgroup/docker/{cid}/memory.{k}" for k in ("max","swap.max","current","swap.current")]
    try:
        result = subprocess.run([r"C:\Windows\System32\wsl.exe","-d","docker-desktop","--exec","/bin/cat",*paths],
                                capture_output=True,check=True,timeout=5,creationflags=subprocess.CREATE_NO_WINDOW)
        ram,swap,used,swapped = map(int,result.stdout.split())
    except (OSError,ValueError,subprocess.SubprocessError):
        raise ValueError("Cannot verify Docker Desktop cgroup limits and current usage.") from None
    if ram!=mapping.memory_bytes(current["mem_limit"]) or ram+swap!=mapping.memory_bytes(current["memswap_limit"]):
        raise ValueError("Docker and kernel limits disagree. Refresh before editing.")
    if desired:
        new_ram = mapping.memory_bytes(desired["mem_limit"])
        new_swap = mapping.memory_bytes(desired["memswap_limit"])-new_ram
        if (new_ram<ram and used+max(64*1048576,new_ram//5)>new_ram or
                new_swap<swap and swapped and swapped+32*1048576>new_swap):
            raise ValueError("Not enough headroom. Keep at least 64 MiB or 20% RAM free and 32 MiB above active swap.")
    return dict(ramBytes=used,swapBytes=swapped)


def memory_preview(db,request,restore=None):
    if set(request)!={"uid","values"} or not isinstance(request["values"],dict) or set(request["values"])!=set(MEMORY_KEYS):
        raise ValueError("Choose both Docker memory limits.")
    check_locks(preview=True)
    identity,before,healthy = memory_state(db,request["uid"])
    after = memory_limits(request["values"],"compose/"+identity["target"][7:])
    if not healthy or after==before:
        raise ValueError("Choose different limits on a healthy container.")
    if restore and (identity!=restore["identity"] or before!=restore["after"]):
        raise ValueError("The container, source or limits changed since the receipt.")
    target = identity["target"]
    for peer in ("power","restart","memory"):
        control.check_recovery(control.latest(db,peer+"/"+target.split("/",1)[1]),"set")
    last = control.latest(db,target)
    usage = memory_usage(identity["uid"],before,after)
    plan = dict(target=target,scope="memory",name=identity["name"],identity=identity,usage=usage,
                version=last[0] if last else 0,before=before,after=after,
                expires=int(time.time())+120,nonce=secrets.token_hex(12))
    return dict(plan=plan,fingerprint=sign({"memory":plan}))


def restart_apply(db,approval):
    return runtime_apply(db,approval,"restart")


def runtime_apply(db,approval,scope):
    def read(uid):
        return memory_state(db,uid) if scope=="memory" else restart_state(uid)
    plan,fp = approval.get("plan"),approval.get("fingerprint")
    if not isinstance(plan,dict) or sign({scope:plan})!=fp or approval.get("confirm")!=plan["name"]:
        raise ValueError("Confirm the exact container and fingerprint.")
    if not control.LOCK.acquire(blocking=False):
        raise ValueError("Change in progress.")
    try:
        with ExitStack() as locks:
            check_locks(locks)
            uid = plan["identity"]["uid"]
            service = plan["target"].split("/",1)[1]
            control.check_recovery(control.latest(db,"power/"+service),"set")
            if scope=="memory":
                control.check_recovery(control.latest(db,"restart/"+service),"set")
            last = control.latest(db,plan["target"])
            control.check_recovery(last,"set")
            if ((last[0] if last else 0)!=plan["version"] or
                    read(uid)!=(plan["identity"],plan["before"],True) or time.time()>=plan["expires"]):
                raise ValueError("Stale or expired Docker change. Preview again.")
            if scope=="memory":
                memory_usage(uid,plan["before"],plan["after"])
                if time.time()>=plan["expires"]:
                    raise ValueError("Docker approval expired. Preview again.")
            record = json.dumps(plan)
            with db:
                rid = db.execute("""INSERT INTO control_changes(target,approved,fingerprint,plan,actor,outcome)
                    VALUES(?,?,?,?,?,'Pending')""",(plan["target"],time.time(),fp,record,os.getlogin())).lastrowid
            outcome = "Recovery required"
            try:
                if control.latest(db,plan["target"])!=(rid,record,"Pending"):
                    raise ValueError("Cannot verify rollback record.")
                def update(value):
                    if scope=="memory":
                        cli("container","update","--memory",value["mem_limit"],"--memory-swap",value["memswap_limit"],uid[10:])
                    else:
                        cli("container","update","--restart",value,uid[10:])
                try:
                    update(plan["after"])
                    success = True
                except subprocess.CalledProcessError:
                    success = False
                identity,current,healthy = read(uid)
                if identity==plan["identity"]:
                    if scope=="memory":
                        memory_usage(uid,current)
                    if current==plan["after"] and success and healthy:
                        outcome = "Verified"
                    elif current==plan["before"] and healthy:
                        outcome = "Unchanged"
                    elif current==plan["after"]:
                        if scope=="memory":
                            memory_usage(uid,current,plan["before"])
                        update(plan["before"])
                        if read(uid)==(identity,plan["before"],True):
                            if scope=="memory":
                                memory_usage(uid,plan["before"])
                            outcome = "Rolled back"
            except (OSError,ValueError,subprocess.SubprocessError):
                pass
            with db:
                db.execute("UPDATE control_changes SET finished=?,outcome=? WHERE id=?",(time.time(),outcome,rid))
            return dict(id=rid,target=plan["target"],fingerprint=fp,outcome=outcome)
    finally:
        control.LOCK.release()
