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
    static string Words(string label) {
        return Sentence(System.Text.RegularExpressions.Regex.Replace(label,@"(?<=[a-z])([A-Z])"," $1"));
    }
    static string Declaration(object value) {
        string s=value as string;
        return s=="masked" || s=="empty" || s=="null" || s=="unresolved"?Sentence(s):Val(value);
    }
    static string SettingValue(Obj n,string field) {
        if(!n.ContainsKey(field)) return "—";
        object v=n[field];
        if(field=="declared" && n.ContainsKey("uid")) return Declaration(v);
        if(n.Str("key")=="firstDayOfWeek" && v is int && (int)v>=0 && (int)v<7)
            return Inv.DateTimeFormat.DayNames[(int)v];
        return Val(v);
    }
    Form Sheet(string caption,int h) {
        return new Form { Text=caption,Font=TextFont,BackColor=Color.White,ForeColor=Ink,
            AutoScaleMode=AutoScaleMode.None,StartPosition=FormStartPosition.CenterParent,ShowInTaskbar=false,
            ClientSize=new Size(D(590),D(h)),FormBorderStyle=FormBorderStyle.FixedDialog,MinimizeBox=false,MaximizeBox=false };
    }
    Button Command(Form f,string label,int x,int y,int width) {
        var button=ActionButton(label);
        button.SetBounds(D(x),D(y),D(width),D(35));
        f.Controls.Add(button);
        return button;
    }
    void Inspect(Entry row) {
        using(var f=Sheet(row.cells[0],484)) {
            var info=new RichTextBox { ReadOnly=true,DetectUrls=false,ScrollBars=RichTextBoxScrollBars.Vertical,
                BackColor=Color.White,ForeColor=Ink,BorderStyle=BorderStyle.None };
            info.SetBounds(D(22),D(19),D(550),D(380));
            var text=new StringBuilder();
            for(int i=0;i<row.cells.Length;i++) if(grid.Columns[i].Name!="Address")
                text.AppendLine(grid.Columns[i].HeaderText+"\t"+row.cells[i]);
            text.AppendLine();
            var n=row.record;
            string original=n.Str("name");
            if(original!="" && ComponentName(n)!=original && !original.StartsWith(@"\")) text.AppendLine("Exact name    "+original).AppendLine();
            bool component=nodes.ContainsKey(row.id);
            if(page=="Settings") {
                text.AppendLine("Key    "+n.Str("key")).AppendLine("Target    "+n.Str("target")).AppendLine("Source    "+Val(n.Get("source")));
                if(n.ContainsKey("runtimeSource")) text.AppendLine("Runtime    "+n.Str("runtimeSource"));
                if(n.ContainsKey("label") && n.Str("adapter")=="windows") text.AppendLine("Purpose    "+n.Str("label"));
                if(n.ContainsKey("process")) text.AppendLine("Collector process    "+Val(n.Get("process")));
                if(n.ContainsKey("precedence")) text.AppendLine("Precedence    "+n.Str("precedence"));
                if(n.ContainsKey("default")) text.AppendLine("Default    "+Val(n.Get("default")));
                if(n.ContainsKey("min")) text.AppendLine("Range    "+n.Str("min")+" – "+n.Str("max"));
                if(n.ContainsKey("choices")) text.AppendLine("Choices    "+Val(n.Get("choices")));
                text.AppendLine("Effect    "+n.Str("impact")).AppendLine("Read    "+When(n.Get("observedAt")));
                if(n.ContainsKey("lastApplied")) text.AppendLine("Last applied    "+SettingValue(n,"lastApplied")+"   ·   "+When(n.Get("appliedAt")));
                if(n.Str("adapter")=="windows" || n.Str("adapter")=="compose") {
                    Command(f,"Find consumers",22,424,158).Click+=delegate { f.Close(); Navigate("Environment","="+n.Str("key")); };
                }
            } else if(page=="Media apps") {
                text.AppendLine(n.Get("stored")!=null?"Stored configuration":"Preferences");
                foreach(var p in n.Map(n.Get("stored")!=null?"stored":"values"))
                    text.AppendLine(LabelFor(p.Key)+"    "+Val(p.Value));
                if(n.Yes("unverified")) text.AppendLine("API identity or connection unverified.");
            } else if(page=="History") {
                text.AppendLine("Before    "+Val(n.Get("before"))).AppendLine("After    "+Val(n.Get("after")))
                    .AppendLine().AppendLine("Approval").AppendLine(n.Str("fingerprint"));
            } else if(page=="Environment") {
                if(EnvironmentOwner(n)!=n.Str("owner")) text.AppendLine("Exact owner    "+n.Str("owner"));
                text.AppendLine("Read    "+When(n.Get("observedAt"))).AppendLine("Access    "+n.Str("access","Read only"));
                if(n.ContainsKey("desired")) text.AppendLine("Desired    "+Val(n.Get("desired")));
                if(n.ContainsKey("uid")) {
                    text.AppendLine("Evidence    Docker environment at container creation");
                    if(n.Map("gaps").Count>0) text.AppendLine("Coverage gaps    "+Val(n.Get("gaps")));
                    if(n.Items("declarations").Length==0) text.AppendLine("No declaration found in the files inspected.");
                    else {
                        text.AppendLine().AppendLine("Observed declarations");
                        foreach(var d in n.Rows("declarations")) {
                            text.AppendLine(d.Str("rank")+"   ·   "+d.Str("scope")+"   ·   "+d.Str("value"));
                            text.AppendLine(d.Str("path")).AppendLine();
                        }
                        text.AppendLine("Compose environment takes priority over env files. Later entries win within a source type. A project .env is only an interpolation candidate.");
                    }
                    if(n.Str("access")=="Draft") text.AppendLine("The stack owner must recreate the service to apply a draft.");
                } else if(n.ContainsKey("path")) {
                    text.AppendLine("Registry    "+n.Str("path")).AppendLine("Machine    "+Val(n.Get("machine")))
                        .AppendLine("User    "+Val(n.Get("user"))).AppendLine("Collector    "+Val(n.Get("process")))
                        .AppendLine("New process    "+Val(n.Get("observed"))).AppendLine(n.Str("precedence"));
                    if(n.Str("source")=="Machine" && !extra.Yes("broker")) text.AppendLine("Administrator broker offline.");
                } else text.AppendLine("Only the key name was collected. Its value and precedence are unknown.");
                if(n.Str("status")=="Masked") text.AppendLine("Masked values cannot be compared.");
                Command(f,"Same key",22,424,125).Click+=delegate { f.Close(); FilterVariables("="+n.Str("key")); };
                Command(f,"Same owner",155,424,135).Click+=delegate { f.Close(); FilterVariables("@"+n.Str("owner")); };
            } else if(component) {
                text.AppendLine("Observed    "+When(Sources.Map(owners.Str(row.id)).Get("observed")));
                foreach(string key in new[]{"image","address","port","protocol","mapping","restartPolicy","oomKilled","privileged","path","publisher","description"})
                    if(n.Get(key)!=null) text.AppendLine(LabelFor(key)+"    "+Val(n.Get(key)));
                if(n.Str("kind")=="container" && Fresh("Stats")) {
                    var sample=Stats.Map("samples").Map(row.id);
                    text.AppendLine("Processes    "+sample.Str("pids","—")).AppendLine("Network RX / TX    "+Units(sample.Str("network","—")))
                        .AppendLine("Block read / write    "+Units(sample.Str("io","—")));
                }
            }
            if(page=="Operations") OperationDetail(text,n);
            if(component) {
                text.AppendLine().AppendLine("Relationships");
                foreach(var src in Sources.Values.OfType<Obj>()) foreach(var edge in src.Rows("edges")) {
                    if(edge.Str("a")==row.id) text.AppendLine("→  "+edge.Str("relation")+"   "+ComponentName(nodes.Map(edge.Str("b"))));
                    else if(edge.Str("b")==row.id) text.AppendLine("←  "+ComponentName(nodes.Map(edge.Str("a")))+"   "+edge.Str("relation"));
                }
                Command(f,"Topology",20,424,112).Click+=delegate { f.Close(); FocusMap(row.id); };
                Command(f,"AI brief",141,424,108).Click+=delegate { f.Close(); ComponentBrief(row.id); };
                if(n.Str("kind")=="container") {
                    Command(f,"Environment",258,424,125).Click+=delegate {
                        f.Close(); Navigate("Environment","@"+n.Str("name"));
                    };
                }
            }
            info.Text=text.ToString().Replace("    ","\t");
            info.SelectAll(); info.SelectionTabs=new[]{D(177)};
            info.Select(0,0); f.Controls.Add(info);
            var close=Command(f,"Close",460,424,110); close.DialogResult=DialogResult.Cancel;
            f.CancelButton=close; f.ShowDialog(this);
        }
    }
    async void Run(string path, object request) {
        int id=generation;
        primary.Enabled=secondary.Enabled=false; footer.Text="Waiting for "+path+"…";
        try {
            var result=await Api(path,request);
            if(id!=generation || IsDisposed) return;
            if(path=="verification") { extra=result; Populate(); }
            else if(path=="acknowledge") Reload(true);
            else {
                LoadSection();
                MessageBox.Show(this,result.Str("name")+(result.Yes("failed")?" · Check failed":" · Integrity verified"),"Recovery");
            }
        } catch(Exception ex) {
            if(id==generation && !IsDisposed) footer.Text=ex is ApiError?ex.Message:"Request failed. Refresh to verify the outcome.";
        } finally { if(!IsDisposed && id==generation) Actions(); }
    }
    void More() {
        var r=Selected;
        if(Board=="Maintenance review") { ReadOperation("maintenance",true); return; }
        if(Board=="Scheduled tasks") { ReadOperation("schedules"); return; }
        if(page=="Environment") {
            compareFiles=!compareFiles; offset=0; sortField=null;
            Populate(); return;
        }
        if(r==null) return;
        switch(page) {
            case "Operations": if(Board=="Container resources") Edit(r,"ram"); else FocusMap(r.id); break;
            case "Settings": Inspect(r); break;
            case "Incidents": Run("acknowledge",new { id=r.record.Get("id"),opened=r.record.Get("opened") }); break;
            case "Inventory": FocusMap(r.id); break;
            case "Topology map": Inspect(r); break;
            case "Compose": BulkCompose(); break;
            case "Media apps":
                if(r.record.ContainsKey("connection")) Connection(r.record);
                else Schedule(r);
                break;
            case "Backups": Run("backups",new {action="verify",name=r.id}); break;
            default: Edit(r,"ram"); break;
        }
    }
    void Schedule(Entry row) {
        using(var form=Sheet(AppName(row.id)+" · Jobs and backups",495)) {
            var tasks=row.record.Map("tasks");
            var copies=row.record.Rows("backups").ToArray();
            var info=new RichTextBox { ReadOnly=true,DetectUrls=false,BackColor=Color.White,ForeColor=Ink,
                BorderStyle=BorderStyle.None,ScrollBars=RichTextBoxScrollBars.Vertical,WordWrap=false };
            var body=new StringBuilder("Job\tMinutes\tLast run\tNext run").AppendLine().AppendLine();
            foreach(var p in tasks.OrderBy(t=>(t.Value as Obj).Num("next"))) {
                var job=(Obj)p.Value;
                body.AppendLine(p.Key+"\t"+job.Str("interval")+"\t"+When(job.Get("last"))+"\t"+When(job.Get("next")));
            }
            if(tasks.Count==0) body.AppendLine("Schedule unavailable");
            body.AppendLine().AppendLine("Scheduled backups").AppendLine();
            foreach(var copy in copies) body.AppendLine(When(copy.Get("time"))+"\t"+(copy.Num("size")/1048576).ToString("0.0")+" MiB");
            if(copies.Length==0) body.AppendLine(row.record.ContainsKey("backups")?"No scheduled backups":"Backup list unavailable");
            info.SetBounds(D(22),D(18),D(548),D(389));
            info.Text=body.ToString(); info.SelectAll(); info.SelectionTabs=new[]{D(205),D(280),D(409)};
            info.Select(0,0); form.Controls.Add(info);
            var rss=row.record.Map("rss");
            if(rss.Yes("supported")) Command(form,"RSS schedule",22,437,145).Click+=delegate {
                form.Close(); Edit(new Entry{id=row.id,record=rss,cells=row.cells},"media");
            };
            var close=Command(form,"Close",455,437,112); close.DialogResult=DialogResult.Cancel;
            form.CancelButton=close; form.ShowDialog(this);
        }
    }
    void Connection(Obj item) {
        string app=item.Str("app");
        if(app!="qbittorrent" && app!="seerr") return;
        var current=item.Map("connection");
        bool exists=current.ContainsKey("deadline");
        using(var form=Sheet(AppName(app)+" · API connection",300)) {
            var state=Caption(current.Str("state")+(exists?"    ·    Expires "+When(current.Get("deadline")):""),Section,Ink);
            state.SetBounds(D(22),D(12),D(540),D(33));
            var note=Caption("Use an existing "+AppName(app)+" key. Windows protects the stored copy for this user. Only the verified local instance can receive it.",TextFont,Hint);
            note.SetBounds(D(22),D(48),D(540),D(55));
            var label=Caption(exists?"Replacement key":"API key",TextFont,Ink);
            label.SetBounds(D(22),D(111),D(160),D(28));
            var key=new TextBox { UseSystemPasswordChar=true,MaxLength=256,AccessibleName="API key",Enabled=!item.Yes("unavailable") };
            key.SetBounds(D(188),D(112),D(376),D(28));
            var expiry=Caption("Lifetime (days)",TextFont,Ink);
            expiry.SetBounds(D(22),D(154),D(160),D(27));
            var days=new NumericUpDown{Minimum=1,Maximum=365,Value=90,AccessibleName="Lifetime in days"};
            days.SetBounds(D(188),D(155),D(120),D(27));
            var error=Caption("",Small,Amber); error.SetBounds(D(22),D(190),D(545),D(44));
            form.Controls.AddRange(new Control[]{state,note,label,key,expiry,days,error});
            var forget=Command(form,"Review removal",22,242,148); forget.Visible=exists;
            var cancel=Command(form,"Cancel",294,242,98); cancel.DialogResult=DialogResult.Cancel; form.CancelButton=cancel;
            var preview=Command(form,"Review connection",401,242,165); Accent(preview);
            preview.Enabled=key.Enabled;
            EventHandler check=async delegate(object sender,EventArgs e) {
                bool remove=sender==forget;
                if(!remove && key.TextLength==0) { error.Text="Enter the application key."; return; }
                var draft=new Obj{{"action",remove?"disconnect":"connect"},{"version",current.Get("version")}};
                if(!remove) { draft["key"]=key.Text; draft["days"]=(int)days.Value; }
                key.Clear(); key.Enabled=preview.Enabled=days.Enabled=forget.Enabled=false;
                error.Text="Checking the local binding…";
                try {
                    var pending=Api(app+"/preview",draft);
                    draft.Remove("key");
                    var approval=await pending;
                    if(form.IsDisposed || !form.Visible) return;
                    error.Text="";
                    if(await Confirm(form,app,app,approval,remove?"Forget the local key. The application key remains valid.":
                        "Verify the key with the bound application and store it for this Windows account.")) {
                        form.Close(); Reload(true);
                    }
                } catch(Exception ex) {
                    if(!form.IsDisposed) error.Text=ex is ApiError?ex.Message:"Request failed. Check History before retrying.";
                } finally {
                    draft.Remove("key");
                    if(!form.IsDisposed) { key.Enabled=preview.Enabled=!item.Yes("unavailable"); days.Enabled=forget.Enabled=true; }
                }
            };
            forget.Click+=check; preview.Click+=check;
            form.ShowDialog(this);
        }
    }
    void OpenRow() {
        var row=Selected;
        if(row==null) return;
        switch(page) {
            case "Topology map": FocusMap(row.id); break;
            case "Environment":
            case "Settings":
                var field=row.record;
                string target=field.Str("target"),route=field.Str("adapter");
                var editor=extra.Map("editors").Map(target);
                if(field.Str("access","Read only")=="Read only" || editor.Count==0) { Inspect(row); break; }
                string title=route=="windows"?field.Str("key"):field.Str("owner");
                if(route=="media") title=AppName(title)+(field.Str("scope")=="RSS"?" · RSS":"");
                Edit(new Entry{id=target,record=editor,cells=new[]{title}},route,field.Str("key"),field.Str("access"));
                break;
            case "Startup": Edit(row,"startup"); break;
            case "Windows": Edit(row,"windows"); break;
            case "Compose": Edit(row,"compose"); break;
            case "Media apps": if(row.record.Yes("supported")) Edit(row,"media"); else Inspect(row); break;
            default: Inspect(row); break;
        }
    }
    void FilterVariables(string term) {
        reviewOnly=false; review.Text="Review";
        if(search.Text==term) Filter(); else search.Text=term;
        search.Focus(); search.SelectAll();
    }
    static string AppName(string name) {
        return name=="qbittorrent"?"qBittorrent":Char.ToUpperInvariant(name[0])+name.Substring(1);
    }
    static string LabelFor(string key) {
        switch(key) {
            case "mem_limit":return "Memory limit";
            case "memswap_limit":return "Memory and swap limit";
            case "container_name":return "Container name";
            case "DOCKER_CLI_HINTS":return "Docker CLI hints";
            case "POWERSHELL_TELEMETRY_OPTOUT":return "PowerShell telemetry opt-out";
            case "DOTNET_CLI_TELEMETRY_OPTOUT":return ".NET telemetry opt-out";
            case "PYTHONUTF8":return "Python UTF-8 mode";
            case "PYTHONUNBUFFERED":return "Python unbuffered output";
            case "restartPolicy":return "Restart policy";
            case "oomKilled":return "Out of memory kill";
            case "pollSeconds":return "Seconds between scans";
            case "diskFreePercent":return "Free disk warning (%)";
            case "cpuPercent":return "Host CPU warning (%)";
            case "memoryPercent":return "Host memory warning (%)";
            case "highSamples":return "Consecutive samples";
            case "downloads":return "Max active downloads";
            case "uploads":return "Max active uploads";
            case "active":return "Max active torrents";
            case "queue":return "Queueing";
            case "enabled":return "Start at sign-in";
            case "firstDayOfWeek":return "Week starts on";
            case "enableColorImpairedMode":return "Color vision accessibility";
            case "showRelativeDates":return "Relative dates";
            case "hideRequested":return "Hide requested titles";
            case "hideAvailable":return "Hide available titles";
            case "rssSyncInterval":return "RSS interval (minutes)";
            case "dl_limit":return "Download (KiB/s)";
            case "up_limit":return "Upload (KiB/s)";
            case "alt_dl_limit":return "Alternate download (KiB/s)";
            case "alt_up_limit":return "Alternate upload (KiB/s)";
            case "theme":return "Appearance";
            default:return Words(key);
        }
    }
    void Edit(Entry r,string route,string focus="",string access="",int? suggested=null) {
        var n=r.record;
        var labels=new Dictionary<string,string>();
        var options=new Dictionary<string,object[]>();
        var bounds=new Dictionary<string,int[]>();
        Obj values=new Obj(), previous=new Obj(), draft=new Obj();
        string caption=r.cells[0], impact="";
        bool omitNull=false;
        if(route=="settings") {
            caption="Monitoring preferences"; values=n.Map("values"); previous=n.Map("previous");
            foreach(var p in n.Map("schema")) {
                var rule=(Obj)p.Value;
                labels[p.Key]=rule.Str("label"); bounds[p.Key]=new[]{(int)rule.Num("min"),(int)rule.Num("max")};
            }
            draft["revision"]=n.Get("revision");
            impact="Local collector only. Alerts use consecutive samples. Set CPU or memory to zero to disable that threshold.";
        } else if(route=="ram") {
            var policy=Stats.Map("pressure").Map(r.id);
            if(!Fresh("Docker") || n.Get("limits")==null) { footer.Text="Wait for a fresh Docker scan."; return; }
            var rule=policy.Map("after");
            values["percent"]=rule.Num("threshold"); values["required"]=rule.Get("required")??3;
            if(policy.Num("version")>0) {
                previous["percent"]=policy.Map("before").Num("threshold");
                previous["required"]=policy.Map("before").Get("required")??3;
            }
            labels["percent"]="Docker RAM threshold (%)"; labels["required"]="Consecutive samples";
            bounds["percent"]=new[]{0,100}; bounds["required"]=new[]{1,10};
            draft["uid"]=r.id; draft["limit"]=n.Map("limits").Get("memory"); draft["version"]=policy.Num("version");
            impact="Alert for this container only. Uses Docker stats. Zero disables it. Changing the RAM cap pauses the rule.";
        } else if(route=="startup" || route=="windows") {
            bool startup=route=="startup";
            if(n.Yes("unavailable")) { Inspect(r); return; }
            if(startup && (!n.Yes("idle") || !extra.Yes("broker") || n.Yes("sourceChanged"))) access="Tracking only";
            if(!startup && n.Str("scope")=="machine") caption+=" · Machine";
            if(!startup && n.Str("scope")=="user") caption+=" · User";
            object observed=n.Get(startup?"enabled":n.Str("scope"));
            values["value"]=observed; labels["value"]=startup?"Start at sign-in":n.Str("scope")+" value";
            options["value"]=startup?new object[]{true,false}:new object[]{null}.Concat(n.Items("choices")).ToArray();
            draft["target"]=n.Str("target"); draft["version"]=n.Get("version"); draft["observed"]=observed; draft["action"]="set";
            if(startup) draft["binding"]=n.Get("binding");
            if(n.ContainsKey("restore")) previous["value"]=n.Get("restore");
            impact=startup?"Changes the next sign-in only. The Windows broker will ask for confirmation.":
                n.Str("scope")+" scope. Existing processes keep their environment. User overrides take priority over machine settings.";
        } else if(route=="compose") {
            if(n.Get("uid")==null) { Inspect(r); return; }
            omitNull=true;
            foreach(var p in n.Map("observed")) {
                labels[p.Key]=p.Key+"   ·   Docker "+Val(p.Value);
                options[p.Key]=new object[]{null}.Concat(Sources.Map("Docker").Map("choices").Items(p.Key)).ToArray();
                values[p.Key]=n.Map("desired").Get(p.Key);
                if(n.ContainsKey("previous")) previous[p.Key]=n.Map("previous").Get(p.Key);
            }
            draft["target"]=r.id; draft["version"]=n.Get("version")??0; draft["source"]=n.Str("source");
            impact="Local staging only. No file or running container changes. WUD · "+Words(n.Str("policy"))+" · "+n.Str("baseline");
        } else {
            if(!n.Yes("supported")) return;
            values=n.Map("values"); previous=n.Map("restore");
            foreach(var p in values) {
                labels[p.Key]=LabelFor(p.Key);
                if(p.Value is bool) options[p.Key]=new object[]{true,false};
                else if(p.Key=="theme") options[p.Key]=new object[]{"auto","dark","light"};
                else if(p.Key=="firstDayOfWeek") options[p.Key]=Enumerable.Range(0,7).Cast<object>().ToArray();
                else if(p.Key=="rssSyncInterval") bounds[p.Key]=new[]{10,120};
                else if(p.Key.EndsWith("_limit")) bounds[p.Key]=new[]{0,2097151};
                else { footer.Text="Unsupported application field."; return; }
            }
            draft["app"]=n.Str("app"); draft["revision"]=n.Get("revision"); draft["source"]=n.Str("source"); draft["action"]="set";
            if(n.ContainsKey("section")) draft["section"]=n.Str("section");
            impact=n.Str("app")=="qbittorrent"?"All transfers including scheduled modes. Zero removes a limit.":
                n.Str("section")=="rss"?"Affects all RSS indexers. Shorter intervals may trigger an immediate sync.":"Applies to all application users. Reload the application to see changes.";
        }
        bool track=draft.ContainsKey("action");
        if(n.Str("outcome")=="Pending") { footer.Text="Change in progress. Check History and refresh."; return; }
        if(n.Str("outcome")=="Recovery required") access="Adopt only";
        using(var form=Sheet(caption,201+values.Count*46+(track || route=="compose"?46:0))) {
            var head=Caption(caption,Section,Ink);
            head.SetBounds(D(22),D(12),D(550),D(39)); form.Controls.Add(head);
            var note=Caption(impact,TextFont,Hint);
            note.SetBounds(D(22),D(50),D(545),D(53)); form.Controls.Add(note);
            var controls=new Dictionary<string,Control>();
            int y=113;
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
                if(canSet && n.ContainsKey("desired") && !n.Yes("sourceChanged")) option("desired","Use desired",133);
                option("adopt","Adopt observed",162);
                if(access!="Adopt only" && n.ContainsKey("desired")) option("external","Stop tracking",151);
                y+=46;
            }
            foreach(var p in values) {
                string k=p.Key;
                var label=Caption(labels[k],TextFont,Ink);
                label.SetBounds(D(22),D(y),D(319),D(29)); form.Controls.Add(label);
                Control input;
                if(options.ContainsKey(k)) {
                    var combo=new ComboBox{DropDownStyle=ComboBoxStyle.DropDownList};
                    foreach(var v in options[k]) combo.Items.Add(k=="firstDayOfWeek"?Inv.DateTimeFormat.DayNames[(int)v]:
                        v==null && omitNull?"Inherit":Val(v));
                    combo.SelectedIndex=Array.IndexOf(options[k],p.Value);
                    input=combo;
                } else {
                    var range=bounds[k];
                    input=new NumericUpDown {Minimum=range[0],Maximum=range[1],Value=Convert.ToDecimal(p.Value)};
                }
                input.AccessibleName=labels[k]; input.SetBounds(D(344),D(y),D(220),D(29));
                controls[k]=input; form.Controls.Add(input); y+=46;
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
            if(route=="compose") {
                Command(form,"Import .env",22,108,136).Click+=delegate { ImportEnvironment(form,n,load); };
                Command(form,"Profiles",167,108,125).Click+=delegate {
                    var pinned=new Obj();
                    foreach(var field in controls) {
                        int selected=((ComboBox)field.Value).SelectedIndex;
                        if(selected>0) pinned[field.Key]=options[field.Key][selected];
                    }
                    Profiles(form,r.id.Split('/')[1],pinned,n.Map("observed"),load);
                };
            }
            if(previous.Count!=0 && canSet) {
                restore=Command(form,"Load previous",22,y+33,132);
                restore.Click+=delegate { load(previous); };
            }
            if(n.Map("rss").Yes("supported")) Command(form,"RSS schedule",166,y+33,131).Click+=delegate {
                form.Close(); Edit(new Entry{id=r.id,record=n.Map("rss"),cells=r.cells},"media");
            };
            var cancel=Command(form,"Cancel",320,y+33,90); cancel.DialogResult=DialogResult.Cancel; form.CancelButton=cancel;
            var preview=Command(form,"Preview change",420,y+33,147); Accent(preview);
            Action refreshMode=delegate {
                if(!track) return;
                string option=(string)modes.First(b=>b.Checked).Tag;
                bool editing=option=="set",desired=option=="desired";
                draft["action"]=desired?"set":option;
                if(desired) load(n.Get("desired") as Obj ?? new Obj{{"value",n.Get("desired")}});
                else load(values);
                if(restore!=null) restore.Enabled=editing;
                foreach(var c in controls.Values) c.Enabled=editing;
                note.Text=editing || desired?impact:option=="external"?
                    "Remove this target’s desired state. The application and its settings stay unchanged.":
                    (access=="Adopt only"?"Recovery required. Check History first. ":!canSet?"Editing unavailable. ":"")+"Track the observed values below. Only the local registry changes.";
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
                var result=new Obj();
                foreach(var p in controls) {
                    var combo=p.Value as ComboBox;
                    if(combo!=null && combo.SelectedIndex<0) {error.Text="Choose a supported value."; return;}
                    object v=combo!=null?options[p.Key][combo.SelectedIndex]:(int)((NumericUpDown)p.Value).Value;
                    if(v!=null || !omitNull) result[p.Key]=v;
                }
                if(route=="ram" || route=="startup" || route=="windows") foreach(var p in result) draft[p.Key]=p.Value;
                else draft["values"]=result;
                if(sender==impactCheck) { ComposeReview(form,draft); return; }
                preview.Enabled=false; error.Text="Checking the current values…";
                foreach(Control c in form.Controls) if(c!=cancel && !(c is Label)) c.Enabled=false;
                try {
                    var approval=await Api(route+"/preview",draft);
                    if(form.IsDisposed || !form.Visible) return;
                    error.Text="";
                    if(await Confirm(form,caption,route,approval,note.Text)) { form.Close(); Reload(true); }
                } catch(Exception ex) {
                    if(!form.IsDisposed) error.Text=ex is ApiError?ex.Message:"Request failed. Check History before retrying.";
                } finally {
                    if(!form.IsDisposed) {
                        preview.Enabled=true;
                        foreach(Control c in form.Controls) c.Enabled=true;
                        if(track && !modes.Any(b=>b.Checked && (string)b.Tag=="set")) {
                            if(restore!=null) restore.Enabled=false;
                            foreach(var c in controls.Values) c.Enabled=false;
                        }
                    }
                }
            };
            preview.Click+=submit;
            if(impactCheck!=null) impactCheck.Click+=submit;
            form.ShowDialog(this);
        }
    }

    static string EarlierFields(Obj history) {
        return String.Join(", ",history.Items("fields").Cast<string>().Select(LabelFor));
    }
    void ComposeSurvey() {
        using(var sheet=Sheet("Compose · Docker and deployment files",570)) {
            sheet.ClientSize=new Size(D(882),D(570));
            var title=Caption("Checking running services against the deployment map…",Section,Ink);
            title.SetBounds(D(18),D(7),D(845),D(38));
            var table=ReviewTable("Compose comparisons");
            table.SetBounds(D(18),D(48),D(846),D(383));
            foreach(string label in new[]{"Service","Stack","Model checks","File order","Staged"}) table.Columns.Add(label,label);
            table.Columns[0].FillWeight=175; table.Columns[1].FillWeight=164;
            table.Columns[2].FillWeight=134; table.Columns[3].FillWeight=191; table.Columns[4].FillWeight=84;
            var detail=Caption("",TextFont,Ink);
            detail.SetBounds(D(18),D(435),D(846),D(68)); detail.BackColor=Paper; detail.Padding=new Padding(D(10),0,D(10),0);
            sheet.Controls.AddRange(new Control[]{title,table,detail});
            var check=Command(sheet,"Check impact",18,516,141); Accent(check); check.Enabled=false;
            var close=Command(sheet,"Back",746,516,118); sheet.CancelButton=close; close.DialogResult=DialogResult.Cancel;
            Action show=delegate {
                var item=table.CurrentRow==null?null:table.CurrentRow.Tag as Obj;
                check.Enabled=item!=null && item.ContainsKey("draft");
                if(item==null) return;
                var model=item.Map("model");
                var checks=model.Map("checks");
                var history=model.Map("historical");
                var lines=new List<string>();
                if(model.ContainsKey("reason")) lines.Add(model.Str("reason"));
                foreach(var group in checks.Where(p=>!true.Equals(p.Value)).GroupBy(p=>p.Value==null))
                    lines.Add((group.Key?"Unknown: ":"Differs: ")+String.Join(", ",group.Select(p=>p.Key)));
                if(history.Count!=0) lines.Add("Recorded hash matches earlier settings: "+EarlierFields(history));
                if(lines.Count==0) lines.Add("All "+checks.Count+" model checks match. File order and staged preferences are compared separately.");
                detail.Text=item.Str("target").Substring(8)+"    ·    "+String.Join("\r\n",lines);
            };
            table.CurrentCellChanged+=delegate { show(); };
            check.Click+=delegate { ComposeReview(sheet,((Obj)table.CurrentRow.Tag).Map("draft")); };
            table.CellDoubleClick+=delegate(object s,DataGridViewCellEventArgs e) { if(e.RowIndex>=0) check.PerformClick(); };
            table.KeyDown+=delegate(object s,KeyEventArgs e) {
                if(e.KeyCode==Keys.Enter) { e.SuppressKeyPress=true; check.PerformClick(); }
            };
            sheet.Shown+=async delegate {
                try {
                    var report=await Api("compose/survey",new {run=true});
                    if(sheet.IsDisposed || !sheet.Visible) return;
                    int matched=0,different=0,unknown=0;
                    foreach(var item in report.Rows("rows")) {
                        var checks=item.Map("model").Map("checks");
                        var id=item.Str("target").Split('/');
                        int count=checks.Count(p=>false.Equals(p.Value));
                        string state;
                        if(count>0) { different++; state=count==1?"1 difference":count+" differences"; }
                        else if(checks.Count==0 || checks.Any(p=>p.Value==null)) { unknown++; state="Unverified"; }
                        else { matched++; state="Matches"; }
                        int i=table.Rows.Add(ServiceName(id[2]),ServiceName(id[1]),state,
                            item.Str("fileChain"),item.Str("staged","—"));
                        table.Rows[i].Tag=item;
                        table.Rows[i].Cells[2].Style.ForeColor=count>0?Amber:state=="Matches"?Sea:Hint;
                    }
                    title.Text="Differences  "+different+"    ·    Matches  "+matched+"    ·    Unverified  "+unknown+"      "+When(report.Get("checked"));
                    if(table.Rows.Count==0) detail.Text="No running services with supported Compose preferences.";
                    else { show(); table.Focus(); }
                } catch(Exception ex) {
                    if(sheet.IsDisposed || !sheet.Visible) return;
                    title.Text="Review unavailable"; detail.Text=ex is ApiError?ex.Message:"Check Docker and retry.";
                }
            };
            sheet.ShowDialog(this);
        }
    }
    void SaveReview(Form sheet,Button save,Obj report,bool template) {
        string name=report.Str("target").Substring(8).Replace('/','.')+"."+DateTime.Now.ToString("yyyyMMdd-HHmmss");
        string ext=template?".env.example":".review.json";
        string caption=template?"Current Docker preferences":"Compose draft for owner review";
        using(var dialog=new SaveFileDialog {FileName=name+ext,AddExtension=false,
            Title="Save a new file · "+caption,Filter=caption+"|*"+Path.GetExtension(ext),RestoreDirectory=true}) {
            if(dialog.ShowDialog(sheet)!=DialogResult.OK) return;
            try {
                string path=dialog.FileName;
                if(!path.EndsWith(ext,StringComparison.OrdinalIgnoreCase)) path+=ext;
                using(var file=new FileStream(path,FileMode.CreateNew,FileAccess.Write))
                using(var writer=new StreamWriter(file,new UTF8Encoding(false))) writer.Write(report.Str(template?"template":"override"));
                save.Text="Saved"; save.Enabled=false;
            } catch(Exception) {
                MessageBox.Show(sheet,"Choose a new filename in a writable folder.","Could not save file");
            }
        }
    }
    void ComposeReview(Form parent,Obj draft) {
        using(var sheet=Sheet("Compose impact · "+ComposeName(draft.Str("target")),520)) {
            var headline=Caption("Comparing Docker and the deployment map…",Section,Ink);
            headline.SetBounds(D(20),D(12),D(550),D(35)); sheet.Controls.Add(headline);
            var info=new RichTextBox { ReadOnly=true,DetectUrls=false,ScrollBars=RichTextBoxScrollBars.Vertical,
                BackColor=Color.White,ForeColor=Ink,BorderStyle=BorderStyle.None };
            info.SetBounds(D(22),D(58),D(550),D(385)); sheet.Controls.Add(info);
            var copy=Command(sheet,"Copy review",22,464,121); copy.Enabled=false;
            var template=Command(sheet,"Docker template",152,464,150); template.Enabled=false;
            var save=Command(sheet,"Export draft",311,464,123); save.Visible=false;
            copy.Click+=delegate {
                try { Clipboard.SetText(info.Text); copy.Text="Copied"; }
                catch(System.Runtime.InteropServices.ExternalException) { copy.Text="Try again"; }
            };
            var close=Command(sheet,"Back",451,464,116); close.DialogResult=DialogResult.Cancel; sheet.CancelButton=close;
            sheet.Shown+=async delegate {
                try {
                    var report=await Api("compose/review",draft);
                    if(sheet.IsDisposed || !sheet.Visible) return;
                    var model=report.Map("model");
                    var checks=model.Map("checks");
                    int differs=checks.Count(p=>false.Equals(p.Value)),unknown=checks.Count(p=>p.Value==null);
                    headline.ForeColor=Amber;
                    headline.Text="Deployment blocked    ·    "+(checks.Count==0?"Comparison unavailable":
                        differs+(differs==1?" difference":" differences")+"    ·    "+unknown+" unknown");
                    var text=new StringBuilder(report.Str("target")).Append("    ·    ").AppendLine(When(report.Get("checked")));
                    text.AppendLine(Val(report.Get("restrictions"))).AppendLine()
                        .AppendLine("File order\t"+report.Str("fileChain")+"   ·   "+report.Str("runtimeLayers")+" at creation, "+report.Str("layers")+" mapped")
                        .AppendLine("Container health\t"+Sentence(report.Str("health")))
                        .AppendLine("Update policy\t"+Words(report.Str("policy"))+"   ·   "+report.Str("baseline"));
                    if(model.ContainsKey("reason")) text.AppendLine().AppendLine(model.Str("reason"));
                    text.AppendLine().AppendLine("Preference\tDocker\tMapped\tProposed");
                    foreach(var p in report.Map("observed")) {
                        string mapped=model.Map("mapped").Str(p.Key,"Unknown");
                        text.AppendLine(p.Key+"\t"+p.Value+"\t"+mapped+"\t"+report.Map("values").Str(p.Key,mapped));
                    }
                    if(model.ContainsKey("changed")) {
                        var changes=model.Items("changed");
                        text.AppendLine(changes.Length==0?"No changes to the mapped configuration.":
                            "Only "+Val(changes)+" would change. "+model.Str("siblings")+" other services unchanged.");
                    }
                    var history=model.Map("historical");
                    if(history.Count!=0) text.AppendLine().AppendLine("Historical hash match    "+history.Str("snapshot"))
                        .AppendLine("Fields    "+EarlierFields(history));
                    text.AppendLine();
                    foreach(var p in checks.OrderBy(p=>true.Equals(p.Value)))
                        text.AppendLine(p.Key+"\t"+(p.Value==null?"Unknown":true.Equals(p.Value)?"Matches":"Differs"));
                    var last=report.Map("maintenance");
                    text.AppendLine().AppendLine(last.Count==0?"No recent maintenance review.":
                        "Maintenance    "+When(last.Get("checked"))+"   ·   "+last.Str("busy")+" busy tasks   ·   "+last.Items("markers").Length+" markers");
                    foreach(string step in report.Items("steps")) text.AppendLine(step);
                    text.AppendLine().AppendLine("Docker source order");
                    foreach(string file in report.Items("files")) text.AppendLine(file);
                    text.AppendLine().AppendLine("Deployment map order");
                    if(report.Items("mappedFiles").Length==0) text.AppendLine("No verified map files.");
                    foreach(string file in report.Items("mappedFiles")) text.AppendLine(file);
                    info.Text=text.ToString(); info.SelectAll(); info.SelectionTabs=new[]{D(174),D(284),D(396)};
                    info.Select(0,0); info.ScrollToCaret(); copy.Enabled=true;
                    template.Enabled=report.Get("template")!=null;
                    template.Click+=delegate { SaveReview(sheet,template,report,true); };
                    save.Visible=report.Get("override")!=null;
                    save.Click+=delegate { SaveReview(sheet,save,report,false); };
                } catch(Exception ex) {
                    if(sheet.IsDisposed || !sheet.Visible) return;
                    headline.Text="Comparison unavailable"; headline.ForeColor=Amber;
                    info.Text=ex is ApiError?ex.Message:"Refresh the service and retry the check.";
                }
            };
            sheet.ShowDialog(parent);
        }
    }

    async Task<bool> Confirm(Form parent,string caption,string route,Obj approval,string impact) {
        var plan=approval.Map("plan");
        object before=plan.Get("before"), after=plan.Get("after")??plan.Get("values");
        var text=new StringBuilder(caption).AppendLine().AppendLine(impact).AppendLine();
        if(plan.ContainsKey("target")) text.AppendLine(plan.Str("target"));
        if(plan.ContainsKey("path")) text.AppendLine(plan.Str("path"));
        if(plan.ContainsKey("changes")) {
            foreach(var item in plan.Rows("changes")) {
                text.AppendLine(item.Str("target").Substring(8));
                foreach(string key in item.Map("before").Keys.Union(item.Map("after").Keys)) {
                    string oldValue=item.Map("before").Str(key,"Inherit"),newValue=item.Map("after").Str(key,"Inherit");
                    if(oldValue!=newValue) text.AppendLine(key+"    "+oldValue+" → "+newValue+"    Docker "+item.Map("observed").Str(key));
                }
                text.AppendLine(Words(item.Str("policy"))+"   ·   "+item.Str("baseline")).AppendLine(item.Str("fileChain")).AppendLine();
            }
        } else if(plan.Str("action")=="adopt" || plan.Str("action")=="external") {
            text.AppendLine("Observed    "+Val(before));
        } else if(before is Obj && after is Obj) {
            foreach(string k in ((Obj)before).Keys.Union(((Obj)after).Keys)) {
                string a=Val(((Obj)before).Get(k)),b=Val(((Obj)after).Get(k));
                if(a!=b) text.AppendLine(LabelFor(k)+"    "+a+"  →  "+b);
            }
        } else text.AppendLine(Val(before)+"  →  "+Val(after));
        if(route=="windows") text.AppendLine("New session    "+Val(plan.Get("effective")));
        if(route=="compose") text.AppendLine("Deployment remains with the stack owner.");
        text.AppendLine().AppendLine("Expires "+When(plan.Get("expires"))).AppendLine(approval.Str("fingerprint"));
        if(plan.Str("scope")=="connection") {
            if(plan.ContainsKey("deadline")) text.AppendLine("Key expiry    "+When(plan.Get("deadline")))
                .AppendLine("Instance    "+plan.Map("binding").Str("uid")).AppendLine("Local port    "+plan.Map("binding").Str("port"));
            text.AppendLine("To restore a previous key, enter it again and approve a new connection.");
        } else text.AppendLine().AppendLine("Restoring previous values requires a separate review and approval.");
        if(approval.ContainsKey("rollback")) text.AppendLine("Rollback    "+approval.Map("rollback").Str("fingerprint"));
        using(var review=Sheet("Review change",436)) {
            var detail=new TextBox { Multiline=true,ReadOnly=true,Text=text.ToString(),ScrollBars=ScrollBars.Vertical,
                BackColor=Color.White,BorderStyle=BorderStyle.None,ForeColor=Ink };
            detail.SetBounds(D(22),D(22),D(545),D(334)); detail.Select(0,0); review.Controls.Add(detail);
            var back=Command(review,"Back",439,378,126); back.DialogResult=DialogResult.Cancel; review.CancelButton=back;
            var approve=Command(review,"Approve this plan",22,378,198); Accent(approve);
            approve.DialogResult=DialogResult.OK;
            if(review.ShowDialog(parent)!=DialogResult.OK) return false;
        }
        parent.Enabled=false;
        try {
            var response=await Api((route=="startup"?"windows":route)+"/apply",approval);
            if(response.ContainsKey("receipts")) {
                var receipts=response.Rows("receipts").ToArray();
                string lines=String.Join(Environment.NewLine,receipts.Select(r=>r.Str("target").Substring(8)+"  ·  "+r.Str("outcome")+"  #"+r.Str("id")));
                if(caption.StartsWith("Stage ") && MessageBox.Show(parent,lines+"\n\nPreview restoration of the previous overrides?",
                    "Staging receipts",MessageBoxButtons.YesNo,MessageBoxIcon.Information,MessageBoxDefaultButton.Button2)==DialogResult.Yes) {
                    var undo=plan.Rows("changes").Select(item=>new {target=item.Str("target"),source=item.Str("source"),
                        values=item.Map("before"),version=receipts.Single(r=>r.Str("target")==item.Str("target")).Get("id")}).ToArray();
                    var reversal=await Api("compose/preview",new {changes=undo});
                    parent.Enabled=true;
                    await Confirm(parent,"Restore previous overrides","compose",reversal,"Review the restoration before saving.");
                } else if(!caption.StartsWith("Stage ")) MessageBox.Show(parent,lines,"Restoration receipts");
                return true;
            }
            MessageBox.Show(parent,response.Str("outcome","Saved")+"   ·   "+response.Str("id",response.Str("revision",response.Str("version"))),
                "Change receipt",MessageBoxButtons.OK,MessageBoxIcon.Information);
            return true;
        } finally { if(!parent.IsDisposed) parent.Enabled=true; }
    }
}
