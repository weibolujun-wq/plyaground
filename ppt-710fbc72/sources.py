"""Source indexing, on-page quote checks and numerical consistency."""
import hashlib, json, re, unicodedata
from pathlib import Path
from functools import lru_cache

def need(ok,why):
    if not ok: raise ValueError(why)

def read(p):
    def unique(rows):
        need(len(dict(rows))==len(rows),'duplicate key in '+str(p))
        return dict(rows)
    return json.loads(Path(p).read_text(encoding='utf-8-sig'),object_pairs_hook=unique,
                      parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))

def save(p,x):
    Path(p).write_text(json.dumps(x,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')

def sha(data): return hashlib.sha256(data).hexdigest()
def norm(s):
    return re.sub(r'\s+',' ',unicodedata.normalize('NFC',s).replace('−','-').replace('\u00ad','')).strip()

@lru_cache(8)
def pages(path):
    path=Path(path)
    if path.suffix.lower()=='.pptx':
        from package_io import Deck,xml,text
        d=Deck(path)
        return [text(xml(d.d[p])) for p in d.order]
    if path.suffix.lower()=='.pdf':
        try:
            from pypdf import PdfReader
            doc=PdfReader(path)
            need(not doc.is_encrypted,'encrypted source: request authorized unlocked copy')
            return [p.extract_text() or '' for p in doc.pages]
        except ImportError:
            try: import fitz
            except ImportError:
                import subprocess
                pdf=subprocess.check_output(['pdftotext','-layout','-enc','UTF-8',str(path.resolve()),'-'],timeout=50)
                return pdf.decode('utf8').removesuffix('\f').split('\f')
            with fitz.open(path) as doc:
                need(not doc.needs_pass,'encrypted PDF')
                return [p.get_text() for p in doc]
    return path.read_text(encoding='utf-8-sig').replace('\n---PAGE---\n','\f').split('\f')

def crop(path,page,box):
    """Crop from the actual cited page. Coordinates are fractions from top left."""
    from PIL import Image
    from io import BytesIO
    x,y,u,v=box
    need(0<=x<u<=1 and 0<=y<v<=1,'bad crop box')
    need(path.suffix.lower()=='.pdf','crop needs source PDF')
    try:
        import pypdfium2 as pdfium
        with pdfium.PdfDocument(str(path)) as pdf:
            im=pdf[page-1].render(scale=3).to_pil().copy()
    except ImportError:
        try:
            import fitz
            with fitz.open(path) as pdf:
                px=pdf[page-1].get_pixmap(matrix=fitz.Matrix(3,3),alpha=False)
                im=Image.frombytes('RGB',(px.width,px.height),px.samples)
        except ImportError:
            import subprocess
            raw=subprocess.check_output(['pdftoppm','-f',str(page),'-l',str(page),'-singlefile','-r','216','-png',str(path.resolve())],timeout=45)
            with Image.open(BytesIO(raw)) as src:im=src.copy()
    buf=BytesIO()
    im=im.crop((round(x*im.width),round(y*im.height),round(u*im.width),round(v*im.height)))
    im.save(buf,'PNG')
    return buf.getvalue(),im.size

number=re.compile(r'(?<![a-zA-Z0-9])[-+]?(?:\d+(?:[.,]\d+)*|\.\d+)(?:[eE][-+]?\d+)?(?:\s?(?:%|‰|°C|°F|µm|μm|nm|mm|cm|km|mg|kg|mL|ml|ms|Hz|MPa|kPa|Pa|mV|mA|mol|min|s|g|m|K|V|h)(?![a-zA-Z]))?')
def values(s): return {x.replace(' ','') for x in number.findall(norm(s))}
def content(b):
    if isinstance(b,str): return b
    if isinstance(b,list):return '\n'.join(b)
    if 'table' in b:return '\n'.join(' '.join(map(str,r)) for r in b['table'])
    return b['alt']

def verify(plan,base):
    pages.cache_clear()
    slides=plan['slides']
    need(plan.get('case_id') not in (None,'') and plan['audience'].strip(),'case and audience')
    need(len(slides)>0 and len(slides)<=plan['max_slides'],'slide budget')
    if 'exact_slides' in plan: need(len(slides)==plan['exact_slides'],'exact slide count')
    need(all(type(s['seconds']) is int and s['seconds']>0 for s in slides),'timing')
    need(sum(s['seconds'] for s in slides)<=plan['seconds'],'time budget')
    out=[]
    for i,s in enumerate(slides,1):
        prefix='slide '+str(i)+' '
        blocks=s['slots']
        visible='\n'.join(map(content,blocks.values()))
        need(s['claim'].strip() and norm(s['claim']) in norm(visible),prefix+'claim must appear on slide')
        need(s['role'].strip() and s['cue'].strip() and s['bridge'].strip(),prefix+'missing speaking cues')
        need(norm(s['cue']) not in norm(visible),prefix+'cue just repeats slide')
        need(s['evidence'],prefix+'missing evidence')
        refs=[]
        for e in s['evidence']:
            p=base/e['source']
            raw=pages(p)
            j=e['page']
            need(type(j) is int and 1<=j<=len(raw),prefix+'page out of range')
            q=norm(e['quote'])
            need(q and q in norm(raw[j-1]),prefix+'quote absent from cited page')
            need(e['locator'].strip() and e['kind'] in ['result','method','context','limitation','schematic','prior','question'],prefix+'evidence classification')
            if e.get('label'):
                need(norm(e['label']) in q,prefix+'label absent in quote')
            refs.append(dict(e,sha256=sha(p.read_bytes())))
        if s['role']=='result':
            need(any(e['kind']=='result' for e in refs),prefix+'no primary result')
        for b in blocks.values():
            if isinstance(b,dict) and 'crop' in b:
                k=b['ref']
                need(type(k) is int and 0<=k<len(refs) and refs[k].get('label'),prefix+'unlinked crop')
                need(norm(refs[k]['label']) in norm(b['alt']),prefix+'figure identity')
        evidence='\n'.join(e['quote'] for e in refs)
        for b in blocks.values():
            if not isinstance(b,dict) or 'table' not in b:continue
            need(len(set(norm(str(row[0])) for row in b['table'][1:]))==len(b['table'])-1,prefix+'duplicate table row labels')
            rows=b['table'][1:]
            anchors=b.get('row_quotes',[])
            need(len(rows)==len(anchors),prefix+'one exact source excerpt per data row')
            for row,q in zip(rows,anchors):
                need(norm(q) and any(norm(q) in norm(r['quote']) for r in refs),prefix+'row evidence absent')
                need(norm(str(row[0])).casefold() in norm(q).casefold(),prefix+'row label mismatch')
                need(values(' '.join(map(str,row)))<=values(q),prefix+'row value mismatch')
        narrative=visible+'\n'+s['cue']+'\n'+s['bridge']+'\n'+s.get('limit','')
        for tag in re.findall(r'(?:Fig(?:ure)?\.?|Table|Eq\.?|图|表)\s*\d+[A-Za-z]?',norm(narrative)):
            need(re.search(re.escape(tag)+r'(?![0-9A-Za-z])',norm(evidence)),prefix+'uncited figure/table '+tag)
        unknown=values(narrative)-values(evidence)
        need(not unknown,prefix+'unmatched values or units '+str(sorted(unknown)))
        out.append(dict(slide=i,claim=s['claim'],role=s['role'],seconds=s['seconds'],sources=refs,
                        caveat=s.get('limit',''),cue=s['cue'],bridge=s['bridge'],visible=visible,
                        numerical_tokens=sorted(values(narrative))))
    return out
