"""Model plate + immutable label ledger -> pixel-checked PNG. Python 3.9+, Pillow >=10."""
from pathlib import Path
from functools import lru_cache
from itertools import groupby
from hashlib import sha256
from PIL import Image, ImageDraw, ImageFont, ImageChops, ImageColor
from delivery import strict
import json,sys,math,tempfile

def require(ok,msg):
    if not ok: raise ValueError(msg)

def digest(p): return sha256(Path(p).read_bytes()).hexdigest()
def read(p): return strict(Path(p).read_text(encoding='utf-8-sig'))

@lru_cache(256)
def font(path,size): return ImageFont.truetype(path,size)
@lru_cache(8192)
def supports(path,c):
    f=font(path,40)
    def sig(ch):
        m=f.getmask(ch)
        return m.size,bytes(m)
    return c==" " or (bool(f.getmask(c).getbbox()) and sig(c)!=sig(chr(0x10ffff)))

def raster(text,paths,size,color):
    def choose(c):
        for p in paths:
            if supports(p,c): return p
        raise ValueError('missing glyph U+%04X'%ord(c))
    runs=[]
    x=0
    for path,chars in groupby(text,choose):
        s=''.join(chars)
        f=font(path,size)
        runs.append((round(x),s,f))
        x+=f.getlength(s)
    pad=3*size
    mask=Image.new('L',(math.ceil(x)+2*pad,2*pad))
    d=ImageDraw.Draw(mask)
    for dx,s,f in runs: d.text((dx+pad,pad),s,255,font=f,anchor='ls')
    box=mask.getbbox()
    require(box is not None,'empty ink')
    mask=mask.crop(box)
    tile=Image.new('RGBA',mask.size,color)
    tile.putalpha(mask)
    return tile,[f.getname() for _,_,f in runs]

def overlap(a,b,gap=0):
    return a[0]<b[2]+gap and b[0]<a[2]+gap and a[1]<b[3]+gap and b[1]<a[3]+gap

def build(source,plate,ledger,plan):
    w,h=source.size
    labels=ledger['labels']
    ids=[a['id'] for a in labels]
    config=plan['layout']
    langs=plan['languages']
    gap=plan.get('gap',4)
    floor=ledger['min_px']
    require(ids and len(ids)==len(set(ids)),'duplicate or empty labels')
    require(set(config)==set(ids),'layout ID mismatch')
    require(langs==ledger["languages"] and langs in (["en"],["zh"],["zh","en"],["en","zh"]),'language version')
    require(type(gap)==int and gap>=ledger.get('min_gap',2) and floor>0,'minimum spacing')
    require(source.size==plate.size,'plate size')
    def rect(b):
        require(len(b)==4 and all(type(v)==int for v in b) and 0<=b[0]<b[2]<=w and 0<=b[1]<b[3]<=h,'bad rectangle')
        return tuple(b)
    def fill(mask,b):
        x,y,r,t=rect(b)
        ImageDraw.Draw(mask).rectangle((x,y,r-1,t-1),fill=255)
    locked=Image.new('L',(w,h))
    erase=Image.new('L',(w,h))
    for b in ledger['protect']: fill(locked,b)
    for a in labels:
        for b in a['erase']:
            fill(erase,b)
            require(source.crop(b).tobytes()!=plate.crop(b).tobytes(),'unchanged erase region')
    require(not ImageChops.multiply(locked,erase).getbbox(),'erase overlaps protected area')
    out=Image.composite(plate,source,erase)
    # Optional color calibration for verified uniform panels only.
    for label in labels:
        if 'flat_rgb' not in label: continue
        rgb=ImageColor.getrgb(label['flat_rgb'])
        require(len(rgb)==3,'opaque flat background required')
        for b in label['erase']:
            x,y,r,t=b
            strips=[(x-1,y-1,r+1,y),(x-1,t,r+1,t+1),(x-1,y,x,t),(r,y,r+1,t)]
            for strip in strips:
                extrema=source.crop(rect(strip)).getextrema()
                require(all(lo==hi==v for (lo,hi),v in zip(extrema,(*rgb,255))),'nonuniform source rim')
            extrema=plate.crop(b).getextrema()
            require(extrema[3]==(255,255) and all(v-8<=lo<=hi<=v+8 for (lo,hi),v in zip(extrema,rgb)),'plate has texture or old ink')
            out.paste((*rgb,255),b)
    def options(a):
        key=a['id']
        cfg=config[key]
        paths=cfg['fonts']
        color=cfg['color']
        require(len(ImageColor.getrgb(color))==3,'RGB ink required')
        rows=[]
        for lang in langs:
            expected=a['text'][lang]
            parts=cfg.get('lines',{}).get(lang,[expected])
            require(parts and all(isinstance(x,str) and x.strip() for x in parts) and len(''.join(parts))==len(expected),'missing content')
            require([c for c in ''.join(parts) if c.isalnum()]==[c for c in expected if c.isalnum()],'character or subscript changed')
            require(''.join(parts)==expected,'exact Unicode mismatch')
            allowed_breaks=a.get("breaks",{}).get(lang,[])
            require(all(sum(map(len,parts[:j])) in allowed_breaks for j in range(1,len(parts))),'unauthorized split')
            rows.extend((lang,s) for s in parts)
        for size in range(cfg['px'],floor-1,-1):
            tiles=[raster(s,paths,size,color) for _,s in rows]
            linegap=max(gap,math.ceil(size*.23))
            height=sum(t.height for t,_ in tiles)+(len(tiles)-1)*linegap
            for area in a['areas']:
                l,t,r,b=rect(area)
                if height+2*gap>b-t: continue
                y=(b+t-height)//2
                trial=[]
                for (lang,s),(tile,names) in zip(rows,tiles):
                    x=(l+r-tile.width)//2
                    box=(x,y,x+tile.width,y+tile.height)
                    if x<l+gap or box[2]>r-gap: break
                    if locked.crop((max(0,x-gap),y-gap,box[2]+gap,box[3]+gap)).getbbox(): break
                    trial.append((dict(id=key,lang=lang,text=s,px=size,box=box,fonts=names,color=color),tile))
                    y+=tile.height+linegap
                if len(trial)==len(rows): yield trial
    chosen=[]
    steps=0
    def place(i):
        nonlocal steps
        if i==len(labels): return True
        a=labels[i]
        if a.get('action')=='delete':
            require(a.get('erase') and a.get('old','').strip() and a.get('basis','').strip()
                    and not a.get('text') and config[a['id']]=={},'deletion requires explicit old text, basis and empty layout')
            return place(i+1)
        require(a.get('action','replace')=='replace','unknown operation')
        for trial in options(labels[i]):
            steps+=1
            require(steps<=3000,'search limit: narrow candidate areas')
            if any(overlap(z[0]['box'],w[0]['box'],gap) for z in trial for w in chosen): continue
            chosen.extend(trial)
            if place(i+1): return True
            del chosen[-len(trial):]
        return False
    require(place(0),'no safe fit: supply approved breaks or another area')
    allowed=erase.copy()
    for info,tile in chosen:
        old=out.crop(info['box'])
        out.alpha_composite(tile,info['box'][:2])
        new=out.crop(info['box'])
        require(any(ImageChops.difference(x,y).getbbox() for x,y in zip(old.split(),new.split())),'invisible text')
        allowed.paste(ImageChops.lighter(allowed.crop(info['box']),tile.getchannel('A').point(lambda v:255 if v else 0)),info['box'])
    audit=[info for info,_ in chosen]
    return out,audit,allowed

