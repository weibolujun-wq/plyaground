"""Input adapters. Preserve raw logical record numbers, NULLs and identity."""
import csv, sqlite3, hashlib, json, math
from collections import Counter,defaultdict
from pathlib import Path
from decimal import Decimal,InvalidOperation

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,data):
    p.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False,
                            default=lambda x:x.item())+"\n",encoding="utf8")
def require(ok,reason):
    if not ok: raise ValueError(reason)
def quote(k): return '"'+k.replace('"','""')+'"'
def query(p,table=None):
    db=sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True)
    try:
        db.execute("pragma query_only=on")
        names=[r[0] for r in db.execute("select name from sqlite_master where type='table' order by name")]
        schema={k:db.execute("pragma table_info("+quote(k)+")").fetchall() for k in names}
        if table is None: return schema
        require(table in schema,"unknown table")
        sql="SELECT * FROM "+quote(table)
        cur=db.execute(sql)
        h=[x[0] for x in cur.description]
        return h,[dict(zip(h,r)) for r in cur],dict(schema=schema,sql=sql)
    finally: db.close()

def norm(row,k,c):
    t=row[k]
    if t is None: return None
    s=str(t).strip()
    if s=="" or s in c.get("missing",{}).get(k,[]): return None
    return c.get("aliases",{}).get(k,{}).get(s,s)

def read(plan):
    c=json.loads(plan.read_bytes()); path=plan.parent/c["file"]
    info=dict(case_id=c["case_id"],source=c["source"],sha256=sha(path),plan_sha256=sha(plan),warnings=[])
    if c.get("table"):
        h,rows,info["sqlite"]=query(path,c["table"])
    else:
        with path.open(encoding=c.get("encoding","utf-8-sig"),newline="") as f:
            rd=csv.reader(f,delimiter=c.get("delimiter",","),strict=True)
            h=next(rd,[]);rows=[]
            for i,r in enumerate(rd,1):
                require(len(r)==len(h),f"width at record {i}")
                rows.append(dict(zip(h,r)))
    require(h and all(h) and len(set(h))==len(h),"ambiguous header")
    require(rows,"empty table")
    fields=c["fields"]; group=c.get("group"); keys=c.get("keys",[])
    require(isinstance(fields,list) and isinstance(keys,list) and len(keys)==len(set(keys))
            and not set(fields)&set(keys),"separate identity and measurements")
    require(all(str(c.get("units",{}).get(k) or "").strip() for k in fields),"confirm units")
    for key in ("aliases","bounds","missing"):
        require(set(c.get(key,{}))<=set(h),"unknown mapping")
    for codes in c.get("missing",{}).values():
        require(isinstance(codes,list) and all(isinstance(x,str) for x in codes),"missing tokens")
    for k,(lo,hi) in c.get("bounds",{}).items():
        require(k in fields and (lo is None or hi is None or lo<=hi),"invalid bounds")
    require(c["kind"] in ("scatter","interval","heatmap"),"unknown figure")
    require((len(fields)==2 if c["kind"]=="scatter" else len(fields)==1 if c["kind"]=="interval" else len(fields)>=2),"wrong number of fields")
    require(set(fields+keys+([group] if group else []))<=set(h),"missing column")
    require(len(set(fields))==len(fields) and group not in fields,"roles")
    require(group or c["kind"]!="interval","group required")
    require(not group or c["kind"]!="heatmap","filter by group before correlation")
    if c.get("mirror"):
        db=plan.parent/c["mirror"]
        cols,other,info["comparison"]=query(db,c["mirror_table"])
        mapping=c["mapping"]
        require(set(fields+keys+([group] if group else []))<=set(mapping)<=set(h)
                and len(set(mapping.values()))==len(mapping) and set(mapping.values())<=set(cols),"mapping")
        def signature(r):
            key=[]
            for k in mapping:
                v=norm(r,k,c)
                if v is not None and k in fields:
                    try:
                        d=Decimal(v)
                        if d.is_finite(): v=d
                    except InvalidOperation: pass
                key.append(v)
            return tuple(key)
        a=Counter(signature(r) for r in rows)
        b=Counter(signature({k:r[v] for k,v in mapping.items()}) for r in other)
        require(a==b,f"source mismatch: {sum((a-b).values())} input-only, {sum((b-a).values())} database-only")
        info.update(matched=len(rows),mirror_sha256=sha(db),mapping=mapping)
    info.update(columns=h,raw_n=len(rows),missing={k:sum(norm(r,k,c) is None for r in rows) for k in h})
    counts=Counter(tuple(r.values()) for r in rows)
    info["identical_excess"]=sum(n-1 for n in counts.values())
    audit=[]; seen={}
    for i,r in enumerate(rows,1):
        a=dict(record=i,raw=r,group=norm(r,group,c) if group else "All",values={},issues=[],flags=[],action="plot")
        audit.append(a)
        if not a["group"]: a["issues"].append("missing group")
        for k in fields:
            s=norm(r,k,c)
            if s is None: a["issues"].append("missing "+k);continue
            try:
                v=float(s)
                if not math.isfinite(v): raise ValueError()
                a["values"][k]=v
                lo,hi=c.get("bounds",{}).get(k,[None,None])
                if (lo is not None and v<lo) or (hi is not None and v>hi): a["issues"].append("range "+k)
            except ValueError: a["issues"].append("invalid "+k)
        if a["issues"]: a["action"]="incomplete"
        if counts[tuple(r.values())]>1: a["flags"].append("identical")
        if keys:
            key=tuple(norm(r,k,c) for k in keys)
            if None in key: a["action"]="missing identity"
            elif key in seen:
                parent=seen[key]
                require(parent["raw"]==r,f"identity conflict at records {parent['record']} and {i}")
                a.update(action="duplicate",parent=parent["record"])
            else: seen[key]=a
    used=[a for a in audit if a["action"]=="plot"]
    require(used,"no eligible observations")
    groups=list(dict.fromkeys(a["group"] for a in used))
    order=c.get("order",groups)
    require(len(order)==len(set(order)) and set(groups)==set(order),"group coverage")
    if info["identical_excess"] and not keys: info["warnings"].append("no key; identical records retained")
    info.update(actions=Counter(a["action"] for a in audit),n=len(used),order=order)
    return c,info,audit,used

if __name__=="__main__":
    import sys
    print(json.dumps(query(Path(sys.argv[1])),indent=2))
