"""Run from a JSON analysis plan. Outputs are intermediate evidence, not the case contract."""
import json,csv,sqlite3,sys,hashlib,platform,shutil,tempfile
from collections import Counter,defaultdict
from pathlib import Path
from decimal import Decimal as D,InvalidOperation
import numpy as np
from inference import describe,compare,linear,paired,stats
from delivery import strict

def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def save(path,x):
    path.write_text(json.dumps(x,ensure_ascii=False,indent=2,allow_nan=False,
        default=lambda z:z.item())+"\n",encoding="utf8")

def quote(s): return '"'+s.replace('"','""')+'"'
def database(path,table=None):
    db=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
    try:
        db.execute("PRAGMA query_only=ON")
        names=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        meta={}
        for name in names:
            q=quote(name)
            meta[name]=dict(columns=db.execute("PRAGMA table_info("+q+")").fetchall(),
                            rows=db.execute("SELECT count(*) FROM "+q).fetchone()[0])
        if table is None: return meta
        if table not in names: raise ValueError("table absent")
        sql="SELECT * FROM "+quote(table)
        cur=db.execute(sql)
        return meta,sql,[dict(zip([x[0] for x in cur.description],row)) for row in cur]
    finally: db.close()

def read(path,c):
    with path.open(encoding=c.get("encoding","utf-8-sig"),newline="") as f:
        reader=csv.reader(f,delimiter=c.get("delimiter",","),strict=True)
        header=next(reader,[])
        if not header or not all(header) or len(set(header))!=len(header): raise ValueError("header")
        rows=[]
        for i,r in enumerate(reader,1):
            if len(r)!=len(header): raise ValueError("width at record "+str(i))
            rows.append(dict(zip(header,r)))
    return header,rows

def canon(x,field,c):
    if x is None: return None
    s=str(x).strip()
    if not s or s in c.get("missing",{}).get(field,[]): return None
    return c.get("aliases",{}).get(field,{}).get(s,s)

def reconcile(rows,other,mapping,nums,c):
    if not mapping or len(set(mapping.values()))!=len(mapping):
        raise ValueError("provide a non-empty one-to-one CSV to database mapping")
    def key(r,db):
        vals=[]
        for k,v in mapping.items():
            z=canon(r[v if db else k],k,c)
            if z is not None and k in nums:
                try:
                    f=D(z)
                    if f.is_finite(): z=f
                except InvalidOperation: pass
            vals.append(z)
        return tuple(vals)
    a,b=(Counter(key(r,side) for r in tab) for side,tab in [(False,rows),(True,other)])
    def diff(d): return [dict(values=[str(v) if isinstance(v,D) else v for v in key],count=n) for key,n in d.items()]
    matched=sum((a&b).values())
    if matched+sum((a-b).values())!=len(rows) or matched+sum((b-a).values())!=len(other):
        raise ArithmeticError("multiset accounting")
    return dict(match=a==b,columns=list(mapping),matched_n=matched,
                csv_n=len(rows),sqlite_n=len(other),csv_only=diff(a-b),sqlite_only=diff(b-a))

