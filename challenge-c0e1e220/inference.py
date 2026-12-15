"""Two-sided inference. Arrays passed here must contain finite, eligible observations."""
import math as m
from itertools import combinations
import numpy as np
try:
    from scipy import stats
except ImportError:
    stats=None

def beta(x,a,b):
    if x<=0 or x>=1: return float(x)
    if x>(a+1)/(a+b+2): return 1-beta(1-x,b,a)
    scale=m.exp(m.lgamma(a+b)-m.lgamma(a)-m.lgamma(b)+a*m.log(x)+b*m.log1p(-x))/a
    def safe(v): return v if abs(v)>1e-290 else 1e-290
    c=1.; d=1/safe(1-(a+b)*x/(a+1)); h=d
    for i in range(1,2049):
        z=a+2*i
        for k in (i*(b-i)*x/((z-1)*z),-(a+i)*(a+b+i)*x/(z*(z+1))):
            d=1/safe(1+k*d); c=safe(1+k/c); step=d*c; h*=step
        if abs(step-1)<2e-14: return scale*h
    raise ArithmeticError("beta did not converge")

def sf(f,a,b):
    p=beta(b/(b+a*f),b/2,a/2)
    if stats is not None and not m.isclose(p,stats.f.sf(f,a,b),abs_tol=1e-9,rel_tol=1e-6):
        raise ArithmeticError("F tail failed independent check")
    return p

def critical(df,alpha):
    lo,hi=0.,1.
    while sf(hi*hi,1,df)>alpha:
        hi*=2
        if hi>1e9: raise ValueError("critical value outside supported range")
    for _ in range(52):
        mid=(lo+hi)/2
        if sf(mid*mid,1,df)>alpha: lo=mid
        else: hi=mid
    return hi

def interval(b,se,df,alpha):
    if not se>0 or not df>0: raise ValueError("undefined standard error or df")
    t=b/se; w=critical(df,alpha)*se
    p=sf(t*t,1,df)
    if abs(p-alpha)>1e-8 and ((p<alpha)!=(abs(b)>w)): raise ArithmeticError("CI mismatch")
    return dict(estimate=b,se=se,df=df,t=t,p=p,ci=[b-w,b+w],level=1-alpha)

def describe(y,alpha=.05):
    if not len(y): return {"n":0}
    n=len(y); q=np.quantile(y,[0,.25,.5,.75,1]); iqr=q[3]-q[1]
    d=dict(n=n,mean=y.mean(),min=q[0],q1=q[1],median=q[2],q3=q[3],max=q[4],
           iqr=iqr,sd=None,mean_ci=None,fences=[q[1]-1.5*iqr,q[3]+1.5*iqr],zeros=int(sum(y==0)))
    if n>1:
        d["sd"]=y.std(ddof=1)
        if d["sd"]>0: d["mean_ci"]=interval(y.mean(),d["sd"]/m.sqrt(n),n-1,alpha)["ci"]
    d["shapiro"]=None
    if n>=3 and q[0]!=q[4]:
        d["skew_moment"]=np.mean(((y-y.mean())/y.std())**3)
        if stats is not None and n<=5000:
            w,p=stats.shapiro(y); d["shapiro"]=dict(W=w,p=p)
    return d

def holm(p):
    order=np.argsort(p); out=[None]*len(p); prev=0
    for i,j in enumerate(order):
        prev=max(prev,min(1.,(len(p)-i)*p[j]));out[j]=prev
    return out

def classic(groups):
    n=sum(map(len,groups)); k=len(groups)
    mean=sum(x.sum() for x in groups)/n
    between=sum(len(x)*(x.mean()-mean)**2 for x in groups)
    within=sum(((x-x.mean())**2).sum() for x in groups)
    if n<=k or within<=0: return None
    ms=within/(n-k); f=between/(k-1)/ms
    return dict(F=f,df1=k-1,df2=n-k,p=sf(f,k-1,n-k),ss_between=between,ss_within=within,
                eta2=between/(between+within),omega2=(between-(k-1)*ms)/(between+within+ms))

