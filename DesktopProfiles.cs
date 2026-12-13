using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Windows.Forms;
using Obj = System.Collections.Generic.Dictionary<string,object>;

partial class Dashboard {
    void ImportEnvironment(Form parent,Obj service,Action<Obj> load) {
        using(var picker=new OpenFileDialog {Filter="Environment files|.env;*.env;.env.*;*.env.example|All files|*.*",
            RestoreDirectory=true,Title="Compare a local environment file"}) {
            if(picker.ShowDialog(parent)!=DialogResult.OK) return;
            using(var f=Sheet("Compare environment file",475)) {
                var summary=Caption("Reading local declarations…",TextFont,Hint);
                summary.SetBounds(D(20),D(8),D(550),D(53));
                var choices=new CheckedListBox {CheckOnClick=true,AccessibleName="Supported overrides",BorderStyle=BorderStyle.None,
                    IntegralHeight=false,HorizontalScrollbar=true};
                choices.SetBounds(D(20),D(64),D(550),D(85));
                var info=new RichTextBox {ReadOnly=true,DetectUrls=false,BorderStyle=BorderStyle.None,BackColor=Paper,
                    AccessibleName="Masked comparison",ForeColor=Ink};
                info.SetBounds(D(20),D(158),D(550),D(238));
                f.Controls.AddRange(new Control[]{summary,choices,info});
                var accept=Command(f,"Load selected",20,418,154); Accent(accept); accept.Enabled=false;
                var cancel=Command(f,"Cancel",457,418,113); cancel.DialogResult=DialogResult.Cancel; f.CancelButton=cancel;
                choices.ItemCheck+=delegate(object sender,ItemCheckEventArgs e) {
                    accept.Enabled=e.NewValue==CheckState.Checked || choices.CheckedItems.Count>1;
                };
                f.Shown+=async delegate {
                    try {
                        var node=nodes.Map(service.Str("uid"));
                        if(node.Count==0 || !Fresh("Docker")) { summary.Text="Refresh Docker before comparing."; return; }
                        string text;
                        using(var file=File.OpenRead(picker.FileName)) {
                            if(file.Length>262144) { summary.Text="Choose a file no larger than 256 KiB."; return; }
                            using(var reader=new StreamReader(file,new UTF8Encoding(false,true),false))
                                text=reader.ReadToEnd().TrimStart('\uFEFF');
                        }
                        var result=await RunLocalModule(new {action="environment",text,keys=node.Items("environment"),
                            emptyKeys=node.Items("emptyKeys"),observed=service.Map("observed"),choices=Sources.Map("Docker").Map("choices")});
                        if(!f.Visible) return;
                        var supported=result.Rows("rows").Where(r=>r.ContainsKey("choice")).ToArray();
                        summary.Text=result.Items("rows").Length+" keys   ·   "+supported.Length+" supported   ·   "+ComponentName(node);
                        foreach(var item in supported) choices.Items.Add(item.Str("key")+"    ·    Docker "+
                            service.Map("observed").Str(item.Str("key"))+"   →   "+item.Str("choice"));
                        var report=new StringBuilder("Variable\tFile\tDocker\tReferences").AppendLine();
                        foreach(var item in result.Rows("rows"))
                            report.AppendLine(item.Str("key")+"\t"+item.Str("state")+"\t"+item.Str("current")+"\t"+Val(item.Get("refs")));
                        info.Text=report.ToString(); info.SelectAll(); info.SelectionTabs=new[]{D(211),D(292),D(382)};
                        info.Select(0,0); info.ScrollToCaret();
                        accept.Click+=delegate {
                            var draft=new Obj();
                            foreach(int i in choices.CheckedIndices) draft[supported[i].Str("key")]=supported[i].Get("choice");
                            load(draft); f.Close();
                        };
                    } catch(Exception) {
                        if(!f.Visible) return;
                        summary.ForeColor=Amber;
                        summary.Text="Cannot compare. Check file access, UTF-8, duplicate keys, references and the local Node.js installation.";
                    }
                };
                f.ShowDialog(parent);
            }
        }
    }

