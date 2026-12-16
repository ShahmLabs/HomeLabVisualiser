using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows.Forms;
using Obj = System.Collections.Generic.Dictionary<string,object>;

partial class Dashboard {
    List<Entry> environmentMatches;
    void ComposeTracking(Entry row) {
        using(var form=TrackingSheet(row)) {
            var result=form.ShowDialog(this);
            if(result==DialogResult.OK) ShowEnvironmentSources(row.record.Str("uid"));
            if(result==DialogResult.Retry) Edit(row,"compose",imported:row.record.Map("tracked")
                .Where(p=>!Object.Equals(p.Value,row.record.Map("observed").Get(p.Key))).ToDictionary(p=>p.Key,p=>p.Value));
            if(result==DialogResult.Yes) Navigate("History",ownerId:row.id.StartsWith("ollama/")?row.id:"environment/"+row.id.Substring(8));
        }
    }
    Form TrackingSheet(Entry row) {
        var item=row.record;
        var observed=item.Map("observed"); var tracked=item.Map("tracked"); var staged=item.Map("desired");
        string status=item.Str("trackingStatus",observed.Count==0?"Unavailable":"Not tracked");
        string context=observed.Count==0?"No eligible running container":item.Yes("replaced")?
            "Container replaced since tracking began":"Supported variables at container creation";
        if(item.Yes("sourceChanged")) context+="   ·   Draft source changed";
        bool ollama=row.id.StartsWith("ollama/");
        string title=ollama?ServiceName(row.id.Split('/')[1]):ComposeName(row.id);
        if(ollama) {
            staged=item.Map("mapped");
            string files=item.Str("fileChain")=="Different paths"?"Docker and map list different files":
                item.Str("fileChain")=="Same paths"?"Same file list":"File list unverified";
            string gpu=!disconnected && Fresh("Docker")?nodes.Map(item.Str("uid")).Str("gpuRequest","Unknown"):"Unknown";
            context="GPU request    "+gpu+"    ·    "+files;
        }
        var form=Details("Environment tracking",title,context,status,"Environment");
        var table=DetailPage(form,"Environment",ollama?"Setting":"Variable","Docker","Tracked",ollama?"Map":"Staged");
        if(ollama) { table.Columns[0].FillWeight=162; table.Columns[2].Visible=tracked.Count>0; }
        foreach(string key in observed.Keys.Union(tracked.Keys).Union(staged.Keys).OrderBy(k=>k)) {
            int i=table.Rows.Add(ollama?LabelFor(key):key,LimitValue(key,observed.Str(key,"—")),
                LimitValue(key,tracked.Str(key,"—")),LimitValue(key,staged.Str(key,"—")));
            table.Rows[i].Cells[0].ToolTipText=key;
            if(ollama && staged.ContainsKey(key) && observed.Str(key)!=staged.Str(key)) table.Rows[i].Cells[3].Style.ForeColor=Amber;
            if(tracked.Count>0 && observed.Count>0 && tracked.Str(key)!=observed.Str(key))
                table.Rows[i].Cells[1].Style.ForeColor=Amber;
        }
        int left=22;
        Func<string,int,Button> add=(text,width)=>{
            var button=Command(form,text,left,463,width); button.BringToFront();
            left+=width+9;
            return button;
        };
        EventHandler preview=async delegate(object sender,EventArgs e) {
            string action=(string)((Button)sender).Tag;
            form.Enabled=false;
            try {
                var approval=await PopupRead(form.Controls["Context"],"Checking Compose values for "+title+"…","compose/preview",new {target=row.id,source=item.Get("source"),
                    trackingVersion=item.Get("trackingVersion")??0,action=action});
                if(form.IsDisposed || !form.Visible) return;
                form.Enabled=true;
                if(await Confirm(form,title,"compose",approval,"")) { form.Close(); Reload(true); }
            } catch(Exception ex) {
                if(!form.IsDisposed) form.Controls["Context"].Text=ex is ApiError?ex.Message:"Refresh the service and check History.";
            } finally { if(!form.IsDisposed) form.Enabled=true; }
        };
        bool editOverride=ollama && !training && item.Map("overrideChoices").Count>0;
        if(editOverride) add("Edit override…",128).Click+=delegate {
            using(var sheet=RunnerOverrideSheet(row,title)) sheet.ShowDialog(form);
        };
        if(observed.Count>0 && status!="Matches" && (!ollama || item.Yes("canTrack"))) {
            var track=editOverride?add(tracked.Count==0?"Track":"Update",82):add(tracked.Count==0?"Track values":"Update baseline",151);
            track.Tag="adopt"; track.Click+=preview; Accent(track);
        }
        if(!ollama && status=="Drift" && !item.Yes("sourceChanged") && tracked.Keys.All(k=>observed.ContainsKey(k))
            && tracked.Any(p=>!Object.Equals(p.Value,observed.Get(p.Key))))
            add("Load tracked",130).DialogResult=DialogResult.Retry;
        if(tracked.Count>0) {
            var stop=add("Stop tracking",editOverride?118:135); stop.Tag="external"; stop.Click+=preview;
        }
        if(item.ContainsKey("trackingVersion")) add("History",editOverride?81:91).DialogResult=DialogResult.Yes;
        if(ollama && !training && item.Str("uid")!="") add("Source files",editOverride?109:130).DialogResult=DialogResult.OK;
        return form;
    }
    Form RunnerOverrideSheet(Entry row,string title) {
        var item=row.record;
        var choices=item.Map("overrideChoices");
        int bottom=122+choices.Count*37;
        var form=Sheet(title+" · Edit override",bottom+95,topic:"Compose");
        var note=Caption("Save a separate Compose file for review. Docker and AWAC stay unchanged. Device or address changes can interrupt routing if deployed.",TextFont,Hint);
        note.SetBounds(D(20),D(12),D(550),D(61)); form.Controls.Add(note);
        var controls=new Dictionary<string,ComboBox>();
        int y=81;
        foreach(var key in choices.Keys.OrderBy(k=>k)) {
            var label=Caption(LabelFor(key),TextFont,Ink);
            label.SetBounds(D(20),D(y),D(275),D(30)); form.Controls.Add(label);
            var box=new ComboBox {DropDownStyle=ComboBoxStyle.DropDownList,AccessibleName=label.Text};
            box.SetBounds(D(302),D(y),D(266),D(30));
            box.Items.Add("Inherit · "+LimitValue(key,item.Map("mapped").Get(key)??item.Map("observed").Get(key)));
            foreach(string value in choices.Items(key)) {
                string text=LimitValue(key,value);
                box.Items.Add(text==value?text:text+" · "+value);
            }
            box.SelectedIndex=0;
            controls[key]=box; form.Controls.Add(box); y+=37;
        }
        var status=Caption("Only selected changes are exported.",Small,Hint);
        status.SetBounds(D(20),D(y),D(550),D(65)); form.Controls.Add(status);
        var save=Command(form,"Check and save…",284,bottom+40,166); Accent(save);
        var cancel=Command(form,"Cancel",459,bottom+40,109);
        cancel.DialogResult=DialogResult.Cancel; form.CancelButton=cancel;
        save.Click+=async delegate {
            var values=new Obj();
            foreach(var pair in controls) {
                int index=pair.Value.SelectedIndex-1;
                if(index>=0 && !Object.Equals(choices.Items(pair.Key)[index],item.Map("mapped").Get(pair.Key)))
                    values[pair.Key]=choices.Items(pair.Key)[index];
            }
            if(values.Count==0) { status.Text="Choose a value that differs from the deployment map."; return; }
            form.Enabled=false;
            try {
                var result=await PopupRead(status,"Checking the override against the mapped project…","compose/runner-override",
                    new {target=row.id,source=item.Str("source"),values});
                if(form.IsDisposed || !form.Visible) return;
                form.Enabled=true;
                status.Text="Only the selected settings changed in the mapped project. External AWAC overrides are outside this check.";
                if(SaveEnvironmentFile(form,row.id.Split('/')[1]+"-"+DateTime.Now.ToString("yyyyMMdd-HHmmss"),
                        ".override.json","Ollama Compose override",result.Str("override"))) form.Close();
            } catch(Exception ex) {
                if(!form.IsDisposed) status.Text=ex is ApiError?ex.Message:"Could not verify the override. Refresh Docker and retry.";
            } finally { if(!form.IsDisposed) form.Enabled=true; }
        };
        return form;
    }
    void ComposeInputs() {
        using(var sheet=ComposeInputsSheet()) if(sheet!=null) sheet.ShowDialog(this);
    }
    Form ComposeInputsSheet() {
        var links=extra.Rows("inputs").Where(n=>variableOwner=="" || n.Str("uid")==variableOwner)
            .OrderBy(n=>n.Str("rank")=="Overridden").ThenByDescending(n=>n.Yes("review")).ThenByDescending(n=>n.Str("rule").StartsWith("Must"))
            .ThenBy(n=>n.Str("input")).ThenBy(EnvironmentOwner).ToArray();
        if(links.Length==0) return null;
        var f=Sheet("Compose inputs",445,topic:"Environment");
        {
            f.ClientSize=new Size(D(882),D(445));
            var hint=Caption("Select an input to compare Windows and Docker. The original deployment source is unknown.",TextFont,Hint);
            hint.SetBounds(D(21),D(11),D(840),D(32));
            var table=ReviewTable("Compose input references");
            table.SetBounds(D(21),D(51),D(840),D(285));
            table.DefaultCellStyle.WrapMode=DataGridViewTriState.True;
            table.AutoSizeRowsMode=DataGridViewAutoSizeRowsMode.AllCells;
            table.DefaultCellStyle.Padding=new Padding(D(7),D(7),D(6),D(7));
            foreach(string field in new[]{"Input","Rule","Project .env","Container","Variable"}) {
                int col=table.Columns.Add(field,field);
                table.Columns[col].SortMode=DataGridViewColumnSortMode.NotSortable;
            }
            table.Columns[0].FillWeight=150; table.Columns[4].FillWeight=182;
            table.Columns[2].FillWeight=84; table.Columns[3].FillWeight=123;
            table.Columns[1].FillWeight=119;
            foreach(var item in links) {
                string evidence=item.Str("dependency",item.Str("candidate"));
                int i=table.Rows.Add(item.Str("input"),item.Str("rule"),evidence,EnvironmentOwner(item),item.Str("key"));
                if(item.Str("rank")=="Overridden") table.Rows[i].DefaultCellStyle.ForeColor=Hint;
                if(item.Yes("review")) table.Rows[i].Cells[0].Style.ForeColor=Amber;
            }
            var status=Caption("",Small,Hint); status.SetBounds(D(21),D(342),D(840),D(32));
            f.Controls.AddRange(new Control[]{hint,table,status});
            var open=Command(f,"Show variable",21,388,148); Accent(open);
            var candidate=Command(f,"Show input",180,388,134);
            var checkFile=Command(f,"Check file…",352,388,135);
            var save=Command(f,"Save input template…",496,388,195);
            var close=Command(f,"Close",750,388,111); close.DialogResult=DialogResult.Cancel; f.CancelButton=close;
            Action update=delegate {
                if(table.CurrentRow==null) return;
                var item=links[table.CurrentRow.Index];
                status.Text="New session estimate    "+item.Str("preview","Unknown")+"      ·      Container value    "+
                    item.Str("containerValue","Unknown")+"      ·      "+(item.Str("scope")=="environment"?"Compose":"Env file")+"    ·    "+item.Str("rank")+
                    (item.ContainsKey("inputChain")?"    ·    "+String.Join(" → ",item.Items("inputChain")):"")+
                    (item.ContainsKey("branches")?" → {"+String.Join(", ",item.Items("branches"))+"}":"");
                status.AutoEllipsis=true;
                candidate.Visible=item.Str("input")!=item.Str("key") && item.Str("candidate")!="No entry" && item.Str("candidate")!="Unknown";
                checkFile.Enabled=save.Enabled=item.Str("rank")=="Highest observed" && item.Str("coverage")=="Observed" && Fresh("Docker");
            };
            table.CurrentCellChanged+=delegate { update(); };
            f.Shown+=delegate { table.CurrentCell=table[0,0]; update(); table.Focus(); };
            Action<string> show=delegate(string field) {
                if(table.CurrentRow==null) return;
                var link=links[table.CurrentRow.Index];
                f.Close(); FilterVariables("="+link.Str(field),ownerId:link.Str("uid"));
            };
            open.Click+=delegate { show("key"); };
            candidate.Click+=delegate { show("input"); };
            EventHandler review=async delegate(object sender,EventArgs args) {
                if(table.CurrentRow==null) return;
                var selected=links[table.CurrentRow.Index];
                string uid=selected.Str("uid"),owner=EnvironmentOwner(selected);
                var source=extra.Rows("rows").FirstOrDefault(n=>n.Str("uid")==uid && n.Str("key")==selected.Str("key"));
                if(disconnected || !nodes.ContainsKey(uid) || !Fresh("Docker") || selected.Str("coverage")!="Observed" ||
                    Now-source.Num("observedAt")>2*snapshot.Map("effective").Num("pollSeconds")+30) {
                    status.Text="Refresh Environment before checking inputs."; return;
                }
                try {
                    string text="";
                    if(sender==checkFile) using(var picker=new OpenFileDialog {Filter="Environment files|.env;*.env;.env.*;*.env.example|All files|*.*",
                            RestoreDirectory=true,Title="Check project inputs for "+owner}) {
                        if(picker.ShowDialog(f)!=DialogResult.OK) return;
                        text=ReadEnvironmentFile(picker.FileName);
                    }
                    table.Enabled=checkFile.Enabled=save.Enabled=false;
                    Obj result;
                    using(var progress=new BusyLine(status,"Checking Compose inputs…",status.Height))
                        result=await RunLocalModule(new {action="inputs",uid,text,links=links.Where(link=>link.Str("uid")==uid).ToArray()});
                    if(!f.Visible) return;
                    if(result.ContainsKey("error")) { status.Text=result.Str("error"); return; }
                    if(sender==save) {
                        string name=Regex.Replace(owner,@"[^A-Za-z0-9_-]+","-").Trim('-')+".inputs";
                        if(SaveEnvironmentFile(f,name,".env.example","Input template",result.Str("template")))
                            status.Text="Saved blank inputs for "+owner+".";
                        return;
                    }
                    var rows=result.Rows("rows").ToArray();
                    using(var report=Details("Local input check",owner,"Selected file only. Values and deployment sources stay unverified.",
                            rows.Count(r=>r.Yes("review"))+" to review","Environment")) {
                        var fields=DetailPage(report,"Inputs","Input","File","Rule","Variable");
                        fields.Columns[1].FillWeight=75; fields.Columns[3].FillWeight=170;
                        foreach(var row in rows.OrderByDescending(r=>r.Yes("review"))) {
                            int i=fields.Rows.Add(row.Str("input"),row.Str("state"),row.Str("rule"),row.Str("key"));
                            if(row.Yes("review")) fields.Rows[i].Cells[1].Style.ForeColor=Amber;
                        }
                        report.ShowDialog(f);
                    }
                } catch(InvalidDataException) { status.Text="Check the file size (256 KiB maximum) and Node.js."; }
                catch(Exception) { status.Text="Check local file access, UTF-8 encoding and Node.js."; }
                finally { if(f.Visible) table.Enabled=checkFile.Enabled=save.Enabled=true; }
            };
            checkFile.Click+=review; save.Click+=review;
            table.CellDoubleClick+=delegate(object sender,DataGridViewCellEventArgs e) { if(e.RowIndex>=0) show("key"); };
            table.KeyDown+=delegate(object sender,KeyEventArgs e) {
                if(e.KeyCode==Keys.Enter) { e.SuppressKeyPress=true; show("key"); }
            };
            return f;
        }
    }
    async void ShowEnvironmentSources(string uid=null) {
        int token=generation;
        try {
            var inventory=page=="Environment"?extra:await Api("environment");
            if(IsDisposed || generation!=token) return;
            using(var form=EnvironmentSources(uid??variableOwner,inventory)) {
                if(form==null) { footer.Text="No source files for this container. Refresh Docker and check the deployment."; return; }
                form.ShowDialog(this);
            }
        } catch(Exception ex) {
            if(!IsDisposed && token==generation) footer.Text=ex is ApiError?ex.Message:"Could not read source files. Refresh Docker.";
        }
    }
    static bool EditableSource(string path) {
        if(String.IsNullOrEmpty(path) || path.Length<3 || path.IndexOfAny(Path.GetInvalidPathChars())>=0 ||
           path.IndexOf(':',2)>=0 || !new[]{@"D:\Docker\Compose\",@"D:\Docker\private-dns\",@"D:\Docker\rustdesk\",
           @"D:\Docker\Maintenance\WUD-Custom-Updates\",@"D:\Docker\Maintenance\Container-Renames\overrides\"}
           .Any(root=>path.StartsWith(root,StringComparison.OrdinalIgnoreCase))) return false;
        try {
            if(!File.Exists(path) || Path.GetFullPath(path)!=path) return false;
            for(string part=path;part!=null;part=Path.GetDirectoryName(part))
                if((File.GetAttributes(part)&FileAttributes.ReparsePoint)!=0) return false;
            return true;
        } catch(IOException) { return false; }
        catch(UnauthorizedAccessException) { return false; }
    }
    Form EnvironmentSources(string owner,Obj inventory) {
        var files=inventory.Rows("files").Where(n=>owner=="" || n.Str("uid")==owner)
            .OrderBy(EnvironmentOwner).ToArray();
        if(files.Length==0) return null;
        var gaps=files.Where(n=>n.Yes("review")).ToArray();
        string state=disconnected || !Fresh("Docker") || inventory.Items("missing").Contains("Docker")?"Stale":gaps.Length>0?"Partial":"";
        var deployment=inventory.Rows("deployment").Where(n=>owner=="" || n.Str("uid")==owner).ToArray();
        var form=Details("Environment","Source files",(owner==""?"Docker":EnvironmentOwner(files[0]))+"   ·   "+When(files[0].Get("observedAt")),state,"Environment");
        var open=Command(form,"Show variables",22,463,154);
        open.BringToFront();
        Func<Table> active=()=>form.Controls.OfType<Table>().FirstOrDefault(t=>t.Visible);
        var edit=Command(form,"Edit file",188,463,155);
        edit.Visible=false; edit.BringToFront();
        Func<string> selectedPath=delegate {
            var table=active();
            return table==null || table.CurrentRow==null?null:table.CurrentRow.Cells[2].Tag as string;
        };
        Action<string> openFile=delegate(string path) {
            if(training || disconnected || !Fresh("Docker") || !EditableSource(path)) {
                form.Controls["Context"].Text="Refresh Docker and check the selected file."; return;
            }
            try {
                using(System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(
                    Path.Combine(Environment.SystemDirectory,"notepad.exe"),"\""+path+"\""){UseShellExecute=false})) {}
                form.Controls["Context"].Text="Refresh after saving. File changes do not restart containers.";
            } catch(System.ComponentModel.Win32Exception) { form.Controls["Context"].Text="Could not open the file in Notepad."; }
        };
        edit.Click+=delegate { openFile(selectedPath()); };
        Action navigate=delegate {
            var table=active();
            if(table==null || table.CurrentRow==null) return;
            string uid=(string)table.CurrentRow.Tag;
            form.Close();
            if(page=="Environment") FilterVariables("",ownerId:uid);
            else Navigate("Environment",ownerId:uid);
        };
        open.Click+=delegate { navigate(); };
        string observed=form.Controls["Context"].Text;
        foreach(var group in new[]{gaps,files}) {
            if(group.Length==0 || group==gaps && gaps.Length==files.Length) continue;
            string label=group==gaps?"Needs review":"All sources";
            var table=DetailPage(form,label+" ("+group.Length+")","Container","Layer","File","Keys","Result");
            table.SelectionMode=DataGridViewSelectionMode.FullRowSelect;
            table.Columns[0].FillWeight=150; table.Columns[1].FillWeight=109;
            table.Columns[2].FillWeight=254; table.Columns[3].FillWeight=61; table.Columns[4].FillWeight=120;
            table.Columns[0].Visible=owner=="";
            foreach(var item in group) {
                string name=item.Num("count")>1?item.Str("count")+" files":item.Str("name","—");
                string result=SourceStatus(item.Str("status"));
                int i=table.Rows.Add(EnvironmentOwner(item),item.Str("role"),name,item.Str("keys","—"),result);
                table.Rows[i].Tag=item.Str("uid");
                if(item.Str("status")=="Read") table.Rows[i].Cells[2].Tag=item.Str("path");
                if(item.Yes("review")) table.Rows[i].Cells[4].Style.ForeColor=Amber;
            }
            table.CellDoubleClick+=delegate(object sender,DataGridViewCellEventArgs e) { if(e.RowIndex>=0) navigate(); };
            table.KeyDown+=delegate(object sender,KeyEventArgs e) {
                if(e.KeyCode==Keys.Enter) { e.SuppressKeyPress=true; navigate(); }
            };
            table.VisibleChanged+=delegate {
                if(!table.Visible) return;
                form.Controls["Context"].Text=observed;
                if(table.CurrentRow!=null) table.CurrentRow.Selected=true;
            };
        }
        if(deployment.Length>0) DeploymentMap(form,deployment,navigate,owner,
            training || state=="Stale"?new Obj():inventory.Map("mappedFiles"),openFile);
        if(!training && state!="Stale") {
            EventHandler updateEdit=delegate { edit.Visible=EditableSource(selectedPath()); };
            foreach(var table in form.Controls.OfType<Table>()) {
                table.CurrentCellChanged+=updateEdit;
                table.VisibleChanged+=updateEdit;
            }
            form.Shown+=updateEdit;
        }
        if(state!="Stale" && deployment.Any(d=>d.ContainsKey("reviewTarget"))) {
            var inspect=Command(form,"Inspect project",355,463,165);
            inspect.Visible=false; inspect.BringToFront();
            Action update=delegate {
                var table=active();
                string id=table==null || table.CurrentRow==null?null:table.CurrentRow.Tag as string;
                var item=deployment.FirstOrDefault(d=>d.Str("uid")==id && d.ContainsKey("reviewTarget"));
                inspect.Tag=item; inspect.Visible=item!=null;
            };
            foreach(var table in form.Controls.OfType<Table>()) {
                table.CurrentCellChanged+=delegate { update(); };
                table.VisibleChanged+=delegate { update(); };
            }
            form.Shown+=delegate { update(); };
            inspect.Click+=delegate {
                var item=inspect.Tag as Obj;
                if(item!=null) ComposeReview(form,new Obj{{"target",item.Str("reviewTarget")},{"uid",item.Str("uid")},{"inspect",true}});
            };
        }
        form.Shown+=delegate {
            var table=active();
            if(table!=null) { table.CurrentCell=table[table.Columns[0].Visible?0:1,0]; table.Rows[0].Selected=true; table.Focus(); }
        };
        return form;
    }
    void DeploymentMap(Form form,Obj[] owners,Action navigate,string ownerId,Obj mappedFiles,Action<string> openFile) {
        var table=DetailPage(form,"Deployment map","Container","First change","Docker files","Map files","Result");
        table.SelectionMode=DataGridViewSelectionMode.FullRowSelect;
        var compare=Command(form,"Compare layers",188,463,155);
        compare.Visible=false; compare.BringToFront();
        bool scoped=ownerId!="";
        string selected=ownerId;
        Action show=delegate {
            bool detail=selected!="";
            table.Rows.Clear();
            table.Columns[0].Visible=!detail;
            table.Columns[0].FillWeight=192;
            table.Columns[1].HeaderText=detail?"Layer":"First change";
            table.Columns[2].HeaderText=detail?"Docker label":"Docker files";
            table.Columns[3].HeaderText=detail?"Map":"Map files";
            table.Columns[1].FillWeight=122;
            table.Columns[2].FillWeight=detail?240:110;
            table.Columns[3].FillWeight=detail?240:96;
            table.Columns[4].FillWeight=146;
            compare.Text=detail?"All containers":"Compare layers";
            foreach(var owner in owners) {
                var layers=owner.Rows("layers").ToArray();
                if(!detail) {
                    var first=layers.FirstOrDefault(l=>l.Str("status")!="Same path");
                    int i=table.Rows.Add(EnvironmentOwner(owner),first.Str("role","—"),
                        layers.Length==0?"—":layers.Count(l=>l.ContainsKey("docker")).ToString(),
                        layers.Length==0?"—":layers.Count(l=>l.ContainsKey("mapped")).ToString(),owner.Str("status"));
                    table.Rows[i].Tag=owner.Str("uid");
                    if(owner.Str("status")!="Same paths") table.Rows[i].Cells[4].Style.ForeColor=Amber;
                } else if(owner.Str("uid")==selected) {
                    foreach(var layer in layers.DefaultIfEmpty(new Obj())) {
                        var docker=layer.Map("docker"); var mapped=layer.Map("mapped");
                        int i=table.Rows.Add("",layer.Str("role","—"),docker.Str("name",docker.Count>0?"Hidden":"—"),
                            mapped.Str("name",mapped.Count>0?"Hidden":"—"),
                            layer.Str("status",owner.Str("status")));
                        table.Rows[i].Tag=selected;
                        if(layer.Str("status")!="Same path") table.Rows[i].Cells[4].Style.ForeColor=Amber;
                        table.Rows[i].Cells[2].ToolTipText=docker.Str("name")+"\n"+docker.Str("fileId");
                        table.Rows[i].Cells[3].ToolTipText=mapped.Str("name")+"\n"+mapped.Str("fileId");
                        string path=mappedFiles.Str(mapped.Str("fileId"));
                        if(EditableSource(path)) table.Rows[i].Cells[3]=new DataGridViewLinkCell {
                            Value=mapped.Str("name"),Tag=path,LinkColor=Blue,ActiveLinkColor=Sea,TrackVisitedState=false,
                            ToolTipText="Edit the deployment file in Notepad\n"+path
                        };
                    }
                }
            }
        };
        Action update=delegate {
            if(!table.Visible || table.CurrentRow==null || table.CurrentRow.Tag==null) return;
            var owner=owners.First(o=>o.Str("uid")==(string)table.CurrentRow.Tag);
            compare.Enabled=selected!="" || owner.Items("layers").Length>0;
            form.Controls["Context"].Text=(selected==""?"":EnvironmentOwner(owner)+"   ·   ")+"Paths only   ·   "+When(owner.Get("observedAt"));
        };
        Action toggle=delegate {
            string previous=selected;
            if(selected=="") {
                if(!compare.Enabled || table.CurrentRow==null) return;
                selected=(string)table.CurrentRow.Tag;
            } else selected="";
            show();
            var target=table.Rows.Cast<DataGridViewRow>().FirstOrDefault(row=>selected==""?
                (string)row.Tag==previous:(string)row.Cells[4].Value!="Same path");
            table.CurrentCell=(target??table.Rows[0]).Cells[selected==""?0:1];
            table.Focus();
            update();
        };
        show();
        compare.Click+=delegate { toggle(); };
        table.VisibleChanged+=delegate { compare.Visible=table.Visible && !scoped; update(); };
        table.CurrentCellChanged+=delegate { update(); };
        table.CellContentClick+=delegate(object sender,DataGridViewCellEventArgs e) {
            if(e.RowIndex>=0 && e.ColumnIndex==3 && table[3,e.RowIndex] is DataGridViewLinkCell)
                openFile((string)table[3,e.RowIndex].Tag);
        };
        table.CellDoubleClick+=delegate(object sender,DataGridViewCellEventArgs e) {
            if(e.RowIndex>=0 && !(e.ColumnIndex==3 && table[3,e.RowIndex] is DataGridViewLinkCell)) {
                if(selected=="") toggle(); else navigate();
            }
        };
        table.KeyDown+=delegate(object sender,KeyEventArgs e) {
            if(e.KeyCode!=Keys.Enter) return;
            e.SuppressKeyPress=true;
            if(table.CurrentCell is DataGridViewLinkCell) openFile((string)table.CurrentCell.Tag);
            else if(selected=="") toggle();
            else navigate();
        };
    }
    void EnvironmentFiles() {
        string uid=variableOwner;
        var menu=new ContextMenuStrip {Font=TextFont};
        menu.Closed+=delegate { BeginInvoke(new Action(menu.Dispose)); };
        if(extra.Rows("files").Any(n=>n.Str("uid")==uid))
            menu.Items.Add("Source files").Click+=delegate { ShowEnvironmentSources(); };
        var toggle=menu.Items.Add(compareFiles?"Show variables":"Compare declarations");
        toggle.Enabled=compareFiles || rows.Any(r=>r.record.Items("declarations").Length>0);
        toggle.Click+=delegate {
            compareFiles=!compareFiles; offset=0; sortField=null; expandedKeys=false; Populate();
        };
        if(extra.Rows("inputs").Any(n=>n.Str("uid")==uid))
            menu.Items.Add("Compose inputs").Click+=delegate { ComposeInputs(); };
        var compare=menu.Items.Add("Compare local .env…");
        compare.Enabled=!disconnected && nodes.ContainsKey(uid) && Fresh("Docker");
        compare.Click+=delegate {
            var targets=extra.Rows("rows").Where(n=>n.Str("uid")==uid && n.Str("access")=="Draft")
                .Select(n=>n.Str("target")).Distinct().ToArray();
            string target=targets.Length==1?targets[0]:"";
            var editor=extra.Map("editors").Map(target);
            Action<Obj> load=null;
            if(target!="" && editor.Str("uid")==uid) load=values=>
                Edit(new Entry{id=target,record=editor,cells=new[]{ComposeName(target)}},"compose",imported:values);
            ImportEnvironment(this,uid,load==null?Sources.Map("Docker").Map("preferences").Map(uid):editor.Map("observed"),load);
        };
        var keys=environmentMatches.Select(r=>r.record)
            .Where(n=>n.Str("uid")==uid && (n.Str("observed")!="Absent" ||
                n.Rows("declarations").Any(d=>d.Str("rank")!="Candidate")))
            .Select(n=>n.Str("key")).Where(k=>Regex.IsMatch(k,@"\A[A-Za-z_][A-Za-z_0-9]{0,127}\z"))
            .Distinct().OrderBy(k=>k,StringComparer.Ordinal).ToArray();
        var save=menu.Items.Add("Save blank template…   ("+keys.Length+(keys.Length==1?" key)":" keys)"));
        save.Enabled=keys.Length>0;
        save.Click+=delegate {
            string name=Regex.Replace(nodes.Map(uid).Str("name","container"),@"[^A-Za-z0-9_-]+","-").Trim('-');
            string text="# Blank template. Fill in the values before use.\r\n"+String.Concat(keys.Select(k=>k+"=\r\n"));
            if(SaveEnvironmentFile(this,name+"."+DateTime.Now.ToString("yyyyMMdd-HHmmss"),".env.example","Blank template",text))
                footer.Text="Saved "+keys.Length+" keys without values.";
        };
        menu.Show(secondary,0,secondary.Height);
    }

