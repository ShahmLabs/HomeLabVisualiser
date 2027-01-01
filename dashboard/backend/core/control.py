"""Summary: Approved changes to typed, non-secret Windows preferences.
Description: Preview startup and Windows changes and verify the applied result.
Name: control.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Application
Trigger: Collector import
Parameters: No CLI. Use the typed arguments of the requested operation.
Dependencies: Python and ctypes, pathlib, settings, hashlib, hmac, sqlite3, json, os, re, secrets, stat, subprocess, sys, threading, time, winreg
Permissions: Collector user with access to windows observations and consent receipts
Inputs: Windows observations and consent receipts
Outputs: Typed previews, receipts and verification status
Logging: Collector diagnostics and caller error handling
ExitCodes: Library functions return values or raise exceptions
SideEffects: Approved operations can change user or machine preferences
Recovery: Use the retained receipt to restore previous settings
Example: Import control from the visualiser runtime
"""
import ctypes
from ctypes import wintypes
import hashlib
import hmac
import sqlite3
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys
import threading
import time
import winreg

from settings import sign

KEYS = {
    "DOCKER_CLI_HINTS": ("Docker CLI hints", ("false", "true")),
    "COMPOSE_PARALLEL_LIMIT": ("Compose parallel operations", ("1", "2", "4", "8", "16")),
    "COMPOSE_PROGRESS": ("Compose progress output", ("auto", "plain", "tty", "json", "quiet")),
    "COMPOSE_ANSI": ("Compose terminal formatting", ("auto", "never", "always")),
    "COMPOSE_MENU": ("Compose interactive menu", ("false", "true")),
    "POWERSHELL_TELEMETRY_OPTOUT": ("PowerShell telemetry opt-out", ("0", "1")),
    "DOTNET_CLI_TELEMETRY_OPTOUT": (".NET CLI telemetry opt-out", ("0", "1")),
    "PYTHONUTF8": ("Python UTF-8 mode", ("0", "1")),
    "PYTHONUNBUFFERED": ("Python unbuffered output", ("0", "1")),
    "PYTHONDONTWRITEBYTECODE": ("Skip Python bytecode files", ("0", "1")),
    "PYTHONNOUSERSITE": ("Ignore user site packages", ("0", "1")),
    "PYTHONSAFEPATH": ("Skip automatic Python path prepending", ("1",)),
    "PYTHONWARNDEFAULTENCODING": ("Warn on implicit text encoding", ("1",)),
    "PIP_REQUIRE_VIRTUALENV": ("Require a virtual environment for pip installs", ("0", "1")),
    "PIP_TIMEOUT": ("pip socket timeout (seconds)", ("5", "10", "15", "30", "60", "120")),
    "PIP_RETRIES": ("pip connection retries", ("0", "1", "2", "3", "5", "10")),
    "PIP_PROGRESS_BAR": ("pip progress display", ("on", "off")),
    "NO_COLOR": ("Request plain terminal output", ("1",)),
}
MACHINE_KEYS = {"DOCKER_CLI_HINTS","POWERSHELL_TELEMETRY_OPTOUT","DOTNET_CLI_TELEMETRY_OPTOUT"}
PYTHON_FLAGS = {
    "PYTHONUTF8":"sys.flags.utf8_mode",
    "PYTHONUNBUFFERED":"sys.stdout.write_through",
    "PYTHONDONTWRITEBYTECODE":"sys.flags.dont_write_bytecode",
    "PYTHONNOUSERSITE":"sys.flags.no_user_site",
    "PYTHONSAFEPATH":"sys.flags.safe_path",
    "PYTHONWARNDEFAULTENCODING":"sys.flags.warn_default_encoding",
}
MACHINE = r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"
SCOPES = {"user": (winreg.HKEY_CURRENT_USER, "Environment"), "machine": (winreg.HKEY_LOCAL_MACHINE, MACHINE)}
LOCK = threading.Lock()
UNKNOWN = "Unsupported value"
PS = r"C:\Program Files\HomeLab\Workers\HLV.Inventory.exe"