    void Profiles(Form parent,string project,Obj pinned,Obj observed,Action<Obj> load) {
        using(var f=Sheet("Compose profiles · "+project,474)) {
            var list=new ListBox {AccessibleName="Base profile",BorderStyle=BorderStyle.FixedSingle,IntegralHeight=false};
            list.SetBounds(D(20),D(20),D(550),D(117));
            var effective=Caption("",TextFont,Ink); effective.SetBounds(D(20),D(143),D(550),D(66));
            var apply=Command(f,"Load into draft",20,211,159);
            var remove=Command(f,"Remove",455,211,115);
            var values=Caption("New profile overrides    "+(pinned.Count==0?"Choose values in the editor first.":Val(pinned)),TextFont,Hint);
            values.SetBounds(D(20),D(251),D(550),D(54));
            var name=new TextBox {AccessibleName="New profile name",MaxLength=48};
            name.SetBounds(D(20),D(311),D(265),D(30));
            var shared=new CheckBox {Text="All projects",AutoSize=true};
            shared.Location=new System.Drawing.Point(D(300),D(313));
            var save=Command(f,"Save profile",438,306,132);
            var error=Caption("",Small,Amber); error.SetBounds(D(20),D(348),D(550),D(54));
            f.Controls.AddRange(new Control[]{list,effective,values,name,shared,error});
            var cancel=Command(f,"Close",457,417,113); cancel.DialogResult=DialogResult.Cancel; f.CancelButton=cancel;
            Obj[] profiles=new Obj[0];
            Func<Obj> selected=()=>list.SelectedIndex>0?profiles[list.SelectedIndex-1]:null;
            Func<Obj> supported=()=>selected().Map("effective").Where(p=>observed.ContainsKey(p.Key)).ToDictionary(p=>p.Key,p=>p.Value);
            Action state=delegate {
                var row=selected();
                var usable=supported();
                effective.Text=row==null?"Select a profile to load it or use it as the base for a new profile.":
                    (usable.Count==0?"No supported fields on this service.":Val(usable))+
                    (row.Map("effective").Count>usable.Count?"   ·   Other keys skipped on load.":"");
                apply.Enabled=usable.Count>0;
                remove.Enabled=row!=null;
                shared.Enabled=row.Str("project")=="";
                if(!shared.Enabled) shared.Checked=false;
                save.Enabled=list.Enabled && pinned.Count>0 && name.Text.Trim()!="";
                save.Text=row==null?"Save profile":"Save derived";
            };
            list.SelectedIndexChanged+=delegate { state(); };
            name.TextChanged+=delegate { state(); };
            apply.Click+=delegate { load(supported()); f.Close(); };
            EventHandler request=async delegate(object sender,EventArgs e) {
                object body=null;
                if(sender==save) body=new {name=name.Text.Trim(),project=shared.Checked?"":project,parent=selected().Get("id"),values=pinned};
                if(sender==remove) {
                    if(MessageBox.Show(f,"Remove "+selected().Str("name")+" from saved profiles?","Remove profile",
                        MessageBoxButtons.YesNo,MessageBoxIcon.Question,MessageBoxDefaultButton.Button2)!=DialogResult.Yes) return;
                    body=new {remove=selected().Get("id")};
                }
                list.Enabled=save.Enabled=apply.Enabled=remove.Enabled=name.Enabled=shared.Enabled=false;
                error.Text="";
                try {
                    var data=await Api("profiles",body);
                    if(!f.Visible) return;
                    profiles=data.Rows("profiles").Where(p=>p.Str("project")=="" || p.Str("project")==project).ToArray();
                    list.Items.Clear(); list.Items.Add("No base profile");
                    foreach(var p in profiles) list.Items.Add(p.Str("name")+"    ·    "+(p.Str("project")==""?"All projects":project));
                    name.Clear(); list.SelectedIndex=sender==save?profiles.Length:0;
                } catch(Exception ex) {
                    if(f.Visible) error.Text=ex is ApiError?ex.Message:"Could not verify profiles. Reopen to check the result.";
                } finally {
                    if(f.Visible) { list.Enabled=name.Enabled=list.Items.Count>0; state(); }
                }
            };
            f.Shown+=delegate { SendMessage(name.Handle,0x1501,(IntPtr)1,"New profile name"); request(f,EventArgs.Empty); };
            save.Click+=request; remove.Click+=request;
            f.ShowDialog(parent);
        }
    }
}
