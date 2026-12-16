"""Dictionary-driven cleaning of aggregate observations. Python >=3.9."""
import csv, json, re, sys, hashlib, unicodedata, shutil, tempfile, platform
from collections import Counter, defaultdict
from decimal import Decimal as D, getcontext, Inexact
from pathlib import Path
getcontext().prec = 80
getcontext().traps[Inexact] = True
VERSION = "1.3.0"
encode_json=json.JSONEncoder(ensure_ascii=False,separators=(",",":"),allow_nan=False).encode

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

def expand(p,c):
    h,rows=readcsv(p,c.get("encoding","utf-8-sig"),c.get("delimiter",","))
    if not c.get("wide"):
        if c.get("repairs"): raise ValueError("repairs require wide input")
        return h,rows,[None]*len(rows)
    specs=c["wide"]
    dims=[k for k in h if k not in specs]
    names=[c[k] for k in ("metric","unit","value")]
    if not specs.keys()<=set(h) or set(names)&set(dims):
        raise ValueError("missing wide column or reserved dimension")
    fixes={(x["row"],x["column"]):x for x in c.get("repairs",[])}
    if len(fixes)!=len(c.get("repairs",[])): raise ValueError("duplicate correction")
    cells=[]
    data=[]
    for i,row in enumerate(rows,1):
        for col in h:
            if col not in specs: continue
            spec=specs[col]
            unit=row[spec["unit_field"]] if "unit_field" in spec else spec["unit"]
            cell=dict(row=i,column=col,original=row[col])
            value=row[col]
            if (i,col) in fixes:
                fix=fixes.pop((i,col))
                rule=c["rules"][spec["metric"]]
                if (not fix.get("source","").strip() or fix["old"]!=value or not norm(value)
                    or norm(value) in rule.get("codes",{}) or re.match(r"^[<>≤≥~≈＜＞≦≧]",norm(value))
                    or not isinstance(fix["new"],str) or not norm(fix["new"])):
                    raise ValueError("unsubstantiated or unsafe correction")
                value=fix["new"]
                cell["repair"]=fix
            cells.append(cell)
            data.append({**{k:row[k] for k in dims},**dict(zip(names,[spec["metric"],unit,value]))})
    if fixes: raise ValueError("unused correction")
    return dims+names,data,cells

def decode_reading(raw,unit,r):
    """Only documented reversible corruption and exact suffixes. Never infer scale."""
    cfg=r.get("storage")
    if not cfg:
        return raw,unit,None
    if not cfg.get("source","").strip():
        raise ValueError("storage source required")
    codec=cfg.get("misread_as")
    if codec not in (None,"latin1","cp1252"):
        raise ValueError("unsupported codec")
    def recover(t):
        if codec and not t.isascii():
            try:
                z=t.encode(codec).decode("utf8")
                if z.encode("utf8").decode(codec)==t: return z
            except UnicodeError: pass
        return t
    v=norm(raw)
    if v in r.get("codes",{}) or not v or v[0] in "<>≤≥~≈＜＞≦≧":
        return raw,unit,None
    u=unit if unit in r["units"] else recover(unit)
    t=recover(v)
    try: number(t,r)
    except ValueError: numeric=False
    else: numeric=True
    if cfg.get("suffix") and not numeric:
        for suffix in sorted(filter(None,r["units"]),key=len,reverse=True):
            if not any(ch.isalpha() or ch in "%‰°" for ch in suffix): continue
            if not t.endswith(suffix): continue
            head=t[:-len(suffix)].strip()
            if head in r.get("codes",{}): return raw,unit,None
            try: number(head,r)
            except ValueError: continue
            if u and u!=suffix: return raw,unit,None
            t,u=head,suffix
            break
    if (t,u)==(v,unit) or measure(t,u,r)[0] not in ("ok","qc_fail"):
        return raw,unit,None
    return t,u,dict(source=cfg["source"],before=[raw,unit],after=[t,u])

def triage(audit,c):
    buckets=defaultdict(list)
    for a in audit:
        if a["action"]=="keep": continue
        reason=a["reason"]
        metric=a["metric"]
        codes=c["rules"].get(metric,{}).get("codes",{})
        if a["action"] in ("duplicate","superseded"): continue
        if (a["action"]=="withheld" and set(a["flags"])=={reason}
            and (reason=="blank" or norm(a["raw"][c["value"]]) in codes)): continue
        # Share an investigation only for the exact same format fault.
        groupable=a["action"]=="withheld" and reason in ("invalid_numeric","unknown_unit","unknown_metric")
        token=a["raw"][c["value"]] if reason=="invalid_numeric" else ""
        key=(metric,a["unit"],reason,tuple(a["flags"]),token,
             "" if groupable else str(a["record"]))
        buckets[key].append(a["record"])
    return [dict(metric=k[0],unit=k[1],reason=k[2],flags=list(k[3]),example_record=v[0],
                 records=v,count=len(v)) for k,v in buckets.items()]

