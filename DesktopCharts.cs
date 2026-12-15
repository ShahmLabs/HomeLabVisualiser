using System;
using System.Drawing;
using System.Linq;
using System.Windows.Forms;
using OxyPlot;
using OxyPlot.Annotations;
using OxyPlot.Axes;
using OxyPlot.Series;
using OxyPlot.WindowsForms;
using TickStyle = OxyPlot.Axes.TickStyle;
using Obj = System.Collections.Generic.Dictionary<string,object>;

partial class Dashboard {
    readonly Panel[] halves = new Panel[2];
    readonly PlotView[] plots = new PlotView[2];
    readonly Label[] plotNames = new Label[2], plotStats = new Label[2];
    readonly string[] latestReading = new string[2], summary = new string[2];
    readonly Button[] ranges = new Button[4];
    static readonly int[] windows = {900,3600,21600,86400};
    static readonly string[] checkStates = {"up","maintenance","pending","down"};
    readonly KeyCanvas heartbeats=new KeyCanvas {
        AccessibleName="Monitor heartbeats",
        AccessibleDescription="Left and right step through checks. Control and arrows jump to failures. Home and End select the first and last checks. F6 returns to the table."
    };
    int[] checkPositions=new int[0];
    static readonly Color UpColor=Color.FromArgb(91,220,139), DownColor=Color.FromArgb(255,99,112);
    int[] heartbeatSlots=new int[0];
    bool statusOnly;
    Color currentStatusColor,summaryColor;

    static Color CheckColor(string state) {
        return state=="up"?UpColor:state=="down"?DownColor:state=="pending"?Amber:state=="maintenance"?Blue:Hint;
    }

    static string HeartbeatAge(double at) {
        double age=Now-at;
        if(age< -5) return When(at);
        if(age<60) return "now";
        return age<3600?(int)(age/60)+"m ago":(int)(age/3600)+"h "+(int)(age%3600/60)+"m ago";
    }

    void DrawHeartbeats(object sender,PaintEventArgs e) {
        if(!Latency || chartRows.Length==0) return;
        int width=heartbeats.ClientSize.Width;
        int count=Math.Max(1,width/D(9));
        double first=Convert.ToDouble(chartRows[0][0]),last=Convert.ToDouble(chartRows.Last()[0]);
        if(heartbeatSlots.Length!=count) {
            heartbeatSlots=Enumerable.Repeat(-1,count).ToArray();
            checkPositions=new int[chartRows.Length];
            if(!statusOnly && plots[0].Model!=null) {
                var axis=plots[0].Model.Axes[0];
                first=axis.Minimum; last=axis.Maximum;
            }
            // A failure takes precedence when checks share a slot.
            for(int i=0;i<chartRows.Length;i++) {
                int slot=last<=first?count-1:(int)Math.Round((Convert.ToDouble(chartRows[i][0])-first)/(last-first)*(count-1));
                checkPositions[i]=slot;
                if(slot<0 || slot>=count) continue;
                int prior=heartbeatSlots[slot];
                if(prior<0 || Array.IndexOf(checkStates,chartRows[i][2] as string)>=Array.IndexOf(checkStates,chartRows[prior][2] as string))
                    heartbeatSlots[slot]=i;
            }
        }
        var g=e.Graphics;
        g.SmoothingMode=System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
        using(var pen=new Pen(UpColor,D(5))) {
            pen.StartCap=pen.EndCap=System.Drawing.Drawing2D.LineCap.Round;
            for(int i=0;i<count;i++) {
                int row=heartbeatSlots[i];
                if(row<0) continue;
                string state=chartRows[row][2] as string;
                pen.Color=CheckColor(state);
                float x=(i+.5f)*width/count;
                bool selected=cursorRow>=0 && checkPositions[cursorRow]==i;
                int top=D(selected?3:6),bottom=D(selected?20:17);
                if(state=="down") {
                    g.DrawLine(pen,x,top,x,D(8));
                    g.DrawLine(pen,x,D(15),x,bottom);
                } else g.DrawLine(pen,x,top,x,bottom);
                if(selected && heartbeats.Focused)
                    g.DrawRectangle(Pens.White,(int)x-D(4),0,D(8),D(23));
            }
        }
        if(!statusOnly) return;
        var flags=TextFormatFlags.NoPadding|TextFormatFlags.SingleLine;
        var bounds=new Rectangle(0,D(25),width,D(22));
        if(last>first) TextRenderer.DrawText(g,HeartbeatAge(first),Small,bounds,Hint,flags);
        TextRenderer.DrawText(g,HeartbeatAge(last),Small,bounds,Hint,flags|TextFormatFlags.Right);
    }

    void StepHeartbeat(object sender,KeyEventArgs e) {
        if(chartRows.Length==0) return;
        int row=cursorRow;
        if(e.KeyCode==Keys.Home) row=0;
        else if(e.KeyCode==Keys.End) row=chartRows.Length-1;
        else if(e.KeyCode==Keys.Left || e.KeyCode==Keys.Right) {
            int step=e.KeyCode==Keys.Left?-1:1;
            for(int i=row+step;i>=0 && i<chartRows.Length;i+=step)
                if(!e.Control || Equals(chartRows[i][2],"down")) { row=i; break; }
        } else return;
        e.SuppressKeyPress=true;
        Highlight(row);
    }

