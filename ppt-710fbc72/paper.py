"""Inspect, assemble and reopen a paper talk from a checked page plan."""
import argparse,sys,json,platform,tempfile,shutil,math
from pathlib import Path
from package_io import *
from sources import verify,read,save,crop,content,norm,pages
from chartdata import add_chart,check_chart

def fill(sp,block,pt=None):
    tx=find(sp,'p:txBody')
    if tx is None:
        tx=add(sp,'p:txBody');add(tx,'a:bodyPr');add(tx,'a:lstStyle')
    body=find(tx,'a:bodyPr')
    if body is not None and pt:
        for child in list(body):
            if child.tag in (tag('a:spAutoFit'),tag('a:normAutofit'),tag('a:noAutofit')):body.remove(child)
        body.insert(0,node('a:noAutofit'))
    old=allx(tx,'a:p')
    for a in old:tx.remove(a)
    for i,line in enumerate(block if isinstance(block,list) else block.splitlines()):
        need(isinstance(line,str) and line.strip(),'empty text')
        para=add(tx,'a:p')
        ref=old[min(i,len(old)-1)] if old else None
        if ref is not None:
            props=find(ref,'a:pPr')
            if props is not None:para.append(deepcopy(props))
        r=add(para,'a:r')
        rp=find(ref,'a:r/a:rPr') if ref is not None else None
        props=deepcopy(rp) if rp is not None else node('a:rPr')
        for child in list(props):
            if 'hlink' in child.tag:props.remove(child)
        if pt:props.set('sz',str(round(pt*100)))
        r.append(props)
        add(r,'a:t').text=line

