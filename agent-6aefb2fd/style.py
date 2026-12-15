from source import require

def style(c,m):
    colors=["#006494","#C64E16","#007858","#873D87","#73510A","#393F56"]
    require(len(m["order"])<=6,"facet more than six groups; retain all categories")
    return [dict(color=colors[i],marker="os^DPX"[i]) for i in range(len(m["order"]))]

def spec(c):
    width=c.get("width_mm",170);height=c.get("height_mm",116)
    dpi=c.get("dpi",320)
    require(75<=width<=360 and 60<=height<=360,"unsupported panel dimensions")
    require(300<=dpi<=1200 and width*height*(dpi/25.4)**2<=48000000,"resolution or memory limit")
    require(8<=c.get("font_pt",9)<=18,"body font must be 8-18 pt")
    return width,height,dpi
