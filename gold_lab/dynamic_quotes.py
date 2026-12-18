"""Replay signal, observable sizing quote, next fill and path-dependent exits on bid/ask ticks."""
from expansion_data import OUT,pd,np,Path
from select_expansion import weights
from itertools import product
import sys

MODES=['v5','move','anticipate','active','persistent','up','down','inverse']
SIZES=['fixed','risk','spread','agreement','absolute','fees_only']
EXITS=['timed','trail','adaptive']

def side_for(row,signal):
    if signal=='v5':return row.v5 if row.clock==525 else 0.
    if signal=='move':return row.move
    if signal=='anticipate':return row.side if not row.high_now else 0.
    if signal=='inverse':return -row.side if row.high_now else 0.
    if signal=='active':return row.side if row.high_now else 0.
    if not row.high_now or not row.probability>=.35:return 0.
    if signal=='up':return max(0,row.side)
    if signal=='down':return min(0,row.side)
    return row.side

def route(row,side,lag,t,bid,ask):
    # Milliseconds in the broker server's local archive clock.
    trigger=(row.date+pd.Timedelta(minutes=row.clock+420+lag)).value//1000000
    a=t.searchsorted(trigger)
    if a>=len(t) or t[a]-trigger>10000:return None
    spread=(ask[a]-bid[a])/bid[a]
    edge=side*row.expansion_score
    budget=min(1.,.0025/row.width)
    exposure=budget*max(0.,1-(spread+.0002)/edge) if edge>0 else 0.
    i=t.searchsorted(t[a]+1000)
    if i>=len(t) or t[i]-t[a]>10000:return None
    e=ask[i] if side==1 else bid[i]
    liquid=bid if side==1 else ask
    R=e*row.width
    j=t.searchsorted(trigger+5400000)
    if j>=len(t):return None
    extend=(row.probability>=.35 and side*(liquid[j]-e)>=.75*R)
    horizon=t.searchsorted(trigger+10800000) if extend else j
    last=min(len(t)-1,horizon)
    times=t[i:last+1]
    gain=side*(liquid[i:last+1]-e)
    buckets=(times-trigger)//60000
    # Use only excursions through the prior completed minute. Stops fill at the observed side.
    high=np.r_[-np.inf,np.maximum.accumulate(gain)]
    best=high[np.searchsorted(buckets,buckets)]
    stop=np.where(best>=R,np.maximum(best-2*R,.0002*e/(1-side*.0001)),-R)
    hit=np.flatnonzero(gain<=stop)
    stop_at=i+hit[0] if hit.size else len(t)
    result={}
    for style,k in [('timed',j),('trail',min(j,stop_at)),('adaptive',min(horizon,stop_at))]:
        if k>=len(t):continue
        exitpx=liquid[k]
        extra=.5*(ask[i]-bid[i]+ask[k]-bid[k])/e+.0001*(1+exitpx/e)
        ret=side*(exitpx/e-1)-.0001*(1+exitpx/e)
        result[style]=dict(observe_ms=t[a],entry_ms=t[i],exit_ms=t[k],entry=e,exit=exitpx,edge_bp=edge*1e4,spread_bp=spread*1e4,
                     risk=budget,spread=exposure,fixed=1.,agreement=budget*(edge>0),
                     absolute=budget*max(0.,1-(spread+.0002)/abs(edge)) if edge else 0.,
                     fees_only=budget*max(0.,1-.0002/edge) if edge>0 else 0.,ret=ret,stress=ret-extra,extended=k>j,
                     stop=style!='timed' and k==stop_at,max_gap_ms=np.diff(t[i:k+1]).max(initial=0))
    return result