def compare(groups,names,alpha=.05,pooled=False):
    k=len(groups); n=np.array(list(map(len,groups)),float)
    if k<2 or n.min()<2: raise ValueError("need >=2 per group")
    v=np.array([x.var(ddof=1) for x in groups])
    if np.any(v<=0): raise ValueError("zero within-group variance; review")
    means=np.array([x.mean() for x in groups])
    bf=classic([abs(x-np.median(x)) for x in groups])
    pairs=[]; family=k*(k-1)//2
    for i,j in combinations(range(k),2):
        a,b=v[i]/n[i],v[j]/n[j]; df0=n[i]+n[j]-2
        sp=m.sqrt(((n[i]-1)*v[i]+(n[j]-1)*v[j])/df0)
        delta=means[i]-means[j]
        df=df0 if pooled else (a+b)**2/(a*a/(n[i]-1)+b*b/(n[j]-1))
        se=sp*m.sqrt(1/n[i]+1/n[j]) if pooled else m.sqrt(a+b)
        r=interval(delta,se,df,alpha)
        J=m.exp(m.lgamma(df0/2)-.5*m.log(df0/2)-m.lgamma((df0-1)/2))
        r.update(first=names[i],second=names[j],cohen_d=delta/sp,hedges_g=J*delta/sp,
                 simultaneous_bonferroni_ci=interval(delta,se,df,alpha/family)["ci"])
        pairs.append(r)
    for r,p in zip(pairs,holm([r["p"] for r in pairs])): r["p_holm"]=p
    ordinary=classic(groups)
    if pooled: omnibus=ordinary
    else:
        w=n/v; avg=np.average(means,weights=w)
        h=sum((1-w/w.sum())**2/(n-1))/(k*k-1)
        f=sum(w*(means-avg)**2)/(k-1)/(1+2*(k-2)*h); df2=1/(3*h)
        omnibus=dict(F=f,df1=k-1,df2=df2,p=sf(f,k-1,df2))
    return dict(method="equal variance" if pooled else "Welch",omnibus=omnibus,
                descriptive_eta2=ordinary["eta2"],brown_forsythe=None if bf is None else
                {z:bf[z] for z in ("F","df1","df2","p")},pairs=pairs)

def paired(x,y,alpha=.05):
    if len(x)!=len(y) or len(x)<2: raise ValueError("need aligned pairs")
    d=x-y; sd=d.std(ddof=1)
    return dict(n_pairs=len(x),difference=describe(d,alpha),
                test=interval(d.mean(),sd/m.sqrt(len(d)),len(d)-1,alpha),dz=d.mean()/sd)

def linear(X,y,names,alpha=.05):
    X=np.column_stack([np.ones(len(y)),X]); n,k=X.shape
    if n<=k or np.linalg.matrix_rank(X)!=k: raise ValueError("insufficient df or collinearity")
    inv=np.linalg.pinv(X); b=inv@y; e=y-X@b
    h=np.sum(X*inv.T,axis=1); df=n-k; sse=e@e; total=np.sum((y-y.mean())**2)
    if total<=0 or sse<=total*1e-25 or max(h)>=1-1e-12: raise ValueError("degenerate OLS")
    cov=(inv*inv).sum(axis=1)*sse/df
    robust=((inv*(e/(1-h)))**2).sum(axis=1)
    rows=[]
    for j,label in enumerate(["intercept"]+names):
        rows.append(dict(term=label,ols=interval(b[j],m.sqrt(cov[j]),df,alpha),
                         hc3_t_approx=interval(b[j],m.sqrt(robust[j]),df,alpha)))
    f=((total-sse)/(k-1))/(sse/df)
    out=dict(n=n,terms=rows,r2=1-sse/total,adjusted_r2=1-(sse/df)/(total/(n-1)),
             residual_sd=m.sqrt(sse/df),condition=np.linalg.cond(X),F=f,df1=k-1,df2=df,
             p=sf(max(0,f),k-1,df),residuals=describe(e,alpha),
             influence=[dict(leverage=t,residual=u,cook=u*u*t/(k*(sse/df)*(1-t)**2)) for t,u in zip(h,e)])
    if k==2:
        r=np.corrcoef(X[:,1],y)[0,1]
        out["pearson"]=dict(r=r,p=rows[1]["ols"]["p"],df=df,fisher_ci=None)
        if n>3 and abs(r)<1:
            from statistics import NormalDist
            z=NormalDist().inv_cdf(1-alpha/2)/m.sqrt(n-3)
            out["pearson"]["fisher_ci"]=[m.tanh(m.atanh(r)+s*z) for s in (-1,1)]
    return out
