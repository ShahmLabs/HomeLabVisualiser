using System;
using System.Linq;
using System.Windows.Forms;
using Obj = System.Collections.Generic.Dictionary<string,object>;

partial class Dashboard {
    void BulkCompose() {
        using(var f=Sheet("Stage Compose preferences",523)) {
            var note=Caption("Choose 2–8 services. Staging leaves running containers unchanged.",TextFont,Hint);
            note.SetBounds(D(20),D(10),D(550),D(35));
            var key=new ListBox {AccessibleName="Preference",BorderStyle=BorderStyle.FixedSingle};
            var value=new ListBox {AccessibleName="Override",BorderStyle=BorderStyle.FixedSingle};
            key.SetBounds(D(20),D(51),D(257),D(99));
            value.SetBounds(D(288),D(51),D(282),D(99));
            var list=new CheckedListBox { CheckOnClick=true,AccessibleName="Services",BorderStyle=BorderStyle.None,
                HorizontalScrollbar=true,IntegralHeight=false };
            list.SetBounds(D(20),D(161),D(550),D(233));
            var statusLine=Caption("",Small,Hint);
            statusLine.SetBounds(D(20),D(398),D(550),D(52));
            f.Controls.AddRange(new Control[]{note,key,value,list,statusLine});
            var preview=Command(f,"Preview staging",20,466,174); Accent(preview);
            var cancel=Command(f,"Cancel",462,466,108);
            cancel.DialogResult=DialogResult.Cancel; f.CancelButton=cancel;
            var choices=Sources.Map("Docker").Map("choices");
            var services=extra.Keys.Where(id=>extra.Map(id).ContainsKey("uid") && !extra.Map(id).Yes("sourceChanged")).OrderBy(id=>id);
            var changes=new System.Collections.Generic.List<Obj>();
            Action<int> count=delegate(int number) {
                statusLine.ForeColor=number>8?Amber:Hint;
                statusLine.Text=number+" selected   ·   "+list.Items.Count+" eligible changes   ·   Services with changed sources are excluded.";
                preview.Enabled=number>=2 && number<=8;
            };
            list.ItemCheck+=delegate(object sender,ItemCheckEventArgs e) {
                count(list.CheckedItems.Count+(e.NewValue==CheckState.Checked?1:-1));
            };
            EventHandler listChanges=delegate {
                list.Items.Clear(); changes.Clear();
                string field=key.Text;
                list.Enabled=value.SelectedIndex>=0;
                foreach(string id in services) {
                    var row=extra.Map(id);
                    if(!row.Map("observed").ContainsKey(field)) continue;
                    var values=new Obj(row.Map("desired"));
                    string previous=values.Str(field,"Inherit");
                    if(value.SelectedIndex<0) {
                        list.Items.Add(id.Substring(8)+"    ·    Docker "+row.Map("observed").Str(field)+"    ·    Staged "+previous);
                        continue;
                    }
                    if(previous==value.Text) continue;
                    if(value.SelectedIndex==0) values.Remove(field);
                    else values[field]=value.Text;
                    changes.Add(new Obj{{"target",id},{"source",row.Get("source")},{"version",row.Get("version")??0},{"values",values}});
                    list.Items.Add(id.Substring(8)+"    ·    Docker "+row.Map("observed").Str(field)+"    ·    "+previous+" → "+value.Text);
                }
                count(0);
                if(value.SelectedIndex<0) statusLine.Text="Choose a value to see eligible changes.";
            };
            value.SelectedIndexChanged+=listChanges;
            key.SelectedIndexChanged+=delegate {
                value.Items.Clear();
                value.Items.Add("Inherit");
                value.Items.AddRange(choices.Items(key.Text));
                listChanges(value,EventArgs.Empty);
            };
            preview.Enabled=false;
            foreach(var field in choices.Keys) if(services.Count(id=>extra.Map(id).Map("observed").ContainsKey(field))>=2) key.Items.Add(field);
            if(key.Items.Count!=0) key.SelectedIndex=0;
            else { statusLine.Text="No shared preferences with verified, unchanged sources."; key.Enabled=value.Enabled=false; }
            preview.Click+=async delegate {
                var selected=list.CheckedIndices.Cast<int>().Select(i=>changes[i]).ToArray();
                key.Enabled=value.Enabled=list.Enabled=preview.Enabled=false;
                statusLine.Text="Checking the selected services and Compose syntax…";
                try {
                    var approval=await Api("compose/preview",new {changes=selected});
                    if(!f.Visible) return;
                    if(await Confirm(f,"Stage "+selected.Length+" services","compose",approval,"Save local overrides together. No deployment or restart.")) {
                        f.Close(); Reload(true); return;
                    }
                    count(selected.Length);
                } catch(Exception ex) {
                    if(!f.Visible) return;
                    statusLine.ForeColor=Amber;
                    statusLine.Text=ex is ApiError?ex.Message:"Request failed. Check History before retrying.";
                } finally { if(f.Visible) key.Enabled=value.Enabled=list.Enabled=preview.Enabled=true; }
            };
            f.ShowDialog(this);
        }
    }
}
