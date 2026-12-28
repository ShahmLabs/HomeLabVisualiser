using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Windows.Forms;
using Obj = System.Collections.Generic.Dictionary<string,object>;

partial class Dashboard {
    ContextMenuStrip ContainerMenu(string id,Obj node,Form details=null,Entry row=null) {
        var menu=new ContextMenuStrip {Font=TextFont};
        Action leave=delegate { if(details!=null) details.Close(); };
        if(!disconnected)
            menu.Items.Add("Logs and health checks…").Click+=delegate { leave(); ContainerLogs(id,node); };
        if(node.ContainsKey("stack"))
            menu.Items.Add("Service settings").Click+=delegate { leave(); ManageStack(id,node); };
        if(node.Str("name")=="flaresolverr") {
            var idle=snapshot.Map("flareIdle");
            bool enabled=idle.Str("uid")==id;
            menu.Items.Add(enabled?"Disable idle cleanup…":"Enable idle cleanup…").Click+=async delegate {
                leave();
                try {
                    var review=await Api("idle/preview",new {uid=id,enabled=!enabled});
                    if(!IsDisposed && await Confirm(this,"FlareSolverr","idle",review,"")) Reload(true);
                } catch(Exception ex) { if(!IsDisposed) footer.Text=ex is ApiError?ex.Message:"Refresh FlareSolverr and retry."; }
            };
        }
        menu.Items.Add(PageName("Settings")).Click+=delegate { leave(); Navigate("Settings",ownerId:id); };
        if(row!=null) {
            menu.Items.Add("Environment").Click+=delegate { Navigate("Environment",ownerId:id); };
            menu.Items.Add("RAM alert...").Click+=delegate { Edit(row,"ram"); };
            menu.Items.Add("AI brief").Click+=delegate { ComponentBrief(id); };
        }
        if(Fresh("Docker") && !disconnected && (node.ContainsKey("powerActions") || node.ContainsKey("restartTarget"))) {
            menu.Items.Add(new ToolStripSeparator());
            var blocker=node.Map("powerBlocker");
            if(nodes.ContainsKey(blocker.Str("uid")))
                menu.Items.Add("Open "+blocker.Str("service")).Click+=delegate { leave(); Navigate("Containers",selectId:blocker.Str("uid")); };
            foreach(string op in node.Items("powerActions")) {
                string label=op=="adopt"?"Accept current state":Sentence(op)+" container";
                menu.Items.Add(label+"...").Click+=delegate { leave(); PreviewContainerAction(id,op); };
            }
            if(node.ContainsKey("restartTarget")) {
                if(node.ContainsKey("powerActions")) menu.Items.Add(new ToolStripSeparator());
                var runtime=new ToolStripMenuItem("Restart policy · "+PolicyName(node.Str("restartPolicy")));
                menu.Items.Add(runtime);
                foreach(string policy in new[]{"unless-stopped","always","on-failure","no"}) {
                    var item=new ToolStripMenuItem(PolicyName(policy)) {Checked=policy==node.Str("restartPolicy")};
                    runtime.DropDownItems.Add(item); item.Enabled=!item.Checked;
                    item.Click+=delegate { leave(); PreviewRestartPolicy(id,policy); };
                }
            }
            if(node.ContainsKey("restartTarget") && node.ContainsKey("powerActions")) {
                var file=new ToolStripMenuItem("Compose file");
                menu.Items.Add(file);
                file.DropDownItems.Add("Reading saved policy…").Enabled=false;
                bool requested=false;
                file.DropDownOpening+=delegate {
                    if(requested) return;
                    requested=true;
                    LoadFilePolicy(details??this,file,id,"compose/"+node.Str("restartTarget"));
                };
            }
        }
        menu.Closed+=delegate { if(!IsDisposed) BeginInvoke(new Action(menu.Dispose)); };
        return menu;
    }

    void ContainerLogs(string id,Obj node) {
        using(var f=Details("Logs and health checks",ComponentName(node),"Reading Docker…","","Containers","Compare recent log patterns with health checks. Confirm the latest check time before treating an older failure as an active outage.")) {
            var logs=DetailPage(f,"Log patterns","Pattern","Lines","First seen","Last seen");
            logs.Columns[0].FillWeight=142; logs.Columns[1].FillWeight=54;
            logs.Columns[2].FillWeight=logs.Columns[3].FillWeight=108;
            var checks=DetailPage(f,"Health checks","Finished","Duration","Exit code","Result");
            var refresh=Command(f,"Refresh",22,463,103);
            refresh.BringToFront();
            var note=Caption("Pattern matches only. Raw messages stay out of the report.",TextFont,Hint);
            note.SetBounds(D(140),D(463),D(446),D(35)); f.Controls.Add(note); note.BringToFront();
            EventHandler read=async delegate {
                if(!refresh.Enabled) return;
                refresh.Enabled=false;
                var context=f.Controls["Context"]; var status=f.Controls["State"];
                context.Text="Reading Docker…"; status.Text="";
                logs.Rows.Clear(); checks.Rows.Clear();
                try {
                    var report=await PopupRead(context,context.Text,"container-logs",new {uid=id});
                    if(f.IsDisposed) return;
                    status.Text=report.Get("lastHealth")!=null?Sentence(report.Str("state")):Sentence(report.Str("health"));
                    status.ForeColor=status.Text=="Healthy"?Sea:status.Text=="Unhealthy"?Amber:Ink;
                    string scope=report.Str("status")=="Read"?report.Str("lines")+" lines"+(report.Yes("limited")?" (tail limit)":"")+
                        (report.Num("skipped")>0?"   ·   "+report.Str("skipped")+" skipped":""):"Logs unavailable";
                    context.Text="Last hour   ·   "+scope+"   ·   Read "+When(report.Get("observed"));
                    foreach(var row in report.Rows("findings"))
                        logs.Rows.Add(row.Str("category"),row.Str("count"),When(row.Get("first")),When(row.Get("last")));
                    if(logs.RowCount==0) logs.Rows.Add(report.Str("status")=="Size limit"?"Over 512 KiB limit":
                        report.Str("status")!="Read"?"Logs unavailable":report.Num("lines")==0?"No timestamped lines":"No known patterns");
                    foreach(var row in report.Rows("checks")) {
                        bool ok=row.Num("exitCode")==0;
                        int i=checks.Rows.Add(When(row.Get("at")),row.Str("ms")+" ms",row.Str("exitCode"),ok?"Passed":"Failed");
                        checks.Rows[i].Cells[3].Style.ForeColor=ok?Sea:Amber;
                    }
                    if(checks.RowCount==0) checks.Rows.Add("No retained checks");
                    if(!refresh.Visible || !f.Visible) return;
                    if(status.Text=="Unhealthy" && logs.Visible) f.Controls.OfType<Button>().First(b=>b.Tag==checks).PerformClick();
                } catch(Exception ex) {
                    if(!f.IsDisposed) context.Text=ex is ApiError?ex.Message:"Unable to read Docker. Refresh to retry.";
                } finally { if(!f.IsDisposed) refresh.Enabled=true; }
            };
            refresh.Click+=read; f.Shown+=read;
            f.ShowDialog(this);
        }
    }

    Form Details(string caption,string name,string context,string state,string topic=null,string explanation=null) {
        var form=Sheet(caption,516,topic:topic,explain:()=>explanation);
        form.ClientSize=new Size(D(726),D(516));
        var heading=Caption(name,title.Font,Ink);
        heading.SetBounds(D(22),D(11),D(487),D(40));
        var source=Caption(context,TextFont,Hint);
        source.Name="Context";
        source.SetBounds(D(24),D(51),D(677),D(26));
        var status=Caption(state,Section,Ink);
        status.Name="State";
        status.TextAlign=ContentAlignment.MiddleRight;
        status.SetBounds(D(512),D(12),D(190),D(40));
        var stateColor=Table.ValueColor("State",state);
        if(!stateColor.IsEmpty) status.ForeColor=stateColor;
        var divider=new Panel { BackColor=Line };
        divider.SetBounds(D(22),D(117),D(682),D(1));
        var foot=new Panel { BackColor=Paper,Visible=!training };
        foot.SetBounds(0,D(446),D(726),D(70));
        form.Controls.AddRange(new Control[]{heading,source,status,divider,foot});
        var close=Command(form,"Close",595,463,109); close.DialogResult=DialogResult.Cancel;
        form.CancelButton=close; close.BringToFront();
        form.Load+=delegate {
            var tabs=form.Controls.OfType<Button>().Where(b=>b.Tag is Table).OrderBy(b=>b.Left).ToArray();
            if(tabs.Length==0 || tabs.Last().Right<=divider.Right) return;
            int trim=Math.Min(D(16),(tabs.Last().Right-divider.Right+tabs.Length-1)/tabs.Length);
            int x=divider.Left, shift=0;
            foreach(var button in tabs) {
                int width=button.Width-trim;
                if(x+width>divider.Right) { x=divider.Left; shift+=button.Height; }
                button.SetBounds(x,button.Top+shift,width,button.Height);
                x=button.Right+D(4);
            }
            divider.Top+=shift;
            foreach(var button in tabs) {
                var table=(Table)button.Tag;
                table.SetBounds(table.Left,table.Top+shift,table.Width,table.Height-shift);
            }
        };
        form.KeyPreview=true;
        form.KeyDown+=delegate(object s,KeyEventArgs e) {
            bool jump=e.Alt && e.KeyCode>=Keys.D1 && e.KeyCode<=Keys.D9;
            if(!jump && (!e.Control || e.KeyCode!=Keys.Tab)) return;
            var tabs=form.Controls.OfType<Button>().Where(b=>b.Tag is Table).OrderBy(b=>b.Top).ThenBy(b=>b.Left).ToArray();
            if(tabs.Length==0) return;
            int current=Array.FindIndex(tabs,b=>((Table)b.Tag).Visible);
            int index=jump?e.KeyCode-Keys.D1:(current+(e.Shift?-1:1)+tabs.Length)%tabs.Length;
            if(index>=tabs.Length) return;
            tabs[index].PerformClick();
            ((Table)tabs[index].Tag).Focus();
            e.SuppressKeyPress=true;
        };
        return form;
    }

    Table DetailPage(Form f,string label,params string[] columns) {
        var table=ReviewTable(label);
        table.SetBounds(D(22),D(127),D(682),D(310));
        table.DefaultCellStyle.WrapMode=DataGridViewTriState.True;
        table.DefaultCellStyle.Padding=new Padding(D(9),D(8),D(8),D(8));
        table.AutoSizeRowsMode=DataGridViewAutoSizeRowsMode.AllCells;
        table.ClipboardCopyMode=DataGridViewClipboardCopyMode.EnableWithoutHeaderText;
        table.SelectionMode=DataGridViewSelectionMode.CellSelect;
        if(columns.Length==0) {
            table.ColumnHeadersVisible=false;
            table.Columns.Add("Field","Field"); table.Columns.Add("Value","Value");
            table.Columns[0].FillWeight=42;
            table.Columns[0].DefaultCellStyle.ForeColor=Hint;
            table.Columns[1].DefaultCellStyle.Font=Strong;
            table.CellBorderStyle=DataGridViewCellBorderStyle.None;
            table.DefaultCellStyle.SelectionBackColor=Paper;
        } else {
            foreach(var column in columns) table.Columns.Add(column,column);
            table.Columns[0].FillWeight=144;
        }
        var previous=f.Controls.OfType<Button>().Where(b=>b.Tag is Table).ToArray();
        table.Visible=previous.Length==0;
        var tab=ActionButton(label);
        tab.Tag=table; tab.FlatAppearance.BorderSize=0;
        tab.AccessibleDescription="Show "+label+(previous.Length<9?". Alt+"+(previous.Length+1):"");
        tab.FlatAppearance.MouseOverBackColor=Paper;
        int x=previous.Length==0?D(22):previous.Max(b=>b.Right)+D(4);
        tab.SetBounds(x,D(82),TextRenderer.MeasureText(label,Strong).Width+D(28),D(37));
        tab.Paint+=delegate(object s,PaintEventArgs e) {
            if(table.Visible) using(var pen=new Pen(Sea,D(3))) e.Graphics.DrawLine(pen,0,tab.Height-D(2),tab.Width,tab.Height-D(2));
        };
        tab.ForeColor=previous.Length==0?Sea:Hint;
        tab.Click+=delegate {
            foreach(var button in f.Controls.OfType<Button>().Where(b=>b.Tag is Table)) {
                ((Table)button.Tag).Visible=button==tab;
                button.ForeColor=button==tab?Sea:Hint;
                button.Invalidate();
            }
        };
        f.Controls.AddRange(new Control[]{tab,table}); tab.BringToFront();
        f.Shown+=delegate { table.ClearSelection(); };
        return table;
    }

    void ArchiveRestorePage(Form f,Obj archive,object revision,Button check) {
        var preferences=archive.Map("preferences");
        var table=DetailPage(f,"Restore ("+preferences.Count+")","Preference","Current","Saved");
        table.Columns.Insert(0,new DataGridViewCheckBoxColumn {Name="Use",HeaderText="Use",Width=D(56),
            AutoSizeMode=DataGridViewAutoSizeColumnMode.None});
        table.Columns[1].FillWeight=200;
        table.SelectionMode=DataGridViewSelectionMode.FullRowSelect;
        foreach(var p in preferences) {
            var pair=(Obj)p.Value;
            int i=table.Rows.Add(false,LabelFor(p.Key),LimitValue(p.Key,pair.Get("current")),LimitValue(p.Key,pair.Get("saved")));
            table.Rows[i].Tag=p.Key;
        }
        var preview=Command(f,"Preview restore",22,463,173);
        Accent(preview);
        preview.Visible=preview.Enabled=false;
        preview.BringToFront();
        string context=f.Controls["Context"].Text;
        table.VisibleChanged+=delegate {
            check.Visible=!table.Visible;
            preview.Visible=table.Visible;
            f.Controls["Context"].Text=table.Visible?"Choose preferences to restore    ·    Saved revision "+archive.Map("result").Str("revision")+
                "    ·    "+ArchiveTime(archive.Get("modified")):context;
        };
        var rows=table.Rows.Cast<DataGridViewRow>();
        Func<string[]> selected=()=>rows.Where(r=>true.Equals(r.Cells[0].Value)).Select(r=>(string)r.Tag).ToArray();
        Action<int> toggle=i=>{
            if(i<0) return;
            var cell=table.Rows[i].Cells[0];
            cell.Value=!true.Equals(cell.Value);
            preview.Enabled=selected().Length>0;
        };
        table.CellClick+=delegate(object sender,DataGridViewCellEventArgs e) { toggle(e.RowIndex); };
        table.KeyDown+=delegate(object sender,KeyEventArgs e) {
            if(e.KeyCode==Keys.Space && table.CurrentRow!=null) { e.SuppressKeyPress=true; toggle(table.CurrentRow.Index); }
        };
        preview.Click+=async delegate {
            var request=new Obj{{"action","preview"},{"name",archive.Str("name")},{"sha256",archive.Map("result").Str("sha256")},
                {"revision",revision},{"keys",selected()}};
            if(variableOwner!="") request["disk"]=variableOwner;
            f.Enabled=false;
            try {
                var approval=await PopupRead(f.Controls["Context"],"Checking selected preferences against this backup…","backups",request);
                if(f.IsDisposed) return;
                f.Enabled=true;
                if(await Confirm(f,"Restore preferences","settings",approval,"Only selected visualizer preferences change. Existing backups stay in place.")) {
                    f.Close(); Navigate("Backups",ownerId:variableOwner,selectId:archive.Str("name"));
                }
            } catch(Exception ex) {
                if(!f.IsDisposed) MessageBox.Show(f,ex is ApiError?ex.Message:"Check History and refresh before retrying.","Restore preferences");
            } finally { if(!f.IsDisposed) f.Enabled=true; }
        };
    }

    static void Fact(Table table,string field,string value,Color color=default(Color)) {
        if(String.IsNullOrWhiteSpace(value) || value=="—") return;
        int index=table.Rows.Add(field,value);
        if(!color.IsEmpty) {
            var style=table.Rows[index].Cells[1].Style;
            style.ForeColor=style.SelectionForeColor=color;
        }
    }

