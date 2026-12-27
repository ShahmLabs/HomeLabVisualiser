using Media = System.Windows.Media;
using WPoint = System.Windows.Point;
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Windows.Forms;
using Obj = System.Collections.Generic.Dictionary<string,object>;

partial class Dashboard {
    readonly Panel map=new Panel { BackColor=Surface };
    readonly Button mapCenter=ActionButton(""),mapBack=ActionButton("Back"),
        trace=ActionButton("Trace impact"),export=ActionButton("Export");
    readonly Button[,] links=new Button[2,3];
    readonly Button[] directions={ActionButton("Incoming"),ActionButton("Outgoing")};
    readonly int[] starts=new int[2];
    readonly Stack<string> trail=new Stack<string>();
    string focusId="";
    string mapGroup="";
    bool finding;

    sealed class MapLink {
        public string id,kind,relation,source,state,label,group,ratio;
        public int side,count;
    }

    static string MapKind(string kind,int count) {
        if(kind=="wsl") return "WSL";
        if(kind=="gpuEngine") kind="GPU engine";
        if(kind=="vhdx") kind="virtual disk";
        if(kind=="udp") return "UDP";
        if(kind=="dns") return "DNS";
        if(kind=="bind") kind="bind mount";
        if(kind=="proxy" && count>1) return "Proxies";
        return Sentence(kind)+(count==1?"":kind=="process"?"es":"s");
    }
    static MapLink[] Branch(MapLink[] adjacent,bool expanded) {
        if(expanded || adjacent.Length<=6) return adjacent;
        var groups=adjacent.GroupBy(l=>l.group).ToArray();
        if(groups.Length==1) return adjacent;
        return groups.OrderByDescending(g=>g.First().kind=="container").ThenByDescending(g=>g.Count())
            .Select(g=>{
                var link=g.First();
                if(g.Count()==1) return link;
                return new MapLink {ratio=g.All(l=>l.ratio==link.ratio)?link.ratio:"Mixed",group=g.Key,side=link.side,relation=link.relation,source=link.source,kind=link.kind,
                    label=MapKind(link.kind,g.Count())+"   ("+g.Count()+")   ›",count=g.Count(),
                    state=g.Any(l=>l.state=="Stale")?"Stale":""};
            }).ToArray();
    }

    void SetMapGroup(string group) {
        mapGroup=group;
        starts[0]=starts[1]=offset=0;
        if(search.Text!="") search.Clear();
        else Populate();
    }

    sealed class KeyCanvas : Panel {
        protected override bool IsInputKey(Keys keyData) {
            switch(keyData & Keys.KeyCode) {
                case Keys.Left: case Keys.Right: case Keys.Up: case Keys.Down:
                case Keys.Enter: case Keys.Space: case Keys.Home: case Keys.End: return true;
            }
            return base.IsInputKey(keyData);
        }
        public void Announce(string label) {
            if(AccessibleName==label) return;
            AccessibleName=label;
            AccessibilityNotifyClients(AccessibleEvents.NameChange,-1);
        }
        public KeyCanvas() { DoubleBuffered=true; ResizeRedraw=true; TabStop=true; SetStyle(ControlStyles.Selectable,true); }
    }
    sealed class MapDot {
        public string id,label;
        public MapDot group;
        public int count,degree,slot,rank,healthy,issues;
        public double weight,targetX,targetY;
        public float x,y;
        public PointF screen;
        public Rectangle caption;
        public float radius;
        public Color color;
    }
    sealed class MapArc {
        public MapDot from,to;
        public string ratio;
        public int count;
        public System.Drawing.Drawing2D.DashStyle style;
    }
    readonly KeyCanvas canvas=new KeyCanvas {BackColor=Surface,AccessibleName="All infrastructure connections"};
    readonly Button allConnections=ActionButton("All connections"),detailMode=ActionButton("All nodes"),
        spreadMode=ActionButton("Expand"),
        zoomIn=ActionButton("+"),zoomOut=ActionButton("−"),fitGraph=ActionButton("Fit"),clearGroup=ActionButton("");
    readonly Dictionary<string,MapDot> dots=new Dictionary<string,MapDot>();
    MapDot[] hubs=new MapDot[0];
    MapArc[] arcs=new MapArc[0],bundles=new MapArc[0];
    readonly Panel minimap=new Panel {BackColor=Paper,Visible=false,Cursor=Cursors.Cross,AccessibleName="Recenter map"};
    MapDot hover;
    string groupFilter="",keyboardId="",groupBy="Kind";
    readonly Button grouping=ActionButton("By kind ▾");
    Obj mapLabels=new Obj();
    sealed class MapLevel {
        public string key,id,label;
        public Obj labels;
        public float zoom;
        public PointF shift;
        public bool individual,spread;
    }
    readonly Stack<MapLevel> mapLevels=new Stack<MapLevel>();
    readonly Button mapUp=ActionButton("Back");
    bool wholeMap=true,individual,spread,dragged;
    int graphSide=1,placedColumns;
    float zoom=1;
    PointF shift;
    Point dragStart,dragLast;
    bool OverviewMap { get { return page=="Topology map" && wholeMap; } }

