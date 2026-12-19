"""Read final files. No requested value is used as a measurement."""
import io,json,re,sys,os,math,subprocess,tempfile,shutil,hashlib
from pathlib import Path
from PIL import Image,ImageChops
from visual import compare,pixel_hash

def read(p):
    def unique(pairs):
        if len(pairs)!=len(dict(pairs)): raise ValueError('duplicate JSON key')
        return dict(pairs)
    return json.loads(Path(p).read_text(encoding='utf-8-sig'),object_pairs_hook=unique)

def save(p,obj):
    with tempfile.NamedTemporaryFile(dir=p.parent,delete=False,mode='w',encoding='utf8') as f:
        json.dump(obj,f,ensure_ascii=False,indent=2,allow_nan=False)
    Path(f.name).replace(p)

def check(req,value,ok):
    return {'required':req,'measured':value,'pass':bool(ok)}

def canonical(v):
    s=str(v).upper()
    return {'TIF':'TIFF','TIFF_LZW':'LZW','RAW':'NONE','ZIP':'DEFLATE',
            'TIFF_ADOBE_DEFLATE':'DEFLATE','GREY':'L','GRAY':'L','GRAYSCALE':'L','GREYSCALE':'L'}.get(s,s)

def tiff(p):
    with Image.open(io.BytesIO(p.read_bytes())) as im:
        im.load()
        tags=im.tag_v2
        scale={2:1,3:2.54}.get(tags.get(296))
        if im.format!='TIFF' or not scale: raise ValueError('invalid TIFF or resolution unit')
        x,y=[float(tags[k])*scale for k in (282,283)]
        comp={1:'NONE',5:'LZW',8:'DEFLATE',32946:'DEFLATE',32773:'PACKBITS',7:'JPEG'}.get(tags.get(259),'unknown')
        return dict(format=im.format,width_mm=im.width*25.4/x,height_mm=im.height*25.4/y,
                    pixels=[im.width,im.height],dpi=[x,y],compression=comp,color_mode=im.mode,
                    transparent='A' in im.getbands() and im.getchannel('A').getextrema()[0]<255,
                    photometric=tags.get(262),samples_per_pixel=tags.get(277),resolution_unit=tags.get(296),
                    bits_per_sample=list(tags.get(258,[])),pages=im.n_frames),im.copy()

def paint_mode(rgb,cmyk,gray):
    if rgb and cmyk: return 'mixed'
    return 'CMYK' if cmyk else 'RGB' if rgb else 'L' if gray else None

def transparent_in_page(channel, page_width, page_height):
    # A fractional final device pixel can include unpainted area outside the page.
    w = min(channel.width, max(1, math.floor(page_width + 1e-5)))
    h = min(channel.height, max(1, math.floor(page_height + 1e-5)))
    return channel.crop((0,0,w,h)).getextrema()[0] < 255

def pdf(p):
    try:
        import fitz
        if not hasattr(fitz,'open'): raise ImportError
    except ImportError:
        return pdf_alt(p)
    with fitz.open(str(p)) as doc:
        if not doc.is_pdf or doc.is_repaired: raise ValueError('damaged PDF')
        page=doc[0]
        draws=page.get_drawings()
        lines=[a['width'] for a in draws if a.get('color') and a.get('width') is not None]
        fonts=page.get_fonts(full=True)
        pix=page.get_pixmap(matrix=fitz.Matrix(2,2),alpha=False)
        image=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
        infos=page.get_image_info()
        pp=[min(i['width']*72/w,i['height']*72/h) for i in infos
            for w,h in [(math.hypot(*i['transform'][:2]),math.hypot(*i['transform'][2:4]))] if w and h]
        colors={len(a[k]) for a in draws for k in ('color','fill') if a.get(k)}
        colors.update(i.get('colorspace') for i in infos)
        colors.update(len(t['color']) for t in page.get_texttrace() if isinstance(t.get('color'),tuple))
        alpha=any(a.get(col) is not None and a.get(k) is not None and 0<a[k]<1 for a in draws
                  for k,col in [('stroke_opacity','color'),('fill_opacity','fill')])
        mask=page.get_pixmap(matrix=fitz.Matrix(2,2),alpha=True)
        channel=Image.frombytes('L',(mask.width,mask.height),mask.samples[3::4])
        alpha=alpha or transparent_in_page(channel,page.rect.width*2,page.rect.height*2)
        alpha=alpha or any(i[1] for i in page.get_images())
        return dict(format='PDF',pages=len(doc),width_mm=page.rect.width*25.4/72,height_mm=page.rect.height*25.4/72,
          vector=any(a.get('color') or any(i[0]!='re' for i in a['items']) for a in draws),
          paths=len(draws),min_line_width_pt=min(lines,default=None),
          color_mode=paint_mode(3 in colors,4 in colors,1 in colors),
          images=len(infos),image_ppi=pp,transparent=alpha,fonts=[i[3] for i in fonts],
          font_types=[i[2] for i in fonts],fonts_embedded=bool(fonts) and all(i[0] and doc.extract_font(i[0])[3] for i in fonts),
          text=page.get_text(),renderer='MuPDF'),image