    void InspectHeartbeat(object sender,MouseEventArgs e) {
        int i=e.X*heartbeatSlots.Length/Math.Max(1,heartbeats.Width);
        int row=i>=0 && i<heartbeatSlots.Length && e.Y<D(24)?heartbeatSlots[i]:-1;
        if(row>=0 || !heartbeats.Focused) Highlight(row);
    }
    int rangeIndex=1, chartRequest, cursorRow=-1;
    string chartUid,manualRangeUid;
    Obj chartSource;
    bool chartFresh;
    object[][] chartRows = new object[0][];
    double chartGap;
    bool Latency { get { return page=="Monitors"; } }
    bool CollectorCharts { get { return Board=="Collectors"; } }
    readonly Label chartSummary=Caption("",TextFont,Ink);
    readonly Button scanSettings=ActionButton("Scan settings");

    static PlotView NewPlot() {
        var controller=new PlotController();
        controller.UnbindAll();
        return new PlotView {BackColor=Surface,Controller=controller,TabStop=false};
    }

    static Button RangeButton(int i) {
        var b=ActionButton(new[]{"15m","1h","6h","24h"}[i]);
        b.Font=Small;
        b.AccessibleName="Show last "+(i==0?"15 minutes":(windows[i]/3600)+(i==1?" hour":" hours"));
        b.FlatAppearance.BorderSize=0;
        return b;
    }

    readonly Panel chartScroll=new Panel {AutoScroll=true}, chartStack=new Panel();
    readonly Label activityStatus=Caption("",Small,Hint);
    readonly System.Collections.Generic.List<Panel> activityPlots=new System.Collections.Generic.List<Panel>();
    bool expandedCharts,containerIO;
    int activityRequest,activityRange;
    string activityUid;
    double activityScan;

    readonly Button sensorButton=ActionButton("CPU sensors · 1h");
    System.Threading.EventWaitHandle sensorStop;
    bool sensorMissing;

    void StopSensors() {
        if(sensorStop==null) return;
        sensorStop.Set(); sensorStop.Dispose(); sensorStop=null;
    }

    async void ToggleSensors() {
        if(training) return;
        if(sensorStop!=null) { StopSensors(); sensorButton.Text="CPU sensors · 1h"; return; }
        string token=Guid.NewGuid().ToString("N");
        var signal=new System.Threading.EventWaitHandle(false,System.Threading.EventResetMode.ManualReset,@"Local\HomelabSensorStop-"+token);
        sensorStop=signal;
        sensorButton.Text="Stop sensors";
        try {
            string script;
            using(var reader=new System.IO.StreamReader(typeof(Dashboard).Assembly.GetManifestResourceStream("CpuSensors.ps1")))
                script=reader.ReadToEnd().Replace("STOP_TOKEN",token).Replace("PARENT_PID",System.Diagnostics.Process.GetCurrentProcess().Id.ToString(Inv));
            var info=new System.Diagnostics.ProcessStartInfo {
                FileName=PowerShellPath,WorkingDirectory=System.IO.Path.GetDirectoryName(PowerShellPath),
                UseShellExecute=true,Verb="runas",WindowStyle=System.Diagnostics.ProcessWindowStyle.Hidden,
                Arguments="-NoLogo -NoProfile -NonInteractive -EncodedCommand "+Convert.ToBase64String(System.Text.Encoding.Unicode.GetBytes(script))
            };
            using(var process=System.Diagnostics.Process.Start(info)) {
                await System.Threading.Tasks.Task.Run(()=>process.WaitForExit());
                if(!IsDisposed && sensorStop==signal && process.ExitCode!=0)
                    activityStatus.Text=process.ExitCode==2?"Sensor library changed. Check the FanControl installation.":"No CPU package readings available.";
            }
        } catch(System.ComponentModel.Win32Exception) {
            if(!IsDisposed) activityStatus.Text="CPU sensor reader did not start.";
        } finally {
            if(sensorStop==signal) { StopSensors(); sensorButton.Text="CPU sensors · 1h"; }
        }
    }

    void ClearActivity() {
        activityRequest++;
        activityUid=null;
        DisposeActivityPlots();
    }

    void DisposeActivityPlots() {
        foreach(var panel in activityPlots) panel.Dispose();
        activityPlots.Clear();
    }

    void ToggleActivity(bool io) {
        bool open=!expandedCharts || containerIO!=io;
        ClearActivity();
        expandedCharts=open;
        containerIO=open && io;
        chartScroll.AutoScrollPosition=Point.Empty;
        activityStatus.Text="";
        Arrange();
        if(open) LoadActivity();
    }