    static System.Drawing.Drawing2D.DashStyle EvidenceStyle(Obj source,string relation) {
        switch(source.Map("edgeEvidence").Str(relation)) {
            case "observed": return System.Drawing.Drawing2D.DashStyle.Solid;
            case "configured": return System.Drawing.Drawing2D.DashStyle.Dot;
            default: return System.Drawing.Drawing2D.DashStyle.Dash;
        }
    }
    bool CurrentLink(string source,Obj edge) {
        return LinkCurrent(source) && LinkCurrent(owners.Str(edge.Str("a"))) && LinkCurrent(owners.Str(edge.Str("b")));
    }
    bool LinkCurrent(string source) {
        return Fresh(source) && !Sources.Map(source).Yes("reused");
    }
    static string Ratio(IEnumerable<string> values) {
        return values.Distinct().Skip(1).Any()?"N":"1";
    }
    void ParentGroup() {
        if(mapLevels.Count==0 || !grouping.Enabled) return;
        var parent=mapLevels.Pop();
        mapLabels=parent.labels;
        groupBy=parent.key; groupFilter=parent.id; offset=0;
        grouping.Text="By "+groupBy.ToLowerInvariant()+" ▾";
        SetGraphMode(parent.individual,parent.spread);
        zoom=parent.zoom; shift=parent.shift;
        Populate();
    }
    async void ChangeGrouping(string key) {
        var selected=hubs.FirstOrDefault(h=>h.id==groupFilter && h.id!="outside");
        var parent=selected==null?null:new MapLevel {key=groupBy,id=selected.id,label=selected.label,
            labels=mapLabels,zoom=zoom,shift=shift,individual=individual,spread=spread};
        if(MapLabels.Contains(key)) {
            int token=generation;
            grouping.Enabled=false;
            try {
                using(var progress=BeginRead("Reading private topology labels…")) {
                    var all=(await Api("notes")).Map("notes");
                    var labels=await System.Threading.Tasks.Task.Run(()=>all.ToDictionary(
                        p=>p.Key,p=>(object)ReadNote(p.Key,(Obj)p.Value).Str(key)));
                    if(IsDisposed || token!=generation) return;
                    mapLabels=labels;
                }
            } catch(Exception) {
                if(!IsDisposed && token==generation) footer.Text="Cannot read private labels. Check the collector and Windows account.";
                return;
            } finally { if(!IsDisposed) grouping.Enabled=true; }
        } else mapLabels=new Obj();
        if(parent!=null) mapLevels.Push(parent);
        groupBy=key;
        grouping.Text="By "+key.ToLowerInvariant()+" ▾";
        groupFilter=""; offset=0;
        SetGraphMode(false,false);
        Populate();
    }
    Obj GroupMembership(string groupBy,Obj mapLabels) {
        var membership=new Obj();
        if(groupBy=="Host") {
            foreach(var source in Sources.Values.OfType<Obj>()) foreach(var edge in source.Rows("edges")) {
                string target=edge.Str("b");
                if(!target.StartsWith("host:") || !nodes.ContainsKey(target)) continue;
                switch(edge.Str("relation")) {
                    case "runs on": case "attached to": case "registered on": case "configured on": case "active on":
                        membership[edge.Str("a")]=ComponentName(nodes.Map(target)); break;
                }
            }
        }
        if(groupBy=="Stack") {
            var docker=Sources.Map("Docker");
            foreach(var entry in docker.Map("nodes")) {
                var component=(Obj)entry.Value;
                if(component.Str("kind")=="compose") membership[entry.Key]=component.Str("name").Split('/')[0];
            }
            foreach(var edge in docker.Rows("edges"))
                if(edge.Str("relation")=="instantiated by") membership[edge.Str("b")]=membership.Str(edge.Str("a"));
        }
        var groups=new Obj();
        foreach(var p in nodes) {
            var n=(Obj)p.Value;
            string kind=n.Str("kind"),label=kind;
            if(groupBy=="Collector") label=kind=="host"?"Shared host":owners.Str(p.Key);
            else if(groupBy=="Host") label=kind=="host"?ComponentName(n):membership.Str(p.Key);
            else if(groupBy=="Stack") label=membership.Str(p.Key);
            else if(groupBy=="Platform") {
                switch(owners.Str(p.Key)) {
                    case "Windows": case "Events": case "Network": label="Windows"; break;
                    case "Docker": label="Docker"; break;
                    case "WSL": label="WSL"; break;
                    default: label=""; break;
                }
                if(kind=="host") label="Windows";
            }
            else if(groupBy!="Kind") label=mapLabels.Str(p.Key);
            groups[p.Key]=groupBy=="Kind"?kind:label==""?"unassigned":"group:"+label;
        }
        return groups;
    }
    string GroupCaption(string id) {
        if(id=="outside") return "Neighbors";
        if(groupBy=="Kind") return MapKind(id,1);
        if(id=="unassigned") return groupBy=="Stack"?"No stack link":groupBy=="Host"?"No host link":groupBy=="Platform"?"Unknown":"Unassigned";
        string raw=id.Substring(6);
        return groupBy=="Stack"?ServiceName(raw):raw;
    }
    void BuildOverview(Func<Obj,string> ratio,Obj[] edges) {
        healthAt=0;
        sharedPixel=false; visibleDots.Clear(); dots.Clear(); hover=moveGroup=null;
        var kinds=new Dictionary<string,MapDot>();
        var groups=GroupMembership(groupBy,mapLabels);
        if(mapLevels.Count>0) {
            foreach(var level in mapLevels) {
                var parent=GroupMembership(level.key,level.labels);
                foreach(var id in groups.Keys.Where(id=>parent.Str(id)!=level.id).ToArray()) groups.Remove(id);
            }
            var inside=new HashSet<string>(groups.Keys);
            foreach(var edge in edges) {
                string a=edge.Str("a"),b=edge.Str("b");
                if(inside.Contains(a)!=inside.Contains(b)) groups[inside.Contains(a)?b:a]="outside";
            }
        }
        foreach(var p in groups) {
            var n=nodes.Map(p.Key);
            string kind=(string)p.Value;
            MapDot hub;
            if(!kinds.TryGetValue(kind,out hub)) {
                hub=new MapDot {id=kind,label=GroupCaption(kind),color=Blue};
                kinds.Add(kind,hub);
            }
            hub.count++;
            var dot=new MapDot {id=p.Key,label=ComponentName(n),group=hub};
            dots.Add(p.Key,dot);
        }
        var links=new List<MapArc>();
        foreach(var source in Sources.Values.OfType<Obj>()) foreach(var edge in source.Rows("edges")) {
            MapDot a,b;
            if(!dots.TryGetValue(edge.Str("a"),out a) || !dots.TryGetValue(edge.Str("b"),out b)) continue;
            if(a.group.id=="outside" && b.group.id=="outside") continue;
            a.degree++; b.degree++;
            a.group.degree++; b.group.degree++;
            links.Add(new MapArc {from=a,to=b,count=1,ratio=ratio(edge),style=EvidenceStyle(source,edge.Str("relation"))});
        }
        arcs=links.ToArray();
        bundles=arcs.Where(e=>e.from.group!=e.to.group).GroupBy(e=>new {a=e.from.group,b=e.to.group,e.style})
            .Select(g=>new MapArc {from=g.Key.a,to=g.Key.b,count=g.Count(),style=g.Key.style,
                ratio=g.All(e=>e.ratio==g.First().ratio)?g.First().ratio:"Mixed"}).ToArray();
        hubs=kinds.Values.OrderByDescending(g=>g.degree).ThenBy(g=>g.id).ToArray();
        if(!kinds.ContainsKey(groupFilter)) groupFilter="";
        graphSide=Math.Max(1,(int)Math.Ceiling(Math.Sqrt(hubs.Length)));
        var slots=new List<PointF>();
        if(hubs.Length==1) slots.Add(new PointF(.5f,.5f));
        else if(hubs.Length==2) slots.AddRange(new[]{new PointF(.5f,1),new PointF(1.5f,1)});
        else if(hubs.Length==3) slots.AddRange(new[]{new PointF(1,.5f),new PointF(.5f,1.42f),new PointF(1.5f,1.42f)});
        else for(int i=0;i<graphSide*graphSide;i++)
            slots.Add(new PointF(i%graphSide+(i/graphSide%2==0?.43f:.57f),i/graphSide+.5f));
        // Place well-connected groups centrally, then minimize distance to placed neighbors.
        var placed=new HashSet<MapDot>();
        placedColumns=0;
        foreach(var hub in hubs) {
            var adjacent=bundles.Where(e=>e.from==hub && placed.Contains(e.to) || e.to==hub && placed.Contains(e.from)).ToArray();
            var slot=slots.OrderBy(p=>{
                double cost=Math.Pow(p.X-graphSide*.5,2)+Math.Pow(p.Y-graphSide*.5,2);
                foreach(var e in adjacent) {
                    var peer=e.from==hub?e.to:e.from;
                    cost+=Math.Log(1+e.count)*(Math.Pow(p.X-peer.x,2)+Math.Pow(p.Y-peer.y,2));
                }
                return cost;
            }).First();
            slots.Remove(slot); placed.Add(hub);
            hub.x=slot.X; hub.y=slot.Y;
            hub.color=hub.degree==0?Hint:hub.count>=20?Sea:Blue;
        }
        var saved=display.Map("mapLayouts").Items(groupBy).OfType<string>().ToArray();
        if(!training && saved.Length>0) {
            var byKey=hubs.ToDictionary(GroupLayoutKey);
            var known=saved.Distinct().Where(byKey.ContainsKey).Select(key=>byKey[key]).ToArray();
            // Leave newly discovered groups in their automatic slots.
            var members=new HashSet<MapDot>(known);
            var positions=OrderedGroups().Where(members.Contains).Select(d=>new PointF(d.x,d.y)).ToArray();
            for(int i=0;i<known.Length;i++) {
                known[i].x=positions[i].X; known[i].y=positions[i].Y;
            }
        }
        foreach(var hub in hubs) {
            int j=0;
            foreach(var dot in dots.Values.Where(d=>d.group==hub).OrderByDescending(d=>d.degree).ThenBy(d=>d.id)) {
                double angle=j*2.399963, radius=.415*Math.Sqrt(j/Math.Max(10.0,hub.count));
                dot.x=hub.x+(float)(radius*Math.Cos(angle)); dot.y=hub.y+(float)(radius*Math.Sin(angle));
                dot.color=dot.degree==0?Hint:hub.color;
                j++;
            }
        }
        Columns(hubs.Length+(hubs.Length==1?" group":" groups"),"Component",groupBy,"Links");
        grid.Columns[1].MinimumWidth=D(83);
        grid.Columns[2].FillWeight=50;
        foreach(var dot in dots.Values.OrderByDescending(d=>d.degree).ThenBy(d=>d.label))
            Row(dot.id,nodes.Map(dot.id),dot.label,dot.group.id=="unassigned"?"—":dot.group.label,dot.degree.ToString());
        canvas.Invalidate();
    }

