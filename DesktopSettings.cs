using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;
using Obj = System.Collections.Generic.Dictionary<string,object>;

partial class Dashboard {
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
            for(int i=0;i<row.cells.Length;i++) if(grid.Columns[i].Name!="Service")
                text.AppendLine(grid.Columns[i].HeaderText+"\t"+row.cells[i]);
            text.AppendLine();
            var n=row.record;
            bool component=nodes.ContainsKey(row.id);
            if(page=="Media apps") {
                text.AppendLine(n.Get("stored")!=null?"Stored configuration":"Preferences");
                foreach(var p in n.Map(n.Get("stored")!=null?"stored":"values"))
                    text.AppendLine(LabelFor(p.Key)+"    "+Val(p.Value));
                if(n.Yes("unverified")) text.AppendLine("API identity or connection unverified.");
            } else if(page=="History") {
                text.AppendLine("Before    "+Val(n.Get("before"))).AppendLine("After    "+Val(n.Get("after")))
                    .AppendLine().AppendLine("Approval").AppendLine(n.Str("fingerprint"));
            } else if(page=="Environment") {
                if(n.Get("path")!=null) text.AppendLine(n.Str("path"));
                text.AppendLine("Only recognized non-secret settings can be edited here.");
            } else if(component) {
                text.AppendLine("Observed    "+When(Sources.Map(owners.Str(row.id)).Get("observed")));
                foreach(string key in new[]{"image","address","port","protocol","mapping","restartPolicy","oomKilled","privileged","path","publisher","description"})
                    if(n.Get(key)!=null) text.AppendLine(LabelFor(key)+"    "+Val(n.Get(key)));
                if(n.Str("kind")=="container" && Fresh("Stats")) {
                    var sample=Stats.Map("samples").Map(row.id);
                    text.AppendLine("Processes    "+sample.Str("pids","—")).AppendLine("Network RX / TX    "+sample.Str("network","—"))
                        .AppendLine("Block read / write    "+sample.Str("io","—"));
                }
            }
            if(component) {
                text.AppendLine().AppendLine("Relationships");
                foreach(var src in Sources.Values.OfType<Obj>()) foreach(var edge in src.Rows("edges")) {
                    if(edge.Str("a")==row.id) text.AppendLine("→  "+edge.Str("relation")+"   "+nodes.Map(edge.Str("b")).Str("name"));
                    else if(edge.Str("b")==row.id) text.AppendLine("←  "+nodes.Map(edge.Str("a")).Str("name")+"   "+edge.Str("relation"));
                }
                Command(f,"Topology",20,424,112).Click+=delegate { Web("map",row.id); };
                Command(f,"AI brief",141,424,108).Click+=delegate { Web("brief",row.id); };
                if(n.Str("kind")=="container") {
                    Command(f,"Environment",258,424,125).Click+=delegate {
                        f.Close(); Navigate("Environment"); search.Text=n.Str("name");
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
        if(r==null) return;
        switch(page) {
            case "Incidents": Run("acknowledge",new { id=r.record.Get("id"),opened=r.record.Get("opened") }); break;
            case "Inventory": Web("map",r.id); break;
            case "Environment": Web("environment"); break;
            case "Compose": Web("compose"); break;
            case "Media apps": Web(r.record.Get("tasks")!=null?"jobs":"media",r.record.Map("binding").Str("uid")); break;
            case "Backups": Run("backups",new {action="verify",name=r.id}); break;
            default: Edit(r,"ram"); break;
        }
    }
    void OpenRow() {
        var row=Selected;
        if(row==null) return;
        switch(page) {
            case "Settings": Edit(row,"settings"); break;
            case "Startup": Edit(row,"startup"); break;
            case "Windows": Edit(row,"windows"); break;
            case "Compose": Edit(row,"compose"); break;
            case "Environment": OpenVariable(row); break;
            case "Media apps": if(row.record.Yes("supported")) Edit(row,"media"); else Inspect(row); break;
            default: Inspect(row); break;
        }
    }
    async void OpenVariable(Entry row) {
        bool windows=row.cells[1]=="Windows";
        if(windows && row.cells[2]=="process" || !windows && !Sources.Map("Docker").Map("choices").ContainsKey(row.cells[0])) {
            Inspect(row); return;
        }
        int id=generation;
        string route=windows?"windows":"compose";
        primary.Enabled=false;
        try {
            var data=await Api(route);
            if(id!=generation || IsDisposed || row!=Selected) return;
            if(windows) {
                var pref=data.Rows("rows").FirstOrDefault(p=>p.Str("target")==row.id);
                if(pref!=null) {
                    Edit(new Entry{id=row.id,record=pref,cells=row.cells},route);
                    return;
                }
            } else {
                string uid=row.record.Str("uid",row.id.Split('/')[0]);
                foreach(var pair in data) {
                    var n=(Obj)pair.Value;
                    if(n.Str("uid")!=uid || !n.Map("observed").ContainsKey(row.cells[0])) continue;
                    Edit(new Entry{id=pair.Key,record=n,cells=new[]{pair.Key.Substring(8)}},route);
                    return;
                }
            }
            Inspect(row);
        } catch(Exception ex) {
            if(!IsDisposed && id==generation) footer.Text=ex is ApiError?ex.Message:"Cannot verify the source. Refresh and retry.";
        } finally { if(!IsDisposed && id==generation) Actions(); }
    }
    static string LabelFor(string key) {
        switch(key) {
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
            default:return Char.ToUpperInvariant(key[0])+key.Substring(1);
        }
    }
    void Edit(Entry r,string route) {
        var n=r.record;
        var labels=new Dictionary<string,string>();
        var options=new Dictionary<string,object[]>();
        var bounds=new Dictionary<string,int[]>();
        Obj values=new Obj(), previous=new Obj(), draft=new Obj();
        string caption=r.cells[0], impact="";
        bool omitNull=false;
        if(route=="settings") {
            caption="Monitoring preferences"; values=extra.Map("values"); previous=extra.Map("previous");
            foreach(var p in extra.Map("schema")) {
                var rule=(Obj)p.Value;
                labels[p.Key]=rule.Str("label"); bounds[p.Key]=new[]{(int)rule.Num("min"),(int)rule.Num("max")};
            }
            draft["revision"]=extra.Get("revision");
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
            if(n.Yes("unavailable") || startup && !n.Yes("idle")) { Inspect(r); return; }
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
            impact="Local staging only. No file or running container changes. WUD · "+n.Str("policy")+" · "+n.Str("baseline");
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
        using(var form=Sheet(caption,201+values.Count*46)) {
            var head=Caption(caption,Section,Ink);
            head.SetBounds(D(22),D(12),D(550),D(39)); form.Controls.Add(head);
            var note=Caption(impact,TextFont,Hint);
            note.SetBounds(D(22),D(50),D(545),D(53)); form.Controls.Add(note);
            var controls=new Dictionary<string,Control>();
            int y=113;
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
            if(previous.Count!=0) Command(form,"Load previous",22,y+33,132).Click+=delegate {
                foreach(var p in previous) if(controls.ContainsKey(p.Key)) {
                    var input=controls[p.Key];
                    if(input is ComboBox) ((ComboBox)input).SelectedIndex=Array.IndexOf(options[p.Key],p.Value);
                    else ((NumericUpDown)input).Value=Convert.ToDecimal(p.Value);
                }
            };
            if(n.Map("rss").Yes("supported")) Command(form,"RSS schedule",166,y+33,131).Click+=delegate {
                form.Close(); Edit(new Entry{id=r.id,record=n.Map("rss"),cells=r.cells},"media");
            };
            var cancel=Command(form,"Cancel",320,y+33,90); cancel.DialogResult=DialogResult.Cancel; form.CancelButton=cancel;
            var preview=Command(form,"Preview change",420,y+33,147); Accent(preview);
            form.AcceptButton=preview;
            preview.Click+=async delegate {
                var result=new Obj();
                foreach(var p in controls) {
                    var combo=p.Value as ComboBox;
                    if(combo!=null && combo.SelectedIndex<0) {error.Text="Choose a supported value."; return;}
                    object v=combo!=null?options[p.Key][combo.SelectedIndex]:(int)((NumericUpDown)p.Value).Value;
                    if(v!=null || !omitNull) result[p.Key]=v;
                }
                if(route=="ram" || route=="startup" || route=="windows") foreach(var p in result) draft[p.Key]=p.Value;
                else draft["values"]=result;
                preview.Enabled=false; error.Text="Checking the current values…";
                foreach(Control c in form.Controls) if(c!=cancel && !(c is Label)) c.Enabled=false;
                try {
                    var approval=await Api(route+"/preview",draft);
                    if(form.IsDisposed || !form.Visible) return;
                    error.Text="";
                    if(await Confirm(form,caption,route,approval,impact)) { form.Close(); Reload(true); }
                } catch(Exception ex) {
                    if(!form.IsDisposed) error.Text=ex is ApiError?ex.Message:"Request failed. Check History before retrying.";
                } finally {
                    if(!form.IsDisposed) {
                        preview.Enabled=true;
                        foreach(Control c in form.Controls) c.Enabled=true;
                    }
                }
            };
            form.ShowDialog(this);
        }
    }

    async Task<bool> Confirm(Form parent,string caption,string route,Obj approval,string impact) {
        var plan=approval.Map("plan");
        object before=plan.Get("before"), after=plan.Get("after")??plan.Get("values");
        var text=new StringBuilder(caption).AppendLine().AppendLine(impact).AppendLine();
        text.AppendLine(plan.Str("target")).AppendLine(plan.Str("path"));
        if(before is Obj && after is Obj) {
            foreach(string k in ((Obj)before).Keys.Union(((Obj)after).Keys)) {
                string a=Val(((Obj)before).Get(k)),b=Val(((Obj)after).Get(k));
                if(a!=b) text.AppendLine(LabelFor(k)+"    "+a+"  →  "+b);
            }
        } else text.AppendLine(Val(before)+"  →  "+Val(after));
        if(route=="windows") text.AppendLine("New session    "+Val(plan.Get("effective")));
        if(route=="compose") text.AppendLine("Deployment remains with the stack owner.");
        text.AppendLine().AppendLine("Expires "+When(plan.Get("expires"))).AppendLine(approval.Str("fingerprint"));
        text.AppendLine().AppendLine("Restoring previous values requires a separate review and approval.");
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
            MessageBox.Show(parent,response.Str("outcome","Saved")+"   ·   "+response.Str("id",response.Str("revision",response.Str("version"))),
                "Change receipt",MessageBoxButtons.OK,MessageBoxIcon.Information);
            return true;
        } finally { if(!parent.IsDisposed) parent.Enabled=true; }
    }
}
