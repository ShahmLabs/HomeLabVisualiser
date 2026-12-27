using Obj=System.Collections.Generic.Dictionary<string,object>;
using System;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Windows.Forms;

partial class Dashboard {
    readonly Button guide=ActionButton("?"), tours=ActionButton("Tours");
    bool training;
    static readonly string[][] Lessons=@"Overview|Start with an open incident. Compare the last scan with current health before acting. Select a resource chart to inspect its time range.|Cedar host|CPU usage|15m|CPU stayed below 30% in the last 15 minutes. Select 1h to check for an earlier spike.|1h|CPU reached 92% half an hour ago. Choose Expand and hover over the spike to compare disk, network and GPU activity.
Containers|Select a container to compare memory, restart history and health. Manage can interrupt clients. Check the dependencies first.|Cedar API|Memory near its limit|Inspect|Cedar API uses 246 of 256 MiB. Select Connections to see which services rely on it.|Connections (4)|Select the proxy and worker rows to see how restarting Cedar API would affect each one.
Monitors|Choose a Kuma monitor to inspect heartbeats and latency. Local latency rules open Visualizer incidents. They leave Kuma configuration unchanged.|Cedar HTTPS|Three slow checks|Latency alert|Enter 400 ms, keep three readings and choose Preview change.|Preview change|The last three samples exceeded 400 ms. This rule would flag a slow response while HTTPS stays up.
Incidents|Open a symptom and check the evidence time. Acknowledging changes local tracking. Only healthy evidence closes the incident automatically.|Cedar HTTPS|Open|Acknowledge|Acknowledged. The failed heartbeat still needs attention.|Refresh|A new healthy heartbeat closes the sample incident.
Inventory|Find a host, listener or service. Inspect its owner and collection time. A stale listener cannot prove what owns a port today.|Cedar API|Docker inventory|Inspect|Select Evidence to see when Docker observed this component.|Evidence|The observation time tells you how current the record is. Check Connections before planning downtime.
Topology map|Select a node to trace its connections. Use Expand to separate nodes. Links may be inferred, so check their evidence before troubleshooting.|Cedar proxy|Proxies to Cedar API|Cedar API|The proxy sends requests to the API. Choose Trace impact to check an API outage.|Trace impact|The proxy loses its upstream. The database can keep running.
Scheduled tasks|Compare next run, last exit code and trigger. A successful task launch alone does not prove the job finished.|Nightly copy|Last result 0|Inspect|Select Evidence to check which task the schedule describes.|Evidence|Match the exact task name in Task verification to find completion events.
Task verification|Match task definitions with scheduler events. Missing event history leaves a coverage gap.|Archive audit|No completion seen|Inspect|Select Evidence to identify the task behind this event.|Evidence|Only a start was recorded. A successful completion is still unconfirmed.
Maintenance review|Review maintenance locks and upcoming work before changing services. Busy workloads can delay updates or cleanup.|WUD policy|One unresolved attempt|Inspect|Open Evidence to compare the Windows scan with the runner state.|Evidence|The runner is ready. A readable lock alone cannot establish that maintenance is idle.
Workloads|Check workload activity before restarting a shared dependency. A running process alone does not prove useful progress.|Cedar encoder|Worker active|Inspect|Select Evidence to check when the encoder was observed.|Evidence|A recent observation confirms visibility. Check job progress before disconnecting storage.
WUD updates|Compare the last report with the next scheduled run. A timing change can avoid a conflict but cannot clear a failed report.|Cedar updater|Blocked|Inspect|Select Evidence to check the update record and observation time.|Evidence|A blocked report needs investigation. Changing the schedule alone cannot resolve it.
Container resources|Use recent samples to set a RAM alert. An alert changes notification behavior without raising Docker limits.|Cedar API|246 MiB of 256 MiB|RAM alert|Enter 85 percent, keep three samples and choose Preview change.|Preview change|Three readings at or above 85% would trigger an alert. The 256 MiB limit stays in place.
Service reliability|Compare restart count, uptime and exits. Check for evidence of an out-of-memory exit before changing a memory limit.|Cedar worker|Two restarts|Inspect|Select Evidence to check whether Docker recorded an out-of-memory exit.|Evidence|The worker has no recorded out-of-memory exit. Review events before raising its limit.
Dependencies|Follow a service to its dependencies and dependents. Verify the source of each relationship before planning downtime.|Cedar API|Two dependents|Inspect|Select Connections to check which way each dependency points.|Connections (4)|The API uses the database and cache. The proxy link is inferred, so confirm it before downtime.
Storage and backups|Check available space, disk identity and the latest verified backup. A second folder on the same disk shares its failure risk.|Archive disk|100 GiB free|Inspect|Select Evidence to identify the source disk before choosing a recovery target.|Evidence|Verify the physical disk in Backups. A separate folder alone does not isolate a backup.
Scripts|Review the script path, owner and file fingerprint. Static analysis cannot prove execution or success.|Archive worker|Parsed|Inspect|Select Evidence to check the path of the inspected script.|Evidence|The path identifies the file. Parsing its commands cannot establish whether it ran.
Recent changes|Compare the change time with the reported symptom. Nearby events can suggest a cause without proving it.|Cedar API|Restarted|Inspect|Select Evidence to check which component changed.|Evidence|A nearby restart is a lead. Match the change to a receipt or scheduler event before assigning a cause.
Docker activity|Inspect container events and stream coverage. A gap in the event stream can hide a restart.|Cedar worker|Exited|Inspect|Select Evidence to compare the event sequence and container ID.|Evidence|The exit belongs to the worker. Check for a later start and a healthy probe before declaring recovery.
Collectors|Review freshness and scan cost. When a collector fails, its last known data may remain visible.|Network|Stale|Inspect|Select Evidence to inspect the network collector record.|Evidence|The listener scan timed out. Refresh the collector before relying on cached owners.
Environment|Compare machine, user and Compose inputs. A saved value may only reach a new process or recreated container. Keep secrets out of drafts.|Cedar API|TZ differs|Inspect|Open Declarations to compare the shared file with the service override.|Declarations|The service value takes priority. Changing only the shared file leaves this override in place.
Compose|Choose Existing to review registered services, or Compose to manage a separate stack. Check ports, storage and rollback before replacing containers.|Cedar cache|Port already in use|Deploy…|Port 6380 is occupied. Change only the selected host port to 6381, then choose Review deployment.|Review deployment|Loopback port 6381 passes the sample review. No stack was created.
Media apps|Connect to the intended application and review permissions. A changed identity or rotated key can invalidate a connection.|Cedar requests|Binding changed|Review connection|Leave the key blank. Set days to 0 and choose Review relink for a reference without expiry.|Review relink|Review the instance and port before approval. No key was entered and no live reference changed.
Windows|Compare stored and inherited preferences. User overrides take priority over machine values in new sessions. Machine changes need administrator approval.|Python UTF-8 mode|Machine on, user off|Edit|Select Unset to remove the user override, then choose Preview change.|Preview change|New sessions would inherit On from the machine. Existing processes keep their current environment.
Startup|Review the effect of delaying a service before changing how it starts. Check the rollback before approval.|Jellyfin on Cedar|Boot delay off|Preview|Select On for delayed startup and choose Preview change.|Preview change|Jellyfin would still start automatically, but clients might wait longer after boot. No service restarted.
Settings|Compare the saved scan interval with the observed value. Open the monitoring editor to preview a new interval.|Cedar scanner|Saved 60 s, observed 75 s|Edit|Enter 75 seconds and choose Preview change.|Preview change|The draft changes the scan interval from 60 to 75 seconds. In the live app, review the change before applying it.
Verification|Compare independent checks and their observation times. A listening socket does not prove that the application responds correctly.|Cedar web|HTTP 503|Inspect|The sample endpoint returned HTTP 503. Close this result to see the next sample check.|Close|The next request returned HTTP 200. Verify sustained health.
Backups|Choose a recovery destination and rehearse startup. Rotation permanently deletes the listed old copy only after verification.|Cedar archive|At copy limit|Inspect|Choose Check archive to rehearse recovery of this sample copy.|Check archive|Offline startup failed. Keep the old copy and investigate before rotating.
History|Check the receipt, current values and rollback scope. Restoring configuration cannot reverse completed external jobs or recover deleted data.|Cedar scanner|Interval changed to 75 s|Preview restore|Check that the interval goes from 75 to 60 seconds. Choose Approve this plan to restore the sample value.|Approve this plan|The scanner returned to 60 seconds. Revision 2 records the restore and revision 1 keeps the original change.
AI brief|Review the evidence behind a local AI explanation. Availability depends on the model and controller. Suggested causes require independent checks.|Cedar API|Elevated latency|AI brief|Choose All evidence (3) to check whether the slow HTTPS response came from the database.|All evidence (3)|E3 confirms a dependency. It gives no query times, so the cause of the delay is still unknown.
Alerts|Select Mute all for 1 hour. Incident tracking continues while notifications are muted.|Cedar HTTPS|Repeated notifications|Alerts on|Select End global mute to resume notifications early.|Muted|Alerts are on again. Enable Keep alerts in tray on close to receive notifications after closing the window.
Saved views|Filter by owner or component and save the selection. A saved view keeps the filter and uses the latest inventory when reopened.|Cedar services|Docker containers|Views|Name this filter Cedar services and choose Save as new.|Save as new|This view finds five Cedar containers. Reopening a saved view runs its filter against the latest inventory.
Administrator session|Request elevation for one supported change or up to one hour. Every protected change still requires review. End the session early when finished.|Cedar workstation|Admin session offline|Review session|Select End session to give up the sample broker’s remaining time.|End session|The simulated session ended. No Windows prompt was opened.
Preferences|Choose how this app looks and behaves. Infrastructure values are under Configuration.|Cedar workstation|Charts collapsed|Expand Overview charts|This changes only the default view for this profile.|Save|Overview will start expanded in this example. No live preferences changed.".Split('\n').Select(l=>l.Trim().Split('|')).ToArray();
    string GuideFile { get { return Path.Combine(DataFolder,"tour-progress.txt"); } }
    string Topic {
        get {
            if(Board!="") return Board;
            if(page=="Overview" || page=="Containers" || page=="Monitors") {
                if(brief.Focused) return "AI brief";
                if(alerts.Focused) return "Alerts";
            }
            if(views.Focused) return "Saved views";
            return page;
        }
    }
    int ResumePoint() {
        try {
            if(!File.Exists(GuideFile)) return -1;
            string saved=File.ReadAllText(GuideFile);
            return Array.FindIndex(Lessons,l=>l[0]==saved);
        } catch(IOException) { return -1; }
        catch(UnauthorizedAccessException) { return -1; }
    }
    void SaveTour(string value) {
        try { File.WriteAllText(GuideFile,value); }
        catch(IOException) { footer.Text="Could not save tour progress."; }
        catch(UnauthorizedAccessException) { footer.Text="Tour progress folder is read-only."; }
    }
    void OfferTour() {
        if(File.Exists(GuideFile) || initialIncident!=null || !Environment.UserInteractive) return;
        SaveTour("Offered");
        Practice(this,0,true);
    }
    void TourPicker() {
        using(var f=Sheet("Guided tours",238,false)) {
            int resume=ResumePoint();
            var title=Caption("Choose a section",Section,Ink);
            title.SetBounds(D(22),D(15),D(540),D(37));
            var select=new ComboBox {AccessibleName="Tour section",DropDownStyle=ComboBoxStyle.DropDownList,MaxDropDownItems=12};
            select.Items.AddRange(Lessons.Select(l=>PageName(l[0])).ToArray());
            select.SelectedItem=PageName(resume>=0?Lessons[resume][0]:Topic);
            if(select.SelectedIndex<0) select.SelectedIndex=0;
            select.SetBounds(D(22),D(62),D(360),D(32));
            var detail=Caption("",TextFont,Hint); detail.SetBounds(D(22),D(98),D(542),D(73));
            select.SelectedIndexChanged+=delegate { detail.Text=Lessons[select.SelectedIndex][1]; };
            detail.Text=Lessons[select.SelectedIndex][1];
            f.Controls.AddRange(new Control[]{title,select,detail});
            var section=Command(f,"Start section",394,58,172); Accent(section);
            section.DialogResult=DialogResult.OK;
            var full=Command(f,"Run full tour",22,181,144); full.DialogResult=DialogResult.Yes;
            var again=Command(f,"Resume tour",178,181,148); again.Visible=resume>=0; again.DialogResult=DialogResult.Retry;
            var close=Command(f,"Close",455,181,111); close.DialogResult=DialogResult.Cancel; f.CancelButton=close;
            var result=f.ShowDialog(this);
            if(result==DialogResult.OK) Practice(this,select.SelectedIndex,false);
            else if(result==DialogResult.Yes || result==DialogResult.Retry) Practice(this,result==DialogResult.Yes?0:resume,true);
        }
    }
    static string EditorTopic(string route) {
        switch(route) {
            case "config": case "compose": case "deploy": return "Compose";
            case "windows": case "wsl": case "watch": case "service": return "Windows";
            case "winget": case "vhdx": return "Maintenance review";
            case "guard": return "Monitors";
            case "startup": return "Startup";
            case "assistant": return "AI brief";
            case "media": case "connection": return "Media apps";
            case "latency": case "taskage": return "Monitors";
            case "power": case "memory": case "ram": case "restart": case "idle": return "Containers";
            case "path": case "environment": case "ollama": return "Environment";
            case "deploy/backup": case "compose/save-backup": return "Backups";
            default: return "Settings";
        }
    }
    void ContextHelp(Form owner,string topic,string explanation=null) {
        int index=Array.FindIndex(Lessons,l=>l[0]==topic);
        if(index<0) index=0;
        var lesson=Lessons[index];
        string text=String.IsNullOrWhiteSpace(explanation)?lesson[1]:explanation;
        if((topic=="Scheduled tasks" || topic=="Task verification") && explanation==null)
            text="State describes the task now. Last result belongs to an earlier request. Ctrl+T opens the timeline when events exist. Ctrl+Up or Ctrl+Down switches runs. Hover a result for its code. Use Alt+1 through Alt+9 for detail tabs.";
        if(topic=="Preferences" && explanation==null)
            text="Save applies display choices to your Windows profile. Revert restores your last save. Use Monitoring or Local AI to edit service settings in Configuration.";
        if(topic=="Topology map" && OverviewMap && explanation==null)
            text="F6 switches between map and list. Arrows move, Space selects and Enter opens. Use +/− to zoom, Ctrl+arrows to pan and Home to fit. Ctrl-drag or Shift+arrows swaps groups. Reset in the grouping menu. Alt+Left goes back.";
        using(var f=Sheet(PageName(lesson[0])+" help",184,false)) {
            var body=Caption(text,TextFont,Ink);
            body.SetBounds(D(22),D(14),D(542),D(98));
            f.Controls.Add(body);
            var tryIt=Command(f,"Try this section",22,126,166); Accent(tryIt);
            tryIt.DialogResult=DialogResult.OK;
            var close=Command(f,"Close",453,126,112);
            close.DialogResult=DialogResult.Cancel; f.CancelButton=close;
            if(f.ShowDialog(owner)==DialogResult.OK) Practice(owner,index,false);
        }
    }
    Obj TourData(string data) { return Json.Parse(data.Replace('\'','"').Replace("@now",Now.ToString(Inv))); }
    void SeedTour() {
        snapshot=TourData(@"{
          'scannedAt':@now,'effective':{'pollSeconds':60,'historyHours':24},
          'sources':{
            'Windows':{'nodes':{
              'host:cedar':{'name':'Cedar workstation','kind':'host','state':'online'},
              'task:copy':{'name':'Nightly copy','kind':'task','state':'ready','lastResult':0,'lastRun':'2026-01-02T02:00:00','nextRun':'2026-01-03T02:00:00'},
              'disk:archive':{'name':'Archive disk','kind':'drive','Size':536870912000,'FreeSpace':107374182400,'state':'online'},
              'script:copy':{'name':'Archive worker','kind':'script','analysis':'Parsed','path':'C:/Cedar/Archive.ps1','commandCount':14,'tryBlocks':1,'operations':['Copy']}},
              'samples':{'host:cedar':{'cpu':18,'memory':46}},'updateWatch':{'mode':'Enabled','restartPending':true}},
            'Docker':{'nodes':{
              'container:api':{'name':'Cedar API','kind':'container','state':'running','health':'healthy','restarts':0},
              'container:proxy':{'name':'Cedar proxy','kind':'container','state':'running','health':'healthy','restarts':0},
              'container:cache':{'name':'Cedar cache','kind':'container','state':'running','health':'healthy','restarts':1},
              'container:worker':{'name':'Cedar worker','kind':'container','state':'running','health':'healthy','restarts':2,'oomKilled':false},
              'container:db':{'name':'Cedar database','kind':'container','state':'running','health':'healthy','restarts':0}},
              'edgeEvidence':{'proxies to':'correlated','depends on':'configured'},'method':'Training data',
              'edges':[{'a':'container:proxy','b':'container:api','relation':'proxies to'},
                {'a':'container:api','b':'container:db','relation':'depends on'},
                {'a':'container:worker','b':'container:api','relation':'depends on'},
                {'a':'container:api','b':'container:cache','relation':'depends on'}]},
            'Kuma':{'nodes':{'monitor:1':{'name':'Cedar HTTPS','kind':'monitor','check':'http','state':'up','intervalSeconds':60,'pingMs':520,'latencyKey':'cedar','heartbeat':@now}}},
            'Events':{'nodes':{'event:copy':{'name':'Archive audit','kind':'execution','state':'started','lastEvent':@now,'retainedRuns':1,'failedRuns':0}}},
            'WUD':{'nodes':{'update:api':{'name':'Cedar updater','kind':'update','state':'blocked','policy':'Manual'}}},
            'AWAC':{'nodes':{'device:1':{'name':'Cedar encoder','kind':'device','state':'active'}}},
            'Stats':{'samples':{}},'Network':{'durationMs':125,'nodes':{'port:8443':{'name':'Cedar proxy 8443','kind':'listener','state':'listening'}}}},
          'incidents':[{'id':1,'source':'Latency','name':'Cedar HTTPS','uid':'monitor:1','opened':@now,'last_seen':@now,'symptom':'Three slow checks'}],
          'summaries':{},'trends':{},'events':[{'sequence':1,'name':'Cedar API','observed':@now,'source':'Docker','change':'Restarted'}],
          'dependencies':[{'uid':'container:api','consumers':['container:proxy','container:worker'],'collectors':['Docker'],'relations':['proxies to','depends on']}] }");
        nodes.Clear(); owners.Clear();
        foreach(var source in Sources) {
            var data=(Obj)source.Value;
            data["observed"]=Now;
            foreach(var item in data.Map("nodes")) {
                nodes[item.Key]=item.Value; owners[item.Key]=source.Key;
                if(source.Key!="Docker") continue;
                bool hot=item.Key=="container:api";
                ((Obj)item.Value)["limits"]=new Obj{{"memory",268435456}};
                Stats.Map("samples")[item.Key]=new Obj{{"usedBytes",(hot?246:64)*1048576},{"cpu",hot?21:4},{"memory",hot?96:25},{"usage",hot?"246MiB / 256MiB":"64MiB / 256MiB"}};
                snapshot.Map("summaries")[item.Key]=TourData("{'score':98,'reliability':{'running':{'passed':59,'total':60},'probe':{'passed':58,'total':60}}}");
                snapshot.Map("trends")[item.Key]=TourReadings(item.Key,900,Now);
            }
        }
    }
    object[] TourReadings(string id,int seconds,double end) {
        bool latency=id=="monitor:1",hot=id=="container:api";
        return Enumerable.Range(0,seconds/60+1).Select(i=>{
            int ago=seconds/60-i;
            if(latency) return new object[]{end-ago*60,ago<3?520-ago*35:75+ago%7*4,"up"};
            return new object[]{end-ago*60,ago==30?92:18+ago%11,hot?Math.Max(65,96-ago*2):46+ago%7};
        }).ToArray();
    }
    Obj TourHardware(int seconds) {
        double end=page=="Overview"?snapshot.Num("scannedAt"):Now;
        var points=TourReadings("host:cedar",seconds,end).Cast<object[]>().Select((r,i)=>{
            int load=Convert.ToInt32(r[1]);
            return new Obj {{"at",r[0]},{"cpu",load},{"memory",r[2]},
                {"gpu",load-5},{"gpuTemp",40+load/3},{"gpuPower",30+load*2},
                {"memoryBusy",load/2},{"vram",2400+load*12},{"cpuTemp",37+load/2},{"cpuPower",10+load},
                {"download",load*52000},{"upload",10000*(i%8)},
                {"receive",load*6000},{"send",1000*(i%8)},{"read",load*5000},{"write",(i%5)*21000},
                {"rxPackets",load*5},{"txPackets",i%8},{"rxDropped",0},{"txDropped",i%15==0?1:0},
                {"rxErrors",0},{"txErrors",0},
                {"read 0 C:",load*1500000},{"read 1 D:",(i%7)*4300000},
                {"write 0 C:",(i%5)*2100000},{"write 1 D:",load*720000}};
        }).ToArray();
        return new Obj {{"end",end},{"points",points}};
    }
    Obj TourSection() {
        switch(page=="Operations"?Board:page) {
            case "Docker activity": return TourData("{'events':[{'uid':'container:worker','sequence':1,'action':'die','observed':@now,'received':@now,'delayMs':14}]}");
            case "Maintenance review": return TourData("{'baseline':'Review','tasks':{'windows':@now,'runner':'Ready'},'unresolved':1,'checked':@now}");
            case "Environment": return TourData("{'rows':[{'uid':'container:api','owner':'Cedar API','key':'TZ','source':'environment','observed':'UTC','declared':'Asia/Amman','status':'Differs','declarations':[{'path':'shared.env','scope':'env_file','rank':'Overridden','value':'UTC'},{'path':'compose.yaml','scope':'environment','rank':'Highest observed','value':'Asia/Amman'}],'access':'Draft','review':true}]}");
            case "Settings": return TourData("{'rows':[{'adapter':'settings','scope':'User','owner':'Visualizer','key':'pollSeconds','target':'monitoring','access':'Edit','stored':60,'effective':75,'review':true,'status':'Drift'}]}");
            case "History": return TourData("{'receipts':[{'id':1,'target':'Monitoring','approved':@now,'actor':'Cedar operator','outcome':'Verified','before':{'pollSeconds':60},'after':{'pollSeconds':75}}]}");
            case "Compose": return TourData("{'compose/cedar/cache':{'observed':{'TZ':'UTC'},'fileValues':{'TZ':'UTC'},'policy':'ManualRegistry','uid':'container:cache'}}");
            case "Windows": return TourData("{'rows':[{'target':'user/PYTHONUTF8','key':'PYTHONUTF8','scope':'user','user':'0','machine':'1','effective':'0','effectiveSource':'User','choices':['0','1']}]}");
            case "Startup": return TourData("{'rows':[{'target':'startup/cedar','title':'Jellyfin on Cedar','setting':'delayed','enabled':false,'idle':true,'publisher':'Cedar','state':'Idle'}]}");
            case "Media apps": return TourData("{'apps':[{'app':'seerr','version':'3.5','localAvailable':true,'connection':{'state':'Binding changed','containerKey':true,'deadline':"+(Now+86400*30).ToString(Inv)+"}}]}");
            case "Verification": return TourData("{'checked':@now,'checks':{'web':{'name':'Cedar web','review':true,'status':'Failed','source':'Docker','observed':@now,'detail':'HTTP 503'}}}");
            case "Backups": return TourData("{'count':1,'size':1048576,'limits':{'values':{'backupCount':1,'backupMiB':64}},'rows':[{'name':'homelab-cedar.dpapi','modified':@now,'size':1048576}]}");
            default: return new Obj();
        }
    }
    sealed class TourShade : Control {
        public TourShade() { DoubleBuffered=true; TabStop=false; }
        protected override void Dispose(bool disposing) {
            if(disposing && BackgroundImage!=null) BackgroundImage.Dispose();
            base.Dispose(disposing);
        }
    }
    TourShade shade;
    Panel coach;
    Control tourTarget;
    bool tourLayoutPending;
    void PositionCoach() {
        if(shade==null || IsDisposed || tourLayoutPending || !IsHandleCreated) return;
        tourLayoutPending=true;
        BeginInvoke(new Action(delegate {
            tourLayoutPending=false;
            if(IsDisposed || shade.IsDisposed || tourTarget==null || Width<1 || Height<1) return;
            var editor=practiceEditor!=null && !practiceEditor.IsDisposed?practiceEditor:null;
            bool inspection=editor!=null && PracticeRoute=="inspect";
            bool viewsLesson=editor!=null && PracticeRoute=="views";
            var reopen=viewsLesson?editor.Controls.OfType<Button>().FirstOrDefault(b=>b.Text=="Open view" && b.Enabled):null;
            var target=editor==null || lessonStep==2?tourTarget:reopen??editor.Controls.OfType<Button>().First(b=>b.Text==Lesson[6]);
            if(target.IsDisposed) return;
            if(editor!=null && lessonStep!=2) editor.ScrollControlIntoView(target);
            var editBox=editor==null?null:PracticeRoute=="admin"?editor.Controls["SessionState"]:editor.Controls.Cast<Control>().First(c=>c.Visible && c.Enabled &&
                (inspection || page=="History" || PracticeRoute=="brief"?c is Table:viewsLesson?c.AccessibleName=="View name":
                    c is TextBoxBase && !((TextBoxBase)c).ReadOnly || c is NumericUpDown || c is ComboBox));
            shade.Bounds=Bounds;
            var focusControls=new System.Collections.Generic.List<Control>();
            if(target!=tourNext) focusControls.Add(target);
            if(editBox!=null) focusControls.Add(editBox);
            if(editor!=null) focusControls.AddRange(editor.Controls.OfType<Label>().Select(l=>l.Tag).OfType<Control>());
            if(inspection && lessonStep==2) {
                focusControls.Add(editor.Controls.OfType<Button>().First(b=>b.Text==Lesson[6]));
            } else if(editor==null) {
                if(page=="Overview") {
                    if(lessonStep==2) {
                        focusControls.Add(chartScroll);
                        focusControls.Add(hardware);
                    } else focusControls.Add(halves[0]);
                } else if(page=="Topology map") {
                    focusControls.Add(mapCenter);
                    if(lessonStep>0) focusControls.AddRange(links.Cast<Button>().Where(b=>b.Visible));
                } else if(page=="Preferences") {
                    focusControls.Add(preferences.Controls.Cast<Control>().First(c=>c.Text==Lesson[4]));
                } else if(Lesson[0]=="Alerts") {
                    if(lessonStep==2) focusControls.Add(alerts);
                } else if(grid.Visible) focusControls.Add(grid);
            }
            var queue=new System.Collections.Generic.Queue<Control>();
            queue.Enqueue(this);
            while(queue.Count>0) {
                var parent=queue.Dequeue();
                foreach(Control child in parent.Controls) {
                    child.TabStop=focusControls.Contains(child) && !(child is Label) && !(child is TextBoxBase && ((TextBoxBase)child).ReadOnly);
                    if(child.HasChildren) queue.Enqueue(child);
                }
            }
            var focus=Rectangle.Empty;
            var mask=new Region(ClientRectangle);
            var image=new Bitmap(Width,Height);
            DrawToBitmap(image,ClientRectangle);
            using(var g=Graphics.FromImage(image))
            using(var tint=new SolidBrush(Color.FromArgb(lessonStep==2?118:172,0,0,0)))
            using(var border=new Pen(Amber,D(2))) {
                g.FillRectangle(tint,ClientRectangle);
                foreach(var control in focusControls.Distinct()) {
                    var bounds=RectangleToClient(control.RectangleToScreen(control.ClientRectangle));
                    if(editor!=null) {
                        var label=editor.Controls.OfType<Label>().FirstOrDefault(l=>l.Tag==control);
                        if(label!=null) bounds=Rectangle.Union(bounds,RectangleToClient(label.RectangleToScreen(label.ClientRectangle)));
                    }
                    if(control==grid && grid.CurrentRow!=null && Lesson[0]!="Saved views") {
                        var row=grid.GetRowDisplayRectangle(grid.CurrentRow.Index,false);
                        bounds.Height=Math.Min(bounds.Height,row.Bottom);
                    }
                    bounds.Intersect(ClientRectangle);
                    if(bounds.IsEmpty) continue;
                    focus=focus.IsEmpty?bounds:Rectangle.Union(focus,bounds);
                    bounds.Inflate(D(2),D(2));
                    mask.Exclude(bounds); g.DrawRectangle(border,bounds);
                }
            }
            var old=shade.BackgroundImage;
            shade.BackgroundImage=image;
            if(old!=null) old.Dispose();
            shade.Region=mask;
            int w=Math.Min(D(358),Width-D(28));
            int h=TextRenderer.MeasureText(tourHint.Text,TextFont,new Size(w-D(34),0),TextFormatFlags.WordBreak).Height+D(32);
            int x=Math.Max(D(12),Math.Min(Width-w-D(12),focus.Left+(focus.Width-w)/2));
            int y=focus.Bottom+D(12)+h<=Height?focus.Bottom+D(12):focus.Top-D(12)-h;
            if(y<D(8)) y=Height-h-D(10);
            if(target==alerts) { x=Math.Max(D(12),Math.Min(focus.Left-D(12),Width-D(300))-w); y=focus.Top; }
            if(inspection) y=Math.Min(Height-h-D(10),focus.Bottom+D(12));
            else if(PracticeRoute=="admin" || PracticeRoute=="media") y=focus.Bottom+D(12);
            else if(editor!=null && page!="History" && PracticeRoute!="brief" && (focus.Left>=w+D(24) || Width-focus.Right>=w+D(24))) {
                x=Width-focus.Right>=w+D(24)?focus.Right+D(12):focus.Left-w-D(12); y=focus.Bottom-h;
            }
            coach.SetBounds(Math.Min(Width-w-D(10),x),Math.Max(D(8),Math.Min(Height-h-D(8),y)),w,h);
            tourHint.SetBounds(D(15),D(10),w-D(30),h-D(20));
            shade.BringToFront(); coach.BringToFront();
        }));
    }