def pdf_alt(p):
    from pypdf import PdfReader
    import pypdfium2 as pdfium
    doc=PdfReader(io.BytesIO(p.read_bytes()),strict=True)
    page=doc.pages[0]
    res=page['/Resources']
    fonts=[f.get_object() for f in res.get('/Font',{}).get_object().values()] if '/Font' in res else []
    desc=[f['/DescendantFonts'][0].get_object() if '/DescendantFonts' in f else f for f in fonts]
    def embedded(f):
        return '/FontDescriptor' in f and any(k in f['/FontDescriptor'] and f['/FontDescriptor'][k].get_data() for k in ('/FontFile','/FontFile2','/FontFile3'))
    ops=page.get_contents().operations
    widths=[]
    stack=[]
    width=1
    paths=0
    alpha=False
    matrix=(1,0,0,1)
    ppi=[]
    paints=set()
    image_spaces=set()
    curves=False
    for args,op in ops:
        if op==b'q': stack.append((width,matrix))
        if op==b'Q': width,matrix=stack.pop()
        if op==b'cm':
            a,b,c,d=matrix
            e,f,g,h=map(float,args[:4])
            matrix=(a*e+c*f,b*e+d*f,a*g+c*h,b*g+d*h)
        if op==b'Do':
            obj=res['/XObject'][args[0]]
            if obj['/Subtype']=='/Image':
                w,h=math.hypot(*matrix[:2]),math.hypot(*matrix[2:])
                if w and h: ppi.append(min(72*int(obj['/Width'])/w,72*int(obj['/Height'])/h))
                space=obj.get('/ColorSpace')
                if isinstance(space,list) and space[0]=='/Indexed': space=space[1]
                image_spaces.add(str(space))
        paints.add(op)
        if op in (b'l',b'c',b'y',b'v'): curves=True
        if op==b'w': width=float(args[0])
        if op in (b'S',b's',b'B',b'B*',b'b',b'b*'):
            widths.append(width*min(math.hypot(*matrix[:2]),math.hypot(*matrix[2:])))
        if op in (b'm',b're'): paths+=1
        if op==b'gs':
            gs=res['/ExtGState'][args[0]]
            alpha|=any(0<float(gs.get(k,1))<1 for k in ('/CA','/ca'))
    images=[v.get_object() for v in res['/XObject'].values() if v.get_object()['/Subtype']=='/Image'] if '/XObject' in res else []
    alpha|=any('/SMask' in x for x in images)
    with pdfium.PdfDocument(p.read_bytes()) as pdfdoc:
        img=pdfdoc[0].render(scale=2,fill_color=(255,255,255,0)).to_pil().convert('RGBA').copy()
        alpha|=transparent_in_page(img.getchannel('A'),*(2*x for x in pdfdoc[0].get_size()))
    color=paint_mode(bool(paints & {b'rg',b'RG'}) or '/DeviceRGB' in image_spaces,
                     bool(paints & {b'k',b'K'}) or '/DeviceCMYK' in image_spaces,
                     bool(paints & {b'g',b'G'}) or '/DeviceGray' in image_spaces)
    dims=[float(page.cropbox.width),float(page.cropbox.height)]
    if page.rotation%180: dims.reverse()
    return dict(format='PDF',pages=len(doc.pages),width_mm=dims[0]*25.4/72,
        height_mm=dims[1]*25.4/72,vector=bool(widths or (curves and paths>1)),paths=paths,
        image_ppi=ppi,color_mode=color,
        fonts=[str(x['/BaseFont']) for x in fonts],font_types=[str(x['/Subtype']) for x in desc],
        fonts_embedded=bool(desc) and all(embedded(x) for x in desc),min_line_width_pt=min(widths,default=None),
        text=page.extract_text(),images=len(images),transparent=alpha,renderer='PDFium'),img