def check_pixels(src,final,allowed):
    require(src.size==final.size,'size')
    outside=ImageChops.invert(allowed)
    for a,b in zip(src.split(),final.split()):
        require(not ImageChops.multiply(ImageChops.difference(a,b),outside).getbbox(),'outside edit')

def run(source,plate,ledger,plan,dest):
    spec,layout=read(ledger),read(plan)
    src=Image.open(source).convert('RGBA')
    bg=Image.open(plate).convert('RGBA')
    require(src.size==bg.size,'register model plate to source')
    img,audit,allowed=build(src,bg,spec,layout)
    dest=Path(dest)
    require(not dest.exists(),'new output directory required')
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        d=Path(tmp)/'stage'
        d.mkdir()
        img.save(d/'figure.png')
        saved=Image.open(d/'figure.png').convert('RGBA')
        check_pixels(src,saved,allowed)
        require(saved.tobytes()==img.tobytes(),'PNG round trip')
        evidence=dict(lines=audit,source=digest(source),plate=digest(plate),ledger=digest(ledger),
                      plan=digest(plan),figure=digest(d/'figure.png'),outside_changed_pixels=0,
                      fonts={k:digest(k) for v in layout['layout'].values() for k in v.get('fonts',[])},
                      visual_check='pending',model_reference=layout.get('model_reference'))
        evidence['checks']=[]
        for a in spec['labels']:
            delete=a.get('action')=='delete'
            lines=[x for x in audit if x['id']==a['id']]
            expected={} if delete else {k:a['text'][k] for k in spec['languages']}
            actual={k:''.join(x['text'] for x in lines if x['lang']==k) for k in expected}
            require(actual==expected and (not delete or not lines),'placement mismatch')
            evidence['checks'].append(dict(id=a['id'],old=a.get('old'),basis=a.get('basis'),
                action=a.get('action','replace'),erase=a['erase'],expected=expected,
                typeset=actual,visual_check='pending'))
        (d/'labels_check.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf8')
        d.rename(dest)
if __name__=='__main__': run(*sys.argv[1:])
