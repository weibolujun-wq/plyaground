"""PPTX package operations. Input must be a trusted, macro-free OOXML file."""
import posixpath as pos, zipfile, re
from copy import deepcopy
from pathlib import Path
from lxml import etree as E
from sources import need,sha

R='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
NS=dict(p='http://schemas.openxmlformats.org/presentationml/2006/main',
 a='http://schemas.openxmlformats.org/drawingml/2006/main',r=R,
 rel='http://schemas.openxmlformats.org/package/2006/relationships',
 ct='http://schemas.openxmlformats.org/package/2006/content-types')
MAIN='ppt/presentation.xml'
CT='[Content_Types].xml'
def tag(s):
    a,b=s.split(':')
    return '{'+NS[a]+'}'+b
def node(s,**kw):return E.Element(tag(s),{k:str(v) for k,v in kw.items()})
def add(parent,s,**kw):
    a=node(s,**kw);parent.append(a);return a
def find(x,s):return x.find(s,NS)
def allx(x,s):return x.findall(s,NS)
def xml(data):return E.fromstring(data,E.XMLParser(load_dtd=False,resolve_entities=False,no_network=True))
def dump(x):return E.tostring(x,encoding='UTF-8',xml_declaration=True,standalone=True)
def relname(p):return pos.join(pos.dirname(p),'_rels',pos.basename(p)+'.rels')
def target(p,t):return pos.normpath(pos.join(pos.dirname(p),t)).lstrip('/')
def text(x):return '\n'.join(''.join(p.itertext()).strip() for p in allx(x,'.//a:p')).strip()
def ph(x):return find(x,'p:nvSpPr/p:nvPr/p:ph')
def slot(x):
    t=ph(x)
    return t.get('idx','0') if t is not None else '#'+find(x,'p:nvSpPr/p:cNvPr').get('id')
def kind(x):return ph(x).get('type','obj') if ph(x) is not None else 'shape'
def slots(root):
    out={}
    for x in allx(root,'p:cSld/p:spTree/p:sp'):
        key=slot(x)
        need(key not in out,'ambiguous slot '+key)
        out[key]=x
    return out
def frame(x):
    t=find(x,'p:spPr/a:xfrm')
    if t is None:return None
    off,ext=find(t,'a:off'),find(t,'a:ext')
    if off is None or ext is None:return None
    return [int(off.get('x')),int(off.get('y')),int(ext.get('cx')),int(ext.get('cy'))]