    static string MaintenanceRule(Obj rule) {
        string kind=rule.Str("strategy");
        string label=kind=="single"?"One-time":Sentence(kind.Replace('-',' '));
        if(rule.Str("start").Length==16) label=rule.Str("start").Substring(0,10);
        return label+" · "+(rule.Yes("enabled")?"Enabled":"Disabled");
    }
    static string MonitorInterval(Obj node) {
        int seconds=(int)node.Num("intervalSeconds");
        if(seconds<=0) return "—";
        if(seconds%3600==0) return seconds/3600+" h";
        return seconds%60==0?seconds/60+" min":seconds+" s";
    }
    static string PrivateChange(Obj process) {
        if(process.Get("privateDelta")==null) return "—";
        double bytes=process.Num("privateDelta");
        return bytes==0?"No change":(bytes>0?"+":"−")+Capacity(Math.Abs(bytes));
    }
    void ResourceOwners(Form f,Obj node,bool memory=false) {
        bool cpu=node.Str("kind")=="host";
        var resource=node.ContainsKey("activeEngine")?nodes.Map(node.Str("activeEngine")):node;
        var ids=resource.Items(memory?"memoryLeaders":cpu?"cpuLeaders":"engineOwners").OfType<string>().Where(nodes.ContainsKey).ToArray();
        if(ids.Length==0) return;
        var list=memory?DetailPage(f,"Top memory","Process","Private","Working set","Private change"):
            DetailPage(f,cpu?"Top CPU":"GPU peers","Process",cpu?"Host CPU":"Engine use",cpu?"Working set":"Dedicated","Started");
        list.Columns[0].FillWeight=160;
        list.Columns[1].FillWeight=memory?106:80;
        list.Columns[3].FillWeight=130;
        if(memory) {
            list.Columns[2].ToolTipText="Resident memory may include pages shared by multiple processes.";
            list.Columns[3].ToolTipText="Change in private bytes since the previous scan for the same process.";
        }
        list.Columns[1].ToolTipText=memory?"Private committed memory. Some of it may be outside physical RAM.":cpu?"Average share of all logical CPUs over the sample window.":"Only processes reporting this as their busiest WDDM engine.";
        foreach(var uid in ids) {
            var process=nodes.Map(uid);
            var gpu=process.Map("gpu");
            int i=memory?list.Rows.Add(ComponentName(process),Capacity(process.Get("privateBytes")),Capacity(process.Get("workingSet")),PrivateChange(process)):
                list.Rows.Add(ComponentName(process),cpu?Percent(process,"cpuPercent"):Percent(gpu,"enginePercent"),
                Capacity(cpu?process.Get("workingSet"):gpu.Get("dedicatedBytes")),DateLabel(process.Str("created")));
            list.Rows[i].Tag=uid;
            if(memory && process.Get("privateDelta")!=null)
                list.Rows[i].Cells[3].ToolTipText=process.Str("intervalSeconds")+" s    ·    Started "+DateLabel(process.Str("created"));
            if(process==node) list.Rows[i].Cells[0].Style.ForeColor=Sea;
            list.Rows[i].Cells[0].ToolTipText="Double-click or press Enter to locate this process in the topology.";
        }
        LinkProcesses(f,list);
    }
    void SocketOwners(Form f) {
        var owners=Sources.Map("Windows").Map("nodes");
        var ids=owners.Keys.Where(k=>owners.Map(k).Map("sockets").Num("Established")>0)
            .OrderByDescending(k=>owners.Map(k).Map("sockets").Num("Established")).Take(20).ToArray();
        if(ids.Length==0) return;
        var list=DetailPage(f,"Top TCP","Process","Established","Loopback","Close wait","Listeners");
        list.Columns[0].FillWeight=195;
        list.Columns[1].ToolTipText="Current TCP connections, including loopback. Counts do not measure bandwidth.";
        foreach(string uid in ids) {
            var process=owners.Map(uid);
            var counts=process.Map("sockets");
            int i=list.Rows.Add(ComponentName(process),counts.Str("Established"),
                counts.Str("loopback","0"),counts.Str("CloseWait","0"),counts.Str("Listen","0"));
            list.Rows[i].Tag=uid;
            list.Rows[i].Cells[0].ToolTipText="Double-click or press Enter to locate this process in the topology.";
        }
        LinkProcesses(f,list);
    }
    void LinkProcesses(Form f,Table list) {
        Action<int> locate=delegate(int i) {
            if(i<0) return;
            string target=(string)list.Rows[i].Tag;
            f.Close(); FocusMap(target);
        };
        list.CellDoubleClick+=delegate(object sender,DataGridViewCellEventArgs e) { locate(e.RowIndex); };
        list.KeyDown+=delegate(object sender,KeyEventArgs e) {
            if(e.KeyCode==Keys.Enter && list.CurrentCell!=null) { e.SuppressKeyPress=true; locate(list.CurrentCell.RowIndex); }
        };
    }
    static async System.Threading.Tasks.Task<string> ReadDriveWear(string id) {
        if(!System.Text.RegularExpressions.Regex.IsMatch(id,@"\Adrive:[A-F0-9]{64}\z")) return "Drive identity unavailable";
        string script;
        using(var reader=new System.IO.StreamReader(typeof(Dashboard).Assembly.GetManifestResourceStream("DriveWear.ps1")))
            script=reader.ReadToEnd().Replace("DRIVE_HASH",id.Substring(6));
        try {
            string token=Guid.NewGuid().ToString("N");
            using(var map=System.IO.MemoryMappedFiles.MemoryMappedFile.CreateNew(@"Local\HomelabDrive-"+token,64))
            using(var view=map.CreateViewAccessor()) {
                for(int i=0;i<8;i++) view.Write(i*8,-1L);
                using(var process=StartSensorReader(script.Replace("MAP_TOKEN",token))) {
                    await System.Threading.Tasks.Task.Run(()=>process.WaitForExit());
                    if(process.ExitCode!=0) return process.ExitCode==2?"Drive changed. Refresh inventory.":"Windows did not report reliability counters.";
                }
                var values=new List<string>();
                string[] labels={"SMART prediction","SSD wear used","Temperature","Maximum temperature","Power-on hours","Uncorrected reads","Uncorrected writes","Start/stop cycles"};
                for(int i=0;i<labels.Length;i++) {
                    long value=view.ReadInt64(i*8);
                    if(value<0) continue;
                    values.Add(labels[i]+"    "+(i==0?(value==1?"Failure predicted":"No failure predicted"):
                        value.ToString("N0")+(i==1?"%":i==2 || i==3?" °C":"")));
                }
                return values.Count==0?"No counters reported":String.Join("\n",values);
            }
        } catch(System.ComponentModel.Win32Exception ex) {
            return ex.NativeErrorCode==1223?"Read cancelled":"Sensor reader could not start";
        }
    }

    void ComponentSummary(Table summary,string id,Obj node) {
        Action<string,string> show=(key,value)=>Fact(summary,key,value);
        var issue=snapshot.Rows("incidents").FirstOrDefault(r=>r.Str("uid")==id && r.Get("ended")==null);
        if(issue!=null) {
            show(issue.Get("acknowledged")==null?"Open issue":"Acknowledged",issue.Str("symptom"));
            if(summary.RowCount>0) summary.Rows[0].Cells[1].Style.ForeColor=Amber;
        }
        switch(node.Str("kind")) {
            case "container":
                if(node.Get("lastHealth")!=null)
                    show("Last Docker probe",Sentence(node.Str("lastHealth"))+"    ·    "+(Fresh("Docker")?"Inactive":"Stale"));
                else show("Docker health",Fresh("Docker")?Sentence(node.Str("health","No probe")):"Stale");
                if(node.ContainsKey("restartTarget") || node.ContainsKey("stack")) show("Restart policy",PolicyName(node.Str("restartPolicy")));
                if(node.Str("name")=="flaresolverr") {
                    var idle=snapshot.Map("flareIdle");
                    string cleanup=idle.Str("state","Off");
                    if(idle.Str("uid")==id && idle.Get("reclaimableBytes")!=null)
                        cleanup+="    ·    "+Capacity(idle.Get("reclaimableBytes"))+" reclaimable of "+Capacity(idle.Get("totalBytes"));
                    show("Idle cleanup",Fresh("Docker")?cleanup:"Stale");
                    if(idle.Num("lastDeferred")>idle.Num("lastTrim")) show("Cleanup deferred",idle.Str("deferredReason")+"    ·    "+When(idle.Get("lastDeferred")));
                    if(idle.Get("lastTrim")!=null) show("Last cleanup",Capacity(idle.Get("beforeBytes"))+" → "+Capacity(idle.Get("afterBytes"))+"    ·    "+When(idle.Get("lastTrim")));
                }
                if(Fresh("Docker") && node.ContainsKey("runtimeBlocker")) show("Control",node.Str("runtimeBlocker"));
                if(Fresh("Docker") && node.ContainsKey("powerBlocker")) show("Dependency",node.Map("powerBlocker").Str("reason"));
                var endpoint=snapshot.Map("endpoints").Map(id);
                if(endpoint.Count>0) show(endpoint.Str("source")+" endpoint",
                    Fresh("Docker") && Fresh(endpoint.Str("source"))?endpoint.Str("detail"):"Stale");
                var readiness=endpoint.Map("samples");
                if(readiness.Count>0) Fact(summary,"Readiness",readiness.Str("passed")+" of "+readiness.Str("total")+" scans passed since "+When(readiness.Get("since")),
                    Table.ValueColor("Readiness",readiness.Str("passed")+"/"+readiness.Str("total")));
                if(node.ContainsKey("gpuRequest") && (node.Str("gpuRequest")!="None" || node.Str("name")=="ollama-cpu"))
                    show("Docker GPU request",Fresh("Docker")?node.Str("gpuRequest"):"Stale");
                var sample=Stats.Map("samples").Map(id);
                if(Fresh("Docker") && Fresh("Stats") && sample.Count>0) {
                    show("CPU",Percent(sample,"cpu"));
                    show("Memory",Units(sample.Str("usage"))+"    ("+Percent(sample,"memory")+")");
                    var rates=sample.Map("ioRates");
                    if(rates.Count>0) {
                        Func<string,string> speed=k=>rates.Get(k)==null?"—":(rates.Num(k)/1024).ToString("N2")+" KiB/s";
                        show("Network",speed("receive")+" in    ·    "+speed("send")+" out");
                        show("Block I/O",speed("read")+" read    ·    "+speed("write")+" write");
                        show("I/O window",rates.Str("seconds")+" s    ·    Network totals cover the container namespace");
                    }
                    show("Configured cap",RamCap(node.Map("limits").Get("memory")));
                    if(node.Map("limits").Num("reservation")>0) show("Reserved",Capacity(node.Map("limits").Get("reservation")));
                }
                show("Started",DateLabel(node.Str("started")));
                show("Restarts",node.Str("restarts"));
                var recent=node.Map("restartWindow");
                if(Fresh("Docker") && recent.Count>0) {
                    show("Recent activity",RecentRestarts(recent));
                    if(recent.Num("threshold")>0) show("Restart alert",recent.Str("status")+"   ·   "+recent.Str("threshold")+" in 15 min");
                }
                if(node.Yes("oomKilled")) show("Last stop","Out of memory");
                break;
            case "group":
                if(node.ContainsKey("groupName")) show("Parent group",node.Str("groupName").Replace(" | "," · "));
                if(!Fresh("Kuma")) { show("Members","Kuma data stale"); break; }
                var counts=node.Map("childStates");
                if(counts.Count>0) show("Direct members",String.Join("    ·    ",counts.Select(p=>p.Value+" "+p.Key)));
                foreach(var child in node.Items("downChildren")) show("Down",child.ToString().Replace(" | "," · "));
                show("Last heartbeat",When(node.Get("heartbeat")));
                break;
            case "monitor":
                if(node.ContainsKey("groupName")) show("Group",node.Str("groupName").Replace(" | "," · "));
                show("Check",node.Str("check").ToUpperInvariant());
                show("Interval",MonitorInterval(node));
                show("Last heartbeat",When(node.Get("heartbeat")));
                if(State(id)=="up" && node.Get("pingMs")!=null) show("Response time",node.Str("pingMs")+" ms");
                if(!Fresh("Kuma") || !Sources.Map("Kuma").Yes("assignmentsAvailable")) show("Maintenance rules","Unavailable");
                else foreach(var rule in node.Rows("maintenanceRules")) {
                    show("Rule #"+rule.Str("id"),rule.ContainsKey("start")?"One-time · "+(rule.Yes("enabled")?"Enabled":"Disabled"):MaintenanceRule(rule));
                    if(rule.ContainsKey("start")) show("Window",rule.Str("start").Replace('T',' ')+" – "+
                        rule.Str("end").Replace('T',' ')+"    ·    "+rule.Str("zone","Time zone unknown"));
                }
                var policy=Sources.Map("Kuma").Map("latency").Map(id);
                if(policy.Get("after")!=null) {
                    show("Latency alert",LatencyRule(policy.Get("after")));
                    show("Alert state",Fresh("Kuma")?policy.Str("status"):"Stale");
                }
                var history=snapshot.Map("summaries").Map(id);
                if(history.Num("checks")>0) show("Observed up",history.Str("passing")+" of "+history.Str("checks")+" scans since "+When(history.Get("since")));
                break;
            case "host":
                var host=Sources.Map("Windows").Map("samples").Map(id);
                if(Fresh("Windows") && host.Count>0) {
                    show("CPU",Percent(host,"cpu"));
                    show("Memory",host.Str("usage")+"    ("+Percent(host,"memory")+")");
                    var machine=Sources.Map("Windows").Map("nodes").Map(id);
                    var memory=machine.Map("memoryCounters");
                    if(memory.Count>0) {
                        show("Available RAM",Capacity(memory.Get("availableBytes")));
                        show("System commit",Capacity(memory.Get("committedBytes"))+" / "+Capacity(memory.Get("commitLimit"))+"    ("+Percent(memory,"commitPercent")+")");
                        if(memory.Get("pagesInPerSecond")!=null)
                            show("Memory page reads",memory.Str("pagesInPerSecond")+" pages/s over "+memory.Str("intervalSeconds")+" s");
                        if(memory.Num("lowMemorySamples")>=2)
                            show("Possible memory pressure",memory.Str("lowMemorySamples")+" consecutive samples with at most 10% RAM available and pages read from disk.");
                    }
                    if(machine.Get("readyThreads")!=null) {
                        show("CPU queue",machine.Str("readyThreads")+" ready threads    ·    "+machine.Str("logicalCpus")+" logical CPUs");
                        if(machine.Num("queuedSamples")>=2)
                            show("Possible contention",machine.Str("queuedSamples")+" consecutive high CPU samples with waiting threads and multiple busy processes");
                    }
                    var activity=Sources.Map("Windows").Map("activity");
                    if(activity.Get("cpuTemp")!=null) show("CPU temperature",activity.Num("cpuTemp").ToString("0.#")+" °C    ·    "+machine.Str("cpuTempSource"));
                    if(activity.Get("cpuPower")!=null) show("CPU power",activity.Num("cpuPower").ToString("0.##")+" W    ·    "+machine.Str("cpuPowerSource"));
                    if(machine.Get("gpuState")!=null) show("NVIDIA power state",machine.Str("gpuState"));
                }
                show("Storage mapping",node.Str("storageMapping"));
                break;
            case "task":
                show("Next run",DateLabel(node.Str("nextRun")));
                show("Last run",DateLabel(node.Str("lastRun")));
                show("Scheduler result",SchedulerResult(node,true));
                if(node.Num("missed")>0) show("Missed runs",node.Str("missed"));
                show("Run as",DisplayName(node.Str("principal")));
                break;
            case "execution":
                show("Last event",When(node.Get("lastEvent")));
                show("Retained runs",node.Str("retainedRuns"));
                show("Need review",node.Str("failedRuns"));
                break;
            case "firewall":
                if(!node.ContainsKey("active")) { show("Policy","Unavailable to the local collector"); break; }
                show("Profile",node.Yes("active")?"Active":"Inactive");
                show("Default inbound",node.Str("inbound"));
                show("Default outbound",node.Str("outbound"));
                show("Block all inbound",node.Yes("blockAll")?"Yes":"No");
                show("Enabled inbound rules",node.Str("allowRules")+" allow   ·   "+node.Str("blockRules")+" block");
                break;
            case "listener": case "udp":
                if(node.ContainsKey("owner") && Fresh("Windows") && Fresh("Network"))
                    show("Process",ComponentName(nodes.Map(node.Str("owner"))));
                else show("Process ID",node.Str("pid")+"    ·    Identity unverified");
                if(node.ContainsKey("address")) show("Local address",node.Str("address"));
                if(node.ContainsKey("scope")) show("Scope",node.Str("scope"));
                if(node.ContainsKey("port")) show("TCP port",node.Str("port"));
                if(node.ContainsKey("portRules")) {
                    var portRules=node.Map("portRules");
                    show("Explicit TCP rules",portRules.Str("allowRules")+" allow   ·   "+portRules.Str("blockRules")+" block");
                    show("Scope of counts","Active profiles, exact port only. Application, address and range rules can change access.");
                }
                var ports=node.Items("ports");
                for(int i=0;i<ports.Length;i+=12)
                    show(i==0?"UDP ports ("+ports.Length+")":"",String.Join(", ",ports.Skip(i).Take(12)));
                break;
            case "gpuEngine":
                show("Windows adapter",node.Str("adapter"));
                show("Engine",node.Str("engine"));
                show("Coverage","Connections show processes for which this was the busiest observed engine.");
                break;
            case "process":
                show("Started",DateLabel(node.Str("created")));
                show("Working set",Capacity(node.Get("workingSet")));
                if(node.Get("handles")!=null) show("Open handles",node.Str("handles"));
                if(!Fresh("Windows")) break;
                if(node.Get("privateBytes")!=null) show("Private commit",Capacity(node.Get("privateBytes")));
                if(node.Get("privateDelta")!=null) show("Private change",PrivateChange(node));
                if(node.Get("intervalSeconds")!=null) {
                    show("Sample window",node.Str("intervalSeconds")+" s");
                    if(node.Get("cpuPercent")!=null) show("CPU",Percent(node,"cpuPercent")+" of host capacity");
                    foreach(string key in new[]{"readBps","writeBps"})
                        if(node.Get(key)!=null) show(key=="readBps"?"I/O read":"I/O write",(node.Num(key)/1024).ToString("N1")+" KiB/s    ·    All devices");
                }
                var gpu=node.Map("gpu");
                if(gpu.Get("enginePercent")!=null) show("Busiest GPU engine",Percent(gpu,"enginePercent")+"    "+gpu.Str("engine"));
                if(gpu.Get("dedicatedBytes")!=null) show("Dedicated GPU memory",Capacity(gpu.Get("dedicatedBytes"))+" allocated");
                if(gpu.Num("busyPeers")>0) show("Possible contention",gpu.Str("busyPeers")+" other processes sharing this busy engine");
                if(gpu.Count>0) show("WDDM coverage","Shared allocations may overlap. VM activity can appear under the host process.");
                break;
            case "driver":
            case "service":
                show(node.Str("kind")=="driver"?"Driver name":"Service name",node.Str("name"));
                if(node.Str("kind")=="service") show("Outage alert",Watched(id)?"On":"Off");
                show("Startup",StartupMode(node));
                if(node.Num("pid")>0) show("Process ID",node.Str("pid"));
                if(node.Get("requires")!=null) {
                    show("Requirements",node.Str("requires"));
                    show("Dependents",node.Str("dependents")+" total    ·    "+node.Str("runningDependents")+" running");
                    if(node.Num("otherRequirements")+node.Num("otherDependents")>0)
                        show("Unresolved links","Required  "+node.Str("otherRequirements")+"    ·    Dependent  "+node.Str("otherDependents"));
                } else show("Dependencies","Unavailable");
                if(node.Get("acceptsStop")!=null) show("Accepts stop",node.Yes("acceptsStop")?"Yes":"No");
                break;
            case "wsl":
                show("WSL version",node.Str("version")+(node.Yes("defaultDistribution")?"    ·    Default distribution":""));
                if(node.ContainsKey("flavor") || node.ContainsKey("osVersion"))
                    show("Registered OS",(node.Str("flavor")+" "+node.Str("osVersion")).Trim());
                if(node.ContainsKey("defaultUid")) show("Default user ID",node.Str("defaultUid")+(node.Num("defaultUid")==0?"    ·    root":""));
                foreach(var e in Sources.Map("WSL").Rows("edges").Where(e=>e.Str("a")==id && e.Str("b").StartsWith("vhdx:"))) {
                    var disk=nodes.Map(e.Str("b"));
                    show(Sentence(e.Str("relation")),disk.Str("hostVolume")+"    ·    "+Capacity(disk.Get("allocatedBytes"))+" on disk");
                }
                if(node.ContainsKey("diskStatus")) show("System disk",node.Str("diskStatus"));
                if(node.ContainsKey("dataStatus")) show("Data disk",node.Str("dataStatus"));
                break;
            case "vhdx":
                show("Host volume",node.Str("hostVolume"));
                show("Size on disk",Capacity(node.Get("allocatedBytes")));
                show("File length",Capacity(node.Get("fileBytes")));
                var delta=snapshot.Map("summaries").Map(id).Get("allocationDelta24h");
                if(delta!=null) {
                    double bytes=Convert.ToDouble(delta);
                    show("24h change",(bytes<0?"−":bytes>0?"+":"")+Capacity(Math.Abs(bytes))+"    ·    Hourly averages");
                }
                show("Source",node.Str("role"));
                show("Guest free space","Not measured");
                break;
            case "volume":
                if(node.Str("name").Length>32) show("Volume",node.Str("name"));
                show("Driver",node.Str("driver","—"));
                show("Scope",node.Str("scope","—"));
                if(!Fresh("Docker")) { show("References","Stale"); break; }
                show("Containers",node.Str("consumers","Unknown"));
                if(node.Str("state")=="Unattached") show("Review","No container references. A removed stack may still need this data.");
                else if(node.Str("state")=="Recheck") show("Review","Docker readings disagree. Refresh before making changes.");
                else if(node.Get("consumers")==null) show("Coverage","Mounts only");
                break;
            case "disk": case "drive": case "partition":
                if(node.Get("FreeSpace")!=null && node.Num("Size")>0)
                    show("Free space",Capacity(node.Get("FreeSpace"))+"    ("+(node.Num("FreeSpace")/node.Num("Size")).ToString("0.#%")+")");
                show("Capacity",Capacity(node.Get("Size")));
                if(node.Get("FileSystem")!=null) show("File system",node.Str("FileSystem"));
                if(!Fresh("Windows")) break;
                if(node.Str("kind")=="drive") {
                    show("Windows disk health",node.Str("health","Unavailable"));
                    if(node.Items("letters").Length>0) show("Mounted volumes",String.Join(", ",node.Items("letters").Cast<string>().OrderBy(v=>v)));
                    if(node.Get("averageQueue")!=null)
                        show("Average disk queue",node.Str("averageQueue")+" outstanding requests over "+node.Str("intervalSeconds")+" s");
                    if(node.Num("slowQueueSamples")>=2)
                        show("Possible contention",node.Str("slowQueueSamples")+" consecutive intervals with a queue of at least 1 and mean latency of at least 20 ms across 10 or more reads or writes. Process I/O covers all devices.");
                }
                foreach(string op in new[]{"read","write"}) {
                    if(node.Get(op+"BytesPerSecond")!=null) show(Sentence(op),(node.Num(op+"BytesPerSecond")/1024).ToString("N1")+" KiB/s");
                    if(node.Get(op+"LatencyMs")!=null) show(Sentence(op)+" latency",node.Str(op+"LatencyMs")+" ms    ·    "+node.Str("intervalSeconds")+" s average");
                }
                break;
            case "backup":
                show("Backup folder",node.Str("path"));
                if(node.Yes("originals")) {
                    show("Snapshot name date",When(node.Get("namedAt")));
                    if(node.Get("keep")!=null) show("Retention","Rank "+node.Str("rank")+"    ·    Keep newest "+node.Str("keep"));
                    if(Fresh("Windows") && Fresh("Backups") && node.Get("copyDisks")!=null)
                        show("Job source and copy",node.Str("copyDisks")=="Same"?"Same reported disk":"Different reported disks");
                    show("Current job folder",System.IO.Path.GetFileName(node.Str("sourceFolder").TrimEnd('\\')));
                    if(Fresh("Docker") && Fresh("Backups")) {
                        show("PhotoPrism mount",node.Str("coverage","Unverified"));
                        if(node.Str("coverage")=="Subfolder only") show("Review","Files elsewhere in the originals mount need a separate backup.");
                    } else show("PhotoPrism mount","Stale");
                    show("Integrity",node.Str("integrity"));
                    show("Restore test",node.Str("restoreTest"));
                    break;
                }
                show("Directory modified",When(node.Get("modified")));
                show("Folders found",String.Join(", ",node.Items("sections").Select(s=>Sentence(Convert.ToString(s)))));
                if(node.Get("location")!=null) {
                    show("SQL dump",Capacity(node.Get("sqlBytes")));
                    show("Retention",node.Get("keep")==null?"Unknown":"Rank "+node.Str("rank")+"    ·    Keep newest "+node.Str("keep"));
                    show("SQL checksum",Fresh("Backups")?(node.Get("sqlSha256")!=null?"Recorded":"Missing"):"Stale");
                    if(node.Get("copyDisks")!=null && Fresh("Windows") && Fresh("Backups"))
                        show("Copy locations",node.Str("copyDisks")=="Same"?"Same reported disk":"Different reported disks");
                    if(node.Get("sharedDrive")!=null && Fresh("Windows") && Fresh("Docker") && Fresh("Backups"))
                        show("Source disk","Shared with a PhotoPrism mount");
                }
                if(node.Get("verifiedFiles")!=null)
                    show("Job log",node.Str("verifiedLocalTime")+"    ·    "+node.Str("verifiedFiles")+" SHA256 matches");
                else show("Integrity",node.Str("integrity","Unknown"));
                show("Restore test",node.Str("restoreTest","Unknown"));
                break;
            case "dns":
                show("Configured address",node.Str("address"));
                show("Time to live",node.Str("ttl")+" s");
                break;
            case "proxy":
                show("Upstream",node.Str("upstream")+":"+node.Str("port")+"    ·    "+node.Str("scheme").ToUpperInvariant());
                show("Mapping",node.Str("mapping"));
                show("Configured address",node.Str("address"));
                show("Certificate name",Fresh("Proxy")?CertificateName(node):"Stale");
                break;
            case "certificate":
                show("Expires",When(node.Get("expires")));
                show("Valid from",When(node.Get("validFrom")));
                break;
            case "interface": case "peer":
                if(node.Items("addresses").Length>0) show("Addresses",Val(node.Get("addresses")));
                show("Connection",node.Str("connection"));
                if(node.Get("receivedMbps")!=null) show("Received",node.Str("receivedMbps")+" Mbps");
                if(node.Get("sentMbps")!=null) show("Sent",node.Str("sentMbps")+" Mbps");
                break;
            case "script":
                show("Path",node.Str("name"));
                show("Analysis",ScriptAnalysis(node));
                if(node.Get("workerResult")!=null) show("Launcher script",node.Str("workerResult"));
                show("Direct tasks",node.Str("directTasks"));
                show("Mentioned by scripts",node.Str("mentionedBy"));
                show(node.Str("analysis")=="Python AST"?"Calls":"Commands",node.Str("commandCount"));
                show("Try blocks",node.Str("tryBlocks"));
                if(node.Items("identicalScripts").Length>0) show("Identical contents",Val(node.Get("identicalScripts")));
                if(node.Items("operations").Length>0) show("Operations",Val(node.Get("operations")));
                break;
            case "model":
                show("Device",node.Str("device"));
                show("Allocated VRAM",Capacity(node.Get("allocatedVRAM")));
                show("Context",node.Str("context"));
                break;
            default:
                if(node.Str("kind")=="program" || node.Str("kind")=="bind") show("Path",node.Str("name"));
                foreach(string key in new[]{"description","address","port","mapping","publisher","availability","residency"})
                    if(node.Get(key)!=null) show(LabelFor(key),Val(node.Get(key)));
                break;
        }
    }

