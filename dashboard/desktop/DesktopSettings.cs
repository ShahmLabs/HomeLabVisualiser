using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;
using Obj = System.Collections.Generic.Dictionary<string,object>;

partial class Dashboard {
    string EnvironmentOwner(Obj row) {
        string uid=row.Str("uid");
        return nodes.ContainsKey(uid)?ComponentName(nodes.Map(uid)):row.Str("owner");
    }
    static bool NameOnly(Obj row) {
        if(row.Yes("review") || row.Str("access")!="Read only" || row.ContainsKey("inputs")) return false;
        string status=row.Str("status");
        if(status=="Name only") return true;
        if(row.Str("observed")!="Masked") return false;
        return status=="No declaration" || status=="Added at creation" || (status=="Masked" &&
            (row.Items("declarations").Length==0 || (row.Str("declared")=="masked" && row.Items("declarations").Length==1)));
    }
    static string SettingOwner(Obj field) {
        if(field.Str("target")=="startup/wudLater") return "coordinator:wud-v19";
        if(field.Str("containerUid")!="") return field.Str("containerUid");
        string adapter=field.Str("adapter");
        if(adapter=="path") return "windows";
        return adapter=="media" || adapter=="compose"?field.Str("target"):adapter;
    }
    string OwnerTitle(string id,Obj field) {
        if(id=="taskage") return "Kuma task age";
        if(id=="wsl") return "WSL 2";
        if(id=="dns") return "CoreDNS";
        if(id=="latency") return "Latency alerts";
        if(id=="watch") return "Service alerts";
        if(nodes.ContainsKey(id)) return ComponentName(nodes.Map(id));
        if(id=="settings") return "HLV";
        if(id=="awac") return "AWAC";
        if(id=="startup") return "Startup";
        if(id=="windows") return "Windows";
        if(field==null) return "Unavailable";
        if(field.Str("adapter")=="media") return AppName(field.Str("owner"));
        if(field.Str("adapter")=="compose") return ComposeName(field.Str("target"));
        return ServiceName(field.Str("owner"));
    }
    void SettingOwners(Obj[] entries) {
        Columns("By owner","Owner","Fields","Scopes","Access","Review");
        grid.Columns[0].FillWeight=150; grid.Columns[1].FillWeight=50;
        grid.Columns[2].FillWeight=205; grid.Columns[3].MinimumWidth=D(154); grid.Columns[4].FillWeight=110;
        var groups=entries.GroupBy(SettingOwner).Where(g=>g.Key=="latency" || g.Any(n=>n.Str("status")!="Default"))
            .OrderByDescending(g=>g.Any(n=>n.Yes("review"))).ThenByDescending(g=>g.Key=="settings")
            .ThenBy(g=>OwnerTitle(g.Key,g.First()));
        foreach(var group in groups) {
            var issues=group.Where(n=>n.Yes("review")).Select(n=>n.Str("status")).Distinct().ToArray();
            var scopes=group.Select(n=>n.Str("adapter")=="ram"?"RAM alert":n.Str("scope")).Distinct();
            Row(group.Key,new Obj{{"review",issues.Length>0},{"count",group.Count()}},OwnerTitle(group.Key,group.First()),
                group.Count().ToString(),String.Join(", ",scopes),group.Key=="awac"?"Model profile":OwnerAccess(group),issues.Length>0?String.Join(", ",issues):"—");
        }
    }
    static bool HasProfileAction(Obj n) {
        return n.Str("adapter")=="awac" && n.Str("scope")=="Placement";
    }
    static string SettingAccess(Obj n) {
        if(IsRpPolicy(n)) return "Edit RP limits";
        if(HasProfileAction(n)) return "Model profile";
        if(n.Yes("aioConsole")) return "AIO console";
        if(n.ContainsKey("connectionAction")) return n.Str("connectionAction");
        if(n.ContainsKey("savedReceipt")) return "Deploy saved";
        if(n.Str("adapter")=="config" && n.Yes("canRecreate")) return "File + deploy";
        if(!n.ContainsKey("fileValue")) return n.Str("access","Read only")=="Read only"?"Inspect":n.Str("access");
        return n.Yes("canRecreate")?"File + deploy":"File + draft";
    }
    static string OwnerAccess(IEnumerable<Obj> group) {
        var controls=group.Select(n=>n.Str("connectionAction",n.ContainsKey("fileValue")?"Edit":n.Str("access","Read only"))).Where(a=>a!="Read only").ToArray();
        if(controls.Length==0) return "Read only";
        int edits=controls.Count(a=>a=="Edit"), previews=controls.Count(a=>a=="Preview");
        if(edits==controls.Length) return edits+" editable";
        if(previews==controls.Length) return previews+" preview";
        if(edits+previews==controls.Length) return edits+" edit · "+previews+" preview";
        if(controls.All(a=>a=="Draft")) return "Stage "+controls.Length+(controls.Length==1?" key":" keys");
        return controls.Distinct().Count()==1?controls[0]:controls.Length+" controls";
    }
    static string VariableSource(string source) {
        return source=="environment"?"Compose":source=="env_file"?"Env file":source=="interpolation candidate"?"Interpolation candidate":source;
    }
    static string SourceStatus(string status) {
        return status=="Outside allowed roots"?"Outside scan folders":status;
    }
    void EnvironmentRows() {
        showOwners=GroupVariables;
        var entries=extra.Rows("rows").Where(n=>variableOwner=="" || n.Str("uid","windows")==variableOwner).ToArray();
        ownerNote="";
        title.Text=variableOwner==""?"Environment":variableOwner=="windows"?(CompareWindows?"Windows scopes":"Windows variables"):
            entries.Length>0?EnvironmentOwner(entries[0]):"Unavailable";
        if(showOwners) {
            Columns("By owner","Owner","Entries","Compared","Access","Review");
            grid.Columns[0].FillWeight=180; grid.Columns[1].FillWeight=68;
            grid.Columns[2].MinimumWidth=D(97); grid.Columns[3].MinimumWidth=D(154); grid.Columns[4].FillWeight=165;
            foreach(var group in entries.GroupBy(n=>n.Str("uid","windows")).OrderByDescending(g=>g.Any(n=>n.Yes("review"))).ThenBy(g=>EnvironmentOwner(g.First()))) {
                var first=group.First();
                int compared=group.Count(n=>n.ContainsKey("comparison") && n.Str("comparison")!="Not compared"
                    || n.Str("status")=="Matches" || n.Str("status")=="Differs" || n.Str("status")=="Both empty"
                    || n.Str("status")=="Matches image" || n.Str("status")=="Overrides image");
                var issues=group.Where(n=>n.Yes("review")).Select(EnvironmentStatus).Distinct().ToArray();
                string reason=String.Join(", ",issues);
                if(reason=="Partial" && first.Map("gaps").Count>0) reason=String.Join(", ",first.Map("gaps").Keys.Select(SourceStatus));
                var owner=new Obj{{"review",issues.Length>0},{"count",group.Count()}};
                if(first.Map("gaps").Count>0 && Fresh("Docker") && !disconnected && !extra.Items("missing").Contains("Docker")) {
                    var project=extra.Rows("deployment").FirstOrDefault(d=>d.Str("uid")==group.Key && d.ContainsKey("reviewTarget"));
                    if(project!=null) {
                        owner["reviewTarget"]=project.Str("reviewTarget");
                        reason="Inspect override →";
                    }
                }
                if(first.ContainsKey("stack")) owner["managedService"]=first;
                if(first.Yes("aioConsole")) owner["aioConsole"]=true;
                string access=owner.ContainsKey("managedService")?"Service settings":owner.Yes("aioConsole")?"AIO console":OwnerAccess(group);
                if(access=="Read only" && HasVariableSources(first)) access="Source files";
                Row(group.Key,owner,EnvironmentOwner(first),
                    group.Count().ToString(),compared.ToString(),access,reason==""?"—":reason);
            }
        } else if(CompareWindows) {
            Columns("Windows scopes","Variable","Owner","Machine","User","New session","Probe","Source","Collector");
            grid.Columns[0].FillWeight=195;
            grid.Columns[2].MinimumWidth=D(80);
            foreach(DataGridViewColumn column in grid.Columns) column.DefaultCellStyle.Padding=new Padding(D(4),0,0,0);
            grid.Columns[4].MinimumWidth=D(109);
            grid.Columns[6].MinimumWidth=D(96);
            grid.Columns[7].MinimumWidth=D(116);
            grid.Columns[7].ToolTipText="Running collector compared with a new Windows session";
            foreach(var n in extra.Rows("windowsScopes").OrderByDescending(n=>n.Str("collectorComparison")=="Differs")
                .ThenByDescending(n=>n.Yes("typed")).ThenBy(n=>n.Str("key"))) {
                Row("windows/"+n.Str("key"),n,n.Str("key"),"Windows",WindowsValue(n.Get("machine"),n.Str("key")),WindowsValue(n.Get("user"),n.Str("key")),
                    WindowsValue(n.Get("session"),n.Str("key")),n.Str("probe"),n.Str("status")=="Name only"?"—":n.Str("status")=="Empty override"?"Empty entry":n.Str("status"),n.Str("collectorComparison","Unknown"));
            }
        } else if(compareFiles) {
            Columns("Declarations","Variable","Owner","File","Declared","Docker","Status");
            grid.Columns[0].FillWeight=120; grid.Columns[1].FillWeight=132; grid.Columns[2].FillWeight=149;
            grid.Columns[3].MinimumWidth=grid.Columns[4].MinimumWidth=D(105);
            grid.Columns[5].MinimumWidth=D(111);
            foreach(var n in entries.Where(n=>n.ContainsKey("uid")).OrderByDescending(n=>n.Yes("review")).ThenBy(NameOnly).ThenBy(n=>n.Str("key"))) {
                int index=0;
                foreach(var d in n.Rows("declarations")) {
                    string id=n.Str("uid")+"/"+n.Str("key")+"/"+index++;
                    string rank=d.Str("rank"),state=n.Str("status");
                    if(state!="Stale" && state!="Partial" && rank!="Highest observed") state=rank;
                    Row(id,n,n.Str("key"),EnvironmentOwner(n),DisplayName(d.Str("path")).Split('·')[0].Trim(),
                        Declaration(d),SettingValue(n,"observed"),state=="Masked"?"Not compared":state);
                }
            }
        } else {
            bool single=variableOwner!="" && entries.Length>0;
            bool container=single && entries[0].ContainsKey("uid");
            bool image=container && entries[0].ContainsKey("imageDefault");
            bool mapped=container && entries.Any(n=>n.ContainsKey("mapStatus"));
            Columns("All variables","Variable","Owner",image?"Image":"Source",mapped?"Config":"Declared",container?"At creation":"Observed","Status","Access");
            grid.Columns[6].MinimumWidth=D(108);
            grid.Columns[0].FillWeight=178; grid.Columns[1].FillWeight=122;
            grid.Columns[2].FillWeight=103; grid.Columns[5].FillWeight=112;
            if(variableOwner=="windows") grid.Columns[0].FillWeight=300;
            grid.Columns[2].Visible=image || !container || entries.Any(n=>n.Str("source")!="Docker");
            grid.Columns[3].Visible=mapped || !single || entries.Any(n=>n.ContainsKey("declared"));
            if(container) grid.Columns[5].MinimumWidth=D(mapped?126:143);
            if(mapped) {
                grid.Columns[0].FillWeight=243;
                grid.Columns[2].FillWeight=grid.Columns[4].FillWeight=98;
                grid.Columns[3].FillWeight=92;
                grid.Columns[5].MinimumWidth=D(117); grid.Columns[5].FillWeight=117;
                grid.Columns[6].MinimumWidth=D(68); grid.Columns[6].FillWeight=68;
                foreach(DataGridViewColumn column in grid.Columns) column.DefaultCellStyle.Padding=new Padding(D(3),0,0,0);
            }
            if(single && entries.All(n=>n.Str("status")=="Partial"))
                ownerNote="Partial coverage    ·    "+String.Join(", ",entries[0].Map("gaps").Keys.Select(SourceStatus));
            grid.Columns[5].Visible=true;
            grid.Columns[5].HeaderText=ownerNote==""?"Status":"Comparison";
            foreach(var n in entries.OrderByDescending(p=>p.Yes("review")).ThenBy(p=>p.Str("access")=="Read only").ThenBy(p=>p.Str("key")).ThenBy(p=>p.Str("owner"))) {
                string key=n.Str("key"),source=n.Str("source");
                string id=n.Str("uid",source)+"/"+key;
                string status=EnvironmentStatus(n);
                if(ownerNote!="" && status=="Partial") status=n.Str("comparison","Not compared");
                if(status=="Candidate") status="Project .env";
                if(image && status=="Matches") status=source=="Saved stack"?"Matches stack":"Matches file";
                if(image && status=="Differs") status=source=="Saved stack"?"Differs from stack":"Differs from file";
                string declared=mapped && n.ContainsKey("mapStatus")?
                    (n.Str("mapped")=="No declaration"?"—":SettingValue(n,"mapped")):SettingValue(n,"declared");
                Row(id,n,key,EnvironmentOwner(n),image?SettingValue(n,"imageDefault"):VariableSource(source),
                    declared,SettingValue(n,"observed"),status=="Masked"?"Not compared":status,
                    n.ContainsKey("applicationOverride")?"App · "+n.Map("applicationOverride").Str("stored")+" px":
                    IsWindowsPath(n)?"Review PATH":n.ContainsKey("savedReceipt")?"Deploy saved":n.ContainsKey("fileValue")?"Edit file":
                    n.Str("adapter")=="ollama"?n.Str("access")=="Track + export"?"Track + export":"Track":n.Str("access")=="Draft"?"Edit draft":
                    HasVariableSources(n)?"Source files":NativeEnvironmentAction(n)??SettingAccess(n));
            }
        }
        if(!showOwners) grid.Columns[1].Visible=variableOwner=="";
    }
    static string EnvironmentStatus(Obj row) {
        if(row.ContainsKey("savedReceipt")) return "Saved change";
        string tracking=row.Str("trackingStatus");
        if(row.Str("status")=="Masked" && row.ContainsKey("mapStatus") && (tracking=="" || tracking=="Matches"))
            return row.Str("mapStatus")=="Matches"?"Map matches":row.Str("mapStatus")=="Mismatch"?"Map differs":"Map unverified";
        return tracking=="Drift" || tracking=="Replaced"?tracking:row.Str("status");
    }
    bool CompareWindows { get { return page=="Environment" && variableOwner=="windows" && compareFiles; } }
    static string Words(string label) {
        return Sentence(System.Text.RegularExpressions.Regex.Replace(label,@"(?<=[a-z])([A-Z])"," $1"));
    }
    static string Declaration(Obj entry,string field="value") {
        if(entry.ContainsKey("inputs")) return "Uses "+String.Join(", ",entry.Items("inputs"));
        object value=entry.Get(field);
        string s=value as string;
        return s=="masked" || s=="empty" || s=="null" || s=="unresolved"?Sentence(s):Val(value);
    }
    static bool PlainPreference(string key) {
        return key=="COMPOSE_PARALLEL_LIMIT" || key=="COMPOSE_PROGRESS" || key=="COMPOSE_ANSI" ||
            key=="PIP_TIMEOUT" || key=="PIP_RETRIES" || key=="PIP_PROGRESS_BAR";
    }
    static string WindowsValue(object value,string key="") {
        if(PlainPreference(key)) return Val(value);
        string s=value as string;
        return s=="1" || s=="true"?"On":s=="0" || s=="false"?"Off":Val(value);
    }
    static string RamCap(object value) {
        return value!=null && Convert.ToDouble(value)==0?"No container cap":Capacity(value);
    }
    static string RamRule(object value) {
        var rule=value as Obj;
        if(rule==null) return "Off";
        return rule.Str("threshold")+"% · "+rule.Str("required")+(rule.Num("required")==1?" sample":" samples");
    }
    const string LatencyImpact="Alert on distinct high readings from full scans. Zero turns the alert off. Kuma stays unchanged.";
    static string LatencyRule(object value) {
        var rule=value as Obj;
        return rule==null?"Off":rule.Str("milliseconds")+" ms · "+rule.Str("required")+(rule.Num("required")==1?" reading":" readings");
    }
    static string ReceiptName(string target) {
        if(target=="awac/residency") return "AWAC model profile and RP limits";
        if(target=="policy/updates") return "Windows Update policy";
        if(target=="idle/flaresolverr") return "FlareSolverr · Idle cleanup";
        if(target=="dns/Corefile") return "CoreDNS TTL";
        if(target.StartsWith("watch/")) return target.Substring(6)+" · Service alert";
        if(target=="user/PATH") return "User PATH";
        if(target.StartsWith("latency/monitor:")) return "Latency · Monitor "+target.Substring(16);
        if(target=="config/photoprism/options") return "PhotoPrism · Thumbnail sizes";
        if(target=="config/local-proxy/map") return "NGINX Proxy Manager · Deployment map";
        if(target=="maintenance/guard") return "Shared Network Guard";
        if(target=="maintenance/vhdx") return "Docker cleanup coordinator";
        if(target=="maintenance/winget") return "WinGet user upgrades";
        if(target.StartsWith("taskage/monitor:")) return "Task age · Monitor "+target.Substring(16);
        if(target=="wsl/resources") return "WSL 2 resources";
        if(target=="assistant") return "Local assistant";
        if(target=="Monitoring") return "Visualizer settings";
        if(target=="startup/wudLater") return "WUD automatic update schedule";
        if(target=="startup/jellyfinDelay") return "Jellyfin boot delay";
        var parts=target.Split('/');
        if(parts.Length==3 && parts[0]=="memory") return ServiceName(parts[2])+" · Live memory limits";
        if(parts.Length==3 && parts[0]=="power") return ServiceName(parts[2])+" · Container";
        if(parts.Length==3 && parts[0]=="ram") return ServiceName(parts[1])+" · RAM alert";
        if(parts.Length==3 && parts[0]=="compose") return ComposeName(target);
        if(parts.Length==3 && parts[0]=="environment") return ComposeName(target)+" · Tracking";
        if(parts.Length==2 && parts[0]=="ollama") return ServiceName(parts[1])+" · Tracking";
        if(parts.Length==2 && (parts[0]=="user" || parts[0]=="machine")) return LabelFor(parts[1])+" · "+Sentence(parts[0]);
        if(parts.Length>=2 && parts[0]=="media" && parts[1]!="")
            return AppName(parts[1])+(parts.Length==2?"":parts[2]=="limits"?" · Release limits":parts[2]=="rss"?" · RSS":" · "+Words(parts[2]));
        return DisplayName(target);
    }
    const string QueueImpact="Changes can start or pause transfers immediately. Turning off queueing removes all three caps.";
    const string LimitsImpact="Zero disables each limit. Retention skips older Usenet releases. Restoring limits cannot undo downloads.";
    static string LimitValue(string key,object value) {
        if((key=="mem_limit" || key=="memswap_limit") && Val(value).EndsWith("m")) return Val(value).TrimEnd('m')+" MiB";
        if(key=="maxAgeMinutes" && value is int) {
            int minutes=(int)value;
            return minutes%1440==0?minutes/1440+" d":minutes%60==0?minutes/60+" h":minutes+" min";
        }
        if(key=="PHOTOPRISM_AUTO_INDEX") {
            int seconds;
            if(Int32.TryParse(Val(value),out seconds)) return seconds==-1?"Disabled":seconds/60+" min";
        }
        if(key=="PHOTOPRISM_THUMB_UNCACHED" || key=="PHOTOPRISM_RAW_PRESETS")
            return Val(value)=="true"?"Enabled":Val(value)=="false"?"Disabled":Val(value);
        if(key=="autoMemoryReclaim") return Val(value)=="dropCache"?"Drop cache":Words(Val(value));
        if((key=="memory" || key=="swap") && Val(value).EndsWith("GB")) return Val(value).Replace("GB"," GB");
        if(value is int && (key=="MinResumePct" || key=="MaxResumePct" || key=="MinResumeDurationSeconds" ||
            key=="LibraryMonitorDelay" || key=="LogFileRetentionDays" || key=="ActivityLogRetentionDays")) return JellyfinValue(key,value);
        if(key=="CUDA_VISIBLE_DEVICES" || key=="HIP_VISIBLE_DEVICES")
            return Val(value)=="-1"?"Hidden (−1)":Val(value)=="0"?"Device 0":Val(value);
        if(key=="NVIDIA_VISIBLE_DEVICES") return Sentence(Val(value));
        if(key.StartsWith("OLLAMA_") && value is string) {
            string text=(string)value;
            if(key=="OLLAMA_FLASH_ATTENTION" || key=="OLLAMA_VULKAN") return WindowsValue(value);
            if(key=="OLLAMA_KEEP_ALIVE") {
                if(text=="-1") return "Indefinite";
                if(text=="0") return "Immediate unload";
                if(text.EndsWith("m")) return text.TrimEnd('m')+" min";
                if(text=="1h") return "1 h";
            }
            int tokens;
            if(key=="OLLAMA_CONTEXT_LENGTH" && Int32.TryParse(text,out tokens)) return tokens.ToString("N0")+" tokens";
        }
        if(key=="endpoint" && value is string) return (string)value=="https"?"AWAC HTTPS":"Local AWAC";
        if(key=="model" && value==null) return "No preference";
        if(key=="modelDigest" && value is string && ((string)value).Length==64) return ((string)value).Substring(0,12)+"…";
        if(key=="firstDayOfWeek" && value is int && (int)value>=0 && (int)value<7)
            return Inv.DateTimeFormat.DayNames[(int)value];
        if(key=="theme" && value is string) return (string)value=="auto"?"Automatic":Sentence((string)value);
        if(value is string && (key.EndsWith("Format") || key=="calendarWeekColumnHeader")) {
            switch((string)value) {
                case "h(:mm)a":return "5:30 pm (12-hour)";
                case "HH:mm":return "17:30 (24-hour)";
                case "MMM D YYYY":return "Mar 4 2025";
                case "DD MMM YYYY":return "04 Mar 2025";
                case "MM/D/YYYY":return "03/4/2025";
                case "MM/DD/YYYY":return "03/04/2025";
                case "DD/MM/YYYY":return "04/03/2025";
                case "YYYY-MM-DD":return "2025-03-04";
                case "dddd, MMMM D YYYY":return "Tuesday, March 4 2025";
                case "dddd, D MMMM YYYY":return "Tuesday, 4 March 2025";
                case "ddd M/D":return "Tue 3/4";
                case "ddd MM/DD":return "Tue 03/04";
                case "ddd D/M":return "Tue 4/3";
                case "ddd DD/MM":return "Tue 04/03";
                case "hoursMinutes":return "1 h 15 min";
                case "minutes":return "75 min";
            }
        }
        if(value is int) {
            if(key=="availabilityDelay") {
                int days=(int)value;
                if(days==0) return "On availability";
                return Math.Abs(days)+(Math.Abs(days)==1?" day":" days")+(days<0?" before":" after");
            }
            if(key=="restartCount") return (int)value==0?"Off":value+" in 15 min";
            if(key=="historyHours") return value+" h";
            if(key=="historyDays") return value+((int)value==1?" day":" days");
            if(key=="historyThousands") return (int)value==0?"Time limit only":((int)value*1000).ToString("N0")+" points";
        }
        if((key=="maximumSize" || key=="retention") && value is int && (int)value==0) return "Unlimited";
        if(key=="minimumAge" && value is int && (int)value==0) return "No delay";
        return Val(value);
    }
    static string AwacValue(string key,object v) {
        if(v==null) return "—";
        if(key=="awacProfile" && ((string)v=="27B" || (string)v=="35B")) return (string)v;
        if(key=="awacProfile") return (string)v=="rp"?"RP":(string)v=="rp-intel"?"RP · Intel":(string)v=="large"?"27B":Sentence((string)v);
        if(v is Obj) {
            var placement=(Obj)v;
            string device=placement.Str("device").Replace("CUDA0","CUDA 0").Replace("Vulkan","Vulkan ").Trim();
            return device+" · "+(placement.Get("context")==null?"Unknown context":placement.Num("context").ToString("N0")+" tokens");
        }
        if(v is int) return ((int)v).ToString("N0")+(key.EndsWith("MiB")?" MiB":key.StartsWith("rp") || key=="requestedContext"?" tokens":"");
        return Val(v);
    }
    static string SettingValue(Obj n,string field) {
        if(!n.ContainsKey(field)) return "—";
        if(n.Str("key")=="laterSchedule" && n[field] is bool) return WudTimes(n[field]);
        if(n.Str("adapter")=="restart") return PolicyName(n.Str(field));
        if(n.Str("adapter")=="dns") return n.Str(field)+" s";
        object v=n[field];
        if(n.Str("key").StartsWith("PHOTOPRISM_") || n.Str("adapter")=="ollama" || n.ContainsKey("mapStatus") && field=="observed") return LimitValue(n.Str("key"),v);
        if(n.Str("adapter")=="awac") {
            string value=AwacValue(n.Str("key"),v);
            return field=="effective" && n.ContainsKey("reservePercent")?value+" ("+n.Str("reservePercent")+"%)":value;
        }
        if(n.Str("adapter")=="path" && v is int) return v+((int)v==1?" entry":" entries");
        if(n.Str("adapter")=="ram") return RamRule(v);
        if(n.Str("adapter")=="latency") return LatencyRule(v);
        if(n.Str("owner")=="jellyfin" && v is int) return JellyfinValue(n.Str("key"),v);
        if(n.Str("owner")=="qbittorrent" && n.Str("key").EndsWith("_limit") && v is int)
            return (int)v==0?"Unlimited":((int)v).ToString("N0");
        if(n.Str("adapter")=="config" || n.Str("adapter")=="media" || n.Str("adapter")=="assistant" || n.Str("adapter")=="wsl" || n.Str("adapter")=="taskage") return LimitValue(n.Str("key"),v);
        if(field=="declared" && n.ContainsKey("uid")) return Declaration(n,field);
        if(v is int && n.Str("adapter")=="settings") {
            if(n.Str("key").StartsWith("history")) return LimitValue(n.Str("key"),v);
            if(n.Str("key")=="pollSeconds") return v+" s";
            if(n.Str("key")=="restartCount") return LimitValue(n.Str("key"),v);
            if(n.Str("key")=="networkMinutes") return (int)v==0?"Every scan":v+" min";
            if(n.Str("key")=="backupMiB") return v+" MiB";
            if(n.Str("key").EndsWith("Percent")) return (int)v==0?"Off":v+"%";
        }
        if(n.Str("adapter")=="windows") return WindowsValue(v,n.Str("key"));
        return Val(v);
    }
    Form Sheet(string caption,int h,bool help=true,string topic=null,Func<string> explain=null) {
        var sheet=new Form { Text=caption,Font=TextFont,BackColor=Surface,ForeColor=Ink,
            AutoScaleMode=AutoScaleMode.None,StartPosition=FormStartPosition.CenterParent,ShowInTaskbar=false,
            ClientSize=new Size(D(590),D(h)),FormBorderStyle=FormBorderStyle.FixedDialog,MinimizeBox=false,MaximizeBox=false };
        if(help) {
            sheet.HelpButton=true;
            string section=topic??Topic;
            Action showHelp=()=>ContextHelp(sheet,section,explain==null?null:explain());
            sheet.HelpButtonClicked+=delegate(object sender,System.ComponentModel.CancelEventArgs e) { e.Cancel=true; showHelp(); };
            sheet.HelpRequested+=delegate(object sender,HelpEventArgs e) { e.Handled=true; showHelp(); };
        }
        Theme(sheet);
        return sheet;
    }
    Button Command(Form f,string label,int x,int y,int width) {
        var button=ActionButton(label);
        button.SetBounds(D(x),D(y),D(width),D(35));
        f.Controls.Add(button);
        return button;
    }
    void ReviewIncident(Obj incident) {
        if(incident.Get("ended")!=null || training) return;
        var stamp=incident.Get("acknowledged");
        Run(stamp==null?"acknowledge":"unacknowledge",new {id=incident.Get("id"),opened=incident.Get("opened"),acknowledged=stamp});
    }
    bool backupBusy;
    async void Run(string path, object request) {
        if(path=="backups") {
            if(backupBusy) return;
            backupBusy=true;
        }
        int id=generation;
        primary.Enabled=secondary.Enabled=false;
        var progress=BeginRead(path=="unacknowledge"?"Removing acknowledgment…":path=="acknowledge"?
            "Recording incident acknowledgement…":request is Obj && ((Obj)request).Str("action")=="verify"?"Checking archive "+((Obj)request).Str("name")+"…":"Creating encrypted backup…");
        try {
            var result=await Api(path,request);
            if(id!=generation || IsDisposed) return;
            if(path=="acknowledge" || path=="unacknowledge") Reload(true);
            else if(path=="backups") Navigate("Backups",ownerId:variableOwner,selectId:result.Str("name"));
        } catch(Exception ex) {
            if(id==generation && !IsDisposed) footer.Text=ex is ApiError?ex.Message:"Request failed. Refresh to verify the outcome.";
        } finally {
            progress.Dispose();
            if(path=="backups") backupBusy=false;
            if(!IsDisposed && (id==generation || path=="backups" && page=="Backups")) Actions();
        }
    }
    void More() {
        var r=Selected;
        if(page=="Windows" || page=="Startup") { AdminSession(); return; }
        if(page=="Overview") { Navigate("Incidents"); return; }
        if(Board=="Maintenance review") { ReadOperation("maintenance",true); return; }
        if(Board=="Scheduled tasks") { ReadOperation("schedules"); return; }
        if(Board=="Collectors") { board.SelectedItem="Docker activity"; Navigate("Operations"); return; }
        if(Board=="Docker activity") {
            if(r!=null && nodes.ContainsKey(r.record.Str("uid"))) Navigate("Containers",selectId:r.record.Str("uid"));
            return;
        }
        if(page=="Environment") {
            if(showOwners && extra.Items("files").Length>0) { ShowEnvironmentSources(); return; }
            if(variableOwner.StartsWith("container:")) { EnvironmentFiles(); return; }
            compareFiles=!compareFiles; offset=0; sortField=null;
            Populate(); return;
        }
        if(r==null) return;
        switch(page) {
            case "Containers": ContainerMenu(r.id,r.record,row:r).Show(secondary,new Point(0,secondary.Height)); break;
            case "History": PreviewRestore(r.record); break;
            case "Monitors": Edit(r,"latency","milliseconds"); break;
            case "Verification":
                if(r.record.Str("source")=="Media") Navigate("Media apps",selectId:r.id.Split(':')[1]);
                else {
                    string key=r.record.Str("container",r.id);
                    if(key.StartsWith("dns:")) Navigate("Inventory",view:new Obj{{"name","DNS records"},{"provider","DNS"},{"kind","dns"}},selectId:key);
                    else if(key.StartsWith("proxy:")) Navigate("Inventory",view:new Obj{{"name","Proxy routes"},{"provider","Proxy"},{"kind","proxy"}},selectId:key);
                    else Navigate(key.StartsWith("monitor:")?"Monitors":"Containers",selectId:key);
                }
                break;
            case "Operations":
                if(Board=="Container resources") Edit(r,"ram");
                else if(Board=="WUD updates" && r.record.Str("kind")=="coordinator") EditUpdateTimes();
                else if(Board=="WUD updates" && r.record.Str("kind")=="update") {
                    var match=UpdateMatch(r.id);
                    if(match==null) { footer.Text="Refresh WUD and Docker before opening settings."; return; }
                    Navigate("Settings",ownerId:match.Str("b"));
                } else FocusMap(r.id);
                break;
            case "Settings":
                if(!showOwners && r.record.Str("adapter")=="awac") ModelProfile();
                else Inspect(r);
                break;
            case "Incidents": ReviewIncident(r.record); break;
            case "Inventory": FocusMap(r.id); break;
            case "Topology map": Inspect(r); break;
            case "Compose": BulkCompose(); break;
            case "Media apps":
                if(r.record.ContainsKey("connection")) Connection(r.record);
                else Schedule(r);
                break;
            case "Backups": CheckArchive(r.id); break;
            default: Edit(r,"ram"); break;
        }
    }
    static bool IsRpPolicy(Obj field) {
        return field.Str("adapter")=="awac" && field.Str("scope")=="RP policy";
    }
    static readonly string[] RpKeys={"context","output","reserve","critical"};
    static readonly string[] RpNames={"Context window","Maximum response","Free RAM to load","Critical free RAM"};
    static string RpValue(string key,int value) {
        return value.ToString("N0")+(key=="reserve"?"%":key=="critical"?" MiB":" tokens");
    }
    async void EditRpPolicy() {
        if(training || disconnected) return;
        int token=generation;
        try {
            var state=await Api("awac/policy",new {});
            if(IsDisposed || generation!=token) return;
            using(var form=RpPolicySheet(state)) {
                if(form.ShowDialog(this)==DialogResult.OK) Reload(true);
            }
        } catch(Exception ex) { if(!IsDisposed) footer.Text=ex is ApiError?ex.Message:"Check AWAC controller readiness."; }
    }
    Form RpPolicySheet(Obj state) {
        var form=Sheet("AWAC · RP limits",368,topic:"Settings",explain:()=>
            "AWAC checks free RAM before loading RP and releases the model below the critical threshold. Changing limits does not switch profiles.");
        var before=state.Map("values");
        bool editable=state.Yes("editable");
        var heading=Caption("RP model limits",Section,Ink);
        heading.SetBounds(D(22),D(12),D(546),D(32)); form.Controls.Add(heading);
        var context=new ComboBox {DropDownStyle=ComboBoxStyle.DropDownList,AccessibleName=RpNames[0]};
        foreach(int size in new[]{65536,131072,196608,262144}) context.Items.Add(size);
        context.SelectedItem=(int)before.Num("context");
        context.Format+=delegate(object sender,ListControlConvertEventArgs e) { e.Value=((int)e.ListItem/1024)+"K"; };
        context.FormattingEnabled=true;
        var output=new NumericUpDown {Minimum=1,Maximum=16384,Value=(decimal)before.Num("output"),ThousandsSeparator=true};
        var reserve=new NumericUpDown {Minimum=10,Maximum=40,Value=(decimal)before.Num("reserve")};
        var critical=new NumericUpDown {Minimum=2048,Maximum=8192,Value=(decimal)before.Num("critical"),ThousandsSeparator=true};
        Control[] inputs={context,output,reserve,critical};
        string[] units={"tokens","tokens","% of physical RAM","MiB"};
        for(int i=0;i<inputs.Length;i++) {
            int y=56+i*42;
            var label=Caption(RpNames[i],TextFont,Ink);
            label.SetBounds(D(22),D(y),D(194),D(30));
            var input=inputs[i]; input.AccessibleName=RpNames[i]+" ("+units[i]+")"; input.Enabled=editable;
            input.SetBounds(D(224),D(y+2),D(140),D(30));
            var unit=Caption(units[i],TextFont,Hint); unit.SetBounds(D(378),D(y),D(190),D(30));
            form.Controls.AddRange(new Control[]{label,input,unit});
        }
        var note=Caption("",TextFont,Hint); note.SetBounds(D(22),D(226),D(546),D(72)); form.Controls.Add(note);
        var review=Command(form,editable?"Review changes":"Review unload",22,312,160); Accent(review);
        var close=Command(form,"Cancel",460,312,108); close.DialogResult=DialogResult.Cancel;
        form.CancelButton=close;
        Func<Obj> values=()=>new Obj{{"context",context.SelectedItem},{"output",(int)output.Value},
            {"reserve",(int)reserve.Value},{"critical",(int)critical.Value}};
        EventHandler refresh=delegate {
            int load=(int)Math.Ceiling(state.Num("total")*(double)reserve.Value/100);
            bool valid=critical.Value<load;
            var next=values();
            review.Enabled=!editable || valid && RpKeys.Any(k=>before.Num(k)!=next.Num(k));
            note.ForeColor=editable && !valid?Amber:Hint;
            note.Text=!editable?"Return to Normal before editing. Unloading interrupts local AI. Reopen RP limits after the transition.":
                !valid?"Critical free RAM must be below the loading reserve of "+load.ToString("N0")+" MiB.":
                "AWAC will require "+load.ToString("N0")+" MiB free to load RP. New limits apply on the next load.";
        };
        foreach(var input in inputs.OfType<NumericUpDown>()) input.ValueChanged+=refresh;
        context.SelectedIndexChanged+=refresh; refresh(null,EventArgs.Empty);
        review.Click+=async delegate {
            review.Enabled=false;
            try {
                object draft=editable?(object)new {action="rp-policy-set",before,after=values()}:new {action="residency-unload"};
                var preview=await Api("awac/preview",draft);
                if(form.IsDisposed || !form.Visible) return;
                if(await Confirm(form,editable?"AWAC RP limits":"AWAC model profile","awac",preview,
                    editable?"AWAC saves these limits for the next RP load.":"Local AI will pause while AWAC returns to Normal."))
                    form.DialogResult=DialogResult.OK;
            } catch(Exception ex) {
                if(!form.IsDisposed) { note.ForeColor=Amber; note.Text=ex is ApiError?ex.Message:"Check AWAC and refresh the limits."; }
            } finally { if(!form.IsDisposed) review.Enabled=true; }
        };
        return form;
    }
    async void ModelProfile() {
        if(training || disconnected) return;
        int token=generation;
        secondary.Enabled=false;
        try {
            var options=await Api("awac/options",new {});
            if(IsDisposed || generation!=token || !secondary.Visible) return;
            var menu=new ContextMenuStrip {Font=TextFont};
            menu.Closed+=delegate { BeginInvoke(new Action(menu.Dispose)); };
            foreach(var choice in options.Map("actions")) {
                string action=choice.Key;
                menu.Items.Add((string)choice.Value,null,async delegate {
                    try {
                        var preview=await Api("awac/preview",new {action});
                        if(IsDisposed || generation!=token) return;
                        if(await Confirm(this,"AWAC model profile","awac",preview,
                            "AWAC may interrupt local AI while it moves models. An accepted request starts a transition. Check model placement for the result.")) Reload(true);
                    } catch(Exception ex) { if(!IsDisposed) footer.Text=ex is ApiError?ex.Message:"Check AWAC model placement."; }
                });
            }
            footer.Text="Current profile    ·    "+options.Str("current");
            menu.Show(secondary,0,secondary.Height);
        } catch(Exception ex) { if(!IsDisposed) footer.Text=ex is ApiError?ex.Message:"Check the AWAC controller and desktop client."; }
        finally { if(!IsDisposed && generation==token) secondary.Enabled=true; }
    }
    async void EditUpdateTimes() {
        secondary.Enabled=false;
        try {
            var item=(await Api("startup")).Rows("rows").FirstOrDefault(n=>n.Str("key")=="wudLater");
            if(IsDisposed || Board!="WUD updates") return;
            if(item==null || item.Yes("unavailable")) { footer.Text="Check the WUD V19 task and runner identity."; return; }
            if(!item.Yes("idle")) { footer.Text="Check WUD status and stay 20 minutes clear of both schedules."; return; }
            Edit(new Entry{id=item.Str("target"),record=item,cells=new[]{item.Str("title")}},"startup");
        } catch(Exception ex) { if(!IsDisposed) footer.Text=ex is ApiError?ex.Message:"Check the WUD schedule."; }
        finally { if(!IsDisposed && Board=="WUD updates") secondary.Enabled=true; }
    }
    const string AwacBrokerHash="AD8565710BCC61E36A010CF1F8C1CB545593672568E1024639AFA9F21B836BE1";
    const string PolicyBrokerHash="8E6840BDF5F5B5EB7197F0BEF22BBD7CFB57158B7BB474BDCB0B340FF7CEEBC0";
    const string ProbeBrokerHash="F01B6AE144C8D21BCEBFEA11683905814E749B1A3023F523DB16F0EBDFEEFC2F";
    const string Schedule27BrokerHash="0D1217C6D96E351CF9C1285110ACB68D0924148B5497D62D7C2AE619FF46FDB0";
    const string SearchBrokerHash="5C16EC3852410CEC517A9A5EC603336271F45267D0B43CB079B2C192763EC872";
    const string EverythingBrokerHash="1B9BCD6B05FC7C7C9E57FAAE0E30E589885241E5B18BA06BC6F8C6B5DBFD5C63";
    const string ServiceBrokerHash="4670DC454EC2F663AD834357AEC4F4DFA1CEE7CD748C3DA88C28C9009654CA29";
    const string ScheduleBrokerHash="027895246CDAF104AC6C7F34D7C3BB2EF91D95E4C36BCCDCBE149C8BD34097F5";
    const string BrokerHash="51C4BE30391CC69ACEFD5DC99C41FC626333F9CAFBEB51A19A6B9E5888FE757A";
    const string LegacyBrokerHash="FC910411621063D0A9F0243007C76683A8EE77AB182F0F1C0400470F7BAA3CBB";
    const string PowerShellPath=@"C:\Program Files\PowerShell\7\pwsh.exe";
    const string WatchPath=@"C:\Program Files\HomeLab\HomeLabVisualiser\Broker\UpdateWatch.ps1";
    static bool WatchInstalled() {
        try {
            if(!File.Exists(WatchPath)) return false;
            for(string part=WatchPath;part!=null;part=Path.GetDirectoryName(part))
                if((File.GetAttributes(part)&FileAttributes.ReparsePoint)!=0) return false;
            using(var file=File.OpenRead(WatchPath))
            using(var sha=System.Security.Cryptography.SHA256.Create())
                return BitConverter.ToString(sha.ComputeHash(file)).Replace("-","")=="BA50FA80AC6AA9AAB4E9534A08E99C4AC3ECE5582E184AD5F1E35F30E80101F9";
        } catch(IOException) { return false; }
        catch(UnauthorizedAccessException) { return false; }
    }
    async void ReviewUpdateWatch(string operation) {
        if(!WatchInstalled() || !new[]{"Enable","Pause","Remove"}.Contains(operation)) return;
        string args="-NoLogo -NoProfile -NonInteractive -File \""+WatchPath+"\" -Action "+operation;
        try {
            string output=await Task.Run(delegate {
                using(var p=System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo {
                    FileName=PowerShellPath,Arguments=args,UseShellExecute=false,CreateNoWindow=true,RedirectStandardOutput=true
                })) return p.StandardOutput.ReadToEnd();
            });
            if(IsDisposed) return;
            var approval=Json.Parse(output);
            var plan=approval.Map("plan");
            string hash=approval.Str("fingerprint");
            if(plan.Str("action")!=operation || !System.Text.RegularExpressions.Regex.IsMatch(hash,"^[0-9A-F]{64}$")) throw new InvalidDataException();
            using(var f=Details("Review change",operation+" update watcher","Windows Update    ·    "+plan.Str("computer"),"Expires "+DateTimeOffset.FromUnixTimeSeconds((long)plan.Num("expires")).LocalDateTime.ToShortTimeString(),"Windows","Check the watcher operation and policy values before approval. The watcher handles restart preferences. It never installs updates or restarts Windows.")) {
                var summary=DetailPage(f,"Review");
                Fact(summary,"Current mode",plan.Str("mode"));
                Fact(summary,"Effect",operation=="Enable"?"Check at startup and every 10 minutes. Restore these three values after two matching observations.":operation=="Pause"?"Stop enforcement. Current update settings stay in place.":"Remove the task and watcher script. Keep update settings and History.");
                if(operation=="Enable") foreach(var field in plan.Map("desired"))
                    Fact(summary,field.Key,plan.Map("before").Str(field.Key)+" → "+field.Value);
                Fact(summary,"Permission","Windows will ask for administrator access.");
                var proof=DetailPage(f,"Plan details");
                foreach(string field in new[]{"task","file","policy","sha256","rollback"}) Fact(proof,Sentence(field),plan.Str(field));
                Fact(proof,"Fingerprint",hash);
                var approve=Command(f,operation,22,463,142);
                approve.BringToFront(); Accent(approve); approve.DialogResult=DialogResult.OK;
                if(f.ShowDialog(this)!=DialogResult.OK || !WatchInstalled() || Now>=plan.Num("expires")) return;
            }
            using(var p=System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo {
                FileName=PowerShellPath,WorkingDirectory=Path.GetDirectoryName(WatchPath),UseShellExecute=true,Verb="runas",
                Arguments=args+" -ConfirmPlan "+hash+" -Expires "+(long)plan.Num("expires"),WindowStyle=System.Diagnostics.ProcessWindowStyle.Hidden
            })) {
                await Task.Run(()=>p.WaitForExit());
                if(p.ExitCode!=0) throw new InvalidOperationException();
            }
            if(!IsDisposed) Reload(true);
        } catch(System.ComponentModel.Win32Exception ex) {
            if(!IsDisposed) footer.Text=ex.NativeErrorCode==1223?"Administrator request canceled.":"Windows could not launch the watcher.";
        } catch(Exception) { if(!IsDisposed) footer.Text="Check the current Windows policy and refresh before retrying."; }
    }
    static string BrokerPath(string hash) {
        return @"C:\Program Files\HomeLab\HomeLabVisualiser\Broker\WindowsBroker-"+hash.Substring(0,8)+".ps1";
    }
    static bool SessionBroker(string broker) {
        return broker==BrokerPath(AwacBrokerHash) || broker==BrokerPath(PolicyBrokerHash) || broker==BrokerPath(ProbeBrokerHash) || broker==BrokerPath(Schedule27BrokerHash) || broker==BrokerPath(SearchBrokerHash) || broker==BrokerPath(EverythingBrokerHash) || broker==BrokerPath(ServiceBrokerHash) || broker==BrokerPath(BrokerHash) || broker==BrokerPath(ScheduleBrokerHash);
    }
    static string ReviewedBroker() {
        string hash=File.Exists(BrokerPath(AwacBrokerHash))?AwacBrokerHash:
            File.Exists(BrokerPath(PolicyBrokerHash))?PolicyBrokerHash:
            File.Exists(BrokerPath(ProbeBrokerHash))?ProbeBrokerHash:
            File.Exists(BrokerPath(Schedule27BrokerHash))?Schedule27BrokerHash:
            File.Exists(BrokerPath(SearchBrokerHash))?SearchBrokerHash:
            File.Exists(BrokerPath(EverythingBrokerHash))?EverythingBrokerHash:
            File.Exists(BrokerPath(ServiceBrokerHash))?ServiceBrokerHash:
            File.Exists(BrokerPath(ScheduleBrokerHash))?ScheduleBrokerHash:
            File.Exists(BrokerPath(BrokerHash))?BrokerHash:LegacyBrokerHash;
        string broker=BrokerPath(hash);
        foreach(var path in new[]{broker,PowerShellPath}) {
            if(!File.Exists(path)) return null;
            for(string part=path;part!=null;part=Path.GetDirectoryName(part))
                if((File.GetAttributes(part)&FileAttributes.ReparsePoint)!=0) return null;
        }
        using(var file=File.OpenRead(broker))
        using(var sha=System.Security.Cryptography.SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(file)).Replace("-","")==hash?broker:null;
    }
    async void ManageService(string service,bool restart) {
        Func<Task<Obj>> preview=()=>Api("service/preview",new {service,action=restart?"restart":"start"});
        try {
            var approval=await preview();
            if(await Confirm(this,(restart?"Restart ":"Start ")+service,"service",approval,"",preview)) Reload(true);
        } catch(Exception ex) {
            MessageBox.Show(this,ex is ApiError?ex.Message:"Check the service and History before retrying.",service);
        }
    }
    void AdminSession() { AdminSession(null); }
    void AdminSession(Form owner) {
        using(var f=AdminSheet()) f.ShowDialog(owner??this);
        if(owner==null && page=="Startup" && !IsDisposed) LoadSection();
    }
    static void RequestBroker(string broker,bool single) {
        using(System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo {
            FileName=PowerShellPath,WorkingDirectory=Path.GetDirectoryName(broker),
            UseShellExecute=true,Verb="runas",WindowStyle=System.Diagnostics.ProcessWindowStyle.Hidden,
            Arguments="-NoLogo -NoProfile -WindowStyle Hidden -File \""+broker+"\" "+(single?"-SingleAction":"-Minutes 60")
        })) {}
    }
    Form AdminSheet(bool schedules=false) {
        var f=Sheet("Windows administrator session",222,topic:"Administrator session");
        var status=Caption("Checking session…",Section,Ink);
        status.SetBounds(D(22),D(14),D(545),D(32));
        var note=Caption("Windows will ask for administrator permission. Each machine or startup change still needs your confirmation.",TextFont,Hint);
        note.SetBounds(D(22),D(49),D(545),D(54));
        var detail=Caption("",Small,Hint);
        detail.SetBounds(D(22),D(103),D(545),D(51));
        f.Controls.AddRange(new Control[]{status,note,detail});
        var close=Command(f,"Close",464,164,102); close.DialogResult=DialogResult.Cancel; f.CancelButton=close;
        var start=Command(f,"Start 1-hour session",22,164,205); start.Enabled=false;
        var end=Command(f,"End session",237,164,147); end.Visible=false;
        if(training) {
            status.Name="SessionState"; status.Text="Sample admin session · 1 hour remaining";
            note.Text="Only the broker runs as administrator. Each change still needs approval.";
            start.Visible=close.Visible=false; f.CancelButton=null;
            end.Visible=true;
            end.Click+=delegate { f.Dispose(); TourAction(); };
            f.Shown+=delegate { end.Focus(); };
            return f;
        }
        var timer=new System.Windows.Forms.Timer {Interval=1000};
        double expires=0;
        string sessionName="Admin access";
        timer.Tick+=delegate {
            var left=TimeSpan.FromSeconds(Math.Max(0,expires-Now));
            status.Text=left.TotalSeconds>0?sessionName+" · "+left.ToString(@"hh\:mm\:ss")+" remaining":"Admin session expired";
            if(left.TotalSeconds<=0) { timer.Stop(); end.Visible=false; }
        };
        f.Disposed+=delegate { timer.Dispose(); };
        Func<Task> check=async delegate {
            try {
                Obj state;
                using(var progress=new BusyLine(status,"Checking administrator access…",status.Height))
                    state=await Api("startup",null,true);
                if(f.IsDisposed || !f.Visible) return;
                bool online=state.Yes("broker");
                if(schedules && online && state.Str("sessionMode")!="single") {
                    f.DialogResult=DialogResult.OK;
                    return;
                }
                sessionName=state.Str("sessionMode")=="single"?"One action":"HV1hr-Admin";
                status.Text=online?sessionName+" active":"Admin session offline";
                string broker=ReviewedBroker();
                start.Enabled=!online && SessionBroker(broker);
                start.Visible=!online;
                expires=state.Num("sessionExpires");
                end.Visible=timer.Enabled=online && expires>0 && SessionBroker(broker);
                if(online) note.Text="Only the Windows broker runs as administrator. Each change still needs your approval.";
                else note.Text=start.Enabled?"Only the Windows broker runs as administrator. Each change needs your approval. Access expires after one hour.":"A compatible broker is required before this session can start.";
                if(state.Str("sessionMode")=="single") note.Text="One admin action is available. The broker exits after the request or when time runs out.";
                detail.Text=online && !state.Yes("serviceBroker") && SessionBroker(broker)?
                    "The current broker is installed. Start a new session after this one ends to enable Jellyfin boot delay.":
                    !online && broker==BrokerPath(LegacyBrokerHash)?
                    "Install the current Windows broker to start and end administrator sessions in the background.":
                    state.Str("sessionMode")=="single"?"Protected schedules require a separate admin session.":
                    online?"You can read protected schedules and review supported Windows changes.":
                    start.Enabled?"HV1hr-Admin runs in the background. Use End session here to stop it early.":
                    "The reviewed broker or PowerShell 7 is missing or changed. Check the administrator installation.";
                if(schedules) {
                    status.Text=online?"One-time access is reserved for a change":"Protected schedules";
                    if(online) detail.Text="End the one-time session or let it expire before starting a full session.";
                    else if(start.Enabled) detail.Text="Starting a session reads up to ten maintenance schedules. No tasks will be changed.";
                }
            } catch(Exception) {
                if(!f.IsDisposed) status.Text="Session unavailable. Check the collector and broker.";
            }
        };
        f.Shown+=async delegate { await check(); };
        start.Click+=async delegate {
            start.Enabled=false;
            try {
                string broker=ReviewedBroker();
                if(!SessionBroker(broker)) {
                    detail.Text="The installed broker cannot start this session. Check the administrator installation."; return;
                }
                status.Text="Waiting for Windows approval…"; status.Refresh();
                RequestBroker(broker,false);
                status.Text="Waiting for the broker…"; detail.Text="";
                using(var progress=new BusyLine(status,"Waiting for the broker…",status.Height)) await Task.Delay(1500);
                if(!f.IsDisposed && f.Visible) await check();
            } catch(System.ComponentModel.Win32Exception ex) {
                start.Enabled=true; status.Text="Admin session offline";
                detail.Text=ex.NativeErrorCode==1223?"Administrator request canceled.":"Windows could not start the broker.";
            } catch(Exception) { status.Text="Session unavailable"; start.Enabled=true; detail.Text="Check the installed broker and PowerShell permissions."; }
        };
        end.Click+=async delegate {
            end.Enabled=false;
            try {
                string broker=ReviewedBroker();
                if(!SessionBroker(broker)) return;
                using(var progress=new BusyLine(status,"Ending administrator access…",status.Height))
                using(var process=System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo {
                    FileName=PowerShellPath,UseShellExecute=false,CreateNoWindow=true,
                    Arguments="-NoLogo -NoProfile -File \""+broker+"\" -EndSession"
                })) await Task.Run(()=>process.WaitForExit(4000));
                if(!f.IsDisposed) await check();
            } catch(Exception) { if(!f.IsDisposed) status.Text="Check the broker console to end access."; }
            finally { if(!f.IsDisposed) end.Enabled=true; }
        };
        return f;
    }
    async void EditRegistryLimits(bool saved=false) {
        int token=generation;
        const string target="compose/wud/wud";
        environment.Enabled=false;
        footer.Text="Checking WUD settings…";
        try {
            var editor=(await Api("compose")).Map(target);
            if(IsDisposed || token!=generation) return;
            if((!saved && editor.Yes("sourceChanged")) || !editor.Map("observed").Keys.Any(k=>k.StartsWith("WUD_REGISTRY_"))) {
                footer.Text="WUD settings unavailable or changed. Review the service in Compose.";
                return;
            }
            if(saved && editor.Map("fileValues").Count==0) {
                footer.Text="No verified registry limits file. Review WUD in Compose.";
                return;
            }
            Filter();
            Edit(new Entry{id=target,record=editor,cells=new[]{"WUD"}},saved?"config":"compose");
        } catch(Exception ex) {
            if(!IsDisposed && token==generation) footer.Text=ex is ApiError?ex.Message:"Cannot read WUD settings.";
        } finally { if(!IsDisposed && token==generation) Actions(); }
    }
    void CheckArchive(string name) {
        var request=new Obj{{"action","verify"},{"name",name}};
        if(variableOwner!="") request["disk"]=variableOwner;
        Run("backups",request);
    }
    async void SelectRecoveryDisk() {
        if(variableOwner!="") { Navigate("Backups"); return; }
        int token=generation;
        review.Enabled=false;
        footer.Text="Checking fixed disks and folder permissions…";
        try {
            var result=await Api("backups",new {action="disks"});
            if(IsDisposed || token!=generation) return;
            var disks=result.Rows("disks").ToArray();
            if(disks.Length==0) { footer.Text="No eligible NTFS volume on a separate fixed disk."; return; }
            if(disks.Length==1) { Navigate("Backups",ownerId:disks[0].Str("id")); return; }
            var menu=new ContextMenuStrip {Font=TextFont};
            menu.Closed+=delegate { BeginInvoke(new Action(menu.Dispose)); };
            foreach(var d in disks) menu.Items.Add(d.Str("drive")+"    Disk "+d.Str("disk")+"    "+Capacity(d.Get("free"))+" free",
                null,delegate { Navigate("Backups",ownerId:d.Str("id")); });
            footer.Text="Choose a destination.";
            menu.Show(review,0,review.Height);
        } catch(Exception ex) {
            if(!IsDisposed && token==generation) footer.Text=ex is ApiError?ex.Message:"Cannot check recovery disks.";
        } finally { if(!IsDisposed) review.Enabled=true; }
    }
    const string DnsImpact="CoreDNS reloads automatically. Cached answers may keep the old TTL.";
    Form DnsTtlSheet(string id,Obj node) {
        var form=Sheet("CoreDNS · Review TTL",342,topic:"Settings",explain:()=>
            "TTL controls how long DNS clients can cache this answer. A shorter time increases lookups. Review the record and test both UDP and TCP after applying a change.");
        var heading=Caption(node.Str("name")+"    ·    A record",Section,Ink);
        heading.SetBounds(D(22),D(13),D(546),D(32));
        var label=Caption("New TTL (seconds)",TextFont,Ink);
        label.SetBounds(D(22),D(59),D(154),D(30));
        int old=(int)node.Num("ttl");
        var ttl=new NumericUpDown {AccessibleName="New TTL in seconds",Minimum=0,Maximum=Int32.MaxValue,Value=old};
        ttl.SetBounds(D(183),D(60),D(134),D(30));
        var current=Caption("Configured    "+old+" s",TextFont,Hint);
        current.SetBounds(D(336),D(59),D(232),D(30));
        var status=Caption("",Strong,Ink);
        status.SetBounds(D(22),D(103),D(546),D(48));
        var routes=new ListBox {AccessibleName="Matching proxy names",BackColor=Paper,ForeColor=Ink,
            BorderStyle=BorderStyle.None,IntegralHeight=false,HorizontalScrollbar=true};
        routes.SetBounds(D(22),D(159),D(546),D(76));
        var note=Caption("",TextFont,Hint);
        note.SetBounds(D(22),D(240),D(546),D(34));
        form.Controls.AddRange(new Control[]{heading,label,ttl,current,status,routes,note});
        var review=Command(form,"Check DNS",22,286,130); Accent(review);
        var save=Command(form,"Save patch",162,286,130);
        var apply=Command(form,"Review change",302,286,150);
        var close=Command(form,"Close",466,286,102); close.DialogResult=DialogResult.Cancel;
        form.CancelButton=close; form.AcceptButton=review;
        bool settings=node.ContainsKey("outcome"), recovery=node.Str("outcome")=="Recovery required";
        var adopt=Command(form,"Adopt observed",22,286,170);
        var stop=Command(form,"Stop tracking",202,286,155);
        ttl.Enabled=!recovery;
        Obj draft=null;
        EventHandler reset=delegate {
            bool tracking=settings && ttl.Value==old;
            adopt.Visible=tracking && (recovery || node.Yes("drift") || !node.ContainsKey("desired"));
            stop.Visible=tracking && !recovery && node.ContainsKey("desired");
            review.Visible=save.Visible=apply.Visible=!tracking;
            form.AcceptButton=tracking?null:review;
            draft=null; routes.Items.Clear(); apply.Enabled=save.Enabled=false; review.Enabled=ttl.Value!=old;
            note.Text="Saving a patch leaves live DNS unchanged.";
            status.Text=review.Enabled?"Check both zones and find matching proxy names.":"Enter a different TTL to check the change.";
            if(tracking) {
                status.Text=recovery?"Interrupted change. Check History before adopting the current TTL.":
                    node.ContainsKey("desired")?"Tracked TTL    "+node.Str("desired")+" s":"This zone has no tracked TTL.";
                note.Text="Tracking checks both zones over UDP and TCP. DNS stays unchanged.";
            }
            routes.Visible=!tracking;
            if(settings) {
                form.ClientSize=new Size(form.ClientSize.Width,D(tracking?244:342));
                note.Top=D(tracking?142:240);
                adopt.Top=stop.Top=close.Top=D(tracking?188:286);
            }
        };
        ttl.ValueChanged+=reset; reset(null,null);
        EventHandler track=async (sender,e)=>{
            ttl.Enabled=adopt.Enabled=stop.Enabled=false;
            status.Text="Checking CoreDNS over UDP and TCP…";
            try {
                var approval=await PopupRead(status,status.Text,"dns/preview",new {uid=id,sha256=node.Str("sha256"),ttl=old,action=sender==stop?"external":"adopt"});
                if(!form.IsDisposed && await Confirm(form,"CoreDNS TTL","dns",approval,"Local tracking only.")) {
                    form.Close(); Reload(true);
                } else if(!form.IsDisposed) reset(null,null);
            } catch(Exception ex) {
                if(!form.IsDisposed) status.Text=ex is ApiError?ex.Message:"Refresh DNS and review History before retrying.";
            } finally {
                if(!form.IsDisposed) { ttl.Enabled=!recovery; adopt.Enabled=stop.Enabled=true; }
            }
        };
        adopt.Click+=track; stop.Click+=track;
        review.Click+=async delegate {
            reset(null,null); ttl.Enabled=review.Enabled=false; status.Text="Checking CoreDNS over UDP and TCP…";
            try {
                var result=await PopupRead(status,status.Text,"dns/review",new {uid=id,sha256=node.Str("sha256"),ttl=(int)ttl.Value});
                if(form.IsDisposed) return;
                routes.Items.AddRange(result.Items("routes"));
                if(routes.Items.Count==0) routes.Items.Add("No matching proxy names found");
                status.Text="UDP and TCP verified    ·    "+old+" s → "+result.Str("after")+" s    ·    Corefile line "+result.Str("line")+
                    (result.Num("skipped")>0?"\r\nSkipped proxy entries    "+result.Str("skipped"):"");
                draft=result; save.Enabled=true;
                apply.Enabled=result.Num("skipped")==0;
            } catch(Exception ex) {
                if(!form.IsDisposed) status.Text=ex is ApiError?ex.Message:"DNS review unavailable. Check Docker and proxy access.";
            } finally { if(!form.IsDisposed) ttl.Enabled=review.Enabled=true; }
        };
        apply.Click+=async delegate {
            ttl.Enabled=review.Enabled=save.Enabled=apply.Enabled=false;
            try {
                var approval=await PopupRead(status,"Rechecking CoreDNS before review…","dns/preview",new {uid=id,sha256=node.Str("sha256"),ttl=(int)ttl.Value});
                if(!form.IsDisposed && await Confirm(form,"CoreDNS TTL","dns",approval,DnsImpact)) {
                    form.Close(); Reload(true);
                }
            } catch(Exception ex) {
                if(!form.IsDisposed) { reset(null,null); status.Text=ex is ApiError?ex.Message:"Check History and refresh DNS before retrying."; }
            } finally {
                if(!form.IsDisposed) { ttl.Enabled=review.Enabled=true; save.Enabled=apply.Enabled=draft!=null; }
            }
        };
        save.Click+=delegate {
            if(draft!=null && SaveEnvironmentFile(form,"Corefile-"+draft.Str("zone").Substring(2)+"-"+draft.Str("after")+"s",
                ".patch","Corefile patch",draft.Str("patch"))) note.Text="Patch saved. Live DNS is unchanged.";
        };
        return form;
    }
    Form RecoveryCopySheet(Obj approval) {
        var plan=approval.Map("plan");
        var old=plan.Rows("replace").ToArray();
        bool pocket=plan.Str("target").StartsWith("recovery/pocketrisu/");
        bool stack=plan.ContainsKey("volumes");
        var form=Details("Review backup",stack?plan.Str("project")+" · "+plan.Str("service"):pocket?"PocketRisu · Encrypted backup":"Encrypted backup",old.Length>0?
            "After verification, permanently remove "+old.Length+" older "+(old.Length==1?"copy.":"copies."):
            "Recovery requires this Windows profile. Existing files stay in place.",
            plan.Str("disk")==""?"Data folder":"Disk "+plan.Str("sourceDisk")+" → Disk "+plan.Str("destinationDisk"),"Backups","Check the destination and any copies marked for removal. Rotation permanently deletes those copies after the new backup passes verification.");
        var details=DetailPage(form,"New copy");
        Fact(details,"Private folder",plan.Str("folder"));
        Fact(details,"New file",plan.Str("name"));
        foreach(var row in old) Fact(details,"Replace after check",row.Str("name")+"    ·    "+Capacity(row.Get("size")));
        int count=plan.Map("volumes").Count;
        bool online=plan.Str("online")=="pg_basebackup";
        Fact(details,"Source",online?"PostgreSQL 19 · Online backup after approval":stack?count+(count==1?" volume":" volumes")+" · "+plan.Str("files")+
            (plan.Num("files")==1?" file":" files")+" · "+(plan.Num("bytes")<1048576?plan.Num("bytes").ToString("N0")+" bytes":Capacity(plan.Get("bytes"))):pocket?plan.Str("files")+" save files · "+plan.Str("databases")+" databases · Requires this Windows profile":
            "Live inventory and settings at creation · revision "+plan.Str("revision"));
        if(online) {
            Fact(details,"Archive limit",Capacity(plan.Get("maxBytes")));
            Fact(details,"Impact","A fast checkpoint may briefly increase disk activity.");
        } else Fact(details,"Estimated size",Capacity(plan.Get("estimatedBytes")));
        Fact(details,"Check after creation",stack?"Restore files offline. Test supported Redis, PostgreSQL and Seerr copies.":pocket?"Decrypt and start offline without the live volume. Sign-in remains untested.":
            "SHA-256, decryption and database startup in memory");
        Fact(details,"Approval expires",When(plan.Get("expires")));
        if(plan.ContainsKey("seerrLogs")) Fact(details,"Seerr logs",plan.Str("seerrLogs"));
        var evidence=DetailPage(form,"Plan details");
        evidence.Columns[0].FillWeight=27;
        evidence.Columns[1].DefaultCellStyle.Font=Small;
        Fact(evidence,"Fingerprint",approval.Str("fingerprint"));
        if(plan.Str("disk")!="") Fact(evidence,"Destination ID",plan.Str("disk"));
        foreach(var row in old) Fact(evidence,row.Str("name"),row.Str("sha256"));
        if(online) {
            Fact(evidence,"Method","pg_basebackup · Archive hash recorded after capture");
            Fact(evidence,"Windows credential",plan.Str("credential"));
        } else Fact(evidence,pocket || stack?"Manifest":"Settings digest",plan.Str(pocket || stack?"manifest":"settings"));
        Fact(evidence,pocket || stack?"Image":"Version",plan.Str(pocket || stack?"image":"release"));
        foreach(var volume in plan.Map("volumes")) Fact(evidence,volume.Key,Convert.ToString(volume.Value));
        var save=Command(form,old.Length>0?"Create and replace":"Create and check",22,463,175);
        save.DialogResult=DialogResult.OK; Accent(save); save.BringToFront();
        return form;
    }
    async void PreviewRecoveryCopy() {
        if(backupBusy) return;
        backupBusy=true;
        int token=generation;
        string disk=variableOwner;
        primary.Enabled=secondary.Enabled=false; footer.Text="Checking backup destination…";
        try {
            Obj approval;
            using(var progress=BeginRead("Checking backup destination and retention limits…"))
                approval=await Api("backups",new {action="plan",disk});
            if(IsDisposed || token!=generation) return;
            using(var form=RecoveryCopySheet(approval)) {
                if(form.ShowDialog(this)!=DialogResult.OK) { Filter(); return; }
            }
            footer.Text="Creating and checking encrypted backup…";
            Obj result;
            using(var progress=BeginRead("Creating encrypted backup and checking database startup…"))
                result=await Api("backups",new {action="store",disk,plan=approval.Map("plan"),fingerprint=approval.Str("fingerprint")});
            if(IsDisposed || token!=generation) return;
            if(result.Yes("failed") || result.Str("startup")!="Passed")
                MessageBox.Show(this,"File created. Check integrity and database startup before relying on it.","Backup needs review");
            else if(approval.Map("plan").Items("replace").Length>0 && !result.Yes("rotationComplete"))
                MessageBox.Show(this,"The new copy passed startup checks. Some older files remain. Refresh before retrying.","Rotation incomplete");
            Navigate("Backups",ownerId:disk,selectId:result.Str("name"));
        } catch(Exception ex) {
            if(!IsDisposed && token==generation) footer.Text=ex is ApiError?ex.Message:"Refresh the disk and check for the file before retrying.";
        } finally {
            backupBusy=false;
            if(!IsDisposed && page=="Backups") Actions();
        }
    }
    async void PreviewBackupLimits() {
        int token=generation;
        primary.Enabled=false;
        string impact="Allow one more backup, estimated at "+Capacity(extra.Get("estimatedBytes"))+". Approval changes limits only. Existing files stay in place.";
        try {
            var approval=await Api("settings/preview",new {revision=extra.Map("limits").Get("revision"),values=extra.Map("suggestedLimits")});
            if(IsDisposed || token!=generation) return;
            if(await Confirm(this,"Backup limits","settings",approval,impact)) Navigate("Backups");
        } catch(Exception ex) {
            if(!IsDisposed && token==generation) footer.Text=ex is ApiError?ex.Message:"Check History and refresh before retrying.";
        } finally { if(!IsDisposed && token==generation) Actions(); }
    }
    const string PathImpact="Only your user PATH changes. Running processes keep their environment. New sessions use the revised order.";
    async void ReviewPath() {
        int token=generation;
        searchPath.Enabled=false;
        try {
            var report=await Api("windows/path/tools");
            if(!IsDisposed && generation==token) using(var sheet=PathSheet(report)) sheet.ShowDialog(this);
        } catch(Exception ex) {
            if(!IsDisposed && generation==token) footer.Text=ex is ApiError?ex.Message:"Could not read PATH. Refresh and try again.";
        } finally { if(!IsDisposed) searchPath.Enabled=true; }
    }
    static string[] PathEntries(Obj identity,EnvironmentVariableTarget scope) {
        if(identity.Count==0) return null;
        string raw,stored;
        if(scope==EnvironmentVariableTarget.User) {
            using(var key=Microsoft.Win32.Registry.CurrentUser.OpenSubKey("Environment")) {
                if(key==null) return null;
                raw=key.GetValue("Path",null,Microsoft.Win32.RegistryValueOptions.DoNotExpandEnvironmentNames) as string;
                if(raw==null) return null;
                stored=key.GetValueKind("Path")==Microsoft.Win32.RegistryValueKind.ExpandString?"REG_EXPAND_SZ\0"+raw:raw;
                if(raw.EndsWith(";")) raw=raw.Substring(0,raw.Length-1);
            }
        } else {
            stored=raw=Environment.GetEnvironmentVariable("Path",scope);
            if(raw==null) return null;
        }
        using(var sha=System.Security.Cryptography.SHA256.Create()) {
            string digest=BitConverter.ToString(sha.ComputeHash(Encoding.Unicode.GetBytes(stored))).Replace("-","");
            if(!digest.Equals(identity.Str("digest"),StringComparison.OrdinalIgnoreCase)) return null;
        }
        return raw.Split(';');
    }
    Form PathSheet(Obj report) {
        var user=PathEntries(report.Map("user"),EnvironmentVariableTarget.User);
        var machine=PathEntries(report.Map("machine"),EnvironmentVariableTarget.Machine);
        bool ready=user!=null && machine!=null;
        string status=report.Str("status");
        var f=Details("Windows PATH","Windows search path",ready?
            machine.Length+" machine entries   ·   "+user.Length+" user entries   ·   "+(report.Yes("matches")?"New session verified":"New session differs"):
            status=="Unavailable"?"Review requires plain, absolute paths in both Windows registry values.":"PATH changed during review. Reopen to refresh.",
            ready?status:"Unavailable","Environment","Windows searches folders in order. Check for duplicate commands before moving a user entry. On Machine, choose Edit as admin and select Path under System variables. Changes apply to new processes.");
        var history=Command(f,"History",22,463,105); history.BringToFront();
        history.Click+=delegate { f.Close(); Navigate("History",ownerId:"user/PATH"); };
        if(!ready) return f;
        bool recovery=status=="Recovery required";
        var missing=report.Items("missingPositions").Select(x=>Convert.ToInt32(x)).ToArray();
        bool canRemove=report.Yes("matches") && missing.Length>0 && (status=="Missing folder" || status=="Duplicates");
        bool combined=canRemove && status=="Duplicates";
        var remove=Command(f,"Remove missing…",137,463,163);
        remove.Visible=canRemove; remove.Enabled=false; remove.BringToFront();
        var both=Command(f,"Review both…",448,463,132);
        both.Visible=combined; both.Enabled=missing.Length==1; both.BringToFront(); Accent(both);
        Table userList=null,machineList=null;
        Action<int,bool,int,bool,string> reviewPath=async (position,duplicates,destination,existing,folder)=>{
            f.Enabled=false;
            try {
                var draft=new Obj{{"target","user/PATH"},{"version",report.Get("version")},{"user",report.Get("user")},
                    {"machine",report.Get("machine")},{"action",recovery?"adopt":"set"}};
                if(folder!=null) draft["addFolder"]=folder;
                else if(destination>0) { draft["moveFrom"]=position; draft["moveTo"]=destination; }
                else if(position>0) draft[existing?"removeFolder":"removeMissing"]=position;
                if(duplicates) draft["removeDuplicates"]=true;
                var approval=await PopupRead(f.Controls["Context"],"Checking user PATH and folder order…","windows/preview",draft);
                string caption=folder!=null?"Add folder to user PATH":existing?"Remove folder from user PATH":destination>0?"Reorder user PATH":duplicates?"Clean up user PATH":position>0?"Remove missing folder":recovery?"Review interrupted change":"Remove duplicate entries";
                if(!f.IsDisposed && await Confirm(f,caption,"path",approval,PathImpact,folder:folder)) {
                    f.Close(); Reload(true);
                }
            } catch(Exception ex) {
                if(!f.IsDisposed) MessageBox.Show(f,ex is ApiError?ex.Message:"Check History before retrying.","Windows PATH");
            } finally { if(!f.IsDisposed) f.Enabled=true; }
        };
        remove.Click+=delegate { if(remove.Tag is int) reviewPath((int)remove.Tag,false,0,false,null); };
        both.Click+=delegate { reviewPath(missing.Length==1?missing[0]:(int)remove.Tag,true,0,false,null); };
        string home=Environment.GetFolderPath(Environment.SpecialFolder.UserProfile)+"\\";
        foreach(string scope in new[]{"Review","user","machine"}) {
            bool review=scope=="Review";
            var list=DetailPage(f,Sentence(scope),review?"Entry":"Order","Folder","Finding");
            if(scope=="user") userList=list;
            if(scope=="machine") machineList=list;
            list.SelectionMode=DataGridViewSelectionMode.FullRowSelect;
            list.Columns[1].DefaultCellStyle.WrapMode=DataGridViewTriState.False;
            list.Columns[0].FillWeight=65; list.Columns[1].FillWeight=235;
            foreach(var row in report.Rows("rows").OrderByDescending(r=>r.Str("scope")=="user")) {
                string source=row.Str("scope"),state=row.Str("state");
                bool copy=row.ContainsKey("first");
                if(review?!copy && state=="Folder":source!=scope) continue;
                string entry=(source=="user"?user:machine)[(int)row.Num("position")-1];
                if(entry.StartsWith(home,StringComparison.OrdinalIgnoreCase)) entry="~\\"+entry.Substring(home.Length);
                string finding=copy?"Copy of "+row.Str("first"):"";
                if(state!="Folder") finding+=(copy?" · ":"")+state;
                int index=list.Rows.Add((review?Sentence(source)+" ":"")+row.Str("position"),entry,finding==""?"—":finding);
                list.Rows[index].Cells[1].ToolTipText=entry;
                int position=(int)row.Num("position");
                if(source=="user" && missing.Contains(position)) list.Rows[index].Tag=position;
            }
            if(review && list.RowCount==0) list.Rows.Add("","No duplicate or unavailable folders.","");
            EventHandler select=delegate {
                if(!list.Visible || !canRemove) return;
                remove.Tag=list.SelectedRows.Count==1?list.SelectedRows[0].Tag:null;
                remove.Enabled=remove.Tag is int;
                both.Enabled=missing.Length==1 || remove.Enabled;
                remove.Text=remove.Enabled?"Remove entry "+remove.Tag+"…":"Remove missing…";
            };
            list.SelectionChanged+=select;
            list.VisibleChanged+=select;
        }
        Button preview=null;
        if(report.Yes("matches") && (status=="Duplicates" || recovery)) {
            preview=Command(f,recovery?"Review recovery":"Deduplicate…",combined?310:408,463,combined?128:172);
            preview.BringToFront(); if(!combined) Accent(preview);
            preview.Click+=delegate { reviewPath(0,false,0,false,null); };
        }
        var tools=DetailPage(f,"Tools","Executable","Entry","Folder","Skipped");
        tools.Columns[2].DefaultCellStyle.WrapMode=DataGridViewTriState.False;
        tools.Columns[0].FillWeight=102; tools.Columns[1].FillWeight=79;
        tools.Columns[2].FillWeight=201; tools.Columns[3].FillWeight=63;
        Func<Obj,string> place=row=>Sentence(row.Str("scope"))+" "+row.Str("position");
        foreach(var tool in report.Rows("tools").OrderByDescending(t=>t.Items("hits").Length).ThenBy(t=>t.Str("name"))) {
            var skipped=tool.Rows("skipped").Select(place).ToArray();
            foreach(var hit in tool.Rows("hits").DefaultIfEmpty()) {
                string folder=hit==null?"No confirmed match":
                    (hit.Str("scope")=="user"?user:machine)[(int)hit.Num("position")-1];
                if(folder.StartsWith(home,StringComparison.OrdinalIgnoreCase)) folder="~\\"+folder.Substring(home.Length);
                string label=folder.Length<=38?folder:"…"+folder.Substring(folder.Length-33);
                int index=tools.Rows.Add(tool.Str("name"),hit==null?"—":place(hit),label,skipped.Length);
                tools.Rows[index].Cells[2].ToolTipText=folder;
                tools.Rows[index].Cells[3].ToolTipText=String.Join(", ",skipped);
            }
        }
        var note=Caption("Stored order only. Linked and unreadable locations are skipped.",TextFont,Hint);
        note.SetBounds(D(22),D(463),D(560),D(36)); note.Visible=false;
        f.Controls.Add(note); note.BringToFront();
        var moveLabel=Caption("Move to",TextFont,Hint);
        moveLabel.SetBounds(D(310),D(463),D(72),D(36));
        var destinationBox=new NumericUpDown {AccessibleName="Final user position",Minimum=1,Maximum=user.Length};
        destinationBox.SetBounds(D(382),D(467),D(66),D(30));
        f.Controls.AddRange(new Control[]{moveLabel,destinationBox});
        var systemPath=Command(f,"Edit as admin…",408,463,172);
        systemPath.BringToFront();
        systemPath.Click+=delegate { if(OpenWindowsEnvironment(true)) f.Close(); };
        var move=Command(f,"Review move…",456,463,124);
        Accent(move);
        moveLabel.BringToFront(); destinationBox.BringToFront(); move.BringToFront();
        var add=Command(f,"Add folder…",22,463,105);
        add.BringToFront();
        add.Click+=delegate {
            using(var picker=new FolderBrowserDialog {Description="Choose a trusted local folder for your user PATH",ShowNewFolderButton=false}) {
                if(picker.ShowDialog(f)==DialogResult.OK) reviewPath(0,false,0,false,picker.SelectedPath);
            }
        };
        var unlink=Command(f,"Remove folder…",137,463,163);
        unlink.BringToFront();
        int start=0;
        unlink.Click+=delegate { reviewPath(start,false,0,true,null); };
        EventHandler refreshMove=delegate {
            bool show=userList.Visible && report.Yes("matches") && user.Length>1 && !recovery && status!="Pending";
            moveLabel.Visible=destinationBox.Visible=move.Visible=show;
            start=show && userList.SelectedRows.Count==1?Convert.ToInt32(userList.SelectedRows[0].Cells[0].Value):0;
            destinationBox.Enabled=start>0 && report.Rows("rows").Any(r=>r.Str("scope")=="user" && r.Num("position")==start && r.Str("state")=="Folder");
            if(start>0) destinationBox.Value=start;
            move.Enabled=false;
            note.Visible=tools.Visible;
            add.Visible=userList.Visible && report.Yes("matches") && !recovery && status!="Pending";
            history.Visible=!tools.Visible && !machineList.Visible && !add.Visible;
            unlink.Visible=show && !missing.Contains(start);
            unlink.Enabled=destinationBox.Enabled;
            unlink.Text=unlink.Enabled?"Remove entry "+start+"…":"Remove folder…";
            systemPath.Visible=machineList.Visible;
            bool userActions=!tools.Visible && !machineList.Visible;
            remove.Visible=userActions && canRemove && !unlink.Visible;
            both.Visible=userActions && !show && combined;
            if(preview!=null) preview.Visible=userActions && !show;
        };
        userList.SelectionChanged+=refreshMove;
        userList.VisibleChanged+=refreshMove;
        machineList.VisibleChanged+=refreshMove;
        tools.VisibleChanged+=refreshMove;
        refreshMove(null,EventArgs.Empty);
        destinationBox.ValueChanged+=delegate { move.Enabled=destinationBox.Enabled && start!=destinationBox.Value; };
        move.Click+=delegate { reviewPath(start,false,(int)destinationBox.Value,false,null); };
        return f;
    }
    const string WatchImpact="Local outage alerts follow the selected service names. Windows services and startup settings stay unchanged.";
    bool Watched(string id) { return Sources.Map("Windows").Map("serviceWatches").ContainsKey(id); }
    async void PreviewEmptyOverride(Obj item,string[] targets=null) {
        int token=generation;
        try {
            object draft=targets==null?(object)new {target=item.Str("target"),removeEmpty=true}:new {removeEmpty=targets};
            var approval=await Api("windows/preview",draft);
            if(IsDisposed || token!=generation) return;
            if(await Confirm(this,targets==null?"Remove empty "+item.Str("key"):"Remove empty user entries","windows",approval,"")) Navigate("History");
        } catch(Exception ex) {
            if(!IsDisposed && token==generation) footer.Text=ex is ApiError?ex.Message:"Refresh Windows scopes and check History.";
        }
    }
    async void PreviewServiceWatch(string id,bool? enabled=null) {
        int token=generation;
        try {
            var approval=await Api("watch/preview",new {target="watch/"+id.Substring(8),enabled=enabled??!Watched(id)});
            if(IsDisposed || token!=generation) return;
            if(await Confirm(this,"Windows service alert","watch",approval,WatchImpact)) Reload(true);
        } catch(Exception ex) {
            if(!IsDisposed && token==generation) footer.Text=ex is ApiError?ex.Message:"Check History and refresh before retrying.";
        }
    }
    static string PolicyName(string value) {
        return value=="no"?"Never":value=="unless-stopped"?"Unless stopped":value=="on-failure"?"On failure":Sentence(value);
    }
    void EditSavedVariable(Obj field) {
        string target=field.Str("target");
        Edit(new Entry{id=target,record=extra.Map("editors").Map(target),cells=new[]{ComposeName(target)}},"config",field.Str("key"));
    }
    async void DeploySaved(string target,Obj editor) {
        try {
            if(target.StartsWith("probes/") || target.StartsWith("limits/") || target.StartsWith("restart/"))
                target="compose/"+target.Substring(target.IndexOf('/')+1);
            var draft=new {target,savedReceipt=editor.Get("savedReceipt"),values=editor.Map("savedValues"),recreate=true};
            var approval=await Api("config/preview",draft);
            if(!IsDisposed && await Confirm(this,"Deploy saved change","config",approval,"")) Navigate("History");
        } catch(Exception ex) {
            if(!IsDisposed) footer.Text=ex is ApiError?ex.Message:"Refresh the service and check the saved change in History.";
        }
    }
    async void LoadFilePolicy(Form details,ToolStripMenuItem file,string uid,string target) {
        try {
            var editor=(await Api("compose")).Map(target);
            if(details.IsDisposed || file.IsDisposed) return;
            string current=editor.Str("fileRestartPolicy");
            var status=file.DropDownItems[0];
            if(editor.Str("uid")!=uid) { status.Text="No matching service"; return; }
            if(!editor.Yes("policyOnly")) file.DropDownItems.Insert(0,new ToolStripMenuItem("Open service",null,delegate {
                if(details!=this) details.Close();
                Navigate("Compose",selectId:target);
            }));
            if(target=="compose/standalone-migration/photoprism")
                file.DropDownItems.Add("Thumbnail sizes…",null,async delegate {
                    try {
                        var settings=(await PopupRead(details.Controls["Context"]??(Control)footer,"Reading PhotoPrism settings…","registry")).Map("editors").Map("options/standalone-migration/photoprism");
                        if(details.IsDisposed) return;
                        if(settings.Str("uid")!=uid) { footer.Text="Refresh PhotoPrism and check access to options.yml."; return; }
                        if(details!=this) details.Close();
                        Edit(new Entry{id=target,record=settings,cells=new[]{"PhotoPrism"}},"config","ThumbSize");
                    } catch(Exception ex) { if(!IsDisposed) footer.Text=ex is ApiError?ex.Message:"Check PhotoPrism settings."; }
                });
            bool combined=editor.Yes("deployProbe") && editor.Map("fileValues").Count>0;
            if(editor.Map("fileValues").Count>0)
                file.DropDownItems.Insert(1,new ToolStripMenuItem(combined?"Environment and health check…":"Edit environment…",null,delegate {
                    if(details!=this) details.Close();
                    Edit(new Entry{id=target,record=editor,cells=new[]{ComposeName(target)}},"config");
                }));
            if(editor.ContainsKey("savedReceipt"))
                file.DropDownItems.Insert(1,new ToolStripMenuItem("Deploy saved change…",null,delegate {
                    if(details!=this) details.Close();
                    DeploySaved(target,editor);
                }));
            string aliasKey=editor.Str("kavitaAlias")=="Omitted"?"kavitaAlias":"flareAlias";
            bool alias=editor.Str(aliasKey)=="Omitted";
            if(alias || editor.Str("portOverride")=="Omitted")
                file.DropDownItems.Insert(1,new ToolStripMenuItem(alias?"Preserve "+LabelFor(aliasKey)+"…":"Review port mismatch…",null,async delegate {
                    if(details!=this) details.Close();
                    try {
                        var values=new Obj{{alias?aliasKey:"portOverride","Included"}};
                        var draft=new {target,source=editor.Str("source"),version=editor.Get("version")??0,values};
                        var approval=await Api("config/preview",draft);
                        if(!IsDisposed && await Confirm(this,alias?LabelFor(aliasKey)+" network alias":"Proxy deployment map","config",approval,"")) Navigate("History");
                    } catch(Exception ex) {
                        if(!IsDisposed) footer.Text=ex is ApiError?ex.Message:"Cannot verify the Compose configuration.";
                    }
                }));
            if(editor.ContainsKey("fileProbe") && !combined)
                file.DropDownItems.Insert(1,new ToolStripMenuItem("Edit health check…",null,delegate {
                    if(details!=this) details.Close();
                    Edit(new Entry{id=target,record=editor,cells=new[]{ComposeName(target)}},"config","interval");
                }));
            if(editor.ContainsKey("fileMemory"))
                file.DropDownItems.Insert(1,new ToolStripMenuItem("Edit memory limits…",null,delegate {
                    if(details!=this) details.Close();
                    Edit(new Entry{id=target,record=editor,cells=new[]{ComposeName(target)}},"config","mem_limit");
                }));
            if(current=="") { status.Text="Saved policy unavailable"; return; }
            status.Text=editor.Yes("mappedPolicy")?"Saved restart policy · Compose":editor.Yes("policyOnly")?"Restart policy · Runtime YAML":"Saved restart policy";
            foreach(string policy in new[]{"unless-stopped","always","on-failure","no"}) {
                var item=new ToolStripMenuItem(PolicyName(policy)) {Checked=policy==current,Enabled=policy!=current};
                file.DropDownItems.Add(item);
                item.Click+=delegate {
                    if(details!=this) details.Close();
                    PreviewRestartPolicy(uid,policy,new {target,source=editor.Str("source"),version=editor.Get("version")??0,values=new {restart=policy}});
                };
            }
        } catch(Exception) {
            if(!details.IsDisposed && !file.IsDisposed) file.DropDownItems[0].Text="Compose policy unavailable";
        }
    }
    async void PreviewContainerAction(string uid,string action) {
        int token=generation;
        try {
            var approval=await Api("power/preview",new {uid,action});
            if(IsDisposed || token!=generation) return;
            string title=action=="adopt"?"Accept current state":Sentence(action);
            if(await Confirm(this,title+" · "+approval.Map("plan").Str("name"),"power",approval,""))
                Navigate("History");
        } catch(Exception ex) {
            if(!IsDisposed && token==generation) footer.Text=ex is ApiError?ex.Message:"Check History before retrying.";
        }
    }
    async void PreviewCleanupRepair() {
        try {
            var approval=await Api("vhdx/preview",new Obj());
            if(!IsDisposed && await Confirm(this,"Docker cleanup coordinator","vhdx",approval,"")) Navigate("History");
        } catch(Exception ex) {
            if(!IsDisposed) MessageBox.Show(this,ex is ApiError?ex.Message:"Check History before retrying.","Docker cleanup");
        }
    }
    async void PreviewWinGetRepair() {
        try {
            var approval=await Api("winget/preview",new Obj());
            if(!IsDisposed && await Confirm(this,"WinGet user upgrades","winget",approval,"")) Navigate("History");
        } catch(Exception ex) {
            if(!IsDisposed) footer.Text=ex is ApiError?ex.Message:"Check History before retrying.";
        }
    }

    async void PreviewRestartPolicy(string uid,string policy,object file=null) {
        int token=generation;
        try {
            string route=file==null?"restart":"config";
            var approval=await Api(route+"/preview",file??new {uid,policy});
            if(IsDisposed || token!=generation) return;
            if(await Confirm(this,(file==null?"Docker":"Compose file")+" restart policy · "+approval.Map("plan").Str("name"),route,approval,""))
                Navigate("History");
        } catch(Exception ex) {
            if(!IsDisposed && token==generation) footer.Text=ex is ApiError?ex.Message:"Check History before retrying.";
        }
    }
    async void PreviewRestore(Obj receipt) {
        bool recovering=receipt.Yes("recover");
        string route=recovering?"config":receipt.Str("restore");
        if(route=="") return;
        int token=generation;
        secondary.Enabled=false;
        footer.Text="Checking the current revision and target…";
        try {
            Func<Task<Obj>> preview=()=>recovering?
                Api("config/preview",new {recoveryReceipt=receipt.Get("id"),fingerprint=receipt.Str("fingerprint")}):
                Api("history/preview",new {id=receipt.Get("id"),fingerprint=receipt.Str("fingerprint")});
            var approval=await preview();
            if(IsDisposed || token!=generation) return;
            var plan=approval.Map("plan");
            string name=route=="memory"?ReceiptName(plan.Str("target")):route=="config"?(plan.Str("target")=="config/photoprism/options"?ReceiptName(plan.Str("target")):"Compose file · "+plan.Str("name")):route=="restart"?"restart policy · "+plan.Str("name"):route=="deploy"?plan.Str("name"):route=="compose"?plan.ContainsKey("changes")?plan.Items("changes").Length+" service drafts":
                ComposeName(plan.Str("target")):route=="settings"?"visualizer preferences":
                route=="latency"?"latency alert":route=="media"?plan.ContainsKey("changes")?"media preferences":AppName(plan.Str("app"))+" preferences":route=="ram"?"RAM alert":
                route=="taskage"?DisplayName(plan.Str("name")):route=="guard"?"Shared Network Guard":route=="vhdx"?"Docker cleanup":route=="winget"?"WinGet worker":route=="wsl"?"WSL 2 resources":route=="assistant"?"assistant preferences":route=="watch"?"service alert":route=="startup" || route=="path"?ReceiptName(plan.Str("target")):plan.ContainsKey("changes")?"user preferences":plan.Str("key");
            string impact=route=="compose"?"Restores local drafts only. Running services and files stay unchanged.":
                route=="settings"?"Restores the selected local settings. Existing backup files stay in place.":
                route=="taskage"?TaskAgeImpact:route=="wsl"?WslImpact:
                route=="assistant"?AssistantImpact:
                route=="latency"?LatencyImpact:
                route=="watch"?WatchImpact:
                route=="dns"?DnsImpact:
                route=="ram"?"Changes the local alert for this container. The RAM limit stays unchanged.":
                route=="startup"?StartupImpact(plan):
                route=="path"?PathImpact:
                route=="windows"?"Updates the Windows environment for new processes.":
                plan.Str("section")=="rss"?"Changes the RSS schedule for all indexers. A sync may run immediately.":
                plan.Str("section")=="queue"?QueueImpact:
                plan.Str("section")=="limits"?LimitsImpact:
                plan.Str("app")=="qbittorrent"?"Changes transfer limits in both speed modes. Zero removes a limit.":
                "Restores application preferences for all users.";
            footer.Text="";
            if(await Confirm(this,"Restore "+name,route,approval,impact,preview)) Reload(true);
        } catch(Exception ex) {
            if(!IsDisposed && token==generation) footer.Text=ex is ApiError?ex.Message:"Check History and refresh before retrying.";
        } finally { if(!IsDisposed && token==generation) Actions(); }
    }
    const string LibraryImpact="Library delay controls when Jellyfin scans after file changes. Shorter retention can permanently delete older server logs and activity records. Restoring settings cannot recover them.";
    static string JellyfinValue(string key,object value) {
        if(value==null) return "—";
        int count=Convert.ToInt32(value);
        if(key.EndsWith("Pct")) return count+"%";
        if(key.EndsWith("Days")) return count+(count==1?" day":" days");
        return count>=60 && count%60==0?count/60+" min":count+" s";
    }
    void JellyfinPreferences(Obj item) {
        if(item.Str("app")!="jellyfin" || item.Map("values").Count==0) { footer.Text="Refresh Jellyfin and try again."; return; }
        using(var f=JellyfinSheet(item)) f.ShowDialog(this);
    }
    Form JellyfinSheet(Obj item) {
        var stored=item.Map("values");
        var prior=item.Map("desired");
        bool changed=item.Yes("sourceChanged");
        bool drift=prior.Count!=0 && stored.Any(p=>!Object.Equals(p.Value,prior.Get(p.Key)));
        var live=item.Map("runtime");
        string context=live.Count>0?item.Str("sessions")+" sessions    ·    "+item.Str("playback")+" with playback    ·    "+When(item.Get("checked")):
            "Stored in system.xml    ·    Connect to compare live settings and check playback";
        var f=Details("Jellyfin preferences","Jellyfin "+item.Str("version"),context,
            changed?"Source changed":prior.Count==0?"Not tracked":drift?"Drift":"Matches","Media apps");
        var table=DetailPage(f,"Preferences","Setting","Stored","Live","Tracked");
        foreach(var p in stored.OrderByDescending(p=>prior.Count!=0 && !Object.Equals(p.Value,prior.Get(p.Key)))) {
            int i=table.Rows.Add(LabelFor(p.Key),JellyfinValue(p.Key,p.Value),live.Count==0?"Unknown":JellyfinValue(p.Key,live.Get(p.Key)),JellyfinValue(p.Key,prior.Get(p.Key)));
            table.Rows[i].Tag=p.Key;
            if(live.Count>0 && !Object.Equals(p.Value,live.Get(p.Key))) table.Rows[i].Cells[2].Style.ForeColor=Amber;
            if(prior.Count!=0 && !Object.Equals(p.Value,prior.Get(p.Key))) table.Rows[i].Cells[1].Style.ForeColor=Amber;
        }
        var track=Command(f,changed || drift?"Update baseline":"Track changes",22,463,156);
        var stop=Command(f,"Stop tracking",188,463,141);
        track.BringToFront(); stop.BringToFront();
        track.Enabled=prior.Count==0 || changed || drift || item.Str("outcome")=="Recovery required";
        stop.Visible=prior.Count>0 && item.Str("outcome")!="Recovery required";
        if(!track.Enabled && stop.Visible) stop.Left=track.Left;
        track.Visible=track.Enabled;
        var note=Caption("Tracking affects only the local registry.",Small,Hint); note.BackColor=Paper;
        note.SetBounds(D(changed || drift?338:197),D(453),D(changed || drift?246:388),D(55)); f.Controls.Add(note); note.BringToFront();
        EventHandler plan=async delegate(object sender,EventArgs e) {
            bool remove=sender==stop;
            track.Enabled=stop.Enabled=false;
            try {
                var review=await PopupRead(f.Controls["Context"],"Checking Jellyfin preferences…","media/preview",new {app="jellyfin",source=item.Str("source"),revision=item.Get("revision"),
                    action=remove?"external":"adopt"});
                if(f.IsDisposed || !f.Visible) return;
                if(await Confirm(f,remove?"Stop tracking Jellyfin":"Track Jellyfin preferences","media",review,
                    "Changes only the local baseline. Jellyfin settings and service state stay unchanged.")) {
                    f.Close(); Reload(true);
                }
            } catch(Exception ex) {
                if(!f.IsDisposed) { note.ForeColor=Amber; note.Text=ex is ApiError?ex.Message:"Refresh the application and try again."; }
            } finally { if(!f.IsDisposed) track.Enabled=stop.Enabled=true; }
        };
        bool connected=live.Count>0;
        if(item.Map("resume").Yes("supported") || item.Map("library").Yes("supported") || (!connected && item.ContainsKey("connection"))) {
            var edit=Command(f,ConnectionAction(item),431,463,149);
            edit.BringToFront(); Accent(edit);
            note.Width=edit.Left-note.Left-D(6);
            note.Text="";
            string section="";
            if(connected) {
                EventHandler select=delegate {
                    string key=table.CurrentRow==null?"":(string)table.CurrentRow.Tag;
                    section=item.Map("resume").Map("values").ContainsKey(key)?"resume":"library";
                    edit.Enabled=item.Map(section).Map("values").ContainsKey(key);
                    edit.Text=section=="resume"?"Edit resume…":"Edit library…";
                };
                table.CurrentCellChanged+=select;
                f.Shown+=select;
            }
            edit.Click+=delegate {
                f.Close();
                if(connected) Edit(new Entry{id="media/jellyfin/"+section,record=item.Map(section),cells=new[]{"Jellyfin"}},"media");
                else Connection(item);
            };
        } else if(live.Count>0) {
            note.Text=item.Num("playback")>0?"Playback active.":"Check stored and live values before editing.";
        }
        track.Click+=plan; stop.Click+=plan;
        return f;
    }
    static string JobInterval(Obj job) {
        int minutes=(int)job.Num("interval");
        if(minutes<=0) return "—";
        if(minutes%1440==0) return minutes/1440+(minutes==1440?" day":" days");
        if(minutes%60==0) return minutes/60+" h";
        return minutes+" min";
    }
    static string MediaHealth(Obj item) {
        if(!item.ContainsKey("health")) return "—";
        if(item.Get("health")==null) return "Unknown";
        var reports=item.Rows("health").ToArray();
        if(reports.Length==0) return "Clear";
        string level=reports[0].Str("level");
        int count=reports.Count(r=>r.Str("level")==level);
        return count+" "+level+(count==1?"":"s")+(count<reports.Length?" +"+(reports.Length-count):"");
    }
    Form AlertGroupSheet(bool ram,bool watch=false) {
        var form=Sheet(watch?"Windows services · Outage alerts":ram?"Containers · RAM alerts":"Monitors · Latency alerts",552,
            topic:watch?"Windows":ram?"Containers":"Monitors",explain:()=>watch?
            "Choose services to watch for outages. These rules control local alerts. They cannot start or restart a service.":ram?
            "Select containers and choose a percentage of their RAM caps. Consecutive high samples trigger a warning. The actual Docker limits stay unchanged.":
            "Select monitors, then set a response time and the number of consecutive slow checks. These local alerts leave Kuma settings unchanged.");
        form.ClientSize=new Size(D(734),D(552));
        var filter=new TextBox {AccessibleName=watch?"Filter services":ram?"Filter containers":"Filter monitors",MaxLength=128};
        filter.SetBounds(D(20),D(20),D(290),D(30));
        var select=Command(form,"Select shown",440,15,144);
        var clear=Command(form,"Clear all",594,15,120);
        var table=ReviewTable(watch?"Windows services":ram?"Running containers":"Current HTTP and port monitors");
        table.SetBounds(D(20),D(62),D(694),D(322));
        table.Columns.Add(new DataGridViewCheckBoxColumn {Name="Selected",HeaderText="",Width=D(38),AutoSizeMode=DataGridViewAutoSizeColumnMode.None});
        foreach(string field in new[]{watch?"Service":ram?"Container":"Monitor",watch?"State":ram?"RAM cap":"Latency","Current rule"}) table.Columns.Add(field,field);
        table.Columns[1].FillWeight=216; table.Columns[2].FillWeight=ram?106:64; table.Columns[3].FillWeight=135;
        string provider=watch?"Windows":ram?"Docker":"Kuma";
        var source=Sources.Map(provider);
        var policies=ram?Stats.Map("pressure"):source.Map("latency");
        bool current=!disconnected && Fresh(provider) && (!ram || Fresh("Stats"));
        foreach(var pair in source.Map("nodes").OrderBy(p=>((Obj)p.Value).Str("name"))) {
            var n=(Obj)pair.Value;
            if(watch) {
                if(!current || n.Str("kind")!="service") continue;
                int index=table.Rows.Add(false,ComponentName(n),Sentence(n.Str("state")),Watched(pair.Key)?"On":"Off");
                table.Rows[index].Tag=new Obj{{"target","watch/"+n.Str("name")}};
                continue;
            }
            var policy=policies.Map(pair.Key);
            if(ram) {
                object cap=n.Map("limits").Get("memory");
                if(!current || n.Str("kind")!="container" || n.Str("state")!="running" || cap==null ||
                    policy.Get("after")!=null && !Object.Equals(policy.Map("after").Get("limit"),cap)) continue;
                int index=table.Rows.Add(false,ComponentName(n),RamCap(cap),RamRule(policy.Get("after")));
                table.Rows[index].Tag=new Obj{{"uid",pair.Key},{"version",policy.Get("version")??0},{"limit",cap}};
                continue;
            }
            if(!current || n.Get("latencyKey")==null || n.Str("state")!="up" || n.Get("pingMs")==null) continue;
            if(policy.Get("after")!=null && policy.Map("after").Str("binding")!=n.Str("latencyKey")) continue;
            int i=table.Rows.Add(false,ComponentName(n),n.Str("pingMs")+" ms",LatencyRule(policy.Get("after")));
            table.Rows[i].Tag=new Obj{{"uid",pair.Key},{"version",policy.Get("version")??0},{"binding",n.Get("latencyKey")}};
        }
        var limit=Caption(ram?"Alert at (%)":"Alert at (ms)",TextFont,Ink); limit.SetBounds(D(20),D(396),D(99),D(30));
        var ms=new TextBox {AccessibleName=ram?"RAM threshold in percent":"Threshold in milliseconds",MaxLength=10};
        ms.SetBounds(D(122),D(398),D(85),D(30));
        var count=Caption("Consecutive readings",TextFont,Ink); count.SetBounds(D(234),D(396),D(173),D(30));
        var required=new NumericUpDown {AccessibleName="Consecutive readings",Minimum=1,Maximum=10,Value=3};
        required.SetBounds(D(409),D(398),D(64),D(30));
        var off=new CheckBox {Text="Turn off alerts"}; off.SetBounds(D(553),D(395),D(161),D(32));
        var status=Caption("",TextFont,Hint); status.SetBounds(D(20),D(435),D(694),D(51));
        var preview=Command(form,"Review changes",20,497,173); Accent(preview);
        form.Controls.AddRange(new Control[]{filter,table,limit,ms,count,required,off,status});
        if(watch) {
            limit.Text="Alert when a service stops, pauses or disappears.";
            limit.Width=D(510);
            ms.Visible=count.Visible=required.Visible=false;
            table.Columns[2].FillWeight=98; table.Columns[3].FillWeight=83;
        }
        var changes=new List<Obj>();
        var rows=table.Rows.Cast<DataGridViewRow>();
        EventHandler refresh=delegate {
            ms.Enabled=required.Enabled=!off.Checked;
            int threshold;
            bool valid=Int32.TryParse(ms.Text,out threshold) && threshold>=1 && threshold<=(ram?100:60000);
            if(off.Checked) threshold=0;
            var selected=rows.Where(r=>true.Equals(r.Cells[0].Value)).ToArray();
            changes.Clear();
            foreach(var row in selected) {
                var draft=(Obj)row.Tag;
                if(watch) {
                    bool enabled=!off.Checked;
                    if((row.Cells[3].Value.ToString()=="On")!=enabled)
                        changes.Add(new Obj(draft){{"enabled",enabled}});
                    continue;
                }
                var rule=policies.Map(draft.Str("uid")).Map("after");
                if(rule.Num(ram?"threshold":"milliseconds")==threshold && (threshold==0 || rule.Num("required")==(int)required.Value)) continue;
                changes.Add(new Obj(draft){{ram?"percent":"milliseconds",threshold},{"required",(int)required.Value}});
            }
            int shown=rows.Count(r=>r.Visible);
            select.Enabled=shown>0; clear.Enabled=selected.Length>0;
            if(watch) {
                preview.Enabled=changes.Count>0 && changes.Count<=16;
                status.Text=shown+" shown    ·    "+selected.Length+" selected    ·    "+
                    (changes.Count>16?"Limit each review to 16 changes.":changes.Count+" to turn "+(off.Checked?"off":"on"));
                return;
            }
            preview.Enabled=(valid || off.Checked) && changes.Count>0 && changes.Count<=50;
            status.Text=table.RowCount==0?(ram?"No eligible containers. Refresh Docker and Stats or review paused alerts individually.":"No current HTTP or port readings. Refresh Monitors or review saved rules individually."):
                shown+" shown    ·    "+selected.Length+" selected    ·    "+(selected.Length==0?(ram?"Choose running containers. Review paused alerts separately.":"Choose monitors with current HTTP or port readings."):
                !valid && !off.Checked?(ram?"Enter 1 to 100%.":"Enter 1 to 60,000 ms."):changes.Count>50?"Limit each review to 50 changes.":
                changes.Count==0?"Rules already match.":changes.Count+" to change    ·    Local alerts only");
        };
        Action<int> toggle=i=>{
            if(i<0) return;
            var cell=table.Rows[i].Cells[0]; cell.Value=!true.Equals(cell.Value);
            refresh(null,EventArgs.Empty);
        };
        table.CellClick+=delegate(object sender,DataGridViewCellEventArgs e) { toggle(e.RowIndex); };
        table.KeyDown+=delegate(object sender,KeyEventArgs e) {
            if(e.KeyCode==Keys.Space && table.CurrentRow!=null) { e.SuppressKeyPress=true; toggle(table.CurrentRow.Index); }
        };
        filter.TextChanged+=delegate {
            table.CurrentCell=null;
            foreach(var row in rows) row.Visible=row.Cells[1].Value.ToString().IndexOf(filter.Text.Trim(),StringComparison.OrdinalIgnoreCase)>=0 ||
                watch && ((Obj)row.Tag).Str("target").Substring(6).IndexOf(filter.Text.Trim(),StringComparison.OrdinalIgnoreCase)>=0;
            refresh(null,EventArgs.Empty);
        };
        select.Click+=delegate { foreach(var row in rows.Where(r=>r.Visible)) row.Cells[0].Value=true; refresh(null,EventArgs.Empty); };
        clear.Click+=delegate { foreach(var row in rows) row.Cells[0].Value=false; refresh(null,EventArgs.Empty); };
        ms.TextChanged+=refresh; required.ValueChanged+=refresh; off.CheckedChanged+=refresh;
        form.Shown+=delegate {
            SendMessage(filter.Handle,0x1501,(IntPtr)1,filter.AccessibleName);
            filter.Focus(); table.ClearSelection(); refresh(null,EventArgs.Empty);
        };
        BindGroupReview(form,preview,status,changes,watch?"Service alerts":ram?"RAM alerts":"Latency alerts",watch?"watch":ram?"ram":"latency");
        return form;
    }
    static bool MediaGroupReady(Obj item,Obj settings) {
        return settings.Yes("supported") && !settings.Yes("sourceChanged") && item.Get("health")!=null &&
            !item.Rows("health").Any(h=>h.Str("level")=="error") &&
            settings.Str("outcome")!="Pending" && settings.Str("outcome")!="Recovery required";
    }
    Form RssGroupSheet() {
        var form=Sheet("Media apps · RSS schedules",370,topic:"Media apps",explain:()=>
            "Choose the apps and sync interval in minutes. Check the projected daily request count before applying. Shorter intervals increase indexer traffic.");
        Action<string,int,int,int> label=(text,x,y,w)=>{
            var field=Caption(text,TextFont,Hint);
            field.SetBounds(D(x),D(y),D(w),D(32)); form.Controls.Add(field);
        };
        label("Application",22,13,158); label("Current interval",203,13,166); label("Next scheduled sync",380,13,190);
        var apps=new List<CheckBox>();
        foreach(var item in extra.Rows("apps").Where(a=>new[]{"sonarr","radarr","lidarr"}.Contains(a.Str("app")))) {
            var rss=item.Map("rss");
            int y=50+apps.Count*40;
            var select=new CheckBox {Text=AppName(item.Str("app")),Tag=rss,Enabled=MediaGroupReady(item,rss)};
            select.SetBounds(D(22),D(y),D(158),D(32)); apps.Add(select); form.Controls.Add(select);
            label(rss.Get("effective")!=null?rss.Str("effective")+" min":"Unavailable",203,y,166);
            label(When(item.Map("tasks").Map("RssSync").Get("next")),380,y,190);
        }
        label("New interval",22,188,152);
        var minutes=new NumericUpDown {AccessibleName="RSS interval in minutes",Minimum=10,Maximum=120};
        minutes.SetBounds(D(203),D(190),D(98),D(30)); form.Controls.Add(minutes);
        label("minutes  ·  10 to 120",315,188,235);
        var status=Caption("",TextFont,Hint);
        status.SetBounds(D(22),D(234),D(546),D(63)); form.Controls.Add(status);
        var preview=Command(form,"Review changes",22,312,171); Accent(preview);
        var changes=new List<Obj>();
        EventHandler refresh=delegate {
            var selected=apps.Where(b=>b.Checked).Select(b=>(Obj)b.Tag).ToArray();
            if(!minutes.Enabled && selected.Length>0) {
                minutes.Enabled=true;
                minutes.Value=(decimal)selected[0].Num("effective");
            }
            minutes.Enabled=selected.Length>0;
            changes.Clear();
            foreach(var rss in selected.Where(r=>r.Num("effective")!=(int)minutes.Value))
                changes.Add(new Obj{{"app",rss.Str("app")},{"section","rss"},{"revision",rss.Get("revision")},
                    {"source",rss.Str("source")},{"action","set"},{"values",new Obj{{"rssSyncInterval",(int)minutes.Value}}}});
            preview.Enabled=changes.Count>0;
            status.Text=selected.Length==0?(apps.Any(b=>!b.Enabled)?"Review health and settings for unavailable apps.":"Choose the apps to update."):
                changes.Count==0?"The selected schedules already use this interval.":
                "Estimated syncs per day for selected apps    "+selected.Sum(r=>1440/r.Num("effective")).ToString("0.#")+
                " → "+(1440m*selected.Length/minutes.Value).ToString("0.#")+"\nChanging "+String.Join(", ",changes.Select(c=>AppName(c.Str("app"))))+".";
        };
        foreach(var app in apps) app.CheckedChanged+=refresh;
        minutes.ValueChanged+=refresh;
        refresh(null,EventArgs.Empty);
        BindGroupReview(form,preview,status,changes,"RSS schedules","media");
        return form;
    }
    const string ImportImpact="Higher reserves can block imports. Hard links share file contents. Copies can use more space. Restoring settings cannot undo imports.";
    Form ReleaseLimitsSheet(bool imports=false) {
        string section=imports?"imports":"limits",title=imports?"Imports":"Release limits";
        var form=Sheet("Media apps · "+title,361,topic:"Media apps",explain:()=>imports?ImportImpact:LimitsImpact);
        Action<string,int,int,int> label=(text,x,y,w)=>{
            var field=Caption(text,TextFont,Hint);
            field.SetBounds(D(x),D(y),D(w),D(32)); form.Controls.Add(field);
        };
        string[] keys=imports?new[]{"minimumFreeSpaceWhenImporting"}:new[]{"minimumAge","retention","maximumSize"};
        label("Application",22,13,138); label(imports?"Reserve (MB)":"Min age (min)",164,13,128);
        if(imports) { label("Hard links",301,13,130); label("Least free",438,13,134); }
        else { label("Retention (days)",301,13,135); label("Max size (MB)",438,13,134); }
        var apps=new List<CheckBox>();
        foreach(var item in extra.Rows("apps").Where(a=>new[]{"sonarr","radarr","lidarr"}.Contains(a.Str("app")))) {
            var limits=item.Map(section);
            int y=50+apps.Count*40;
            var select=new CheckBox {Text=AppName(item.Str("app")),Tag=limits,Enabled=MediaGroupReady(item,limits)};
            select.SetBounds(D(22),D(y),D(138),D(32)); apps.Add(select); form.Controls.Add(select);
            for(int i=0;i<keys.Length;i++) label(LimitValue(keys[i],limits.Map("values").Get(keys[i])),164+i*137,y,128);
            if(imports) {
                label(limits.Map("values").ContainsKey("copyUsingHardlinks")?Val(limits.Map("values").Get("copyUsingHardlinks")):"Unknown",301,y,130);
                label(limits.ContainsKey("leastFreeBytes")?Capacity(limits.Get("leastFreeBytes")):"Unknown",438,y,134);
            }
        }
        label(imports?"New values":"New limits",22,180,138);
        var inputs=new Dictionary<string,TextBox>();
        for(int i=0;i<keys.Length;i++) {
            var input=new TextBox {AccessibleName=LabelFor(keys[i])};
            input.SetBounds(D(164+i*137),D(182),D(124),D(30)); form.Controls.Add(input);
            inputs[keys[i]]=input;
        }
        ComboBox links=null;
        if(imports) {
            links=new ComboBox {AccessibleName="Prefer hard links",DropDownStyle=ComboBoxStyle.DropDownList};
            links.Items.AddRange(new object[]{"Keep current","Prefer links","Use copies"});
            links.SelectedIndex=0;
            links.SetBounds(D(301),D(182),D(132),D(30)); form.Controls.Add(links);
        }
        label(imports?"Blank keeps the reserve. Hard links require the same file system.":"Blank keeps each value. Zero disables a limit.",22,215,546);
        var status=Caption("",TextFont,Hint);
        status.SetBounds(D(22),D(249),D(546),D(48)); form.Controls.Add(status);
        var preview=Command(form,"Review changes",22,305,171); Accent(preview);
        var changes=new List<Obj>();
        EventHandler refresh=delegate {
            preview.Enabled=false;
            changes.Clear();
            var edits=new Obj();
            if(imports && links.SelectedIndex>0) edits["copyUsingHardlinks"]=links.SelectedIndex==1;
            foreach(var p in inputs) {
                string text=p.Value.Text.Trim();
                if(text=="") continue;
                int number;
                if(!Int32.TryParse(text,System.Globalization.NumberStyles.None,null,out number) || imports && number<1) {
                    status.Text=imports?"Enter a positive whole number of MB.":LabelFor(p.Key)+" requires a whole number from 0 to 2147483647.";
                    return;
                }
                edits[p.Key]=number;
            }
            foreach(var limits in apps.Where(b=>b.Checked).Select(b=>(Obj)b.Tag)) {
                var current=limits.Map("values");
                if(edits.All(p=>Object.Equals(p.Value,current.Get(p.Key)))) continue;
                var values=new Obj(current);
                foreach(var p in edits) values[p.Key]=p.Value;
                changes.Add(new Obj{{"app",limits.Str("app")},{"section",section},{"revision",limits.Get("revision")},
                    {"source",limits.Str("source")},{"action","set"},{"values",values}});
            }
            preview.Enabled=changes.Count>0;
            status.Text=!apps.Any(b=>b.Checked)?(apps.Any(b=>!b.Enabled)?"Review health and settings for unavailable apps.":"Choose the apps to update."):
                edits.Count==0?(imports?"Enter a reserve or choose a copy method.":"Enter one or more limits."):changes.Count==0?"The selected apps already use these settings.":
                "Changing "+String.Join(", ",changes.Select(c=>AppName(c.Str("app"))))+".";
        };
        foreach(var b in apps) b.CheckedChanged+=refresh;
        foreach(var input in inputs.Values) input.TextChanged+=refresh;
        if(imports) links.SelectedIndexChanged+=refresh;
        refresh(null,EventArgs.Empty);
        BindGroupReview(form,preview,status,changes,title,"media");
        return form;
    }
    Form MediaGroupSheet(bool retries=false) {
        string caption=retries?"Failed downloads":"Display preferences";
        var form=Sheet("Media apps · Bulk edit",retries?286:486,topic:"Media apps",explain:()=>retries?
            "Select the apps and retry behavior. A retry can start a new search or download. Reverting the setting cannot undo work that already started.":
            "Choose applications and change only the fields they should share. Review each application's current and proposed values before applying.");
        var title=Caption(caption,Section,Ink);
        title.SetBounds(D(22),D(10),D(545),D(38)); form.Controls.Add(title);
        var apps=new List<CheckBox>();
        foreach(var app in extra.Rows("apps").Where(a=>new[]{"sonarr","radarr","lidarr","prowlarr"}.Contains(a.Str("app")))) {
            if(retries && app.Str("app")=="prowlarr") continue;
            var settings=retries?app.Map("retries"):app;
            var select=new CheckBox {Text=AppName(app.Str("app")),Tag=settings,Enabled=MediaGroupReady(app,settings)};
            select.SetBounds(D(22+apps.Count*139),D(51),D(135),D(32)); apps.Add(select); form.Controls.Add(select);
        }
        var inputs=new Dictionary<string,ComboBox>();
        int y=99;
        var keys=retries?new[]{"autoRedownloadFailed","autoRedownloadFailedFromInteractiveSearch"}:
            new[]{"theme","firstDayOfWeek","timeFormat","shortDateFormat","longDateFormat","showRelativeDates","enableColorImpairedMode"};
        foreach(string key in keys) {
            var label=Caption(LabelFor(key),TextFont,Ink);
            label.SetBounds(D(22),D(y),D(275),D(29)); form.Controls.Add(label);
            var input=new ComboBox{DropDownStyle=ComboBoxStyle.DropDownList,AccessibleName=label.Text};
            input.SetBounds(D(302),D(y),D(264),D(29)); form.Controls.Add(input);
            inputs[key]=input; y+=40;
        }
        var status=Caption("",Small,Hint); status.SetBounds(D(22),D(y-3),D(545),D(50)); form.Controls.Add(status);
        var preview=Command(form,"Review changes",22,y+52,171); Accent(preview);
        var changes=new List<Obj>();
        bool updating=false;
        EventHandler refresh=delegate(object sender,EventArgs e) {
            if(updating) return;
            updating=true;
            var selected=apps.Where(b=>b.Checked).Select(b=>(Obj)b.Tag).ToArray();
            if(!(sender is ComboBox)) foreach(var field in inputs) {
                string k=field.Key;
                var input=field.Value;
                object prior=input.SelectedIndex>0?((object[])input.Tag)[input.SelectedIndex-1]:null;
                object[] options=k=="theme"?new object[]{"auto","dark","light"}:
                    k=="firstDayOfWeek"?Enumerable.Range(0,7).Cast<object>().ToArray():
                    k.EndsWith("Format")?(selected.Length==0?new object[0]:selected[0].Map("formats").Items(k)
                        .Where(v=>selected.All(a=>a.Map("formats").Items(k).Contains(v))).ToArray()):new object[]{true,false};
                input.Items.Clear(); input.Tag=options;
                var existing=selected.Select(a=>a.Map("values").Get(k)).Distinct().ToArray();
                input.Items.Add(selected.Length==0?"":options.Length==0?"No shared format":
                    existing.Length==1?LimitValue(k,existing[0])+"  ·  Current":"Mixed  ·  Keep each value");
                foreach(var v in options) input.Items.Add(LimitValue(k,v));
                input.SelectedIndex=Array.IndexOf(options,prior)+1;
                input.Enabled=selected.Length>0 && options.Length>0;
            }
            changes.Clear();
            foreach(var app in selected) {
                var current=app.Map("values");
                var values=new Obj(current);
                foreach(var p in inputs.Where(p=>p.Value.SelectedIndex>0))
                    values[p.Key]=((object[])p.Value.Tag)[p.Value.SelectedIndex-1];
                if(values.Any(p=>!Object.Equals(current.Get(p.Key),p.Value))) {
                    var change=new Obj{{"app",app.Str("app")},{"revision",app.Get("revision")},{"source",app.Str("source")},{"action","set"},{"values",values}};
                    if(retries) change["section"]="retries";
                    changes.Add(change);
                }
            }
            preview.Enabled=changes.Count>0;
            status.Text=selected.Length==0?"Select the apps to edit. Unavailable apps require a health or settings review.":
                changes.Count==0?"Choose a different value. Each app keeps its other preferences.":
                "Changes for all users of "+String.Join(", ",changes.Select(c=>AppName(c.Str("app"))))+".";
            updating=false;
        };
        foreach(var b in apps) b.CheckedChanged+=refresh;
        foreach(var box in inputs.Values) box.SelectedIndexChanged+=refresh;
        refresh(null,EventArgs.Empty);
        BindGroupReview(form,preview,status,changes,caption,"media");
        return form;
    }
    void BindGroupReview(Form form,Button preview,Label status,List<Obj> changes,string caption,string route) {
        var cancel=Command(form,"Cancel",0,0,118); cancel.Left=form.ClientSize.Width-D(142); cancel.Top=preview.Top; cancel.DialogResult=DialogResult.Cancel;
        form.AcceptButton=preview; form.CancelButton=cancel;
        preview.Click+=async delegate {
            form.Enabled=false;
            try {
                var body=changes.Count==1?changes[0]:new Obj{{"changes",changes.ToArray()}};
                var approval=await PopupRead(status,"Checking "+caption+"…",route+"/preview",body);
                if(form.IsDisposed || !form.Visible) return;
                form.Enabled=true;
                if(await Confirm(form,caption,route,approval,route=="watch"?WatchImpact:route=="latency"?LatencyImpact:route=="ram"?"Only local alerts change. Docker limits stay unchanged.":"Reload the app to see changes for all users.",
                    ()=>Api(route+"/preview",body))) {
                    form.Close(); Reload(true);
                }
            } catch(Exception ex) {
                if(!form.IsDisposed) status.Text=ex is ApiError?ex.Message:"Request failed. Check History before retrying.";
            } finally { if(!form.IsDisposed) form.Enabled=true; }
        };
    }
    void Schedule(Entry row) {
        using(var form=ScheduleSheet(row)) form.ShowDialog(this);
    }
    Form ScheduleSheet(Entry row) {
        var tasks=row.record.Map("tasks");
        var copies=row.record.Rows("backups").ToArray();
        string status=tasks.Count==0?"Schedule unavailable":tasks.Count+" scheduled jobs";
        string state=MediaHealth(row.record);
        var form=Details("Health, jobs and backups",AppName(row.id),status,state,"Media apps");
        form.Controls["State"].ForeColor=state=="Clear"?Sea:Amber;
        if(state!="Clear" || row.record.Yes("queueWarning")) {
            var health=DetailPage(form,"Health","Check","Result","Review");
            health.Columns[2].FillWeight=260;
            var job=tasks.Map("CheckHealth");
            health.VisibleChanged+=delegate {
                if(health.Visible) form.Controls["Context"].Text=job.Count==0?"Health schedule unavailable":
                    "Last scheduled check   "+When(job.Get("last"))+"     ·     Next   "+When(job.Get("next"));
            };
            foreach(var report in row.record.Rows("health")) {
                string checkName=report.Str("check");
                bool identified=report.Get("indexerId")!=null;
                health.Rows.Add(identified?"Indexer #"+report.Str("indexerId"):checkName,Sentence(report.Str("level")),
                    identified && false.Equals(report.Get("cooldownListed"))?"No cooldown listed. Check again after the next run.":
                    identified?"Reported unavailable. Review recent connection failures.":
                    checkName.StartsWith("Indexer")?"Check indexer availability and recent connection failures.":
                    checkName.StartsWith("Download")?"Check the download client connection.":"Review the application’s local logs.");
            }
            if(row.record.Get("health")==null) health.Rows.Add("Application","Unknown","Refresh Media apps to retry.");
            if(row.record.Yes("queueWarning")) health.Rows.Add("Queue","Review","Check queued items for download or import failures.");
        }
        var jobs=DetailPage(form,"Jobs","Job","Interval","Last run","Next run");
        jobs.VisibleChanged+=delegate { if(jobs.Visible) form.Controls["Context"].Text=status; };
        jobs.Columns[0].FillWeight=181; jobs.Columns[1].FillWeight=77;
        foreach(var p in tasks.OrderBy(t=>(t.Value as Obj).Num("next"))) {
            var job=(Obj)p.Value;
            jobs.Rows.Add(Words(p.Key).Replace("Rss ","RSS "),JobInterval(job),When(job.Get("last")),When(job.Get("next")));
        }
        var backups=DetailPage(form,"Backups ("+copies.Length+")","Scheduled backup","Size","Integrity");
        backups.Columns[0].FillWeight=120; backups.Columns[1].FillWeight=75; backups.Columns[2].FillWeight=240;
        backups.SelectionMode=DataGridViewSelectionMode.FullRowSelect;
        foreach(var copy in copies) {
            int i=backups.Rows.Add(When(copy.Get("time")),Capacity(copy.Get("size")),"Unchecked");
            backups.Rows[i].Tag=copy.Str("id");
        }
        if(copies.Length==0) backups.Rows.Add(row.record.ContainsKey("backups")?"No scheduled backups":"Backup list unavailable","—","—");
        var check=Command(form,"Check backup",22,463,145); Accent(check); check.Visible=false; check.BringToFront();
        var all=Command(form,"Check all",178,463,142); all.Visible=false; all.BringToFront();
        bool stop=false;
        Func<DataGridViewRow,Task<bool>> verify=async selected=>{
            var result=selected.Cells[2];
            result.Value="Checking…"; result.Style.ForeColor=Hint;
            try {
                var data=await Api("media/check-backup",new {app=row.id,id=selected.Tag});
                if(!form.Visible) return false;
                result.Value=(data.Str("status")=="Passed"?"Passed":data.Str("status")+" · "+data.Str("detail"))+
                    "    ·    "+When(data.Get("checked"));
                result.Style.ForeColor=Table.ValueColor("Result",data.Str("status"));
                return data.Str("status")=="Passed";
            } catch(Exception ex) {
                if(!form.Visible) return false;
                result.Value=ex is ApiError?ex.Message:"Check unavailable. Refresh Media apps.";
                result.Style.ForeColor=Amber;
                return false;
            }
        };
        var context=form.Controls["Context"];
        BusyLine progress=null;
        string backupStatus="ZIP, XML and in-memory database restore    ·    App startup untested";
        EventHandler runChecks=async (sender,e)=>{
            if(progress!=null) {
                stop=true; all.Enabled=false; all.Text="Stopping…";
                return;
            }
            var list=sender==all?backups.Rows.Cast<DataGridViewRow>().ToArray():new[]{backups.CurrentRow};
            if(list.Length==0 || list[0]==null || list[0].Tag==null) return;
            check.Enabled=false; stop=false; all.Enabled=list.Length>1;
            if(all.Enabled) all.Text="Stop after current";
            int done=0,passed=0;
            string stage="Checking "+AppName(row.id)+" backup";
            progress=new BusyLine(context,stage+"…",context.ClientSize.Height);
            try {
                foreach(var item in list) {
                    if(stop || !form.Visible) break;
                    if(list.Length>1) progress.Report(stage+"s",done,list.Length,"checked");
                    if(await verify(item)) passed++;
                    done++;
                }
            } finally {
                progress.Dispose(); progress=null;
                if(!form.IsDisposed && form.Visible) {
                    all.Text="Check all"; all.Enabled=check.Enabled=true;
                    backupStatus=(done<list.Length?"Stopped after "+done+" of "+list.Length+"    ·    ":"")+passed+" passed"+
                        (done>passed?"    ·    Review "+(done-passed):"")+"    ·    App startup untested";
                    if(backups.Visible) context.Text=backupStatus;
                }
            }
        };
        check.Click+=runChecks; all.Click+=runChecks;
        backups.VisibleChanged+=delegate {
            if(progress!=null && !progress.IsDisposed) progress.Visible=backups.Visible;
            check.Visible=backups.Visible && copies.Length>0;
            all.Visible=backups.Visible && copies.Length>1;
            if(check.Visible && backups.SelectedRows.Count==0) {
                backups.CurrentCell=backups[0,0]; backups.Rows[0].Selected=true;
            }
            if(backups.Visible) context.Text=backupStatus;
        };
        var rss=row.record.Map("rss");
        if(rss.Yes("supported")) {
            var edit=Command(form,"RSS schedule",22,463,145); edit.Visible=false; edit.BringToFront(); Accent(edit);
            jobs.VisibleChanged+=delegate { edit.Visible=jobs.Visible; };
            edit.Click+=delegate { form.Close(); Edit(new Entry{id=row.id,record=rss,cells=row.cells},"media"); };
        }
        return form;
    }
    static string ConnectionAccess(Obj item) {
        if(item.Yes("unavailable")) return "Unavailable";
        if(item.Yes("unverified")) return "Unverified";
        if(item.Yes("sourceChanged")) return "Source changed";
        if(item.Yes("trackingOnly") && item.Yes("drift")) return "Drift";
        string state=item.Map("connection").Str("state");
        if(item.Yes("trackingOnly") && state=="Disconnected") return item.ContainsKey("desired")?"Tracked":"Track only";
        if(state=="Disconnected") return item.Yes("localAvailable")?"Not connected":"Key needed";
        if(state=="Expired") return "Key expired";
        if(state!="Configured") return state;
        if(item.Map("resume").Yes("supported") || item.Map("library").Yes("supported")) return "Editable";
        return item.Yes("supported")?"Editable":"Read only";
    }
    static string ConnectionAction(Obj item) {
        if(item.Yes("unavailable")) return "Connection";
        string state=item.Map("connection").Str("state");
        return state=="Disconnected"?"Connect":state=="Configured" && !item.Yes("unverified")?"Connection":"Reconnect";
    }
    void Connection(Obj item) {
        using(var form=ConnectionSheet(item)) if(form!=null) form.ShowDialog(this);
    }
    Form ConnectionSheet(Obj item) {
        string app=item.Str("app");
        if(app!="qbittorrent" && app!="seerr" && app!="jellyfin") return null;
        var current=item.Map("connection");
        bool exists=current.ContainsKey("deadline");
        bool local=app=="seerr" && item.Yes("localAvailable") && (!exists || current.Yes("containerKey"));
        bool relink=local && exists;
        var form=Sheet(AppName(app)+" · API connection",300,topic:"Media apps",explain:()=>local?
            "Leave the API key blank and set days to 0 to link Seerr without expiry. Relink if the key rotates or the container identity changes. Removing the link ends local access.":
            "Set days to 0 for no expiry. Windows protects your saved key. Disconnecting removes local access and leaves the application key valid.");
        {
            bool connected=current.Str("state")=="Configured" && !item.Yes("unverified") && !item.Yes("unavailable");
            string access=connected?"Connected":ConnectionAccess(item);
            var state=Caption(access+(current.Yes("noExpiry")?"    ·    No expiry":exists?"    ·    "+(current.Str("state")=="Expired"?"Expired ":"Expires ")+ArchiveTime(current.Get("deadline")):""),Section,Ink);
            state.SetBounds(D(22),D(12),D(540),D(33));
            var note=Caption(item.Yes("unavailable")?"Local application unavailable. Check the application and its port, then refresh Media apps.":
                relink?"Leave the key blank to relink Seerr after rotation. Review the current container before replacing the saved reference.":
                local?"Leave the key blank to use Seerr’s key inside its container. Enter a key only if you want a protected copy in Windows.":
                current.Str("state")=="Binding changed"?"The local instance changed. Review its new identity before approving a replacement key.":
                item.Yes("unverified")?"The saved connection could not be verified. Check the application and its key before reconnecting.":
                current.Yes("containerKey")?"Container linking is unavailable for this instance. Check the image and local binding.":
                current.Yes("noExpiry")?"Set days to limit local access, or enter a new application key to verify and replace the saved copy.":
                current.Str("state")=="Configured"?"Leave the key blank to change its local expiry. A replacement is tested before changing the saved copy.":
                "Use an existing "+AppName(app)+" API key for local port "+(app=="jellyfin"?"8096":item.Map("binding").Str("port"))+". Windows protects the stored copy for this user.",TextFont,Hint);
            note.SetBounds(D(22),D(48),D(540),D(55));
            var label=Caption(local?"API key (optional)":exists?"Replacement key":"API key",TextFont,Ink);
            label.SetBounds(D(22),D(111),D(160),D(28));
            var key=new TextBox { UseSystemPasswordChar=true,MaxLength=256,AccessibleName="API key",Enabled=!item.Yes("unavailable") };
            key.SetBounds(D(188),D(112),D(376),D(28));
            var expiry=Caption("Days (0 = no expiry)",TextFont,Ink);
            expiry.SetBounds(D(22),D(154),D(160),D(27));
            bool canExtend=connected;
            int initialDays=current.Yes("noExpiry")?0:canExtend && current.Num("deadline")>=Now+90*86400?365:90;
            var days=new NumericUpDown{Minimum=0,Maximum=365,Value=initialDays,AccessibleName="Lifetime in days",Enabled=key.Enabled};
            days.SetBounds(D(188),D(155),D(120),D(27));
            var renew=Command(form,"Extend local access",334,151,230);
            renew.Visible=canExtend;
            var error=Caption("",Small,Amber); error.SetBounds(D(22),D(190),D(545),D(44));
            form.Controls.AddRange(new Control[]{state,note,label,key,expiry,days,error});
            var forget=Command(form,"Review removal",22,242,148); forget.Visible=exists;
            var cancel=Command(form,"Cancel",294,242,98); cancel.DialogResult=DialogResult.Cancel; form.CancelButton=cancel;
            var preview=Command(form,"Review connection",401,242,165); Accent(preview);
            preview.Enabled=key.Enabled;
            if(relink) {
                preview.Text="Review relink";
                key.TextChanged+=delegate { preview.Text=key.TextLength==0?"Review relink":"Review connection"; };
            }
            if(training) {
                key.ReadOnly=true; key.BackColor=days.BackColor;
                label.Tag=key; expiry.Tag=days;
                forget.Visible=cancel.Visible=false; form.CancelButton=null;
                preview.Click+=delegate {
                    if(days.Value!=0) { tourHint.Text="Set days to 0 before choosing Review relink."; days.Focus(); days.Select(0,days.Text.Length); PositionCoach(); return; }
                    form.Dispose(); TourAction();
                };
                form.Shown+=delegate { days.Focus(); days.Select(0,days.Text.Length); };
                return form;
            }
            Func<bool> shorter=()=>days.Value>0 && (current.Yes("noExpiry") || Now+(int)days.Value*86400<current.Num("deadline"));
            Action updateAccess=delegate {
                bool extend=canExtend && key.TextLength==0;
                double until=Now+(int)days.Value*86400;
                renew.Text=shorter()?"Limit local access":"Extend local access";
                renew.Enabled=extend && !(current.Yes("noExpiry") && days.Value==0);
                if(exists && key.TextLength>0) preview.Text="Verify replacement";
                else if(!relink) preview.Text="Review connection";
                preview.Enabled=key.Enabled && (local || key.TextLength>0);
                error.ForeColor=Hint;
                error.Text=key.TextLength>0 && exists?"This replaces the saved copy. Revoke the old key in the application after verification.":!extend?"":
                    days.Value==0?"Access continues until disconnected or invalidated.":"New expiry    "+ArchiveTime(until);
            };
            key.TextChanged+=delegate { updateAccess(); };
            days.ValueChanged+=delegate { updateAccess(); };
            updateAccess();
            EventHandler check=async delegate(object sender,EventArgs e) {
                bool remove=sender==forget,extend=sender==renew;
                bool inside=local && !remove && !extend && key.TextLength==0;
                if(!inside && !remove && !extend && key.TextLength==0) { error.Text="Enter the application key."; return; }
                var draft=new Obj{{"action",remove?"disconnect":extend?(shorter()?"limit":"renew"):inside?(relink?"relink":"local"):"connect"},{"version",current.Get("version")}};
                if(!remove) draft["days"]=(int)days.Value;
                if(!inside && !remove && !extend) draft["key"]=key.Text;
                key.Clear(); key.Enabled=preview.Enabled=days.Enabled=forget.Enabled=renew.Enabled=false;
                error.ForeColor=Hint; error.Text="Checking the local binding…";
                string failure=null;
                try {
                    var pending=PopupRead(error,remove?"Checking saved access for "+AppName(app)+"…":"Checking the "+AppName(app)+" connection…",app+"/preview",draft);
                    draft.Remove("key");
                    var approval=await pending;
                    if(form.IsDisposed || !form.Visible) return;
                    error.Text="";
                    if(await Confirm(form,app,app,approval,inside && relink?"Replace the local reference after verifying Seerr’s current key. The server key stays unchanged.":
                        inside?"Use the key inside Seerr to verify access. Windows stores a protected reference. Changes to preferences require a separate review.":
                        remove?"Forget the local key. The application key remains valid.":
                        extend?"Recheck this application and change the local expiry. The server key stays unchanged.":
                        exists?"The replacement passed authentication. Apply verifies it again before replacing local access. Revoke the old key separately.":
                        "Verify the key with the bound application and store it for this Windows account.")) {
                        form.Close(); Reload(true);
                    }
                } catch(Exception ex) {
                    failure=ex is ApiError?ex.Message:"Request failed. Check History before retrying.";
                } finally {
                    draft.Remove("key");
                    if(!form.IsDisposed) {
                        days.Enabled=key.Enabled=!item.Yes("unavailable"); forget.Enabled=true;
                        updateAccess();
                        if(failure!=null) { error.ForeColor=Amber; error.Text=failure; }
                    }
                }
            };
            forget.Click+=check; preview.Click+=check; renew.Click+=check;
            return form;
        }
    }
    static bool IsWindowsPath(Obj field) {
        return !field.ContainsKey("uid") && field.Str("owner")=="Windows" &&
            field.Str("key").Equals("PATH",StringComparison.OrdinalIgnoreCase);
    }
    static string NativeEnvironmentAction(Obj field) {
        if(field.ContainsKey("uid") || field.Str("owner")!="Windows" || field.Str("access")!="Read only" ||
            field.Str("status")!="Name only" || IsWindowsPath(field)) return null;
        if(field.Str("machine")=="Present") return "Edit as admin";
        if(field.Str("user")=="Present") return "Edit in Windows";
        if(field.ContainsKey("probe")) return "Edit defaults";
        switch(field.Str("source")) {
            case "Machine": return "Edit as admin";
            case "User": return "Edit in Windows";
            case "Probe process": return "Edit defaults";
            default: return null;
        }
    }
    void OpenWindowsEnvironment(Obj field) {
        string action=NativeEnvironmentAction(field);
        if(action!=null) OpenWindowsEnvironment(action=="Edit as admin");
    }
    bool OpenWindowsEnvironment(bool admin) {
        if(training) return false;
        try {
            using(System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo {
                FileName=Path.Combine(Environment.SystemDirectory,"rundll32.exe"),
                Arguments="\""+Path.Combine(Environment.SystemDirectory,"sysdm.cpl")+"\",EditEnvironmentVariables",
                WorkingDirectory=Environment.SystemDirectory,UseShellExecute=true,
                Verb=admin?"runas":"open"
            })) {}
            footer.Text="Refresh after saving in Windows. Changes apply to new processes.";
            return true;
        } catch(System.ComponentModel.Win32Exception ex) {
            footer.Text=ex.NativeErrorCode==1223?"UAC canceled. Nothing changed.":"Windows could not open Environment Variables.";
            return false;
        }
    }
    bool HasVariableSources(Obj field) {
        return field.Str("access","Read only")=="Read only" && field.ContainsKey("uid") &&
            extra.Rows("files").Any(file=>file.Str("uid")==field.Str("uid"));
    }
    void OpenAioConsole() {
        if(training || disconnected || !Fresh("Docker")) { footer.Text="Refresh Docker before opening Nextcloud AIO."; return; }
        try {
            using(System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo("https://127.0.0.1:8080/"){UseShellExecute=true})) {}
        } catch(System.ComponentModel.Win32Exception) { footer.Text="Could not open Nextcloud AIO in the default browser."; }
    }
    void OpenOwnerAccess(Entry owner) {
        if(owner.record.ContainsKey("managedService")) ManageStack(owner.id,owner.record.Map("managedService"));
        else if(owner.record.Yes("aioConsole")) OpenAioConsole();
        else if(page=="Environment" && owner.cells[3]=="Source files") ShowEnvironmentSources(owner.id);
        else FilterVariables(owner.cells[3]=="Read only" || owner.id=="awac"?"":":manage",ownerId:owner.id);
    }
    void OpenAccess(Entry entry) {
        if(page=="Settings" && HasProfileAction(entry.record)) { ModelProfile(); return; }
        if(page=="Environment" && entry.record.Yes("aioConsole")) { OpenAioConsole(); return; }
        if(page=="Environment" && NativeEnvironmentAction(entry.record)!=null) OpenWindowsEnvironment(entry.record);
        else if(entry.record.ContainsKey("applicationOverride")) {
            var settings=extra.Map("editors").Map("options/standalone-migration/photoprism");
            if(disconnected || !Fresh("Docker") || settings.Str("uid")!=entry.record.Str("uid")) {
                footer.Text="Refresh PhotoPrism before editing options.yml."; return;
            }
            Edit(new Entry{id=entry.record.Str("target"),record=settings,cells=new[]{"PhotoPrism"}},"config",
                entry.record.Map("applicationOverride").Str("key"));
        } else if(entry.record.ContainsKey("savedReceipt")) {
            if(Fresh("Docker") && !disconnected) DeploySaved(entry.record.Str("target"),entry.record);
            else footer.Text="Refresh Docker before deploying a saved change.";
        } else if(entry.record.ContainsKey("fileValue")) EditSavedVariable(entry.record);
        else if(page=="Environment" && HasVariableSources(entry.record)) ShowEnvironmentSources(entry.record.Str("uid"));
        else OpenEntry(entry,true);
    }
    void OpenRow() { OpenEntry(Selected); }
    void OpenEntry(Entry row,bool accessLink=false) {
        if(row==null) return;
        if(showKinds) { Navigate("Inventory",view:row.record); return; }
        if(showOwners) { FilterVariables("",ownerId:row.id); return; }
        if(Board=="Dependencies") { Impact(row.id); return; }
        if(page=="Settings" && row.record.ContainsKey("connectionAction") && (accessLink || !row.record.Yes("trackingOnly"))) {
            Connection(extra.Map("mediaConnections").Map(row.record.Str("owner"))); return;
        }
        if(row.record.Yes("trackingOnly")) {
            JellyfinPreferences(page=="Settings"?extra.Map("editors").Map(row.record.Str("target")):row.record);
            return;
        }
        switch(page) {
            case "Topology map": FocusMap(row.id); break;
            case "Environment":
            case "Settings":
                var field=row.record;
                string target=field.Str("target"),route=field.Str("adapter");
                if(IsRpPolicy(field)) { EditRpPolicy(); break; }
                if(route=="deploy") { ManageStack(field.Str("uid"),field); break; }
                if(route=="watch") { PreviewServiceWatch("service:"+field.Str("owner"),false); break; }
                if(route=="path" || (page=="Environment" && IsWindowsPath(field))) {
                    ReviewPath(); break;
                }
                var editor=extra.Map("editors").Map(target);
                if(field.Str("access","Read only")=="Read only" || editor.Count==0) { Inspect(row); break; }
                if(route=="config") target="compose/"+target.Substring(target.IndexOf('/')+1);
                if(route=="dns") {
                    using(var sheet=DnsTtlSheet(editor.Str("uid"),editor)) sheet.ShowDialog(this);
                    break;
                }
                if(route=="ollama") {
                    ComposeTracking(new Entry{id=target,record=editor});
                    break;
                }
                if(route=="ram") {
                    Edit(new Entry{id=editor.Str("uid"),record=editor,cells=new[]{ServiceName(field.Str("owner"))}},"ram");
                    break;
                }
                if(route=="latency") {
                    Edit(new Entry{id=editor.Str("uid"),record=editor,cells=new[]{DisplayName(field.Str("owner"))}},"latency","milliseconds");
                    break;
                }
                string title=route=="windows"?field.Str("key"):route=="compose"?ComposeName(target):DisplayName(field.Str("owner"));
                if(route=="media") title=AppName(title)+(field.Str("scope")=="RSS"?" · RSS":"");
                Edit(new Entry{id=target,record=editor,cells=new[]{title}},route,field.Str("key"),field.Str("access"));
                break;
            case "Startup": Edit(row,"startup"); break;
            case "Windows":
                if(row.id=="policy/updates" || row.record.Str("effectiveSource")=="Unverified") Inspect(row);
                else Edit(row,"windows");
                break;
            case "Compose": Edit(row,"compose"); break;
            case "Media apps": if(row.record.Yes("supported")) Edit(row,"media"); else Inspect(row); break;
            default: Inspect(row); break;
        }
    }
    void FilterVariables(string term,bool all=false,string ownerId="") {
        search.Focus();
        reviewOnly=false; review.Text=page!="Settings"?"Review":ownerId=="latency"?"Bulk alerts":"Needs review";
        variableOwner=ownerId; allVariables=all; compareFiles=expandedKeys=false;
        updatingRows=true; search.Text=term; updatingRows=false;
        sortField=null; offset=0; Populate();
        search.SelectAll();
    }
    static string AppName(string name) {
        return name=="qbittorrent"?"qBittorrent":Char.ToUpperInvariant(name[0])+name.Substring(1);
    }
    static string LabelFor(string key) {
        switch(key) {
            case "processors":return "Logical processors";
            case "memory":return "Memory limit";
            case "swap":return "Swap size";
            case "maxAgeMinutes":return "Maximum task age";
            case "autoMemoryReclaim":return "Reclaim cached memory";
            case "ttl":return "A record TTL";
            case "OLLAMA_CONTEXT_LENGTH":return "Context length";
            case "CUDA_VISIBLE_DEVICES":return "CUDA device mask";
            case "HIP_VISIBLE_DEVICES":return "HIP device mask";
            case "NVIDIA_VISIBLE_DEVICES":return "NVIDIA device mask";
            case "OLLAMA_HOST":return "Listen address";
            case "OLLAMA_FLASH_ATTENTION":return "Flash attention";
            case "OLLAMA_KEEP_ALIVE":return "Keep alive";
            case "OLLAMA_KV_CACHE_TYPE":return "KV cache format";
            case "OLLAMA_NUM_PARALLEL":return "Parallel requests per model";
            case "OLLAMA_MAX_LOADED_MODELS":return "Maximum loaded models";
            case "OLLAMA_VULKAN":return "Vulkan";
            case "awacProfile":return "Model profile";
            case "runner4B":return "Qwen · 4B";
            case "runner12B":return "Gemma · 12B";
            case "runner27B":return "DavidAU · 27B";
            case "runner35B":return "Qwen4 Heretic · 35B";
            case "gatewayModels":return "Gateway models";
            case "otherModels":return "Other resident models";
            case "requestedContext":return "Requested context";
            case "rpRequestContext":return "RP context limit";
            case "rpMaxOutputTokens":return "RP response limit";
            case "rpRamReserveMiB":return "RP free RAM to load";
            case "rpRamCriticalMiB":return "RP critical RAM threshold";
            case "endpoint":return "Gateway";
            case "model":return "Preferred model";
            case "modelDigest":return "Model digest";
            case "httpProbe":return "HTTP check · 60 s";
            case "workerNetwork":return "whispersubs-worker_default";
            case "networks":return "Networks";
            case "sharedNetwork":return "homelab-network";
            case "cpuAlias":return "local-ollama-cpu";
            case "kavitaAlias":return "local-kavita";
            case "flareAlias":return "local-flaresolverr";
            case "portOverride":return "Port override";
            case "TZ":return "Time zone";
            case "LANG":return "Language and locale";
            case "S6_VERBOSITY":return "s6 log verbosity";
            case "LOG_LEVEL":return "Log level";
            case "AIO_LOG_LEVEL":return "AIO log level";
            case "PHOTOPRISM_WORKERS":case "PHOTOPRISM_INDEX_WORKERS":return "Indexing workers";
            case "PHOTOPRISM_LOG_LEVEL":return "Log level";
            case "PHOTOPRISM_AUTO_INDEX":return "WebDAV indexing delay";
            case "PHOTOPRISM_THUMB_UNCACHED":return "On-demand generation";
            case "PHOTOPRISM_RAW_PRESETS":return "RAW presets";
            case "PHOTOPRISM_INDEX_SCHEDULE":return "Indexing schedule";
            case "ThumbSize":case "PHOTOPRISM_THUMB_SIZE":return "Prebuilt thumbnails (px)";
            case "ThumbSizeUncached":case "PHOTOPRISM_THUMB_SIZE_UNCACHED":return "On-demand thumbnails (px)";
            case "WUD_REGISTRY_HUB_PUBLIC_CONCURRENCY":return "Docker Hub requests";
            case "WUD_REGISTRY_GHCR_PUBLIC_CONCURRENCY":return "GitHub registry requests";
            case "WUD_REGISTRY_LSCR_PUBLIC_CONCURRENCY":return "LinuxServer requests";
            case "MinResumePct":return "Resume from";
            case "MaxResumePct":return "Mark watched after";
            case "MinResumeDurationSeconds":return "Minimum item duration";
            case "LibraryMonitorDelay":return "Library scan delay";
            case "LogFileRetentionDays":return "Server log retention";
            case "ActivityLogRetentionDays":return "Activity log retention";
            case "interval":return "Check interval";
            case "timeout":return "Timeout";
            case "start_period":return "Startup grace";
            case "retries":return "Failed checks";
            case "mem_limit":return "Memory limit";
            case "memswap_limit":return "Memory and swap limit";
            case "container_name":return "Container name";
            case "DOCKER_CLI_HINTS":return "Docker CLI hints";
            case "COMPOSE_PARALLEL_LIMIT":return "Compose parallel operations";
            case "COMPOSE_PROGRESS":return "Compose progress output";
            case "COMPOSE_ANSI":return "Compose terminal formatting";
            case "COMPOSE_MENU":return "Compose interactive menu";
            case "POWERSHELL_TELEMETRY_OPTOUT":return "PowerShell telemetry opt-out";
            case "DOTNET_CLI_TELEMETRY_OPTOUT":return ".NET telemetry opt-out";
            case "PYTHONUTF8":return "Python UTF-8 mode";
            case "PYTHONUNBUFFERED":return "Python unbuffered output";
            case "PYTHONDONTWRITEBYTECODE":return "Skip Python bytecode files";
            case "PYTHONNOUSERSITE":return "Python · Ignore user site packages";
            case "PYTHONSAFEPATH":return "Python · Skip script path insertion";
            case "PYTHONWARNDEFAULTENCODING":return "Python · Warn on implicit text encoding";
            case "PIP_TIMEOUT":return "pip socket timeout (seconds)";
            case "PIP_RETRIES":return "pip connection retries";
            case "PIP_PROGRESS_BAR":return "pip progress display";
            case "PIP_REQUIRE_VIRTUALENV":return "Require a virtualenv for pip";
            case "NO_COLOR":return "Request plain terminal output";
            case "restartPolicy":return "Restart policy";
            case "ramAlert":return "RAM alert";
            case "latencyAlert":return "Latency alert";
            case "threshold":return "RAM threshold";
            case "required":return "Consecutive samples";
            case "sha256":return "SHA-256";
            case "availableForBrief":return "Available for brief";
            case "logonType":return "Logon type";
            case "checkVersion":return "Check version";
            case "oomKilled":return "Out of memory kill";
            case "pollSeconds":return "Seconds between scans";
            case "networkMinutes":return "Network minimum gap (min)";
            case "backupCount":return "Maximum local backups";
            case "backupMiB":return "Backup storage (MiB)";
            case "historyHours":return "Chart history";
            case "historyThousands":return "Reading limit per table";
            case "historyDays":return "Hourly summaries";
            case "historyIncidents":return "Closed incidents";
            case "historyChanges":return "Inventory changes";
            case "diskFreePercent":return "Free disk warning (%)";
            case "cpuPercent":return "Host CPU warning (%)";
            case "memoryPercent":return "Host memory warning (%)";
            case "highSamples":return "Consecutive samples";
            case "restartCount":return "Restarts per container in 15 min";
            case "downloads":return "Max active downloads";
            case "uploads":return "Max active uploads";
            case "active":return "Max active torrents";
            case "queue":return "Queueing";
            case "enabled":return "Start at sign-in";
            case "laterSchedule":return "Daily update times";
            case "delayed":return "Delay automatic startup";
            case "firstDayOfWeek":return "Week starts on";
            case "calendarWeekColumnHeader":return "Calendar heading";
            case "timeFormat":return "Clock format";
            case "shortDateFormat":return "Short date format";
            case "longDateFormat":return "Long date format";
            case "movieRuntimeFormat":return "Movie runtime format";
            case "enableColorImpairedMode":return "Color vision accessibility";
            case "showRelativeDates":return "Relative dates";
            case "hideRequested":return "Hide requested titles";
            case "hideAvailable":return "Hide available titles";
            case "rssSyncInterval":return "RSS interval (minutes)";
            case "autoRedownloadFailed":return "Retry failed downloads";
            case "autoRedownloadFailedFromInteractiveSearch":return "Retry interactive search selections";
            case "minimumAge":return "Minimum Usenet age (min)";
            case "copyUsingHardlinks":return "Prefer hard links";
            case "minimumFreeSpaceWhenImporting":return "Import reserve (MB)";
            case "retention":return "Usenet retention (days)";
            case "maximumSize":return "Max release size (MB)";
            case "availabilityDelay":return "Availability offset (days)";
            case "preferIndexerFlags":return "Prefer indexer flags";
            case "allowHardcodedSubs":return "Allow hardcoded subtitles";
            case "expandAlbumByDefault":return "Expand albums";
            case "expandSingleByDefault":return "Expand singles";
            case "expandEPByDefault":return "Expand EPs";
            case "expandBroadcastByDefault":return "Expand broadcasts";
            case "expandOtherByDefault":return "Expand other releases";
            case "dl_limit":return "Download (KiB/s)";
            case "up_limit":return "Upload (KiB/s)";
            case "alt_dl_limit":return "Alternate download (KiB/s)";
            case "alt_up_limit":return "Alternate upload (KiB/s)";
            case "theme":return "Appearance";
            default:return Words(key);
        }
    }
    static string WudTimes(object late) {
        return true.Equals(late)?"10:32:30 and 22:32:30":"07:12 and 19:12";
    }
    static string StartupImpact(Obj setting) {
        if(setting.Str("setting")=="laterSchedule")
            return "Amman time. Changes both daily triggers. Future updates may restart Open WebUI. No task starts now.";
        return setting.Str("setting")=="delayed"?
            "Jellyfin stays automatic. Delaying startup can make clients wait after boot. No restart.":
            "Changes the next sign-in only. The Windows broker will ask for confirmation.";
    }
    void Edit(Entry r,string route,string focus="",string access="",int? suggested=null,Obj imported=null) {
        using(var form=EditorSheet(r,route,focus,access,suggested,imported)) if(form!=null) form.ShowDialog(this);
    }
    static bool MediaDeployment(string target) {
        return new[]{"prowlarr","sonarr","radarr","lidarr"}.Any(app=>target=="compose/homelab-media/"+app);
    }
    const string TaskAgeImpact="The Kuma collector uses this limit on its next run. A longer limit delays overdue alerts. The task schedule and result stay unchanged.";
    const string WslImpact="Applies to all WSL 2 distributions, including Docker, at the next cold start. Lower limits can interrupt workloads. No restart is requested.";
    sealed class DraftBox : RichTextBox {
        readonly Timer delay=new Timer {Interval=280};
        bool painting;
        public Action<string> Check;
        [System.Runtime.InteropServices.DllImport("user32.dll")]
        static extern IntPtr SendMessage(IntPtr window,int message,IntPtr wParam,out IntPtr result);

        public DraftBox() {
            DetectUrls=false; WordWrap=false; AcceptsTab=false;
            ScrollBars=RichTextBoxScrollBars.Both;
            BackColor=Rail; ForeColor=Ink; BorderStyle=BorderStyle.FixedSingle;
            Font=new Font("Consolas",10.5f);
            delay.Tick+=delegate {
                delay.Stop();
                if(!Visible || IsDisposed) return;
                PaintSyntax();
                if(Check!=null) Check(Text);
            };
        }
        protected override bool ProcessCmdKey(ref Message msg,Keys key) {
            if(key==(Keys.Control|Keys.V) || key==(Keys.Shift|Keys.Insert)) {
                Paste(DataFormats.GetFormat(DataFormats.UnicodeText));
                return true;
            }
            return base.ProcessCmdKey(ref msg,key);
        }
        protected override void OnTextChanged(EventArgs e) {
            if(painting) return;
            base.OnTextChanged(e);
            delay.Stop(); delay.Start();
        }
        protected override void OnVisibleChanged(EventArgs e) {
            base.OnVisibleChanged(e);
            if(Visible && !Disposing && TextLength>0) delay.Start();
        }
        protected override void Dispose(bool disposing) {
            base.Dispose(disposing);
            if(disposing) delay.Dispose();
        }

        // Keep syntax formatting out of RichEdit's undo stack.
        void PaintSyntax() {
            if(TextLength==0) return;
            IntPtr ole;
            if(SendMessage(Handle,0x043C,IntPtr.Zero,out ole)==IntPtr.Zero || ole==IntPtr.Zero) return;
            var doc=System.Runtime.InteropServices.Marshal.GetObjectForIUnknown(ole);
            System.Runtime.InteropServices.Marshal.Release(ole);
            Action<int> undo=mode=>doc.GetType().InvokeMember("Undo",System.Reflection.BindingFlags.InvokeMethod,
                null,doc,new object[]{mode});
            int start=SelectionStart,length=SelectionLength;
            var scroll=Point.Empty;
            ScrollPosition(Handle,0x4DD,IntPtr.Zero,ref scroll);
            string text=Text;
            try {
                undo(-9999995);
                painting=true;
                Dashboard.SendMessage(Handle,11,IntPtr.Zero,null);
                SelectAll(); SelectionColor=Ink;
                foreach(System.Text.RegularExpressions.Match match in tokens.Matches(text)) {
                    Color color;
                    if(match.Groups["comment"].Success) color=Hint;
                    else if(match.Groups["key"].Success) color=Blue;
                    else if(match.Groups["number"].Success) color=Amber;
                    else color=Sea;
                    Select(match.Index,match.Length); SelectionColor=color;
                }
            } finally {
                if(painting) {
                    Select(start,length);
                    ScrollPosition(Handle,0x4DE,IntPtr.Zero,ref scroll);
                    Dashboard.SendMessage(Handle,11,(IntPtr)1,null);
                    painting=false; Invalidate();
                    undo(-9999994);
                }
                System.Runtime.InteropServices.Marshal.ReleaseComObject(doc);
            }
        }
        [System.Runtime.InteropServices.DllImport("user32.dll",EntryPoint="SendMessageW")]
        static extern IntPtr ScrollPosition(IntPtr window,int message,IntPtr wParam,ref Point position);
        static readonly System.Text.RegularExpressions.Regex tokens=new System.Text.RegularExpressions.Regex(
            @"(?m)(?<comment>(?<!\S)#[^\r\n]*)|(?<key>(?<![\w.-])(?:[\w.-]+|""[^""\r\n]*"")(?=[ \t]*(?:=(?!=)|:(?:\s|$))))|""(?:\\.|[^""\\\r\n])*""|'[^'\r\n]*'|\$\{[^}\r\n]*\}|(?<number>\b(?:true|false|null|\d+(?:\.\d+)?)\b)");
    }

    [System.Runtime.InteropServices.StructLayout(System.Runtime.InteropServices.LayoutKind.Explicit,Size=52)]
    struct FileLinks {
        [System.Runtime.InteropServices.FieldOffset(40)] public uint Count;
    }
    [System.Runtime.InteropServices.DllImport("kernel32.dll")]
    static extern bool GetFileInformationByHandle(Microsoft.Win32.SafeHandles.SafeFileHandle file,out FileLinks info);

    static List<string[]> DuplicateFiles(string folder,System.Threading.CancellationToken stop,IProgress<string> progress) {
        const FileAttributes skip=FileAttributes.ReparsePoint|FileAttributes.Offline|FileAttributes.System;
        var root=new DirectoryInfo(folder);
        if(root.Parent==null || root.FullName.StartsWith(@"\\") || new DriveInfo(root.Root.FullName).DriveType!=DriveType.Fixed)
            throw new IOException();
        for(var part=root;part.Parent!=null;part=part.Parent)
            if((part.Attributes & skip)!=0) throw new IOException();
        var queue=new Queue<DirectoryInfo>();
        var files=new List<FileInfo>();
        var clock=System.Diagnostics.Stopwatch.StartNew();
        int visited=0,skipped=0,hashed=0;
        long bytes=0;
        bool partial=false;
        queue.Enqueue(root);
        while(queue.Count>0 && !partial) {
            var dir=queue.Dequeue();
            try {
                if((File.GetAttributes(dir.FullName)&skip)!=0) { skipped++; continue; }
                foreach(var item in dir.EnumerateFileSystemInfos()) {
                    stop.ThrowIfCancellationRequested();
                    if(++visited>10000 || clock.Elapsed.TotalSeconds>15) { partial=true; break; }
                    if(visited%500==0) progress.Report("Checking file sizes    ·    "+visited.ToString("N0")+" entries");
                    if((item.Attributes & skip)!=0) { skipped++; continue; }
                    var file=item as FileInfo;
                    if(file==null) queue.Enqueue((DirectoryInfo)item);
                    else if(file.Length>0 && file.Length<=16*1024*1024) files.Add(file);
                    else skipped++;
                }
            } catch(IOException) { skipped++; }
              catch(UnauthorizedAccessException) { skipped++; }
        }
        var matches=new List<string[]>();
        int group=0;
        bool stopHashing=false;
        using(var sha=System.Security.Cryptography.SHA256.Create()) {
            foreach(var size in files.GroupBy(p=>p.Length).Where(g=>g.Count()>1).OrderByDescending(g=>g.Key)) {
                var hashes=new Dictionary<string,List<string>>();
                foreach(var file in size) {
                    stop.ThrowIfCancellationRequested();
                    if(bytes+size.Key>256L*1024*1024 || clock.Elapsed.TotalSeconds>30) { stopHashing=true; break; }
                    try {
                        if((File.GetAttributes(file.FullName)&skip)!=0) { skipped++; continue; }
                        using(var stream=new FileStream(file.FullName,FileMode.Open,FileAccess.Read,FileShare.Read,65536,FileOptions.SequentialScan)) {
                            FileLinks links;
                            if(stream.Length!=size.Key || !GetFileInformationByHandle(stream.SafeFileHandle,out links) || links.Count!=1) {
                                skipped++; continue;
                            }
                            bytes+=stream.Length;
                            string hash=BitConverter.ToString(sha.ComputeHash(stream));
                            if(!hashes.ContainsKey(hash)) hashes[hash]=new List<string>();
                            hashes[hash].Add(file.FullName);
                            if(++hashed%25==0 || size.Key>=1048576) progress.Report("Comparing content    ·    "+hashed+" files    ·    "+Capacity(bytes));
                        }
                    } catch(IOException) { skipped++; }
                      catch(UnauthorizedAccessException) { skipped++; }
                }
                foreach(var paths in hashes.Values.Where(p=>p.Count>1)) {
                    if(matches.Count+paths.Count>500) { stopHashing=true; break; }
                    group++;
                    foreach(string path in paths) matches.Add(new[]{group.ToString(),Capacity(size.Key),path});
                }
                if(stopHashing) { partial=true; break; }
            }
        }
        progress.Report((partial?"Partial scan    ·    ":"")+group+" groups    ·    "+hashed+" files hashed    ·    "+skipped+" skipped");
        return matches;
    }

    Form DuplicateSheet(string path) {
        var f=Details("Duplicate files","Matching files","Starting size comparison…","Scanning",explanation:
            "Matches share a size and SHA-256 at scan time. Excludes empty files, links, offline and system entries and files above 16 MiB. Limits are 10,000 entries, 256 MiB of reads, 500 results and 30 seconds. No files are removed.");
        var table=DetailPage(f,"Matches","Group","Size","Address");
        table.Columns[2].HeaderText="File and relative folder";
        table.Address=i=>(string)table.Rows[i].Tag;
        table.Columns[0].FillWeight=43; table.Columns[1].FillWeight=65; table.Columns[2].FillWeight=300;
        var cancel=new System.Threading.CancellationTokenSource();
        var status=f.Controls["Context"];
        var state=f.Controls["State"];
        var close=(Button)f.CancelButton; close.Text="Cancel";
        f.FormClosing+=delegate {cancel.Cancel();};
        f.Shown+=async delegate {
            var progress=new Progress<string>(s=>{if(!f.IsDisposed) status.Text=s;});
            try {
                List<string[]> results;
                using(var busy=new BusyLine(table,"Comparing local files up to 16 MiB…",D(42))) {
                    results=await Task.Factory.StartNew(()=>{
                        System.Threading.Thread.CurrentThread.Priority=System.Threading.ThreadPriority.BelowNormal;
                        return DuplicateFiles(path,cancel.Token,progress);
                    },cancel.Token,TaskCreationOptions.LongRunning,TaskScheduler.Default);
                }
                if(f.IsDisposed || cancel.IsCancellationRequested) return;
                foreach(var row in results) {
                    var folder=Path.GetDirectoryName(row[2]).Substring(path.TrimEnd('\\').Length).TrimStart('\\');
                    int index=table.Rows.Add(row[0],row[1],Path.GetFileName(row[2])+"\n"+(folder==""?"Selected folder":folder));
                    table.Rows[index].Tag=row[2];
                    table.Rows[index].Cells[2].ToolTipText=row[2];
                }
                state.Text=results.Count+" matches";
            } catch(OperationCanceledException) {
            } catch(Exception) {
                if(!f.IsDisposed) {state.Text="Unavailable";status.Text="Select a readable local folder without links or system directories.";}
            } finally { if(!f.IsDisposed) close.Text="Close"; }
        };
        f.Disposed+=delegate {cancel.Dispose();};
        return f;
    }

    void FindDuplicates(string drive) {
        using(var picker=new FolderBrowserDialog {Description="Choose a local folder to compare. Files over 16 MiB are skipped.",ShowNewFolderButton=false,SelectedPath=drive+@"\"}) {
            if(picker.ShowDialog(this)!=DialogResult.OK) return;
            using(var f=DuplicateSheet(picker.SelectedPath)) f.ShowDialog(this);
        }
    }

    Form ManagementSheet(string id,Obj node) {
        bool proxy=id.StartsWith("proxy:"),create=id=="";
        string kind=proxy?"proxy":"kuma";
        int number=create?0:Int32.Parse(id.Split(':')[1].Split('.')[0]);
        string title=proxy?"Edit proxy route":create?"New HTTP monitor":"Edit monitor";
        string hint=proxy?"All listed domains will reload. If Nginx reports the host offline, the previous online route is restored when unchanged.":
            create?"Enter a public or internal HTTP(S) address without secrets. GET checks accept 2xx, with no redirects or notifications.":
            "Kuma restarts active checks after editing. The destination and notification assignments stay the same.";
        var form=Sheet(title,502,explain:()=>hint+" Sign in to the local management API. Credentials are never saved.");
        var heading=Caption(create?"Uptime Kuma":node.Str("name"),Section,Ink);
        heading.SetBounds(D(22),D(10),D(546),D(34)); form.Controls.Add(heading);
        var fields=new List<TextBox>();
        Func<string,string,int,TextBox> input=(label,value,y)=>{
            var caption=Caption(label,TextFont,Hint);
            caption.SetBounds(D(22),D(y),D(163),D(31));
            var box=new TextBox {Text=value,AccessibleName=label,BackColor=Rail,ForeColor=Ink,MaxLength=512};
            box.SetBounds(D(188),D(y+3),D(378),D(29));
            form.Controls.AddRange(new Control[]{caption,box}); fields.Add(box); return box;
        };
        var name=input(proxy?"Upstream host":"Monitor name",node.Str(proxy?"upstream":"name"),49);
        var interval=input(proxy?"Upstream port":"Interval (seconds)",proxy?node.Str("port"):node.Str("intervalSeconds","60"),89);
        var address=create || proxy?input(proxy?"Scheme":"URL",proxy?node.Str("scheme"):"",129):null;
        var user=input(proxy?"Nginx account":"Kuma account","",181);
        var password=input("Password","",221); password.UseSystemPasswordChar=true;
        var code=proxy?null:input("2FA if enabled","",261);
        if(code!=null) code.UseSystemPasswordChar=true;
        var status=Caption(hint+" Sign-in is temporary.",Small,Hint);
        status.SetBounds(D(22),D(302),D(545),D(134)); form.Controls.Add(status);
        var close=Command(form,"Cancel",454,449,112); close.DialogResult=DialogResult.Cancel; form.CancelButton=close;
        var submit=Command(form,"Review",22,449,158); Accent(submit);
        Obj review=null;
        Action reset=()=>{review=null; submit.Text="Review"; status.Text=hint; status.ForeColor=Hint;};
        foreach(var box in fields) if(box!=code) box.TextChanged+=delegate {reset();};
        bool busy=false;
        form.FormClosing+=(sender,e)=>{if(busy && e.CloseReason==CloseReason.UserClosing) e.Cancel=true;};
        submit.Click+=async delegate {
            int amount;
            if(!Int32.TryParse(interval.Text,out amount)) {status.Text="Enter a whole number."; return;}
            bool apply=review!=null;
            var values=proxy?new Obj{{"forward_host",name.Text.Trim()},{"forward_scheme",address.Text.Trim()},{"forward_port",amount}}:
                new Obj{{"name",name.Text.Trim()},{"interval",amount}};
            if(create) values["url"]=address.Text.Trim();
            var body=new {kind,id=number,name=node.Str("name"),values,login=new {username=user.Text.Trim(),password=password.Text,token=code==null?"":code.Text.Trim()},
                plan=review.Get("plan"),fingerprint=review.Str("fingerprint")};
            busy=true; close.Enabled=submit.Enabled=false;
            foreach(var field in fields) field.ReadOnly=true;
            try {
                var result=await PopupRead(status,apply?"Applying and checking the saved values…":"Checking sign-in and current settings…",apply?"management/apply":"management/preview",body);
                if(apply) {
                    review=null;
                    status.Text="Receipt "+result.Str("id")+"  ·  "+result.Str("outcome")+(result.Str("outcome")=="Rolled back"?"  ·  Previous route verified.":result.Str("resourceId")!=""?"  ·  ID "+result.Str("resourceId"):"  ·  Inspect the service before retrying.");
                    submit.Visible=false; close.Text="Close"; return;
                }
                review=result;
                var plan=result.Map("plan");
                status.Text=Val(plan.Get("resource"))+"    ·    "+(create?"Create":Val(plan.Get("before")))+"  →  "+Val(plan.Get("after"))+
                    "\n"+hint+"\n"+result.Str("fingerprint");
                status.ForeColor=Ink; submit.Text=create?"Create monitor":"Apply changes";
            } catch(Exception ex) {
                reset(); status.ForeColor=Amber;
                status.Text=ex is ApiError?ex.Message:apply?"Result unknown. Check History before retrying.":"Check the local API and sign-in.";
            } finally {
                busy=false; close.Enabled=submit.Enabled=true;
                foreach(var field in fields) field.ReadOnly=!submit.Visible;
            }
        };
        return form;
    }

    void ManageEndpoint(string id,Obj node) {
        if(training || disconnected) return;
        using(var form=ManagementSheet(id,node)) form.ShowDialog(this);
    }

    Form TextDraft(string caption,Obj current,Dictionary<string,object[]> options,
                   Dictionary<string,int[]> bounds,Action<Obj> load) {
        var form=Sheet(caption+" · Text editor",480,explain:()=>
            "Use KEY=value lines or a flat JSON or YAML mapping. Keep each listed key once. Apply draft returns to the form for preview. Other file contents stay unchanged.");
        var description=Caption("Use KEY=value lines or a flat JSON or YAML object.",TextFont,Hint);
        description.SetBounds(D(20),D(10),D(452),D(34));
        var format=Command(form,"JSON",477,10,93);
        var box=new DraftBox {MaxLength=65536,AccessibleName="Settings draft",
            Text=String.Join("\r\n",current.Select(p=>p.Key+"="+Convert.ToString(p.Value)))};
        box.SetBounds(D(20),D(49),D(550),D(315));
        var status=Caption("Draft only. Review changes before saving.",Small,Hint);
        status.SetBounds(D(20),D(370),D(550),D(48));
        form.Controls.AddRange(new Control[]{description,box,status});
        var reset=Command(form,"Reset",20,425,87);
        string original=box.Text;
        reset.Click+=delegate { box.Text=original; status.Text="Original draft restored."; status.ForeColor=Hint; };
        var cancel=Command(form,"Cancel",322,425,94);
        form.CancelButton=cancel; cancel.DialogResult=DialogResult.Cancel;
        var apply=Command(form,"Apply draft",428,425,142);
        Accent(apply);
        Func<bool,Task> parse=async convert=>{
            var result=new Obj();
            status.ForeColor=Amber;
            int number=0;
            var lines=box.Lines;
            var first=lines.Select(l=>l.Trim()).FirstOrDefault(l=>l!="" && !l.StartsWith("#"))??"";
            if(first.StartsWith("{") || System.Text.RegularExpressions.Regex.IsMatch(first,@"^[^=]+:")) {
                if(box.TextLength>16384) { status.Text="Keep JSON or YAML within 16,384 characters."; return; }
                Obj parsed;
                box.ReadOnly=true; apply.Enabled=format.Enabled=reset.Enabled=false;
                try { parsed=await PopupRead(status,"Checking settings…","deploy/syntax",new {kind="settings",text=box.Text}); }
                catch(Exception) { status.Text="Could not validate the settings. Check the collector."; return; }
                finally { if(!form.IsDisposed) { box.ReadOnly=false; apply.Enabled=format.Enabled=reset.Enabled=true; } }
                if(form.IsDisposed) return;
                if(parsed.ContainsKey("error")) { status.Text=parsed.Str("error"); return; }
                var values=parsed.Map("values");
                if(values.Keys.Any(k=>!current.ContainsKey(k))) { status.Text="Keep only the listed keys."; return; }
                lines=values.Select(p=>p.Key+"="+Convert.ToString(p.Value)).ToArray();
            }
            foreach(var raw in lines) {
                number++;
                string line=raw.Trim();
                if(line=="" || line.StartsWith("#")) continue;
                int split=line.IndexOf('=');
                string key=split>0?line.Substring(0,split).Trim():"";
                if(!current.ContainsKey(key) || result.ContainsKey(key)) {
                    status.Text="Line "+number+" · "+(result.ContainsKey(key)?"Duplicate key.":"Expected a listed key and an equals sign.");
                    return;
                }
                string value=line.Substring(split+1).Trim();
                if(options.ContainsKey(key)) {
                    var choices=options[key];
                    int index=Array.FindIndex(choices,v=>Convert.ToString(v)==value);
                    if(index<0) {
                        status.Text="Line "+number+" · "+key+" accepts "+String.Join(", ",choices.Select(v=>Convert.ToString(v)))+".";
                        return;
                    }
                    result[key]=choices[index];
                } else {
                    int parsed;
                    var range=bounds[key];
                    if(!Int32.TryParse(value,out parsed) || parsed<range[0] || parsed>range[1]) {
                        status.Text="Line "+number+" · "+key+" needs a whole number from "+range[0]+" to "+range[1]+".";
                        return;
                    }
                    result[key]=parsed;
                }
            }
            if(result.Count!=current.Count) {
                status.Text="Missing "+current.Keys.First(k=>!result.ContainsKey(k))+". Keep each key once.";
                return;
            }
            if(convert) {
                box.Text="{\r\n  "+String.Join(",\r\n  ",result.Select(p=>Json.Encode(p.Key)+": "+Json.Encode(p.Value)))+"\r\n}";
                status.ForeColor=Hint; status.Text="Converted to JSON. Reset restores the original draft."; return;
            }
            load(result);
            form.DialogResult=DialogResult.OK;
        };
        format.Click+=async delegate { await parse(true); };
        apply.Click+=async delegate { await parse(false); };
        form.Shown+=delegate { box.Select(0,0); box.Focus(); };
        return form;
    }

    Form EditorSheet(Entry r,string route,string focus,string access,int? suggested,Obj imported) {
        var n=r.record;
        var labels=new Dictionary<string,string>();
        var options=new Dictionary<string,object[]>();
        var bounds=new Dictionary<string,int[]>();
        Obj values=new Obj(), previous=new Obj(), draft=new Obj();
        bool userGroup=route=="windows" && r.id=="user";
        string caption=r.cells[0], impact="";
        bool combined=route=="config" && MediaDeployment(r.id) && n.Yes("deployProbe") && n.Map("fileValues").Count>0 &&
            focus!="mem_limit" && focus!="memswap_limit";
        bool omitNull=false;
        if(route=="settings") {
            bool backups=focus.StartsWith("backup"), history=focus.StartsWith("history"), restarts=focus=="restartCount";
            caption=backups?"Backup limits":history?"History limits":restarts?"Container restart alert":"Monitoring preferences";
            foreach(var p in n.Map("schema")) {
                if((p.Key=="restartCount")!=restarts) continue;
                if(p.Key.StartsWith("backup")!=backups || p.Key.StartsWith("history")!=history) continue;
                values[p.Key]=n.Map("values").Get(p.Key);
                if(n.Map("previous").ContainsKey(p.Key)) previous[p.Key]=n.Map("previous").Get(p.Key);
                var rule=(Obj)p.Value;
                labels[p.Key]=rule.Str("label"); bounds[p.Key]=new[]{(int)rule.Num("min"),(int)rule.Num("max")};
            }
            draft["revision"]=n.Get("revision");
            impact=backups?"Limits apply to new backups. Lowering a limit pauses creation if there is no room. Existing files stay in place.":
                history?"Separate point limits apply to resource samples, container I/O, hardware and monitor heartbeats. Set 0 to use the time limit alone.":
                restarts?"Applies to all containers, counted separately. Zero turns the alert off. Docker restart policies stay unchanged.":
                "A network gap of 0 checks every scan. Set a CPU or memory threshold to 0 to turn off that warning.";
        } else if(route=="wsl" || route=="taskage") {
            draft["action"]="set";
            if(route=="taskage") draft["uid"]=n.Str("uid");
            else caption="WSL 2 resources";
            impact=route=="taskage"?TaskAgeImpact:WslImpact;
            draft["version"]=n.Get("version");
            draft["sha256"]=n.Str("sha256");
            values=n.Map("values");
            foreach(string key in values.Keys) {
                labels[key]=LabelFor(key);
                options[key]=n.Map("choices").Items(key);
            }
        } else if(route=="assistant") {
            caption="Local assistant";
            impact=AssistantImpact;
            draft["version"]=n.Get("version");
            foreach(string key in new[]{"endpoint","model"}) {
                labels[key]=LabelFor(key);
                values[key]=n.Map("values").Get(key);
                options[key]=n.Map("choices").Items(key);
            }
            if(values["model"]!=null && n.Map("digests").Str((string)values["model"])!=n.Map("values").Str("modelDigest")) {
                values["model"]="";
                impact="The saved model is unavailable or changed. Choose a resident model or clear the preference.";
            }
        } else if(route=="latency") {
            bool registry=n.ContainsKey("canEnable");
            var policy=registry?n:Sources.Map("Kuma").Map("latency").Map(r.id);
            var rule=policy.Map("after");
            bool ready=registry?n.Yes("canEnable"):Fresh("Kuma") && n.Str("state")=="up" && n.Get("pingMs")!=null && n.Get("latencyKey")!=null;
            if(!ready && rule.Count==0) { footer.Text="Wait for a current HTTP or port check with latency."; return null; }
            caption=r.cells[0]+" · Latency alert";
            values["milliseconds"]=ready?rule.Num("milliseconds"):0;
            values["required"]=rule.Get("required")??3;
            labels["milliseconds"]="Alert at or above (ms)";
            labels["required"]="Consecutive high readings";
            bounds["milliseconds"]=new[]{0,ready?60000:0};
            bounds["required"]=new[]{1,10};
            draft["uid"]=r.id; draft["version"]=policy.Get("version")??0;
            draft["binding"]=n.Get(registry?"binding":"latencyKey");
            impact=!ready?"No current latency. You can turn off the saved alert.":
                rule.Count>0 && !Object.Equals(draft["binding"],rule.Get("binding"))?"Monitor changed. Review the new target or enter zero to turn off the alert.":LatencyImpact;
        } else if(route=="ram") {
            bool registry=n.ContainsKey("after");
            var policy=registry?n:Stats.Map("pressure").Map(r.id);
            if(!registry && (!Fresh("Docker") || n.Get("limits")==null)) { footer.Text="Wait for a fresh Docker scan."; return null; }
            var limit=registry?n.Get("limit"):n.Map("limits").Get("memory");
            bool running=registry?n.Yes("running"):n.Str("state")=="running";
            if(!running && policy.Get("after")==null) { footer.Text="Alerts require a running container."; return null; }
            caption=r.cells[0]+" · RAM alert";
            var rule=policy.Map("after");
            values["percent"]=running?rule.Num("threshold"):0; values["required"]=rule.Get("required")??3;
            if(running && policy.Num("version")>0 && (policy.Get("before")==null || Object.Equals(policy.Map("before").Get("limit"),limit))) {
                previous["percent"]=policy.Map("before").Num("threshold");
                previous["required"]=policy.Map("before").Get("required")??3;
            }
            labels["percent"]="Docker RAM threshold (%)"; labels["required"]="Consecutive samples";
            bounds["percent"]=new[]{0,running?100:0}; bounds["required"]=new[]{1,10};
            draft["uid"]=r.id; draft["limit"]=limit; draft["version"]=policy.Num("version");
            impact=!running?"Container stopped. You can disable the saved alert.":
                rule.Count>0 && !Object.Equals(rule.Get("limit"),limit)?"Rule paused. RAM cap changed from "+RamCap(rule.Get("limit"))+" to "+RamCap(limit)+". Preview to bind it to the current cap.":
                RamCap(limit)+" · Docker RAM usage. Zero disables the alert. A cap change pauses it.";
        } else if(userGroup) {
            foreach(var item in n.Rows("rows").Where(row=>row.Str("scope")=="user")) {
                if(item.Str("effectiveSource")=="Unverified" || item.Str("outcome")=="Pending" || item.Str("outcome")=="Recovery required") continue;
                string key=item.Str("key");
                values[key]=item.Get("user"); labels[key]=LabelFor(key);
                options[key]=new object[]{null}.Concat(item.Items("choices")).ToArray();
            }
            if(values.Count==0) { footer.Text="No editable user settings. Refresh and check History."; return null; }
            impact="Inherit removes your override for new sessions. Unset leaves the choice to the application.";
        } else if(route=="startup" || route=="windows") {
            bool startup=route=="startup";
            if(n.Yes("unavailable")) { Inspect(r); return null; }
            if(startup && (!n.Yes("idle") || n.Yes("sourceChanged"))) access="Tracking only";
            string variable=n.Str("key",focus);
            if(!startup) caption=LabelFor(variable)+" · "+Sentence(n.Str("scope"));
            object observed=n.Get(startup?"enabled":n.Str("scope"));
            values["value"]=observed; labels["value"]=startup?LabelFor(n.Str("setting")):variable;
            options["value"]=startup?new object[]{true,false}:new object[]{null}.Concat(n.Items("choices")).ToArray();
            draft["target"]=n.Str("target"); draft["version"]=n.Get("version"); draft["observed"]=observed; draft["action"]="set";
            if(startup) draft["binding"]=n.Get("binding");
            if(n.ContainsKey("restore")) previous["value"]=n.Get("restore");
            impact=startup?StartupImpact(n):
                n.Str("scope")=="machine" && n.Get("user")!=null?
                "Your user override stays "+WindowsValue(n.Get("user"))+". This machine setting affects other users without an override.":
                n.Str("scope")=="user" && n.Get("machine")!=null?
                "Removing your override restores the machine value ("+WindowsValue(n.Get("machine"),variable)+") for new sessions.":
                "Existing processes keep their environment. User overrides take priority over machine settings.";
        } else if(route=="restart") {
            caption=ServiceName(r.cells[0])+" · Restart policy";
            labels["policy"]="Docker"+(n.Get("basePolicy")==null?"":"   ·   Base file "+PolicyName(n.Str("basePolicy")));
            options["policy"]=new object[]{"no","on-failure","unless-stopped","always"};
            values["policy"]=n.Str("policy");
            draft["uid"]=n.Str("uid");
            impact="Applies immediately without restarting the container. Recreating it can restore the Compose policy.";
        } else if(route=="config" && n.Map("photoValues").ContainsKey(focus)) {
            caption="PhotoPrism · Thumbnail sizes";
            impact="These settings override Docker. Preview checks options.yml against PhotoPrism. No restart or thumbnail rebuild.";
            foreach(var p in n.Map("photoValues")) {
                labels[p.Key]=LabelFor(p.Key)+"   ·   Docker "+n.Map("photoDocker").Str(p.Key);
                options[p.Key]=n.Map("photoChoices").Items(p.Key);
                values[p.Key]=p.Value;
            }
            draft["target"]=r.id; draft["version"]=n.Get("version"); draft["source"]=n.Str("source");
        } else if(route=="config" && !combined && n.Map("fileProbe").ContainsKey(focus)) {
            caption=ComposeName(r.id)+" · Health check";
            impact=n.Yes("deployProbe")?"Preview deployment replaces this service now. Preview file saves for later. Longer intervals can delay detection.":
                "Changes apply on recreation. Longer intervals or more retries can delay detection. The probe command stays unchanged.";
            draft["target"]=r.id; draft["version"]=n.Get("version")??0; draft["source"]=n.Str("source");
        } else if(route=="config" && (focus=="mem_limit" || focus=="memswap_limit")) {
            caption=ComposeName(r.id)+" · Memory limits";
            impact="Starts with the saved limits. Preview Docker to apply now, or preview the file for the next recreation. RAM + swap includes both.";
            foreach(var p in n.Map("fileMemory")) {
                labels[p.Key]=(p.Key=="mem_limit"?"RAM":"RAM + swap")+"   ·   Docker "+LimitValue(p.Key,n.Map("runningMemory").Get(p.Key));
                options[p.Key]=n.Items("memoryChoices");
                values[p.Key]=p.Value;
            }
            draft["target"]=r.id; draft["version"]=n.Get("version")??0; draft["source"]=n.Str("source");
        } else if(route=="config") {
            if(n.Map("fileValues").Count==0) return null;
            caption=r.id=="compose/wud/wud"?"WUD · Saved registry limits":ComposeName(r.id)+" · Base file";
            impact="Saved values are selected. Changes take effect on recreation. Local drafts and running containers stay unchanged.";
            if(MediaDeployment(r.id)) impact="Preview file saves settings for later. Preview deployment also replaces the service and briefly interrupts requests.";
            if(n.Str("portOverride")=="Omitted") impact="Edits the shared base file. Docker and the deployment map use different port settings. Recreation stays disabled.";
            if(r.id=="compose/standalone-migration/photoprism") impact="Saved values apply after recreation. PhotoPrism options.yml can override them. Compare the app values in Preferences.";
            if(r.id=="compose/wud/wud") impact="Applies after recreation. Higher concurrency can trigger rate limits. Schedules and triggers stay unchanged.";
            foreach(var p in n.Map("fileValues")) {
                labels[p.Key]=LabelFor(p.Key)+"   ·   Docker "+LimitValue(p.Key,n.Map("observed").Get(p.Key));
                options[p.Key]=Sources.Map("Docker").Map("choices").Items(p.Key);
                values[p.Key]=p.Value;
            }
            if(combined) {
                caption=ServiceName(r.id.Split('/').Last())+" · Environment and health check";
                impact="Save for later or deploy both changes in one restart. Longer check intervals can delay failure detection.";
            }
            draft["target"]=r.id; draft["version"]=n.Get("version")??0; draft["source"]=n.Str("source");
        } else if(route=="compose") {
            if(n.Get("uid")==null) { Inspect(r); return null; }
            caption=ComposeName(r.id);
            omitNull=true;
            foreach(var p in n.Map("observed")) {
                labels[p.Key]=LabelFor(p.Key)+(r.id=="compose/wud/wud"?"   ·   At creation ":"   ·   Docker ")+LimitValue(p.Key,p.Value);
                options[p.Key]=new object[]{null}.Concat(Sources.Map("Docker").Map("choices").Items(p.Key)).ToArray();
                values[p.Key]=n.Map("desired").Get(p.Key);
                if(n.ContainsKey("previous")) previous[p.Key]=n.Map("previous").Get(p.Key);
            }
            draft["target"]=r.id; draft["version"]=n.Get("version")??0; draft["source"]=n.Str("source");
            if(n.ContainsKey("trackingVersion")) draft["trackingVersion"]=n.Get("trackingVersion");
            impact="Local staging only. No file or running container changes. WUD · "+UpdatePolicy(n.Str("policy"))+" · "+n.Str("baseline");
            if(r.id=="compose/wud/wud") {
                caption="WUD · Registry limits";
                impact="Local draft only. More simultaneous requests can trigger rate limits. Update schedules and triggers stay unchanged.";
            }
        } else {
            if(!n.Yes("supported")) return null;
            if(n.Yes("sourceChanged")) access="Tracking only";
            if(n.Str("section")=="resume") caption="Jellyfin · Playback progress";
            if(n.Str("section")=="library") caption="Jellyfin · Library and logs";
            if(n.Str("section")=="queue") caption="qBittorrent · Queue";
            if(n.Str("section")=="limits") caption=AppName(n.Str("app"))+" · Release limits";
            if(n.Str("section")=="imports") caption=AppName(n.Str("app"))+" · Imports";
            if(n.Str("section")=="retries") caption=AppName(n.Str("app"))+" · Failed downloads";
            values=n.Map("values"); previous=n.Map("restore");
            foreach(var p in values) {
                labels[p.Key]=LabelFor(p.Key);
                if(p.Value is bool) options[p.Key]=new object[]{true,false};
                else if(n.Map("formats").ContainsKey(p.Key)) options[p.Key]=n.Map("formats").Items(p.Key);
                else if(p.Key=="theme") options[p.Key]=new object[]{"auto","dark","light"};
                else if(p.Key=="firstDayOfWeek") options[p.Key]=Enumerable.Range(0,7).Cast<object>().ToArray();
                else if(p.Key=="MinResumePct" || p.Key=="MaxResumePct") { labels[p.Key]+=" (%)"; bounds[p.Key]=new[]{0,100}; }
                else if(p.Key=="MinResumeDurationSeconds") { labels[p.Key]+=" (seconds)"; bounds[p.Key]=new[]{0,86400}; }
                else if(p.Key=="LibraryMonitorDelay") { labels[p.Key]+=" (seconds)"; bounds[p.Key]=new[]{1,86400}; }
                else if(p.Key=="LogFileRetentionDays" || p.Key=="ActivityLogRetentionDays") { labels[p.Key]+=" (days)"; bounds[p.Key]=new[]{1,3650}; }
                else if(p.Key=="rssSyncInterval") bounds[p.Key]=new[]{10,120};
                else if(p.Key=="minimumFreeSpaceWhenImporting") bounds[p.Key]=new[]{1,Int32.MaxValue};
                else if(p.Key=="availabilityDelay") bounds[p.Key]=new[]{-365,365};
                else if(p.Key=="minimumAge" || p.Key=="maximumSize" || p.Key=="retention") bounds[p.Key]=new[]{0,Int32.MaxValue};
                else if(n.Str("section")=="queue") bounds[p.Key]=new[]{1,9999};
                else if(p.Key.EndsWith("_limit")) bounds[p.Key]=new[]{0,2097151};
                else { footer.Text="Unsupported application field."; return null; }
            }
            draft["app"]=n.Str("app"); draft["revision"]=n.Get("revision"); draft["source"]=n.Str("source"); draft["action"]="set";
            if(n.ContainsKey("section")) draft["section"]=n.Str("section");
            impact=n.Str("section")=="resume"?"Applies to all users. The start percentage must be below the watched percentage. Active playback blocks changes.":
                n.Str("section")=="library"?LibraryImpact:
                n.Str("section")=="queue"?QueueImpact:
                n.Str("app")=="qbittorrent"?"All transfers including scheduled modes. Zero removes a limit.":
                values.ContainsKey("availabilityDelay")?"A negative offset starts searches earlier, a positive one later. Set an age or size limit to zero to disable it.":
                n.Str("section")=="limits"?LimitsImpact:
                n.Str("section")=="imports"?ImportImpact:
                n.Str("section")=="retries"?"Applies to all users. Retries can trigger new searches and replacement downloads.":
                n.Str("section")=="rss"?"Affects all RSS indexers. Shorter intervals may trigger an immediate sync.":
                n.Str("app")=="lidarr"?"Display and release expansion defaults apply to all Lidarr users.":
                n.Map("formats").Count>0?"Applies to all users. Examples show 4 March 2025 at 17:30.":
                "Applies to all application users. Reload the application to see changes.";
            if(n.Items("customFormats").Length>0) impact+=" Custom formats stay unchanged.";
        }
        if(combined || route=="config" && n.Map("fileProbe").ContainsKey(focus)) {
            foreach(var p in n.Map("fileProbe")) {
                labels[p.Key]=LabelFor(p.Key)+"   ·   Docker "+n.Map("runningProbe").Str(p.Key);
                options[p.Key]=n.Map("probeChoices").Items(p.Key);
                values[p.Key]=p.Value;
            }
        }
        bool track=draft.ContainsKey("action");
        if(n.Str("outcome")=="Pending") { footer.Text="Change in progress. Check History and refresh."; return null; }
        if(n.Str("outcome")=="Recovery required") access="Adopt only";
        int step=userGroup || (route=="media" && values.Count>6)?38:46;
        bool lidarr=route=="media" && n.Str("app")=="lidarr" && values.Keys.Any(k=>k.StartsWith("expand"));
        bool photo=r.id=="compose/standalone-migration/photoprism" && values.Count>6;
        Func<string,string> group=k=>photo?(k.StartsWith("PHOTOPRISM_THUMB_") || k=="PHOTOPRISM_RAW_PRESETS"?"Images":
            k.Contains("INDEX") || k=="PHOTOPRISM_WORKERS"?"Indexing":"General"):lidarr?(k.StartsWith("expand")?"Release types":"Display"):
            k.StartsWith("COMPOSE_") || k.StartsWith("DOCKER_")?"Docker":
            k.StartsWith("PYTHON")?"Python":k.StartsWith("PIP_")?"pip":"Terminal";
        var groups=values.Keys.GroupBy(group).ToList();
        bool grouped=lidarr || ((photo || userGroup) && groups.Count>1);
        int rows=grouped?groups.Max(g=>g.Count()):values.Count;
        bool sizeBackups=route=="settings" && page=="Backups" && variableOwner=="" &&
            values.ContainsKey("backupCount") && extra.Num("maximumCopies")>0;
        if(sizeBackups) rows++;
        var form=Sheet(caption,201+rows*step+(track || route=="compose"?46:0)+(grouped?52:0),
            topic:route=="settings" && focus.StartsWith("backup")?"Backups":EditorTopic(route),
            explain:()=>"Review the proposed values before approval. "+impact);
        var head=Caption(caption,Section,Ink);
        head.SetBounds(D(22),D(12),D(550),D(39)); form.Controls.Add(head);
        var note=Caption(impact,TextFont,Hint);
        note.SetBounds(D(22),D(50),D(545),D(53)); form.Controls.Add(note);
        var controls=new Dictionary<string,Control>();
        int y=113;
        NumericUpDown additional=null;
        Button calculate=null;
        if(sizeBackups) {
            var label=Caption("Additional backups",TextFont,Ink);
            label.SetBounds(D(22),D(y),D(198),D(29));
            additional=new NumericUpDown {AccessibleName="Additional backups",Minimum=1,Maximum=(decimal)extra.Num("maximumCopies"),Value=1};
            additional.SetBounds(D(222),D(y),D(99),D(29));
            calculate=Command(form,"Calculate limits",344,y-3,220);
            form.Controls.AddRange(new Control[]{label,additional});
            note.Text="Room for "+extra.Str("availableCopies")+" more at "+Capacity(extra.Get("estimatedBytes"))+
                " each (estimated). Existing files stay in place.";
            y+=step;
        }
        var modes=new List<RadioButton>();
        bool canSet=access!="Tracking only" && access!="Adopt only";
        if(route=="compose") y+=46;
        if(track) {
            int x=22;
            Action<string,string,int> option=delegate(string id,string text,int width) {
                var radio=new RadioButton { Text=text,Tag=id,Checked=modes.Count==0 };
                radio.SetBounds(D(x),D(y),D(width),D(29)); x+=width;
                modes.Add(radio); form.Controls.Add(radio);
            };
            if(canSet) option("set","Edit",85);
            if(canSet && n.Yes("drift") && !n.Yes("sourceChanged")) option("desired","Use desired",133);
            if(!n.ContainsKey("desired") || n.Yes("drift") || n.Yes("sourceChanged") || access=="Adopt only")
                option("adopt","Adopt observed",162);
            if(access!="Adopt only" && n.ContainsKey("desired")) option("external","Stop tracking",151);
            y+=46;
        }
        var pages=new Dictionary<string,Panel>();
        if(grouped) {
            string selected=values.ContainsKey(focus)?group(focus):groups[0].Key;
            int width=552/groups.Count;
            foreach(var g in groups) {
                var tab=new RadioButton { Appearance=Appearance.Button,FlatStyle=FlatStyle.Flat,
                    Text=g.Key,TextAlign=ContentAlignment.MiddleCenter,BackColor=Header,ForeColor=Ink };
                tab.FlatAppearance.BorderSize=0;
                tab.FlatAppearance.CheckedBackColor=Selection;
                tab.FlatAppearance.MouseOverBackColor=Line;
                tab.SetBounds(D(22+pages.Count*width),D(y),D(width-6),D(35));
                form.Controls.Add(tab);
                var panel=new Panel {Visible=false};
                panel.SetBounds(D(22),D(y+49),D(546),D(rows*step));
                form.Controls.Add(panel);
                pages[g.Key]=panel;
                tab.CheckedChanged+=delegate { panel.Visible=tab.Checked; tab.ForeColor=tab.Checked?Sea:Ink; };
                tab.Checked=g.Key==selected;
            }
            y+=52+rows*step;
        }
        foreach(var p in values) {
            string k=p.Key;
            Control parent=form;
            int top=y, left=22;
            if(grouped) {
                parent=pages[group(k)];
                top=parent.Controls.Count/2*step;
                left=0;
            } else y+=step;
            var label=Caption(labels[k],TextFont,Ink);
            label.SetBounds(D(left),D(top),D(319),D(29)); parent.Controls.Add(label);
            Control input;
            if(options.ContainsKey(k)) {
                var combo=new ComboBox{DropDownStyle=ComboBoxStyle.DropDownList};
                string preference=userGroup?k:n.Str("key",focus);
                object machine=userGroup?n.Rows("rows").First(item=>item.Str("key")==k && item.Str("scope")=="user").Get("machine"):null;
                foreach(var v in options[k]) combo.Items.Add(n.Str("setting")=="laterSchedule"?WudTimes(v):route=="restart"?PolicyName((string)v):
                    v!=null && k.StartsWith("PHOTOPRISM_") || route=="media" || route=="assistant" || route=="wsl" || route=="taskage" || k=="mem_limit" || k=="memswap_limit"?LimitValue(k,v):
                    userGroup && v==null?(machine==null?"Inherit · Unset":"Inherit · Machine "+WindowsValue(machine,k)):
                    route=="windows" && PlainPreference(preference)?
                        (v==null?"Inherit":Val(v)):
                    route=="windows" && v!=null?WindowsValue(v)+" ("+Val(v)+")":
                    v==null && (omitNull || userGroup)?"Inherit":Val(v));
                combo.SelectedIndex=Array.IndexOf(options[k],p.Value);
                input=combo;
            } else {
                var range=bounds[k];
                input=new NumericUpDown {Minimum=range[0],Maximum=range[1],Value=Convert.ToDecimal(p.Value)};
            }
            input.AccessibleName=route=="compose" || userGroup?labels[k]+" ("+k+")":labels[k]; input.SetBounds(D(grouped?322:344),D(top),D(220),D(29));
            controls[k]=input; parent.Controls.Add(input);
            if(training) label.Tag=input;
        }
        var error=Caption("",Small,Amber); error.SetBounds(D(22),D(y-5),D(544),D(33)); form.Controls.Add(error);
        Action<Obj> load=delegate(Obj source) {
            foreach(var p in source) if(controls.ContainsKey(p.Key)) {
                var input=controls[p.Key];
                if(input is ComboBox) ((ComboBox)input).SelectedIndex=Array.IndexOf(options[p.Key],p.Value);
                else ((NumericUpDown)input).Value=Convert.ToDecimal(p.Value);
            }
        };
        Button restore=null;
        if(sizeBackups) calculate.Click+=async delegate {
            int copies=(int)additional.Value;
            form.Enabled=false;
            try {
                var space=await PopupRead(error,"Checking backup space and limits…","backups",new {action="capacity",additional=copies});
                if(form.IsDisposed) return;
                if(space.Map("limits").Num("revision")!=n.Num("revision")) {
                    error.ForeColor=Amber; error.Text="Limits changed. Refresh Backups and try again."; return;
                }
                if(copies>space.Num("maximumCopies")) {
                    error.ForeColor=Amber; error.Text="Space changed. Refresh Backups and check the available storage."; return;
                }
                bool fits=copies<=space.Num("availableCopies");
                load(fits?values:space.Map("suggestedLimits"));
                error.ForeColor=Hint;
                error.Text=fits?"Current limits already allow this many backups.":"Draft updated. Preview changes to the limits only.";
            } catch(Exception ex) {
                if(!form.IsDisposed) { error.ForeColor=Amber; error.Text=ex is ApiError?ex.Message:"Could not estimate capacity."; }
            } finally { if(!form.IsDisposed) form.Enabled=true; }
        };
        if(userGroup) {
            Command(form,"Import .env",22,y+33,133).Click+=delegate {
                using(var picker=new OpenFileDialog {Filter="User overrides|*.env;.env",RestoreDirectory=true,Title="Load Windows user overrides"}) {
                    if(picker.ShowDialog(form)!=DialogResult.OK) return;
                    try {
                        var overrides=UserOverrides(ReadEnvironmentFile(picker.FileName),options);
                        load(overrides);
                        error.ForeColor=Hint;
                        error.Text="Loaded "+overrides.Count+" user "+(overrides.Count==1?"override":"overrides")+" into this draft.";
                    } catch(FormatException ex) { error.ForeColor=Amber; error.Text=ex.Message; }
                    catch(InvalidDataException) { error.ForeColor=Amber; error.Text="Choose a file no larger than 256 KiB."; }
                    catch(Exception) { error.ForeColor=Amber; error.Text="Choose a readable UTF-8 file."; }
                }
            };
            Command(form,"Export .env",165,y+33,133).Click+=delegate {
                var lines=new List<string>();
                foreach(var field in controls) {
                    int index=((ComboBox)field.Value).SelectedIndex;
                    if(index>0) lines.Add(field.Key+"="+options[field.Key][index]);
                }
                if(lines.Count==0) { error.ForeColor=Amber; error.Text="All preferences inherit. No overrides to export."; return; }
                string text="# Windows user overrides only. Inherited preferences are omitted.\r\n"+String.Join("\r\n",lines)+"\r\n";
                if(SaveEnvironmentFile(form,"windows-user-"+DateTime.Now.ToString("yyyyMMdd-HHmmss"),".env","User overrides",text)) {
                    error.ForeColor=Hint; error.Text="Saved "+lines.Count+" explicit "+(lines.Count==1?"override.":"overrides.");
                }
            };
        }
        if(route=="compose") {
            if(imported!=null) load(imported);
            Command(form,"Import .env",22,108,136).Click+=delegate { ImportEnvironment(form,n.Str("uid"),n.Map("observed"),load); };
            Command(form,"Profiles",167,108,125).Click+=delegate {
                var pinned=new Obj();
                foreach(var field in controls) {
                    int selected=((ComboBox)field.Value).SelectedIndex;
                    if(selected>0) pinned[field.Key]=options[field.Key][selected];
                }
                using(var sheet=ProfileSheet(r.id.Split('/')[1],pinned,n.Map("observed"),load)) sheet.ShowDialog(form);
            };
            if(page=="Environment" && controls.ContainsKey(focus) && !n.Yes("sourceChanged")) {
                var field=extra.Rows("rows").FirstOrDefault(v=>v.Str("target")==r.id && v.Str("uid")==n.Str("uid") &&
                    v.Str("key")==focus && v.Str("access")=="Draft" && v.Str("imageComparison")=="Overrides image");
                if(field!=null && options[focus].Contains(field.Get("imageDefault"))) {
                    string value=field.Str("imageDefault");
                    Command(form,"Use image "+focus+" ("+value+")",303,108,260).Click+=delegate {
                        load(new Obj{{focus,value}});
                        controls[focus].Focus();
                    };
                }
            }
        }
        if(previous.Count!=0 && canSet) {
            restore=Command(form,"Load previous",22,y+33,132);
            restore.Click+=delegate { load(values); load(previous); };
        }
        if(n.Map("rss").Yes("supported")) Command(form,"RSS schedule",166,y+33,131).Click+=delegate {
            form.Close(); Edit(new Entry{id=r.id,record=n.Map("rss"),cells=r.cells},"media");
        };
        var cancel=Command(form,"Cancel",320,y+33,90); cancel.DialogResult=DialogResult.Cancel; form.CancelButton=cancel;
        if(!training && (route=="config" || route=="settings") && values.Count>0 && canSet) {
            head.Width=D(396);
            var textMode=Command(form,"Text editor",430,14,137);
            textMode.Click+=delegate {
                var current=new Obj();
                foreach(var p in controls) {
                    var combo=p.Value as ComboBox;
                    if(combo!=null && combo.SelectedIndex<0) { error.Text="Choose a supported value first."; return; }
                    current[p.Key]=combo==null?(object)(int)((NumericUpDown)p.Value).Value:options[p.Key][combo.SelectedIndex];
                }
                using(var editor=TextDraft(caption,current,options,bounds,load))
                    if(editor.ShowDialog(form)==DialogResult.OK) error.Text="";
            };
        }
        bool memoryEditor=route=="config" && values.ContainsKey("mem_limit");
        bool deployEditor=route=="config" && ((MediaDeployment(r.id) && values.ContainsKey("TZ")) || (n.Yes("deployProbe") && values.ContainsKey("interval")));
        var live=memoryEditor || deployEditor?Command(form,deployEditor?"Preview deployment":"Preview Docker",22,y+33,193):null;
        var preview=Command(form,memoryEditor || deployEditor?"Preview file":"Preview change",420,y+33,147); Accent(preview);
        if(training) {
            if(route=="startup" || route=="windows") {
                var choice=(ComboBox)controls["value"];
                preview.Click+=delegate {
                    if(choice.SelectedIndex<0 || !Equals(options["value"][choice.SelectedIndex],route=="startup"?(object)true:null)) {
                        tourHint.Text=Lesson[5]; choice.Focus(); return;
                    }
                    form.Dispose(); TourAction();
                };
                form.Shown+=delegate { choice.Focus(); };
                return form;
            }
            var field=(NumericUpDown)controls[route=="latency"?"milliseconds":route=="ram"?"percent":"pollSeconds"];
            int answer=route=="latency"?400:route=="ram"?85:75;
            preview.Click+=delegate {
                if(field.Value!=answer) {
                    tourHint.Text="Try "+answer+" in "+field.AccessibleName+" and choose Preview change.";
                    field.Focus(); field.Select(0,field.Text.Length); return;
                }
                if(controls.ContainsKey("required") && ((NumericUpDown)controls["required"]).Value!=3) {
                    tourHint.Text="Set "+controls["required"].AccessibleName+" to 3 and choose Preview change.";
                    controls["required"].Focus(); PositionCoach(); return;
                }
                form.Dispose(); TourAction();
            };
            form.Shown+=delegate { field.Focus(); field.Select(0,field.Text.Length); };
            return form;
        }
        Button trial=route=="windows" && !userGroup && n.Str("scope")=="user" && canSet?
            Command(form,"Test and restore",159,y+33,153):null;
        Action refreshDraft=null;
        if(userGroup) {
            head.Width=D(275);
            var inherit=Command(form,"Inherit all",320,14,113);
            var undo=Command(form,"Undo edits",442,14,125);
            refreshDraft=delegate {
                int changed=controls.Count(p=>((ComboBox)p.Value).SelectedIndex!=Array.IndexOf(options[p.Key],values[p.Key]));
                undo.Enabled=preview.Enabled=changed>0;
                preview.Text=changed>0?"Preview ("+changed+")":"Preview";
                inherit.Enabled=controls.Values.Cast<ComboBox>().Any(c=>c.SelectedIndex>0);
            };
            foreach(var input in controls.Values.Cast<ComboBox>())
                input.SelectedIndexChanged+=delegate { error.Text=""; refreshDraft(); };
            inherit.Click+=delegate { foreach(var input in controls.Values.Cast<ComboBox>()) input.SelectedIndex=0; };
            undo.Click+=delegate { load(values); };
            refreshDraft();
        }
        Action refreshMode=delegate {
            if(!track) return;
            string option=(string)modes.First(b=>b.Checked).Tag;
            bool editing=option=="set",desired=option=="desired";
            draft["action"]=desired?"set":option;
            load(values);
            if(desired) load(n.Get("desired") as Obj ?? new Obj{{"value",n.Get("desired")}});
            if(restore!=null) restore.Enabled=editing;
            if(trial!=null) trial.Enabled=editing;
            foreach(var c in controls.Values) c.Enabled=editing;
            bool busyStartup=route=="startup" && !n.Yes("idle") && !n.Yes("sourceChanged") && access=="Tracking only";
            note.Text=editing || desired?impact:busyStartup?
                (n.Str("setting")=="laterSchedule"?"WUD needs 20 minutes clear of both schedules.":"Startup is busy. Refresh when idle to edit.")+
                (option=="external"?" Stop tracking leaves startup unchanged.":" Adopting saves only the observed value in HomeLab."):
                option=="external"?
                "Remove this target’s desired state. The application and its settings stay unchanged.":
                (access=="Adopt only"?"Recovery required. Check History first. ":n.Yes("sourceChanged")?"Tracked source changed. ":!canSet?"Editing unavailable. ":"")+"Track the observed values below. Only the local registry changes.";
            error.Text="";
        };
        if(track) {
            foreach(var radio in modes) radio.CheckedChanged+=delegate { if(radio.Checked) refreshMode(); };
            refreshMode();
        }
        if(suggested.HasValue) load(new Obj{{focus,suggested.Value}});
        form.Shown+=delegate {
            if(controls.ContainsKey(focus) && controls[focus].Enabled) controls[focus].Focus();
        };
        form.AcceptButton=preview;
        Button impactCheck=route=="compose"?Command(form,"Check impact",163,y+33,146):null;
        EventHandler submit=async delegate(object sender, EventArgs args) {
            error.ForeColor=Amber;
            var result=new Obj();
            foreach(var p in controls) {
                var combo=p.Value as ComboBox;
                if(combo!=null && combo.SelectedIndex<0) {error.Text="Choose a supported value."; return;}
                object v=combo!=null?options[p.Key][combo.SelectedIndex]:(int)((NumericUpDown)p.Value).Value;
                if(route=="config" && !values.ContainsKey("interval") && !values.ContainsKey("mem_limit") && Object.Equals(v,values[p.Key])) continue;
                if(v!=null || !omitNull) result[p.Key]=v;
            }
            if(combined) {
                var timings=n.Map("fileProbe");
                if(timings.All(p=>Object.Equals(result[p.Key],p.Value)))
                    foreach(string key in timings.Keys) result.Remove(key);
                foreach(string key in n.Map("fileValues").Keys)
                    if(Object.Equals(result[key],values[key])) result.Remove(key);
            }
            if(route=="config" && result.ContainsKey("interval")) {
                if(result.All(p=>Object.Equals(p.Value,values[p.Key]))) { error.Text="Change a health setting to preview it."; return; }
                if(int.Parse(result.Str("timeout").TrimEnd('s'))>int.Parse(result.Str("interval").TrimEnd('s'))) {
                    error.Text="Timeout must not exceed the check interval."; return;
                }
            }
            if(route=="config" && result.ContainsKey("mem_limit")) {
                var original=sender==live?n.Map("runningMemory"):values;
                if(result.All(p=>Object.Equals(p.Value,original[p.Key]))) { error.Text=sender==live?"Docker already uses these limits.":"The file already contains these limits."; return; }
                if(int.Parse(result.Str("mem_limit").TrimEnd('m'))>int.Parse(result.Str("memswap_limit").TrimEnd('m'))) {
                    error.Text="RAM + swap must be at least as large as RAM."; return;
                }
            }
            if(route=="config" && result.Count==0) { error.Text="Change a saved value to preview it."; return; }
            if(userGroup) {
                var changes=n.Rows("rows").Where(row=>row.Str("scope")=="user" && result.ContainsKey(row.Str("key")) &&
                    !Object.Equals(row.Get("user"),result[row.Str("key")])).Select(row=>new {
                        target=row.Str("target"),version=row.Get("version"),action="set",observed=row.Get("user"),value=result[row.Str("key")]
                    }).ToArray();
                if(changes.Length==0) { error.Text="Change a preference to preview it."; return; }
                draft["changes"]=changes;
            } else if(route=="restart") {
                if(Equals(result["policy"],values["policy"])) { error.Text="Choose a different restart policy."; return; }
                draft["policy"]=result["policy"];
            } else if(route=="latency" || route=="ram" || route=="startup" || route=="windows") foreach(var p in result) draft[p.Key]=p.Value;
            else draft["values"]=result;
            if(route=="assistant") draft["modelDigest"]=result["model"]==null?null:n.Map("digests").Get((string)result["model"]);
            if(sender==impactCheck) { ComposeReview(form,draft); return; }
            if(trial!=null) draft["testAndRestore"]=sender==trial;
            preview.Enabled=false; error.Text="Checking the current values…";
            foreach(Control c in form.Controls) if(c!=cancel && !(c is Label)) c.Enabled=false;
            try {
                if(memoryEditor && sender==live) {
                    var limits=await PopupRead(error,error.Text,"memory/preview",new {uid=n.Str("uid"),values=result});
                    if(!form.IsDisposed && form.Visible && await Confirm(form,caption,"memory",limits,"")) { form.Close(); Reload(true); }
                    return;
                }
                if(deployEditor) draft["recreate"]=sender==live;
                var approval=await PopupRead(error,error.Text,route+"/preview",draft);
                if(form.IsDisposed || !form.Visible) return;
                if(sender==trial && !approval.Map("plan").Yes("testAndRestore")) {
                    error.Text="The collector does not support temporary changes."; return;
                }
                error.Text="";
                if(await Confirm(form,caption,route,approval,note.Text,()=>Api(route+"/preview",draft))) { form.Close(); Reload(true); }
            } catch(Exception ex) {
                if(!form.IsDisposed) error.Text=ex is ApiError?ex.Message:"Request failed. Check History before retrying.";
            } finally {
                if(!form.IsDisposed) {
                    preview.Enabled=true;
                    foreach(Control c in form.Controls) c.Enabled=true;
                    if(userGroup) refreshDraft();
                    if(track && !modes.Any(b=>b.Checked && (string)b.Tag=="set")) {
                        if(restore!=null) restore.Enabled=false;
                        if(trial!=null) trial.Enabled=false;
                        foreach(var c in controls.Values) c.Enabled=false;
                    }
                }
            }
        };
        preview.Click+=submit;
        if(live!=null) live.Click+=submit;
        if(trial!=null) trial.Click+=submit;
        if(impactCheck!=null) impactCheck.Click+=submit;
        return form;
    }

    static string EarlierFields(Obj history) {
        return String.Join(", ",history.Items("fields").Cast<string>().Select(LabelFor));
    }
    Form StackSettings(Obj project,string service,Obj choices,Obj timings,object[] memory) {
        string name=project.Str("name");
        var services=Json.Parse(project.Str("text")).Map("services");
        var spec=services.Map(service);
        var env=spec.Map("environment");
        var form=Sheet(name+" · Service settings",506,topic:"Compose",explain:()=>
            "Change the selected service and review its dependencies, published ports and limits. Applying a deployment may replace the container and interrupt clients.");
        form.ClientSize=new Size(D(674),D(506));
        Action<string,int,int,int,Font> label=delegate(string text,int x,int y,int width,Font font) {
            var l=Caption(text,font,Ink);
            l.SetBounds(D(x),D(y),D(width),D(29)); form.Controls.Add(l);
        };
        label(service,20,12,425,Section);
        label(spec.Str("image"),20,39,630,TextFont);
        var changes=new Obj();
        var review=Command(form,"Review changes",20,451,178); Accent(review); review.Enabled=false;
        var cancel=Command(form,"Cancel",542,451,112); cancel.DialogResult=DialogResult.Cancel; form.CancelButton=cancel;
        var status=Caption("Recreation uses the saved image ID and discards temporary data.",TextFont,Hint);
        status.SetBounds(D(20),D(392),D(634),D(54)); form.Controls.Add(status);
        Button backups=null;
        if(spec.Items("volumes").Length>0) {
            status.Name="Context";
            backups=Command(form,"Volume backup ▾",216,451,180);
            backups.Click+=delegate {
                var menu=new ContextMenuStrip {Font=TextFont};
                menu.Items.Add("Back up volumes…").Click+=delegate { WorkloadBackup(form,"",false,project:name,service:service); };
                menu.Items.Add("Verify saved copy…").Click+=delegate { WorkloadBackup(form,"",true,project:name,service:service); };
                menu.Closed+=delegate { form.BeginInvoke(new Action(menu.Dispose)); };
                menu.Show(backups,new Point(0,backups.Height));
            };
        }
        Action<Control,string,int,int,int,object[],object> field=delegate(Control parent,string key,int x,int y,int w,object[] options,object current) {
            var combo=new ComboBox {AccessibleName=key,DropDownStyle=ComboBoxStyle.DropDownList};
            foreach(var v in options) combo.Items.Add(v==null?
                (key=="interval"?"Default · 5s":key=="timeout"?"Default · 3s":key=="retries"?"Default · 3":key=="start_period"?"Automatic":key=="memswap_limit"?"Docker default":"Use image default"):
                key=="mem_limit" || key=="memswap_limit"?v.ToString().TrimEnd('m')+" MiB":key=="restart" && v.ToString()=="no"?"Never":v.ToString());
            combo.SelectedIndex=Array.IndexOf(options,current);
            combo.SetBounds(D(x),D(y),D(w),D(29)); parent.Controls.Add(combo);
            combo.SelectedIndexChanged+=delegate {
                var value=options[combo.SelectedIndex];
                if(Equals(value,current)) changes.Remove(key); else changes[key]=value;
                review.Enabled=changes.Count>0;
            };
        };
        label("CPU limit",20,79,105,TextFont); label("RAM",140,79,125,TextFont);
        label("RAM + swap",280,79,162,TextFont); label("Restart policy",458,79,196,TextFont);
        double cpu=spec.Num("cpus");
        field(form,"cpus",20,109,105,Enumerable.Range(1,20).Select(i=>i/10.0).Concat(new[]{cpu}).Distinct().OrderBy(v=>v).Cast<object>().ToArray(),cpu);
        field(form,"mem_limit",140,109,125,memory,spec.Get("mem_limit"));
        field(form,"memswap_limit",280,109,162,new object[]{null}.Concat(memory).ToArray(),spec.Get("memswap_limit"));
        field(form,"restart",458,109,196,new object[]{"no","on-failure","unless-stopped"},spec.Get("restart"));
        if(services.Count>1) {
            var current=spec.Items("depends_on").Select(Convert.ToString).ToArray();
            var selected=new HashSet<string>(current);
            Func<string> waitLabel=()=>"Wait for "+(selected.Count==0?"none":selected.Count==1 && selected.First().Length<=13?selected.First():selected.Count+" services")+" ▾";
            var wait=Command(form,waitLabel(),436,10,218);
            wait.Click+=delegate {
                var menu=new ContextMenuStrip {Font=TextFont,AutoClose=true};
                foreach(string peer in services.Keys.Where(k=>k!=service).OrderBy(k=>k)) {
                    var option=new ToolStripMenuItem(peer) {Checked=selected.Contains(peer),CheckOnClick=true};
                    option.Click+=delegate {
                        if(option.Checked) selected.Add(peer); else selected.Remove(peer);
                        if(selected.SetEquals(current)) changes.Remove("depends_on");
                        else changes["depends_on"]=selected.OrderBy(k=>k).ToArray();
                        wait.Text=waitLabel();
                        review.Enabled=changes.Count>0;
                    };
                    menu.Items.Add(option);
                }
                menu.Closed+=delegate { form.BeginInvoke(new Action(menu.Dispose)); };
                menu.Show(wait,new Point(0,wait.Height));
            };
        }
        var health=spec.Map("healthcheck");
        string[] keys={"interval","timeout","retries","start_period"};
        string[] labels={"Check interval","Timeout","Retries","Startup grace"};
        for(int i=0;i<keys.Length;i++) {
            string key=keys[i];
            label(labels[i],20+162*i,151,148,TextFont);
            field(form,key,20+162*i,181,148,new object[]{null}.Concat(timings.Items(key)).ToArray(),health.Get(key));
        }
        int offset=0;
        if(services.Keys.Any(k=>services.Map(k).Items("ports").Length>0)) {
            offset=46;
            label("Local ports · host:container",20,230,242,TextFont);
            var ports=spec.Items("ports").Select(Convert.ToString).ToArray();
            var input=new TextBox {AccessibleName="Local ports",MaxLength=64,BackColor=Paper,ForeColor=Ink,
                Text=String.Join(", ",ports.Select(p=>p.Substring("127.0.0.1:".Length)))};
            input.SetBounds(D(270),D(231),D(384),D(29)); form.Controls.Add(input);
            input.TextChanged+=delegate {
                var values=String.IsNullOrWhiteSpace(input.Text)?new string[0]:
                    input.Text.Split(',').Select(p=>"127.0.0.1:"+p.Trim()).ToArray();
                if(ports.SequenceEqual(values)) changes.Remove("ports"); else changes["ports"]=values;
                review.Enabled=changes.Count>0;
            };
            input.Enter+=delegate { status.Text="Local TCP only. Separate pairs with commas, for example 8080:80, 8443:443."; };
            input.Leave+=delegate { status.Text="Recreation uses the saved image ID and discards temporary data."; };
        }
        label("Environment overrides",20,235+offset,237,Strong);
        var peers=new HashSet<string>();
        if(services.Count>1) {
            var scope=Command(form,"This service ▾",264,232+offset,221);
            scope.AccessibleName="Apply environment changes to";
            scope.Click+=delegate {
                var menu=new ContextMenuStrip {Font=TextFont};
                var others=services.Keys.Where(k=>k!=service).OrderBy(k=>k).ToArray();
                Action update=delegate {
                    scope.Text=peers.Count==0?"This service ▾":peers.Count==others.Length?"All services ▾":
                        "This service + "+peers.Count+" ▾";
                };
                menu.Items.Add("This service only").Click+=delegate { peers.Clear(); update(); };
                menu.Items.Add("All services").Click+=delegate { peers.UnionWith(others); update(); };
                menu.Items.Add(new ToolStripSeparator());
                menu.Items.Add(new ToolStripMenuItem(service) {Checked=true,Enabled=false});
                foreach(string peer in others) {
                    var item=new ToolStripMenuItem(peer) {Checked=peers.Contains(peer),CheckOnClick=true};
                    item.Click+=delegate { if(item.Checked) peers.Add(peer); else peers.Remove(peer); update(); };
                    menu.Items.Add(item);
                }
                menu.Closed+=delegate { form.BeginInvoke(new Action(menu.Dispose)); };
                menu.Show(scope,new Point(0,scope.Height));
            };
        }
        var list=new Panel {AutoScroll=true};
        list.SetBounds(D(20),D(278+offset),D(634),D(183)); form.Controls.Add(list);
        var add=Command(form,"Add variable…",495,232+offset,159);
        var available=choices.Keys.OrderBy(k=>k).ToList();
        Action fit=delegate {
            int height=Math.Min(4,list.Controls.Count/2)*41;
            list.Visible=height>0;
            list.Height=D(height);
            status.Top=D(283+height+offset);
            review.Top=cancel.Top=D(342+height+offset);
            if(backups!=null) backups.Top=review.Top;
            form.ClientSize=new Size(D(674),D(397+height+offset));
        };
        Action<string> variable=delegate(string key) {
            int y=list.Controls.Count/2*41;
            var title=Caption(key,TextFont,Ink);
            title.SetBounds(0,D(y),D(372),D(29)); list.Controls.Add(title);
            field(list,key,382,y,226,new object[]{null}.Concat(choices.Items(key)).ToArray(),env.Get(key));
            available.Remove(key); add.Enabled=available.Count>0;
            fit();
            list.ScrollControlIntoView(title);
        };
        foreach(string key in env.Keys) variable(key);
        fit();
        list.AutoScrollPosition=Point.Empty;
        add.Click+=delegate {
            var menu=new ContextMenuStrip {Font=TextFont};
            foreach(string key in available) menu.Items.Add(key).Click+=delegate {list.AutoScrollPosition=Point.Empty; variable(key);};
            menu.Closed+=delegate { form.BeginInvoke(new Action(menu.Dispose)); };
            menu.Show(add,new Point(0,add.Height));
        };
        review.Click+=async delegate {
            form.Enabled=false; status.Text="Verifying the saved image and live service…";
            try {
                var environmentPeers=changes.Keys.Any(choices.ContainsKey)?peers.OrderBy(k=>k).ToArray():new string[0];
                var approval=await PopupRead(status,"Verifying image and service for "+name+" · "+service+"…","deploy/preview",new {project=name,service,version=project.Get("version"),values=changes,environmentPeers});
                if(form.IsDisposed) return;
                form.Enabled=true;
                if(await Confirm(form,"Update "+name+(environmentPeers.Length==0?" · "+service:""),"deploy",approval,"")) form.DialogResult=DialogResult.OK;
                else status.Text="No changes submitted.";
            } catch(Exception ex) {
                if(!form.IsDisposed) status.Text=ex is ApiError?ex.Message:"Check History and refresh before retrying.";
            } finally { if(!form.IsDisposed) form.Enabled=true; }
        };
        return form;
    }

    async void ManageStack(string id,Obj node) {
        try {
            var list=await Api("deploy");
            if(IsDisposed) return;
            string service=node.Str("stackService");
            var project=list.Rows("projects").FirstOrDefault(p=>p.Str("name")==node.Str("stack") &&
                "container:"+p.Map("containers").Str(service)==id);
            if(project==null) { footer.Text="No matching managed service. Refresh inventory and check stack ownership."; return; }
            using(var editor=StackSettings(project,service,list.Map("preferences"),list.Map("healthChoices"),list.Items("memoryChoices")))
                if(editor.ShowDialog(this)==DialogResult.OK) Navigate("History");
        } catch(Exception) { if(!IsDisposed) footer.Text="Unable to load saved service settings."; }
    }

    Form DeploymentSheet() {
        int selected=0;
        var form=Sheet("Deploy Compose project",514,topic:"Compose",explain:()=>
            selected==3?"Use From service to load registered settings. Keep only changed fields. Choose Review file to save without a restart or Review recreation to replace supported media services in order.":
            selected==2?"Use non-secret KEY=value lines. Reference each key from Compose or use the .env input. Explicit inputs take priority over profiles and defaults.":
            selected==1?"Override only services named in the base file. Review the merged values before deploying. Use Existing to edit a registered external project.":
            "Paste or open a Compose file. An external project name creates a separate hv- stack. Use Existing to update registered services. Keep credentials out of all tabs.");
        form.ClientSize=new Size(D(720),D(514));
        var tabs=new List<Button>();
        var editors=new List<DraftBox>();
        var useInputs=Command(form,"Use .env",233,458,169);
        var remove=Command(form,"Review removal…",233,458,169);
        remove.Visible=false;
        var insert=Command(form,"Add probe ▾",416,458,150);
        var profile=Command(form,"Profile ▾",416,458,150);
        Obj selectedProfile=null;
        Action<Obj> chooseProfile=row=>{
            selectedProfile=row;
            form.Text="Deploy Compose project"+(row==null?"":"   ·   Profile   "+row.Str("name"));
        };
        const string newHint="Imports create a separate hv- stack. Use local images, named volumes and loopback ports. Keep secrets out.";
        const string existingHint="Choose services from one project. Review file saves them together. Review recreation replaces supported media services in order and interrupts requests.";
        var status=Caption(newHint,TextFont,Hint);
        var managed=Command(form,"Saved stacks",420,16,136);
        var preview=Command(form,"Review deployment",20,458,196); Accent(preview);
        var replace=Command(form,"Review recreation",233,458,184);
        var fromService=Command(form,"From service ▾",420,16,136);
        var services=new ContextMenuStrip {Font=TextFont};
        fromService.ContextMenuStrip=services;
        form.Disposed+=delegate { services.Dispose(); };
        fromService.Click+=delegate { services.Show(fromService,new Point(0,fromService.Height)); };
        Action<int> select=delegate(int index) {
            if(index==3 || selected==3) status.Text=index==3?existingHint:newHint;
            if(status.ForeColor==Amber) status.Text=index==3?existingHint:newHint;
            status.ForeColor=Hint;
            selected=index;
            insert.Visible=index==0;
            profile.Visible=index==1 || index==2;
            managed.Visible=index!=3;
            fromService.Visible=index==3;
            replace.Visible=index==3;
            remove.Visible=index!=3 && remove.Tag!=null;
            preview.Text=index==3?"Review file":"Review deployment";
            form.Text=index==3?"Update existing Compose service":"Deploy Compose project"+(selectedProfile==null?"":"   ·   Profile   "+selectedProfile.Str("name"));
            useInputs.Visible=index==0 && remove.Tag==null;
            for(int i=0;i<tabs.Count;i++) {
                editors[i].Visible=i==index;
                tabs[i].BackColor=i==index?Selection:Paper;
            }
            editors[index].Focus();
        };
        foreach(string label in new[]{"Compose","Override","Inputs (.env)","Existing"}) {
            int index=tabs.Count;
            var tab=Command(form,label,20+index*96+(index==3?12:0),16,index==2?103:91);
            tab.Click+=delegate { select(index); };
            tabs.Add(tab);
            var box=new DraftBox {AccessibleName=label,MaxLength=16384};
            if(!training) box.Check=async text=>{
                if(!form.Enabled || selected!=index) return;
                var old=status.Text;
                try {
                    var issue=await PopupRead(status,"Checking syntax…","deploy/syntax",new {text,kind=index==2?"inputs":index==3?"existing":index==1?"override":"compose"});
                    if(form.IsDisposed || !form.Enabled || selected!=index || box.Text!=text || status.Text!=old) return;
                    if(issue.ContainsKey("error")) {
                        status.ForeColor=Amber;
                        status.Text=(issue.Num("line")>0?"Line "+issue.Str("line")+" · ":"")+issue.Str("error");
                    } else if(status.ForeColor==Amber) {
                        status.ForeColor=Hint;
                        status.Text=index==3?existingHint:newHint;
                    }
                } catch(Exception) { /* Review still validates the complete draft. */ }
            };
            box.SetBounds(D(20),D(63),D(680),D(315));
            editors.Add(box); form.Controls.Add(box);
        }
        foreach(var pair in extra.Concat(mappedEditors).OrderBy(p=>p.Key)) {
            var service=pair.Value as Obj;
            if(!pair.Key.StartsWith("compose/") || service==null) continue;
            var fields=service.Map("fileValues");
            if(fields.Count==0 && !service.ContainsKey("fileRestartPolicy")) continue;
            string[] id=pair.Key.Split('/');
            string header="name: "+Json.Encode(id[1])+"\r\nservices:\r\n";
            string template="  "+Json.Encode(id[2])+":\r\n";
            if(fields.Count>0) template+="    environment:\r\n"+String.Join("",fields.OrderBy(p=>p.Key).Select(
                p=>"      "+p.Key+": "+Json.Encode(p.Value)+"\r\n"));
            else template+="    restart: "+Json.Encode(service.Str("fileRestartPolicy"))+"\r\n";
            if(service.Yes("mappedPolicy")) {
                if(fields.Count>0) template+="    restart: "+Json.Encode(service.Str("fileRestartPolicy"))+"\r\n";
                foreach(var p in service.Map("fileMemory")) template+="    "+p.Key+": "+Json.Encode(p.Value)+"\r\n";
                if(service.Map("fileProbe").Count>0) template+="    healthcheck:\r\n"+String.Join("",service.Map("fileProbe").Select(
                    p=>"      "+p.Key+": "+(p.Key=="retries"?p.Value.ToString():Json.Encode(p.Value))+"\r\n"));
            }
            services.Items.Add(ComposeName(pair.Key)).Click+=delegate {
                var box=editors[3];
                if(box.Text.StartsWith(header.Replace("\r",""),StringComparison.Ordinal) && (service.Yes("mappedPolicy") || id[1]=="homelab-media" || id[1]=="standalone-migration")) {
                    if(box.Lines.Contains("  "+Json.Encode(id[2])+":")) { status.Text="Already included. Edit the existing service entry."; return; }
                    if(box.TextLength+template.Length+2>box.MaxLength) { status.Text="The shared document would exceed 16,384 characters."; return; }
                    box.AppendText((box.Text.EndsWith("\n")?"":"\r\n")+template);
                    status.Text="Keep only changed settings for each service. Choose Review file to check the shared change.";
                    return;
                }
                if(box.TextLength>0 && MessageBox.Show(form,"Replace the existing service draft?",id[2],
                    MessageBoxButtons.YesNo,MessageBoxIcon.Question,MessageBoxDefaultButton.Button2)!=DialogResult.Yes) return;
                box.Text=header+template;
                status.Text="Saved file values. Keep only the settings you want to change. Review file checks the current service and all deployment layers.";
            };
        }
        fromService.Enabled=services.Items.Count>0;
        status.Name="Context"; status.SetBounds(D(20),D(382),D(680),D(62)); form.Controls.Add(status);
        var open=Command(form,"Open file…",564,16,136);
        if(training) {
            const string seed="name: cedar\r\nservices:\r\n  cache:\r\n    image: redis:8\r\n    ports:\r\n      - \"127.0.0.1:6380:6379\"";
            editors[0].Text=seed;
            select(0);
            foreach(var b in new[]{open,managed,insert,profile,fromService,replace,useInputs}) b.Enabled=false;
            foreach(var tab in tabs.Skip(1)) tab.Enabled=false;
            status.Text="Sample data    ·    Port 6380 is already in use. Change the host port to 6381.";
            Action focusHostPort=delegate {
                editors[0].Focus();
                int port=editors[0].Text.IndexOf("6380",StringComparison.Ordinal);
                if(port>=0) editors[0].Select(port,4);
            };
            preview.Click+=delegate {
                if(editors[0].Text.Trim()!=seed.Replace("\r","").Replace("6380","6381")) {
                    tourHint.Text=status.Text="Change only the host port between 127.0.0.1 and 6379 to 6381. Then choose Review deployment.";
                    focusHostPort(); return;
                }
                form.Dispose(); TourAction();
            };
            var leave=Command(form,"Back",584,458,116);
            leave.Click+=delegate { StartLesson(lessonIndex); };
            form.Shown+=delegate { focusHostPort(); };
            return form;
        }
        profile.Click+=async delegate {
            profile.Enabled=false;
            try {
                string text=editors[0].Text,inputs=editors[2].Text;
                var data=await PopupRead(status,"Reading saved profiles…","deploy/profiles",new {text=text,inputs=inputs});
                if(form.IsDisposed || !profile.Visible) return;
                if(editors[0].Text!=text || editors[2].Text!=inputs) { status.Text="Draft changed. Reopen Profile."; return; }
                Action<Obj> pick=row=>{
                    chooseProfile(row);
                    status.Text=row==null?"References use Inputs and explicit defaults.":
                        "Use matching references such as ${TZ}. Inputs take priority. Available keys   ·   "+
                        String.Join(", ",row.Map("effective").Keys);
                };
                var menu=new ContextMenuStrip {Font=TextFont};
                menu.Closed+=delegate { form.BeginInvoke(new Action(menu.Dispose)); };
                menu.Items.Add(new ToolStripMenuItem("No profile",null,delegate {
                    pick(null);
                }) {Checked=selectedProfile==null});
                foreach(var row in data.Rows("profiles")) {
                    string scope=row.Str("project")==""?"Shared":row.Str("project");
                    menu.Items.Add(new ToolStripMenuItem(row.Str("name")+"   ·   "+scope,null,delegate {
                        pick(row);
                    }) {Checked=selectedProfile!=null && selectedProfile.Str("id")==row.Str("id")});
                }
                Action manage=delegate {
                    using(var sheet=ProfileSheet(data.Str("project"),data.Map("values"),null,pick,data.Str("errorInputs"),
                        id=>{ if(selectedProfile.Str("id")==id) pick(null); }))
                        sheet.ShowDialog(form);
                };
                if(menu.Items.Count==1 && selectedProfile==null) { menu.Dispose(); manage(); return; }
                menu.Items.Add(new ToolStripSeparator());
                menu.Items.Add(data.Map("values").Count>0?"Save inputs or manage…":"Manage profiles…",null,delegate { manage(); });
                menu.Show(profile,new Point(0,profile.Height));
            } catch(Exception ex) {
                if(!form.IsDisposed) status.Text=ex is ApiError?ex.Message:"Could not read profiles. Check the collector connection.";
            } finally { if(!form.IsDisposed) profile.Enabled=true; }
        };
        var probes=new ContextMenuStrip {Font=TextFont};
        insert.ContextMenuStrip=probes;
        insert.Click+=delegate { probes.Show(insert,new Point(0,insert.Height)); };
        form.Disposed+=delegate { probes.Dispose(); };
        Action<string[]> insertSetting=args=>{
            var box=editors[0];
            var images=System.Text.RegularExpressions.Regex.Matches(box.Text,@"(?m)^( +)image: +[^\r\n]+");
            var line=images.Cast<System.Text.RegularExpressions.Match>().FirstOrDefault(m=>
                images.Count==1 || (box.SelectionStart>=m.Index && box.SelectionStart<=m.Index+m.Length));
            if(selected!=0 || line==null) {
                status.Text="Place the cursor on the image line in the Compose YAML first.";
                return;
            }
            string indent=line.Groups[1].Value;
            string key=args==null?"env_file":"healthcheck";
            var lines=box.Lines;
            int imageLine=box.GetLineFromCharIndex(line.Index);
            for(int direction=-1;direction<=1;direction+=2) {
                for(int i=imageLine+direction;i>=0 && i<lines.Length;i+=direction) {
                    var text=lines[i];
                    if(String.IsNullOrWhiteSpace(text) || text.TrimStart().StartsWith("#")) continue;
                    if(!text.StartsWith(indent)) break;
                    if(text.StartsWith(indent+key+":")) {
                        status.Text="This service already has "+key+". Edit the existing entry.";
                        return;
                    }
                }
            }
            string lineBreak="\r\n"+indent;
            string addition=lineBreak+"env_file: .env";
            if(args!=null) {
                addition=lineBreak+"healthcheck:"+lineBreak+"  test:";
                if(args[1]=="node") {
                    foreach(string arg in args) addition+=lineBreak+"    - \""+arg+"\"";
                    addition+=lineBreak+"  start_period: 45s";
                } else addition+=" "+Json.Encode(args);
            }
            if(box.TextLength+addition.Length>box.MaxLength) { status.Text="The file would exceed 16,384 characters."; return; }
            box.Select(line.Index+line.Length,0);
            box.SelectedText=addition;
            if(args==null) {
                select(2);
                status.Text="Enter non-secret KEY=value lines here. Explicit environment values take precedence. No host file is read automatically.";
                return;
            }
            box.Focus(); box.ScrollToCaret();
            status.Text="Check that the image includes "+args[1]+" and has no built-in check."+
                (args[1]=="curl" || args[1]=="node"?" Match the port and path to the service inside the container.":"");
        };
        useInputs.Click+=delegate { insertSetting(null); };
        Action<string,string[]> option=(label,args)=>probes.Items.Add(label).Click+=delegate { insertSetting(args); };
        option("HTTP · curl",new[]{"CMD","curl","-q","-fsS","-o","/dev/null","--noproxy","*","http://127.0.0.1:8080/health"});
        option("HTTP · Node.js (Seerr)",new[]{"CMD","node","-e","require('http').get(process.argv[1],r=>process.exit(r.statusCode===200?0:1)).on('error',()=>process.exit(1))","http://127.0.0.1:5055/api/v1/status/appdata"});
        option("Redis · ping",new[]{"CMD","redis-cli","-e","-h","127.0.0.1","ping"});
        option("PostgreSQL · readiness",new[]{"CMD","pg_isready","-h","127.0.0.1"});
        foreach(var editor in editors.Take(3)) editor.TextChanged+=delegate {
            remove.Visible=false; remove.Tag=null; useInputs.Visible=selected==0;
        };
        EventHandler review=null;
        managed.Click+=async delegate {
            managed.Enabled=false;
            try {
                var list=await PopupRead(status,"Reading saved stacks and recovery copies…","deploy");
                if(form.IsDisposed) return;
                var projects=list.Rows("projects").ToArray();
                var copies=list.Rows("volumeBackups").ToArray();
                if(projects.Length==0 && copies.Length==0) status.Text="No saved stacks yet. Open a Compose file or paste one above.";
                var menu=new ContextMenuStrip {Font=TextFont};
                menu.Closed+=delegate { form.BeginInvoke(new Action(menu.Dispose)); };
                foreach(var project in projects) {
                    bool retained=project.Str("status")=="Storage retained";
                    var item=menu.Items.Add(project.Str("name")+(project.ContainsKey("text") && !retained?"":" · "+project.Str("status")));
                    if(project.Str("status")=="Recovery required") {
                        item.Text=project.Str("name")+" · Review recovery…";
                        item.Click+=delegate { review(project,EventArgs.Empty); };
                        continue;
                    }
                    item.Enabled=project.ContainsKey("text");
                    item.Click+=delegate {
                        if(editors.Take(3).Any(e=>e.TextLength>0) && MessageBox.Show(form,"Replace all three editor contents?",project.Str("name"),
                            MessageBoxButtons.YesNo,MessageBoxIcon.Question,MessageBoxDefaultButton.Button2)!=DialogResult.Yes) return;
                        chooseProfile(null);
                        foreach(var box in editors.Take(3)) box.Clear();
                        editors[0].Text=project.Str("text").Replace("\n","\r\n"); select(0);
                        remove.Tag=retained?null:project.Str("name"); remove.Visible=!retained; useInputs.Visible=retained;
                        status.Text=project.Items("retained").Length>0?
                            "Retained storage on record    ·    "+String.Join(", ",project.Items("retained")):
                            "Last saved settings. Review checks current Docker resources and resolves local image tags again.";
                    };
                }
                if(copies.Length>0) {
                    if(projects.Length>0) menu.Items.Add(new ToolStripSeparator());
                    var verify=new ToolStripMenuItem("Verify volume backup");
                    var restoreCopy=new ToolStripMenuItem("Restore as new stack…");
                    foreach(var copy in copies) {
                        string label=copy.Str("project")+" · "+copy.Str("service")+" · Disk "+copy.Str("destinationDisk")+" · "+When(copy.Get("saved"));
                        restoreCopy.DropDownItems.Add(label).Click+=delegate { review(copy,EventArgs.Empty); };
                        verify.DropDownItems.Add(label).Click+=delegate {
                            WorkloadBackup(form,"",true,copy.Str("disk"),project:copy.Str("project"),service:copy.Str("service"));
                        };
                    }
                    menu.Items.Add(verify);
                    menu.Items.Add(restoreCopy);
                }
                if(menu.Items.Count>0) menu.Items.Add(new ToolStripSeparator());
                string guard=list.Str("networkGuard");
                var fix=menu.Items.Add(guard=="Shared only"?"Review Kuma network guard…":"Kuma network guard · "+guard);
                fix.Enabled=guard=="Shared only";
                fix.Click+=async delegate {
                    try {
                        managed.Enabled=false;
                        var approval=await PopupRead(status,"Checking the Kuma network guard…","guard/preview",new Obj());
                        if(!form.IsDisposed && await Confirm(form,"Shared Network Guard","guard",approval,"")) {
                            form.Close(); Navigate("History");
                        }
                    } catch(Exception ex) {
                        if(!form.IsDisposed) status.Text=ex is ApiError?ex.Message:"Check the collector and refresh.";
                    } finally { if(!form.IsDisposed) managed.Enabled=true; }
                };
                menu.Show(managed,new Point(0,managed.Height));
            } catch(Exception) {
                if(!form.IsDisposed) status.Text="Could not load saved stacks. Check the collector connection.";
            } finally { if(!form.IsDisposed) managed.Enabled=true; }
        };
        open.Click+=delegate {
            using(var picker=new OpenFileDialog {Title=tabs[selected].Text,RestoreDirectory=true,
                Filter=selected==2?"Environment files|.env;*.env;.env.*":"Compose files|*.yaml;*.yml;*.json"}) {
                if(picker.ShowDialog(form)!=DialogResult.OK) return;
                try {
                    string value=ReadEnvironmentFile(picker.FileName);
                    if(value.Length>16384 || value.IndexOf('\0')>=0) throw new InvalidDataException();
                    var box=editors[selected];
                    if(box.TextLength>0 && MessageBox.Show(form,"Replace the current editor contents?",tabs[selected].Text,
                        MessageBoxButtons.YesNo,MessageBoxIcon.Question,MessageBoxDefaultButton.Button2)!=DialogResult.Yes) return;
                    if(selected==0) chooseProfile(null);
                    box.Text=value.Replace("\r\n","\n").Replace("\n","\r\n");
                    status.Text=selected==3?existingHint:"Loaded "+picker.SafeFileName+". Changes here leave the original file untouched.";
                } catch(Exception) { status.Text="Choose a readable UTF-8 file with at most 16,384 characters."; }
            }
        };
        var cancel=Command(form,"Cancel",584,458,116); form.CancelButton=cancel; cancel.DialogResult=DialogResult.Cancel;
        review=async delegate(object sender,EventArgs args) {
            form.Enabled=false; status.Text="Checking local images, ownership and Compose configuration…";
            try {
                if(selected==3) {
                    var change=await PopupRead(status,"Checking file ownership and service configuration…","config/preview",new {@override=editors[3].Text,recreate=sender==replace});
                    if(form.IsDisposed) return;
                    form.Enabled=true;
                    if(await Confirm(form,"Existing service · "+change.Map("plan").Str("name"),"config",change,"")) {
                        form.Close(); Navigate("History");
                    } else status.Text="No changes submitted.";
                    return;
                }
                var recovery=sender as Obj;
                bool fromBackup=recovery!=null && recovery.ContainsKey("receipt");
                object request=fromBackup?(object)new {backupReceipt=recovery.Get("receipt")}:recovery!=null?(object)new {recover=recovery.Str("name"),version=recovery.Get("version")}:sender==remove?(object)new {remove=remove.Tag}:
                    new {text=editors[0].Text,@override=editors[1].Text,inputs=editors[2].Text,profileId=selectedProfile.Get("id")};
                var approval=await PopupRead(status,status.Text,"deploy/preview",request);
                if(form.IsDisposed) return;
                form.Enabled=true;
                var plan=approval.Map("plan");
                if(await Confirm(form,(fromBackup?"Restore copy · ":recovery!=null?"Review recovery · ":plan.Str("action")+" ")+plan.Str("name"),"deploy",approval,"")) {
                    form.Close(); Navigate("History");
                } else status.Text="No changes submitted.";
            } catch(Exception ex) {
                if(!form.IsDisposed) status.Text=ex is ApiError?ex.Message:"Unable to verify the result. Check History before retrying.";
            } finally { if(!form.IsDisposed) form.Enabled=true; }
        };
        preview.Click+=review; remove.Click+=review; replace.Click+=review;
        select(0);
        return form;
    }
    Form ComposeSurvey() {
        var sheet=Sheet("Compose · Docker and deployment files",570,topic:"Compose",explain:()=>
            "Compare running containers with their mapped files. A matching file path does not prove the running configuration matches. Check recovery evidence before replacing a service.");
        sheet.ClientSize=new Size(D(882),D(570));
        var title=Caption("Checking running services against the deployment map…",Section,Ink);
        title.SetBounds(D(18),D(7),D(845),D(38));
        var table=ReviewTable("Compose comparisons");
        table.SetBounds(D(18),D(48),D(846),D(383));
        foreach(string label in new[]{"Service","Stack","Model","File order","Draft","Recovery"}) table.Columns.Add(label,label);
        table.Columns[0].FillWeight=164; table.Columns[1].FillWeight=165;
        table.Columns[2].FillWeight=108; table.Columns[3].FillWeight=128; table.Columns[4].FillWeight=83;
        var detail=Caption("",TextFont,Ink);
        detail.SetBounds(D(18),D(435),D(846),D(68)); detail.BackColor=Paper; detail.Padding=new Padding(D(10),0,D(10),0);
        sheet.Controls.AddRange(new Control[]{title,table,detail});
        var check=Command(sheet,"Check impact",18,516,141); Accent(check); check.Enabled=false;
        var recovery=Command(sheet,"Check recovery",169,516,151); recovery.Enabled=false;
        var filter=new ComboBox { AccessibleName="Filter model results",DropDownStyle=ComboBoxStyle.DropDownList,Enabled=false };
        filter.Items.AddRange(new[]{"All services","Differs","Hash only","Unverified","Matches"}); filter.SelectedIndex=0;
        filter.SetBounds(D(347),D(520),D(161),D(30)); sheet.Controls.Add(filter);
        var stamp=Caption("",Small,Hint);
        stamp.SetBounds(D(524),D(516),D(215),D(35)); sheet.Controls.Add(stamp);
        var close=Command(sheet,"Back",746,516,118); sheet.CancelButton=close; close.DialogResult=DialogResult.Cancel;
        Action show=delegate {
            var item=table.CurrentRow==null?null:table.CurrentRow.Tag as Obj;
            check.Enabled=item!=null && item.ContainsKey("draft");
            check.Text=item!=null && item.Yes("readOnly")?"Review":"Check impact";
            if(item==null) return;
            var model=item.Map("model");
            var checks=model.Map("checks");
            var history=model.Map("historical");
            var lines=new List<string>();
            if(model.ContainsKey("reason")) lines.Add(model.Str("reason"));
            if(item.Str("status")=="Hash only")
                lines.Add("Compose hash differs. The other "+(checks.Count-1)+" checks match.");
            else foreach(var group in checks.Where(p=>!true.Equals(p.Value)).GroupBy(p=>p.Value==null))
                lines.Add((group.Key?"Unknown    ·    ":"Differs    ·    ")+String.Join(", ",group.Select(p=>p.Key)));
            if(model.Items("networkChanges").Length>0)
                lines.Insert(0,String.Join(", ",model.Rows("networkChanges").Select(a=>a.Str("side")+"    ·    "+a.Str("network"))));
            else if(model.Items("aliasChanges").Length>0)
                lines.Add("Aliases    ·    "+String.Join(", ",model.Rows("aliasChanges").Select(a=>a.Str("alias")+" ("+a.Str("side")+")")));
            if(history.Count!=0) lines.Insert(Math.Min(lines.Count,1),"Earlier hash match    ·    "+EarlierFields(history));
            if(lines.Count==0) lines.Add("All "+checks.Count+" model checks match.");
            if(model.ContainsKey("memoryDefault")) lines.Add(model.Str("memoryDefault"));
            if(model.ContainsKey("projectInput")) lines.Add(ProjectInputResult(model));
            string status=item.Str("recoveryEvidence");
            if(item.ContainsKey("database")) lines.Add("Archived database    ·    "+item.Str("database")+"    ·    App startup untested");
            else if(status=="Checked") lines.Add("Images and archive checksum match the receipt. Restore untested.");
            else if(status=="Recheck") lines.Add("Check recovery to refresh the receipt, image and archive evidence.");
            detail.Text=String.Join("\r\n",lines.Take(3));
        };
        table.CurrentCellChanged+=delegate { show(); };
        Action applyFilter=delegate {
            var selected=table.CurrentRow;
            table.CurrentCell=null;
            foreach(DataGridViewRow row in table.Rows)
                row.Visible=filter.SelectedIndex==0 || filter.Text==Convert.ToString(row.Cells[2].Value);
            var next=selected!=null && selected.Visible?selected:table.Rows.Cast<DataGridViewRow>().FirstOrDefault(r=>r.Visible);
            if(next!=null) table.CurrentCell=next.Cells[0];
            else detail.Text="No services in this filter.";
            show();
        };
        filter.SelectedIndexChanged+=delegate { applyFilter(); };
        check.Click+=delegate { ComposeReview(sheet,((Obj)table.CurrentRow.Tag).Map("draft")); };
        table.CellDoubleClick+=delegate(object s,DataGridViewCellEventArgs e) { if(e.RowIndex>=0) check.PerformClick(); };
        table.KeyDown+=delegate(object s,KeyEventArgs e) {
            if(e.KeyCode==Keys.Enter) { e.SuppressKeyPress=true; check.PerformClick(); }
        };
        EventHandler compare=async delegate(object sender,EventArgs args) {
            string selected=table.CurrentRow==null?"":((Obj)table.CurrentRow.Tag).Str("target");
            filter.Enabled=recovery.Enabled=false;
            table.Rows.Clear(); detail.Text=stamp.Text="";
            try {
                if(sender==recovery) {
                    title.Text="Checking maintenance receipts, local images and archive checksums…";
                    await PopupRead(title,title.Text,"maintenance",new {run=true});
                    if(sheet.IsDisposed || !sheet.Visible) return;
                }
                title.Text="Comparing Docker with deployment files…";
                var report=await PopupRead(title,title.Text,"compose/survey",new {run=true});
                if(sheet.IsDisposed || !sheet.Visible) return;
                int matched=0,different=0,hashOnly=0,unknown=0;
                foreach(var item in report.Rows("rows")) {
                    var id=item.Str("target").Split('/');
                    string state=item.Str("status","Unverified");
                    if(state=="Hash only") hashOnly++;
                    else if(state=="Differs") different++;
                    else if(state=="Matches") matched++;
                    else unknown++;
                    string order=item.Str("fileChain");
                    int i=table.Rows.Add(ServiceName(id[2]),ServiceName(id[1]),state,
                        order=="Map has additional layers"?"Extra layers":order=="Different file chain"?"Different":
                        order=="No verified deployment map"?"No map":order=="Map inputs unverified"?"Unverified":order,
                        !item.ContainsKey("draft")?"—":item.Yes("readOnly")?"No fields":item.Str("staged","—"),item.Str("recoveryEvidence","Unknown"));
                    table.Rows[i].Tag=item;
                    table.Rows[i].Cells[3].ToolTipText=order;
                    if(item.Str("target")==selected) table.CurrentCell=table[0,i];
                    if(item.Yes("readOnly") && item.ContainsKey("draft"))
                        table.Rows[i].Cells[4].ToolTipText="No preferences to stage. Choose Review to see available file edits.";
                    if(item.Str("recoveryEvidence")=="Checked")
                        table.Rows[i].Cells[5].ToolTipText="Images and archive checksum match the receipt. Restore untested.";
                }
                title.Text=table.RowCount+" services    ·    "+different+" differ    ·    "+hashOnly+" hash only    ·    "+unknown+" unverified    ·    "+matched+" match"+
                    (report.Num("unidentified")>0?"    ·    "+report.Str("unidentified")+" outside review":"");
                stamp.Text="Checked "+When(report.Get("checked"));
                recovery.Text=report.Get("maintenanceChecked")==null?"Check recovery":"Recheck recovery";
                recovery.AccessibleDescription=report.Get("maintenanceChecked")==null?"Refresh the recovery evidence":
                    "Recovery evidence checked "+When(report.Get("maintenanceChecked"));
                if(table.Rows.Count==0) detail.Text="No running services with an identifiable Compose project and service.";
                else { filter.Enabled=true; applyFilter(); table.Focus(); }
            } catch(Exception ex) {
                if(sheet.IsDisposed || !sheet.Visible) return;
                title.Text="Review unavailable"; detail.Text=ex is ApiError?ex.Message:"Check Docker and retry.";
            } finally { if(!sheet.IsDisposed) recovery.Enabled=true; }
        };
        sheet.Shown+=compare;
        recovery.Click+=compare;
        return sheet;
    }
    void SaveReview(Form sheet,Button save,Obj report,bool template) {
        string name=report.Str("target").Substring(8).Replace('/','.')+"."+DateTime.Now.ToString("yyyyMMdd-HHmmss");
        bool aliases=!template && report.Get("aliasDraft")!=null;
        string ext=template?".env.example":aliases?".aliases.review.json":".review.json";
        string caption=template?"Current Docker preferences":aliases?"Network aliases for owner review":"Compose draft for owner review";
        bool probe=!template && report.Get("probeDraft")!=null;
        if(probe) { ext=".healthcheck.review.json"; caption="HTTP health check for owner review"; }
        bool image=probe && report.Get("imageProbe")!=null;
        if(image) { ext=".healthcheck.Dockerfile"; caption="AWAC relay Dockerfile fragment"; }
        if(SaveEnvironmentFile(sheet,name,ext,caption,report.Str(template?"template":image?"imageProbe":probe?"probeDraft":aliases?"aliasDraft":"override"))) {
            save.Text="Saved"; save.Enabled=false;
        }
    }
    bool SaveEnvironmentFile(Form sheet,string name,string ext,string caption,string text) {
        using(var dialog=new SaveFileDialog {FileName=name+ext,AddExtension=false,
            Title="Save a new file · "+caption,Filter=caption+"|*"+Path.GetExtension(ext),RestoreDirectory=true}) {
            if(dialog.ShowDialog(sheet)!=DialogResult.OK) return false;
            try {
                string path=dialog.FileName;
                if(!path.EndsWith(ext,StringComparison.OrdinalIgnoreCase)) path+=ext;
                using(var file=new FileStream(path,FileMode.CreateNew,FileAccess.Write))
                using(var writer=new StreamWriter(file,new UTF8Encoding(false))) writer.Write(text);
                return true;
            } catch(Exception) {
                MessageBox.Show(sheet,"Choose a new filename in a writable folder.","Could not save file");
                return false;
            }
        }
    }
    static string ProjectInputResult(Obj model) {
        switch(model.Str("projectInput")) {
            case "Reproduced": return "The project .env reproduced the running Compose hash.";
            case "Different": return "The project .env produced a different Compose hash.";
            default: return "Could not verify the Compose hash with the project .env.";
        }
    }
    async Task CheckPocketSave(Form sheet,Table summary,Obj report,Button volume,Button recheck,Button copy,Button write) {
        volume.Enabled=recheck.Enabled=copy.Enabled=write.Enabled=false;
        volume.Tag=null;
        volume.Text="Save data ▾";
        var context=sheet.Controls["Context"];
        var evidence=summary.Rows.Cast<DataGridViewRow>().First(r=>Convert.ToString(r.Cells[0].Value)=="Save data").Cells[1];
        var coverage=summary.Rows.Cast<DataGridViewRow>().First(r=>Convert.ToString(r.Cells[0].Value)=="Backup coverage").Cells[1];
        coverage.Value="Checking latest verified copy…";
        coverage.Style.ForeColor=Ink;
        evidence.Value="Named volume    ·    Restore unverified";
        context.Text="Checking databases and starting an offline copy in memory…";
        try {
            var result=await PopupRead(context,context.Text,"compose/check-save",new {uid=report.Str("uid")});
            if(sheet.IsDisposed) return;
            string detail=result.Str("status")=="Passed"
                ?result.Str("files")+" files verified    ·    "+Capacity(result.Get("bytes"))+"    ·    "+result.Str("databases")+" databases passed"
                :result.Str("status")+"    ·    Check for active writes and retry.";
            var backup=result.Map("backup");
            string state=backup.Str("status","Unverified");
            bool update=state=="Save differs" || state=="Image differs" || state=="Scripts differ";
            if(update) { volume.Tag=backup.Str("disk"); volume.Text="Backups ▾"; }
            coverage.Value=(state=="Matches"?(backup.Yes("indexChanged")?"Save matches apart from SQLite index":"Save matches"):state=="Save differs"?
                (backup.Yes("scriptsMatch")?"Live save differs":"Save and scripts differ"):state)+
                (backup.ContainsKey("saved")?"    ·    "+When(backup.Get("saved")):"")+
                (backup.Str("checksum")=="Passed"?"    ·    Checksum passed":"");
            if(state!="Matches") coverage.Style.ForeColor=Amber;
            context.Text=update?"Live data differs. Choose Backups → Update copy.":detail;
            evidence.Value=(result.Str("startup")=="Passed"?"Offline startup passed":"Startup unverified")+"    ·    "+
                When(result.Get("checked"))+(update?"    ·    "+detail:"");
        } catch(Exception ex) {
            if(!sheet.IsDisposed) {
                coverage.Value="Unverified";
                context.Text=ex is ApiError?ex.Message:"Save volume check unavailable.";
            }
        } finally {
            if(!sheet.IsDisposed) volume.Enabled=recheck.Enabled=copy.Enabled=write.Enabled=true;
        }
    }
    async void WorkloadBackup(Form sheet,string uid,bool check,string disk="",Action saved=null,string project="",string service="") {
        bool stack=project!="";
        var context=sheet.Controls["Context"];
        string original=context.Text;
        sheet.Enabled=false;
        try {
            if(disk=="") {
                context.Text="Checking recovery disks…";
                var disks=(await PopupRead(context,context.Text,"backups",new {action="disks"})).Rows("disks")
                    .Where(d=>d.Get("dockerDisk")!=null && d.Str("disk")!=d.Str("dockerDisk") && Directory.Exists(d.Str("folder"))).ToArray();
                if(sheet.IsDisposed) return;
                if(disks.Length==0) { context.Text="Create a visualizer recovery copy on a separate disk in Backups first."; return; }
                if(disks.Length>1) {
                    sheet.Enabled=true;
                    context.Text=original;
                    var menu=new ContextMenuStrip {Font=TextFont};
                    foreach(var d in disks) menu.Items.Add(d.Str("drive")+"   Disk "+d.Str("disk"),null,
                        delegate { WorkloadBackup(sheet,uid,check,d.Str("id"),saved,project,service); });
                    menu.Closed+=delegate { BeginInvoke(new Action(menu.Dispose)); };
                    menu.Show(Cursor.Position);
                    return;
                }
                disk=disks[0].Str("id");
            }
            string route=stack?"deploy/backup":"compose/save-backup";
            context.Text=stack?(check?"Restoring the saved files offline…":"Checking the service and its volumes…"):check?"Checking offline startup and Docker health…":"Checking the live save and estimating backup size…";
            var result=await PopupRead(context,context.Text,route,stack?(object)new {action=check?"check":"plan",disk,project,service}:new {action=check?"check":"plan",disk,uid});
            if(sheet.IsDisposed) return;
            if(!check) {
                sheet.Enabled=true;
                using(var review=RecoveryCopySheet(result)) {
                    if(review.ShowDialog(sheet)!=DialogResult.OK) { context.Text=original; return; }
                }
                sheet.Enabled=false;
                context.Text=stack?"Encrypting and checking restored files…":"Encrypting and verifying offline startup…";
                result=await PopupRead(context,context.Text,route,new {action="store",disk,plan=result.Map("plan"),fingerprint=result.Str("fingerprint")});
                if(sheet.IsDisposed) return;
                if(result.Str("outcome")!="Verified") { context.Text="Recovery required. Check History and the recovery folder."; return; }
            }
            if(!check && saved!=null) saved();
            context.Text=stack?"Files restored · "+(result.Str("startup")=="Redis passed"?"Redis started offline":result.Str("startup")=="PostgreSQL passed"?"PostgreSQL query passed offline":result.Str("startup")=="Seerr passed"?"Seerr database and startup passed":"Startup untested")+" · "+result.Str("name"):check?"Offline startup: "+result.Str("startup")+"   ·   Docker probe: "+result.Str("dockerProbe"):
                "Offline restore passed   ·   "+result.Str("name");
            if(result.Get("rehearsalSeconds")!=null) context.Text="Trial "+result.Num("rehearsalSeconds").ToString("0.##")+" s    ·    "+
                (check && result.Get("savedAt")!=null?"Saved "+When(result.Get("savedAt"))+"    ·    ":"")+context.Text;
        } catch(Exception ex) {
            if(!sheet.IsDisposed) context.Text=ex is ApiError?ex.Message:"Check History and the recovery disk before retrying.";
        } finally { if(!sheet.IsDisposed) sheet.Enabled=true; }
    }
    void InspectOverride(Entry owner) {
        ComposeReview(this,new Obj{{"target",owner.record.Str("reviewTarget")},{"uid",owner.id},{"inspect",true}});
    }
    void ComposeReview(Form parent,Obj draft) {
        using(var sheet=ComposeReviewSheet(draft)) sheet.ShowDialog(parent);
    }
    Form AliasClientDetails(Obj client) {
        string id=client.Str("uid"),source=owners.Str(id);
        var node=nodes.Map(id);
        bool current=node.Str("kind")==client.Str("kind") && node.Str("name")==client.Str("name") && Fresh(source);
        var f=Details("Possible client",ComponentName(client),source+"    ·    "+When(Sources.Map(source).Get("observed")),
            current?Sentence(State(id)):"Unavailable");
        var summary=DetailPage(f,"Summary");
        Fact(summary,"Via",client.Str("via"));
        if(current) {
            ComponentSummary(summary,id,node);
            ComponentActivity(f,id);
        } else Fact(summary,"Status","Refresh the dashboard and check impact again.");
        return f;
    }
    Form ComposeReviewSheet(Obj draft) {
        var sheet=Details("Compose impact",ComposeName(draft.Str("target")),"Comparing Docker and the deployment map…","","Compose");
        var summary=DetailPage(sheet,"Summary");
        var prefs=draft.Yes("inspect")?null:DetailPage(sheet,"Preferences","Key","Docker","Mapped","Proposed");
        var links=DetailPage(sheet,"Services","Relation","Service","Evidence","State");
        links.Columns[0].FillWeight=80; links.Columns[1].FillWeight=126;
        Action<DataGridViewCell> inspect=delegate(DataGridViewCell cell) {
            if(cell==null || !(cell.Tag is Obj)) return;
            using(var details=AliasClientDetails((Obj)cell.Tag)) details.ShowDialog(sheet);
        };
        links.CellContentClick+=delegate(object s,DataGridViewCellEventArgs e) {
            if(e.RowIndex>=0 && e.ColumnIndex==1) inspect(links[1,e.RowIndex]);
        };
        links.KeyDown+=delegate(object s,KeyEventArgs e) {
            if(e.KeyCode==Keys.Enter && links.CurrentRow!=null && links.CurrentRow.Cells[1].Tag is Obj) {
                e.SuppressKeyPress=true;
                inspect(links.CurrentRow.Cells[1]);
            }
        };
        var results=DetailPage(sheet,"Checks","Field","Result");
        var files=DetailPage(sheet,"Files","Order","Docker","Deployment map");
        files.Columns[0].FillWeight=24;
        var owner=DetailPage(sheet,"Deployment");
        var copy=Command(sheet,"Copy review",22,463,123); copy.Enabled=false; copy.BringToFront();
        var template=Command(sheet,"Docker template",155,463,154); template.Enabled=false; template.BringToFront();
        template.Visible=!draft.Yes("inspect");
        var volume=Command(sheet,"Save data ▾",155,463,154); volume.Visible=false; volume.BringToFront();
        var save=Command(sheet,"Export draft",319,463,135); save.Visible=false; save.BringToFront();
        var write=Command(sheet,"Save file…",468,463,116); write.Visible=false; write.BringToFront();
        var recheck=Command(sheet,"Recheck",464,463,112); recheck.Enabled=false; recheck.BringToFront();
        recheck.AccessibleName="Refresh maintenance and compare Docker again";
        Obj report=null;
        EventHandler refresh=async delegate(object sender,EventArgs args) {
            recheck.Enabled=copy.Enabled=template.Enabled=save.Visible=volume.Visible=write.Visible=false;
            volume.Text="Save data ▾"; volume.Tag=null;
            copy.Text="Copy review";
            foreach(var table in sheet.Controls.OfType<Table>()) table.Rows.Clear();
            try {
                if(sender==recheck) {
                    sheet.Controls["Context"].Text="Refreshing maintenance evidence and checking the deployment map…";
                    await PopupRead(sheet.Controls["Context"],sheet.Controls["Context"].Text,"maintenance",new {run=true});
                    if(sheet.IsDisposed || !sheet.Visible) return;
                }
                report=await PopupRead(sheet.Controls["Context"],"Comparing saved configuration with Docker…","compose/review",draft);
                if(sheet.IsDisposed || !sheet.Visible) return;
                var model=report.Map("model");
                var checks=model.Map("checks");
                var appConfig=report.Map("applicationConfig");
                var history=model.Map("historical");
                var last=report.Map("maintenance");
                var storage=model.Map("backupStorage");
                string health=report.Str("health")=="Unknown"?"No health check":Sentence(report.Str("health"));
                sheet.Controls["Context"].Text="Docker    ·    "+health+"    ·    Checked "+When(report.Get("checked"));
                sheet.Controls["State"].Text="Deployment blocked"; sheet.Controls["State"].ForeColor=Amber;
                Action<string,string> show=(label,value)=>Fact(summary,label,value);
                if(model.ContainsKey("probeCheck")) {
                    show("Probe test",model.Str("probeCheck")+"    ·    "+
                        (model.Yes("relayHashReproduced")?"Gateway model list":"PocketRisu home page"));
                    if(report.Get("probeDraft")!=null) show("HTTP probe",report.Yes("probeEditable")?
                        "Save the check now. It runs every 60 s after recreation.":model.Yes("relayHashReproduced")?
                        "Export the Dockerfile fragment for AWAC’s next relay image.":"Export for owner review. Requires recreation.");
                }
                if(model.Yes("probeSaved")) {
                    show("HTTP probe","Saved · Requires container replacement");
                    if(report.ContainsKey("savedReceipt")) sheet.Controls["State"].Text="Probe saved";
                }
                if(storage.Count>0) {
                    if(report.Str("health")!="Unknown") {
                        sheet.Controls["State"].Text="Probe · "+health;
                        sheet.Controls["Context"].Text="Docker    ·    Checked "+When(report.Get("checked"));
                        if(report.Str("health")=="healthy") sheet.Controls["State"].ForeColor=Sea;
                    }
                    show("Backup coverage","Select Save data → Check live copy");
                }
                if(!report.Yes("readOnly") && model.Get("changed")!=null) {
                    var changed=model.Items("changed");
                    show("Draft",changed.Length==0?"No changes to mapped preferences":"Changes "+Val(changed)+" for this service only");
                }
                if(model.ContainsKey("reason")) show("Comparison",model.Str("reason"));
                if(model.Map("runtimeHistory").Count>0)
                    show("Docker creation","Earlier memory settings reproduce the hash using Docker's file list. Current limits match.");
                if(history.Count>0 && report.Str("fileChain")=="External override")
                    show("Creation hash","Earlier name and network settings reproduce the Docker hash. The original override remains unchecked.");
                if(model.ContainsKey("memoryDefault")) show("Memory limits",model.Str("memoryDefault"));
                if(model.ContainsKey("projectInput")) show("Project input",ProjectInputResult(model));
                if(appConfig.Count>0) {
                    if(!prefs.Columns.Contains("PhotoPrism")) prefs.Columns.Add("PhotoPrism","PhotoPrism");
                    show("PhotoPrism config",appConfig.Str("status")=="Matches"?"Matches Docker for the checked fields.":
                        appConfig.Str("status")+"    ·    Review Preferences before changing Docker.");
                    if(report.Map("values").Keys.Any(k=>k.StartsWith("PHOTOPRISM_")))
                        show("After recreation","Check options.yml for overrides and verify the app configuration again.");
                }
                if(checks.Count>0) {
                    var failed=checks.Where(p=>false.Equals(p.Value)).Select(p=>p.Key);
                    show("Differences",failed.Any()?String.Join(", ",failed):"None in verified checks");
                    foreach(var group in model.Rows("networkChanges").GroupBy(p=>p.Str("side")))
                        show("Network · "+group.Key,String.Join(", ",group.Select(p=>p.Str("network"))));
                    foreach(var group in model.Map("portChanges").GroupBy(p=>p.Value))
                        show(group.Key.ToString(),String.Join(", ",group.Select(p=>p.Key)));
                    foreach(var alias in model.Rows("aliasChanges")) {
                        show(alias.Str("side"),alias.Str("alias")+" on "+alias.Str("network"));
                        if(alias.Str("side")=="Docker only") show("Possible clients",
                            "Proxy routes  "+alias.Str("proxyRoutes","unknown")+"    ·    Kuma monitors  "+alias.Str("monitors","unknown")+
                            (alias.Items("clients").Length>0?"    ·    See Services":""));
                        foreach(var client in alias.Rows("clients")) {
                            int index=links.Rows.Add(client.Str("kind")=="proxy"?"Proxy route":"Kuma monitor",null,
                                "Via "+client.Str("via"),Sentence(client.Str("state")));
                            links.Rows[index].Cells[1]=new DataGridViewLinkCell { Value=ComponentName(client),Tag=client,
                                LinkColor=Blue,ActiveLinkColor=Sea,TrackVisitedState=false,ToolTipText="Inspect in HLV" };
                        }
                        if(alias.Num("omitted")>0) links.Rows.Add("More clients",alias.Str("omitted")+" omitted",alias.Str("alias"),"—");
                    }
                    if(report.Get("aliasDraft")!=null) show("Alias draft","Compose verified only the listed alias additions.");
                    if(storage.Count>0) {
                        show("Server backups",storage.Str("storage")=="Unknown"?"Folder unverified":
                            storage.Str("archives")+" found    ·    "+(storage.Str("storage")=="Container only"?
                            "Folder removed on recreation":"Mounted folder"));
                        show("Save data",(storage.Yes("saveVolume")?"Named volume":"Volume unverified")+"    ·    Live copy unchecked");
                        volume.Visible=draft.Yes("inspect") && storage.Yes("saveVolume") && checks.Yes("Mounted scripts");
                        if(storage.Num("temporary")>0) show("Temporary files","Check for an active backup before restarting.");
                    }
                    if(checks.ContainsKey("Mounted scripts")) show("Mounted scripts",checks.Yes("Mounted scripts")?
                        "Both match Windows":
                        "Blocked until both scripts match their Windows files.");
                    show("Unverified",String.Join(", ",checks.Where(p=>p.Value==null).Select(p=>p.Key)));
                }
                show("File order",report.Str("fileChain"));
                var related=report.Rows("links").ToArray();
                foreach(var link in related) {
                    string basis=link.Get("mapped")==null?"Docker label":!link.Yes("mapped")?"Docker only":
                        !link.Yes("docker")?"Map only":"Docker + map";
                    string state=link.Num("instances")==0?"Not observed":link.Num("instances")>1?
                        link.Str("instances")+" instances":link.Str("state")=="running" && link.Str("health")!="Unknown"?
                        Sentence(link.Str("health")):Sentence(link.Str("state"));
                    int i=links.Rows.Add(link.Str("relation")=="requires"?"Needs":"Used by",ServiceName(link.Str("service")),basis,state);
                    if(basis.EndsWith("only")) links.Rows[i].Cells[2].Style.ForeColor=Amber;
                }
                string coverage=report.Get("links")==null?"Labels unavailable":!report.Yes("linksCompared")?"Map unverified":"";
                if(links.Rows.Count==0) links.Rows.Add("Compose",report.Get("links")==null?"Unknown":"None declared",coverage==""?"Docker + map":coverage,"—");
                show("Compose links",report.Get("links")==null?coverage:related.Length==0?
                    (coverage==""?"None declared. Applications may still depend on this service.":"None in Docker labels. "+coverage+"."):
                    "Needs "+related.Count(n=>n.Str("relation")=="requires")+"    ·    Used by "+
                    related.Count(n=>n.Str("relation")=="usedBy")+(coverage==""?"":"    ·    "+coverage));
                string recovery=report.Str("recoveryEvidence");
                Fact(summary,"Recovery",last.Count==0?"Use Recheck for current maintenance and recovery evidence.":
                    last.ContainsKey("database")?ArchiveTime(last.Get("started"))+" update    ·    "+recovery+"    ·    App startup untested":
                    recovery=="Checked"?"Images and archive checksum match the receipt. Restore untested.":
                    recovery=="No receipt"?"No update receipt for this container and policy.":
                    recovery+"    ·    See Deployment for receipt and image checks.",Table.ValueColor("Recovery",recovery));
                if(last.ContainsKey("database")) show("Archived database",last.Str("database"));
                show("Next step","Review file order and recovery with the stack owner before any recreation.");
                foreach(var p in report.Map("observed")) {
                    string mapped=model.Map("mapped").Str(p.Key,"Unknown");
                    if(model.Map("inherited").ContainsKey(p.Key)) mapped="Image · "+model.Map("inherited").Str(p.Key);
                    int i=prefs.Rows.Add(LabelFor(p.Key),p.Value,mapped,report.Map("values").Str(p.Key,mapped));
                    prefs.Rows[i].Cells[0].ToolTipText=p.Key;
                    if(appConfig.Count>0) {
                        var cell=prefs.Rows[i].Cells[4];
                        cell.Value=appConfig.Map("values").Str(p.Key,appConfig.Items("unknown").Contains(p.Key)?"Unknown":"—");
                        if(appConfig.Items("differences").Contains(p.Key)) cell.Style.ForeColor=Amber;
                    }
                    if(model.Items("changed").Contains(p.Key)) prefs.Rows[i].Cells[3].Style.ForeColor=Amber;
                }
                if(checks.Count>0) {
                    foreach(var p in checks.OrderBy(p=>true.Equals(p.Value))) {
                        int i=results.Rows.Add(p.Key,p.Value==null?"Unknown":true.Equals(p.Value)?"Matches":"Differs");
                        if(!true.Equals(p.Value)) results.Rows[i].Cells[1].Style.ForeColor=Amber;
                    }
                } else results.Rows.Add("Model comparison","Unavailable");
                var live=report.Items("files"); var mappedFiles=report.Items("mappedFiles");
                for(int i=0;i<Math.Max(live.Length,mappedFiles.Length);i++) {
                    string actual=Convert.ToString(live.ElementAtOrDefault(i)??"—");
                    string mapped=Convert.ToString(mappedFiles.ElementAtOrDefault(i)??"—");
                    bool differs=!String.Equals(actual,mapped,StringComparison.OrdinalIgnoreCase);
                    int index=files.Rows.Add(i+1,Path.GetFileName(actual),Path.GetFileName(mapped));
                    var cells=files.Rows[index].Cells;
                    cells[1].ToolTipText=actual;
                    cells[2].ToolTipText=mapped;
                    if(differs) {
                        cells[2].Style.ForeColor=Amber;
                        if(String.Equals(cells[1].Value,cells[2].Value)) cells[2].Value+=" · Other folder";
                    }
                }
                Fact(owner,"Target",report.Str("target"));
                Fact(owner,"Policy",UpdatePolicy(report.Str("policy"))+"    ·    "+report.Str("baseline"));
                if(history.Count>0) Fact(owner,"Earlier hash match",EarlierFields(history));
                Fact(owner,"Earlier snapshot",history.Str("snapshot"));
                Fact(owner,"Maintenance",last.Count==0?"No recent review":When(last.Get("checked"))+"    ·    "+last.Str("busy")+
                    (last.Num("busy")==1?" busy task observed":" busy tasks observed"));
                if(last.Count>0) {
                    Fact(owner,"Task coverage",last.Get("windows")==null?(last.Get("broker")==null?"Unavailable":"Broker scan only"):
                        last.Get("broker")==null?"Windows scan only":"Windows and broker scans");
                    if(last.Items("markers").Length>0) Fact(owner,"Marker files",Val(last.Get("markers"))+". File presence alone cannot confirm a lock.");
                    if(last.Items("unknownMarkers").Length>0) Fact(owner,"Markers unknown",Val(last.Get("unknownMarkers")));
                    ReceiptEvidence((key,value)=>Fact(owner,key,value),last,report.Str("recoveryEvidence")!="Unknown");
                }
                foreach(string reason in report.Items("restrictions")) Fact(owner,"Restriction",reason);
                int step=0;
                foreach(string instruction in report.Items("steps")) Fact(owner,"Step "+(++step),instruction);
                foreach(var table in sheet.Controls.OfType<Table>()) table.ClearSelection();
                copy.Enabled=true; template.Enabled=report.Get("template")!=null;
                save.Text=report.Get("probeDraft")!=null?"Export probe":report.Get("aliasDraft")!=null?"Export aliases":"Export draft";
                save.Enabled=true; save.Visible=report.Get("override")!=null || report.Get("aliasDraft")!=null || report.Get("probeDraft")!=null;
                if(model.Yes("probeSaved") && report.ContainsKey("savedReceipt")) {
                    recheck.SetBounds(D(319),D(463),D(100),D(35));
                    write.Text="Deploy probe…"; write.Left=D(428); write.Width=D(146); write.Visible=true; Accent(write);
                } else if(report.Yes("probeEditable") || report.ContainsKey("aliasKey") || report.ContainsKey("networkKey")) {
                    copy.Text="Copy"; copy.Width=D(72);
                    volume.Left=template.Left=D(102); volume.Width=template.Width=D(124);
                    template.Text="Template";
                    save.Text="Export"; save.Left=D(234); save.Width=D(88);
                    recheck.Left=D(330); recheck.Width=D(104);
                    write.Text=report.ContainsKey("networkKey")?"Review file…":report.ContainsKey("aliasKey")?"Save alias…":"Save probe…"; write.Left=D(442); write.Width=D(132); write.Visible=true; Accent(write);
                } else if(report.Yes("fileEditable")) {
                    copy.Text="Copy"; copy.Width=D(74);
                    template.Text="Template"; template.Left=D(104); template.Width=D(100);
                    save.Text="Export"; save.Left=D(212); save.Width=D(92);
                    recheck.Left=D(312); recheck.Width=D(112);
                    write.Left=D(432); write.Width=D(146); write.Visible=true; Accent(write);
                }
            } catch(Exception ex) {
                if(sheet.IsDisposed || !sheet.Visible) return;
                sheet.Controls["Context"].Text=ex is ApiError?ex.Message:"Comparison unavailable. Refresh the service and retry.";
                sheet.Controls["State"].Text="Unavailable";
            } finally {
                if(!sheet.IsDisposed) recheck.Enabled=true;
            }
        };
        sheet.Shown+=refresh; recheck.Click+=refresh;
        volume.Click+=delegate {
            var menu=new ContextMenuStrip {Font=TextFont};
            Action saved=delegate {
                volume.Tag=null; volume.Text="Save data ▾";
                var cell=summary.Rows.Cast<DataGridViewRow>().First(r=>Convert.ToString(r.Cells[0].Value)=="Backup coverage").Cells[1];
                cell.Value="Copy verified. Check live copy to compare again."; cell.Style.ForeColor=Ink;
            };
            if(volume.Tag is string) menu.Items.Add("Update copy…").Click+=delegate {
                WorkloadBackup(sheet,report.Str("uid"),false,(string)volume.Tag,saved);
            };
            menu.Items.Add("Check live copy").Click+=async delegate {
                await CheckPocketSave(sheet,summary,report,volume,recheck,copy,write);
            };
            menu.Items.Add("Back up to disk…").Click+=delegate { WorkloadBackup(sheet,report.Str("uid"),false,"",saved); };
            menu.Items.Add("Verify saved backup…").Click+=delegate { WorkloadBackup(sheet,report.Str("uid"),true); };
            menu.Closed+=delegate { BeginInvoke(new Action(menu.Dispose)); };
            menu.Show(volume,0,volume.Height);
        };
        copy.Click+=delegate {
            var text=new StringBuilder(report.Str("target")).Append("    ").AppendLine(When(report.Get("checked")));
            foreach(var table in sheet.Controls.OfType<Table>().OrderBy(t=>t.TabIndex)) {
                text.AppendLine().AppendLine(table.AccessibleName);
                if(table.ColumnHeadersVisible) text.AppendLine(String.Join("\t",table.Columns.Cast<DataGridViewColumn>().Select(c=>c.HeaderText)));
                foreach(DataGridViewRow row in table.Rows)
                    text.AppendLine(String.Join("\t",row.Cells.Cast<DataGridViewCell>().Select(c=>Convert.ToString(c.Value))));
            }
            try { Clipboard.SetText(text.ToString()); copy.Text="Copied"; }
            catch(System.Runtime.InteropServices.ExternalException) { copy.Text="Try again"; }
        };
        template.Click+=delegate { SaveReview(sheet,template,report,true); };
        save.Click+=delegate { SaveReview(sheet,save,report,false); };
        write.Click+=async delegate {
            sheet.Enabled=false;
            try {
                object request=draft;
                if(report.ContainsKey("networkKey")) request=new {target=report.Str("target"),version=report.Get("version"),
                    source=report.Str("source"),values=new Obj{{report.Str("networkKey"),"Omitted"}}};
                else if(report.ContainsKey("aliasKey")) request=new {target=report.Str("target"),version=report.Get("version"),
                    source=report.Str("source"),values=new Obj{{report.Str("aliasKey"),"Included"}}};
                else if(report.Map("model").Yes("probeSaved") && report.ContainsKey("savedReceipt"))
                    request=new {target=report.Str("target"),savedReceipt=report.Get("savedReceipt"),recreate=true,values=new {httpProbe="Enabled"}};
                else if(report.Yes("probeEditable")) request=new {target=report.Str("target"),version=report.Get("version"),
                    source=report.Str("source"),values=new {httpProbe="Enabled"}};
                var approval=await PopupRead(sheet.Controls["Context"],"Checking Compose changes for "+report.Str("target")+"…","config/preview",request);
                if(sheet.IsDisposed) return;
                sheet.Enabled=true;
                if(await Confirm(sheet,(approval.Map("plan").ContainsKey("recreate")?"Deploy saved probe · ":"Save Compose file · ")+approval.Map("plan").Str("name"),"config",approval,"")) {
                    sheet.Close();
                    Reload(true);
                }
            } catch(Exception ex) {
                if(!sheet.IsDisposed) sheet.Controls["Context"].Text=ex is ApiError?ex.Message:"Check History before retrying.";
            } finally { if(!sheet.IsDisposed) sheet.Enabled=true; }
        };
        return sheet;
    }
    static void TrackingDiff(Table table,Obj item) {
        var change=item.Map("tracking");
        var before=change.Map("before"); var after=change.Map("after");
        string target=item.Str("target");
        Func<Obj,string,string> value=(fields,key)=>{
            if(!fields.ContainsKey(key)) return "Not tracked";
            object v=fields[key];
            if(target=="media/jellyfin" || target=="media/jellyfin/resume" || target=="media/jellyfin/library") return JellyfinValue(key,v);
            if(target=="user/PATH") return fields.Map(key).Str("count")+" entries";
            if(target.StartsWith("user/") || target.StartsWith("machine/")) return WindowsValue(v,target.Split('/')[1]);
            return LimitValue(key,v);
        };
        if(change.ContainsKey("recoveryReceipt"))
            table.Rows.Add("Receipt "+change.Str("recoveryReceipt"),"Recovery required","Adopt observed");
        if(change.Yes("sourceChanged")) table.Rows.Add("Tracked source","Previous",after.Count==0?"Not tracked":"Current");
        foreach(string key in before.Keys.Union(after.Keys)) {
            if(before.ContainsKey(key) && after.ContainsKey(key) && Object.Equals(before[key],after[key]) &&
               !change.Yes("sourceChanged") && !change.ContainsKey("recoveryReceipt")) continue;
            table.Rows.Add(key=="enabled"?"Start at sign-in":LabelFor(key),value(before,key),value(after,key));
        }
    }
    static string HistoryLabel(string key) {
        switch(key) {
            case "samples":return "Resource samples";
            case "hardware":return "Host hardware samples";
            case "containerIo":return "Container I/O samples";
            case "heartbeats":return "Monitor heartbeats";
            case "hourly":return "Hourly summaries";
            case "incidents":return "Closed incidents";
            case "events":return "Inventory events";
            case "changes":return "Recent changes";
            default:return key;
        }
    }
    Form ApprovalSheet(string caption,string route,Obj approval,string impact,string folder=null) {
        var plan=approval.Map("plan");
        if(route=="settings" && plan.Map("values").Num("networkMinutes")!=plan.Map("before").Num("networkMinutes"))
            impact="Network inventory runs on the first scan after the gap. Zero checks every scan. Cached listeners are not matched to new processes or Docker ports.";
        object before=plan.Get("before"), after=plan.Get("after")??plan.Get("values");
        bool tracking=plan.Map("tracking").Count>0;
        bool stop=tracking && plan.Str("action")=="external";
        bool connection=plan.Str("scope")=="connection";
        string heading=connection?AppName(caption)+" connection":caption;
        bool userGroup=route=="windows" && plan.ContainsKey("changes");
        bool mediaGroup=route=="media" && plan.ContainsKey("changes");
        bool latencyGroup=route=="latency" && plan.ContainsKey("changes");
        bool watchGroup=route=="watch" && plan.ContainsKey("changes");
        bool ramGroup=route=="ram" && plan.ContainsKey("changes");
        bool reconcile=(route=="config" || route=="deploy") && plan.Str("action")=="reconcile";
        string target=plan.Str("target",plan.Items("changes").Length+(userGroup?" user preferences":mediaGroup?" media apps":" Compose services"));
        if(route=="settings") target="HLV    ·    Revision "+plan.Str("revision");
        if(route=="deploy") target="Compose    ·    "+plan.Str("name");
        if(route=="config") {
            heading=ServiceName(plan.Str("name"));
            target=(reconcile?"Review recovery    ·    ":plan.ContainsKey("savedReceipt")?"Deploy saved change    ·    ":plan.ContainsKey("recreate")?"Save and recreate    ·    ":"Compose file    ·    ")+ServiceName(plan.Str("serviceTarget").Split('/')[1])+
                (plan.Map("after").ContainsKey("httpProbe")?"    ·    Health check":plan.Map("after").ContainsKey("kavitaAlias") || plan.Map("after").ContainsKey("flareAlias") || plan.Map("after").ContainsKey("cpuAlias")?"    ·    Network alias":plan.Map("after").ContainsKey("sharedNetwork") || plan.Map("after").ContainsKey("workerNetwork")?"    ·    Network override":plan.Map("after").ContainsKey("portOverride")?"    ·    Deployment map":plan.Map("after").ContainsKey("restart")?"    ·    Restart policy":plan.Map("after").ContainsKey("mem_limit")?"    ·    Memory limits":plan.Map("after").ContainsKey("interval")?(plan.Map("after").Count>4?"    ·    Environment and health check":"    ·    Health check"):"    ·    Environment");
        }
        if(plan.ContainsKey("members")) {
            int count=plan.Rows("members").Select(m=>m.Str("serviceTarget")).Distinct().Count();
            int files=Math.Max(1,plan.Items("fileChanges").Length);
            target=(reconcile?"Review recovery":plan.ContainsKey("recreate")?"Save and recreate":"Review Compose")+"    ·    "+count+(count==1?" service":" services")+"    ·    "+files+(files==1?" file":" files");
        }
        if(plan.Str("target")=="config/photoprism/options")
            target=(reconcile?"Review recovery":"Thumbnail sizes")+"    ·    options.yml";
        if(plan.ContainsKey("archive")) {
            var archive=plan.Map("archive");
            target=(archive.ContainsKey("folder")?Path.GetPathRoot(archive.Str("folder")).TrimEnd('\\')+"    ·    ":"")+
                archive.Str("name")+"    ·    Saved revision "+archive.Str("revision");
        }
        if(route=="memory") {
            heading=ServiceName(plan.Str("name"))+" · Live memory limits";
            target="Currently using "+Capacity(plan.Map("usage").Get("ramBytes"))+" RAM    ·    "+Capacity(plan.Map("usage").Get("swapBytes"))+" swap";
        }
        bool repair=route=="winget" || route=="vhdx" || route=="guard";
        if(route=="guard") target="Kuma    ·    Docker network checks";
        if(route=="vhdx") target="Docker disk cleanup";
        if(route=="winget") target="SHAHM Maintenance    ·    Updates";
        if(route=="taskage") target=DisplayName(plan.Str("name"))+"    ·    monitors.json";
        if(route=="wsl") target="WSL 2    ·    .wslconfig";
        if(route=="assistant") target="Local assistant    ·    Manual reviews";
        if(route=="awac") target=plan.Str("action")=="rp-policy-set"?"AWAC    ·    RP limits":"AWAC    ·    Model placement";
        if(plan.Str("scope")=="ollama") target="Docker at creation    ·    Local tracking only";
        if(route=="latency") target=latencyGroup?plan.Items("changes").Length+" monitors":DisplayName(plan.Str("name"))+"    ·    "+ReceiptName(plan.Str("target"));
        if(route=="ram") target=ramGroup?plan.Items("changes").Length+" containers":ServiceName(plan.Str("name"))+"    ·    RAM alert";
        if(route=="startup") target=plan.Str("name");
        if(route=="power") target=ServiceName(plan.Str("target").Split('/').Last())+"    ·    Docker Desktop";
        if(route=="watch") target=watchGroup?plan.Items("changes").Length+" Windows services":plan.Str("name");
        if(route=="dns") target=plan.Str("name")+(tracking?"    ·    UDP and TCP verified":"    ·    "+plan.Str("routeCount")+" matching proxy names");
        if(route=="path") target=plan.ContainsKey("moveFrom")?"User PATH    ·    Entry "+plan.Str("moveFrom")+" → "+plan.Str("moveTo"):
            "User PATH    ·    "+plan.Map("before").Str("count")+" → "+plan.Map("after").Str("count")+" entries";
        if(route=="media" && plan.ContainsKey("health")) target+="    ·    Health    "+MediaHealth(plan);
        var review=Details("Review change",heading,target,training?"Sample":plan.Yes("previewOnly")?"Preview only":"Expires "+When(plan.Get("expires")).Split(' ').Last(),
            reconcile?"History":EditorTopic(route),reconcile?"Compare the recorded change with the verified state. Resolving the receipt updates History without repeating the operation.":
            plan.Yes("previewOnly")?"This preview cannot apply changes. Check the affected resources and resolve the listed issues before requesting another review.":
            "Check the target, changed values and recovery options. Approve only this exact change. If the plan expires, review a fresh comparison.");
        bool trial=plan.Yes("testAndRestore");
        var changes=DetailPage(review,tracking?"Tracking":trial?"Temporary change":"Changes",
            trial?new[]{"Setting","Original","During test"}:
            latencyGroup?new[]{"Monitor","Before","After"}:
            watchGroup?new[]{"Service name","Before","After"}:
            ramGroup?new[]{"Container","RAM cap","Before","After"}:
            mediaGroup?new[]{"Application","Setting","Before","After"}:
            userGroup?new[]{"Preference","Before","After","New session"}:
            reconcile && route=="deploy"?new[]{"Receipt","Recorded","Verified state"}:
            reconcile?new[]{"Setting","Original","Requested","Docker"}:
            route=="config" && plan.ContainsKey("savedReceipt")?new[]{"Setting","Rollback","Saved file","Docker"}:
            route=="config"?new[]{"Setting","File","Proposed","Docker"}:
            route=="compose" && !tracking?new[]{"Service / setting","Before","After","Docker"}:new[]{"Setting","Before","After"});
        var exact=DetailPage(review,"Plan details");
        exact.Columns[0].FillWeight=34;
        exact.Columns[1].DefaultCellStyle.Font=Small;
        if(plan.ContainsKey("archive")) {
            Fact(exact,"Archive",plan.Map("archive").Str("name"));
            Fact(exact,"Recovery folder",plan.Map("archive").Str("folder"));
            Fact(exact,"SHA-256",plan.Map("archive").Str("sha256"));
        }
        Fact(exact,"Target",userGroup?target:plan.Str("target")); Fact(exact,tracking?"Read from":"Path",userGroup?plan.Rows("changes").First().Str("path"):plan.Str("path"));
        if(!plan.Yes("previewOnly")) {
            Fact(exact,"Expires",When(plan.Get("expires"))); Fact(exact,"Fingerprint",approval.Str("fingerprint"));
        }
        if(approval.ContainsKey("rollback")) Fact(exact,"Rollback fingerprint",approval.Map("rollback").Str("fingerprint"));
        if(plan.ContainsKey("version")) Fact(exact,"Version",plan.Str("version"));
        if(route=="path") {
            Fact(exact,"Machine SHA-256",plan.Map("machine").Str("digest"));
            Fact(exact,"User before",plan.Map("before").Str("digest"));
            Fact(exact,"User after",plan.Map("after").Str("digest"));
        }
        if(route=="assistant") {
            Fact(exact,"Previous digest",plan.Map("before").Str("modelDigest"));
            Fact(exact,"New digest",plan.Map("after").Str("modelDigest"));
        }
        if(route=="media") foreach(var report in plan.Rows("health"))
            Fact(exact,report.Str("check"),Sentence(report.Str("level")));
        if(plan.ContainsKey("revision")) Fact(exact,"Revision",plan.Str("revision"));
        if(plan.ContainsKey("relatedRevision")) Fact(exact,plan.Str("section")=="rss"?"Limits revision":"RSS revision",plan.Str("relatedRevision"));
        if(plan.ContainsKey("name")) Fact(exact,"Name",plan.Str("name"));
        if(connection && plan.ContainsKey("deadline")) {
            if(plan.Yes("containerKey")) {
                Fact(exact,"Key location","Seerr container · local-seerr-data");
                Fact(exact,"Image",plan.Map("binding").Str("image"));
            }
            Fact(exact,"Access expires",plan.Yes("noExpiry")?"No expiry":ArchiveTime(plan.Get("deadline")));
            Fact(exact,"Instance",plan.Map("binding").Str("uid")); Fact(exact,"Local port",plan.Map("binding").Str("port"));
            impact+=plan.Yes("noExpiry")?" No expiry. A changed instance or key requires relinking.":" Access expires "+ArchiveTime(plan.Get("deadline"))+".";
        }
        if(route=="windows") {
            foreach(var item in plan.Rows("changes").DefaultIfEmpty(plan)) {
                var check=item.Map("pythonStartup");
                if(check.Count>0) Fact(exact,"Python "+check.Str("version"),LabelFor(item.Str("key"))+"    ·    "+check.Str("before")+" → "+check.Str("after")+"    ·    Tested separately");
            }
        }
        if(userGroup) {
            changes.Columns[0].FillWeight=210;
            foreach(var item in plan.Rows("changes")) {
                string label=item.Yes("emptyOverride")?item.Str("key"):LabelFor(item.Str("key"));
                changes.Rows.Add(label,WindowsValue(item.Get("before"),item.Str("key")),WindowsValue(item.Get("after"),item.Str("key")),
                    item.Get("effective")==null?"Unset":WindowsValue(item.Get("effective"),item.Str("key"))+" · "+item.Str("originAfter"));
                Fact(exact,label,item.Str("key")+"\nUser "+Val(item.Get("before"))+" → "+Val(item.Get("after"))+"   ·   Machine "+Val(item.Map("source").Get("machine"))+
                    "   ·   New session "+Val(item.Get("effectiveBefore"))+" → "+Val(item.Get("effective")));
            }
            impact="Only your account changes. Running processes keep their environment. If verification fails, Windows settings are restored where safe.";
        } else if(route=="windows") {
            Fact(exact,"Variable",plan.Str("key"));
            Fact(exact,"Stored before",Val(before)); Fact(exact,"Stored after",Val(after));
            Fact(exact,"User scope",Val(plan.Map("source").Get("user")));
            Fact(exact,"Machine scope",Val(plan.Map("source").Get("machine")));
            Fact(exact,"New session",Val(plan.Get("effective"))+" · "+plan.Str("originAfter"));
            if(!tracking) impact=plan.Str("scope")=="machine"?
                (plan.Str("originAfter")=="User"?"Your user override stays in effect. ":"")+"Affects new sessions for all users without an override.":
                "New sessions use the resulting value. Already running processes keep their environment.";
        }
        if(repair) {
            changes.Rows.Add(plan.Str("key"),plan.Str("before"),plan.Str("after"));
            Fact(exact,"File",route=="guard"?"Collect-KumaHealth.ps1":route=="vhdx"?"Maintain-Docker.ps1":"MaintenanceWorker.ps1");
            Fact(exact,"Before SHA-256",plan.Str("sha256"));
            Fact(exact,"After SHA-256",plan.Str("proposedSha256"));
            if(route=="guard") {
                impact=plan.Str("action")=="restore"?"Restore shared network checks for private stacks. This can trigger alerts.":
                    "Kuma will check stack ownership, network membership and loopback ports. Containers, networks and schedules stay unchanged.";
            } else if(route=="vhdx") {
                Fact(exact,"Next scheduled run",DateLabel(plan.Str("nextRun"),true));
                impact=plan.Str("action")=="restore"?"Restores the previous wait for Desktop exit and removes the overlap checks.":
                    "Future runs verify Docker Desktop and refuse overlapping jobs. Check the schedule before maintenance. No task starts or schedule changes.";
            } else {
                Fact(exact,"Backup ID",plan.Str("workerFingerprint"));
                impact=plan.Str("action")=="restore"?"Restores the original worker. Installed packages stay unchanged.":
                    "Future runs use gsudo to drop elevation for user-only portable upgrades. Machine updates stay elevated. No task run or schedule change.";
            }
        } else if(route=="config") {
            changes.Columns[0].FillWeight=180;
            foreach(string field in plan.Map("after").Keys) {
                var parts=field.Split('/');
                string key=parts.Last();
                string label=(parts.Length==2?ServiceName(parts[0])+" · ":"")+(key=="restart"?"Restart policy":LabelFor(key));
                Func<string,string> display=column=>key=="restart"?PolicyName(plan.Map(column).Str(field)):LimitValue(key,plan.Map(column).Get(field));
                if(plan.ContainsKey("members") && !reconcile && Object.Equals(plan.Map("before").Get(field),plan.Map("after").Get(field))
                        && Object.Equals(plan.Map("before").Get(field),plan.Map("running").Get(field))) continue;
                changes.Rows.Add(label,display("before"),display("after"),display("running"));
            }
            if(!plan.ContainsKey("fileChanges")) Fact(exact,"File",Path.GetFileName(plan.Str("path")));
            Fact(exact,"File order",plan.Str("fileChain"));
            bool saved=plan.ContainsKey("savedReceipt");
            if(saved) Fact(exact,"Save receipts",String.Join(", ",plan.Items("savedReceipts")));
            foreach(var file in plan.ContainsKey("fileChanges")?plan.Rows("fileChanges"):new[]{plan}) {
                if(plan.ContainsKey("fileChanges")) Fact(exact,"File",file.Str("path"));
                Fact(exact,saved?"Rollback SHA-256":"Before SHA-256",file.Str("sha256"));
                Fact(exact,saved?"Saved SHA-256":"After SHA-256",file.Str("proposed"));
            }
            Fact(exact,"Other services",plan.Str("siblings")+" unchanged");
            if(plan.Map("historical").Count>0) Fact(exact,"Earlier hash match",EarlierFields(plan.Map("historical")));
            impact=plan.Str("serviceTarget")=="compose/wud/wud" && plan.Map("after").Keys.Any(k=>k.StartsWith("WUD_REGISTRY_"))?
                "Saves registry limits in "+Path.GetFileName(plan.Str("path"))+". Higher limits can cause throttling after recreation. Schedules and triggers stay unchanged.":
                plan.Map("after").Str("httpProbe")=="Enabled"?"Save the tested home page check. Docker runs it every 60 seconds after recreation. No restart or data changes.":
                plan.Map("after").Str("httpProbe")=="Absent"?"Restore the file without the HTTP check. The running container stays unchanged.":
                plan.Map("after").Str("workerNetwork")=="Omitted"?"Future deployments keep Kuma off the worker network. RustDesk and memory limits stay unchanged. No restart.":
                plan.Map("after").Str("workerNetwork")=="Included"?"Future deployments reconnect Kuma to whispersubs-worker_default. Docker stays unchanged.":
                plan.Map("after").Str("sharedNetwork")=="Omitted"?"Keep Ollama on the private AWAC network for future deployments. No restart or live network change.":
                plan.Map("after").Str("sharedNetwork")=="Included"?"Future deployments will also attach Ollama to homelab-network, allowing shared network access. Docker stays unchanged.":
                plan.Map("after").Str("cpuAlias")=="Included"?"Keep local-ollama-cpu for future deployments. The original health file remains unverified. No restart.":
                plan.Map("after").Str("cpuAlias")=="Omitted"?"Future deployments may break clients using local-ollama-cpu. Docker keeps its current alias.":
                plan.Map("after").Str("kavitaAlias")=="Included"?"Keep local-kavita on homelab-network for future deployments. No restart or live network change.":
                plan.Map("after").Str("kavitaAlias")=="Omitted"?"Future deployments may break clients using local-kavita. Docker keeps the current alias.":
                plan.Map("after").Str("flareAlias")=="Included"?"Keep local-flaresolverr on homelab-network for future deployments. No restart or live network change.":
                plan.Map("after").Str("flareAlias")=="Omitted"?"Future deployments may break clients using local-flaresolverr. Docker keeps the current alias.":
                plan.Map("after").Str("portOverride")=="Included"?"Future deployments use Docker's restricted bindings. "+
                    (plan.Map("historical").Count>0?"Earlier limits, name and aliases explain the hash difference. ":"")+"No restart or live port changes.":
                plan.Map("after").Str("portOverride")=="Omitted"?"Future deployments could publish HTTP on all interfaces and limit HTTPS to loopback. No live ports change.":
                plan.Str("portOverride")=="Omitted"?"Shared base file only. The deployment map omits Docker's port override. No proxy restart or port changes.":
                plan.Str("fileChain")=="Reviewed migration"?"Only the mapped file changes. Docker still references the migration snapshot. Check aliases before recreation.":
                plan.Str("fileChain")=="Runtime file only"?"Only the restart line changes. Docker references this YAML directly. No deployment map. Secret references stay unchanged.":
                (plan.Get("creationMatches")==null?"Unresolved references prevent a creation hash comparison. ":plan.Yes("creationMatches")?"":"The saved model differs from the container creation hash. ")+
                "Only the file changes. Docker keeps its current values until the service is recreated.";
            if(plan.ContainsKey("recreate") && !plan.ContainsKey("members")) {
                var proof=plan.Map("recreate");
                Fact(exact,"Local image ID",proof.Str("image"));
                Fact(exact,"Creation hash",proof.Str("creation"));
                if(proof.Map("historical").Count>0) Fact(exact,"Hash difference","Earlier memory limits reproduced the creation hash. Current limits match Docker.");
                Fact(exact,"Backup checked",When(proof.Get("backup")));
                Fact(exact,"Previous service hash",proof.Str("previous"));
                Fact(exact,"Proposed service hash",proof.Str("proposed"));
                impact=saved?"Replaces this service using the saved file. Requests may fail. Rollback restores the file and service from before the save.":
                    "Saves the file and replaces "+ServiceName(plan.Str("name"))+" now. Requests can fail during restart. "+(proof.Map("historical").Count>0?"Earlier memory limits explain the creation hash.":"The image and config folder stay in place.");
            }
            if(plan.Str("target")=="config/pocketrisu" && plan.ContainsKey("recreate"))
                impact="Close clients first. PocketRisu will restart using the same named save volume. Container-local files are lost. Rollback restores the previous file and service.";
            if(plan.Str("target")=="config/photoprism/options")
                impact="Saves options.yml and checks PhotoPrism configuration. No restart or rebuild. The running process may still use earlier settings.";
            if(plan.ContainsKey("members")) impact="One shared file will change. Running containers stay unchanged. History restores the group together while all service identities and files match.";
            if(plan.ContainsKey("fileChanges")) impact="Save "+String.Join(", ",plan.Rows("fileChanges").Select(p=>Path.GetFileName(p.Str("path"))))+" in one transaction. Docker stays unchanged. History restores the changes together.";
            if(plan.ContainsKey("members") && plan.ContainsKey("recreate")) {
                string order=String.Join(" → ",plan.Map("recreate").Items("order"));
                Fact(exact,"Replacement order",order);
                foreach(var member in plan.Rows("members").Where(m=>m.ContainsKey("recreate"))) {
                    string name=ServiceName(member.Str("name"));
                    var proof=member.Map("recreate");
                    Fact(exact,name+" backup",When(proof.Get("backup")));
                    Fact(exact,name+" image",proof.Str("image"));
                    Fact(exact,name+" creation hash",proof.Str("creation"));
                    Fact(exact,name+" previous hash",proof.Str("previous"));
                    Fact(exact,name+" proposed hash",proof.Str("proposed"));
                }
                impact="Saves one file and replaces "+order+". Requests may fail. Each service must pass health checks. Failure triggers rollback when safe. Check History after a timeout.";
            }
            if(plan.Map("after").Keys.Any(k=>k=="interval" || k.EndsWith("/interval"))) impact+=" Longer intervals can delay detection.";
            if(plan.Map("after").Keys.Any(k=>k=="mem_limit" || k.EndsWith("/mem_limit"))) impact+=" Lower limits can stop the service on recreation.";
            if(reconcile) {
                Fact(exact,"Interrupted receipt",plan.Str("recoveryReceipt"));
                Fact(exact,"Observed SHA-256",plan.Str("observed"));
                impact=(plan.ContainsKey("members") && plan.Yes("fileOnly")?"File saved. Pending replacement: "+String.Join(", ",plan.Items("pendingServices"))+".":plan.Yes("fileOnly")?"The file was saved. Deployment is still pending.":plan.Str("resolution")=="Verified"?"The file matches the requested change.":"The original file is in place.")+
                    " Confirm to record the result and unlock the project. Files and Docker stay unchanged.";
            }
        } else if(route=="idle") {
            changes.Rows.Add("Idle cleanup",plan.Str("before"),plan.Str("after"));
            Fact(exact,"Container",plan.Map("identity").Str("uid").Substring(10));
            Fact(exact,"Image",plan.Map("identity").Str("image"));
            Fact(exact,"Cleanup script",plan.Map("identity").Str("script"));
            impact=plan.Str("after")=="On"?"After 90 quiet seconds, release unused file cache through Docker Desktop WSL. FlareSolverr stays online. Browser sessions block cleanup.":"Stop future cache cleanup. FlareSolverr stays online.";
        } else if(route=="memory") {
            foreach(string key in new[]{"mem_limit","memswap_limit"})
                changes.Rows.Add(LabelFor(key),LimitValue(key,plan.Map("before").Get(key)),LimitValue(key,plan.Map("after").Get(key)));
            Fact(exact,"Container",plan.Map("identity").Str("uid").Substring(10));
            Fact(exact,"Started",plan.Map("identity").Str("started"));
            Fact(exact,"Image",plan.Map("identity").Str("image"));
            impact="Applies immediately. Lower caps may stop workloads. Alerts tied to the old cap pause. Recreating the service can restore limits from Compose.";
        } else if(route=="restart" || route=="power") {
            if(route=="power") changes.Rows.Add("Container",plan.Str("before"),plan.Str("after"));
            else changes.Rows.Add("Restart policy",PolicyName(plan.Str("before")),PolicyName(plan.Str("after")));
            var identity=plan.Map("identity");
            Fact(exact,"Container",identity.Str("uid").Substring(10));
            Fact(exact,"Started",identity.Str("started"));
            Fact(exact,"Image",identity.Str("image"));
            Fact(exact,"Compose hash",identity.Str("config"));
            impact=route=="restart"?"Docker updates the running container without restarting it. Recreating it from Compose can replace this policy.":
                plan.Str("action")=="adopt"?"Accept the observed state after an interrupted operation. Docker stays unchanged.":
                plan.Str("action")=="start"?"Jobs may resume immediately. Docker health must pass before startup is verified.":
                identity.Str("interruption","Active connections and jobs may be interrupted.")+" A later start cannot restore lost work. The restart policy stays unchanged.";
        } else if(route=="deploy" && reconcile) {
            impact="Append a History entry only. Containers, networks and volumes stay unchanged.";
            var live=plan.Map("verified");
            changes.Rows.Add("#"+plan.Str("recoveryReceipt"),"Recovery required",
                plan.Str("resolution")=="Verified"?"Requested configuration":"Original configuration");
            Fact(exact,"Outcome",plan.Str("resolution"));
            Fact(exact,"Network",live.Str("network")==""?"Absent":live.Str("network"));
            foreach(var service in live.Map("containers").Keys)
                Fact(exact,service,live.Map("containers").Str(service));
            foreach(var volume in plan.Map("storage").Keys)
                if(plan.Map("storage").Map(volume).ContainsKey("created")) Fact(exact,"Volume",plan.Str("name")+"_"+volume);
        } else if(route=="deploy") {
            var old=plan.Map("before"); var next=plan.Map("after");
            changes.Columns[0].FillWeight=110;
            if(old.Count==0) changes.Columns[1].Visible=false;
            impact=next.Count==0?"Remove this stack and its network. All temporary data will be lost.":
                "Live Docker deployment. Recreated services lose temporary data. No builds, pulls or host mounts.";
            if(next.Count>0 && plan.Items("removed").Length>0)
                impact="Removed or recreated services lose temporary data. Removal waits for the remaining services to pass health checks.";
            if(plan.Map("imported").ContainsKey("project"))
                Fact(exact,"New project",plan.Str("name")+"   ·   Separate from the original stack");
            if(plan.Map("imported").ContainsKey("loopback"))
                Fact(exact,"Local ports only",String.Join(", ",plan.Map("imported").Items("loopback")));
            if(plan.Num("startupSeconds")>0) Fact(exact,"Startup budget",plan.Str("startupSeconds")+" seconds");
            if(plan.Items("stopOrder").Length>0)
                Fact(exact,"Stop order",String.Join(" → ",plan.Items("stopOrder").Select(Val)));
            foreach(var service in plan.Items("removed")) changes.Rows.Add(service,"Running","Remove service");
            foreach(var service in plan.Items("added")) changes.Rows.Add(service,"—","Add service");
            var profile=plan.Map("profile");
            if(profile.Count>0) {
                Fact(exact,"Profile",profile.Str("name")+"   ·   "+(profile.Str("project")==""?"Shared":profile.Str("project")));
                foreach(var service in profile.Map("consumers").Keys)
                    Fact(exact,service+" · Profile inputs",Val(profile.Map("consumers").Get(service)));
            }
            if(plan.Map("volumeActions").Count>0) {
                impact="Temporary data is lost on removal or recreation. Named volumes stay on disk. Rollback restores configuration only.";
                var migration=plan.Map("migration");
                var copies=migration.Map("copies");
                if(copies.Count>0)
                    impact="Stop "+migration.Str("service")+" and verify "+(copies.Count==1?"one volume copy":copies.Count+" volume copies")+" before upgrading. History restores the original volumes. New writes stay on the copies.";
                else if(plan.Str("action")=="Restore" && plan.Map("volumeActions").Values.Any(v=>v.ToString()=="Retain"))
                    impact="Switch back to the previous storage. Writes on detached volumes stay there and will be unavailable to the restored service.";
                if(plan.ContainsKey("volumeBackup")) {
                    var source=plan.Map("volumeBackup");
                    impact="Start one service on a private network with fresh volumes. No published ports, dependencies or automatic restart. Removing the copy keeps its volumes.";
                    changes.Rows.Add("Backup",source.Str("project")+" · "+source.Str("service"),"Disk "+source.Str("destinationDisk"));
                    Fact(exact,"Backup #"+source.Str("receipt"),source.Str("name"));
                    Fact(exact,"Backup SHA-256",source.Str("sha256"));
                }
                foreach(var key in plan.Map("postgresInit").Keys) {
                    string credentialAddress=plan.Map("postgresInit").Map(key).Str("target");
                    int row=changes.Rows.Add("Initialize PostgreSQL · "+key,"—","Windows credential · postgres");
                    changes.Rows[row].Cells[2].ToolTipText=credentialAddress;
                    int detail=exact.Rows.Add("Credential · "+key,credentialAddress);
                    exact.Rows[detail].Cells[1].ToolTipText=credentialAddress;
                }
                var storage=DetailPage(review,"Storage","Project volume","Service","Directory","Action");
                storage.Columns[0].FillWeight=180;
                storage.Columns[3].FillWeight=138;
                foreach(var pair in plan.Map("volumeActions")) {
                    var record=plan.Map("storage").Map(pair.Key);
                    string volume=plan.Str("name")+"_"+pair.Key;
                    string operation=pair.Value.ToString()=="Copy"?"Copy from "+copies.Str(pair.Key):pair.Value.ToString();
                    int index=storage.Rows.Add(pair.Key,record.Str("service"),record.Str("path"),operation);
                    storage.Rows[index].Cells[0].ToolTipText=volume;
                    changes.Rows.Add("Volume · "+pair.Key,record.ContainsKey("created")?"Existing":"—",operation);
                }
            }
            foreach(var service in old.Keys.Union(next.Keys)) {
                var a=old.Map(service); var b=next.Map(service);
                if(b.Count==0) Fact(exact,service+" removed image",a.Str("id"));
                else foreach(string key in a.Keys.Union(b.Keys)) {
                    if(key=="volumes" || key=="x-homelab-init" && plan.Map("postgresInit").Keys.Any(k=>plan.Map("storage").Map(k).Str("service")==service)) continue;
                    object prior=a.Get(key),future=b.Get(key);
                    if(Json.Encode(prior)==Json.Encode(future)) continue;
                    if(key=="id") {
                        if(prior!=null) Fact(exact,service+" previous image",prior.ToString());
                        if(future!=null) Fact(exact,service+" new image",future.ToString());
                    }
                    if(key=="environment") {
                        foreach(string variable in a.Map(key).Keys.Union(b.Map(key).Keys))
                            if(a.Map(key).Str(variable)!=b.Map(key).Str(variable))
                                changes.Rows.Add(service+" · "+variable,a.Map(key).Str(variable,"—"),b.Map(key).Str(variable,"—"));
                        continue;
                    }
                    if(key=="healthcheck") {
                        var timings=plan.Map("healthTimings");
                        var left=timings.Map("before").Map(service);
                        var right=timings.Map("after").Map(service);
                        Func<Obj,string> probeText=row=>row.Map(key).ContainsKey("test")?String.Join(" ",row.Map(key).Items("test").Skip(1)):"Image default";
                        if(a.Count==0 || probeText(a)!=probeText(b))
                            changes.Rows.Add(service+" · Health check",a.Count==0?"—":probeText(a),probeText(b));
                        foreach(string timing in new[]{"interval","timeout","retries","start_period"}) {
                            string from=left.Str(timing,"Image default"),to=right.Str(timing,"Image default");
                            if(from==to && a.Count>0 && a.Map(key).ContainsKey(timing)!=b.Map(key).ContainsKey(timing)) {
                                if(!a.Map(key).ContainsKey(timing)) from+=" (default)"; else to+=" (default)";
                            }
                            if(from!=to || a.Count==0 && right.ContainsKey(timing))
                                changes.Rows.Add(service+" · "+(timing=="start_period"?"Startup grace":Sentence(timing)),a.Count==0?"—":from,to);
                        }
                        Fact(exact,service+" probe",probeText(b)+"    ·    Every "+right.Str("interval")+", "+right.Str("timeout")+" timeout, "+right.Str("retries")+" retries");
                        continue;
                    }
                    string label=service+" · "+(key=="depends_on"?"Wait for":key=="id"?"Image ID":key=="cpus"?"CPUs":key=="mem_limit"?"RAM":key=="memswap_limit"?"RAM + swap":Sentence(key.Replace('_',' ')));
                    Func<Obj,string> display=row=>!row.ContainsKey(key)?(key=="memswap_limit" && row.Count>0?"Docker default":"—"):key=="id"?row.Str(key).Substring(7,12):
                        key=="image" && row.Str(key)==row.Str("id")?"Pinned image":
                        key=="mem_limit" || key=="memswap_limit"?row.Str(key).TrimEnd('m')+" MiB":key=="restart" && row.Str(key)=="no"?"Never":
                        row.Get(key) is object[]?String.Join(", ",row.Items(key)):row.Str(key);
                    if(key=="ports") {
                        var left=a.Items(key); var right=b.Items(key);
                        for(int i=0;i<Math.Max(left.Length,right.Length);i++)
                            changes.Rows.Add(i==0?label:"",left.ElementAtOrDefault(i)??"—",right.ElementAtOrDefault(i)??"—");
                    }
                    else if(key=="depends_on") changes.Rows.Add(label,a.Items(key).Length==0?"None":display(a),b.Items(key).Length==0?"None":display(b));
                    else changes.Rows.Add(label,display(a),display(b));
                }
                Fact(exact,service,plan.Map("live").Map("containers").Str(service,"New container"));
                Fact(exact,"Compose hash",plan.Map("newHashes").Str(service,"Remove"));
            }
            Fact(exact,"Network",next.Count==0?"Remove":next.Keys.Any(k=>next.Map(k).Items("ports").Length>0)?
                "Loopback ports and outbound bridge access":"Internal bridge");
            Fact(exact,"Runtime","Read-only root, 32 MiB temporary folder, 128 processes, no added privileges");
        } else if(tracking) {
            TrackingDiff(changes,plan);
            if(route=="wsl" || route=="taskage" || route=="dns") Fact(exact,"File SHA-256",plan.Str("sha256"));
            if(route=="compose") Fact(exact,"Container",plan.Str("uid").Replace("container:",""));
            impact=stop?"Stop comparing this target with its saved values. Existing receipts stay in History.":
                "Use the observed settings as the new baseline for this target.";
        } else if(ramGroup) {
            changes.Columns[0].FillWeight=160;
            foreach(var item in plan.Rows("changes")) {
                string name=ServiceName(item.Str("name"));
                changes.Rows.Add(name,RamCap(item.Get("limit")),RamRule(item.Get("before")),RamRule(item.Get("after")));
                Fact(exact,name,item.Str("target")+"    ·    Version "+item.Str("version"));
            }
            impact="Only local alerts change. Docker limits stay unchanged.";
        } else if(latencyGroup) {
            changes.Columns[0].FillWeight=164;
            foreach(var item in plan.Rows("changes")) {
                string name=DisplayName(item.Str("name")).Replace(" | "," · ");
                changes.Rows.Add(name,LatencyRule(item.Get("before")),LatencyRule(item.Get("after")));
                Fact(exact,name,item.Str("target")+"    ·    Version "+item.Str("version")+"\n"+
                    item.Map("after").Str("binding",item.Map("before").Str("binding")));
            }
            impact="Local alerts start with the next distinct heartbeat. Kuma stays unchanged.";
        } else if(mediaGroup) {
            changes.Columns[0].FillWeight=80; changes.Columns[1].FillWeight=135;
            foreach(var item in plan.Rows("changes")) {
                string app=AppName(item.Str("app"));
                Fact(exact,app,item.Str("path")+"    ·    "+item.Str("version")+"    ·    Health "+MediaHealth(item));
                if(item.Str("section")=="rss") Fact(exact,"Schedule","Task "+item.Str("task")+"    ·    RSS revision "+item.Str("revision")+"    ·    Limits revision "+item.Str("relatedRevision"));
                if(item.Str("section")=="limits") Fact(exact,"Release limits","Task "+item.Str("task")+"    ·    Limits revision "+item.Str("revision")+"    ·    RSS revision "+item.Str("relatedRevision"));
                foreach(var report in item.Rows("health")) Fact(exact,report.Str("check"),Sentence(report.Str("level")));
                foreach(var pair in item.Map("before")) {
                    object next=item.Map("after").Get(pair.Key);
                    if(!Object.Equals(pair.Value,next)) changes.Rows.Add(app,LabelFor(pair.Key),LimitValue(pair.Key,pair.Value),LimitValue(pair.Key,next));
                }
            }
            impact="All users see changes after reload. Each app’s display preferences will be tracked. On failure, matching writes are reversed when safe. Check History for recovery.";
        } else if(route=="path") {
            if(plan.ContainsKey("moveFrom")) {
                var entries=PathEntries(plan.Map("before"),EnvironmentVariableTarget.User);
                int index=(int)plan.Num("moveFrom")-1;
                if(entries!=null && index>=0 && index<entries.Length) Fact(exact,"Folder",entries[index]);
                changes.Rows.Add("User position",plan.Str("moveFrom"),plan.Str("moveTo"));
                foreach(var tool in plan.Rows("userTools"))
                    changes.Rows.Add(tool.Str("name"),"Entry "+tool.Str("before"),"Entry "+tool.Str("after"));
                impact=(plan.Rows("userTools").Any()?"Tool changes use original user entry numbers.":"First confirmed user matches for checked tools stay the same.")+
                    " Machine entries come first. Other commands may change in new sessions.";
            } else if(plan.ContainsKey("folderPosition")) {
                if(folder!=null) {
                    changes.Columns[0].FillWeight=30;
                    changes.Columns[1].Visible=false;
                    changes.Columns[2].HeaderText="Folder to add";
                    Fact(exact,"Folder",folder);
                    var lines=new List<string>();
                    string line="";
                    foreach(char c in folder) {
                        if(TextRenderer.MeasureText(line+c,changes.Font).Width>D(490)) {
                            int split=line.LastIndexOf('\\')+1;
                            if(split==0) split=line.Length;
                            lines.Add(line.Substring(0,split));
                            line=line.Substring(split);
                        }
                        line+=c;
                    }
                    lines.Add(line);
                    folder=String.Join(Environment.NewLine,lines);
                }
                bool restoring=plan.Yes("restoreEntries");
                var entries=PathEntries(plan.Map("before"),EnvironmentVariableTarget.User);
                int index=(int)plan.Num("folderPosition")-1;
                if(!restoring && entries!=null && index>=0 && index<entries.Length) Fact(exact,"Folder",entries[index]);
                var names=plan.Items("folderTools");
                impact=(names.Length==0?"No checked tools found here.":"Found here · "+String.Join(", ",names)+".")+
                    " Commands may resolve differently in new sessions. No files change.";
            } else if(plan.Yes("missingEntry")) {
                impact=plan.Yes("restoreEntries")?"Restores the listed entries in their original order for new sessions. No files change.":
                    "New sessions will skip the listed entries. Restore requires this Windows profile and a still-missing folder.";
                var entries=PathEntries(plan.Map("before"),EnvironmentVariableTarget.User);
                int index=(int)plan.Rows("positions").First().Num("position")-1;
                if(!plan.Yes("restoreEntries") && entries!=null && index>=0 && index<entries.Length)
                    Fact(exact,"Folder",entries[index]);
            }
            foreach(var p in plan.Rows("positions").OrderBy(p=>p.Num("position"))) {
                string description=folder??(plan.ContainsKey("folderPosition")?"Local folder":p.ContainsKey("first")?"Copy of entry "+p.Str("first"):"Missing folder");
                changes.Rows.Add("User entry "+p.Str("position"),plan.Yes("restoreEntries")?"Absent":description,
                    plan.Yes("restoreEntries")?description:"Removed");
            }
        } else if(route=="taskage") {
            changes.Rows.Add("Maximum task age",LimitValue("maxAgeMinutes",plan.Map("before").Get("maxAgeMinutes")),
                LimitValue("maxAgeMinutes",plan.Map("after").Get("maxAgeMinutes")));
            Fact(exact,"Kuma monitor",plan.Str("uid").Replace("monitor:",""));
            Fact(exact,"Original SHA-256",plan.Str("sha256"));
            Fact(exact,"New SHA-256",plan.Str("proposedSha256"));
        } else if(route=="dns") {
            changes.Rows.Add("A record TTL",plan.Str("before")+" s",plan.Str("after")+" s");
            Fact(exact,"Corefile line",plan.Str("line"));
            Fact(exact,"Original SHA-256",plan.Str("sha256"));
            Fact(exact,"New SHA-256",plan.Str("proposedSha256"));
        } else if(watchGroup) {
            foreach(var item in plan.Rows("changes")) {
                changes.Rows.Add(item.Str("name"),item.Get("before")==null?"Off":"On",item.Get("after")==null?"Off":"On");
                Fact(exact,item.Str("name"),item.Str("target")+"    ·    Version "+item.Str("version"));
            }
        } else if(route=="watch") {
            changes.Rows.Add("Outage alert",before==null?"Off":"On",after==null?"Off":"On");
        } else if(route=="awac") {
            if(plan.Str("action")=="rp-policy-set") {
                for(int i=0;i<RpKeys.Length;i++) {
                    string k=RpKeys[i];
                    changes.Rows.Add(RpNames[i],RpValue(k,(int)plan.Map("before").Num(k)),RpValue(k,(int)plan.Map("after").Num(k)));
                }
            } else changes.Rows.Add("Model profile",before,after);
            Fact(exact,"Request",plan.Str("action"));
        } else if(route=="service") {
            bool restart=plan.Str("action")=="restart";
            impact=plan.Str("name")=="WSearch"?"Windows Search indexing and searches may pause. Active dependent services block this operation.":
                plan.Str("name")=="Everything"?(restart?"Indexing may pause. Confirm in Windows within 15 seconds.":"Start the Everything indexing service. Boot settings stay unchanged."):
                restart?"No playback detected. New streams may be interrupted. Confirm in Windows within 15 seconds.":
                "Start Jellyfin and verify the local server. Boot settings stay unchanged.";
            changes.Rows.Add(plan.Str("name"),restart?"Running · PID "+plan.Str("before"):"Stopped",restart?"Restart":"Start");
        } else if(route=="startup") {
            impact=StartupImpact(plan);
            if(plan.Str("setting")=="laterSchedule") changes.Rows.Add("Daily · Amman",WudTimes(before),WudTimes(after));
            else changes.Rows.Add(LabelFor(plan.Str("setting")),Val(before),Val(after));
        } else if(route=="windows" && !userGroup) {
            changes.Rows.Add(Sentence(plan.Str("scope"))+" setting",WindowsValue(before,plan.Str("key")),WindowsValue(after,plan.Str("key")));
            changes.Rows.Add("New session",WindowsValue(plan.Get("effectiveBefore"),plan.Str("key")),WindowsValue(plan.Get("effective"),plan.Str("key")));
            changes.Rows.Add("Value source",plan.Str("originBefore"),plan.Str("originAfter"));
            var check=plan.Map("pythonStartup");
            if(check.Count>0) changes.Rows.Add("Python "+check.Str("version")+" startup",check.Str("before"),check.Str("after"));
        } else if(route=="latency") {
            changes.Rows.Add("Latency alert",LatencyRule(before),LatencyRule(after));
            string oldKey=plan.Map("before").Str("binding"),newKey=plan.Map("after").Str("binding");
            if(oldKey!="" && newKey!="" && oldKey!=newKey) changes.Rows.Add("Target","Previous monitor","Current monitor");
            Fact(exact,"Previous monitor",oldKey);
            Fact(exact,"New monitor",newKey);
        } else if(route=="ram") {
            Fact(exact,"Current RAM cap",RamCap(plan.Get("limit")));
            changes.Rows.Add("RAM alert",RamRule(before),RamRule(after));
            if(before is Obj && !Object.Equals(plan.Map("before").Get("limit"),plan.Get("limit")))
                changes.Rows.Add("Bound RAM cap",RamCap(plan.Map("before").Get("limit")),after==null?"—":RamCap(plan.Get("limit")));
        } else if(route=="compose") {
            changes.Columns[0].FillWeight=200;
            foreach(var item in plan.ContainsKey("changes")?plan.Rows("changes"):new[]{plan}) {
                string service=item.Str("target").Substring(8);
                Fact(exact,service,UpdatePolicy(item.Str("policy"))+"    ·    "+item.Str("baseline")+"\n"+item.Str("fileChain"));
                int count=changes.RowCount;
                foreach(string key in item.Map("before").Keys.Union(item.Map("after").Keys)) {
                    string oldValue=item.Map("before").Str(key,"Inherit"),newValue=item.Map("after").Str(key,"Inherit");
                    if(oldValue!=newValue) changes.Rows.Add(service+"\n"+key,oldValue,newValue,item.Map("observed").Str(key));
                }
                if(count==changes.RowCount) changes.Rows.Add(service,"Rebind",Val(item.Get("after")),Val(item.Get("observed")));
            }
        } else if(before is Obj || after is Obj) {
            var a=before as Obj??new Obj(); var b=after as Obj??new Obj();
            foreach(string key in a.Keys.Union(b.Keys)) {
                if(Object.Equals(a.Get(key),b.Get(key))) continue;
                string prior=a.ContainsKey(key)?LimitValue(key,a.Get(key)):"—";
                string next=b.ContainsKey(key)?LimitValue(key,b.Get(key)):"—";
                changes.Rows.Add(LabelFor(key),prior,next);
            }
        } else if(connection && plan.ContainsKey("previousDeadline")) {
            changes.Rows.Add("Local access expires",plan.Num("previousDeadline")==-1?"No expiry":ArchiveTime(plan.Get("previousDeadline")),plan.Yes("noExpiry")?"No expiry":ArchiveTime(plan.Get("deadline")));
            changes.Rows.Add(plan.Yes("containerKey")?"Key source":"Stored copy",Val(before),Val(after));
        } else if(!userGroup) changes.Rows.Add(connection?"Local key":plan.Str("key",heading),Val(before),Val(after));
        changes.DefaultCellStyle.Padding=new Padding(D(8),D(4),D(8),D(4));
        changes.Height=D(222);
        if(route=="media" && plan.Str("section")=="queue" && !tracking) impact=QueueImpact;
        if(route=="media" && plan.Str("section")=="library" && !tracking) impact=LibraryImpact;
        if(route=="media" && plan.Str("section")=="resume" && !tracking)
            impact="Changes playback progress rules for all users. History can restore the settings, but cannot undo playback history.";
        if(route=="media" && plan.Str("section")=="rss" && !tracking)
            impact="Shorter intervals can start a sync immediately. Longer intervals may delay detection. Restoring the schedule cannot undo downloads or indexer requests.";
        if(route=="media" && plan.Str("section")=="limits" && !tracking)
            impact="All listed release settings will be tracked. Restoring settings cannot undo downloads.";
        if(route=="media" && plan.Str("section")=="retries" && !tracking)
            impact="Applies to all users. Restoring retry settings cannot undo searches or replacement downloads.";
        if(route=="media" && plan.Str("section")=="imports" && !tracking) impact=ImportImpact;
        var expiry=plan.Map("historyExpiry");
        if(expiry.Count>0) {
            var counts=expiry.Map("rows");
            int total=counts.Sum(p=>Convert.ToInt32(p.Value));
            impact=total==0?"No history is due to expire at the proposed limits right now.":
                "About "+total.ToString("N0")+" rows would expire at these limits. See Expiry for the breakdown.";
            var details=DetailPage(review,"Expiry","History","Estimated rows to expire");
            foreach(var count in counts)
                details.Rows.Add(HistoryLabel(count.Key),Convert.ToInt32(count.Value).ToString("N0"));
        }
        if(route=="windows" && approval.Map("plan").Rows("changes").DefaultIfEmpty(plan).Any(item=>
            item.Str("key")=="PYTHONNOUSERSITE" || item.Str("key")=="PYTHONSAFEPATH"))
            impact="New Python sessions may find different packages or fail to import local modules. Running processes keep their environment.";
        if(userGroup && plan.Rows("changes").First().Yes("emptyOverride"))
            impact="Only empty user entries change. New sessions should still omit these variables. No folders or machine settings change.";
        if(plan.Yes("emptyOverride")) impact=(plan.Str("after")=="Absent"?"Remove the empty user entry. ":"Restore the empty user entry. ")+
            "New sessions should still omit this variable. No folders or machine settings change.";
        if(trial) impact="Temporarily write this user preference, check the new Windows environment, then restore and verify the original. New processes may inherit the temporary value.";
        var note=Caption(impact,TextFont,Ink);
        note.SetBounds(D(24),D(352),D(674),D(54));
        var rollback=Caption(trial?"An interruption or conflicting edit may need recovery. Check History for the result.":
            route=="idle"?"Change this anytime from FlareSolverr’s Manage menu.":
            route=="dns" && !tracking?"Failed checks trigger rollback unless the file changed. Allow up to 90 seconds.":
            plan.Yes("previewOnly")?plan.Str("requires","Start the matching administrator broker and preview again to approve this change."):
            plan.Yes("containerKey")?"Remove this connection from Media apps to revoke access.":
            expiry.Count>0?expiry.Str("warning"):connection?"To restore a key, enter it again and approve a new connection.":
            userGroup || mediaGroup || latencyGroup || ramGroup || watchGroup?"Restoring any receipt reverses the whole group with a new approval.":
            route=="service"?"Service actions cannot be undone. Check the Windows service if startup fails.":
            route=="awac" && plan.Str("action")=="rp-policy-set"?"Restore earlier limits from Settings while the model is unloaded.":
            route=="awac"?"To switch back, wait for AWAC to finish and review a new request.":
            tracking?"Only the local registry changes. Application and Windows settings stay unchanged.":"Restoring previous values requires separate approval.",Small,Hint);
        rollback.SetBounds(D(24),D(403),D(674),D(32));
        review.Controls.AddRange(new Control[]{note,rollback});
        changes.VisibleChanged+=delegate { note.Visible=rollback.Visible=changes.Visible; };
        var back=(Button)review.CancelButton; back.Text="Back";
        if(plan.Yes("previewOnly")) {
            rollback.ForeColor=Amber;
            if(mediaGroup) {
                note.Text="Approval unavailable. No settings have changed.";
                Fact(exact,"Maintenance",plan.Str("requires"));
            } else if(route=="windows" || route=="startup" || route=="service") {
                var admin=Command(review,"Admin session",22,463,150);
                admin.BringToFront();
                admin.Click+=delegate { AdminSession(review); };
                var once=Command(review,"Allow once…",316,463,159); once.BringToFront();
                bool wud=plan.Str("setting")=="laterSchedule";
                var installed=ReviewedBroker();
                admin.Enabled=SessionBroker(installed) && (installed==BrokerPath(PolicyBrokerHash) || installed==BrokerPath(ProbeBrokerHash) || installed==BrokerPath(Schedule27BrokerHash) || installed==BrokerPath(SearchBrokerHash) || (installed==BrokerPath(EverythingBrokerHash) && plan.Str("key")!="searchService") ||
                    (installed==BrokerPath(ServiceBrokerHash) && (route!="service" || plan.Str("key")=="jellyfinService")) ||
                    (route!="service" && (!wud || installed==BrokerPath(ScheduleBrokerHash))));
                if(wud && plan.Yes("requiresRunner27")) admin.Enabled=installed==BrokerPath(PolicyBrokerHash) || installed==BrokerPath(ProbeBrokerHash) || installed==BrokerPath(Schedule27BrokerHash);
                if(wud && plan.Yes("requiresRelayProbe")) admin.Enabled=installed==BrokerPath(PolicyBrokerHash) || installed==BrokerPath(ProbeBrokerHash);
                if(wud && plan.Yes("requiresRpPolicy")) admin.Enabled=installed==BrokerPath(PolicyBrokerHash);
                once.Enabled=admin.Enabled;
                once.Click+=async delegate {
                    once.Enabled=admin.Enabled=false;
                    try {
                        var broker=ReviewedBroker();
                        if(!SessionBroker(broker) || broker!=installed) return;
                        RequestBroker(broker,true);
                        using(var progress=new BusyLine(rollback,"Waiting for the broker…",rollback.Height)) await Task.Delay(1500);
                        if(!review.IsDisposed) review.DialogResult=DialogResult.Retry;
                    } catch(System.ComponentModel.Win32Exception ex) {
                        rollback.Text=ex.NativeErrorCode==1223?"UAC canceled. Nothing changed.":"Windows could not start the broker.";
                    } finally { if(!review.IsDisposed) once.Enabled=admin.Enabled=true; }
                };
                rollback.Text=once.Enabled?"Allow once requests UAC for this change. Admin session covers one hour.":
                    route=="service"?"Install the updated Windows broker for "+plan.Str("name")+" service actions.":
                    wud?"Schedule changes need the updated Windows broker. Preview only.":
                    "Install the current broker for one-action access and Jellyfin boot delay.";
            }
            var again=Command(review,"Recheck",mediaGroup?22:184,463,118);
            again.BringToFront(); again.DialogResult=DialogResult.Retry;
            return review;
        }
        var approve=Command(review,trial?"Test and restore":tracking?(stop?"Stop tracking":"Adopt observed"):"Approve this plan",278,463,177); approve.BringToFront(); Accent(approve);
        approve.Enabled=changes.RowCount>0;
        if(training) {
            back.Visible=false;
            review.Controls.OfType<Button>().First(b=>b.Tag==exact).Visible=false;
            approve.Click+=delegate { review.Dispose(); TourAction(); };
            review.Shown+=delegate { approve.Focus(); };
            return review;
        }
        if(route=="deploy" || route=="restart" || route=="power" || route=="config" || route=="memory" || repair) {
            rollback.Text="Type "+plan.Str("name")+" to confirm."+(route=="power" || reconcile?"":" Failed checks trigger rollback when safe.");
            var confirm=new TextBox {AccessibleName=repair?"Confirm task name":route=="config" && !plan.ContainsKey("members")?"Confirm service name":(route=="restart" || route=="power" || route=="memory")?"Confirm container name":"Confirm project name",BackColor=Paper,ForeColor=Ink,MaxLength=128};
            confirm.SetBounds(D(200),D(468),D(205),D(30)); review.Controls.Add(confirm); confirm.BringToFront();
            approve.Left=D(412); approve.Width=D(145); approve.Text=reconcile?"Record result":plan.Items("fileChanges").Length>1?"Save files":plan.ContainsKey("volumeBackup")?"Restore copy":repair?(plan.Str("action")=="restore"?"Restore file":"Apply repair"):plan.ContainsKey("recreate")?"Deploy now":route=="memory"?"Apply limits":route=="config"?"Save file":route=="restart"?"Apply policy":route=="power"?Sentence(plan.Str("action")):plan.Map("after").Count==0?"Remove stack":"Deploy";
            approve.Enabled=false;
            confirm.TextChanged+=delegate { approve.Enabled=confirm.Text==plan.Str("name") && changes.RowCount>0; };
            approve.Click+=delegate { approval["confirm"]=confirm.Text; };
        }
        approve.DialogResult=DialogResult.OK;
        var copy=Command(review,"Copy fingerprint",22,463,170); copy.BringToFront();
        copy.Click+=delegate {
            try { Clipboard.SetText(approval.Str("fingerprint")); copy.Text="Copied"; }
            catch(System.Runtime.InteropServices.ExternalException) { copy.Text="Try again"; }
        };
        return review;
    }
    async Task<bool> Confirm(Form parent,string caption,string route,Obj approval,string impact,Func<Task<Obj>> recheck=null,string folder=null) {
        while(true) {
            DialogResult choice;
            using(var review=ApprovalSheet(caption,route,approval,impact,folder)) choice=review.ShowDialog(parent);
            if(!approval.Map("plan").Yes("previewOnly")) {
                if(choice!=DialogResult.OK) return false;
                break;
            }
            if(choice!=DialogResult.Retry || recheck==null) return false;
            parent.Enabled=false;
            try {
                using(var progress=new BusyLine(parent,"Rechecking "+caption+"…",D(40)))
                    approval=await recheck();
            }
            finally { if(!parent.IsDisposed) parent.Enabled=true; }
            if(parent.IsDisposed || !parent.Visible) return false;
        }
        parent.Enabled=false;
        try {
            Obj response;
            try {
                using(var progress=new BusyLine(parent,"Applying and checking "+caption+"…",D(40)))
                    response=await Api((route=="startup" || route=="path"?"windows":route)+"/apply",approval);
            } catch(ApiError) { throw; }
            catch(Exception ex) {
                if(!parent.IsDisposed) MessageBox.Show(parent,
                    (ex is OperationCanceledException?"The request timed out.":"No change receipt was received.")+
                    " The change may have taken effect. Check History and the current value before trying again.",
                    caption+" · Outcome unknown",MessageBoxButtons.OK,MessageBoxIcon.Warning);
                return false;
            }
            if(response.ContainsKey("receipts")) {
                var receipts=response.Rows("receipts").ToArray();
                if(route=="latency" || route=="ram" || route=="watch") {
                    MessageBox.Show(parent,receipts.Length+" local rules updated. See History to review or restore the group.",route=="watch"?"Service alerts":route=="ram"?"RAM alerts":"Latency alerts");
                    return true;
                }
                string lines=String.Join(Environment.NewLine,receipts.Select(r=>(route=="compose"?r.Str("target").Substring(8):ReceiptName(r.Str("target")))+"  ·  "+r.Str("outcome")+"  #"+r.Str("id")));
                if(route=="windows" || route=="media") { MessageBox.Show(parent,lines,route=="media"?"Media preferences":"User preferences"); return true; }
                if(caption.StartsWith("Stage ") && MessageBox.Show(parent,lines+"\n\nPreview restoration of the previous overrides?",
                    "Staging receipts",MessageBoxButtons.YesNo,MessageBoxIcon.Information,MessageBoxDefaultButton.Button2)==DialogResult.Yes) {
                    var undo=approval.Map("plan").Rows("changes").Select(item=>new {target=item.Str("target"),source=item.Str("source"),
                        values=item.Map("before"),version=receipts.Single(r=>r.Str("target")==item.Str("target")).Get("id")}).ToArray();
                    Obj reversal;
                    using(var progress=new BusyLine(parent,"Checking previous Compose overrides…",D(40)))
                        reversal=await Api("compose/preview",new {changes=undo});
                    parent.Enabled=true;
                    await Confirm(parent,"Restore previous overrides","compose",reversal,"Review the restoration before saving.");
                } else if(!caption.StartsWith("Stage ")) MessageBox.Show(parent,lines,"Restoration receipts");
                return true;
            }
            MessageBox.Show(parent,(route=="winget" && response.Str("outcome")=="Verified"?"Worker file verified. Check the next scheduled run.":response.Str("outcome","Saved"))+"   ·   "+response.Str("id",response.Str("revision",response.Str("version"))),
                "Change receipt",MessageBoxButtons.OK,MessageBoxIcon.Information);
            return true;
        } finally { if(!parent.IsDisposed) parent.Enabled=true; }
    }
}
