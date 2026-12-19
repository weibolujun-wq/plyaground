"""Match semantic blocks to actual placeholders; never paint a template facsimile."""
from pathlib import Path
import sys, math, json
from package_io import Deck, xml, slots, text, find, allx, kind, ph, MAIN, tag
from sources import need, read, save, sha, norm, content, crop
from paper import build, fit

def chain(d,l):
    masters=d.related(l,'slideMaster')
    need(len(masters)==1 and masters[0] in d.related(MAIN,'slideMaster'),'unregistered master '+l)
    m=masters[0]
    need(l in d.related(m,'slideLayout'),'layout not registered on its master')
    themes=d.related(m,'theme')
    need(len(themes)==1 and themes[0] in d.d,'missing theme')
    return m,themes[0]

def inventory(path):
    d=Deck(path)
    result=d.inventory()
    for l in d.layouts:
        m,t=chain(d,l)
        theme=xml(d.d[t])
        spec=result['layouts'][Path(l).name]
        spec.update(master=m,theme=t,layout_type=xml(d.d[l]).get('type'),
           theme_fonts={k:{x.get('script',x.tag.split('}')[-1]):x.get('typeface') for x in allx(theme,'.//a:'+k+'/*')
                  if x.get('script') in (None,'Hans','Hant','Jpan')} for k in ('majorFont','minorFont')},
           colors={x.tag.split('}')[-1]:x[0].get('lastClr',x[0].get('val')) for x in find(theme,'.//a:clrScheme')})
    for row,p in zip(result['slides'],d.order):
        rt=xml(d.d[p])
        row.update(hidden=rt.get('show') in ('0','false'),texts=text(rt),
            objects=[dict(id=x.get('id'),name=x.get('name'),alt=x.get('descr')) for x in allx(rt,'.//p:cNvPr')],
            assets={k:d.related(p,k) for k in ('image','chart','notesSlide')})
    return result

def overlap(a,b):
    x,y,w,h=a; u,v,r,s=b
    return min(x+w,u+r)-max(x,u)>12700 and min(y+h,v+s)-max(y,v)>12700

def family(b):
    if not isinstance(b,dict):return 'text'
    return next((k for k in ('chart','table','crop','asset') if k in b),'unknown')

def choose(d,s,c,base):
    # '0' is the semantic heading, not the real idx. Additional blocks are arbitrary.
    blocks=s['blocks']
    need('0' in blocks and 1<=len(blocks)<=6 and blocks['0']==s['claim'],'heading must equal claim')
    rules=c.get('rules',{})
    cover=s.get('cover',False)
    options=[]
    minimum=c.get('min_pt',16)
    ratios={}
    for k,b in blocks.items():
        if family(b) in ('crop','asset'):
            from assets import image
            _,(w,h)=image(b,s['evidence'],base)
            ratios[k]=w/h
    for l in d.layouts:
        name=Path(l).name
        if s.get('layout') and s['layout']!=name:continue
        if rules.get('layouts') and name not in rules['layouts']:continue
        if rules.get('master') and chain(d,l)[0]!=rules['master']:continue
        layout=xml(d.d[l])
        usable={}
        for k,(r,b) in d.boxes(l).items():
            if r in ('dt','ftr','sldNum','hdr') or not b:continue
            if ph(slots(layout)[k]).get('orient')=='vert' and not rules.get('vertical'):continue
            x,y,w,h=b
            if min(x,y)<-100 or min(w,h)<=0 or x+w>d.size[0]+100 or y+h>d.size[1]+100:continue
            usable[k]=(r,b)
        if len(usable)<len(blocks):continue
        for forbidden in rules.get('reserved_pt',[]):
            rect=[round(v*12700) for v in forbidden]
            usable={k:item for k,item in usable.items() if not overlap(item[1],rect)}
        keys=['0']+[k for k in blocks if k!='0']
        valid={'text':('body','obj','subTitle'),'chart':('chart','obj'),'table':('tbl','obj'),
               'asset':('pic','obj'),'crop':('pic','obj')}
        choices=[]
        for k in keys:
            permitted=('title','ctrTitle') if k=='0' else valid.get(family(blocks[k]),())
            forced=s.get('bind',{}).get(k)
            choices.append([q for q,(role,_) in usable.items() if role in permitted and (forced is None or q==str(forced))])
        if any(not a for a in choices):continue
        from itertools import product
        need(math.prod(map(len,choices))<=50000,'restrict layout or bind explicit slots')
        for combo in product(*choices):
            if len(set(combo))!=len(combo):continue
            used=[]; points={}; cost=(len(usable)-len(combo))*3
            for k,q in zip(keys,combo):
                typ,box=usable[q];b=blocks[k];ft=family(b)
                if any(overlap(box,a) for a in used):break
                used.append(box)
                if k=='0':
                    cost+=20*((typ=='ctrTitle')!=cover)
                    cost+=10*(not cover and box[1]>.33*d.size[1])
                if typ=='subTitle' and not cover:cost+=8
                if ft=='text' or ft=='table':
                    ladder=rules.get('title_pt',[30,28,26,24]) if k=='0' else rules.get('body_pt',[20,18,16])
                    if k in s.get('sizes',{}):
                        requested=s['sizes'][k]
                        if ('title_pt' if k=='0' else 'body_pt') in rules:
                            need(requested in ladder,'point override conflicts with template')
                        ladder=[requested]
                    def fits(pt):
                        if pt<minimum:return False
                        if ft=='text':return fit(content(b).splitlines(),box,pt)
                        rows=b['table']
                        return bool(rows and rows[0]) and all(fit([str(cell)],(0,0,box[2]/len(row),box[3]/len(rows)),pt)
                                                         for row in rows for cell in row)
                    pt=next((p for p in ladder if fits(p)),None)
                    if not pt:break
                    points[q]=pt
                    cost+=(ladder[0]-pt)*1.2
                if ft=='chart' and (box[2]<190*12700 or box[3]<130*12700):break
                if k in ratios:
                    ratio=box[2]/box[3]/ratios[k]
                    cost+=8*(1-min(ratio,1/ratio))
                if k!='0':cost+=.15*box[0]/d.size[0]*(len(keys)-keys.index(k))
            else:
                options.append(dict(layout=name,bind=dict(zip(keys,combo)),points=points,cost=round(cost,4)))
    need(options,'no safe layout for '+s['claim']+'; condense, reallocate, choose another permitted layout or report partial')
    options.sort(key=lambda o:(o['cost'],o['layout'],list(o['bind'].values())))
    return options[0],options[1:4]

