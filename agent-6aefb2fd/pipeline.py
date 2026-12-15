"""One countable cohort for import, cleaning, statistics, figures and report."""
import csv,json,hashlib,platform,shutil,sys,tempfile,time,sqlite3,os
from pathlib import Path
import numpy as np
import PIL
import analyse,audit_check,render,verify
from source import sha,save,require,query
from delivery import strict

VERSION="1.0.0"
ROOT=Path(__file__).resolve().parent
def load(p):return strict(p.read_bytes())
def signature(x):return hashlib.sha256(json.dumps(x,sort_keys=True,allow_nan=False).encode()).hexdigest()
def inventory(p):
    return {f.relative_to(p).as_posix():sha(f) for f in sorted(p.rglob("*")) if f.is_file()}
def stage(root,name,key,work,log):
    out=root/name/signature(key)
    out.parent.mkdir(exist_ok=True)
    t=time.monotonic()
    reused=out.exists()
    if reused:
        try:
            receipt=load(out/"receipt.json")
            actual=inventory(out);actual.pop("receipt.json")
            require(receipt["files"]==actual and signature(receipt["inputs"])==out.name,"checkpoint digest")
        except (OSError,ValueError,KeyError,TypeError):
            out.rename(out.with_name("invalid-"+str(time.time_ns())))
            reused=False
    if not reused:
        with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
            p=Path(tmp)/"data";p.mkdir()
            work(p)
            save(p/"receipt.json",dict(inputs=key,files=inventory(p)))
            p.rename(out)
    log.append(dict(stage=name,checkpoint=out.name,reused=reused,seconds=round(time.monotonic()-t,4)))
    return out

def ingest(base,c,p):
    if "csv" in c:
        src=base/c["csv"]
        h,rows=analyse.read(src,c)
        meta=dict(source=str(c["csv"]),hash=sha(src))
        shutil.copyfile(src,p/"original.bin")
    else:
        src=base/c["db"]
        h,rows,meta=query(src,c["table"])
        meta.update(source=c["db"],hash=sha(src))
        if any(isinstance(v,bytes) for row in rows for v in row.values()):
            raise ValueError("binary column: project explicit fields first")
    require(h and rows,"empty source")
    save(p/"schema.json",dict(meta,columns=h,records=len(rows)))
    with (p/"source.csv").open("w",encoding="utf8",newline="") as f:
        w=csv.DictWriter(f,h);w.writeheader();w.writerows(rows)

def compute(src,c,base,p):
    plan=dict(c,csv=str((src/"source.csv").resolve()),encoding="utf-8-sig",delimiter=",")
    if "db" in c and "csv" not in c: plan.pop("db")
    elif "db" in c: plan["db"]=str((base/c["db"]).resolve())
    save(p/"config.json",plan)
    d=p/"stats";d.mkdir()
    analyse.run(p/"config.json",d)
    audit_check.verify(d,src/"source.csv")
    s=load(d/"analysis.json")
    if s["blockers"]:
        text=["# Partial: descriptive review only",*s["blockers"],"Do not interpret these as validated comparisons."]
        for name,values in s["fields"].items():
            for key,r in values.items():
                text.append(f"{name} / {key}: n={r['n']}, mean={fmt(r.get('mean'))}, SD={fmt(r.get('sd'))}")
        (d/"descriptive.md").write_text("\n\n".join(text),encoding="utf8")

def figure_plan(c,s,stats):
    mode=c["design"];opts=c.get("plot",{})
    y=c["response"];group=c.get("group")
    if mode=="linear":
        fields=[c["predictors"][0],y];kind="scatter"
    elif group: fields=[y];kind="interval"
    elif c.get("predictors"):fields=[y]+c["predictors"];kind="heatmap"
    else:fields=[y];kind="interval";group="__cohort"
    if mode=="paired":
        indices={rec:i for i,rec in enumerate(s["analysis_records"],1)}
        opts=dict(opts,pairs=[[indices[a],indices[b]] for a,b in zip(*s["pair_records"])])
    return dict(case_id=c["case_id"],title=c.get("title",y),source=c["source"],
        file=str((stats/"eligible.csv").resolve()),units=c["units"],order=s["group_order"],
        group=group,kind=kind,fields=fields,**opts)

