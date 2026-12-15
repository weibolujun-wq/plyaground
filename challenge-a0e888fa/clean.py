"""Dictionary-driven cleaning of aggregate observations. Python >=3.9."""
import csv, json, re, sys, hashlib, unicodedata, shutil, tempfile, platform
from collections import Counter, defaultdict
from decimal import Decimal as D, getcontext, Inexact
from pathlib import Path
getcontext().prec = 80
getcontext().traps[Inexact] = True
VERSION = "1.0.0"

def dump(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2,sort_keys=True,allow_nan=False)+"\n",encoding="utf8")

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def norm(s):
    return unicodedata.normalize("NFC",s).strip()

def number(s,r):
    s=norm(s).replace("−","-")
    dec=r.get("decimal",".")
    sep=r.get("thousands","")
    if dec not in (".",",") or sep==dec:
        raise ValueError("ambiguous separators")
    if sep and sep in s:
        if not re.fullmatch(r"[+-]?[0-9]{1,3}(?:"+re.escape(sep)+r"[0-9]{3})+(?:"+re.escape(dec)+r"[0-9]+)?(?:[Ee][+-]?[0-9]+)?",s):
            raise ValueError("bad grouping")
        s=s.replace(sep,"")
    if dec==",":
        if "." in s: raise ValueError("unexpected decimal")
        s=s.replace(",",".")
    if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?",s):
        raise ValueError("not a number")
    x=D(s)
    if abs(x.adjusted())>500: raise ValueError("exponent")
    return x

def measure(raw,unit,r):
    v=norm(raw)
    if not v: return "blank",""
    if v in r.get("codes",{}):
        return r["codes"][v],""
    if re.match(r"^(?:[<>≤≥]|[~≈])",v): return "qualified",""
    if unit not in r["units"]: return "unknown_unit",""
    try: x=number(v,r)
    except ValueError: return "invalid_numeric",""
    factor,offset=map(D,r["units"][unit])
    if not factor.is_finite() or not factor or not offset.is_finite():
        raise ValueError("bad conversion")
    y=x*factor+offset
    for field,fail in (("min",lambda z:y<z),("max",lambda z:y>z),
                       ("gt",lambda z:y<=z),("lt",lambda z:y>=z)):
        if field in r and fail(D(r[field])): return "qc_fail",str(y)
    return "ok",str(y)

