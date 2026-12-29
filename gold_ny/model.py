"""Frozen numerical inference for the New York comparison. No fit or trading interface."""
import json,calendar
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parent
VARS='fast slow silver vol dollar yield speed accel'.split()
BASE='side conviction consensus strong_consensus deletion_vote dispersion no_macro_vote dollar yield'.split()
IV='iv_level iv_change iv_spread'.split()
PRICE='fast15 fast60 fast120 range60 vol30 pulse position efficiency trend'.split()
CAL='weekday month_day month_end'.split()
SILVER='metal15 metal60 relative'.split()
PATH='elapsed move highwater underwater open_vol impulse15'.split()
EXIT=PRICE+CAL+SILVER+PATH+['orig_'+k for k in PRICE+SILVER]

def read():
    return json.loads((ROOT/'frozen.json').read_text())

def branch(node,x,cast=True):
    while isinstance(node,list):
        col,limit,left,right=node
        value=float(np.float32(x[col])) if cast else x[col]
        node=left if value<=limit else right
    return node

def regress(m,row):
    x=np.asarray([row[k] for k in m['keys']],float)
    if not np.isfinite(x).all():raise ValueError('Nonfinite predictor')
    if 'lo' in m:x=x.clip(m['lo'],m['hi'])
    z=((x-m['center'])/m['std'])
    if 'lo' not in m:z=z.clip(-m['bound'],m['bound'])
    linear=m['intercept']+np.dot(z,m['coef'])
    if 'trees' not in m:return float(linear)
    hist='lo' in m
    tree=m['bias']+m['rate']*sum(branch(tree,x if hist else z,not hist) for tree in m['trees'])
    return float((linear+tree)*.5)

def tier(z):
    return .5 if z<4 else 1. if z<8 else 1.5 if z<16 else 2.

def signal(m,row,scale):
    x=[row[k] for k in VARS]
    if not np.isfinite(x+[scale]).all():raise ValueError('Missing features')
    p=np.asarray([0.]+[branch(tree,x)*10000 for tree in m['direction']])
    side=int(np.sign(p[255])) if abs(p[255])>8 else 0
    ans=dict(side=side,directionBP=float(p[255]))
    if not side:return ans
    r=dict(row,side=side,conviction=abs(p[255]),consensus=float((np.sign(p[1:])*side).mean()),
           strong_consensus=float((p[1:]*side>8).mean()),dispersion=float(np.std(p[1:])),
           deletion_vote=float((np.sign(p[255-2**np.arange(8)])*side).mean()),no_macro_vote=p[207]*side)
    prior=.5*sum(regress(f,r) for f in m['sizing'])*scale
    correction=.25*sum(regress(f,r) for f in m['overlay'])*scale
    return dict(ans,priorBP=prior,gvzBP=prior+correction,V12=tier(prior),V13=tier(prior+correction))

def prices(d,g,s):
    o,h,l,c=np.asarray(g,float)[-60:,1:5].T
    vals=(c/o-1)*1e4
    last=c[-1]
    f=dict(fast120=1e4*(last/g[-120][1]-1),weekday=d.weekday(),month_day=d.day,month_end=int(calendar.monthrange(d.year,d.month)[1]-d.day<=3),
           vol30=vals[-30:].std(),pulse=vals[-10:].std()/(vals.std()+.01),
           range60=(max(h)-min(l))/last*1e4,position=(last-min(l))/(max(h)-min(l)+1e-8))
    for n in [15,60]:
        f['fast'+str(n)]=1e4*(last/o[-n]-1)
        f['metal'+str(n)]=1e4*(s[-1][4]/s[-n][1]-1)
    f.update(relative=f['fast60']-f['metal60'],efficiency=f['fast60']/(np.abs(vals).sum()+1),
             trend=f['fast15']-.25*f['fast60'])
    return {k:float(v) for k,v in f.items()}

def features(d,g,s,macro):
    from seed import volatility
    vol=volatility(g)
    fast=g[-1][4]/g[-15][1]-1
    slow=g[-1][4]/g[-120][1]-1
    data=dict(macro,fast=fast,slow=slow,silver=slow-(s[-1][4]/s[-120][1]-1),vol=vol,
              speed=fast/(vol*np.sqrt(15)+1e-8),accel=fast-slow/8)
    a=np.asarray(g[-60:])
    scale=float(np.clip((1e4*(a[:,4]/a[:,1]-1)).std()*np.sqrt(210),15,180))
    return data,scale,prices(d,g,s)

def recheck(m,d,g,s,initial,ref,h,side):
    if len(g)!=max(h-1,120) or len(s)<60:raise ValueError('Incomplete checkpoint')
    f=prices(d,g,s)
    o,hi,lo,c=np.asarray(g)[-(h-1):,1:5].T
    move=1e4*(c[-1]/ref-1)
    f.update(elapsed=h,move=move,highwater=1e4*(hi.max()/ref-1),underwater=1e4*(lo.min()/ref-1),
             open_vol=1e4*(c/o-1).std(),impulse15=f['fast15']-move*15/h)
    f.update({'orig_'+k:initial[k] for k in PRICE+SILVER})
    edge=regress(m['exit'],f)*side
    return dict(edgeBP=edge,moveBP=float(move*side),close=bool(move*side>0 and edge< -2))