    MapDot moveGroup;
    IEnumerable<MapDot> OrderedGroups() { return hubs.OrderBy(d=>d.y).ThenBy(d=>d.x); }
    static string GroupLayoutKey(MapDot dot) {
        using(var sha=System.Security.Cryptography.SHA256.Create())
            return Convert.ToBase64String(sha.ComputeHash(System.Text.Encoding.UTF8.GetBytes(dot.id)));
    }
    void SaveGroupLayout(MapDot from=null,MapDot to=null) {
        if(training) return;
        var layouts=new Obj(display.Map("mapLayouts"));
        if(from==null) layouts.Remove(groupBy);
        else {
            if(to==null || to==from || !hubs.Contains(from) || !hubs.Contains(to)) return;
            layouts[groupBy]=OrderedGroups().Select(d=>GroupLayoutKey(d==from?to:d==to?from:d)).ToArray();
        }
        var next=new Obj(display);
        next["mapLayouts"]=layouts;
        try { System.IO.File.WriteAllText(DisplayFile,Json.Encode(next)); }
        catch(Exception ex) {
            if(!(ex is System.IO.IOException || ex is UnauthorizedAccessException)) throw;
            footer.Text="Could not save the map layout. Check access to the local data folder."; return;
        }
        display=next;
        Populate();
    }
    MapDot KeyboardDot() {
        if(individual) {
            MapDot dot;
            if(keyboardId!="" && matchedIds.Contains(keyboardId) && dots.TryGetValue(keyboardId,out dot)) return dot;
            return Selected!=null && dots.TryGetValue(Selected.id,out dot)?dot:null;
        }
        return hubs.FirstOrDefault(h=>h.id==keyboardId)??hubs.FirstOrDefault(h=>h.id==groupFilter)??hubs.FirstOrDefault();
    }
    void RevealMapPoint(PointF p) {
        if((minimap.Visible && minimap.Bounds.Contains(Point.Round(p))) || p.X<D(32) || p.X>canvas.Width-D(32) || p.Y<D(72) || p.Y>canvas.Height-D(104)) {
            shift.X+=GraphCenter().X-p.X; shift.Y+=GraphCenter().Y-p.Y;
        }
    }
    void FocusGraphSelection() {
        hover=null; sharedPixel=false;
        MapDot dot;
        var target=Selected!=null && dots.TryGetValue(Selected.id,out dot)?(individual?dot:dot.group):KeyboardDot();
        keyboardId=target==null?"":target.id;
        if(target!=null && !target.screen.IsEmpty) RevealMapPoint(target.screen);
        canvas.Focus();
        canvas.Invalidate();
    }
    void GraphKey(object sender,KeyEventArgs e) {
        if(e.Alt || training) return;
        var key=e.KeyCode;
        if(key==Keys.Home) {
            shift=PointF.Empty; zoom=1; hover=null; canvas.Invalidate(); e.SuppressKeyPress=true; return;
        }
        if(hover==null && keyboardId=="" && (key==Keys.Enter || key==Keys.Space ||
            (e.Shift && !e.Control && (key==Keys.Left || key==Keys.Right || key==Keys.Up || key==Keys.Down)))) {
            FocusGraphSelection();
            e.SuppressKeyPress=true; return;
        }
        var current=hover??KeyboardDot();
        if(current==null) return;
        int dx=key==Keys.Left?-1:key==Keys.Right?1:0,dy=key==Keys.Up?-1:key==Keys.Down?1:0;
        if(dx!=0 || dy!=0) {
            if(e.Control) {
                shift.X-=dx*D(64); shift.Y-=dy*D(64);
                hover=null; canvas.Invalidate(); e.SuppressKeyPress=true; return;
            } else {
                var points=individual?matchedIds.Where(dots.ContainsKey).Select(id=>dots[id]):hubs.AsEnumerable();
                double best=Double.MaxValue;
                var next=current;
                foreach(var point in points) {
                    float x=point.screen.X-current.screen.X,y=point.screen.Y-current.screen.Y;
                    if(x*dx+y*dy<=0) continue;
                    double cost=x*x+y*y+4*Math.Pow(x*dy-y*dx,2);
                    if(cost<best) { best=cost; next=point; }
                }
                var p=next.screen;
                if(e.Shift && !individual && next!=current) SaveGroupLayout(current,next);
                else current=next;
                RevealMapPoint(p);
            }
        } else if(key==Keys.Enter) {
            e.SuppressKeyPress=true; OpenMapDot(current); return;
        } else if(key==Keys.Space) {
            e.SuppressKeyPress=true; SelectMapDot(current); return;
        } else if(key==Keys.Add || key==Keys.Oemplus || key==Keys.Subtract || key==Keys.OemMinus)
            ZoomGraph(key==Keys.Add || key==Keys.Oemplus?1.4f:1/1.4f,Point.Round(current.screen));
        else return;
        e.SuppressKeyPress=true;
        keyboardId=current.id; hover=null; canvas.Invalidate();
    }
    void InitOverview() {
        content.Controls.Add(canvas);
        toolbar.Controls.Add(grouping);
        toolbar.Controls.Add(mapUp);
        mapUp.UseMnemonic=false; mapUp.Visible=false; mapUp.AutoEllipsis=true;
        mapUp.Click+=delegate { ParentGroup(); };
        grouping.Visible=false;
        grouping.AccessibleDescription="Group topology by source, placement or private labels.";
        grouping.Click+=delegate {
            var menu=new ContextMenuStrip {Font=TextFont};
            menu.Closed+=delegate { BeginInvoke(new Action(menu.Dispose)); };
            bool nested=groupFilter!="" && groupFilter!="outside";
            if(nested) menu.Items.Add(new ToolStripLabel("Group within "+GroupCaption(groupFilter).Replace("&","&&")));
            if(mapLevels.Count>0) {
                foreach(var level in mapLevels.Reverse()) menu.Items.Add(new ToolStripLabel(level.key+" · "+level.label.Replace("&","&&")));
                menu.Items.Add("All components",null,delegate {
                    mapLevels.Clear(); groupFilter=""; ChangeGrouping("Kind");
                });
                menu.Items.Add(new ToolStripSeparator());
            }
            foreach(string key in new[]{"Kind","Collector","Host","Platform","Stack"}.Concat(MapLabels)) {
                if(key=="Family") menu.Items.Add(new ToolStripSeparator());
                var option=new ToolStripMenuItem(key) {Checked=key==groupBy,
                    Enabled=(!nested || key!=groupBy) && !mapLevels.Any(level=>level.key==key)};
                option.Click+=delegate { ChangeGrouping(key); };
                menu.Items.Add(option);
            }
            if(!training && display.Map("mapLayouts").ContainsKey(groupBy)) {
                menu.Items.Add(new ToolStripSeparator());
                menu.Items.Add("Reset "+groupBy.ToLowerInvariant()+" layout",null,delegate { SaveGroupLayout(); });
            }
            menu.Show(grouping,0,grouping.Height);
        };
        canvas.AccessibleDescription="Arrows move, Shift and arrows swap groups, Control and arrows pan, plus and minus zoom, Home fits, Space selects and Enter opens.";
        canvas.KeyDown+=GraphKey;
        canvas.Controls.Add(minimap);
        minimap.Paint+=PaintMinimap;
        minimap.MouseClick+=delegate(object s,MouseEventArgs e) {
            if(e.Button!=MouseButtons.Left) return;
            float factor=zoom/MiniScale();
            shift=new PointF((minimap.Width/2-e.X)*factor,(minimap.Height/2-e.Y)*factor);
            hover=null; canvas.Focus(); keyboardId=""; canvas.Invalidate();
        };
        canvas.GotFocus+=delegate { canvas.Invalidate(); };
        canvas.LostFocus+=delegate { keyboardId=""; canvas.Invalidate(); };
        canvas.Visible=false;
        map.Controls.Add(allConnections);
        allConnections.Click+=delegate { Navigate("Topology map"); };
        canvas.Controls.AddRange(new Control[]{detailMode,spreadMode,zoomOut,zoomIn,fitGraph,clearGroup});
        detailMode.Click+=delegate {
            SetGraphMode(!individual,false);
        };
        spreadMode.Click+=delegate {
            SetGraphMode(true,!spread);
        };
        zoomOut.AccessibleName="Zoom out";
        zoomIn.AccessibleName="Zoom in";
        fitGraph.AccessibleName="Fit topology to view";
        zoomOut.Click+=delegate { ZoomGraph(.75f,GraphCenter()); };
        zoomIn.Click+=delegate { ZoomGraph(1.4f,GraphCenter()); };
        fitGraph.Click+=delegate { zoom=1; shift=PointF.Empty; canvas.Invalidate(); };
        clearGroup.UseMnemonic=false;
        clearGroup.Click+=delegate { FilterMapGroup(""); };
        canvas.MouseWheel+=delegate(object s,MouseEventArgs e) { ZoomGraph(e.Delta>0?1.25f:.8f,e.Location); };
        canvas.MouseDown+=delegate(object s,MouseEventArgs e) {
            if(e.Button!=MouseButtons.Left) return;
            canvas.Focus(); keyboardId=""; hover=HitGraph(e.Location);
            moveGroup=!individual && !training && (ModifierKeys&Keys.Control)!=0?hover:null;
            dragStart=dragLast=e.Location; dragged=false; canvas.Invalidate();
        };
        canvas.MouseMove+=delegate(object s,MouseEventArgs e) {
            if(e.Button==MouseButtons.Left && (dragged || Math.Abs(e.X-dragStart.X)+Math.Abs(e.Y-dragStart.Y)>D(4))) {
                sharedPixel=false; dragged=true;
                if(moveGroup!=null) {
                    var target=HitGraph(e.Location);
                    if(hover!=target) { hover=target; canvas.Invalidate(); }
                    canvas.Cursor=target==null || target==moveGroup?Cursors.No:Cursors.SizeAll;
                    return;
                }
                shift.X+=e.X-dragLast.X; shift.Y+=e.Y-dragLast.Y;
                dragLast=e.Location; hover=null; canvas.Invalidate(); return;
            }
            bool wasShared=sharedPixel;
            var hit=HitGraph(e.Location);
            if(hit==hover && keyboardId=="" && wasShared==sharedPixel) return;
            keyboardId="";
            hover=hit; canvas.Cursor=hit==null && !sharedPixel?Cursors.Default:Cursors.Hand;
            canvas.Invalidate();
        };
        canvas.MouseUp+=delegate(object s,MouseEventArgs e) {
            if(e.Button!=MouseButtons.Left || moveGroup==null) return;
            var source=moveGroup;
            moveGroup=null; canvas.Cursor=Cursors.Default;
            if(dragged) SaveGroupLayout(source,HitGraph(e.Location));
            canvas.Invalidate();
        };
        canvas.MouseLeave+=delegate { sharedPixel=false; hover=null; canvas.Invalidate(); };
        canvas.MouseClick+=delegate(object s,MouseEventArgs e) {
            if(dragged || e.Button!=MouseButtons.Left) return;
            var hit=HitGraph(e.Location);
            if(sharedPixel) { ZoomGraph(3,e.Location); return; }
            if(hit==null) { FilterMapGroup(""); return; }
            SelectMapDot(hit);
        };
        canvas.MouseDoubleClick+=delegate(object s,MouseEventArgs e) {
            var hit=HitGraph(e.Location);
            if(hit!=null && e.Button==MouseButtons.Left) OpenMapDot(hit);
        };
        canvas.VisibleChanged+=delegate { if(!canvas.Visible) ReleaseGraphLayer(); };
        canvas.Paint+=PaintGraph;
    }
    void SelectMapDot(MapDot hit) {
        if(!individual) FilterMapGroup(hit.id==groupFilter?"":hit.id);
        else {
            groupFilter=hit.group.id=="outside"?"outside":""; restoreSelection=hit.id;
            if(search.Text!="") search.Clear(); else Filter();
            grid.Focus();
        }
    }
    void OpenMapDot(MapDot hit) {
        if(individual) FocusMap(hit.id);
        else {
            SetGraphMode(true,false);
            zoom=Math.Max(1,graphSide*.8f);
            float unit=GraphUnit();
            shift=new PointF((graphSide*.5f-hit.x)*unit,(graphSide*.5f-hit.y)*unit);
            hover=null; FilterMapGroup(hit.id);
        }
    }
    void SetGraphMode(bool nodesVisible,bool expanded) {
        if(spread!=expanded || !nodesVisible) { zoom=1; shift=PointF.Empty; }
        sharedPixel=false; visibleDots.Clear(); moveGroup=null; individual=nodesVisible; spread=expanded; hover=null; keyboardId="";
        detailMode.Text=individual?"Group nodes":"All nodes";
        spreadMode.Text=spread?"Compact":"Expand";
        Arrange(); canvas.Invalidate();
    }
    void FilterMapGroup(string kind) {
        groupFilter=kind; offset=0; Filter(0,true); Arrange();
    }
    Point GraphCenter() { return new Point(canvas.Width/2,(canvas.Height-D(27))/2); }
    float GraphUnit() {
        float unit=Math.Max(1,Math.Min(canvas.Width-D(28),canvas.Height-D(133)))/(float)graphSide;
        return Math.Min(unit,D(190))*zoom;
    }
    void ZoomGraph(float factor,Point anchor) {
        float next=Math.Max(1,Math.Min(40,zoom*factor)), ratio=next/zoom;
        var center=GraphCenter();
        shift=new PointF(shift.X*ratio+(anchor.X-center.X)*(1-ratio),shift.Y*ratio+(anchor.Y-center.Y)*(1-ratio));
        if(next==1) shift=PointF.Empty;
        zoom=next; sharedPixel=false; hover=null; canvas.Invalidate();
    }
    readonly List<MapDot> visibleDots=new List<MapDot>();
    bool sharedPixel;
    MapDot HitGraph(Point p) {
        sharedPixel=false;
        if(!canvas.ClientRectangle.Contains(p) || p.Y<D(43) || p.Y>=canvas.Height-D(72) ||
            (minimap.Visible && minimap.Bounds.Contains(p))) return null;
        MapDot best=null;
        float distance=float.MaxValue;
        foreach(var dot in visibleDots) {
            float dx=p.X-dot.screen.X,dy=p.Y-dot.screen.Y,r=dot.radius;
            float d=dx*dx+dy*dy;
            if(d>r*r) continue;
            if(individual && !spread && d<=.5f && Point.Round(dot.screen)==p) {
                if(distance<0) { sharedPixel=true; return null; }
                best=dot; distance=-1;
            } else if(d<distance) { best=dot; distance=d; }
        }
        return best;
    }
    void UpdateGroupButton() {
        string kind=GroupCaption(groupFilter);
        clearGroup.AccessibleName="Clear "+kind+" filter";
        clearGroup.Text=TextRenderer.MeasureText(kind+"  ×",Strong).Width+D(16)>clearGroup.Width?"Clear":kind+"  ×";
    }
    void ArrangeOverview(int w,int top,int height) {
        mapUp.Visible=mapLevels.Count>0;
        subtitle.Visible=!mapUp.Visible;
        if(mapLevels.Count>0) {
            mapUp.Text="← "+mapLevels.Peek().label;
            mapUp.AccessibleName="Back to "+String.Join(" / ",mapLevels.Reverse().Select(level=>level.label));
            mapUp.SetBounds(subtitle.Left,D(5),Math.Min(subtitle.Width,D(185)),D(32));
        }
        subtitle.Text=hubs.Length+(hubs.Length==1?" group":" groups");
        if(subtitle.Width>D(240)) subtitle.Text+="    ·    "+arcs.Length.ToString("N0")+" links";
        int side=spread?w-D(290):Math.Min(w-D(290),Math.Max(w*56/100,height));
        canvas.SetBounds(D(24),top,side-D(12),height);
        grid.SetBounds(D(24)+side,top,w-side,height);
        detailMode.SetBounds(D(9),D(7),D(108),D(30));
        spreadMode.SetBounds(D(121),D(7),D(78),D(30));
        fitGraph.SetBounds(canvas.Width-D(61),D(7),D(52),D(30));
        zoomIn.SetBounds(fitGraph.Left-D(38),D(7),D(34),D(30));
        zoomOut.SetBounds(zoomIn.Left-D(38),D(7),D(34),D(30));
        clearGroup.SetBounds(D(203),D(7),Math.Max(0,Math.Min(D(152),zoomOut.Left-D(207))),D(30));
        if(groupFilter!="") UpdateGroupButton();
    }
    void PlaceNeighbors(int cols,int lines) {
        if(placedColumns==cols) return;
        placedColumns=cols;
        var neighbors=arcs.SelectMany(e=>new[]{e,new MapArc {from=e.to,to=e.from}}).ToLookup(e=>e.from,e=>e.to);
        var pending=new SortedSet<MapDot>(Comparer<MapDot>.Create((a,b)=>
            a.weight==b.weight?a.rank.CompareTo(b.rank):b.weight.CompareTo(a.weight)));
        foreach(var dot in dots.Values.OrderByDescending(d=>d.degree).ThenBy(d=>d.id)) {
            dot.slot=-1;
            dot.rank=pending.Count;
            dot.weight=dot.targetX=dot.targetY=0;
            pending.Add(dot);
        }
        var free=Enumerable.Range(0,lines).Select(row=>Enumerable.Range(0,cols).ToList()).ToArray();
        while(pending.Count>0) {
            // Grow the best-connected neighborhood first. Shared hosts exert less pull.
            var next=pending.Min;
            pending.Remove(next);
            double x=next.weight>0?next.targetX/next.weight:(cols-1)*.5;
            double y=next.weight>0?next.targetY/next.weight:(lines-1)*.5;
            double best=double.MaxValue;
            int row=0,index=0;
            // Only the free columns on either side of x can win in each row.
            int column=(int)Math.Ceiling(x);
            for(int j=0;j<lines;j++) {
                double dy=j-y;
                if(free[j].Count==0 || dy*dy>best) continue;
                int pos=free[j].BinarySearch(column);
                if(pos<0) pos=~pos;
                for(int k=Math.Max(0,pos-1);k<=pos && k<free[j].Count;k++) {
                    double dx=free[j][k]-x,cost=dx*dx+dy*dy;
                    if(cost<best) { best=cost; row=j; index=k; }
                }
            }
            next.slot=row*cols+free[row][index];
            free[row].RemoveAt(index);
            double weight=1.0/Math.Max(1,next.degree);
            foreach(var peer in neighbors[next]) {
                if(peer.slot>=0) continue;
                pending.Remove(peer);
                peer.weight+=weight;
                pending.Add(peer);
                peer.targetX+=weight*(next.slot%cols);
                peer.targetY+=weight*(next.slot/cols);
            }
        }
    }
    float SpreadNodes(Point center) {
        int w=Math.Max(1,canvas.Width-D(28)),h=Math.Max(1,canvas.Height-D(133));
        int count=Math.Max(1,dots.Count);
        double aspect=Math.Max(1.0/3,Math.Min(3.0,(double)w/h));
        int cols=Math.Min(count,Math.Max(1,(int)Math.Round(Math.Sqrt(count*aspect))));
        if(count>=4) cols=Math.Max(2,Math.Min(count-1,cols));
        int lines=(count+cols-1)/cols;
        // Clamp the actual occupied spans after rounding to whole rows and columns.
        PlaceNeighbors(cols,lines);
        float dx=Math.Min(D(20),(float)w/cols),dy=Math.Min(D(20),(float)h/lines);
        if(cols>1 && lines>1) {
            dx=Math.Min(dx,3*dy*(lines-1)/(cols-1));
            dy=Math.Min(dy,3*dx*(cols-1)/(lines-1));
        }
        dx*=zoom; dy*=zoom;
        float pitch=Math.Min(dx,dy);
        foreach(var dot in dots.Values) {
            int row=dot.slot/cols,col=dot.slot%cols;
            dot.screen=new PointF(center.X+shift.X+(col-(cols-1)*.5f)*dx,
                center.Y+shift.Y+(row-(lines-1)*.5f)*dy);
            dot.radius=Math.Min(D(7),pitch*.24f);
        }
        return pitch;
    }
    Rectangle NodeCaption(MapDot d,float unit,float spacing) {
        if(individual && spacing<D(78)) return Rectangle.Empty;
        int width=individual?Math.Min(D(220),(int)spacing-D(6)):(int)(unit*.96f);
        width=Math.Min(width,TextRenderer.MeasureText(d.label,Small).Width+D(4));
        return new Rectangle((int)d.screen.X-width/2,(int)(d.screen.Y+d.radius)+D(individual?3:2),width,D(18));
    }

