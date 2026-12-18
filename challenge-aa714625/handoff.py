"""Re-read the actual outputs before delivery. Never generate a guessed result schema."""
from pathlib import Path
from hashlib import sha256
import sys,json
from export_artwork import normalize,inputs
from preflight import read,inspect_file

def stable(x):
    return json.dumps(x,sort_keys=True,allow_nan=False,separators=(',',':'))

def verify(req,script,folder,case=None):
    cfg=normalize(read(req))
    name,_=inputs(cfg)
    art=folder/name
    report=folder/'preflight.json'
    files=[art,report]+([folder/'result.json'] if case else [])
    if any(p.is_symlink() or not p.is_file() or not p.stat().st_size for p in files):
        raise ValueError('missing, linked or empty output')
    r=read(report)
    for k,p in [('requirements',req),('plot',script)]:
        if sha256(p.read_bytes()).hexdigest()!=r['inputs'][k]:
            raise ValueError('changed input: '+k)
    if r.get('all_pass') is not True or not r['checks'] or not r['source_diagnostics']:
        raise ValueError('incomplete or failed report')
    if sha256(art.read_bytes()).hexdigest()!=r['measurements']['sha256']:
        raise ValueError('artwork changed')
    fresh=inspect_file(art,cfg,r['source_diagnostics'])
    for key,val in fresh.items():
        if stable(r[key])!=stable(val):raise ValueError('report differs from re-read: '+key)
    if case:
        spec=read(case)
        result=read(folder/'result.json')
        if not isinstance(result,dict) or 'case_id' not in spec or 'case_id' not in result or stable(result['case_id'])!=stable(spec['case_id']):
            raise ValueError('case_id missing or changed')
        contract=spec.get('output_contract')
        if isinstance(contract,dict) and isinstance(contract.get('required'),list):
            for field in contract['required']:
                if isinstance(field,str) and field not in result:
                    raise ValueError('missing result field: '+field)
    return r['measurements']['sha256']

if __name__=='__main__':
    if len(sys.argv) not in (4,5):sys.exit('handoff.py requirements.json plot.py directory [case.json]')
    print('Re-read OK',verify(*map(Path,sys.argv[1:])))
    print('Still review visual content, source-only metrics and full output_contract manually.')
