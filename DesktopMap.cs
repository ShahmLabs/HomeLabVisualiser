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
        public string id,kind,relation,source,state,label,group;
        public int side,count;
    }

    static string MapKind(string kind,int count) {
        if(kind=="wsl") return "WSL";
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
                return new MapLink {group=g.Key,side=link.side,relation=link.relation,kind=link.kind,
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

    void CreateMap() {
        content.Controls.Add(map);
        map.Visible=false;
        map.Controls.AddRange(new Control[]{mapCenter,mapBack,trace,export});
        trace.Click+=delegate { Impact(focusId); };
        export.Click+=delegate { ExportGraph(focusId); };
        Accent(mapCenter);
        mapBack.Click+=delegate {
            if(mapGroup!="") SetMapGroup("");
            else if(trail.Count>0) FocusMap(trail.Pop(),false);
        };
        mapCenter.Click+=delegate {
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
            using(var pen=new Pen(Color.FromArgb(93,141,155),D(2))) {
                pen.EndCap=System.Drawing.Drawing2D.LineCap.ArrowAnchor;
                int mid=mapCenter.Top+mapCenter.Height/2;
                for(int i=0;i<2;i++) for(int j=0;j<3;j++) {
                    var b=links[i,j]; if(!b.Visible || b.Tag==null) continue;
                    string relation=((MapLink)b.Tag).relation;
                    bool possible=relation.StartsWith("possible ") || relation=="same binding" || relation=="same container name";
                    bool configured=relation.StartsWith("configured ") || relation=="depends on" || relation=="requires service" || relation=="proxies to";
                    pen.DashStyle=possible?System.Drawing.Drawing2D.DashStyle.Dash:
                        configured?System.Drawing.Drawing2D.DashStyle.Dot:System.Drawing.Drawing2D.DashStyle.Solid;
                    int y=b.Top+b.Height/2;
                    int a=i==0?b.Right:mapCenter.Right, z=i==0?mapCenter.Left:b.Left;
                    int from=i==0?y:mid,to=i==0?mid:y;
                    g.DrawBezier(pen,a,from,(a+z)/2,from,(a+z)/2,to,z-D(4),to);
                }
            }
        };
    }
    void ArrangeMap(int w,int top) {
        map.SetBounds(D(24),top,w,D(224));
        int side=(w-D(24))*33/100;
        mapCenter.SetBounds((w-w/5)/2,D(95),w/5,D(64));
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
        mapGroup="";
        starts[0]=starts[1]=0;
        Navigate("Topology map");
    }
    void ShowMap() {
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
        export.Enabled=mapCenter.Enabled;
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
                neighbors.Add(new MapLink {id=id,kind=kind,relation=relation,side=i,
                    group=i+"/"+kind+"/"+relation,source=s.Key,label=ComponentName(node),
                    state=Fresh(s.Key)?Sentence(State(id)):"Stale"});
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
                button.Text=link.label+"\n"+Sentence(link.relation)+(link.count>1?"":" · "+MapKind(link.kind,1))+(link.state=="Stale"?" · Stale":"");
                button.ForeColor=link.state=="Stale"?Amber:Sea;
            }
            if(!finding && (selected==null || expanded)) foreach(var p in branch)
                Row(p.id,nodes.Map(p.id),p.label,MapKind(p.kind,1),(i==0?"In  ·  ":"Out  ·  ")+p.relation,p.source,p.state);
        }
        if(finding) foreach(var p in nodes) {
            var n=(Obj)p.Value;
            Row(p.Key,n,ComponentName(n),MapKind(n.Str("kind"),1),p.Key==focusId?"Focus":"—",owners.Str(p.Key),Sentence(State(p.Key)));
        }
        map.Invalidate();
    }
}
