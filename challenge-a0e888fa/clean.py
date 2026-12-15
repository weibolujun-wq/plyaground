"""Dictionary-driven cleaning of aggregate observations. Python >=3.9."""
import csv, json, re, sys, hashlib, unicodedata, shutil, tempfile, platform
from collections import Counter, defaultdict
from decimal import Decimal as D, getcontext, Inexact
from pathlib import Path
getcontext().prec = 80
getcontext().traps[Inexact] = True
VERSION = "1.1.0"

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
    if dec not in (".",",") or sep==dec or sep not in ("",",","."," ","\u00a0","\u202f","'"):
        raise ValueError("ambiguous separators")
    sci=re.fullmatch(r"([^eE×x]+?)\s*[×x]\s*10(?:\^\s*([+-]?[0-9]+)|([⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+))",s)
    if sci:
        power=sci[2] or sci[3].translate(str.maketrans("⁺⁻⁰¹²³⁴⁵⁶⁷⁸⁹","+-0123456789"))
        s=sci[1]+"E"+power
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
    if re.match(r"^[<>≤≥~≈＜＞≦≧]",v): return "qualified",""
    if unit not in r["units"]: return "unknown_unit",""
    try: x=number(v,r)
    except ValueError: return "invalid_numeric",""
    factor,offset=map(D,r["units"][unit])
    if not factor.is_finite() or not factor or not offset.is_finite():
        raise ValueError("bad conversion")
    y=x if factor==1 else x*factor
    if offset: y+=offset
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
    if (len({m,u,v})!=3 or m not in keys or {u,v}.intersection(keys)
        or len(keys)!=len(set(keys)) or not set(keys+[u,v]+c.get("compare",[]))<=set(h)):
        raise ValueError("check columns and business key including metric")
    mapped=set(c.get("trim",[]))|set(c.get("aliases",{}))
    if v in mapped or not mapped<=set(h):
        raise ValueError("use codes for numeric fields; check mapping columns")
    for name,r in c["rules"].items():
        if any(not isinstance(z,str) or not z.strip() or z.strip().lower()=="ok"
               for z in r.get("codes",{}).values()):
            raise ValueError("invalid missing code disposition: "+name)
        if not r.get("target") or not r.get("units"):
            raise ValueError("missing target or conversion: "+name)
        for bound in ("min","max","gt","lt"):
            if bound in r and not D(r[bound]).is_finite():
                raise ValueError("nonfinite bound")
        for lo in ("min","gt"):
            for hi in ("max","lt"):
                if lo in r and hi in r and (D(r[lo])>D(r[hi]) or
                    (D(r[lo])==D(r[hi]) and (lo=="gt" or hi=="lt"))):
                    raise ValueError("contradictory bounds: "+name)
    priority=c.get("priority")
    ranks={}
    if priority is not None:
        order=priority.get("order",[])
        if (priority.get("field") not in h or priority["field"] in keys+[u,v]
            or not isinstance(order,list) or not order or len(set(order))!=len(order)
            or not str(priority.get("source") or "").strip()):
            raise ValueError("priority requires a separate field, unique order and source")
        ranks={name:i for i,name in enumerate(order)}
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
        flags=set() if code=="ok" else {code}
        if missingkey: flags.add("missing_key")
        if not norm(row[v]): flags.add("blank")
        if not norm(canonical[u]): flags.add("blank_unit")
        elif r and canonical[u] not in r["units"]: flags.add("unknown_unit")
        item["flags"]=sorted(flags)
        audit.append(item)
        if not missingkey: groups[tuple(key)].append(item)
    clean=[]
    for key,g in groups.items():
        lower=[]
        ambiguous=False
        if priority and len(g)>1:
            k=priority["field"]
            for a in g:
                a["rank"]=ranks.get(a["changes"].get(k,a["raw"][k]))
                a["priority_source"]=priority["source"]
            ambiguous=any(a["rank"] is None for a in g)
            if not ambiguous:
                best=min(a["rank"] for a in g)
                lower=[a for a in g if a["rank"]!=best]
                g=[a for a in g if a["rank"]==best]
        signatures={(a["reason"],D(a["candidate"]) if a["candidate"] else a["raw"][v],
                     a["target"] if a["candidate"] else a["unit"],
                     tuple(a["changes"].get(k,a["raw"][k]) for k in c.get("compare",[]))) for a in g}
        if ambiguous or len(signatures)>1:
            for a in g+lower:
                a["action"]="conflict"
                a["flags"]=sorted(set(a["flags"])|{"conflict"})
            continue
        if priority:
            g=sorted(g,key=lambda a:(a["unit"]!=a["target"],a["raw"][v],a["record"]))
        first=g[0]
        for a in lower:
            a.update(action="superseded",parent=first["record"])
        for a in g[1:]:
            a.update(action="duplicate",parent=first["record"])
        if first["reason"]!="ok":
            first["action"]="withheld"
            continue
        first["action"]="keep"
        result=dict(first["raw"])
        result.update(first["changes"])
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
        s=summary["metrics"].setdefault(a["metric"],dict(reasons=Counter(),actions=Counter(),conversions=Counter(),
                                                        flag_counts=Counter(),valid_zero_retained=0,records=0))
        s["records"]+=1
        s["flag_counts"].update(a["flags"])
        if a["action"]=="keep" and D(a["candidate"])==0: s["valid_zero_retained"]+=1
        s["reasons"][a["reason"]]+=1
        s["actions"][a["action"]]+=1
        if a["candidate"] and a["raw"][u]!=a["target"]:
            s["conversions"][a["raw"][u]+" -> "+a["target"]]+=1
    for p,name in ((src,"source.bin"),(config,"rules.json"),(Path(__file__),"clean.py")):
        shutil.copyfile(p,out/name)
    dump(out/"summary.json",summary)
    dump(out/"hashes.json",{p.name:sha(p) for p in out.iterdir() if p.is_file() and p.name!="hashes.json"})
    verify(out)

