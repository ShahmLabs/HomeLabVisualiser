using System;
using System.Collections;
using System.Collections.Generic;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Obj = System.Collections.Generic.Dictionary<string,object>;

[assembly: System.Reflection.AssemblyTitle("HomeLab Visualiser (HLV)")]
[assembly: System.Reflection.AssemblyProduct("HomeLab Visualiser")]

static class Json {
    public static object Get(this Obj o, string key) {
        object value;
        return o != null && o.TryGetValue(key, out value) ? value : null;
    }
    public static string Str(this Obj o, string key, string fallback = "") {
        return Convert.ToString(o.Get(key) ?? fallback, CultureInfo.InvariantCulture);
    }
    public static double Num(this Obj o, string key) { return Convert.ToDouble(o.Get(key) ?? 0); }
    public static Obj Map(this Obj o, string key) { return o.Get(key) as Obj ?? new Obj(); }
    public static object[] Items(this Obj o, string key) { return o.Get(key) as object[] ?? new object[0]; }
    public static IEnumerable<Obj> Rows(this Obj o, string key) { return o.Items(key).OfType<Obj>(); }
    public static bool Yes(this Obj o, string key) { return true.Equals(o.Get(key)); }
    public static Obj Parse(string text) {
        return new JavaScriptSerializer { MaxJsonLength = 16777216 }.DeserializeObject(text) as Obj;
    }
    public static string Encode(object data) { return new JavaScriptSerializer().Serialize(data); }
}

partial class Dashboard : Form {
    sealed class Table : DataGridView {
        public Table() { DoubleBuffered=true; }
        static readonly Dictionary<string,string[]> states=new Dictionary<string,string[]> {
            {"Task",new[]{"Disabled","Queued","Ready","Running"}},
            {"Container",new[]{"Created","Restarting","Running","Removing","Paused","Exited","Dead"}},
            {"Monitor",new[]{"Up","Down","Pending","Maintenance","Disabled"}},
            {"Service",new[]{"Stopped","Start pending","Stop pending","Running","Continue pending","Pause pending","Paused"}}
        };
        public Func<int,ContextMenuStrip> RowMenu;
        public Func<int,string> Address;
        public Func<int,string> BaseFile;
        static readonly Regex AbsolutePath=new Regex(@"^(?:[a-zA-Z]:[\\/]|\\\\[a-zA-Z0-9][a-zA-Z0-9.-]*\\[^\\/:*?""<>|\x00-\x1f]+(?:\\|\z))[^""<>:|?*\x00-\x1f]*\z");
        string Target(int row,string value) {
            if(String.IsNullOrWhiteSpace(value) || value.Length>2048) return null;
            string target=value.Trim();
            if(target.StartsWith("https://",StringComparison.OrdinalIgnoreCase) || target.StartsWith("http://",StringComparison.OrdinalIgnoreCase)) {
                Uri url;
                return !target.Any(Char.IsWhiteSpace) && !target.Contains("\\") && Uri.TryCreate(target,UriKind.Absolute,out url) &&
                    url.UserInfo=="" && url.Host!="" ? url.AbsoluteUri : null;
            }
            if(target.StartsWith(".") && BaseFile!=null && Regex.IsMatch(target,@"^\.\.?[\\/]")) {
                string file=BaseFile(row);
                if(String.IsNullOrEmpty(file) || !AbsolutePath.IsMatch(file)) return null;
                try { target=Path.GetFullPath(Path.Combine(Path.GetDirectoryName(file),target)); }
                catch(ArgumentException) { return null; }
                catch(NotSupportedException) { return null; }
                catch(IOException) { return null; }
            }
            return AbsolutePath.IsMatch(target)?target:null;
        }

        protected override void OnCellFormatting(DataGridViewCellFormattingEventArgs e) {
            base.OnCellFormatting(e);
            if(e.RowIndex<0 || e.ColumnIndex<0) return;
            string column=Columns[e.ColumnIndex].HeaderText;
            if(!(Columns[e.ColumnIndex] is DataGridViewLinkColumn) && Target(e.RowIndex,e.Value as string)!=null) {
                e.CellStyle.ForeColor=e.CellStyle.SelectionForeColor=Blue;
                return;
            }
            if(column=="Value" && e.ColumnIndex==1 && Columns[0].Name=="Field")
                column=Convert.ToString(Rows[e.RowIndex].Cells[0].Value);
            string raw=(Convert.ToString(e.Value)??"").Trim();
            string[] allowed;
            if(VirtualMode && column=="State" && states.TryGetValue(Columns[0].HeaderText,out allowed) &&
                raw!="—" && raw!="" && raw!="Stale" && raw!="Unavailable") {
                string state=allowed.FirstOrDefault(item=>String.Equals(item,raw,StringComparison.OrdinalIgnoreCase) ||
                    String.Equals(item.Replace(" ",""),raw,StringComparison.OrdinalIgnoreCase));
                e.Value=state??"Unknown";
            }
            Color color=ValueColor(column,Convert.ToString(e.Value));
            if(!color.IsEmpty) e.CellStyle.ForeColor=color;
            e.CellStyle.SelectionForeColor=e.CellStyle.ForeColor;
        }

        public static Color ValueColor(string column,string text) {
            string value=(text??"").Trim().ToLowerInvariant();
            if(value=="—" || value=="not applicable") return Hint;
            if(column=="Change") {
                if(value.StartsWith("opened · ")) return Amber;
                if(value.StartsWith("acknowledged · ")) return Blue;
                if(value.StartsWith("recovered · ")) return Sea;
                if(value.StartsWith("counter reset · ") || value.StartsWith("evidence interrupted · ")) return Amber;
                if(value.StartsWith("closed after threshold change · ") || value.StartsWith("alert disabled · ") ||
                   value.StartsWith("expired · ") || value.StartsWith("disconnected · ") ||
                   value.StartsWith("evidence expired · ") || value.StartsWith("no longer observed · ") ||
                   value.StartsWith("skipped · recent scan · ")) return Hint;
                if(value.Contains(" (inferred)")) return Amber;
            }
            if(value=="" || value.Length>160) return Color.Empty;
            if(column=="Check" && (value=="http" || value=="port" || value=="dns" || value=="push" || value=="group")) return Blue;
            if(column=="Model" || column=="Draft") {
                if(value=="matches") return Sea;
                if(value=="differs" || value=="unverified" || value=="stale") return Amber;
                if(value=="hash only" || value=="no fields") return Hint;
                if(value=="inherit" || value=="no changes to mapped preferences") return Blue;
                if(column=="Draft" && value.StartsWith("changes ")) return Amber;
            }
            if(column=="File order") {
                switch(value) {
                    case "same files": return Sea;
                    case "reviewed migration": case "deployment map": case "photoprism options.yml": return Blue;
                    case "extra layers": case "map has additional layers": case "runtime file only": case "project only":
                    case "different": case "different file chain": case "external override": case "no map":
                    case "no verified deployment map": case "map inputs unverified": case "unverified": case "unknown": return Amber;
                }
            }
            if(column=="Evidence") {
                if(value=="file in use" || value=="check permissions" || value=="check lock file" || value=="not reported" ||
                   value=="file presence only" || value=="attempt history unavailable" || value=="container unavailable" ||
                   Regex.IsMatch(value,@"^[1-9]\d* (active|unresolved attempts?)$")) return Amber;
                if(value=="policy unavailable" || value=="project or service mismatch") return Amber;
                if(value=="opencode acceptance" || value=="local source") return Blue;
                if(value=="docker + map") return Sea;
                if(value=="docker label") return Blue;
                if(value=="docker only" || value=="map only" || value=="map unverified" || value=="labels unavailable") return Amber;
            }
            if(column=="Recovery") {
                if(value=="checked") return Sea;
                if(value=="no receipt") return Amber;
            }
            if(column=="Result" && value=="gate open") return Sea;
            if(column=="Result" && (value=="gate closed" || value=="marker present" || value=="sharing conflict" ||
                value=="not observed" || value=="ambiguous" || value=="removing" || value=="differs from v19 baseline" ||
                value=="baseline unavailable")) return Amber;
            if(column.StartsWith("Gate · ")) return value.StartsWith("gate open")?Sea:Amber;
            if(column=="Workload" && value.EndsWith("· idle / open")) return Sea;
            if(column=="Workload" && value.EndsWith("· busy, closed or unknown")) return Amber;
            if(column=="Model placement") return value=="stable"?Sea:Amber;
            if(column=="Model profile" || column=="Requested profile") return Blue;
            if(column=="Scheduled quick scan") return Amber;
            if(column=="Later quick scan") return Sea;
            if(column=="Memory pressure hold") return value=="off"?Hint:Amber;
            if(column=="Kuma maintenance") return value=="inactive"?Hint:Amber;
            if(column=="Training" && value=="reserved or unknown") return Amber;
            if(column=="Residency" && value=="unloaded") return Hint;
            if(column=="Task coverage") return value=="windows and broker scans"?Sea:Amber;
            if(column=="State" && (value=="not observed" || Regex.IsMatch(value,@"^\d+ instances$"))) return Amber;
            if(column=="Probe test") {
                string result=value.Split('·')[0].Trim();
                return result=="passed"?Sea:result=="failed"?ValueColor("Result","Failed"):Amber;
            }
            if(column=="Earlier hash match") return Blue;
            if(column=="Network · Map only" || column=="Network · Docker only" || column=="Map only" || column=="Docker only" ||
               column=="Unverified" || column=="Markers unknown") return Amber;
            if(column=="Update receipt" || column=="Running image" || column=="Recovery image" ||
               column=="Data archive" || column=="Archived database") {
                switch(value.Split('·')[0].Trim()) {
                    case "healthy": case "matches receipt": case "previous image matched": case "checksum matched":
                    case "in-memory restore passed": return Sea;
                    case "different image": case "checksum mismatch": case "integrity check failed":
                    case "foreign key violation": return ValueColor("Result","Failed");
                    case "healthy after rollback": case "unresolved": case "no receipt": case "unknown": case "tag missing":
                    case "unavailable": case "unverified": case "outside read budget": case "changed during check":
                    case "schema unverified": return Amber;
                }
            }
            if(column=="File" || column=="Proposed" || column=="Docker" || column=="Original" || column=="Requested") {
                if(value=="included") return Blue;
                if(value=="omitted") return Hint;
            }
            if(column=="Current Docker check") return value=="healthy match"?Sea:Amber;
            if(column=="Privileged" || column=="Privileged mode" || column=="Out of memory kill")
                return value=="off"?Hint:value=="on" && column=="Out of memory kill"?ValueColor("Status","Failed"):Amber;
            if(column=="Scheduler") {
                int suffix=value.IndexOf("    ·",StringComparison.Ordinal);
                return suffix>0?ValueColor("Result",value.Substring(0,suffix)):Hint;
            }
            if(column=="Task observation") return value.StartsWith("no matching task")?Amber:Blue;
            if(column=="Retention" && value.StartsWith("rank ")) return Blue;
            if(column=="Trial cleanup") return value=="stage removed"?Sea:Amber;
            if(column=="Open WebUI" && value.StartsWith("no deployment ·")) return Hint;
            if(column=="Open WebUI" && value=="healthy receipt matched the candidate image") return Sea;
            if(column=="Task overlap" || column=="Reported wait") return Amber;
            if(column=="Current checks" && value=="docker inventory stale") return Amber;
            if(column=="If already running") return value=="unknown" || value=="stop existing run"?Amber:Blue;
            if(column=="Missed start" || column=="Logon type" || column=="Protocol" || column=="Device") return Blue;
            if(column=="Transition" && value.StartsWith("committed ")) return Sea;
            if(column=="Training" && value=="none recorded") return Hint;
            if(column=="Residency" && value=="loaded") return Sea;
            if(column=="Connection") {
                if(value=="no active connection reported") return Hint;
                if(value=="direct" || value=="peer relay" || value=="derp relay") return Blue;
            }
            if(column=="Analysis") {
                if(value=="powershell parse error") return ValueColor("Status","Failed");
                if(value=="linked directory" || value=="missing or linked path" || value=="analysis unavailable" ||
                   value=="over size limit" || value=="fingerprint only") return Amber;
            }
            if(column=="Finding" && (value.StartsWith("copy of ") || value=="linked" || value=="not checked" || value=="not a folder")) return Amber;
            if(column=="Folder" && value=="no confirmed match") return Hint;
            if(column=="Skipped" && value.All(Char.IsDigit)) return value=="0"?Hint:Amber;
            if(column=="Relationship") {
                if(value=="input candidate" || value=="possible use") return Amber;
                if(value=="same env file") return Blue;
                if(value.StartsWith("←")) return Blue;
                if(value.StartsWith("→")) return Sea;
                if(value.StartsWith("↔")) return Amber;
            }
            if(column=="Priority" && value.Contains("\n")) {
                string rank=value.Split('\n')[0].Trim();
                if(rank=="highest observed") return Sea;
                if(rank=="candidate") return Amber;
                if(rank=="overridden") return Hint;
            }
            if(column=="Policy" && value=="unavailable to the local collector") return Amber;
            if(column=="Connection" && value=="api identity or connection unverified.") return Amber;
            if(column=="Source" && value=="no declaration found in the inspected files.") return Hint;
            if(column=="Scope" && value=="one wildcard name on the local coredns server") return Blue;
            if(column=="Settings" && value.StartsWith("check this archive")) return Hint;
            if(column=="Comparison" && value.StartsWith("both values must be readable")) return Amber;
            if(column=="Last Docker probe") return value.EndsWith(" stale")?Amber:Hint;
            if(column=="Docker socket bind") return value=="not observed"?Hint:Amber;
            if(column=="SQL checksum") return value=="recorded"?Blue:Amber;
            if(column=="Database startup") {
                if(value.StartsWith("failed during ") || value.StartsWith("unavailable.")) return ValueColor("Status","Failed");
                if(value.StartsWith("check archive")) return Hint;
                return value.EndsWith("·    0 pending recoveries")?Sea:Amber;
            }
            if(column=="Controller" && value.Contains("·    stable placement")) return Blue;
            if(column=="Controller" && value.Contains("·    placement unsettled")) return Amber;
            if(column=="Restart") return value.StartsWith("no windows update restart")?Sea:Amber;
            if(column=="Local policy") return value.StartsWith("review")?Amber:Blue;
            if(column=="Restart policy" && value.StartsWith("watcher enabled")) return Sea;
            if(column.StartsWith("Rule #")) return value.EndsWith("· enabled")?Blue:Hint;
            if(column=="Job source and copy" || column=="Copy locations") return value=="different reported disks"?Sea:Amber;
            if(column=="Originals scope") return value=="root matches"?Sea:Amber;
            if(column=="Shortcut source") return value=="dashboard link" || value=="startup link"?Blue:Amber;
            if(column=="Collector mode") return value=="unknown"?Amber:Blue;
            if(column=="Task definitions") return Blue;
            if(column=="UDP" || column=="TCP") {
                if(value.StartsWith("address matches ")) return Sea;
                if(value.StartsWith("different address ") || value=="no verified answer") return Amber;
            }
            if(column.EndsWith(" endpoint",StringComparison.Ordinal)) return ValueColor("Status",value.Split('·')[0]);
            if(column=="Default" && (value=="on" || value=="off")) return ValueColor("Enabled",value);
            if(column=="Running" || column=="Readiness" || column=="Passed / total") {
                string[] counts=value.Split('/');
                int passed,total;
                if(counts.Length==2 && Int32.TryParse(counts[0],out passed) && Int32.TryParse(counts[1],out total))
                    return total==0?Hint:passed==total?Sea:Amber;
            }
            if(column=="Config" && Regex.IsMatch(value,@"^\d+ match(es)?$")) return Sea;
            if(column=="Access" && Regex.IsMatch(value,@"^(\d+ (editable|controls?|preview|edit · \d+ preview)|stage \d+ keys?|app · \d+ px)$")) return Blue;
            if(column=="Staged" && Regex.IsMatch(value,@"^\d+ keys?$")) return Blue;
            if(column=="Queue") return value.EndsWith("· review")?Amber:value=="0"?Hint:Blue;
            if(column=="Scopes") return Blue;
            if(column=="Review" && value=="outside scan folders") return Amber;
            if((column=="Review" || column=="Need review" || column=="Missed") && value.All(Char.IsDigit)) return value=="0"?Hint:Amber;
            if(column=="When" && (value=="next boot" || value.StartsWith("sign-in"))) return Blue;
            if(column=="Event") {
                if(value.StartsWith("enabled ") || value.StartsWith("disabled ")) return value.StartsWith("enabled ")?Blue:Hint;
                value=Regex.Replace(value,@"\s+×\d+$","");
            }
            if((column=="Policy" || column=="Evidence") && value.Contains(" · excluded")) return Hint;
            if(column=="Status" && value.StartsWith("open  ·")) return Amber;
            if(column=="State" && value.StartsWith("cached · ")) return Hint;
            if(column=="State" && value.EndsWith("· slow i/o")) return Amber;
            if(column=="Exit code") return value=="0"?Sea:Amber;
            if(column=="Result" || column=="Last result" || column=="Task result" || column=="Last task result" || column=="Scheduler result" || column=="Result code") {
                int suffix=value.IndexOf("    ·",StringComparison.Ordinal);
                if(suffix>0) value=value.Substring(0,suffix);
                if(value=="0" || value=="0x00000000") return Sea;
                if(value.StartsWith("code 0x",StringComparison.Ordinal)) value=value.Substring(5);
                if(value.StartsWith("0x8007",StringComparison.Ordinal)) return Color.FromArgb(255,132,132);
                if(value.StartsWith("0x",StringComparison.Ordinal)) return Amber;
                if(value.StartsWith("exit ",StringComparison.Ordinal) && value!="exit 0") return Amber;
            }
            Color color;
            switch(column.ToLowerInvariant()) {
                case "kind": case "component type": case "layer": case "first change":
                    return value=="unknown"?Hint:Blue;
                case "default in": case "default out": case "default inbound": case "default outbound":
                    return value=="block"?Blue:value=="allow"?Sea:Hint;
                case "scope": case "source": case "owner / scope": case "basis": case "evidence": case "collector": case "endpoint evidence":
                    if(value.EndsWith("· stale") || value.StartsWith("wud wait in ")) return Amber;
                    if(value.StartsWith("no probe") || value.StartsWith("no docker health probe")) return Amber;
                    switch(value) {
                        case "candidate": case "partial": return Amber;
                        case "health check": case "application": case "compose limits": case "ram alert": case "release limits":
                        case "kuma collector": case "monitoring": case "failed downloads": case "imports": case "history":
                        case "queue": case "resources": case "resume": case "library": case "rss": case "photoprism options":
                        case "daily updates": return Blue;
                        case "overridden": return Hint;
                        case "highest observed": case "catalog and residency apis responded": return Sea;
                        case "docker and deployment map": case "docker and image defaults": case "docker inspect":
                        case "awac telemetry": case "ollama gateway": case "interpolation candidate": return Blue;
                        case "observed": case "0 unresolved attempts": case "kuma heartbeat · up": case "docker probe · healthy":
                        case "http responder online": case "no issues reported": case "read access at check": return Sea;
                        case "busy task": case "auto updates off": case "source pending": case "no matching policy": return Amber;
                        case "0 active": case "standard user · no elevation": return Hint;
                        case "docker desktop settings": case "wsl registration": case "manual registry": case "custom upstream": case "native aio":
                        case "inferred": case "mixed": case "differs": case "empty entry": case "session only": case "collector only": case "all local addresses": return Amber;
                        case "configured": case "current": case "matches": case "effective": case "watcher on": return Sea;
                        case "both absent": case "default": case "stale": case "inherited": return Hint;
                        case "tailscale": case "cached": case "stored": case "loopback": case "specific address":
                        case "probe process": case ".env candidate": case "env file": case "image key": case "saved stack":
                        case "user": case "session": case "windows": case "local": case "broker":
                        case "kuma": case "dns": case "network": case "proxy": color=Blue; break;
                        case "machine": case "system": case "docker": case "compose": case "awac": case "ollama":
                        case "wud": case "media": case "wsl": case "stats": case "events": case "backups": color=Sea; break;
                        case "unknown": case "unset": case "absent": color=Hint; break;
                        default: return Color.Empty;
                    }
                    break;
                case "profile": case "outage alert": case "accepts stop": case "block all inbound": case "model digest":
                case "hostname": case "binding": case "trigger": case "run level": case "recorded result": case "restart policy": case "recovery":
                case "privileged mode": case "windows disk health": case "color vision accessibility":
                case "event": case "change": case "analysis": case "policy": case "saved file": case "startup": case "review":
                case "docker health": case "settings": case "db startup": case "firewall": case "backup": case "config": case "integrity": case "connection": case "local access":
                case "service state": case "worker": case "sonarr log": case "task result": case "task state":
                case "effective": case "tracking status": case "last check": case "finding": case "verification":
                case "winget result": case "result": case "last outcome": case "scheduler result": case "last task result":
                case "runner": case "availability": case "available for brief":
                case "enabled": case "active": case "readiness": case "definition": case "restore test":
                case "comparison": case "staged": case "access": case "alert": case "tracking": case "outcome": case "evidence status":
                case "state": case "status": case "last result": case "stored": case "desired":
                case "new session": case "probe": case "docker now": case "wud update": case "health":
                    switch(value) {
                        case "previous image matched": case "job reported sha256 match": case "maintenance verified by sync log":
                        case "matched at observation": case "api ok": case "http ok": case "probe healthy": case "within validity dates": case "online":
                        case "upstream unchanged": case "matches v19 baseline": case "map matches": case "matches stack":
                        case "configured": case "ready flag set": case "run complete": case "adopted": case "saved": case "readable":
                        case "scan completed": case "reported up": case "sql passed": case "verified": case "recovered":
                        case "connected": case "present": case "protected": case "2 clear": case "scheduler completed":
                        case "read": case "same path": case "same paths":
                        case "ready": case "healthy": case "passed": case "up": case "enabled":
                        case "exit 0": case "ok": case "on": case "true": case "yes": color=Sea; break;
                        case "matches": case "matches file": case "matches image": case "matched": case "current":
                        case "action returned zero": case "target matched": case "restored": case "clear": case "resolved": color=Sea; break;
                        case "added": case "created": case "started": case "restarted": case "resumed": case "renamed": case "installed": case "resident": case "referenced":
                        case "automatic": case "delayed auto": case "manual": case "boot": case "system": case "reported": case "saved override":
                        case "manual registry": case "custom upstream": case "native aio": case "local source": case "started later":
                        case "always": case "unless stopped": case "on failure": case "limited": case "docker health probe": case "independent endpoint check":
                        case "scan started":
                        case "time trigger": case "user launch": case "action started": case "action finished":
                        case "powershell ast": case "python ast": case "vbscript paths": case "editable": case "preview": case "edit draft":
                        case "accepted": case "model profile": case "aio console": case "source files": case "optional file absent":
                        case "deploy saved": case "service settings":
                        case "edit rp limits": case "edit as admin": case "edit in windows": case "edit defaults":
                        case "file + deploy": case "file + draft": case "review path": case "inspect": case "resume settings": case "tracked":
                        case "added at creation": case "project .env": case "candidate": case "busy":
                        case "track + export": case "edit": case "edit file": case "draft": case "connect": case "reconnect": case "track":
                        case "acknowledged": case "notice": case "changing": case "listening": case "bound": case "cached": case "running": case "active": case "available": case "monitoring": case "maintenance": color=Blue; break;
                        case "no matching policy": case "policy unavailable": case "project or service mismatch": case "other result":
                        case "binding changed": case "changed since observation": case "partial definition": case "highest": case "no definitive observations":
                        case "digest changed": case "build unverified": case "unknown result": case "unknown policy": case "source pending":
                        case "local digest unavailable": case "source inputs unresolved": case "source baseline required":
                        case "auto updates off": case "task definition changed": case "configuration changed": case "state changed": case "removed":
                        case "inspect override →": case "duplicates": case "overridden": case "docker only": case "differs from stack": case "no probe": case "offline":
                        case "missing or linked path": case "stream interrupted": case "checkpoint outside replay window": case "shutting down":
                        case "privileged": case "socket": case "open": case "blocked": case "unlinked": case "missing":
                        case "counter reset": case "evidence interrupted": case "warning": case "recheck": case "unchecked": case "incomplete evidence": case "completion only": case "sync hold": case "no matching scan": case "sql unknown": case "sql review": case "preflight blocked":
                        case "awaiting scan": case "trial failed or withheld": case "start pending": case "stop pending":
                        case "worker result unknown": case "exit 1": case "target differs": case "exit 0 only": case "review": case "pending": case "queued": case "unverified": case "unknown": case "unavailable":
                        case "map differs": case "map unverified": case "replaced": case "saved change": case "adopt only":
                        case "recovery required": case "differs": case "differs from file": case "drift": case "source changed":
                        case "memory hold": case "not resident": case "unexpected":
                        case "mismatch": case "partial": case "file only": case "unresolved": case "cap changed":
                        case "no sample": case "conflict": case "alert": case "changed": case "rolled back": case "restarting": color=Amber; break;
                        case "disabled": case "off": case "false": case "no": color=Color.FromArgb(161,161,161); break;
                        case "never": case "inherit": case "inherited": case "unchanged": case "not compared": case "no draft": case "untracked":
                        case "name only": case "external": case "default": case "tracking only": case "track only": case "inspect only":
                        case "muted": case "closed after threshold change": case "alert disabled":
                        case "no longer observed": case "skipped · recent scan": case "no deployment performed": case "evidence expired": case "unattached": case "not present": case "outside scope":
                        case "read only": case "disconnected": case "unset": case "inactive": case "exited": case "expired":
                        case "never run": case "stopped": case "paused": case "idle": case "stale": case "not in report": case "unlisted": case "none reported": case "absent": color=Hint; break;
                        case "out of memory": case "registry check failed": case "check failed": case "probe unhealthy": case "process terminated":
                        case "unregistered": case "com unavailable": case "path missing": case "unsupported": case "already exists":
                        case "access denied": case "start failed": case "terminated": case "reported down": case "scan stale (>35 min)":
                        case "sql failed": case "action needs review": case "shared aliases": case "removal failed": case "failed": case "down": case "unhealthy": case "error": case "refused": case "file missing": case "dead": color=Color.FromArgb(255,132,132); break;
                        default: return Color.Empty;
                    }
                    break;
                default: return Color.Empty;
            }
            return color;
        }