    async void LoadActivity() {
        if(!expandedCharts || IsDisposed) return;
        bool io=containerIO;
        string uid=io?(Selected!=null && Selected.id.StartsWith("container:")?"io:"+Selected.id.Substring(10):""):"visualizer:hardware";
        double scan=snapshot.Num("scannedAt");
        if(uid==activityUid && activityRange==rangeIndex && activityScan==scan) return;
        if(uid!=activityUid || activityRange!=rangeIndex) {
            if(uid!=activityUid) { ClearActivity(); chartScroll.AutoScrollPosition=Point.Empty; }
            activityStatus.Text=uid==""?"Select a container":"Loading activity…";
            Arrange();
        }
        activityUid=uid; activityRange=rangeIndex; activityScan=scan;
        if(uid=="") return;
        int request=++activityRequest;
        try {
            int seconds=windows[rangeIndex];
            var data=training?TourHardware(seconds):await Api("trend",new {uid,seconds});
            if(IsDisposed || request!=activityRequest) return;
            seconds=Math.Min(seconds,3600*Convert.ToInt32(snapshot.Map("effective").Get("historyHours")??24));
            var rows=data.Rows("points").ToArray();
            double end=data.Num("end");
            activityStatus.Text=(io?"Container I/O":"Windows host")+"    ·    "+(rows.Length==0?
                (io?"No paired Docker samples in this range":"Waiting for a Windows scan"):"Last sample "+When(rows.Last().Get("at")));
            sensorMissing=!io && (rows.Length==0 || rows.Last().Get("cpuTemp")==null || rows.Last().Get("cpuPower")==null);
            DisposeActivityPlots();
            var cursors=new System.Collections.Generic.List<Action<Obj>>();
            Action<string,string,string[]> add=(name,unit,keys)=>{
                if(!io && (unit=="W" && display.Yes("hidePower") || keys.Any(k=>k.EndsWith("Temp")) && display.Yes("hideTemps") ||
                    name.StartsWith("Disk ") && display.Yes("hideDisks") || name=="Network" && display.Yes("hideNetwork"))) return;
                if(!io && !rows.Any(row=>keys.Any(k=>row.Get(k)!=null))) return;
                var panel=HardwarePlot(name,unit,keys,rows,end,seconds,cursors);
                activityPlots.Add(panel); chartStack.Controls.Add(panel);
            };
            if(io) {
                add("Network","KiB/s",new[]{"receive","send"});
                add("Block I/O","KiB/s",new[]{"read","write"});
                add("Packets","per second",new[]{"rxPackets","txPackets"});
                add("Drops","per interval",new[]{"rxDropped","txDropped"});
                add("Errors","per interval",new[]{"rxErrors","txErrors"});
            } else {
                add("GPU activity","%",new[]{"gpu","memoryBusy"});
                add("VRAM used","MiB",new[]{"vram"});
                add("GPU temperature","°C",new[]{"gpuTemp"});
                add("GPU power","W",new[]{"gpuPower"});
                foreach(string op in new[]{"read","write"})
                    add(op=="read"?"Disk read":"Disk write","MiB/s",rows.SelectMany(r=>r.Keys)
                        .Where(k=>k.StartsWith(op+" ")).Distinct().OrderBy(k=>k).ToArray());
                add("Network","MiB/s",new[]{"download","upload"});
                if(page=="Containers") add("Host resources","%",new[]{"cpu","memory"});
                foreach(string key in new[]{"cpuTemp","cpuPower"})
                    add(key=="cpuTemp"?"CPU temperature":"CPU power",key=="cpuTemp"?"°C":"W",new[]{key});
            }
            Arrange();
        } catch(Exception) {
            if(!IsDisposed && request==activityRequest) {
                ClearActivity();
                activityStatus.Text="Activity unavailable. Refresh to retry.";
                Arrange();
            }
        }
    }

