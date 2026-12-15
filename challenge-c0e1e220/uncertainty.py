"""Stratified percentile intervals for independent groups. Resample pairs as differences."""
import math
import numpy as np

def bootstrap(arrays,alpha=.05,seed=271828,B=5000,paired=False):
    if B<1000: raise ValueError("use >=1000 bootstrap replicates")
    if min(map(len,arrays))<2: raise ValueError("insufficient observations")
    rng=np.random.default_rng(seed)
    def resample(x):
        means=[];variances=[];medians=[]
        for start in range(0,B,128):
            draws=rng.choice(x,size=(min(B-start,128),len(x)),replace=True)
            means.extend(draws.mean(axis=1))
            variances.extend(np.where(np.ptp(draws,axis=1)==0,0.,draws.var(axis=1,ddof=1)))
            medians.extend(np.median(draws,axis=1))
        return np.array(means),np.array(variances),np.array(medians)
    def ci(x):
        valid=x[np.isfinite(x)];count=len(valid)
        return dict(valid=count,invalid=B-count,interval=None if count<.95*B else
                    np.quantile(valid,[alpha/2,1-alpha/2]).tolist())
    out=dict(seed=seed,B=B,level=1-alpha,method="percentile, marginal")
    if paired:
        m,v,med=resample(arrays[0]-arrays[1])
        with np.errstate(divide="ignore",invalid="ignore"):
            out.update(dz=ci(m/np.sqrt(v)),median_difference=ci(med))
        return out
    n=np.array(list(map(len,arrays)))
    means,var,med=np.array([resample(x) for x in arrays]).transpose(1,0,2)
    total=np.average(means,axis=0,weights=n)
    ss=np.sum(n[:,None]*(means-total)**2,axis=0)
    err=np.sum((n[:,None]-1)*var,axis=0)
    with np.errstate(divide="ignore",invalid="ignore"):
        out["eta2"]=ci(ss/(ss+err))
        out["contrasts"]=[]
        for i in range(len(n)):
            for j in range(i+1,len(n)):
                df=(n[i]+n[j]-2).item()
                J=math.exp(math.lgamma(df/2)-.5*math.log(df/2)-math.lgamma((df-1)/2))
                sp=np.sqrt(((n[i]-1)*var[i]+(n[j]-1)*var[j])/df)
                d=(means[i]-means[j])/sp
                out["contrasts"].append(dict(i=i,j=j,hedges_g=ci(J*d),cohen_d=ci(d),
                                              difference_of_medians=ci(med[i]-med[j])))
    return out