    Panel tourHost;
    Form practiceEditor;
    int lessonIndex,lessonStep;
    bool wholeTour;
    Label tourHint;
    Button tourNext,tourBack;
    ComboBox tourSection;
    Action<bool> endTour;
    string[] Lesson { get { return Lessons[lessonIndex]; } }

    void Practice(Form owner,int index,bool full) {
        if(training || tourHost!=null) return;
        var original=owner.Bounds;
        var prior=owner.ActiveControl;
        var accept=owner.AcceptButton; var cancel=owner.CancelButton;
        var background=owner.Controls.Cast<Control>().Where(c=>c.Visible).ToArray();
        var sample=new Dashboard(true) {TopLevel=false,FormBorderStyle=FormBorderStyle.None,MinimumSize=Size.Empty,
            Dock=DockStyle.Fill,wholeTour=full,lessonIndex=index};
        var frame=tourHost=new Panel {BackColor=Paper,Bounds=owner.ClientRectangle,Anchor=AnchorStyles.Left|AnchorStyles.Right|AnchorStyles.Top|AnchorStyles.Bottom};
        var strip=new Panel {BackColor=Header,Dock=DockStyle.Bottom,Height=D(50)};
        var badge=Caption("Training · Sample data",Strong,Amber);
        var sections=sample.tourSection=new ComboBox{AccessibleName="Tour section",DropDownStyle=ComboBoxStyle.DropDownList,MaxDropDownItems=12};
        sections.Items.AddRange(Lessons.Select(l=>PageName(l[0])).ToArray());
        sections.SelectionChangeCommitted+=delegate { sample.StartLesson(sections.SelectedIndex); };
        var hint=sample.tourHint=Caption("",TextFont,Ink);
        var back=sample.tourBack=ActionButton("Back");
        var next=sample.tourNext=ActionButton("Next"); Accent(next);
        var pause=ActionButton("Pause"); pause.Visible=full;
        var skip=ActionButton("Skip"); skip.Visible=full;
        var exit=ActionButton("Exit tour");
        strip.Controls.AddRange(new Control[]{badge,sections,back,next,pause,skip,exit});
        sample.shade=new TourShade();
        sample.coach=new Panel {BackColor=Header};
        sample.coach.Paint+=delegate(object sender,PaintEventArgs args) {
            using(var edge=new Pen(Amber,D(2))) args.Graphics.DrawLine(edge,1,0,1,sample.coach.Height);
        };
        sample.coach.Controls.Add(hint);
        sample.Resize+=delegate { sample.PositionCoach(); };
        hint.TextChanged+=delegate { sample.PositionCoach(); };
        strip.Resize+=delegate {
            int w=strip.ClientSize.Width;
            badge.SetBounds(D(20),D(8),D(171),D(34));
            sections.SetBounds(D(197),D(11),Math.Min(D(275),w-D(678)),D(30));
            exit.SetBounds(w-D(113),D(8),D(93),D(34));
            next.SetBounds(w-D(208),D(8),D(87),D(34));
            back.SetBounds(w-D(295),D(8),D(79),D(34));
            skip.SetBounds(w-D(376),D(8),D(73),D(34));
            pause.SetBounds(w-D(463),D(8),D(79),D(34));
        };
        FormClosingEventHandler closing=null;
        sample.endTour=finished=>{
            if(tourHost==null) return;
            if(full) SaveTour(finished?"Closed":sample.Lesson[0]);
            owner.FormClosing-=closing;
            owner.AcceptButton=accept; owner.CancelButton=cancel;
            sample.Close(); frame.Dispose(); tourHost=null;
            if(owner!=this) owner.Bounds=original;
            foreach(var c in background) if(!c.IsDisposed) c.Show();
            if(prior!=null && prior.CanFocus) prior.Focus();
            if(owner==this) { Arrange(); Reload(true); }
        };
        closing=delegate(object s,FormClosingEventArgs e) {
            if(e.CloseReason==CloseReason.UserClosing){ e.Cancel=true; sample.endTour(false); }
        };
        owner.FormClosing+=closing;
        pause.Click+=delegate { sample.endTour(false); };
        exit.Click+=delegate { sample.endTour(true); };
        EventHandler advance=delegate {
            if(!full || sample.lessonIndex+1==Lessons.Length) sample.endTour(true);
            else sample.StartLesson(sample.lessonIndex+1);
        };
        next.Click+=advance; skip.Click+=advance;
        back.Click+=delegate {
            if(sample.lessonStep>0) {
                int step=sample.lessonStep;
                sample.StartLesson(sample.lessonIndex);
                if(step==2) {
                    if(sample.Lesson[0]=="Alerts") {
                        sample.notifications.mutes[""]=Now+3600; sample.AlertLabel(); sample.TourAction();
                    } else if(sample.page=="Overview") sample.ranges[0].PerformClick();
                    else if(sample.page=="Topology map") sample.FocusMap("container:api");
                    else sample.TourAction();
                }
            }
            else if(full && sample.lessonIndex>0) sample.StartLesson(sample.lessonIndex-1);
        };
        owner.AcceptButton=null; owner.CancelButton=null;
        foreach(var c in background) c.Hide();
        if(owner!=this) { owner.Bounds=Bounds; frame.Bounds=owner.ClientRectangle; }
        owner.Controls.Add(frame); frame.BringToFront();
        frame.Controls.Add(sample); frame.Controls.Add(strip); frame.Controls.Add(sample.shade); frame.Controls.Add(sample.coach);
        sample.Show(); sample.StartLesson(index);
    }
    void TourNavigate(string key) {
        int target=Array.FindIndex(Lessons,l=>l[0]==(key=="Operations"?board.Text:key));
        if(target>=0) StartLesson(target);
    }
    void StartLesson(int index) {
        if(practiceEditor!=null) { practiceEditor.Dispose(); practiceEditor=null; }
        lessonIndex=index; lessonStep=0;
        tourSection.SelectedIndex=index;
        SeedTour();
        notifications=new AlertSession {scope=Lesson[0]=="Alerts"?"All":""};
        string key=Lesson[0];
        if(board.Items.Contains(key)) { board.SelectedItem=key; key="Operations"; }
        else if(key=="Administrator session") key="Windows";
        else if(key=="Alerts") key="Incidents";
        else if(key=="Saved views") key="Inventory";
        else if(key=="AI brief") key="Containers";
        if(key=="Operations" && Board=="Collectors") Sources.Map("Network")["error"]="Listener timeout";
        status.Text="Training   ·   "+(index+1)+" / "+Lessons.Length;
        status.ForeColor=Amber;
        rangeIndex=2; focusId="container:proxy"; trail.Clear();
        Navigate(key,ownerId:key=="Settings"?"settings":key=="Environment"?"container:api":"",
                 selectId:key=="Inventory" || key=="Containers"?"container:api":Lesson[0]=="Service reliability"?"container:worker":
                 Lesson[0]=="Collectors"?"source/Network":Lesson[0]=="Windows"?"user/PYTHONUTF8":"",direct:key=="Topology map");
        if(Lesson[0]=="Alerts") AlertLabel();
        TourPrompt();
    }
    void TourActions() {
        foreach(var b in new[]{secondary,environment,serviceAlerts,impact,review,searchPath,brief,views,inputs,alerts,editFile,testProbe,ownerList}) b.Visible=false;
        inputs.Visible=page=="Compose" && lessonStep==0;
        inputs.Text="Deploy…"; inputs.Enabled=true;
        alerts.Visible=Lesson[0]=="Alerts";
        primary.Visible=!alerts.Visible && page!="Overview" && page!="Topology map" && page!="Compose" && lessonStep<2 && Lesson[lessonStep==0?4:6]!="Refresh";
        primary.Text=Lesson[lessonStep==0?4:6]; primary.Enabled=true;
        refresh.Enabled=primary.Text=="Refresh" && lessonStep<2;
    }
    void TourPrompt() {
        TourActions();
        tourBack.Enabled=lessonStep>0 || wholeTour && lessonIndex>0;
        tourNext.Text=wholeTour && lessonIndex<Lessons.Length-1?"Next":"Finish";
        tourNext.Enabled=lessonStep==2;
        string prompt=lessonStep==0?Lesson[1]:Lesson[lessonStep==1?5:7];
        if(lessonStep<2) {
            string action=Lesson[lessonStep==0?4:6];
            if((page=="Overview" || page=="Compose" || PracticeRoute!="") && lessonStep==1) prompt=Lesson[5];
            else if(page=="Overview" && lessonStep==0) prompt="Choose 15m above the charts to check recent CPU usage.";
            else if(page=="Topology map" && lessonStep==0) prompt="Select Cedar API on the right to follow the proxy’s outgoing connection.";
            else prompt="Choose "+action+".  "+prompt;
        }
        tourHint.Text=prompt;
        Arrange();
        Control target=lessonStep==2?tourNext:Lesson[0]=="Alerts"?alerts:page=="Preferences"?preferences.Controls.Cast<Control>().First(c=>c.Text==Lesson[lessonStep==0?4:6]):page=="Compose"?inputs:page=="Overview"?ranges[lessonStep]:
            page=="Topology map"?(lessonStep==0?links[1,0]:trace):refresh.Enabled?refresh:primary;
        foreach(var b in ranges.Concat(new[]{refresh,trace,links[1,0],primary,inputs})) {
            b.FlatAppearance.BorderSize=ranges.Contains(b) || b==primary?0:1;
            b.FlatAppearance.BorderColor=b==target?Amber:Line;
        }
        tourTarget=target;
        if(page=="Preferences" && target!=tourNext) preferences.ScrollControlIntoView(target);
        target.Focus();
        PositionCoach();
    }
    string PracticeRoute {
        get { return Lesson[4]=="Inspect"?"inspect":Lesson[0]=="Administrator session"?"admin":Lesson[0]=="Media apps"?"media":
            Lesson[0]=="Monitors"?"latency":Lesson[0]=="Container resources"?"ram":Lesson[0]=="Settings"?"settings":Lesson[0]=="Saved views"?"views":
            Lesson[0]=="Windows"?"windows":Lesson[0]=="Startup"?"startup":Lesson[0]=="History"?"history":Lesson[0]=="AI brief"?"brief":""; }
    }
    void TourAction() {
        if(lessonStep==2) return;
        if(Lesson[0]=="Alerts") {
            if((notifications.Until("")>Now)!=(lessonStep==0)) return;
            lessonStep++; TourPrompt(); return;
        }
        if(page=="Overview" && rangeIndex!=lessonStep) return;
        if(page=="Topology map" && focusId!="container:api") { tourHint.Text="Select Cedar API in the map first."; return; }
        if(lessonStep==1 && practiceEditor!=null && !practiceEditor.IsDisposed) return;
        lessonStep++;
        if((page=="Compose" || PracticeRoute!="") && lessonStep==1) {
            TourPrompt();
            if(page=="Compose") practiceEditor=DeploymentSheet();
            else if(PracticeRoute=="admin") practiceEditor=AdminSheet();
            else if(PracticeRoute=="media") practiceEditor=ConnectionSheet(Selected.record);
            else if(PracticeRoute=="inspect") {
                practiceEditor=InspectionSheet(Selected);
                var target=practiceEditor.Controls.OfType<Button>().First(b=>b.Text==Lesson[6]);
                foreach(var b in practiceEditor.Controls.OfType<Button>()) {
                    if(!(b.Tag is Table) && b!=target) b.Hide();
                    b.Enabled=b==target;
                }
                practiceEditor.CancelButton=null;
                target.Click+=delegate {
                    if(lessonStep==2) { ((Table)target.Tag).Focus(); return; }
                    if(page=="Verification" || page=="Backups") { practiceEditor.Dispose(); TourAction(); }
                    else { lessonStep=2; TourPrompt(); }
                };
                practiceEditor.Shown+=delegate { target.Focus(); };
            }
            else if(PracticeRoute=="views") practiceEditor=ViewSheet("");
            else if(PracticeRoute=="brief") practiceEditor=BriefSheet("container:api");
            else if(PracticeRoute=="history") {
                var original=Selected.record;
                var plan=new Obj{{"revision",original.Get("id")},{"before",original.Map("after")},{"values",original.Map("before")}};
                practiceEditor=ApprovalSheet("Restore visualizer preferences","settings",new Obj{{"plan",plan}},
                    "Restore the sample scan interval. Existing receipts stay in History.");
            }
            else if(PracticeRoute=="windows" || PracticeRoute=="startup")
                practiceEditor=EditorSheet(Selected,PracticeRoute,"","Edit",null,null);
            else {
                string id=PracticeRoute=="ram"?"container:api":PracticeRoute=="latency"?"monitor:1":"monitoring";
                var record=PracticeRoute=="settings"?TourData("{'values':{'pollSeconds':60},'schema':{'pollSeconds':{'label':'Seconds between scans','min':30,'max':600}}}"):nodes.Map(id);
                practiceEditor=EditorSheet(new Entry{id=id,record=record,cells=new[]{Lesson[2]}},PracticeRoute,"","Edit",null,null);
            }
            practiceEditor.TopLevel=false; practiceEditor.FormBorderStyle=FormBorderStyle.None;
            practiceEditor.AutoScroll=true; practiceEditor.Dock=DockStyle.Fill;
            var previous=content.Controls.Cast<Control>().Where(c=>c.Visible).ToArray();
            foreach(var c in previous) c.Hide();
            practiceEditor.Disposed+=delegate {
                if(!Disposing && !IsDisposed) foreach(var c in previous) if(!c.IsDisposed) c.Show();
            };
            content.Controls.Add(practiceEditor); practiceEditor.BringToFront(); practiceEditor.Show(); PositionCoach();
            return;
        }
        if(Lesson[0]=="Incidents") {
            var report=snapshot.Rows("incidents").First();
            report["acknowledged"]=Now;
            if(lessonStep==2) { report["ended"]=Now; report["outcome"]="Recovered"; }
        }
        if(lessonStep==2) {
            switch(Lesson[0]) {
                case "Container resources": Stats["pressure"]=TourData("{'container:api':{'after':{'threshold':85,'required':3,'limit':268435456}}}"); break;
                case "Monitors": Sources.Map("Kuma")["latency"]=TourData("{'monitor:1':{'after':{'milliseconds':400,'required':3,'binding':'cedar'},'status':'Monitoring'}}"); break;
                case "Verification": extra.Map("checks").Map("web")["review"]=false; extra.Map("checks").Map("web")["status"]="Passed"; extra.Map("checks").Map("web")["detail"]="HTTP 200"; reviewOnly=false; break;
                case "Settings": var setting=extra.Rows("rows").First(); setting["stored"]=75; setting["status"]="Matches"; break;
                case "History":
                    var original=extra.Rows("receipts").First();
                    var restored=new Obj(original);
                    restored["id"]=2; restored["approved"]=Now;
                    restored["before"]=original.Map("after"); restored["after"]=original.Map("before");
                    extra["receipts"]=new object[]{restored,original};
                    restoreSelection="2";
                    break;
                case "Backups": extra.Rows("rows").First()["result"]=TourData("{'failed':true,'startup':{'status':'Failed'}}"); break;
            }
        }
        if(page!="Overview" && page!="Topology map") Populate();
        TourPrompt();
    }
}