def report(audit,c):
    q={}
    table=[]
    for a in audit:
        cell=a["cell"] or {}
        original=cell.get("original",a["raw"][c["value"]])
        kept=a["action"]=="keep"
        s=q.setdefault(a["metric"],dict(total=0,kept=0,withheld=0,blank=0,repairs=0,flagged=0,coded=0,converted_kept=0))
        s["total"]+=1
        s["kept"]+=kept
        s["withheld"]+=a["action"]=="withheld"
        s["blank"]+=not norm(original)
        s["coded"]+=norm(original) in c["rules"].get(a["metric"],{}).get("codes",{})
        s["repairs"]+=bool("repair" in cell or a.get("storage"))
        s["flagged"]+=bool(a["flags"])
        s["converted_kept"]+=kept and a["unit"]!=a["target"]
        table.append(dict(record=str(a["record"]),row=str(cell.get("row",a["record"])),column=cell.get("column",c["value"]),
            key=encode_json(a["key"]),metric=a["metric"],original=original,unit=a["raw"][c["unit"]],
            value=a["candidate"] if kept else "",target=a["target"],action=a["action"],reason=a["reason"],
            flags=encode_json(a["flags"]),evidence=cell.get("repair",{}).get("source",(a.get("storage") or {}).get("source",a["rule"]))))
    for s in q.values():
        for k in ("blank","coded","kept","flagged"):
            s[k+"_rate"]=s[k]/s["total"]
    return q,table

def run(src,config,out):
    def unique(pairs):
        if len(dict(pairs))!=len(pairs): raise ValueError("duplicate configuration key")
        return dict(pairs)
    c=json.loads(config.read_text(encoding="utf-8-sig"),parse_float=str,object_pairs_hook=unique)
    h,rows,cells=expand(src,c)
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
        if r["target"] in r["units"] and list(map(D,r["units"][r["target"]]))!=[D(1),D(0)]:
            raise ValueError("target must be an identity conversion")
        for token in r.get("codes",{}):
            try: value=number(token,r)
            except ValueError: continue
            if value==0: raise ValueError("zero cannot be a missing token")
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
    from functools import lru_cache
    @lru_cache(maxsize=4096)
    def process(metric,raw,unit):
        r=c["rules"][metric]
        text,u2,proof=decode_reading(raw,unit,r)
        return (*measure(text,u2,r),u2,proof)
    for i,row in enumerate(rows,1):
        canonical={}
        for k in h:
            t=norm(row[k]) if k in c.get("trim",[]) else row[k]
            canonical[k]=c.get("aliases",{}).get(k,{}).get(t,t)
        metric=canonical[m]
        r=c["rules"].get(metric)
        key=[canonical[k] for k in keys]
        code,candidate,actual,proof=("unknown_metric","",canonical[u],None) if not r else process(metric,row[v],canonical[u])
        missingkey=any(not norm(x) or x in c.get("null_keys",[]) for x in key)
        item=dict(record=i,raw=row,key=key,metric=metric,unit=actual,
                  target=r["target"] if r else "",rule=r.get("source","") if r else "",
                  candidate=candidate,reason=code,action="missing_key" if missingkey else "pending",
                  changes={k:t for k,t in canonical.items() if t!=row[k]},parent=None)
        flags=set() if code=="ok" else {code}
        if missingkey: flags.add("missing_key")
        if not norm(row[v]): flags.add("blank")
        if proof: item["storage"]=proof
        if not norm(actual): flags.add("blank_unit")
        elif r and actual not in r["units"]: flags.add("unknown_unit")
        item["flags"]=sorted(flags)
        item["cell"]=cells[i-1]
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
    bykey=defaultdict(dict)
    for a in audit:
        if a["action"]=="keep":
            bykey[tuple(t for k,t in zip(keys,a["key"]) if k!=m)][a["metric"]]=a
    for chain in c.get("chains",[]):
        if len(set(chain))!=len(chain) or len(chain)<2 or len({c["rules"][k]["target"] for k in chain})!=1:
            raise ValueError("incompatible chain")
        for group in bykey.values():
            if not all(k in group for k in chain): continue
            members=[group[k] for k in chain]
            values=[D(a["candidate"]) for a in members]
            if values!=sorted(values):
                for a in members:
                    a["action"]="withheld"
                    a["flags"]=sorted(set(a["flags"])|{"chain_violation"})
    if c.get("chains"):
        valid={tuple(a["key"]) for a in audit if a["action"]=="keep"}
        clean=[row for row in clean if tuple(row[k] for k in keys) in valid]
    writecsv(out/"clean.csv",h,clean)
    with (out/"audit.jsonl").open("w",encoding="utf8") as f:
        for a in audit: f.write(encode_json(a)+"\n")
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
    q,table=report(audit,c)
    dump(out/"quality.json",q)
    (out/"triage.json").write_text(encode_json(triage(audit,c)),encoding="utf8")
    writecsv(out/"all_cells.csv","record row column key metric original unit value target action reason flags evidence".split(),table)
    dump(out/"summary.json",summary)
    dump(out/"hashes.json",{p.name:sha(p) for p in out.iterdir() if p.is_file() and p.name!="hashes.json"})
    verify(out)

