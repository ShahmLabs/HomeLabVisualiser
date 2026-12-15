using System;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Windows.Forms;

partial class Dashboard {
    readonly Button guide=ActionButton("?"), tours=ActionButton("Tours");
    bool training;
    static readonly string[][] Lessons=@"Overview|Start with an open incident. Compare the last scan with current health before acting. Select a resource chart to inspect its time range.|Cedar API|Two failed checks|Inspect|The proxy is healthy. Both failures came from the API probe.|Refresh|The next sample passed. Confirm recovery in Incidents.
Containers|Select a container to compare memory, restart history and health. Manage can interrupt clients. Check the dependencies first.|Cedar API|Memory near its limit|Inspect|The API reached 246 of 256 MiB. Its database is healthy.|Check impact|Two services rely on the API. Schedule a window before restarting.
Monitors|Choose a Kuma monitor to inspect heartbeats and latency. Local latency rules open Visualizer incidents. They leave Kuma configuration unchanged.|Cedar HTTPS|Three slow checks|Latency alert|The proposed limit is 400 ms over three samples.|Review|A 520 ms sample alone would not raise an incident.
Incidents|Open a symptom and check the evidence time. Acknowledging changes local tracking. Only healthy evidence closes the incident automatically.|Cedar HTTPS|Open|Acknowledge|Acknowledged. The failed heartbeat still needs attention.|Refresh|A new healthy heartbeat closes the sample incident.
Inventory|Find a host, listener or service. Inspect its owner and collection time. A stale listener cannot prove what owns a port today.|Cedar host|Port 8443|Inspect|The listener belongs to the Cedar proxy.|Topology map|The proxy forwards traffic to Cedar API.
Topology map|Select a node to trace its connections. Use Expanded to separate nodes. Links may be inferred, so check their evidence before troubleshooting.|Cedar proxy|Two nearby nodes|Expand|The API and its database appear separately.|Check impact|Stopping the proxy would interrupt clients. The database would keep running.
Scheduled tasks|Compare next run, last exit code and trigger. A successful task launch alone does not prove the job finished.|Nightly copy|Last result 0|Inspect|The job ran at 02:00 and exited at 02:04.|Task verification|A matching completion event confirms that run.
Task verification|Match task definitions with scheduler events. Missing event history leaves a coverage gap.|Archive audit|No completion seen|Inspect|The last retained event shows a start only.|Refresh|A completion now matches the same run ID.
Maintenance review|Review maintenance locks and upcoming work before changing services. Busy workloads can delay updates or cleanup.|Nightly cleanup|Overlapping backup|Check impact|The backup occupies the first 20 minutes of this window.|Review schedule|A later candidate clears the known overlap. No task moved.
Workloads|Check workload activity before restarting a shared dependency. A running process alone does not prove useful progress.|Cedar encoder|Worker active|Inspect|A new segment finished 30 seconds ago.|Dependencies|The worker is using shared storage. Wait before disconnecting it.
WUD updates|Compare the last report with the next scheduled run. A timing change can avoid a conflict but cannot clear a failed report.|Cedar updater|Preflight blocked|Inspect|A running backup blocked the last attempt.|Review timing|The next attempt follows the backup. Check a fresh report afterward.
Container resources|Use recent samples to set a RAM alert. An alert changes notification behavior without raising Docker limits.|Cedar cache|224 MiB of 256 MiB|Review alert|A threshold of 85% requires repeated high readings.|Check impact|The container keeps its original 256 MiB limit.
Service reliability|Compare restart count, uptime and exits. Check for evidence of an out-of-memory exit before changing a memory limit.|Cedar queue|Two restarts|Inspect|A memory event preceded the latest exit.|History|The limit was lowered yesterday. Review that change first.
Dependencies|Follow a service to its dependencies and dependents. Verify the source of each relationship before planning downtime.|Cedar API|Depends on storage|Check impact|Storage downtime affects both the API and its worker.|Inspect|A mounted volume confirms that relationship.
Storage and backups|Check available space, disk identity and the latest verified backup. A second folder on the same disk shares its failure risk.|Archive disk|Low free space|Inspect|The current backup and source share a physical disk.|Backups|Choose a different disk and verify recovery before rotation.
Scripts|Review the script path, owner and file fingerprint. Static analysis cannot prove execution or success.|Archive worker|Script changed|Inspect|The worker hash differs from its previous scan.|Recent changes|The task definition still points at the same file.
Recent changes|Compare the change time with the reported symptom. Nearby events can suggest a cause without proving it.|Cedar API|Health changed|Inspect|An image replacement preceded the failure.|History|No Visualizer receipt matches. Check the external owner.
Docker activity|Inspect container events and stream coverage. A gap in the event stream can hide a restart.|Cedar worker|Exited|Inspect|The worker exited with code 1.|Refresh|A new start event arrived. Check health separately.
Collectors|Review freshness and scan cost. When a collector fails, its last known data may remain visible.|Cedar network|Stale|Inspect|The listener scan timed out. Old owners may have changed.|Refresh|A current scan confirms the new listener owner.
Environment|Compare machine, user and Compose inputs. A saved value may only reach a new process or recreated container. Keep secrets out of drafts.|Cedar API|TZ differs|Compare scopes|The service override takes priority over the shared input.|Check impact|Changing only the shared value leaves this service unchanged.
Compose|Review an imported stack name, ports, volumes and health checks. Deployment may replace containers. Check storage and rollback first.|Cedar cache|Port already in use|Review|Port 6380 is occupied. Deployment is blocked.|Change port|Loopback port 6381 passes the sample review. No stack was created.
Media apps|Connect to the intended application and review permissions. A changed identity or rotated key can invalidate a connection.|Cedar requests|Binding changed|Review connection|Compare the new instance and port before replacing the reference.|Review relink|The sample reference now matches. Preferences stayed unchanged.
Windows|Compare stored and inherited preferences. Machine changes need administrator approval. Stored update policy cannot guarantee restart behavior.|Cedar workstation|Restart pending|Inspect|Policy matches. Windows still reports a pending restart.|Policy values|Automatic downloads are enabled. No restart was requested by the tour.
Startup|Compare the current trigger with the proposed time or boot delay. Check the next scheduled run and review the rollback before approval.|Cedar updater|07:00 overlaps backup|Edit times|The preview moves the daily run to 08:30.|Review|The example trigger is clear. The original time remains available in History.
Settings|Find an owner, compare desired and observed values, then review a precise change. Adopting a value changes local tracking only.|Cedar scanner|Desired 60 s, observed 75 s|Review|Adopt would accept the observed 75-second interval.|Adopt observed|Local tracking matches. The scanner was never restarted.
Verification|Compare independent checks and their observation times. A listening socket does not prove that the application responds correctly.|Cedar web|HTTP 503|Inspect|The port accepts connections but the service is unavailable.|Test probe|The next request returned HTTP 200. Verify sustained health.
Backups|Choose a recovery destination and rehearse startup. Rotation permanently deletes the listed old copy only after verification.|Cedar archive|At copy limit|Review rotation|The oldest sample copy is marked for removal after verification.|Verify recovery|Offline startup failed. Rotation stopped and the old copy was kept.
History|Check the receipt, current values and rollback scope. Restoring configuration cannot reverse completed external jobs or recover deleted data.|Cedar scanner|Interval changed to 75 s|Preview restore|The stored value still matches. The earlier interval was 60 seconds.|Restore|The simulated scanner returned to 60 seconds and recorded a new receipt.
AI brief|Review the evidence behind a local AI explanation. Availability depends on the model and controller. Suggested causes require independent checks.|Cedar API|Elevated latency|AI brief|The sample summary suggests database contention.|Inspect evidence|No database timing was collected. The cause remains unconfirmed.
Alerts|Choose which incidents generate notifications. Muting affects alerts only. Enable tray alerts explicitly to keep them active after closing.|Cedar warning|Repeated notifications|Mute for one hour|Notifications are suppressed. Incident tracking continues.|Resume alerts|Future alerts can appear again.
Saved views|Filter by owner or component and save the selection. A saved view keeps the filter and uses the latest inventory when reopened.|Cedar services|Four matching rows|Save view|The filter was saved as Cedar services.|Open view|Five services now match the same filter.
Administrator session|Request elevation for one supported change or up to one hour. Every protected change still requires review. End the session early when finished.|Cedar workstation|Admin session offline|Review session|The example grants only supported actions for one hour.|End session|The simulated session ended. No Windows prompt was opened.".Split('\n').Select(l=>l.Trim().Split('|')).ToArray();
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
        using(var f=Sheet("Welcome to Homelab Visualizer",211,false)) {
            var title=Caption("Explore a sample homelab",Section,Ink);
            title.SetBounds(D(22),D(14),D(540),D(36));
            var note=Caption("Practice a health check, review a change and try a rollback. All examples use fictional services. Pause anytime or return through Settings → Tours.",TextFont,Hint);
            note.SetBounds(D(22),D(55),D(540),D(78));
            f.Controls.AddRange(new Control[]{title,note});
            var skip=Command(f,"Skip",22,153,88);
            skip.DialogResult=DialogResult.Cancel; f.CancelButton=skip;
            var choose=Command(f,"Choose a section",231,153,164);
            choose.DialogResult=DialogResult.Retry;
            var start=Command(f,"Run full tour",406,153,160); Accent(start);
            start.DialogResult=DialogResult.OK;
            var result=f.ShowDialog(this);
            if(result==DialogResult.OK) Practice(this,0,true);
            if(result==DialogResult.Retry) TourPicker();
        }
    }
    void TourPicker() {
        using(var f=Sheet("Guided tours",238,false)) {
            int resume=ResumePoint();
            var title=Caption("Choose a section",Section,Ink);
            title.SetBounds(D(22),D(15),D(540),D(37));
            var select=new ComboBox {AccessibleName="Tour section",DropDownStyle=ComboBoxStyle.DropDownList,MaxDropDownItems=12};
            select.Items.AddRange(Lessons.Select(l=>l[0]).ToArray());
            select.SelectedItem=resume>=0?Lessons[resume][0]:Topic;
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
    void ContextHelp(Form owner,string topic) {
        int index=Array.FindIndex(Lessons,l=>l[0]==topic);
        if(index<0) index=0;
        var lesson=Lessons[index];
        using(var f=Sheet(lesson[0]+" help",184,false)) {
            var body=Caption(lesson[1],TextFont,Ink);
            body.SetBounds(D(22),D(14),D(542),D(93));
            f.Controls.Add(body);
            var tryIt=Command(f,"Try this section",22,126,166); Accent(tryIt);
            tryIt.DialogResult=DialogResult.OK;
            var close=Command(f,"Close",453,126,112);
            close.DialogResult=DialogResult.Cancel; f.CancelButton=close;
            if(f.ShowDialog(owner)==DialogResult.OK) Practice(owner,index,false);
        }
    }
    void Practice(Form owner,int index,bool full) {
        // This modal owns its sample grid. No live rows, API handlers or dashboard commands are shared.
        training=true;
        try {
            using(var f=Sheet("Training · Sample data",447,false)) {
                f.ClientSize=new Size(D(706),D(447));
                var badge=Caption("Training · Sample data",Strong,Amber);
                badge.SetBounds(D(22),D(12),D(342),D(26));
                var count=Caption("",Small,Hint); count.TextAlign=ContentAlignment.MiddleRight;
                count.SetBounds(D(390),D(12),D(292),D(26));
                var name=Caption("",Section,Ink); name.SetBounds(D(22),D(42),D(655),D(36));
                var body=Caption("",TextFont,Hint); body.SetBounds(D(22),D(79),D(657),D(66));
                var sample=ReviewTable("Training example");
                sample.SetBounds(D(22),D(153),D(660),D(69));
                sample.Columns.Add("Name","Sample target"); sample.Columns.Add("State","Observation");
                foreach(DataGridViewColumn c in sample.Columns) c.SortMode=DataGridViewColumnSortMode.NotSortable;
                var hint=Caption("",Strong,Ink); hint.SetBounds(D(22),D(232),D(660),D(59));
                f.Controls.AddRange(new Control[]{badge,count,name,body,sample,hint});
                var exercise=Command(f,"",22,306,229); Accent(exercise);
                var value=new TextBox {AccessibleName="Practice value",BorderStyle=BorderStyle.FixedSingle};
                value.SetBounds(D(22),D(310),D(163),D(29));
                f.Controls.Add(value);
                var back=Command(f,"Back",22,390,86);
                var skip=Command(f,"Skip",116,390,82);
                var pause=Command(f,"Pause",206,390,95); pause.Visible=full;
                var exit=Command(f,"Exit",450,390,96);
                var next=Command(f,"Next",554,390,128);
                f.CancelButton=exit;
                int step=0;
                bool finished=false;
                int start=full?0:index, end=full?Lessons.Length:index+1;
                Action render=delegate {
                    var lesson=Lessons[index];
                    name.Text=lesson[0]; body.Text=lesson[1];
                    count.Text=(full?"Section "+(index+1)+" of "+end+"    ·    ":"")+"Step "+(step+1)+" of 3";
                    sample.Rows.Clear(); sample.Rows.Add(lesson[2],step==2?"Exercise complete":lesson[3]);
                    sample.ClearSelection();
                    hint.Text=step==0?"Choose “"+lesson[4]+"” to investigate "+lesson[2]+".":"Simulated result    ·    "+lesson[step==1?5:7];
                    exercise.Visible=step<2;
                    exercise.Left=D(22); value.Visible=false;
                    exercise.Text=lesson[step==0?4:6];
                    exercise.AccessibleName="Simulate "+exercise.Text;
                    if(step==1) {
                        string prompt=null;
                        switch(lesson[0]) {
                            case "Compose": prompt="Port 6380 is occupied. Enter 6381 and try the revised mapping."; break;
                            case "Settings": prompt="Type 75 to adopt the observed interval without restarting the scanner."; break;
                            case "History": prompt="Confirm the previous interval of 60 seconds before restoring it."; break;
                            case "Saved views": prompt="Filter for Cedar services before opening the saved view."; break;
                            case "Monitors": prompt="Set the example latency threshold to 400 milliseconds, then review it."; break;
                        }
                        if(prompt!=null) {
                            hint.Text=prompt;
                            value.Visible=true; value.Clear();
                            value.AccessibleName=prompt;
                            exercise.Left=D(198);
                        }
                    }
                    back.Enabled=step>0 || index>start;
                    next.Text=index+1==end?"Finish":"Next";
                    next.Enabled=step==2;
                    f.AcceptButton=step<2?exercise:next;
                    if(value.Visible) value.Select(); else (step<2?exercise:next).Select();
                };
                Action advance=delegate {
                    if(index+1==end) { finished=true; f.Close(); return; }
                    index++; step=0; render();
                };
                exercise.Click+=delegate {
                    if(value.Visible) {
                        string topic=Lessons[index][0];
                        string answer=topic=="Compose"?"6381":topic=="Settings"?"75":topic=="History"?"60":topic=="Monitors"?"400":"Cedar services";
                        if(!String.Equals(value.Text.Trim(),answer,StringComparison.OrdinalIgnoreCase)) {
                            hint.Text="The example needs “"+answer+"”. Try again or skip this section.";
                            value.Focus(); value.SelectAll();
                            return;
                        }
                    }
                    if(step<2) { step++; render(); }
                };
                next.Click+=delegate { if(step==2) advance(); };
                skip.Click+=delegate { advance(); };
                back.Click+=delegate { if(step>0) step--; else if(index>start) { index--; step=2; } render(); };
                pause.Click+=delegate { f.Close(); };
                exit.Click+=delegate { finished=true; f.Close(); };
                render();
                f.ShowDialog(owner);
                if(full) SaveTour(finished?"Closed":Lessons[index][0]);
            }
        } finally { training=false; }
    }
}

