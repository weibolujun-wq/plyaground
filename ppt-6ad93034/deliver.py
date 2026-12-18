"""Stage an audited package. A draft stays partial until the agent reviews actual rendered pages."""
import argparse,json,shutil,tempfile
from pathlib import Path
from review import audit,check_case
from sources import need,read,save,sha,pages,norm,verify
from package_io import Deck,xml,text,allx
from PIL import Image,ImageChops

def digest(path):return sha(path.read_bytes())

def inspect_run(run):
    a,ev=audit(run)
    r=read(run/'render.json')
    need(a['pptx_sha256']==r['pptx_sha256'],'stale rendering')
    need(digest(run/'talk.pdf')==r.get('pdf_sha256'),'missing or changed PDF')
    pages.cache_clear()
    extracted=pages(run/'talk.pdf')
    need(len(extracted)==len(r['pages'])==len(ev),'render page count')
    flags=list(r['flags'])
    for i,(s,pr,raw) in enumerate(zip(ev,r['pages'],extracted),1):
        need(pr['page']==i and pr['preview']==f'slide{i}.png','preview order')
        p=run/pr['preview']
        need(digest(p)==pr['sha256'],'stale preview')
        with Image.open(p) as im:im.verify()
        compact=''.join(norm(raw).split())
        for obj in s['exhibits']:
            if obj['kind']=='chart':
                for row in obj['data']['rows']:
                    if ''.join(norm(row['label']).split()) not in compact:
                        flags.append([i,'check rendered chart label',row['label']])
    return a,ev,r,flags

def compare(previous,run):
    a,prev,r,_=inspect_run(previous)
    b,cur,s,_=inspect_run(run)
    need(a['pptx_sha256']==b['base_sha256'] and r['renderer']==s['renderer'],'wrong parent or renderer')
    need(len(cur)==len(prev),'cannot compare different page counts by position')
    diff=[]
    for i,(x,y) in enumerate(zip(prev,cur),1):
        path=f'slide{i}.png'
        with Image.open(previous/path) as left,Image.open(run/path) as right:
            need(left.size==right.size,'incompatible resolution')
            box=ImageChops.difference(left.convert('RGB'),right.convert('RGB')).getbbox()
        changed=x['slide_sha256']!=y['slide_sha256']
        if b['mode']=='patch' and not changed:need(not box,'drift on untouched page '+str(i))
        diff.append(dict(page=i,xml_changed=changed,notes_changed=x['notes_sha256']!=y['notes_sha256'],pixel_bounds=box))
    return diff

def stage(case,plan,run,dst,previous=None,extra=None):
    spec=read(case); c=read(plan)
    a,ev,r,flags=inspect_run(run)
    need(json.dumps(spec['case_id'])==json.dumps(a['case_id']),'case_id mismatch')
    need(a['plan_sha256']==digest(plan) and a['base_sha256']==digest(plan.parent/c['base']),'plan or template changed')
    if a.get('migration'):
        need(digest(plan.parent/c['starting_deck'])==a['migration']['starting_sha256'],'starting deck changed')
    for item in ev:
        for ref in item['sources']:
            need(digest(plan.parent/ref['source'])==ref['sha256'],'source changed')
    changes=compare(previous,run) if previous else None
    dests={'talk.pptx':'presentation.pptx','talk.pdf':'presentation.pdf','audit.json':'audit.json',
           'render.json':'render.json','evidence.json':'evidence.json'}
    for row in r['pages']:dests[row['preview']]=row['preview']
    if a.get('diff_sha256'):dests['diff.json']='diff.json'
    result=dict(case_id=spec['case_id'],status='partial',editable_source='presentation.pptx',
        export_artifact='presentation.pdf',content_map=ev,compliance_checks=dict(
            page_count=len(ev),seconds=a['seconds'],audience=a['audience'],mode=a['mode'],
            renderer=r['renderer'],base_sha256=a['base_sha256'],checks_for_review=flags),
        exceptions=['Review actual pages, claims, fonts, instructions, limitations and contract before finalizing.'])
    if extra:
        supplied=read(extra)
        for key in ['case_id','editable_source','export_artifact']:
            need(key not in supplied or json.dumps(supplied[key])==json.dumps(result[key]),'protected field '+key)
        result.update(supplied)
    need(not dst.exists() or (dst.is_dir() and not any(dst.iterdir())),'stage into a new or empty folder')
    dst.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=dst.parent) as temp:
        f=Path(temp)/'stage';f.mkdir()
        for k,v in dests.items():shutil.copyfile(run/k,f/v)
        save(f/'plan.json',c)
        if changes:save(f/'visual-diff.json',changes)
        save(f/'result.json',result)
        save(f/'versions.json',dict(parent=a['base_sha256'],mode=a['mode'],case_id=a['case_id'],
             artifacts={p.name:digest(p) for p in f.iterdir() if p.name!='result.json'},
             source_parts=[dict(page=e['slide'],role=e['role'],seconds=e['seconds'],edits=e['changes']) for e in ev]))
        if dst.exists():shutil.copytree(f,dst,dirs_exist_ok=True)
        else:f.rename(dst)
    return validate(case,dst)

def validate(case,dst):
    ver=read(dst/'versions.json')
    for name,h in ver['artifacts'].items():
        need(Path(name).name==name and digest(dst/name)==h,'artifact changed '+name)
    result=read(dst/'result.json')
    for key in ('case_id','status','editable_source','export_artifact','content_map','compliance_checks','exceptions'):
        need(key in result,'missing public field '+key)
    need(result['editable_source']=='presentation.pptx' and result['export_artifact']=='presentation.pdf','artifact paths')
    need(result['content_map'] and result['compliance_checks'] and result['status'],'empty result')
    spec=read(case); contract=spec.get('output_contract')
    if isinstance(contract,dict) and not any(k in contract for k in ('properties','required','type','description','fields')):
        need(not set(contract)-set(result),'check case-specific keys')
    need(len(Deck(dst/'presentation.pptx').order)==len(pages(dst/'presentation.pdf'))==len(ver['source_parts']),'delivery count')
    return check_case(case,dst)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('case',type=Path)
    parser.add_argument('out',type=Path)
    parser.add_argument('--plan',type=Path)
    parser.add_argument('--run',type=Path)
    parser.add_argument('--previous',type=Path)
    parser.add_argument('--extra',type=Path)
    a=parser.parse_args()
    print(stage(a.case,a.plan,a.run,a.out,a.previous,a.extra) if a.plan else validate(a.case,a.out))
