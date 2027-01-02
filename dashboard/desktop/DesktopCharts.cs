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
    const int OfflineSlot=-2;
    int[] heartbeatSlots=new int[0],slotChecks,slotFailures;
    bool statusOnly;
    Color currentStatusColor,summaryColor;

    static Color CheckColor(string state) {
        return state=="up"?UpColor:state=="down"?DownColor:state=="pending"?Amber:state=="maintenance"?Color.FromArgb(184,158,242):Hint;
    }

    string CheckLabel(object[] check) {
        string state=Convert.ToString(check[2]);
        if(state=="down") return "DOWN";
        return state=="up"?"OK":Sentence(state);
    }

    string CheckDetail(object[] check) {
        string detail=Equals(check[2],"down")?heartbeatReasons.Str(Convert.ToString(check[0],Inv),"Reason unavailable"):
            check[1]!=null?FormatReading(check[1],0):"";
        return (detail==""?"":detail+"    ·    ")+When(check[0]);
    }

    void EmptyHeartbeat(int slot) {
        if(emptySlot==slot) return;
        Highlight(-1);
        emptySlot=slot;
        double span=86400.0/heartbeatSlots.Length;
        double start=heartbeatEnd-86400+span*slot,end=start+span;
        bool offline=heartbeatSlots[slot]==OfflineSlot;
        string state=offline?"NOT RUNNING":Sources.Map("Kuma").Yes("limited")?"History incomplete":"No check recorded";
        string period=(offline?"PC offline    ·    ":"")+When(start)+" – "+When(end);
        plotNames[0].Text=state; plotNames[0].ForeColor=offline?Blue:Hint;
        plotStats[0].Text=period; plotStats[0].ForeColor=Hint;
        heartbeats.Announce(state+", "+period);
        heartbeats.Invalidate();
    }

    void DrawHeartbeats(object sender,PaintEventArgs e) {
        if(!Latency || heartbeatEnd<=0) return;
        int width=heartbeats.ClientSize.Width;
        int count=Math.Max(1,width/D(9));
        double first=heartbeatEnd-86400;
        if(heartbeatSlots.Length!=count) {
            heartbeatSlots=Enumerable.Repeat(-1,count).ToArray();
            checkPositions=new int[chartRows.Length];
            slotChecks=new int[count]; slotFailures=new int[count];
            if(emptySlot>=0) Highlight(-1);
            // A failure takes precedence when checks share a slot.
            for(int i=0;i<chartRows.Length;i++) {
                int slot=Math.Min(count-1,(int)Math.Floor((Convert.ToDouble(chartRows[i][0])-first)*count/86400));
                checkPositions[i]=slot;
                if(slot<0 || slot>=count) continue;
                slotChecks[slot]++;
                if(Equals(chartRows[i][2],"down")) slotFailures[slot]++;
                int prior=heartbeatSlots[slot];
                if(prior<0 || Array.IndexOf(checkStates,chartRows[i][2] as string)>=Array.IndexOf(checkStates,chartRows[prior][2] as string))
                    heartbeatSlots[slot]=i;
            }
            double span=86400.0/count;
            foreach(var window in Sources.Map("Windows").Rows("offline")) {
                double start=window.Num("start"),end=window.Num("end");
                for(int i=0;i<count;i++)
                    if(heartbeatSlots[i]==-1 && first+span*i>=start && first+span*(i+1)<=end)
                        heartbeatSlots[i]=OfflineSlot;
            }
        }
        var g=e.Graphics;
        g.SmoothingMode=System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
        using(var pen=new Pen(UpColor,D(5))) {
            pen.StartCap=pen.EndCap=System.Drawing.Drawing2D.LineCap.Round;
            for(int i=0;i<count;i++) {
                int row=heartbeatSlots[i];
                string state=row<0?"missing":chartRows[row][2] as string;
                pen.Color=row==OfflineSlot?Blue:row<0?Color.FromArgb(128,128,128):CheckColor(state);
                float x=(i+.5f)*width/count;
                bool selected=emptySlot==i || cursorRow>=0 && checkPositions[cursorRow]==i;
                int inset=D(selected?3:state=="down"?4:6);
                g.DrawLine(pen,x,inset,x,D(23)-inset);
                if(selected && heartbeats.Focused)
                    g.DrawRectangle(Pens.White,(int)x-D(4),0,D(8),D(23));
            }
        }
        var flags=TextFormatFlags.NoPadding|TextFormatFlags.SingleLine;
        var bounds=new Rectangle(0,D(25),width,D(22));
        int slotIndex=cursorRow>=0?checkPositions[cursorRow]:-1;
        string detail=Sources.Map("Kuma").Yes("limited")?"Loading earlier checks…":"";
        if(slotIndex>=0 && slotChecks[slotIndex]>1) {
            detail=slotChecks[slotIndex]+" checks in this interval";
            if(slotFailures[slotIndex]>0) detail+="    ·    "+slotFailures[slotIndex]+" down";
        }
        if(detail!="" && TextRenderer.MeasureText(detail,Small).Width<width-D(138))
            TextRenderer.DrawText(g,detail,Small,bounds,Hint,flags|TextFormatFlags.HorizontalCenter);
        TextRenderer.DrawText(g,"24h ago",Small,bounds,Hint,flags);
        TextRenderer.DrawText(g,"Now",Small,bounds,Hint,flags|TextFormatFlags.Right);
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
        bool inside=i>=0 && i<heartbeatSlots.Length && e.Y<D(24);
        if(inside && heartbeatSlots[i]<0) { EmptyHeartbeat(i); return; }
        int row=inside?heartbeatSlots[i]:-1;
        if(row>=0 || !heartbeats.Focused) Highlight(row);
    }
    int rangeIndex=1, chartRequest, cursorRow=-1;
    string chartUid;
    double heartbeatEnd;
    int emptySlot=-1;
    Obj heartbeatReasons=new Obj();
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
    readonly Label ioStatus=Caption("",Small,Hint);
    readonly System.Collections.Generic.List<Panel> ioPlots=new System.Collections.Generic.List<Panel>();
    bool expandedCharts;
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

    static System.Diagnostics.Process StartSensorReader(string script) {
        var info=new System.Diagnostics.ProcessStartInfo {
            FileName=PowerShellPath,WorkingDirectory=System.IO.Path.GetDirectoryName(PowerShellPath),
            UseShellExecute=true,Verb="runas",WindowStyle=System.Diagnostics.ProcessWindowStyle.Hidden,
            Arguments="-NoLogo -NoProfile -NonInteractive -EncodedCommand "+Convert.ToBase64String(System.Text.Encoding.Unicode.GetBytes(script))
        };
        return System.Diagnostics.Process.Start(info);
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
            using(var process=StartSensorReader(script)) {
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

    Action<int> tourActivityCursor;
    void ClearActivity() {
        tourActivityCursor=null;
        activityRequest++;
        activityUid=null;
        DisposeActivityPlots(ioPlots);
        DisposeActivityPlots(activityPlots);
    }

    void DisposeActivityPlots(System.Collections.Generic.List<Panel> plots) {
        foreach(var panel in plots) panel.Dispose();
        plots.Clear();
    }

    void ToggleActivity() {
        ClearActivity();
        expandedCharts=!expandedCharts;
        chartScroll.AutoScrollPosition=Point.Empty;
        activityStatus.Text=ioStatus.Text="";
        Arrange();
        if(expandedCharts) LoadActivity();
        if(training) PositionCoach();
    }

    void LoadActivity() {
        if(!expandedCharts || IsDisposed) return;
        string uid=page=="Containers" && !training && Selected!=null && Selected.id.StartsWith("container:")?
            "io:"+Selected.id.Substring(10):"";
        double scan=snapshot.Num("scannedAt");
        bool reload=activityUid==null || activityRange!=rangeIndex || activityScan!=scan;
        if(!reload && uid==activityUid) return;
        if(uid!=activityUid || activityRange!=rangeIndex) {
            DisposeActivityPlots(ioPlots);
            chartScroll.AutoScrollPosition=Point.Empty;
            ioStatus.Text=uid==""?"Select a container":"Loading container I/O…";
        }
        if(activityUid==null || activityRange!=rangeIndex) activityStatus.Text="Loading host activity…";
        activityUid=uid; activityRange=rangeIndex; activityScan=scan;
        Arrange();
        if(reload) LoadPlots("visualizer:hardware",activityRequest,rangeIndex,scan);
        if(uid!="") LoadPlots(uid,activityRequest,rangeIndex,scan);
    }

    async void LoadPlots(string uid,int request,int range,double scan) {
        bool io=uid!="visualizer:hardware";
        var plots=io?ioPlots:activityPlots;
        var status=io?ioStatus:activityStatus;
        Func<bool> current=()=>!IsDisposed && request==activityRequest && range==activityRange &&
            scan==activityScan && (!io || uid==activityUid);
        try {
            int seconds=windows[range];
            var data=training?TourHardware(seconds):await Api("trend",new {uid,seconds});
            if(!current()) return;
            seconds=Math.Min(seconds,3600*Convert.ToInt32(snapshot.Map("effective").Get("historyHours")??24));
            var rows=data.Rows("points").ToArray();
            double end=data.Num("end");
            status.Text=(io?"Container I/O":"Windows host")+"    ·    "+(rows.Length==0?
                (io?"No paired Docker samples in this range":"Waiting for a Windows scan"):"Last sample "+When(rows.Last().Get("at")));
            if(!io) sensorMissing=(!display.Yes("hideTemps") && (rows.Length==0 || rows.Last().Get("cpuTemp")==null)) ||
                (!display.Yes("hidePower") && (rows.Length==0 || rows.Last().Get("cpuPower")==null));
            DisposeActivityPlots(plots);
            var cursors=new System.Collections.Generic.List<Action<Obj>>();
            Action<string,string,string[]> add=(name,unit,keys)=>{
                if(!io && (unit=="W" && display.Yes("hidePower") || keys.Any(k=>k.EndsWith("Temp")) && display.Yes("hideTemps") ||
                    name.StartsWith("Disk ") && display.Yes("hideDisks") || name=="Network" && display.Yes("hideNetwork"))) return;
                if(!io && !rows.Any(row=>keys.Any(k=>row.Get(k)!=null))) return;
                var panel=HardwarePlot(name,unit,keys,rows,end,seconds,cursors);
                plots.Add(panel); chartStack.Controls.Add(panel);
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
            if(training && page=="Overview") tourActivityCursor=index=>{
                var point=index>=0 && index<rows.Length?rows[index]:null;
                foreach(var cursor in cursors) cursor(point);
            };
            Arrange();
        } catch(Exception) {
            if(current()) {
                DisposeActivityPlots(plots);
                status.Text=(io?"Container I/O":"Host activity")+" unavailable. Refresh to retry.";
                Arrange();
            }
        }
    }

    Panel CreateChart(out Label title,out Label stat,out PlotView plot) {
        var panel=new Panel {BackColor=Surface};
        title=Caption("",Section,Ink);
        stat=Caption("",Small,Hint);
        stat.TextAlign=ContentAlignment.MiddleRight;
        plot=NewPlot();
        panel.Controls.AddRange(new Control[]{plot,title,stat});
        return panel;
    }

    void SizeChart(Panel panel,Label title,Label stat,PlotView plot,int split,int right,int extra=0,int bottom=0) {
        title.SetBounds(D(14),D(5),split-D(14),D(34));
        stat.SetBounds(split,D(7),panel.Width-split-right,D(32));
        plot.SetBounds(D(7),D(42)+extra,panel.Width-D(14),panel.Height-D(46)-extra-bottom);
    }

    int LegendLines(int count,int width) {
        if(count==0 || count==2 && width>=D(640)) return 0;
        int columns=Math.Max(1,width/D(162));
        return (count+columns-1)/columns;
    }

    Panel HardwarePlot(string name,string unit,string[] keys,Obj[] rows,double end,int seconds,System.Collections.Generic.List<Action<Obj>> cursors) {
        Label title,stat;
        PlotView plot;
        var panel=CreateChart(out title,out stat,out plot);
        title.Text=plot.AccessibleName=name;
        panel.Tag=0;
        if(!rows.Any(r=>keys.Any(k=>r.Get(k)!=null))) {
            stat.Text=rows.Length==0?"Waiting for samples":"Unavailable";
            plot.Visible=false;
            panel.Resize+=delegate { SizeChart(panel,title,stat,plot,panel.Width/2,D(14)); };
            return panel;
        }
        double divisor=unit=="MiB/s"?1048576:unit=="KiB/s"?1024:1;
        double gap=5+1.6*Math.Max(1,snapshot.Map("effective").Num("pollSeconds"));
        double peak=rows.Max(r=>keys.Max(k=>r.Num(k)))/divisor;
        bool counts=unit=="per interval";
        string suffix=unit=="%"?"%":counts?"":unit=="per second"?"/s":" "+unit;
        string format=peak<1?"0.###":"0.##";
        double step=Math.Pow(10,Math.Floor(Math.Log10(Math.Max(.001,peak))));
        double max=unit=="%"?100:peak==0?1:Math.Max(.002,step*(peak<=step?1:peak<=2*step?2:peak<=5*step?5:10));
        var model=ChartFrame(end,seconds,scale,max,suffix,unit=="%"?50:unit.EndsWith("/s")?94:82,format);
        if(counts && max<=2) model.Axes[1].MajorStep=1;
        var colors=new[]{Blue,Sea,Amber,Color.FromArgb(235,150,192),Color.FromArgb(183,170,250),Color.FromArgb(194,222,116)};
        bool single=keys.Length==1 && !name.StartsWith("Disk ");
        var labels=new Label[keys.Length];
        var names=new string[keys.Length];
        for(int i=0;i<keys.Length;i++) {
            string key=keys[i];
            names[i]=key.StartsWith("rx")?"Receive":key.StartsWith("tx")?"Send":key=="memoryBusy"?"VRAM busy":key=="gpu"?"GPU activity":key=="cpu"?"CPU":key.StartsWith("read ")||key.StartsWith("write ")?
                key.Substring(key.IndexOf(' ')+1):Sentence(key);
            Color color=colors[(i+(key=="vram" || key.EndsWith("Power")?1:0))%colors.Length];
            if(single) title.ForeColor=color;
            else {
                labels[i]=Caption("",Strong,color);
                panel.Controls.Add(labels[i]);
            }
            AddReadings(model,rows.Select(r=>new DataPoint(r.Num("at"),r.Get(key)==null?double.NaN:r.Num(key)/divisor)),gap,ChartColor(color),scale);
        }
        plot.Model=model;
        panel.Tag=single?0:keys.Length;
        panel.Resize+=delegate {
            int lines=LegendLines((int)panel.Tag,panel.Width);
            int split=panel.Width-D(116);
            SizeChart(panel,title,stat,plot,split,D(14),D(23*lines));
            if(single) return;
            bool inline=lines==0;
            title.Visible=!inline || name!="GPU activity" && keys[0]!="download" && keys[0]!="cpu";
            int left=D(14)+(inline && title.Visible?D(118):0);
            int columns=inline?keys.Length:(keys.Length+lines-1)/lines;
            int width=inline?Math.Min(D(245),(split-left)/columns):(panel.Width-D(28))/columns;
            for(int i=0;i<keys.Length;i++) {
                labels[i].Font=inline?Section:Strong;
                labels[i].SetBounds(left+width*(i%columns),inline?D(5):D(39+23*(i/columns)),width,inline?D(34):D(22));
            }
        };
        Action<Obj> show=row=>{
            bool inspect=row!=null;
            row=row??rows.Last();
            for(int i=0;i<keys.Length;i++) {
                string value=row.Get(keys[i])==null?"—":(row.Num(keys[i])/divisor).ToString(format)+suffix;
                if(single) title.Text=name+"   "+value;
                else labels[i].Text=names[i]+"   "+value;
            }
            stat.Text=inspect?When(row.Get("at")):display.Yes("hidePeaks")?"":"Peak "+peak.ToString(format)+suffix;
        };
        show(null);
        Obj hover=null;
        cursors.Add(row=>{
            if(row==hover) return;
            hover=row; show(row);
            model.Annotations.Clear();
            if(row!=null) {
                double at=row.Num("at");
                ChartCursor(model,at,scale);
                for(int i=0;i<keys.Length;i++) if(row.Get(keys[i])!=null)
                    ChartMarker(model,at,row.Num(keys[i])/divisor,(single?title:labels[i]).ForeColor,scale);
            }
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

    readonly Button hardware=ActionButton("Expand");
    void CreateCharts() {
        hardware.Click+=delegate { ToggleActivity(); };
        chartStack.Controls.Add(ioStatus);
        chartScroll.Controls.Add(chartStack);
        chartStack.Controls.Add(activityStatus);
        chartStack.Controls.Add(sensorButton);
        sensorButton.AccessibleName="Read CPU package sensors as administrator for up to one hour";
        sensorButton.Click+=delegate { ToggleSensors(); };
        metrics.Controls.AddRange(new Control[]{chartScroll,hardware,chartSummary,scanSettings});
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
            var half=halves[i]=CreateChart(out plotNames[i],out plotStats[i],out plots[i]);
            chartStack.Controls.Add(half);
            var plot=plots[i];
            plot.MouseMove+=delegate(object sender,MouseEventArgs e) { InspectChart((PlotView)sender,e); };
            plot.MouseLeave+=delegate { if(!heartbeats.Focused) Highlight(-1); };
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
        chartSummary.SetBounds(0,0,start-D(142),D(42));
        for(int i=0;i<4;i++) {
            ranges[i].Visible=!Latency;
            var parent=metrics;
            if(ranges[i].Parent!=parent) parent.Controls.Add(ranges[i]);
            ranges[i].SetBounds(start+i*D(42),Latency?D(7):0,D(42)-1,D(Latency?30:42));
            counters[i].Visible=page=="Overview";
            counters[i].Font=w<D(820)?Small:Strong;
            counters[i].SetBounds(i*(start-D(12))/4,0,(start-D(12))/4-1,D(42));
        }
        halves[1].Visible=!Latency;
        plots[0].Visible=!Latency || !statusOnly;
        heartbeats.Visible=Latency && heartbeatEnd>0;
        heartbeats.SetBounds(D(14),statusOnly?D(41):height-D(50),width-D(28),D(50));
        hardware.Visible=!CollectorCharts && !Latency;
        hardware.Text=expandedCharts?"Collapse":"Expand";
        hardware.AccessibleName=expandedCharts?"Collapse activity charts":"Expand Windows host activity";
        var host=expandedCharts?metrics:halves[1];
        if(hardware.Parent!=host) host.Controls.Add(hardware);
        hardware.SetBounds(expandedCharts?w-D(92):width-D(89),D(expandedCharts?5:6),D(expandedCharts?92:78),D(expandedCharts?32:29));
        ioStatus.Visible=expandedCharts && page=="Containers" && !training;
        activityStatus.Visible=expandedCharts;
        sensorButton.Visible=expandedCharts && !training && (sensorStop!=null ||
            sensorMissing && System.IO.File.Exists(@"C:\Program Files (x86)\FanControl\LibreHardwareMonitorLib.dll"));
        int bottom=height;
        if(expandedCharts) {
            Action<System.Collections.Generic.List<Panel>> layout=panels=>{
                for(int i=0;i<panels.Count;i+=2) {
                    int rowWidth=i+1==panels.Count?available:width;
                    int rowHeight=height+D(23*panels.Skip(i).Take(2).Max(p=>LegendLines((int)p.Tag,rowWidth)));
                    for(int j=0;j<2 && i+j<panels.Count;j++)
                        panels[i+j].SetBounds(j*(width+D(12)),bottom,rowWidth,rowHeight);
                    bottom+=rowHeight+D(10);
                }
            };
            if(ioStatus.Visible) {
                ioStatus.SetBounds(0,bottom,available,D(32));
                bottom+=D(32);
                layout(ioPlots);
            }
            activityStatus.SetBounds(0,bottom,available-D(sensorButton.Visible?159:0),D(32));
            sensorButton.SetBounds(available-D(150),bottom+D(2),D(150),D(28));
            bottom+=D(32);
            layout(activityPlots);
        }
        chartStack.Size=new Size(available,bottom);
        for(int i=0;i<(Latency?1:2);i++) {
            halves[i].SetBounds(i*(width+D(12)),0,width,height);
            int label=Latency?Math.Min(D(280),width/2):CollectorCharts?D(158):D(170);
            plotStats[i].Visible=Latency || CollectorCharts || !display.Yes("hidePeaks");
            SizeChart(halves[i],plotNames[i],plotStats[i],plots[i],label,
                D(i==1 && hardware.Visible && !expandedCharts?95:14),0,Latency?D(48):0);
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
        int activeRange=Latency?3:rangeIndex;
        int seconds=Latency?86400:Math.Min(windows[activeRange],historyHours*3600);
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
        emptySlot=-1; heartbeatEnd=0; heartbeatReasons=new Obj();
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
        double end=training && page=="Overview"?snapshot.Num("scannedAt"):Now;
        object[] rows=recent;
        if(training) rows=TourReadings(uid,seconds,end);
        else if(Latency || seconds>3600) {
            try {
                var data=await Api("trend",new {uid,seconds=windows[activeRange]});
                if(IsDisposed || request!=chartRequest) return;
                end=data.Num("end");
                rows=data.Items("points");
                if(Latency) heartbeatReasons=data.Map("reasons");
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
            heartbeatEnd=end;
            statusOnly=!display.Yes("showLatency") || chartRows.All(r=>r[1]==null);
            Arrange();
            heartbeats.Invalidate();
        }
        if(Latency && statusOnly) {
            plotNames[0].ForeColor=fresh?CheckColor(reading.Str("state")):Hint;
            plots[0].AccessibleName="Status";
            plotNames[0].Text=latestReading[0]="Monitor   "+(fresh?Sentence(reading.Str("state")):"Stale");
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
                if(fresh && reading.Str("state")=="disabled") stat="Excluded from health totals";
                else if(up+down>0) stat=up+" of "+(up+down)+" up";
                else if(chartRows.Length>0) stat="No completed checks";
                else stat=reading.Get("heartbeat")==null?"No heartbeat reported":"Last heartbeat   "+When(reading.Get("heartbeat"));
                if(chartRows.Length==1 && values.Length==0) stat+="    ·    "+When(chartRows[0][0]);
                if(!statusOnly && values.Length>0) {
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
        double peak=rows.Where(r=>r[column]!=null).Select(r=>Convert.ToDouble(r[column])).DefaultIfEmpty().Max();
        double step=Math.Pow(10,Math.Floor(Math.Log10(Math.Max(1,peak))));
        double max=column==2 && peak<=100?100:peak<=2?2:step*(peak<=step?1:peak<=2*step?2:peak<=5*step?5:10);
        if(collector && column==1 && peak<=1) max=peak<=0.2?0.2:peak<=0.5?0.5:1;
        var model=ChartFrame(end,seconds,dpi,max,latency?" ms":collector && column==2?" MiB":"%",collector && column==2?70:latency?62:50);
        AddReadings(model,rows.Select(r=>new DataPoint(Convert.ToDouble(r[0]),r[column]==null?double.NaN:Convert.ToDouble(r[column]))),gap,color,dpi);
        return model;
    }

    static PlotModel ChartFrame(double end,int seconds,double dpi,double max,string suffix,int margin,string format="0.##") {
        var model=new PlotModel {
            PlotAreaBorderThickness=new OxyThickness(0),Background=ChartColor(Surface),
            PlotMargins=new OxyThickness(margin*dpi,10*dpi,22*dpi,26*dpi),
            Padding=new OxyThickness(0),DefaultFont="Segoe UI",DefaultFontSize=12*dpi,TextColor=ChartColor(Hint)
        };
        model.Axes.Add(new LinearAxis {
            Position=AxisPosition.Bottom,Minimum=end-seconds*1.015,Maximum=end+seconds*0.015,
            MajorStep=seconds==900?300:seconds==21600?7200:seconds/4,
            LabelFormatter=x=>DateTimeOffset.FromUnixTimeSeconds((long)x).LocalDateTime.ToString("HH:mm"),
            IsPanEnabled=false,IsZoomEnabled=false,TickStyle=TickStyle.None,AxisTickToLabelDistance=6*dpi
        });
        model.Axes.Add(new LinearAxis {
            Position=AxisPosition.Left,Minimum=-max*0.08,Maximum=max*1.08,MajorStep=max/2,
            LabelFormatter=y=>y.ToString(format)+suffix,
            IsPanEnabled=false,IsZoomEnabled=false,TickStyle=TickStyle.None,AxisTickToLabelDistance=7*dpi,
            MajorGridlineStyle=LineStyle.Solid,MajorGridlineColor=ChartColor(Line),MajorGridlineThickness=dpi
        });
        return model;
    }

    static void AddReadings(PlotModel model,System.Collections.Generic.IEnumerable<DataPoint> readings,double gap,OxyColor color,double dpi) {
        var endpoints=new ScatterSeries {MarkerType=MarkerType.Circle,MarkerSize=2.9*dpi,MarkerFill=color};
        AreaSeries line=null;
        double last=0;
        foreach(var point in readings) {
            double at=point.X;
            if(line!=null && (double.IsNaN(point.Y) || at-last>gap)) {
                var p=line.Points.Last();
                endpoints.Points.Add(new ScatterPoint(p.X,p.Y));
                line=null;
            }
            if(double.IsNaN(point.Y)) continue;
            if(line==null) {
                line=new AreaSeries {Color=color,Color2=OxyColors.Transparent,StrokeThickness=1.8*dpi,
                    Fill=OxyColor.FromAColor(27,color),ConstantY2=0,MinimumSegmentLength=0};
                model.Series.Add(line);
            }
            line.Points.Add(point);
            last=at;
        }
        if(line!=null) endpoints.Points.Add(new ScatterPoint(last,line.Points.Last().Y));
        model.Series.Add(endpoints);
    }

    static void ChartCursor(PlotModel model,double at,double dpi) {
        model.Annotations.Add(new LineAnnotation {Type=LineAnnotationType.Vertical,X=at,
            Color=ChartColor(Hint),StrokeThickness=dpi,LineStyle=LineStyle.Dash});
    }
    static void ChartMarker(PlotModel model,double at,double value,Color color,double dpi) {
        model.Annotations.Add(new PointAnnotation {
            X=at,Y=value,Shape=MarkerType.Circle,Size=4*dpi,Fill=ChartColor(color),Stroke=ChartColor(Surface),StrokeThickness=dpi});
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
        if(row==cursorRow && emptySlot<0) return;
        emptySlot=-1;
        cursorRow=row;
        if(tourActivityCursor!=null) tourActivityCursor(row);
        if(Latency) {
            heartbeats.Invalidate();
            heartbeats.Announce(row<0?"Monitor heartbeats":String.Format("Check {0} of {1}, {2}, {3}",
                row+1,chartRows.Length,CheckLabel(chartRows[row]),CheckDetail(chartRows[row])));
        }
        for(int i=0;i<(Latency?1:2);i++) {
            var model=plots[i].Model;
            if(Latency) {
                plotNames[i].ForeColor=row<0?currentStatusColor:CheckColor(chartRows[row][2] as string);
                plotStats[i].ForeColor=row<0?summaryColor:Hint;
            }
            if(model==null && Latency && statusOnly) {
                plotNames[i].Text=row<0?latestReading[i]:CheckLabel(chartRows[row]);
                plotStats[i].Text=row<0?summary[i]:CheckDetail(chartRows[row]);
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
                if(Latency) value=CheckLabel(sample);
                plotNames[i].Text=Latency?value:plots[i].AccessibleName+"   "+value;
                plotStats[i].Text=Latency?CheckDetail(sample):When(at);
                ChartCursor(model,at,scale);
                if(sample[i+1]!=null) ChartMarker(model,at,Convert.ToDouble(sample[i+1]),plotNames[i].ForeColor,scale);
            }
            plots[i].InvalidatePlot(false);
        }
    }
}
