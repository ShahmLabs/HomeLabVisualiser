using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Windows.Forms;
using Obj = System.Collections.Generic.Dictionary<string,object>;

partial class Dashboard {
    sealed class Destination {
        public string name,location,index;
        public int priority;
        public Action open;
    }
    static Obj ReadNote(string id,Obj row) {
        if(row.Count==0) return new Obj();
        var data=ProtectedData.Unprotect(Convert.FromBase64String(row.Str("sealed")),Encoding.UTF8.GetBytes(id),DataProtectionScope.CurrentUser);
        return Json.Parse(Encoding.UTF8.GetString(data));
    }
    static readonly string[] MapLabels={"Family","Zone","Purpose"};
    void NotePage(Form f,string id,string name) {
        var tab=DetailPage(f,"Notes");
        tab.TabStop=false;
        var panel=new Panel {Visible=false,BackColor=Surface};
        var edit=new TextBox {AccessibleName="Operator note",Multiline=true,AcceptsReturn=true,MaxLength=1024,
            ScrollBars=ScrollBars.Vertical,ReadOnly=true};
        var info=Caption("Reading note…",Small,Hint);
        var save=ActionButton("Save note"); save.Enabled=false; Accent(save);
        panel.Controls.AddRange(new Control[]{edit,info,save});
        f.Controls.Add(panel); panel.BringToFront();
        var labels=MapLabels.Select(key=>new TextBox {AccessibleName=key,ReadOnly=true,MaxLength=48}).ToArray();
        for(int i=0;i<labels.Length;i++) {
            var title=Caption(MapLabels[i],Small,Hint);
            title.SetBounds(D(228*i),0,D(218),D(23));
            labels[i].SetBounds(title.Left,D(25),title.Width,D(28));
            panel.Controls.AddRange(new Control[]{title,labels[i]});
        }
        string original="",version="";
        Func<string> current=()=>Json.Encode(new {text=edit.Text,labels=labels.Select(t=>t.Text).ToArray()});
        Func<bool> empty=()=>String.IsNullOrWhiteSpace(edit.Text) && labels.All(t=>String.IsNullOrWhiteSpace(t.Text));
        bool loaded=false,loadingNote=false,saving=false;
        Action state=delegate {
            save.Enabled=loaded && !saving && current()!=original;
            save.Text=empty() && version!=""?"Delete note":"Save note";
        };
        tab.VisibleChanged+=async delegate {
            panel.Visible=tab.Visible;
            if(!tab.Visible) return;
            panel.Bounds=tab.Bounds;
            edit.SetBounds(0,D(64),panel.Width,panel.Height-D(118));
            info.SetBounds(0,panel.Height-D(44),panel.Width-D(150),D(44));
            save.SetBounds(panel.Width-D(132),panel.Height-D(40),D(132),D(36));
            if(loaded || loadingNote) return;
            loadingNote=true;
            try {
                var row=(await PopupRead(info,"Reading private notes and topology labels…","notes")).Map("notes").Map(id);
                if(f.IsDisposed || loaded) return;
                version=row.Str("version");
                var note=ReadNote(id,row);
                edit.Text=note.Str("text");
                foreach(var box in labels) { box.Text=note.Str(box.AccessibleName); box.ReadOnly=false; }
                original=current();
                loaded=true; edit.ReadOnly=false; state();
                info.ForeColor=Hint;
                info.Text="Optional topology labels and notes are private to this Windows account.";
                if(tab.Visible) edit.Focus();
            } catch(Exception) {
                if(!f.IsDisposed) { info.ForeColor=Amber; info.Text="Note unavailable. Check your Windows account and collector."; }
            } finally { loadingNote=false; }
        };
        foreach(var box in labels) {
            box.TextChanged+=delegate { state(); };
            box.KeyDown+=delegate(object sender,KeyEventArgs e) {
                if(e.Control && e.KeyCode==Keys.S) { e.SuppressKeyPress=true; save.PerformClick(); }
            };
        }
        edit.TextChanged+=delegate {
            state();
            if(loaded) { info.ForeColor=Hint; info.Text=edit.Text.Length+" / 1,024    ·    Ctrl+S to save"; }
        };
        edit.KeyDown+=delegate(object sender,KeyEventArgs e) {
            if(e.Control && e.KeyCode==Keys.S) { e.SuppressKeyPress=true; save.PerformClick(); }
        };
        save.Click+=async delegate {
            string text=edit.Text.Trim()==""?"":edit.Text;
            bool remove=empty();
            if(remove && version!="" && MessageBox.Show(f,"Delete this component note and its topology labels?","Operator note",
                MessageBoxButtons.YesNo,MessageBoxIcon.Question,MessageBoxDefaultButton.Button2)!=DialogResult.Yes) return;
            saving=true; edit.ReadOnly=true; state();
            var note=new Obj{{"name",name.Length>120?name.Substring(0,120):name},{"text",text}};
            foreach(var box in labels) {
                box.ReadOnly=true;
                if(box.Text.Trim()!="") note[box.AccessibleName]=box.Text.Trim();
            }
            try {
                string data=remove?"":Convert.ToBase64String(ProtectedData.Protect(
                    Encoding.UTF8.GetBytes(Json.Encode(note)),
                    Encoding.UTF8.GetBytes(id),DataProtectionScope.CurrentUser));
                var result=await PopupRead(info,remove?"Removing note and labels…":"Saving encrypted note and labels…","notes",new {uid=id,version,@sealed=data});
                if(f.IsDisposed) return;
                version=result.Str("version"); edit.Text=text;
                foreach(var box in labels) box.Text=note.Str(box.AccessibleName);
                original=current();
                foreach(var level in mapLevels)
                    if(MapLabels.Contains(level.key)) level.labels[id]=note.Str(level.key);
                if(MapLabels.Contains(groupBy)) mapLabels[id]=note.Str(groupBy);
                if(OverviewMap && (mapLevels.Count>0 || MapLabels.Contains(groupBy))) Populate();
                info.ForeColor=Sea; info.Text=remove?"Note removed":"Saved to this Windows account";
            } catch(Exception ex) {
                if(!f.IsDisposed) { info.ForeColor=Amber; info.Text=ex is ApiError?ex.Message:"Save unconfirmed. Copy your edits and reopen Notes."; }
            } finally {
                saving=false;
                if(!f.IsDisposed) { edit.ReadOnly=false; foreach(var box in labels) box.ReadOnly=false; state(); }
            }
        };
        f.FormClosing+=delegate(object sender,FormClosingEventArgs e) {
            if(e.CloseReason!=CloseReason.UserClosing) return;
            if(saving || (loaded && current()!=original && MessageBox.Show(f,"Discard your unsaved note changes?","Operator note",
                MessageBoxButtons.YesNo,MessageBoxIcon.Question,MessageBoxDefaultButton.Button2)!=DialogResult.Yes)) e.Cancel=true;
        };
    }
    void OpenNote(string id,string label) {
        if(nodes.ContainsKey(id)) {
            Navigate("Inventory",selectId:id);
            if(Selected!=null && Selected.id==id) { Inspect(Selected,"Notes"); return; }
        }
        using(var sheet=Details("Operator note",label,"Saved component is no longer in inventory.","","Inventory")) {
            NotePage(sheet,id,label);
            sheet.ShowDialog(this);
        }
    }
    void QuickFind() {
        using(var f=Sheet("Find in Homelab",469,topic:"Inventory")) {
            f.ClientSize=new Size(D(690),D(469));
            var query=new TextBox {AccessibleName="Find a component, note, variable, setting or view",MaxLength=128,Font=Section};
            query.SetBounds(D(20),D(18),D(650),D(32));
            var list=ReviewTable("Search results");
            list.SetBounds(D(20),D(61),D(650),D(334));
            list.Columns.Add("Name","Name"); list.Columns.Add("Location","Location");
            list.Columns[0].FillWeight=146;
            foreach(DataGridViewColumn column in list.Columns) column.SortMode=DataGridViewColumnSortMode.NotSortable;
            var info=Caption("",Small,Hint);
            info.SetBounds(D(20),D(412),D(411),D(35));
            f.Controls.AddRange(new Control[]{query,list,info});
            var cancel=Command(f,"Cancel",454,412,99); cancel.DialogResult=DialogResult.Cancel; f.CancelButton=cancel;
            var open=Command(f,"Open",563,412,107); Accent(open); f.AcceptButton=open;
            var items=new List<Destination>();
            Action<int,string,string,string,Action> add=(priority,name,location,aliases,action)=>items.Add(new Destination {
                priority=priority,name=name,location=location,index=name+" "+location+" "+aliases,open=action
            });
            if(ShowPageLink("Settings")) add(0,"Admin session","Windows","broker permissions",AdminSession);
            if(ShowPageLink("Inventory")) add(0,"Saved views","Inventory","bookmarks",ViewPicker);
            if(ShowPageLink("Operations")) foreach(string name in board.Items) add(0,name,"Operations","",()=>{ board.SelectedItem=name; Navigate("Operations"); });
            foreach(string key in nav.Keys.Where(ShowPageLink)) add(0,PageName(key),"Page","",()=>Navigate(key));
            var keys=new HashSet<string>(StringComparer.Ordinal);
            foreach(var p in nodes) {
                string id=p.Key;
                var node=(Obj)p.Value;
                string name=ComponentName(node).Replace(" | "," · "),kind=node.Str("kind");
                if(kind=="container" && ShowPageLink("Environment")) {
                    add(2,name,"Environment",node.Str("name")+" variables",()=>Navigate("Environment",ownerId:id));
                    if(ShowPageLink("Settings")) add(2,name,PageName("Settings"),node.Str("name")+" settings",()=>Navigate("Settings",ownerId:id));
                    foreach(string key in node.Items("environment").OfType<string>()) keys.Add(key);
                }
                string source=owners.Str(id);
                string location=Sentence(kind)+(Sentence(kind)==source?"":" · "+source);
                add(kind=="container"?1:kind=="monitor"?4:5,name,location,node.Str("name")+" "+id,()=>{
                    if(!nodes.ContainsKey(id)) { footer.Text="Component unavailable. Refresh inventory."; return; }
                    Navigate("Inventory",selectId:id);
                    if(Selected!=null && Selected.id==id) Inspect(Selected);
                });
            }
            foreach(var scope in Sources.Map("Windows").Map("environment").Keys)
                foreach(string key in Sources.Map("Windows").Map("environment").Items(scope).OfType<string>()) keys.Add(key);
            if(ShowPageLink("Environment")) foreach(string key in keys.OrderBy(k=>k)) add(3,key,"Environment · Variable","",()=>Navigate("Environment","="+key));
            string availability="",notesStatus="";
            bool requested=false;
            Action render=delegate {
                string term=query.Text.Trim();
                string[] words=term.Split(new[]{' '},StringSplitOptions.RemoveEmptyEntries);
                var results=term==""?items.Take(10):items.Where(item=>words.All(w=>item.index.IndexOf(w,StringComparison.OrdinalIgnoreCase)>=0))
                    .OrderBy(item=>item.name.Equals(term,StringComparison.OrdinalIgnoreCase)?0:1)
                    .ThenBy(item=>item.priority)
                    .ThenByDescending(item=>item.name.StartsWith(term,StringComparison.OrdinalIgnoreCase))
                    .ThenBy(item=>item.name)
                    .Take(60);
                list.Rows.Clear();
                foreach(var item in results) {
                    list.Rows[list.Rows.Add(item.name,item.location)].Tag=item;
                }
                open.Enabled=list.RowCount>0;
                info.Text=term==""?"Type to search across the dashboard":(list.RowCount==0?"No matches":list.RowCount==60?"First 60 matches · Refine your search":
                    list.RowCount==1?"1 result":list.RowCount+" results")+availability+notesStatus;
            };
            Action updateResults=delegate {
                var selected=list.CurrentRow==null?null:list.CurrentRow.Tag;
                bool preserve=list.CurrentCell!=null && (list.Focused || list.CurrentCell.RowIndex>0);
                render();
                if(preserve) foreach(DataGridViewRow row in list.Rows) if(row.Tag==selected) list.CurrentCell=row.Cells[0];
            };
            query.TextChanged+=async delegate {
                if(requested || query.Text.Trim()=="") { render(); return; }
                requested=true; render();
                var progress=new BusyLine(f,"Reading configuration fields…",info.Height);
                progress.Bounds=info.Bounds;
                try {
                    var data=page=="Settings" && extra.ContainsKey("rows")?extra:await Api("registry");
                    if(!f.Visible) return;
                    foreach(var row in data.Rows("rows")) {
                        string key=row.Str("key"),target=row.Str("target"),owner=row.Str("owner");
                        if(row.Str("adapter")=="compose") owner=ServiceName(owner.Split('/').Last())+" · Compose";
                        if(row.Str("adapter")=="ram") owner=ServiceName(owner);
                        if(row.Str("adapter")=="windows") owner+=" · "+row.Str("scope");
                        string label=LabelFor(key);
                        add(3,label,"Configuration · "+Sentence(owner),target+" "+key+" "+row.Str("scope"),
                            ()=>Navigate("Settings",label,selectId:target+"/"+key));
                    }
                    availability=data.Items("missing").Length>0?"    ·    Some fields unavailable":"";
                } catch(Exception) { availability="    ·    Configuration unavailable"; }
                finally { progress.Dispose(); }
                if(f.Visible) updateResults();
            };
            open.Click+=delegate {
                if(list.CurrentRow==null) return;
                var item=(Destination)list.CurrentRow.Tag;
                f.Close(); item.open();
            };
            list.CellDoubleClick+=delegate(object sender,DataGridViewCellEventArgs e) { if(e.RowIndex>=0) open.PerformClick(); };
            f.KeyPreview=true;
            f.KeyDown+=delegate(object sender,KeyEventArgs e) {
                if(e.KeyCode==Keys.Enter) open.PerformClick();
                else if(query.Focused && (e.KeyCode==Keys.Down || e.KeyCode==Keys.Up) && list.CurrentRow!=null) {
                    int next=list.CurrentRow.Index+(e.KeyCode==Keys.Down?1:-1);
                    if(next>=0 && next<list.RowCount) list.CurrentCell=list[0,next];
                } else return;
                e.SuppressKeyPress=true;
            };
            f.Shown+=async delegate {
                SendMessage(query.Handle,0x1501,(IntPtr)1,"Find a component, note, variable, setting or view");
                render(); query.Focus();
                try {
                    var notes=(await PopupRead(info,"Reading operator notes…","notes")).Map("notes");
                    if(!f.Visible) return;
                    foreach(var p in notes) {
                        string id=p.Key;
                        Obj note;
                        try { note=ReadNote(id,(Obj)p.Value); }
                        catch(CryptographicException) { continue; }
                        string label=nodes.ContainsKey(id)?ComponentName(nodes.Map(id)):note.Str("name");
                        add(2,label,nodes.ContainsKey(id)?"Operator note":"Note · Missing component",
                            "notes "+note.Str("text")+" "+String.Join(" ",MapLabels.Select(key=>note.Str(key))),()=>OpenNote(id,label));
                    }
                    var saved=await PopupRead(info,"Reading saved views…","views");
                    if(!f.Visible) return;
                    foreach(var view in saved.Rows("views")) {
                        string title=view.Str("name");
                        add(2,title,"Saved view","notes "+view.Str("note"),()=>ViewPicker(title));
                    }
                } catch(Exception) {
                    notesStatus="    ·    Notes or views unavailable";
                }
                if(f.Visible) updateResults();
            };
            f.ShowDialog(this);
        }
    }
    Obj viewFilter;
    bool showKinds;
    bool GroupInventory { get { return viewFilter==null && search.Text.Trim()==""; } }
    bool ScopedInventory { get { return page=="Inventory" && viewFilter.Str("kind")!="" && viewFilter.Str("provider")!=""; } }
    void InventoryKinds() {
        Columns("By kind","Component type","Count","Source","Collector","Observed");
        grid.Columns[0].FillWeight=160;
        grid.Columns[4].FillWeight=120;
        var groups=nodes.GroupBy(p=>new {kind=((Obj)p.Value).Str("kind"),source=owners.Str(p.Key)});
        foreach(var group in groups.OrderBy(g=>g.Key.source).ThenBy(g=>g.Key.kind)) {
            string source=group.Key.source,kind=group.Key.kind;
            string label=KindName(kind);
            var collector=Sources.Map(source);
            var view=new Obj{{"name",label},{"kind",kind},{"provider",source}};
            Row(source+"/"+kind,view,label,group.Count().ToString(),source,
                !Fresh(source)?"Stale":collector.Yes("reused")?"Cached":"Current",When(collector.Get("observed")));
        }
    }
    static string KindName(string kind) {
        switch(kind) {
            case "gpuEngine": return "GPU engine";
            case "bind": return "Bind mount";
            case "compose": return "Compose service";
            case "execution": return "Task run";
            case "group": return "Monitor group";
            case "task": return "Scheduled task";
            case "udp": return "UDP endpoint";
            case "listener": return "TCP listener";
            case "firewall": return "Firewall profile";
            case "dns": return "DNS record";
            case "proxy": return "Proxy route";
            case "wsl": return "WSL distribution";
            case "vhdx": return "Virtual disk";
            default: return Sentence(kind);
        }
    }
    static string StartupMode(Obj service) {
        return service.Str("start")=="Auto"?(service.Yes("delayed")?"Delayed auto":"Automatic"):service.Str("start","—");
    }
    static string CertificateName(Obj route) {
        if(!route.Yes("tls")) return "No TLS";
        return route.Get("hostnameMatches")==null?"Unknown":route.Yes("hostnameMatches")?"Matches":"Mismatch";
    }
    void InventoryRows() {
        string name=viewFilter.Str("name","All components");
        bool health=viewFilter.Str("health")!="";
        string status=health?"Health":"State",kind=ScopedInventory?viewFilter.Str("kind"):"";
        switch(kind) {
            case "": Columns(name,"Component","Kind","Source",status,"Observed"); break;
            case "process":
                Columns(name,
                    "Process","PID","CPU %","RAM","GPU %","VRAM","Read/s","Write/s");
                if(sortField==null) { sortField="CPU %"; reverse=true; }
                break;
            case "udp": Columns(name,"Local address","Process","PID","Ports","Port numbers"); break;
            case "listener": Columns(name,"Local address","Process","Port","PID","Scope"); break;
            case "firewall": Columns(name,"Profile","Active","Firewall","Default in","Default out","Allow rules","Block rules"); break;
            case "driver": Columns(name,"Driver",status,"Startup","Needs","Used by","Links"); break;
            case "service": Columns(name,"Service",status,"Startup","PID","Needs","Used by","Links"); break;
            case "task": Columns(name,"Task",status,"Last result","Next run"); break;
            case "container": Columns(name,"Container","State","Health","Restarts"); break;
            case "monitor": Columns(name,"Monitor",status,"Response","Heartbeat"); break;
            case "dns": Columns(name,"Wildcard","Configured address","TTL",status); break;
            case "proxy": Columns(name,"Hostname","Upstream","Port","Certificate name"); break;
            default: Columns(name,"Component",status); break;
        }
        grid.Columns[0].FillWeight=kind==""?268:220;
        if(kind=="udp" || kind=="listener") {
            grid.Columns[1].FillWeight=190;
            grid.Columns[2].FillWeight=grid.Columns[3].FillWeight=70;
            grid.Columns[4].FillWeight=175;
        }
        if(kind=="service") {
            grid.Columns[0].FillWeight=247; grid.Columns[2].FillWeight=124;
            grid.Columns[3].FillWeight=65; grid.Columns[4].FillWeight=70; grid.Columns[5].FillWeight=83;
        }
        if(kind=="") grid.Columns[3].FillWeight=grid.Columns[4].FillWeight=120;
        if(kind=="proxy" || kind=="dns") {
            grid.Columns[1].FillWeight=159; grid.Columns[2].FillWeight=62; grid.Columns[3].FillWeight=123;
        }
        if(kind=="task" || kind=="monitor") grid.Columns[grid.Columns.Count-1].FillWeight=126;
        var entries=nodes.Where(p=>kind=="" || (((Obj)p.Value).Str("kind")==kind && owners.Str(p.Key)==viewFilter.Str("provider")));
        foreach(var p in entries.OrderByDescending(p=>kind=="service" && Watched(p.Key)).ThenBy(p=>((Obj)p.Value).Str("kind")).ThenBy(p=>kind=="service"?ComponentName((Obj)p.Value):((Obj)p.Value).Str("name"))) {
            var n=(Obj)p.Value;
            string id=p.Key,label=ComponentName(n),state=Sentence(health?ViewState(id):State(id));
            string owner="—";
            if((kind=="udp" || kind=="listener") && n.ContainsKey("owner") && Fresh("Windows") && Fresh("Network")) {
                string pidLabel=" ("+n.Str("pid")+")";
                owner=ComponentName(nodes.Map(n.Str("owner")));
                if(owner.EndsWith(pidLabel)) owner=owner.Substring(0,owner.Length-pidLabel.Length);
            }
            switch(kind) {
                case "": Row(id,n,label,KindName(n.Str("kind")),owners.Str(id),state,When(Sources.Map(owners.Str(id)).Get("observed"))); break;
                case "udp":
                    var ports=n.Items("ports");
                    Row(id,n,n.Str("address",label),owner,n.Str("pid"),ports.Length.ToString(),
                        String.Join(", ",ports.Take(5))+(ports.Length>5?"  +"+(ports.Length-5):""));
                    break;
                case "firewall":
                    Row(id,n,label,n.ContainsKey("active")?(n.Yes("active")?"Yes":"No"):"—",state,n.Str("inbound","—"),
                        n.Str("outbound","—"),n.Str("allowRules","—"),n.Str("blockRules","—"));
                    break;
                case "listener":
                    Row(id,n,n.Str("address",label),owner,n.Str("port","—"),n.Str("pid"),n.Str("scope","—"));
                    break;
                case "process":
                    string suffix=" ("+n.Str("pid")+")";
                    if(label.EndsWith(suffix)) label=label.Substring(0,label.Length-suffix.Length);
                    var gpu=n.Map("gpu");
                    Func<Obj,string,int,string> amount=(item,key,unit)=>item.Get(key)==null?"—":(item.Num(key)/unit).ToString("0.0");
                    Row(id,n,label,n.Str("pid","—"),Percent(n,"cpuPercent"),amount(n,"workingSet",1048576),
                        Percent(gpu,"enginePercent"),amount(gpu,"dedicatedBytes",1048576),amount(n,"readBps",1024),amount(n,"writeBps",1024));
                    break;
                case "driver":
                    Row(id,n,label,state,StartupMode(n),n.Str("requires","—"),n.Str("dependents","—"),
                        !Fresh("Windows")?"Stale":n.Str("serviceCoverage")=="Observed"?"—":n.Str("serviceCoverage","Unknown"));
                    break;
                case "service":
                    Row(id,n,Watched(id)?label+" · Watched":label,state,StartupMode(n),n.Num("pid")>0?n.Str("pid"):"—",n.Str("requires","—"),n.Str("dependents","—"),
                        !Fresh("Windows")?"Stale":n.Str("serviceCoverage")=="Observed"?"—":n.Str("serviceCoverage","Unknown"));
                    break;
                case "task": Row(id,n,label,state,SchedulerResult(n),DateLabel(n.Str("nextRun"))); break;
                case "container": Row(id,n,label,Sentence(State(id)),Fresh("Docker")?ContainerProbe(id):"Stale",n.Str("restarts","—")); break;
                case "monitor": Row(id,n,label,state,State(id)!="up" || n.Get("pingMs")==null?"—":n.Str("pingMs")+" ms",When(n.Get("heartbeat"))); break;
                case "dns": Row(id,n,label,n.Str("address"),n.Str("ttl")+" s",state); break;
                case "proxy": Row(id,n,label,n.Str("upstream"),n.Str("port"),Fresh("Proxy")?CertificateName(n):"Stale"); break;
                default: Row(id,n,label,state); break;
            }
        }
        if(kind!="" && grid.Columns.Count==2) grid.Columns[1].Visible=rows.Any(r=>r.cells[1]!="—");
    }
    string restoreSelection="";
    string ViewState(string id) {
        var node=nodes.Map(id);
        return Fresh(owners.Str(id))?node.Str("health",node.Str("state","unknown")):"stale";
    }
    bool MatchesView(Entry row,string term) {
        if(viewFilter!=null) {
            if(viewFilter.Str("kind")!="" && row.record.Str("kind")!=viewFilter.Str("kind")) return false;
            if(viewFilter.Str("provider")!="" && owners.Str(row.id)!=viewFilter.Str("provider")) return false;
            if(viewFilter.Str("health")!="" && ViewState(row.id)!=viewFilter.Str("health")) return false;
        }
        if(term=="") return true;
        if(term.StartsWith("port:",StringComparison.OrdinalIgnoreCase)) {
            string port=term.Substring(5).Trim();
            return port!="" && (row.record.Str("kind")=="listener" && row.record.Str("port")==port ||
                row.record.Str("kind")=="udp" && row.record.Items("ports").Any(p=>p.ToString()==port));
        }
        if(row.searchable==null) row.searchable=String.Join(" ",row.cells)+" "+owners.Str(row.id)+" "+row.id+" "+Json.Encode(row.record)+" "+row.record.Str("name");
        return row.searchable.IndexOf(term,StringComparison.OrdinalIgnoreCase)>=0;
    }
    void ViewPicker() { ViewPicker(""); }
    void ViewPicker(string initial) {
        using(var f=ViewSheet(initial)) f.ShowDialog(this);
    }
    Form ViewSheet(string initial) {
        var f=Sheet("Inventory views",514,topic:"Saved views");
        var list=new ListBox {AccessibleName="Saved views",IntegralHeight=false,BorderStyle=BorderStyle.FixedSingle};
        list.SetBounds(D(21),D(20),D(547),D(113)); f.Controls.Add(list);
        var open=Command(f,"Open view",21,142,136); Accent(open);
        var remove=Command(f,"Remove",456,142,112);
        var query=new TextBox {AccessibleName="Search inventory",MaxLength=128};
        query.SetBounds(D(21),D(193),D(547),D(30)); f.Controls.Add(query);
        var fields=new[]{"kind","provider","health"};
        var boxes=fields.Select((field,i)=>{
            var b=new ComboBox {DropDownStyle=ComboBoxStyle.DropDownList,AccessibleName=field};
            b.FormattingEnabled=true;
            b.Format+=delegate(object sender,ListControlConvertEventArgs args) { args.Value=Sentence(Convert.ToString(args.ListItem)); };
            b.SetBounds(D(21+i*186),D(231),D(175),D(30));
            b.Items.Add(new[]{"All kinds","All sources","All health states"}[i]);
            var available=field=="kind"?nodes.Values.OfType<Obj>().Select(n=>n.Str("kind")):
                field=="provider"?Sources.Keys.AsEnumerable():nodes.Keys.Select(ViewState);
            foreach(var s in available.Where(s=>s!="").Distinct().OrderBy(s=>s)) b.Items.Add(s);
            f.Controls.Add(b); return b;
        }).ToArray();
        var name=new TextBox {AccessibleName="View name",MaxLength=80};
        name.SetBounds(D(21),D(275),D(547),D(30));
        var note=new TextBox {AccessibleName="Local notes",Multiline=true,ScrollBars=ScrollBars.Vertical,MaxLength=512};
        note.SetBounds(D(21),D(311),D(547),D(71));
        var info=Caption("",Small,Hint); info.SetBounds(D(21),D(386),D(548),D(54));
        f.Controls.AddRange(new Control[]{name,note,info});
        var filter=Command(f,"Apply filters",21,453,133);
        var save=Command(f,"Save as new",164,453,137);
        var close=Command(f,"Close",456,453,112); close.DialogResult=DialogResult.Cancel; f.CancelButton=close;
        var current=new Obj(viewFilter??new Obj());
        current["query"]=page=="Inventory"?search.Text:"";
        current["uid"]=Selected!=null && nodes.ContainsKey(Selected.id)?Selected.id:"";
        Obj[] saved=new Obj[0];
        Func<Obj> selected=()=>list.SelectedIndex<1?current:saved[list.SelectedIndex-1];
        Action state=delegate {
            bool ready=list.Enabled && list.SelectedIndex>=0;
            open.Enabled=remove.Enabled=ready && list.SelectedIndex>0;
            filter.Enabled=ready; save.Enabled=ready && name.Text.Trim()!="" && !saved.Any(s=>s.Str("name")==name.Text.Trim());
        };
        name.TextChanged+=delegate { state(); };
        list.SelectedIndexChanged+=delegate {
            var view=selected();
            for(int i=0;i<fields.Length;i++) {
                string value=view.Str(fields[i]);
                if(value!="" && !boxes[i].Items.Contains(value)) boxes[i].Items.Add(value);
                boxes[i].SelectedIndex=value==""?0:boxes[i].Items.IndexOf(value);
            }
            query.Text=view.Str("query"); name.Text=view.Str("name"); note.Text=view.Str("note");
            string id=view.Str("uid");
            info.ForeColor=Hint;
            info.Text=(id==""?"No pinned component":nodes.ContainsKey(id)?ComponentName(nodes.Map(id)):"Saved selection unavailable")+
                "   ·   Saved locally. Keep credentials out of filters and notes.";
            state();
        };
        Func<Obj> draft=delegate {
            var result=new Obj{{"name",name.Text.Trim()},{"uid",selected().Str("uid")},{"note",note.Text},{"query",query.Text}};
            for(int i=0;i<fields.Length;i++) result[fields[i]]=boxes[i].SelectedIndex>0?(string)boxes[i].SelectedItem:"";
            return result;
        };
        if(training) {
            current["query"]="Cedar";
            current["kind"]="container"; current["provider"]="Docker"; current["name"]="";
            list.Items.Add("Current selection"); list.SelectedIndex=0;
            info.Text="Practice only. This view stays in the sample inventory.";
            f.Shown+=delegate { name.Focus(); };
            save.Click+=delegate {
                if(!String.Equals(name.Text.Trim(),Lesson[2],StringComparison.OrdinalIgnoreCase)) {
                    tourHint.Text="Name the view "+Lesson[2]+" and choose Save as new."; name.Focus(); name.SelectAll(); return;
                }
                saved=new[]{draft()};
                list.Items.Add(saved[0].Str("name")); list.SelectedIndex=1;
                name.ReadOnly=true;
                info.Text="Saved in the sample inventory.";
                tourHint.Text="Choose Open view to run the saved filter against the sample inventory.";
                open.Focus();
            };
            open.Click+=delegate {
                var view=selected();
                f.Dispose();
                Navigate("Inventory",view.Str("query"),view);
                TourAction();
            };
            return f;
        }
        open.Click+=delegate {
            var view=selected();
            f.Close(); Navigate("Inventory",view.Str("query"),view);
        };
        list.DoubleClick+=delegate { if(open.Enabled) open.PerformClick(); };
        filter.Click+=delegate {
            var view=draft(); view["name"]="Filtered inventory";
            f.Close(); Navigate("Inventory",view.Str("query"),view);
        };
        EventHandler update=async delegate(object sender,EventArgs e) {
            if(sender==remove && MessageBox.Show(f,"Remove "+selected().Str("name")+" and its note?","Remove view",
                MessageBoxButtons.YesNo,MessageBoxIcon.Question,MessageBoxDefaultButton.Button2)!=DialogResult.Yes) return;
            list.Enabled=false; state();
            try {
                if(sender==save) await PopupRead(info,"Saving inventory view…","views",draft());
                if(sender==remove) await PopupRead(info,"Removing inventory view…","views",new {remove=true,name=selected().Str("name")});
                if(!f.Visible) return;
                var data=await PopupRead(info,"Reading saved inventory views…","views");
                if(!f.Visible) return;
                string added=sender==save?name.Text.Trim():sender==f?initial:"";
                list.Items.Clear(); list.Items.Add("Current selection");
                saved=data.Rows("views").ToArray();
                foreach(var item in saved) list.Items.Add(item.Str("name"));
                list.SelectedIndex=added==""?0:1+Array.FindIndex(saved,v=>v.Str("name")==added);
            } catch(Exception ex) {
                if(!f.Visible) return;
                info.ForeColor=Amber; info.Text=ex is ApiError?ex.Message:"Cannot verify saved views. Reopen to check.";
            } finally { if(f.Visible) { list.Enabled=true; state(); } }
        };
        f.Shown+=delegate {
            SendMessage(name.Handle,0x1501,(IntPtr)1,"New view name");
            SendMessage(query.Handle,0x1501,(IntPtr)1,"Search inventory");
            SendMessage(note.Handle,0x1501,(IntPtr)1,"Local notes");
            update(f,EventArgs.Empty);
        };
        save.Click+=update; remove.Click+=update;
        return f;
    }
}