def exhibit(deck,path,tree,key,role,block,box,ident,refs,base,pt):
    x,y,w,h=box
    if 'chart' in block:return add_chart(deck,path,tree,key,role,block,box,ident,refs)
    if 'table' in block:
        rows=block['table']
        need(len(rows)>1 and rows[0] and all(len(r)==len(rows[0]) for r in rows),'ragged table')
        need(h/12700/len(rows)>=1.35*pt,'table too tall')
        sp=add(tree,'p:graphicFrame');nv=add(sp,'p:nvGraphicFramePr')
        add(nv,'p:cNvPr',id=ident,name='Table '+key);add(nv,'p:cNvGraphicFramePr')
        add(add(nv,'p:nvPr'),'p:ph',type=role,idx=key)
        xf=add(sp,'p:xfrm');add(xf,'a:off',x=x,y=y);add(xf,'a:ext',cx=w,cy=h)
        data=add(add(sp,'a:graphic'),'a:graphicData',uri=NS['a'].rsplit('/',1)[0]+'/table')
        tab=add(data,'a:tbl');prop=add(tab,'a:tblPr',firstRow=1,bandRow=1)
        add(prop,'a:tableStyleId').text='{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}'
        grid=add(tab,'a:tblGrid')
        height=min(h,round(len(rows)*pt*2.25*12700))
        find(xf,'a:ext').set('cy',str(height))
        for _ in rows[0]:add(grid,'a:gridCol',w=w//len(rows[0]))
        for j,row in enumerate(rows):
            tr=add(tab,'a:tr',h=height//len(rows))
            for val in row:
                tc=add(tr,'a:tc');tx=add(tc,'a:txBody');add(tx,'a:bodyPr');add(tx,'a:lstStyle')
                para=add(tx,'a:p');add(para,'a:pPr',algn='ctr')
                r=add(para,'a:r');add(r,'a:rPr',sz=int(pt*100),b=int(j==0))
                add(r,'a:t').text=str(val);add(tc,'a:tcPr',anchor='ctr')
        return dict(kind='table',rows=len(rows),columns=len(rows[0]))
    e=refs[block['ref']]
    from assets import image
    data,(iw,ih)=image(block,refs,base)
    dest='ppt/media/evidence-'+sha(data)+'.png'
    deck.d[dest]=data
    if not any(t.get('Extension')=='png' for t in deck.ct):add(deck.ct,'ct:Default',Extension='png',ContentType='image/png')
    sp=add(tree,'p:pic');nv=add(sp,'p:nvPicPr')
    add(nv,'p:cNvPr',id=ident,name='Exhibit '+key,descr=block['alt'])
    add(add(nv,'p:cNvPicPr'),'a:picLocks',noChangeAspect=1)
    add(add(nv,'p:nvPr'),'p:ph',type=role,idx=key)
    bf=add(sp,'p:blipFill')
    add(bf,'a:blip').set(tag('r:embed'),deck.link(path,dest,'image'))
    add(add(bf,'a:stretch'),'a:fillRect')
    props=add(sp,'p:spPr');xf=add(props,'a:xfrm')
    scale=min(w/iw,h/ih);ww,hh=round(scale*iw),round(scale*ih)
    add(xf,'a:off',x=x+(w-ww)//2,y=y+(h-hh)//2);add(xf,'a:ext',cx=ww,cy=hh)
    add(add(props,'a:prstGeom',prst='rect'),'a:avLst')
    return dict(kind='crop' if 'crop' in block else 'asset',pixels=[iw,ih],box=block.get('crop'),placed_emu=[ww,hh],ppi=round(iw*914400/ww,2),sha256=sha(data),source=e['locator'],alt=block['alt'])

def fit(lines,box,pt):
    import unicodedata
    def width(s):
        return sum(1 if unicodedata.east_asian_width(ch) in ('W','F') else .55 for ch in s)
    n=sum(max(1,math.ceil(width(s)*pt/max(1,box[2]/12700-24))) for s in lines)
    return n*pt*1.18<=box[3]/12700+1

def build(planfile,out):
    c=read(planfile);base=planfile.parent
    need(not out.exists(),'use a fresh directory')
    refs=verify(c,base)
    source=base/c['base']; d=Deck(source)
    original=Deck(source)
    mode=c['mode']
    migration=None
    if c.get('starting_deck'):
        old=base/c['starting_deck']
        src=Deck(old)
        need(mode=='create' and old.resolve()!=source.resolve(),'use a distinct source and target for migration')
        linked=set()
        for s,e in zip(c['slides'],refs):
            oldids=s['from_pages']
            need(isinstance(oldids,list) and all(type(n)==int and 1<=n<=len(src.order) for n in oldids),'invalid original page')
            need(s.get('rationale','').strip(),'explain mapping or added slide')
            linked.update(oldids)
            e.update(from_pages=oldids,rationale=s['rationale'])
        omitted=c.get('omitted',{})
        need(set(omitted)=={str(n) for n in range(1,len(src.order)+1) if n not in linked}
             and all(v.strip() for v in omitted.values()),'account for omitted slides')
        migration=dict(starting_sha256=sha(old.read_bytes()),omitted=omitted,
                       source_slides=[sha(src.d[p]) for p in src.order])
    need(mode in ('edit','create'),'mode')
    if mode=='edit':
        need(len(d.order)==len(refs),'edit requires a plan for every source slide')
    else:
        need(not d.order or c.get('replace_samples') is True,'set replace_samples only for sample slides')
        if d.order:
            need(not allx(d.root,'.//p:custShow') and not any('sectionLst' in x.tag for x in d.root.iter()),'resolve sections and custom shows first')
            for elem in list(d.ids):d.ids.remove(elem)
            for link in list(d.rel(MAIN)):
                if link.get('Type').endswith('/slide'):d.rel(MAIN).remove(link)
            d.order=[]
    issues=[]
    before=sha(source.read_bytes())
    for r in list(d.rel('')):
        if r.get('Type','').endswith('/thumbnail'):
            d.d.pop(target('',r.get('Target')),None)
            d.rel('').remove(r)
    for i,(s,e) in enumerate(zip(c['slides'],refs)):
        if mode=='create':
            layout='ppt/slideLayouts/'+s['layout']
            p,root=d.new(layout)
        else:
            p=d.order[i];root=xml(d.d[p]);layout=d.related(p,'slideLayout')[0]
            need(pos.basename(layout)==s.get('layout',pos.basename(layout)),'edit layout mismatch')
            need(root.get('show','1') not in ('0','false'),'hidden source slide')
        e['decision']=s.get('decision')
        e.update(layout=pos.basename(layout),part=p,changes=[],exhibits=[])
        tree=find(root,'p:cSld/p:spTree')
        existing=slots(root)
        for child in tree:
            if child.tag not in (tag('p:pic'),tag('p:graphicFrame')):continue
            mark=find(child,'.//p:ph')
            if mark is not None:
                k=mark.get('idx','0')
                need(k not in existing,'ambiguous exhibit position')
                existing[k]=child
        boxes=d.boxes(layout)
        ids=[int(x.get('id')) for x in allx(tree,'.//p:cNvPr')]
        ident=max(ids+[1])
        positions=[]
        for key,block in s['slots'].items():
            sp=existing.get(key)
            typ,box=boxes.get(key,('shape',None))
            if sp is not None:box=frame(sp) or box
            need(box and typ not in ('dt','ftr','sldNum'),'missing or protected slot '+key)
            x,y,w,h=box
            need(x>=-100 and y>=-100 and w>0 and h>0 and x+w<=d.size[0]+100 and y+h<=d.size[1]+100,'off slide '+key)
            for other,(a,b,u,v) in positions:
                if min(x+w,a+u)-max(x,a)>12700 and min(y+h,b+v)-max(y,b)>12700:
                    issues.append([i+1,'review intersecting slots',other,key])
            positions.append((key,box))
            pt=s.get('points',{}).get(key)
            if pt is not None:need(c.get('min_pt',14)<=pt<=100,'font size outside bounds')
            previous=text(sp) if sp is not None else ''
            ident+=1
            if isinstance(block,dict):
                need(not key.startswith('#'),'choose an exhibit placeholder')
                eid=ident
                if sp is not None:
                    eid=int(find(sp,'.//p:cNvPr').get('id'))
                    tree.remove(sp)
                info=exhibit(d,p,tree,key,typ,block,box,eid,e['sources'],base,pt or max(16,c.get('min_pt',14)))
                info['slot']=key
                e['exhibits'].append(info)
            else:
                need(sp is None or sp.tag==tag('p:sp'),'cannot replace a figure with text implicitly')
                if sp is None:
                    need(not key.startswith('#'),'shape not found')
                    sp=placeholder(tree,ident,typ,key)
                fill(sp,block,pt)
                if not fit(content(block).splitlines(),box,pt or (32 if 'title' in typ.lower() else 20)):
                    issues.append([i+1,'check fit',key])
            e['changes'].append(dict(slot=key,old=previous,new=content(block),bounds_pt=[v/12700 for v in box],point_override=pt))
        e['unchanged']={k:text(v) for k,v in existing.items() if k not in s['slots'] and text(v)}
        if e['unchanged']:issues.append([i+1,'verify retained text against source',list(e['unchanged'])])
        citations=[f"{r['source']} p. {r['page']} | {r['locator']} | {r['kind']} | {r['quote']}" for r in e['sources']]
        cues=[s['cue'],s['bridge']]+([s['limit']] if s.get('limit') else [])
        if mode=='edit' and d.related(p,'notesSlide') and not s.get('replace_notes'):
            old=xml(d.d[d.related(p,'notesSlide')[0]])
            oldbody=next((text(v) for v in slots(old).values() if kind(v)=='body'),'')
            if oldbody:cues.append(oldbody);issues.append([i+1,'review retained speaker notes'])
        d.notes(p,cues,citations)
        d.put(p,root,'slide')
    if mode=='create' and original.order:
        # Prune unreachable sample slides and their assets; never copy hidden sample answers.
        seen={CT}
        def visit(p):
            if p in seen:return
            seen.add(p); name=relname(p)
            if name not in d.d and p not in d.rels:return
            seen.add(name)
            for rel in d.rel(p):
                if rel.get('TargetMode')!='External':visit(target(p,rel.get('Target').split('#')[0]))
        visit('')
        d.d={k:v for k,v in d.d.items() if k in seen}
        d.rels={k:v for k,v in d.rels.items() if k in seen}
        for item in list(d.ct):
            if item.get('PartName') and item.get('PartName').lstrip('/') not in seen:d.ct.remove(item)
        need(not set(original.order)&seen,'old slide linked from retained part')
    out.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as folder:
        tmp=Path(folder)/'build';tmp.mkdir()
        dst=tmp/'talk.pptx';d.write(dst)
        check=Deck(dst)
        need(len(check.order)==len(refs),'reopen count')
        for k,v in original.d.items():
            if k.startswith(('ppt/slideMasters/','ppt/slideLayouts/','ppt/theme/')) and not k.endswith('.rels'):
                need(check.d.get(k)==v,'master or theme changed '+k)
        for e,p in zip(refs,check.order):
            for item in e['exhibits']:
                if item['kind']=='chart':check_chart(check,p,item)
            root=xml(check.d[p]);n=xml(check.d[check.related(p,'notesSlide')[0]])
            need(norm(e['claim']) in norm(text(root)),'editable claim missing')
            need(norm(e['cue']) in norm(text(n)) and all(norm(x['quote']) in norm(text(n)) for x in e['sources']),'notes mismatch')
            need(pos.basename(check.related(p,'slideLayout')[0])==e['layout'],'layout mismatch')
            e.update(slide_sha256=sha(check.d[p]),notes_sha256=sha(check.d[check.related(p,'notesSlide')[0]]))
        save(tmp/'evidence.json',refs)
        save(tmp/'audit.json',dict(case_id=c['case_id'],status='requires_render_review',mode=mode,
            evidence_sha256=sha((tmp/'evidence.json').read_bytes()),
            version='3.1.0',python=platform.python_version(),lxml=E.LXML_VERSION,base_sha256=before,
            plan_sha256=sha(planfile.read_bytes()),pptx_sha256=sha(dst.read_bytes()),pages=len(refs),
            tools={f.name:sha(f.read_bytes()) for f in Path(__file__).parent.glob('*.py')},
            font_review='Inspect actual exports and compare requested fonts with installed fonts.',
            migration=migration,audience=c['audience'],seconds=sum(e['seconds'] for e in refs),manual_checks=issues))
        tmp.rename(out)
    return dict(pages=len(refs),seconds=sum(e['seconds'] for e in refs),review=issues)

if __name__=='__main__':
    cmd=sys.argv[1];p=Path(sys.argv[2])
    if cmd=='inspect':r=Deck(p).inventory()
    elif cmd=='index':r=[{'page':i,'text':s} for i,s in enumerate(pages(p),1)]
    elif cmd=='build':r=build(p,Path(sys.argv[3]))
    else:raise SystemExit('inspect BASE | index SOURCE | build PLAN NEW_DIR')
    print(json.dumps(r,ensure_ascii=False,indent=2))