    static string ForecastValue(Obj metric,double n) {
        return metric.Str("unit")=="percent"?n.ToString("0.##")+"%":
            metric.Str("unit")=="bytes/s"?(n/1024).ToString("N1")+" KiB/s":Capacity(n);
    }
    void ForecastPage(Form f,string id) {
        var data=snapshot.Map("summaries").Map(id);
        var results=data.Map("forecastResults");
        var labels=new Dictionary<string,string>{{"used","Disk used"},{"memory","Memory"},{"gpu","GPU activity"},
            {"download","Download"},{"upload","Upload"},{"inventoryBytes","Inventory DB"},{"backupBytes","One recovery copy"},
            {"allocatedBytes","Allocated space"}};
        Table table=null;
        foreach(var label in labels) {
            var p=data.Map(label.Key);
            if(p.Num("end")<=Now-3600 || !p.ContainsKey("target")) continue;
            if(table==null) {
                table=DetailPage(f,"Forecast");
                Fact(table,"Target hour",When(p.Get("target"))+"    ·    Six hours ahead");
                Fact(table,"Method","Linear trend of hourly averages    ·    Approx. 95% prediction interval");
            }
            Func<double,string> value=n=>ForecastValue(p,n);
            string detail=value(p.Num("estimate"))+"    ·    "+value(p.Num("lower"))+" – "+value(p.Num("upper"));
            if(label.Key=="backupBytes") detail+="    ·    Inventory size plus 4 KiB";
            else if(p.ContainsKey("direction")) {
                detail+="\n"+p.Str("direction");
                if(p.Num("isolatedPeaks")>0) detail+="    ·    "+p.Str("isolatedPeaks")+(p.Num("isolatedPeaks")==1?" isolated peak hour":" isolated peak hours");
            }
            Fact(table,label.Value,detail);
            if(label.Key=="backupBytes") continue;
            Fact(table,"History",When(p.Get("start"))+" – "+When(p.Get("end"))+"\n"+
                p.Str("hours")+" hourly averages    ·    "+p.Num("samples").ToString("N0")+" samples");
            if(results.ContainsKey(label.Key)) continue;
            var test=p.Map("backtest");
            if(test.Count>0) Fact(table,"Backtest",When(test.Get("target"))+"    ·    Estimated "+value(test.Num("estimate"))+
                "    ·    Observed "+value(test.Num("actual"))+"\nAbsolute error    "+
                (p.Str("unit")=="percent"?test.Str("error")+" percentage points":value(test.Num("error"))));
        }
        foreach(var label in labels) {
            var r=results.Map(label.Key);
            if(r.Count==0) continue;
            if(table==null) table=DetailPage(f,"Forecast");
            Func<double,string> value=n=>ForecastValue(r,n);
            Fact(table,label.Value+" · Result","Issued "+When(r.Get("issued"))+" for "+When(r.Get("target"))+
                "\nPredicted "+value(r.Num("estimate"))+"    ·    Observed "+value(r.Num("actual"))+" ("+r.Str("samples")+" samples)"+
                "\nAbsolute error "+(r.Str("unit")=="percent"?r.Str("error")+" percentage points":value(r.Num("error")))+
                "    ·    "+(r.Yes("withinInterval")?"Inside":"Outside")+" "+value(r.Num("lower"))+" – "+value(r.Num("upper")),
                r.Yes("withinInterval")?Sea:Amber);
        }
    }

    static string LinkMatch(Obj link) {
        return Sentence(link.Str("relation"))+" · "+DisplayName(link.Str("peerName"))+
            (link.Str("endpoint")==""?"":" · "+link.Str("endpoint"));
    }
    static string ActivityChange(Obj e,string id) {
        if(!e.ContainsKey("before")) return Sentence(e.Str("change"));
        if(e.Str("uid")!=id && e.Map("before").Str("peer")==id && e.Map("after").Str("peer")==id)
            return "Port or protocol changed for "+DisplayName(e.Str("name"))+" (inferred)";
        if(e.Str("uid")!=id)
            return (e.Map("after").Str("peer")==id?"Matched by ":"Lost match from ")+DisplayName(e.Str("name"))+" (inferred)";
        return Sentence(e.Str("change"))+" (inferred) · "+String.Join(" → ",new[]{e.Map("before"),e.Map("after")}
            .Where(link=>link.Count>0).Select(LinkMatch));
    }
    void ComponentActivity(Form f,string id) {
        var changes=snapshot.Rows("events").Where(e=>e.Str("uid")==id ||
                e.ContainsKey("before") && (e.Map("before").Str("peer")==id || e.Map("after").Str("peer")==id))
            .Select(e=>new {at=e.Num("observed"),text=ActivityChange(e,id),source=e.Str("source")});
        var incidents=snapshot.Rows("incidents").Where(e=>e.Str("uid")==id).ToArray();
        var activity=changes.Concat(incidents.Select(e=>new {at=e.Num("opened"),text="Opened · "+e.Str("symptom"),source=e.Str("source")}))
            .Concat(incidents.Where(e=>e.Get("acknowledged")!=null)
                .Select(e=>new {at=e.Num("acknowledged"),text="Acknowledged · "+e.Str("symptom"),source=e.Str("source")}))
            .Concat(incidents.Where(e=>e.Get("ended")!=null)
                .Select(e=>new {at=e.Num("ended"),text=e.Str("outcome")+" · "+e.Str("symptom"),source=e.Str("source")}))
            .OrderByDescending(e=>e.at).ToArray();
        if(activity.Length==0) return;
        var table=DetailPage(f,"Activity","Time","Change","Source");
        table.Columns[0].FillWeight=106; table.Columns[1].FillWeight=210; table.Columns[2].FillWeight=76;
        foreach(var e in activity) table.Rows.Add(When(e.at),e.text,e.source);
    }

