"""Native categories from explicit table rows. No inference from image heights."""
from package_io import *
from sources import norm
import io,math
from decimal import Decimal
C='http://schemas.openxmlformats.org/drawingml/2006/chart'
X='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
NS['c']=C

def bind(b,refs):
    c=b['chart']; rows=c['rows']
    need(c['kind'] in ('column','bar','line') and 2<=len(rows)<=20,'chart kind or count')
    need(c['unit'].strip() and c['unit'] in c['series'] and c['category'].strip(),'label units')
    need(len(set(r['label'] for r in rows))==len(rows),'duplicate category')
    for r in rows:
        n=r['ref'];v=r['value']
        need(type(n)==int and 0<=n<len(refs) and refs[n]['kind']=='result','primary data required')
        e=refs[n]
        need(e.get('label') and e['label'] in b['alt'],'include table label in chart alt')
        need(isinstance(v,str) and re.fullmatch(r'-?\d+(?:\.\d+)?',v) and math.isfinite(float(v))
             and Decimal(str(float(v)))==Decimal(v) and len(v.replace('.','').lstrip('-0'))<=15,'unsafe chart precision')
        q=norm(r['row_quote'])
        need(q and q in norm(e['quote']) and r['label'].strip(),'missing chart row')
        expected=norm(r['label']+' '+v+' '+c['unit'])
        need(re.search(r'(?<!\w)'+re.escape(expected)+r'(?![\w/])',q),'chart row label, value or unit mismatch')
    return c

def add_chart(d,p,tree,key,role,block,box,ident,refs):
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE as T
    import xlsxwriter
    c=bind(block,refs);rows=c['rows']
    data=CategoryChartData();data.categories=[r['label'] for r in rows]
    data.add_series(c['series'],[float(r['value']) for r in rows])
    chart=xml(data.xml_bytes({'bar':T.BAR_CLUSTERED,'column':T.COLUMN_CLUSTERED,'line':T.LINE_MARKERS}[c['kind']]))
    ids={}
    for item in allx(chart,'.//c:axId')+allx(chart,'.//c:crossAx'):
        item.set('val',ids.setdefault(item.get('val'),str(10001+len(ids))))
    for axis in allx(chart,'.//c:catAx')+allx(chart,'.//c:valAx'):
        tx=deepcopy(find(chart,'c:txPr'))
        find(axis,'c:crossAx').addprevious(tx)
    labels=node('c:dLbls')
    find(chart,'.//c:ser').addnext(labels)
    labels.append(deepcopy(find(chart,'c:txPr')))
    for prop in ['showLegendKey','showVal','showCatName','showSerName']:
        add(labels,'c:'+prop,val=int(prop=='showVal'))
    k=1
    while any(x in d.d for x in (f'ppt/charts/chart{k}.xml',f'ppt/embeddings/data{k}.xlsx')):k+=1
    path=f'ppt/charts/chart{k}.xml';book=f'ppt/embeddings/data{k}.xlsx'
    buf=io.BytesIO()
    with xlsxwriter.Workbook(buf,{'in_memory':True,'strings_to_urls':False,'strings_to_formulas':False}) as wb:
        from datetime import datetime
        wb.set_properties({'created':datetime(2000,1,1)})
        ws=wb.add_worksheet('Sheet1');ws.set_column(0,1,30)
        ws.write_row(0,0,[c['category'],c['series']])
        for j,row in enumerate(rows,1):
            ws.write_string(j,0,row['label']);ws.write_number(j,1,float(row['value']))
        for j,n in enumerate(sorted({r['ref'] for r in rows})):
            e=refs[n]
            ws.write_string(len(rows)+2+j,0,f"Source  {e['source']} p. {e['page']} {e['locator']}")
    d.d[book]=buf.getvalue()
    ext=find(chart,'c:externalData')
    if ext is None:ext=add(chart,'c:externalData')
    ext.set(tag('r:id'),d.link(path,book,'package'))
    d.d[path]=dump(chart)
    for part,typ in [(path,'drawingml.chart+xml'),(book,'spreadsheetml.sheet')]:
        add(d.ct,'ct:Override',PartName='/'+part,ContentType='application/vnd.openxmlformats-officedocument.'+typ)
    f=add(tree,'p:graphicFrame');nv=add(f,'p:nvGraphicFramePr')
    add(nv,'p:cNvPr',id=ident,name='Data '+key,descr=block['alt'])
    add(nv,'p:cNvGraphicFramePr');add(add(nv,'p:nvPr'),'p:ph',type=role,idx=key)
    x,y,w,h=box
    xf=add(f,'p:xfrm');add(xf,'a:off',x=x,y=y);add(xf,'a:ext',cx=w,cy=h)
    gd=add(add(f,'a:graphic'),'a:graphicData',uri=C)
    add(gd,'c:chart').set(tag('r:id'),d.link(p,path,'chart'))
    return dict(kind='chart',part=path,book=book,data=c,alt=block['alt'])

def check_chart(d,p,info):
    path=info['part']; book=info['book']; c=info['data']
    need(path in [d.get(p,t.get(tag('r:id'))) for t in allx(xml(d.d[p]),'.//c:chart')],'unattached chart')
    root=xml(d.d[path])
    need(d.get(path,find(root,'c:externalData').get(tag('r:id')))==book,'workbook link')
    ser=allx(root,'.//c:ser')
    need(len(ser)==1,'series count')
    for key,expected in [('cat',[r['label'] for r in c['rows']]),('val',[Decimal(r['value']) for r in c['rows']]),('tx',[c['series']])]:
        points=allx(ser[0],'c:'+key+'//c:pt')
        need([int(pt.get('idx')) for pt in points]==list(range(len(expected))),'cache order')
        values=[find(pt,'c:v').text for pt in points]
        need(([Decimal(x) for x in values] if key=='val' else values)==expected,'chart cache differs')
        col='A' if key=='cat' else 'B'
        address='Sheet1!$B$1' if key=='tx' else 'Sheet1!$%s$2:$%s$%d'%(col,col,len(expected)+1)
        need(find(ser[0],'c:'+key+'//c:f').text.replace("'","")==address,'chart formula')
    with zipfile.ZipFile(io.BytesIO(d.d[book])) as z:
        strings=[''.join(x.itertext()) for x in xml(z.read('xl/sharedStrings.xml'))]
        cells={}
        for cell in xml(z.read('xl/worksheets/sheet1.xml')).iter(X+'c'):
            need(cell.find(X+'f') is None,'unexpected formula')
            value=cell.find(X+'v').text
            cells[cell.get('r')]=strings[int(value)] if cell.get('t')=='s' else Decimal(value)
        need(cells['B1']==c['series'] and cells['A1']==c['category'],'chart headers')
        for i,row in enumerate(c['rows'],2):
            need([cells[f'A{i}'],cells[f'B{i}']]==[row['label'],Decimal(row['value'])],'workbook differs')
        need(any(str(t).startswith('Source  ') for t in cells.values()),'source note missing')
