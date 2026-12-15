"""One geometry stream for high-resolution PNG and editable SVG."""
from pathlib import Path
from xml.sax.saxutils import escape,quoteattr
import math,platform,sys,tempfile,shutil,json
import numpy as np
import PIL
from PIL import Image,ImageDraw,ImageFont,ImageOps
from source import read,save,sha,require
from marks import build
from style import style,spec

def choose(c):
    options=[c["font"]] if c.get("font") else ["DejaVuSans.ttf","arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf","LiberationSans-Regular.ttf"]
    for name in options:
        try: return ImageFont.truetype(name,32).path
        except OSError: pass
    raise ValueError("provide font file path")

class Canvas:
    def __init__(self,c,path):
        w,h,self.dpi=spec(c)
        self.W=round(w*self.dpi/25.4);self.H=round(h*self.dpi/25.4)
        self.pt=self.dpi/72;self.fs=c.get("font_pt",9)
        self.path=path
        self.img=Image.new("RGB",(self.W,self.H),"white")
        self.pen=ImageDraw.Draw(self.img)
        self.svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{h}mm" viewBox="0 0 {self.W} {self.H}"><rect width="100%" height="100%" fill="white"/>']
        self.boxes=[]
    def font(self,bump=0):
        return ImageFont.truetype(self.path,round((self.fs+bump)*self.pt))
    def text(self,x,y,s,anchor="middle",color="#162D40",bump=0,vertical=False):
        f=self.font(bump);s=str(s)
        missing=bytes(f.getmask(chr(0x10ffff)))
        for ch in set(s):
            if not ch.isspace():
                require(bytes(f.getmask(ch))!=missing,"missing glyph U+%04X: choose a covering font"%ord(ch))
        l,t,r,b=f.getbbox(s);w=r-l;h=b-t
        require(w>0 and h>0,"empty text")
        mask=Image.new("L",(w,h))
        ImageDraw.Draw(mask).text((-l,-t),s,font=f,fill=255)
        if vertical: mask=mask.transpose(Image.Transpose.ROTATE_90);w,h=h,w
        x0=round(x-{"middle":w/2,"start":0,"end":w}[anchor]);y0=round(y-h/2)
        require(x0>=0 and y0>=0 and x0+w<=self.W and y0+h<=self.H,"clipped text: "+s)
        for l1,t1,r1,b1,old in self.boxes:
            require(x0>=r1 or y0>=b1 or x0+w<=l1 or y0+h<=t1,"overlap: "+s+" / "+old)
        self.img.paste(color,(x0,y0,x0+w,y0+h),mask)
        self.boxes.append([x0,y0,x0+w,y0+h,s])
        trans=f' transform="rotate(-90 {x} {y})"' if vertical else ""
        self.svg.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" dominant-baseline="central" font-family={quoteattr(f.getname()[0])} font-size="{f.size}" fill="{color}"{trans}>{escape(s)}</text>')
    def line(self,x,y,u,v,color="#536674",weight=.75):
        t=max(1,round(weight*self.pt))
        self.pen.line((x,y,u,v),fill=color,width=t)
        self.svg.append(f'<line x1="{x}" y1="{y}" x2="{u}" y2="{v}" stroke="{color}" stroke-width="{t}"/>')
    def mark(self,x,y,s,r,identity):
        color=s["color"];shape=s["marker"];stroke=max(1,round(.4*self.pt))
        self.svg.append(f'<g id="{identity}" fill="{color}" stroke="white" stroke-width="{stroke}">')
        if shape=="o":
            self.pen.ellipse((x-r,y-r,x+r,y+r),fill=color,outline="white",width=stroke)
            self.svg.append(f'<circle cx="{x}" cy="{y}" r="{r}"/>')
        else:
            pts={"s":[(-1,-1),(1,-1),(1,1),(-1,1)],"^":[(0,-1.2),(1,1),(-1,1)],
                 "D":[(0,-1.35),(1,0),(0,1.35),(-1,0)],
                 "P":[(-.35,-1),(.35,-1),(.35,-.35),(1,-.35),(1,.35),(.35,.35),(.35,1),(-.35,1),(-.35,.35),(-1,.35),(-1,-.35),(-.35,-.35)],
                 "X":[(-1,-.6),(-.6,-1),(0,-.4),(.6,-1),(1,-.6),(.4,0),(1,.6),(.6,1),(0,.4),(-.6,1),(-1,.6),(-.4,0)]}[shape]
            xy=[(x+r*i,y+r*j) for i,j in pts]
            self.pen.polygon(xy,fill=color,outline="white",width=stroke)
            self.svg.append('<polygon points="'+' '.join(f"{u},{v}" for u,v in xy)+'"/>')
        self.svg.append('</g>')
    def tile(self,x,y,w,h,color,key):
        self.pen.rectangle((x,y,x+w,y+h),fill=color)
        self.svg.append(f'<rect id="{key}" x="{x}" y="{y}" width="{w}" height="{h}" fill="{color}"/>')
    def finish(self,out):
        self.img.save(out/"figure.png",dpi=(self.dpi,self.dpi))
        ImageOps.grayscale(self.img).save(out/"gray.png",dpi=(self.dpi,self.dpi))
        (out/"figure.svg").write_text("\n".join(self.svg+["</svg>"]),encoding="utf8")
        thumb=self.img.copy();thumb.thumbnail((850,610));thumb.save(out/"preview.png")