    Panel HardwarePlot(string name,string unit,string[] keys,Obj[] rows,double end,int seconds,System.Collections.Generic.List<Action<Obj>> cursors) {
        var panel=new Panel {BackColor=Surface,Width=D(420)};
        var title=Caption(name+"   ·   "+unit,Strong,Ink);
        title.SetBounds(D(12),D(3),D(225),D(29));
        panel.Controls.Add(title);
        var stamp=Caption("",Small,Hint);
        stamp.TextAlign=ContentAlignment.MiddleRight;
        stamp.SetBounds(D(238),D(3),D(170),D(29));
        panel.Resize+=delegate {
            int stampWidth=Math.Min(D(142),panel.Width/2-D(12));
            stamp.SetBounds(panel.Width-stampWidth-D(12),D(3),stampWidth,D(29));
            title.Width=panel.Width-stampWidth-D(26);
        };
        panel.Controls.Add(stamp);
        if(!rows.Any(r=>keys.Any(k=>r.Get(k)!=null))) {
            stamp.Text=rows.Length==0?"Waiting for samples":"Unavailable";
            panel.Tag=D(38);
            return panel;
        }
        double divisor=unit=="MiB/s"?1048576:unit=="KiB/s"?1024:1;
        double gap=5+1.6*Math.Max(1,snapshot.Map("effective").Num("pollSeconds"));
        var model=ChartModel(new object[0][],end,seconds,gap,1,false,scale,false);
        model.Series.Clear();
        var axis=(LinearAxis)model.Axes[1];
        double peak=rows.Max(r=>keys.Max(k=>r.Num(k)))/divisor;
        bool counts=unit=="per interval";
        axis.LabelFormatter=v=>v.ToString(peak<1?"0.###":"0.##");
        axis.Maximum=unit=="%"?102:peak==0?1:Math.Max(.01,peak*1.1);
        axis.Minimum=-axis.Maximum*.045;
        axis.MajorStep=unit=="%"?50:counts && peak<=3?1:Double.NaN;
        var colors=new[]{Sea,Blue,Amber,Color.FromArgb(235,150,192),Color.FromArgb(183,170,250),Color.FromArgb(194,222,116)};
        var labels=new Label[keys.Length];
        var names=new string[keys.Length];
        int columns=keys.Length<2?1:2;
        int top=D(34+21*((keys.Length+columns-1)/columns));
        panel.Tag=top+D(103);
        for(int i=0;i<keys.Length;i++) {
            string key=keys[i];
            names[i]=key.StartsWith("rx")?"Receive":key.StartsWith("tx")?"Send":key=="memoryBusy"?"VRAM busy":key=="gpu"?"GPU":key=="cpu"?"CPU":key.StartsWith("read ")||key.StartsWith("write ")?
                "Disk "+key.Substring(key.IndexOf(' ')+1):keys.Length==1?"":Sentence(key);
            Color color=colors[i%colors.Length];
            var label=labels[i]=Caption("",Small,color);
            panel.Controls.Add(label);
            var series=new LineSeries {Color=ChartColor(color),StrokeThickness=1.8*scale,MinimumSegmentLength=0,
                MarkerType=MarkerType.Circle,MarkerSize=(rows.Length>100?1:2)*scale,MarkerFill=ChartColor(color)};
            double last=0;
            foreach(var row in rows) {
                double at=row.Num("at");
                if(last>0 && (at-last>gap || row.Get(key)==null)) series.Points.Add(DataPoint.Undefined);
                if(row.Get(key)==null) { last=0; continue; }
                series.Points.Add(new DataPoint(at,row.Num(key)/divisor)); last=at;
            }
            model.Series.Add(series);
        }
        var plot=NewPlot();
        plot.Model=model;
        plot.AccessibleName=name;
        panel.Controls.Add(plot);
        panel.Resize+=delegate {
            int width=(panel.Width-D(18))/columns;
            for(int i=0;i<keys.Length;i++) labels[i].SetBounds(D(12)+width*(i%columns),D(32+21*(i/columns)),width,D(21));
            plot.SetBounds(D(6),top,panel.Width-D(12),panel.Height-top-D(4));
        };
        Action<Obj> show=row=>{
            for(int i=0;i<keys.Length;i++) labels[i].Text="● "+names[i]+"  "+
                (row.Get(keys[i])==null?"—":(row.Num(keys[i])/divisor).ToString("0.###"));
            stamp.Text=When(row.Get("at"));
        };
        show(rows.Last());
        Obj hover=null;
        cursors.Add(row=>{
            if(row==hover) return;
            hover=row; show(row??rows.Last());
            model.Annotations.Clear();
            if(row!=null) model.Annotations.Add(new LineAnnotation {Type=LineAnnotationType.Vertical,X=row.Num("at"),
                Color=ChartColor(Hint),StrokeThickness=scale,LineStyle=LineStyle.Dash});
            plot.InvalidatePlot(false);
        });
        Action<Obj> select=row=>{ foreach(var cursor in cursors) cursor(row); };
        var times=rows.Select(r=>r.Num("at")).ToArray();
        plot.MouseMove+=delegate(object sender,MouseEventArgs e) {
            double at=model.Axes[0].InverseTransform(e.X);
            int i=Array.BinarySearch(times,at);
            if(i<0) i=Math.Min(~i,times.Length-1);
            if(i>0 && at-times[i-1]<times[i]-at) i--;
            var row=rows[i];
            select(Math.Abs(row.Num("at")-at)<=Math.Max(gap/2,seconds*4/model.PlotArea.Width)?row:null);
        };
        plot.MouseLeave+=delegate { select(null); };
        return panel;
    }

    readonly Button hardware=ActionButton("Expand"),ioCharts=ActionButton("I/O");
    void CreateCharts() {
        hardware.Click+=delegate { ToggleActivity(containerIO); };
        ioCharts.AccessibleName="Container network and block I/O charts";
        ioCharts.Click+=delegate { ToggleActivity(true); };
        chartScroll.Controls.Add(chartStack);
        chartStack.Controls.Add(activityStatus);
        chartStack.Controls.Add(sensorButton);
        sensorButton.AccessibleName="Read CPU package sensors as administrator for up to one hour";
        sensorButton.Click+=delegate { ToggleSensors(); };
        metrics.Controls.AddRange(new Control[]{chartScroll,hardware,chartSummary,scanSettings,ioCharts});
        scanSettings.Click+=async delegate {
            if(training) { TourNavigate("Settings"); return; }
            int view=generation;
            scanSettings.Enabled=false;
            try {
                var config=await Api("settings");
                if(!IsDisposed && view==generation)
                    Edit(new Entry{id="monitoring",record=config,cells=new[]{"Monitoring"}},"settings",page=="Containers"?"restartCount":"pollSeconds");
            } catch(Exception ex) {
                if(!IsDisposed && view==generation) footer.Text=ex is ApiError?ex.Message:"Cannot read scan settings. Refresh the collector.";
            } finally { if(!IsDisposed) scanSettings.Enabled=true; }
        };
        for(int i=0;i<2;i++) {
            var half=halves[i]=new Panel {BackColor=Surface};
            chartStack.Controls.Add(half);
            plotNames[i]=Caption("",Section,Ink);
            plotStats[i]=Caption("",Small,Hint);
            plotStats[i].TextAlign=ContentAlignment.MiddleRight;
            var plot=plots[i]=NewPlot();
            plot.MouseMove+=delegate(object sender,MouseEventArgs e) { InspectChart((PlotView)sender,e); };
            plot.MouseLeave+=delegate { if(!heartbeats.Focused) Highlight(-1); };
            half.Controls.AddRange(new Control[]{plot,plotNames[i],plotStats[i]});
        }
        heartbeats.Paint+=DrawHeartbeats;
        heartbeats.MouseMove+=InspectHeartbeat;
        heartbeats.MouseLeave+=delegate { if(!heartbeats.Focused) Highlight(-1); };
        heartbeats.KeyDown+=StepHeartbeat;
        heartbeats.GotFocus+=delegate { Highlight(chartRows.Length-1); heartbeats.Invalidate(); };
        heartbeats.LostFocus+=delegate { if(Latency) Highlight(-1); };
        halves[0].Controls.Add(heartbeats);
        halves[1].Controls.Add(hardware);
        for(int i=0;i<ranges.Length;i++) {
            int choice=i;
            var b=ranges[i]=RangeButton(i);
            b.Click+=delegate {
                manualRangeUid=Latency?chartUid:null;
                rangeIndex=choice;
                if(training && page=="Overview" && choice==lessonStep && choice<2) TourAction();
                chartUid=null;
                PlotSelection();
            };
            metrics.Controls.Add(b);
            b.BringToFront();
        }
    }