    static Obj UserOverrides(string text,Dictionary<string,object[]> choices) {
        var draft=new Obj();
        int line=0;
        using(var reader=new StringReader(text)) {
            string raw;
            while((raw=reader.ReadLine())!=null) {
                line++;
                string entry=raw.Trim();
                if(entry=="" || entry.StartsWith("#")) continue;
                var match=Regex.Match(entry,@"\A([a-zA-Z_][a-zA-Z_0-9]*)\s*=\s*([a-zA-Z0-9]+)\z");
                string key=match.Groups[1].Value.ToUpperInvariant(),value=match.Groups[2].Value.ToLowerInvariant();
                if(!match.Success || !choices.ContainsKey(key) || !choices[key].Contains(value))
                    throw new FormatException("Line "+line+" requires a supported user preference and a literal value.");
                if(draft.ContainsKey(key)) throw new FormatException("Repeated preference on line "+line+".");
                draft[key]=value;
            }
        }
        if(draft.Count==0) throw new FormatException("No user overrides found.");
        return draft;
    }

    static string ReadEnvironmentFile(string path) {
        using(var file=File.OpenRead(path)) {
            if(file.Length>262144) throw new InvalidDataException();
            using(var reader=new StreamReader(file,new UTF8Encoding(false,true),false))
                return reader.ReadToEnd().TrimStart('\uFEFF');
        }
    }
    void ImportEnvironment(Form parent,string uid,Obj observed,Action<Obj> load) {
        using(var picker=new OpenFileDialog {Filter="Environment files|.env;*.env;.env.*;*.env.example|All files|*.*",
            RestoreDirectory=true,Title="Compare a local environment file"}) {
            if(picker.ShowDialog(parent)!=DialogResult.OK) return;
            var node=nodes.Map(uid);
            var draft=new Obj();
            using(var f=Sheet("Compare .env · "+ComponentName(node),494,topic:"Environment")) {
                f.ClientSize=new Size(D(824),D(494));
                var summary=Caption("Reading local declarations…",TextFont,Hint);
                summary.SetBounds(D(20),D(9),D(784),D(40));
                var filter=new TextBox {AccessibleName="Filter variable names and references",MaxLength=128};
                filter.SetBounds(D(20),D(442),D(231),D(30)); filter.Enabled=false;
                var table=ReviewTable("Local file compared with Docker");
                table.SetBounds(D(20),D(54),D(784),D(368));
                table.ReadOnly=false;
                table.Columns.Add(new DataGridViewCheckBoxColumn {Name="Load",HeaderText="Load",FillWeight=54,
                    SortMode=DataGridViewColumnSortMode.NotSortable,Visible=false});
                foreach(string label in new[]{"Variable","File","Docker","Comparison","References"})
                    table.Columns[table.Columns.Add(label,label)].ReadOnly=true;
                table.Columns[1].FillWeight=167; table.Columns[4].FillWeight=114;
                var count=Caption("",Small,Hint); count.SetBounds(D(266),D(437),D(215),D(36));
                f.Controls.AddRange(new Control[]{summary,table,filter,count});
                var accept=Command(f,"Load selected",625,438,179); Accent(accept); accept.Enabled=accept.Visible=false;
                accept.DialogResult=DialogResult.OK;
                var cancel=Command(f,"Close",693,438,111); cancel.DialogResult=DialogResult.Cancel; f.CancelButton=cancel;
                table.CurrentCellDirtyStateChanged+=delegate {
                    if(table.IsCurrentCellDirty) table.CommitEdit(DataGridViewDataErrorContexts.Commit);
                };
                table.CellValueChanged+=delegate(object sender,DataGridViewCellEventArgs e) {
                    if(e.RowIndex<0 || e.ColumnIndex!=0) return;
                    var row=table.Rows[e.RowIndex];
                    var item=row.Tag as Obj;
                    if(item==null || !item.ContainsKey("choice")) return;
                    if(true.Equals(row.Cells[0].Value)) draft[item.Str("key")]=item.Get("choice");
                    else draft.Remove(item.Str("key"));
                    accept.Enabled=draft.Count>0;
                    accept.Text=draft.Count>0?"Load selected ("+draft.Count+")":"Load selected";
                };
                f.Shown+=async delegate {
                    SendMessage(filter.Handle,0x1501,(IntPtr)1,"Filter key or reference");
                    try {
                        if(disconnected || node.Count==0 || !Fresh("Docker")) { summary.Text="Refresh Docker before comparing."; return; }
                        string text;
                        try { text=ReadEnvironmentFile(picker.FileName); }
                        catch(InvalidDataException) { summary.Text="Choose a file no larger than 256 KiB."; return; }
                        Obj result;
                        using(var progress=new BusyLine(summary,"Comparing environment values…",summary.Height))
                            result=await RunLocalModule(new {action="environment",text,keys=node.Items("environment"),
                            emptyKeys=node.Items("emptyKeys"),observed,choices=Sources.Map("Docker").Map("choices")});
                        if(!f.Visible) return;
                        if(result.ContainsKey("error")) { summary.ForeColor=Amber; summary.Text=result.Str("error"); return; }
                        var entries=result.Rows("rows").OrderByDescending(r=>r.ContainsKey("choice"))
                            .ThenByDescending(r=>r.Str("comparison")=="Differs").ToArray();
                        bool editable=load!=null && entries.Any(r=>r.ContainsKey("choice"));
                        table.Columns[0].Visible=accept.Visible=editable;
                        table.Columns[5].Visible=entries.Any(r=>r.Items("refs").Length>0);
                        if(editable) { cancel.Text="Cancel"; cancel.Left=D(504); }
                        summary.Text=entries.Length==0?"No declarations in this file.":entries.Length+" keys    ·    "+
                            entries.Count(r=>r.Str("comparison")=="Differs")+" differ    ·    "+
                            entries.Count(r=>r.Str("comparison")=="File only")+" file only    ·    "+
                            (editable?"Select values to load into a local draft.":"Comparison only");
                        Action render=delegate {
                            string term=filter.Text.Trim();
                            table.Rows.Clear();
                            foreach(var item in entries) {
                                string key=item.Str("key"),refs=Val(item.Get("refs"));
                                if((key+" "+refs).IndexOf(term,StringComparison.OrdinalIgnoreCase)<0) continue;
                                var row=table.Rows[table.Rows.Add(draft.ContainsKey(key),key,item.Str("choice",item.Str("state")),
                                    item.Str("observed",item.Str("current")),item.Str("comparison"),refs)];
                                if(editable && !item.ContainsKey("choice")) {
                                    row.Cells[0]=new DataGridViewTextBoxCell();
                                    row.Cells[0].ReadOnly=true;
                                }
                                if(item.Str("comparison")=="Differs") row.Cells[4].Style.ForeColor=Amber;
                                row.Tag=item;
                            }
                            count.Text=term==""?"":table.RowCount+" of "+entries.Length+" shown";
                        };
                        filter.TextChanged+=delegate { render(); };
                        render(); filter.Enabled=entries.Length>0; filter.Focus();
                    } catch(Exception) {
                        if(!f.Visible) return;
                        summary.ForeColor=Amber;
                        summary.Text="Cannot compare. Check file access, UTF-8 encoding and the local Node.js installation.";
                        accept.Visible=false;
                    }
                };
                if(f.ShowDialog(parent)==DialogResult.OK && load!=null && draft.Count>0) load(draft);
            }
        }
    }

