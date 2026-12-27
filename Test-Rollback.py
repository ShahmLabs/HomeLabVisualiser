"""Summary: Opt-in live rollback rehearsal. Only a new, disposable Docker project is modified.
Description: Rehearse rollback on disposable Docker resources.
Name: Test-Rollback.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Parameters: --postgres selects a PostgreSQL 19 rehearsal. Off by default.
Dependencies: Python and Docker
Permissions: Developer with Docker access
Inputs: Local Docker engine and rehearsal images
Outputs: Rollback assertions
Logging: Console output and errors
ExitCodes: 0 on success, nonzero on unhandled failure
SideEffects: Creates temporary Docker resources
Recovery: Remove only abandoned rehearsal resources and retry
Example: python Test-Rollback.py
"""
import argparse
import hashlib
import json
from pathlib import Path
import secrets
import subprocess
import tempfile
import time

import deployment
import network
import verification
from discovery import DOCKER


def require(ok,message):
    if not ok:
        raise RuntimeError(message)


def rehearse(root):
    project = "hv-check-"+secrets.token_hex(8)
    stack,core = root/"compose.json",root/"Corefile"
    redis = dict(image="redis:8",network_mode="none",tmpfs=["/data"],restart="no",environment={"TZ":"UTC"})
    dns = dict(image="coredns/coredns:1.15.0",volumes=["./Corefile:/Corefile:ro"],
               ports=["127.0.0.1::53/udp","127.0.0.1::53/tcp"],command=["-conf","/Corefile"])
    original = json.dumps(dict(services=dict(cache=redis,dns=dns)),indent=2).replace("\n","\r\n").encode()
    uid = "dns:*.home.arpa"
    text,stamp = network.read_config(network.COREFILE)
    before = network.ttl_layout(text,stamp)[0]["nodes"][uid]["ttl"]
    changed = 120 if before!=120 else 60
    initial,updated = network.ttl_patch(text,stamp,uid,changed,include_bytes=True)
    stack.write_bytes(original)
    core.write_bytes(initial)
    def compose(*args):
        return subprocess.check_output([DOCKER,"--context","desktop-linux","compose","-p",project,
            "-f",str(stack),*args],cwd=root,timeout=75,encoding="utf8").strip()
    def cli(*args):
        return compose("exec","-T","cache","redis-cli","--raw",*args)
    def check(tz,policy,ttl):
        require(compose("exec","-T","cache","printenv","TZ")==tz,"Environment mismatch")
        cid = compose("ps","-q","cache")
        actual = subprocess.check_output([DOCKER,"--context","desktop-linux","inspect",cid,
            "--format","{{.HostConfig.RestartPolicy.Name}}"],timeout=10,text=True).strip()
        require(actual==policy,"Restart policy mismatch")
        template = network.ttl_layout(*network.read_config(core))[0]["nodes"][uid]
        ports = {p:int(compose("port","--protocol",p,"dns","53").split(":")[-1]) for p in ("udp","tcp")}
        deadline = time.monotonic()+45
        while time.monotonic()<deadline:
            try:
                if all(network.local_dns_answer(template,p.upper(),loopback_port=port)==dict(addressMatches=True,ttl=ttl)
                       for p,port in ports.items()):
                    print("Verified",tz,policy,"UDP and TCP TTL",ttl,flush=True)
                    return
            except (OSError,ValueError):
                pass
            time.sleep(1)
        raise RuntimeError("CoreDNS did not serve the expected answers")
    def switch(current,replacement,old_dns,new_dns):
        network.commit_configs({stack:(hashlib.sha256(current).hexdigest(),replacement),
                                core:(hashlib.sha256(old_dns).hexdigest(),new_dns)})
        compose("up","--pull","never","--no-build","-d","--wait","cache")
    try:
        compose("up","--pull","never","--no-build","-d","--wait")
        check("UTC","no",before)
        old_env,body = deployment.patch_preferences(original,"cache",dict(TZ="Asia/Amman"))
        old_policy,candidate = deployment.patch_preferences(body,"cache",dict(restart="on-failure"))
        switch(original,candidate,initial,updated)
        check("Asia/Amman","on-failure",changed)
        old = cli("CONFIG","GET","timeout").splitlines()[1]
        require(old=="0","Unexpected Redis timeout")
        for value in ("300",old):
            require(cli("CONFIG","SET","timeout",value)=="OK" and
                    cli("CONFIG","GET","timeout").splitlines()==["timeout",value],"Redis readback failed")
        print("Verified Redis timeout 0 -> 300 -> 0",flush=True)
        _,body = deployment.patch_preferences(candidate,"cache",old_policy)
        _,restored = deployment.patch_preferences(body,"cache",old_env)
        _,restored_dns = network.ttl_patch(*network.read_config(core),uid,before,include_bytes=True)
        require((restored,restored_dns)==(original,initial),"Rollback bytes differ")
        switch(candidate,restored,updated,restored_dns)
        check("UTC","no",before)
    finally:
        compose("down","-v","--timeout","5")


def postgres():
    # Keep the trial database and its Unix socket inside this networkless container.
    args = [DOCKER,"--context","desktop-linux"]
    script = """
set -eu
initdb -D "$PGDATA" --auth-local=peer --auth-host=reject >/dev/null
pg_ctl -w -s -o "-h '' -k /tmp" start
psql -v ON_ERROR_STOP=1 -h /tmp -d postgres -c "CREATE TABLE rehearsal AS SELECT i,repeat(md5(i::text),32) FROM generate_series(1,80000) i"
touch /tmp/ready
sleep 360
"""
    cid = subprocess.check_output(args+["run","-d","--network=none","--pull=never","--read-only",
        "--memory=768m","--cpus=1","--user","999:999","--cap-drop=ALL","--security-opt=no-new-privileges",
        "--tmpfs","/tmp:size=16m,uid=999,gid=999","--tmpfs","/var/lib/postgresql:size=448m,uid=999,gid=999",
        "--entrypoint","sh",deployment.POSTGRES19,"-c",script],text=True,timeout=20).strip()
    try:
        for _ in range(45):
            if not subprocess.run(args+["exec",cid,"test","-f","/tmp/ready"],timeout=5).returncode:
                break
            time.sleep(1)
        else:
            raise RuntimeError("Trial database did not become ready")
        archive = subprocess.check_output(args+["exec",cid,"pg_basebackup","-h","/tmp","-D","-","-Ft",
                                               "-X","fetch","--checkpoint=fast","--no-manifest"],timeout=80)
    finally:
        subprocess.run(args+["rm","-vf",cid],check=True,timeout=20)
    require(len(archive)>96*1024**2,"Trial did not exceed the old recovery limit")
    roots = {"pgdata":"/var/lib/postgresql"}
    info,archive = verification.volume_archive(roots,archive=archive,postgres=True)
    protected = verification.workload_crypt(archive,stack=True)
    del archive
    restored = verification.workload_crypt(protected,decrypt=True,stack=True)
    require(hashlib.sha256(restored).hexdigest()==info["manifest"],"Backup digest changed")
    verification.volume_archive(roots,archive=restored)
    verification.postgres_startup(restored)
    print("Verified isolated PostgreSQL startup and checksums",len(restored),"bytes")


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--postgres",action="store_true",help="Rehearse a disposable PostgreSQL 19 cluster above 96 MiB")
    if parser.parse_args().postgres:
        postgres()
    else:
        with tempfile.TemporaryDirectory(prefix="hv-rollback-") as folder:
            rehearse(Path(folder).resolve())
