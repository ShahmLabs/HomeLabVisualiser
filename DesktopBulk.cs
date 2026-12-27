using System;
using System.Linq;
using System.Windows.Forms;
using Obj = System.Collections.Generic.Dictionary<string,object>;

partial class Dashboard {
    static Obj BulkDraft(string target,Obj service,string project,Obj overrides) {
        if(!service.ContainsKey("uid") || service.Yes("sourceChanged") ||
            (project!="" && !target.StartsWith("compose/"+project+"/",StringComparison.Ordinal))) return null;
        var values=new Obj(service.Map("desired"));
        bool changed=false;
        foreach(var p in overrides) {
            if(!service.Map("observed").ContainsKey(p.Key) || Object.Equals(values.Get(p.Key),p.Value)) continue;
            if(p.Value==null) values.Remove(p.Key);
            else values[p.Key]=p.Value;
            changed=true;
        }
        return changed?new Obj{{"target",target},{"source",service.Get("source")},{"version",service.Get("version")??0},{"values",values}}:null;
    }

    void BulkCompose() {
        using(var f=Sheet("Stage Compose preferences",508,topic:"Compose")) {
            f.ClientSize=new System.Drawing.Size(D(824),D(508));
            var key=new ComboBox {AccessibleName="Preference or profile",DropDownStyle=ComboBoxStyle.DropDownList};
            var value=new ComboBox {AccessibleName="Override or saved profile",DropDownStyle=ComboBoxStyle.DropDownList};
            key.SetBounds(D(20),D(19),D(250),D(30));
            value.SetBounds(D(282),D(19),D(522),D(30));
            var note=Caption("",TextFont,Hint);
            note.SetBounds(D(20),D(53),D(784),D(37));
            var table=ReviewTable("Choose services to stage");
            table.SetBounds(D(20),D(95),D(784),D(335));
            table.ReadOnly=false;
            table.DefaultCellStyle.WrapMode=DataGridViewTriState.True;
            table.AutoSizeRowsMode=DataGridViewAutoSizeRowsMode.AllCells;
            table.DefaultCellStyle.Padding=new Padding(D(6),D(6),D(6),D(6));
            table.Columns.Add(new DataGridViewCheckBoxColumn {Name="Use",HeaderText="Use",Width=D(55),
                AutoSizeMode=DataGridViewAutoSizeColumnMode.None,SortMode=DataGridViewColumnSortMode.NotSortable});
            foreach(string label in new[]{"Service","Variable","Docker","Staged","Proposed","Skipped"}) {
                var column=table.Columns[table.Columns.Add(label,label)];
                column.ReadOnly=true;
                column.SortMode=DataGridViewColumnSortMode.NotSortable;
            }
            table.Columns[1].FillWeight=230;
            table.Columns[2].FillWeight=140;
            table.Columns[5].DefaultCellStyle.Font=Strong;
            table.Columns[6].DefaultCellStyle.ForeColor=Hint;
            var statusLine=Caption("",Small,Hint);
            statusLine.SetBounds(D(20),D(437),D(460),D(60));
            f.Controls.AddRange(new Control[]{key,value,note,table,statusLine});
            var preview=Command(f,"Preview staging",501,450,174); Accent(preview);
            var cancel=Command(f,"Cancel",690,450,114);
            cancel.DialogResult=DialogResult.Cancel; f.CancelButton=cancel;
            var choices=Sources.Map("Docker").Map("choices");
            var services=extra.Keys.Where(id=>extra.Map(id).ContainsKey("uid") && !extra.Map(id).Yes("sourceChanged")).OrderBy(id=>id).ToArray();
            var profiles=new Obj[0];
            Func<Obj[]> selected=()=>table.Rows.Cast<DataGridViewRow>().Where(r=>true.Equals(r.Cells[0].Value)).Select(r=>(Obj)r.Tag).ToArray();
            Action count=delegate {
                int number=selected().Length;
                statusLine.ForeColor=number>8?Amber:Hint;
                statusLine.Text=number+" selected   ·   "+table.RowCount+" eligible   ·   Select up to 8 services";
                preview.Enabled=number>=1 && number<=8;
            };
            table.CurrentCellDirtyStateChanged+=delegate {
                if(table.IsCurrentCellDirty) table.CommitEdit(DataGridViewDataErrorContexts.Commit);
            };
            table.CellValueChanged+=delegate(object sender,DataGridViewCellEventArgs e) {
                if(e.RowIndex>=0 && e.ColumnIndex==0) count();
            };
            const string saved="Saved profile";
            value.SelectedIndexChanged+=delegate {
                if(value.SelectedIndex<0) return;
                table.Rows.Clear();
                bool useProfile=key.Text==saved;
                table.Columns[0].Visible=table.Columns[5].Visible=value.SelectedIndex>0;
                if(value.SelectedIndex==0) {
                    if(!useProfile) foreach(string id in services) {
                        var row=extra.Map(id);
                        if(row.Map("observed").ContainsKey(key.Text))
                            table.Rows.Add(false,id.Substring(8),key.Text,row.Map("observed").Str(key.Text),row.Map("desired").Str(key.Text,"Inherit"));
                    }
                    table.ClearSelection();
                    note.Text=useProfile?"Only services in the profile's scope are eligible.":"Choose an override to compare with staged values.";
                    statusLine.Text="Services with changed sources require individual review.";
                    statusLine.ForeColor=Hint;
                    preview.Enabled=false;
                    return;
                }
                var profile=useProfile?profiles[value.SelectedIndex-1]:null;
                var overrides=useProfile?profile.Map("effective"):new Obj{{key.Text,value.SelectedIndex==1?null:value.Text}};
                foreach(string id in services) {
                    var row=extra.Map(id);
                    var change=BulkDraft(id,row,profile.Str("project"),overrides);
                    if(change==null) continue;
                    var observed=row.Map("observed"); var staged=row.Map("desired");
                    var fields=overrides.Keys.Where(k=>observed.ContainsKey(k) && !Object.Equals(staged.Get(k),overrides[k])).OrderBy(k=>k).ToArray();
                    Func<Obj,string> lines=values=>String.Join("\n",fields.Select(k=>values.Str(k,"Inherit")));
                    string service=id.Substring(8);
                    if(useProfile || service.Length>34) service=service.Replace("/"," /\n");
                    int i=table.Rows.Add(false,service,String.Join("\n",fields),lines(observed),lines(staged),
                        lines(change.Map("values")),String.Join("\n",overrides.Keys.Where(k=>!observed.ContainsKey(k))));
                    table.Rows[i].Tag=change;
                }
                table.Columns[6].Visible=useProfile && table.Rows.Cast<DataGridViewRow>().Any(r=>!String.IsNullOrEmpty((string)r.Cells[6].Value));
                table.ClearSelection();
                count();
                if(table.RowCount==0) statusLine.Text="No changes for services with a verified, unchanged source.";
                note.Text=useProfile?"Only changed fields are listed. Skipped variables are unsupported on that service.":
                    "Inherit removes the staged override. Running containers stay unchanged.";
            };
            key.SelectedIndexChanged+=delegate {
                table.Rows.Clear(); value.Items.Clear();
                bool useProfile=key.Text==saved;
                table.Columns[2].Visible=table.Columns[6].Visible=useProfile;
                if(useProfile) {
                    value.Items.Add("Choose a profile…");
                    foreach(var p in profiles) value.Items.Add(p.Str("name")+"    ·    "+(p.Str("project")==""?"All projects":p.Str("project")));
                } else {
                    value.Items.Add("Choose an override…");
                    value.Items.Add("Inherit");
                    value.Items.AddRange(choices.Items(key.Text));
                }
                value.SelectedIndex=0;
            };
            foreach(var field in choices.Keys.OrderBy(k=>k)) if(services.Any(id=>extra.Map(id).Map("observed").ContainsKey(field))) key.Items.Add(field);
            preview.Enabled=false;
            if(key.Items.Count!=0) key.SelectedIndex=0;
            else note.Text="No preferences with verified, unchanged sources.";
            f.Shown+=async delegate {
                try {
                    var data=await PopupRead(statusLine,"Loading saved profiles…","profiles");
                    if(!f.Visible) return;
                    profiles=data.Rows("profiles").OrderBy(p=>p.Str("name")).ToArray();
                    if(profiles.Length>0) {
                        key.Items.Add(saved);
                        if(key.SelectedIndex<0) key.SelectedIndex=0;
                    }
                } catch(Exception) { if(f.Visible) statusLine.Text="Saved profiles unavailable. Reopen to retry."; }
            };
            preview.Click+=async delegate {
                var targets=selected();
                key.Enabled=value.Enabled=table.Enabled=preview.Enabled=false;
                statusLine.Text="Checking the selected services and Compose syntax…";
                try {
                    var approval=await PopupRead(statusLine,statusLine.Text,"compose/preview",targets.Length==1?(object)targets[0]:new {changes=targets});
                    if(!f.Visible) return;
                    string caption="Stage "+(targets.Length==1?ComposeName(targets[0].Str("target")):targets.Length+" services");
                    if(await Confirm(f,caption,"compose",approval,"Save local overrides. No deployment or restart.")) {
                        f.Close(); Reload(true); return;
                    }
                    count();
                } catch(Exception ex) {
                    if(!f.Visible) return;
                    statusLine.ForeColor=Amber;
                    statusLine.Text=ex is ApiError?ex.Message:"Request failed. Check History before retrying.";
                } finally { if(f.Visible) key.Enabled=value.Enabled=table.Enabled=preview.Enabled=true; }
            };
            f.ShowDialog(this);
        }
    }
}
