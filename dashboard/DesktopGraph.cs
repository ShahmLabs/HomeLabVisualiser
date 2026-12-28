using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;
using Obj = System.Collections.Generic.Dictionary<string,object>;

partial class Dashboard {
    Task<Obj> GraphRequest(string root,string scenario,string format=null,string[] selected=null,bool anonymous=true) {
        var graph=nodes.ToDictionary(p=>p.Key,p=>{
            var n=(Obj)p.Value;
            return new {name=anonymous?"":ComponentName(n),kind=n.Str("kind"),state=disconnected?"Stale":State(p.Key),
                serviceCoverage=n.Str("serviceCoverage"),health=n.Str("health"),
                source=!Fresh(owners.Str(p.Key)) || Sources.Map(owners.Str(p.Key)).Yes("reused")};
        });
        var edges=Sources.SelectMany(p=>((Obj)p.Value).Rows("edges").Select(e=>new {
            a=e.Str("a"),b=e.Str("b"),relation=e.Str("relation"),condition=e.Str("condition"),
            collector=p.Key,observed=((Obj)p.Value).Get("observed"),source=!CurrentLink(p.Key,e),
            evidence=((Obj)p.Value).Map("edgeEvidence").Str(e.Str("relation"),"unknown")
        })).ToArray();
        return RunLocalModule(new {root,scenario,format,anonymous,selected,nodes=graph,edges});
    }
    static Task<Obj> RunLocalModule(object request) {
        return Task.Run(delegate {
            var input=Encoding.UTF8.GetBytes(Json.Encode(request));
            var start=new ProcessStartInfo(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),"nodejs","node.exe"),
                "topology.mjs --desktop") {WorkingDirectory=Folder,UseShellExecute=false,CreateNoWindow=true,
                RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true,StandardOutputEncoding=Encoding.UTF8};
            start.EnvironmentVariables.Remove("NODE_OPTIONS");
            using(var p=Process.Start(start)) {
                var output=p.StandardOutput.ReadToEndAsync();
                p.StandardError.ReadToEndAsync();
                var stream=p.StandardInput.BaseStream;
                var writer=stream.WriteAsync(input,0,input.Length);
                if(!writer.Wait(5000)) { p.Kill(); throw new TimeoutException(); }
                stream.Close();
                if(!p.WaitForExit(10000)) { p.Kill(); throw new TimeoutException(); }
                if(p.ExitCode!=0) throw new InvalidDataException();
                return Json.Parse(output.Result);
            }
        });
    }
    Table ReviewTable(string name) {
        var table=new Table { ReadOnly=true,AllowUserToAddRows=false,AllowUserToDeleteRows=false,AllowUserToResizeRows=false,
            MultiSelect=false,RowHeadersVisible=false,SelectionMode=DataGridViewSelectionMode.FullRowSelect,
            AccessibleName=name,BorderStyle=BorderStyle.None,BackgroundColor=Surface,GridColor=Line,
            CellBorderStyle=DataGridViewCellBorderStyle.SingleHorizontal,ColumnHeadersBorderStyle=DataGridViewHeaderBorderStyle.None,
            EnableHeadersVisualStyles=false,ColumnHeadersHeight=D(31),DefaultCellStyle=grid.DefaultCellStyle.Clone(),
            ColumnHeadersDefaultCellStyle=grid.ColumnHeadersDefaultCellStyle.Clone(),AutoSizeColumnsMode=DataGridViewAutoSizeColumnsMode.Fill };
        table.RowTemplate.Height=D(29);
        return table;
    }
    void Impact(string id) {
        using(var f=ImpactSheet(id)) f.ShowDialog(this);
    }
    Form ImpactSheet(string id) {
        var f=Sheet("Dependency impact · "+ComponentName(nodes.Map(id)),548,topic:"Dependencies");
        f.ClientSize=new Size(D(808),D(548));
        var mode=new ComboBox {DropDownStyle=ComboBoxStyle.DropDownList,AccessibleName="Scenario"};
        mode.Items.AddRange(new[]{"Loss of service","Degraded service"}); mode.SelectedIndex=0;
        mode.SetBounds(D(18),D(20),D(181),D(30));
        var summary=Caption("",Strong,Ink);
        summary.SetBounds(D(213),D(10),D(395),D(45));
        var filter=new ComboBox {DropDownStyle=ComboBoxStyle.DropDownList,AccessibleName="Dependent type",Enabled=false};
        filter.SetBounds(D(612),D(20),D(178),D(30));
        var paths=ReviewTable("Potential dependents");
        paths.SetBounds(D(18),D(62),D(772),D(229));
        foreach(string label in new[]{"Component","Kind","Hops","Impact","Restore step"}) paths.Columns.Add(label,label);
        paths.Columns[0].FillWeight=234; paths.Columns[2].FillWeight=63; paths.Columns[3].FillWeight=123;
        var detail=new RichTextBox { ReadOnly=true,BorderStyle=BorderStyle.None,BackColor=Paper,ForeColor=Ink,
            DetectUrls=false,AccessibleName="Dependency path" };
        detail.SetBounds(D(18),D(301),D(772),D(130));
        var note=Caption("",Small,Hint);
        note.SetBounds(D(18),D(437),D(772),D(43));
        var focus=Command(f,"Focus on map",18,493,140); Accent(focus);
        var close=Command(f,"Close",678,493,112); close.DialogResult=DialogResult.Cancel; f.CancelButton=close;
        f.Controls.AddRange(new Control[]{mode,summary,paths,detail,note,filter});
        var inventory=nodes;
        Obj steps=new Obj();
        Obj[] records=new Obj[0];
        string[] kinds=new string[0];
        Action show=delegate {
            var row=paths.CurrentRow;
            focus.Enabled=row!=null && row.Tag!=null;
            if(!focus.Enabled) { detail.Clear(); return; }
            string current=(string)row.Tag;
            var text=new StringBuilder();
            while(steps.ContainsKey(current)) {
                var hop=steps.Map(current);
                string parent=hop.Str("parent");
                text.AppendLine(ComponentName(inventory.Map(current))+"  →  "+hop.Str("relation")+"  →  "+ComponentName(inventory.Map(parent)))
                    .AppendLine(hop.Str("collector")+"   ·   "+Sentence(hop.Str("evidence"))+"   ·   "+When(hop.Get("observed")));
                if(hop.Str("condition")!="") text.AppendLine(hop.Str("condition"));
                if(hop.Str("reason")!="") text.AppendLine(hop.Str("reason"));
                foreach(string other in hop.Items("alternatives")) text.AppendLine("Possible alternative    "+ComponentName(inventory.Map(other)));
                text.AppendLine(); current=parent;
            }
            detail.Text=text.ToString(); detail.Select(0,0); detail.ScrollToCaret();
        };
        paths.SelectionChanged+=delegate { show(); };
        Action populate=delegate {
            paths.Rows.Clear();
            string kind=filter.SelectedIndex>0?kinds[filter.SelectedIndex-1]:"";
            bool services=kind=="service" || kind=="" && kinds.Length==1 && kinds[0]=="service";
            paths.Columns[1].HeaderText=services?"State":"Kind";
            paths.Columns[4].Visible=records.Any(r=>r.Get("step")!=null);
            foreach(var hop in records) {
                string uid=hop.Str("id");
                var node=inventory.Map(uid);
                if(kind!="" && kind!=node.Str("kind")) continue;
                int i=paths.Rows.Add(ComponentName(node),services?Sentence(node.Str("state")):KindName(node.Str("kind")),(int)hop.Num("depth"),
                    hop.Yes("conditional")?"Conditional":"Dependent",hop.Get("step"));
                paths.Rows[i].Tag=uid;
            }
            show();
        };
        filter.SelectionChangeCommitted+=delegate { populate(); };
        focus.Click+=delegate {
            string target=(string)paths.CurrentRow.Tag;
            f.Close(); FocusMap(target);
        };
        EventHandler load=async delegate {
            string selected=filter.SelectedIndex>0?kinds[filter.SelectedIndex-1]:"";
            mode.Enabled=focus.Enabled=filter.Enabled=false; paths.Rows.Clear(); steps.Clear();
            summary.Text="Tracing current relationships…"; note.Text="";
            if(disconnected || !nodes.ContainsKey(id) || !Fresh(owners.Str(id)) || Sources.Map(owners.Str(id)).Yes("reused")) {
                summary.Text="Current evidence unavailable. Refresh the map."; return;
            }
            inventory=nodes;
            try {
                var data=await GraphRequest(id,mode.SelectedIndex==0?"loss":"degradation");
                if(!f.Visible) return;
                bool cycle=data.Items("blocked").Length>0;
                records=data.Rows("rows").ToArray();
                foreach(var hop in records) steps[hop.Str("id")]=hop;
                var counts=records.GroupBy(r=>inventory.Map(r.Str("id")).Str("kind")).OrderBy(g=>KindName(g.Key)).ToArray();
                kinds=counts.Select(g=>g.Key).ToArray();
                filter.Items.Clear();
                filter.Items.Add("All types ("+records.Length+")");
                foreach(var group in counts) filter.Items.Add(KindName(group.Key)+" ("+group.Count()+")");
                filter.SelectedIndex=Array.IndexOf(kinds,selected)+1;
                filter.Enabled=counts.Length>1;
                summary.Text=data.Str("direct")+" direct   ·   "+(records.Length-data.Num("direct"))+" indirect   ·   "+
                    (data.Num("incompleteServices")>0?"Partial coverage":data.Str("unknown")+" excluded")+"   ·   "+DateTime.Now.ToString("HH:mm:ss");
                note.ForeColor=cycle || data.Num("unknown")>0 || data.Num("incompleteServices")>0?Amber:Hint;
                note.Text=cycle?"Cycle detected. Restore order withheld. Check dependencies and owners.":
                    data.Num("unknown")>0?"Missing or stale links. Restore order withheld. Refresh the affected collectors.":
                    data.Num("incompleteServices")>0?"Windows service dependencies are incomplete. Restore order withheld.":
                    records.Length==0?"No current paths found. Missing or stale relationships can hide dependencies.":
                    "Possible impact only. The selected component is step 1. Verify owners and interlocks before maintenance.";
                var related=data.Map("relatedCounts");
                var countsText=new[]{"tcpPeers","networkPeers","monitors"}.Where(key=>related.Num(key)>0)
                    .Select(key=>related.Str(key)+(key=="tcpPeers"?" TCP peer":key=="networkPeers"?" network peer":" monitor")+(related.Num(key)==1?"":"s")).ToArray();
                if(countsText.Length>0) note.Text+="\nOutside impact count    ·    "+String.Join("    ·    ",countsText);
                populate();
            } catch(Exception) {
                if(f.Visible) summary.Text="Cannot trace. Check the local Node.js installation.";
            } finally { if(f.Visible) mode.Enabled=true; }
        };
        mode.SelectionChangeCommitted+=load; f.Shown+=load;
        return f;
    }
    void ExportGraph(string id) {
        using(var f=Sheet("Export topology",255,topic:"Topology map",explain:()=>"Keep names hidden for sharing. Inspect the exported file first. Even without names, the connections can reveal how services depend on each other.")) {
            var scope=new ComboBox {DropDownStyle=ComboBoxStyle.DropDownList,AccessibleName="Export scope"};
            var format=new ComboBox {DropDownStyle=ComboBoxStyle.DropDownList,AccessibleName="File format"};
            scope.Items.AddRange(new[]{"Focus and direct links","Matching rows","All components"});
            format.Items.AddRange(new[]{"JSON","GraphML","Mermaid","Markdown","HTML"});
            scope.SelectedIndex=format.SelectedIndex=0;
            scope.SetBounds(D(20),D(23),D(300),D(30)); format.SetBounds(D(333),D(23),D(235),D(30));
            var hide=new CheckBox {Text="Omit component names and paths",Checked=true};
            hide.SetBounds(D(20),D(66),D(510),D(30));
            var note=Caption("",TextFont,Hint); note.SetBounds(D(20),D(101),D(550),D(70));
            f.Controls.AddRange(new Control[]{scope,format,hide,note});
            var save=Command(f,"Save as…",20,196,146); Accent(save);
            var close=Command(f,"Cancel",458,196,110); close.DialogResult=DialogResult.Cancel; f.CancelButton=close;
            string[] ids=null;
            Action update=delegate {
                ids=scope.SelectedIndex==2?nodes.Keys.ToArray():scope.SelectedIndex==1?matchedIds:Sources.Values.OfType<Obj>()
                    .SelectMany(s=>s.Rows("edges")).Where(e=>e.Str("a")==id || e.Str("b")==id)
                    .Select(e=>e.Str("a")==id?e.Str("b"):e.Str("a")).Concat(new[]{id}).Where(nodes.ContainsKey).Distinct().ToArray();
                save.Enabled=ids.Length>0;
                note.ForeColor=hide.Checked?Hint:Amber;
                note.Text=ids.Length+" components   ·   "+(hide.Checked?"Structure, relationships and status remain visible.":
                    "Includes internal names and possibly addresses and paths. Store privately.");
            };
            scope.SelectedIndexChanged+=delegate { hide.Checked=true; update(); };
            hide.CheckedChanged+=delegate { update(); }; update();
            save.Click+=async delegate {
                string ext=new[]{"json","graphml","mmd","md","html"}[format.SelectedIndex];
                using(var dialog=new SaveFileDialog {FileName="Topology-"+DateTime.Now.ToString("yyyyMMdd-HHmmss")+"."+ext,
                    DefaultExt=ext,Filter=format.Text+"|*."+ext,RestoreDirectory=true}) {
                    if(dialog.ShowDialog(f)!=DialogResult.OK) return;
                    save.Enabled=scope.Enabled=format.Enabled=hide.Enabled=false;
                    note.Text="Preparing graph…";
                    try {
                        var result=await GraphRequest(id,null,ext,ids,hide.Checked);
                        if(!f.Visible) return;
                        using(var file=new FileStream(dialog.FileName,FileMode.CreateNew,FileAccess.Write))
                        using(var writer=new StreamWriter(file,new UTF8Encoding(false))) writer.Write(result.Str("text"));
                        footer.Text="Saved "+result.Str("count")+" components and "+result.Str("links")+" links.";
                        f.Close();
                    } catch(Exception) {
                        if(!f.Visible) return;
                        note.ForeColor=Amber; note.Text="Could not save. Choose a new filename and check Node.js.";
                        save.Enabled=scope.Enabled=format.Enabled=hide.Enabled=true;
                    }
                }
            };
            f.ShowDialog(this);
        }
    }
}
