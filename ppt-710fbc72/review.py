"""Export a fresh PDF with installed Office tooling or inspect actual renderer PNGs."""
import argparse, json, shutil, subprocess, tempfile, sys
from pathlib import Path
from sources import need,read,save,norm,sha,pages
from package_io import Deck,xml,text,allx,MAIN

def audit(root):
    report=read(root/'audit.json')
    deck=root/'talk.pptx'
    need(sha(deck.read_bytes())==report['pptx_sha256'],'deck changed; rerun build')
    need(sha((root/'evidence.json').read_bytes())==report['evidence_sha256'],'evidence changed')
    d=Deck(deck);ev=read(root/'evidence.json')
    need(len(ev)==report['pages']==len(d.order),'page count mismatch')
    for n,(p,e) in enumerate(zip(d.order,ev),1):
        need(e['slide']==n and e['part']==p and sha(d.d[p])==e['slide_sha256'],'page identity')
        ns=d.related(p,'notesSlide')
        notes=d.d[ns[0]] if ns else None
        need((sha(notes) if ns else None)==e['notes_sha256'],'notes changed')
        need(norm(e['claim']) in norm(text(xml(d.d[p]))),'claim missing')
        if not e.get('notes_preserved'):
            for x in e['sources']:
                need(norm(x['quote']) in norm(text(xml(notes))),'changed citation')
        for obj in e['exhibits']:
            if obj['kind']=='chart':
                from chartdata import check_chart
                check_chart(d,p,obj)
    if report.get('diff_sha256'):
        need(sha((root/'diff.json').read_bytes())==report['diff_sha256'],'diff changed')
    return report,ev

def office(root):
    tool=shutil.which('soffice') or shutil.which('libreoffice')
    need(tool,'Office renderer unavailable; use installed alternative, keep status partial if no render')
    with tempfile.TemporaryDirectory() as tmp:
        base=Path(tmp)
        args=[tool,'-env:UserInstallation='+(base/'profile').resolve().as_uri(),'--headless',
              '--convert-to','pdf','--outdir',str(base),str((root/'talk.pptx').resolve())]
        r=subprocess.run(args,capture_output=True,timeout=110)
        need(r.returncode==0 and (base/'talk.pdf').is_file(),'Office conversion failed '+str(r.stderr[:500]))
        shutil.copyfile(base/'talk.pdf',root/'talk.pdf')
    return subprocess.check_output([tool,'--version'],timeout=10).decode(errors='replace').strip()

def raster(pdf,root):
    try:
        import pypdfium2 as pdfium
        with pdfium.PdfDocument(str(pdf)) as d:
            for n,p in enumerate(d,1):
                p.render(scale=1.6).to_pil().save(root/f'slide{n}.png')
    except ImportError:
        try:import fitz
        except ImportError:
            for n in range(1,len(pages(pdf))+1):
                subprocess.run(['pdftoppm','-f',str(n),'-l',str(n),'-singlefile','-r','126','-png',
                                str(pdf.resolve()),str((root/f'slide{n}').resolve())],check=True,timeout=45)
            return
        with fitz.open(pdf) as d:
            for n,p in enumerate(d,1):p.get_pixmap(matrix=fitz.Matrix(1.6,1.6)).save(root/f'slide{n}.png')

def review(root,renderer=None,pdf_renderer=None):
    from PIL import Image,ImageChops
    report,ev=audit(root)
    result=dict(case_id=report['case_id'],pptx_sha256=report['pptx_sha256'],pages=[],flags=list(report['manual_checks']))
    if not renderer:
        renderer=pdf_renderer or office(root)
        pdf=root/'talk.pdf';pages.cache_clear()
        extracted=pages(pdf)
        need(len(extracted)==len(ev),'PDF page count')
        result['pdf_sha256']=sha(pdf.read_bytes())
        if shutil.which('pdffonts'):
            result['fonts']=subprocess.run(['pdffonts',str(pdf)],capture_output=True,timeout=20).stdout.decode(errors='replace')
        raster(pdf,root)
        for n,(e,raw) in enumerate(zip(ev,extracted),1):
            flat=''.join(norm(raw).split())
            if ''.join(norm(e['claim']).split()) not in flat:
                result['flags'].append([n,'check rendered claim, font substitution or clipping'])
    result['renderer']=renderer
    need(len(list(root.glob('slide*.png')))==len(ev),'missing or stale preview')
    for n,e in enumerate(ev,1):
        p=root/f'slide{n}.png'
        with Image.open(p) as f: im=f.convert('RGB')
        bg=Image.new('RGB',im.size,im.getpixel((0,0)))
        ink=ImageChops.difference(im,bg).point(lambda x:255 if x>12 else 0).getbbox()
        need(ink,'blank page '+str(n))
        if min(ink[0],ink[1],im.width-ink[2],im.height-ink[3])<2:result['flags'].append([n,'review edges including intentional bleed'])
        result['pages'].append(dict(page=n,ink=ink,pixels=im.size,preview=p.name,sha256=sha(p.read_bytes())))
    result['status']='rendered_requires_visual_review'
    save(root/'render.json',result)
    return result

def check_case(case,folder):
    spec=read(case);doc=read(folder/'result.json')
    need(type(doc.get('case_id'))==type(spec['case_id']) and doc['case_id']==spec['case_id'],'case_id type or value')
    contract=spec.get('output_contract')
    if isinstance(contract,list) and all(isinstance(x,str) for x in contract):
        need(not set(contract)-set(doc),'required fields missing')
        return 'top-level names checked; inspect types and prose'
    if isinstance(contract,dict) and ('properties' in contract or 'required' in contract):
        try:
            import jsonschema
            need('"$ref"' not in json.dumps(contract),'resolve references offline before validation')
            jsonschema.validate(doc,contract)
            return 'schema checked; inspect files and scientific claims'
        except ImportError:
            need(not set(contract.get('required',[]))-set(doc),'required fields missing')
            return 'top-level required keys only; jsonschema unavailable'
    return 'manual check required for natural language contract'

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('root',type=Path)
    p.add_argument('--png-renderer',help='name and version of actual external renderer which wrote slide1.png etc.')
    p.add_argument('--pdf-renderer',help='name and version of actual external renderer which wrote talk.pdf')
    p.add_argument('--case',type=Path,help='instead check result.json under root against original case')
    a=p.parse_args()
    if a.case:print(check_case(a.case,a.root))
    else:
        try:r=review(a.root,a.png_renderer,a.pdf_renderer)
        except Exception as exc:
            if a.root.is_dir():save(a.root/'render.json',dict(status='incomplete',reason=str(exc)))
            raise
        print(r['status'],len(r['pages']),r['flags'])