        protected override void OnCellMouseClick(DataGridViewCellMouseEventArgs e) {
            base.OnCellMouseClick(e);
            if(e.RowIndex<0 || e.ColumnIndex<0 || e.RowIndex>=RowCount || e.ColumnIndex>=ColumnCount) return;
            bool link=e.Button==MouseButtons.Left && !(Columns[e.ColumnIndex] is DataGridViewLinkColumn) &&
                Target(e.RowIndex,Rows[e.RowIndex].Cells[e.ColumnIndex].FormattedValue as string)!=null;
            if(e.Button!=MouseButtons.Right && !link) return;
            var menu=CellMenu(e.RowIndex,e.ColumnIndex);
            if(menu!=null) menu.Show(this,PointToClient(System.Windows.Forms.Cursor.Position));
        }

        protected override void OnKeyDown(KeyEventArgs e) {
            if((e.KeyData==(Keys.Shift|Keys.F10) || e.KeyData==Keys.Apps) && CurrentCell!=null && !IsCurrentCellInEditMode) {
                e.SuppressKeyPress=true;
                var bounds=GetCellDisplayRectangle(CurrentCell.ColumnIndex,CurrentCell.RowIndex,true);
                var menu=CellMenu(CurrentCell.RowIndex,CurrentCell.ColumnIndex);
                if(menu!=null) menu.Show(this,new Point(bounds.Left,bounds.Bottom));
                return;
            }
            base.OnKeyDown(e);
        }

        void CopyText(string text) {
            try { Clipboard.SetText(text); }
            catch(ExternalException) { MessageBox.Show(this,"Clipboard busy. Try again.","Copy"); }
        }

        string RowText(int row) {
            return String.Join("\t",Columns.Cast<DataGridViewColumn>().Where(c=>c.Visible).OrderBy(c=>c.DisplayIndex)
                .Select(c=>Convert.ToString(Rows[row].Cells[c.Index].FormattedValue).Replace('\t',' ').Replace('\r',' ').Replace('\n',' ')));
        }

