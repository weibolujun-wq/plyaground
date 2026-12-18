"""Self-contained interface exercise. No official cases or outputs."""
from importlib.metadata import distribution
from pathlib import Path
from shutil import copyfile
import sys
from paper import build
from sources import read,save,sha
from review import audit

def chart_plan(c):
    s=c['slides'][2]
    s['slots']['2']={'alt':'Table 1. Median cooling time in minutes','chart':dict(
        kind='column',category='Sleeve',series='Median cooling time (min)',unit='min',
        rows=[dict(label=label,value=v,ref=0,row_quote=f'{label} {v} min')
              for label,v in [('Plain sleeve','12'),('Finned sleeve','9')]])}
    s['slots']['1']=['The plain sleeve took 12 min and the finned sleeve took 9 min.',
                     'Table 1 compares medians at the same fan speed.']
    s['cue']='Read each column as a median in minutes. Compare the plain sleeve with the finned sleeve.'
    return c

def trial(out,case_id=None):
    out.mkdir(exist_ok=False,parents=True)
    base=Path(distribution('python-pptx').locate_file('pptx/templates/default.pptx'))
    copyfile(base,out/'base.pptx')
    for name in ('example.json','example.txt'):copyfile(Path(__file__).with_name(name),out/name)
    c=chart_plan(read(out/'example.json'))
    if case_id is not None:c['case_id']=case_id
    save(out/'chart.json',c)
    print(build(out/'chart.json',out/'v1'))
    audit(out/'v1')
    return c

def patch(out,c):
    from scope import revise
    c.update(base='v1/talk.pptx',mode='patch',scope=[3],previous_evidence='v1/evidence.json',
             base_sha256=sha((out/'v1/talk.pptx').read_bytes()))
    for s in c['slides']:
        s.pop('slots');s.pop('points',None)
    s=c['slides'][2]
    new='The finned sleeve cooled faster in this test'
    s['edits']=[dict(slot='0',old=s['claim'],new=new,why='Adapt the headline for a non-specialist audience and retain the scope.')]
    s['claim']=new
    save(out/'edit.json',c)
    print(revise(out/'edit.json',out/'v2'))
    audit(out/'v2')

if __name__=='__main__':
    out=Path(sys.argv[1])
    patch(out,trial(out,read(sys.argv[2])['case_id'] if len(sys.argv)>2 else None))
    print('Synthetic exercise. Render before use.')
