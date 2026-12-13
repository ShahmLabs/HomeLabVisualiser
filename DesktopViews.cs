using System;
using System.Linq;
using System.Windows.Forms;
using Obj = System.Collections.Generic.Dictionary<string,object>;

partial class Dashboard {
    Obj viewFilter;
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
        if(row.searchable==null) row.searchable=String.Join(" ",row.cells)+" "+row.id+" "+Json.Encode(row.record)+" "+row.record.Str("name");
        return row.searchable.IndexOf(term,StringComparison.OrdinalIgnoreCase)>=0;
    }
    void ViewPicker() {
        using(var f=Sheet("Inventory views",514)) {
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
                    if(sender==save) await Api("views",draft());
                    if(sender==remove) await Api("views",new {remove=true,name=selected().Str("name")});
                    var data=await Api("views");
                    if(!f.Visible) return;
                    string added=sender==save?name.Text.Trim():"";
                    list.Items.Clear(); list.Items.Add("Current selection");
                    saved=data.Rows("views").ToArray();
                    foreach(var item in saved) list.Items.Add(item.Str("name"));
                    list.SelectedIndex=added==""?0:Math.Max(0,list.Items.IndexOf(added));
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
            f.ShowDialog(this);
        }
    }
}