def eps(p):
    s=p.read_bytes().decode('latin1')
    if not s.startswith('%!PS-Adobe') or 'EPSF-' not in s[:80]: raise ValueError('not EPS')
    def bbox(tag):
        m=re.search(r'^%%'+tag+r':\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)',s,re.M)
        return list(map(float,m.groups())) if m else None
    box=bbox('HiResBoundingBox') or bbox('BoundingBox')
    x,y,r,b=box
    body=s.split('%%EndProlog')[-1]
    widths=[float(t) for t in re.findall(r'^([\d.]+) setlinewidth',body,re.M)]
    names=re.findall(r'^/(\S+) [\d.]+ selectfont',body,re.M)
    from fontTools.agl import toUnicode
    groups=re.split(r'(?m)^/\S+ [\d.]+ selectfont',body)[1:]
    text='\n'.join(''.join(toUnicode(n) or '\ufffd' for n in re.findall(
        r'/(\S+)\s+glyphshow\b',line)) for line in groups)
    defined=re.findall(r'^\s*/FontName\s+/(\S+)',s,re.M)
    gs=next((shutil.which(k) for k in ['gs','gswin64c','gswin32c'] if shutil.which(k)),None)
    with tempfile.TemporaryDirectory() as d:
        out=Path(d)/'render.png'
        if gs: cmd=[gs,'-dSAFER','-dBATCH','-dNOPAUSE','-dEPSCrop','-sDEVICE=png16m','-r144','-sOutputFile='+str(out),str(p.resolve())]
        elif os.environ.get('ARTWORK_GS_JS'): cmd=['node',os.environ['ARTWORK_GS_JS'],str(p.resolve()),str(out)]
        else: raise RuntimeError('Ghostscript required to confirm EPS rendering')
        subprocess.run(cmd,check=True,capture_output=True,timeout=60)
        with Image.open(out) as im: img=im.copy()
    return dict(format='EPS',pages=1,width_mm=(r-x)*25.4/72,height_mm=(b-y)*25.4/72,
        bbox=box,integer_bbox=bbox('BoundingBox'),fonts=names,text=text,font_types=re.findall(r'/FontType\s+(\d+)',s),
        fonts_embedded=bool(names) and set(names)<=set(defined) and ('/sfnts' in s or '/CharStrings' in s),
        min_line_width_pt=min(widths,default=None),vector=bool(re.search(r'\b(?:lineto|curveto|l|c)\b',body)),
        color_mode=paint_mode('setrgbcolor' in body or 'colorimage' in body,'setcmykcolor' in body,'setgray' in body),
        images=len(re.findall(r'\b(?:colorimage|image|imagemask)\b',body)),transparent=False,renderer='Ghostscript' if gs else 'Ghostscript WASM'),img

