"""Common blocks preserve dependence across variants, conditional on fitted signals."""
from itertools import combinations
from math import comb
from trades import np, pd, SIZE, NAMES, REF, RULES, FEATURES


def blocks(period, length=4, count=5000, seed=706):
    # Stratify over the hiatus. Sample the same weeks for all rules and contrasts.
    rng = np.random.default_rng(seed)
    parts = []
    for n in [(period<'2012').sum(),(period>='2012').sum()]:
        if n==0:
            continue
        starts = rng.integers(n,size=(count,(n+length-1)//length,1))
        take = (starts+np.arange(length)).reshape(count,-1)[:,:n]%n
        parts.append(np.array([np.bincount(row,minlength=n) for row in take]))
    return np.hstack(parts)/len(period)


def contrasts():
    cols, labels = [], []
    def record(name, key, plus, minus, weights=1., other=''):
        a = np.zeros(SIZE)
        a[plus] = weights
        a[minus] = -weights
        cols.append(a)
        labels.append([name,key,other])
    # Single-input and deletion tests with the other layer fixed.
    for base, step, keys, scope in [(REF-255,1,FEATURES,'features'),(255,256,RULES,'decisions'),
                                     (0,1,NAMES,'joint')]:
        k = len(keys)
        ids = np.arange(1<<k)
        counts = np.array([int(m).bit_count() for m in ids])
        for i,key in enumerate(keys):
            bit = 1<<i
            zero = ids[(ids&bit)==0]
            w = 1/(k*np.array([comb(k-1,s) for s in counts[zero]]))
            record(scope,key,base+step*(zero+bit),base+step*zero,w)
            if scope!='joint':
                record('standalone',key,base+step*bit,base)
                record('at_reference',key,REF|step*bit,REF&~(step*bit))
    for i,j in combinations(range(len(NAMES)),2):
        a,b = 1<<i,1<<j
        z = ids[ids&(a+b)==0]
        w = 1/((k-1)*np.array([comb(k-2,s) for s in counts[z]]))
        record('interaction',NAMES[i],np.r_[z,z+a+b],np.r_[z+a,z+b],np.tile(w,2),NAMES[j])
    return pd.DataFrame(labels,columns=['scope','first','second']), np.column_stack(cols)


def describe(x):
    sorted_x = np.sort(x,axis=0)
    npos = (x>0).sum(axis=0)
    top = np.maximum(sorted_x[-3:],0).sum(axis=0)
    return pd.DataFrame(dict(weeks=len(x),mean=x.mean(axis=0),median=np.median(x,axis=0),
        after_best3=(x.sum(axis=0)-top)/(len(x)-np.minimum(npos,3)),
        win=npos,loss=(x<0).sum(axis=0),flat=(x==0).sum(axis=0),
        hit100=(x>=100).sum(axis=0),hit1000=(x>=1000).sum(axis=0),
        worst=sorted_x[0],best=sorted_x[-1]))


def stats(x,weights,both=False,benchmark=None):
    mu = x.mean(axis=0)
    peak = np.zeros(len(weights)) if both else np.full(len(weights),-np.inf)
    tests, limits, relative = [], [], []
    if benchmark is not None:
        dif = weights@benchmark
        bm = benchmark.mean()
    def standardize(draws,center):
        se = draws.std(axis=0)
        valid = se>1e-10
        se = np.where(valid,se,1.)
        z = np.where(valid,(draws-center)/se,0.)
        t = np.where(valid,center/se,0.)
        if both:
            return np.abs(z),np.abs(t)
        return z,t
    for i in range(0,len(mu),512):
        seg = slice(i,i+512)
        draws = weights@x[:,seg]
        limits.append(np.quantile(draws,[.025,.975],axis=0))
        z,t = standardize(draws,mu[seg])
        peak = np.maximum(peak,z.max(axis=1))
        tests.append(t)
        if benchmark is not None:
            z,t = standardize(draws-dif[:,None],mu[seg]-bm)
            peak = np.maximum(peak,z.max(axis=1))
            relative.append(t)
    def adjusted(t):
        return (1+len(peak)-np.searchsorted(np.sort(peak),np.concatenate(t)))/(len(peak)+1)
    lo,hi = np.hstack(limits)
    frame = pd.DataFrame(dict(mean=mu,low=lo,high=hi,p_max=adjusted(tests)))
    if benchmark is not None:
        frame['vs_short'] = mu-bm
        frame['p_vs_short'] = adjusted(relative)
    return frame


def effects(x, labels, matrix, weights):
    weekly = x@matrix
    for key,baseline,finish in [('joint',0,SIZE-1),('features',REF-255,REF),
                                ('decisions',255,SIZE-1)]:
        np.testing.assert_allclose(weekly[:,labels.scope==key].sum(axis=1),
                                   x[:,finish]-x[:,baseline],atol=1e-8)
    return pd.concat([labels,stats(weekly,weights,both=True)],axis=1),weekly