def chart(plan,p):
    if plan["group"]=="__cohort":
        source=Path(plan["file"])
        h,rows=analyse.read(source,{})
        require("__cohort" not in h,"reserved column")
        with (p/"all.csv").open("w",encoding="utf8",newline="") as f:
            w=csv.DictWriter(f,h+["__cohort"]);w.writeheader()
            for row in rows:w.writerow(dict(row,__cohort="all"))
        plan=dict(plan,file="all.csv")
    save(p/"plot.json",plan)
    render.render(p/"plot.json",p/"figure")
    verify.verify(p/"plot.json",p/"figure")

def fmt(x):
    return "NA" if x is None else f"{x:.6g}"

def narrate(c,s):
    y=c["response"];unit=c["units"][y]
    lines=["# "+c.get("title",y),"",f"Case {c['case_id']} | {c['source']}",
           f"Records: {s['raw_n']} input; {s['n']} eligible. "+json.dumps(s["decisions"],ensure_ascii=False),
           "","![Figure](figure.png)","",f"## {y} ({unit})","",
           "|Group|n|Mean|Sample SD|Median|Q1|Q3|","|---|---:|---:|---:|---:|---:|---:|"]
    for name in s["group_order"]:
        r=s["fields"][name][y]
        lines.append("|"+name+"|"+"|".join(fmt(r[k]) for k in ["n","mean","sd","median","q1","q3"])+"|")
    lines+=["","## Estimates",c.get("design_basis","Descriptive only")]
    t=s.get("test",{});mode=c["design"]
    def estimate(r):
        return f"{fmt(r['estimate'])}, {100*r['level']:.4g}% CI [{fmt(r['ci'][0])}, {fmt(r['ci'][1])}], t({fmt(r['df'])})={fmt(r['t'])}, p={fmt(r['p'])}"
    if mode=="groups":
        o=t["omnibus"]
        lines+=[f"{t['method']}: F({fmt(o['df1'])}, {fmt(o['df2'])})={fmt(o['F'])}, p={fmt(o['p'])}. Descriptive eta squared={fmt(t['descriptive_eta2'])}."]
        for r in t["pairs"]:
            lines+=["",f"{r['first']} minus {r['second']} ({unit}): "+estimate(r)+
                    f", Holm p={fmt(r['p_holm'])}, Hedges g={fmt(r['hedges_g'])}."]
            direction="higher" if r["estimate"]>0 else "lower" if r["estimate"]<0 else "equal"
            finding=("meets" if r["p_holm"]<s["alpha"] else "does not meet")
            lines.append(f"First sample mean relative to second: {direction}. This contrast {finding} the Holm threshold at alpha={s['alpha']}.")
        lines.append("Intervals are marginal. Holm adjusts tests over the displayed contrasts. A non-rejection does not establish equivalence.")
    if mode=="paired":
        a,b=s["group_order"]
        lines+=[f"{t['n_pairs']} pairs, {a} minus {b} ({unit}): "+estimate(t["test"])+f", dz={fmt(t['dz'])}. Lines join paired observations. See pairs.csv."]
    if mode=="linear":
        lines+=[f"OLS R²={fmt(t['r2'])}, adjusted R²={fmt(t['adjusted_r2'])}. Conditional slopes, approximate HC3 t intervals."]
        lines+=["The scatter shows an unadjusted projection on the first predictor. Slopes condition on the other predictors."]
        for i,term in enumerate(t["terms"]):
            key=term["term"]
            scale=unit if not i else unit+"/"+c["units"][key]
            extra="" if not i else ", VIF="+fmt(t["vif"][i-1])
            lines+=["",key+" ("+scale+"): "+estimate(term["hc3_t_approx"])+extra]
        lines.append("Influence flags for review, source rows: "+str([i for i,x in zip(s["analysis_records"],t["influence"]) if x["review"]]))
    lines+=["","## Limits","Exclusions can change the target population. Intervals do not describe individual ranges. No causal interpretation.",
            *s["warnings"],"","Source rows: lineage.csv. Full precision: analysis.json. Decisions: audit.json."]
    lines.extend(["","## Quality checks","Missing cells before selection: "+json.dumps(s["missing_by_field"],ensure_ascii=False),
                  "IQR flags are retained. See audit.json for record-level decisions.",
                  "Database comparison: "+("matched" if "database" in s else "not run"),
                  "Practical importance requires a domain threshold."])
    return "\n".join(lines)+"\n"

