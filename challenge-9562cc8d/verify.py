"""Replay a plan from its actual source and verify data, artwork and dimensions."""
import sys,json,statistics,math,tempfile
from pathlib import Path
from xml.etree import ElementTree as ET
from PIL import Image,ImageChops,ImageOps
from source import read,require,sha
from render import render
from style import spec

def verify(plan,out):
    def load(name): return json.loads((out/name).read_bytes())
    c,m,a,used=read(plan)
    manifest=load("hashes.json")
    require(set(manifest)=={"figure.png","gray.png","figure.svg","preview.png","evidence.json","audit.json","caption.txt","plan.json"},"file set")
    for k,v in manifest.items(): require(sha(out/k)==v,"hash "+k)
    s=load("evidence.json");g=s["geometry"]
    require(s["case_id"]==c["case_id"] and s["sha256"]==m["sha256"] and sha(plan)==sha(out/"plan.json"),"provenance")
    require(s["n"]==len(used) and s["actions"]==m["actions"] and len(a)==sum(s["actions"].values()),"counts")
    w,h,dpi=spec(c)
    with Image.open(out/"figure.png") as png,Image.open(out/"gray.png") as gray:
        require(png.size==(round(w*dpi/25.4),round(h*dpi/25.4)),"canvas")
        require(all(abs(x-dpi)<.1 for x in png.info["dpi"]),"dpi")
        require(not ImageChops.difference(ImageOps.grayscale(png),gray).getbbox(),"grayscale")
        require(png.convert("L").getextrema()[0]<150,"blank image")
    def close(a,b): require(math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-10),"numeric mismatch")
    tree=ET.parse(out/"figure.svg")
    ids=[el.get("id") for el in tree.iter() if el.get("id")]
    require(len(set(ids))==len(ids),"duplicate SVG IDs")
    if c["kind"]=="heatmap":
        fields=c["fields"]
        require(g["records"]==[x["record"] for x in used] and g["range"]==[-1,1],"matrix scope")
        for i,k in enumerate(fields):
            for j,l in enumerate(fields):
                require(f"cell-{i}-{j}" in ids,"absent cell")
                x=[a["values"][k] for a in used];y=[a["values"][l] for a in used]
                val=g["matrix"][i][j]
                if len(set(x))==1 or len(set(y))==1: require(val is None,"constant masked")
                else: close(val,statistics.correlation(x,y))
    else:
        require({x for x in ids if x.startswith("row-")}=={"row-"+str(x["record"]) for x in used},"point IDs")
        for obj in g["layers"]:
            part=[a for a in used if a["group"]==obj["label"]]
            require(obj["records"]==[a["record"] for a in part] and obj["n"]==len(part),"group n")
            y=[x["values"][c["fields"][-1]] for x in part]
            require(obj["y"]==y,"source y")
            if c["kind"]=="interval":
                mu=statistics.fmean(y);close(obj["mean"],mu)
                if len(y)==1 or obj["error"]=="none": require(obj["low"] is None and obj["high"] is None,"undefined interval")
                else:
                    r=statistics.stdev(y)
                    if obj["error"]!="SD": r/=math.sqrt(len(y))
                    if obj["error"]=="t95":
                        from scipy.stats import t
                        r*=t.isf(.025,len(y)-1)
                    close(obj["low"],mu-r);close(obj["high"],mu+r)
            else: require(obj["x"]==[x["values"][c["fields"][0]] for x in part],"source x")
    with tempfile.TemporaryDirectory(dir=out.parent) as d:
        replay=Path(d)/"replay";render(plan,replay)
        require(load("hashes.json")==json.loads((replay/"hashes.json").read_bytes()),"replay differs")
    return "PASS: source, statistics, SVG identifiers, dimensions, grayscale, deterministic replay"

if __name__=="__main__": print(verify(*map(Path,sys.argv[1:])))
