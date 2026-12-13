"""Seerr discovery preferences."""
import http.client
import json
import re
import secrets

VERSION = "3.5.2"
TARGET = "connection/seerr"
FIELDS = {key:(True,False) for key in ("hideAvailable","hideRequested")}
KEY_PATTERN = r"[!-~]{16,256}"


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
    main = request(binding,"settings/main",key)
    if not secrets.compare_digest(main.get("apiKey",""),key) or any(main.get(k) is not v for k,v in values.items()):
        raise ValueError