def crosscheck(c,s,f,audit):
    require(s["case_id"]==f["case_id"]==c["case_id"],"case identity")
    require(s["n"]==f["n"]==len(s["analysis_records"])==len(set(s["analysis_records"])),"sample linkage")
    require(s["raw_n"]==sum(s["decisions"].values()),"cohort accounting")
    rows=[a for a in audit if a["decision"]=="use"]
    require([a["record"] for a in rows]==s["analysis_records"],"row order")
    g=f["geometry"]
    if "layers" in g:
        require([layer["label"] for layer in g["layers"]]==s["group_order"],"group order")
        for layer in g["layers"]:
            name=layer["label"]
            idx=[i for i,r in enumerate(rows,1) if not c.get("group") or r["normalized"][c["group"]]==name]
            require(layer["records"]==idx,"group membership")
            col=c["response"]
            require(layer["y"]==[rows[i-1]["normalized"][col] for i in idx],"point values")
            if "mean" in layer:
                require(layer["mean"]==s["fields"][name][col]["mean"],"mean differs")
            else:
                require(layer["x"]==[rows[i-1]["normalized"][c["predictors"][0]] for i in idx],"x values")
    else: require(g["records"]==list(range(1,len(rows)+1)),"heatmap rows")
    return dict(linked_n=f["n"],input_n=s["raw_n"],case_id=c["case_id"])

def publish(c,src,stats,fig,out):
    s=load(stats/"analysis.json");f=load(fig/"evidence.json")
    require(s["n"]==f["n"],"figure denominator")
    for folder,names in [(src,["schema.json","source.csv"]),(stats,["eligible.csv","analysis.json","audit.json"]),
                         (fig,["figure.png","figure.svg","caption.txt","evidence.json","gray.png","preview.png"])]:
        for n in names:shutil.copyfile(folder/n,out/n)
    with (out/"lineage.csv").open("w",encoding="utf8",newline="") as stream:
        w=csv.writer(stream);w.writerow(["plot_record","source_record"])
        w.writerows(enumerate(s["analysis_records"],1))
    if c["design"]=="paired":
        with (out/"pairs.csv").open("w",encoding="utf8",newline="") as pairs:
            writer=csv.writer(pairs);writer.writerow(["first_source_record","second_source_record","difference"])
            audit=load(stats/"audit.json")
            for i,j in zip(*s["pair_records"]):
                writer.writerow([i,j,audit[i-1]["normalized"][c["response"]]-audit[j-1]["normalized"][c["response"]]])
    (out/"report.md").write_text(narrate(c,s)+"\n"+(fig/"caption.txt").read_text(encoding="utf8"),encoding="utf8")
    save(out/"recipe.json",c)
    replay={k:v for k,v in c.items() if k not in ("table","map","db")}
    replay.update(csv="source.csv",delimiter=",",encoding="utf-8-sig")
    save(out/"replay.json",replay)
    (out/"code").mkdir()
    for script in ROOT.glob("*.py"):
        if not script.name.startswith("test_"): shutil.copyfile(script,out/"code"/script.name)
    (out/"REPLAY.md").write_text("Run python3 -B code/pipeline.py replay.json rerun from this folder. "
        "This replays the canonical snapshot. Use recipe.json and original sources to repeat database reconciliation. "
        "Keep the same fonts and dependencies. If a database was used, its checks are omitted from the snapshot replay.",
        encoding="utf8")
    save(out/"summary.json",dict(case_id=c["case_id"],status="computed",source=c["source"],
        uncertainty=s["warnings"],records=s["raw_n"],eligible=s["n"],results=s.get("test",s["fields"]),
        changes=s["decisions"],files=inventory(out)))

