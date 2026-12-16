"""Run a new plan, audit it, and optionally assemble a case-specific draft."""
import argparse, json, shutil, tempfile
from pathlib import Path
from analyse import run, save, digest
from audit_check import verify
from delivery import strict, validate

def read(p):
    return strict(p.read_bytes())

def resolve(template, context):
    """Replace {"$from": ["analysis","test","pairs",0,"estimate"]} retaining types."""
    if isinstance(template,list):
        return [resolve(x,context) for x in template]
    if not isinstance(template,dict):
        return template
    if "$from" in template:
        keys=template["$from"]
        if set(template)!={"$from"} or not isinstance(keys,list) or not keys:
            raise ValueError("invalid $from path")
        v=context
        for key in keys:
            if isinstance(v,list) and type(key) is int and 0<=key<len(v):
                v=v[key]
            elif isinstance(v,dict) and isinstance(key,str) and key in v:
                v=v[key]
            else:
                raise ValueError("missing reference "+repr(keys))
        return v
    return {k:resolve(v,context) for k,v in template.items()}

def fmt(x):
    return "unavailable" if x is None else format(x,".6g")

def interval(t):
    return f"{100*t['level']:g}% CI [{fmt(t['ci'][0])}, {fmt(t['ci'][1])}]"

def prob(x):
    return "below numeric resolution" if x==0 else fmt(x)

def summary(s,c):
    y=c["response"]
    unit=c["units"].get(y) or "unit unconfirmed"
    lines=[f"# {s['case_id']} | {y} ({unit})",f"Source: {s['source']}",
           f"Rows retained: {s['n']} / {s['raw_n']}. Decisions: {dict(s['decisions'])}.",
           "Status: "+s["status"]+". Evidence: analysis.json, audit.json and eligible.csv."]
    lines.extend("Review: "+x for x in s["warnings"]+s["blockers"])
    for label in s["group_order"]:
        d=s["fields"][label][y]
        if d["n"]:
            lines.append(f"{label}: n={d['n']}, mean={fmt(d['mean'])}, SD={fmt(d['sd'])}, median={fmt(d['median'])}, IQR={fmt(d['iqr'])} {unit}.")
    if s["status"]!="computed":
        return lines+["Inference withheld. Resolve the listed issues and rerun."]
    t=s.get("test",{})
    if c["design"]=="groups":
        f=t["omnibus"]
        lines.append(f"{t['method']} F({fmt(f['df1'])}, {fmt(f['df2'])})={fmt(f['F'])}, p={prob(f['p'])}, descriptive eta²={fmt(t['descriptive_eta2'])}.")
        for row in t["pairs"]:
            sig=row["p_holm"]<s["alpha"]
            direction="higher" if row["estimate"]>0 else "lower" if row["estimate"]<0 else "equal"
            decision="Evidence of a difference after Holm adjustment." if sig else "Insufficient evidence after Holm adjustment. Equivalence is untested."
            lines.append(f"{row['first']} minus {row['second']}: {fmt(row['estimate'])} {unit} (first sample mean {direction}), marginal {interval(row)}, t({fmt(row['df'])})={fmt(row['t'])}, p={prob(row['p'])}, Holm p={prob(row['p_holm'])}, Hedges g={fmt(row['hedges_g'])}. {decision}")
    if c["design"]=="paired":
        r=t["test"]
        a,b=s["group_order"]
        lines.append(f"{a} minus {b}, {t['n_pairs']} complete pairs: {fmt(r['estimate'])} {unit}, {interval(r)}, t({fmt(r['df'])})={fmt(r['t'])}, p={prob(r['p'])}, dz={fmt(t['dz'])}.")
    if c["design"]=="linear":
        lines.append(f"OLS R²={fmt(t['r2'])}, adjusted R²={fmt(t['adjusted_r2'])}. Slopes are conditional associations.")
        for term in t["terms"]:
            r=term["hc3_t_approx"]
            label=term["term"]
            scale=unit if label=="intercept" else unit+" per "+c["units"][label]
            lines.append(f"{label}: {fmt(r['estimate'])} {scale}, HC3 approximate {interval(r)}, p={prob(r['p'])}.")
    lines.append("Check design, missingness and diagnostics before interpreting. No practical threshold or causal claim is assumed.")
    return lines

def workflow(plan,out,case=None,template=None):
    if out.exists(): raise FileExistsError("choose a fresh working directory")
    if template and not case: raise ValueError("provide the original case with the mapping")
    c=read(plan)
    spec=read(case) if case else {}
    if case and (type(spec.get("case_id"))!=type(c["case_id"]) or spec["case_id"]!=c["case_id"]):
        raise ValueError("case_id mismatch")
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage=Path(tmp)/"evidence"
        stage.mkdir()
        run(plan,stage)
        audit=verify(stage,plan.parent/c["csv"])
        s=read(stage/"analysis.json")
        lines=summary(s,c)
        (stage/"summary.md").write_text("\n\n".join(lines)+"\n",encoding="utf8")
        shutil.copyfile(__file__,stage/"workflow.py")
        receipt=dict(case_id=s["case_id"],status=s["status"],audit=audit,
            summary_sha256=digest(stage/"summary.md"),manifest_sha256=digest(stage/"hashes.json"),
            result_written=False,manual_review=["Read case contract and complete required deliverables."])
        if case: receipt["case_sha256"]=digest(case)
        if template and s["status"]=="computed":
            try:
                receipt["mapping_sha256"]=digest(template)
                doc=resolve(read(template),{"analysis":s,"case_id":s["case_id"],"summary":lines,"audit":audit})
                receipt["manual_review"]=validate(spec,doc,stage,["summary.md","analysis.json","eligible.csv"])
                save(stage/"result.json",doc)
                receipt.update(result_written=True,result_sha256=digest(stage/"result.json"))
            except (ValueError,TypeError,OSError,KeyError) as e:
                receipt.update(status="partial",mapping_error=str(e))
        save(stage/"review.json",receipt)
        stage.rename(out)
    return receipt

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("plan",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--case",type=Path)
    p.add_argument("--template",type=Path)
    r=workflow(**vars(p.parse_args()))
    print(json.dumps(r,ensure_ascii=True))
    sys_exit=0 if r["status"]=="computed" else 2
    raise SystemExit(sys_exit)