class Deck:
    def __init__(self,path):
        with zipfile.ZipFile(path) as z:
            need(len(z.namelist())==len(set(z.namelist())) and not z.testzip(),'corrupt archive')
            self.d={n:z.read(n) for n in z.namelist() if not n.endswith('/')}
        need(not any('vbaproject' in k.lower() or '_xmlsignatures/' in k for k in self.d),'use unsigned macro-free copy')
        self.root=xml(self.d[MAIN]);self.ct=xml(self.d[CT])
        self.rels={}
        self.size=[int(find(self.root,'p:sldSz').get(i)) for i in ('cx','cy')]
        self.ids=find(self.root,'p:sldIdLst')
        if self.ids is None:
            self.ids=node('p:sldIdLst');find(self.root,'p:sldSz').addprevious(self.ids)
        self.order=[self.get(MAIN,x.get(tag('r:id'))) for x in self.ids]
        self.layouts=sorted(p for p in self.d if re.fullmatch('ppt/slideLayouts/[^/]+[.]xml',p))
    def rel(self,p):
        if p not in self.rels:
            name=relname(p)
            self.rels[p]=xml(self.d[name]) if name in self.d else node('rel:Relationships')
        return self.rels[p]
    def link(self,p,dest,k):
        root=self.rel(p)
        used={x.get('Id') for x in root}
        rid=next('rId'+str(i) for i in range(1,len(used)+2) if 'rId'+str(i) not in used)
        add(root,'rel:Relationship',Id=rid,Type=R+'/'+k,Target=pos.relpath(dest,pos.dirname(p)))
        return rid
    def get(self,p,rid):
        return next(target(p,x.get('Target')) for x in self.rel(p) if x.get('Id')==rid)
    def related(self,p,k):
        return [target(p,x.get('Target')) for x in self.rel(p) if x.get('Type').endswith('/'+k)]
    def put(self,path,root,kind):
        self.d[path]=dump(root)
        if not any(t.get('PartName')=='/'+path for t in self.ct):
            add(self.ct,'ct:Override',PartName='/'+path,ContentType='application/vnd.openxmlformats-officedocument.presentationml.'+kind+'+xml')
    def boxes(self,layout):
        master=self.related(layout,'slideMaster')[0]
        ms=slots(xml(self.d[master]))
        result={}
        for key,x in slots(xml(self.d[layout])).items():
            if ph(x) is None:continue
            role=kind(x); match={'ctrTitle':'title','subTitle':'body','obj':'body','pic':'body','tbl':'body','chart':'body','media':'body'}.get(role,role)
            box=frame(x) or next((frame(a) for a in ms.values() if kind(a)==match),None)
            result[key]=(role,box)
        return result
    def inventory(self):
        def point(box):return [round(x/12700,1) for x in box] if box else None
        return dict(points=point(self.size),layouts={pos.basename(l):dict(name=find(xml(self.d[l]),'p:cSld').get('name'),
            slots={k:[role,point(b)] for k,(role,b) in self.boxes(l).items()}) for l in self.layouts},
            slides=[dict(page=i,layout=pos.basename(self.related(p,'slideLayout')[0]),
                shapes={k:[kind(v),text(v),point(frame(v))] for k,v in slots(xml(self.d[p])).items()}) for i,p in enumerate(self.order,1)])
    def new(self,layout):
        need(layout in self.layouts,'unknown layout')
        i=1
        while 'ppt/slides/slide%d.xml'%i in self.d:i+=1
        p='ppt/slides/slide%d.xml'%i
        rid=self.link(MAIN,p,'slide')
        ident=max([255]+[int(x.get('id')) for x in self.ids])+1
        add(self.ids,'p:sldId',id=ident).set(tag('r:id'),rid)
        self.link(p,layout,'slideLayout')
        root=E.Element(tag('p:sld'),nsmap={k:NS[k] for k in ('a','p','r')})
        tree=add(add(root,'p:cSld'),'p:spTree')
        group=add(tree,'p:nvGrpSpPr')
        add(group,'p:cNvPr',id=1,name='');add(group,'p:cNvGrpSpPr');add(group,'p:nvPr')
        add(tree,'p:grpSpPr')
        add(add(root,'p:clrMapOvr'),'a:masterClrMapping')
        self.order.append(p)
        return p,root
    def notes(self,p,cue,sources):
        found=self.related(p,'notesSlide')
        if found:
            path=found[0];root=xml(self.d[path])
            body=next(x for x in slots(root).values() if kind(x)=='body')
            tx=find(body,'p:txBody')
            for x in allx(tx,'a:p'):tx.remove(x)
        else:
            masters=self.related(MAIN,'notesMaster')
            if not masters:
                master='ppt/notesMasters/notesMaster1.xml'
                m=E.Element(tag('p:notesMaster'),nsmap={k:NS[k] for k in ('a','p','r')})
                tree=add(add(m,'p:cSld'),'p:spTree')
                init_group(tree)
                for i,t in enumerate(('sldImg','body'),1):
                    sp=placeholder(tree,i+1,t,str(i))
                    xf=add(find(sp,'p:spPr'),'a:xfrm')
                    add(xf,'a:off',x=457200,y=457200 if i==1 else 5029200)
                    add(xf,'a:ext',cx=5943600,cy=4343400)
                sm=self.related(MAIN,'slideMaster')[0]
                m.append(deepcopy(find(xml(self.d[sm]),'p:clrMap')))
                add(m,'p:notesStyle')
                self.link(master,self.related(sm,'theme')[0],'theme')
                self.put(master,m,'notesMaster')
                a=node('p:notesMasterIdLst'); find(self.root,'p:sldMasterIdLst').addnext(a)
                add(a,'p:notesMasterId').set(tag('r:id'),self.link(MAIN,master,'notesMaster'))
            else:master=masters[0]
            j=1
            while 'ppt/notesSlides/notesSlide%d.xml'%j in self.d:j+=1
            path='ppt/notesSlides/notesSlide%d.xml'%j
            self.link(p,path,'notesSlide');self.link(path,p,'slide');self.link(path,master,'notesMaster')
            root=E.Element(tag('p:notes'),nsmap={k:NS[k] for k in ('a','p','r')})
            tree=add(add(root,'p:cSld'),'p:spTree');init_group(tree)
            placeholder(tree,2,'sldImg','1')
            tx=add(placeholder(tree,3,'body','2'),'p:txBody');add(tx,'a:bodyPr');add(tx,'a:lstStyle')
            add(add(root,'p:clrMapOvr'),'a:masterClrMapping')
        for line,bold in [('Notes',True)]+[(s,False) for s in cue]+[('',False),('',False),('Sources',True)]+[(s,False) for s in sources]:
            para=add(tx,'a:p')
            if not line:continue
            props=add(para,'a:pPr')
            if bold:add(props,'a:buNone')
            else:add(props,'a:buChar',char='•')
            r=add(para,'a:r');add(r,'a:rPr',b=int(bold));add(r,'a:t').text=line
        self.put(path,root,'notesSlide')
    def write(self,path):
        if 'docProps/app.xml' in self.d:
            app=xml(self.d['docProps/app.xml'])
            for el in list(app):
                kind=E.QName(el).localname
                if kind in ('Slides','Notes'):el.text=str(len(self.order))
                if kind in ('HeadingPairs','TitlesOfParts'):app.remove(el)
            self.d['docProps/app.xml']=dump(app)
        if 'docProps/core.xml' in self.d:
            core=xml(self.d['docProps/core.xml'])
            for el in list(core):
                if E.QName(el).localname in ('creator','lastModifiedBy','description','title','subject','keywords'):core.remove(el)
            self.d['docProps/core.xml']=dump(core)
        self.d[MAIN]=dump(self.root)
        for k in self.ct:
            if k.get('PartName')=='/'+MAIN:k.set('ContentType','application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml')
        self.d[CT]=dump(self.ct)
        for p,r in self.rels.items():
            name=relname(p)
            if name not in self.d or dump(xml(self.d[name]))!=dump(r):self.d[name]=dump(r)
        for p in list(self.d):
            if p.endswith('.rels'):
                owner=p.replace('_rels/','')[:-5]
                for x in xml(self.d[p]):
                    if x.get('TargetMode')!='External':
                        dest=target(owner,x.get('Target').split('#')[0])
                        need(dest in self.d,'broken link '+p+' to '+dest)
        with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as z:
            for p,data in sorted(self.d.items()):
                z.writestr(zipfile.ZipInfo(p,(2000,1,1,0,0,0)),data,compress_type=zipfile.ZIP_DEFLATED)

def init_group(tree):
    nv=add(tree,'p:nvGrpSpPr');add(nv,'p:cNvPr',id=1,name='');add(nv,'p:cNvGrpSpPr');add(nv,'p:nvPr')
    add(tree,'p:grpSpPr')
def placeholder(tree,i,t,key):
    sp=add(tree,'p:sp');nv=add(sp,'p:nvSpPr')
    add(nv,'p:cNvPr',id=i,name=t+' '+key);add(nv,'p:cNvSpPr')
    add(add(nv,'p:nvPr'),'p:ph',type=t,idx=key)
    add(sp,'p:spPr')
    return sp
