"""Candle replay for frozen V6 entry and management rules."""
from expansion_data import *
STYLES=['time','stop','3R','BE','trail','runner']
def load_market(root,extension=None):
    files=sorted(Path(root).glob('OANDA_XAU*.parquet'))
    if extension:files+=sorted(Path(extension).glob('OANDA_XAU*.parquet'))
    x=pd.concat(pd.read_parquet(p) for p in files)
    x.index=pd.to_datetime(x.time,unit='s',utc=True)
    return x

def execute(o,h,l,side,width,style):
    # Last column represents the scheduled liquidation open.
    e=o[:,0]
    R=width*e
    stop=e-side*R
    price=o[:,-1].copy()
    reason=np.full(len(e),'time',dtype='<U10')
    minute=np.full(len(e),o.shape[1]-1)
    active=np.isfinite(e)&np.isfinite(width)
    reason[~active]='skip'
    for i in range(o.shape[1]-1):
        op=o[:,i]
        best=h[:,i] if side>0 else l[:,i]
        worst=l[:,i] if side>0 else h[:,i]
        def close(mask,at,why):
            take=mask&active
            price[take]=at[take]
            reason[take]=why
            minute[take]=i
            active[take]=False
        # Missing bar means no fill at a fictional stop. Use next available open.
        close(~np.isfinite(h[:,i]),op,'missing')
        if style=='time':continue
        close(side*(op-stop)<=0,op,'gap')
        if style=='3R':
            tp=e+side*3*R
            close(side*(op-tp)>=0,op,'gapTP')
        close(side*(worst-stop)<=0,stop,'stop')
        if style=='3R':close(side*(best-tp)>=0,tp,'target')
        if style in ['BE','trail','runner']:
            gain=side*(best-e)
            floor=.0002*e/(1-side*.0001)
            if style!='BE':floor=np.maximum(floor,gain-2*R)
            move=(gain>=R)&active&(floor>side*(stop-e))
            stop[move]=e[move]+side*floor[move]
    return price,minute,reason,stop

def simulate(g,signals,extended=False):
    daily={};charges={}; details=[]
    for m in CLOCKS:
        f=signals[signals.clock==m].set_index('date')
        days=f.index
        grid=stamp(days,m)
        # 1 minute latency; confirmations and pullbacks are based on completed bars.
        stamps=(grid.asi8[:,None]+np.arange(188)*60000000000).ravel()
        locations=g.index.asi8.searchsorted(stamps)
        assert max(locations)<len(g)
        available=(g.index.asi8[locations]==stamps).reshape(-1,188)
        def values(k):return g[k].values[locations].reshape(-1,188)
        o=values('open')
        h=np.where(available,values('high'),np.nan)
        l=np.where(available,values('low'),np.nan)
        c=values('close')
        width=f.width.values
        entries={'now':(1,np.ones(len(days))), 'confirm1':(2,np.sign(c[:,0]-o[:,0])),
                 'confirm5':(6,np.sign(c[:,4]-o[:,0])), 'pullback5':(6,-np.sign(c[:,4]-o[:,0]))}
        predictions=f.loc[:,:'early'].copy()
        predictions['long']=predictions.nomacro.clip(lower=0)
        predictions['short']=predictions.nomacro.clip(upper=0)
        for entry,(delay,filter_side) in entries.items():
            eligible=available[:,delay]&np.isfinite(width)
            if delay>1:eligible &= available[:,:delay-1].all(axis=1)
            dirs=predictions.values.copy()
            dirs[~eligible,:]=0
            if delay>1:dirs[dirs!=filter_side[:,None]]=0
            for style in STYLES:
                horizon=180 if style=='runner' else 90
                sl=slice(delay,delay+horizon+1)
                paths={}
                for side in [1,-1]:
                    p,n,why,last=execute(o[:,sl],h[:,sl],l[:,sl],side,width,style)
                    paths[side]=p/o[:,delay]-1
                    details.append(pd.DataFrame(dict(date=days,clock=m,entry=entry,style=style,side=side,
                        allowed=eligible&((entry=='now')|(filter_side==side)),entryUTC=grid+pd.Timedelta(minutes=delay),
                        px=o[:,delay],initial=o[:,delay]*(1-side*width),exitUTC=g.index[locations.reshape(-1,188)[np.arange(len(n)),n+delay]],
                        exitPx=p,why=why,stop=last)))
                for j,model in enumerate(predictions):
                    name=f'{m}:{model}:{entry}:{style}'
                    direction=dirs[:,j]
                    gross=np.where(direction>0,paths[1],paths[-1])
                    daily[name]=direction*gross
                    charges[name]=abs(direction)*(2+gross)/10000
    data=pd.DataFrame(daily,index=days)
    fees=pd.DataFrame(charges,index=days)
    assert data.notna().all().all() and fees.notna().all().all()
    return data,fees,pd.concat(details,ignore_index=True)
