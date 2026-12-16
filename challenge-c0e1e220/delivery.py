"""Offline preflight for a real case and its deliverable directory."""
import json, math, sys
from pathlib import Path

def require(ok,what):
    if not ok: raise ValueError(what)

def strict(text):
    def unique(pairs):
        require(len(pairs)==len(dict(pairs)),"duplicate JSON key")
        return dict(pairs)
    def finite(s):
        f=float(s)
        require(math.isfinite(f),"nonfinite JSON number")
        return f
    return json.loads(text,object_pairs_hook=unique,parse_float=finite,parse_constant=finite)

def validate(case,doc,root,files):
    require(isinstance(doc,dict) and case.get("case_id") is not None and
            type(doc.get("case_id")) is type(case["case_id"]) and doc["case_id"]==case["case_id"],"case_id")
    warnings=set()
    def walk(schema,v,path):
        if not isinstance(schema,dict):
            warnings.add(path+": review prose or unsupported constraints")
            return
        for k in set(schema)-{"properties","required","type","enum","items","minItems","maxItems","title","description","const","additionalProperties","minimum","maximum","minLength","maxLength"}:
            warnings.add(path+": manual review "+k)
        if "type" in schema:
            names=schema["type"]
            allowed=names if isinstance(names,list) else [names]
            kinds={int:["number","integer"],float:["number"],bool:["boolean"],str:["string"],
                   dict:["object"],list:["array"],type(None):["null"]}
            require(set(allowed).intersection(kinds[type(v)]),path+" wrong type")
        for key,choices in [("enum",schema.get("enum",[])),("const",[schema.get("const")])]:
            if key in schema: require(any(type(x) is type(v) and x==v for x in choices),path+" "+key)
        if type(v) in (float,int):
            require(schema.get("minimum",-math.inf)<=v<=schema.get("maximum",math.inf),path+" bounds")
        if isinstance(v,str):
            require(schema.get("minLength",0)<=len(v)<=schema.get("maxLength",math.inf),path+" string length")
        if isinstance(v,dict):
            extra=schema.get("additionalProperties",True)
            for k in set(v)-set(schema.get("properties",{})):
                require(extra is not False,path+" unexpected "+k)
                if isinstance(extra,dict): walk(extra,v[k],path+"."+k)
            for name in schema.get("required",[]): require(name in v,path+" missing "+name)
            for k,sub in schema.get("properties",{}).items():
                if k in v: walk(sub,v[k],path+"."+k)
        if isinstance(v,list):
            require(schema.get("minItems",0)<=len(v)<=schema.get("maxItems",len(v)),path+" length")
            if "items" in schema:
                for i,x in enumerate(v): walk(schema["items"],x,path+"["+str(i)+"]")
    spec=case.get("output_contract")
    if isinstance(spec,list) and spec and all(isinstance(k,str) for k in spec):
        spec={"required":spec}
    if isinstance(spec,dict) and any(k in spec for k in ("required","properties","type")):
        walk(spec,doc,"$")
    else: warnings.add("Map original output_contract manually and check every field")
    root=root.resolve()
    if not files: warnings.add("No artifact paths supplied; check required files manually")
    for name in files:
        p=root/name
        require(not Path(name).is_absolute() and p.resolve().is_relative_to(root)
                and p.is_file() and not p.is_symlink() and p.stat().st_size>0,"missing or unsafe artifact "+name)
    return sorted(warnings)

if __name__=="__main__":
    case,folder=map(Path,sys.argv[1:3])
    warnings=validate(strict(case.read_bytes()),strict((folder/"result.json").read_bytes()),folder,sys.argv[3:])
    print(json.dumps({"structural_checks":"passed","manual_review":warnings},ensure_ascii=True))