def execute(plan,root):
    base=plan.resolve().parent;root=root.resolve();root.mkdir(exist_ok=True,parents=True)
    log=[];state=dict(status="partial",stage="plan",log=log,version=VERSION)
    try:
        c=load(plan);state["case_id"]=c["case_id"]
        allowed={"font","font_pt","width_mm","height_mm","dpi","labels","xscale","yscale","error","seed","independence"}
        require(set(c.get("plot",{}))<=allowed,"plot must not change the cohort or field bindings")
        require(not set(c.get("keys",[]))&set([c["response"]]+c.get("predictors",[])),"invalid identity")
        require("csv" in c or ("db" in c and "table" in c),"provide a source")
        require(not ("csv" in c and "db" in c) or ("map" in c and "table" in c),"supply database mapping")
        env=dict(python=platform.python_version(),numpy=np.__version__,pillow=PIL.__version__,sqlite=sqlite3.sqlite_version)
        code={p.name:sha(p) for p in ROOT.glob("*.py")}
        state.update(environment=env,code=code)
        def step(name,key,work):
            state["stage"]=name
            return stage(root,name,[key,env,code],work,log)
        def fingerprints():
            files={k:sha(base/c[k]) for k in ("csv","db") if k in c}
            if "db" in c:
                wal=Path(str(base/c["db"])+"-wal")
                if wal.exists() and wal.stat().st_size: files["wal"]=sha(wal)
            return files
        files=fingerprints()
        state["inputs"]=files
        src=step("import",[files,{k:c.get(k) for k in ("csv","db","table","delimiter","encoding")}],lambda p:ingest(base,c,p))
        recipe={k:v for k,v in c.items() if k not in ("title","plot")}
        stats=step("analysis",[src.name,recipe],lambda p:compute(src,recipe,base,p))/"stats"
        s=load(stats/"analysis.json")
        require(files==fingerprints(),"source changed during run; use a stable snapshot and retry")
        if s["status"]!="computed":
            state["partial_dir"]=str(stats.relative_to(root))
            raise ValueError(str(s["blockers"]))
        opt=figure_plan(c,s,stats)
        fig=step("plot",[sha(stats/"eligible.csv"),opt],lambda p:chart(opt,p))/"figure"
        state["checks"]=crosscheck(c,s,load(fig/"evidence.json"),load(stats/"audit.json"))
        result=step("report",[c,stats.parent.name,fig.parent.name],lambda p:publish(c,src,stats,fig,p))
        state.update(status="computed",deliverables=str(result.relative_to(root)))
        return result
    except Exception as e:
        state.update(error=type(e).__name__+": "+str(e))
        raise
    finally:
        tmp=root/"run.tmp";save(tmp,state);os.replace(tmp,root/"run.json")
def recheck(plan,root):
    root=root.resolve()
    state=load(root/"run.json")
    require(state["status"]=="computed","incomplete run")
    old=(root/state["deliverables"]).resolve()
    require(old.is_relative_to(root),"outside run")
    def stable(path,skip):
        o=load(path)
        return {k:v for k,v in o.items() if k not in skip}
    with tempfile.TemporaryDirectory(dir=root.parent) as t:
        fresh=execute(plan,Path(t))
        skip={"analysis.json","summary.json","receipt.json","evidence.json"}
        def assets(folder):return {k:v for k,v in inventory(folder).items() if k not in skip}
        require(assets(fresh)==assets(old),"files differ from independent replay")
        for name,omit in (("analysis.json",{"plan_sha256"}),("evidence.json",{"plan_sha256"}),("summary.json",{"files"})):
            require(stable(fresh/name,omit)==stable(old/name,omit),"result differs: "+name)
        require(load(old/"summary.json")["files"]=={k:v for k,v in inventory(old).items() if k not in ("summary.json","receipt.json")},"manifest mismatch")
    return "PASS: uncached recomputation, source rows, estimates, report and figures"

if __name__=="__main__":
    if sys.argv[1]=="verify": print(recheck(*map(Path,sys.argv[2:])))
    else: print(execute(*map(Path,sys.argv[1:])))
