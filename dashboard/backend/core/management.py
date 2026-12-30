"""Summary: Operator-initiated edits via the installed management APIs. No persisted login.
Description: Route selected management operations to Kuma and proxy APIs.
Name: management.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Application
Trigger: Collector import
Parameters: No CLI. Use the typed arguments of the requested operation.
Dependencies: Python and urllib, http, json, os, re, secrets, time, control, deployment, settings
Permissions: Collector user with access to operator actions and current management session
Inputs: Operator actions and current management session
Outputs: Management API responses
Logging: Collector diagnostics and caller error handling
ExitCodes: Library functions return values or raise exceptions
SideEffects: Can change selected application objects
Recovery: Verify current object state before restoring previous settings
Example: Import management from the visualiser runtime
"""
import http.client
import json
import os
import re
import secrets
import time
from urllib.parse import urlsplit

import control
import deployment
import settings


class Refused(ValueError):
    pass


def request(port,method,path,data=None,token=None):
    connection = http.client.HTTPConnection("127.0.0.1",port,timeout=8)
    headers = {"Content-Type":"text/plain;charset=UTF-8" if port==4301 else "application/json"}
    if token:
        headers["Authorization"] = "Bearer "+token
    try:
        connection.request(method,path,data.encode() if isinstance(data,str) else json.dumps(data) if data else None,headers)
        response = connection.getresponse()
        raw = response.read(4194305)
        if response.status in (401,403):
            raise Refused("Sign-in or permission denied. Check your account.")
        if not 200<=response.status<300 or len(raw)>4194304:
            raise Refused("The management API refused this request. Check the service logs.")
        return raw.decode() if port==4301 else json.loads(raw) if raw else {}
    finally:
        connection.close()


class Kuma:
    def __init__(self,login):
        path = "/socket.io/?EIO=4&transport=polling"
        hello = request(4301,"GET",path)
        sid = json.loads(hello[1:])["sid"]
        if not re.fullmatch(r"[\w-]+",sid):
            raise Refused("Unexpected Kuma session.")
        self.path = path+"&sid="+sid
        self.seq = 0
        self.monitors = {}
        request(4301,"POST",self.path,"40")
        try:
            self.call("login",login)
        except Exception:
            self.close()
            raise

    def call(self,event,*args):
        self.seq += 1
        ack = str(self.seq)
        request(4301,"POST",self.path,"42"+ack+json.dumps([event,*args]))
        deadline = time.monotonic()+14
        while time.monotonic()<deadline:
            for packet in request(4301,"GET",self.path).split("\x1e"):
                if packet=="2":
                    request(4301,"POST",self.path,"3")
                elif packet.startswith('42["monitorList",'):
                    self.monitors = json.loads(packet[2:])[1]
                elif packet.startswith("43"+ack+"["):
                    reply = json.loads(packet[2+len(ack):])[0]
                    if not reply.get("ok"):
                        raise Refused("Check Kuma login and two-factor code." if event=="login" else "Kuma declined the request.")
                    return reply
        raise Refused("Kuma did not acknowledge the request.")

    def read(self,uid):
        if not uid:
            self.call("getMonitorList")
            if not self.monitors:
                raise Refused("Cannot confirm the current monitor list.")
            return {key:m.get("name") for key,m in self.monitors.items()}
        monitor = self.call("getMonitor",uid)["monitor"]
        if monitor["id"]!=uid or monitor["type"] not in ("http","ping","port") or not monitor.get("includeSensitiveData"):
            raise Refused("Choose an HTTP, ping or TCP monitor. Other types retain their original owner.")
        return monitor

    def write(self,uid,current,values):
        if uid:
            self.call("editMonitor",dict(current,**values))
            return uid
        item = dict(values,type="http",method="GET",active=True,timeout=10,retryInterval=60,
                    maxretries=0,maxredirects=0,accepted_statuscodes=["200-299"],notificationIDList={},
                    conditions=[],parent=None,ignoreTls=False)
        return self.call("add",item)["monitorID"]

    def close(self):
        request(4301,"POST",self.path,"41\x1e1")


class Proxy:
    def __init__(self,login):
        self.token = request(81,"POST","/api/tokens",dict(identity=login["username"],secret=login["password"]))["token"]

    def read(self,uid):
        row = request(81,"GET","/api/nginx/proxy-hosts/"+str(uid),token=self.token)
        if row["id"]!=uid or not row.get("enabled"):
            raise Refused("Choose an enabled proxy host.")
        return row

    def write(self,uid,current,values):
        request(81,"PUT","/api/nginx/proxy-hosts/"+str(uid),values,self.token)
        return uid

    def close(self):
        self.token = None