    // Try shallow curves first. Only focused routes need obstacle searches.
    PointF[] FocusRoute(MapArc edge,List<RectangleF> obstacles,float len,out float curve) {
        curve=0;
        var a=edge.from.screen; var b=edge.to.screen;
        float ux=(b.X-a.X)/len,uy=(b.Y-a.Y)/len;
        var route=new PointF[Math.Min(160,Math.Max(12,(int)(len/D(5))))+1];
        PointF[] best=null;
        int least=int.MaxValue;
        foreach(float bend in new[]{individual?0:len*.0525f,0,D(24),-D(24),D(48),-D(48),D(76),-D(76)}) {
            int hits=0;
            for(int i=0;i<route.Length;i++) {
                float t=(float)i/(route.Length-1),offset=4*bend*t*(1-t);
                var point=route[i]=new PointF(a.X+ux*len*t-uy*offset,a.Y+uy*len*t+ux*offset);
                if(point.X<0 || point.X>canvas.Width || point.Y<D(43) || point.Y>canvas.Height-D(72)) hits++;
                foreach(var box in obstacles) if(box.Contains(point)) { hits++; break; }
                if(hits>=least) break;
            }
            if(hits<least) {
                curve=4*bend/len;
                if(hits==0) return route;
                best=(PointF[])route.Clone(); least=hits;
            }
        }
        return best;
    }

