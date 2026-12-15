using System;
using System.Drawing;
using System.Linq;
using System.Windows.Forms;
using Obj = System.Collections.Generic.Dictionary<string,object>;

partial class Dashboard {
    const string AssistantImpact="AI briefs start with this selection. Only Ask model starts a review.";
    void ComponentBrief(string uid) {
        using(var f=BriefSheet(uid)) f.ShowDialog(this);
    }
    Form BriefSheet(string uid) {
        var node=nodes.Map(uid);
        string name=ComponentName(node);
        bool container=node.Str("kind")=="container";
        var f=Sheet("AI brief · "+name,550,topic:"AI brief");
        BindBrief(f,uid,name,container);
        return f;
    }
    void BindBrief(Form f,string uid,string name,bool container) {
            f.ClientSize=new Size(D(820),D(550));
            var heading=Caption(name,Section,Ink);
            heading.SetBounds(D(20),D(8),D(438),D(36));
            var stamp=Caption("",Small,Hint);
            stamp.TextAlign=ContentAlignment.MiddleRight;
            stamp.SetBounds(D(460),D(8),D(340),D(36));
            var facts=new Table { AccessibleName="Component evidence",ReadOnly=true,AllowUserToAddRows=false,
                AllowUserToDeleteRows=false,AllowUserToResizeRows=false,MultiSelect=false,RowHeadersVisible=false,
                SelectionMode=DataGridViewSelectionMode.FullRowSelect,BorderStyle=BorderStyle.None,GridColor=Line,
                BackgroundColor=Surface,CellBorderStyle=DataGridViewCellBorderStyle.SingleHorizontal,
                EnableHeadersVisualStyles=false,ColumnHeadersBorderStyle=DataGridViewHeaderBorderStyle.None,
                ColumnHeadersDefaultCellStyle=grid.ColumnHeadersDefaultCellStyle.Clone(),
                ColumnHeadersHeight=D(32),DefaultCellStyle=grid.DefaultCellStyle.Clone(),
                AutoSizeRowsMode=DataGridViewAutoSizeRowsMode.AllCells };
            facts.SetBounds(D(20),D(46),D(780),D(245));
            foreach(string label in new[]{"ID","Evidence","Source"}) {
                int index=facts.Columns.Add(label,label);
                facts.Columns[index].SortMode=DataGridViewColumnSortMode.NotSortable;
            }
            facts.Columns[0].Width=D(59); facts.Columns[2].Width=D(152);
            facts.Columns[1].AutoSizeMode=DataGridViewAutoSizeColumnMode.Fill;
            facts.DefaultCellStyle.WrapMode=DataGridViewTriState.True;
            facts.DefaultCellStyle.Padding=new Padding(D(7),D(5),D(6),D(5));
            var check=Caption("",TextFont,Ink);
            check.BackColor=Paper; check.Padding=new Padding(D(10),0,D(8),0);
            check.SetBounds(D(20),D(294),D(780),D(57));
            var observed=Caption("",Small,Hint);
            observed.SetBounds(D(20),D(423),D(201),D(35));
            f.Controls.AddRange(new Control[]{heading,stamp,facts,check,observed});
            Func<string,int,int,ComboBox> choice=delegate(string title,int x,int w) {
                var label=Caption(title,Small,Hint);
                label.SetBounds(D(x),D(362),D(w),D(23));
                var box=new ComboBox { DropDownStyle=ComboBoxStyle.DropDownList,AccessibleName=title };
                box.SetBounds(D(x),D(386),D(w),D(30));
                f.Controls.AddRange(new Control[]{label,box});
                return box;
            };
            var topic=choice("Review",20,202);
            var model=choice("Resident model",234,245);
            var endpoint=choice("Gateway",491,141);
            endpoint.Items.AddRange(new[]{"Local AWAC","AWAC HTTPS"}); endpoint.SelectedIndex=0;
            var run=Command(f,"Ask model",644,382,156); Accent(run);
            var statusLine=Caption("",TextFont,Hint);
            statusLine.SetBounds(D(234),D(420),D(566),D(50)); f.Controls.Add(statusLine);
            var reload=Command(f,"Reload evidence",20,490,150);
            bool compare=false;
            var environment=container?Command(f,"Environment",181,490,134):null;
            if(container && !training) environment.Click+=delegate {
                bool files=compare;
                f.Close(); Navigate("Environment",ownerId:uid,files:files);
            };
            var more=Command(f,"All evidence",326,490,137);
            var edit=Command(f,"Edit suggestion",473,490,202);
            var save=Command(f,"Save as default",473,490,202);
            var close=Command(f,"Close",685,490,115); close.DialogResult=DialogResult.Cancel; f.CancelButton=close;

            string[] keys={"health","configuration","resources","dependencies","operations","faster","lighter","ram"};
            topic.Items.AddRange(new[]{"Health","Configuration","Resources","Dependencies","Operations","Faster monitoring","Lighter monitoring"});
            topic.SelectedIndex=0;
            Obj data=new Obj(), result=null;
            Obj[] models=new Obj[0];
            bool busy=false, expanded=false;
            Action<bool> working=delegate(bool active) {
                busy=active;
                reload.Enabled=topic.Enabled=model.Enabled=endpoint.Enabled=edit.Enabled=save.Enabled=more.Enabled=!active;
                run.Enabled=!active && data.Yes("current") && model.SelectedIndex>=0 && Fresh("Ollama");
            };
            facts.CurrentCellChanged+=delegate {
                var row=facts.CurrentRow;
                string id=row==null?"":Convert.ToString(row.Cells[0].Value);
                if(container) {
                    compare=data.Map("environment").Str(id)=="compare";
                    environment.Text=compare?"Compare files":"Environment";
                }
                check.Text=data.Map("checks").Str(id);
                observed.Text=id==""?"":"Observed  "+When(data.Map("provenance").Map(id).Get("observed"));
            };
            Action display=delegate {
                var ranked=result.Items("answer").Cast<string>().ToArray();
                string area=topic.SelectedIndex==7?"resources":topic.SelectedIndex>=5?"monitoring":keys[topic.SelectedIndex];
                var all=data.Map("facts").Keys;
                var related=all.Where(id=>data.Map("provenance").Map(id).Str("area")==area).ToArray();
                var focused=ranked.Length>0?ranked:all.Where(id=>id=="E1").Union(related).Take(5).ToArray();
                more.Visible=focused.Length<all.Count;
                more.Text=expanded?"Show focus":"All evidence ("+all.Count+")";
                facts.Rows.Clear();
                foreach(string id in expanded?focused.Union(all):focused) {
                    var origin=data.Map("provenance").Map(id);
                    var fact=Sentence(data.Map("facts").Str(id).Replace(" -> "," → ").Replace(" / "," · "));
                    int i=facts.Rows.Add(id,fact,origin.Str("source"));
                    if(i<ranked.Length) {
                        facts.Rows[i].Cells[0].Style.Font=Strong;
                        facts.Rows[i].Cells[0].Style.ForeColor=Sea;
                    }
                }
                if(facts.RowCount>0) facts.CurrentCell=facts[0,0];
                run.Text=result==null?"Ask model":"Ask again";
                edit.Visible=result.Get("proposal")!=null;
                var saved=data.Map("preferences").Map("values");
                save.Visible=!edit.Visible && model.SelectedIndex>=0 &&
                    (models[model.SelectedIndex].Str("digest")!=saved.Str("modelDigest") ||
                     models[model.SelectedIndex].Str("name")!=saved.Str("model") ||
                     endpoint.SelectedIndex!=(saved.Str("endpoint")=="https"?1:0));
                if(edit.Visible) edit.Text=keys[topic.SelectedIndex]=="ram"?"Edit RAM alert · "+result.Str("proposal")+"%":
                    "Edit scan delay · "+result.Str("proposal")+" s";
                statusLine.ForeColor=Hint;
                statusLine.Text=result!=null?(result.Yes("cached")?"Cached ranking":"Model ranking")+" · "+When(result.Get("created"))+
                    (edit.Visible?"     Draft only. Review before applying.":""):
                    !data.Yes("current")?"Stale evidence. Reload after the next successful scan.":
                    models.Length==0?"No eligible resident 4B model in the latest scan.":
                    model.SelectedIndex<0?"Saved model missing or changed. Select a verified resident model.":
                    related.Length==0?"No specific evidence for this topic in the current scan.":
                    keys[topic.SelectedIndex]=="ram"?"Suggest an alert between "+data.Map("ram").Str("low")+"% and "+
                        data.Map("ram").Str("high")+"% of the Docker cap. This leaves the cap unchanged.":
                    "Ask the model to rank evidence when AWAC is idle.";
            };
            if(training) {
                data=TourData(@"{
                    'current':true,
                    'facts':{'E1':'Cedar API is healthy.','E2':'Cedar HTTPS responded in 520 ms.','E3':'Cedar API depends on Cedar database. No database timing was collected.'},
                    'checks':{'E1':'Compare the health check with the user-facing endpoint.','E2':'Check how often the endpoint was slow.','E3':'Measure query time before blaming the database.'},
                    'provenance':{'E1':{'source':'Docker','observed':@now},'E2':{'source':'Kuma','observed':@now},'E3':{'source':'Compose','observed':@now}}}");
                result=TourData("{'answer':['E2','E1'],'created':@now}");
                stamp.Text="Sample ranking";
                foreach(Control control in f.Controls) if(control.Top>=D(362) && control!=more) control.Visible=false;
                facts.Width=check.Width=D(672);
                stamp.Left=D(352); more.Location=new Point(D(288),D(375));
                display();
                more.Click+=delegate {
                    expanded=true; display(); facts.CurrentCell=facts[0,2];
                    more.Visible=false;
                    lessonStep=2; TourPrompt();
                };
                f.Shown+=delegate { more.Focus(); };
                return;
            }
            more.Click+=delegate { expanded=!expanded; display(); };
            EventHandler reset=delegate { if(!busy) { result=null; expanded=false; display(); working(false); } };
            topic.SelectedIndexChanged+=reset; model.SelectedIndexChanged+=reset; endpoint.SelectedIndexChanged+=reset;
            EventHandler request=async delegate(object sender,EventArgs args) {
                working(true);
                statusLine.Text=sender==run?"Checking AWAC and reviewing evidence…":"Loading evidence…";
                try {
                    if(sender==run) {
                        var selected=models[model.SelectedIndex];
                        var answer=await PopupRead(statusLine,statusLine.Text,"explain",new {id=uid,topic=keys[topic.SelectedIndex],
                            model=selected.Str("name"),digest=selected.Str("digest"),endpoint=endpoint.SelectedIndex==0?"loopback":"https",
                            fingerprint=data.Str("fingerprint"),refresh=result!=null});
                        if(!f.Visible) return;
                        result=answer;
                    } else {
                        var context=await PopupRead(statusLine,statusLine.Text,"brief",new {id=uid});
                        if(!f.Visible) return;
                        data=context; result=null;
                        stamp.Text=data.Str("source")+"   ·   "+When(data.Get("observed"))+(data.Yes("current")?"":"   ·   Stale");
                        if(data.Get("ram")!=null && topic.Items.Count==7) topic.Items.Add("New RAM alert");
                        if(data.Get("ram")==null && topic.Items.Count==8) {
                            if(topic.SelectedIndex==7) topic.SelectedIndex=2;
                            topic.Items.RemoveAt(7);
                        }
                        models=Sources.Map("Ollama").Map("nodes").Values.OfType<Obj>()
                            .Where(n=>n.Yes("eligible") && Fresh("Ollama")).ToArray();
                        var saved=data.Map("preferences").Map("values");
                        endpoint.SelectedIndex=saved.Str("endpoint")=="https"?1:0;
                        model.Items.Clear();
                        foreach(var m in models) model.Items.Add(m.Str("name")+" · "+m.Str("device"));
                        if(models.Length>0) model.SelectedIndex=saved.Get("model")==null?0:Array.FindIndex(models,
                            m=>m.Str("name")==saved.Str("model") && m.Str("digest")==saved.Str("modelDigest"));
                    }
                    expanded=false; display();
                } catch(Exception ex) {
                    if(!f.Visible) return;
                    result=null; display();
                    statusLine.ForeColor=Amber; statusLine.Text=ex is ApiError?ex.Message:"The collector did not respond. Reload evidence.";
                } finally { if(f.Visible) working(false); }
            };
            f.Shown+=request; reload.Click+=request; run.Click+=request;
            save.Click+=async delegate {
                if(model.SelectedIndex<0) return;
                working(true);
                try {
                    var selected=models[model.SelectedIndex];
                    var approval=await PopupRead(statusLine,"Verifying the selected model…","assistant/preview",new {version=data.Map("preferences").Get("version"),
                        modelDigest=selected.Str("digest"),values=new {model=selected.Str("name"),endpoint=endpoint.SelectedIndex==0?"loopback":"https"}});
                    if(f.Visible && await Confirm(f,"Save default selection","assistant",approval,AssistantImpact)) {
                        var current=await PopupRead(statusLine,"Reading saved model preferences…","brief",new {id=uid});
                        if(!f.Visible) return;
                        data["preferences"]=current.Get("preferences");
                        display(); statusLine.Text="Default selection saved.";
                    }
                } catch(Exception ex) {
                    if(f.Visible) statusLine.Text=ex is ApiError?ex.Message:"Check History and reload the evidence.";
                } finally { if(f.Visible) working(false); }
            };
            edit.Click+=async delegate {
                working(true);
                try {
                    bool ram=keys[topic.SelectedIndex]=="ram";
                    var current=await PopupRead(statusLine,"Rechecking evidence before editing…","brief",new {id=uid});
                    if(!f.Visible) return;
                    var rule=current.Map("ram");
                    var target=ram?nodes.Map(uid):await PopupRead(statusLine,"Checking current settings…","settings");
                    if(!f.Visible) return;
                    int proposal=(int)result.Num("proposal");
                    if(!current.Yes("current") || (ram?
                        rule.Count==0 || rule.Num("limit")!=data.Map("ram").Num("limit") ||
                        rule.Num("version")!=data.Map("ram").Num("version") ||
                        target.Map("limits").Num("memory")!=rule.Num("limit") ||
                        Stats.Map("pressure").Map(uid).Num("version")!=rule.Num("version") ||
                        proposal<rule.Num("low") || proposal>rule.Num("high"):
                        target.Str("revision")!=data.Str("revision"))) {
                        statusLine.ForeColor=Amber; statusLine.Text="Settings or measurements changed. Reload evidence and ask again.";
                        edit.Visible=false; return;
                    }
                    f.Close();
                    Edit(new Entry{id=uid,record=target,cells=new[]{name}},ram?"ram":"settings",ram?"percent":"pollSeconds","",proposal);
                } catch(Exception ex) {
                    if(!f.Visible) return;
                    statusLine.ForeColor=Amber; statusLine.Text=ex is ApiError?ex.Message:"Could not check the latest settings.";
                } finally { if(f.Visible) working(false); }
            };
            edit.Visible=save.Visible=false; working(true);
    }
}