def protect_token(value, decrypt=False):
    command = ("ConvertTo-SecureString ([Console]::ReadLine()) | ConvertFrom-SecureString -AsPlainText"
               if decrypt else "ConvertTo-SecureString ([Console]::ReadLine()) -AsPlainText -Force | ConvertFrom-SecureString")
    return subprocess.run([PS, "-NoProfile", "-NonInteractive", "-Command", "$ErrorActionPreference='Stop'; "+command],
                          input=value+"\n", capture_output=True, check=True, timeout=10, text=True,
                          creationflags=subprocess.CREATE_NO_WINDOW).stdout.strip()


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS control_changes(
        id INTEGER PRIMARY KEY, target TEXT, approved REAL, finished REAL,
        fingerprint TEXT UNIQUE, plan TEXT, actor TEXT, outcome TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS control_target ON control_changes(target,id)")
    db.execute("""CREATE TABLE IF NOT EXISTS connections(
        target TEXT PRIMARY KEY, version INTEGER NOT NULL, deadline INTEGER, binding TEXT, sealed TEXT)""")


class ReceiptAudit:
    """Detect changes to the local journal between trusted transactions."""
    tables = ("control_changes","settings","alert_settings","scan_settings","backup_settings",
              "retention_settings","restart_settings","archive_restores")
    warning = "History integrity check failed. Changes are disabled. Verify an encrypted backup before recovery."

    def __init__(self,db):
        self.instance = None
        self.checkpoint = None
        self.anchor = None
        self.audit_lock = threading.Lock()
        self.key = self.protected = None
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='receipt_audit'").fetchone():
                    if db.execute("PRAGMA user_version").fetchone()[0]!=0:
                        return
                    key = secrets.token_hex(32)
                    protected = protect_token(key)
                    if protect_token(protected,decrypt=True)!=key:
                        return
                    self.key,self.protected = bytes.fromhex(key),protected
                    db.execute("CREATE TABLE receipt_audit(id INTEGER PRIMARY KEY CHECK(id=1), protected TEXT, seal TEXT)")
                    db.execute("INSERT INTO receipt_audit VALUES(1,?,?)",(protected,self.digest(db)))
                    db.execute("PRAGMA user_version=1")
                else:
                    row = db.execute("SELECT protected FROM receipt_audit WHERE id=1").fetchone()
                    if row and isinstance(row[0],str) and re.fullmatch("[0-9a-fA-F]{128,4096}",row[0]):
                        self.protected = row[0]
                        key = protect_token(row[0],decrypt=True)
                        if re.fullmatch("[0-9a-f]{64}",key):
                            self.key = bytes.fromhex(key)
        except (sqlite3.Error,OSError,ValueError,TypeError,subprocess.SubprocessError):
            self.key = None

    def digest(self,db):
        mac = hmac.new(self.key,digestmod="sha256")
        for table in self.tables:
            mac.update(table.encode())
            for row in db.execute(f"SELECT * FROM {table} ORDER BY 1"):
                mac.update(json.dumps(row,separators=(",",":")).encode())
        return mac.hexdigest()

    def read_anchor(self):
        # Read raw event strings. No message DLL or machine-wide source installation is needed.
        script = r"""
        $ErrorActionPreference='Stop'
        $query=[Diagnostics.Eventing.Reader.EventLogQuery]::new('Application','LogName',
            "*[System[Provider[@Name='HomelabVisualizer'] and EventID=379] and EventData[Data='INSTANCE']]")
        $query.ReverseDirection=$true
        $reader=[Diagnostics.Eventing.Reader.EventLogReader]::new($query)
        try {
            $event=$reader.ReadEvent()
            if ($event) { $event.Properties[1].Value }
        } finally { $reader.Dispose() }
        """.replace("INSTANCE",self.instance)
        return subprocess.check_output([PS,"-NoProfile","-NonInteractive","-Command",script],
            timeout=8,creationflags=subprocess.CREATE_NO_WINDOW,stderr=subprocess.DEVNULL,text=True).strip()

    def log_anchor(self,body):
        api = ctypes.WinDLL("advapi32",use_last_error=True)
        api.RegisterEventSourceW.restype = wintypes.HANDLE
        handle = wintypes.HANDLE(api.RegisterEventSourceW(None,"HomelabVisualizer"))
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            strings = (wintypes.LPCWSTR*2)(self.instance,body)
            if not api.ReportEventW(handle,4,0,379,None,2,0,strings,None):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            api.DeregisterEventSource(handle)

    def checkpoint_history(self,db,*,refresh=False):
        if not self.key or self.checkpoint=="Rollback detected":
            return
        with self.audit_lock:
            try:
                if self.instance is None:
                    self.instance = hashlib.sha256(self.key).hexdigest()
                if refresh or self.anchor is None:
                    latest = self.read_anchor()
                    if self.anchor and not latest:
                        self.checkpoint = "Event missing"
                        return
                    self.anchor = latest
                db.execute("SAVEPOINT audit_checkpoint")
                try:
                    if not self.valid(db):
                        self.checkpoint = "Invalid journal"
                        return
                    seal = db.execute("SELECT seal FROM receipt_audit WHERE id=1").fetchone()[0]
                    # Append-only rows and one Pending -> final transition per control receipt.
                    revision = sum(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in self.tables)
                    revision += db.execute("SELECT count(*) FROM control_changes WHERE outcome!='Pending'").fetchone()[0]
                finally:
                    db.execute("RELEASE audit_checkpoint")
                def signed(value):
                    return value+"."+hmac.new(self.key,("checkpoint."+value).encode(),"sha256").hexdigest()
                body = signed(f"{revision}.{seal}")
                if self.anchor and self.anchor!=body:
                    if (not re.fullmatch(r"[0-9]{1,18}\.[0-9a-f]{64}\.[0-9a-f]{64}",self.anchor)
                            or not hmac.compare_digest(signed(self.anchor.rsplit(".",1)[0]),self.anchor)):
                        self.checkpoint = "Unverified event"
                        return
                    if int(self.anchor.split(".")[0])>=revision:
                        self.checkpoint = "Rollback detected"
                        return
                if self.anchor!=body:
                    self.log_anchor(body)
                    self.anchor = self.read_anchor()
                self.checkpoint = "Verified" if self.anchor==body else "Readback failed"
            except (OSError,subprocess.SubprocessError,sqlite3.Error,ValueError):
                self.checkpoint = "Unavailable"

    def valid(self,db):
        if not self.key or self.checkpoint=="Rollback detected":
            return False
        try:
            own = not db.in_transaction
            if own:
                db.execute("SAVEPOINT audit_read")
            try:
                row = db.execute("SELECT seal,protected FROM receipt_audit WHERE id=1").fetchone()
                return bool(row and row[1]==self.protected and db.execute("PRAGMA user_version").fetchone()[0]==1
                            and hmac.compare_digest(row[0],self.digest(db)))
            finally:
                if own:
                    db.execute("RELEASE audit_read")
        except (sqlite3.Error,ValueError,TypeError):
            return False

    def writer(self,db,*,collector=False):
        # TEMP triggers apply only to this collector connection and roll back with its writes.
        if not self.valid(db):
            if not collector:
                raise ValueError(self.warning)
            db.execute("""CREATE TEMP TRIGGER skip_watcher BEFORE INSERT ON main.control_changes
                          BEGIN SELECT RAISE(IGNORE); END""")
            return
        db.create_function("receipt_valid",0,lambda:self.valid(db))
        db.create_function("receipt_digest",0,lambda:self.digest(db))
        for table in self.tables[:1] if collector else self.tables:
            for action in (("INSERT","UPDATE") if table=="control_changes" and not collector else ("INSERT",)):
                reject = "IGNORE" if collector else "ABORT,'History integrity check failed'"
                locked = ("OLD.outcome IS NOT 'Pending' OR OLD.id IS NOT NEW.id OR OLD.target IS NOT NEW.target OR "
                          "OLD.approved IS NOT NEW.approved OR OLD.actor IS NOT NEW.actor OR OLD.fingerprint IS NOT NEW.fingerprint OR "
                          if action=="UPDATE" else "")
                db.execute(f"""CREATE TEMP TRIGGER IF NOT EXISTS guard_{table}_{action} BEFORE {action} ON main.{table}
                               WHEN {locked} NOT receipt_valid() BEGIN SELECT RAISE({reject}); END""")
                db.execute(f"""CREATE TEMP TRIGGER IF NOT EXISTS seal_{table}_{action} AFTER {action} ON main.{table}
                               BEGIN UPDATE receipt_audit SET seal=receipt_digest() WHERE id=1; END""")

    def history(self,db,target=None):
        db.execute("SAVEPOINT audit_history")
        try:
            if not self.valid(db):
                return dict(integrity="Failed",warning=self.warning,checkpoint=self.checkpoint,receipts=[])
            return dict(integrity="Verified",checkpoint=self.checkpoint,receipts=receipts(db,target=target))
        finally:
            db.execute("RELEASE audit_history")


def safe_value(key, value):
    return value if value is None or value in KEYS[key][1] else UNKNOWN


def stored(scope, key):
    try:
        with winreg.OpenKey(*SCOPES[scope]) as handle:
            value, kind = winreg.QueryValueEx(handle, key)
            return safe_value(key, value) if kind == winreg.REG_SZ else UNKNOWN
    except FileNotFoundError:
        return None


EMPTY_OVERRIDE_KEYS = ("ANDROID_HOME","ANDROID_SDK_ROOT","ANDROID_AVD_HOME","ANDROID_EMULATOR_HOME",
                  "ANDROID_STUDIO_HOME","ANDROID_USER_HOME","FLUTTER_ROOT",
                  "NPU_GIT_HOME","NPU_GIT_MODEL","NPU_GIT_SERVER","NPU_GIT_DIFF")


def fresh_environment(*,path_only=False,comparison=None):
    # Ask Windows to compose the current user's new process environment without
    # inheriting stale values from this already-running collector.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    userenv = ctypes.WinDLL("userenv", use_last_error=True)
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    token, block = wintypes.HANDLE(), ctypes.c_void_p()
    if not advapi.OpenProcessToken(wintypes.HANDLE(-1), 0x000A, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    result = {}
    try:
        if not userenv.CreateEnvironmentBlock(ctypes.byref(block), token, False):
            raise ctypes.WinError(ctypes.get_last_error())
        ptr = block.value
        while line := ctypes.wstring_at(ptr):
            name, _, value = line.partition("=")
            key = name.upper()
            if path_only:
                if key=="PATH":
                    return value
            elif key in KEYS:
                result[key] = safe_value(key, value)
            elif re.fullmatch(r"[\w().-]{1,128}", name):
                result[key] = "Present" if value else "Empty"
            if comparison is not None and key in result:
                current = os.environ.get(key)
                comparison[key] = "Session only" if current is None else "Matches" if current==value else "Differs"
            ptr += len(line.encode("utf-16-le", errors="surrogatepass")) + 2
    finally:
        if block.value:
            userenv.DestroyEnvironmentBlock(block)
        kernel.CloseHandle(token)
    return None if path_only else result


def observe(key, effective):
    return dict(user=stored("user", key), machine=stored("machine", key),
                effective=effective.get(key), process=safe_value(key, os.getenv(key)))


def path_identity(value,storage=(winreg.REG_SZ,"")):
    kind,suffix = storage
    raw = value+suffix
    if kind==winreg.REG_EXPAND_SZ:
        raw = "REG_EXPAND_SZ\0"+raw
    return dict(count=len(value.split(";")),digest=hashlib.sha256(raw.encode("utf-16-le")).hexdigest())


def plain_folder(p):
    return (isinstance(p,str) and re.fullmatch(r"[A-Za-z]:\\[\w.() \\-]+",p) and not os.path.isreserved(p)
            and all(part and not part.endswith((" ",".")) for part in p[3:].removesuffix("\\").split("\\")))


def path_values():
    values = []
    for scope in ("machine","user"):
        with winreg.OpenKey(*SCOPES[scope]) as handle:
            value,kind = winreg.QueryValueEx(handle,"Path")
        if (not isinstance(value,str) or len(value)>16384 or
                not (kind==winreg.REG_SZ or scope=="user" and kind==winreg.REG_EXPAND_SZ)):
            raise ValueError("Unsupported PATH registry value.")
        if scope=="user":
            storage = (kind,";" if value.endswith(";") else "")
            value = value.removesuffix(";")
        if (not value or value.count(";")>=128 or
                not all(plain_folder(p) for p in value.split(";"))):
            raise ValueError("PATH requires plain, absolute local folders in both registry scopes.")
        values.append(value)
    return (*values,storage)


def path_folder(folder):
    path = Path(folder)
    if ctypes.windll.kernel32.GetDriveTypeW(path.anchor)!=3:
        return "Not checked"
    try:
        for part in [*reversed(path.parents),path]:
            info = part.lstat()
            if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                return "Linked"
        return "Folder" if stat.S_ISDIR(info.st_mode) else "Not a folder"
    except FileNotFoundError:
        return "Missing"
    except OSError:
        return "Not checked"


PATH_TOOLS = ("docker.exe","docker-compose.exe","kubectl.exe","wsl.exe","ollama.exe","nvidia-smi.exe",
              "ffmpeg.exe","ffprobe.exe","git.exe","pwsh.exe","python.exe","py.exe","pip.exe",
              "node.exe","dotnet.exe","ssh.exe","curl.exe","gsudo.exe")


def path_tools(rows, folders):
    tools = []
    for name in PATH_TOOLS:
        hits, skipped = [], []
        for row, folder in zip(rows, folders):
            entry = dict(scope=row["scope"],position=row["position"])
            if row["state"]=="Folder":
                try:
                    info = (Path(folder)/name).lstat()
                    if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                        skipped.append(entry)
                    elif stat.S_ISREG(info.st_mode):
                        hits.append(entry)
                except FileNotFoundError:
                    pass
                except OSError:
                    skipped.append(entry)
            elif row["state"] in ("Not checked","Linked"):
                skipped.append(entry)
        tools.append(dict(name=name,hits=hits,skipped=skipped))
    return tools


def path_report(db, *, inspect=True, tools=False):
    last = latest(db,"user/PATH")
    result = dict(target="user/PATH",version=last[0] if last else 0,observed=time.time(),rows=[],duplicates=[],missingPositions=[])
    try:
        machine,user,storage = path_values()
        matches = fresh_environment(path_only=True)==machine+";"+user
    except (OSError,ValueError):
        return dict(result,status="Unavailable")
    result.update(machine=path_identity(machine),user=path_identity(user,storage),matches=matches)
    names = [p.rstrip("\\").casefold() for p in (machine+";"+user).split(";")]
    for scope,raw in (("machine",machine),("user",user)):
        seen = {}
        for index,folder in enumerate(raw.split(";"),1):
            first = seen.setdefault(folder,index)
            row = dict(scope=scope,position=index)
            if inspect:
                row["state"] = path_folder(folder)
                if (scope=="user" and row["state"]=="Missing" and result["user"]["count"]>1
                        and names.count(folder.rstrip("\\").casefold())==1):
                    result["missingPositions"].append(index)
            if first!=index:
                row["first"] = first
                if scope=="user":
                    result["duplicates"].append(dict(position=index,first=first))
            result["rows"].append(row)
    if tools:
        result["tools"] = path_tools(result["rows"], (machine+";"+user).split(";"))
    result["status"] = (last[2] if last and last[2] in ("Recovery required","Pending") else
                        "Unverified" if not matches else "Duplicates" if result["duplicates"] else
                        "Missing folder" if result["missingPositions"] else "Current")
    return result


def edit_path(raw,positions,restore,missing=None):
    parts = raw.split(";")
    for item in sorted(positions,key=lambda p:p["position"],reverse=not restore):
        index = item["position"]-1
        if "first" not in item:
            if restore and missing and 0<=index<=len(parts):
                parts.insert(index,missing)
            elif not restore and 0<=index<len(parts) and parts[index]==missing:
                parts.pop(index)
            else:
                raise ValueError("Missing PATH entry changed.")
            continue
        first = item["first"]-1
        if not 0<=first<index<=len(parts):
            raise ValueError("PATH positions changed.")
        if restore:
            parts.insert(index,parts[first])
        elif index<len(parts) and parts[index]==parts[first]:
            parts.pop(index)
        else:
            raise ValueError("PATH entries are no longer identical.")
    return ";".join(parts)


def removed_entry(raw,positions,prior,existing,storage):
    position = positions[0]["position"]
    parts = raw.split(";")
    if prior is None:
        if not 1<=position<=len(parts) or len(parts)==1:
            raise ValueError("Choose a user folder and keep at least one entry.")
        folder = parts[position-1]
    else:
        try:
            saved = json.loads(protect_token(prior["sealedEntry"],decrypt=True))
            folder = saved["folder"]
            if (saved["nonce"]!=prior["nonce"] or saved["position"]!=position
                    or not isinstance(folder,str) or ";" in folder):
                raise ValueError
            revised = edit_path(raw,positions,True,folder)
            if path_identity(revised,storage)!=prior["before"]:
                raise ValueError
        except (OSError,subprocess.SubprocessError,KeyError,ValueError,TypeError):
            raise ValueError("The protected PATH rollback could not be verified.") from None
    if existing:
        if path_folder(folder)!="Folder":
            raise ValueError("Choose an existing local user folder.")
    elif path_folder(folder)!="Missing":
        raise ValueError("Folder is no longer confirmed missing. Refresh PATH.")
    return (revised if prior is not None else edit_path(raw,positions,False,folder)),folder


def folder_tools(folder):
    rows = [dict(scope="user",position=1,state="Folder")]
    return [tool["name"] for tool in path_tools(rows,[folder]) if tool["hits"]]


def move_path(raw,source,destination):
    parts = raw.split(";")
    if (any(type(p) is not int or not 1<=p<=len(parts) for p in (source,destination))
            or source==destination):
        raise ValueError("Choose two different user PATH positions.")
    rows = [dict(scope="user",position=i,state=path_folder(folder)) for i,folder in enumerate(parts,1)]
    if rows[source-1]["state"]!="Folder":
        raise ValueError("Choose an existing local user folder.")
    order = list(range(1,len(parts)+1))
    order.insert(destination-1,order.pop(source-1))
    revised = ";".join(parts[i-1] for i in order)
    if revised==raw:
        raise ValueError("These entries already have the same order.")
    changes = []
    for tool in path_tools(rows,parts):
        hits = [hit["position"] for hit in tool["hits"]]
        if hits:
            first = min(hits,key=order.index)
            if first!=hits[0]:
                changes.append(dict(name=tool["name"],before=hits[0],after=first))
    return revised,changes


def path_preview(db,draft,prior=None):
    required = {"target","version","machine","user","action"}
    if (set(draft) not in (required,required|{"addFolder"},required|{"removeFolder"},required|{"moveFrom","moveTo"},required|{"removeMissing"},required|{"removeMissing","removeDuplicates"})
            or draft["target"]!="user/PATH" or draft.get("removeDuplicates",True) is not True):
        raise ValueError("Choose one user PATH edit.")
    missing = "removeMissing" in draft or bool(prior and prior.get("missingEntry"))
    report = path_report(db,inspect=missing)
    if (not report.get("matches") or type(draft.get("version")) is not int or draft["version"]!=report["version"]
            or draft.get("user")!=report["user"] or draft.get("machine")!=report["machine"]):
        raise ValueError("Refresh PATH. The registry and new session must match the review.")
    action = draft.get("action")
    last = latest(db,"user/PATH")
    check_recovery(last,action)
    adopting = action=="adopt" and report["status"]=="Recovery required"
    if not adopting and action!="set":
        raise ValueError("Choose PATH cleanup or review an interrupted change.")
    restore = prior is not None and not prior["restoreEntries"]
    existing = "removeFolder" in draft or bool(prior and prior.get("folderPosition"))
    moving = "moveFrom" in draft or bool(prior and "moveFrom" in prior)
    adding = "addFolder" in draft
    if (moving or existing or adding) and action!="set":
        raise ValueError("Review the interrupted change before editing an entry.")
    positions = [] if adopting or moving else prior["positions"] if prior else report["duplicates"]
    if adding:
        position = report["user"]["count"]+1
        positions = [dict(position=position)]
    elif existing:
        position = prior["folderPosition"] if prior else draft["removeFolder"]
        if type(position) is not int:
            raise ValueError("Select a user folder by position.")
        positions = [dict(position=position)]
    elif missing:
        position = prior["positions"][0]["position"] if prior else draft["removeMissing"]
        if (action!="set" or type(position) is not int or
                not restore and position not in report["missingPositions"]):
            raise ValueError("Choose one unique missing user folder from the latest review.")
        if draft.get("removeDuplicates") and not report["duplicates"]:
            raise ValueError("No exact duplicates in the user PATH.")
        if not prior:
            positions = [dict(position=position)]+(report["duplicates"] if draft.get("removeDuplicates") else [])
    if not adopting and not moving and not positions:
        raise ValueError("No exact duplicates in the user PATH.")
    machine,user,storage = path_values()
    if path_identity(machine)!=report["machine"] or path_identity(user,storage)!=report["user"]:
        raise ValueError("PATH changed. Refresh and review again.")
    if adding:
        folder = draft["addFolder"]
        if not plain_folder(folder) or position>128 or len(user)+len(storage[1])+1+len(folder)>16384:
            raise ValueError("Choose a plain absolute folder within the user PATH limits.")
        if any(p.rstrip("\\").casefold()==folder.rstrip("\\").casefold() for p in (machine+";"+user).split(";")):
            raise ValueError("This folder is already on PATH.")
        if path_folder(folder)!="Folder":
            raise ValueError("Choose an existing local folder without links.")
        revised = user+";"+folder
    elif moving:
        source,destination = (prior["moveTo"],prior["moveFrom"]) if prior else (draft["moveFrom"],draft["moveTo"])
        revised,tools = move_path(user,source,destination)
    elif existing or missing:
        revised,folder = removed_entry(user,positions,prior if restore else None,existing,storage)
    else:
        revised = edit_path(user,positions,restore)
    if prior and path_identity(revised,storage)!=prior["before"]:
        raise ValueError("Could not reconstruct the previous PATH.")
    plan = dict(target="user/PATH",scope="path",action=action,key="Path",path=r"HKCU\Environment",
                version=report["version"],machine=report["machine"],before=report["user"],after=path_identity(revised,storage),
                positions=positions,restoreEntries=restore,expires=int(time.time())+300,nonce=secrets.token_hex(12))
    if moving:
        plan.update(moveFrom=source,moveTo=destination,userTools=tools)
    if adding:
        plan.update(appendEntry=protect_token(json.dumps(folder)),restoreEntries=True)
    if existing or adding:
        plan.update(folderPosition=position,folderTools=folder_tools(folder))
    if missing:
        plan["missingEntry"] = True
    if adopting:
        review_tracking(db,plan,last)
    return dict(plan=plan,fingerprint=sign({"windows":plan}))


def environment_source(values):
    if values["user"] is not None:
        return "User"
    return "Machine" if values["machine"] is not None else "Unset"


def latest(db, target):
    return db.execute("""SELECT id,plan,outcome FROM control_changes
                         WHERE target=? AND outcome!='Tested and restored' ORDER BY id DESC LIMIT 1""", (target,)).fetchone()


def tracked_plan(db, target, zone_uid=None):
    saved = db.execute("""SELECT plan FROM control_changes WHERE target=?
        AND (? IS NULL OR json_extract(plan,'$.uid')=?)
        AND outcome IN ('Verified','Adopted','External') ORDER BY id DESC LIMIT 1""",(target,zone_uid,zone_uid)).fetchone()
    if saved:
        plan = json.loads(saved[0])
        if plan["action"] != "external":
            return plan


def tracked_values(plan):
    if not plan or plan["action"] == "external":
        return {}
    if plan["scope"] in ("media","wsl","taskage"):
        return plan["after"]
    return {plan.get("setting","enabled") if plan["scope"] == "startup" else plan["key"]:plan["after"]}


def review_tracking(db, plan, last, source_changed=False):
    if plan["action"] == "set":
        if source_changed:
            raise ValueError("Tracked source changed. Adopt the current settings or stop tracking before editing.")
        return
    prior = tracked_plan(db,plan["target"],plan["uid"] if plan["scope"]=="dns" else None)
    before,after = tracked_values(prior),tracked_values(plan)
    change = dict(before=before,after=after)
    if last and last[2] == "Recovery required":
        change["recoveryReceipt"] = last[0]
    if source_changed:
        change["sourceChanged"] = True
    if before == after and not source_changed and "recoveryReceipt" not in change:
        raise ValueError("No tracking change to review")
    plan["tracking"] = change


def apply_tracking(db, plan, change):
    # Called in the transaction that inserted this receipt. No external writes.
    outcome = {"adopt":"Adopted","external":"External"}[plan["action"]]
    db.execute("UPDATE control_changes SET outcome=?,finished=? WHERE id=? AND outcome='Pending'",(outcome,time.time(),change))
    receipt = latest(db,plan["target"])
    if (not receipt or receipt[0]!=change or receipt[2]!=outcome or
            tracked_values(tracked_plan(db,plan["target"],plan["uid"] if plan["scope"]=="dns" else None)) != plan["tracking"]["after"]):
        raise ValueError("Tracking readback failed")
    return outcome


def reconcile(db):
    # A broker or HTTP request may still complete after the app restarts.
    # Keep the target blocked until the operator reviews a fresh observation.
    with db:
        db.execute("UPDATE control_changes SET outcome='Recovery required',finished=? WHERE outcome='Pending'",
                   (time.time(),))


def check_recovery(last, action):
    if not last:
        return
    if last[2] == "Pending":
        raise ValueError("Change in progress. Refresh after it completes.")
    if last[2] == "Recovery required":
        if action != "adopt":
            raise ValueError("Review the interrupted change in History and adopt the observed state first.")
        if time.time() <= json.loads(last[1])["expires"]:
            raise ValueError("Wait until the interrupted approval expires before adopting.")


def ram_policy(db, uid):
    last = latest(db,"ram/"+uid)
    if not last:
        return dict(version=0,after=None,before=None)
    plan = json.loads(last[1])
    return dict(version=last[0],after=plan["after"],before=plan["before"])


def ram_change(db, draft, containers, grouped):
    uid = draft.get("uid")
    row = containers.get(uid) if isinstance(uid,str) else None
    if not row or row[20] != draft.get("limit"):
        raise ValueError("Container or RAM limit changed. Refresh resources.")
    current = ram_policy(db,uid)
    if current["version"] != draft.get("version"):
        raise ValueError("RAM alert changed. Wait for the next scan.")
    threshold, required = draft.get("percent"), draft.get("required")
    if (type(threshold) is not int or not 0 <= threshold <= 100 or
            type(required) is not int or not 1 <= required <= 10):
        raise ValueError("Choose 0–100 percent and 1–10 consecutive samples.")
    if threshold and row[4] != "running":
        raise ValueError("Alerts require a running container.")
    after = dict(threshold=threshold,required=required,limit=row[20]) if threshold else None
    if grouped and current["after"] and current["after"]["limit"]!=row[20]:
        raise ValueError("A RAM cap changed. Review that rule separately.")
    if current["after"] == after:
        raise ValueError("No changes to preview")
    return dict(target="ram/"+uid,uid=uid,name=row[1].lstrip("/"),limit=row[20],version=current["version"],
                before=current["after"],after=after)


def ram_preview(db, draft, docker):
    containers = {"container:"+r[0]:r for r in docker()}
    if "changes" in draft:
        items = draft["changes"]
        if (draft.keys()!={"changes"} or not isinstance(items,list) or not 2<=len(items)<=50 or
                not all(isinstance(item,dict) for item in items)):
            raise ValueError("Choose 2–50 containers.")
        changes = [ram_change(db,item,containers,True) for item in items]
        if len({item["uid"] for item in changes})!=len(changes):
            raise ValueError("Choose each container once.")
        plan = dict(scope="ram",changes=changes)
    else:
        plan = ram_change(db,draft,containers,False)
    plan["expires"] = int(time.time())+300
    return dict(plan=plan,fingerprint=sign({"ram":plan}))


def ram_apply(db, approval, docker):
    plan, fingerprint = approval.get("plan"), approval.get("fingerprint")
    if not isinstance(plan,dict) or fingerprint != sign({"ram":plan}) or plan["expires"] <= time.time():
        raise ValueError("Invalid or expired RAM alert approval")
    changes = plan.get("changes",[plan])
    containers = {"container:"+r[0]:r for r in docker()}
    for item in changes:
        row = containers.get(item["uid"])
        if (not row or row[1].lstrip("/") != item["name"] or row[20] != item["limit"]
                or item["after"] and row[4] != "running"):
            raise ValueError("Docker state changed. Review the RAM alert again.")
    with db:
        db.execute("BEGIN IMMEDIATE")
        now = time.time()
        if plan["expires"]<=now or any(ram_policy(db,c["uid"])["version"]!=c["version"] for c in changes):
            raise ValueError("Stale or expired RAM alert plan")
        receipts = save_alerts(db,plan,fingerprint,now)
        for item,receipt in zip(changes,receipts):
            saved = ram_policy(db,item["uid"])
            if saved["version"] != receipt["id"] or saved["after"] != item["after"]:
                raise ValueError("RAM alert verification failed. Transaction rolled back.")
    return dict(receipts=receipts,fingerprint=fingerprint) if "changes" in plan else saved


def save_alerts(db,plan,fingerprint,now):
    changes = plan.get("changes",[plan])
    receipts = []
    for item in changes:
        key = fingerprint
        if "changes" in plan:
            item = dict(item,batch=fingerprint,batchSize=len(changes),expires=plan["expires"])
            key = sign({"batch":fingerprint,"target":item["target"]})
        outcome = "Saved" if item["after"] else "Disabled"
        change = db.execute("""INSERT INTO control_changes(target,approved,finished,fingerprint,plan,actor,outcome)
            VALUES(?,?,?,?,?,?,?)""",(item["target"],now,now,key,json.dumps(item),os.getlogin(),outcome)).lastrowid
        receipts.append(dict(id=change,target=item["target"],outcome=outcome,fingerprint=fingerprint))
    return receipts


def service_watches(db):
    return {"service:"+target[6:]:version for target,version in db.execute("""
        SELECT target,id FROM control_changes WHERE outcome='Saved' AND id IN (
            SELECT max(id) FROM control_changes WHERE target LIKE 'watch/%' GROUP BY target)""")}


def watch_change(db,draft,nodes):
    target,enabled = draft.get("target"),draft.get("enabled")
    if (draft.keys()!={"target","enabled"} or type(enabled) is not bool or not isinstance(target,str)
            or not re.fullmatch(r"watch/[^/\\\x00-\x1f]{1,256}",target)):
        raise ValueError("Select a Windows service and an alert state.")
    name = target[6:]
    node = nodes.get("service:"+name,{})
    if enabled and (node.get("kind")!="service" or node.get("name")!=name):
        raise ValueError("Choose a service from a current Windows scan.")
    last = latest(db,target)
    before = "On" if last and last[2]=="Saved" else None
    if bool(before)==enabled:
        raise ValueError("Service alert already matches. Refresh Inventory.")
    return dict(scope="watch",target=target,name=name,version=last[0] if last else 0,
                before=before,after="On" if enabled else None)


def watch_preview(db,draft,nodes):
    if "changes" in draft:
        items = draft["changes"]
        if (draft.keys()!={"changes"} or not isinstance(items,list) or not 2<=len(items)<=16 or
                not all(isinstance(item,dict) for item in items)):
            raise ValueError("Choose 2–16 Windows services.")
        changes = [watch_change(db,item,nodes) for item in items]
        if len({item["name"].casefold() for item in changes})!=len(changes):
            raise ValueError("Choose each service once.")
        plan = dict(scope="watch",changes=changes)
    else:
        plan = watch_change(db,draft,nodes)
    plan["expires"] = int(time.time())+300
    return dict(plan=plan,fingerprint=sign({"watch":plan}))


def watch_apply(db,approval,nodes):
    plan,fingerprint = approval.get("plan"),approval.get("fingerprint")
    if not isinstance(plan,dict) or fingerprint!=sign({"watch":plan}) or plan["expires"]<=time.time():
        raise ValueError("Invalid or expired service alert approval.")
    with db:
        db.execute("BEGIN IMMEDIATE")
        items = plan.get("changes",[plan])
        drafts = [dict(target=c["target"],enabled=bool(c["after"])) for c in items]
        checked = watch_preview(db,dict(changes=drafts) if "changes" in plan else drafts[0],nodes)["plan"]
        if dict(checked,expires=plan["expires"])!=plan or plan["expires"]<=time.time():
            raise ValueError("Service alert changed. Preview again.")
        receipts = save_alerts(db,plan,fingerprint,time.time())
        saved = service_watches(db)
        for item,receipt in zip(items,receipts):
            if saved.get("service:"+item["name"])!=(receipt["id"] if item["after"] else None):
                raise ValueError("Service alert readback failed.")
    return dict(receipts=receipts,fingerprint=fingerprint) if "changes" in plan else receipts[0]


def latency_rules(db):
    rules = {}
    for version,approved,body in db.execute("""SELECT id,approved,plan FROM control_changes WHERE id IN (
            SELECT max(id) FROM control_changes WHERE target LIKE 'latency/%' GROUP BY target)"""):
        plan = json.loads(body)
        rules[plan["uid"]] = dict(version=version,approved=approved,name=plan["name"],after=plan["after"])
    return rules


def latency_change(draft, nodes, rules, grouped):
    uid = draft.get("uid")
    if not isinstance(uid,str) or not re.fullmatch(r"monitor:[0-9]+",uid):
        raise ValueError("Choose a Kuma monitor.")
    current = rules.get(uid,dict(version=0,after=None))
    if type(draft.get("version")) is not int or current["version"]!=draft["version"]:
        raise ValueError("Latency rule changed. Refresh the monitor.")
    ms,required = draft.get("milliseconds"),draft.get("required")
    if type(ms) is not int or not 0<=ms<=60000 or type(required) is not int or not 1<=required<=10:
        raise ValueError("Choose 0–60000 ms and 1–10 readings.")
    node = nodes.get(uid,{})
    key = node.get("latencyKey")
    if ms and (not key or draft.get("binding")!=key or node.get("state")!="up"
               or type(node.get("pingMs")) not in (float,int) or not 0<=node["pingMs"]<float("inf")):
        raise ValueError("Choose a current HTTP or port monitor with a verified target and latency.")
    after = dict(milliseconds=ms,required=required,binding=key) if ms else None
    if current["after"]==after:
        raise ValueError("No change to preview.")
    if grouped and after and current["after"] and current["after"]["binding"]!=key:
        raise ValueError("Monitor changed. Review its latency rule separately.")
    return dict(scope="latency",target="latency/"+uid,uid=uid,name=node["name"] if ms else current["name"],
                before=current["after"],after=after,version=current["version"])


def latency_preview(db, draft, nodes):
    rules = latency_rules(db)
    if "changes" in draft:
        items = draft["changes"]
        if (draft.keys()!={"changes"} or not isinstance(items,list) or not 2<=len(items)<=50 or
                not all(isinstance(item,dict) for item in items)):
            raise ValueError("Choose 2–50 monitors.")
        changes = [latency_change(item,nodes,rules,True) for item in items]
        if len({item["uid"] for item in changes})!=len(changes):
            raise ValueError("Choose each monitor once.")
        plan = dict(scope="latency",changes=changes)
    else:
        plan = latency_change(draft,nodes,rules,False)
    plan["expires"] = int(time.time())+300
    return dict(plan=plan,fingerprint=sign({"latency":plan}))


def latency_apply(db, approval, nodes):
    plan,fingerprint = approval.get("plan"),approval.get("fingerprint")
    if not isinstance(plan,dict) or fingerprint!=sign({"latency":plan}) or plan["expires"]<=time.time():
        raise ValueError("Invalid or expired latency approval.")
    grouped = "changes" in plan
    changes = plan.get("changes",[plan])
    drafts = [dict(uid=item["uid"],version=item["version"],**(item["after"] or dict(milliseconds=0,required=1)))
              for item in changes]
    with db:
        db.execute("BEGIN IMMEDIATE")
        checked = latency_preview(db,dict(changes=drafts) if grouped else drafts[0],nodes)["plan"]
        now = time.time()
        if dict(checked,expires=plan["expires"])!=plan or plan["expires"]<=now:
            raise ValueError("Latency rule changed. Preview again.")
        receipts = save_alerts(db,plan,fingerprint,now)
        saved = latency_rules(db)
        for item,receipt in zip(changes,receipts):
            rule = saved[item["uid"]]
            if rule["version"]!=receipt["id"] or rule["after"]!=item["after"]:
                raise ValueError("Latency rule readback failed.")
    return dict(receipts=receipts,fingerprint=fingerprint) if grouped else receipts[0]


def receipts(db, target=None, receipt_id=None):
    changes = db.execute("""SELECT id,CASE WHEN target LIKE 'ram/%' THEN 'ram/'||json_extract(plan,'$.name')||'/'||substr(target,15,12)
                            ELSE target END,approved,finished,coalesce(json_extract(plan,'$.batch'),fingerprint),actor,outcome,
                                   json_extract(plan,'$.before'),json_extract(plan,'$.after'),json_extract(plan,'$.tracking'),
                                   CASE WHEN id=(SELECT max(id) FROM control_changes WHERE target=c.target AND outcome!='Tested and restored') THEN
                                       CASE WHEN target LIKE 'deploy/%' AND outcome='Verified' THEN 'deploy'
                                            WHEN target LIKE 'restart/%' AND outcome='Verified' THEN 'restart'
                                            WHEN target LIKE 'memory/%' AND outcome='Verified' THEN 'memory'
                                            WHEN target LIKE 'config/%' AND outcome='Verified' THEN 'config'
                                            WHEN target LIKE 'compose/%' AND outcome IN ('Staged','Cleared') THEN 'compose'
                                            WHEN target='assistant' AND outcome='Verified' THEN 'assistant'
                                            WHEN target LIKE 'latency/%' AND outcome IN ('Saved','Disabled') THEN 'latency'
                                            WHEN target LIKE 'watch/%' AND outcome IN ('Saved','Disabled') THEN 'watch'
                                            WHEN target='user/PATH' AND outcome='Verified' THEN 'path'
                                            WHEN target LIKE 'ram/%' AND outcome IN ('Saved','Disabled') THEN 'ram'
                                            WHEN outcome='Verified' AND json_extract(plan,'$.action')='set' THEN
                                                CASE json_extract(plan,'$.scope')
                                                    WHEN 'user' THEN 'windows' WHEN 'machine' THEN 'windows'
                                                    WHEN 'startup' THEN 'startup'
                                                    WHEN 'winget' THEN 'winget'
                                                    WHEN 'guard' THEN 'guard'
                                                    WHEN 'vhdx' THEN 'vhdx'
                                                    WHEN 'wsl' THEN 'wsl'
                                                    WHEN 'taskage' THEN 'taskage'
                                                    WHEN 'dns' THEN 'dns'
                                                    WHEN 'media' THEN CASE WHEN json_extract(plan,'$.instance') IS NOT NULL THEN 'media' END
                                                END
                                       END
                                   END, c.target,
                                   CASE WHEN target LIKE 'latency/%' THEN json_extract(plan,'$.name') END,
                                   json_extract(plan,'$.batchSize'),CASE WHEN target='policy/updates' THEN json_object('approval',json_extract(plan,'$.approval')) END,
                                   CASE WHEN target='user/PATH' AND json_extract(plan,'$.missingEntry')
                                        THEN json_extract(plan,'$.positions[0].position') END,
                                   json_extract(plan,'$.moveFrom'),json_extract(plan,'$.moveTo'),json_extract(plan,'$.folderPosition')
                            FROM control_changes c
                            WHERE (:target IS NULL OR c.target=:target) AND (:receipt IS NULL OR c.id=:receipt)
                            UNION ALL
                            SELECT revision,'Monitoring',approved,approved,fingerprint,actor,'Saved',previous,desired,NULL,
                                   CASE WHEN revision=(SELECT max(revision) FROM current_revisions) THEN 'settings' END,'monitoring',NULL,NULL,source,NULL,NULL,NULL,NULL
                            FROM current_revisions LEFT JOIN archive_restores USING(revision)
                            WHERE (:target IS NULL OR :target='monitoring') AND (:receipt IS NULL OR revision=:receipt)
                            ORDER BY approved DESC,id DESC LIMIT 50""",dict(target=target,receipt=receipt_id))
    return [dict(id=i, target=t, targetKey=key, approved=a, finished=f, fingerprint=h, actor=u, outcome=o,restore=route,
                 tracking=json.loads(tracking) if tracking else None,monitorName=monitor,batchSize=size,
                 before=json.loads(old) if old and (t in ("Monitoring","assistant","user/PATH","wsl/resources","policy/updates") or t.startswith(("memory/","media/","compose/","config/","deploy/","environment/","ram/","latency/","ollama/","taskage/"))) else old,
                 after=json.loads(new) if new and (t in ("Monitoring","assistant","user/PATH","wsl/resources","policy/updates") or t.startswith(("memory/","media/","compose/","config/","deploy/","environment/","ram/","latency/","ollama/","taskage/"))) else new)
            | ({"recover":True} if t.startswith("config/") and o=="Recovery required" and latest(db,key)[0]==i else {})
            | (json.loads(source) if source and t=="policy/updates" else {"archive":json.loads(source)} if source else {})
            | ({"missingPosition":position} if position else {})
            | ({"moveFrom":start,"moveTo":end} if start else {})
            | ({"folderPosition":folder} if folder else {})
            for i,t,a,f,h,u,o,old,new,tracking,route,key,monitor,size,source,position,start,end,folder in changes]


def registry(db, include_session=False):
    comparison = {}
    effective = fresh_environment(comparison=comparison) if include_session else fresh_environment()
    rows = []
    for key, (label, choices) in KEYS.items():
        state = observe(key, effective)
        origin = environment_source(state)
        expected = state["user"] if state["user"] is not None else state["machine"]
        if UNKNOWN in (state["user"],state["machine"],state["effective"]) or state["effective"] != expected:
            origin = "Unverified"
        for scope in SCOPES:
            if scope == "machine" and key not in MACHINE_KEYS:
                continue
            target = scope + "/" + key
            previous = latest(db, target)
            managed = tracked_plan(db,target)
            row = dict(target=target, key=key, label=label, choices=choices, scope=scope, effectiveSource=origin,
                       version=previous[0] if previous else 0, **state)
            if managed:
                row.update(desired=managed["after"], drift=managed["after"] != state[scope])
            if previous:
                row["outcome"] = previous[2]
                if previous[2] == "Verified":
                    row["restore"] = json.loads(previous[1])["before"]
            rows.append(row)
    report = dict(rows=rows, observed=time.time())
    if include_session:
        report["collectorComparison"] = comparison
        for key in os.environ:
            if key not in effective and re.fullmatch(r"[\w().-]{1,128}",key):
                comparison[key] = "Collector only"
        report["session"] = {k:v for k,v in effective.items() if k not in KEYS and v in ("Present","Empty")}
    return report


def override_scopes(key):
    if key not in EMPTY_OVERRIDE_KEYS:
        raise ValueError("Unsupported environment variable.")
    result = {}
    for scope in SCOPES:
        try:
            with winreg.OpenKey(*SCOPES[scope]) as handle:
                value,kind = winreg.QueryValueEx(handle,key)
            result[scope] = "Empty" if kind==winreg.REG_SZ and value=="" else "Present"
        except FileNotFoundError:
            result[scope] = "Absent"
    return result


def empty_override_plan(db,target,prior=None):
    key = target.removeprefix("user/")
    source = override_scopes(key)
    last = latest(db,target)
    check_recovery(last,"set")
    before = source["user"]
    if source["machine"]=="Present" or key in fresh_environment():
        raise ValueError("A machine or session value could become active. Refresh the scope comparison.")
    if prior:
        if prior["source"]["machine"]!=source["machine"] or prior["after"]!=before:
            raise ValueError("Environment settings changed since the receipt.")
    elif before!="Empty":
        raise ValueError("No empty user override.")
    plan = dict(target=target,scope="user",key=key,action="set",version=last[0] if last else 0,
                emptyOverride=True,before=before,after="Absent" if before=="Empty" else "Empty",
                source=source,effectiveBefore="Absent",effective="Absent",originBefore="Unset",originAfter="Unset",
                path=r"HKCU\Environment",expires=int(time.time())+300,nonce=secrets.token_hex(12))
    return plan


def empty_override_preview(db,targets,members=None):
    if (not isinstance(targets,list) or not 1<=len(targets)<=len(EMPTY_OVERRIDE_KEYS)
            or any(not isinstance(t,str) or not t.startswith("user/") for t in targets)
            or len(set(targets))!=len(targets)):
        raise ValueError("Select distinct empty user overrides.")
    plans = []
    for i,target in enumerate(targets):
        prior = members[i][1] if members else None
        item = empty_override_plan(db,target,prior)
        if members and (not prior.get("emptyOverride") or item["version"]!=members[i][0]):
            raise ValueError("An environment receipt changed. Review History.")
        plans.append(item)
    plan = plans[0] if len(plans)==1 else dict(changes=plans,scope="user",action="set",expires=plans[0]["expires"])
    return dict(plan=plan,fingerprint=sign({"windows":plan}))


def preview(db, draft):
    if set(draft)=={"target","removeEmpty"} and draft["removeEmpty"] is True and str(draft["target"]).startswith("user/"):
        return empty_override_preview(db,[draft["target"]])
    if set(draft)=={"removeEmpty"}:
        return empty_override_preview(db,draft["removeEmpty"])
    trial = draft.get("testAndRestore",False)
    if type(trial) is not bool or trial and draft.get("target")=="user/PATH":
        raise ValueError("Test and restore requires one user preference.")
    if draft.get("target")=="user/PATH":
        return path_preview(db,draft)
    rows = registry(db)["rows"]
    if "changes" in draft:
        items = draft["changes"]
        if (not isinstance(items,list) or not 1 <= len(items) <= len(KEYS) or
                any(not isinstance(d,dict) or d.get("action")!="set" or not isinstance(d.get("target"),str)
                    or not d["target"].startswith("user/") for d in items) or
                len({d["target"] for d in items}) != len(items)):
            raise ValueError("Choose distinct user preferences only.")
        plans = [preference_plan(db,d,rows) for d in items]
        plan = plans[0] if len(plans)==1 else dict(changes=plans,scope="user",action="set",expires=plans[0]["expires"])
    else:
        plan = preference_plan(db,draft,rows)
    if trial:
        if plan["scope"]!="user" or plan["action"]!="set" or "changes" in plan:
            raise ValueError("Test and restore requires one user preference.")
        plan["testAndRestore"] = True
    if plan["scope"] == "machine" and plan["action"] == "set" and not machine_ready():
        plan["previewOnly"] = True
        return dict(plan=plan)
    return dict(plan=plan, fingerprint=sign({"windows": plan}))


def python_flag(key,value):
    # -S skips site hooks. Only pass the one validated setting, never the caller's Python search path.
    env = {"SystemRoot":os.environ["SystemRoot"]}
    if value is not None:
        env[key] = value
    command = "import sys;print(int("+PYTHON_FLAGS[key]+"))"
    try:
        result = subprocess.run([str(Path(sys.executable).with_name("python.exe")),"-S","-c",command],
            cwd=sys.base_prefix,env=env,stdin=subprocess.DEVNULL,capture_output=True,timeout=3,
            creationflags=subprocess.CREATE_NO_WINDOW,check=True)
    except (OSError,subprocess.SubprocessError) as exc:
        raise ValueError("Could not check Python startup for "+key) from exc
    flag = result.stdout.strip()
    if flag not in (b"0",b"1") or value is not None and flag.decode()!=value:
        raise ValueError("Python startup did not confirm "+key)
    return "On" if flag==b"1" else "Off"


def preference_plan(db, draft, rows):
    target = draft.get("target")
    row = next((r for r in rows if r["target"] == target), None)
    if not row or type(draft.get("version")) is not int or draft["version"] != row["version"]:
        raise ValueError("Unknown or outdated preference. Refresh settings.")
    key, scope = row["key"], row["scope"]
    action = draft.get("action")
    if action not in ("set", "adopt", "external"):
        raise ValueError("Select a supported action")
    last = latest(db,target)
    check_recovery(last, action)
    before = row[scope]
    if UNKNOWN in (row["user"], row["machine"], row["effective"]):
        raise ValueError("Unsupported registry value. This preference is read-only.")
    if draft.get("observed") != before or "observed" not in draft:
        raise ValueError("Preference changed. Refresh before previewing.")
    after = before
    if action == "set":
        if "value" not in draft or safe_value(key, draft["value"]) == UNKNOWN:
            raise ValueError("Unsupported value")
        after = draft["value"]
        if before == after:
            raise ValueError("No change to preview")
    values = {s: row[s] for s in SCOPES}
    expected = {**values, scope: after}
    effective = expected["user"] if expected["user"] is not None else expected["machine"]
    if row["effective"] != (values["user"] if values["user"] is not None else values["machine"]):
        raise ValueError("Windows reports another override. Reconcile it outside the app first.")
    plan = dict(target=target, scope=scope, key=key, action=action, version=row["version"],
                before=before, after=after, source=values, effective=effective,
                effectiveBefore=row["effective"], originBefore=row["effectiveSource"], originAfter=environment_source(expected),
                path=("HKCU" if scope == "user" else "HKLM") + "\\" + SCOPES[scope][1],
                expires=int(time.time())+300, nonce=secrets.token_hex(12))
    if action=="set" and key in PYTHON_FLAGS:
        plan["pythonStartup"] = dict(version=sys.version.split()[0],before=python_flag(key,row["effective"]),
                                     after=python_flag(key,effective))
    review_tracking(db,plan,last)
    return plan


def write_user(key, value, kind=winreg.REG_SZ):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as handle:
        if value is None:
            winreg.DeleteValue(handle, key)
        else:
            winreg.SetValueEx(handle, key, 0, kind, value)


def startup_state(everything=False,*,search=False):
    try:
        result = subprocess.run([PS, "-NoProfile", "-NonInteractive", "-File",
                                 str(Path(__file__).with_name("WindowsBroker.ps1")), "-Startup", *(["-Search"] if search else ["-Everything"] if everything else [])],
                                encoding="utf8", timeout=12, capture_output=True, check=True,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        raise ValueError("Windows startup inspection failed. Refresh settings.") from None


def machine_ready():
    try:
        return startup_state()["broker"]
    except ValueError:
        return False


def maintenance_schedules():
    try:
        result = subprocess.run([PS, "-NoProfile", "-NonInteractive", "-File",
                                 str(Path(__file__).with_name("WindowsBroker.ps1")), "-Client"],
                                input="schedules", encoding="utf8", timeout=8, capture_output=True,
                                check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        data = json.loads(result.stdout)
        if (not isinstance(data,dict) or data.get("expected") not in (7,10) or not isinstance(data.get("rows"),list)
                or len(data["rows"]) > data["expected"] or type(data.get("observed")) is not int):
            raise ValueError
        return data
    except (OSError, subprocess.SubprocessError, ValueError):
        raise ValueError("Schedule read unavailable. Check the installed administrator broker.") from None


def startup_broker(state, key):
    if key=="wudLater":
        return state["broker"] and state.get("wudBroker",False)
    return state["broker"] and (key != "jellyfinDelay" or state.get("serviceBroker",False))


def startup_registry(db, state=None):
    if state is None:
        state = startup_state()
    for item in state["rows"]:
        target = "startup/" + item["key"]
        last = latest(db, target)
        item.update(target=target, version=last[0] if last else 0,
                    setting="laterSchedule" if item["key"]=="wudLater" else "delayed" if item["key"]=="jellyfinDelay" else "enabled",
                    brokerReady=startup_broker(state,item["key"]))
        if last:
            item["outcome"] = last[2]
        if item.get("unavailable"):
            continue
        if item["key"]=="wudLater" and not item.get("nextMatches"):
            item["idle"] = False
        saved = tracked_plan(db,target)
        if saved:
            item.update(desired=saved["after"], drift=saved["after"] != item["enabled"],
                        sourceChanged=saved["binding"] != item["binding"])
            if last[2] == "Verified" and not item["sourceChanged"]:
                item["restore"] = saved["before"]
    return state


def startup_preview(db, draft, state=None):
    row = next((r for r in startup_registry(db,state)["rows"] if r["target"] == draft.get("target")), None)
    if (not row or row.get("unavailable") or row["binding"] != draft.get("binding")
            or type(draft.get("version")) is not int or row["version"] != draft["version"]
            or draft.get("observed") is not row["enabled"]):
        raise ValueError("Startup setting or program changed. Refresh before previewing.")
    action = draft.get("action")
    if action not in ("set", "adopt", "external"):
        raise ValueError("Unsupported startup action")
    last = latest(db,row["target"])
    check_recovery(last, action)
    before = row["enabled"]
    after = draft.get("value") if action == "set" else before
    if action == "set" and (type(after) is not bool or before == after or not row["idle"]):
        raise ValueError("Choose a different value for an idle task or stable service.")
    plan = {k: row[k] for k in ("target","version","key","name","setting","binding","path","publisher","delay")}
    if row["key"]=="wudLater":
        plan["times"] = {"early":["07:12","19:12"],"late":["10:32:30","22:32:30"],"offset":"+03:00"}
    if action == "set" and not row["brokerReady"]:
        plan["previewOnly"] = True
        if row.get("requiresRunner27"):
            plan["requiresRunner27"] = True
        if row.get("requiresRelayProbe"):
            plan["requiresRelayProbe"] = True
        if row.get("requiresGuard"):
            plan["requiresGuard"] = True
        if row.get("requiresRpPolicy"):
            plan["requiresRpPolicy"] = True
    plan.update(scope="startup", action=action, before=before, after=after,
                expires=int(time.time())+300, nonce=secrets.token_hex(12))
    review_tracking(db,plan,last,row.get("sourceChanged",False))
    if plan.get("previewOnly"):
        return dict(plan=plan)
    return dict(plan=plan, fingerprint=sign({"windows":plan}))


class BrokerUncertain(ValueError):
    pass


def write_machine(plan, fingerprint):
    payload = {k: plan[k] for k in ("key", "before", "after", "expires")}
    # A Windows confirmation can outlive its dialog timeout. Reject late acceptance before the pipe closes.
    payload["expires"] = min(payload["expires"], int(time.time()) + 60)
    if plan["scope"] in ("startup","service"):
        payload["binding"] = plan["binding"]
    if plan["scope"]=="service":
        payload["checked"] = plan["checked"]
    payload["fingerprint"] = fingerprint
    try:
        result = subprocess.run([PS, "-NoProfile", "-NonInteractive",
                                 "-File", str(Path(__file__).with_name("WindowsBroker.ps1")), "-Client"],
                                input=json.dumps(payload), text=True, timeout=100, capture_output=True,
                                creationflags=subprocess.CREATE_NO_WINDOW, check=True)
    except subprocess.TimeoutExpired:
        raise BrokerUncertain("Broker verification timed out") from None
    except (OSError, subprocess.SubprocessError):
        raise ValueError("Windows broker unavailable or timed out. Check the receipt and refresh.") from None
    if plan["scope"]=="service" and result.stdout.strip() in ("Rejected","Stale","Declined","Replay"):
        return False
    if result.stdout.strip() == "Recovery required":
        raise BrokerUncertain("Check the administrator journal")
    if result.stdout.strip() != "Verified":
        raise ValueError("Machine change declined or not verified. Check the local broker.")


def verify(plan, value, require_broker=False):
    key, scope = plan["key"], plan["scope"]
    if plan.get("emptyOverride"):
        return override_scopes(key)==dict(plan["source"],user=value) and key not in fresh_environment()
    if scope=="path":
        machine,user,storage = path_values()
        return (path_identity(machine)==plan["machine"] and path_identity(user,storage)==value and
                fresh_environment(path_only=True)==machine+";"+user)
    if scope == "startup":
        state = startup_state()
        if require_broker and plan["action"] == "set" and not startup_broker(state,key):
            raise ValueError("Start the reviewed administrator broker and refresh Startup.")
        return any(not row.get("unavailable") and row["key"] == key and row.get("binding") == plan["binding"] and row["enabled"] is value
                   and (row["idle"] and (key!="wudLater" or row.get("nextMatches")) or plan["action"] != "set") for row in state["rows"])
    expected = {**plan["source"], scope: value}
    state = observe(key, fresh_environment())
    effective = expected["user"] if expected["user"] is not None else expected["machine"]
    if any(state[s] != expected[s] for s in SCOPES) or state["effective"] != effective:
        return False
    if key in PYTHON_FLAGS and plan["action"]=="set":
        check = plan.get("pythonStartup",{})
        phase = "before" if value==plan["before"] else "after"
        return check.get("version")==sys.version.split()[0] and python_flag(key,effective)==check.get(phase)
    return True


def finish(db, change_id, outcome):
    with db:
        db.execute("UPDATE control_changes SET outcome=?,finished=? WHERE id=?", (outcome,time.time(),change_id))


def apply_user(db, plan, fingerprint):
    items = plan.get("changes",[plan])
    path_edit = plan["scope"]=="path"
    sealed = None
    if path_edit:
        machine,user,storage = path_values()
        if "moveFrom" in plan:
            revised,tools = move_path(user,plan["moveFrom"],plan["moveTo"])
            if tools!=plan["userTools"]:
                raise ValueError("Tool precedence changed. Review PATH again.")
        elif "appendEntry" in plan:
            folder = json.loads(protect_token(plan["appendEntry"],decrypt=True))
            if not plain_folder(folder) or path_folder(folder)!="Folder" or folder_tools(folder)!=plan["folderTools"]:
                raise ValueError("Folder or tools changed. Review PATH again.")
            revised = user+";"+folder
        elif plan.get("missingEntry") or "folderPosition" in plan:
            position = plan["positions"][0]["position"]
            prior = None
            if plan["restoreEntries"]:
                last = latest(db,plan["target"])
                if not last or last[0]!=plan["version"] or last[2]!="Verified":
                    raise ValueError("PATH receipt changed. Review again.")
                prior = json.loads(last[1])
            existing = "folderPosition" in plan
            revised,folder = removed_entry(user,plan["positions"],prior,existing,storage)
            if existing and folder_tools(folder)!=plan["folderTools"]:
                raise ValueError("Folder tools changed. Review PATH again.")
            if prior is None:
                payload = json.dumps(dict(nonce=plan["nonce"],position=position,folder=folder))
                sealed = protect_token(payload)
                if not sealed or protect_token(sealed,decrypt=True)!=payload:
                    raise ValueError("Could not protect the PATH rollback.")
        else:
            revised = edit_path(user,plan["positions"],plan["restoreEntries"])
        if (path_identity(machine)!=plan["machine"] or path_identity(user,storage)!=plan["before"]
                or path_identity(revised,storage)!=plan["after"]):
            raise ValueError("PATH changed. Review again.")
    receipts = []
    with db:
        db.execute("BEGIN IMMEDIATE")
        if plan.get("testAndRestore") and db.execute("SELECT 1 FROM control_changes WHERE fingerprint=?",(fingerprint,)).fetchone():
            raise ValueError("Test already submitted. Review History.")
        for item in items:
            last = latest(db,item["target"])
            if (last[0] if last else 0) != item["version"] or plan["expires"] <= time.time():
                raise ValueError("Stale or expired approval")
            if not verify(item,item["before"]):
                raise ValueError("Source or effective value changed since preview")
            saved, key = item, fingerprint
            if sealed:
                saved = dict(item,sealedEntry=sealed)
            if len(items)>1:
                saved = dict(item,batch=fingerprint,batchSize=len(items))
                key = sign({"batch":fingerprint,"target":item["target"]})
            change = db.execute("""INSERT INTO control_changes(target,approved,fingerprint,plan,actor,outcome)
                VALUES(?,?,?,?,?,'Pending')""",(item["target"],time.time(),key,json.dumps(saved),os.getlogin())).lastrowid
            if latest(db,item["target"]) != (change,json.dumps(saved),"Pending"):
                raise ValueError("Windows rollback record could not be verified")
            receipts.append(dict(id=change,target=item["target"],fingerprint=fingerprint,outcome="Pending"))
    written = set()
    error = None
    try:
        for item in items:
            if plan["expires"] <= time.time() or not verify(item,item["before"]):
                raise ValueError("Approval expired or source changed before write")
            if path_edit and "folderPosition" in item and path_folder(folder)!="Folder":
                raise ValueError("The selected folder is no longer available.")
            if path_edit and item.get("missingEntry") and path_folder(folder)!="Missing":
                raise ValueError("Folder is no longer confirmed missing. Refresh PATH.")
            value = revised if path_edit else item["after"]
            if item.get("emptyOverride"):
                value = "" if item["after"]=="Empty" else None
            if path_edit:
                write_user(item["key"],value+storage[1],storage[0])
            else:
                write_user(item["key"],value)
            written.add(item["key"])
            if not verify(item,item["after"]):
                raise ValueError("Windows did not verify the new setting")
        if len(items)>1 and not all(verify(i,i["after"]) for i in items):
            raise ValueError("A preference changed during verification")
        if plan.get("testAndRestore"):
            if stored("user",plan["key"])!=plan["after"]:
                raise ValueError("Windows preference changed during the test")
            write_user(plan["key"],plan["before"])
            written.clear()
            if not verify(plan,plan["before"]):
                raise ValueError("Windows did not verify the restored setting")
        for receipt in receipts:
            receipt["outcome"] = "Tested and restored" if plan.get("testAndRestore") else "Verified"
    except (ValueError,OSError) as exc:
        error = str(exc) if isinstance(exc,ValueError) else "Windows registry operation failed"
        for item,receipt in reversed(list(zip(items,receipts))):
            receipt["outcome"] = "Recovery required"
            try:
                key = item["key"]
                if (path_edit and key in written and path_values()==(machine,revised,storage)
                        and (not item.get("missingEntry") or item["restoreEntries"] or path_folder(folder)=="Missing")
                        and ("folderPosition" not in item or item["restoreEntries"] or path_folder(folder)=="Folder")):
                    write_user(key,user+storage[1],storage[0])
                elif item.get("emptyOverride"):
                    if key in written and override_scopes(key)==dict(item["source"],user=item["after"]):
                        write_user(key,"" if item["before"]=="Empty" else None)
                elif not path_edit and key in written and stored("user",key)==item["after"]:
                    write_user(key,item["before"])
                if verify(item,item["before"]):
                    receipt["outcome"] = "Rolled back" if key in written else "Unchanged"
            except (ValueError,OSError):
                pass
    with db:
        db.executemany("UPDATE control_changes SET outcome=?,finished=? WHERE id=?",
                       [(r["outcome"],time.time(),r["id"]) for r in receipts])
        if any(db.execute("SELECT outcome FROM control_changes WHERE id=?",(r["id"],)).fetchone()!=(r["outcome"],) for r in receipts):
            raise ValueError("Windows receipts could not be verified. Check History before proceeding.")
    if error:
        summary = ", ".join(f"#{r['id']} {r['outcome']}" for r in receipts)
        raise ValueError(f"{error}. History · {summary}")
    return dict(receipts=receipts,fingerprint=fingerprint) if len(items)>1 else receipts[0]


def apply(db, request):
    plan, fingerprint = request.get("plan"), request.get("fingerprint")
    if isinstance(plan,dict) and plan.get("previewOnly"):
        raise ValueError("Preview only. Start the matching administrator broker and preview again.")
    if not isinstance(plan, dict) or not isinstance(fingerprint, str) or fingerprint != sign({"windows": plan}):
        raise ValueError("Invalid change approval")
    if not LOCK.acquire(blocking=False):
        raise ValueError("Another Windows preference is being verified")
    try:
        scope = plan["scope"]
        if scope in ("user","path") and plan["action"] == "set":
            return apply_user(db,plan,fingerprint)
        if scope == "machine" and plan["action"] == "set" and not machine_ready():
            raise ValueError("Start the administrator broker and preview the machine preference again.")
        if scope == "startup" and not verify(plan, plan["before"], require_broker=True):
            raise ValueError("Startup setting or application changed since preview")
        with db:
            db.execute("BEGIN IMMEDIATE")
            last = latest(db, plan["target"])
            if (last[0] if last else 0) != plan["version"] or plan["expires"] <= time.time():
                raise ValueError("Stale or expired approval")
            if scope != "startup" and not verify(plan, plan["before"]):
                raise ValueError("Source or effective value changed since preview")
            change = db.execute("""INSERT INTO control_changes(target,approved,fingerprint,plan,actor,outcome)
                VALUES(?,?,?,?,?,'Pending')""", (plan["target"], time.time(), fingerprint, json.dumps(plan),
                os.getlogin())).lastrowid
            if plan["action"] != "set":
                outcome = apply_tracking(db,plan,change)
                return dict(outcome=outcome,id=change,fingerprint=fingerprint)
        if plan["action"] == "set":
            outcome = "Recovery required"
            wrote = False
            try:
                if scope != "startup" and not verify(plan, plan["before"]):
                    raise ValueError("Source changed before write")
                write_machine(plan, fingerprint)
                wrote = True
                if not verify(plan, plan["after"]):
                    raise ValueError("Windows did not verify the new setting")
                outcome = "Verified"
            except (ValueError, OSError) as exc:
                try:
                    if not isinstance(exc, BrokerUncertain) and verify(plan, plan["before"]):
                        outcome = "Rolled back" if wrote else "Unchanged"
                except (ValueError, OSError):
                    pass
                finish(db, change, outcome)
                reason = str(exc) if isinstance(exc, ValueError) else "Windows registry operation failed"
                raise ValueError(f"{reason}. Receipt {change} · {outcome}") from None
        finish(db, change, outcome)
        return dict(outcome=outcome, id=change, fingerprint=fingerprint)
    finally:
        LOCK.release()