def run(plan,out):
    c=strict(plan.read_bytes()); base=plan.parent
    if not isinstance(c.get("equal_variance",False),bool): raise ValueError("equal_variance must be boolean")
    path=base/c["csv"]; h,rows=read(path,c)
    y=c["response"]; xs=c.get("predictors",[]); group=c.get("group")
    nums=[y]+xs; keys=c.get("keys",[]); mode=c["design"]
    if mode not in ("groups","paired","linear","describe"): raise ValueError("design")
    if c.get("permutation") and (mode not in ("groups","paired") or not c.get("exchangeability")):
        raise ValueError("document exchangeability and a two-arm design for permutation")
    if not isinstance(keys,list) or len(set(keys))!=len(keys) or set(keys)&set(nums):
        raise ValueError("identity must be separate from analytical measurements")
    if mode in ("groups","paired") and xs: raise ValueError("unused covariates change complete cases")
    for name in ("bounds","aliases","missing"):
        if not set(c.get(name,{}))<=set(h): raise ValueError("unknown field in "+name)
    for tokens in c.get("missing",{}).values():
        if not isinstance(tokens,list) or not all(isinstance(z,str) for z in tokens):
            raise ValueError("use a list of text missing codes")
    for k,(lo,hi) in c.get("bounds",{}).items():
        if k not in nums or any(t is not None and not np.isfinite(t) for t in (lo,hi)) or (
                lo is not None and hi is not None and lo>hi):
            raise ValueError("invalid bounds: "+k)
    if mode in ("paired","groups") and not group: raise ValueError("group required")
    if mode=="linear" and not xs: raise ValueError("supply predictors")
    if mode=="paired" and (not keys or group not in keys or len(keys)<2): raise ValueError("use pair ID plus group as keys")
    if len(set(nums))!=len(nums) or group in nums or not set(nums+keys+([group] if group else []))<=set(h):
        raise ValueError("column mapping")
    alpha=c.get("alpha",.05)
    if not 0<alpha<1: raise ValueError("alpha")
    if c.get("case_id") in (None,"") or isinstance(c.get("case_id"),bool) or not c.get("source"):
        raise ValueError("case_id and dictionary location required")
    meta=dict(case_id=c["case_id"],source=c["source"],columns=h,units=c["units"],sha256=digest(path),
              plan_sha256=digest(plan),python=platform.python_version(),numpy=np.__version__,sqlite=sqlite3.sqlite_version,
              scipy_available=stats is not None,alpha=alpha,raw_n=len(rows),warnings=[],blockers=[],status="partial")
    if stats is not None:
        import scipy
        meta["scipy"]=scipy.__version__
    else: meta["warnings"].append("Shapiro unavailable; inspect shape and Q-Q, do not assume normality")
    for k in nums:
        if not c["units"].get(k): meta["blockers"].append("unconfirmed scale/unit: "+k)
    if c.get("db"):
        try:
            db=base/c["db"]
            schema,sql,other=database(db,c["table"])
            mapping=c["map"]
            if not set(mapping)<=set(h) or not set(mapping.values())<={x[1] for x in schema[c["table"]]["columns"]}:
                raise ValueError("columns absent from schema")
            if not set(nums+keys+([group] if group else []))<=set(mapping): raise ValueError("incomplete mapping")
            qc=reconcile(rows,other,mapping,nums,c)
            meta["database"]=dict(sha256=digest(db),schema=schema,sql=sql,mapping=mapping,comparison=qc)
            if not qc["match"]: meta["blockers"].append("CSV/SQLite mismatch: resolve source first")
        except (OSError,sqlite3.Error,KeyError,ValueError,TypeError) as ex:
            meta["blockers"].append("database failure: "+str(ex))
    else: meta["warnings"].append("no database comparison requested")
    raw_counts=Counter(tuple(r.values()) for r in rows)
    meta["identical_excess"]=sum(n-1 for n in raw_counts.values())
    meta["missing_by_field"]={k:sum(canon(r[k],k,c) is None for r in rows) for k in h}
    audit=[]; buckets=defaultdict(list)
    for i,r in enumerate(rows,1):
        z={k:canon(r[k],k,c) for k in h}
        a=dict(record=i,raw=r,normalized=z,issues=[],flags=[],decision="use")
        audit.append(a)
        for k in nums:
            if z[k] is None: a["issues"].append("missing:"+k);continue
            try:
                value=float(z[k])
                if not np.isfinite(value): raise ValueError()
                lo,hi=c.get("bounds",{}).get(k,[None,None])
                if (lo is not None and value<lo) or (hi is not None and value>hi):
                    a["issues"].append("outside_rule:"+k)
                z[k]=value
            except (ValueError,OverflowError): a["issues"].append("invalid:"+k)
        if group and z[group] is None: a["issues"].append("missing_group")
        if a["issues"]: a["decision"]="incomplete"
        if raw_counts[tuple(r.values())]>1: a["flags"].append("identical_row")
        if keys:
            key=tuple(z[k] for k in keys)
            if None in key: a["decision"]="missing_key"
            else: buckets[key].append(a)
    for b in buckets.values():
        if len(b)<2: continue
        if len({tuple(x["raw"].values()) for x in b})>1:
            for x in b: x["decision"]="key_conflict"
            meta["blockers"].append("unresolved key conflict: "+str([x["record"] for x in b]))
        else:
            for x in b[1:]: x.update(decision="duplicate",parent=b[0]["record"])
    if not keys and meta["identical_excess"]: meta["warnings"].append("identical records retained: no identity key")
    sets=defaultdict(list)
    for a in audit:
        if a["decision"]=="use": sets[a["normalized"][group] if group else "all"].append(a)
    order=c.get("order",sorted(sets))
    if mode in ("groups","paired") and "order" not in c:
        meta["blockers"].append("specify order explicitly to fix contrast direction")
    if mode=="linear" and group:
        meta["blockers"].append("group is not an adjustment term: encode factors or fit per stratum")
    if not isinstance(order,list) or not all(isinstance(x,str) for x in order):
        raise ValueError("order must be a list of string labels")
    if len(order)!=len(set(order)) or set(order)!=set(sets):
        meta["blockers"].append("missing or unexpected groups");order=list(sets)
    if mode=="paired" and len(order)==2:
        ids=[k for k in keys if k!=group]
        def pairkey(a): return tuple(a["normalized"][k] for k in ids)
        both=set.intersection(*[set(map(pairkey,g)) for g in sets.values()])
        subjects={pairkey(a) for a in audit if None not in pairkey(a)}
        meta["pair_flow"]=dict(distinct_ids=len(subjects),complete=len(both),excluded=len(subjects-both))
        for label,g in sets.items():
            for a in g:
                if pairkey(a) not in both: a["decision"]="unpaired"
            sets[label]=sorted([a for a in g if a["decision"]=="use"],key=pairkey)
    elif mode=="paired": meta["blockers"].append("paired design requires two levels")
    used=[a for a in audit if a["decision"]=="use"]
    if group:
        flow=defaultdict(Counter)
        for a in audit:
            level=a["normalized"][group]
            if level is not None: flow[level][a["decision"]]+=1
        meta["flow_by_group"]=dict(flow)
        meta["unassigned_n"]=sum(a["normalized"][group] is None for a in audit)
        if sum(sum(v.values()) for v in flow.values())+meta["unassigned_n"]!=len(rows):
            raise ArithmeticError("group counts")
    if "pair_flow" in meta and len(used)!=2*meta["pair_flow"]["complete"]:
        raise ArithmeticError("unbalanced pairs")
    meta.update(n=len(used),decisions=Counter(x["decision"] for x in audit),group_order=order,
                fields={},analysis_records=[a["record"] for a in used])
    if not used: meta["blockers"].append("no eligible records")
    def vec(g,k): return np.array([a["normalized"][k] for a in g],float)
    for label in order:
        g=sets[label]; meta["fields"][label]={}
        for k in nums:
            d=describe(vec(g,k),alpha);meta["fields"][label][k]=d
            for a in g:
                if not d["fences"][0]<=a["normalized"][k]<=d["fences"][1]: a["flags"].append("IQR:"+k)
    if mode!="describe" and not c.get("design_basis"): meta["blockers"].append("document design_basis")
    if not meta["blockers"]:
        try:
            arr=[vec(sets[g],y) for g in order]
            if c.get("permutation"):
                if len(arr)!=2: raise ValueError("permutation supports two arms")
                from inference import randomization
                meta["sensitivity"]=randomization(*arr,mode=="paired",c["permutation"],c.get("seed",271828))
                meta["sensitivity"]["basis"]=c["exchangeability"]
            if mode=="groups": meta["test"]=compare(arr,order,alpha,c.get("equal_variance",False))
            if mode=="paired":
                meta["pair_records"]=[[a["record"] for a in sets[g]] for g in order]
                meta["test"]=paired(*arr,alpha)
            if mode=="linear":
                meta["test"]=linear(np.column_stack([vec(used,k) for k in xs]),vec(used,y),xs,alpha)
            if mode in ("groups","paired") and c.get("bootstrap",0):
                from uncertainty import bootstrap
                meta["effect_ci"]=bootstrap(arr,alpha,c.get("seed",271828),c["bootstrap"],mode=="paired")
            meta["status"]="computed"
        except (ValueError,ArithmeticError,np.linalg.LinAlgError) as e: meta["blockers"].append(str(e))
    save(out/"audit.json",audit)
    with (out/"eligible.csv").open("w",encoding="utf8",newline="") as f:
        writer=csv.writer(f);writer.writerow(h)
        writer.writerows([a["normalized"][k] for k in h] for a in used)
    save(out/"analysis.json",meta)
    if len(read(out/"eligible.csv",{})[1])!=len(used) or len(rows)!=sum(meta["decisions"].values()):
        raise ArithmeticError("denominator mismatch")
    for p in (plan,Path(__file__),Path(__file__).with_name("inference.py"),Path(__file__).with_name("uncertainty.py"),Path(__file__).with_name("delivery.py"),Path(__file__).with_name("audit_check.py")):
        shutil.copyfile(p,out/("plan.json" if p==plan else p.name))
    save(out/"hashes.json",{p.name:digest(p) for p in out.iterdir()})
    return meta

if __name__=="__main__":
    if sys.argv[1]=="schema":
        print(json.dumps(database(Path(sys.argv[2])),indent=2))
    else:
        plan,out=map(Path,sys.argv[1:])
        if out.exists(): raise FileExistsError("use a fresh output directory")
        out.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=out.parent) as d:
            stage=Path(d)/"run";stage.mkdir()
            result=run(plan,stage);stage.rename(out)
        print(json.dumps({k:result[k] for k in ("case_id","status","n","blockers","warnings")}))
        if result["blockers"]: sys.exit(2)
