"""Offline paired benchmark. Optional argument: path to a prior clean.py."""
import json,sys,time,statistics,tempfile,importlib.util
from pathlib import Path
from decimal import Decimal
import clean

def check(ok,msg):
    if not ok: raise ValueError(msg)

def fixture(root):
    cfg=json.loads(Path(__file__).with_name('example.json').read_bytes())
    cfg['rules']['C']['storage']={'source':'Synthetic export spec §2: UTF-8 read as latin1, explicit unit suffix allowed','misread_as':'latin1','suffix':True}
    cases=[
        ('1500','Âµg/L','1.5'),('2.00 mg/L','','2'),('1000µg/L','µg/L','1'),
        ('0','mg/L','0'),('1.25e3','µg/L','1.25'),('0.500','mg/L','0.5'),
        ('ND','mg/L',None),('-999','mg/L',None),('','mg/L',None),('<0.1','mg/L',None),
        ('5 mg/L','µg/L',None),('10','ppm',None),('-3','mg/L',None),
        ('ND mg/L','mg/L',None),('1?2','mg/L',None)]
    rows=[]
    gold={}
    for i in range(3000):
        value,unit,want=cases[i%len(cases)]
        site=f'S{i:04d}'
        rows.append(dict(site=site,year='2023',metric='C',value=value,unit=unit))
        gold[site]=want
    clean.writecsv(root/'in.csv',list(rows[0]),rows)
    clean.dump(root/'cfg.json',cfg)
    return gold

def score(out,gold):
    rows=clean.readcsv(out/'clean.csv')[1]
    observed={x['site']:x for x in rows}
    check(len(observed)==len(rows) and observed.keys()<=gold.keys(),'unexpected rows')
    good=sum(gold[k] is not None and v['unit']=='mg/L' and Decimal(v['value'])==Decimal(gold[k]) for k,v in observed.items())
    summary=json.loads((out/'summary.json').read_bytes())
    check(summary['retained']==len(rows) and summary['records']==len(gold),'mismatched report')
    return dict(correct=good,wrong=len(rows)-good,missed=sum(v is not None for v in gold.values())-good,
                review_rows=len(clean.readcsv(out/'review.csv')[1]))

def main():
    versions=[clean]
    if len(sys.argv)>1:
        spec=importlib.util.spec_from_file_location('prior',sys.argv[1])
        old=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(old)
        versions.append(old)
    times={m:[] for m in versions}
    hashes={}
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        gold=fixture(root)
        cfg=json.loads((root/'cfg.json').read_bytes())
        del cfg['rules']['C']['storage']
        clean.dump(root/'off.json',cfg)
        disabled=root/'disabled'
        disabled.mkdir()
        clean.run(root/'in.csv',root/'off.json',disabled)
        print("storage disabled",score(disabled,gold))
        for i in range(6):
            for m in versions[::1 if i%2==0 else -1]:
                d=root/(m.VERSION+'-'+str(i))
                d.mkdir()
                start=time.perf_counter()
                m.run(root/'in.csv',root/'cfg.json',d)
                times[m].append(time.perf_counter()-start)
                actual=score(d,gold)
                digest=m.sha(d/'hashes.json')
                check(hashes.setdefault(m,digest)==digest,'nonrepeatable')
                if i==0: print(m.VERSION,actual)
                if m is clean:
                    check(actual['correct']==1200 and actual['wrong']==0,'wrong result')
                    queue=json.loads((d/'triage.json').read_bytes())
                    ids=[v for q in queue for v in q['records']]
                    check(sorted(ids)==[j+1 for j in range(3000) if j%15>=9],'triage mismatch')
                    if i==0: print('unresolved records',len(ids),'investigation entries',len(queue))
        for m in versions:
            print(m.VERSION,'median seconds',round(statistics.median(times[m]),4),'runs',len(times[m]))
if __name__=='__main__': main()
