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
    static double CheckRadius(string state) {
        return state=="down"?4:state=="up"?2.4:3;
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

    void CreateCharts() {
        metrics.Controls.AddRange(new Control[]{chartSummary,scanSettings});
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
            metrics.Controls.Add(half);
            plotNames[i]=Caption("",Section,Ink);
            plotStats[i]=Caption("",Small,Hint);
            plotStats[i].TextAlign=ContentAlignment.MiddleRight;
            var plot=plots[i]=NewPlot();
            plot.MouseMove+=delegate(object sender,MouseEventArgs e) { InspectChart((PlotView)sender,e); };
            plot.MouseLeave+=delegate { Highlight(-1); };
            half.Controls.AddRange(new Control[]{plot,plotNames[i],plotStats[i]});
        }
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
        int head=Latency?0:D(54), width=Latency?w:(w-D(12))/2;
        int height=Math.Min(D(217),Math.Max(D(146),h/3-D(54)));
        metrics.SetBounds(D(24),top,w,height+head);
        int start=w-D(Latency?180:168);
        chartSummary.Visible=scanSettings.Visible=CollectorCharts || page=="Containers";
        scanSettings.Text=page=="Containers"?"Restart alert":"Scan settings";
        scanSettings.SetBounds(start-D(134),D(5),D(122),D(32));
        chartSummary.SetBounds(0,0,start-D(142),D(42));
        for(int i=0;i<4;i++) {
            ranges[i].SetBounds(start+i*D(42),Latency?D(7):0,D(42)-1,D(Latency?30:42));
            counters[i].Visible=page=="Overview";
            counters[i].Font=w<D(820)?Small:Strong;
            counters[i].SetBounds(i*(start-D(12))/4,0,(start-D(12))/4-1,D(42));
        }
        halves[1].Visible=!Latency;
        for(int i=0;i<(Latency?1:2);i++) {
            halves[i].SetBounds(i*(width+D(12)),head,width,height);
            int label=Latency?D(227):CollectorCharts?D(158):D(170);
            plotNames[i].SetBounds(D(14),D(5),label-D(14),D(34));
            plotStats[i].SetBounds(label,D(7),width-label-D(Latency?195:14),D(32));
            plots[i].SetBounds(D(7),D(42),width-D(14),height-D(46));
        }
        return height+head;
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
        int request=++chartRequest;
        chartUid=uid; chartSource=src; chartFresh=fresh;
        int historyHours=Convert.ToInt32(snapshot.Map("effective").Get("historyHours")??24);
        int lastRange=historyHours==1?1:historyHours<=6?2:3;
        rangeIndex=Math.Min(rangeIndex,lastRange);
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
                if(CollectorCharts) chartSummary.Text="Collector history unavailable";
                foreach(var label in plotStats) label.Text="History unavailable";
                return;
            }
        }
        chartRows=rows.OfType<object[]>().Where(r=>r.Length==3 && Convert.ToDouble(r[0])>=end-seconds).ToArray();
        if(Latency && chartRows.All(r=>r[1]==null) && (chartRows.Length>0 || reading.Str("check")=="push")) {
            // Push monitors may report less frequently than their configured timeout.
            if(reading.Str("check")=="push" && chartRows.Length>=4) {
                var times=chartRows.Select(r=>Convert.ToDouble(r[0])).ToArray();
                var steps=times.Skip(1).Zip(times,(b,a)=>b-a).OrderBy(t=>t).ToArray();
                chartGap=Math.Max(chartGap,1.6*steps[steps.Length/2]+5);
            }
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
                plotStats[i].ForeColor=down>0?Amber:Hint;
            }
            else plotStats[i].ForeColor=Hint;
            plotStats[i].Text=summary[i]=stat;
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
    }

    string FormatReading(object value,int index) {
        if(CollectorCharts && index==1 && value!=null) return Convert.ToDouble(value).ToString("0.#")+" MiB";
        return value==null?"—":Convert.ToDouble(value).ToString("0.##")+(Latency?" ms":"%");
    }

    static OxyColor ChartColor(Color c) { return OxyColor.FromRgb(c.R,c.G,c.B); }

    static PlotModel ChartModel(object[][] rows,double end,int seconds,double gap,int column,bool latency,double dpi,bool collector) {
        var color=ChartColor(column==1 && !latency?Blue:Sea);
        bool statusOnly=latency && rows.All(r=>r[1]==null);
        var model=new PlotModel {
            PlotAreaBorderThickness=new OxyThickness(0),Background=ChartColor(Surface),
            PlotMargins=new OxyThickness((statusOnly?92:collector && column==2?70:latency?62:50)*dpi,10*dpi,22*dpi,26*dpi),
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
            Position=AxisPosition.Left,Minimum=-max*0.08,Maximum=max*1.08,MajorStep=max/2,StartPosition=latency?0.18:0,IsAxisVisible=!statusOnly,
            LabelFormatter=y=>y.ToString("0.##")+(latency?" ms":collector && column==2?" MiB":"%"),
            IsPanEnabled=false,IsZoomEnabled=false,TickStyle=TickStyle.None,AxisTickToLabelDistance=7*dpi,
            MajorGridlineStyle=LineStyle.Solid,MajorGridlineColor=ChartColor(Line),MajorGridlineThickness=dpi
        });
        if(statusOnly) {
            var states=checkStates.Reverse().Where(s=>s=="up" || s=="down" || rows.Any(r=>Equals(r[2],s))).ToArray();
            var axis=(LinearAxis)model.Axes[1];
            axis.IsAxisVisible=true;
            axis.StartPosition=0;
            axis.Minimum=-.25;
            axis.Maximum=states.Length-.75;
            axis.MajorStep=1;
            axis.LabelFormatter=y=>y>=0 && y<states.Length?Sentence(states[(int)y]):"";
            var path=new AreaSeries {Color=color,Color2=OxyColors.Transparent,StrokeThickness=1.8*dpi,
                Fill=OxyColor.FromAColor(27,color),ConstantY2=-.25,MinimumSegmentLength=0};
            model.Series.Add(path);
            var markers=new ScatterSeries {MarkerType=MarkerType.Circle,MarkerSize=2.8*dpi,MarkerFill=color};
            var failures=new ScatterSeries {MarkerType=MarkerType.Diamond,MarkerSize=4*dpi,MarkerFill=ChartColor(Amber)};
            foreach(var row in rows) {
                double at=Convert.ToDouble(row[0]);
                int level=Array.IndexOf(states,Convert.ToString(row[2]));
                if(level<0) { path.Points.Add(DataPoint.Undefined); continue; }
                if(path.Points.Count>0) {
                    var prev=path.Points.Last();
                    path.Points.Add(at-prev.X<=gap?new DataPoint(at,prev.Y):DataPoint.Undefined);
                }
                path.Points.Add(new DataPoint(at,level));
                (level==0?failures:markers).Points.Add(new ScatterPoint(at,level));
            }
            model.Series.Add(markers);
            model.Series.Add(failures);
            return model;
        }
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
        if(latency) {
            model.Axes.Add(new LinearAxis {Key="checks",Position=AxisPosition.Left,IsAxisVisible=false,
                Minimum=0,Maximum=1,EndPosition=0.18,IsPanEnabled=false,IsZoomEnabled=false});
            // Draw failures last so a nearby successful check cannot cover them at 24h.
            foreach(string state in checkStates) {
                var checks=new ScatterSeries {YAxisKey="checks",BinSize=0,
                    MarkerType=state=="down"?MarkerType.Diamond:state=="pending"?MarkerType.Triangle:MarkerType.Square,
                    MarkerSize=CheckRadius(state)*dpi,
                    MarkerFill=ChartColor(state=="up"?Sea:state=="down"?Amber:state=="pending"?Hint:Blue)};
                foreach(var row in rows)
                    if(Equals(row[2],state)) checks.Points.Add(new ScatterPoint(Convert.ToDouble(row[0]),0.5));
                if(checks.Points.Count>0) model.Series.Add(checks);
            }
        }
        return model;
    }

    void InspectChart(PlotView plot,MouseEventArgs e) {
        var model=plot.Model;
        if(model==null || chartRows.Length==0 || !model.PlotArea.Contains(e.X,e.Y)) {
            Highlight(-1); return;
        }
        Highlight(ChartPoint(model,chartRows,e.X,e.Y,scale,chartGap));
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
        if(model.Axes.Count>2 && model.Axes[2].InverseTransform(y)<=1) {
            // Resolve overlapping markers in the same order they were painted.
            double span=CheckRadius("down")*pixel;
            int start=lo;
            while(start>0 && Convert.ToDouble(chartRows[start-1][0])>=at-span) start--;
            int best=-1,priority=-1;
            double nearest=double.MaxValue;
            for(int i=start;i<chartRows.Length;i++) {
                double delta=Math.Abs(Convert.ToDouble(chartRows[i][0])-at);
                if(delta>span) break;
                string state=Convert.ToString(chartRows[i][2]);
                int rank=Array.IndexOf(checkStates,state);
                if(delta<=pixel*CheckRadius(state) && (rank>priority || (rank==priority && delta<nearest))) {
                    best=i; priority=rank; nearest=delta;
                }
            }
            return best;
        }
        double distance=Math.Abs(Convert.ToDouble(chartRows[lo][0])-at);
        return distance<=Math.Max(gap/2,pixel*3)?lo:-1;
    }

    void Highlight(int row) {
        if(row==cursorRow) return;
        cursorRow=row;
        for(int i=0;i<(Latency?1:2);i++) {
            var model=plots[i].Model;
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