def axis(values,a,b,scale,count):
    log=scale=="log"; z=np.log10(values) if log else np.asarray(values)
    lo,hi=float(min(z)),float(max(z));span=hi-lo
    if span==0: lo-=.5;hi+=.5;span=1
    raw=span/count;unit=10.**math.floor(math.log10(raw))
    step=next(q*unit for q in (1,2,2.5,5,10,20) if q*unit>=raw)
    lo-=.08*span;hi+=.08*span
    ticks=[i*step for i in range(math.ceil(lo/step),math.floor(hi/step)+1)]
    def f(v): return a+((math.log10(v) if log else v)-lo)/(hi-lo)*(b-a)
    labels=[10**t if log else t for t in ticks]
    for precision in range(3,16):
        fmt=[format(t,f".{precision}g") for t in labels]
        if len(set(fmt))==len(fmt): break
    require(len(set(fmt))==len(labels),"tick precision")
    return f,[(f(t),s) for t,s in zip(labels,fmt)]

def draw(c,m,u,out):
    path=choose(c);v=Canvas(c,path)
    W,H,P=v.W,v.H,v.pt;F=v.fs*P
    data=build(c,m,u);kind=c["kind"];cols=c["fields"];colors=style(c,m)
    title=c["title"];v.text(3*P+F,2*F,title,"start",bump=2)
    left,right,top,bottom=6.2*F,W-2.2*F,6*F,H-5*F
    require(right-left>8*F and bottom-top>4*F,"increase physical panel size")
    def label(k): return c.get("labels",{}).get(k,k)
    def axisname(k,axis):
        return f"{label(k)} ({c['units'][k]})"+(" · log10" if c.get(axis+"scale")=="log" else "")
    note=f"n = {m['n']} of {m['raw_n']}"
    if kind=="heatmap":
        n=len(cols);cell=min((right-left-2*F)/n,(bottom-top-2*F)/n)
        require(cell>=2.8*F,"facet heatmap or expand canvas")
        v.text(F,4*F,"Pearson r   /   "+note+" complete rows","start")
        for i,k in enumerate(cols):
            v.text(left-F*.5,top+(i+.5)*cell,label(k),"end")
            v.text(left+(i+.5)*cell,top+n*cell+.5*F+v.font().getlength(label(k))/2,label(k),vertical=True)
        def paint(val):
            if val is None:return "#DFE3E6"
            end=(153,54,19) if val>0 else (20,72,121)
            return "#"+"".join(f"{round(249+(t-249)*abs(val)):02x}" for t in end)
        for i,row in enumerate(data["matrix"]):
            for j,val in enumerate(row):
                x=left+j*cell;y=top+i*cell
                v.tile(x,y,cell,cell,paint(val),f"cell-{i}-{j}")
                v.text(x+cell/2,y+cell/2,"NA" if val is None else f"{val:.2f}",
                       color="white" if val is not None and abs(val)>.72 else "#122437")
        x=left+n*cell+F
        for i in range(101):
            v.tile(x,top+n*cell*i/101,F,n*cell/101+1,paint(1-2*i/100),f"bar-{i}")
        for i in (1,0,-1):v.text(x+1.4*F,top+(1-i)*n*cell/2,str(i),"start")
        caption="Pearson r, complete rows. NA = constant variable. Scale -1 to 1. "+", ".join(axisname(k,"") for k in cols)
    else:
        layers=data["layers"]
        error=c.get("error","SD");interval=kind=="interval"
        desc={"SD":"sample SD","SE":"standard error","t95":"95% Student t CI","none":"no interval"}
        if interval:
            v.text(F,4*F,"Points: raw    /    Diamond: mean    /    "+desc[error] if W>34*F
                   else "Raw points   /   Mean   /   "+desc[error],"start")
        elif c.get("group"):
            x=1.5*F
            for layer,s in zip(layers,colors):
                tag=f"{layer['label']} (n={layer['n']})"
                v.mark(x,4*F,s,.4*F,"legend-"+str(len(v.svg)))
                v.text(x+.7*F,4*F,tag,"start");x+=v.font().getlength(tag)+2.4*F
        else:v.text(F,4*F,note,"start")
        yvals=[y for l in layers for y in l["y"]]+[l[k] for l in layers for k in ("low","high") if l.get(k)!=None]
        fy,yt=axis(yvals,bottom,top,c.get("yscale","linear"),6)
        for y,s in yt:
            v.line(left,y,right,y,"#D8E0E4",.5);v.text(left-.55*F,y,s,"end")
        v.text(F,(top+bottom)/2,axisname(cols[-1],"y"),vertical=True)
        v.line(left,top,left,bottom);v.line(left,bottom,right,bottom)
        if interval:
            def fx(q):return left+(q+.5)*(right-left)/len(layers)
            for i,l in enumerate(layers):
                v.text(fx(i),bottom+1.25*F,l["label"])
                v.text(fx(i),bottom+2.7*F,f"n = {l['n']}",color="#415568")
        else:
            fx,xt=axis([x for l in layers for x in l["x"]],left,right,c.get("xscale","linear"),5)
            for x,s in xt:
                v.line(x,bottom,x,bottom+.3*F);v.text(x,bottom+1.2*F,s)
            v.text((left+right)/2,H-1.25*F,axisname(cols[0],"x"))
        if c.get("pairs"):
            points={key:(fx(x),fy(y)) for l in layers for key,x,y in zip(l["records"],l["x"],l["y"])}
            require(sorted(k for pair in c["pairs"] for k in pair)==sorted(points),"invalid pair links")
            for i,j in c["pairs"]:v.line(*points[i],*points[j],"#A2AFB8",.6)
        for i,(l,s) in enumerate(zip(layers,colors)):
            l["style"]=s;l["pixels"]=[]
            for key,x,y in zip(l["records"],l["x"],l["y"]):
                px=fx(x);py=fy(y);l["pixels"].append([px,py])
                v.mark(px,py,s,.32*F if m["n"]<250 else .21*F,f"row-{key}")
            if interval:
                x=fx(i+.23);ink="#172D3C"
                if l["low"] is not None:
                    v.line(x,fy(l["low"]),x,fy(l["high"]),ink,1.3)
                    for z in (l["low"],l["high"]):v.line(x-.45*F,fy(z),x+.45*F,fy(z),ink,1.2)
                v.mark(x,fy(l["mean"]),dict(marker="D",color=ink),.48*F,f"mean-{i}")
        caption=axisname(cols[-1],"y")+" "+("by "+c["group"]+". Horizontal jitter only. Black diamonds show means; bars: "+desc[error]+". No bars for n<2." if interval else "versus "+axisname(cols[0],"x")+". Coincident points may overlap.")
        caption+=" "+"; ".join(f"{l['label']} n={l['n']}" for l in layers)
    v.finish(out)
    m.update(geometry=data,font=Path(path).name,font_sha256=sha(Path(path)),pixels=[W,H],
             dpi=v.dpi,font_pt=v.fs,seed=c.get("seed",1729),labels=v.boxes,
             versions=[platform.python_version(),PIL.__version__,np.__version__])
    (out/"caption.txt").write_text(f"{title}. {caption} {note}. Source: {c['source']}. "+json.dumps(m["actions"]),encoding="utf8")

def render(plan,out):
    require(not out.exists(),"choose new destination")
    c,m,a,u=read(plan);out.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as d:
        p=Path(d)/"run";p.mkdir()
        draw(c,m,u,p)
        save(p/"evidence.json",m);save(p/"audit.json",a)
        shutil.copyfile(plan,p/"plan.json")
        save(p/"hashes.json",{x.name:sha(x) for x in p.iterdir()})
        p.rename(out)
if __name__=="__main__": render(*map(Path,sys.argv[1:]))