def verify(out):
    from fractions import Fraction
    s=json.loads((out/"summary.json").read_text(encoding="utf8"))
    c=json.loads((out/"rules.json").read_text(encoding="utf-8-sig"),parse_float=str)
    h,raw,cells=expand(out/"source.bin",c)
    with (out/"audit.jsonl").open(encoding="utf8") as fh:
        a=[json.loads(x) for x in fh]
    hc,clean=readcsv(out/"clean.csv")
    review=readcsv(out/"review.csv")[1]
    def check(b,msg):
        if not b: raise ValueError("verification failed: "+msg)
    check([x["cell"] for x in a]==cells,"cell provenance")
    check(hc==h and len(raw)==len(a)==s["records"],"shape")
    check([x["raw"] for x in a]==raw and [x["record"] for x in a]==list(range(1,len(a)+1)),"lineage")
    check([int(x["record"]) for x in review]==[x["record"] for x in a if x["action"]!="keep"],"review")
    for field in ("action","reason"):
        check(dict(Counter(x[field] for x in a))==s[field+"s"],field)
    groups=defaultdict(list)
    for x in a:
        if x["action"]!="missing_key": groups[tuple(x["key"])].append(x)
    check(s["key_groups"]==len(groups) and s["duplicate_groups"]==sum(len(g)>1 for g in groups.values()) and
          s["conflict_groups"]==sum(any(x["action"]=="conflict" for x in g) for g in groups.values()),"group accounting")
    check(review==[{k:str(x[k]) if x[k] is not None else "" for k in ("record","metric","reason","action","parent","candidate","rule")}
                   for x in a if x["action"]!="keep"],"review contents")
    from functools import lru_cache
    @lru_cache(maxsize=4096)
    def replay(raw,unit,metric):
        return decode_reading(raw,unit,c["rules"].get(metric,{}))
    for x in a:
        source=x["raw"]
        expected={}
        for k,t in source.items():
            z=norm(t) if k in c.get("trim",[]) else t
            z=c.get("aliases",{}).get(k,{}).get(z,z)
            if z!=t: expected[k]=z
        check(x["changes"]==expected,"mapping")
        canonical={**source,**expected}
        text,unit,proof=replay(source[c["value"]],canonical[c["unit"]],canonical[c["metric"]])
        check(x.get("storage")==proof and x["key"]==[canonical[k] for k in c["keys"]] and unit==x["unit"] and canonical[c["metric"]]==x["metric"],"canonical key")
    order={}
    for x in a: order.setdefault(tuple(x["key"]),len(order))
    kept=sorted((x for x in a if x["action"]=="keep"),key=lambda x:order[tuple(x["key"])])
    check(len(clean)==len(kept)==s["retained"]==len({tuple(x["key"]) for x in kept}),"keys")
    for row,x in zip(clean,kept):
        check(x["reason"]=="ok" and [row[k] for k in c["keys"]]==x["key"],"key")
        check(row[c["value"]]==x["candidate"] and row[c["unit"]]==x["target"],"value")
        check(row=={**x["raw"],**x["changes"],c["unit"]:x["target"],c["value"]:x["candidate"]},"full record")
    check((out/"hashes.json").is_file(),"missing manifest")
    manifest=json.loads((out/"hashes.json").read_bytes())
    required={"clean.csv","review.csv","audit.jsonl","source.bin","clean.py","rules.json","summary.json"}
    required.update(["all_cells.csv","quality.json"])
    required.add("triage.json")
    check(json.loads((out/"triage.json").read_bytes())==triage(a,c),"triage")
    q,table=report(a,c)
    check(q==json.loads((out/"quality.json").read_bytes()) and readcsv(out/"all_cells.csv")[1]==table,"quality report")
    check(Counter(row[c["metric"]] for row in clean)==Counter({k:v["kept"] for k,v in q.items() if v["kept"]}),"per metric retained")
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
    from functools import lru_cache
    @lru_cache(maxsize=4096)
    def inverse(metric,unit,token,candidate):
        r=c["rules"][metric]
        factor,offset=(Fraction(D(t)) for t in r["units"][unit])
        return (Fraction(D(candidate))-offset)/factor==Fraction(number(token,r))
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
            token=x["storage"]["after"][0] if "storage" in x else src[c["value"]]
            check(inverse(metric,x["unit"],token,x["candidate"]),"inverse conversion")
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
