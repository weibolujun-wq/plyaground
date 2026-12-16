"""Check intermediate statistical evidence against the original CSV. No files changed."""
import csv,hashlib,json,math,statistics,sys
from pathlib import Path
from itertools import combinations
from collections import Counter
import numpy as np
from inference import sf,critical
from delivery import strict

def check(ok,field):
    if not ok: raise ValueError("inconsistent "+field)

def same(a,b,field):
    check(not isinstance(a,bool) and math.isfinite(a) and math.isclose(a,b,rel_tol=1e-7,abs_tol=1e-10),field)

def test_mean(row,mean,se,df,alpha):
    for k,target in dict(estimate=mean,se=se,df=df,t=mean/se,p=sf((mean/se)**2,1,df)).items():
        same(row[k],target,k)
    w=critical(df,alpha)*se
    same(row["ci"][0],mean-w,"lower");same(row["ci"][1],mean+w,"upper")

def verify(out,source):
    def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
    def load(name): return strict((out/name).read_bytes())
    manifest=load("hashes.json")
    expected={"analysis.json","audit.json","eligible.csv","plan.json","analyse.py","inference.py","uncertainty.py","delivery.py","audit_check.py"}
    check(expected==set(manifest),"manifest")
    for name in expected: check(sha(out/name)==manifest[name],name)
    s=load("analysis.json");plan=load("plan.json");audit=load("audit.json")
    check(sha(source)==s["sha256"] and manifest["plan.json"]==s["plan_sha256"],"source and plan")
    check(s["case_id"]==plan["case_id"],"case_id")
    with source.open(encoding=plan.get("encoding","utf-8-sig"),newline="") as f:
        raw=list(csv.DictReader(f,delimiter=plan.get("delimiter",",")))
    check(len(audit)==s["raw_n"]==len(raw),"input n")
    check(Counter(a["decision"] for a in audit)==s["decisions"],"flow")
    for i,a in enumerate(audit):
        check(a["record"]==i+1 and a["raw"]==raw[i],"source row")
        if a["decision"]=="duplicate":
            check(0<a["parent"]<a["record"] and raw[a["parent"]-1]==raw[i],"duplicate link")
    kept=[a for a in audit if a["decision"]=="use"]
    check([a["record"] for a in kept]==s["analysis_records"] and len(kept)==s["n"],"eligible")
    with (out/"eligible.csv").open(encoding="utf8",newline="") as f: tab=list(csv.DictReader(f))
    check(len(tab)==len(kept),"eligible CSV count")
    y=plan["response"]; g=plan.get("group"); xs=plan.get("predictors",[])
    order=s["group_order"]; alpha=plan.get("alpha",.05)
    def value(a,k):
        text=a["raw"][k].strip()
        check(text and text not in plan.get("missing",{}).get(k,[]),"eligible missing")
        return float(plan.get("aliases",{}).get(k,{}).get(text,text))
    for a,r in zip(kept,tab):
        for k in [y]+xs:
            same(float(r[k]),value(a,k),"eligible cell")
            same(a["normalized"][k],value(a,k),"normalized value")
        for name in set(plan.get("keys",[])+([g] if g else [])):
            v=a["raw"][name].strip()
            expected=plan.get("aliases",{}).get(name,{}).get(v,v)
            check(r[name]==a["normalized"][name]==expected,"group or identity changed")
    arrays=[]
    for label in order:
        part=[a for a in kept if not g or a["normalized"][g]==label]
        arrays.append([value(a,y) for a in part])
        for k in [y]+xs:
            z=[value(a,k) for a in part]; summary=s["fields"][label][k]
            check(summary["n"]==len(z),"group n")
            if z:
                same(summary["mean"],statistics.fmean(z),"mean")
                same(summary["median"],statistics.median(z),"median")
            if len(z)>1: same(summary["sd"],statistics.stdev(z),"sample SD")
    mode=plan["design"]
    if s["status"]!="computed":
        check(bool(s["blockers"]),"partial without explanation")
        return "partial: checked provenance and descriptive counts only"
    check(not s["blockers"],"unexpected blockers")
    if mode=="groups":
        check(order==plan["order"],"group order")
        sizes=list(map(len,arrays))
        means=list(map(statistics.fmean,arrays))
        n=sum(sizes); k=len(order)
        grand=statistics.fmean(x for arr in arrays for x in arr)
        between=sum(i*(x-grand)**2 for i,x in zip(sizes,means))
        within=sum((len(a)-1)*statistics.variance(a) for a in arrays)
        same(s["test"]["descriptive_eta2"],between/(between+within),"eta2")
        if plan.get("equal_variance"):
            df2=n-k
            F=between/(k-1)/(within/df2)
        else:
            weights=[len(a)/statistics.variance(a) for a in arrays]
            total=sum(weights)
            center=sum(w*x for w,x in zip(weights,means))/total
            q=sum((1-w/total)**2/(i-1) for w,i in zip(weights,sizes))
            df2=(k*k-1)/(3*q)
            F=sum(w*(m-center)**2 for w,m in zip(weights,means))/(k-1)/(1+2*(k-2)*q/(k*k-1))
        for key,val in dict(F=F,df1=k-1,df2=df2,p=sf(F,k-1,df2)).items():
            same(s["test"]["omnibus"][key],val,"omnibus "+key)
        pairs=s["test"]["pairs"];comb=list(combinations(range(len(order)),2))
        check(len(comb)==len(pairs),"contrast count")
        for row,(i,j) in zip(pairs,comb):
            check([row["first"],row["second"]]==[order[i],order[j]],"direction")
            a,b=arrays[i],arrays[j];n,m=len(a),len(b)
            u=statistics.variance(a)/n;v=statistics.variance(b)/m
            df=(u+v)**2/(u**2/(n-1)+v**2/(m-1));se=math.sqrt(u+v)
            if plan.get("equal_variance"):
                df=n+m-2
                se=math.sqrt(((n-1)*n*u+(m-1)*m*v)/df*(1/n+1/m))
            test_mean(row,statistics.fmean(a)-statistics.fmean(b),se,df,alpha)
            nu=n+m-2
            d=(statistics.fmean(a)-statistics.fmean(b))/math.sqrt(((n-1)*n*u+(m-1)*m*v)/nu)
            same(row["cohen_d"],d,"Cohen d")
            same(row["hedges_g"],d*math.exp(math.lgamma(nu/2)-math.lgamma((nu-1)/2))/math.sqrt(nu/2),"Hedges g")
            radius=critical(df,alpha/len(comb))*se
            for endpoint,sign in zip(row["simultaneous_bonferroni_ci"],(-1,1)):
                same(endpoint,row["estimate"]+sign*radius,"simultaneous CI")
        high=0
        for i,row in enumerate(sorted(pairs,key=lambda x:x["p"])):
            high=min(1,max(high,(len(pairs)-i)*row["p"]))
            same(row["p_holm"],high,"Holm")
    if mode=="paired":
        check(order==plan["order"],"paired order")
        first,second=s["pair_records"]; d=[]
        check(sorted(first+second)==s["analysis_records"] and len(first)==len(second),"paired IDs")
        for i,j in zip(first,second):
            a,b=audit[i-1],audit[j-1]
            check([a["normalized"][g],b["normalized"][g]]==order,"paired direction")
            check(all(a["normalized"][k]==b["normalized"][k] for k in plan["keys"] if k!=g),"pair identity")
            d.append(value(a,y)-value(b,y))
        test_mean(s["test"]["test"],statistics.fmean(d),statistics.stdev(d)/math.sqrt(len(d)),len(d)-1,alpha)
        same(s["test"]["dz"],statistics.fmean(d)/statistics.stdev(d),"paired effect")
    if mode=="linear":
        X=np.array([[1.]+[value(a,k) for k in xs] for a in kept]);Y=np.array([value(a,y) for a in kept])
        b=np.linalg.lstsq(X,Y,rcond=None)[0]
        check(len(b)==len(s["test"]["terms"]),"terms")
        for t,v in zip(s["test"]["terms"],b):
            for method in ("ols","hc3_t_approx"): same(t[method]["estimate"],v,method)
        same(s["test"]["r2"],1-sum((Y-X@b)**2)/sum((Y-Y.mean())**2),"R2")
    return "checked source, denominators and primary estimates"

if __name__=="__main__": print(verify(*map(Path,sys.argv[1:])))