    bool CurrentIncident(Obj incident) {
        string source=incident.Str("source");
        if(source=="Connections") return !disconnected && incident.Get("ended")==null &&
            Now-incident.Num("last_seen")<=2*snapshot.Map("effective").Num("pollSeconds")+30;
        if(source=="Restarts") source="Docker";
        if(source=="Forecast") source="Windows";
        bool latency=source=="Latency";
        if(latency) source="Kuma";
        if(disconnected || incident.Get("ended")!=null || !Fresh(source) ||
           (!latency && incident.Num("last_seen")!=Sources.Map(source).Num("observed"))) return false;
        if(source=="Kuma") {
            var monitor=nodes.Map(incident.Str("uid"));
            if(monitor.Str("state")!=(latency?"up":"down") || Now-monitor.Num("heartbeat")>2*monitor.Num("intervalSeconds")) return false;
            if(latency && (incident.Num("evidenceAt")!=monitor.Num("heartbeat") ||
                Sources.Map("Kuma").Map("latency").Map(incident.Str("uid")).Str("status")!="Alert")) return false;
            var target=incident.Map("possibleTarget");
            if(target.Count>0 && (!Fresh("Docker") || (target.Str("via")=="proxy" && !Fresh("Proxy")))) return false;
        }
        return true;
    }
    static string WaitName(string task) {
        if(task==@"HomeLab\Applications\AWAC\StartMobileHost") return "AWAC Mobile Web";
        if(task==@"HomeLab\Applications\AWAC\MaintainWhisperSubsMonitoring") return "WhisperSubs Kuma sync";
        if(task==@"HomeLab\Media\HEVC\CoordinateEncoding") return "HEVC coordinator";
        return DisplayName(task).Replace("Custom - ","");
    }
    static string WaitNames(Obj report) {
        return String.Join(", ",report.Items("waitingFor").OfType<string>().Select(WaitName));
    }
    string UpdateSchedule(Obj node) {
        if(disconnected || !Fresh("Windows") || !Fresh("WUD") || Sources.Map("WUD").Yes("automaticUnavailable")) return "";
        var task=nodes.Map(node.Str("taskUid"));
        string state=task.Str("state");
        if(state=="Disabled") return "Schedule disabled";
        DateTimeOffset time;
        if(state=="Running" || state=="Queued") return "Task "+state.ToLowerInvariant();
        if(state!="Ready" || !DateTimeOffset.TryParse(task.Str("nextRun"),Inv,System.Globalization.DateTimeStyles.AssumeLocal,out time) ||
           time<=DateTimeOffset.Now) return "";
        return "Next "+time.LocalDateTime.ToString(time.LocalDateTime.Date==DateTime.Today?"HH:mm:ss":"dd MMM HH:mm:ss");
    }
    void CoordinatorDetails(Form f,Obj node,Action<string,string> show,Action<string,int,Action> action) {
        var reports=Sources.Map("WUD").Rows("automatic").ToArray();
        if(reports.Length==0) return;
        show("Last attempt",When(node.Get("started"))+"   –   "+When(node.Get("finished")));
        string schedule=UpdateSchedule(node);
        if(schedule!="") {
            show("Schedule",schedule);
            var risk=node.Map("hevcRisk");
            if(schedule.StartsWith("Next ") && Fresh("Events") && (risk.Yes("active") || risk.Num("start")>DateTimeOffset.Now.ToUnixTimeSeconds())) {
                string start=DateTimeOffset.FromUnixTimeSeconds((long)risk.Num("start")).LocalDateTime.ToString("HH:mm");
                show("Possible overlap",(risk.Yes("active")?"HEVC started at ":"HEVC starts at ")+start+". "+risk.Str("overlaps")+" of "+risk.Str("completed")+
                    " recent runs lasted long enough to overlap this update.");
            }
            action("Open task",100,()=>{
                board.SelectedItem="Scheduled tasks";
                Navigate("Operations",selectId:node.Str("taskUid"));
            });
        }
        var scheduler=reports[0].Map("scheduler");
        if(scheduler.Count>0) {
            string result=scheduler.Get("result")==null?scheduler.Str("outcome"):TaskResult(scheduler.Str("result"));
            show("Scheduler",result+"    ·    "+(scheduler.Get("uid")==null || !Fresh("Events") || !Fresh("WUD")?"Earlier timing match":"Matched by time"));
        }
        if(node.ContainsKey("stageRemoved")) show("Trial cleanup",node.Yes("stageRemoved")?"Stage removed":"Review temporary approval files");
        if(node.ContainsKey("trial")) {
            show("Open WebUI",node.Map("trial").Num("attempts")==0?"No deployment · same container and image":"Healthy receipt matched the candidate image");
            show("Current Docker check",!disconnected && Fresh("Docker") && Fresh("WUD")?node.Str("dockerCheck","Awaiting a later Docker scan"):"Unavailable");
        } else if(node.Str("state")=="Report needs review") show("Open WebUI","Report evidence is incomplete or inconsistent.");
        show("Wait timeouts",node.Str("waitTimeouts")+" of "+reports.Length+" attempts");
        show("Reported wait",WaitNames(node));
        if(node.Yes("timeout")) WaitCheckPage(f,node);
        if(node.Items("waitingFor").Contains(@"HomeLab\Applications\AWAC\MaintainWhisperSubsMonitoring")) SyncCheckPage(f);
        var table=DetailPage(f,"Attempts","Finished","Result","Reported wait","Task overlap");
        table.Columns[0].FillWeight=95; table.Columns[2].FillWeight=122; table.Columns[3].FillWeight=169;
        foreach(var report in reports) {
            var overlap=report.Map("overlaps");
            string detail=String.Join("\n",overlap.Select(p=>{
                var match=(Obj)p.Value;
                string count=match.Str("runs")+(match.Num("runs")==1?" run":" runs");
                if(match.ContainsKey("coveredMs")) {
                    double seconds=report.Num("finished")-report.Num("started");
                    count+=" · "+(Math.Abs(match.Num("coveredMs")-seconds*1000)<1?"full attempt":
                        (match.Num("coveredMs")/1000).ToString("0.#")+" of "+seconds.ToString("0.#")+" s");
                }
                return WaitName(p.Key)+" · "+count+
                    (match.Num("holds")>0?" · "+match.Str("holds")+(match.Num("holds")==1?" hold":" holds")+" · "+Val(match.Get("categories")):"");
            }));
            table.Rows.Add(When(report.Get("finished")),report.Str("state"),WaitNames(report),
                detail!=""?detail:report.Items("waitingFor").Length>0?"Unconfirmed":"—");
        }
        if(node.Items("waitingFor").Length>0 && reports[0].Map("overlaps").Count==0)
            show("Task overlap","No retained run confirms a match during the last attempt.");
        var tasks=node.Items("waitingFor").OfType<string>().Select(s=>"execution:\\"+s.ToLowerInvariant()).Where(nodes.ContainsKey).ToArray();
        string selected=tasks.Length==1?tasks[0]:tasks.FirstOrDefault(id=>id==@"execution:\homelab\media\hevc\coordinateencoding");
        if(selected!=null) action(tasks.Length==1?"Wait task":"HEVC runs",108,()=>{
            board.SelectedItem="Task verification";
            Navigate("Operations",selectId:selected);
        });
    }
    static string WorkerReading(Obj log,double at) {
        string sample=log.ContainsKey("mediaTime")?"    ·    "+log.Str("mediaTime")+" at "+log.Num("speed").ToString("0.##")+"×":"";
        return log.Str("label")+sample+"    ·    "+When(at);
    }
    void WaitCheckPage(Form form,Obj node) {
        var table=DetailPage(form,"Check waits");
        bool running=false;
        table.VisibleChanged+=async delegate {
            if(!table.Visible || running || form.Disposing || table.Disposing) return;
            running=true;
            table.Rows.Clear();
            Fact(table,"Scheduler","Checking scheduled tasks and the WUD runner…");
            try {
                var data=await PopupRead(table,"Checking scheduled tasks and the WUD runner…","maintenance",new {check="waits"});
                if(form.IsDisposed || table.IsDisposed) return;
                table.Rows.Clear();
                if(data.Num("reportedAt")!=node.Num("finished")) {
                    Fact(table,"Report changed","Reopen this incident to review the latest attempt.");
                    return;
                }
                Fact(table,"WUD attempt",When(data.Get("reportedAt"))+"    ·    "+
                    (data.Yes("runnerMatches")?"5 min wait limit":"Runner unverified"));
                string schedule=UpdateSchedule(node);
                if(schedule!="") Fact(table,"Schedule",schedule);
                var locks=data.Map("locks");
                var blocked=locks.Where(p=>Val(p.Value)!="Readable").Select(p=>p.Key+" · "+Val(p.Value)).ToArray();
                if(locks.Count>0) Fact(table,"WUD locks",blocked.Length>0?String.Join(Environment.NewLine,blocked):
                    locks.Count+" readable at "+When(data.Get("checked")));
                foreach(var hold in data.Rows("holds"))
                    Fact(table,hold.Str("name"),hold.Str("state")+(hold.ContainsKey("label")?"    ·    "+hold.Str("label"):"")+
                        (hold.ContainsKey("modified")?"    ·    "+When(hold.Get("modified")):""));
                var access=data.Map("mobileAccess");
                if(access.Count>0) Fact(table,"Collector access","Mobile host path · "+access.Str("host")+"    ·    Controller · "+access.Str("controller")+
                    "\nThe elevated WUD task checks these separately.");
                var timing=data.Map("syncTiming");
                if(timing.Count>0) Fact(table,"WhisperSubs timing",timing.Str("beforeHalf")+" of "+timing.Str("completed")+
                    " recent runs ended by second 30 of their start minute.");
                foreach(var wait in data.Rows("reportedWaits").OrderByDescending(w=>w.Str("rule")=="Would wait")) {
                    bool mobile=wait.Str("name")==@"HomeLab\Applications\AWAC\StartMobileHost";
                    string state=wait.Str("state");
                    string reading=wait.ContainsKey("observed")?state+"    ·    "+wait.Str("source")+" "+When(wait.Get("observed")):
                        state=="Ambiguous"?"Several tasks share this name":"No current task reading";
                    Fact(table,WaitName(wait.Str("name")),reading+"    ·    "+wait.Str("rule"));
                    var worker=wait.Map("hevcLog");
                    if(worker.Count>0) Fact(table,"HEVC log",WorkerReading(worker,worker.Num("at")));
                    var sync=wait.Map("syncLog");
                    if(sync.Count>0) Fact(table,"Last sync log",(sync.Str("result")=="Maintenance verified by sync log"?
                        "Maintenance verified":sync.Str("result"))+"    ·    "+When(sync.Get("at")));
                    if(mobile && wait.Yes("skipNew") && wait.Yes("unlimited"))
                        Fact(table,"Launch policy","No time limit. New starts are skipped while running.");
                    var sample=wait.Map("instance");
                    if(sample.Count>0) Fact(table,"Skipped starts",sample.Str("skipped")+" for one instance    ·    "+
                        When(sample.Get("first"))+" – "+When(sample.Get("latest")));
                }
                foreach(var task in data.Rows("otherBusy"))
                    Fact(table,"Other busy task",DisplayName(task.Str("name"))+"    ·    "+task.Str("state")+"    ·    "+
                        task.Str("source")+" "+When(task.Get("observed"))+"    ·    "+task.Str("rule"));
                if(data.Num("omitted")>0) Fact(table,"More busy tasks",data.Str("omitted")+" outside the sample");
                if(data.Get("windows")==null || data.Get("broker")==null)
                    Fact(table,"Missing readings",data.Get("windows")==null?
                        (data.Get("broker")==null?"Windows and protected tasks":"Windows tasks"):"Protected tasks");
                if(data.Rows("reportedWaits").Concat(data.Rows("otherBusy")).Any(w=>w.Str("rule")=="Would wait"))
                    Fact(table,"Next step","Check busy tasks with their owners before retrying updates.");
                Fact(table,"Scope","Sampled states only. They cannot confirm the cause of an earlier timeout or clear an update.");
                table.ClearSelection();
            } catch(Exception ex) {
                if(!table.IsDisposed) {
                    table.Rows.Clear();
                    Fact(table,"Wait check",ex is ApiError?ex.Message:"Check the collector and reopen this tab.");
                }
            } finally { running=false; }
        };
    }
    void SyncCheckPage(Form form) {
        var table=DetailPage(form,"Check sync");
        bool running=false;
        table.VisibleChanged+=async delegate {
            if(!table.Visible || running || form.Disposing || table.Disposing) return;
            running=true;
            table.Rows.Clear();
            Fact(table,"AWAC","Reading controller status and telemetry…");
            try {
                var data=await PopupRead(table,"Reading controller status and telemetry…","maintenance",new {check="whispersubs"});
                if(form.IsDisposed || table.IsDisposed) return;
                var task=data.Map("task");
                var history=data.Map("history");
                var kuma=data.Map("kuma");
                var scope=data.Map("maintenance");
                table.Rows.Clear();
                string active=scope.Get("active")==null?"Unknown":scope.Yes("active")?"On":"Off";
                string expected=scope.Get("expected")==null?"Unknown":scope.Yes("expected")?"On":"Off";
                Fact(table,"GPU maintenance",scope.Str("state","Unavailable")+"    ·    Kuma "+active+"    ·    Expected "+expected);
                if(scope.Get("active")!=null) Fact(table,"Covered checks","GPU Worker Health and Chunk Proxy Health    ·    "+When(scope.Get("observed")));
                Fact(table,"Windows task",task.Yes("current")?task.Str("outcome")+"    ·    "+When(task.Get("lastEvent")):"No current task evidence");
                if(history.Num("entries")>0)
                    Fact(table,history.Yes("newerThanTask")?"Newer sync log":"Latest sync log",history.Str("lastResult")+"    ·    "+When(history.Get("latest")));
                if(task.Yes("current") && task.Yes("logAvailable") && task.Num("timed")>0) {
                    string counts=String.Join("    ·    ",task.Map("holdCategories").OrderByDescending(p=>Convert.ToInt32(p.Value)).Select(p=>p.Key+" × "+p.Value));
                    Fact(table,"Runs with holds",task.Str("holdRuns")+" of "+task.Str("timed")+" timed runs"+(counts==""?"":"    ·    "+counts));
                }
                var account=task.Map("operatorCheck");
                if(account.ContainsKey("account")) {
                    Fact(table,"Task account",account.Str("account")+"    ·    Last start "+When(account.Get("started"))+"    ·    Read timeouts "+account.Str("timedOutRuns"));
                    Fact(table,"AWAC operators",account.Str("state")=="Operator mismatch"?
                        "Task account missing from the on-disk list":account.Str("state"));
                    if(account.Items("unreviewed").Length>0)
                        Fact(table,"Unreviewed versions",String.Join(", ",account.Items("unreviewed").Select(Convert.ToString)));
                }
                if(task.Yes("current") && task.ContainsKey("passRuns") && task.Num("timed")>0)
                    Fact(table,"Sync log",task.Num("passRuns")==0?"No matching pass in the sampled log":
                        "Pass recorded in "+task.Str("passRuns")+" of "+task.Str("timed")+" timed runs    ·    Last "+When(task.Get("lastPass")));
                if(history.Num("entries")>0) {
                    Fact(table,"Last logged pass",history.ContainsKey("lastPass")?When(history.Get("lastPass")):"None in available logs");
                    Fact(table,"Log history",history.Num("timeouts").ToString("N0")+" timeouts in "+history.Num("entries").ToString("N0")+
                        " entries    ·    "+history.Str("filesRead")+" of 2 files since "+When(history.Get("first")));
                    if(history.ContainsKey("reportedWaits")) {
                        Fact(table,"WUD overlap",history.Str("waitsWithHold")+" of "+history.Str("reportedWaits")+
                            " attempts naming this task overlapped a hold. Timing only.");
                        if(history.Num("waitsWithHold")>0) Fact(table,"Attempts by hold",String.Join("    ·    ",
                            history.Map("waitCategories").OrderByDescending(p=>Convert.ToInt32(p.Value)).Select(p=>p.Key+" × "+p.Value)));
                    }
                } else Fact(table,"Log history","No readable entries");
                foreach(string key in new[]{"status","telemetry"}) {
                    var read=data.Map("reads").Map(key);
                    Fact(table,"AWAC "+key,read.Str("result","Unavailable")+(read.Get("durationMs")==null?"":
                        "    ·    "+read.Str("durationMs")+" ms    ·    "+When(read.Get("observed"))));
                }
                Fact(table,"Kuma by name",!kuma.Yes("current")?"No current monitor evidence":kuma.Num("total")==0?"No WhisperSubs matches":
                    kuma.Str("up")+" of "+kuma.Str("total")+" up    ·    "+When(kuma.Get("observed")));
                if(kuma.Yes("current")) foreach(var monitor in kuma.Rows("rows").Where(m=>m.Str("state")!="up"))
                    Fact(table,monitor.Str("name"),Sentence(monitor.Str("state"))+"    ·    "+When(monitor.Get("heartbeat")));
                Fact(table,"Scope","AWAC reads use the visualizer account. The running controller’s operator list and the task’s access are unverified.");
                table.ClearSelection();
            } catch(Exception ex) {
                if(!table.IsDisposed) {
                    table.Rows.Clear();
                    Fact(table,"Sync check",ex is ApiError?ex.Message:"Unavailable. Check the collector.");
                }
            } finally { running=false; }
        };
    }
    Table UpgradeTable(Form f) {
        var table=DetailPage(f,"Packages","Package","Installed","Target at run","WinGet result");
        table.DefaultCellStyle.Padding=new Padding(D(9),D(3),D(8),D(3));
        table.CellFormatting+=delegate(object sender,DataGridViewCellFormattingEventArgs e) {
            string version=e.Value as string;
            if((e.ColumnIndex==1 || e.ColumnIndex==2) && version!=null && version.StartsWith("N-") && version.Contains("-g"))
                e.Value=version.Substring(0,version.IndexOf("-g",StringComparison.Ordinal));
        };
        table.Columns[0].FillWeight=168;
        table.Columns[3].FillWeight=99;
        return table;
    }

    void UpgradeRows(Table table,Obj run) {
        table.Rows.Clear();
        var packages=run.Rows("upgradeFailures").Concat(run.Rows("upgradeChecks").OrderBy(p=>p.Str("result")=="Target matched")).ToArray();
        if(packages.Length==0) table.Rows.Add("No matched package report");
        foreach(var p in packages) {
            bool live=Fresh("Events") && p.ContainsKey("userVersion");
            string current=live?p.Str("userVersion"):p.Str("installed",Fresh("Events")?"—":"Stale");
            string package=p.Str("package");
            string label=package=="Microsoft.VisualStudio.2022.BuildTools"?"VS 2022 Build Tools":
                package=="Microsoft.VisualStudio.BuildTools"?"VS Build Tools":package;
            int i=table.Rows.Add(label,current,p.Str("target","—"),p.Str("result",p.Str("code")));
            table.Rows[i].Cells[0].ToolTipText=package;
            table.Rows[i].Cells[3].ToolTipText="Exit "+p.Str("code")+(p.Get("installed")==null?"":"    ·    Verified version at run   "+p.Str("installed"));
            foreach(var link in p.Map("linkConflicts"))
                table.Rows[i].Cells[3].ToolTipText+="\n"+link.Key+" → "+link.Value;
            var cell=table.Rows[i].Cells[1];
            cell.ToolTipText=(live?"User registration   "+current+"   ·   "+When(Sources.Map("Events").Get("observed")):
                p.ContainsKey("installed")?"Verified at run   "+current:"No installed version confirmed")+"\nBefore run   "+p.Str("previous","—");
            table.Rows[i].Cells[2].ToolTipText=p.Str("target","—");
            if(current==p.Str("target")) cell.Style.ForeColor=Sea;
            else if(current==p.Str("previous") || p.Str("result")=="Target differs") cell.Style.ForeColor=Amber;
        }
    }