def verify(out):
    from fractions import Fraction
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
    order={}
    for x in a: order.setdefault(tuple(x["key"]),len(order))
    kept=sorted((x for x in a if x["action"]=="keep"),key=lambda x:order[tuple(x["key"])])
    check(len(clean)==len(kept)==s["retained"]==len({tuple(x["key"]) for x in kept}),"keys")
    for row,x in zip(clean,kept):
        check(x["reason"]=="ok" and [row[k] for k in c["keys"]]==x["key"],"key")
        check(row[c["value"]]==x["candidate"] and row[c["unit"]]==x["target"],"value")
    check((out/"hashes.json").is_file(),"missing manifest")
    manifest=json.loads((out/"hashes.json").read_bytes())
    required={"clean.csv","review.csv","audit.jsonl","source.bin","clean.py","rules.json","summary.json"}
    check(set(manifest)==required,"manifest files")
    for k in required:
        check(sha(out/k)==manifest[k],k)
    for label,name in (("input","source.bin"),("config","rules.json"),("script","clean.py")):
        check(s[label+"_sha256"]==manifest[name],label)
    for x in a:
        if x["action"] in ("duplicate","superseded"):
            check(0<x["parent"]<=len(a) and x["parent"]!=x["record"],"parent index")
            parent=a[x["parent"]-1]
            if x["action"]=="superseded": check(x["rank"]>parent["rank"],"precedence")
            check(parent["key"]==x["key"] and parent["action"] in ("keep","withheld"),"parent")
    check(s["blank_by_field"]=={k:sum(not norm(r[k]) for r in raw) for k in h},"blank counts")
    check(set(s["metrics"])=={x["metric"] for x in a},"metric names")
    by_metric=defaultdict(list)
    for x in a: by_metric[x["metric"]].append(x)
    for metric,items in by_metric.items():
        stats=s["metrics"][metric]
        check(stats["records"]==len(items),"metric count")
        check(stats["flag_counts"]==dict(Counter(flag for x in items for flag in x["flags"])),"flags")
        check(stats["valid_zero_retained"]==sum(x["action"]=="keep" and D(x["candidate"])==0 for x in items),"zero")
        conv=Counter()
        for x in items:
            if not x["candidate"]: continue
            src=x["raw"]
            r=c["rules"][metric]
            check(x["target"]==r["target"] and x["unit"] in r["units"],"conversion rule")
            factor,offset=(Fraction(D(t)) for t in r["units"][x["unit"]])
            original=Fraction(number(src[c["value"]],r))
            check((Fraction(D(x["candidate"]))-offset)/factor==original,"inverse conversion")
            if src[c["unit"]]!=r["target"]:
                conv[src[c["unit"]]+" -> "+r["target"]]+=1
        check(dict(conv)==stats["conversions"],"conversion count")
        for field in ("action","reason"):
            check(dict(Counter(x[field] for x in items))==s["metrics"][metric][field+"s"],metric)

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
        print(json.dumps(json.loads((out/"summary.json").read_bytes()),ensure_ascii=True,indent=2))
