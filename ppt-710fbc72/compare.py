"""One controlled ablation on the same plan, target, file inputs and fit checks."""
from pathlib import Path
import copy,sys
from adapt import choose
from package_io import Deck
from sources import read,save

def measure(src):
    c=read(src)
    d=Deck(src.parent/c['base'])
    result=[]
    for i,s in enumerate(c['slides'],1):
        row={'slide':i}
        s.setdefault('cover',i==1)
        for mode in ['fixed_idx','adaptive']:
            x=copy.deepcopy(s)
            if mode=='fixed_idx':x['bind']={k:k for k in x['blocks']}
            try:row[mode]=choose(d,x,c,src.parent)[0]
            except ValueError as exc:
                if not str(exc).startswith('no safe layout'):raise
                row[mode]={'error':str(exc)}
        result.append(row)
    return dict(target=c['base'],input=src.name,pages=result,eligible={
        k:sum('error' not in row[k] for row in result) for k in ['fixed_idx','adaptive']})
if __name__=='__main__':
    d=Path(sys.argv[1])
    results=[measure(d/n) for n in ('example.json','image.json','chart.json')]
    save(d/'ablation.json',results)
    for r in results:print(r['input'],r['eligible'])