    // The WinForms canvas keeps keyboard and mouse input. Only its drawing area uses WPF.
    System.Windows.Forms.Integration.ElementHost graphLayer;
    bool graphFallback;
    void ReleaseGraphLayer() {
        if(graphLayer==null) return;
        graphLayer.Dispose();
        graphLayer=null;
    }

    void PaintGraph(object sender,PaintEventArgs e) {
        if(display.Yes("accelerate") && !graphFallback && !training) {
            try {
                if(Media.RenderCapability.Tier>0 && !SystemInformation.TerminalServerSession) {
                    if(graphLayer==null) {
                        graphLayer=new System.Windows.Forms.Integration.ElementHost {
                            TabStop=false,Enabled=false,BackColor=Surface,Child=new GraphVisual()
                        };
                        canvas.Controls.Add(graphLayer);
                    }
                    var area=new Rectangle(0,D(43),canvas.Width,Math.Max(1,canvas.Height-D(115)));
                    graphLayer.Bounds=area;
                    var visual=(GraphVisual)graphLayer.Child;
                    using(var dc=visual.Scene.Open()) {
                        dc.DrawRectangle(new Media.SolidColorBrush(Media.Color.FromRgb(Surface.R,Surface.G,Surface.B)),null,
                            new System.Windows.Rect(0,0,area.Width/scale,area.Height/scale));
                        dc.PushTransform(new Media.ScaleTransform(1/scale,1/scale));
                        dc.PushTransform(new Media.TranslateTransform(0,-area.Top));
                        DrawGraph(e.Graphics,new GraphInk(e.Graphics,dc));
                        dc.Pop(); dc.Pop();
                    }
                    visual.InvalidateVisual();
                    return;
                }
            } catch(Exception ex) {
                if(!(ex is InvalidOperationException || ex is System.Runtime.InteropServices.COMException ||
                    ex is System.ComponentModel.Win32Exception || ex is ArgumentException)) throw;
            }
            graphFallback=true;
            ReleaseGraphLayer();
        }
        DrawGraph(e.Graphics,new GraphInk(e.Graphics,null));
    }

    sealed class GraphVisual : System.Windows.FrameworkElement {
        public readonly Media.DrawingGroup Scene=new Media.DrawingGroup();
        protected override void OnRender(Media.DrawingContext context) {
            context.DrawDrawing(Scene);
        }
    }

    sealed class GraphInk {
        readonly Graphics cpu;
        readonly Media.DrawingContext scene;
        readonly Dictionary<Color,Media.SolidColorBrush> colors=new Dictionary<Color,Media.SolidColorBrush>();
        readonly Dictionary<Tuple<Color,float,System.Drawing.Drawing2D.DashStyle>,Media.Pen> pens=
            new Dictionary<Tuple<Color,float,System.Drawing.Drawing2D.DashStyle>,Media.Pen>();
        public GraphInk(Graphics cpu,Media.DrawingContext scene) { this.cpu=cpu; this.scene=scene; }
        Media.SolidColorBrush Brush(Color c) {
            Media.SolidColorBrush value;
            if(!colors.TryGetValue(c,out value)) {
                value=new Media.SolidColorBrush(Media.Color.FromArgb(c.A,c.R,c.G,c.B));
                value.Freeze(); colors[c]=value;
            }
            return value;
        }
        Media.Pen Stroke(Pen p) {
            var key=Tuple.Create(p.Color,p.Width,p.DashStyle);
            Media.Pen value;
            if(!pens.TryGetValue(key,out value)) {
                value=new Media.Pen(Brush(p.Color),p.Width);
                if(p.DashStyle==System.Drawing.Drawing2D.DashStyle.Dash) value.DashStyle=Media.DashStyles.Dash;
                if(p.DashStyle==System.Drawing.Drawing2D.DashStyle.Dot) value.DashStyle=Media.DashStyles.Dot;
                value.Freeze(); pens[key]=value;
            }
            return value;
        }
        static WPoint PointOf(PointF p) { return new WPoint(p.X,p.Y); }
        public void DrawLine(Pen p,PointF a,PointF b) {
            if(scene==null) cpu.DrawLine(p,a,b);
            else scene.DrawLine(Stroke(p),PointOf(a),PointOf(b));
        }
        public void Path(Pen p,PointF[] points,bool curve=false) {
            if(scene==null) {
                if(curve) cpu.DrawBeziers(p,points);
                else cpu.DrawLines(p,points);
                return;
            }
            var path=new Media.StreamGeometry();
            using(var c=path.Open()) {
                c.BeginFigure(PointOf(points[0]),false,false);
                if(curve) c.BezierTo(PointOf(points[1]),PointOf(points[2]),PointOf(points[3]),true,false);
                else for(int i=1;i<points.Length;i++) c.LineTo(PointOf(points[i]),true,false);
            }
            path.Freeze();
            scene.DrawGeometry(null,Stroke(p),path);
        }
        public void Head(Color color,float x,float y,float ux,float uy,float size) {
            if(scene==null) { Arrow(cpu,color,x,y,ux,uy,size); return; }
            float bx=x-size*ux,by=y-size*uy,w=size*.48f;
            var path=new Media.StreamGeometry();
            using(var c=path.Open()) {
                c.BeginFigure(new WPoint(x,y),true,true);
                c.LineTo(new WPoint(bx-w*uy,by+w*ux),true,false);
                c.LineTo(new WPoint(bx+w*uy,by-w*ux),true,false);
            }
            path.Freeze();
            scene.DrawGeometry(Brush(color),null,path);
        }
        public void Dot(SolidBrush fill,Pen pen,float x,float y,float radius) {
            if(scene!=null) scene.DrawEllipse(fill==null?null:Brush(fill.Color),pen==null?null:Stroke(pen),new WPoint(x,y),radius,radius);
            else {
                if(fill!=null) cpu.FillEllipse(fill,x-radius,y-radius,2*radius,2*radius);
                if(pen!=null) cpu.DrawEllipse(pen,x-radius,y-radius,2*radius,2*radius);
            }
        }
        public void Text(string text,Font font,Rectangle box,Color color,TextFormatFlags flags,SolidBrush background=null) {
            if(box.Width<1 || box.Height<1) return;
            if(scene==null) {
                if(background!=null) cpu.FillRectangle(background,box);
                TextRenderer.DrawText(cpu,text,font,box,color,flags);
                return;
            }
            if(background!=null) scene.DrawRectangle(Brush(background.Color),null,new System.Windows.Rect(box.X,box.Y,box.Width,box.Height));
            var line=new Media.FormattedText(text,System.Globalization.CultureInfo.CurrentCulture,System.Windows.FlowDirection.LeftToRight,
                new Media.Typeface(font.Name),font.SizeInPoints*cpu.DpiY/72,Brush(color),1) {
                MaxTextWidth=box.Width,MaxLineCount=1,Trimming=System.Windows.TextTrimming.CharacterEllipsis,
                TextAlignment=System.Windows.TextAlignment.Center
            };
            scene.DrawText(line,new WPoint(box.X,box.Y+(box.Height-line.Height)/2));
        }
    }

