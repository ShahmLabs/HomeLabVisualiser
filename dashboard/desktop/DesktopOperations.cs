using System;
using System.Linq;
using System.Windows.Forms;
using Obj = System.Collections.Generic.Dictionary<string,object>;

partial class Dashboard {
    readonly ComboBox board=new ComboBox { DropDownStyle=ComboBoxStyle.DropDownList,AccessibleName="Operations view",Visible=false };
    readonly Timer activityTimer=new Timer {Interval=1000};
    string Board { get { return page=="Operations"?board.Text:""; } }
    Obj UpdateMatch(string id) {
        if(!Fresh("WUD") || !Fresh("Docker")) return null;
        return Sources.Map("WUD").Rows("edges").FirstOrDefault(e=>e.Str("a")==id &&
            e.Str("relation")=="same container name" && nodes.ContainsKey(e.Str("b")));
    }
    void CreateOperations() {
        board.Items.AddRange(new[]{"Scheduled tasks","Task verification","Maintenance review","Workloads","WUD updates",
            "Container resources","Service reliability","Dependencies","Storage and backups","Scripts","Recent changes","Docker activity","Collectors"});
        board.SelectedIndex=0;
        toolbar.Controls.Add(board);
        board.SelectionChangeCommitted+=delegate { if(page=="Operations") { if(training) TourNavigate(page); else Navigate(page); board.Focus(); } };
        activityTimer.Tick+=delegate {
            if(Visible && Enabled && WindowState!=FormWindowState.Minimized && Board=="Docker activity")
                ReadOperation("activity",automatic:true);
        };
        FormClosed+=delegate { activityTimer.Dispose(); };
    }
    static string DateLabel(string value,bool year=false,bool compact=false) {
        DateTime time;
        return DateTime.TryParse(value,Inv,System.Globalization.DateTimeStyles.AssumeLocal,out time) && time.Year>=1970?
            time.ToLocalTime().ToString(year?"dd MMM yyyy  HH:mm:ss":compact?"dd MMM HH:mm":"dd MMM  HH:mm:ss"):"—";
    }
    Obj IncidentRun(Obj incident,Obj node) {
        if(node.Str("kind")!="execution" || !CurrentIncident(incident)) return null;
        return Sources.Map("Events").Map("runs").Rows(node.Str("name"))
            .FirstOrDefault(r=>r.Str("correlation")==node.Str("correlation"));
    }
    static string ScriptAnalysis(Obj node) {
        return node.Str("analysis","—").Replace("VBScript literal paths","VBScript paths").Replace("Outside allowed roots","Outside scope");
    }
    static string UpdatePolicy(string mode) {
        int suffix=mode.IndexOf(" · ",StringComparison.Ordinal);
        if(suffix>0) return UpdatePolicy(mode.Substring(0,suffix))+mode.Substring(suffix);
        switch(mode) {
            case "AutomaticRequestedNotEnabled": return "Auto updates off";
            case "CustomSourcePending": return "Source pending";
            case "CustomUpstream": return "Custom upstream";
            case "ManualRegistry": return "Manual registry";
            case "LocalSource": return "Local source";
            default: return Words(mode);
        }
    }
    static string SchedulerResult(Obj task,bool details=false) {
        string raw=task.Str("lastResult","—"),label;
        switch(raw) {
            case "0x00000000": label="Exit 0"; break;
            case "0x00041300": label="Ready"; break;
            case "0x00041302": label="Disabled"; break;
            case "0x00041306": label="Terminated"; break;
            case "0x00041325": label="Queued"; break;
            case "0x80070005": label="Access denied"; break;
            case "0x00041301": label="Running"; break;
            case "0x00041303": label="Never run"; break;
            case "0x80070002": label="File missing"; break;
            case "0x80070003": label="Path missing"; break;
            case "0x80070032": label="Unsupported"; break;
            case "0x800700B7": label="Already exists"; break;
            case "0x80040154": label="Unregistered"; break;
            case "0x80040111": label="COM unavailable"; break;
            case "0x800710E0": label="Refused"; break;
            case "0x8007042B": label="Process terminated"; break;
            case "0x8007045B": label="Shutting down"; break;
            default:
                uint code;
                if(!raw.StartsWith("0x") || !UInt32.TryParse(raw.Substring(2),System.Globalization.NumberStyles.HexNumber,
                        System.Globalization.CultureInfo.InvariantCulture,out code)) return raw;
                label=code<=255?"Exit "+code:"Other result";
                if(!details && code>255) return "Code "+raw;
                if(details && (code & 0xffff0000)==0x80070000)
                    label=new System.ComponentModel.Win32Exception((int)(code & 65535)).Message;
                break;
        }
        return details?label+"    ·    "+raw+(task.ContainsKey("resultHint")?"\n"+task.Str("resultHint"):""):label;
    }
    static string TaskResult(string raw,bool explain=false) {
        uint code;
        if(!UInt32.TryParse(raw,out code)) return raw;
        if(code<=255) return "Exit "+code;
        if((code & 0xffff0000)!=0x80070000 || (code & 65535)==0) return raw;
        string hex="0x"+code.ToString("X8");
        return explain?hex+"    ·    "+new System.ComponentModel.Win32Exception((int)(code & 65535)).Message:hex;
    }
    static string RunError(Obj run) {
        return run.Rows("events").Where(e=>e.Get("result")!=null).Select(e=>e.Str("result"))
            .LastOrDefault(v=>v!="" && v!="0")??"";
    }
    static string Capacity(object value) {
        if(value==null) return "—";
        double bytes=Convert.ToDouble(value);
        if(bytes>=1099511627776d) return (bytes/1099511627776d).ToString("0.##")+" TiB";
        if(bytes>=1073741824) return (bytes/1073741824).ToString("0.##")+" GiB";
        if(bytes>=1048576) return (bytes/1048576).ToString("0.##")+" MiB";
        return bytes>=1024?(bytes/1024).ToString("0.##")+" KiB":bytes.ToString("0")+" B";
    }
    static Obj ServiceCheck(Obj service,string key) {
        var row=service.Map(key);
        double age=Now-row.Num("observed");
        return age>=-5 && age<=900?row:new Obj();
    }
    bool readingActivity;
    async void ReadOperation(string path,bool run=false,bool automatic=false) {
        if(automatic && (readingActivity || loading!=null && !loading.IsDisposed)) return;
        int token=++generation;
        var progress=automatic?null:BeginRead(path=="schedules"?"Checking access to protected schedules…":
            run?"Running "+Board+" checks…":"Loading "+Board+"…");
        if(path=="activity") readingActivity=true;
        if(!automatic) {
            secondary.Enabled=false;
            footer.Text="Reading "+Board+"…";
        }
        try {
            if(path=="schedules") {
                var state=await Api("startup",null,true);
                if(token!=generation || IsDisposed) return;
                if(!state.Yes("broker") || state.Str("sessionMode")=="single") {
                    using(var sheet=AdminSheet(schedules:true)) {
                        if(sheet.ShowDialog(this)!=DialogResult.OK) {
                            if(token==generation && !IsDisposed) footer.Text="Protected schedules were not refreshed.";
                            return;
                        }
                    }
                    if(token!=generation || IsDisposed) return;
                }
            }
            var data=await Api(path,run?new {run=true}:null);
            if(token!=generation || IsDisposed) return;
            if(automatic && !extra.Yes("stale") && Json.Encode(data)==Json.Encode(extra)) return;
            extra=data;
            Populate();
        } catch(Exception ex) {
            if(token==generation && !IsDisposed) {
                if(path=="verification") { extra=new Obj(); Populate(); footer.Text="Checks unavailable. Showing retained samples only."; }
                else if(path=="activity") { extra["stale"]=true; Populate(); }
                else footer.Text=ex is ApiError?ex.Message:"Read failed. Check the collector and refresh.";
            }
        } finally {
            if(progress!=null) progress.Dispose();
            if(token==generation && !IsDisposed) {
                if(path=="activity") readingActivity=false;
                if(!automatic) Actions();
            }
        }
    }
    static string EventDelay(Obj item) {
        double ms=item.Num("delayMs");
        if(item.Get("delayMs")==null) return "—";
        if(ms<0) return "Clock ahead";
        return ms<1000?ms+" ms":ms<60000?(ms/1000).ToString("0.#")+" s":(ms/60000).ToString("0.#")+" min";
    }
    static string EventName(string action) {
        switch(action) {
            case "create":return "Created";
            case "destroy":return "Removed";
            case "start":return "Started";
            case "stop":return "Stopped";
            case "die":return "Exited";
            case "restart":return "Restarted";
            case "oom":return "Out of memory";
            case "pause":return "Paused";
            case "unpause":return "Resumed";
            case "rename":return "Renamed";
            default:return Sentence(action.Replace("health_status: ","Probe "));
        }
    }
    void CollectorFooter() {
        if(training || disconnected || snapshotReadMs<0) return;
        var reads=snapshot.Map("apiTimings").Map("read");
        footer.Text="Fetch   "+snapshotReadMs+" ms";
        if(collectorUpdateMs>=0) footer.Text+="    ·    Rows ready   "+collectorUpdateMs+" ms";
        if(reads.Get("p95Ms")!=null) footer.Text+="    ·    Read P95   "+reads.Str("p95Ms")+" ms";
        if(reads.Get("samples")!=null) footer.Text+="    ·    "+reads.Str("samples")+" reads    ·    "+reads.Str("errors")+" errors";
    }
    static string CollectorTime(Obj source,string key) {
        if(source.Yes("pending") || source.Yes("reused") || source.Get("error")!=null || source.Get("waitMs")==null || source.Get(key)==null) return "—";
        return source.Num(key)<1000?source.Str(key)+" ms":(source.Num(key)/1000).ToString("0.##")+" s";
    }
    void OperationRows() {
        if(Board=="Dependencies") {
            Columns("","Dependency","Kind","Count","Used by","Evidence");
            grid.Columns[0].FillWeight=175; grid.Columns[2].FillWeight=52;
            grid.Columns[3].FillWeight=180; grid.Columns[4].FillWeight=87;
            foreach(var group in snapshot.Rows("dependencies").OrderByDescending(g=>g.Items("consumers").Length)
                       .ThenBy(g=>ComponentName(nodes.Map(g.Str("uid"))))) {
                string uid=group.Str("uid");
                if(!nodes.ContainsKey(uid)) continue;
                var node=nodes.Map(uid);
                var ids=group.Items("consumers").Cast<string>().ToArray();
                var names=ids.Where(nodes.ContainsKey).Select(k=>ComponentName(nodes.Map(k))).OrderBy(k=>k).ToArray();
                bool stale=disconnected || !Fresh(owners.Str(uid)) || !group.Items("collectors").Cast<string>().All(Fresh)
                    || ids.Any(k=>!nodes.ContainsKey(k) || !Fresh(owners.Str(k)));
                string users=String.Join(", ",names.Take(2))+(names.Length>2?"  +"+(names.Length-2):"");
                var relations=group.Items("relations");
                int inferred=relations.Count(r=>new[]{"proxies to","path on","matches A template"}.Contains((string)r));
                string evidence=stale?"Stale":inferred==0?Val(group.Get("collectors")):inferred==relations.Length?"Inferred":"Mixed";
                Row(uid,node,ComponentName(node),KindName(node.Str("kind")),ids.Length.ToString(),users,evidence);
                rows.Last().searchable=String.Join(" ",names)+" "+Val(group.Get("relations"));
            }
            return;
        }
        if(Board=="Collectors") {
            Columns("","Collector","Status","Observed","Run time","CPU","Wait","Nodes","Links","Error");
            grid.Columns[8].Visible=Sources.Values.Cast<Obj>().Any(s=>s.Get("error")!=null);
            grid.Columns[0].FillWeight=122; grid.Columns[2].FillWeight=154;
            grid.Columns[3].MinimumWidth=D(90);
            grid.Columns[4].ToolTipText="Processor time for the check and its direct child processes";
            grid.Columns[6].FillWeight=grid.Columns[7].FillWeight=64;
            foreach(var p in Sources.OrderBy(p=>Fresh(p.Key)).ThenByDescending(p=>(p.Value as Obj).Num("durationMs"))) {
                var s=(Obj)p.Value;
                Row("source/"+p.Key,s,p.Key,!Fresh(p.Key)?s.Yes("pending")?"Pending":"Stale":s.Yes("reused")?"Cached":"Current",
                    When(s.Get("observed")),CollectorTime(s,"durationMs"),CollectorTime(s,"cpuMs"),CollectorTime(s,"waitMs"),
                    s.Map("nodes").Count.ToString(),s.Items("edges").Length.ToString(),s.Str("error","—"));
            }
            return;
        }
        if(Board=="Docker activity") {
            Columns("","Container","Event","Received","Delay");
            grid.Columns[1].FillWeight=160; grid.Columns[2].FillWeight=135;
            foreach(var e in extra.Rows("events").Concat(extra.Rows("notices"))
                    .OrderByDescending(r=>r.Num(r.ContainsKey("reason")?"lastSeen":"received"))) {
                if(e.ContainsKey("reason")) {
                    string count=e.Num("occurrences")>1?"  ×"+e.Str("occurrences"):"";
                    Row("notice/"+e.Str("sequence"),e,"Event stream",e.Str("reason")+count,When(e.Get("lastSeen")),"—");
                } else {
                    string uid=e.Str("uid"),id=uid.StartsWith("container:")?uid.Substring(10):uid;
                    string name=nodes.ContainsKey(uid)?ComponentName(nodes.Map(uid)):"ID "+id.Substring(0,Math.Min(id.Length,12));
                    Row("docker/"+e.Str("sequence"),e,name,EventName(e.Str("action")),When(e.Get("received")),EventDelay(e));
                }
            }
            return;
        }
        if(Board=="Recent changes") {
            Columns("","Component","Change","Source","Observed");
            foreach(var e in snapshot.Rows("events"))
                Row("change/"+e.Str("sequence"),e,DisplayName(e.Str("name")),Sentence(e.Str("change")),e.Str("source"),When(e.Get("observed")));
            return;
        }
        if(Board=="Maintenance review") {
            Columns("","Check","Result","Evidence","Checked");
            grid.Columns[0].FillWeight=190; grid.Columns[1].FillWeight=142; grid.Columns[2].FillWeight=190; grid.Columns[3].FillWeight=118;
            string stamp=When(extra.Get("checked"));
            if(extra.Count==0) return;
            string attempts=extra.Get("unresolved")==null?"Attempt history unavailable":
                extra.Str("unresolved")+(extra.Num("unresolved")==1?" unresolved attempt":" unresolved attempts");
            Row("baseline",extra,"WUD policy",extra.Str("baseline"),attempts,stamp);
            var tasks=extra.Map("tasks");
            var waits=tasks.Rows("reportedWaits").ToArray();
            foreach(var wait in waits) Row("wait/"+wait.Str("name"),wait,
                WaitName(wait.Str("name")),
                wait.Str("state"),"WUD wait in "+wait.Str("named")+" of "+wait.Str("attempts")+" attempts",When(wait.Get("observed")));
            foreach(var p in extra.Map("markers")) {
                var marker=(Obj)p.Value;
                Row("marker/"+p.Key,marker,p.Key,marker.Str("state")=="Present"?"Marker present":marker.Str("state"),marker.Str("label","—"),stamp);
            }
            foreach(var p in extra.Map("locks")) {
                string state=Val(p.Value);
                Row("lock/"+p.Key,extra,p.Key,state,state=="Sharing conflict"?"File in use":
                    state=="Access denied"?"Check permissions":state=="Readable"?"Read access at check":
                    state=="Present"?"File presence only":"Check lock file",stamp);
            }
            foreach(string key in new[]{"photoprism","hevc","whisper","gateway"}) {
                var gate=extra.Map("gates").Map(key);
                Row("gate/"+key,gate,GateName(key),GateState(gate),
                    gate.Get("active")==null?"Not reported":gate.Str("active")+" active",stamp);
            }
            foreach(var n in tasks.Rows("busy")) {
                string leaf=n.Str("name").Split('\\').Last();
                if(waits.Any(w=>w.ContainsKey("observed") && String.Equals(w.Str("name"),leaf,StringComparison.OrdinalIgnoreCase))) continue;
                Row("busy/"+n.Str("name"),n,DisplayName(n.Str("name")),n.Str("state"),"Busy task",stamp);
            }
            foreach(var n in extra.Rows("rows")) Row("policy/"+n.Str("name"),n,nodes.ContainsKey(n.Str("uid"))?ComponentName(nodes.Map(n.Str("uid"))):n.Str("name"),
                Sentence(n.Str("state","Not observed")),UpdatePolicy(n.Str("policy")),stamp);
            return;
        }
        bool updates=Board=="WUD updates";
        var items=nodes.Select(p=>new {id=p.Key,n=(Obj)p.Value})
            .OrderByDescending(p=>updates && p.n.Str("kind")=="coordinator")
            .ThenBy(p=>Board=="Storage and backups" && p.n.Str("kind")=="volume")
            .ThenByDescending(p=>p.n.Yes("review")).ThenBy(p=>p.n.Str("name"));
        if(Board=="Scheduled tasks") {
            Columns("","Task","State","Last result","Last run","Next run","Source");
            grid.Columns[2].MinimumWidth=D(104);
            grid.Columns[5].MinimumWidth=D(83);
            grid.Columns[3].MinimumWidth=grid.Columns[4].MinimumWidth=D(113);
            grid.Columns[3].FillWeight=grid.Columns[4].FillWeight=120;
            foreach(var task in extra.Rows("rows")) Row("broker/"+task.Str("name"),task,DisplayName(task.Str("name")),
                task.Str("state"),SchedulerResult(task),DateLabel(task.Str("lastRun"),compact:true),DateLabel(task.Str("nextRun"),compact:true),"Broker");
        } else if(Board=="Task verification") {
            Columns("","Task","Last outcome","Runs","Review","Last event","Definition");
            grid.Columns[0].FillWeight=180; grid.Columns[1].FillWeight=174;
            grid.Columns[2].FillWeight=60; grid.Columns[4].FillWeight=133; grid.Columns[5].FillWeight=110;
        } else if(Board=="Service reliability") {
            Columns("","Container","Score","Running","Readiness","Access","Config","Backup");
            grid.Columns[0].FillWeight=188; grid.Columns[1].FillWeight=78;
            grid.Columns[2].FillWeight=110; grid.Columns[3].FillWeight=110;
        }
        else if(Board=="Container resources") {
            Columns("","Container","CPU","RAM used","RAM %","Peak 1h","RAM cap","Reserved","Alert");
            if(sortField==null) { sortField="RAM used"; reverse=true; }
            grid.Columns[0].FillWeight=194;
            grid.Columns[2].FillWeight=112;
            grid.Columns[7].FillWeight=68;
            grid.Columns[5].FillWeight=92;
            grid.Columns[6].Visible=Fresh("Docker") && nodes.Values.OfType<Obj>().Any(n=>n.Str("kind")=="container" && n.Map("limits").Num("reservation")>0);
        }
        else if(Board=="Storage and backups") {
            Columns("","Storage","Kind","Size","Free","State","Restore test");
            grid.Columns[0].FillWeight=174;
            grid.Columns[1].FillWeight=112;
            grid.Columns[2].FillWeight=116; grid.Columns[3].FillWeight=116;
            grid.Columns[4].FillWeight=114; grid.Columns[5].FillWeight=112;
        }
        else if(Board=="Workloads") Columns("","Workload","Kind","Status","Source","Last evidence");
        else if(Board=="Scripts") {
            Columns("","Script","Analysis","Tasks","Mentions","Calls","Operations");
            grid.Columns[0].FillWeight=196; grid.Columns[1].FillWeight=152; grid.Columns[3].FillWeight=112;
            grid.Columns[2].FillWeight=64; grid.Columns[4].FillWeight=60; grid.Columns[5].FillWeight=134;
        }
        else {
            Columns("","Service","Last result","Policy","Docker now","WUD update");
            grid.Columns[0].FillWeight=160; grid.Columns[1].FillWeight=108; grid.Columns[2].FillWeight=119;
        }
        foreach(var p in items) {
            var n=p.n;
            string kind=n.Str("kind"),name=ComponentName(n),source=owners.Str(p.id),state=Sentence(State(p.id));
            if(Board=="Scheduled tasks" && kind=="task") {
                Row(p.id,n,name,state,SchedulerResult(n),DateLabel(n.Str("lastRun"),compact:true),DateLabel(n.Str("nextRun"),compact:true),source);
            } else if(Board=="Task verification" && kind=="execution") {
                string binding=n.Str("binding");
                string status=!Fresh("Windows") || !Fresh("Events")?"Stale":binding=="Matched at observation"?"Matched":
                    binding=="Changed since observation"?"Changed":binding=="Partial definition"?"Partial":"Unavailable";
                var latest=Sources.Map("Events").Map("runs").Rows(n.Str("name")).FirstOrDefault();
                var log=latest==null?null:latest.Map("hevc");
                bool worker=log!=null && log.Count>0 && !n.Yes("review");
                if(n.Str("state")=="Action returned zero" && n.Str("workerResult")=="Does not wait") state="Worker result unknown";
                Row(p.id,n,name,worker?log.Str("label"):n.Yes("review") && !n.Yes("scanReview")?state:n.Str("scanResult",state),n.Str("retainedRuns"),n.Str("failedRuns"),
                    worker?When(log.Num("at")/1000):When(n.Get("lastEvent")),status);
            } else if(Board=="Workloads" && new[]{"device","model","controller","coordinator"}.Contains(kind)) {
                Row(p.id,n,name,Sentence(kind),state,source,When(kind=="coordinator"?n.Get("finished"):Sources.Map(source).Get("observed")));
            } else if(Board=="WUD updates" && (kind=="update" || kind=="coordinator")) {
                var match=kind=="update"?UpdateMatch(p.id):null;
                string docker=kind=="coordinator"?"—":match==null?"Unknown":Sentence(State(match.Str("b")));
                if(match!=null && docker=="Running") {
                    docker=Sentence(nodes.Map(match.Str("b")).Str("health","running"));
                    if(match.Yes("startedAfterReport") && (docker=="Running" || docker=="Healthy")) docker="Started later";
                }
                Row(p.id,n,name,state,UpdatePolicy(n.Str("policy","—")),docker,Fresh("WUD")?n.Str("apiUpdate","—"):"Stale");
            } else if(Board=="Scripts" && kind=="script") {
                string analysis=ScriptAnalysis(n);
                Row(p.id,n,name,Fresh(source)?analysis:"Stale",n.Str("directTasks","—"),n.Str("mentionedBy","—"),
                    n.Str("commandCount","—"),n.Items("operations").Length>0?Val(n.Get("operations")):n.Str("workerResult","—"));
            } else if(Board=="Storage and backups" && kind=="vhdx") {
                Row(p.id,n,name,"VHDX · "+n.Str("hostVolume"),Capacity(n.Get("allocatedBytes")),"—",state,"—");
            } else if(Board=="Storage and backups" && kind=="volume" && n.Str("state")!="Referenced") {
                Row(p.id,n,name,"Docker volume","—","—",state,"—");
            } else if(Board=="Storage and backups" && kind=="backup" && n.Yes("originals")) {
                var stamp=DateTimeOffset.FromUnixTimeSeconds((long)n.Num("namedAt")).LocalDateTime;
                Row(p.id,n,"Originals · "+stamp.ToString("dd MMM"),"External copy","—","—",Fresh("Docker")?state:"Stale",n.Str("restoreTest","—"));
            } else if(Board=="Storage and backups" && kind=="backup" && n.Get("location")!=null) {
                var modified=DateTimeOffset.FromUnixTimeSeconds((long)n.Num("modified")).LocalDateTime;
                Row(p.id,n,"PhotoPrism · "+modified.ToString("dd MMM"),n.Str("location")+" copy","—","—",state,n.Str("restoreTest","—"));
            } else if(Board=="Storage and backups" && new[]{"drive","disk","backup"}.Contains(kind)) {
                if(kind=="drive" && Fresh(source)) {
                    state=n.Str("health",state);
                    if(n.Num("slowQueueSamples")>=2) state+=" · Slow I/O";
                    if(n.Items("letters").Length>0) name=String.Join(" ",n.Items("letters").Cast<string>().OrderBy(v=>v))+"   "+name;
                }
                Row(p.id,n,name,Sentence(kind),Capacity(n.Get("Size")),Capacity(n.Get("FreeSpace")),state,n.Str("restoreTest","—"));
            } else if(Board=="Service reliability" && kind=="container") {
                var summary=snapshot.Map("summaries").Map(p.id);
                Func<string,string> ratio=delegate(string key) {
                    var samples=summary.Map("reliability").Map(key);
                    return samples.Count==0?"—":samples.Str("passed")+" / "+samples.Str("total");
                };
                var checks=Fresh("Docker")?extra.Map("services").Map(p.id):new Obj();
                var prefs=checks.Map("preferences");
                string access=checks.Yes("privileged")?"Privileged":checks.Yes("dockerSocket")?"Socket":
                    checks.Get("privileged")==null?"—":"2 clear";
                string config=prefs.Num("differs")>0?"Drift":prefs.Num("matches")>0?prefs.Str("matches")+(prefs.Num("matches")==1?" match":" matches"):"—";
                var backup=ServiceCheck(checks,"backup");
                var sql=ServiceCheck(checks,"sqlPair");
                string copy=backup.Count>0?backup.Str("status"):sql.Count>0?"SQL "+sql.Str("status"):"—";
                string readiness=summary.Map("reliability").ContainsKey("probe")?"probe":"endpoint";
                Row(p.id,n,name,Percent(summary,"score"),ratio("running"),ratio(readiness),access,config,copy);
            } else if(Board=="Container resources" && kind=="container") {
                var sample=Fresh("Stats") && Fresh("Docker")?Stats.Map("samples").Map(p.id):null;
                var rule=Stats.Map("pressure").Map(p.id).Map("after");
                var limits=Fresh("Docker")?n.Map("limits"):null;
                double peak=snapshot.Map("trends").Items(p.id).OfType<object[]>()
                    .Where(t=>t.Length==3 && t[2]!=null && Convert.ToDouble(t[0])>=Now-3600)
                    .Select(t=>Convert.ToDouble(t[2])).DefaultIfEmpty(-1).Max();
                Row(p.id,n,name,Percent(sample,"cpu"),Capacity(sample.Get("usedBytes")),Percent(sample,"memory"),
                    peak<0?"—":peak.ToString("0.##")+"%",limits.Str("memory")=="0"?"Uncapped":Capacity(limits.Get("memory")),
                    Capacity(limits.Get("reservation")),sample==null || sample.Count==0?"Unknown":rule.Count==0?"Off":
                    rule.Num("limit")!=limits.Num("memory")?"Paused":Percent(rule,"threshold"));
            }
        }
    }
    static string TaskDuration(string raw) {
        if(raw=="") return "—";
        try {
            var span=System.Xml.XmlConvert.ToTimeSpan(raw);
            if(span==TimeSpan.Zero) return "0 s";
            if(span.Ticks%TimeSpan.TicksPerSecond!=0) return raw;
            return String.Join(" ",new[]{span.Days+" d",span.Hours+" h",span.Minutes+" min",span.Seconds+" s"}
                .Where(part=>!part.StartsWith("0 ")));
        } catch(FormatException) { return raw; }
        catch(OverflowException) { return raw; }
    }
    void CleanupCheck(Table table,Obj check) {
        if(!Fresh("Windows") || check.Count==0) return;
        if(check.ContainsKey("coordinator"))
            Fact(table,"Coordinator file",check.Str("coordinator")=="Repaired"?"Repair installed    ·    Run result tracked separately":check.Str("coordinator"));
        if(check.Items("blockers").Length==0)
            Fact(table,"Next 2 hours","No conflict seen among "+check.Str("checked")+" jobs. Recheck before stopping Docker.");
        foreach(var job in check.Rows("blockers")) {
            string detail=job.Str("reason");
            if(job.ContainsKey("lastRun")) detail+=" since "+DateLabel(job.Str("lastRun"),true);
            if(job.ContainsKey("nextRun")) detail+=" at "+DateLabel(job.Str("nextRun"),true);
            Fact(table,"Wait · "+job.Str("task"),detail);
        }
    }
    void CleanupWindow(Table table,Obj window) {
        if(!Fresh("Windows") || window.Count==0) return;
        Fact(table,"Cleanup start",DateLabel(window.Str("nextRun"),true)+"    ·    2 h limit");
        foreach(var job in window.Rows("overlaps")) Fact(table,"Also scheduled",job.Str("time")+"    "+job.Str("task"));
        if(window.ContainsKey("candidate")) {
            Fact(table,"Start-time gap",window.Str("candidate")+" local time    ·    "+window.Str("marginMinutes")+" min from other starts");
            if(window.Items("observedOverlap").Length>0)
                Fact(table,"Overlap today",String.Join(", ",window.Items("observedOverlap"))+" ran into this window. Choose a different time or coordinate a pause.");
            if(Fresh("Events") && window.ContainsKey("historyAt")) {
                foreach(var run in window.Rows("recentOverlap"))
                    Fact(table,"Past overlap",run.Str("task")+"    ·    "+When(run.Get("start"))+" – "+When(run.Get("end")));
                if(window.Yes("noGapAtObservedDurations"))
                    Fact(table,"Estimated risk","None of "+window.Str("candidateCount","the tested")+" slots fit if the longest runs repeat.");
                else if(window.Items("projectedOverlap").Length>0 && window.Items("recentOverlap").Length==0)
                    Fact(table,"Estimated overlap",String.Join(", ",window.Items("projectedOverlap"))+" could run into this slot.");
                var coordinated=window.Map("coordinateHevc");
                if(coordinated.Count>0) Fact(table,"Coordinate HEVC",coordinated.Str("time")+" would require moving the "+
                    coordinated.Str("trigger")+" HEVC start"+(coordinated.Yes("previousDay")?" the night before":"")+". Other jobs may still overlap.");
                Fact(table,"History coverage",window.Str("jobsWithHistory")+" of "+window.Str("peerCount")+" jobs with recorded durations in the last 7 days"+
                    (window.ContainsKey("historyGap")?"    ·    Event gap detected":""));
                if(window.ContainsKey("alternative"))
                    Fact(table,"Also check",window.Map("alternative").Str("time")+"    ·    No overlap in the available runs");
            }
            Fact(table,"Before rescheduling","Check active jobs and maintenance holds. No time is confirmed free.");
        }
    }
    void TaskSchedule(Form f,Obj task) {
        var schedule=DetailPage(f,Fresh("Windows") && (task.ContainsKey("cleanupWindow") || task.Map("cleanupCheck").Items("blockers").Length>0)?"Conflicts":"Current schedule");
        Fact(schedule,"Windows scan",Fresh("Windows")?When(Sources.Map("Windows").Get("observed")):"Stale");
        CleanupCheck(schedule,task.Map("cleanupCheck"));
        CleanupWindow(schedule,task.Map("cleanupWindow"));
        foreach(var trigger in task.Rows("schedule")) {
            string kind=Words(trigger.Str("kind"));
            string enabled=trigger.Get("enabled")==null?"Unknown":trigger.Yes("enabled")?"Enabled":"Disabled";
            string start=DateLabel(trigger.Str("start"),true),repeat=TaskDuration(trigger.Str("repeat"));
            Fact(schedule,kind,enabled+(start=="—"?"":"   ·   from "+start)+(repeat=="—"?"":"   ·   every "+repeat));
            var style=schedule.Rows[schedule.Rows.Count-1].Cells[1].Style;
            style.ForeColor=style.SelectionForeColor=Table.ValueColor("Enabled",enabled);
        }
        if(task.Items("schedule").Length==0) Fact(schedule,"Triggers","None reported");
        string overlap=task.Str("overlap");
        Fact(schedule,"If already running",overlap=="IgnoreNew"?"Skip new run":overlap=="Parallel"?"Run in parallel":
            overlap=="Queue"?"Queue next run":overlap=="StopExisting"?"Stop existing run":"Unknown");
        string timeout=TaskDuration(task.Str("timeout"));
        Fact(schedule,"Time limit",timeout=="0 s"?"Unlimited":timeout);
        if(task.Num("retryCount")>0) Fact(schedule,"Retries",task.Str("retryCount"));
        if(task.Yes("catchUp")) Fact(schedule,"Missed start","Run when available");
        if(task.Yes("networkRequired")) Fact(schedule,"Network","Required");
        if(task.Yes("idleRequired")) Fact(schedule,"Idle computer","Required");
    }
    static string GateName(string key) {
        if(key=="whisper") return "WhisperSubs";
        if(key=="gateway") return "Ollama gateway";
        return Brands.ContainsKey(key)?Brands[key]:Sentence(key);
    }
    static string GateState(Obj gate) {
        return gate.Get("closed")==null?"Unknown":gate.Yes("closed")?"Gate closed":"Gate open";
    }
    static void ReceiptEvidence(Action<string,string> add,Obj item,bool reviewed) {
        string receipt=item.Str("receipt",reviewed?"No receipt":"Unknown");
        add("Update receipt",receipt=="RollbackHealthy"?"Healthy after rollback":receipt);
        if(item.ContainsKey("started")) add("Update attempt",ArchiveTime(item.Get("started")));
        add("Running image",item.Str("runtime"));
        add("Recovery image",item.Str("recovery"));
        add("Data archive",item.Str("archive"));
        if(item.ContainsKey("database")) add("Archived database",item.Str("database")+"    ·    App startup untested");
    }
    void DefenderEvidence(Action<string,string> add,Obj run) {
        var stop=run.Map("defenderStop");
        if(stop.Count==0) return;
        add("Scheduled quick scan","Stopped · "+stop.Str("reason"));
        if(stop.ContainsKey("laterCompleted")) add("Later quick scan","Completed · "+When(stop.Get("laterCompleted")));
        add("Defender records",stop.Str("startRecord")+" → "+stop.Str("stopRecord"));
    }
    static void ControllerEvidence(Action<string,string> add,Obj n) {
        if(n.ContainsKey("profile")) add("Model profile",n.Str("profile")=="large" && n.Yes("qwen4")?"35B":AwacValue("awacProfile",n.Get("profile")));
        if(n.ContainsKey("requestedProfile")) add("Requested profile",n.Str("requestedProfile")=="large" && n.Yes("qwen4")?"35B":AwacValue("awacProfile",n.Get("requestedProfile")));
        if(n.ContainsKey("placementStable")) add("Model placement",n.Yes("placementStable")?"Stable":"Not stable");
        if(n.ContainsKey("pressureHold")) add("Memory pressure hold",Val(n.Get("pressureHold")));
        foreach(var pair in n.Map("policy")) add(LabelFor(pair.Key),AwacValue(pair.Key,pair.Value));
        foreach(string workload in n.Items("workloads")) add("Workload",workload);
        add("Kuma maintenance",n.Str("maintenance")=="Kuma inactive"?"Inactive":n.Str("maintenance"));
    }
    void OperationDetail(Form f,Action<string,string> add,Obj n) {
        if(Board=="Collectors") {
            add("Observed",When(n.Get("observed")));
            add("Error",n.Str("error"));
            add("Run time",CollectorTime(n,"durationMs"));
            add("Wait",CollectorTime(n,"waitMs"));
            return;
        }
        if(Board=="Recent changes") {
            add("Source",n.Str("source"));
            add("Observed",When(n.Get("observed")));
            add("Change",Sentence(n.Str("change")));
            foreach(string side in new[]{"before","after"}) {
                var link=n.Map(side);
                if(link.Count==0) continue;
                add(Sentence(side),LinkMatch(link));
                add("Peer ID",link.Str("peer"));
            }
            if(n.ContainsKey("before")) add("Evidence","Inferred from collector matches at scan time.");
            return;
        }
        if(Board=="Docker activity") {
            if(n.ContainsKey("reason")) {
                add("First seen",When(n.Get("observed")));
                add("Attempts",n.Str("occurrences"));
                add("Coverage","Events may be missing. Replays can repeat a rejected record.");
            } else {
                add("Docker time",When(n.Get("observed")));
                add("Sequence",n.Str("sequence"));
                add("Container ID",n.Str("uid").Replace("container:",""));
                add("Delay","Includes time spent waiting for replay and differences between clocks.");
                var delivery=extra.Map("delivery");
                if(delivery.Num("samples")>0) {
                    add("All containers",delivery.Str("samples")+" receipts since "+When(delivery.Get("firstReceipt")));
                    add("Receipt delay","Median "+delivery.Str("medianMs")+" ms    ·    P95 "+delivery.Str("p95Ms")+" ms    ·    Peak "+delivery.Str("peakMs")+" ms");
                    add("2 seconds or more",delivery.Str("atLeastTwoSeconds")+" receipts");
                }
                if(delivery.Num("clockAhead")>0) add("Clock ahead",delivery.Str("clockAhead")+" excluded from delay statistics");
            }
            return;
        }
        if(Board=="Maintenance review") {
            if(n.ContainsKey("reportedAt")) {
                add("Latest WUD wait",When(n.Get("reportedAt")));
                add("Task observation",n.ContainsKey("observed")?n.Str("source")+"    ·    "+When(n.Get("observed")):
                    n.Str("state")=="Ambiguous"?"Several tasks share this name.":"No matching task in the available scans.");
                add("Scheduled rule",!extra.Yes("runnerMatches")?"Runner unverified":
                    extra.Yes("mobileGuard") && n.Yes("skipNew") && n.Yes("unlimited") && n.Str("state")=="Running"?
                    "WUD checks the running mobile host and controller. Queued launches still block updates.":
                    n.Str("state")=="Running" || n.Str("state")=="Queued"?"Busy at observation. WUD waits while this state persists.":
                    "WUD waits for running or queued tasks. A single reading cannot confirm clearance.");
                if(n.Yes("skipNew") && n.Yes("unlimited"))
                    add("Task policy","Skip new launches while running. No time limit.");
                var instance=n.Map("instance");
                if(instance.Count>0) {
                    add("Skipped starts",instance.Str("skipped")+" in the latest sample for one running instance (event 322).");
                    add("Sample window",When(instance.Get("first"))+"   –   "+When(instance.Get("latest")));
                    if(n.Str("state")=="Running" && extra.Yes("runnerMatches") && !extra.Yes("mobileGuard"))
                        add("Next step","Review the WUD wait rule with the AWAC owner before scheduling another update.");
                }
            }
            if(n.ContainsKey("policy")) ReceiptEvidence(add,n,extra.ContainsKey("attempts"));
            if(n.ContainsKey("modified")) add("Marker modified",When(n.Get("modified")));
            foreach(var gate in n.Map("gates")) {
                var state=(Obj)gate.Value;
                add("Gate · "+GateName(gate.Key),GateState(state)+"    ·    "+state.Str("active","Unknown")+" active");
            }
            var tasks=extra.Map("tasks");
            add("Windows scan",When(tasks.Get("windows"))); add("Broker scan",When(tasks.Get("broker")));
            add("Runner",tasks.Str("runner"));
            add("Lock status","A sharing conflict cannot identify the holder. A readable file does not establish that maintenance is idle.");
        }
        if(n.Str("kind")=="task" && n.ContainsKey("schedule")) TaskSchedule(f,n);
        else if(n.ContainsKey("triggers")) {
            foreach(string key in new[]{"triggers","timeout","overlap","retryCount"})
                if(n.Get(key)!=null) add(LabelFor(key),Val(n.Get(key)));
        }
        if(n.Str("kind")=="execution") {
            var task=Sources.Map("Windows").Map("nodes").Values.OfType<Obj>().FirstOrDefault(item=>
                item.Str("kind")=="task" && String.Equals(item.Str("name"),n.Str("name"),StringComparison.OrdinalIgnoreCase));
            if(task!=null && task.ContainsKey("schedule")) TaskSchedule(f,task);
        }
        if(n.Str("kind")=="controller") ControllerEvidence(add,n);
        else if(n.Get("policy") is string) add("Policy",UpdatePolicy(n.Str("policy")));
        foreach(string key in new[]{"principal","runLevel","logonType","missed",
            "trigger","binding","checkVersion","definition","analysis","operations","sha256","parameters","quantization","device","context",
            "transition","availability","training","availableForBrief","residency",
            "integrity","restoreTest","sharedDrive"})
            if(n.Get(key)!=null) add(key=="runLevel"?"Run level":LabelFor(key),key=="analysis"?ScriptAnalysis(n):Val(n.Get(key)));
        if(n.Get("allocatedVRAM")!=null) add("Allocated VRAM",Capacity(n.Get("allocatedVRAM")));
        if(n.Str("kind")!="execution" && n.Str("kind")!="task") return;
        var source=Sources.Map("Events");
        var runs=source.Map("runs").Rows(n.Str("name")).ToArray();
        if(n.ContainsKey("lastResult")) add("Scheduler result",SchedulerResult(n,true));
        var packages=page!="Incidents" && page!="Overview" && runs.Any(r=>r.Items("upgradeFailures").Length>0 || r.Items("upgradeChecks").Length>0)?UpgradeTable(f):null;
        add("Scheduler",runs.Length==0?"No retained events.":"Scheduler events alone cannot confirm application success.");
        if(n.Get("workerResult")!=null) add("Launcher script",n.Str("workerResult"));
        if(source.Get("gap")!=null) add("Last event log gap",When(source.Get("gap")));
        if(runs.Length==0) return;
        DefenderEvidence(add,runs[0]);
        var skip=runs[0].Map("defenderSkip");
        if(skip.Count>0) {
            add("Defender",skip.Str("reason"));
            add("Defender records",skip.Str("startRecord")+" → "+skip.Str("stopRecord"));
        }
        if(n.ContainsKey("scanResult")) add("Sonarr log",n.Str("scanResult"));
        var latestLog=runs[0].Map("hevc");
        if(latestLog.Count>0) add("HEVC log",WorkerReading(latestLog,latestLog.Num("at")/1000));
        var events=DetailPage(f,"Timeline","Time","Event","Record","Result");
        events.AccessibleDescription="Task events in time order. Ctrl+Up and Ctrl+Down switch runs.";
        events.SetBounds(D(22),D(170),D(682),D(267));
        events.Columns[0].FillWeight=128; events.Columns[1].FillWeight=165;
        foreach(DataGridViewColumn c in events.Columns) c.SortMode=DataGridViewColumnSortMode.NotSortable;
        var picker=new ComboBox {DropDownStyle=ComboBoxStyle.DropDownList,AccessibleName="Task run",Visible=false};
        picker.SetBounds(D(22),D(131),D(508),D(30));
        var review=new CheckBox {Text="Needs review",AutoSize=true,Visible=false};
        review.Location=new System.Drawing.Point(D(546),D(133));
        f.Controls.AddRange(new Control[]{picker,review});
        f.KeyDown+=delegate(object sender,KeyEventArgs e) {
            if(!picker.Visible || picker.Items.Count==0 || !e.Control || (e.KeyCode!=Keys.Up && e.KeyCode!=Keys.Down)) return;
            picker.SelectedIndex=Math.Max(0,Math.Min(picker.Items.Count-1,picker.SelectedIndex+(e.KeyCode==Keys.Down?1:-1)));
            e.SuppressKeyPress=true;
        };
        var issues=runs.Where(r=>r.Items("holds").Length>0 || r.Yes("scanReview") || new[]{"Action needs review","Start failed","Terminated"}.Contains(r.Str("outcome"))).ToArray();
        EventHandler switchTab=delegate {
            picker.Visible=events.Visible || packages!=null && packages.Visible;
            review.Visible=picker.Visible && issues.Length>0 && issues.Length<runs.Length;
        };
        events.VisibleChanged+=switchTab;
        if(packages!=null) {
            packages.Bounds=events.Bounds;
            packages.VisibleChanged+=switchTab;
        }
        Obj[] choices=runs;
        picker.SelectedIndexChanged+=delegate {
            events.Rows.Clear();
            if(picker.SelectedIndex<0) return;
            var run=choices[picker.SelectedIndex];
            if(packages!=null) UpgradeRows(packages,run);
            var timeline=run.Rows("events").Concat(run.Rows("holds")).Concat(run.Rows("syncPasses"));
            timeline=timeline.Concat(run.Rows("sonarrLog").Select(e=>new Obj{{"at",e.Get("at")},{"label",e.Str("label")},{"record","Sonarr log"}}));
            var log=run.Map("hevc");
            if(log.Count>0) timeline=timeline.Concat(new[]{new Obj{{"at",log.Get("at")},{"label",log.Str("label")},{"record","HEVC log"}}});
            foreach(var e in timeline.OrderBy(e=>e.Num("at"))) {
                string raw=e.Str("result"),code=TaskResult(raw);
                int i=events.Rows.Add(When(e.Num("at")/1000),e.Str("label",e.Str("category")),e.Str("record"),code);
                if(e.ContainsKey("resultHint") || raw!=code) {
                    var cell=events.Rows[i].Cells[3];
                    cell.ToolTipText=e.Str("resultHint",TaskResult(raw,true))+"\nEvent value  "+raw;
                }
            }
            events.ClearSelection();
        };
        Action list=delegate {
            picker.Items.Clear();
            choices=review.Checked?issues:runs;
            foreach(var run in choices) {
                var first=run.Rows("events").FirstOrDefault();
                string time=When((run.Get("start")!=null?run.Num("start"):first.Num("at"))/1000);
                string result=run.Items("holds").Length>0?"Sync hold":run.Str("scanResult",run.Map("hevc").Str("label",run.Str("outcome")));
                string duration=run.Get("durationMs")==null?"":"    ·    "+(run.Num("durationMs")/1000).ToString("0.##")+" s";
                picker.Items.Add(time+"    ·    "+result+duration);
            }
            picker.SelectedIndex=latestLog.Count>0 && !n.Yes("review")?0:Math.Max(0,Array.FindIndex(choices,r=>r.Str("correlation")==n.Str("correlation")));
        };
        review.CheckedChanged+=delegate { list(); };
        list();
    }
}
