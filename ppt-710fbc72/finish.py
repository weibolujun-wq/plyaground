"""Recheck actual artifacts and stage a reversible, provisional handoff."""
import argparse, json, shutil, sys, re
from pathlib import Path
from PIL import Image, ImageStat, ImageChops
from sources import need,read,save,sha,pages,norm
from package_io import Deck
from lineage import audit_template
from review import audit

def digest(p):
    need(p.is_file() and not p.is_symlink() and p.stat().st_size>0,'missing or linked file '+str(p))
    return sha(p.read_bytes())

def fonts(pdf):
    try:
        from pypdf import PdfReader
    except ImportError:return None
    rows=[]
    for page in PdfReader(pdf).pages:
        res=page['/Resources']
        current={}
        if '/Font' in res:
            for f in res['/Font'].values():
                f=f.get_object()
                name=str(f.get('/BaseFont','?')).split('+')[-1]
                if '/DescendantFonts' in f:f=f['/DescendantFonts'][0].get_object()
                desc=f.get('/FontDescriptor')
                current[name]=bool(desc and any(key in desc.get_object() for key in ('/FontFile','/FontFile2','/FontFile3')))
        rows.append(current)
    return rows

def flat(t):return ''.join(norm(t).split())
def compare(plan,root):
    c=read(plan)
    a,ev=audit(root)
    tree=audit_template(plan,root)
    render=read(root/'render.json')
    need(render['status']=='rendered_requires_visual_review' and render['pptx_sha256']==a['pptx_sha256'],'render drift')
    pdf=root/'talk.pdf'
    need(digest(pdf)==render.get('pdf_sha256'),'no current PDF')
    pages.cache_clear();raw=pages(pdf)
    deck=Deck(root/'talk.pptx')
    need(len(raw)==len(render['pages'])==len(ev),'render page count mismatch')
    fontlist=fonts(pdf)
    rows=[]
    flags=render['flags']+tree['review']
    for i,(e,pr,txt,s) in enumerate(zip(ev,render['pages'],raw,c['slides']),1):
        path=root/f'slide{i}.png'
        need(pr['page']==i and pr['preview']==path.name and pr['sha256']==digest(path),'stale or reordered PNG')
        f=fontlist[i-1] if fontlist is not None else {}
        problems=[]
        if not f:problems.append('check fonts manually')
        for name,embedded in f.items():
            if not embedded:problems.append('font embedding unconfirmed '+name)
        for required in c.get('rules',{}).get('required_fonts',[]):
            if not any(flat(required).lower() in flat(name).lower() for name in f):problems.append('verify font '+required)
        strings=[]
        for b in s['slots'].values():
            if isinstance(b,str):strings+=b.splitlines()
            elif isinstance(b,list):strings+=b
            elif 'table' in b:strings+=[str(val) for row in b['table'] for val in row]
            elif 'chart' in b:strings+=[r['label'] for r in b['chart']['rows']]
        absent=[x for x in strings if flat(x) not in flat(txt)]
        if absent:problems.append('check PDF text: '+str(absent))
        if '\ufffd' in txt:problems.append('replacement glyph')
        with Image.open(path) as im:screen=im.convert('RGB')
        if abs(screen.width/screen.height-deck.size[0]/deck.size[1])>.01:problems.append('aspect ratio drift')
        zones=[]
        for item in e['exhibits']:
            box=next(q['bounds'] for q in tree['pages'][i-1]['slots'] if q['idx']==item['slot'])
            x,y,w,h=box
            sx=screen.width*12700/deck.size[0];sy=screen.height*12700/deck.size[1]
            piece=screen.crop((round(x*sx),round(y*sy),round((x+w)*sx),round((y+h)*sy)))
            deviation=max(ImageStat.Stat(piece).stddev)
            zones.append(dict(slot=item['slot'],kind=item['kind'],pixel_std=round(deviation,3)))
            if deviation<2:problems.append('possibly missing exhibit '+item['slot'])
        independent=root/('direct-'+path.name)
        delta=None
        if independent.is_file():
            with Image.open(independent) as im:
                other=im.convert('RGB')
            if abs(other.width/other.height-screen.width/screen.height)>.01:problems.append('direct export aspect drift')
            diff=ImageChops.difference(screen.resize((320,180)),other.resize((320,180)))
            delta=round(sum(ImageStat.Stat(diff).mean)/(3*255),6)
            if delta>.035:problems.append('inspect PDF versus direct export')
        rows.append(dict(page=i,fonts=f,missing_text=absent,regions=zones,direct_MAE=delta,flags=problems))
        flags.extend([[i,x] for x in problems])
    rec=dict(renderer=render['renderer'],pages=rows,flags=flags,status='visual review required')
    save(root/'comparison.json',rec)
    return rec