    float MiniScale() {
        return Math.Min((minimap.Width-D(10))/(float)canvas.Width,(minimap.Height-D(10))/(float)(canvas.Height-D(115)));
    }
    void PaintMinimap(object sender,PaintEventArgs e) {
        if(!minimap.Visible) return;
        float scale=MiniScale()/zoom;
        float x=minimap.Width/2-shift.X*scale,y=minimap.Height/2-shift.Y*scale;
        var center=GraphCenter();
        using(var brush=new SolidBrush(Hint))
        using(var pen=new Pen(Amber,D(2))) {
            foreach(var dot in individual?(IEnumerable<MapDot>)dots.Values:hubs) {
                float r=individual?1:D(2);
                e.Graphics.FillEllipse(brush,x+(dot.screen.X-center.X)*scale-r,y+(dot.screen.Y-center.Y)*scale-r,2*r,2*r);
            }
            float w=canvas.Width*scale,h=(canvas.Height-D(115))*scale;
            e.Graphics.DrawRectangle(pen,x-w/2,y-h/2,w,h);
        }
    }
    // Keep the original endpoints for arrow direction and clip only the straight stroke.
    static bool ClipStroke(Rectangle area,ref PointF start,ref PointF end) {
        float dx=end.X-start.X,dy=end.Y-start.Y,low=0,high=1;
        if(dx!=0) {
            float left=(area.Left-start.X)/dx,right=(area.Right-start.X)/dx;
            low=Math.Max(low,Math.Min(left,right)); high=Math.Min(high,Math.Max(left,right));
        } else if(start.X<area.Left || start.X>area.Right) return false;
        if(dy!=0) {
            float top=(area.Top-start.Y)/dy,bottom=(area.Bottom-start.Y)/dy;
            low=Math.Max(low,Math.Min(top,bottom)); high=Math.Min(high,Math.Max(top,bottom));
        } else if(start.Y<area.Top || start.Y>area.Bottom) return false;
        if(high<low) return false;
        if(high<1) end=new PointF(start.X+high*dx,start.Y+high*dy);
        if(low>0) start=new PointF(start.X+low*dx,start.Y+low*dy);
        return true;
    }

    double healthAt;
    static readonly Color MapIssue=Color.FromArgb(255,132,132);
    void ReadMapHealth() {
        double now=Now;
        if(healthAt==now) return;
        healthAt=now;
        var current=new HashSet<string>(Sources.Keys.Where(LinkCurrent));
        var incidents=new HashSet<string>(snapshot.Rows("incidents").Where(i=>i.Get("ended")==null).Select(i=>i.Str("uid")));
        foreach(var hub in hubs) hub.issues=hub.healthy=0;
        foreach(var d in dots.Values) {
            d.issues=d.healthy=0;
            if(!current.Contains(owners.Str(d.id))) continue;
            var n=nodes.Map(d.id);
            bool problem=incidents.Contains(d.id),healthy=false;
            switch(n.Str("kind")) {
                case "monitor":
                    double age=now-n.Num("heartbeat");
                    if(age>=0 && age<=2*n.Num("intervalSeconds")) {
                        healthy=n.Str("state")=="up";
                        problem|=n.Str("state")=="down";
                    }
                    break;
                case "container":
                    healthy=n.Str("state")=="running" && n.Str("health")=="healthy";
                    problem|=n.Str("health")=="unhealthy";
                    break;
                case "drive":
                    healthy=n.Str("health")=="Healthy";
                    problem|=n.Str("health")=="Unhealthy" || n.Str("health")=="Warning";
                    break;
            }
            if(problem) { d.issues=1; d.group.issues++; }
            else if(healthy) { d.healthy=1; d.group.healthy++; }
        }
    }
    void DrawGraph(Graphics g,GraphInk ink) {
        bool health=display.Yes("mapHealth") && !training;
        if(health) ReadMapHealth();
        var center=GraphCenter();
        float unit=GraphUnit();
        bool filtered=search.Text.Trim().Length>0 || groupFilter!="";
        var matches=filtered?new HashSet<string>(matchedIds):null;
        var kinds=filtered?new HashSet<string>(dots.Values.Where(d=>matches.Contains(d.id)).Select(d=>d.group.id)):null;
        MapDot active=hover??(canvas.Focused && keyboardId!=""?KeyboardDot():null);
        if(canvas.Focused) canvas.Announce(active==null?"All infrastructure connections":
            active.label+", "+(individual?active.group.label:active.count+(active.count==1?" component":" components"))+", "+active.degree+(active.degree==1?" link":" links"));
        if(active==null && individual && Selected!=null && (filtered || grid.Focused)) dots.TryGetValue(Selected.id,out active);
        if(active==null && !individual) active=hubs.FirstOrDefault(h=>h.id==groupFilter);
        var incoming=new HashSet<MapDot>();
        var outgoing=new HashSet<MapDot>();
        var edges=individual?arcs:bundles;
        var focused=active==null?new MapArc[0]:edges.Where(link=>link.from==active || link.to==active).ToArray();
        bool dense=focused.Length>12;
        var labels=new List<Tuple<Rectangle,string,Color>>();
        var reserved=new List<RectangleF>();
        var points=individual?(IEnumerable<MapDot>)dots.Values:hubs;
        float spacing=spread?SpreadNodes(center):0;
        bool clusters=individual && !spread;
        float clusterSize=Math.Max(unit*.55f,unit-D(21));
        if(!spread) foreach(var d in points) {
            d.screen=new PointF(center.X+shift.X+(d.x-graphSide*.5f)*unit,center.Y+shift.Y+(d.y-graphSide*.5f)*unit);
            if(clusters) d.screen.Y+=(d.group.y-d.y)*(unit-clusterSize)-D(10);
            d.radius=individual?Math.Max(1.3f,Math.Min(D(7),clusterSize*.31f/(float)Math.Sqrt(Math.Max(10,d.group.count)))):
                Math.Min(unit*.265f,D(13)+(float)Math.Log(1+d.count)*D(2));
        }
        var viewport=new Rectangle(0,D(43),canvas.Width,Math.Max(1,canvas.Height-D(115)));
        bool showMini=!training && !display.Yes("hideMinimap") && (zoom>1 || !shift.IsEmpty) && viewport.Height>D(150) && viewport.Width>D(260);
        if(showMini) {
            minimap.SetBounds(viewport.Right-D(120),viewport.Top+D(6),D(114),D(82));
            minimap.Invalidate();
        }
        minimap.Visible=showMini;
        visibleDots.Clear();
        foreach(var d in points) {
            float r=d.radius+1;
            d.caption=Rectangle.Empty;
            if(d.screen.X < -r || d.screen.X>viewport.Right+r || d.screen.Y<viewport.Top-r || d.screen.Y>viewport.Bottom+r) continue;
            visibleDots.Add(d);
            d.caption=NodeCaption(d,unit,spacing);
        }
        if(clusters) foreach(var hub in hubs) {
            int x=(int)(center.X+shift.X+(hub.x-graphSide*.5f)*unit);
            int y=(int)(center.Y+shift.Y+(hub.y-graphSide*.5f)*unit);
            int width=Math.Min((int)(unit*.94f),TextRenderer.MeasureText(hub.label,Small).Width+D(4));
            var box=new Rectangle(x-width/2,y+(int)(clusterSize*.415f)-D(3),width,D(18));
            if(!viewport.IntersectsWith(box)) continue;
            reserved.Add(box);
            labels.Add(Tuple.Create(box,hub.label,active!=null && active.group==hub?Amber:Ink));
        }
        int clusterLabels=labels.Count;
        var blockers=new Dictionary<MapDot,RectangleF>();
        if(focused.Length>0 && !dense) foreach(var d in visibleDots) {
            float r=d.radius+D(4);
            var box=new RectangleF(d.screen.X-r,d.screen.Y-r,2*r,2*r);
            if(!box.IntersectsWith(viewport)) continue;
            blockers.Add(d,box);
            if(!d.caption.IsEmpty) reserved.Add(Rectangle.Inflate(d.caption,2,2));
        }
        g.SetClip(viewport);
        g.SmoothingMode=System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
        var strokeArea=Rectangle.Inflate(viewport,D(3),D(3));
        var headArea=Rectangle.Inflate(viewport,D(80),D(80));
        bool hideArrows=display.Yes("hideArrows");
        int firstPass=active!=null && display.Yes("focusOnly")?1:0;
        using(var pen=new Pen(Blue)) {
            for(int pass=firstPass;pass<=(active==null?0:1);pass++) foreach(var edge in pass==1?focused:edges) {
                bool marked=pass==1;
                if(!marked && (edge.from==active || edge.to==active)) continue;
                if(marked) {
                    if(edge.from==active) outgoing.Add(edge.to);
                    if(edge.to==active) incoming.Add(edge.from);
                }
                var a=edge.from.screen; var b=edge.to.screen;
                var start=a; var end=b;
                bool straight=individual && (!marked || dense);
                if(straight) {
                    if(!ClipStroke(strokeArea,ref start,ref end)) continue;
                } else {
                    // The grouped curve bows by up to 5.25% of the span. Focus routing can bend further.
                    float bend=marked && !dense?D(76):0;
                    float mx=Math.Max(bend,Math.Abs(a.Y-b.Y)*.0525f),my=Math.Max(bend,Math.Abs(a.X-b.X)*.0525f);
                    if(Math.Max(a.X,b.X)+mx<strokeArea.Left || Math.Min(a.X,b.X)-mx>strokeArea.Right ||
                       Math.Max(a.Y,b.Y)+my<strokeArea.Top || Math.Min(a.Y,b.Y)-my>strokeArea.Bottom) continue;
                }
                float dx=b.X-a.X,dy=b.Y-a.Y,len=(float)Math.Sqrt(dx*dx+dy*dy);
                if(len<1) continue;
                pen.Color=marked?Color.FromArgb(!dense?255:focused.Length>100?24:90,edge.from==active?Sea:Blue):Color.FromArgb(spread?(active!=null?4:14):active!=null?24:individual?42:102,126,163,190);
                pen.Width=marked?(dense?1:D(2)):individual?1:Math.Min(3f,1+(float)Math.Log(edge.count)*.32f);
                pen.DashStyle=edge.style;
                float size=Math.Min(len-edge.from.radius-edge.to.radius-1,D(marked && !dense?9:individual?5:7));
                if(size<=0) continue;
                float curve=individual?0:.21f;
                if(marked && !dense) {
                    var obstacles=blockers.Where(p=>p.Key!=edge.from && p.Key!=edge.to).Select(p=>p.Value).Concat(reserved).ToList();
                    var path=FocusRoute(edge,obstacles,len,out curve);
                    ink.Path(pen,path);
                    if(!display.Yes("hideRatios") && len-edge.from.radius-edge.to.radius>D(44)) {
                        foreach(float t in new[]{.5f,.4f,.6f,.3f,.7f,.2f,.8f,.45f,.55f,.35f,.65f,.25f,.75f,.15f,.85f}) {
                            var point=path[(int)Math.Round(t*(path.Length-1))];
                            int half=D(edge.ratio=="Mixed"?23:19);
                            var bounds=new Rectangle((int)point.X-half,(int)point.Y-D(10),2*half,D(20));
                            if(!viewport.Contains(bounds) || reserved.Any(box=>box.IntersectsWith(bounds)) ||
                               blockers.Values.Any(box=>box.IntersectsWith(bounds))) continue;
                            reserved.Add(Rectangle.Inflate(bounds,2,2));
                            labels.Add(Tuple.Create(bounds,edge.ratio,pen.Color));
                            break;
                        }
                    }
                } else if(individual) ink.DrawLine(pen,start,end);
                else ink.Path(pen,new[]{a,new PointF(a.X+(dx-dy*curve)/3,a.Y+(dy+dx*curve)/3),
                    new PointF(b.X-(dx+dy*curve)/3,b.Y-(dy-dx*curve)/3),b},true);
                if(size<=1 || hideArrows || straight && !headArea.Contains(Point.Round(b))) continue;
                // Walk back from the destination along the curve until the whole head is clear.
                float limit=Math.Min(len-edge.from.radius-size,edge.to.radius+D(56));
                for(float distance=edge.to.radius+D(2);distance<=limit;distance+=D(3)) {
                    float t=distance/len,offset=curve*t*(1-t),slope=curve*(2*t-1);
                    float x=b.X-dx*t-dy*offset,y=b.Y-dy*t+dx*offset;
                    float tx=dx-dy*slope,ty=dy+dx*slope,norm=(float)Math.Sqrt(tx*tx+ty*ty);
                    float ux=tx/norm,uy=ty/norm;
                    var box=new RectangleF(x-(1+ux)*size*.5f,y-(1+uy)*size*.5f,size,size);
                    box.Inflate(size*.24f,size*.24f);
                    if(box.IntersectsWith(edge.from.caption) || box.IntersectsWith(edge.to.caption)) continue;
                    if(marked && !dense && (reserved.Any(r=>r.IntersectsWith(box)) ||
                        blockers.Any(p=>p.Key!=edge.to && p.Value.IntersectsWith(box)))) continue;
                    ink.Head(pen.Color,x,y,ux,uy,size);
                    if(marked && !dense) reserved.Add(box);
                    break;
                }
            }
        }
        var flags=TextFormatFlags.PreserveGraphicsClipping|TextFormatFlags.HorizontalCenter|TextFormatFlags.VerticalCenter|TextFormatFlags.NoPrefix|
            TextFormatFlags.EndEllipsis|TextFormatFlags.SingleLine|TextFormatFlags.NoPadding;
        using(var fill=new SolidBrush(Surface)) using(var outline=new Pen(Sea,D(1))) {
            foreach(var tag in labels) {
                ink.Text(tag.Item2,Small,tag.Item1,tag.Item3,flags,fill);
            }
            foreach(var d in visibleDots) {
                float x=d.screen.X,y=d.screen.Y,r=d.radius;
                bool match=filtered && (individual?matches:kinds).Contains(d.id);
                bool from=incoming.Contains(d),to=outgoing.Contains(d);
                bool dim=active!=null?d!=active && !from && !to:filtered && !match;
                var color=d==active?Amber:dim?Color.FromArgb(104,104,104):from && to?Ink:from?Blue:to || match?Sea:d.color;
                if(health && active==null && !dim)
                    color=d.issues>0?MapIssue:d.healthy==0?Hint:individual || d.healthy==d.count?Sea:Blue;
                fill.Color=Surface;
                var caption=d.caption;
                if(!caption.IsEmpty) {
                    ink.Text(d.label,Small,caption,dim?Hint:Ink,flags,fill);
                }
                if(!individual || r>D(3)) ink.Dot(fill,null,x,y,r+1);
                if(individual) {
                    fill.Color=color;
                    ink.Dot(fill,null,x,y,r);
                    continue;
                }
                outline.Color=color;
                ink.Dot(null,outline,x,y,r);
                if(!display.Yes("hideCounts")) ink.Text(d.count.ToString(),Strong,new Rectangle((int)x-D(24),(int)y-D(11),D(48),D(22)),color,flags);
            }
            if(active!=null && (individual || canvas.Focused)) {
                float radius=active.radius+D(3);
                outline.Color=Amber;
                ink.Dot(null,outline,active.screen.X,active.screen.Y,radius);
            }
        }
        g.ResetClip();
        Legend(g,canvas.Width,canvas.Height-D(44),true,active!=null);
        string hint=active==null?(spread && spacing<D(78)?"Zoom for names   ·   Select a node to highlight its links":individual?"Select a node   ·   Double-click for direct links":MapLabels.Contains(groupBy)?"Set "+groupBy.ToLowerInvariant()+" in Inspect → Notes   ·   Double-click to expand":groupFilter!="" && groupFilter!="outside"?"Use By "+groupBy.ToLowerInvariant()+" to group inside this selection":"Click to filter   ·   Double-click to expand   ·   Ctrl-drag to swap"):
            active.label+"    ·    "+active.degree+(active.degree==1?" link":" links")+(individual?"    ·    "+active.group.label:"    ·    "+active.count+(active.count==1?" component":" components"));
        if(dots.Count==0 && mapLevels.Count>0) hint="No current members   ·   Alt+Left returns to the parent";
        if(!display.Yes("hideRatios") && (dense || labels.Count-clusterLabels<focused.Length)) {
            string counts=String.Join("    ",focused.GroupBy(edge=>edge.ratio)
                .OrderByDescending(group=>group.Count()).Select(group=>group.Key.Replace(" ","")+" × "+group.Count()));
            hint=active.label+"    ·    "+counts;
        }
        if(health && active!=null) hint+="    ·    "+(individual?
            (active.issues>0?"Needs review":active.healthy>0?"Healthy":"No current check"):
            active.issues+" to review    ·    "+active.healthy+" healthy    ·    "+(active.count-active.issues-active.healthy)+" unchecked");
        if(sharedPixel) hint="Several nodes share this point. Click to zoom in.";
        if(moveGroup!=null && dragged) hint=hover==null || hover==moveGroup?"Drop on another group to swap positions":
            "Swap "+moveGroup.label+" with "+hover.label;
        TextRenderer.DrawText(g,hint,Small,new Rectangle(D(8),canvas.Height-D(70),canvas.Width-D(16),D(26)),active==null?Hint:Ink,flags);
    }