    void IncidentEvidence(Form f,Obj incident,Action<string,string> show,Action<string,int,Action> action) {
        var finding=incident.Map("finding");
        if(finding.Count>0) {
            var evidence=DetailPage(f,"First finding");
            var confidence=finding.Str("confidence")=="Reported"?Blue:Amber;
            Fact(evidence,finding.Str("confidence"),finding.Str("candidate"),confidence);
            Fact(evidence,"Evidence",finding.Str("basis")+"\n"+When(finding.Get("at")),confidence);
            if(finding.Get("route")!=null) Fact(evidence,"Route",finding.Str("route"));
            if(finding.Get("contradiction")!=null) Fact(evidence,"Also observed",finding.Str("contradiction"));
            Fact(evidence,"Check",finding.Str("check"));
            Fact(evidence,"Captured",When(finding.Get("captured")));
        }
        if(incident.Get("ended")!=null) return;
        if(incident.Num("priorOpenings")>0)
            show("Prior openings",incident.Str("priorOpenings")+" in the 24 hours before this incident");
        if(incident.ContainsKey("changeAt")) show("Configuration",When(incident.Get("changeAt"))+" · Change observed near onset");
        if(!CurrentIncident(incident)) {
            if(!incident.Str("uid").StartsWith("collector:")) show("Current check","No fresh confirmation of this symptom");
            return;
        }
        var target=incident.Map("possibleTarget");
        if(target.Count>0 && nodes.ContainsKey(target.Str("uid"))) {
            string uid=target.Str("uid"),probe=target.Str("probe");
            show("Possible target",ComponentName(nodes.Map(uid))+(target.Str("via")=="proxy"?" via proxy":" via network alias"));
            show("Docker probe",Sentence(probe)+"    ·    "+When(Sources.Map("Docker").Get("observed")));
            show("Check next",incident.Str("source")=="Latency"?"Compare response time with CPU and memory at the same time. Kuma still reached the service.":
                probe=="healthy"?"Compare Kuma’s route with the passing container check. They may test different paths.":
                probe=="unhealthy"?"Both checks failed. Review the container’s health check and recent restarts.":
                "Verify the route and the service response. Docker has no conclusive result.");
            action("Container",106,()=>Navigate("Containers",selectId:uid));
            if(!disconnected) action("Logs",68,()=>ContainerLogs(uid,nodes.Map(uid)));
        }
        foreach(var e in incident.Rows("dockerEvents")) {
            string operation=e.Str("action");
            show(target.Count>0?"Possible target event":"Docker event",
                (operation=="oom"?"Out of memory":Sentence(operation.Replace("health_status: ","Health · ")))+"    ·    "+When(e.Get("observed")));
        }
        var ids=incident.Items("related");
        if(ids.Length==0) return;
        var others=snapshot.Rows("incidents").Where(i=>ids.Contains(i.Get("id")) && CurrentIncident(i)).ToArray();
        if(others.Length==0) return;
        if(incident.ContainsKey("updateWindow") && others.Length==1) {
            bool task=incident.Str("source")=="Events";
            if(task) show("WUD report",incident.Map("updateWindow").Str("state")+"    ·    Matched by time");
            string relatedId=others[0].Str("id");
            action(task?"WUD report":"Task run",task?118:92,()=>BeginInvoke((Action)delegate {
                var entry=rows.FirstOrDefault(r=>r.id==relatedId);
                if(entry!=null && CurrentIncident(entry.record) && entry.record.Items("related").Contains(incident.Get("id")) &&
                   entry.record.Map("updateWindow").Num("started")==incident.Map("updateWindow").Num("started")) Inspect(entry);
                else Navigate("Incidents",selectId:relatedId);
            }));
            return;
        }
        var related=DetailPage(f,"Related ("+others.Length+")","Source","Component","Symptom","Opened");
        related.Columns[0].FillWeight=70; related.Columns[1].FillWeight=145; related.Columns[2].FillWeight=145;
        foreach(var row in others) {
            string uid=row.Str("uid");
            int i=related.Rows.Add(row.Str("source"),nodes.ContainsKey(uid)?ComponentName(nodes.Map(uid)):DisplayName(row.Str("name")),
                row.Str("symptom"),When(row.Get("opened")));
            related.Rows[i].Tag=row.Str("id");
        }
        related.CellDoubleClick+=delegate(object sender,DataGridViewCellEventArgs e) {
            if(e.RowIndex<0) return;
            string id=(string)related.Rows[e.RowIndex].Tag;
            f.Close(); Navigate("Incidents",selectId:id);
        };
    }
    static IEnumerable<Obj> VariableUses(Obj variable,IEnumerable<Obj> rows) {
        string uid=variable.Str("uid"),key=variable.Str("key");
        var files=variable.Rows("declarations").ToArray();
        var inputs=new HashSet<string>(files.SelectMany(d=>d.Items("inputs").OfType<string>()));
        var shared=new HashSet<string>(files.Where(d=>d.Str("scope")=="env_file").Select(d=>d.Str("path")),StringComparer.OrdinalIgnoreCase);
        var candidates=new HashSet<string>(files.Where(d=>d.Str("rank")=="Candidate").Select(d=>d.Str("path")),StringComparer.OrdinalIgnoreCase);
        if(inputs.Count+shared.Count+candidates.Count==0) yield break;
        // A project .env can supply interpolation. A same-named runtime key proves nothing.
        var projects=new HashSet<string>(rows.Where(r=>candidates.Count>0 && r.Str("key")==key &&
            r.Rows("declarations").Any(d=>d.Str("rank")=="Candidate" && candidates.Contains(d.Str("path")))).Select(r=>r.Str("uid")));
        foreach(var row in rows) {
            string owner=row.Str("uid"),name=row.Str("key");
            if(owner=="" || (uid==owner && name==key)) continue;
            foreach(var d in row.Rows("declarations")) {
                string relation;
                if(owner==uid && inputs.Contains(name) && d.Str("rank")=="Candidate") relation="Input candidate";
                else if(name==key && d.Str("scope")=="env_file" && shared.Contains(d.Str("path"))) relation="Same env file";
                else if(projects.Contains(owner) && d.Items("inputs").Contains(key)) relation="Possible use";
                else continue;
                string evidence=row.Str("status")=="Stale" || row.Str("status")=="Partial"?row.Str("status"):d.Str("rank");
                yield return new Obj{{"row",row},{"relation",relation},{"evidence",evidence},{"path",d.Str("path")}};
            }
        }
    }
    void VariableUsage(Form f,Obj variable) {
        var links=VariableUses(variable,extra.Rows("rows")).ToArray();
        if(links.Length==0) return;
        var uses=DetailPage(f,"Usage ("+links.Length+")","Relationship","Variable","Container","Evidence");
        foreach(var link in links) {
            var other=link.Map("row");
            int i=uses.Rows.Add(link.Str("relation"),other.Str("key"),EnvironmentOwner(other),link.Str("evidence"));
            uses.Rows[i].Tag=other;
            uses.Rows[i].Cells[3].ToolTipText=link.Str("path");
        }
        Action<int> open=delegate(int i) {
            if(i<0) return;
            var other=(Obj)uses.Rows[i].Tag;
            f.Close(); FilterVariables("="+other.Str("key"),ownerId:other.Str("uid"));
        };
        uses.CellDoubleClick+=delegate(object sender,DataGridViewCellEventArgs e) { open(e.RowIndex); };
        uses.KeyDown+=delegate(object sender,KeyEventArgs e) {
            if(e.KeyCode==Keys.Enter && uses.CurrentCell!=null) { e.SuppressKeyPress=true; open(uses.CurrentCell.RowIndex); }
        };
    }
    static string ArchiveTime(object seconds) {
        double stamp=Convert.ToDouble(seconds);
        return stamp>0 && stamp<253402300799?DateTimeOffset.FromUnixTimeSeconds((long)stamp).LocalDateTime.ToString("yyyy-MM-dd HH:mm"):"—";
    }
    static string ReadingAge(double seconds) {
        if(seconds<0) return "—";
        if(seconds<60) return (int)seconds+" s";
        if(seconds<3600) return (int)(seconds/60)+" min";
        if(seconds<86400) return (seconds/3600).ToString("0.#")+" h";
        return (seconds/86400).ToString("0.#")+" d";
    }
    void ArchiveInventory(Form f,Table summary,Obj archive) {
        var startup=archive.Map("result").Map("startup");
        var rows=startup.Rows("inventory").ToArray();
        if(rows.Length==0) return;
        var saved=rows.Where(r=>r.ContainsKey("observed")).ToArray();
        var checkedAt=archive.Num("checked");
        string range=saved.Length==0?"No dated readings":saved.Length+" of "+rows.Length+" dated    ·    Oldest at check "+
            ReadingAge(checkedAt-saved[0].Num("observed"));
        Fact(summary,"Inventory",range);
        var inventory=DetailPage(f,"Inventory","Collector","Saved reading","Age at check","Source report");
        inventory.Columns[0].FillWeight=92; inventory.Columns[1].FillWeight=135;
        inventory.Columns[2].FillWeight=90; inventory.Columns[3].FillWeight=135;
        foreach(var row in rows) {
            bool dated=row.ContainsKey("observed");
            int i=inventory.Rows.Add(row.Str("source"),dated?ArchiveTime(row.Get("observed")):row.Str("status"),
                dated?ReadingAge(checkedAt-row.Num("observed")):"—",ArchiveTime(row.Get("reported")));
            if(!dated) inventory.Rows[i].Cells[1].Style.ForeColor=Amber;
        }
    }
    void ReliabilityDetails(Form f,string id,Action<string,string> show) {
        var history=snapshot.Map("summaries").Map(id);
        var group=history.Map("reliability");
        show("Reliability",history.Get("score")==null?"Insufficient samples":Percent(history,"score")+"    ·    "+group.Count+" equally weighted ratios");
        var inputs=DetailPage(f,"Score inputs","Measure","Passed / total","Weight","First hour","Last hour");
        inputs.Columns[2].FillWeight=72;
        string[] keys={"running","stable","probe","endpoint","dependencies","network"};
        string[] labels={"Running","No restart","Docker probe","Endpoint ready","Dependencies up","No network errors"};
        for(int i=0;i<keys.Length;i++) {
            var sample=group.Map(keys[i]);
            if(keys[i]=="endpoint" && group.ContainsKey("probe")) continue;
            inputs.Rows.Add(labels[i],sample.Count==0?"—":sample.Str("passed")+" / "+sample.Str("total"),
                Percent(sample,"weightPercent"),When(sample.Get("since")),When(sample.Get("lastHour")));
        }
        if(!Fresh("Docker")) { show("Current checks","Docker inventory stale"); return; }
        show("Docker sample",When(Sources.Map("Docker").Get("observed")));
        show("Readiness",group.ContainsKey("probe")?"Docker health probe":group.ContainsKey("endpoint")?"Independent endpoint check":"No definitive observations");
        var checks=extra.Map("services").Map(id);
        show("Privileged mode",checks.Get("privileged")==null?"Unknown":Val(checks.Get("privileged")));
        show("Docker socket bind",checks.Get("dockerSocket")==null?"Unknown":checks.Yes("dockerSocket")?"Present":"Not observed");
        var prefs=checks.Map("preferences");
        show("Compared settings",prefs.Count==0 || prefs.Num("matches")+prefs.Num("differs")+prefs.Num("unknown")==0?"No comparable preferences":
            prefs.Str("matches")+" match    ·    "+prefs.Str("differs")+" differ    ·    "+prefs.Str("unknown")+" unknown");
        foreach(string key in new[]{"health","backup","sqlPair"}) {
            var check=ServiceCheck(checks,key);
            if(check.Count>0) show(key=="health"?"App health":key=="backup"?"Backup check":"Possible SQL backup",
                check.Str("status")+"    ·    "+When(check.Get("observed"))+"\r\n"+check.Str("detail"));
        }
        if(ServiceCheck(checks,"backup").Count==0 && ServiceCheck(checks,"sqlPair").Count==0)
            show("Backup check","No current result. Run Verification for supported services.");
        var plan=ServiceCheck(checks,"recovery");
        if(plan.Count==0 || plan.Str("source")=="Backups" && !Fresh("Backups")) return;
        var recovery=DetailPage(f,"Recovery");
        if(plan.Get("blocker")!=null) Fact(recovery,"Needs attention",plan.Str("blocker"));
        if(plan.Get("archive")!=null) Fact(recovery,"Selected copy",plan.Str("archive"));
        if(plan.Get("created")!=null) Fact(recovery,"Created",When(plan.Get("created"))+"    ·    "+((Now-plan.Num("created"))/3600).ToString("0.0")+" h ago");
        if(plan.Get("jobCompleted")!=null) Fact(recovery,"Job completed",When(plan.Get("jobCompleted")));
        if(plan.Get("retained")!=null) Fact(recovery,"Copies listed",plan.Str("retained")+(plan.Get("lastGapSeconds")==null?"":
            "    ·    Last gap "+(plan.Num("lastGapSeconds")/3600).ToString("0.0")+" h"));
        if(plan.Get("copyDisks")!=null) Fact(recovery,"SQL copy disks",Fresh("Windows")?plan.Str("copyDisks"):"Stale");
        if(plan.Get("originalsNamedAt")!=null) Fact(recovery,"Originals snapshot",When(plan.Get("originalsNamedAt")));
        if(plan.Get("originalsDisks")!=null) Fact(recovery,"Originals disks",Fresh("Windows")?plan.Str("originalsDisks"):"Stale");
        if(plan.Get("originals")!=null) Fact(recovery,"Originals scope",plan.Str("originals"));
        Fact(recovery,"Full restore","Unverified    ·    Recovery time unmeasured");
        int step=0;
        foreach(var text in plan.Items("steps")) Fact(recovery,"Step "+(++step),Convert.ToString(text));
        foreach(var image in plan.Map("images")) Fact(recovery,"Running image",image.Key+"    ·    "+Convert.ToString(image.Value));
    }
    void UpdateEvidence(Obj watch,Action<string,string> show) {
        if(!Fresh("Windows")) { show("Windows Update","Current state unavailable"); return; }
        var package=watch.Map("lastPackage");
        var history=watch.Map("packageHistory");
        if(package.Count>0) show("Latest KB event",package.Str("kb")+"    ·    "+package.Str("event")+"    ·    "+When(package.Get("at")));
        else if(watch.Yes("eventUnavailable")) show("Latest KB event","Event history unavailable");
        if(history.Count>0) {
            show("Update history",history.Str("result")+(history.ContainsKey("code")?"    ·    "+history.Str("code"):""));
            show("History checked",When(history.Get("checked")));
        } else if(watch.Yes("historyUnavailable")) show("Update history","Unavailable");
        show("Restart",!watch.ContainsKey("restartPending")?"Unknown":watch.Yes("restartPending")?"Windows Update requests a restart":"No Windows Update restart request detected");
    }

