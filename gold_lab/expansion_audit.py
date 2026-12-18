from expansion_data import OUT,pd,np
from select_expansion import weights
from expansion_sim import execute

def check_stops():
    # Adverse ties, gaps, completed-bar amendments and short symmetry.
    for d in [1,-1]:
        def test(style,first,second):
            rows=np.array([first,second,[1,1,1]],dtype=float)
            o,h,l=(100+d*rows).T
            if d<0:h,l=l,h
            px,minute,reason,_=execute(o[None,:],h[None,:],l[None,:],d,np.array([.01]),style)
            return round(d*(px[0]-100),4),minute[0],reason[0]
        assert test('3R',[0,4,-1],[2,2,0])==(-1,0,'stop')
        assert test('trail',[0,4,-.5],[3,4,1])==(2,1,'stop')
        assert test('BE',[0,1,-.5],[-3,1,-4])==(-3,1,'gap')
        assert test('stop',[0,2,0],[0,1,0])==(1,2,'time')

def report():
    frozen=pd.read_csv(OUT/'frozen.csv',index_col='model')
    x=pd.read_csv(OUT/'trades.csv',parse_dates=['date'])
    records=[]
    for period,start,end in [('discovery','2021-01-01','2025-12-31'),('reused','2026-02-01','2026-09-30'),('matched','2026-10-01','2026-11-06')]:
        days=pd.bdate_range(start,end)
        for k in frozen.index:
            t=x[x.model==k].set_index('date').loc[start:end]
            # For time-only strategies opposite sides have the same time exit.
            r=t.exitPx/t.px-1
            book={'actual':t.side,'long_leg':t.side.clip(lower=0),'short_leg':t.side.clip(upper=0)}
            if k.endswith(':time'):book.update(always_long=1+t.side*0,always_short=t.side*0-1,opposite=-t.side)
            for name,side in book.items():
                v=(r*side-abs(side)*.0002*(2+r)).reindex(days,fill_value=0)*10000
                w=v.resample('W-FRI').sum()
                if name=='actual':base=w
                delta=weights(len(w))@(base-w).values
                records.append([period,k,name,sum(side!=0),w.mean(),w.mean()-base.mean(),*np.quantile(-delta,[.025,.975])])
    a=pd.DataFrame(records,columns='period model side count weekly difference low high'.split())
    a.to_csv(OUT/'sides.csv',index=False)
    print(a.query('model=="525:v5:now:time"').round(2).to_string(index=False))
    g=pd.read_parquet(OUT/'gross.parquet')
    c=pd.read_parquet(OUT/'cost.parquet')
    effects=[]
    for fee in [1,2,4,8]:
        net=g-fee*c
        for tag,sub in [('discovery',net.loc[:'2025']),('reused',net.loc['2026-02':])]:
            w=sub.resample('W-FRI').sum()*10000
            b=weights(len(w))
            for k in list(frozen.index)+['525:v5:now:runner','525:persist:now:time','525:early:now:time']:
                m,signal,delay,exit=k.split(':')
                for kind,vs in [('entry',f'{m}:{signal}:now:{exit}'),('exit',f'{m}:{signal}:{delay}:time'),('tree',f'{m}:nomacro:{delay}:{exit}'),('v5','525:v5:now:time')]:
                    if k==vs:continue
                    d=w[k]-w[vs]
                    effects.append([tag,fee,k,kind,vs,d.mean(),*np.quantile(b@d.values,[.025,.975])])
    pd.DataFrame(effects,columns='period cost model component control change low high'.split()).to_csv(OUT/'effects.csv',index=False)
    # Score the expansion detector separately from direction or execution.
    f=pd.read_csv(OUT/'signals_extended.csv',parse_dates=['date'])
    quality=[]
    for m,a in f.groupby('clock'):
        for tag,start,end in [('discovery','2021','2025'),('reused','2026-02','2026-09'),('extension','2026-10','2026-12-10')]:
            v=a.set_index('date').loc[start:end].dropna(subset=['probability'])
            for key,sel in [('all',v),('high',v[v.already_high]),('before',v[~v.already_high])]:
                alerts=sel[sel.probability>=.35]
                quality.append([m,tag,key,len(sel),sel.actual.mean(),len(alerts),alerts.actual.mean()])
    pd.DataFrame(quality,columns='clock period regime n base alerts precision'.split()).to_csv(OUT/'detection.csv',index=False)
if __name__=='__main__':
    check_stops()
    report()
