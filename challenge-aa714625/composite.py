"""Precompose vector paints over their actual axes background and audit the change."""
from matplotlib.colors import to_rgba
from matplotlib.legend import Legend
from matplotlib.patches import Patch
from matplotlib.collections import Collection
from matplotlib.lines import Line2D
from matplotlib.text import Text
import numpy as np

def blend(rgb,bg):
    a=rgb[3]
    if a==0:return (0.,0.,0.,0.)
    return tuple(a*rgb[j]+(1-a)*bg[j] for j in range(3))+(1.,)

def snapshot(fig):
    fig.canvas.draw()
    return np.asarray(fig.canvas.buffer_rgba())[:,:,:3].copy()

def difference(a,b):
    if a.shape!=b.shape:raise ValueError('canvas size changed during composition')
    delta=np.max(np.abs(a.astype('int16')-b),axis=2)
    tile=12
    blocks=np.add.reduceat(np.add.reduceat(delta,np.arange(0,delta.shape[0],tile),axis=0),
                           np.arange(0,delta.shape[1],tile),axis=1)
    peak=float(blocks.max())/(255*tile*tile)
    pixels=int((delta>35).sum())
    return dict(max_patch_error=round(peak,6),pixels_over_35=pixels,
                max_channel_error=int(delta.max()),mean_channel_max=float(delta.mean()),
                ok=bool(peak<=.035 and pixels<=max(6,delta.size*.00015)))

def flatten(fig,fmt,c):
    requested=fmt=='EPS' or (fmt=='PDF' and c.get('transparent') is False)
    info=dict(requested=requested,operations=[],unresolved=[],ok=True)
    if not requested:return info
    bg=to_rgba(c.get('background','white'))
    if bg[3]!=1:raise ValueError('opaque background needed for flattening')
    fig.patch.set_facecolor(bg)
    src=snapshot(fig)
    changed=set()
    def partial(rgba):return 0<rgba[3]<1
    def patch(p,base,name):
        fc,ec=p.get_facecolor(),p.get_edgecolor()
        if partial(fc) or partial(ec):
            p.set_alpha(None);p.set_facecolor(blend(fc,base));p.set_edgecolor(blend(ec,base))
            changed.add(p);info['operations'].append(name)
    frames=set()
    for i,ax in enumerate(fig.axes):
        patch(ax.patch,bg,'axes background')
        base=blend(ax.get_facecolor(),bg) if ax.patch.get_visible() and ax.get_facecolor()[3] else bg
        for axis in (ax.xaxis,ax.yaxis):
            for tick in axis.majorTicks+axis.minorTicks:
                line=tick.gridline
                if not line.get_visible():continue
                rgba=to_rgba(line.get_color(),alpha=line.get_alpha())
                if partial(rgba):
                    line.set_alpha(1.);line.set_color(blend(rgba,base)[:3])
                    changed.add(line)
        # Keep path geometry, positions, z-order, labels and legend entries intact.
        for legend in ax.findobj(Legend):
            frame=legend.get_frame();frames.add(frame)
            if frame.get_visible():patch(frame,base,'legend frame')
        for art in list(ax.patches)+list(ax.collections):
            if not art.get_visible():continue
            if isinstance(art,Patch):
                patch(art,base,type(art).__name__)
            elif isinstance(art,Collection):
                fc,ec=art.get_facecolors().copy(),art.get_edgecolors().copy()
                if any(partial(col) for colors in (fc,ec) for col in colors):
                    if art.get_array() is not None:
                        info['unresolved'].append('colormapped collection');continue
                    art.set_alpha(None)
                    for colors,setter in [(fc,art.set_facecolors),(ec,art.set_edgecolors)]:
                        if len(colors):setter([blend(col,base) for col in colors])
                    changed.add(art);info['operations'].append(type(art).__name__)
    for legend in fig.legends:
        frame=legend.get_frame();frames.add(frame)
        if frame.get_visible():patch(frame,bg,'figure legend')
    count=sum(isinstance(x,Line2D) for x in changed)
    if count:info['operations'].append('precomposed grid segments: '+str(count))
    for a in fig.findobj():
        if not a.get_visible() or a in changed:continue
        alpha=a.get_alpha()
        if isinstance(alpha,(float,int)) and 0<alpha<1:
            info['unresolved'].append(type(a).__name__);continue
        if isinstance(a,(Line2D,Text)) and partial(to_rgba(a.get_color(),alpha=alpha)):
            info['unresolved'].append('translucent '+type(a).__name__)
    info.update(difference(src,snapshot(fig)))
    info['ok']=info['ok'] and not info['unresolved']
    return info