    int ArrangeCharts(int w,int h,int top) {
        int head=Latency?0:D(54);
        int height=Math.Min(D(217),Math.Max(D(146),h/3-D(54)));
        if(Latency) height=statusOnly?D(98):height+D(24);
        if(expandedCharts) height=Math.Min(height,Math.Max(D(136),h-top-head-D(379)));
        int viewport=expandedCharts?Math.Max(height,Math.Min(h-top-head-D(189),h*3/5)):height;
        metrics.SetBounds(D(24),top,w,viewport+head);
        chartScroll.SetBounds(0,head,w,viewport);
        int available=w-(expandedCharts?SystemInformation.VerticalScrollBarWidth:0);
        int width=Latency?available:(available-D(12))/2;
        int start=w-D(Latency?180:expandedCharts?266:168);
        chartSummary.Visible=scanSettings.Visible=CollectorCharts || page=="Containers";
        scanSettings.Text=page=="Containers"?"Restart alert":"Scan settings";
        scanSettings.SetBounds(start-D(134),D(5),D(122),D(32));
        ioCharts.Visible=page=="Containers";
        ioCharts.SetBounds(start-D(196),D(5),D(54),D(32));
        chartSummary.SetBounds(0,0,start-D(ioCharts.Visible?204:142),D(42));
        for(int i=0;i<4;i++) {
            var parent=Latency?halves[0]:metrics;
            if(ranges[i].Parent!=parent) parent.Controls.Add(ranges[i]);
            ranges[i].SetBounds(start+i*D(42),Latency?D(7):0,D(42)-1,D(Latency?30:42));
            counters[i].Visible=page=="Overview";
            counters[i].Font=w<D(820)?Small:Strong;
            counters[i].SetBounds(i*(start-D(12))/4,0,(start-D(12))/4-1,D(42));
        }
        halves[1].Visible=!Latency;
        plots[0].Visible=!Latency || !statusOnly;
        heartbeats.Visible=Latency && chartRows.Length>0 && (statusOnly || !display.Yes("hideChecks"));
        heartbeats.SetBounds(D(statusOnly?14:69),statusOnly?D(41):height-D(28),width-D(statusOnly?28:98),D(statusOnly?50:25));
        hardware.Visible=!CollectorCharts && !Latency;
        hardware.Text=expandedCharts?"Collapse":"Expand";
        hardware.AccessibleName=expandedCharts?"Collapse activity charts":"Expand Windows host activity";
        var host=expandedCharts?metrics:halves[1];
        if(hardware.Parent!=host) host.Controls.Add(hardware);
        hardware.SetBounds(expandedCharts?w-D(92):width-D(89),D(expandedCharts?5:6),D(expandedCharts?92:78),D(expandedCharts?32:29));
        activityStatus.Visible=expandedCharts;
        sensorButton.Visible=expandedCharts && !containerIO && !training && (sensorStop!=null ||
            sensorMissing && System.IO.File.Exists(@"C:\Program Files (x86)\FanControl\LibreHardwareMonitorLib.dll"));
        int bottom=height;
        if(expandedCharts) {
            activityStatus.SetBounds(0,bottom,available-D(sensorButton.Visible?159:0),D(32));
            sensorButton.SetBounds(available-D(150),bottom+D(2),D(150),D(28));
            bottom+=D(32);
            for(int i=0;i<activityPlots.Count;i+=2) {
                int rowHeight=activityPlots.Skip(i).Take(2).Max(p=>(int)p.Tag);
                for(int j=0;j<2 && i+j<activityPlots.Count;j++)
                    activityPlots[i+j].SetBounds(j*(width+D(12)),bottom,i+1==activityPlots.Count?available:width,rowHeight);
                bottom+=rowHeight+D(10);
            }
        }
        chartStack.Size=new Size(available,bottom);
        for(int i=0;i<(Latency?1:2);i++) {
            halves[i].SetBounds(i*(width+D(12)),0,width,height);
            int label=Latency?D(227):CollectorCharts?D(158):D(170);
            plotNames[i].SetBounds(D(14),D(5),label-D(14),D(34));
            plotStats[i].Visible=Latency || CollectorCharts || !display.Yes("hidePeaks");
            plotStats[i].SetBounds(label,D(7),width-label-D(Latency?195:i==1 && hardware.Visible && !expandedCharts?95:14),D(32));
            plots[i].SetBounds(D(7),D(42),width-D(14),height-D(Latency?72:46));
        }
        return viewport+head;
    }

    static string RecentRestarts(Obj window) {
        string count=window.Str("count");
        if(window.Num("possible")>window.Num("count")) count+="–"+window.Str("possible");
        return count+(count=="1"?" restart":" restarts")+" since "+When(window.Get("since")).Split(' ').Last();
    }

