"""Run only trusted case scripts in the provided isolated worker."""
import sys,json,math,os,io,warnings,hashlib,importlib.util,tempfile
from pathlib import Path
import matplotlib as mpl
mpl.use('Agg')
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.text import Text
from matplotlib import font_manager
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.collections import Collection
from matplotlib.image import AxesImage
from PIL import Image
from preflight import inspect_file,check,canonical,read,save
from composite import flatten
from visual import empty_panels, overlaps, reference, pixel_hash

def normalize(c):
    c=dict(c)
    for field in ('transparent','transparency','allow_raster','allow_bleed','allow_layout',
                  'vector','vector_required','require_vector','fonts_embedded','embed_fonts','forbid_type3'):
        if field in c and type(c[field]) is not bool:
            raise ValueError(field+' must be a JSON boolean')
    if 'required_text' in c and (not isinstance(c['required_text'],list) or not c['required_text']
                                 or not all(isinstance(t,str) and t.strip() for t in c['required_text'])):
        raise ValueError('required_text must be an array of nonempty strings')
    for a,k in [('resolution_dpi','dpi'),('color_space','color_mode'),('min_linewidth_pt','min_line_width_pt'),('transparency','transparent')]:
        if a in c:
            if k in c and c[k]!=c[a]: raise ValueError('conflicting '+k)
            c[k]=c[a]
    for dim in ('width','height'):
        target=dim+'_mm'
        for unit,factor in (('cm',10),('in',25.4),('pt',25.4/72)):
            key=dim+'_'+unit
            if key not in c: continue
            mm=float(c[key])*factor
            if target in c and not math.isclose(float(c[target]),mm,abs_tol=1e-7):
                raise ValueError('conflicting '+target)
            c[target]=mm
    return c

def inputs(c):
    name=c['file_name']
    if not isinstance(name,str) or not name.strip() or any(x in name for x in ('/','\\',':','\0')): raise ValueError('unsafe filename')
    fmt=canonical(c.get('format',Path(name).suffix[1:]))
    if fmt not in ('TIFF','EPS','PDF') or canonical(Path(name).suffix[1:])!=fmt:
        raise ValueError('format and suffix mismatch')
    return name,fmt

def geometry(fig,c):
    w,h=fig.get_size_inches()
    width=float(c.get('width_mm',25.4*w))/25.4
    height=float(c.get('height_mm',25.4*h))/25.4
    if 'height_mm' not in c: height=width*h/w
    if 'width_mm' not in c: width=height*w/h
    dpi=float(c.get('dpi',300))
    if not all(math.isfinite(t) and t>0 for t in (width,height,dpi)) or width*height*dpi*dpi>120000000:
        raise ValueError('invalid dimensions or excessive raster, review manually')
    return width,height,dpi

def prepare(fig,c,fmt):
    w,h,dpi=geometry(fig,c)
    if fmt=='TIFF': w,h=[(round(t*dpi)+1e-6)/dpi for t in (w,h)]
    fig.set_size_inches(w,h,forward=False)
    fig.set_dpi(dpi if fmt=='TIFF' else min(dpi,144))
    can=FigureCanvasAgg(fig)
    floor=float(c.get('min_line_width_pt',0))
    widths=[]
    for ax in fig.axes:
        ax.get_xticklabels(); ax.get_yticklabels()
        if floor>0: ax.tick_params(which='both',width=max(floor,mpl.rcParams['xtick.major.width'],mpl.rcParams['ytick.major.width']))
    for a in fig.findobj():
        if not a.get_visible(): continue
        if isinstance(a,Text):
            if c.get('font_family'): a.set_fontfamily(c['font_family'])
            a.set_fontsize(max(a.get_fontsize(),float(c.get('min_font_size_pt',0))))
        if isinstance(a,(Line2D,Patch)) and a.get_linewidth()>0:
            a.set_linewidth(max(floor,a.get_linewidth()))
            if isinstance(a,Line2D) and a.get_markeredgewidth()>0: a.set_markeredgewidth(max(floor,a.get_markeredgewidth()))
            widths.append(a.get_linewidth())
        if isinstance(a,Collection):
            vals=[max(float(x),floor) if x>0 else 0 for x in a.get_linewidths()]
            if vals: a.set_linewidth(vals)
            widths.extend(x for x in vals if x>0)
    def visible_text():
        inactive=set()
        for ax in fig.axes:
            for axis in (ax.xaxis,ax.yaxis):
                all_labels={t for tick in axis.majorTicks+axis.minorTicks for t in (tick.label1,tick.label2)}
                low,high=sorted(axis.get_view_interval())
                tol=(high-low)*1e-10
                shown={label for tick in axis.majorTicks+axis.minorTicks
                       if ax.get_visible() and ax.axison and axis.get_visible() and tick.get_visible()
                       and low-tol<=tick.get_loc()<=high+tol for label in (tick.label1,tick.label2)}
                inactive.update(all_labels-shown)
        return [t for t in fig.findobj(Text) if t not in inactive and t.get_visible() and t.get_text().strip()
                and (t.axes is None or t.axes.get_visible())]
    def bounds():
        can.draw()
        renderer=can.get_renderer()
        frame=fig.bbox
        bad=[]
        for t in visible_text():
            if not t.get_visible() or not t.get_text().strip() or (t.axes and not t.axes.get_visible()): continue
            b=t.get_window_extent(renderer)
            if b.width and b.height and (b.x0<-.2 or b.y0<-.2 or b.x1>frame.width+.2 or b.y1>frame.height+.2):
                bad.append(t.get_text())
        return bad
    bad=bounds()
    if bad and c.get('allow_layout',True):
        fig.tight_layout(pad=.95)
        bad=bounds()
    ppi=[]
    for im in fig.findobj(AxesImage):
        if im.get_visible():
            b=im.get_window_extent(can.get_renderer())
            rows,cols=im.get_array().shape[:2]
            if b.width and b.height: ppi.append(min(cols*fig.dpi/abs(b.width),rows*fig.dpi/abs(b.height)))
    texts=visible_text()
    families=sorted({font_manager.get_font(font_manager.findfont(t.get_fontproperties())).family_name for t in texts})
    partial=sum(1 for a in fig.findobj() if a.get_visible() and isinstance(a.get_alpha(),(float,int)) and 0<a.get_alpha()<1)
    return dpi,dict(text_collisions=overlaps(texts,can.get_renderer()),
                    empty_panels=empty_panels(fig),resolved_families=families,partial_alpha=partial,min_font_size_pt=min((float(t.get_fontsize()) for t in texts),default=None),text_outside=bad,artist_min_line_pt=min(widths,default=None),source_min_ppi=min(ppi,default=None))