def changes(kind,uid,old,values):
    if not isinstance(values,dict):
        raise Refused("Choose values to review.")
    if kind=="proxy":
        if (not uid or values.keys()!={"forward_host","forward_port","forward_scheme"} or
                values["forward_scheme"] not in ("http","https") or
                not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,252}",values["forward_host"]) or
                type(values["forward_port"]) is not int or not 1<=values["forward_port"]<=65535):
            raise Refused("Use an HTTP or HTTPS upstream, hostname and port 1–65535.")
    else:
        if (values.keys()!=({"name","interval"} if uid else {"name","interval","url"}) or
                not re.fullmatch(r"[^\x00-\x1f\x7f]{1,100}",values["name"]) or not values["name"].strip() or
                type(values["interval"]) is not int or not 20<=values["interval"]<=86400):
            raise Refused("Use a name and an interval from 20 to 86400 seconds.")
        if uid and values["interval"]<=float(old.get("timeout") or 0):
            raise Refused("Choose an interval longer than the current timeout.")
        if not uid:
            url = urlsplit(values["url"])
            if (url.scheme not in ("http","https") or not url.hostname or url.username is not None or
                    url.query or url.fragment or url.port==0 or len(values["url"])>512 or
                    re.search(r"[\s\\@?#]",values["url"])):
                raise Refused("Use a non-secret HTTP(S) URL without credentials, parameters or fragments.")
            if values["name"] in old.values():
                raise Refused("This name already exists in Kuma.")
    before = {k:old[k] for k in values} if uid else {}
    if before==values:
        raise Refused("No changes to review.")
    return before


def route_result(api,uid,old,before,values,current):
    # NPM can accept a PUT and mark the host offline after nginx -t fails.
    def stable(row):
        return {k:v for k,v in row.items() if k not in ("modified_on","meta")}

    if stable(current)!=dict(stable(old),**values):
        return "Recovery required"
    if current["meta"].get("nginx_online") is True:
        return "Verified"
    if (current["meta"].get("nginx_online") is False and old["meta"].get("nginx_online") is True
            and api.read(uid)==current):
        api.write(uid,current,before)
        restored = api.read(uid)
        if stable(restored)==stable(old) and restored["meta"].get("nginx_online") is True:
            return "Rolled back"
    return "Recovery required"


def manage(db,body,apply):
    kind,uid = body.get("kind"),body.get("id")
    if kind not in ("kuma","proxy") or type(uid) is not int or uid<0 or kind=="proxy" and not uid:
        raise Refused("Select a monitor or proxy host.")
    api = None
    try:
        proxy = kind=="proxy"
        service,port,versions = (("local-proxy/nginx-proxy-manager",81,("2.17.1",)) if proxy
                                 else ("local-monitoring/uptime-kuma",4301,("2.5.9","2.5.13")))
        container = deployment.MAPPED_RUNTIME[service][0]
        if deployment.cli("port",container,str(port)+"/tcp")!="127.0.0.1:"+str(port):
            raise Refused(f"Review the local port binding for {container} on {port} before editing.")
        version = deployment.cli("exec",container,"node","-p","require('./package.json').version")
        if version not in versions:
            raise Refused(f"Review the installed version of {container} before editing. Supported versions include {', '.join(versions)}.")
        login = body["login"]
        if not login.get("username") or not login.get("password"):
            raise Refused("Enter your local account and password.")
        api = (Proxy if proxy else Kuma)(login)
        old = api.read(uid)
        values = body["values"]
        before = changes(kind,uid,old,values)
        if (proxy and body["name"] not in old["domain_names"]) or (not proxy and uid and body["name"]!=old["name"]):
            raise Refused("The selected resource changed. Refresh and reopen it.")
        target = kind+"/"+str(uid or "new")
        last = control.latest(db,target)
        if last and last[2]=="Pending":
            raise Refused("A previous request is pending. Inspect the service before retrying.")
        plan = dict(scope=kind,target=target,before=before,after=values,version=last[0] if last else 0,
                    resource=old["domain_names"] if proxy else body["name"] if uid else values["name"],
                    binding=settings.sign(old),expires=int(time.time())+300,nonce=secrets.token_hex(12))
        if not apply:
            return dict(plan=plan,fingerprint=settings.sign({"management":plan}))
        approved = body["plan"]
        plan.update(expires=approved["expires"],nonce=approved["nonce"])
        fp = settings.sign({"management":plan})
        if plan!=approved or time.time()>=plan["expires"] or fp!=body["fingerprint"]:
            raise Refused("The review expired or the resource changed. Review again.")
        if not control.LOCK.acquire(blocking=False):
            raise Refused("Another change is in progress.")
        try:
            if control.latest(db,target)!=last:
                raise Refused("Another change finished. Review again.")
            with db:
                rid = db.execute("""INSERT INTO control_changes(target,approved,fingerprint,plan,actor,outcome)
                    VALUES(?,?,?,?,?,'Pending')""",(target,time.time(),fp,json.dumps(plan),os.getlogin())).lastrowid
            outcome = "Recovery required"
            try:
                saved = api.write(uid,old,values)
                current = api.read(saved)
                if proxy:
                    outcome = route_result(api,uid,old,before,values,current)
                elif all(current.get(k)==v for k,v in values.items()):
                    outcome = "Verified"
            except Exception:
                pass  # An interrupted API call may already have committed. Do not repeat it.
            finally:
                control.finish(db,rid,outcome)
            return dict(id=rid,outcome=outcome,resourceId=saved if outcome=="Verified" else None)
        finally:
            control.LOCK.release()
    except Refused:
        raise
    except Exception:
        raise Refused("Management API unavailable. Check sign-in, container and service version.") from None
    finally:
        if api:
            try:
                api.close()
            except Exception:
                pass
