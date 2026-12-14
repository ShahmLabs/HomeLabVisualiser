using System;
using System.Linq;
using System.Windows.Forms;
using Obj = System.Collections.Generic.Dictionary<string,object>;

partial class Dashboard {
    readonly ComboBox board=new ComboBox { DropDownStyle=ComboBoxStyle.DropDownList,AccessibleName="Operations view",Visible=false };
    string Board { get { return page=="Operations"?board.Text:""; } }
    void CreateOperations() {
        board.Items.AddRange(new[]{"Scheduled tasks","Task verification","Maintenance review","Workloads","WUD updates",
            "Container resources","Service reliability","Dependencies","Storage and backups","Scripts","Recent changes","Collectors"});
        board.SelectedIndex=0;
        toolbar.Controls.Add(board);
        board.SelectionChangeCommitted+=delegate { if(page=="Operations") { Navigate(page); board.Focus(); } };
    }
    static string DateLabel(string value) {
        DateTime time;
        return DateTime.TryParse(value,Inv,System.Globalization.DateTimeStyles.AssumeLocal,out time) && time.Year>=1970?
            time.ToLocalTime().ToString("dd MMM  HH:mm:ss"):"—";
    }
    Obj IncidentRun(Obj incident,Obj node) {
        if(node.Str("kind")!="execution" || !CurrentIncident(incident)) return null;
        return Sources.Map("Events").Map("runs").Rows(node.Str("name"))
            .FirstOrDefault(r=>r.Str("correlation")==node.Str("correlation"));
    }
    static string SchedulerResult(Obj task,bool details=false) {
        string raw=task.Str("lastResult","—"),label;
        switch(raw) {
            case "0x00000000": label="Exit 0"; break;
            case "0x00041301": label="Running"; break;
            case "0x00041303": label="Never run"; break;
            case "0x80070002": label="File missing"; break;
            case "0x800710E0": label="Refused"; break;
            default: return raw;
        }
        return details?label+"    ·    "+raw:label;
    }
    static string TaskResult(string raw,bool explain=false) {
        uint code;
        if(!UInt32.TryParse(raw,out code) || (code & 0xffff0000)!=0x80070000 || (code & 65535)==0) return raw;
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
        return bytes>=1073741824?(bytes/1073741824).ToString("0.##")+" GiB":(bytes/1048576).ToString("0.##")+" MiB";
    }
    async void ReadOperation(string path,bool run=false) {
        int token=++generation;
        secondary.Enabled=false;
        footer.Text="Reading "+Board+"…";
        try {
            var data=await Api(path,run?new {run=true}:null);
            if(token!=generation || IsDisposed) return;
            extra=data;
            Populate();
        } catch(Exception ex) {
            if(token==generation && !IsDisposed) footer.Text=ex is ApiError?ex.Message:"Read failed. Check the collector and refresh.";
        } finally {
            if(token==generation && !IsDisposed) Actions();
        }
    }
    void OperationRows() {
        if(Board=="Collectors") {
            Columns("","Collector","Status","Observed","Duration","Components","Links","Error");
            grid.Columns[2].FillWeight=154; grid.Columns[5].FillWeight=64;
            foreach(var p in Sources.OrderBy(p=>Fresh(p.Key)).ThenByDescending(p=>(p.Value as Obj).Num("durationMs"))) {
                var s=(Obj)p.Value;
                string duration=s.Get("durationMs")==null?"—":s.Num("durationMs")<1000?s.Str("durationMs")+" ms":
                    (s.Num("durationMs")/1000).ToString("0.##")+" s";
                Row("source/"+p.Key,s,p.Key,!Fresh(p.Key)?s.Yes("pending")?"Pending":"Stale":s.Yes("reused")?"Cached":"Current",
                    When(s.Get("observed")),duration,s.Map("nodes").Count.ToString(),s.Items("edges").Length.ToString(),s.Str("error","—"));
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
            Row("baseline",extra,"WUD policy",extra.Str("baseline"),extra.Str("unresolved")+" unresolved attempts",stamp);
            foreach(var p in extra.Map("markers")) {
                var marker=(Obj)p.Value;
                Row("marker/"+p.Key,marker,p.Key,marker.Str("state"),marker.Str("label","—"),stamp);
            }
            foreach(var p in extra.Map("locks")) Row("lock/"+p.Key,extra,p.Key,Val(p.Value),"File presence only",stamp);
            foreach(var p in extra.Map("gates")) {
                var gate=(Obj)p.Value;
                Row("gate/"+p.Key,gate,Brands.ContainsKey(p.Key)?Brands[p.Key]:Sentence(p.Key),gate.Get("closed")==null?"Unknown":gate.Yes("closed")?"Closed":"Open",
                    gate.Str("active","Unknown")+" active",stamp);
            }
            var tasks=extra.Map("tasks");
            foreach(var n in tasks.Rows("busy")) Row("busy/"+n.Str("name"),n,DisplayName(n.Str("name")),n.Str("state"),"Busy task",stamp);
            foreach(var n in extra.Rows("rows")) Row("policy/"+n.Str("name"),n,nodes.ContainsKey(n.Str("uid"))?ComponentName(nodes.Map(n.Str("uid"))):n.Str("name"),
                Sentence(n.Str("state")),Words(n.Str("policy")),stamp);
            return;
        }
        var items=nodes.Select(p=>new {id=p.Key,n=(Obj)p.Value}).OrderByDescending(p=>p.n.Yes("review")).ThenBy(p=>p.n.Str("name"));
        if(Board=="Scheduled tasks") {
            Columns("","Task","State","Last result","Last run","Next run","Source");
            grid.Columns[3].FillWeight=121; grid.Columns[4].FillWeight=121;
            foreach(var task in extra.Rows("rows")) Row("broker/"+task.Str("name"),task,DisplayName(task.Str("name")),
                task.Str("state"),SchedulerResult(task),DateLabel(task.Str("lastRun")),DateLabel(task.Str("nextRun")),"Broker");
        } else if(Board=="Task verification") {
            Columns("","Task","Last outcome","Runs","Review","Last event");
            grid.Columns[1].FillWeight=168; grid.Columns[4].FillWeight=125;
        } else if(Board=="Service reliability") Columns("","Container","Score","Running","Stable","Probe","Dependencies");
        else if(Board=="Container resources") Columns("","Container","CPU","RAM","RAM cap","Reserved","RAM alert");
        else if(Board=="Dependencies") Columns("","Container","Dependency","Kind","State","Source");
        else if(Board=="Storage and backups") Columns("","Storage","Kind","Capacity","Free","State","Restore test");
        else if(Board=="Workloads") Columns("","Workload","Kind","Status","Source","Observed");
        else if(Board=="Scripts") Columns("","Script","Analysis","Commands","Try blocks","Operations");
        else Columns("","Service","Registry report","Policy","Observed");
        foreach(var p in items) {
            var n=p.n;
            string kind=n.Str("kind"),name=ComponentName(n),source=owners.Str(p.id),state=Sentence(State(p.id));
            string observed=When(Sources.Map(source).Get("observed"));
            if(Board=="Scheduled tasks" && kind=="task") {
                Row(p.id,n,name,state,SchedulerResult(n),DateLabel(n.Str("lastRun")),DateLabel(n.Str("nextRun")),source);
            } else if(Board=="Task verification" && kind=="execution") {
                Row(p.id,n,name,state,n.Str("retainedRuns"),n.Str("failedRuns"),When(n.Get("lastEvent")));
            } else if(Board=="Workloads" && new[]{"device","model","controller","coordinator"}.Contains(kind)) {
                Row(p.id,n,name,Sentence(kind),state,source,observed);
            } else if(Board=="WUD updates" && (kind=="update" || kind=="coordinator")) {
                Row(p.id,n,name,state,Words(n.Str("policy","—")),observed);
            } else if(Board=="Scripts" && kind=="script") {
                Row(p.id,n,name,Fresh(source)?n.Str("analysis","—"):"Stale",n.Str("commandCount","—"),n.Str("tryBlocks","—"),Val(n.Get("operations")));
            } else if(Board=="Storage and backups" && new[]{"drive","disk","backup"}.Contains(kind)) {
                Row(p.id,n,name,Sentence(kind),Capacity(n.Get("Size")),Capacity(n.Get("FreeSpace")),state,n.Str("restoreTest","—"));
            } else if(Board=="Service reliability" && kind=="container") {
                var summary=snapshot.Map("summaries").Map(p.id);
                Func<string,string> ratio=delegate(string key) {
                    var samples=summary.Map("reliability").Map(key);
                    return samples.Count==0?"—":samples.Str("passed")+" / "+samples.Str("total");
                };
                Row(p.id,n,name,Percent(summary,"score"),ratio("running"),ratio("stable"),ratio("probe"),ratio("dependencies"));
            } else if(Board=="Container resources" && kind=="container") {
                var sample=Fresh("Stats") && Fresh("Docker")?Stats.Map("samples").Map(p.id):null;
                var rule=Stats.Map("pressure").Map(p.id).Map("after");
                var limits=n.Map("limits");
                Row(p.id,n,name,Percent(sample,"cpu"),Percent(sample,"memory"),limits.Str("memory")=="0"?"Uncapped":Capacity(limits.Get("memory")),
                    Capacity(limits.Get("reservation")),sample==null?"Unknown":rule.Count==0?"Off":
                    rule.Num("limit")!=limits.Num("memory")?"Paused":Percent(rule,"threshold"));
            } else if(Board=="Dependencies" && kind=="container") {
                foreach(var e in Sources.Map("Docker").Rows("edges").Where(e=>e.Str("a")==p.id && e.Str("relation")=="depends on")) {
                    string target=e.Str("b");
                    Row(p.id,n,name,ComponentName(nodes.Map(target)),Sentence(nodes.Map(target).Str("kind")),Sentence(State(target)),"Docker");
                }
            }
        }
    }
    void OperationDetail(Form f,Action<string,string> add,Obj n) {
        if(Board=="Maintenance review") {
            var tasks=extra.Map("tasks");
            add("Windows scan",When(tasks.Get("windows"))); add("Broker scan",When(tasks.Get("broker")));
            add("Runner",tasks.Str("runner"));
            add("Lock status","A marker alone does not establish an active lock or permission to deploy.");
        }
        foreach(string key in new[]{"principal","runLevel","logonType","timeout","overlap","missed","retryCount","triggers",
            "trigger","binding","checkVersion","definition","analysis","operations","sha256","parameters","device","context",
            "transition","workloads","availability","training","availableForBrief","residency","gates","reportsChecked","waitTimeouts",
            "waitingFor","policy","receipt","archive","recovery","runtime","integrity","restoreTest","sharedDrive"})
            if(n.Get(key)!=null) add(LabelFor(key),Val(n.Get(key)));
        if(n.Get("allocatedVRAM")!=null) add("Allocated VRAM",Capacity(n.Get("allocatedVRAM")));
        if(n.Str("kind")!="execution" && n.Str("kind")!="task") return;
        var source=Sources.Map("Events");
        var runs=source.Map("runs").Rows(n.Str("name")).ToArray();
        add("Scheduler",runs.Length==0?"No retained events.":"Scheduler events alone cannot confirm application success.");
        if(source.Get("gap")!=null) add("Last event log gap",When(source.Get("gap")));
        if(runs.Length==0) return;
        var events=DetailPage(f,"Timeline","Time","Event","Record","Result");
        events.SetBounds(D(22),D(170),D(682),D(267));
        events.Columns[0].FillWeight=128; events.Columns[1].FillWeight=165;
        foreach(DataGridViewColumn c in events.Columns) c.SortMode=DataGridViewColumnSortMode.NotSortable;
        var picker=new ComboBox {DropDownStyle=ComboBoxStyle.DropDownList,AccessibleName="Task run",Visible=false};
        picker.SetBounds(D(22),D(131),D(508),D(30));
        var review=new CheckBox {Text="Needs review",AutoSize=true,Visible=false};
        review.Location=new System.Drawing.Point(D(546),D(133));
        f.Controls.AddRange(new Control[]{picker,review});
        var issues=runs.Where(r=>r.Items("holds").Length>0 || new[]{"Action needs review","Start failed","Terminated"}.Contains(r.Str("outcome"))).ToArray();
        events.VisibleChanged+=delegate {
            picker.Visible=events.Visible;
            review.Visible=events.Visible && issues.Length>0 && issues.Length<runs.Length;
        };
        Obj[] choices=runs;
        picker.SelectedIndexChanged+=delegate {
            events.Rows.Clear();
            if(picker.SelectedIndex<0) return;
            var run=choices[picker.SelectedIndex];
            foreach(var e in run.Rows("events").Concat(run.Rows("holds")).OrderBy(e=>e.Num("at"))) {
                string raw=e.Str("result"),code=TaskResult(raw);
                int i=events.Rows.Add(When(e.Num("at")/1000),e.Str("label",e.Str("category")),e.Str("record"),code);
                if(raw!=code) events.Rows[i].Cells[3].ToolTipText=TaskResult(raw,true)+"\nEvent value  "+raw;
            }
            events.ClearSelection();
        };
        Action list=delegate {
            picker.Items.Clear();
            choices=review.Checked?issues:runs;
            foreach(var run in choices) {
                var first=run.Rows("events").FirstOrDefault();
                string time=When((run.Get("start")!=null?run.Num("start"):first.Num("at"))/1000);
                string result=run.Items("holds").Length>0?"Sync hold":run.Str("outcome");
                string duration=run.Get("durationMs")==null?"":"    ·    "+(run.Num("durationMs")/1000).ToString("0.##")+" s";
                picker.Items.Add(time+"    ·    "+result+duration);
            }
            picker.SelectedIndex=Math.Max(0,Array.FindIndex(choices,r=>r.Str("correlation")==n.Str("correlation")));
        };
        review.CheckedChanged+=delegate { list(); };
        list();
    }
}