def writecsv(p,fields,rows):
    with p.open("w",encoding="utf8",newline="") as f:
        w=csv.DictWriter(f,fields,lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

def readcsv(p,encoding="utf-8-sig",sep=","):
    with p.open(encoding=encoding,newline="") as f:
        rd=csv.reader(f,delimiter=sep,strict=True)
        header=next(rd,[])
        if not header or len(set(header))!=len(header) or not all(header):
            raise ValueError("empty or ambiguous header")
        data=[]
        for i,row in enumerate(rd,1):
            if len(row)!=len(header): raise ValueError(f"record {i}: wrong column count")
            data.append(dict(zip(header,row)))
        return header,data

def run(src,config,out):
    c=json.loads(config.read_text(encoding="utf-8-sig"),parse_float=str)
    h,rows=readcsv(src,c.get("encoding","utf-8-sig"),c.get("delimiter",","))
    keys=c["keys"]
    m,u,v=c["metric"],c["unit"],c["value"]
    if m not in keys or v in keys or not set(keys+[u,v])<=set(h):
        raise ValueError("check columns and business key including metric")
    audit=[]
    groups=defaultdict(list)
    for i,row in enumerate(rows,1):
        canonical={}
        for k in h:
            t=norm(row[k]) if k in c.get("trim",[]) else row[k]
            canonical[k]=c.get("aliases",{}).get(k,{}).get(t,t)
        metric=canonical[m]
        r=c["rules"].get(metric)
        key=[canonical[k] for k in keys]
        code,candidate=("unknown_metric","") if not r else measure(row[v],canonical[u],r)
        missingkey=any(not norm(x) or x in c.get("null_keys",[]) for x in key)
        item=dict(record=i,raw=row,key=key,metric=metric,unit=canonical[u],
                  target=r["target"] if r else "",rule=r.get("source","") if r else "",
                  candidate=candidate,reason=code,action="missing_key" if missingkey else "pending",
                  changes={k:t for k,t in canonical.items() if t!=row[k]},parent=None)
        audit.append(item)
        if not missingkey: groups[tuple(key)].append(item)
    clean=[]
    for key,g in groups.items():
        signatures={(a["reason"],D(a["candidate"]) if a["candidate"] else a["raw"][v],
                     a["target"] if a["candidate"] else a["unit"],
                     tuple(a["raw"][k] for k in c.get("compare",[]))) for a in g}
        if len(signatures)>1:
            for a in g: a["action"]="conflict"
            continue
        first=g[0]
        for a in g[1:]:
            a.update(action="duplicate",parent=first["record"])
        if first["reason"]!="ok":
            first["action"]="withheld"
            continue
        first["action"]="keep"
        result=dict(first["raw"])
        result.update(zip(keys,key))
        result.update({u:first["target"],v:first["candidate"]})
        clean.append(result)
    writecsv(out/"clean.csv",h,clean)
    with (out/"audit.jsonl").open("w",encoding="utf8") as f:
        for a in audit: f.write(json.dumps(a,ensure_ascii=False)+"\n")
    issues=[a for a in audit if a["action"]!="keep"]
    writecsv(out/"review.csv",["record","metric","reason","action","parent","candidate","rule"],
             ({k:a[k] for k in ("record","metric","reason","action","parent","candidate","rule")} for a in issues))
    n=len(rows)
    summary=dict(version=VERSION,python=platform.python_version(),input_sha256=sha(src),
                 config_sha256=sha(config),script_sha256=sha(Path(__file__)),
                 records=n,retained=len(clean),key_groups=len(groups),
                 duplicate_groups=sum(len(g)>1 for g in groups.values()),
                 conflict_groups=sum(g[0]["action"]=="conflict" for g in groups.values()),
                 actions=Counter(a["action"] for a in audit),
                 reasons=Counter(a["reason"] for a in audit),
                 blank_by_field={k:sum(not norm(row[k]) for row in rows) for k in h},
                 metrics={},warnings=[] if n and clean else ["empty input or no retained values"])
    for a in audit:
        s=summary["metrics"].setdefault(a["metric"],dict(reasons=Counter(),actions=Counter(),conversions=Counter()))
        s["reasons"][a["reason"]]+=1
        s["actions"][a["action"]]+=1
        if a["candidate"] and a["raw"][u]!=a["target"]:
            s["conversions"][a["raw"][u]+" -> "+a["target"]]+=1
    for p,name in ((src,"source.bin"),(config,"rules.json"),(Path(__file__),"clean.py")):
        shutil.copyfile(p,out/name)
    dump(out/"summary.json",summary)
    verify(out)
    dump(out/"hashes.json",{p.name:sha(p) for p in out.iterdir() if p.is_file() and p.name!="hashes.json"})

def verify(out):
    s=json.loads((out/"summary.json").read_text(encoding="utf8"))
    c=json.loads((out/"rules.json").read_text(encoding="utf8"))
    h,raw=readcsv(out/"source.bin",c.get("encoding","utf-8-sig"),c.get("delimiter",","))
    a=[json.loads(x) for x in (out/"audit.jsonl").read_text(encoding="utf8").splitlines()]
    hc,clean=readcsv(out/"clean.csv")
    review=readcsv(out/"review.csv")[1]
    def check(b,msg):
        if not b: raise ValueError("verification failed: "+msg)
    check(hc==h and len(raw)==len(a)==s["records"],"shape")
    check([x["raw"] for x in a]==raw and [x["record"] for x in a]==list(range(1,len(a)+1)),"lineage")
    check([int(x["record"]) for x in review]==[x["record"] for x in a if x["action"]!="keep"],"review")
    for field in ("action","reason"):
        check(dict(Counter(x[field] for x in a))==s[field+"s"],field)
    kept=[x for x in a if x["action"]=="keep"]
    check(len(clean)==len(kept)==s["retained"]==len({tuple(x["key"]) for x in kept}),"keys")
    for row,x in zip(clean,kept):
        check(x["reason"]=="ok" and [row[k] for k in c["keys"]]==x["key"],"key")
        check(row[c["value"]]==x["candidate"] and row[c["unit"]]==x["target"],"value")
    if (out/"hashes.json").exists():
        for k,digest in json.loads((out/"hashes.json").read_text()).items():
            check(sha(out/k)==digest,k)

if __name__=="__main__":
    if sys.argv[1]=="verify":
        verify(Path(sys.argv[2]))
        print("Verified")
    else:
        source,config,out=map(Path,sys.argv[1:])
        if out.exists(): raise FileExistsError("choose a fresh run directory")
        out.parent.mkdir(exist_ok=True,parents=True)
        with tempfile.TemporaryDirectory(dir=out.parent) as temp:
            stage=Path(temp)/"stage"
            stage.mkdir()
            run(source,config,stage)
            stage.rename(out)
        print((out/"summary.json").read_text(encoding="utf8"))