def export(fig,p,c,fmt,dpi):
    transparent=c.get('transparent',False)
    opts=dict(dpi=dpi,transparent=transparent,facecolor='none' if transparent else c.get('background','white'))
    if fmt=='TIFF':
        buf=io.BytesIO()
        fig.savefig(buf,format='png',**opts)
        buf.seek(0)
        mode=c.get('color_mode','RGBA' if transparent else 'RGB').upper()
        mode={'GRAYSCALE':'L','GRAY':'L','GREYSCALE':'L','GREY':'L'}.get(mode,mode)
        if mode not in ('L','RGB','RGBA','CMYK'): raise ValueError('unsupported color mode')
        comp={'lzw':'tiff_lzw','tiff_lzw':'tiff_lzw','none':'raw','raw':'raw','zip':'tiff_adobe_deflate','deflate':'tiff_adobe_deflate','packbits':'packbits','tiff_adobe_deflate':'tiff_adobe_deflate'}[str(c.get('compression','lzw')).lower()]
        with Image.open(buf) as im:
            if mode in ('RGB','L','CMYK') and im.mode=='RGBA':
                base=Image.new('RGB',im.size,c.get('background','white'))
                base.paste(im,mask=im.getchannel('A'))
                im=base
            encoded=io.BytesIO()
            pixels=im.convert(mode)
            digest=pixel_hash(pixels)
            pixels.save(encoded,format='TIFF',dpi=(dpi,dpi),compression=comp)
        p.write_bytes(encoded.getvalue())
        return digest
    else:
        fig.savefig(p,format=fmt.lower(),**opts)

def run(req,script,dest):
    c=normalize(read(req))
    name,fmt=inputs(c)
    dest.mkdir(parents=True,exist_ok=True)
    p=dest/name
    if p.exists() or (dest/'preflight.json').exists(): raise FileExistsError('use a clean output directory')
    if p.is_symlink() or p.resolve() in (req.resolve(),script.resolve()): raise ValueError('unsafe output')
    with tempfile.TemporaryDirectory(dir=dest) as d, warnings.catch_warnings(record=True) as notes:
        warnings.simplefilter('always')
        spec=importlib.util.spec_from_file_location('case_artwork',script)
        module=importlib.util.module_from_spec(spec)
        sys.path.insert(0,str(script.resolve().parent))
        try:
            with mpl.rc_context():
                previous=Path.cwd()
                try:
                    os.chdir(script.resolve().parent)
                    spec.loader.exec_module(module)
                    mpl.rcParams.update({'pdf.fonttype':42,'ps.fonttype':42,'pdf.use14corefonts':False,
                        'ps.useafm':False,'savefig.bbox':None,'text.usetex':False})
                    fig=module.make_figure()
                finally:
                    os.chdir(previous)
                mpl.rcParams.update({'pdf.fonttype':42,'ps.fonttype':42,'pdf.use14corefonts':False,
                                     'ps.useafm':False,'savefig.bbox':None})
                dpi,source=prepare(fig,c,fmt)
                source['flattening']=flatten(fig,fmt,c)
                tmp=Path(d)/name
                if fmt!='TIFF':
                    source['reference']=reference(fig,c)
                digest=export(fig,tmp,c,fmt,dpi)
                if digest:
                    source['pixel_hash']=digest
                import matplotlib.pyplot as plt
                plt.close(fig)
        finally: sys.path.pop(0)
        source['warnings']=sorted(set(str(n.message) for n in notes))
        report=inspect_file(tmp,c,source)
        report['inputs']={k:hashlib.sha256(v.read_bytes()).hexdigest() for k,v in [('requirements',req),('plot',script)]}
        tmp.replace(p)
        save(dest/'preflight.json',report)
        return report

if __name__=='__main__':
    req,script,dest=map(Path,sys.argv[1:])
    try:
        report=run(req,script,dest)
    except Exception as e:
        dest.mkdir(exist_ok=True,parents=True)
        if not (dest/'preflight.json').exists():
            save(dest/'preflight.json',{'all_pass':False,'checks':{'export':check('readable file',None,False)},'error':str(e)})
        raise
    print(json.dumps({'file':report['file_name'],'all_pass':report['all_pass'],'failed':[k for k,v in report['checks'].items() if not v['pass']]}))
    sys.exit(0 if report['all_pass'] else 2)