    async void PlotSelection() {
        var src=CollectorCharts?snapshot:Sources.Map(Latency?"Kuma":page=="Overview"?"Windows":"Stats");
        string uid=CollectorCharts?"visualizer:collector":page=="Overview"?src.Map("samples").Keys.FirstOrDefault()??"":Selected==null?"":Selected.id;
        var recent=snapshot.Map("trends").Items(uid);
        bool fresh;
        if(CollectorCharts) {
            double age=Now-snapshot.Num("scannedAt");
            fresh=!disconnected && snapshot.Get("collectorError")==null && snapshot.Get("scannedAt")!=null &&
                age>=-5 && age<=2*snapshot.Map("effective").Num("pollSeconds")+30;
            recent=recent.OfType<object[]>().Where(r=>r.Length==3 && Convert.ToDouble(r[0])<=snapshot.Num("scannedAt")).ToArray();
        } else fresh=Fresh(Latency?"Kuma":page=="Overview"?"Windows":"Stats") && (page!="Containers" || Fresh("Docker"));
        if(page=="Containers") {
            ioCharts.Enabled=uid.StartsWith("container:");
            var window=nodes.Map(uid).Map("restartWindow");
            string limit=window.Num("threshold")==0?"Alerts off":"Alert at "+window.Str("threshold")+" in 15 min";
            chartSummary.Text=uid==""?"Select a container":!Fresh("Docker")?"Docker stale":
                window.Count==0?"Waiting for a second Docker scan":
                RecentRestarts(window)+"     ·     "+(window.Str("status")=="Checking recovery"?"Checking recovery":limit);
            chartSummary.ForeColor=window.Str("status")=="Alert"?Amber:Ink;
        } else chartSummary.ForeColor=Ink;
        if(uid==chartUid && chartSource==src && chartFresh==fresh) return;
        object selectedCheck=Latency && uid==chartUid && heartbeats.Focused && cursorRow>=0?chartRows[cursorRow][0]:null;
        int request=++chartRequest;
        chartUid=uid; chartSource=src; chartFresh=fresh;
        int historyHours=Convert.ToInt32(snapshot.Map("effective").Get("historyHours")??24);
        int lastRange=historyHours==1?1:historyHours<=6?2:3;
        rangeIndex=Math.Min(rangeIndex,lastRange);
        if(expandedCharts) LoadActivity();
        var reading=Latency?nodes.Map(uid):src.Map("samples").Map(uid);
        int activeRange=rangeIndex;
        if(Latency && reading.Str("check")=="push" && uid!=manualRangeUid)
            while(activeRange<lastRange && windows[activeRange]<reading.Num("intervalSeconds")) activeRange++;
        int seconds=Math.Min(windows[activeRange],historyHours*3600);
        for(int i=0;i<4;i++) {
            ranges[i].Enabled=i<=lastRange;
            if(i>=2) {
                int hours=i==lastRange?historyHours:windows[i]/3600;
                ranges[i].Text=hours+"h";
                ranges[i].AccessibleName="Show last "+hours+" hours";
            }
            ranges[i].BackColor=i==activeRange?Sea:Surface;
            ranges[i].ForeColor=i==activeRange?Rail:Ink;
        }
        chartRows=new object[0][];
        cursorRow=-1;
        heartbeatSlots=new int[0];
        if(selectedCheck==null) {
            heartbeats.Visible=false;
            heartbeats.Announce("Monitor heartbeats");
        }
        if(CollectorCharts) {
            chartSummary.Text="Measuring collector usage…";
            var latest=recent.LastOrDefault() as object[];
            if(latest!=null && latest.Length==3) reading=new Obj{{"cpu",latest[1]},{"memory",latest[2]}};
        }
        chartGap=1.6*Math.Max(Convert.ToDouble(snapshot.Map("effective").Get("pollSeconds")??60),reading.Num("intervalSeconds"))+5;
        for(int i=0;i<(Latency?1:2);i++) {
            string key=Latency?"pingMs":i==0?"cpu":"memory";
            string name=Latency?"Latency":i==0?"CPU":CollectorCharts?"RAM":"Memory";
            plots[i].AccessibleName=name;
            plotNames[i].ForeColor=i==0 && !Latency?Blue:Sea;
            string current=uid==""?"—":!fresh?"Stale":Latency && reading.Str("state")!="up"?Sentence(reading.Str("state")):
                FormatReading(reading.Get(key),i);
            plotNames[i].Text=latestReading[i]=name+"   "+current;
            plotStats[i].Text=summary[i]=uid==""?"No selection":"Loading…";
            plots[i].Model=null;
        }
        if(uid=="") return;
        double end=Now;
        object[] rows=recent;
        if(training) rows=TourReadings(uid,seconds,end);
        else if(Latency || seconds>3600) {
            try {
                var data=await Api("trend",new {uid,seconds=windows[activeRange]});
                if(IsDisposed || request!=chartRequest) return;
                end=data.Num("end");
                rows=data.Items("points");
            } catch(Exception) {
                if(IsDisposed || request!=chartRequest) return;
                chartUid=null;
                heartbeats.Visible=false;
                if(CollectorCharts) chartSummary.Text="Collector history unavailable";
                foreach(var label in plotStats) label.Text="History unavailable";
                return;
            }
        }
        chartRows=rows.OfType<object[]>().Where(r=>r.Length==3 && Convert.ToDouble(r[0])>=end-seconds).ToArray();
        if(Latency) {
            statusOnly=chartRows.All(r=>r[1]==null);
            Arrange();
            heartbeats.Invalidate();
        }
        if(Latency && statusOnly) {
            plotNames[0].ForeColor=fresh?CheckColor(reading.Str("state")):Hint;
            plots[0].AccessibleName="Status";
            plotNames[0].Text=latestReading[0]="Status   "+(fresh?Sentence(reading.Str("state")):"Stale");
        }
        for(int i=0;i<(Latency?1:2);i++) {
            var values=chartRows.Where(r=>r[i+1]!=null).Select(r=>Convert.ToDouble(r[i+1])).ToArray();
            string stat=values.Length==0?"No readings":"Peak "+FormatReading(values.Max(),i);
            if(CollectorCharts) {
                Array.Sort(values);
                if(values.Length>=20) stat="P95  "+FormatReading(values[(int)Math.Ceiling(values.Length*0.95)-1],i);
                else if(i==0 && values.Length==0 && chartRows.Length==1 && fresh) stat="Awaiting next scan";
                if(i==0) chartSummary.Text=chartRows.Length+(chartRows.Length==1?" scan":" scans")+"    ·    Mean CPU  "+(values.Length==0?"—":FormatReading(values.Average(),0));
                else chartSummary.Text+="    ·    Mean RAM  "+(values.Length==0?"—":FormatReading(values.Average(),1));
            }
            if(Latency) {
                int up=chartRows.Count(r=>Equals(r[2],"up")),down=chartRows.Count(r=>Equals(r[2],"down"));
                if(up+down>0) stat=up+" of "+(up+down)+" up";
                else if(chartRows.Length>0) stat="No completed checks";
                else stat=reading.Get("heartbeat")==null?"No heartbeat reported":"Last heartbeat   "+When(reading.Get("heartbeat"));
                if(chartRows.Length==1 && values.Length==0) stat+="    ·    "+When(chartRows[0][0]);
                if(values.Length>0) {
                    Array.Sort(values);
                    stat+="     P95 "+FormatReading(values[(int)Math.Ceiling(values.Length*0.95)-1],i);
                }
                if(down>0) stat+="     ◆ "+down+" down";
                currentStatusColor=plotNames[i].ForeColor;
                plotStats[i].ForeColor=summaryColor=down>0?DownColor:Hint;
            }
            else plotStats[i].ForeColor=Hint;
            plotStats[i].Text=summary[i]=stat;
            if(Latency && statusOnly) continue;
            var model=ChartModel(chartRows,end,seconds,chartGap,i+1,Latency,scale,CollectorCharts);
            if(Latency && fresh && values.Length>0) {
                var rule=src.Map("latency").Map(uid).Map("after");
                double limit=rule.Num("milliseconds");
                if(limit>0 && limit<=model.Axes[1].Maximum && rule.Str("binding")==reading.Str("latencyKey")) {
                    var marker=new LineSeries {Color=ChartColor(Amber),StrokeThickness=1.4*scale,LineStyle=LineStyle.Dash};
                    marker.Points.Add(new DataPoint(end-seconds,limit));
                    marker.Points.Add(new DataPoint(end,limit));
                    model.Series.Add(marker);
                }
            }
            plots[i].Model=model;
        }
        if(Latency && heartbeats.Focused && chartRows.Length>0) {
            int row=Array.FindIndex(chartRows,r=>Equals(r[0],selectedCheck));
            Highlight(row<0?chartRows.Length-1:row);
        }
    }