def run(root):
    panel=pd.read_csv(OUT/'barriers.csv',parse_dates=['date'])
    days=pd.DatetimeIndex(pd.read_csv('specialists/quotes.csv',parse_dates=['date']).date.unique()).sort_values()
    records=[];missing=[]
    for day,chunk in panel[panel.date.isin(days)].groupby('date'):
        f=Path(root)/f'XAUUSD_{day:%Y%m%d}.parquet'
        q=pd.read_parquet(f,columns=['time_msc','bid','ask']).sort_values('time_msc')
        q=q[(q.ask>=q.bid)&(q.bid>0)]
        cache={}
        for r in chunk.sort_values('clock').itertuples():
            if not np.isfinite(r.width):continue
            for mode in MODES:
                side=side_for(r,mode)
                if side==0:continue
                for lag in [1,2]:
                    if lag==2 and side!=r.confirmation:continue
                    key=(r.clock,side,lag)
                    if key not in cache:
                        cache[key]=route(r,side,lag,q.time_msc.values,q.bid.values,q.ask.values)
                    outcomes=cache[key]
                    if not outcomes:
                        missing.append((day,*key,mode));continue
                    for style,v in outcomes.items():
                        records.append(dict(date=day,clock=r.clock,model=mode,side=side,lag=lag,style=style,**v))
    paths=pd.DataFrame(records)
    paths.to_csv(OUT/'execution_paths.csv',index=False)
    pd.DataFrame(missing,columns=['day','clock','side','lag','model']).to_csv(OUT/'unfilled.csv',index=False)
    print('missing',len(missing),'max gap',paths.max_gap_ms.max())
    assert (paths.entry_ms-paths.observe_ms>=1000).all()
    assert ((paths.spread<=paths.risk)&(paths.risk<=1)&(paths.spread>=0)).all()
    rows=[];daily={};decomp=[]
    for model,lag,style in product(MODES,[1,2],EXITS):
        tape=paths[(paths.model==model)&(paths.lag==lag)&(paths['style']==style)].sort_values('observe_ms')
        for size in SIZES:
            booked_to=0;fills=[];blocked=0
            for row in tape.itertuples():
                if getattr(row,size)<=0:continue
                if row.observe_ms<=booked_to:
                    blocked+=1
                    continue
                booked_to=row.exit_ms
                fills.append(row.Index)
            sub=tape.loc[fills]
            for fee in ['ret','stress']:
                key=f'{model}:{lag}:{style}:{size}:{fee}'
                r=(sub[fee]*sub[size]).groupby(sub.date).sum().reindex(days,fill_value=0)
                daily[key]=r
                eq=(1+r).cumprod()
                w=r.resample('W-FRI').sum()*10000
                rows.append([key,model,lag,style,size,fee,len(sub),blocked,sub.extended.sum(),sub[size].mean(),
                    w.mean(),(w>=100).sum(),(w<0).sum(),(w==0).sum(),w.drop(w.nlargest(3).index).mean(),
                    (r>=.001).sum(),(r>=.01).sum(),(eq/eq.cummax().clip(lower=1)-1).min()])
            for m,part in sub.groupby('clock'):
                decomp.append([model,lag,style,size,m,len(part),(part.ret*part[size]).sum()*10000])
    a=pd.DataFrame(rows,columns='key model lag style sizing fees trades overlaps extended mean_weight weekly hit100 losses flat ex_top3 day10 day100 DD'.split())
    d=pd.DataFrame(daily)
    d.to_csv(OUT/'execution_daily.csv',index_label='day')
    w=d.resample('W-FRI').sum()*1e4
    b=weights(len(w))@w.values
    a['low'],a['high']=np.quantile(b,[.025,.975],axis=0)
    a.to_csv(OUT/'execution.csv',index=False)
    pd.DataFrame(decomp,columns='model lag exit sizing clock trades totalUSD'.split()).to_csv(OUT/'by_clock.csv',index=False)
    print(a.query('fees=="ret" and style=="adaptive" and lag==2').pivot(index='model',columns='sizing',values='weekly').round(2))
    print(a.nlargest(3,'weekly').round(2).to_string(index=False))
if __name__=='__main__':run(sys.argv[1])