def contract(spec,result):
    need(json.dumps(result['case_id'])==json.dumps(spec['case_id']),'case ID mismatch')
    con=spec.get('output_contract')
    required=[]
    if isinstance(con,list): required=con
    elif isinstance(con,dict):
        if set(con)&{'type','properties','required','allOf','anyOf'}:
            required=con.get('required',[])
            if set(con)-{'required'}:
                import jsonschema
                need(not re.search(r'"\$(?:ref|dynamicRef|recursiveRef)"',json.dumps(con)),'resolve schema references locally first')
                jsonschema.validate(result,con)
        elif isinstance(con.get('fields'),list):required=con['fields']
        else:required=list(con)
    else:raise ValueError('interpret the original contract manually')
    for k in required:
        if isinstance(k,dict):k=k.get('name',k.get('key'))
        need(isinstance(k,str) and k in result and result[k] is not None,'missing or ambiguous field '+str(k))

def validate(case,dst):
    spec=read(case);r=read(dst/'result.json');receipt=read(dst/'versions.json')
    contract(spec,r)
    for name,h in receipt['files'].items():
        need(Path(name).name==name and digest(dst/name)==h,'altered output '+name)
    for k,name in [('editable_source','presentation.pptx'),('export_artifact','presentation.pdf')]:
        if k in r:need(r[k]==name,'wrong output path '+k)
    need(len(Deck(dst/'presentation.pptx').order)==len(pages(dst/'presentation.pdf'))==len(read(dst/'evidence.json'))==receipt['pages'],'page mismatch')
    for key,source in [('content_map','evidence.json')]:
        if key in r:need(r[key]==read(dst/source),'map differs from checked artifact')
    return 'File and contract checks completed. Confirm semantics and rendered pages.'

def stage(case,plan,root,dst,extra=None):
    spec=read(case);c=read(plan);a,ev=audit(root)
    need(json.dumps(spec['case_id'])==json.dumps(a['case_id']),'case mismatch')
    comp=compare(plan,root)
    need(not dst.exists() or not any(dst.iterdir()),'use an empty stage folder')
    dst.mkdir(parents=True,exist_ok=True)
    files={'talk.pptx':'presentation.pptx','talk.pdf':'presentation.pdf'}
    for n in ['lineage.json','comparison.json','audit.json','evidence.json','render.json']+['slide%d.png'%i for i in range(1,len(ev)+1)]:
        files[n]=n
    for f,n in files.items():shutil.copyfile(root/f,dst/n)
    shutil.copyfile(plan,dst/'resolved.json')
    save(dst/'versions.json',dict(pages=len(ev),files={p.name:digest(p) for p in dst.iterdir()},
         template=a['base_sha256'],original=a.get('migration'),tools=a['tools']))
    result=dict(case_id=a['case_id'],status='partial',editable_source='presentation.pptx',
        export_artifact='presentation.pdf',content_map=ev,compliance_checks=dict(audience=a['audience'],
        seconds=a['seconds'],pages=len(ev),template='lineage.json',render='comparison.json',flags=comp['flags']),
        exceptions=['Confirm original instructions, sources, visual consistency, and unresolved flags.'],
        uncertainty=[e['caveat'] for e in ev if e['caveat']],change_log='versions.json')
    if extra:
        x=read(extra)
        need(not set(x)&{'case_id','editable_source','export_artifact','content_map'},'protected fields')
        result.update(x)
    save(dst/'result.json',result)
    return validate(case,dst)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('case',type=Path);p.add_argument('dst',type=Path)
    p.add_argument('--plan',type=Path);p.add_argument('--run',type=Path);p.add_argument('--extra',type=Path)
    a=p.parse_args()
    print(stage(a.case,a.plan,a.run,a.dst,a.extra) if a.plan else validate(a.case,a.dst))
