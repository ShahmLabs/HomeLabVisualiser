"""Summary: Seerr discovery preferences.
Description: Resolve the local endpoint and query Seerr preferences.
Name: seerr.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Application
Trigger: Collector import
Parameters: No CLI. Use the typed arguments of the requested operation.
Dependencies: Python and discovery, probe, http, json, re, secrets
Permissions: Collector user with access to service endpoint and authorized connection
Inputs: Service endpoint and authorized connection
Outputs: Sanitized discovery settings and API responses
Logging: Collector diagnostics and caller error handling
ExitCodes: Library functions return values or raise exceptions
SideEffects: Makes local application requests
Recovery: Verify endpoint identity and reconnect
Example: Import seerr from the visualiser runtime
"""
import http.client
import json
import re
import secrets

from discovery import DOCKER
from probe import run

VERSION = "3.5.2"
TARGET = "connection/seerr"
FIELDS = {key:(True,False) for key in ("hideAvailable","hideRequested")}
KEY_PATTERN = r"[!-~]{16,256}"


LOCAL_IMAGE = "sha256:aadee014b40e28cf9aa4928bc9d1183a6eb08f8c44d543cddc9efdcb16549be2"


def local_supported(binding):
    return binding["image"]==LOCAL_IMAGE and bool(re.fullmatch("container:[0-9a-f]{64}",binding["uid"]))


# Only a per-connection proof crosses the container boundary. Never print API responses.
LOCAL_REQUEST = r"""
const fs = require('node:fs'), crypto = require('node:crypto');
async function run() {
    const {nonce,proof,expected,changes,expires} = JSON.parse(fs.readFileSync(0,'utf8'));
    const file = '/app/config/settings.json';
    const stat = fs.lstatSync(file);
    if (!stat.isFile() || stat.size>1048576 || fs.realpathSync(file)!==file) throw Error();
    const key = JSON.parse(fs.readFileSync(file,'utf8')).main.apiKey;
    if (typeof key!=='string' || !/^[!-~]{16,256}$/.test(key)) throw Error();
    const digest = crypto.createHmac('sha256',key).update(nonce).digest('hex');
    if (proof && proof!==digest) throw Error();
    async function main(body) {
        const res = await fetch('http://127.0.0.1:5055/api/v1/settings/main',{
            headers:{'X-Api-Key':key,'Content-Type':'application/json'},
            method:body?'POST':'GET',body:body?JSON.stringify(body):undefined,
            redirect:'error',signal:AbortSignal.timeout(3000)});
        if (res.status!==200) throw Error();
        const values = await res.json();
        if (values.apiKey!==key || Object.entries({...expected,...body}).some(([k,v])=>values[k]!==v)) throw Error();
    }
    await main();
    if (changes) {
        if (!proof || Date.now()>=expires*1000) throw Error();
        await main(changes);
    }
    process.stdout.write(digest);
}
run().catch(()=>process.exit(1));
"""


def local_request(binding,expected,reference=None,changes=None,expires=None):
    if (not local_supported(binding) or not expected or
            any(k not in (*FIELDS,"hideBlocklisted") or type(v) is not bool for k,v in expected.items())):
        raise ValueError
    if changes is not None and (not changes or not reference or not expires or
            any(k not in FIELDS or type(v) is not bool for k,v in changes.items())):
        raise ValueError
    nonce = reference["nonce"] if reference else secrets.token_hex(16)
    proof = reference["proof"] if reference else None
    data = json.dumps(dict(nonce=nonce,proof=proof,expected=expected,changes=changes,expires=expires))
    result = run(DOCKER,"--context","desktop-linux","exec","-i","--user","node:node",binding["uid"][10:],
                 "node","-e",LOCAL_REQUEST,input_text=data,timeout=9).strip()
    if not re.fullmatch("[a-f0-9]{64}",result) or reference and not secrets.compare_digest(result,proof):
        raise ValueError
    return dict(nonce=nonce,proof=result)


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


def authenticate(binding, values, key):
    if isinstance(key,dict):
        local_request(binding,values,key)
        return
    main = request(binding,"settings/main",key)
    if not secrets.compare_digest(main.get("apiKey",""),key) or any(main.get(k) is not v for k,v in values.items()):
        raise ValueError