    static void Arrow(Graphics g,Color color,float x,float y,float ux,float uy,float size) {
        float bx=x-size*ux,by=y-size*uy,w=size*.48f;
        using(var fill=new SolidBrush(color)) g.FillPolygon(fill,new [] {
            new PointF(x,y),new PointF(bx-w*uy,by+w*ux),new PointF(bx+w*uy,by-w*ux)});
    }
    void Legend(Graphics g,int width,int top,bool overview,bool focused=false) {
        string key=overview?"1 = one   N = many   ─ Observed   ··· Configured   – – Possible":
            "→ Direction     1 = one     N = many     ─ Observed     ··· Configured     – – Possible";
        var flags=TextFormatFlags.HorizontalCenter|TextFormatFlags.VerticalCenter|TextFormatFlags.NoPadding;
        TextRenderer.DrawText(g,key,Small,new Rectangle(0,top,width,D(22)),Ink,flags);
        if(!overview) {
            TextRenderer.DrawText(g,"→ Incoming",Small,new Rectangle(0,top,D(112),D(22)),Blue,flags);
            TextRenderer.DrawText(g,"→ Outgoing",Small,new Rectangle(width-D(112),top,D(112),D(22)),Sea,flags);
            return;
        }
        string[] names=focused?
            new[]{"Focus","→ Outgoing","→ Incoming","Both"}:new[]{"Focus","20+ / Match","Linked","Isolated"};
        Color[] colors={Amber,Sea,Blue,focused?Ink:Hint};
        if(!focused && !training && display.Yes("mapHealth")) {
            names=new[]{"Review","Healthy","Partial","Unchecked"};
            colors[0]=MapIssue;
        }
        for(int i=0;i<4;i++) TextRenderer.DrawText(g,"● "+names[i],Small,
            new Rectangle(width*i/4,top+D(21),width/4,D(20)),colors[i],flags);
    }