    string FormatReading(object value,int index) {
        if(CollectorCharts && index==1 && value!=null) return Convert.ToDouble(value).ToString("0.#")+" MiB";
        return value==null?"—":Convert.ToDouble(value).ToString("0.##")+(Latency?" ms":"%");
    }

    static OxyColor ChartColor(Color c) { return OxyColor.FromRgb(c.R,c.G,c.B); }

    static PlotModel ChartModel(object[][] rows,double end,int seconds,double gap,int column,bool latency,double dpi,bool collector) {
        var color=ChartColor(column==1 && !latency?Blue:Sea);
        var model=new PlotModel {
            PlotAreaBorderThickness=new OxyThickness(0),Background=ChartColor(Surface),
            PlotMargins=new OxyThickness((collector && column==2?70:latency?62:50)*dpi,10*dpi,22*dpi,26*dpi),
            Padding=new OxyThickness(0),DefaultFont="Segoe UI",DefaultFontSize=12*dpi,TextColor=ChartColor(Hint)
        };
        double peak=rows.Where(r=>r[column]!=null).Select(r=>Convert.ToDouble(r[column])).DefaultIfEmpty().Max();
        double step=Math.Pow(10,Math.Floor(Math.Log10(Math.Max(1,peak))));
        double max=column==2 && peak<=100?100:peak<=2?2:step*(peak<=step?1:peak<=2*step?2:peak<=5*step?5:10);
        if(collector && column==1 && peak<=1) max=peak<=0.2?0.2:peak<=0.5?0.5:1;
        model.Axes.Add(new LinearAxis {
            Position=AxisPosition.Bottom,Minimum=end-seconds*1.015,Maximum=end+seconds*0.015,
            MajorStep=seconds==900?300:seconds==21600?7200:seconds/4,
            LabelFormatter=x=>DateTimeOffset.FromUnixTimeSeconds((long)x).LocalDateTime.ToString("HH:mm"),
            IsPanEnabled=false,IsZoomEnabled=false,TickStyle=TickStyle.None,AxisTickToLabelDistance=6*dpi
        });
        model.Axes.Add(new LinearAxis {
            Position=AxisPosition.Left,Minimum=-max*0.08,Maximum=max*1.08,MajorStep=max/2,
            LabelFormatter=y=>y.ToString("0.##")+(latency?" ms":collector && column==2?" MiB":"%"),
            IsPanEnabled=false,IsZoomEnabled=false,TickStyle=TickStyle.None,AxisTickToLabelDistance=7*dpi,
            MajorGridlineStyle=LineStyle.Solid,MajorGridlineColor=ChartColor(Line),MajorGridlineThickness=dpi
        });
        var endpoints=new ScatterSeries {MarkerType=MarkerType.Circle,MarkerSize=2.9*dpi,MarkerFill=color};
        AreaSeries line=null;
        double last=0;
        foreach(var row in rows) {
            double at=Convert.ToDouble(row[0]);
            if(line!=null && (row[column]==null || at-last>gap)) {
                var p=line.Points.Last();
                endpoints.Points.Add(new ScatterPoint(p.X,p.Y));
                line=null;
            }
            if(row[column]==null) continue;
            if(line==null) {
                line=new AreaSeries {Color=color,Color2=OxyColors.Transparent,StrokeThickness=1.8*dpi,
                    Fill=OxyColor.FromAColor(27,color),ConstantY2=0,MinimumSegmentLength=0};
                model.Series.Add(line);
            }
            line.Points.Add(new DataPoint(at,Convert.ToDouble(row[column])));
            last=at;
        }
        if(line!=null) endpoints.Points.Add(new ScatterPoint(last,line.Points.Last().Y));
        model.Series.Add(endpoints);
        return model;
    }

