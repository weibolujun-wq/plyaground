from compose import *
from copy import deepcopy
root=Path(__file__).resolve().parent
def demo(paths):
    spec=read(root/'demo.json')
    base=Image.new('RGBA',(760,185),'#f6fafc')
    draw=ImageDraw.Draw(base)
    draw.line((330,92,422,92),fill='#008476',width=5)
    draw.polygon([(421,81),(439,92),(421,103)],fill='#008476')
    src=base.copy()
    for x in (48,510):
        ImageDraw.Draw(src).text((x,77),'OLD LABEL',fill='#be3333',font=font(paths[0],20))
    plan=dict(languages=['zh','en'],layout={a['id']:dict(fonts=paths,px=23,color='#163552') for a in spec['labels']})
    plan['layout']['feed']['lines']={'en':['Dissolved CO₂ ','concentration']}
    return src,base,spec,plan

def test(paths,n):
    src,bg,spec,plan=demo(paths)
    image,log,mask=build(src,bg,spec,plan)
    check_pixels(src,image,mask)
    for label in spec['labels']:
        for lang in spec['languages']:
            assert ''.join(x['text'] for x in log if x['id']==label['id'] and x['lang']==lang)==label['text'][lang]
    for i in range(1,n+1):
        s,p=deepcopy(spec),deepcopy(plan)
        a,b=s['labels']
        en=p['layout']['feed']['lines']
        if i==1: s['labels'].append(deepcopy(a))
        if i==2: p['layout']['extra']=p['layout']['feed']
        if i==3: p['languages']=['en']
        if i==4: en['en'][0]='Dissolved CO2 '
        if i==5: p['layout']['temp']['lines']={'en':['Temperature -5 ± 1 °C']}
        if i==6: en['en']=['Dissolved CO','₂ concentration']
        if i==7: a['erase']=[[30,42,365,141]]
        if i==8: a['areas']=[[225,10,535,175]]
        if i==9: b['areas']=a['areas']
        if i==10: p['gap']=0
        try: build(src,bg,s,p)
        except ValueError as e: print(i,'blocked',e)
        else: raise AssertionError('accepted fault '+str(i))

if __name__=='__main__':
    paths=sys.argv[2:]
    test(paths,int(sys.argv[1]))
    if int(sys.argv[1])==10:
        src,bg,spec,p=demo(paths)
        for langs in [['zh'],['en'],['zh','en']]:
            spec['languages']=p['languages']=langs
            im,log,mask=build(src,bg,spec,p)
            assert set(x['lang'] for x in log)==set(langs)
            check_pixels(src,im,mask)
        im.putpixel((380,92),(255,0,0,255))
        try: check_pixels(src,im,mask)
        except ValueError: print('external mutation rejected')
        else: raise AssertionError('external change')
        print('three modes passed')
        for fault in ['old ink','invisible','missing glyph','overflow']:
            cfg=deepcopy(p)
            feed=cfg['layout']['feed']
            if fault=='invisible': feed['color']='#f6fafc'
            if fault=='missing glyph': feed['fonts']=[paths[-1]]
            if fault=='overflow': feed['px']=spec['min_px']-1
            try: build(src,src if fault=='old ink' else bg,spec,cfg)
            except ValueError as e: print(fault,e)
            else: raise AssertionError(fault)