def compile_plan(src,dest):
    c=read(src);base=src.parent
    need(c.get('mode','create')=='create','start with the target template; use paper.py edit for same-template work')
    c['mode']='create'
    d=Deck(base/c['base'])
    if d.order:need(c.get('replace_samples') is True,'confirm that target slides are examples')
    if c.get('starting_deck'):
        old=Deck(base/c['starting_deck'])
        if c.get('rules',{}).get('preserve_order'):
            need(len(old.order)==len(c['slides']),'page count changed')
        for s in c['slides']:
            ids=s['from_pages']
            need(all(type(i)==int and 1<=i<=len(old.order) for i in ids),'bad source page')
            for k,ref in s.get('reuse',{}).items():
                page,key=ref
                need(page in ids and k not in s['blocks'],'reuse must refer to mapped page and free block')
                val=text(slots(xml(old.d[old.order[page-1]]))[str(key)])
                need(val,'empty source text')
                s['blocks'][k]=val
    else:
        need(not any(s.get('reuse') or s.get('from_pages') for s in c['slides']),'missing starting_deck')
    for i,s in enumerate(c['slides'],1):
        s.setdefault('cover',i==1)
        if c.get('starting_deck') and not s['from_pages']:
            need(s.get('added') is True,'mark newly added page explicitly')
        if c.get('rules',{}).get('preserve_order'):
            need(s['from_pages']==[i],'source order changed')
        need(all(isinstance(k,str) for k in s['blocks']),'use named semantic keys')
        need(set(s.get('bind',{}))<=set(s['blocks']),'unknown semantic slot')
        chosen,others=choose(d,s,c,base)
        s.update(layout=chosen['layout'],points=chosen['points'],slots={q:s['blocks'][k] for k,q in chosen['bind'].items()},
                 decision=dict(selected=chosen,alternatives=others))
    need(dest.parent.resolve()==base.resolve(),'keep resolved plan beside input')
    need(not dest.exists(),'choose a new resolved plan path')
    save(dest,c)
    return c

def make(src,out):
    from lineage import audit_template
    resolved=src.with_name(out.name+'.resolved.json')
    c=compile_plan(src,resolved)
    summary=build(resolved,out)
    audit_template(resolved,out)
    return dict(summary,plan=str(resolved))

if __name__=='__main__':
    cmd=sys.argv[1];src=Path(sys.argv[2])
    if cmd=='inspect':r=inventory(src)
    elif cmd=='build':r=make(src,Path(sys.argv[3]))
    elif cmd=='resolve':r=compile_plan(src,Path(sys.argv[3]))
    else:raise SystemExit('inspect TEMPLATE | resolve PLAN RESOLVED | build PLAN NEW_DIR')
    print(json.dumps(r,ensure_ascii=False,indent=2))
