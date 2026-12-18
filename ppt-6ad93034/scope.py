"""Surgical changes to a supplied deck. Preserve every non-target ZIP part."""
from pathlib import Path
import sys,tempfile,json,platform
from sources import verify,save,read,norm
from package_io import *
from chartdata import check_chart

def notes(d,p):
    parts=d.related(p,'notesSlide')
    return parts[0] if parts else None

def revise(planfile,out):
    c=read(planfile);base=planfile.parent
    need(c['mode']=='patch' and not out.exists(),'patch into a fresh directory')
    src=base/c['base']
    digest=sha(src.read_bytes())
    need(c['base_sha256']==digest,'stale starting deck')
    deck=Deck(src)
    need(len(deck.order)==len(c['slides']),'page plan must cover all slides')
    allowed={};diff=[];flags=[]
    need(len(c['scope'])==len(set(c['scope'])) and c['scope'],'list target pages once')
    need(all(type(i)==int and 1<=i<=len(deck.order) for i in c['scope']),'invalid target pages')
    for i,(p,s) in enumerate(zip(deck.order,c['slides']),1):
        need('slots' not in s,'patch uses edits, not slots')
        edits=s.get('edits',[])
        need(bool(edits)==(i in c['scope']),'edit outside scope or missing target')
        root=xml(deck.d[p]);sp=slots(root)
        layout=deck.related(p,'slideLayout')[0]
        need(root.get('show','1') not in ('false','0'),'hidden page needs explicit handling')
        log=dict(page=i,layout=pos.basename(layout),part=p,before=sha(deck.d[p]),changes=[])
        for op in edits:
            key=op['slot'];old=op['old'];new=op['new']
            need(key in sp and kind(sp[key]) not in ('dt','ftr','sldNum'),'unknown or protected text')
            need(op['why'].strip() and old.strip() and new.strip() and old!=new and '\n' not in new,'bad edit')
            matches=[t for t in allx(sp[key],'p:txBody/a:p/a:r/a:t') if old in (t.text or '')]
            need(len(matches)==1 and matches[0].text.count(old)==1,'anchor absent, ambiguous or split over runs')
            t=matches[0]
            need(find(t.getparent(),'a:rPr/a:hlinkClick') is None,'review linked text manually')
            t.text=t.text.replace(old,new,1)
            log['changes'].append(dict(slot=key,old=old,new=new,why=op['why']))
        if edits:allowed[p]=dump(root)
        log['after']=sha(allowed.get(p,deck.d[p]))
        s['slots']={'page':text(root)}
        log['notes_part']=notes(deck,p)
        if not log['notes_part']:flags.append([i,'no native notes, see evidence and add notes if required'])
        diff.append(log)
    refs=verify(c,base)
    prev=None
    if c.get('previous_evidence'):
        prev=read(base/c['previous_evidence'])
        need(len(prev)==len(refs),'prior evidence count')
    for s,e,log in zip(c['slides'],refs,diff):
        p=log['part'];np=log['notes_part']
        if s.get('replace_notes'):
            need(log['changes'] and np,'notes replacement needs a targeted page and existing notes')
            citations=[f"{r['source']} p. {r['page']} | {r['locator']} | {r['quote']}" for r in e['sources']]
            deck.notes(p,[t for t in [s['cue'],s['bridge'],s.get('limit')] if t],citations)
            allowed[np]=deck.d[np]
        elif np and norm(e['cue']) not in norm(text(xml(deck.d[np]))):
            flags.append([log['page'],'speaker cue differs from preserved notes'])
        exhibits=[]
        if prev:
            old=prev[log['page']-1]
            need(old['part']==p and old['slide_sha256']==log['before'],'prior evidence mismatch')
            exhibits=old['exhibits']
            for item in exhibits:
                if item['kind']=='chart':
                    from chartdata import bind
                    bind(dict(chart=item['data'],alt=item['alt']),e['sources'])
                    check_chart(deck,p,item)
        elif allx(xml(deck.d[p]),'.//p:graphicFrame') or allx(xml(deck.d[p]),'.//p:pic'):
            flags.append([log['page'],'inspect existing exhibits and data against sources'])
        e.update(part=p,changes=log['changes'],layout=log['layout'],exhibits=exhibits,
                 slide_sha256=log['after'],notes_sha256=sha(deck.d[np]) if np else None,
                 notes_preserved=not s.get('replace_notes'))
    out.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        folder=Path(tmp)/'build';folder.mkdir()
        dst=folder/'talk.pptx'
        with zipfile.ZipFile(src) as z,zipfile.ZipFile(dst,'w',compression=zipfile.ZIP_DEFLATED) as w:
            for name in z.namelist():
                w.writestr(zipfile.ZipInfo(name,(2000,1,1,0,0,0)),
                           allowed[name] if name in allowed else z.read(name),compress_type=zipfile.ZIP_DEFLATED)
        original=Deck(src);final=Deck(dst)
        delta=sorted(k for k in original.d if original.d[k]!=final.d[k])
        need(original.d.keys()==final.d.keys() and set(delta)<=set(allowed),'unrelated part changed')
        need(all(x['before']!=x['after'] for x in diff if x['changes']),'empty edit')
        for e,p in zip(refs,final.order):
            need(norm(e['claim']) in norm(text(xml(final.d[p]))),'lost claim')
        save(folder/'diff.json',dict(pages=diff,changed_parts=delta,unchanged_parts=len(final.d)-len(delta),
            rollback='Use the original identified by base_sha256',base_sha256=digest))
        save(folder/'evidence.json',refs)
        save(folder/'audit.json',dict(case_id=c['case_id'],version='2.0.0',mode='patch',pages=len(refs),
            audience=c['audience'],seconds=sum(s['seconds'] for s in refs),python=platform.python_version(),
            manual_checks=flags,status='requires_render_review',base_sha256=digest,plan_sha256=sha(planfile.read_bytes()),
            pptx_sha256=sha(dst.read_bytes()),evidence_sha256=sha((folder/'evidence.json').read_bytes()),
            diff_sha256=sha((folder/'diff.json').read_bytes())))
        folder.rename(out)
    return delta

if __name__=='__main__':print(revise(*map(Path,sys.argv[1:])))
