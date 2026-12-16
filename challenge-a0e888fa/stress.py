import json, tempfile, sys, shutil
from pathlib import Path
import clean as m
from copy import deepcopy
root=Path(__file__).resolve().parent
cfg=json.loads((root/'example.json').read_bytes())
def reject(fn):
    try: fn()
    except ValueError: return
    raise AssertionError('accepted invalid data')
def test(i,p):
    c=deepcopy(cfg)
    src=p/'wide.csv'
    src.write_text('site,year,low,point,high\nA,2020,1,2â€¯000,3\nB,2021,1,4,3\nC,2022,0,ND,\n',encoding='utf8')
    c['rules']={k:deepcopy(c['rules']['C']) for k in ['low','point','high']}
    c['wide']={k:{'metric':k,'unit':'mg/L'} for k in c['rules']}
    c['repairs']=[dict(row=1,column='point',old='2â€¯000',new='2.000',source='synthetic transcript A, point cell')]
    c['chains']=[['low','point','high']]
    def run():
        m.dump(p/'cfg.json',c)
        out=p/'out'
        out.mkdir()
        m.run(src,p/'cfg.json',out)
        return out
    if i<=5:
        src=root/'example.csv'
        c=deepcopy(cfg)
        if i==1:
            c['rules']['C']['units']['mg/L']=['100','0']
            return reject(run)
        if i==2:
            c['rules']['C']['codes']['0']='missing'
            return reject(run)
        out=run()
        target=out/('summary.json' if i==3 else 'review.csv' if i==4 else 'clean.csv')
        if i==3:
            s=json.loads(target.read_bytes())
            s['duplicate_groups']=77
            m.dump(target,s)
        else:
            h,rows=m.readcsv(target)
            if i==4: rows[0]['reason']='wrong'
            else:
                # change a non-key field by adding a forged audit edit
                target=out/'audit.jsonl'
                a=[json.loads(t) for t in target.read_text(encoding='utf8').splitlines()]
                a[0]['changes']['site']='fake'
                target.write_text('\n'.join(map(json.dumps,a)),encoding='utf8')
            if i==4: m.writecsv(target,h,rows)
        hashes=json.loads((out/'hashes.json').read_bytes())
        hashes[target.name]=m.sha(target)
        m.dump(out/'hashes.json',hashes)
        return reject(lambda:m.verify(out))
    if i==6:
        c.pop('repairs')
        out=run()
        assert json.loads((out/'summary.json').read_bytes())['records']==9
    if i==7:
        out=run()
        a=json.loads((out/'audit.jsonl').read_text(encoding='utf8').splitlines()[1])
        assert a['candidate']=='2.000' and a['cell']['original']=='2â€¯000'
    if i==8:
        run()
        (p/'out').rename(p/'valid')
        c['repairs'][0]['old']='different'
        return reject(run)
    if i==9:
        out=run()
        assert len(m.readcsv(out/'clean.csv')[1])==4
    if i==10:
        out=run()
        q=json.loads((out/'quality.json').read_bytes())
        assert q['point']['withheld']==2 and q['point']['repairs']==1 and q['high']['blank']==1
        assert len(m.readcsv(out/'all_cells.csv')[1])==9
        m.verify(out)
if __name__=='__main__':
    for i in range(1,int(sys.argv[1] if len(sys.argv)>1 else 10)+1):
        with tempfile.TemporaryDirectory() as tmp: test(i,Path(tmp))
        print('passed',i)
