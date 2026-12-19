"""Reopen and prove actual inheritance, evidence and placement for every page."""
from package_io import Deck, xml, text, tag, find, allx, MAIN, frame
from sources import need, read, save, sha, norm, content, verify, values
from pathlib import Path
from review import audit
from assets import image
import sys

def audit_template(plan,run):
    from adapt import chain
    c=read(plan);base=plan.parent
    a,ev=audit(run)
    target=Deck(base/c['base']);actual=Deck(run/'talk.pptx')
    need(a['plan_sha256']==sha(plan.read_bytes()) and a['base_sha256']==sha((base/c['base']).read_bytes()),'plan or template changed')
    need(actual.size==target.size and len(c['slides'])==len(actual.order),'canvas or count changed')
    regenerated=verify(c,base)
    for k,v in target.d.items():
        if k.startswith(('ppt/slideMasters/','ppt/slideLayouts/','ppt/theme/')) and k.endswith('.xml'):
            need(actual.d.get(k)==v,'template drift '+k)
    old=None
    if c.get('starting_deck'):
        p=base/c['starting_deck']
        need(a['migration']['starting_sha256']==sha(p.read_bytes()),'source deck drift')
        old=Deck(p)
    rows=[];flags=[]
    for i,(s,p,e,r) in enumerate(zip(c['slides'],actual.order,ev,regenerated),1):
        need(e['sources']==r['sources'] and e['claim']==r['claim'],'evidence drift')
        root=xml(actual.d[p])
        l='ppt/slideLayouts/'+s['layout']
        need(actual.related(p,'slideLayout')==[l] and chain(actual,l)==chain(target,l),'inheritance drift page '+str(i))
        m,t=chain(actual,l)
        need(root.get('show','1') not in ('false','0') and root.get('showMasterSp','1') not in ('false','0'),'hidden slide or master')
        boxes=target.boxes(l)
        tree=find(root,'p:cSld/p:spTree')
        recorded={};listings=[]
        for shape in tree:
            ph=find(shape,'.//p:ph')
            if ph is None:continue
            k=ph.get('idx','0')
            need(k not in recorded,'duplicate placeholder '+k)
            recorded[k]=shape
            if k not in s['slots']:continue
            role,box=boxes[k];block=s['slots'][k]
            need(ph.get('type','obj')==role,'placeholder role changed')
            sp=shape.tag==tag('p:sp')
            if sp:
                need(not isinstance(block,dict) and norm(text(shape))==norm(content(block)),'text changed '+k)
                if c['mode']=='create':
                    need(frame(shape) is None,'text detached from layout geometry')
                    for rp in allx(shape,'.//a:rPr'):
                        need(not any(find(rp,key) is not None for key in ('a:latin','a:ea','a:solidFill')),'unexpected theme override')
                        if k in s.get('points',{}):need(int(rp.get('sz',0))==round(100*s['points'][k]),'font drift')
                position=frame(shape) or box
            else:
                need(isinstance(block,dict),'unexpected nontext slot')
                if shape.tag==tag('p:pic'):
                    blip=find(shape,'p:blipFill/a:blip')
                    name=actual.get(p,blip.get(tag('r:embed')))
                    data,(w,h)=image(block,e['sources'],base)
                    need(actual.d[name]==data,'picture source mismatch')
                    position=frame(shape)
                    need(abs(position[2]*h-position[3]*w)<=max(w,h),'image distorted')
                    need(find(shape,'p:blipFill/a:srcRect') is None,'unplanned cropping')
                else:
                    xf=find(shape,'p:xfrm');off=find(xf,'a:off');ext=find(xf,'a:ext')
                    position=[int(off.get('x')),int(off.get('y')),int(ext.get('cx')),int(ext.get('cy'))]
                    if 'table' in block:
                        need(find(shape,'a:graphic/a:graphicData').get('uri')=='http://schemas.openxmlformats.org/drawingml/2006/table','non-native table')
                        cells=[[norm(text(tc)) for tc in allx(tr,'a:tc')] for tr in allx(shape,'.//a:tr')]
                        need(cells==[[norm(str(x)) for x in row] for row in block['table']],'table mismatch')
                    elif 'chart' in block:
                        need(find(shape,'.//c:chart') is not None,'chart missing')
            x,y,w,h=position;u,v,b,j=box
            need(x>=u-2 and y>=v-2 and x+w<=u+b+2 and y+h<=v+j+2,'object outside slot')
            listings.append(dict(idx=k,role=role,pt=s.get('points',{}).get(k),bounds=[round(z/12700,2) for z in position]))
        need(set(s['slots'])<=set(recorded),'missing slot')
        note=xml(actual.d[actual.related(p,'notesSlide')[0]])
        for quote in [s['cue'],s['bridge'],s.get('limit','')]:
            need(norm(quote) in norm(text(note)),'wrong speaker notes')
        previous=[]
        if old:
            for n in s['from_pages']:
                src=old.order[n-1];raw=text(xml(old.d[src]))
                refs=[e2 for e2 in c['slides'] if n in e2['from_pages']]
                retained=' '.join(content(v) for page in refs for v in page['slots'].values())
                missing=sorted(values(raw)-values(retained))
                counts={k:len(old.related(src,k)) for k in ['image','chart','notesSlide']}
                if missing:flags.append([i,'verify removed or reformatted values',n,missing])
                if any(counts.values()):flags.append([i,'compare original objects and notes',n,counts])
                previous.append(dict(page=n,objects=counts,not_on_adapted_pages=missing,sha256=sha(old.d[src])))
        rows.append(dict(page=i,slide=p,layout=l,master=m,theme=t,theme_hash=sha(actual.d[t]),slots=listings,previous=previous))
    need([row['page'] for row in rows]==list(range(1,len(ev)+1)),'missing lineage page')
    report=dict(case_id=c['case_id'],pptx_sha256=a['pptx_sha256'],pages=rows,review=flags)
    save(run/'lineage.json',report)
    return report

if __name__=='__main__':
    r=audit_template(Path(sys.argv[1]),Path(sys.argv[2]))
    print(len(r['pages']),'pages checked',r['review'])