    void Inspect(Entry row,string openTab=null) {
        using(var f=InspectionSheet(row,openTab)) f.ShowDialog(this);
    }
    Form InspectionSheet(Entry row,string openTab=null) {
        var n=row.record;
        bool incident=page=="Incidents" || page=="Overview";
        string id=incident?n.Str("uid"):row.id;
        bool component=page!="Verification" && nodes.ContainsKey(id);
        var node=nodes.Map(id);
        string kind=node.Str("kind"),source=owners.Str(id);
        string name=component?ComponentName(node):row.cells[0],context=Board==""?page:Board,state="";
        if(incident) { context=n.Str("source")+"    ·    "+n.Str("evidenceKind","Last observed")+" "+row.cells[3]; state=row.cells[2]; }
        else if(page=="Verification") { context=n.Str("source")+"    ·    "+When(n.Get("observed")); state=row.cells[2]; }
        else if(page=="Backups") {
            context=(variableOwner==""?"Local backup":extra.Map("disk").Str("drive")+" recovery copy")+"    ·    "+row.cells[1]+"    ·    "+Capacity(n.Get("size"));
            state=n.Map("result").Map("startup").Str("status")=="Failed"?"Startup failed":row.cells[3];
        }
        else if(id=="policy/updates") { name="Windows Update"; context="Windows    ·    Machine policy"; state=row.cells[2]; }
        else if(CompareWindows) { context="Windows    ·    Environment scopes"; state=n.Str("status"); }
        else if(page=="Environment") { context=EnvironmentOwner(n)+"    ·    "+SettingAccess(n); state=row.cells.Length==7?row.cells[5]:row.cells.Last(); }
        else if(page=="Settings") {
            context=(variableOwner!="" && nodes.ContainsKey(variableOwner)?ComponentName(nodes.Map(variableOwner))+"    ·    ":"")+
                (n.Str("adapter")=="awac"?"AWAC    ·    "+n.Str("scope"):row.cells[1])+"    ·    "+SettingAccess(n);
            state=n.Str("status");
        }
        else if(component) {
            context=Sentence(kind)+"    ·    "+source+"    ·    "+When(Sources.Map(source).Get("observed"));
            state=kind=="drive" && Fresh(source)?node.Str("health",Sentence(State(id))):Sentence(State(id));
        }
        var f=Details(incident?"Incident":component?"Component details":page,name,context,state=="—"?"":state,incident?"Incidents":null);
        try {
            var summary=DetailPage(f,"Summary");
            Action<string,string> show=(key,value)=>Fact(summary,key,value);
            int left=22;
            Action<string,int,Action> action=delegate(string label,int width,Action click) {
                var button=Command(f,label,left,463,width);
                button.BringToFront();
                if(left==22) Accent(button);
                button.Click+=delegate { f.Close(); click(); };
                left+=width+10;
            };
            if(!incident && id=="policy/updates") {
                string mode=n.Str("mode");
                show("Watcher",mode+(n.Num("checked")>0?"    ·    Last check "+When(n.Get("checked")):""));
                if(mode!="Unavailable") {
                    show("Local policy",n.Items("drift").Contains("NoAutoUpdate") || n.Items("drift").Contains("AUOptions")?"Review policy values":"Download automatically and notify before installation");
                    UpdateEvidence(n,show);
                    show("Limits","Policy values cannot confirm who initiated an update or prevent every restart.");
                    if(n.Str("reason")!="" || n.Str("conflict")!="") show("Review",n.Str("conflict")!=""?n.Str("conflict"):n.Str("reason"));
                    if(!WatchInstalled()) show("Setup","Enable UpdateWatch.ps1 once from the reviewed package with administrator access.");
                    else {
                        if(mode=="Enabled" || mode=="Overdue") action("Review pause",140,()=>ReviewUpdateWatch("Pause"));
                        else if(n.Str("conflict")=="") action("Review enable",142,()=>ReviewUpdateWatch("Enable"));
                        action("Review removal",154,()=>ReviewUpdateWatch("Remove"));
                    }
                    var policy=DetailPage(f,"Policy values","Setting","Current","Desired");
                    foreach(string key in new[]{"NoAutoUpdate","AUOptions","NoAutoRebootWithLoggedOnUsers"})
                        policy.Rows.Add(key,n.Map("values").Str(key),key=="AUOptions"?"3":key=="NoAutoUpdate"?"0":"1");
                }
                action("History",100,()=>Navigate("History",ownerId:"policy/updates"));
            } else if(incident) {
                show("Issue",n.Str("symptom"));
                bool notification=n.Map("taskFailure").Str("program")=="MusNotification.exe" && n.Get("ended")==null;
                if(id=="policy:updates" || notification) action("Windows Update",148,()=>Navigate("Windows",selectId:"policy/updates"));
                show("Opened",When(n.Get("opened")));
                double until=notifications.Until(AlertSession.Check(n));
                if(until>Now) show("Notifications","Check muted until "+When(until));
                if(n.Get("acknowledged")!=null) show("Acknowledged",When(n.Get("acknowledged")));
                if(n.Get("ended")!=null) show("Closed",When(n.Get("ended")));
                if(n.Get("ended")==null)
                    action(n.Get("acknowledged")==null?"Acknowledge":"Unacknowledge",152,()=>ReviewIncident(n));
                IncidentEvidence(f,n,show,action);
                if(n.Str("source")=="Connections" && id.StartsWith("connection/")) {
                    show("Scope","Local API access for this Windows account. The server key is managed separately.");
                    action("Media apps",126,()=>Navigate("Media apps",selectId:id.Substring("connection/".Length)));
                }
                if(id.StartsWith("service:") && Watched(id)) action("Unwatch",106,()=>PreviewServiceWatch(id));
                var last=IncidentRun(n,node);
                if(last!=null) {
                    if(last.Items("upgradeFailures").Length>0 || last.Items("upgradeChecks").Length>0) {
                        UpgradeRows(UpgradeTable(f),last);
                        foreach(var p in last.Rows("upgradeFailures").Where(p=>p.Map("linkConflicts").Count>0)) {
                            var links=p.Map("linkConflicts");
                            show(p.Str("package"),String.Join(", ",links.Keys)+" → "+String.Join(", ",links.Values.Distinct()));
                            show("Next step","Check which package should own these commands before retrying.");
                        }
                        if(last.Items("upgradeFailures").Length>0 && last.Rows("upgradeFailures").All(p=>p.Str("code")=="0x8A15007D")) {
                            show("Next step","Run user portable upgrades without elevation. Keep machine updates elevated.");
                            action("Review repair",140,PreviewWinGetRepair);
                        }
                    }
                    if(last.Get("start")!=null) show("Run start",When(last.Num("start")/1000));
                    DefenderEvidence(show,last);
                    if(last.ContainsKey("scanResult")) show("Sonarr log",last.Str("scanResult"));
                    var reasons=last.Rows("holds").Select(h=>h.Str("category")).Distinct();
                    show("Hold reason",String.Join(", ",reasons));
                    if(last.Get("durationMs")!=null) show("Duration",(last.Num("durationMs")/1000).ToString("0.##")+" s");
                    string error=RunError(last);
                    var failure=n.Map("taskFailure");
                    if(error!="") show(failure.Str("event","Task result"),TaskResult(error,true));
                    else if(last.Str("outcome")!="Action needs review") show("Last result",last.Str("outcome"));
                    var observation=failure.Map("controllerObservation");
                    if(observation.Count>0 && Fresh("AWAC")) {
                        show("Controller",observation.Str("state")+"    ·    "+(observation.Yes("placementStable")?"Stable placement":"Placement unsettled")+"    ·    "+When(observation.Get("observed")));
                        action("Controller",120,()=>Navigate("Inventory",selectId:"controller:AWAC"));
                    }
                    if(failure.ContainsKey("compaction")) {
                        CleanupCheck(summary,failure.Map("cleanupCheck"));
                        var recovery=failure.Map("compaction");
                        show("Cleanup log","Stopped before compaction while waiting for "+recovery.Str("blocker"));
                        show("Recovery log",recovery.Str("restored")+" of "+recovery.Str("paused")+" tasks restored    ·    "+
                            (recovery.Yes("engineResponded")?"Engine responded":"Engine recovery unconfirmed"));
                        if(failure.Map("cleanupCheck").Str("coordinator")=="Original" && Fresh("Windows"))
                            action("Review repair",140,PreviewCleanupRepair);
                        const string host=@"task:\Docker Desktop Autostart";
                        if(nodes.ContainsKey(host)) action("Autostart task",138,()=>{
                            board.SelectedItem="Scheduled tasks";
                            Navigate("Operations",selectId:host);
                        });
                    }
                    if(failure.ContainsKey("program")) show("System32 · Event "+failure.Str("actionRecord"),failure.Str("program")+"    ·    "+failure.Str("programState"));
                    if(failure.ContainsKey("check")) show("Check next",failure.Str("check"));
                }
                if(notification) {
                    var watch=Sources.Map("Windows").Map("updateWatch");
                    UpdateEvidence(watch,show);
                    if(Fresh("Windows") && watch.Str("mode")=="Enabled")
                        show("Restart policy",watch.Str("conflict")!=""?"Conflict":watch.Items("drift").Length>0?"Changed":"Watcher enabled    ·    All three values match");
                }
            } else if(page=="Verification") {
                if(n.ContainsKey("invalid")) show("Recheck",n.Str("invalid"));
                show("Recorded result",n.Str("status"));
                Action showEvidence=delegate {
                    if(String.IsNullOrWhiteSpace(n.Str("detail")) || n.Str("detail")=="—") return;
                    int index=summary.Rows.Add("Evidence",n.Str("detail"));
                    var style=summary.Rows[index].Cells[1].Style;
                    style.ForeColor=style.SelectionForeColor=Table.ValueColor("Status",state);
                };
                if(row.id.StartsWith("wsl:")) action("WSL settings",136,()=>Navigate("Settings",ownerId:"wsl"));
                if(n.Map("guest").Count>0) {
                    var guest=n.Map("guest");
                    var saved=guest.Map("configured");
                    showEvidence();
                    show("Guest boot",When(guest.Get("boot")));
                    if(guest.ContainsKey("kernel")) show("Kernel",guest.Str("kernel"));
                    if(guest.ContainsKey("loadAverage")) {
                        show("Load · 1 / 5 / 15 min",String.Join("    ·    ",guest.Items("loadAverage").Select(v=>Convert.ToDouble(v).ToString("0.00"))));
                        show("Linux tasks",guest.Str("runnable")+" runnable of "+guest.Str("tasks")+(guest.ContainsKey("blocked")?"    ·    "+guest.Str("blocked")+" waiting on I/O":""));
                    }
                    show("Usable memory",Capacity(guest.Get("memoryBytes"))+"    ·    "+Capacity(guest.Get("availableBytes"))+" available");
                    if(guest.ContainsKey("processors")) show("Logical processors",guest.Str("processors"));
                    if(guest.ContainsKey("engineBytes")) show("Docker memory",Capacity(guest.Get("engineBytes")));
                    if(guest.ContainsKey("engineProcessors")) show("Docker processors",guest.Str("engineProcessors"));
                    show("Guest swap",Capacity(guest.Get("swapBytes"))+"    ·    "+Capacity(guest.Get("freeSwapBytes"))+" free");
                    foreach(string key in saved.Keys) show("Saved "+LabelFor(key).ToLowerInvariant(),LimitValue(key,saved[key]));
                    show("Scope","Shared WSL 2 capacity. The configured cap and reclaim policy are unverified.");
                } else if(n.Map("answers").Count>0) {
                    show("Configured TTL",n.Str("ttl")+" s");
                    foreach(string protocol in new[]{"UDP","TCP"}) {
                        var answer=n.Map("answers").Map(protocol);
                        show(protocol,answer.ContainsKey("ttl")?
                            (answer.Yes("addressMatches")?"Address matches":"Different address")+"    ·    TTL "+answer.Str("ttl")+" s":
                            "No verified answer");
                    }
                    show("Scope","One wildcard name on the local CoreDNS server");
                } else if(id.StartsWith("proxy:") && n.ContainsKey("hostnameMatches")) {
                    show("Hostname",n.Get("hostnameMatches")==null?"Unknown":n.Yes("hostnameMatches")?"Matches":"Mismatch");
                    show("Valid from",When(n.Get("validFrom")));
                    show("Expires",When(n.Get("expires")));
                    show("Scope","Configured certificate only. Trust and the live TLS connection are untested.");
                } else showEvidence();
                if(id=="launchers") {
                    show("Collector mode",n.Str("launchMode","Unknown"));
                    show("Shortcut source",n.Str("shortcutSource","Unknown"));
                    show("Scope","Checks the shortcut target, arguments and working folder. A manual launch can use the same link as sign-in.");
                }
                var endpoint=n.Map("endpoint");
                if(endpoint.Count>0) {
                    show(endpoint.Str("source")+" endpoint",endpoint.Str("status")+"    ·    "+When(endpoint.Get("observed")));
                    show("Endpoint evidence",endpoint.Str("detail"));
                }
                show("Check run",When(extra.Get("checked")));
                if(row.id.StartsWith("endpoint:") || endpoint.Count>0) show("Scope",endpoint.Str("source",n.Str("source"))=="AWAC"?
                    "AWAC reports local HTTP readiness from a sample up to 45 seconds old. Sign-in and app functions are untested.":
                    "The check requests model metadata only. It does not run inference.");
                if(secondary.Visible) action(secondary.Text,132,More);
            } else if(page=="Backups") {
                var result=n.Map("result");
                show("Last check",ArchiveTime(n.Get("checked")));
                if(n.Str("digestStatus")=="Recheck") show("SHA-256","File changed or unavailable. Check the archive again.");
                if(n.Str("digestStatus")=="Cached") show("SHA-256","Saved result. Check the archive to verify its current contents.");
                if(n.Str("digestStatus")=="Matches") show("SHA-256","Matched the saved digest when this list loaded.");
                ArchiveInventory(f,summary,n);
                if(row.cells[4]=="Recheck") show("Settings","Check this archive again to compare settings.");
                if(result.ContainsKey("revision")) show("Settings revision",result.Str("revision"));
                var startup=result.Map("startup");
                show("Database startup",result.Yes("failed")?"Unavailable. Archive verification failed.":
                    startup.Count==0?"Check archive to test this release in memory.":
                    startup.Str("status")=="Failed"?"Failed during "+startup.Str("stage"):
                    startup.Str("sources")+" saved collectors    ·    "+startup.Str("recovery")+" pending recoveries");
                if(startup.Count>0) show("Scope","Isolated database only. Application runtimes and credentials are untested.");
                if(startup.ContainsKey("checkMs"))
                    show("Isolated check",(startup.Num("checkMs")/1000).ToString("0.##")+" s    ·    Decryption, database checks and file hash");
                if(n.Map("coverage").Count>0) {
                    var coverage=DetailPage(f,"Settings","Compared with the local database","Result");
                    foreach(var p in n.Map("coverage").OrderBy(p=>p.Value.ToString()=="Matches"))
                        coverage.Rows.Add(p.Key,p.Value);
                }
                var check=Command(f,"Check archive",22,463,143);
                Accent(check); check.BringToFront();
                if(!training) check.Click+=delegate { f.Close(); CheckArchive(row.id); };
                if(n.Map("preferences").Count>0) ArchiveRestorePage(f,n,extra.Map("limits").Get("revision"),check);
                else if(n.ContainsKey("preferences")) show("Preferences","All stored visualizer preferences match.");
                else if(startup.Str("status")=="Passed" && result.Num("revision")==0) show("Preferences","No saved visualizer settings in this archive.");
                var evidence=DetailPage(f,"Evidence");
                Fact(evidence,"Archive",row.id);
                Fact(evidence,"Directory",extra.Str("folder"));
                if(result.ContainsKey("fingerprint")) Fact(evidence,"Approval",result.Str("fingerprint"));
                if(result.ContainsKey("rotationComplete")) {
                    Fact(evidence,"Rotation",result.Yes("rotationComplete")?"Complete":"Incomplete");
                    foreach(string file in result.Items("replaced")) Fact(evidence,"Removed",file);
                }
                Fact(evidence,"SHA-256",result.Str("sha256"));
                Fact(evidence,"Tested with",startup.Str("release"));
                foreach(var p in result.Map("counts")) Fact(evidence,p.Key=="snapshot"?"Collectors":
                    p.Key=="control_changes"?"Change receipts":Sentence(p.Key),Val(p.Value));
            } else if(CompareWindows) {
                show("Machine",WindowsValue(n.Get("machine"),n.Str("key")));
                show("User",WindowsValue(n.Get("user"),n.Str("key")));
                show("New session",WindowsValue(n.Get("session"),n.Str("key"))+"    ·    "+When(n.Get("observedAt")));
                show("Collector",n.Str("collectorComparison","Unknown")+"    ·    Compared with a new Windows session");
                show("Inventory process",n.Str("probe")+"    ·    "+When(n.Get("probeAt")));
                if(n.Str("access")=="Remove empty") {
                    show("User override","The stored entry is empty. New sessions already omit it.");
                    action("Edit user",86,()=>OpenWindowsEnvironment(false));
                    if(n.Str("machine")=="Empty") action("Edit as admin",120,()=>OpenWindowsEnvironment(true));
                    action("Remove",80,()=>PreviewEmptyOverride(n));
                    var targets=visible.Where(r=>r.record.Str("access")=="Remove empty").Select(r=>r.record.Str("target")).ToArray();
                    if(targets.Length>1) action("Review "+targets.Length+" empty",140,()=>PreviewEmptyOverride(n,targets));
                } else if(IsWindowsPath(n)) action("Review PATH",135,ReviewPath);
                else if(n.Yes("typed")) {
                    foreach(var field in extra.Rows("rows").Where(r=>r.Str("adapter")=="windows" && r.Str("key")==n.Str("key"))) {
                        if(field.Str("scope")=="User") show("Source",field.Str("precedence"));
                        if(field.Str("access")=="Read only") continue;
                        action(field.Str("scope")+" setting",158,()=>OpenEntry(new Entry {record=field,id=field.Str("target")}));
                    }
                } else {
                    show("Coverage","Values are masked. A shared name alone cannot establish inheritance.");
                    if(NativeEnvironmentAction(n)!=null) {
                        if(n.Str("machine")=="Present" && n.Str("user")=="Present")
                            action("Edit user",106,()=>OpenWindowsEnvironment(false));
                        action(NativeEnvironmentAction(n),158,()=>OpenWindowsEnvironment(n));
                    }
                }
                action("Same key",92,()=>FilterVariables("="+n.Str("key")));
            } else if(page=="Settings" || page=="Environment") {
                bool env=page=="Environment";
                if(env) {
                    bool container=n.ContainsKey("uid");
                    if(n.ContainsKey("editGuidance")) show("Editing",n.Str("editGuidance"));
                    if(container) {
                        var declaration=n.Rows("declarations").FirstOrDefault(d=>d.Str("rank")=="Highest observed");
                        if(declaration!=null) show("Highest observed",VariableSource(declaration.Str("scope"))+"    ·    "+declaration.Str("path"));
                        var uses=extra.Rows("inputs").Where(link=>link.Str("uid")==n.Str("uid") && link.Str("rank")=="Highest observed").ToArray();
                        foreach(var link in uses.Where(link=>link.Str("key")==n.Str("key")))
                            show("Input",link.Str("input")+"    ·    "+link.Str("rule")+"\nProject .env    "+link.Str("candidate"));
                        if(n.Rows("declarations").Any(d=>d.Str("rank")=="Candidate")) {
                            var targets=uses.Where(link=>link.Str("input")==n.Str("key") && link.Str("key")!=n.Str("key"))
                                .Select(link=>link.Str("key")+"    ·    "+link.Str("rule")).ToArray();
                            if(targets.Length>0) show("Referenced by",String.Join("\n",targets));
                            if(!n.ContainsKey("inputs")) show("Project .env","Listed as a possible input. The deployment source is unverified.");
                        }
                    }
                    show(container?"At creation":"Observed",SettingValue(n,"observed"));
                    if(n.ContainsKey("mapStatus")) {
                        show("Deployment map",LimitValue(n.Str("key"),n.Get("mapped"))+"    ·    "+n.Str("mapStatus"));
                        show("File order",n.Str("fileChain"));
                        show("Map checked",When(n.Get("comparisonAt")));
                    }
                    if(!container || n.ContainsKey("declared"))
                        show(n.Str("source")=="environment"?"Compose":n.Str("source")=="env_file"?"Env file":"Declared",SettingValue(n,"declared"));
                    if(container) show("Image default",n.Str("imageDefault","Unavailable"));
                    if(n.ContainsKey("desired")) show(container?"Staged":"Desired",SettingValue(n,"desired"));
                    if(n.ContainsKey("inputs")) show("Interpolation","The actual input source is unverified.");
                    else if(n.Str("status")=="Masked" && !n.ContainsKey("mapStatus")) show("Comparison","Both values must be readable to compare them.");
                    if(container) {
                        if(n.Str("imageComparison")=="Matches image") show("Origin","A matching value can also be set explicitly.");
                        if(n.Str("imageComparison")=="Overrides image") show("Origin","The container overrides the image default.");
                        if(n.Map("gaps").Count>0) show("Missing evidence",Val(n.Get("gaps")));
                        if(n.Str("source")=="Saved stack") {
                            var stackOrigin=n.Map("stackOrigin");
                            string suppliedBy=stackOrigin.Str("source","Saved stack");
                            if(suppliedBy=="Profile") {
                                suppliedBy="Profile · "+stackOrigin.Str("profile");
                                if(stackOrigin.Yes("inherited")) suppliedBy+=" (inherited)";
                                if(stackOrigin.ContainsKey("available") && !stackOrigin.Yes("available")) suppliedBy+=" (removed)";
                            }
                            if(stackOrigin.ContainsKey("layer")) suppliedBy=stackOrigin.Str("layer")+"    ·    "+suppliedBy;
                            show("Deployed from",suppliedBy);
                        } else if(n.Items("declarations").Length==0) show("Source","No declaration found in the inspected files.");
                        if(n.Str("access")=="Draft") show("To apply",n.Yes("canRecreate")?
                            "Choose Edit file, then Preview deployment to replace this service.":"The stack owner must recreate the service.");
                    } else if(n.ContainsKey("path")) {
                        show("Value source",n.Str("effectiveSource"));
                        show("Precedence",n.Str("precedence"));
                        if(n.Str("source")=="Machine" && !extra.Yes("broker")) show("Administrator broker","Offline");
                    } else show("Coverage","Only the key name was collected.");
                } else {
                    if(n.Str("adapter")=="awac") {
                        if(n.Get("expected")!=null) show("Expected",SettingValue(n,"expected"));
                        show("Observed",SettingValue(n,"effective"));
                        if(n.ContainsKey("modelName")) show("Model",n.Str("modelName"));
                        if(n.Get("quantization")!=null) show("Reported quantization",n.Str("quantization"));
                        if(n.ContainsKey("identityMatches")) show("Model digest",n.Yes("identityMatches")?"Matches":"Mismatch");
                        show(n.Str("source"),When(n.Get("observedAt")));
                        if(n.ContainsKey("controllerAt")) show("AWAC telemetry",When(n.Get("controllerAt")));
                    } else if(n.Str("adapter")=="ollama") {
                        show("Docker at creation",SettingValue(n,"creation"));
                        if(n.ContainsKey("imageDefault")) show("Image default",SettingValue(n,"imageDefault")+"    ·    "+n.Str("imageComparison"));
                        show("Deployment map",SettingValue(n,"mapped"));
                        show("File order",n.Str("fileChain"));
                    } else if(n.ContainsKey("effective")) show("Effective",SettingValue(n,"effective"));
                    else if(!n.ContainsKey("stored")) show("Value","Unknown");
                    if(n.ContainsKey("stored") && (!n.ContainsKey("effective") || SettingValue(n,"effective")!=SettingValue(n,"stored")))
                        show(n.Str("status")=="Default"?"Default":"Stored",SettingValue(n,"stored"));
                    if(n.ContainsKey("desired") && SettingValue(n,"effective")!=SettingValue(n,"desired") &&
                        SettingValue(n,"stored")!=SettingValue(n,"desired")) show(n.Str("adapter")=="compose"?"Staged":"Desired",SettingValue(n,"desired"));
                    if(n.Get("basePolicy")!=null) show("Base file",PolicyName(n.Str("basePolicy")));
                    if(n.Str("adapter")=="watch") show("Windows service",n.Str("owner")+"    ·    "+n.Str("serviceState"));
                    if(n.Str("adapter")=="dns" && n.ContainsKey("checkedAt")) show("UDP and TCP",When(n.Get("checkedAt")));
                    if(n.Str("adapter")=="ram") {
                        show("RAM cap",RamCap(n.Get("limit")));
                        if(n.Str("status")=="Cap changed") show("Saved cap",RamCap(n.Map("stored").Get("limit")));
                        if(n.ContainsKey("consecutive")) show("Consecutive highs",n.Str("consecutive")+" of "+n.Map("stored").Str("required"));
                        if(n.ContainsKey("clearBelow")) show("Clears below",n.Str("clearBelow")+"%");
                    }
                    if(n.Str("adapter")=="latency" && n.Get("stored")!=null && n.Get("consecutive")!=null)
                        show("Consecutive highs",n.Str("consecutive")+" of "+n.Map("stored").Str("required"));
                    if(n.Str("adapter")!="awac" && n.Get("source")!=null)
                        show(n.Str("adapter")=="compose"?"Compose files":"Source",Val(n.Get("source")));
                    if(n.Str("runtimeSource")!="") show("Runtime API",n.Str("runtimeSource"));
                    if(n.Str("adapter")=="windows") show("Precedence",n.Str("precedence"));
                    foreach(var count in n.Map("retained")) show(HistoryLabel(count.Key),Convert.ToInt32(count.Value).ToString("N0")+" stored");
                    show("Effect",n.Str("impact"));
                    if(n.Get("min")!=null) show("Allowed range",n.Str("min")+" – "+n.Str("max")+(n.Str("key")=="historyThousands"?" thousand points":""));
                    if(n.Str("adapter")=="assistant") {
                        show("Choices",String.Join(", ",n.Items("choices").Select(v=>LimitValue(n.Str("key"),v))));
                        show("Model digest",n.Str("modelDigest"));
                    } else if(n.Str("adapter")=="restart") show("Choices",String.Join(", ",n.Items("choices").Cast<string>().Select(PolicyName)));
                    else if(n.ContainsKey("choices")) show("Choices",Val(n.Get("choices")));
                    if(n.ContainsKey("default") && !Object.Equals(n.Get("effective"),n.Get("default"))) show("Default",SettingValue(n,"default"));
                }
                if(env && n.ContainsKey("applicationOverride"))
                    show("PhotoPrism",n.Map("applicationOverride").Str("stored")+" px in options.yml    ·    Overrides Docker on load");
                if(n.ContainsKey("fileValue")) {
                    show("Saved file",SettingValue(n,"fileValue")+(n.Yes("fileDiffers")?"    ·    Differs from Docker":""));
                    action("Edit file",99,()=>EditSavedVariable(n));
                }
                if(n.ContainsKey("trackingStatus")) {
                    show("Tracked",LimitValue(n.Str("key"),n.Str("tracked","—")));
                    show("Service baseline",n.Str("trackingStatus"));
                }
                if(!env && n.ContainsKey("connectionAction")) {
                    show("Local access",n.Str("connectionState")+"    ·    "+AppName(n.Str("owner")));
                    action(n.Str("connectionAction"),130,()=>OpenEntry(row,true));
                }
                if(env && IsWindowsPath(n)) action("Review PATH",135,ReviewPath);
                else if(env && NativeEnvironmentAction(n)!=null) action(NativeEnvironmentAction(n),158,()=>OpenWindowsEnvironment(n));
                else if(env && n.Yes("aioConsole")) action("AIO console",135,OpenAioConsole);
                else if(env && HasVariableSources(n)) action("Source files",135,()=>ShowEnvironmentSources(n.Str("uid")));
                else if(n.Str("adapter")=="deploy") action("Edit service",133,()=>OpenEntry(row));
                else if(n.Str("access","Read only")!="Read only" && extra.Map("editors").Map(n.Str("target")).Count>0)
                    action(n.Str("adapter")=="ollama"?"Compare":n.Yes("trackingOnly")?"Review values":n.Str("access")=="Draft"?"Edit draft":"Open setting",n.ContainsKey("fileValue")?103:135,()=>OpenEntry(row));
                if(env) {
                    if(n.Yes("configurationAvailable"))
                        action("Configuration",136,()=>Navigate("Settings",ownerId:n.Str("uid")));
                    action("Same key",100,()=>FilterVariables("="+n.Str("key")));
                    if(variableOwner=="") action("Same owner",116,()=>FilterVariables("",ownerId:n.Str("uid","windows")));
                } else if(n.Str("adapter")=="windows" || n.Str("adapter")=="compose" || n.Str("adapter")=="ollama")
                    action("Find consumers",161,()=>Navigate("Environment","="+n.Str("key")));
                if(n.ContainsKey("blockingTarget"))
                    action("Blocking receipt",154,()=>Navigate("History",ownerId:n.Str("blockingTarget")));
                if(n.Str("adapter")=="awac") {
                    if(IsRpPolicy(n)) action("Edit RP limits",133,EditRpPolicy);
                    action("Model profile",140,ModelProfile);
                    if(n.ContainsKey("modelDigest")) action("Model",96,()=>Navigate("Inventory",selectId:"model:"+n.Str("modelName")));
                    action("Controller",120,()=>Navigate("Inventory",selectId:"controller:AWAC"));
                    if(extra.Rows("rows").Any(r=>r.Str("adapter")=="assistant"))
                        action("Local AI",105,()=>Navigate("Settings",ownerId:"assistant"));
                } else if(n.Str("target")!="") action("History",100,()=>Navigate("History",ownerId:n.Str("target")));
                if(n.Items("declarations").Length>0) {
                    var files=DetailPage(f,"Declarations","File","Priority","Value");
                    files.Columns[0].FillWeight=210;
                    files.BaseFile=index=>Convert.ToString(files.Rows[index].Cells[0].Value);
                    foreach(var d in n.Rows("declarations"))
                        files.Rows.Add(d.Str("path"),d.Str("rank")+"\n"+VariableSource(d.Str("scope")),Declaration(d));
                    if(env) VariableUsage(f,n);
                }
                var origin=DetailPage(f,"Source");
                Fact(origin,"Key",n.Str("key")); Fact(origin,"Owner",n.Str("owner"));
                if(n.Str("adapter")=="ollama" || n.ContainsKey("mapStatus")) {
                    Fact(origin,"Docker value",n.Str(env?"observed":"creation"));
                    Fact(origin,"Map value",n.Str("mapped"));
                    Fact(origin,"Map file",n.Map("mappedFile").Str("name"));
                }
                Fact(origin,"Target",n.Str("target")); Fact(origin,"Read",When(n.Get("observedAt")));
                if(!env) foreach(string key in new[]{"stored","effective","desired","default"})
                    if(n.ContainsKey(key)) Fact(origin,Sentence(key),n.Str("adapter")=="ram" || n.Str("adapter")=="latency" || n.Str("adapter")=="awac"?SettingValue(n,key):Val(n.Get(key)));
                if(n.Str("adapter")=="awac") Fact(origin,"Model digest",n.Str("modelDigest"));
                if(n.Get("source")!=null) Fact(origin,"Source",env?VariableSource(n.Str("source")):Val(n.Get("source")));
                Fact(origin,"Runtime",n.Str("runtimeSource")); Fact(origin,"Registry",n.Str("path"));
                if(n.Str("adapter")=="windows") Fact(origin,"Purpose",n.Str("label"));
                foreach(string key in new[]{"machine","user","process","precedence"})
                    if(n.ContainsKey(key)) Fact(origin,key=="process"?"Collector process":Sentence(key),Val(n.Get(key)));
                if(n.ContainsKey("lastApplied")) Fact(origin,n.Str("adapter")=="ram"?"Last measured":"Last applied",SettingValue(n,"lastApplied")+"    ·    "+When(n.Get("appliedAt")));
                if(n.ContainsKey("uid") && env) {
                    Fact(origin,"File priority","Compose environment overrides env files. Both take priority over image defaults.");
                    string image=extra.Map("imageIds").Str(n.Str("uid"));
                    if(image.Length==71) {
                        Fact(origin,"Short image ID",image.Substring(7,12));
                        origin.Rows[origin.Rows.Count-1].Cells[1].ToolTipText=image;
                    }
                }
            } else {
                if(component && Board=="Service reliability") ReliabilityDetails(f,id,show);
                else if(component && (Board=="" || Board=="Storage and backups" || Board=="Scripts" || kind=="coordinator")) ComponentSummary(summary,id,node);
                else {
                    for(int i=1;i<row.cells.Length;i++) {
                        string key=grid.Columns[i].Name;
                        if(component && (key=="Kind" || key=="Observed" || key=="Source" || (key=="State" && row.cells[i]==state))) continue;
                        if(row.cells[i]!="Focus") show(key,row.cells[i]);
                    }
                }
                if(Board=="Scheduled tasks" && n.ContainsKey("resultHint")) {
                    show("Result code",n.Str("lastResult"));
                    show("What to check",n.Str("resultHint"));
                }
                if(Board=="WUD updates" && kind=="update") {
                    if(n.ContainsKey("modified")) show("Report time",When(n.Get("modified")));
                    var match=UpdateMatch(id);
                    if(match!=null) {
                        show("Docker start",DateLabel(nodes.Map(match.Str("b")).Str("started"),true));
                        if(match.Yes("startedAfterReport")) show("Timing","Started after the WUD report. Check the running image before acting.");
                        show("Match","Matched by name only. Verify the running image before updating.");
                    }
                }
                if(Board=="Collectors") {
                    if(n.ContainsKey("failureUpdates") && Fresh("Events")) {
                        show("Task failures",n.Str("failureUpdates")=="Subscribed"?"Windows notifications and routine scans":"Routine scans only");
                        var failure=n.Map("failureRead");
                        if(failure.Count>0) show("Last failure read",When(failure.Get("at"))+"    ·    "+
                            failure.Str("delayMs")+" ms from event to collection");
                    }
                    if(n.Get("taskRead")!=null) show("Task definitions",n.Str("taskRead")=="Rechecked"?
                        "Fingerprints matched. Windows refreshed run details.":"Full read from Windows");
                    if(CollectorTime(n,"cpuMs")!="—")
                        show("Check CPU","Worker and direct child CPU time across cores. This can exceed run time.");
                    show("CPU chart","Backend and direct scan commands as a share of host CPU between scans.");
                    show("RAM chart","Backend working set at each scan. Dashboard and external services are excluded.");
                    var timings=snapshot.Map("apiTimings");
                    if(!training && !disconnected && timings.Count>0) {
                        show("Local API",When(timings.Get("observed"))+"    ·    Last 15 min, up to 1,024 requests. Server time until response headers.");
                        foreach(string key in new[]{"read","post","unchanged"}) {
                            var metric=timings.Map(key);
                            if(metric.Count==0) continue;
                            show(key=="read"?"GET reads":key=="post"?"POST requests":"Unchanged polls",
                                metric.Str("samples")+" requests    ·    "+metric.Str("errors")+" errors    ·    "+
                                (metric.Get("p95Ms")!=null?"P95 "+metric.Str("p95Ms")+" ms    ·    ":"")+"Peak "+metric.Str("peakMs")+" ms");
                        }
                    }
                }
                if(page=="Media apps") {
                    if(n.ContainsKey("connection")) {
                        show("Access",ConnectionAccess(n));
                        var link=n.Map("connection");
                        if(link.ContainsKey("deadline")) {
                            show("Credential",(link.Yes("containerKey")?"Container reference":"Windows protected key")+"    ·    v"+link.Str("version"));
                            show("Local expiry",link.Yes("noExpiry")?"No expiry":ArchiveTime(link.Get("deadline")));
                            if(link.ContainsKey("linkedAt")) show("Linked",ArchiveTime(link.Get("linkedAt")));
                            if(link.Num("changedAt")>link.Num("linkedAt")) show("Lifetime changed",ArchiveTime(link.Get("changedAt")));
                        }
                        if(n.ContainsKey("observed")) show("Values", (n.ContainsKey("stored")?"Stored configuration":"Public settings")+"    ·    "+When(n.Get("observed")));
                        if(!n.Yes("unavailable") || n.Map("connection").ContainsKey("deadline"))
                            action(ConnectionAction(n),130,()=>Connection(n));
                    }
                    foreach(var p in n.Map(n.Get("stored")!=null?"stored":"values")) show(LabelFor(p.Key),LimitValue(p.Key,p.Value));
                    if(n.Yes("unverified")) show("Connection","API identity or connection unverified.");
                }
                if(page=="History") {
                    if(n.Num("batchSize")>1) show("Group",n.Str("batchSize")+" changes    ·    Restoration covers the whole group.");
                    if(n.Yes("recover")) action("Review recovery",162,()=>PreviewRestore(n));
                    else if(n.Str("restore")!="") action("Preview restore",162,()=>PreviewRestore(n));
                    if(variableOwner=="" && n.Str("targetKey")!="")
                        action("Target history",146,()=>Navigate("History",ownerId:n.Str("targetKey"),selectId:row.id));
                    bool tracking=n.Map("tracking").Count>0;
                    var diff=DetailPage(f,tracking?"Tracking":"Changes","Setting","Before","After");
                    var before=n.Map("before"); var after=n.Map("after");
                    if(n.Str("target")=="policy/updates") {
                        foreach(string key in before.Keys) diff.Rows.Add(key,before.Str(key),after.Str(key));
                    } else if(tracking) TrackingDiff(diff,n);
                    else if(n.Str("target")=="user/PATH") {
                        if(n.ContainsKey("moveFrom")) diff.Rows.Add("User position",n.Str("moveFrom"),n.Str("moveTo"));
                        else diff.Rows.Add("User PATH entries",before.Str("count"),after.Str("count"));
                        if(n.ContainsKey("folderPosition")) {
                            bool restoring=before.Num("count")<after.Num("count");
                            diff.Rows.Add("User entry "+n.Str("folderPosition"),restoring?"Absent":"Local folder",restoring?"Local folder":"Removed");
                        }
                        if(n.ContainsKey("missingPosition")) {
                            bool restore=before.Num("count")<after.Num("count");
                            diff.Rows.Add("User entry "+n.Str("missingPosition"),restore?"Absent":"Missing folder",restore?"Missing folder":"Removed");
                            int copies=(int)Math.Abs(before.Num("count")-after.Num("count"))-1;
                            if(copies>0) diff.Rows.Add("Duplicate entries",restore?0:copies,restore?copies:0);
                        }
                    } else if(n.Str("target").StartsWith("latency/")) {
                        diff.Rows.Add("Latency alert",LatencyRule(n.Get("before")),LatencyRule(n.Get("after")));
                    } else if(n.Str("target").StartsWith("ram/")) {
                        diff.Rows.Add("RAM alert",RamRule(n.Get("before")),RamRule(n.Get("after")));
                        diff.Rows.Add("Bound RAM cap",RamCap(before.Get("limit")),RamCap(after.Get("limit")));
                    } else foreach(string key in before.Keys.Union(after.Keys))
                        if(!Object.Equals(before.Get(key),after.Get(key))) diff.Rows.Add(LabelFor(key),LimitValue(key,before.Get(key)),LimitValue(key,after.Get(key)));
                    if(diff.Rows.Count==0) diff.Rows.Add("Value",Val(n.Get("before")),Val(n.Get("after")));
                    var receipt=DetailPage(f,"Approval");
                    Fact(receipt,"Target",n.Str("targetKey",n.Str("target")));
                    Fact(receipt,"Fingerprint",n.Str("fingerprint"));
                    if(n.Str("target")=="policy/updates") Fact(receipt,"Setup fingerprint",n.Str("approval"));
                    Fact(receipt,"Archive",n.Map("archive").Str("name"));
                    Fact(receipt,"Recovery folder",n.Map("archive").Str("folder"));
                    Fact(receipt,"SHA-256",n.Map("archive").Str("sha256"));
                }
            }
            if(component) {
                if((kind=="execution" || kind=="task") &&
                   String.Equals(node.Str("name"),@"\HomeLab\Applications\AWAC\MaintainWhisperSubsMonitoring",StringComparison.OrdinalIgnoreCase))
                    SyncCheckPage(f);
                if(kind=="coordinator" && (!incident || CurrentIncident(n))) CoordinatorDetails(f,node,show,action);
                if(!disconnected && source=="Windows" && Fresh(source) && (kind=="host" || kind=="gpuEngine" || node.ContainsKey("activeEngine")))
                {
                    ResourceOwners(f,node);
                    if(kind=="host") ResourceOwners(f,node,true);
                    if(kind=="host" && Fresh("Network")) SocketOwners(f);
                }
                var sockets=node.Map(kind=="service"?"processSockets":"sockets");
                if(sockets.Count>0 && Fresh("Windows") && Fresh("Network")) {
                    var traffic=DetailPage(f,"Sockets");
                    Fact(traffic,"Observed",When(sockets.Get("observed")));
                    if(kind=="service") Fact(traffic,"Scope","All sockets in process "+node.Str("pid")+". Other services may share this process.");
                    Fact(traffic,"TCP",sockets.Str("Established","0")+" established    ·    "+sockets.Str("loopback","0")+" over loopback");
                    if(sockets.ContainsKey("hostedServices")) Fact(traffic,"Hosted services",sockets.Str("hostedServices")+" in this process");
                    if(sockets.ContainsKey("interfaces")) {
                        Fact(traffic,"Peer addresses",sockets.Str("hostAddress","0")+" on this host    ·    "+sockets.Str("linkLocal","0")+" link-local    ·    "+
                            sockets.Str("globalAddress","0")+" global    ·    "+sockets.Str("otherAddress","0")+" other");
                        foreach(var binding in sockets.Rows("interfaces"))
                            Fact(traffic,binding.Str("name"),binding.Str("established")+" established on this local address");
                    }
                    Fact(traffic,"Handshake",sockets.Str("SynSent","0")+" SYN sent    ·    "+sockets.Str("SynReceived","0")+" SYN received");
                    Fact(traffic,"Close wait",sockets.Str("CloseWait","0"));
                    Fact(traffic,"Bindings",sockets.Str("Listen","0")+(sockets.Num("Listen")==1?" TCP listener":" TCP listeners")+
                        "    ·    "+sockets.Str("UDP","0")+(sockets.Num("UDP")==1?" UDP binding":" UDP bindings"));
                    Fact(traffic,"Local peers",kind=="service"?"Inspect the hosting process for matched peers.":
                        "See Connections for matching local endpoints. Client direction and request contents are unknown.");
                }
                var links=(from s in Sources from e in ((Obj)s.Value).Rows("edges")
                           where e.Str("a")==id || e.Str("b")==id && e.Str("relation")!="TCP peer"
                           let other=e.Str("a")==id?e.Str("b"):e.Str("a")
                           where nodes.ContainsKey(other)
                           orderby e.Str("relation"),nodes.Map(other).Str("name")
                           select new {other,relation=e.Str("relation")=="TCP peer"?"↔  TCP peer ("+e.Str("connections")+")":
                               (e.Str("a")==id?"→  ":"←  ")+Sentence(e.Str("relation")),source=s.Key,edge=e}).ToArray();
                if(links.Length>0) {
                    var connections=DetailPage(f,"Connections ("+links.Length+")","Component","Relationship","Source","Evidence");
                    connections.Columns[0].FillWeight=155; connections.Columns[2].FillWeight=72;
                    foreach(var link in links) {
                        string label=ComponentName(nodes.Map(link.other));
                        var collector=Sources.Map(link.source);
                        string level=collector.Map("edgeEvidence").Str(link.edge.Str("relation"),"unknown");
                        string basis=level=="correlated"?"Inferred":Sentence(level);
                        int i=connections.Rows.Add(label,link.relation,link.source,CurrentLink(link.source,link.edge)?basis:basis+" · Stale");
                        connections.Rows[i].Cells[3].ToolTipText=collector.Str("method","Unknown")+" · "+When(collector.Get("observed"))+
                            (level=="correlated"?"\nMatched across records. Runtime use is unverified.":"");
                        connections.Rows[i].Tag=link.other;
                    }
                    if(training) connections.CellEnter+=delegate(object sender,DataGridViewCellEventArgs e) {
                        if(lessonStep!=2 || e.RowIndex<0) return;
                        switch((string)connections.Rows[e.RowIndex].Tag) {
                            case "container:proxy": tourHint.Text="The proxy may lose its upstream during a restart. This link is inferred. Check the proxy configuration to confirm it."; break;
                            case "container:worker": tourHint.Text="The worker depends on Cedar API. Check for active jobs before restarting the API."; break;
                            case "container:cache": case "container:db":
                                tourHint.Text="The arrow points away from Cedar API. The API uses this service. Restarting the API leaves the service running."; break;
                        }
                    };
                    if(!training) connections.CellDoubleClick+=delegate(object sender,DataGridViewCellEventArgs e) {
                        if(e.RowIndex<0) return;
                        string target=(string)connections.Rows[e.RowIndex].Tag;
                        f.Close(); FocusMap(target);
                    };
                    if(summary.RowCount==0) {
                        foreach(var group in links.GroupBy(l=>l.relation).OrderByDescending(g=>g.Count()).Take(3))
                            show(group.Key,group.Count()==1?ComponentName(nodes.Map(group.First().other)):group.Count()+" components");
                    }
                }
                if((!incident || n.Str("source")=="Forecast") && !disconnected && Fresh(source) && (kind=="disk" || kind=="host" || kind=="container" || kind=="vhdx"))
                    ForecastPage(f,id);
                if(kind!="task" && kind!="execution") ComponentActivity(f,id);
                if(kind=="host" && Sources.Map("Windows").Map("nodes").ContainsKey(id))
                    action("Processes",102,()=>Navigate("Inventory",view:new Obj{{"name","Processes"},{"kind","process"},{"provider","Windows"}}));
                if(kind=="disk" && !incident && !training && !disconnected && Fresh("Windows"))
                    action("Duplicates…",134,()=>FindDuplicates(node.Str("name")));
                if(kind=="drive" && (node.Yes("physical") || node.Yes("ssd")) && !incident && !training && !disconnected && Fresh("Windows")) {
                    var read=Command(f,"Read SMART…",left,463,139);
                    left+=149; read.BringToFront();
                    read.AccessibleDescription="Request administrator access for one Windows drive reliability check.";
                    var rowIndex=summary.Rows.Add("Drive reliability","Read SMART requests one administrator check.");
                    read.Click+=async delegate {
                        read.Enabled=false;
                        f.Controls.OfType<Button>().First(b=>b.Tag==summary).PerformClick();
                        string result;
                        using(var progress=new BusyLine(f,"Reading Windows drive reliability counters…",D(60)))
                            result=await ReadDriveWear(id);
                        if(f.IsDisposed) return;
                        summary.Rows[rowIndex].Cells[1].Value=result;
                        summary.AutoResizeRow(rowIndex,DataGridViewAutoSizeRowMode.AllCellsExceptHeader);
                        summary.CurrentCell=summary.Rows[rowIndex].Cells[1];
                        read.Enabled=true;
                    };
                }
                if(kind=="container" && page!="Containers") action("Charts",80,()=>Navigate("Containers",selectId:id));
                if(kind=="wsl" && !incident) {
                    action("WSL settings",136,()=>Navigate("Settings",ownerId:"wsl"));
                    if(node.Num("version")==2 && node.Str("state")=="Running") action("Guest checks",134,()=>Navigate("Verification",selectId:id));
                }
                if(kind=="dns" && !incident && node.Num("ttl")<=Int32.MaxValue) action("Review TTL",118,()=>{
                    using(var sheet=DnsTtlSheet(id,node)) sheet.ShowDialog(this);
                });
                if(page=="Containers" || page=="Monitors" || kind=="dns" || kind=="proxy" && node.Yes("tls"))
                    action("Checks",89,()=>Navigate("Verification",filter:node.Str("name"),selectId:id));
                if(!incident && !training && !disconnected && left<=445) {
                    if(kind=="proxy" && Fresh("Proxy")) action("Edit route",126,()=>ManageEndpoint(id,node));
                    if(kind=="monitor" && Fresh("Kuma") && new[]{"http","ping","port"}.Contains(node.Str("check")))
                        action("Edit monitor",134,()=>ManageEndpoint(id,node));
                }
                if(kind=="monitor" && page!="Monitors") action("Latency",95,()=>Navigate("Monitors",selectId:id));
                if(kind=="monitor" && node.Str("check")=="push" && Fresh("Kuma") && (!incident || CurrentIncident(n))) {
                    string linked=node.Str("pushTarget");
                    if(nodes.ContainsKey(linked) && Fresh(owners.Str(linked))) {
                        var resource=nodes.Map(linked);
                        string type=resource.Str("kind");
                        show("Collector checks",ComponentName(resource));
                        if(type=="task") {
                            show("Last task result",SchedulerResult(resource,true));
                            if(resource.ContainsKey("cleanupCheck")) CleanupCheck(summary,resource.Map("cleanupCheck"));
                        }
                        action(Sentence(type),102,()=>{
                            if(type=="task" || type=="disk") {
                                board.SelectedItem=type=="task"?"Scheduled tasks":"Storage and backups";
                                Navigate("Operations",selectId:linked);
                            } else Navigate(type=="container"?"Containers":"Inventory",selectId:linked);
                        });
                        if(type=="task" && snapshot.Map("taskAges").ContainsKey(id))
                            show("Maximum age",LimitValue("maxAgeMinutes",snapshot.Map("taskAges").Map(id).Map("values").Get("maxAgeMinutes")));
                    } else if(node.ContainsKey("pushExecution") && nodes.ContainsKey(node.Str("pushExecution")) && Fresh("Events")) {
                        string execution=node.Str("pushExecution");
                        var history=nodes.Map(execution);
                        show("Collector","Task definition unavailable. A matching name appears in scheduler history.");
                        show("Last event",When(history.Get("lastEvent"))+"    ·    "+history.Str("state"));
                        action("Task history",122,()=>{
                            board.SelectedItem="Task verification";
                            Navigate("Operations",selectId:execution);
                        });
                    } else if(node.ContainsKey("mapping")) show("Collector",node.Str("mapping"));
                }
                if(kind=="service" && (node.Str("name")=="JellyfinServer" || node.Str("name")=="Everything" || node.Str("name")=="WSearch") && Fresh("Windows") && left<=440 &&
                    (node.Str("state")=="Running" || node.Str("state")=="Stopped")) {
                    bool running=node.Str("state")=="Running";
                    action(running?"Restart…":"Start…",108,()=>ManageService(node.Str("name"),running));
                }
                if(kind=="service" && !incident) action("Trace impact",136,()=>Impact(id));
                if(kind=="service" && !incident && Fresh("Windows")) action(Watched(id)?"Unwatch":"Watch",106,()=>PreviewServiceWatch(id));
                if(!incident && (kind=="model" || id=="controller:AWAC"))
                    action("Placement",116,()=>Navigate("Settings",ownerId:"awac"));
                if(kind=="container") {
                    if(incident && !disconnected && left<=510) action("Logs",68,()=>ContainerLogs(id,node));
                    if(!incident && (node.ContainsKey("powerActions") || node.ContainsKey("restartTarget")) && Fresh("Docker")) {
                        var button=Command(f,"Manage ▾",left,463,110); button.BringToFront(); left+=120;
                        button.Click+=delegate { ContainerMenu(id,node,f).Show(button,new Point(0,button.Height)); };
                    } else if(!incident && node.ContainsKey("stack")) action("Manage",95,()=>ManageStack(id,node));
                    else if(!incident) action(PageName("Settings"),132,()=>Navigate("Settings",ownerId:id));
                    action("Environment",124,()=>Navigate("Environment",ownerId:id));
                }
                action("Topology",96,()=>FocusMap(id));
                action("AI brief",82,()=>ComponentBrief(id));
            }
            if(component || page=="Operations") {
                var evidence=DetailPage(f,"Evidence");
                var data=component?node:n;
                Action<string,string> add=(key,value)=>Fact(evidence,key,value);
                if(Board=="Collectors") add("Collector",name);
                else add("Exact name",data.Str("name"));
                if(component) add("Observed",When(Sources.Map(source).Get("observed")));
                foreach(string key in new[]{"image","address","port","protocol","mapping","restartPolicy","oomKilled","privileged","path","publisher","description"})
                    if(data.Get(key)!=null) add(LabelFor(key),key=="restartPolicy"?PolicyName(data.Str(key)):Val(data.Get(key)));
                if(kind=="container" && Fresh("Stats")) {
                    var sample=Stats.Map("samples").Map(id);
                    add("Processes",sample.Str("pids"));
                    add("Network RX / TX",Units(sample.Str("network")));
                    add("Block read / write",Units(sample.Str("io")));
                }
                if(page=="Operations" || incident || kind=="execution" || kind=="task" || kind=="script" ||
                    kind=="controller" || kind=="model" || kind=="certificate") OperationDetail(f,add,data);
                if(evidence.RowCount==0) add("Source",Board);
            }
            if(component && !training) NotePage(f,id,ComponentName(node));
            if(summary.RowCount==0) show("Details","No additional fields were reported.");
            if(openTab!=null) f.Shown+=delegate {
                var tab=f.Controls.OfType<Button>().FirstOrDefault(b=>b.Tag is Table && b.Text==openTab);
                if(tab==null && openTab=="Timeline") tab=f.Controls.OfType<Button>().FirstOrDefault(b=>b.Tag is Table && b.Text=="Evidence");
                if(tab!=null) { tab.PerformClick(); ((Table)tab.Tag).Focus(); }
            };
            return f;
        } catch { f.Dispose(); throw; }
    }
}