def inspect_file(p,c,source=None):
    sig=p.read_bytes()[:12]
    parse=pdf if sig.startswith(b'%PDF') else eps if sig.startswith(b'%!PS') else tiff
    m,im=parse(p)
    rgba=im.convert('RGBA')
    flat=Image.new('RGB',rgba.size,'white')
    flat.paste(rgba,mask=rgba.getchannel('A'))
    bg=Image.new('RGB',flat.size,flat.getpixel((0,0)))
    diff=ImageChops.difference(flat,bg)
    ink=diff.point(lambda x:255 if x>10 else 0).getbbox()
    if ink:
        m['edge_clearance_px']=[ink[0],ink[1],im.width-ink[2],im.height-ink[3]]
    m.update(file_name=p.name,file_size_bytes=p.stat().st_size,ink_bbox=ink,render_px=list(im.size),
        sha256=hashlib.sha256(p.read_bytes()).hexdigest())
    checks={}
    def add(k,r,v,ok): checks[k]=check(r,v,ok)
    add('readable',True,True,True)
    add('nonblank',True,ink,bool(ink))
    if ink and c.get('allow_bleed') is not True:
        add('clear_edges','at least 1 rendered pixel',m['edge_clearance_px'],min(m['edge_clearance_px'])>=1)
    add('pages',1,m['pages'],m['pages']==1)
    add('format',c.get('format',p.suffix[1:]),m['format'],m['format']==canonical(c.get('format',p.suffix[1:])))
    aliases={'color_space':'color_mode','embed_fonts':'fonts_embedded','font_embedding':'fonts_embedded',
        'require_vector':'vector','vector_required':'vector','min_linewidth_pt':'min_line_width_pt',
        'max_bytes':'max_file_size_bytes','resolution_dpi':'dpi','transparency':'transparent'}
    ignore={'allow_bleed','format','allow_layout','background','tolerance_mm','case_id','notes','description'}
    for key,r in c.items():
        if key in ignore or r is None: continue
        k=aliases.get(key,key)
        v=m.get(k)
        ok=False
        if re.fullmatch(r'(width|height)_(mm|cm|in|pt)',k):
            dim,unit=k.split('_')
            scale={'mm':1,'cm':10,'in':25.4,'pt':25.4/72}[unit]
            v=m[dim+'_mm']/scale
            tol=float(c.get('tolerance_mm',12.71/min(m['dpi']) if 'dpi' in m else .01))
            ok=abs(v-float(r))*scale<=tol
        elif k=='dpi':
            if v: ok=all(abs(x-float(r))<.01 for x in v)
            elif m.get('image_ppi'): v=m['image_ppi']; ok=min(v)>=float(r)-.01
            elif m.get('images')==0 and m['vector']: v='vector only; no raster dpi'; ok=True
        elif k in ('max_file_size_bytes','max_file_size_mb','max_file_size_kb'):
            v=m['file_size_bytes']/{'max_file_size_bytes':1,'max_file_size_mb':1000000,'max_file_size_kb':1000}[k]
            ok=v<=float(r)
        elif k=='min_line_width_pt':
            if v is None and source and m['format']=='TIFF': v=source['artist_min_line_pt']
            ok=v is not None and v>=float(r)-1e-6
        elif k=='min_font_size_pt':
            v=source.get(k) if source else None
            ok=v is not None and v>=float(r)-1e-6
        elif k=='min_image_dpi':
            v=m.get('image_ppi')
            if source and source['source_min_ppi'] is not None:
                v=(v or [])+[source['source_min_ppi']]
            ok=bool(v) and min(v)>=float(r)-.01
        elif k=='forbid_type3':
            types=m.get('font_types')
            v=not any(str(t).strip('/').lower() in ('3','type3') for t in types) if types else None
            ok=v is not None and (not r or v)
        elif k=='allow_raster':
            v=m['images']>0 if 'images' in m else m['format']=='TIFF'
            ok=bool(r) or not v
        elif k=='font_family':
            v=m.get('fonts',[])
            if source and m['format']=='TIFF': v=source['resolved_families']
            ok=bool(v) and all(str(r).lower().replace(' ','') in f.lower().replace(' ','') for f in v)
        elif k=='required_text':
            v=m.get('text')
            ok=v is not None and all(t in v for t in r)
        elif k in ('color_mode','compression'): ok=v is not None and canonical(v)==canonical(r)
        elif k=='bits_per_sample':
            ok=bool(v) and (v==r if isinstance(r,list) else all(x==r for x in v))
        elif k in m: ok=v==r
        add(key,r,v,ok)
    if source:
        for k in ('min_font_size_pt','min_line_width_pt','min_linewidth_pt','font_family'):
            if k in checks and (k=='min_font_size_pt' or m['format']=='TIFF'):
                checks[k]['basis']='artist before rasterization; not a file property'
        info=source.get('flattening',{})
        if info.get('requested'):
            add('alpha_preservation','no unresolved alpha and acceptable local paint difference',info,info['ok'])
        elif source.get('partial_alpha') and m['format']=='EPS':
            add('alpha_preservation','precompose partial transparency before EPS export',source['partial_alpha'],False)
        if source['source_min_ppi'] is not None and c.get('dpi'):
            add('source_sampling_ppi',c['dpi'],source['source_min_ppi'],source['source_min_ppi']>=float(c['dpi'])-.01)
        add('visible_data',[],source['empty_panels'],not source['empty_panels'])
        add('text_overlap',[],source['text_collisions'],not source['text_collisions'])
        checks['visible_data']['basis']='prepared axes, indices starting at zero'
        checks['text_overlap']['basis']='source text boxes, intersection >=25% of smaller area'
        if m['format']=='TIFF':
            decoded=pixel_hash(im)
            add('decoded_pixels',source.get('pixel_hash'),decoded,decoded==source.get('pixel_hash'))
        else:
            match=compare(flat,source['reference']) if source.get('reference') else None
            add('render_match','missing ink <= max(8 pixels, 4% of reference)',match,match and match['ok'])
        add('text_outside',[],source['text_outside'],not source['text_outside'])
        missing=[s for s in source['warnings'] if 'missing from font' in s.lower() or 'glyph' in s.lower()]
        add('missing_glyphs',[],missing,not missing)
    return dict(file_name=p.name,checks=checks,measurements=m,source_diagnostics=source,
        all_pass=all(v['pass'] for v in checks.values()))

if __name__=='__main__':
    req,file,out=map(Path,sys.argv[1:])
    try: report=inspect_file(file,read(req))
    except Exception as e: report={'all_pass':False,'checks':{'readable':check(True,False,False)},'error':str(e)}
    save(out,report)
    sys.exit(0 if report['all_pass'] else 2)