    void DrawLink(Graphics g,Pen pen,Button from,Button to,MapLink link) {
        pen.DashStyle=EvidenceStyle(Sources.Map(link.source),link.relation);
        int x=(from.Right+to.Left)/2, y=from.Top+from.Height/2, end=to.Top+to.Height/2;
        pen.Color=from==mapCenter?Sea:Blue;
        g.DrawBezier(pen,from.Right,y,x,y,x,end,to.Left-D(6),end);
        Arrow(g,pen.Color,to.Left-D(1),end,1,0,D(9));
    }

    void CreateMap() {
        InitOverview();
        content.Controls.Add(map);
        map.Visible=false;
        map.Controls.AddRange(new Control[]{mapCenter,mapBack,trace,export});
        trace.Click+=delegate { if(training) TourAction(); else Impact(focusId); };
        export.Click+=delegate { if(!training) ExportGraph(focusId); };
        Accent(mapCenter);
        mapBack.Click+=delegate {
            if(mapGroup!="") SetMapGroup("");
            else if(trail.Count>0) FocusMap(trail.Pop(),false);
        };
        mapCenter.Click+=delegate {
            if(training) { TourAction(); return; }
            var n=nodes.Map(focusId);
            Inspect(new Entry{id=focusId,record=n,cells=new[]{ComponentName(n),Sentence(n.Str("kind")),"Focus",owners.Str(focusId),Sentence(State(focusId))}});
        };
        for(int i=0;i<2;i++) {
            int side=i;
            var direction=directions[i];
            direction.FlatAppearance.BorderSize=0;
            direction.Click+=delegate { starts[side]+=3; Populate(); };
            map.Controls.Add(direction);
            for(int j=0;j<3;j++) {
                var b=links[i,j]=ActionButton("");
                b.TextAlign=ContentAlignment.MiddleLeft; b.Padding=new Padding(D(8),0,0,0);
                b.Click+=delegate {
                    var link=(MapLink)b.Tag;
                    if(link.count>1) SetMapGroup(link.group);
                    else FocusMap(link.id);
                };
                map.Controls.Add(b);
            }
        }
        map.Paint+=delegate(object sender,PaintEventArgs e) {
            var g=e.Graphics;
            g.SmoothingMode=System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            using(var pen=new Pen(Hint,D(2))) {
                Legend(g,map.Width,D(219),false);
                for(int i=0;i<2;i++) for(int j=0;j<3;j++) {
                    var b=links[i,j]; if(!b.Visible || b.Tag==null) continue;
                    DrawLink(g,pen,i==0?b:mapCenter,i==0?mapCenter:b,(MapLink)b.Tag);
                }
            }
        };
    }
    void ArrangeMap(int w,int top) {
        map.SetBounds(D(24),top,w,D(246));
        int side=(w-D(24))*33/100;
        mapCenter.SetBounds((w-w/4)/2,D(90),w/4,D(64));
        allConnections.SetBounds((w-D(160))/2,D(53),D(160),D(31));
        mapBack.SetBounds(w/2-D(78),D(16),D(74),D(31));
        export.SetBounds(mapBack.Visible?w/2+D(4):w/2-D(40),D(16),D(80),D(31));
        trace.SetBounds((w-D(130))/2,D(174),D(130),D(33));
        for(int i=0;i<2;i++) {
            int x=i==0?D(12):w-side-D(12);
            directions[i].SetBounds(x,D(4),side,D(31));
            for(int j=0;j<3;j++) links[i,j].SetBounds(x,D(38+j*61),side,D(55));
        }
        map.Invalidate();
    }
    void FocusMap(string id,bool remember=true) {
        if(!nodes.ContainsKey(id)) { footer.Text="Component unavailable. Refresh inventory."; return; }
        if(remember && focusId!=id && nodes.ContainsKey(focusId)) trail.Push(focusId);
        focusId=id;
        if(training && id=="container:api" && lessonStep==0) TourAction();
        mapGroup="";
        starts[0]=starts[1]=0;
        Navigate("Topology map",direct:true);
    }
    void ShowMap() {
        var edges=Sources.Values.OfType<Obj>().SelectMany(s=>s.Rows("edges"))
            .Where(e=>nodes.ContainsKey(e.Str("a")) && nodes.ContainsKey(e.Str("b"))).ToArray();
        var incoming=edges.GroupBy(e=>new {id=e.Str("b"),rel=e.Str("relation")})
            .ToDictionary(g=>g.Key,g=>Ratio(g.Select(e=>e.Str("a"))));
        var outgoing=edges.GroupBy(e=>new {id=e.Str("a"),rel=e.Str("relation")})
            .ToDictionary(g=>g.Key,g=>Ratio(g.Select(e=>e.Str("b"))));
        Func<Obj,string> ratio=e=>incoming[new {id=e.Str("b"),rel=e.Str("relation")}]+" : "+
            outgoing[new {id=e.Str("a"),rel=e.Str("relation")}];
        if(wholeMap) { finding=false; BuildOverview(ratio,edges); return; }
        if(!nodes.ContainsKey(focusId)) {
            focusId=nodes.Keys.FirstOrDefault(k=>owners.Str(k)=="Windows" && nodes.Map(k).Str("kind")=="host")??nodes.Keys.FirstOrDefault()??"";
            trail.Clear();
            mapGroup="";
        }
        finding=search.Text.Trim().Length!=0;
        Columns(finding?"Search inventory":"Direct links","Component","Kind","Relationship","Source","State");
        grid.Columns[2].FillWeight=151;
        grid.Columns[4].FillWeight=105;
        var center=nodes.Map(focusId);
        mapCenter.Enabled=center.Count>0;
        trace.Enabled=mapCenter.Enabled && Fresh(owners.Str(focusId)) && !disconnected;
        export.Enabled=!training && mapCenter.Enabled;
        mapCenter.Text=center.Count==0?"No inventory":ComponentName(center)+"\n"+MapKind(center.Str("kind"),1)+" · "+
            (Fresh(owners.Str(focusId))?owners.Str(focusId):"Stale");
        while(trail.Count>0 && !nodes.ContainsKey(trail.Peek())) trail.Pop();
        var neighbors=new List<MapLink>();
        for(int i=0;i<2;i++) {
            string end=i==0?"b":"a",other=i==0?"a":"b";
            foreach(var s in Sources) foreach(var edge in ((Obj)s.Value).Rows("edges")) {
                string id=edge.Str(other);
                if(edge.Str(end)!=focusId || !nodes.ContainsKey(id)) continue;
                var node=nodes.Map(id);
                string kind=node.Str("kind"),relation=edge.Str("relation");
                neighbors.Add(new MapLink {id=id,ratio=ratio(edge),kind=kind,relation=relation,side=i,
                    group=i+"/"+kind+"/"+relation,source=s.Key,label=ComponentName(node),
                    state=CurrentLink(s.Key,edge)?Sentence(State(id)):"Stale"});
            }
        }
        var selected=neighbors.FirstOrDefault(l=>l.group==mapGroup);
        if(selected==null) mapGroup="";
        else if(!finding) subtitle.Text=MapKind(selected.kind,neighbors.Count(l=>l.group==mapGroup));
        mapBack.Visible=trail.Count>0 || selected!=null;
        for(int i=0;i<2;i++) {
            bool expanded=selected!=null && selected.side==i;
            var branch=neighbors.Where(l=>l.side==i && (!expanded || l.group==mapGroup))
                .OrderByDescending(l=>l.kind=="container").ThenBy(l=>l.relation).ThenBy(l=>l.label).ToArray();
            var adjacent=Branch(branch,expanded);
            if(starts[i]>=adjacent.Length) starts[i]=0;
            int start=starts[i];
            var direction=directions[i];
            direction.Enabled=adjacent.Length>3;
            direction.Text=(i==0?"Incoming":"Outgoing")+(branch.Length>adjacent.Length?" groups":"")+"  ·  "+(direction.Enabled?
                (start+1)+"–"+Math.Min(start+3,adjacent.Length)+" of "+adjacent.Length+"   ›":adjacent.Length.ToString());
            for(int j=0;j<3;j++) {
                var button=links[i,j];
                button.Visible=j+start<adjacent.Length;
                if(j+start>=adjacent.Length) continue;
                var link=adjacent[j+start];
                button.Tag=link;
                button.Text=link.label+"\n"+link.ratio+"   "+Sentence(link.relation)+(link.count>1?"":" · "+MapKind(link.kind,1))+(link.state=="Stale"?" · Stale":"");
                button.ForeColor=link.state=="Stale"?Amber:i==0?Blue:Sea;
            }
            if(!finding && (selected==null || expanded)) foreach(var p in branch)
                Row(p.id,nodes.Map(p.id),p.label,MapKind(p.kind,1),(i==0?"In  ·  ":"Out  ·  ")+p.ratio+"   "+p.relation,p.source,p.state);
        }
        if(finding) foreach(var p in nodes) {
            var n=(Obj)p.Value;
            Row(p.Key,n,ComponentName(n),MapKind(n.Str("kind"),1),p.Key==focusId?"Focus":"—",owners.Str(p.Key),Sentence(State(p.Key)));
        }
        map.Invalidate();
    }
}