        static bool TextDocument(string target) {
            return Regex.IsMatch(target,@"^[a-z]:[\\/].*\.(txt|log|md|json|ya?ml|ini|toml|conf|config|env|xml)\z",
                RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
        }

        public ContextMenuStrip CellMenu(int row,int column) {
            var cell=Rows[row].Cells[column];
            string text=Columns[column].Name=="Address" && Address!=null?
                Address(row):Convert.ToString(cell.FormattedValue);
            var menu=RowMenu==null?null:RowMenu(row);
            if(menu==null) {
                menu=new ContextMenuStrip {Font=TextFont};
                menu.Closed+=delegate { if(!IsDisposed) BeginInvoke(new Action(menu.Dispose)); };
            }
            string line=RowText(row);
            if(menu.Items.Count>0) menu.Items.Add(new ToolStripSeparator());
            if(!String.IsNullOrWhiteSpace(text))
                menu.Items.Add("Copy value").Click+=delegate { CopyText(text); };
            if(!String.IsNullOrWhiteSpace(line) && line!=text)
                menu.Items.Add("Copy row").Click+=delegate { CopyText(line); };
            if(menu.Items.Count==0) { menu.Dispose(); return null; }
            if(!String.IsNullOrWhiteSpace(text)) {
                string target=Target(row,text);
                if(target!=null && Application.OpenForms.OfType<Dashboard>().Any(f=>!f.training)) {
                    bool web=target.StartsWith("http",StringComparison.OrdinalIgnoreCase);
                    if(!web && target!=text) menu.Items.Add("Copy full path").Click+=delegate { CopyText(target); };
                    Uri url=web?new Uri(target):null;
                    if(!web && TextDocument(target)) {
                        menu.Items.Add("Open in default app").Click+=delegate {
                            try {
                                var file=new FileInfo(target);
                                if(new DriveInfo(file.FullName.Substring(0,3)).DriveType!=DriveType.Fixed) throw new IOException();
                                if(!file.Exists || !TextDocument(file.FullName) || (file.Attributes & FileAttributes.ReparsePoint)!=0)
                                    throw new IOException();
                                using(System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(file.FullName) {
                                    UseShellExecute=true,Verb="open"
                                })) {}
                            } catch(Exception) { MessageBox.Show(this,"The file could not be opened. Try Show in Explorer.","Open"); }
                        };
                    }
                    menu.Items.Add(web?"Open "+url.Host:"Show in Explorer").Click+=delegate {
                        try {
                            var info=web?new System.Diagnostics.ProcessStartInfo(url.AbsoluteUri){UseShellExecute=true}:
                                new System.Diagnostics.ProcessStartInfo(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows),"explorer.exe"),
                                    (File.Exists(target)?"/select,":"")+"\""+target+"\""){UseShellExecute=false};
                            if(!web && !File.Exists(target) && !Directory.Exists(target)) throw new IOException();
                            using(System.Diagnostics.Process.Start(info)) {}
                        } catch(Exception) { MessageBox.Show(this,"The target could not be opened.","Open"); }
                    };
                }
            }
            return menu;
        }
    }

    [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr value);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern IntPtr SendMessage(IntPtr h, int msg, IntPtr a, string b);
    static readonly string Folder = AppDomain.CurrentDomain.BaseDirectory;
    static readonly string Root = Directory.GetParent(Folder.TrimEnd('\\')).FullName;
    static readonly Color Ink=Color.FromArgb(242,242,242), Hint=Color.FromArgb(187,187,187),
        Rail=Color.FromArgb(23,23,23), Sea=Color.FromArgb(95,214,172),
        Blue=Color.FromArgb(140,193,255), Amber=Color.FromArgb(255,190,111),
        Paper=Color.FromArgb(33,33,33), Surface=Color.FromArgb(39,39,39),
        Header=Color.FromArgb(49,49,49), Line=Color.FromArgb(67,67,67),
        Selection=Color.FromArgb(61,68,66), NavText=Color.FromArgb(216,216,216);

    sealed class MenuColors : ProfessionalColorTable {
        public override Color ToolStripDropDownBackground { get { return Surface; } }
        public override Color MenuBorder { get { return Line; } }
        public override Color MenuItemBorder { get { return Selection; } }
        public override Color MenuItemSelected { get { return Selection; } }
        public override Color CheckBackground { get { return Selection; } }
        public override Color CheckSelectedBackground { get { return Selection; } }
        public override Color CheckPressedBackground { get { return Selection; } }
        public override Color ImageMarginGradientBegin { get { return Surface; } }
        public override Color ImageMarginGradientMiddle { get { return Surface; } }
        public override Color ImageMarginGradientEnd { get { return Surface; } }
    }
    sealed class MenuRenderer : ToolStripProfessionalRenderer {
        public MenuRenderer() : base(new MenuColors()) { RoundedEdges=false; }
        protected override void OnRenderItemText(ToolStripItemTextRenderEventArgs e) {
            e.TextColor=e.Item.Enabled?Ink:Hint;
            base.OnRenderItemText(e);
        }
        protected override void OnRenderItemCheck(ToolStripItemImageRenderEventArgs e) {
            ControlPaint.DrawMenuGlyph(e.Graphics,e.ImageRectangle,MenuGlyph.Checkmark,Ink,Selection);
        }
        protected override void OnRenderArrow(ToolStripArrowRenderEventArgs e) {
            e.ArrowColor=Ink;
            base.OnRenderArrow(e);
        }
    }
    [DllImport("dwmapi.dll")]
    static extern int DwmSetWindowAttribute(IntPtr window,int key,ref int value,int size);
    [DllImport("uxtheme.dll",CharSet=CharSet.Unicode)]
    static extern int SetWindowTheme(IntPtr window,string app,string classes);
    [StructLayout(LayoutKind.Sequential)]
    struct ComboInfo {
        public int size;
        public Rectangle item,button;
        public int state;
        public IntPtr combo,edit,list;
    }
    [DllImport("user32.dll")]
    static extern bool GetComboBoxInfo(IntPtr window,ref ComboInfo info);
    static void DarkChrome(Control control) {
        if(SystemInformation.HighContrast) return;
        var window=control.Handle;
        if(control is ComboBox) {
            SetWindowTheme(window,"DarkMode_CFD",null);
            // The popup owns its scrollbar in a separate window.
            var info=new ComboInfo {size=Marshal.SizeOf(typeof(ComboInfo))};
            if(!GetComboBoxInfo(window,ref info) || info.list==IntPtr.Zero) return;
            window=info.list;
        }
        SetWindowTheme(window,"DarkMode_Explorer",null);
    }
    static void Theme(Control control) {
        if(control is ScrollBar || control is TextBoxBase || control is ListControl || control is Panel || control.Parent is NumericUpDown) {
            control.HandleCreated+=delegate { DarkChrome(control); };
            if(control.IsHandleCreated) DarkChrome(control);
        }
        if(control is Form) control.HandleCreated+=delegate {
            int enabled=1;
            DwmSetWindowAttribute(control.Handle,20,ref enabled,sizeof(int));
        };
        if(control is TextBoxBase || control is ListControl || control is NumericUpDown) {
            control.BackColor=Header;
            control.ForeColor=Ink;
            var number=control as NumericUpDown;
            if(number!=null) number.BorderStyle=BorderStyle.FixedSingle;
            var edit=control as TextBoxBase;
            if(edit!=null && edit.BorderStyle==BorderStyle.Fixed3D) edit.BorderStyle=BorderStyle.FixedSingle;
            var combo=control as ComboBox;
            if(combo!=null && combo.DropDownStyle==ComboBoxStyle.DropDownList) {
                combo.DrawMode=DrawMode.OwnerDrawFixed;
                combo.DrawItem+=delegate(object sender,DrawItemEventArgs e) {
                    bool selected=(e.State&DrawItemState.Selected)!=0;
                    using(var brush=new SolidBrush(selected?Selection:Header)) e.Graphics.FillRectangle(brush,e.Bounds);
                    if(e.Index>=0 && e.Index<combo.Items.Count)
                        TextRenderer.DrawText(e.Graphics,combo.GetItemText(combo.Items[e.Index]),e.Font,e.Bounds,
                            combo.Enabled?Ink:Hint,TextFormatFlags.VerticalCenter|TextFormatFlags.EndEllipsis|TextFormatFlags.NoPrefix);
                    e.DrawFocusRectangle();
                };
            }
        }
        if(control is Form || control is Panel || control is TabControl || control is GroupBox || control is DataGridView || control is NumericUpDown) {
            control.ControlAdded+=delegate(object sender,ControlEventArgs e) { Theme(e.Control); };
            foreach(Control child in control.Controls) Theme(child);
        }
    }
    static readonly Font TextFont = new Font("Segoe UI",10), Strong = new Font("Segoe UI Semibold",10),
        Small = new Font("Segoe UI",9), Section = new Font("Segoe UI Semibold",12);
    static readonly CultureInfo Inv = CultureInfo.InvariantCulture;
    readonly CollectorClient connection=new CollectorClient();
    readonly System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer { Interval=5000 };
    readonly Table grid = new Table();
    readonly Button priorPage=ActionButton("Previous"), nextPage=ActionButton("Next"), ownerList=ActionButton("All owners");
    const int PageSize=100;
    int offset;
    readonly TextBox search = new TextBox { BorderStyle=BorderStyle.FixedSingle, AccessibleName="Filter rows" };
    readonly Panel content = new Panel(), metrics = new Panel(), toolbar = new Panel();
    readonly Label title = Caption("",new Font("Segoe UI Semibold",17),Ink), status = Caption("",Small,Hint),
        subtitle = Caption("",Section,Ink), footer = Caption("",Small,Hint);
    readonly Button find = ActionButton("Find   Ctrl+P"), refresh = ActionButton("Refresh"), primary = ActionButton("Inspect"), secondary = ActionButton("Environment"),
        environment = ActionButton("Environment"), review = ActionButton("Needs review"), brief = ActionButton("AI brief"),
        views = ActionButton("Views"), inputs=ActionButton("Inputs"), alerts=ActionButton("Alerts off"), impact=ActionButton("Impact"),
        searchPath=ActionButton("PATH"), serviceAlerts=ActionButton("Bulk alerts"), editFile=ActionButton("Edit file"),
        testProbe=ActionButton("Test probe");
    NotifyIcon tray;
    AlertSession notifications=new AlertSession();
    double nextResume;
    string initialIncident;
    bool keepOnClose;
    readonly Dictionary<string,Button> nav = new Dictionary<string,Button>();
    readonly Button[] counters = new Button[4];
    readonly List<Entry> rows = new List<Entry>();
    List<Entry> visible = new List<Entry>();
    string[] matchedIds=new string[0];
    string page = "Overview", sortField;
    bool reverse, reading, disconnected, updatingRows;
    int generation;
    Obj snapshot = new Obj(), mappedEditors = new Obj(), extra = new Obj(), nodes = new Obj(), owners = new Obj();
    Obj Sources { get { return snapshot.Map("sources"); } }
    Obj Stats { get { return Sources.Map("Stats"); } }
    static double Now { get { return DateTimeOffset.UtcNow.ToUnixTimeSeconds(); } }
    static string When(object seconds) {
        double value;
        return double.TryParse(Convert.ToString(seconds,Inv), NumberStyles.Float, Inv,out value) && value>0 && value<253402300799 ?
            DateTimeOffset.FromUnixTimeSeconds((long)value).LocalDateTime.ToString("dd MMM  HH:mm:ss") : "—";
    }
    bool Fresh(string key) {
        if(disconnected && !training) return false;
        var source = Sources.Map(key);
        var settings=snapshot.Map("effective");
        double age=Now-source.Num("observed");
        return snapshot.Get("collectorError")==null && !source.Yes("pending") && source.Get("error")==null &&
            age>=-5 && age<=2*settings.Num("pollSeconds")+30+(key=="Network"?60*settings.Num("networkMinutes"):0) &&
            (source.Get("reported")==null || Now-source.Num("reported")<=14*3600);
    }
    static Label Caption(string text,Font font,Color color) {
        return new Label { Text=text,Font=font,ForeColor=color,TextAlign=ContentAlignment.MiddleLeft,
            AutoEllipsis=true,UseMnemonic=false,BackColor=Color.Transparent };
    }
    static Button ActionButton(string text) {
        var b=new Button { Text=text,Font=Strong,FlatStyle=FlatStyle.Flat,BackColor=Surface,
            ForeColor=Ink,UseMnemonic=false,Cursor=Cursors.Hand,AutoEllipsis=true };
        b.FlatAppearance.BorderColor=Line;
        // WinForms draws disabled flat buttons with system text over the dark surface.
        b.Paint+=delegate(object sender,PaintEventArgs e) {
            if(b.Enabled || b.TextAlign!=ContentAlignment.MiddleCenter || SystemInformation.HighContrast) return;
            var area=b.ClientRectangle;
            area.Inflate(-b.FlatAppearance.BorderSize,-b.FlatAppearance.BorderSize);
            using(var brush=new SolidBrush(b.BackColor)) e.Graphics.FillRectangle(brush,area);
            TextRenderer.DrawText(e.Graphics,b.Text,b.Font,area,Hint,TextFormatFlags.HorizontalCenter|
                TextFormatFlags.VerticalCenter|TextFormatFlags.SingleLine|TextFormatFlags.EndEllipsis|TextFormatFlags.NoPrefix);
        };
        return b;
    }
    static void Accent(Button b) {
        b.BackColor=Ink; b.ForeColor=Rail; b.FlatAppearance.BorderSize=0;
        b.FlatAppearance.MouseOverBackColor=NavText;
        b.EnabledChanged+=delegate { b.BackColor=b.Enabled?Ink:Line; };
    }
    static int ScaleBy(Control c, int value) {
        using (var g=c.CreateGraphics()) return (int)Math.Round(value*g.DpiX/96);
    }
    float scale;
    int D(int n) { return (int)Math.Round(n*scale); }

    [STAThread]
    static void Main(string[] args) {
        bool trayOnly=args.Contains("--tray");
        using(var identity=System.Security.Principal.WindowsIdentity.GetCurrent()) {
            var user=new System.Security.Principal.WindowsPrincipal(identity);
            if(user.IsInRole(System.Security.Principal.WindowsBuiltInRole.Administrator)) {
                MessageBox.Show("Open the dashboard from the Start menu without Run as administrator.","HLV");
                return;
            }
        }
        SetProcessDpiAwarenessContext(new IntPtr(-4));
        Application.EnableVisualStyles();
        ToolStripManager.Renderer=new MenuRenderer();
        Application.SetCompatibleTextRenderingDefault(false);
        bool first;
        string suffix = BitConverter.ToString(SHA256.Create().ComputeHash(Encoding.UTF8.GetBytes(Root))).Substring(0,20);
        using (var wake = new EventWaitHandle(false,EventResetMode.AutoReset,@"Local\HomelabWindow-"+suffix,out first)) {
            if (!first) { if(!trayOnly) wake.Set(); return; }
            string dataId=BitConverter.ToString(SHA256.Create().ComputeHash(Encoding.UTF8.GetBytes(DataFolder.ToUpperInvariant()))).Replace("-","").Substring(0,24).ToLowerInvariant();
            using (var updated=new EventWaitHandle(false,EventResetMode.AutoReset,@"Local\HomelabData-"+dataId))
            using (var idleExit=new EventWaitHandle(false,EventResetMode.AutoReset,@"Local\HomelabIdleExit-"+System.Diagnostics.Process.GetCurrentProcess().Id))
            using (var session = new DesktopSession(trayOnly))
            using (var sync = new WindowsFormsSynchronizationContext()) {
                var listener=ThreadPool.RegisterWaitForSingleObject(wake,delegate {
                    sync.Post(delegate { session.Open(null); },null);
                },null,-1,false);
                var changes=ThreadPool.RegisterWaitForSingleObject(updated,delegate {
                    sync.Post(delegate { session.DataChanged(); },null);
                },null,-1,false);
                var updates=ThreadPool.RegisterWaitForSingleObject(idleExit,delegate {
                    sync.Post(delegate { session.ExitIfIdle(); },null);
                },null,-1,false);
                try { Application.Run(session); }
                finally { updates.Unregister(null); changes.Unregister(null); listener.Unregister(null); }
            }
        }
    }

    sealed class DesktopSession : ApplicationContext {
        readonly System.Windows.Forms.Timer poll=new System.Windows.Forms.Timer { Interval=15000 };
        readonly NotifyIcon icon=new NotifyIcon { Text="HLV",Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath) };
        readonly ContextMenuStrip menu=new ContextMenuStrip();
        AlertSession background;
        CollectorClient feed;
        public DesktopSession(bool trayOnly) {
            if(trayOnly) background=new AlertSession();
            else MainForm=new Dashboard { tray=icon };
            menu.Items.Add("Open dashboard",null,delegate { Open(null); });
            menu.Items.Add("Incidents",null,delegate { Open(""); });
            var mute=menu.Items.Add("Mute for one hour");
            menu.Opening+=delegate {
                mute.Visible=feed!=null;
                mute.Text=background!=null && background.Until("")>Now?"Resume alerts":"Mute for one hour";
            };
            mute.Click+=delegate { if(background!=null) background.mutes[""]=background.Until("")>Now?Now:Now+3600; };
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("Exit dashboard",null,delegate {
                if(MainForm!=null) MainForm.Close();
                if(MainForm==null) ExitThread();
            });
            icon.ContextMenuStrip=menu;
            icon.MouseClick+=delegate(object sender,MouseEventArgs e) { if(e.Button==MouseButtons.Left) Open(null); };
            icon.BalloonTipShown+=delegate { (background??((Dashboard)MainForm).notifications).shown++; };
            icon.BalloonTipClicked+=delegate { Open((background??((Dashboard)MainForm).notifications).notifiedIncident); };
            icon.Visible=true;
            poll.Tick+=delegate { Check(); };
        }
        protected override void OnMainFormClosed(object sender,EventArgs e) {
            var closed=(Dashboard)MainForm;
            if(!closed.keepOnClose) { base.OnMainFormClosed(sender,e); return; }
            background=closed.notifications.keep?closed.notifications:new AlertSession();
            MainForm=null;
            icon.Text="HLV";
            icon.Visible=true;
            if(background.scope!="") {
                feed=new CollectorClient();
                Check();
            }
        }
        public void ExitIfIdle() {
            if(MainForm==null && background!=null && feed==null) ExitThread();
        }
        public void DataChanged() {
            var window=MainForm as Dashboard;
            if(window!=null && !window.IsDisposed) {
                if(window.WindowState!=FormWindowState.Minimized || window.notifications.scope!="") window.Reload(false);
            } else if(feed!=null && poll.Enabled) Check();
        }
        async void Check() {
            poll.Stop();
            var current=feed;
            if(current==null) return;
            try {
                var data=await current.Api("alerts");
                if(feed!=current) return;
                if(data!=null) {
                    icon.Text=data.Get("effective")==null?"HLV · Waiting for collector":"HLV · "+background.scope+" alerts";
                    Notify(icon,background,data);
                }
            } catch(Exception) {
                if(feed!=current) return;
                current.Reset();
                icon.Text="HLV · Collector unavailable";
            }
            if(feed==current) poll.Start();
        }
        public void Open(string incident) {
            if(MainForm!=null) {
                if(MainForm.WindowState==FormWindowState.Minimized) MainForm.WindowState=FormWindowState.Normal;
                MainForm.Activate();
                if(incident!=null && MainForm.Enabled) ((Dashboard)MainForm).Navigate("Incidents",selectId:incident);
                return;
            }
            if(background==null) return;
            poll.Stop();
            if(feed!=null) { feed.Dispose(); feed=null; }
            icon.Text="HLV";
            var window=new Dashboard { tray=icon,notifications=background,initialIncident=incident };
            background=null;
            MainForm=window;
            window.Show();
            window.Activate();
        }
        protected override void Dispose(bool disposing) {
            if(disposing) {
                if(feed!=null) { feed.Dispose(); feed=null; }
                poll.Dispose(); icon.Dispose(); menu.Dispose();
            }
            base.Dispose(disposing);
        }
    }

    Panel preferences;
    Action refreshPreferenceLinks;
    static string PageName(string key) { return key=="Settings"?"Configuration":key=="Preferences"?"Settings":key; }
    static readonly string[] Levels={"Simple","Normal","Complex","Sysadmin"};
    int level;
    static int PageLevel(string key) {
        switch(key) {
            case "Overview": case "Containers": case "Monitors": case "Incidents":
            case "Media apps": case "Preferences": return 0;
            case "Inventory": case "Topology map": case "Operations": case "History": return 1;
            case "Environment": case "Compose": case "Windows": case "Backups": return 2;
            default: return 3;
        }
    }

    bool ShowPageLink(string key) { return training || PageLevel(key)<=level; }

    Obj display=new Obj();
    string DisplayFile { get { return Path.Combine(DataFolder,"display.json"); } }
    DateTime displayStamp;
    Obj ReadDisplay() {
        try {
            var stamp=File.GetLastWriteTimeUtc(DisplayFile);
            if(stamp==displayStamp) return null;
            var data=File.Exists(DisplayFile) ? Json.Parse(File.ReadAllText(DisplayFile)) : new Obj();
            displayStamp=stamp;
            return data;
        } catch(Exception ex) {
            if(!(ex is IOException || ex is UnauthorizedAccessException || ex is ArgumentException || ex is InvalidOperationException)) throw;
            return null;
        }
    }
    static void SaveDisplay(string file,Obj changes) {
        var dir=Path.GetDirectoryName(file);
        using(var guard=new FileStream(Path.Combine(dir,"display.lock"),FileMode.CreateNew,
                FileAccess.Write,FileShare.None,4096,FileOptions.DeleteOnClose)) {
            Obj saved;
            try { saved=File.Exists(file) ? Json.Parse(File.ReadAllText(file)) : new Obj(); }
            catch(ArgumentException ex) { throw new IOException("Invalid display preferences",ex); }
            catch(InvalidOperationException ex) { throw new IOException("Invalid display preferences",ex); }
            if(saved==null) throw new IOException("Invalid display preferences");
            foreach(var item in changes) saved[item.Key]=item.Value;
            var temp=Path.Combine(dir,Path.GetRandomFileName());
            try {
                File.WriteAllText(temp,Json.Encode(saved));
                if(File.Exists(file)) File.Replace(temp,file,null);
                else File.Move(temp,file);
            } finally { if(File.Exists(temp)) File.Delete(temp); }
        }
    }
    void ApplyDisplay(Obj next) {
        if(display.Yes("spread")!=next.Yes("spread")) {
            individual=spread=next.Yes("spread");
            detailMode.Text=individual?"Group nodes":"All nodes";
            spreadMode.Text=spread?"Compact":"Expand";
            shift=PointF.Empty; zoom=1;
        }
        display=next; graphFallback=false;
        if(!display.Yes("accelerate")) ReleaseGraphLayer();
    }
    static void SaveAiPause(string dir, HashSet<string> before, HashSet<string> after) {
        if(before.SetEquals(after)) return;
        var file=Path.Combine(dir,"pause-on-ai.txt");
        using(var guard=new FileStream(Path.Combine(dir,"pause-on-ai.lock"),FileMode.CreateNew,
                FileAccess.Write,FileShare.None,4096,FileOptions.DeleteOnClose)) {
            // Merge only the checkboxes changed here. LabMCP can edit the file while the dialog is open.
            var current=new HashSet<string>(StringComparer.Ordinal);
            try { current.UnionWith(File.ReadAllLines(file)); }
            catch(FileNotFoundException) { }
            var added=after.Except(before).ToArray();
            if(added.Length>0) {
                var status=Json.Parse(File.ReadAllText(Path.Combine(dir,"status.json")));
                var checks=status.Map("checks");
                var eligible=new HashSet<string>(File.ReadAllLines(Path.Combine(dir,"pause-candidates.txt")),StringComparer.Ordinal);
                DateTimeOffset sample;
                if(!DateTimeOffset.TryParse(status.Str("at"),CultureInfo.InvariantCulture,DateTimeStyles.None,out sample) ||
                   sample>DateTimeOffset.UtcNow || (DateTimeOffset.UtcNow-sample).TotalSeconds>=180 ||
                   !checks.Map("Host/Docker inventory").Yes("Up") ||
                   added.Any(name=>!eligible.Contains(name) || !checks.ContainsKey("Docker/"+name)))
                    throw new InvalidOperationException("Docker inventory changed or is unavailable. Reopen AI pause settings after the next coordinator check.");
            }
            current.ExceptWith(before.Except(after));
            current.UnionWith(added);
            var temp=file+"."+Guid.NewGuid().ToString("N")+".new";
            try {
                File.WriteAllLines(temp,current.OrderBy(n=>n,StringComparer.Ordinal).ToArray());
                if(File.Exists(file)) File.Replace(temp,file,null);
                else File.Move(temp,file);
            } finally { if(File.Exists(temp)) File.Delete(temp); }
        }
    }
    void AiPauseSettings() {
        string dir=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"HomeLab","Coordinator");
        string list=Path.Combine(dir,"pause-candidates.txt"), file=Path.Combine(dir,"pause-on-ai.txt");
        try {
            if(!File.Exists(list) && !File.Exists(file)) {
                MessageBox.Show(this,"The coordinator has not published its container inventory yet.","AI resource settings");
                return;
            }
            string[] names=File.Exists(list)?File.ReadAllLines(list):new string[0];
            var enabled=new HashSet<string>(File.Exists(file)?File.ReadAllLines(file):new string[0],StringComparer.Ordinal);
            using(var sheet=new Form {Text="Pause during AI workloads",StartPosition=FormStartPosition.CenterParent,
                    ShowInTaskbar=false,BackColor=Surface,ForeColor=Ink,Font=Font,ClientSize=new Size(D(470),D(460)),
                    FormBorderStyle=FormBorderStyle.FixedDialog,MinimizeBox=false,MaximizeBox=false}) {
                var note=Caption("Pause selected containers during large model or voice workloads. HLV resumes only containers it paused, after two idle checks. Docker-managed rules stay separate.",Small,Hint);
                note.SetBounds(D(18),D(12),D(435),D(82));
                var choices=new CheckedListBox {CheckOnClick=true,BackColor=Surface,ForeColor=Ink,
                    BorderStyle=BorderStyle.FixedSingle,AccessibleName="Containers to pause",IntegralHeight=false};
                choices.SetBounds(D(18),D(98),D(434),D(290));
                foreach(string name in names.Union(enabled).OrderBy(n=>n))
                    choices.Items.Add(name,enabled.Contains(name));
                var cancel=ActionButton("Cancel");
                cancel.SetBounds(D(219),D(406),D(105),D(36));
                cancel.DialogResult=DialogResult.Cancel;
                var save=ActionButton("Save");
                save.SetBounds(D(336),D(406),D(116),D(36));
                Accent(save);
                save.DialogResult=DialogResult.OK;
                sheet.Controls.AddRange(new Control[]{note,choices,cancel,save});
                sheet.CancelButton=cancel;
                sheet.AcceptButton=save;
                if(sheet.ShowDialog(this)!=DialogResult.OK) return;
                SaveAiPause(dir,enabled,new HashSet<string>(choices.CheckedItems.Cast<string>(),StringComparer.Ordinal));
            }
        } catch(InvalidOperationException ex) {
            MessageBox.Show(this,ex.Message,"AI resource settings");
        } catch(Exception ex) {
            if(!(ex is IOException || ex is UnauthorizedAccessException || ex is ArgumentException)) throw;
            MessageBox.Show(this,"AI pause preferences could not be read or saved. Check the coordinator status and retry.","AI resource settings");
        }
    }

    Panel AppSettings() {
        var f=new Panel {BackColor=Surface,AutoScroll=true};
        Func<string,int,int,int,Button> command=(text,x,y,width)=>{
            var b=ActionButton(text);
            b.SetBounds(D(x),D(y),D(width),D(35)); f.Controls.Add(b); return b;
        };
        var options=new Dictionary<string,CheckBox>();
        var tips=new ToolTip {ShowAlways=true,AutoPopDelay=10000};
        f.Disposed+=delegate { tips.Dispose(); };
        Action<Control,string> describe=(control,hint)=>{
            control.AccessibleDescription=hint;
            tips.SetToolTip(control,hint);
        };
        Action<string,string,int,int,bool,string> add=(key,text,x,y,invert,hint)=>{
            var c=new CheckBox {Text=text,ForeColor=Ink,Checked=display.Yes(key)!=invert,Tag=invert};
            c.SetBounds(D(x),D(y),D(271),D(33)); options[key]=c; f.Controls.Add(c); describe(c,hint);
        };
        var mapTitle=Caption("Topology",Section,Ink);
        var chartsTitle=Caption("Charts",Section,Ink);
        mapTitle.SetBounds(D(22),D(12),D(545),D(33));
        chartsTitle.SetBounds(D(22),D(230),D(545),D(33));
        var note=Caption("",Small,Hint);
        note.SetBounds(D(22),D(181),D(545),D(44));
        f.Controls.AddRange(new Control[]{mapTitle,chartsTitle,note});
        add("accelerate","Use hardware acceleration",22,48,false,"Use the GPU for topology when available. Turn off to use software rendering.");
        add("focusOnly","Hide unrelated links on focus",300,48,false,"Keep only links to the selected node visible.");
        add("hideArrows","Show arrowheads",22,81,true,"Show which way each connection points.");
        add("hideRatios","Show relationship ratios",300,81,true,"Show whether each end represents one or many resources.");
        add("spread","Start with all nodes expanded",22,114,false,"Open the map with individual resources instead of groups.");
        add("hideCounts","Show group counts",300,114,true,"Show the number of resources in each group.");
        add("hideMinimap","Show minimap when zoomed",22,147,true,"Use the small map to locate the visible area.");
        add("mapHealth","Color nodes by health",300,147,false,"Use health colors to identify resources that need attention.");
        add("expandOverview","Expand Overview charts",22,269,false,"Open Overview with extra host readings visible.");
        add("expandContainers","Expand Containers charts",300,269,false,"Show extra Windows host readings alongside container charts.");
        add("hidePower","Show power readings",22,302,true,"Include available power measurements in watts.");
        add("hideTemps","Show temperature readings",300,302,true,"Include temperature charts when sensors report readings.");
        add("hideDisks","Show disk activity",22,335,true,"Include read and write rates for each drive.");
        add("hideNetwork","Show host network activity",300,335,true,"Plot downloads and uploads together.");
        add("showLatency","Show monitor latency graph",22,368,false,"Show response times alongside the 24-hour status history.");
        add("hidePeaks","Show chart peaks",300,368,true,"Show maximum values for the displayed time range.");
        Action explain=()=>note.Text=!options["accelerate"].Checked?"Software rendering. Uses no dedicated GPU surface.":
            graphFallback || SystemInformation.TerminalServerSession || System.Windows.Media.RenderCapability.Tier==0?
            "Hardware rendering unavailable. The map will use software.":
            "WPF graphics tier "+(System.Windows.Media.RenderCapability.Tier>>16)+". Hardware acceleration is requested only while the map is open.";
        options["accelerate"].CheckedChanged+=delegate { explain(); }; explain();
        var defaults=command("Restore defaults",22,415,164);
        defaults.Click+=delegate { foreach(var c in options.Values) c.Checked=(bool)c.Tag; };
        var cancel=command("Revert",346,415,104);
        cancel.Click+=delegate { foreach(var pair in options) pair.Value.Checked=display.Yes(pair.Key)!=(bool)pair.Value.Tag; explain(); };
        var save=command("Save",462,415,104); Accent(save);
        var notice=command("Alerts",22,475,99);
        var monitor=command("Monitoring",131,475,144);
        var ai=command("Local AI",285,475,109);
        var admin=command("Admin session",404,475,162);
        refreshPreferenceLinks=delegate {
            admin.Visible=ShowPageLink("Settings");
            monitor.Visible=ai.Visible=level>=1;
        };
        refreshPreferenceLinks();
        f.Disposed+=delegate { refreshPreferenceLinks=null; };
        describe(defaults,"Preview the original display settings. Choose Save to keep them.");
        describe(cancel,"Undo unsaved changes to these options.");
        describe(save,"Apply these display settings to your Windows profile.");
        describe(notice,"Choose which incidents trigger desktop notifications.");
        describe(monitor,"Open monitoring intervals in Configuration.");
        describe(ai,"Open assistant settings in Configuration.");
        describe(admin,"Check, start or end a restricted administrator session.");
        if(training) {
            options["expandOverview"].Click+=delegate { if(lessonStep==0) TourAction(); };
            save.Click+=delegate { if(lessonStep==1) TourAction(); };
            return f;
        }
        var pause=command("AI pause settings",22,528,178);
        describe(pause,"Choose containers HLV may pause while AI is active.");
        pause.Click+=delegate { AiPauseSettings(); };
        notice.Click+=delegate { AlertMenu().Show(notice,0,notice.Height); };
        monitor.Click+=delegate { Navigate("Settings",ownerId:"settings"); };
        ai.Click+=delegate { Navigate("Settings",ownerId:"assistant"); };
        admin.Click+=delegate { AdminSession(); };
        save.Click+=delegate {
            var next=options.ToDictionary(x=>x.Key,x=>(object)(x.Value.Checked!=(bool)x.Value.Tag));
            next["viewMode"]=Levels[level];
            if(display.ContainsKey("mapLayouts")) next["mapLayouts"]=display["mapLayouts"];
            var changes=options.Keys.Where(k=>next.Yes(k)!=display.Yes(k)).ToDictionary(k=>k,k=>next[k]);
            try { SaveDisplay(DisplayFile,changes); }
            catch(Exception ex) {
                if(!(ex is IOException || ex is UnauthorizedAccessException)) throw;
                note.Text="Could not save these preferences. Check access to the local data folder."; return;
            }
            ApplyDisplay(next);
            note.Text="Display preferences saved for this Windows profile.";
        };
        return f;
    }

    public Dashboard() : this(false) { }
    Dashboard(bool sample) {
        training=sample;
        if(!training) display=ReadDisplay()??new Obj();
        Theme(this);
        Font=TextFont; Text="HLV"; BackColor=Paper; ForeColor=Ink;
        Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        AutoScaleMode=AutoScaleMode.None;
        StartPosition=FormStartPosition.CenterScreen; KeyPreview=true; DoubleBuffered=true;
        scale=ScaleBy(this,100)/100f;
        var work=Screen.FromControl(this).WorkingArea;
        MinimumSize=new Size(Math.Min(work.Width,D(960)),Math.Min(work.Height,D(645)));
        ClientSize=new Size(Math.Min(work.Width-D(44),D(1065)),Math.Min(work.Height-D(74),D(665)));
        var rail=new Panel {Dock=DockStyle.Left,Width=D(189),BackColor=Rail,AutoScroll=true};
        var brand=Caption("HLV",new Font("Segoe UI Semibold",16),Color.White);
        brand.SetBounds(D(51),D(13),D(132),D(38)); rail.Controls.Add(brand);
        rail.Paint+=delegate(object s,PaintEventArgs e) {
            var g=e.Graphics;
            g.SmoothingMode=System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            using(var pen=new Pen(Sea,D(2))) {
                g.DrawLines(pen,new[]{new Point(D(20),D(38)),new Point(D(30),D(25)),new Point(D(40),D(38))});
                foreach(var p in new[]{new Point(20,38),new Point(30,25),new Point(40,38)}) {
                    g.FillEllipse(Brushes.White,D(p.X-3),D(p.Y-3),D(6),D(6));
                }
            }
        };
        int y=64;
        foreach(string key in new[]{"Overview","Containers","Monitors","Incidents","Inventory","Topology map","Operations","",
            "Environment","Compose","Media apps","Windows","Startup","Settings","","Verification","Backups","History","Preferences"}) {
            if (key=="") {
                rail.Controls.Add(new Panel{Left=D(18),Top=D(y+8),Width=D(151),Height=1,BackColor=Line});
                y+=18; continue;
            }
            var b=ActionButton(PageName(key));
            b.TextAlign=ContentAlignment.MiddleLeft; b.Padding=new Padding(D(14),0,0,0);
            b.SetBounds(D(9),D(y),D(170),D(32));
            b.FlatAppearance.BorderSize=0; b.FlatAppearance.MouseOverBackColor=Header;
            b.Click+=delegate { if(training) TourNavigate(key); else Navigate(key); };
            b.Tag=key; nav.Add(key,b); rail.Controls.Add(b); y+=33;
        }
        var mode=new ComboBox {DropDownStyle=ComboBoxStyle.DropDownList,AccessibleName="View mode",
            Font=TextFont,BackColor=Surface,ForeColor=Ink,Visible=!training};
        mode.Items.AddRange(Levels);
        level=training ? 3 : Array.IndexOf(Levels,display.Str("viewMode","Normal"));
        if(level<0) level=1;
        mode.SelectedIndex=level;
        mode.SetBounds(D(14),D(57),D(157),D(28));
        rail.Controls.Add(mode);
        Action layoutRail=delegate {
            int count=nav.Keys.Count(ShowPageLink);
            int top=training?64:96;
            int pitch=Math.Max(D(27),Math.Min(D(33),(rail.Height-D(top+42))/count));
            int pos=D(top);
            rail.SuspendLayout();
            foreach(Control item in rail.Controls) {
                var button=item as Button;
                if(button!=null) {
                    bool show=ShowPageLink((string)button.Tag);
                    button.Visible=show;
                    if(!show) continue;
                    button.SetBounds(D(9),pos,rail.ClientSize.Width-D(18),pitch-1);
                    pos+=pitch;
                } else if(item is Panel) { item.Top=pos+D(8); pos+=D(18); }
            }
            rail.ResumeLayout();
        };
        Action<int> selectMode=delegate(int selected) {
            mode.SelectedIndex=level=selected;
            rail.AutoScrollPosition=Point.Empty;
            layoutRail();
            if(!ShowPageLink(page)) Navigate("Overview");
            else if(refreshPreferenceLinks!=null) refreshPreferenceLinks();
        };
        mode.SelectionChangeCommitted+=delegate {
            var next=new Obj(display);
            next["viewMode"]=Levels[mode.SelectedIndex];
            try { SaveDisplay(DisplayFile,new Obj{{"viewMode",Levels[mode.SelectedIndex]}}); }
            catch(Exception ex) {
                if(!(ex is IOException || ex is UnauthorizedAccessException)) throw;
                mode.SelectedIndex=level;
                MessageBox.Show(this,"Could not save view mode. Check the local data folder.","HLV");
                return;
            }
            display=next;
            selectMode(mode.SelectedIndex);
        };
        rail.Resize+=delegate { layoutRail(); };
        layoutRail();
        Controls.Add(content); Controls.Add(rail); content.Dock=DockStyle.Fill;
        content.Controls.AddRange(new Control[]{title,status,find,refresh,guide,tours,metrics,toolbar,grid,footer,priorPage,nextPage});
        guide.AccessibleName="Help for this section (F1)";
        guide.Click+=delegate { if(training) tourHint.Text=Lessons[lessonIndex][1]; else ContextHelp(this,Topic); };
        tours.Click+=delegate { if(!training) TourPicker(); };
        find.Click+=delegate { if(training) search.Focus(); else QuickFind(); };
        CreateMap();
        CreateOperations();
        priorPage.Click+=delegate { Filter(-1); };
        nextPage.Click+=delegate { Filter(1); };
        toolbar.Controls.AddRange(new Control[]{subtitle,search,primary,secondary,environment,review,brief,views,inputs,alerts,ownerList,impact,searchPath,serviceAlerts,editFile,testProbe});
        if(!training) BindLiveToolbar();
        alerts.Click+=delegate { AlertMenu().Show(alerts,0,alerts.Height); };
        Accent(primary);
        CreateCounters();
        CreateCharts();
        InitGrid();
        BindNavigation(selectMode);
    }
    void BindLiveToolbar() {
        testProbe.Click+=delegate {
            var row=Selected;
            if(row==null || !Fresh("Docker")) return;
            string uid=row.record.Str("container",row.id);
            string target=snapshot.Map("endpoints").Map(uid).Str("probeTarget");
            if(target!="") ComposeReview(this,new Obj{{"target",target},{"uid",uid},{"inspect",true}});
        };
        editFile.Click+=delegate {
            if(page=="Operations" && Board=="WUD updates") { EditRegistryLimits(true); return; }
            if(Selected==null) return;
            if(page=="Monitors") {
                var age=snapshot.Map("taskAges").Map(Selected.id);
                if(age.Count>0 && Fresh("Kuma") && Fresh("Windows") && !disconnected)
                    Edit(new Entry{id=Selected.id,record=age,cells=Selected.cells},"taskage","maxAgeMinutes");
                return;
            }
            if(page=="Compose") Edit(Selected,"config");
            else if(Selected.record.ContainsKey("savedReceipt")) DeploySaved(Selected.record.Str("target"),Selected.record);
            else EditSavedVariable(Selected.record);
        };
        serviceAlerts.Visible=false;
        serviceAlerts.Click+=delegate { using(var sheet=AlertGroupSheet(false,true)) sheet.ShowDialog(this); };
        impact.Click+=delegate { if(Selected!=null) Impact(Selected.id); };
        ownerList.Click+=delegate { if(page=="History") Navigate("History"); else FilterVariables(""); };
        views.Click+=delegate { ViewPicker(); };
        inputs.Click+=delegate {
            if(page=="Compose") { using(var editor=DeploymentSheet()) editor.ShowDialog(this); return; }
            if(page!="Media apps") { ComposeInputs(); return; }
            var row=Selected;
            if(row!=null) Edit(new Entry{id=row.id,record=row.record.Map("retries"),cells=row.cells},"media");
        };
        searchPath.Click+=delegate { ReviewPath(); };
        brief.Click+=delegate { if(Selected!=null) ComponentBrief(page=="Incidents"?Selected.record.Str("uid"):Selected.id); };
    }
    void CreateCounters() {
        for(int i=0;i<4;i++) {
            var dest=new[]{"Containers","Monitors","Incidents","Operations"}[i];
            var b=ActionButton(""); counters[i]=b;
            b.FlatAppearance.BorderSize=0; b.TextAlign=ContentAlignment.MiddleCenter;
            b.Click+=delegate {
                if(dest=="Operations") board.SelectedItem="Collectors";
                if(training) TourNavigate(dest); else Navigate(dest);
            };
            metrics.Controls.Add(b);
        }
    }
    void InitGrid() {
        grid.BorderStyle=BorderStyle.None; grid.BackgroundColor=Surface; grid.GridColor=Line;
        grid.AutoGenerateColumns=false; grid.AllowUserToAddRows=false; grid.AllowUserToDeleteRows=false;
        grid.AllowUserToResizeRows=false; grid.ReadOnly=true; grid.MultiSelect=false;
        grid.RowHeadersVisible=false; grid.SelectionMode=DataGridViewSelectionMode.FullRowSelect;
        grid.AutoSizeColumnsMode=DataGridViewAutoSizeColumnsMode.Fill;
        grid.EnableHeadersVisualStyles=false; grid.CellBorderStyle=DataGridViewCellBorderStyle.SingleHorizontal;
        grid.ColumnHeadersBorderStyle=DataGridViewHeaderBorderStyle.None;
        grid.ColumnHeadersHeightSizeMode=DataGridViewColumnHeadersHeightSizeMode.DisableResizing;
        grid.ColumnHeadersHeight=D(35); grid.RowTemplate.Height=D(33);
        grid.ColumnHeadersDefaultCellStyle=new DataGridViewCellStyle {Font=Strong,BackColor=Header,
            ForeColor=Ink,SelectionBackColor=Header,SelectionForeColor=Ink,Padding=new Padding(D(8),0,0,0)};
        grid.DefaultCellStyle=new DataGridViewCellStyle {Font=TextFont,BackColor=Surface,ForeColor=Ink,
            SelectionBackColor=Selection,SelectionForeColor=Ink,Padding=new Padding(D(8),0,0,0)};
        grid.VirtualMode=true; grid.AccessibleName="Records";
        grid.CellToolTipTextNeeded+=delegate(object s,DataGridViewCellToolTipTextNeededEventArgs e) {
            if(showOwners && e.ColumnIndex==3 && e.RowIndex>=0 && e.RowIndex<visible.Count) {
                e.ToolTipText=visible[e.RowIndex].cells[3]=="Read only"?"View all fields":"Show available controls";
                return;
            }
            if(e.RowIndex>=0 && e.RowIndex<visible.Count && e.ColumnIndex>=0) {
                var item=visible[e.RowIndex];
                string field=grid.Columns[e.ColumnIndex].HeaderText;
                if(field=="State" && item.record.Get("state")!=null) e.ToolTipText=item.record.Str("state");
                if(field=="Last run" || field=="Next run") e.ToolTipText=DateLabel(item.record.Str(field=="Last run"?"lastRun":"nextRun"),true);
                if(field=="Last result" && item.record.Get("lastResult")!=null) e.ToolTipText=SchedulerResult(item.record,true);
            }
            if(page!="Compose" || e.RowIndex<0 || e.RowIndex>=visible.Count) return;
            var row=visible[e.RowIndex];
            if(e.ColumnIndex==0) e.ToolTipText=ComposeName(row.id);
            if(e.ColumnIndex==1) e.ToolTipText=Val(row.record.Get("observed"));
            if(e.ColumnIndex==2) e.ToolTipText=Val(row.record.Get("fileValues"));
            if(e.ColumnIndex==3) e.ToolTipText=Val(row.record.Get("desired"));
            if(e.ColumnIndex==4) e.ToolTipText=UpdatePolicy(row.record.Str("policy"));
        };
        grid.CellValueNeeded+=delegate(object s, DataGridViewCellValueEventArgs e) {
            if(e.RowIndex<visible.Count && e.ColumnIndex<visible[e.RowIndex].cells.Length) e.Value=visible[e.RowIndex].cells[e.ColumnIndex];
        };
        grid.CellFormatting+=delegate(object s,DataGridViewCellFormattingEventArgs e) {
            var value=Convert.ToString(e.Value).ToLowerInvariant();
            if(page=="Verification" && e.ColumnIndex==3 && e.RowIndex>=0 && e.RowIndex<visible.Count)
                e.CellStyle.ForeColor=e.CellStyle.SelectionForeColor=Table.ValueColor("Status",visible[e.RowIndex].cells[2]);
            if(page=="Overview" && e.ColumnIndex==2 && e.RowIndex>=0 && e.RowIndex<visible.Count && visible[e.RowIndex].reports>1)
                e.Value+="  ·  "+visible[e.RowIndex].reports+" reports";
            if(page=="Media apps" && e.ColumnIndex==4 && value!="—")
                e.CellStyle.ForeColor=value=="clear"?Sea:Amber;
            if(showOwners && e.ColumnIndex==4 && e.RowIndex>=0 && e.RowIndex<visible.Count && visible[e.RowIndex].record.Yes("review"))
                e.CellStyle.ForeColor=Amber;
            if(Board=="Maintenance review" && value=="open") return;
            if(Board=="Maintenance review" && e.ColumnIndex==1 && (value=="running" || value=="queued" || value=="ambiguous")) {
                e.CellStyle.ForeColor=Amber; return;
            }
            if((value=="preflight blocked" || value=="trial failed or withheld") && (Board=="WUD updates" || Board=="Workloads"))
                e.CellStyle.ForeColor=Amber;
            if(Board=="Docker activity" && e.ColumnIndex==1 && e.RowIndex>=0 && e.RowIndex<visible.Count &&
                (visible[e.RowIndex].record.ContainsKey("reason") || value=="probe unhealthy")) e.CellStyle.ForeColor=Amber;
            if(page=="Environment" && value=="masked" && e.ColumnIndex>=2 && !showOwners) {
                e.Value="•••"; e.CellStyle.ForeColor=Hint;
            }
            if(CompareWindows && (value=="absent" || value=="both absent" || value=="unset" || value=="—")) e.CellStyle.ForeColor=Hint;
            if(value=="open" && (page=="Overview" || page=="Incidents") && e.ColumnIndex==2) e.CellStyle.ForeColor=Amber;
        };
        grid.ColumnHeaderMouseClick+=delegate(object s,DataGridViewCellMouseEventArgs e) {
            if(e.ColumnIndex<0) return;
            string field=grid.Columns[e.ColumnIndex].Name;
            reverse=field==sortField?!reverse:field.Contains("%") || (page=="Inventory" && (field=="Count" || viewFilter.Str("kind")=="process" && e.ColumnIndex>1)) ||
                Board=="Collectors" && (field=="CPU" || field=="Run time" || field=="Wait") ||
                Board=="Container resources" && e.ColumnIndex>0;
            sortField=field;
            offset=0;
            Filter(fromTop:page=="Inventory" || Board=="Container resources");
        };
        grid.CurrentCellChanged+=delegate { if(!updatingRows) Actions(); if(OverviewMap && individual) canvas.Invalidate(); };
        if(training) {
            primary.Click+=delegate { TourAction(); };
            inputs.Click+=delegate { TourAction(); };
            grid.CellContentClick+=delegate(object s,DataGridViewCellEventArgs e) {
                if(e.RowIndex>=0 && e.ColumnIndex>=0 && grid.Columns[e.ColumnIndex] is DataGridViewLinkColumn) TourAction();
            };
            grid.CellDoubleClick+=delegate(object s,DataGridViewCellEventArgs e) {
                if(e.RowIndex>=0 && e.ColumnIndex>=0 && !(grid.Columns[e.ColumnIndex] is DataGridViewLinkColumn)) TourAction();
            };
            grid.KeyDown+=delegate(object s,KeyEventArgs e) { if(e.KeyCode==Keys.Enter) { e.SuppressKeyPress=true; TourAction(); } };
            return;
        }
        grid.CellContentClick+=delegate(object s,DataGridViewCellEventArgs e) {
            if(page=="Environment" && showOwners && e.RowIndex>=0 && e.ColumnIndex==4) {
                var owner=visible[e.RowIndex];
                if(owner.record.ContainsKey("reviewTarget")) InspectOverride(owner);
                return;
            }
            if(showOwners && e.RowIndex>=0 && e.ColumnIndex==3) {
                OpenOwnerAccess(visible[e.RowIndex]);
                return;
            }
            if((page=="Settings" || page=="Environment") && !showOwners && e.RowIndex>=0 && e.ColumnIndex>=0 && grid.Columns[e.ColumnIndex].Name=="Access") {
                OpenAccess(visible[e.RowIndex]);
                return;
            }
            if(page=="Compose" && e.RowIndex>=0 && e.ColumnIndex>=0 && grid.Columns[e.ColumnIndex].Name=="Tracking") { ComposeTracking(visible[e.RowIndex]); return; }
            if(showKinds && e.RowIndex>=0 && e.ColumnIndex==0) { OpenEntry(visible[e.RowIndex]); return; }
            if(e.RowIndex<0 || e.ColumnIndex<0 || grid.Columns[e.ColumnIndex].Name!="Address") return;
            var url=Service(visible[e.RowIndex].id);
            if(url==null) { footer.Text="No current HTTPS route. Refresh to check again."; return; }
            try { Clipboard.SetText(url); footer.Text="Copied "+url; }
            catch(ExternalException) { footer.Text="Clipboard busy. Try again."; }
        };
        grid.CellDoubleClick+=delegate(object s,DataGridViewCellEventArgs e) {
            if(page=="Environment" && showOwners && e.ColumnIndex==4 && e.RowIndex>=0 && visible[e.RowIndex].record.ContainsKey("reviewTarget")) return;
            if(e.RowIndex>=0 && e.ColumnIndex>=0 && !(grid.Columns[e.ColumnIndex] is DataGridViewLinkColumn)) OpenRow();
        };
        grid.CellMouseDown+=delegate(object s,DataGridViewCellMouseEventArgs e) {
            if(page=="Containers" && e.Button==MouseButtons.Right && e.RowIndex>=0 && e.RowIndex<visible.Count)
                grid.CurrentCell=grid.Rows[e.RowIndex].Cells[0];
        };
        grid.Address=i=>Service(visible[i].id);
        grid.BaseFile=i=>i<visible.Count && visible[i].record!=null?visible[i].record.Str("path"):"";
        grid.RowMenu=i=>page=="Containers"?ContainerMenu(visible[i].id,visible[i].record,row:visible[i]):null;
        grid.KeyDown+=delegate(object s,KeyEventArgs e) {
            if(e.KeyCode!=Keys.Enter) return;
            e.SuppressKeyPress=true;
            if(page=="Compose" && grid.CurrentCell!=null && grid.CurrentCell.OwningColumn.Name=="Tracking" && Selected!=null)
                ComposeTracking(Selected);
            else if((page=="Settings" || page=="Environment") && !showOwners && grid.CurrentCell!=null && grid.CurrentCell.OwningColumn.Name=="Access" && Selected!=null)
                OpenAccess(Selected);
            else if(showOwners && grid.CurrentCell!=null && grid.CurrentCell.ColumnIndex==3 && Selected!=null)
                OpenOwnerAccess(Selected);
            else if(page=="Environment" && showOwners && grid.CurrentCell!=null && grid.CurrentCell.ColumnIndex==4 &&
                    Selected!=null && Selected.record.ContainsKey("reviewTarget"))
                InspectOverride(Selected);
            else OpenRow();
        };
        search.KeyDown+=delegate(object s,KeyEventArgs e) { if(e.KeyCode==Keys.Enter) { e.SuppressKeyPress=true; OpenRow(); } };
        environment.Click+=delegate {
            var row=Selected;
            if(page=="Overview" || page=="Incidents") {
                if(row!=null && CurrentIncident(row.record)) Inspect(row,environment.Text);
                return;
            }
            if(page=="Inventory" && row!=null && row.record.Str("kind")=="service") {
                PreviewServiceWatch(row.id); return;
            }
            if(page=="Monitors") {
                reviewOnly=!reviewOnly; offset=0; sortField=null;
                Populate(); Arrange(); return;
            }
            if(page=="Backups") Edit(new Entry{id="monitoring",record=extra.Map("limits"),cells=new[]{"Backup limits"}},"settings","backupCount");
            else if(Board=="WUD updates") EditRegistryLimits();
            else if(page=="Media apps" && row!=null) Edit(new Entry{id=row.id,record=row.record.Map("limits"),cells=row.cells},"media");
            else if(page=="Settings" && showOwners) FilterVariables("",true);
            else if(page=="Settings") Navigate("Environment",ownerId:variableOwner);
            else if(page=="Windows") Navigate("Environment",ownerId:"windows",files:true,
                selectId:row==null?"":"windows/"+row.record.Str("key"));
            else if(showOwners) FilterVariables("",true);
            else if(CompareWindows && row!=null && row.record.Str("access")=="Remove empty") PreviewEmptyOverride(row.record);
            else if(page=="Environment" && row!=null && NativeEnvironmentAction(row.record)!=null) OpenWindowsEnvironment(row.record);
            else if(page=="Environment" && row!=null && row.record.Yes("aioConsole")) OpenAioConsole();
            else if(page=="Environment" && row!=null && HasVariableSources(row.record)) ShowEnvironmentSources(row.record.Str("uid"));
            else if(page=="Environment") OpenRow();
            else if(page=="Compose" && row!=null) {
                var n=row.record;
                ComposeReview(this,new Obj{{"target",row.id},{"source",n.Str("source")},
                    {"version",n.Get("version")??0},{"values",n.Yes("sourceChanged")?new Obj():n.Map("desired")}});
            }
            else if(row!=null) Navigate("Environment",ownerId:row.id);
        };
        primary.Click+=delegate {
            if(page=="Verification") LoadSection(true);
            else if(page=="Backups" && variableOwner=="") SelectRecoveryDisk();
            else if(page=="Backups" && extra.Items("replace").Length>0) PreviewRecoveryCopy();
            else if(page=="Backups" && extra.Get("suggestedLimits")!=null) PreviewBackupLimits();
            else if(page=="Backups") PreviewRecoveryCopy();
            else if(page=="Environment" && !showOwners && Selected!=null) Inspect(Selected);
            else OpenRow();
        };
        secondary.Click+=delegate { More(); };
        review.Click+=delegate {
            if(page=="Monitors") { ManageEndpoint("",new Obj()); return; }
            if(page=="Backups") { SelectRecoveryDisk(); return; }
            if(page=="Inventory") {
                if(showKinds) Navigate("Inventory",view:new Obj{{"name","All components"}});
                else Navigate("Inventory");
                return;
            }
            if(page=="Compose") { using(var sheet=ComposeSurvey()) sheet.ShowDialog(this); return; }
            if(Board=="Container resources" || page=="Monitors" || page=="Settings" && variableOwner=="latency") {
                using(var sheet=AlertGroupSheet(Board=="Container resources")) sheet.ShowDialog(this);
                return;
            }
            if(page=="Media apps") {
                var menu=new ContextMenuStrip {Font=TextFont};
                menu.Closed+=delegate { BeginInvoke(new Action(menu.Dispose)); };
                menu.Items.Add("Display preferences",null,delegate { using(var sheet=MediaGroupSheet()) sheet.ShowDialog(this); });
                menu.Items.Add("Failed downloads",null,delegate { using(var sheet=MediaGroupSheet(true)) sheet.ShowDialog(this); });
                menu.Items.Add("RSS schedules",null,delegate { using(var sheet=RssGroupSheet()) sheet.ShowDialog(this); });
                menu.Items.Add("Release limits",null,delegate { using(var sheet=ReleaseLimitsSheet()) sheet.ShowDialog(this); });
                menu.Items.Add("Imports",null,delegate { using(var sheet=ReleaseLimitsSheet(true)) sheet.ShowDialog(this); });
                menu.Show(review,0,review.Height);
                return;
            }
            if(page=="Windows") {
                Edit(new Entry{id="user",record=extra,cells=new[]{"User preferences"}},"windows");
                return;
            }
            if(page=="Environment" && variableOwner!="") {
                expandedKeys=!expandedKeys; offset=0; Filter(); return;
            }
            reviewOnly=!reviewOnly;
            offset=0;
            review.Text=reviewOnly?"Show all":page=="Environment"?"Review":page=="Incidents"?"Open only":"Needs review";
            if(page=="Settings" && showOwners!=GroupSettings) { sortField=null; Populate(); return; }
            Filter(); Arrange();
        };
    }
    void BindNavigation(Action<int> selectMode) {
        refresh.Click+=delegate { if(training) TourAction(); else Reload(true); };
        search.TextChanged+=delegate {
            offset=0;
            if(updatingRows) return;
            if(page=="Topology map" && !wholeMap && finding!=(search.Text.Trim().Length!=0)) Populate();
            else if((page=="Inventory" && showKinds!=GroupInventory) ||
                    (page=="Environment" && showOwners!=GroupVariables) || (page=="Settings" && showOwners!=GroupSettings)) {
                sortField=null; Populate();
            }
            else Filter();
        };
        Shown+=delegate {
            SendMessage(search.Handle,0x1501,(IntPtr)1,"Filter  ·  Ctrl+F");
            if(training) return;
            if(notifications.scope!="") AlertLabel();
            Navigate(initialIncident==null?"Overview":"Incidents",selectId:initialIncident??"");
            timer.Start();
            OfferTour();
        };
        timer.Tick+=delegate {
            // Do not replace an open preferences form with unsaved edits.
            if(!training && preferences==null && Enabled && WindowState!=FormWindowState.Minimized) {
                var updated=ReadDisplay();
                if(updated!=null) {
                    ApplyDisplay(updated);
                    int selected=Array.IndexOf(Levels,display.Str("viewMode","Normal"));
                    if(selected<0) selected=1;
                    if(level!=selected) selectMode(selected);
                }
            }
            if(nextResume>0 && Now>=nextResume) AlertLabel();
            if(WindowState!=FormWindowState.Minimized || notifications.scope!="") Reload(false);
        };
        Resize+=delegate {
            bool restore=timer.Interval==15000 && WindowState!=FormWindowState.Minimized;
            timer.Interval=WindowState==FormWindowState.Minimized?15000:5000;
            if(restore) { connection.Reset(); Reload(false); }
        };
        FormClosed+=delegate(object s,FormClosedEventArgs e) {
            keepOnClose=e.CloseReason==CloseReason.UserClosing;
            StopSensors(); timer.Dispose(); connection.Dispose();
        };
        KeyDown+=delegate(object s,KeyEventArgs e) {
            if(tourHost!=null) return;
            if(training) {
                if(e.KeyCode==Keys.F1) guide.PerformClick();
                else if(e.Control && (e.KeyCode==Keys.F || e.KeyCode==Keys.P)) return;
                else if(e.KeyCode==Keys.F5) refresh.PerformClick();
                else return;
                e.SuppressKeyPress=true; return;
            }
            if(e.KeyCode==Keys.F1) ContextHelp(this,Topic);
            else if(OverviewMap && e.Alt && e.KeyCode==Keys.Left && mapLevels.Count>0) ParentGroup();
            else if(Latency && e.KeyCode==Keys.F6 && heartbeats.Visible) {
                if(heartbeats.Focused) grid.Focus(); else heartbeats.Focus();
            }
            else if(OverviewMap && e.KeyCode==Keys.F6) {
                if(canvas.Focused) grid.Focus();
                else FocusGraphSelection();
            }
            else if(e.Control && e.Shift && e.KeyCode==Keys.F) ViewPicker();
            else if(e.Control && e.KeyCode==Keys.F) { search.Focus(); search.SelectAll(); }
            else if(e.KeyData==(Keys.Control|Keys.T) && Selected!=null && (Board=="Scheduled tasks" || Board=="Task verification" ||
                page=="Inventory" && (Selected.record.Str("kind")=="task" || Selected.record.Str("kind")=="execution")))
                Inspect(Selected,"Timeline");
            else if(e.Control && e.KeyCode==Keys.K) Navigate("Settings");
            else if(e.Control && e.KeyCode==Keys.P) QuickFind();
            else if(e.Control && e.KeyCode==Keys.Oemcomma) Navigate("Preferences");
            else if(e.Control && e.KeyCode==Keys.I && page=="Containers" && Selected!=null) ComponentBrief(Selected.id);
            else if(e.Control && e.KeyCode==Keys.I && brief.Visible) brief.PerformClick();
            else if(e.Alt && e.KeyCode==Keys.Left && map.Visible) mapBack.PerformClick();
            else if(e.Control && grid.Focused && e.KeyCode==Keys.Home && priorPage.Enabled) Filter(-offset/PageSize,true);
            else if(e.Control && grid.Focused && e.KeyCode==Keys.End && nextPage.Enabled) {
                Filter(rows.Count/PageSize,true);
                if(grid.RowCount>0) grid.CurrentCell=grid[0,grid.RowCount-1];
            }
            else if(e.Control && e.KeyCode==Keys.PageDown && nextPage.Enabled) Filter(1);
            else if(e.Control && e.KeyCode==Keys.PageUp && priorPage.Enabled) Filter(-1);
            else if(e.KeyCode==Keys.F5) Reload(true);
            else if(e.KeyCode==Keys.Escape && search.Text!="") search.Clear();
            else if(e.KeyCode==Keys.Escape && viewFilter!=null) Navigate("Inventory");
            else if(e.KeyCode==Keys.Escape && page=="Environment" && !showOwners) FilterVariables("");
            else if(e.KeyCode==Keys.Escape && page=="Settings" && !showOwners) FilterVariables("");
            else if(e.KeyCode==Keys.Escape && page=="History" && variableOwner!="") Navigate("History");
            else if(e.Control && e.KeyCode>=Keys.D1 && e.KeyCode<=Keys.D5) Navigate(nav.Keys.Where(ShowPageLink).ElementAt(e.KeyCode-Keys.D1));
            else return;
            e.SuppressKeyPress=true;
        };
        content.Resize+=delegate { Arrange(); };
        Arrange();
    }

    void Arrange() {
        int w=content.ClientSize.Width-D(48), h=content.ClientSize.Height;
        if(w<D(440)) return;
        int guideWidth=D(tours.Visible?27:44);
        int titleWidth=Math.Max(D(112),Math.Min(D(420),w-D(446)-guideWidth));
        title.SetBounds(D(24),D(12),titleWidth,D(43));
        refresh.SetBounds(D(24)+w-D(88),D(18),D(88),D(32));
        find.SetBounds(D(24)+w-D(205),D(18),D(109),D(32));
        guide.SetBounds(D(24)+w-D(247),D(18),D(34),D(32));
        tours.SetBounds(D(24)+w-D(326),D(18),D(71),D(32));
        if(preferences!=null) preferences.SetBounds(D(24),D(66),w,h-D(82));
        if(tours.Visible) { find.Left+=D(96); guide.Left+=D(96); tours.Left+=D(96); }
        status.SetBounds(D(24)+titleWidth,D(16),w-titleWidth-D(217)-guideWidth,D(34)); status.TextAlign=ContentAlignment.MiddleRight;
        int top=D(66);
        if(metrics.Visible) {
            top+=ArrangeCharts(w,h,top)+D(13);
        }
        if(map.Visible) { ArrangeMap(w,top); top+=D(254); }
        toolbar.SetBounds(D(24),top,w,D(46));
        bool services=ScopedInventory && viewFilter.Str("kind")=="service";
        bool compact=(services || page=="Compose" || editFile.Visible || testProbe.Visible) && w<D(920);
        if(services) secondary.Text=compact?"Map":"Topology map";
        int right=w;
        foreach(var b in new[]{primary,editFile,testProbe,secondary,environment,serviceAlerts,impact,review,searchPath,brief,views,inputs,alerts}) if(b.Visible) {
            int size=Math.Max(D(compact?54:b==searchPath?64:90),TextRenderer.MeasureText(b.Text,Strong).Width+D(compact?18:26));
            b.SetBounds(right-size,D(5),size,D(32)); right-=size+D(8);
        }
        int width=Math.Max(D(136),Math.Min(D(239),right-D(board.Visible?238:158)));
        if(page=="Windows" || page=="Compose") width=Math.Min(right,D(239));
        if((page=="Containers" || page=="Monitors" || page=="Incidents" || page=="Overview" || page=="Media apps") && right-width<D(125)) width=right;
            if((page=="Environment" && showOwners || ScopedInventory) && right-width<D(100)) width=right;
        search.SetBounds(page=="Environment"?Math.Min(D(158),right-width):right-width,D(9),width,D(30));
        board.SetBounds(0,D(9),Math.Min(right-width-D(8),D(230)),D(30));
        grouping.SetBounds(0,D(5),D(125),D(32));
        int inset=OverviewMap?D(134):0;
        subtitle.SetBounds(inset,D(3),Math.Max(0,right-width-D(6)-inset),D(36));
        ownerList.SetBounds(0,D(5),Math.Min(D(128),right-width-D(8)),D(32));
        top+=D(48);
        grid.SetBounds(D(24),top,w,h-top-D(39));
        if(OverviewMap) ArrangeOverview(w,top,h-top-D(39));
        footer.SetBounds(D(24),h-D(35),w-D(176),D(28));
        priorPage.SetBounds(D(24)+w-D(166),h-D(34),D(87),D(29));
        nextPage.SetBounds(D(24)+w-D(72),h-D(34),D(72),D(29));
    }

    static string DataFolder {
        get { return new DirectoryInfo(Folder).Name.StartsWith("release-") &&
            !String.Equals(Root, @"C:\Program Files\HomeLab\HomeLabVisualiser\Application", StringComparison.OrdinalIgnoreCase) ? Root :
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"HomelabVisualizer"); }
    }
    class ApiError : Exception { public ApiError(string message):base(message) {} }
    sealed class CollectorClient : IDisposable {
        readonly HttpClient client = new HttpClient(new HttpClientHandler {
            AllowAutoRedirect=false, UseProxy=false, AutomaticDecompression=DecompressionMethods.GZip
        }) { Timeout=TimeSpan.FromSeconds(1800) };
        string authorization, tag;
        int port;
        void Session() {
            var info=Json.Parse(File.ReadAllText(Path.Combine(DataFolder,"session.json")));
            int nextPort=Convert.ToInt32(info["port"]);
            string hex=info.Str("protected");
            if(hex.Length>4096 || hex.Length%2!=0 || nextPort<1 || nextPort>65535) throw new InvalidDataException();
            byte[] bytes=new byte[hex.Length/2];
            for(int i=0;i<bytes.Length;i++) bytes[i]=Convert.ToByte(hex.Substring(i*2,2),16);
            authorization=Encoding.Unicode.GetString(ProtectedData.Unprotect(bytes,null,DataProtectionScope.CurrentUser));
            if(authorization.Length!=43) throw new InvalidDataException();
            port=nextPort;
        }
        public async Task<Obj> Api(string route, object body=null, bool force=false,Action<string> remember=null) {
            if(authorization==null || force) Session();
            using(var req=new HttpRequestMessage(body==null?HttpMethod.Get:HttpMethod.Post,
                "http://127.0.0.1:"+port+"/api/"+route)) {
                req.Headers.Authorization=new AuthenticationHeaderValue("Bearer",authorization);
                if(body!=null) {
                    req.Content=new StringContent(Json.Encode(body),Encoding.UTF8,"application/json");
                    req.Content.Headers.ContentType.CharSet=null;
                }
                if((route=="topology" || route=="alerts") && !force && tag!=null) req.Headers.TryAddWithoutValidation("If-None-Match",tag);
                int seconds=route=="verification/progress"?2:route=="deploy/backup"?220:route=="service/apply"?155:route=="deploy/apply"?1800:route=="config/apply"?900:route=="power/apply"?180:115;
                using(var timeout=new CancellationTokenSource(TimeSpan.FromSeconds(seconds)))
                using(var response=await client.SendAsync(req,timeout.Token).ConfigureAwait(false)) {
                    if(response.StatusCode==HttpStatusCode.NotModified) return null;
                    if(response.StatusCode==HttpStatusCode.Unauthorized) authorization=null;
                    if(response.Content.Headers.ContentLength>16777216) throw new InvalidDataException();
                    string payload=await response.Content.ReadAsStringAsync().ConfigureAwait(false);
                    if(route=="views" && body==null && response.IsSuccessStatusCode)
                        return new Obj{{"views",new JavaScriptSerializer().DeserializeObject(payload)}};
                    var data=Json.Parse(payload);
                    if(!response.IsSuccessStatusCode) throw new ApiError(data.Str("error","Request refused"));
                    if(remember!=null && data!=null && data.Count>0 && data.Items("missing").Length==0) remember(payload);
                    if(route=="topology" || route=="alerts") tag=Convert.ToString(response.Headers.ETag);
                    return data;
                }
            }
        }
        public void Reset() { authorization=tag=null; }
        public void Dispose() { client.Dispose(); }
    }
    readonly Dictionary<string,Tuple<double,string>> sectionCache=new Dictionary<string,Tuple<double,string>>();
    double cachedAt;
    Task<Obj> Api(string route,object body=null,bool force=false) {
        if(training) throw new ApiError("Sample data only. Exit the tour for live actions.");
        if(route.EndsWith("/apply") || route=="profiles" && body!=null) sectionCache.Clear();
        return connection.Api(route,body,force);
    }
    static readonly Dictionary<string,string> endpoints=new Dictionary<string,string>{
        {"Environment","environment"},{"Settings","registry"},{"Windows","windows"},{"Startup","startup"},{"Compose","compose"},
        {"Media apps","media"},{"History","history"},{"Verification","verification"},{"Backups","backups"}
    };
    void Navigate(string key,string filter="",Obj view=null,string ownerId="",string selectId="",bool files=false,bool direct=false) {
        bool openingBackups=key=="Backups" && page!=key && ownerId=="";
        if(loading!=null) { loading.Dispose(); loading=null; }
        // Move focus off the toolbar before any selected button is hidden.
        search.Focus();
        if(expandedCharts) { ClearActivity(); expandedCharts=false; chartScroll.AutoScrollPosition=Point.Empty; }
        if(key=="Topology map") wholeMap=!direct;
        if(preferences!=null) { preferences.Dispose(); preferences=null; }
        tours.Visible=!training && key=="Preferences";
        toolbar.Visible=grid.Visible=footer.Visible=refresh.Visible=key!="Preferences";
        expandedCharts=!training && (key=="Overview" && display.Yes("expandOverview") || key=="Containers" && display.Yes("expandContainers"));
        if(key=="Topology map" && wholeMap && display.Yes("spread") && !spread) {
            individual=spread=true; shift=PointF.Empty; zoom=1; spreadMode.Text="Compact"; detailMode.Text="Group nodes";
        }
        cachedAt=0;
        page=key; generation++; sortField=null; reverse=false; compareFiles=files; extra=new Obj(); mappedEditors.Clear();
        variableOwner=ownerId; environmentMatches=null; expandedKeys=allVariables=showOwners=ownerList.Visible=false;
        ownerList.Text=page=="History"?"All changes":"All owners";
        showKinds=false;
        viewFilter=view;
        if(key=="Inventory" && selectId!="" && view==null) viewFilter=new Obj{{"name","All components"}};
        restoreSelection=selectId!=""?selectId:view.Str("uid");
        offset=0;
        priorPage.Enabled=nextPage.Enabled=priorPage.Visible=nextPage.Visible=false;
        reviewOnly=key=="Verification" && selectId=="";
        bool alertsPage=Board=="Container resources" || key=="Monitors" || key=="Settings" && ownerId=="latency";
        review.Visible=key=="Monitors" && !training || alertsPage || key=="Settings" || key=="Environment" || key=="Compose" || key=="Incidents" || key=="Windows" || key=="Media apps";
        review.Text=key=="Monitors"?"New HTTP":alertsPage?"Bulk alerts":key=="Media apps"?"Bulk edit":key=="Windows"?"User settings":key=="Compose"?"Review all":key=="Environment"?"Review":key=="Incidents"?"Open only":"Needs review";
        foreach(var pair in nav) {
            pair.Value.BackColor=pair.Key==page?Line:Rail;
            pair.Value.ForeColor=pair.Key==page?Color.White:NavText;
        }
        BackupWarning();
        title.Text=CollectorCharts?"Collector performance":PageName(key);
        metrics.Visible=page=="Overview" || page=="Containers" || page=="Monitors" || CollectorCharts;
        chartRequest++; chartUid=null;
        map.Visible=page=="Topology map" && !wholeMap;
        canvas.Visible=grouping.Visible=OverviewMap;
        mapUp.Visible=OverviewMap && mapLevels.Count>0;
        board.Visible=page=="Operations"; subtitle.Visible=!board.Visible;
        activityTimer.Enabled=!training && Board=="Docker activity";
        SendMessage(search.Handle,0x1501,(IntPtr)1,page=="Topology map"?"Find component  ·  Ctrl+F":page=="Environment"?"Find variable or owner":"Filter  ·  Ctrl+F");
        updatingRows=true;
        rows.Clear(); visible.Clear(); grid.RowCount=0; grid.Columns.Clear(); search.Text=filter;
        updatingRows=false;
        search.SelectAll();
        if(key=="Preferences") {
            preferences=AppSettings(); content.Controls.Add(preferences); preferences.BringToFront();
            Arrange(); preferences.SelectNextControl(null,true,true,true,false); return;
        }
        subtitle.Text="Loading…"; footer.Text=""; Actions(); Arrange();
        if(training) { extra=TourSection(); Populate(); return; }
        if(Board=="Service reliability") ReadOperation("verification");
        else if(Board=="Maintenance review") ReadOperation("maintenance");
        else if(Board=="Docker activity") ReadOperation("activity");
        else if(endpoints.ContainsKey(page)) LoadSection(reuse:true,preferRecovery:openingBackups);
        else if(snapshot.Count!=0) Populate();
        else Reload(true);
    }
    sealed class BusyLine : Panel {
        readonly System.Windows.Forms.Timer animation=new System.Windows.Forms.Timer {Interval=55};
        readonly Label message;
        int tick,completed,total;
        readonly string suffix;
        public BusyLine(Control owner,string text,int height,string suffix="") {
            this.suffix=suffix;
            text+=suffix;
            DoubleBuffered=true;
            AccessibleRole=AccessibleRole.ProgressBar;
            AccessibleName=text;
            BackColor=Paper;
            message=Caption(text,Small,Ink);
            Controls.Add(message);
            SetBounds(0,owner.ClientSize.Height-height,owner.ClientSize.Width,height);
            Anchor=AnchorStyles.Left|AnchorStyles.Right|AnchorStyles.Bottom;
            owner.Controls.Add(this);
            BringToFront();
            animation.Tick+=delegate { tick=(tick+1)%60; Invalidate(); };
            animation.Start();
        }
        protected override void OnPaint(PaintEventArgs e) {
            base.OnPaint(e);
            int w=total>0?Width*completed/total:Math.Max(1,Width/5);
            using(var brush=new SolidBrush(Sea))
                e.Graphics.FillRectangle(brush,total>0?0:(Width-w)*Math.Abs(tick-30)/30,0,w,Math.Max(2,Height/12));
        }
        public void Report(string stage,int done,int count,string units) {
            if(IsDisposed || count<=0) return;
            total=count; completed=done;
            string text=stage+"…    "+completed+" of "+total+" "+units+suffix;
            if(text==AccessibleName) return;
            animation.Stop();
            message.Text=AccessibleName=text;
            AccessibilityNotifyClients(AccessibleEvents.NameChange,-1);
            Invalidate();
        }
        protected override void OnResize(EventArgs e) {
            base.OnResize(e);
            if(message!=null) message.SetBounds(16,3,Math.Max(0,Width-32),Math.Max(0,Height-3));
        }
        protected override void Dispose(bool disposing) {
            if(disposing) animation.Dispose();
            base.Dispose(disposing);
        }
    }
    async Task<Obj> PopupRead(Control area,string text,string route,object body=null) {
        using(var progress=new BusyLine(area,text,area is Label?area.ClientSize.Height:Math.Min(area.ClientSize.Height,D(40))))
            return await Api(route,body);
    }
    BusyLine loading;
    BusyLine BeginRead(string text) {
        if(loading!=null) loading.Dispose();
        return loading=new BusyLine(content,text,D(36),grid.RowCount>0?"    ·    Showing previous results":"");
    }

    Task<Obj> verificationRun;
    double lastVerificationAttempt;
    async Task<Obj> WatchChecks(Task<Obj> run,BusyLine progress) {
        while(!run.IsCompleted && !progress.IsDisposed) {
            await Task.WhenAny(run,Task.Delay(400));
            if(run.IsCompleted || progress.IsDisposed) break;
            try {
                var state=await Api("verification/progress");
                progress.Report(state.Str("stage"),(int)state.Num("completed"),(int)state.Num("total"),"stages complete");
            }
            catch(Exception) {
                // Progress is optional. The original verification request owns the result or error.
                break;
            }
        }
        return await run;
    }
    static bool AwaitingCheck(Obj check) {
        return check.ContainsKey("invalid") || check.Str("detail")=="Not checked in this run";
    }
    static bool NeedsVerification(Obj result) {
        if(result.Get("id")==null) return true;
        foreach(Obj check in result.Map("checks").Values) {
            string reason=check.Str("invalid");
            if(reason=="Collector unavailable" || reason=="Docker observation stale") continue;
            if(AwaitingCheck(check)) return true;
        }
        return false;
    }
    async void LoadSection(bool verify=false,bool reuse=false,bool preferRecovery=false) {
        if(verify && verificationRun!=null && !verificationRun.IsCompleted) return;
        int id=++generation;
        string route=endpoints[page];
        bool cacheable=!disconnected && !training && (route=="registry" || route=="environment" || route=="compose");
        Tuple<double,string> saved;
        cachedAt=0;
        if(reuse && cacheable && sectionCache.TryGetValue(route,out saved) && Now>=saved.Item1 && Now-saved.Item1<60) {
            cachedAt=saved.Item1;
            ShowSection(Json.Parse(saved.Item2));
            return;
        }
        sectionCache.Remove(route);
        bool checking=verify || (page=="Verification" && verificationRun!=null && !verificationRun.IsCompleted);
        subtitle.Text=checking?"Verifying…":"Reading…";
        if(checking) primary.Enabled=false;
        var progress=BeginRead(checking?"Starting verification…":page=="Settings"?"Comparing configuration with saved values…":
            page=="Verification"?"Reading verification results…":page=="Backups"?"Checking backup inventory…":
            page=="Compose"?"Reading Compose projects…":page=="Media apps"?"Checking local media connections…":"Reading "+page+"…");
        try {
            object request=page=="History" && variableOwner!=""?new {target=variableOwner}:null;
            if(preferRecovery) {
                var disks=(await Api("backups",new {action="disks"})).Rows("disks").ToArray();
                if(id!=generation || IsDisposed) return;
                if(disks.Length==1) variableOwner=disks[0].Str("id");
            }
            if(page=="Backups" && variableOwner!="") request=new {action="list",disk=variableOwner};
            if(verify) {
                lastVerificationAttempt=Now;
                verificationRun=Api(route,new {run=true});
            }
            string payload=null;
            var scan=snapshot;
            var result=checking?await WatchChecks(verificationRun,progress):
                cacheable?await connection.Api(route,null,true,text=>payload=text):await Api(route,request,true);
            if(id!=generation || IsDisposed) return;
            if(payload!=null && scan==snapshot && !disconnected && payload.Length<=2097152)
                sectionCache[route]=Tuple.Create(Now,payload);
            ShowSection(result);
            if(page=="Verification" && !checking && !training && !disconnected &&
                Now-lastVerificationAttempt>=300 && NeedsVerification(result))
                BeginInvoke(new Action(()=>{
                    if(!IsDisposed && id==generation && !training && WindowState!=FormWindowState.Minimized)
                        LoadSection(true);
                }));
        } catch(Exception ex) {
            if(id!=generation || IsDisposed) return;
            if(page=="Environment") { extra=new Obj(); Populate(); }
            subtitle.Text=checking && grid.RowCount>0?"Previous results":"Unavailable";
            footer.Text=ex is ApiError?ex.Message:checking && ex is OperationCanceledException?
                "Verification timed out. Refresh to check for saved results.":"Cannot read "+page+". Check the local collector and refresh.";
        } finally {
            progress.Dispose();
            if(checking && verificationRun!=null && verificationRun.IsCompleted) verificationRun=null;
            if(checking && !IsDisposed && id==generation) Actions();
        }
    }
    void ShowSection(Obj result) {
        if(page=="Compose") {
            mappedEditors.Clear();
            foreach(var key in result.Keys.Where(k=>result.Map(k).Yes("policyOnly")).ToArray()) {
                if(result.Map(key).Yes("mappedPolicy")) mappedEditors[key]=result[key];
                result.Remove(key);
            }
        }
        extra=result;
        Populate();
    }
    sealed class AlertSession {
        public string scope="";
        public string notifiedIncident="";
        public bool keep;
        public int quietMinutes=5;
        public int requested,shown,failed;
        public void Send(NotifyIcon icon,string incident,string message,bool test=false) {
            if(!icon.Visible) return;
            requested++;
            try {
                icon.ShowBalloonTip(test?5000:8000,test?"HLV":"HLV incidents",message,ToolTipIcon.Info);
                notifiedIncident=incident;
            } catch(System.ComponentModel.Win32Exception) { failed++; }
            catch(InvalidOperationException) { failed++; }
        }
        public readonly Dictionary<string,double> mutes=new Dictionary<string,double>();
        readonly Dictionary<string,double> cooldowns=new Dictionary<string,double>();
        readonly Dictionary<string,double> deferred=new Dictionary<string,double>();
        HashSet<string> openIds;
        public static string Check(Obj row) { return row.Str("source")+"/"+row.Str("uid"); }
        static string Id(Obj row) { return row.Str("id")+"/"+row.Str("opened"); }
        public double Until(string key) {
            double value;
            return mutes.TryGetValue(key,out value)?value:0;
        }
        public List<Obj> Changes(Obj data,double now) {
            var changes=new List<Obj>();
            if(scope=="" || data.Get("incidents")==null || data.Get("effective")==null || data.Get("collectorError")!=null) return changes;
            var previous=openIds;
            var items=data.Rows("incidents").ToArray();
            openIds=new HashSet<string>(items.Where(i=>i.Get("ended")==null).Select(Id));
            if(previous==null) return changes;
            foreach(var key in cooldowns.Where(p=>now-p.Value>=quietMinutes*60).Select(p=>p.Key).ToArray()) cooldowns.Remove(key);
            foreach(var row in items) {
                string source=row.Str("source"),id=Id(row);
                if(scope!="All" && scope!=source) continue;
                bool recovered=row.Str("outcome")=="Recovered" && previous.Contains(id);
                if(!recovered && !openIds.Contains(id)) continue;
                string check=Check(row);
                double until=Math.Max(Until(""),Until(check));
                var monitor=(source=="Kuma" || source=="Latency") && row.Str("uid").StartsWith("monitor:")?
                    data.Map("sources").Map("Kuma").Map("nodes").Map(row.Str("uid")):null;
                double observed=monitor!=null?monitor.Num("heartbeat"):row.Num(recovered?"ended":"last_seen");
                if(now<until || observed<until) {
                    if(!recovered) deferred[id]=Math.Min(now,until);
                    continue;
                }
                if(!recovered && monitor!=null && (source=="Latency"?
                    monitor.Str("state")!="up" || data.Map("sources").Map("Kuma").Map("latency").Map(row.Str("uid")).Str("status")!="Alert":
                    monitor.Str("state")!="down")) {
                    if(!previous.Contains(id) || monitor.Str("state")=="maintenance") deferred[id]=now;
                    continue;
                }
                double delayed;
                bool reminder=deferred.TryGetValue(id,out delayed);
                if(reminder && (recovered || observed<delayed || row.Num("last_seen")<delayed)) continue;
                if(!recovered && (row.Get("acknowledged")!=null || (previous.Contains(id) && !reminder))) continue;
                string key=check+"/"+recovered;
                if(cooldowns.ContainsKey(key)) continue;
                cooldowns[key]=now; deferred.Remove(id); changes.Add(row);
            }
            foreach(string id in deferred.Keys.Where(k=>!openIds.Contains(k)).ToArray()) deferred.Remove(id);
            foreach(string key in mutes.Keys.Where(k=>mutes[k]<=now).ToArray()) mutes.Remove(key);
            return changes;
        }
    }
    void AlertLabel() {
        double now=Now;
        nextResume=notifications.mutes.Values.Where(t=>t>now).DefaultIfEmpty().Min();
        string scope=notifications.scope;
        alerts.Text=scope==""?"Alerts off":notifications.Until("")>now?"Muted":scope=="All"?"Alerts on":
            scope=="Restarts"?"Restart alerts":scope=="Events"?"Event alerts":scope+" alerts";
        if(page=="Incidents") Populate();
        Arrange();
    }
    ContextMenuStrip AlertMenu() {
        var menu=new ContextMenuStrip {Font=TextFont};
        menu.Closed+=delegate { BeginInvoke(new Action(menu.Dispose)); };
        bool filtered=notifications.scope!="" && notifications.scope!="All";
        var sources=new ToolStripMenuItem(filtered?notifications.scope+" only":"One source") {Checked=filtered};
        foreach(string scope in new[]{"","All","Kuma","Latency","Docker","Restarts","Windows","Forecast","Stats","Events","WUD","Connections"}) {
            var option=new ToolStripMenuItem(scope==""?"Off":scope=="All"?"All incidents":scope+" only") {Checked=scope==notifications.scope};
            option.Click+=delegate {
                if(training || scope==notifications.scope) return;
                notifications=new AlertSession {scope=scope,quietMinutes=notifications.quietMinutes,keep=scope!="" && notifications.keep};
                AlertLabel(); Notify(tray,notifications,snapshot);
            };
            if(scope=="" || scope=="All") menu.Items.Add(option);
            else sources.DropDownItems.Add(option);
        }
        menu.Items.Add(sources);
        menu.Items.Add(new ToolStripSeparator());
        var keep=new ToolStripMenuItem("Keep alerts in tray on close") { Checked=notifications.keep,Enabled=notifications.scope!="" };
        keep.Click+=delegate { notifications.keep=!notifications.keep; };
        menu.Items.Add(keep);
        var cooldown=new ToolStripMenuItem("Cooldown   "+notifications.quietMinutes+" min");
        foreach(int minutes in new[]{1,5,15}) {
            var option=new ToolStripMenuItem(minutes+" min") { Checked=minutes==notifications.quietMinutes };
            option.Click+=delegate { notifications.quietMinutes=minutes; };
            cooldown.DropDownItems.Add(option);
        }
        menu.Items.Add(cooldown);
        var item=Selected;
        if(item!=null && (notifications.scope=="All" || notifications.scope==item.record.Str("source"))) {
            string key=AlertSession.Check(item.record);
            var selected=new ToolStripMenuItem(item.record.Str("source")+" · "+item.cells[0].Replace("&","&&"));
            foreach(int minutes in new[]{15,60,240}) {
                var duration=selected.DropDownItems.Add(minutes==15?"Mute for 15 minutes":minutes==60?"Mute for 1 hour":"Mute for 4 hours");
                duration.Click+=delegate { notifications.mutes[key]=Now+minutes*60; AlertLabel(); };
            }
            if(notifications.Until(key)>Now) {
                var resume=selected.DropDownItems.Add("Resume now");
                resume.Click+=delegate { notifications.mutes[key]=Now; AlertLabel(); };
            }
            menu.Items.Add(selected);
        }
        var active=notifications.mutes.Where(p=>p.Key!="" && p.Value>Now).ToArray();
        if(active.Length>0) {
            var resume=new ToolStripMenuItem("Resume muted check ("+active.Length+")");
            foreach(var pair in active) {
                var row=snapshot.Rows("incidents").FirstOrDefault(i=>AlertSession.Check(i)==pair.Key);
                string label=row==null?pair.Key.Split('/')[0]:row.Str("source")+" · "+DisplayName(row.Str("name"));
                var option=resume.DropDownItems.Add(label.Replace("&","&&")+"    until "+When(pair.Value));
                option.Click+=delegate { notifications.mutes[pair.Key]=Now; AlertLabel(); };
            }
            menu.Items.Add(resume);
        }
        var mute=menu.Items.Add(notifications.Until("")>Now?"End global mute":"Mute all for 1 hour");
        mute.Enabled=training || notifications.scope!="";
        mute.Click+=delegate {
            notifications.mutes[""]=notifications.Until("")>Now?Now:Now+3600;
            AlertLabel();
            if(training) TourAction();
        };
        if(training) {
            foreach(ToolStripItem option in menu.Items) option.Enabled=option==mute;
            return menu;
        }
        var test=menu.Items.Add("Test notification");
        test.Enabled=notifications.scope!="" && notifications.Until("")<=Now;
        test.Click+=delegate { notifications.Send(tray,"","Test notification. Click to open Incidents.",true); };
        if(notifications.requested>0) {
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add(new ToolStripLabel("Requested "+notifications.requested+"    Shown "+notifications.shown+"    Errors "+notifications.failed));
        }
        return menu;
    }
    static void Notify(NotifyIcon tray,AlertSession notifications,Obj data) {
        if(notifications.scope=="" || tray==null) return;
        var changes=notifications.Changes(data,Now);
        if(changes.Count>0) {
            var lines=changes.GroupBy(i=>i.Str("source")+(i.Get("ended")!=null?" recovered":" open")).Select(g=>g.Key+" · "+g.Count());
            notifications.Send(tray,changes.Count==1?changes[0].Str("id"):"",String.Join("   /   ",lines));
        }
    }
    string freshness="";
    void BackupWarning() {
        double age=Now-snapshot.Num("scannedAt");
        bool blocked=!disconnected && snapshot.Get("collectorError")==null && age>=0 &&
            age<=2*snapshot.Map("effective").Num("pollSeconds")+30 && snapshot.Map("backupCapacity").Get("blocked")!=null;
        var button=nav["Backups"];
        string reason=snapshot.Map("backupCapacity").Str("blocked");
        bool full=reason=="Backup count limit reached." || reason=="Next backup exceeds the storage limit.";
        bool rotate=blocked && full && snapshot.Map("backupCapacity").Num("replaceCount")>0;
        button.Text=!blocked?"Backups":rotate?"Backups · Rotate":full?"Backups · Full":"Backups · Blocked";
        button.ForeColor=page=="Backups"?Color.White:blocked && !rotate?Amber:NavText;
    }
    long snapshotReadMs=-1,collectorUpdateMs=-1;
    async void Reload(bool force) {
        if(training || tourHost!=null) return;
        if(force && Board=="Docker activity") { ReadOperation("activity"); return; }
        if(force && Board=="Maintenance review") { ReadOperation("maintenance"); return; }
        if(force && endpoints.ContainsKey(page)) { LoadSection(page=="Verification"); return; }
        if(reading) return;
        reading=true;
        bool fetching=true;
        var progress=force || snapshot.Count==0?BeginRead(snapshot.Count==0?"Loading local inventory…":"Refreshing "+PageName(page)+"…"):null;
        try {
            bool compact=!force && WindowState==FormWindowState.Minimized && notifications.scope!="";
            var timer=System.Diagnostics.Stopwatch.StartNew();
            var data=await Api(compact?"alerts":"topology",null,force);
            fetching=false;
            if(IsDisposed || training || tourHost!=null) return;
            if(compact) {
                if(data!=null) Notify(tray,notifications,data);
                return;
            }
            if(data!=null) {
                snapshotReadMs=timer.ElapsedMilliseconds;
                collectorUpdateMs=-1;
                sectionCache.Clear();
                snapshot=data; nodes=new Obj(); owners=new Obj();
                foreach(var source in Sources) foreach(var item in (source.Value as Obj).Map("nodes")) {
                    if(item.Key.StartsWith("host:") && source.Key!="Windows" && owners.Str(item.Key)=="Windows") continue;
                    nodes[item.Key]=item.Value; owners[item.Key]=source.Key;
                }
                Notify(tray,notifications,data);
                if(WindowState==FormWindowState.Minimized) return;
            }
            disconnected=false;
            var next=String.Join(", ",Sources.Keys.Where(k=>!Fresh(k)));
            string failure=snapshot.Str("collectorError");
            if(failure!="") {
                status.Text=failure=="Storage full"?"Storage full   ·   Scan paused":"Scan paused   ·   "+failure;
                status.ForeColor=Amber;
            } else if(Sources.Count==0) {
                status.Text="Waiting for first scan…"; status.ForeColor=Hint;
            } else {
                status.Text=Sources.Map("Windows").Map("nodes").Values.OfType<Obj>().Where(n=>n.Str("kind")=="host")
                    .Select(n=>n.Str("name")).FirstOrDefault()+"    ·    "+(next==""?"Last scan  "+When(snapshot.Get("scannedAt")):
                        next.Length>26?Sources.Keys.Count(Fresh)+" of "+Sources.Count+" collectors current":"Check  "+next);
                status.ForeColor=next==""?Hint:Amber;
            }
            if(Sources.Count==0) return;
            if(data!=null || next!=freshness) {
                if(next!=freshness) sectionCache.Clear();
                if((page=="Environment" || page=="Verification" && primary.Enabled && extra.ContainsKey("checks"))
                    && subtitle.Text!="Reading…") LoadSection();
                else if(Board=="Service reliability") ReadOperation("verification",automatic:true);
                else if(!endpoints.ContainsKey(page)) {
                    Populate();
                    if(CollectorCharts && data!=null) {
                        collectorUpdateMs=timer.ElapsedMilliseconds;
                        CollectorFooter();
                    }
                }
            }
            freshness=next;
        } catch(Exception) {
            if(IsDisposed) return;
            sectionCache.Clear();
            bool lost=fetching && !disconnected && Sources.Count>0;
            disconnected=true; connection.Reset(); status.Text="Disconnected   ·   Data may be stale"; status.ForeColor=Amber;
            if(lost && !endpoints.ContainsKey(page)) Populate();
        } finally { if(progress!=null) progress.Dispose(); reading=false; if(!IsDisposed) BackupWarning(); }
    }

    string Service(string uid) {
        if(disconnected || !Fresh("Docker") || !Fresh("Proxy") || !Fresh("DNS")) return null;
        foreach(var edge in Sources.Map("Proxy").Rows("edges")) {
            if(edge.Str("b")!=uid || edge.Str("relation")!="proxies to") continue;
            var route=nodes.Map(edge.Str("a"));
            string name=route.Str("name");
            if(route.Yes("tls") && route.Items("listeners").Contains(443) && route.Str("address")!="" &&
                System.Text.RegularExpressions.Regex.IsMatch(name,@"\A[a-z0-9-]+\.lab\.home\.arpa\z"))
                return "https://"+name+"/";
        }
        return null;
    }

    class Entry {
        public string id,searchable; public Obj record; public string[] cells; public int reports;
    }
    Entry Selected { get {
        int n=grid.CurrentCell==null?-1:grid.CurrentCell.RowIndex;
        return n>=0 && n<visible.Count?visible[n]:null;
    }}
    void Columns(string heading,params string[] names) {
        subtitle.Text=heading;
        if(grid.Columns.Cast<DataGridViewColumn>().Select(c=>c.Name).SequenceEqual(names)) return;
        grid.RowCount=0; grid.Columns.Clear();
        for(int i=0;i<names.Length;i++) {
            int index=names[i]=="Address" || names[i]=="Tracking" || ((showOwners || page=="Settings" || page=="Environment") && names[i]=="Access") || (showKinds && i==0)?grid.Columns.Add(new DataGridViewLinkColumn {
                Name=names[i],HeaderText=names[i],LinkColor=names[i]=="Tracking"?Sea:Blue,ActiveLinkColor=Sea,TrackVisitedState=false,
                LinkBehavior=names[i]=="Tracking"?LinkBehavior.AlwaysUnderline:LinkBehavior.HoverUnderline }):grid.Columns.Add(names[i],names[i]);
            var c=grid.Columns[index]; c.SortMode=DataGridViewColumnSortMode.Programmatic;
            c.FillWeight=(i==0?205:80);
            if(names[i]=="Image" || names[i]=="Details" || names[i]=="Observed value" || names[i]=="Evidence") c.FillWeight=180;
            c.MinimumWidth=D(65);
        }
    }
    void Row(string id,Obj item,params string[] cells) {
        rows.Add(new Entry { id=id,record=item,cells=cells });
    }
    bool reviewOnly,compareFiles,allVariables,showOwners,expandedKeys;
    string variableOwner="",ownerNote="";
    bool GroupVariables { get { return variableOwner=="" && !allVariables && !compareFiles && search.Text.Trim()==""; } }
    bool GroupSettings { get { return GroupVariables && !reviewOnly; } }
    IEnumerable<Entry> OverviewRows(bool group) {
        var byId=rows.ToDictionary(r=>r.id);
        var linked=new Dictionary<string,string>();
        if(group) foreach(var parent in rows) {
            var item=parent.record;
            bool report=item.Str("source")=="WUD" && item.ContainsKey("updateWindow");
            if(!report && item.Str("source")!="Events") continue;
            if(parent.cells[2]!="Open" || !CurrentIncident(item)) continue;
            foreach(var id in item.Items("related")) {
                Entry child;
                if(!byId.TryGetValue(id.ToString(),out child) || child.cells[2]!="Open") continue;
                var other=child.record;
                if(!other.Items("related").Contains(item.Get("id")) || !CurrentIncident(other)) continue;
                if(report) {
                    if(other.Str("source")!="Events" || !other.ContainsKey("updateWindow") ||
                        other.Map("updateWindow").Num("started")!=item.Map("updateWindow").Num("started")) continue;
                } else {
                    string target=other.Str("pushTarget");
                    if(other.Str("source")!="Kuma" || !target.StartsWith("task:") ||
                        !String.Equals("execution:"+target.Substring(5),item.Str("uid"),StringComparison.OrdinalIgnoreCase)) continue;
                }
                linked[child.id]=parent.id;
            }
        }
        var counts=linked.Values.GroupBy(id=>id).ToDictionary(g=>g.Key,g=>g.Count()+1);
        foreach(var row in rows) {
            if(linked.ContainsKey(row.id)) continue;
            var cells=(string[])row.cells.Clone();
            string name=nodes.Map(row.record.Str("uid")).Str("name");
            if(name==@"\HomeLab\Docker\Maintenance\CompactVirtualDisk") cells[0]="Docker disk cleanup";
            if(name==@"\Microsoft\Windows\UpdateOrchestrator\USO_UxBroker") cells[0]="Windows Update notification";
            string reason=row.record.Map("taskFailure").Str("reason");
            if(group && reason!="" && cells[1].Length>32) cells[1]=reason;
            if(Fresh("Windows") && row.record.Map("taskFailure").Map("cleanupCheck").Str("coordinator")=="Repaired")
                cells[1]="Repair installed · Last run failed";
            int count;
            counts.TryGetValue(row.id,out count);
            yield return new Entry{id=row.id,record=row.record,cells=cells,reports=count};
        }
    }
    void Filter(int step=0,bool fromTop=false) {
        if(grid.Columns.Count==0) return;
        string term=search.Text.Trim();
        string last=fromTop || Selected==null?null:Selected.id;
        int scroll=grid.FirstDisplayedScrollingRowIndex;
        IEnumerable<Entry> query=page=="Overview"?OverviewRows(term==""):rows;
        if(OverviewMap && (groupFilter!="" || mapLevels.Count>0))
            query=query.Where(r=>groupFilter==""?dots[r.id].group.id!="outside":dots[r.id].group.id==groupFilter);
        if(page=="Inventory") {
            query=query.Where(r=>MatchesView(r,term));
        } else if(page=="Environment" && term.StartsWith("=")) {
            query=query.Where(r=>String.Equals(r.cells[0],term.Substring(1),r.record.ContainsKey("uid")?StringComparison.Ordinal:StringComparison.OrdinalIgnoreCase));
        } else if(page=="Environment" && term.StartsWith("@")) {
            query=query.Where(r=>String.Equals(r.record.Str("owner"),term.Substring(1),StringComparison.OrdinalIgnoreCase) ||
                String.Equals(r.cells[1],term.Substring(1),StringComparison.OrdinalIgnoreCase));
        } else if(term.Length!=0 && (page=="Settings" || page=="Environment")) {
            string textFilter=term;
            if(term.Equals(":manage",StringComparison.OrdinalIgnoreCase) || term.StartsWith(":manage ",StringComparison.OrdinalIgnoreCase)) {
                query=query.Where(r=>r.record.Str("access","Read only")!="Read only" || r.record.ContainsKey("connectionAction") ||
                    page=="Settings" && (HasProfileAction(r.record) || IsRpPolicy(r.record)) ||
                    page=="Environment" && (NativeEnvironmentAction(r.record)!=null || r.record.Yes("aioConsole") || HasVariableSources(r.record)));
                textFilter=term.Substring(7);
            }
            var tokens=textFilter.Split(new[]{' '},StringSplitOptions.RemoveEmptyEntries);
            query=query.Where(r=>{
                string text=String.Join(" ",r.cells)+" "+(page=="Settings"?r.id:r.record.Str("access"))+" "+r.record.Str("owner")+" "+r.record.Str("label")+" "+r.record.Str("scope")+" "+r.record.Str("adapter");
                if(page=="Environment") text+=" "+r.record.Str("imageComparison")+" "+r.record.Str("imageDefault");
                return tokens.All(t=>text.IndexOf(t,StringComparison.OrdinalIgnoreCase)>=0);
            });
        } else if(term.Length!=0) query=query.Where(r=>r.cells.Any(v=>v.IndexOf(term,StringComparison.CurrentCultureIgnoreCase)>=0)
            || (Board=="Dependencies" && r.searchable.IndexOf(term,StringComparison.CurrentCultureIgnoreCase)>=0)
            || (page=="Compose" && r.id.IndexOf(term,StringComparison.OrdinalIgnoreCase)>=0)
            || (page=="History" && (r.record.Str("targetKey")+" "+r.record.Str("fingerprint")).IndexOf(term,StringComparison.OrdinalIgnoreCase)>=0)
            || ((page=="Windows" || page=="History") && (r.record.Str("key")+" "+r.record.Str("target")).IndexOf(term,StringComparison.OrdinalIgnoreCase)>=0)
            || (r.record!=null && r.record.Str("name").IndexOf(term,StringComparison.OrdinalIgnoreCase)>=0)
            || (Board=="Scheduled tasks" && (r.record.Str("lastResult")+" "+r.record.Str("principal")+" "+r.record.Str("runLevel")+" "+Val(r.record.Get("triggers"))).IndexOf(term,StringComparison.OrdinalIgnoreCase)>=0));
        if(page=="Incidents" && reviewOnly) query=query.Where(r=>r.record.Get("ended")==null);
        if(page=="Verification") {
            int stale=rows.Count(r=>AwaitingCheck(r.record));
            int count=rows.Count(r=>!AwaitingCheck(r.record) && r.record.Str("status")!="Passed");
            review.Visible=term=="" && count>0 && count<rows.Count;
            review.Text=reviewOnly?"Show all":"Needs review";
            if(review.Visible && reviewOnly && term=="") query=query.Where(r=>!AwaitingCheck(r.record) && r.record.Str("status")!="Passed");
            subtitle.Text=term!=""?"Search results":rows.Count==0?"No saved checks":stale>0?stale+" to recheck"+(count>0?" · "+count+" to review":""):count==0?"All passed":count+" to review";
        }
        if(page=="Settings" || page=="Environment") {
            if(page=="Environment") {
                bool canFilter=variableOwner=="";
                if(variableOwner!="" && term=="" && !CompareWindows) {
                    var useful=rows.Where(r=>!NameOnly(r.record)).ToList();
                    if(useful.Count>0 && useful.Count<rows.Count) {
                        canFilter=true;
                        review.Text=expandedKeys?"Hide masked":"All "+rows.Count+" rows";
                        if(!expandedKeys) query=useful;
                    }
                }
                review.Visible=canFilter;
            }
            int count=query.Count(r=>r.record.Yes("review"));
            subtitle.Text=showOwners?"By owner":compareFiles?"Declarations":count>0 || reviewOnly?count+" to review":term!=""?"Search results":page=="Environment"?"All variables":"All settings";
            if(reviewOnly) query=query.Where(r=>r.record.Yes("review"));
        }
        var col=sortField!=null?grid.Columns[sortField]:null;
        foreach(DataGridViewColumn c in grid.Columns) c.HeaderCell.SortGlyphDirection=SortOrder.None;
        if(col!=null) {
            int i=col.Index;
            var order=Comparer<string>.Create((a,b)=>{
                double x,y;
                bool left=Double.TryParse(a.TrimEnd('%'),out x),right=Double.TryParse(b.TrimEnd('%'),out y);
                if(left!=right) return left?-1:1;
                if(left) return x.CompareTo(y);
                return StringComparer.CurrentCultureIgnoreCase.Compare(a,b);
            });
            if(col.Name=="Last evidence") {
                Func<Entry,double> key=r=>page=="Incidents" || page=="Overview"?
                    r.record.Num(r.record.ContainsKey("evidenceAt")?"evidenceAt":"last_seen"):
                    r.record.Str("kind")=="coordinator"?r.record.Num("finished"):
                    Sources.Map(owners.Str(r.id)).Num("observed");
                query=reverse?query.OrderByDescending(key):query.OrderBy(key);
            }
            else if(col.Name=="Next run" || col.Name=="Last run") {
                string field=col.Name=="Next run"?"nextRun":"lastRun";
                Func<Entry,DateTime> key=r=>{
                    DateTime time;
                    return DateTime.TryParse(r.record.Str(field),Inv,System.Globalization.DateTimeStyles.AssumeLocal,out time)?
                        time.ToUniversalTime():DateTime.MinValue;
                };
                var ranked=query.OrderBy(r=>r.cells[i]=="—");
                query=reverse?ranked.ThenByDescending(key):ranked.ThenBy(key);
            }
            else if(col.Name=="Latency" || col.Name=="Response" || col.Name=="Last heartbeat" || col.Name=="Heartbeat" ||
                    col.Name=="Last event" || col.Name=="TTL" || col.Name=="RAM used / limit" ||
                    Board=="Storage and backups" && (col.Name=="Size" || col.Name=="Free") ||
                    page=="Backups" && (col.Name=="Modified" || col.Name=="MiB") ||
                    col.Name=="Observed" && (Board=="Collectors" || Board=="Recent changes")) {
                Func<Entry,double> key=r=>{
                    switch(col.Name) {
                        case "Latency": case "Response": return r.record.Num("pingMs");
                        case "Heartbeat": case "Last heartbeat": return r.record.Num("heartbeat");
                        case "Last event": return r.record.Num("lastEvent");
                        case "TTL": return r.record.Num("ttl");
                        case "RAM used / limit": return Stats.Map("samples").Map(r.id).Num("usedBytes");
                        case "Size": return r.record.Num(r.record.Str("kind")=="vhdx"?"allocatedBytes":"Size");
                        case "Free": return r.record.Num("FreeSpace");
                        case "Modified": return r.record.Num("modified");
                        case "MiB": return r.record.Num("size");
                        default: return r.record.Num("observed");
                    }
                };
                var ranked=query.OrderBy(r=>r.cells[i]=="—");
                query=reverse?ranked.ThenByDescending(key):ranked.ThenBy(key);
            }
            else if(ScopedInventory && viewFilter.Str("kind")=="process" && i>0) {
                var ranked=query.OrderBy(r=>r.cells[i]=="—");
                query=reverse?ranked.ThenByDescending(r=>r.cells[i],order):ranked.ThenBy(r=>r.cells[i],order);
            }
            else if(Board=="Container resources" && i>0) {
                Func<Entry,double> key=r=>{
                    if(col.Name=="RAM used") return Stats.Map("samples").Map(r.id).Num("usedBytes");
                    if(col.Name=="RAM cap" || col.Name=="Reserved") return r.record.Map("limits").Num(col.Name=="RAM cap"?"memory":"reservation");
                    double value;
                    return Double.TryParse(r.cells[i].TrimEnd('%'),out value)?value:-1;
                };
                var ranked=query.OrderBy(r=>r.cells[i]=="—" || r.cells[i]=="Unknown");
                query=reverse?ranked.ThenByDescending(key):ranked.ThenBy(key);
            }
            else if(Board=="Collectors" && (col.Name=="Run time" || col.Name=="CPU" || col.Name=="Wait")) {
                string field=col.Name=="Wait"?"waitMs":col.Name=="CPU"?"cpuMs":"durationMs";
                Func<Entry,double> key=r=>r.cells[i]=="—"?-1:r.record.Num(field);
                query=reverse?query.OrderByDescending(key):query.OrderBy(key);
            }
            else if(Board=="Docker activity" && (col.Name=="Received" || col.Name=="Delay")) {
                Func<Entry,double> key=r=>r.record.Num(col.Name=="Delay"?"delayMs":r.record.ContainsKey("reason")?"lastSeen":"received");
                query=reverse?query.OrderByDescending(key):query.OrderBy(key);
            }
            else query=reverse?query.OrderByDescending(r=>r.cells[i],order):query.OrderBy(r=>r.cells[i],order);
            col.HeaderCell.SortGlyphDirection=reverse?SortOrder.Descending:SortOrder.Ascending;
        }
        updatingRows=true;
        // Bound the accessibility tree as well as the painted rows. Filtering and sorting cover the entire result.
        var matches=query.ToList();
        environmentMatches=page=="Environment" && variableOwner.StartsWith("container:")?matches:null;
        if(page=="Topology map") matchedIds=matches.Select(r=>r.id).Distinct().ToArray();
        if(OverviewMap) {
            clearGroup.Visible=groupFilter!="";
            if(clearGroup.Visible) UpdateGroupButton();
            canvas.Invalidate();
        }
        int total=matches.Count;
        bool absent=false;
        if(restoreSelection!="") {
            int target=matches.FindIndex(r=>r.id==restoreSelection);
            if(target>=0) { last=restoreSelection; offset=target/PageSize*PageSize; }
            else absent=true;
            restoreSelection="";
        }
        offset=Math.Max(0,Math.Min(offset+step*PageSize,((total-1)/PageSize)*PageSize));
        visible=total>PageSize?matches.GetRange(offset,Math.Min(PageSize,total-offset)):matches;
        priorPage.Visible=nextPage.Visible=total>PageSize;
        priorPage.Enabled=offset>0;
        nextPage.Enabled=offset+visible.Count<total;
        grid.RowCount=visible.Count;
        if(absent) grid.CurrentCell=null;
        else if(visible.Count>0) {
            grid.CurrentCell=grid[0,Math.Max(0,visible.FindIndex(r=>r.id==last))];
            if(scroll>0 && scroll<visible.Count && last==Selected.id) grid.FirstDisplayedScrollingRowIndex=scroll;
        }
        updatingRows=false;
        grid.Invalidate(); Actions();
        footer.Text=total>PageSize?(offset+1)+"–"+(offset+visible.Count)+" of "+total+"    ·    Ctrl+F to filter    ·    Ctrl+PgUp / PgDn to change page":
            total==0?"No matches":total==rows.Count?total+(total==1?" result":" results"):total+" of "+rows.Count;
        if(OverviewMap && mapLevels.Count>0) {
            int neighbors=dots.Values.Count(d=>d.group.id=="outside"),members=dots.Count-neighbors;
            string range=total>PageSize?(offset+1)+"–"+(offset+visible.Count)+" of ":"";
            footer.Text=range+total+" listed    ·    "+members+(members==1?" member":" members")+"    ·    "+
                neighbors+(neighbors==1?" neighbor":" neighbors")+"    ·    "+String.Join(" › ",mapLevels.Reverse().Select(level=>level.label));
        }
        if(page=="Overview") footer.Text=rows.Count==0?"No open incidents recorded.":"";
        if(page=="Monitors") {
            var groups=Sources.Map("Kuma").Map("nodes").Values.OfType<Obj>().Where(n=>n.Str("kind")=="group" && n.Str("state")!="disabled").ToArray();
            int active=rows.Count(r=>r.record.Str("state")!="disabled");
            footer.Text=!Fresh("Kuma")?"Kuma data unavailable or stale":reviewOnly?
                total+" monitors with direct rules    ·    "+query.Count(r=>r.record.Str("state")=="maintenance")+" reporting maintenance"+
                (total>PageSize?"    ·    "+(offset+1)+"–"+(offset+visible.Count)+" of "+total:""):
                rows.Count==0?"No monitors reported":
                rows.Count(r=>r.record.Str("state")=="up")+" / "+active+" monitors up"+
                (groups.Length==0?"":"    ·    "+groups.Count(n=>n.Str("state")=="up")+" / "+groups.Length+" groups up")+
                (total>PageSize?"    ·    "+(offset+1)+"–"+(offset+visible.Count)+" of "+total:term==""?"":"    ·    "+total+" matching");
        }
        if(page=="Verification") footer.Text=rows.Count==0?"Choose Run checks to verify the current inventory.":
            "Checked "+When(extra.Get("checked"))+"    ·    v"+extra.Str("version")+"    ·    "+
            (total>PageSize?(offset+1)+"–"+(offset+visible.Count):total.ToString())+" of "+rows.Count;
        if(page=="History") {
            bool failed=extra.Str("integrity")=="Failed";
            footer.ForeColor=failed?Amber:Hint;
            footer.Text=failed?"History check failed. Changes disabled. Verify a backup.":
                (rows.Count==0?(variableOwner==""?"No changes recorded.":"No receipts for this target."):
                total+" of "+rows.Count+" recent changes"+(rows.Count==50?"    ·    Latest 50":"")+"    ·    Enter for details")+
                (extra.Str("integrity")=="Verified"?"    ·    Integrity checked":"");
        }
        if(page=="Backups") {
            footer.ForeColor=extra.Get("blocked")==null?Hint:Amber;
            var limits=extra.Map("limits").Map("values");
            string used=extra.Str("count")+" / "+limits.Str("backupCount")+" backups    ·    "+
                (extra.Num("size")/1048576).ToString("0.#")+" / "+limits.Str("backupMiB")+" MiB";
            string showing=total>PageSize?(offset+1)+"–"+(offset+visible.Count)+" of "+total:
                total!=extra.Num("count")?total+" shown":"Enter for details";
            footer.Text=used+"    ·    "+extra.Str("blocked",showing);
            if(extra.ContainsKey("disk")) footer.Text=extra.Map("disk").Str("drive")+"    ·    "+used+"    ·    "+
                extra.Str("blocked",rows.Count==0?"Ready for the first copy":showing);
            int replacing=extra.Items("replace").Length;
            if(replacing>0) {
                footer.ForeColor=Hint;
                footer.Text=(extra.ContainsKey("disk")?extra.Map("disk").Str("drive")+"    ·    ":"")+used+
                    "    ·    Review rotation to replace "+replacing+(replacing==1?" older copy":" older copies");
            }
        }
        if(page=="Settings" || page=="Environment") {
            var missing=extra.Items("missing");
            if(showOwners) footer.Text=total+" owners    ·    "+matches.Sum(r=>r.record.Num("count"))+" entries    ·    "+matches.Count(r=>r.record.Yes("review"))+" owners to review";
            else if(page=="Environment" && ownerNote!="") { footer.Text+="    ·    "+ownerNote; footer.ForeColor=Amber; }
            else if(page=="Environment" && variableOwner!="" && term=="" && total<rows.Count)
                footer.Text+="    ·    "+(rows.Count-total)+" masked entries collapsed";
            else if(page=="Environment" && variableOwner!="" && rows.Count==0)
                footer.Text=CompareWindows?"No Windows environment observations. Press F5 to refresh.":
                    compareFiles?"No declarations found for this owner.":"Owner unavailable or no variables recorded. Choose All owners to refresh your selection.";
            else if(page=="Settings" && variableOwner!="" && rows.Count==0)
                footer.Text="No supported settings found for this owner. Press F5 to refresh.";
            footer.ForeColor=missing.Length>0?Amber:Hint;
            if(missing.Length>0) footer.Text=visible.Count+" of "+rows.Count+"    ·    Unavailable    "+Val(missing)+"    ·    F5 to retry";
        } else if(page!="Backups") footer.ForeColor=Hint;
        if(viewFilter!=null) footer.Text=total+(total==1?" match":" matches")+"    ·    Esc clears the view    ·    Ctrl+Shift+F opens saved views";
        if(ScopedInventory) {
            string source=viewFilter.Str("provider");
            footer.ForeColor=Fresh(source)?Hint:Amber;
            footer.Text=(total>PageSize?(offset+1)+"–"+(offset+visible.Count)+" of ":"")+total+
                (viewFilter.Str("kind")=="process"?"    ·    ":"    ·    "+source+"    ·    ")+
                (!Fresh(source)?"Stale":Sources.Map(source).Yes("reused")?"Cached":"Observed")+
                " "+When(Sources.Map(source).Get("observed"))+
                (viewFilter.Str("kind")=="process"?"    ·    RAM / VRAM in MiB    ·    I/O in KiB/s":"    ·    Esc returns to groups");
        }
        if(showKinds) footer.Text=nodes.Count+" components    ·    Ctrl+F searches all components";
        if(CollectorCharts) CollectorFooter();
        if(Board=="WUD updates") {
            var report=Sources.Map("WUD");
            var run=report.Map("nodes").Map("coordinator:wud-v19");
            footer.Text=(Fresh("WUD")?"Registry report   ":"Stale registry report   ")+When(report.Get("reported"))+
                "    ·    Last result   "+(report.Yes("automaticUnavailable")?"Unavailable":When(run.Get("finished")));
            var api=report.Map("api");
            if(Fresh("WUD")) footer.Text+="    ·    WUD API   "+(api.Str("status")=="Connected"?
                api.Str("available")+" of "+api.Str("tracked")+" flagged":api.Str("status","Unavailable"));
            if(UpdateSchedule(run)=="Task running") footer.Text+="    ·    Running now";
            if(report.Yes("automaticUnavailable") || !Fresh("WUD")) footer.ForeColor=Amber;
        }
        if(cachedAt>0) footer.Text="Cached "+When(cachedAt)+"    ·    F5 to refresh    ·    "+footer.Text;
        if(absent) footer.Text="Selection unavailable. Choose a current result.";
        if(Board=="Maintenance review") {
            bool old=Now-extra.Num("checked")>90;
            footer.ForeColor=old?Amber:Hint;
            footer.Text=extra.Count==0?"No saved review. Choose Check maintenance.":(old?"Historical":"Last review")+"   ·   "+When(extra.Get("checked"))+"   ·   "+extra.Str("baseline");
        }
        if(Board=="Service reliability") footer.Text="Score averages observed ratios    ·    Inspect for weights and scope    ·    —  No evidence";
        if(Board=="Container resources") footer.Text=total+" containers    ·    "+(Fresh("Stats") && Fresh("Docker")?
            "Docker stats "+When(Stats.Get("observed")):"Current stats unavailable")+"    ·    Peak is sampled RAM % over the past hour";
        if(Board=="Dependencies" && rows.Count>0)
            footer.Text=total+" of "+rows.Count+" dependencies    ·    Shared resources, Compose requirements and proxy upstreams";
        if(Board=="Docker activity") {
            string state=extra.Str("status","Connecting…");
            footer.ForeColor=extra.Yes("stale") || state.StartsWith("Disconnected")?Amber:Hint;
            if(extra.Yes("stale")) footer.Text="Activity unavailable    ·    Previous events may be stale    ·    F5 to retry";
            else if(extra.Count>0) footer.Text=state+"    ·    "+(rows.Count==0?"No events recorded":total<rows.Count?footer.Text:
                extra.Items("events").Length+" events    ·    "+extra.Items("notices").Length+" stream notices");
            var delivery=extra.Map("delivery");
            if(!extra.Yes("stale") && total==rows.Count && delivery.Num("samples")>0)
                footer.Text+="    ·    P95 "+delivery.Str("p95Ms")+" ms across "+delivery.Str("samples")+" receipts";
        }
        if(Board=="Scheduled tasks" && extra.ContainsKey("observed")) footer.Text="Broker snapshot   ·   "+When(extra.Get("observed"))+"   ·   "+extra.Items("rows").Length+" of "+extra.Str("expected")+" tasks";
    }

    string Percent(Obj data,string key) {
        return data.Get(key)==null?"—":data.Num(key).ToString("0.##")+"%";
    }
    string State(string id) {
        var n=nodes.Map(id);
        string source=owners.Str(id);
        if(!Fresh(source)) return "Stale";
        string state=n.Str("state",n.Str("health","—"));
        if(source=="Network" && state=="Listen") state="Listening";
        return source=="Network" && Sources.Map(source).Yes("reused")?"Cached · "+state:state;
    }
    static string Val(object v) {
        if(v==null) return "Unset";
        if(v is bool) return (bool)v?"On":"Off";
        if(v is Obj) return String.Join("   ·   ",((Obj)v).Select(p=>p.Key+" = "+Val(p.Value)));
        if(v is object[]) return String.Join(", ",((object[])v).Select(Val));
        return Convert.ToString(v,Inv);
    }
    static string Sentence(string value) {
        return String.IsNullOrEmpty(value)?"—":Char.ToUpperInvariant(value[0])+value.Substring(1);
    }
    static readonly Dictionary<string,string> Brands=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase) {
        {"ai","AI"},{"cpu","CPU"},{"gpu","GPU"},{"aio","AIO"},{"awac","AWAC"},{"wud","WUD"},{"webui","WebUI"},{"hevc","HEVC"},
        {"dns","DNS"},{"postgres","PostgreSQL"},{"hbbr","hbbr"},{"hbbs","hbbs"},
        {"photoprism","PhotoPrism"},{"mariadb","MariaDB"},{"whispersubs","WhisperSubs"},{"coredns","CoreDNS"},{"pocketrisu","PocketRisu"},
        {"rustdesk","RustDesk"},{"qbittorrent","qBittorrent"},{"nginx","NGINX"},{"flaresolverr","FlareSolverr"}
    };
    static string ComponentName(Obj node) {
        string name=node.Str("name").Trim();
        if(node.Str("kind")=="process" && node.Str("workload")!="") return node.Str("workload")+" · "+name;
        if(node.Str("kind")=="service" && node.Str("display")!="") return DisplayName(node.Str("display"));
        if(node.Str("kind")=="monitor" || node.Str("kind")=="group") name=name.Replace(" | "," · ");
        if(node.Str("kind")=="task" || node.Str("kind")=="execution") {
            name=Regex.Replace(name,@"^\\?Custom - ","");
            const string folder=@"\Microsoft\Windows\";
            if(name.StartsWith(folder,StringComparison.OrdinalIgnoreCase)) {
                name=name.Substring(folder.Length);
                var parts=name.Split('\\');
                if(parts.Length==2 && parts[1].StartsWith(parts[0]+" ",StringComparison.OrdinalIgnoreCase)) name=parts[1];
            }
        }
        if(name.StartsWith("sha256:") && name.Length==71) return "Image "+name.Substring(7,12);
        if(node.Str("kind")=="compose" && name.Split('/').Length==2) return ComposeName("compose/"+name);
        if(node.Str("kind")!="container" && node.Str("kind")!="update") return DisplayName(name);
        return ServiceName(name);
    }
    static string ServiceName(string name) {
        return String.Join(" ",name.Split(new[]{'-','_'},StringSplitOptions.RemoveEmptyEntries)
            .Select(word=>Brands.ContainsKey(word)?Brands[word]:Sentence(word)));
    }
    static string ComposeName(string target) {
        var parts=target.Split('/');
        return ServiceName(parts[2])+(parts[2]==parts[1]?"":"   ·   "+ServiceName(parts[1]));
    }
    static string Units(string raw) {
        return Regex.Replace(raw,@"(\d+(?:\.\d+)?)([kKMGT]?i?B)\b",m=>
            Double.Parse(m.Groups[1].Value,Inv).ToString("0.##",Inv)+" "+m.Groups[2].Value);
    }
    static string DisplayName(string name) {
        if(String.IsNullOrWhiteSpace(name)) return "—";
        bool path=name.StartsWith("/") || name.StartsWith(@"\\") || (name.Length>=3 && name[1]==':' && (name[2]=='/' || name[2]=='\\'));
        if(!path && !name.Contains("\\")) return name;
        var parts=name.Split(new[]{'\\','/'},StringSplitOptions.RemoveEmptyEntries);
        if(parts.Length==0) return "Root";
        if(path && parts.Length>1)
            return parts.Last()+"   ·   "+parts[parts.Length-2];
        return String.Join("  ›  ",parts);
    }
    void SettingRows() {
        var entries=extra.Rows("rows").Where(n=>variableOwner=="" || SettingOwner(n)==variableOwner).ToArray();
        bool monitoring=variableOwner=="settings",assistant=variableOwner=="assistant",latency=variableOwner=="latency";
        title.Text=monitoring?"Visualizer settings":assistant?"Local assistant":latency?"Latency alerts":variableOwner==""?"Configuration":"Configuration   ·   "+OwnerTitle(variableOwner,entries.FirstOrDefault());
        showOwners=GroupSettings;
        if(showOwners) { SettingOwners(entries); return; }
        if(variableOwner=="dns") {
            Columns("CoreDNS","Wildcard A record","Corefile TTL","UDP and TCP","Last applied","Status","Access");
            grid.Columns[0].FillWeight=175;
            grid.Columns[3].Visible=entries.Any(n=>n.ContainsKey("lastApplied"));
            foreach(var n in entries) Row(n.Str("target")+"/ttl",n,n.Str("owner"),SettingValue(n,"stored"),
                SettingValue(n,"effective"),SettingValue(n,"lastApplied"),n.Str("status"),n.Str("access"));
            return;
        }
        if(variableOwner=="awac") {
            title.Text="AWAC";
            Columns("Model placement","Setting","Expected","Observed","Status");
            grid.Columns[1].Visible=entries.Any(n=>n.Get("expected")!=null && SettingValue(n,"expected")!=SettingValue(n,"effective"));
            grid.Columns[1].FillWeight=grid.Columns[2].FillWeight=138;
            grid.Columns[3].FillWeight=76;
            foreach(var n in entries) Row(n.Str("target")+"/"+n.Str("key"),n,LabelFor(n.Str("key")),
                SettingValue(n,"expected"),SettingValue(n,"effective"),n.Str("status"));
            return;
        }
        Columns("All settings","Setting","Owner / scope","Value","Basis","Status","Access");
        grid.Columns[1].HeaderText=variableOwner==""?"Owner / scope":variableOwner=="startup"?"Application":"Scope";
        grid.Columns[4].Visible=monitoring?entries.Any(n=>n.Str("status")!="Current"):
            variableOwner=="" || entries.Any(n=>n.Str("status")!="External" && n.Str("status")!="No draft");
        grid.Columns[0].FillWeight=165; grid.Columns[1].FillWeight=monitoring?85:147;
        grid.Columns[2].FillWeight=assistant?210:96; grid.Columns[3].FillWeight=75; grid.Columns[4].FillWeight=95;
        grid.Columns[1].Visible=!assistant && !latency;
        if(latency) {
            grid.Columns[0].HeaderText="Monitor"; grid.Columns[0].FillWeight=240; grid.Columns[2].FillWeight=145;
            grid.Columns[3].HeaderText="Latency"; grid.Columns[4].Visible=entries.Any(n=>n.Str("status")!="Default");
        }
        grid.Columns[3].MinimumWidth=D(105);
        grid.Columns[5].MinimumWidth=D(109);
        foreach(var n in entries.OrderByDescending(p=>p.Yes("review"))) {
            string key=n.Str("key"),adapter=n.Str("adapter"),owner=n.Str("owner");
            if(adapter=="windows" || adapter=="path") owner+=" · "+n.Str("scope");
            if(adapter=="compose") owner=ServiceName(owner.Split('/').Last())+" · Compose";
            if(adapter=="ram" || adapter=="config" || adapter=="restart" || adapter=="ollama") owner=ServiceName(owner);
            if(variableOwner!="" && variableOwner!="startup") owner=adapter=="ram"?"RAM alert":n.Str("scope");
            if(adapter=="media" && variableOwner=="") owner=AppName(owner);
            string field=adapter=="windows"?"stored":n.ContainsKey("effective")?"effective":n.ContainsKey("stored")?"stored":"";
            string basis=adapter=="ram" && n.Str("status")=="Default"?"Default":Sentence(field);
            if(adapter=="compose" && field=="effective") basis="Docker";
            if(adapter=="ollama") { field="creation"; basis="Docker"; }
            if(adapter=="windows" && n.Str("effectiveSource")=="Unverified") basis="Unverified";
            else if(adapter=="windows" && n.Str("scope")=="Machine" && n.Str("effectiveSource")=="User" && n.Get("stored")!=null)
                basis="Overridden";
            else if(adapter=="windows" && n.Str("scope")=="User" && n.Str("effectiveSource")=="Machine") {
                basis="Inherited"; field="effective";
            }
            if(latency) basis=n.Get("pingMs")==null?"—":n.Str("pingMs")+" ms";
            string status=n.Str("status");
            if(n.ContainsKey("connectionAction") && status=="Disconnected") status="Unlinked";
            if(adapter=="ollama") status=n.Str("trackingStatus","Matches")!="Matches"?n.Str("trackingStatus"):
                status=="Matches"?"Map matches":status=="Mismatch"?"Map differs":"Unverified";
            if(adapter=="compose" && n.Yes("review") && status!="Source changed") status=n.Str("trackingStatus",status);
            Row(n.Str("target")+"/"+key,n,adapter=="watch"?n.Str("owner"):latency || adapter=="taskage"?DisplayName(n.Str("owner")).Replace(" | "," · "):adapter=="path"?"Search path (PATH)":LabelFor(key),DisplayName(owner),
                SettingValue(n,field),basis,status,SettingAccess(n));
        }
        grid.Columns[5].Visible=!monitoring && !assistant && (!latency || entries.Any(n=>n.Str("access")!="Edit"));
        grid.Columns[3].Visible=!assistant && (!monitoring || entries.Any(n=>!n.ContainsKey("effective")));
        grid.Columns[2].HeaderText=assistant?"Selection":latency?"Alert rule":grid.Columns[3].Visible?"Value":"Effective value";
    }
    string ContainerProbe(string id) {
        if(!Fresh("Docker")) return "—";
        var node=nodes.Map(id);
        if(node.Get("lastHealth")!=null) return "Inactive";
        if(node.Get("health")!=null) return Sentence(node.Str("health"));
        var endpoint=snapshot.Map("endpoints").Map(id);
        if(endpoint.Count==0) return "No probe";
        if(!Fresh(endpoint.Str("source"))) return "Stale";
        if(endpoint.Str("status")=="Passed") return endpoint.Str("source")=="AWAC"?"HTTP OK":"API OK";
        return endpoint.Str("status");
    }
    void Populate() {
        if(page=="Preferences") return;
        rows.Clear();
        var docker=Sources.Map("Docker");
        var containers=docker.Map("nodes").Where(p=>(p.Value as Obj).Str("kind")=="container").ToArray();
        var monitors=Sources.Map("Kuma").Map("nodes").Where(p=>(p.Value as Obj).Str("kind")=="monitor").ToArray();
        var open=snapshot.Rows("incidents").Where(i=>i.Get("ended")==null).ToArray();
        if(page=="Overview") {
            counters[0].Text=Fresh("Docker")?containers.Count(p=>State(p.Key)=="running")+" / "+containers.Length+" running":"Docker stale";
            int activeMonitors=monitors.Count(p=>nodes.Map(p.Key).Str("state")!="disabled");
            counters[1].Text=Fresh("Kuma")?monitors.Count(p=>State(p.Key)=="up")+"/"+activeMonitors+" monitors up":"Kuma stale";
            counters[2].Text=open.Length+" open report"+(open.Length==1?"":"s"); counters[2].ForeColor=open.Length>0?Amber:Sea;
            counters[3].Text=Sources.Keys.Count(Fresh)+" / "+Sources.Count+" collectors";
        }
        if(page=="Containers") {
            Columns("Containers","Container","Address","State","Probe","CPU %","RAM %","Restarts","RAM used / limit");
            grid.Columns[0].FillWeight=155; grid.Columns[1].FillWeight=56; grid.Columns[7].FillWeight=190;
            grid.Columns[1].HeaderText="Link";
            foreach(DataGridViewColumn col in grid.Columns) {
                col.DefaultCellStyle.Padding=new Padding(D(4),0,0,0);
                col.HeaderCell.Style.Padding=col.DefaultCellStyle.Padding;
            }
            grid.Columns[0].MinimumWidth=D(125); grid.Columns[1].MinimumWidth=D(49);
            grid.Columns[2].MinimumWidth=D(72); grid.Columns[3].MinimumWidth=D(77);
            grid.Columns[4].MinimumWidth=D(61); grid.Columns[5].MinimumWidth=D(66);
            grid.Columns[6].MinimumWidth=D(71); grid.Columns[7].MinimumWidth=D(155);
            foreach(var p in containers.OrderBy(p=>State(p.Key)=="running" && ContainerProbe(p.Key)!="Review" && nodes.Map(p.Key).Str("health")!="unhealthy" &&
                nodes.Map(p.Key).Map("restartWindow").Str("status")!="Alert").ThenBy(p=>nodes.Map(p.Key).Str("name"))) {
                var n=(Obj)p.Value;
                var s=Fresh("Stats") && Fresh("Docker") ? Stats.Map("samples").Map(p.Key):null;
                Row(p.Key,n,ComponentName(n),Service(p.Key)!=null?"Copy":"",Sentence(State(p.Key)),ContainerProbe(p.Key),
                    Percent(s,"cpu"),Percent(s,"memory"),n.Str("restarts"),
                    Regex.Replace(Units(s.Str("usage","—")),@" ([kKMGT]?i?B) / ([\d.]+) \1$"," / $2 $1"));
            }
        } else if(page=="Topology map") {
            ShowMap();
        } else if(page=="Operations") {
            OperationRows();
        } else if(page=="Monitors") {
            bool available=Fresh("Kuma") && Sources.Map("Kuma").Yes("assignmentsAvailable");
            if(!available) reviewOnly=false;
            Columns(reviewOnly?"Direct assignments":"Uptime Kuma","Monitor","State",reviewOnly?"Maintenance rule":"Check / interval","Latency","Last heartbeat","Alert","Group");
            var rules=Sources.Map("Kuma").Map("latency");
            grid.Columns[5].Visible=rules.Values.OfType<Obj>().Any(v=>v.Get("after")!=null);
            grid.Columns[0].FillWeight=264;
            grid.Columns[1].FillWeight=70;
            grid.Columns[2].FillWeight=reviewOnly?164:122;
            grid.Columns[3].FillWeight=68;
            grid.Columns[4].FillWeight=139;
            grid.Columns[6].FillWeight=151;
            grid.Columns[6].Visible=monitors.Any(p=>nodes.Map(p.Key).ContainsKey("groupName"));
            foreach(var p in monitors.OrderBy(p=>nodes.Map(p.Key).Str("state")=="disabled"?2:State(p.Key)=="up"?1:0).ThenBy(p=>nodes.Map(p.Key).Str("name"))) {
                var n=(Obj)p.Value;
                var policy=rules.Map(p.Key);
                var assignments=n.Rows("maintenanceRules").ToArray();
                if(reviewOnly && assignments.Length==0) continue;
                string alert=policy.Get("after")==null?"—":!Fresh("Kuma")?"Stale":policy.Str("status")=="Monitoring"?
                    policy.Map("after").Str("milliseconds")+" ms":policy.Str("status");
                string check=n.Str("check").ToUpperInvariant();
                if(check=="PUSH" || check=="PORT") check=Sentence(check.ToLowerInvariant());
                string detail=reviewOnly?(assignments.Length==1?MaintenanceRule(assignments[0]):assignments.Length+" rules"):check+" · "+MonitorInterval(n);
                Row(p.Key,n,ComponentName(n),Sentence(State(p.Key)),detail,State(p.Key)!="up" || n.Get("pingMs")==null?"—":n.Str("pingMs")+" ms",When(n.Get("heartbeat")),alert,n.Str("groupName","—").Replace(" | "," · "));
            }
        } else if(page=="Incidents" || page=="Overview") {
            Columns(page=="Overview"?"Open incidents":"Incident log","Component","Details","Status","Last evidence");
            grid.Columns[0].FillWeight=page=="Overview"?202:250; grid.Columns[1].FillWeight=page=="Overview"?208:179;
            grid.Columns[2].FillWeight=page=="Overview"?124:94; grid.Columns[3].FillWeight=116;
            foreach(var i in page=="Overview"?open:snapshot.Rows("incidents")) {
                string state=i.Str("outcome",i.Get("acknowledged")==null?"Open":"Acknowledged");
                if(i.Get("ended")==null && notifications.Until(AlertSession.Check(i))>Now) state="Muted";
                if(i.Get("ended")==null && (i.Str("source")=="Kuma" || i.Str("source")=="Latency") && Fresh("Kuma") && !disconnected &&
                    nodes.Map(i.Str("uid")).Str("state")=="maintenance") state="Maintenance";
                var node=nodes.Map(i.Str("uid"));
                var run=IncidentRun(i,node);
                string detail=i.Str("symptom");
                if(node.Str("kind")=="coordinator" && CurrentIncident(i) && node.Yes("timeout")) {
                    string next=UpdateSchedule(node);
                    detail=next=="Task running"?"Running now · Previous timeout":next!=""?"Timeout · "+next:"Last attempt timed out";
                }
                if(i.ContainsKey("pushTarget") && nodes.ContainsKey(i.Str("pushTarget")) && CurrentIncident(i))
                    detail=node.Str("failureReason","Checks "+ComponentName(nodes.Map(i.Str("pushTarget"))));
                if(run!=null) {
                    string error=RunError(run);
                    if(run.Items("holds").Length>0) detail="Sync hold · "+run.Rows("holds").Last().Str("category");
                    else if(i.Map("taskFailure").Str("reason")!="") detail=i.Map("taskFailure").Str("reason")+" · "+TaskResult(error);
                    else if(error!="") detail="Task result · "+TaskResult(error);
                }
                Row(i.Str("id"),i,node.Count>0?ComponentName(node):DisplayName(i.Str("name")).Replace("Custom - ",""),detail,
                    state,When(i.Get("evidenceAt")??i.Get("last_seen")));
            }
        } else if(page=="Inventory") {
            showKinds=GroupInventory;
            if(showKinds) InventoryKinds(); else InventoryRows();
        } else if(page=="Environment") {
            updatingRows=true;
            try { EnvironmentRows(); } finally { updatingRows=false; }
        } else if(page=="Settings") {
            updatingRows=true;
            try { SettingRows(); } finally { updatingRows=false; }
        } else if(page=="Windows") {
            Columns("","Preference","Scope","Stored","New session","Source","Desired");
            grid.Columns[0].MinimumWidth=D(240); grid.Columns[3].MinimumWidth=D(111);
            grid.Columns[4].MinimumWidth=D(94); grid.Columns[5].MinimumWidth=D(94);
            var watch=Sources.Map("Windows").Map("updateWatch");
            if(watch.Count>0) {
                string policy=!Fresh("Windows")?"Stale":watch.Str("mode")=="Unavailable"?"Unavailable":
                    watch.Str("conflict")!=""?"Conflict":watch.Items("drift").Length>0?"Drift":"Matches";
                string mode=watch.Str("mode");
                string label=Fresh("Windows") && watch.Yes("restartPending")?"Windows Update · Restart pending":"Windows Update";
                Row("policy/updates",watch,label,"Machine",policy,"—",mode=="Enabled"?"Watcher on":mode=="Off"?"Watcher off":mode,"Manual");
            }
            foreach(var n in extra.Rows("rows")) Row(n.Str("target"),n,LabelFor(n.Str("key")),Sentence(n.Str("scope")),
                WindowsValue(n.Get(n.Str("scope")),n.Str("key")),WindowsValue(n.Get("effective"),n.Str("key")),n.Str("effectiveSource"),
                n.ContainsKey("desired")?WindowsValue(n.Get("desired"),n.Str("key")):"Untracked");
        } else if(page=="Startup") {
            Columns(extra.Yes("broker")?"Admin session active":"Admin session offline","Startup setting","Enabled","When","Publisher / build","State");
            grid.Columns[0].FillWeight=152; grid.Columns[1].FillWeight=70; grid.Columns[2].FillWeight=135;
            grid.Columns[3].FillWeight=120;
            foreach(var n in extra.Rows("rows")) {
                if(n.Str("key")=="wudLater") continue;
                string delay=n.Str("delay","—");
                Row(n.Str("target"),n,DisplayName(n.Str("title",n.Str("target"))),n.Yes("unavailable")?"—":Val(n.Get("enabled")),
                    delay=="PT1M"?"Sign-in + 1 min":delay=="PT2M"?"Sign-in + 2 min":delay,n.Str("publisher","—"),
                    n.Yes("unavailable")?"Unavailable":n.Str("state",n.Yes("idle")?"Idle":"Busy"));
            }
        } else if(page=="Compose") {
            Columns("Compose services","Service","Docker","Saved file","Staged","Policy","Tracking");
            grid.Columns[0].FillWeight=153; grid.Columns[1].FillWeight=220; grid.Columns[3].FillWeight=75; grid.Columns[4].FillWeight=116;
            grid.Columns[5].MinimumWidth=D(103);
            var services=extra.GroupBy(p=>ServiceName(p.Key.Split('/')[2])).OrderBy(g=>g.Key);
            foreach(var group in services) foreach(var p in group) {
                var n=p.Value as Obj;
                int count=n.Map("desired").Count;
                string policy=n.Str("policy");
                var observed=n.Map("observed");
                string values=observed.ContainsKey("PHOTOPRISM_INDEX_SCHEDULE")
                    ? "Index "+observed.Str("PHOTOPRISM_INDEX_SCHEDULE").TrimStart('@')+"  ·  "+observed.Count+" settings"
                    : String.Join("  ·  ",observed.OrderByDescending(v=>v.Key=="TZ").Select(v=>
                        (v.Key=="S6_VERBOSITY"?"s6":v.Key.EndsWith("LOG_LEVEL")?"Log":
                         v.Key.StartsWith("PHOTOPRISM_")?LabelFor(v.Key):v.Key.StartsWith("WUD_REGISTRY_")?LabelFor(v.Key).Replace(" requests",""):v.Key)+" "+v.Value));
                int saved=n.Map("fileValues").Count;
                Row(p.Key,n,group.Count()==1?group.Key:ComposeName(p.Key),values==""?"—":values,
                    saved==0?"—":n.Items("fileDifferences").Length>0?"Differs":saved==n.Map("observed").Count?"Matches":"Partial",
                    n.Yes("sourceChanged")?"Review":count==0?"Inherit":count==1?"1 key":count+" keys",
                    UpdatePolicy(policy),
                    n.Str("trackingStatus",n.ContainsKey("uid")?"Track":"Unavailable"));
            }
        } else if(page=="Media apps") {
            Columns("Applications","Application","Version","Access","Queue","Health","RSS interval");
            grid.Columns[3].FillWeight=65;
            foreach(var n in extra.Rows("apps")) Row(n.Str("app"),n,AppName(n.Str("app")),n.Str("version","—"),
                n.ContainsKey("connection")?ConnectionAccess(n):n.Yes("unavailable")?"Unavailable":n.Yes("unverified")?"Unverified":n.Yes("sourceChanged")?"Source changed":n.Yes("trackingOnly")?
                (n.Yes("drift")?"Drift":n.ContainsKey("desired")?"Tracked":"Track only"):n.Yes("supported")?"Editable":"Read only",
                n.Str("queued","—")+(n.Yes("queueWarning")?" · Review":""),MediaHealth(n),
                n.Get("rss")==null?"—":n.Map("rss").Str("effective")+" min");
        } else if(page=="History") {
            ownerList.Visible=variableOwner!="";
            subtitle.Visible=!ownerList.Visible;
            if(variableOwner!="") {
                string fallback=variableOwner.StartsWith("ram/")?"RAM alert":variableOwner;
                title.Text="History   ·   "+ReceiptName(extra.Rows("receipts").FirstOrDefault().Str("target",fallback));
            }
            Columns("Change receipts","Target","Result","Approved","Actor","Revision");
            grid.Columns[2].FillWeight=130;
            foreach(var n in extra.Rows("receipts")) {
                string label=n.Get("monitorName")==null?ReceiptName(n.Str("target")):DisplayName(n.Str("monitorName")).Replace(" | "," · ");
                Row(n.Str("fingerprint")+n.Str("id"),n,label,n.Str("outcome"),When(n.Get("approved")),DisplayName(n.Str("actor")),n.Str("id"));
            }
        } else if(page=="Verification") {
            Columns("Check results","Component","Source","Status","Evidence");
            grid.Columns[0].FillWeight=150; grid.Columns[1].FillWeight=70; grid.Columns[3].FillWeight=205;
            foreach(var p in extra.Map("checks").OrderByDescending(p=>((Obj)p.Value).Yes("review"))
                .ThenBy(p=>((Obj)p.Value).Str("name")).ThenBy(p=>((Obj)p.Value).Str("source")!="Docker")) {
                var n=(Obj)p.Value;
                string label=p.Key.StartsWith("container:") || p.Key.StartsWith("endpoint:")?ServiceName(n.Str("name")):
                    DisplayName(n.Str("name")).Replace(" | "," · ");
                string evidence=n.Str("invalid",n.Str("detail"));
                if(n.Map("endpoint").Str("status")=="Passed") evidence="No probe   ·   "+n.Map("endpoint").Str("source")+" endpoint passed";
                Row(p.Key,n,label,n.Str("source"),evidence=="Expired"?"Stale":AwaitingCheck(n)?"Recheck":n.Str("status"),evidence);
            }
        } else if(page=="Backups") {
            var disk=extra.Map("disk");
            Columns(disk.Count==0?"Local copies":disk.Str("drive")+"   Disk "+disk.Str("disk"),"Archive","Modified","MiB","Integrity","Settings","DB startup");
            grid.Columns[0].FillWeight=119; grid.Columns[2].FillWeight=59;
            grid.Columns[1].FillWeight=grid.Columns[5].FillWeight=129;
            foreach(var n in extra.Rows("rows")) {
                string name=Path.GetFileNameWithoutExtension(n.Str("name"));
                string type=name.StartsWith("homelab-")?(disk.Count==0?"Local":"Recovery copy"):name.Replace("pre-release-","Before ").Replace("verified-","Release ").Replace("-rev"," · r");
                var coverage=n.Map("coverage");
                bool failed=n.Map("result").Yes("failed"),checkedFile=n.Get("result")!=null;
                string state=!checkedFile || failed?"—":coverage.Count==0?"Recheck":
                    coverage.ContainsValue("Differs")?"Differs":coverage.ContainsValue("Unknown")?"Partial":"Matches";
                Row(n.Str("name"),n,type,ArchiveTime(n.Get("modified")),(n.Num("size")/1048576).ToString("0.00"),
                    n.Str("digestStatus",!checkedFile?"Unchecked":failed?"Failed":"Cached"),state,n.Map("result").Map("startup").Str("status","—"));
            }
        }
        Filter(); Arrange();
    }
    void Actions() {
        if(training) { TourActions(); if(metrics.Visible && snapshot.Count>0) PlotSelection(); return; }
        var r=Selected;
        alerts.Visible=page=="Incidents";
        bool serviceList=ScopedInventory && viewFilter.Str("kind")=="service";
        serviceAlerts.Visible=serviceList || page=="Settings" && variableOwner=="watch";
        serviceAlerts.Enabled=!disconnected && Fresh("Windows");
        impact.Visible=page=="Containers" || serviceList;
        impact.Enabled=r!=null && !disconnected && Fresh(serviceList?"Windows":"Docker");
        views.Visible=page=="Inventory";
        inputs.Text=page=="Compose"?"Deploy…":page=="Media apps"?"Retries":"Inputs";
        inputs.Visible=page=="Compose" || page=="Environment" && showOwners && extra.Items("inputs").Length>0;
        searchPath.Visible=page=="Windows";
        bool savedChange=(page=="Environment" || page=="Settings") && !showOwners && r!=null && r.record.ContainsKey("savedReceipt");
        editFile.Text=savedChange?"Deploy saved…":page=="Operations"?"Edit limits":"Edit file";
        editFile.Visible=savedChange || page=="Compose" || ((page=="Environment" || page=="Settings") && !showOwners &&
            rows.Any(item=>item.record.ContainsKey("fileValue")));
        editFile.Enabled=savedChange?Fresh("Docker") && !disconnected:r!=null && (page=="Compose"?r.record.Map("fileValues").Count>0:r.record.ContainsKey("fileValue"));
        testProbe.Visible=(page=="Containers" || page=="Verification") && r!=null &&
            snapshot.Map("endpoints").Map(r.record.Str("container",r.id)).ContainsKey("probeTarget");
        testProbe.Enabled=Fresh("Docker");
        brief.Visible=page=="Inventory" || page=="Monitors" || page=="Incidents" || page=="Topology map" && !wholeMap ||
            (page=="Operations" && Board!="Maintenance review" && Board!="Collectors" && Board!="Recent changes" && Board!="Docker activity");
        brief.Enabled=r!=null && nodes.ContainsKey(page=="Incidents"?r.record.Str("uid"):r.id);
        environment.Text=page=="Compose"?"Check impact":page=="Windows"?"Compare scopes":"Environment";
        environment.Visible=page=="Containers" || page=="Environment" || page=="Compose" || page=="Windows";
        environment.Enabled=page=="Windows" || r!=null && (page!="Compose" || r.record.ContainsKey("uid"));
        if((page=="Overview" || page=="Incidents") && r!=null && CurrentIncident(r.record)) {
            var check=nodes.Map(r.record.Str("uid"));
            if(check.Str("kind")=="coordinator" && check.Yes("timeout")) {
                environment.Visible=true; environment.Text="Check waits";
            } else if(String.Equals(check.Str("name"),@"\HomeLab\Applications\AWAC\MaintainWhisperSubsMonitoring",StringComparison.OrdinalIgnoreCase)) {
                environment.Visible=true; environment.Text="Check sync";
            }
        }
        if(serviceList) {
            environment.Visible=true;
            environment.Enabled=impact.Enabled;
            environment.Text=r!=null && Watched(r.id)?"Unwatch":"Watch";
        }
        if(page=="Backups") {
            review.Visible=variableOwner!=""; review.Text="Data folder";
            environment.Visible=true; environment.Text="Limits";
            environment.Enabled=extra.ContainsKey("limits");
        }
        if(page=="Settings") {
            ownerList.Visible=!showOwners && (variableOwner!="" || allVariables || reviewOnly);
            subtitle.Visible=!ownerList.Visible;
            review.Visible=variableOwner=="latency" || reviewOnly || rows.Any(item=>item.record.Yes("review"));
            environment.Visible=showOwners || variableOwner.StartsWith("container:") || variableOwner=="windows";
            environment.Enabled=true;
            if(showOwners) environment.Text="All fields";
        }
        if(page=="Containers" || page=="Monitors") title.Text=r==null?page:r.cells[0];
        if(metrics.Visible) PlotSelection();
        bool rotate=page=="Backups" && extra.Items("replace").Length>0;
        bool increase=page=="Backups" && !rotate && extra.Get("suggestedLimits")!=null;
        primary.Text=OverviewMap?"Direct links":page=="Topology map"?"Focus":page=="Settings"?(variableOwner=="settings" || variableOwner=="assistant" || variableOwner=="latency"?"Edit":"Open"):page=="Verification"?"Run checks":page=="Backups"?(increase?"Preview increase":"Create backup"):
            page=="Windows" && r!=null && (r.id=="policy/updates" || r.record.Str("effectiveSource")=="Unverified")?"Inspect":
            page=="Windows" && r!=null && r.record.Str("scope")=="machine"?"Preview":
            page=="Windows" || page=="Startup"?"Edit":page=="Compose"?"Edit draft":page=="Media apps"?"Preferences":"Inspect";
        if(rotate) primary.Text="Review rotation";
        primary.Enabled=page=="Backups"?extra.ContainsKey("rows") && (rotate || increase || extra.Get("blocked")==null):r!=null || page=="Verification";
        if(page=="Backups" && variableOwner=="") { primary.Text="Open F: backups"; primary.Enabled=!backupBusy; }
        if(page=="Verification" && verificationRun!=null && !verificationRun.IsCompleted) primary.Enabled=false;
        if(page=="Settings" && variableOwner=="latency" && r!=null && r.record.Str("access")=="Read only") primary.Enabled=false;
        if(page=="Startup" && r!=null) {
            var item=r.record;
            primary.Text=item.Yes("unavailable")?"Inspect":!item.Yes("idle") || item.Yes("sourceChanged") ||
                item.Str("outcome")=="Recovery required"?"Track":item.Yes("brokerReady")?"Edit":"Preview";
            primary.Enabled=item.Str("outcome")!="Pending";
        }
        secondary.Text=page=="Topology map"?"Inspect":page=="Settings"?(showOwners?"":"Details"):page=="Environment"?"Compare files":page=="Compose"?"Bulk editor":page=="Media apps"?
            (r!=null && r.record.ContainsKey("connection")?ConnectionAction(r.record):"Health & jobs"):
            page=="Verification" && r!=null && r.record.Str("source")=="Media" && r.id.Contains(":")?"Media apps":
            page=="Startup" || page=="Windows"?"Admin session":
            page=="Inventory"?"Topology map":page=="Incidents"?(r!=null && r.record.Get("acknowledged")!=null?"Unacknowledge":"Acknowledge"):page=="Backups"?"Check archive":
            page=="Overview"?"Incident history":page=="History"?"Preview restore":page=="Containers"?"Manage ▾":page=="Monitors"?"Latency alert":"";
        if(page=="Settings" && !showOwners && r!=null && r.record.Str("adapter")=="awac") {
            primary.Text=IsRpPolicy(r.record)?"Edit RP limits":"Inspect";
            secondary.Text="Model profile ▾";
        }
        if(page=="Settings" && !showOwners && r!=null && r.record.Str("adapter")=="ollama")
            primary.Text=r.record.Str("access")=="Read only"?"Inspect":"Compare";
        if(page=="Settings" && !showOwners && r!=null && r.record.Str("adapter")=="watch") primary.Text="Unwatch";
        if(page=="Settings" && !showOwners && r!=null && r.record.ContainsKey("connectionAction"))
            primary.Text=r.record.Yes("trackingOnly")?"Track":r.record.Str("connectionAction");
        secondary.Visible=secondary.Text!="";
        if(page=="Inventory") {
            if(serviceList) brief.Visible=false;
            review.Visible=showKinds || viewFilter!=null;
            review.Text=showKinds?"Show all":"By kind";
            if(showKinds) {
                primary.Text="Open";
                secondary.Visible=brief.Visible=false;
            }
            Arrange();
        }
        if(page=="Verification") {
            if(r!=null && r.record.Str("source")!="Media") {
                string key=r.record.Str("container",r.id);
                if(nodes.ContainsKey(key)) {
                    secondary.Text=key.StartsWith("dns:")?"DNS record":key.StartsWith("proxy:")?"Proxy route":
                        key.StartsWith("monitor:")?"Monitor":"Container";
                    secondary.Visible=true;
                }
            }
            Arrange();
        }
        secondary.Enabled=page=="Overview" || page=="Windows" || page=="Startup" || r!=null && (page!="Incidents" || r.record.Get("ended")==null);
        if(page=="Containers") Arrange();
        if(page=="Backups") {
            secondary.Visible=secondary.Enabled;
            if(backupBusy) primary.Enabled=secondary.Enabled=false;
        }
        if(page=="History") {
            secondary.Enabled=r!=null && (r.record.Str("restore")!="" || r.record.Yes("recover"));
            if(r!=null && r.record.Yes("recover")) secondary.Text="Review recovery";
            if(r!=null && r.record.Num("batchSize")>1) secondary.Text="Preview group restore";
            Arrange();
        }
        if(page=="Monitors") {
            environment.Visible=true;
            environment.Text=reviewOnly?"Show all":"Maintenance";
            if(r!=null && snapshot.Map("taskAges").ContainsKey(r.id)) {
                editFile.Text="Task age";
                editFile.Visible=true;
                editFile.Enabled=Fresh("Windows") && Fresh("Kuma") && !disconnected;
            }
            environment.Enabled=Fresh("Kuma") && Sources.Map("Kuma").Yes("assignmentsAvailable");
            bool saved=r!=null && Sources.Map("Kuma").Map("latency").Map(r.id).Get("after")!=null;
            secondary.Enabled=r!=null && !disconnected && (saved || r.record.Get("latencyKey")!=null &&
                State(r.id)=="up" && r.record.Get("pingMs")!=null && Fresh("Kuma"));
        }
        if(page=="Operations") {
            if(Board=="WUD updates") {
                environment.Visible=true; environment.Text="Draft limits";
                editFile.Visible=true; editFile.Enabled=Fresh("Docker") && !disconnected;
                environment.Enabled=Fresh("Docker") && !disconnected;
            }
            if(Board=="Dependencies") primary.Text="Trace impact";
            secondary.Text=Board=="Collectors"?"Docker activity":Board=="Docker activity"?"Container":Board=="Maintenance review"?"Check maintenance":Board=="Scheduled tasks"?"Protected tasks":
                Board=="Container resources"?"RAM alert":"Topology";
            secondary.Visible=Board!="Recent changes";
            secondary.Enabled=Board=="Collectors" || Board=="Maintenance review" || Board=="Scheduled tasks" ||
                (r!=null && nodes.ContainsKey(Board=="Docker activity"?r.record.Str("uid"):r.id));
            if(Board=="WUD updates" && r!=null && r.record.Str("kind")=="coordinator") {
                secondary.Text="Edit times"; secondary.Enabled=!disconnected && Fresh("Windows");
            }
            if(Board=="WUD updates" && r!=null && r.record.Str("kind")=="update") {
                secondary.Text="Configuration"; secondary.Enabled=UpdateMatch(r.id)!=null;
            }
        }
        if(page=="Environment") {
            string access=r==null?"Read only":r.record.Str("access","Read only");
            if(showOwners) primary.Text="Open";
            bool scoped=variableOwner.StartsWith("container:");
            secondary.Text=showOwners && extra.Items("files").Length>0?"Source files":scoped?"Files ▾":compareFiles?"Variables":variableOwner=="windows"?"Compare scopes":"Compare files";
            environment.Text=showOwners?"All variables":access=="Draft"?"Edit draft":access=="Track + export"?"Compare":access=="Tracking only" || access=="Adopt only"?"Track":access=="Preview"?"Preview":CompareWindows?"Edit user":"Edit";
            if(CompareWindows && access=="Remove empty") environment.Text="Remove empty";
            else if(!showOwners && r!=null && IsWindowsPath(r.record)) environment.Text="Review PATH";
            else if(!showOwners && r!=null && NativeEnvironmentAction(r.record)!=null) {
                environment.Visible=true; environment.Text=NativeEnvironmentAction(r.record);
            }
            else if(!showOwners && r!=null && r.record.Yes("aioConsole")) { environment.Visible=true; environment.Text="AIO console"; }
            else if(!showOwners && r!=null && HasVariableSources(r.record)) environment.Text="Source files";
            else if(!showOwners && access=="Read only") environment.Visible=false;
            environment.Enabled=environment.Visible;
            secondary.Enabled=scoped?environmentMatches!=null:variableOwner=="windows"?extra.ContainsKey("windowsScopes"):
                compareFiles || variableOwner=="" || rows.Any(item=>item.record.Items("declarations").Length>0);
            ownerList.Visible=!showOwners && (variableOwner!="" || allVariables || compareFiles);
            subtitle.Visible=!ownerList.Visible;
            Arrange();
        }
        if(page=="Media apps") {
            inputs.Visible=r!=null && r.record.Map("retries").Yes("supported");
            environment.Text="Release limits";
            environment.Visible=r!=null && r.record.Map("limits").Yes("supported");
            if(r!=null && !r.record.Yes("supported")) primary.Text=r.record.Yes("trackingOnly")?"Review values":"Inspect";
            secondary.Enabled=r!=null && (r.record.ContainsKey("connection") || r.record.ContainsKey("health"));
            secondary.Visible=secondary.Enabled;
            Arrange();
        }
    }
}
