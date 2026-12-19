"""Synthetic interface exercise, never copy demo facts into a real case."""
from pathlib import Path
import sys,shutil
from pptx import Presentation
from pptx.util import Inches
from adapt import make
from sources import read,save,sha
from package_io import Deck,xml,allx,dump,find
from PIL import Image,ImageDraw

def chart(s):
    s['blocks']['2']={'alt':'Table 1. Median cooling time in minutes','chart':dict(
        kind='column',category='Sleeve',series='Median cooling time (min)',unit='min',
        rows=[dict(label=label,value=v,ref=0,row_quote=f'{label} {v} min')
              for label,v in [('Plain sleeve','12'),('Finned sleeve','9')]])}

def prepare(folder):
    folder.mkdir(parents=True)
    for name in ('example.json','example.txt'):
        shutil.copyfile(Path(__file__).with_name(name),folder/name)
    c=read(folder/'example.json')
    src=Presentation()
    for s in c['slides']:
        page=src.slides.add_slide(src.slide_layouts[1])
        page.shapes.title.text=s['claim']
        page.placeholders[1].text='\n'.join(s['blocks']['1'] if isinstance(s['blocks']['1'],list) else [s['blocks']['1']])
    src.save(str(folder/'original.pptx'))
    blank=Presentation();blank.save(str(folder/'plain.pptx'))
    blank.slide_width=Inches(13+1/3)
    blank.save(str(folder/'wide.pptx'))
    d=Deck(folder/'wide.pptx')
    for p in d.layouts+list(d.related('ppt/presentation.xml','slideMaster')):
        root=xml(d.d[p])
        for x in allx(root,'.//p:ph'):
            if x.get('type') not in ('sldNum','ftr','dt'):
                x.set('idx',str(30+int(x.get('idx','0'))))
        for x in allx(root,'.//a:xfrm/a:off'):
            x.set('x',str(round(int(x.get('x'))*4/3)))
        for x in allx(root,'.//a:xfrm/a:ext'):
            x.set('cx',str(round(int(x.get('cx'))*4/3)))
        d.d[p]=dump(root)
    t='ppt/theme/theme1.xml';root=xml(d.d[t])
    find(root,'.//a:accent1')[0].set('val','037575');d.d[t]=dump(root)
    d.write(folder/'target.pptx')
    save(folder/'case.json',dict(case_id=c['case_id'],output_contract=['case_id','status','editable_source','export_artifact','content_map','compliance_checks','exceptions']))
    return c

def examples(folder):
    c=prepare(folder)
    print(make(folder/'example.json',folder/'wide'))
    c['base']='plain.pptx'
    chart(c['slides'][2])
    save(folder/'chart.json',c)
    print(make(folder/'chart.json',folder/'chart'))
    c['base']='target.pptx'
    im=Image.new('RGB',(960,360),'white')
    pen=ImageDraw.Draw(im)
    for y,value,label in [(48,12,'Plain sleeve'),(198,9,'Finned sleeve')]:
        pen.text((10,y),label,fill='#172330',font_size=34)
        pen.rectangle((12,y+48,12+value*63,y+99),fill='#037575')
        pen.text((27+value*63,y+52),str(value)+' min',fill='#172330',font_size=32)
    pic=folder/'figure.png';im.save(pic)
    c['slides'][2]['blocks']['2']=dict(asset=pic.name,sha256=sha(pic.read_bytes()),alt='Table 1. Median cooling time',ref=0)
    save(folder/'image.json',c)
    print(make(folder/'image.json',folder/'image'))
    for name in ['wide','chart','image']:
        check=Presentation(str(folder/name/'talk.pptx'))
        assert len(check.slides)==4 and all(s.has_notes_slide for s in check.slides)
    print('Three local fixtures reopened. Render next.')

if __name__=='__main__':examples(Path(sys.argv[1]))
