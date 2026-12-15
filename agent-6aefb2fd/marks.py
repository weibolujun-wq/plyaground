"""Construct a machine-readable list of marks before rendering."""
import numpy as np
from source import require

def build(c,m,used):
    fields=c["fields"];kind=c["kind"];rng=np.random.default_rng(c.get("seed",1729))
    for axis in ("xscale","yscale"):
        require(c.get(axis,"linear") in ("linear","log"),"unsupported scale")
    if kind!="scatter": require(c.get("xscale","linear")=="linear","categorical x")
    if kind=="heatmap": require(c.get("yscale","linear")=="linear","categorical y")
    def vec(rows,key): return np.array([a["values"][key] for a in rows],float)
    if kind=="heatmap":
        X=np.column_stack([vec(used,k) for k in fields])
        require(len(X)>=3,"at least three complete rows for exploratory correlations")
        varying=np.ptp(X,axis=0)>0
        require(varying.any(),"all columns constant")
        Z=X[:,varying]-X[:,varying].mean(axis=0)
        Z/=np.linalg.norm(Z,axis=0)
        R=np.full((len(fields),len(fields)),np.nan)
        R[np.ix_(varying,varying)]=np.clip(Z.T@Z,-1,1)
        matrix=[[float(t) if np.isfinite(t) else None for t in row] for row in R]
        return dict(matrix=matrix,range=[-1,1],constant=[k for k,v in zip(fields,varying) if not v],
                    records=[a["record"] for a in used])
    layers=[]
    for i,name in enumerate(m["order"]):
        rows=[a for a in used if a["group"]==name]
        y=vec(rows,fields[-1])
        x=vec(rows,fields[0]) if kind=="scatter" else i+rng.uniform(-.12,.12,len(rows))
        layer=dict(label=name,records=[a["record"] for a in rows],x=x.tolist(),y=y.tolist(),n=len(y))
        if kind=="interval":
            error=c.get("error","SD")
            require(error in ("SD","SE","t95","none"),"choose SD, SE, t95 or none")
            mean=float(y[0] if np.ptp(y)==0 else y.mean());low=high=None
            if len(y)>1 and error!="none":
                sd=0. if np.ptp(y)==0 else float(y.std(ddof=1))
                radius=sd if error=="SD" else sd/np.sqrt(len(y))
                if error=="t95":
                    require(c.get("independence"),"document independent sample and t assumptions")
                    from scipy.stats import t
                    radius*=t.ppf(.975,len(y)-1)
                low,high=mean-radius,mean+radius
            layer.update(mean=mean,error=error,low=low,high=high)
        if c.get("xscale")=="log": require(min(x)>0,"non-positive x on log scale")
        if c.get("yscale")=="log":
            require(min(y)>0 and (layer.get("low") is None or layer["low"]>0),"non-positive y or interval on log scale")
        layers.append(layer)
    return dict(layers=layers)