    Form ProfileSheet(string project,Obj pinned,Obj observed,Action<Obj> load,string inputError="",Action<string> removed=null) {
            bool deployment=observed==null;
            var f=Sheet("Compose profiles · "+project,515,topic:"Compose");
            var list=new ListBox {AccessibleName="Base profile",BorderStyle=BorderStyle.FixedSingle,IntegralHeight=false};
            list.SetBounds(D(20),D(18),D(550),D(96));
            var apply=Command(f,deployment?"Select profile":"Load into draft",20,123,159);
            var remove=Command(f,"Remove",455,123,115);
            var table=ReviewTable("Profile and overrides");
            table.SetBounds(D(20),D(171),D(550),D(158));
            table.Columns.Add("Variable","Variable");
            table.Columns.Add("Base","Profile");
            table.Columns.Add("Value",deployment?"Inputs":"Overrides");
            table.Columns[0].FillWeight=335;
            table.Columns[0].DefaultCellStyle.Font=Small;
            table.RowTemplate.Height=D(25);
            table.DefaultCellStyle.Padding=new Padding(D(4),0,0,0);
            var values=Caption("",Small,Hint);
            values.SetBounds(D(20),D(330),D(550),D(34));
            var name=new TextBox {AccessibleName="New profile name",MaxLength=48};
            name.SetBounds(D(20),D(368),D(265),D(30));
            var shared=new CheckBox {Text="All projects",AutoSize=true,FlatStyle=FlatStyle.Flat,ForeColor=Ink};
            shared.FlatAppearance.CheckedBackColor=Selection;
            shared.Location=new System.Drawing.Point(D(300),D(370));
            var save=Command(f,"Save profile",438,363,132);
            var error=Caption("",Small,Amber); error.SetBounds(D(20),D(406),D(550),D(40));
            f.Controls.AddRange(new Control[]{list,table,values,name,shared,error});
            var cancel=Command(f,"Close",457,455,113); cancel.DialogResult=DialogResult.Cancel; f.CancelButton=cancel;
            Obj[] profiles=new Obj[0];
            Func<Obj> selected=()=>list.SelectedIndex>0?profiles[list.SelectedIndex-1]:null;
            Func<Obj> supported=()=>selected().Map("effective").Where(p=>deployment || observed.ContainsKey(p.Key)).ToDictionary(p=>p.Key,p=>p.Value);
            Action state=delegate {
                var row=selected();
                var usable=supported();
                var inherited=row.Map("effective");
                table.Rows.Clear();
                foreach(var key in inherited.Keys.Union(pinned.Keys).OrderBy(k=>k)) {
                    int i=table.Rows.Add(key,inherited.Str(key,"—"),pinned.Str(key,"—"));
                    if(!deployment && !observed.ContainsKey(key)) table.Rows[i].DefaultCellStyle.ForeColor=Hint;
                    if(pinned.ContainsKey(key) && inherited.ContainsKey(key) && pinned.Str(key)!=inherited.Str(key))
                        table.Rows[i].Cells[2].Style.ForeColor=Sea;
                }
                table.ClearSelection();
                values.ForeColor=inputError==""?Hint:Amber;
                values.Text=inputError!=""?inputError:inherited.Count>usable.Count?"Only supported fields load into this service.":
                    pinned.Count==0?(deployment?"Enter settings in Inputs (.env) to save a profile.":"Choose overrides in the editor to save a profile."):
                    deployment?"Inputs take priority. Profiles supply matching references only.":"Save the overrides as a new profile.";
                apply.Enabled=usable.Count>0;
                remove.Enabled=row!=null;
                shared.Visible=row.Str("project")=="";
                shared.Enabled=list.Enabled;
                if(row.Str("project")!="") shared.Checked=false;
                save.Enabled=list.Enabled && pinned.Count>0 && name.Text.Trim()!="";
                save.Text=row==null?"Save profile":"Save derived";
            };
            list.SelectedIndexChanged+=delegate { state(); };
            name.TextChanged+=delegate {
                error.Text="";
                save.Enabled=list.Enabled && pinned.Count>0 && name.Text.Trim()!="";
            };
            apply.Click+=delegate { load(deployment?selected():supported()); f.Close(); };
            EventHandler request=async delegate(object sender,EventArgs e) {
                object body=null;
                if(sender==save) body=new {name=name.Text.Trim(),project=shared.Checked?"":project,parent=selected().Get("id"),values=pinned};
                if(sender==remove) {
                    if(MessageBox.Show(f,"Remove "+selected().Str("name")+" from saved profiles?","Remove profile",
                        MessageBoxButtons.YesNo,MessageBoxIcon.Question,MessageBoxDefaultButton.Button2)!=DialogResult.Yes) return;
                    body=new {remove=selected().Get("id")};
                }
                list.Enabled=save.Enabled=apply.Enabled=remove.Enabled=name.Enabled=shared.Enabled=false;
                error.Text=""; error.ForeColor=Amber;
                try {
                    var data=await PopupRead(error,sender==remove?"Removing profile…":sender==save?"Saving profile…":"Reading profiles…","profiles",body);
                    if(!f.Visible) return;
                    if(removed!=null && sender==remove) removed(selected().Str("id"));
                    profiles=data.Rows("profiles").Where(p=>p.Str("project")=="" || p.Str("project")==project).ToArray();
                    list.Items.Clear(); list.Items.Add("No base profile");
                    foreach(var p in profiles) list.Items.Add(p.Str("name")+"    ·    "+(p.Str("project")==""?"All projects":project));
                    name.Clear(); list.SelectedIndex=sender==save?profiles.Length:0;
                    if(sender==save) { error.ForeColor=Hint; error.Text="Saved   ·   "+selected().Str("name"); }
                } catch(Exception ex) {
                    if(f.Visible) error.Text=ex is ApiError?ex.Message:"Could not verify profiles. Reopen to check the result.";
                } finally {
                    if(f.Visible) { list.Enabled=name.Enabled=list.Items.Count>0; state(); }
                }
            };
            f.Shown+=delegate { SendMessage(name.Handle,0x1501,(IntPtr)1,"New profile name"); request(f,EventArgs.Empty); };
            save.Click+=request; remove.Click+=request;
            return f;
    }
}
