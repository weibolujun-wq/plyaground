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
        for k in set(schema)-{"properties","required","type","enum","items","minItems","maxItems","title","description","const"}:
            warnings.add(path+": manual review "+k)
        if "type" in schema:
            names=schema["type"]
            allowed=names if isinstance(names,list) else [names]
            kinds={int:["number","integer"],float:["number"],bool:["boolean"],str:["string"],
                   dict:["object"],list:["array"],type(None):["null"]}
            require(set(allowed).intersection(kinds[type(v)]),path+" wrong type")
        for key,choices in [("enum",schema.get("enum",[])),("const",[schema.get("const")])]:
            if key in schema: require(any(type(x) is type(v) and x==v for x in choices),path+" "+key)
        if isinstance(v,dict):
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
    elif isinstance(spec,dict) and spec and all(isinstance(v,dict) and v.get('type')=='path' for v in spec.values()):
        files=list(files)
        for k,rule in spec.items():
            if not rule.get('required') and k not in doc: continue
            require(k in doc and isinstance(doc[k],str) and doc[k]==rule['value'],'wrong path for '+k)
            files.append(doc[k])
            if doc[k].endswith('.json'):
                path=root/doc[k]
                require(not path.is_symlink() and path.resolve().is_relative_to(root.resolve()),'unsafe JSON path')
                require(strict(path.read_bytes()),'empty JSON')
        if 'figure' in doc and doc['figure'].endswith('.png'):
            from PIL import Image
            img=root/doc['figure']
            require(not img.is_symlink() and img.resolve().is_relative_to(root.resolve()),'unsafe image path')
            with Image.open(img) as im:
                require(im.format=='PNG','expected PNG')
                im.load()
            if 'labels_check' in spec:
                import hashlib
                evidence=strict((root/doc['labels_check']).read_bytes())
                if isinstance(evidence,dict) and 'outside_changed_pixels' in evidence:
                    require(evidence.get('figure')==hashlib.sha256(img.read_bytes()).hexdigest(),'image digest mismatch')
                    require(evidence['outside_changed_pixels']==0,'outside changes')
                    if evidence.get('visual_check')!='passed' or any(x.get('visual_check')!='passed' for x in evidence.get('checks',[])):
                        warnings.add('visual label review pending')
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