    void InspectChart(PlotView plot,MouseEventArgs e) {
        var model=plot.Model;
        if(model==null || chartRows.Length==0 || !model.PlotArea.Contains(e.X,e.Y)) {
            if(!heartbeats.Focused) Highlight(-1);
            return;
        }
        int row=ChartPoint(model,chartRows,e.X,e.Y,scale,chartGap);
        if(row>=0 || !heartbeats.Focused) Highlight(row);
    }

    static int ChartPoint(PlotModel model,object[][] chartRows,int x,int y,double scale,double gap) {
        double at=model.Axes[0].InverseTransform(x);
        double pixel=Math.Abs(model.Axes[0].InverseTransform(x+scale)-at);
        int lo=0,hi=chartRows.Length-1;
        while(lo<hi) {
            int mid=(lo+hi)/2;
            if(Convert.ToDouble(chartRows[mid][0])<at) lo=mid+1;
            else hi=mid;
        }
        if(lo>0 && at-Convert.ToDouble(chartRows[lo-1][0])<Convert.ToDouble(chartRows[lo][0])-at) lo--;
        double distance=Math.Abs(Convert.ToDouble(chartRows[lo][0])-at);
        return distance<=Math.Max(gap/2,pixel*3)?lo:-1;
    }

    void Highlight(int row) {
        if(row==cursorRow) return;
        cursorRow=row;
        if(Latency) {
            heartbeats.Invalidate();
            heartbeats.Announce(row<0?"Monitor heartbeats":String.Format("Check {0} of {1}, {2}, {3}{4}",
                row+1,chartRows.Length,chartRows[row][2],When(chartRows[row][0]),
                chartRows[row][1]==null?"":", "+FormatReading(chartRows[row][1],0)));
        }
        for(int i=0;i<(Latency?1:2);i++) {
            var model=plots[i].Model;
            if(Latency) {
                plotNames[i].ForeColor=row<0?currentStatusColor:CheckColor(chartRows[row][2] as string);
                plotStats[i].ForeColor=row<0?summaryColor:Hint;
            }
            if(model==null && Latency && statusOnly) {
                plotNames[i].Text=row<0?latestReading[i]:"Status   "+Sentence(Convert.ToString(chartRows[row][2]));
                plotStats[i].Text=row<0?summary[i]:When(chartRows[row][0]);
                continue;
            }
            if(model==null) continue;
            model.Annotations.Clear();
            if(row<0) {
                plotNames[i].Text=latestReading[i]; plotStats[i].Text=summary[i];
            } else {
                var sample=chartRows[row];
                double at=Convert.ToDouble(sample[0]);
                string value=FormatReading(sample[i+1],i);
                if(Latency) value=Sentence(Convert.ToString(sample[2]))+(sample[1]!=null?"   "+value:"");
                plotNames[i].Text=plots[i].AccessibleName+"   "+value;
                plotStats[i].Text=When(at);
                model.Annotations.Add(new LineAnnotation {Type=LineAnnotationType.Vertical,X=at,
                    Color=ChartColor(Hint),StrokeThickness=scale,LineStyle=LineStyle.Dash});
                if(sample[i+1]!=null) model.Annotations.Add(new PointAnnotation {
                    X=at,Y=Convert.ToDouble(sample[i+1]),Shape=MarkerType.Circle,Size=4*scale,
                    Fill=ChartColor(plotNames[i].ForeColor),Stroke=ChartColor(Surface),StrokeThickness=scale});
            }
            plots[i].InvalidatePlot(false);
        }
    }
}
