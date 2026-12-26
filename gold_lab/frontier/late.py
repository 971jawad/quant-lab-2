"""Five additional weeks for which no common V12 New York forecast series exists."""
from engine import pd,np,ROOT,quarterly,panel,FEES,stats
from execution import plans,SPLIT,CHANGES
LATE=('2026-11-09','2026-12-11')


def generate():
    from prepare import read_bars,RAW,align,asia,shanghai,fund_options,STAMPS
    g=read_bars('/tmp/g7','XAU')
    c=read_bars(RAW,'USDCNH')
    days=pd.bdate_range(*LATE)
    data=[*fund_options(),shanghai(g,c,0)]
    context=pd.concat([align(s,days,2,k) for s,k in zip(data,STAMPS)],axis=1)
    f=pd.concat([asia(g,c,days,m) for m in (625,865)],ignore_index=True)
    f.join(context,on='date').to_parquet(ROOT/'late_inputs.parquet',index=False)


def main():
    extra=pd.read_parquet(ROOT/'late_inputs.parquet')
    full=pd.concat([panel(),extra],ignore_index=True).sort_values('entryUTC')
    t,audit=quarterly(full)
    assert (audit[audit.quarter.eq('2026Q4')].origin==pd.Timestamp('2026-07-01')).all()
    x=t[t.date.between(*LATE)].reset_index(drop=True)
    assert x.slot.ne('core').all() and x.entryUTC.is_monotonic_increasing
    assert (x[['options_asof','fund_asof','shanghai_asof']].max(axis=1)<x.date).all()
    p=plans(x)[['asia_am','asia_pm',SPLIT,*CHANGES]].rename(columns={SPLIT:'asia_all'})
    out=[]
    for fee in FEES:
        _,f=stats(x,p,LATE,fee)
        out.append(f)
    a=pd.concat(out,ignore_index=True)
    a.to_csv(ROOT/'late_scores.csv',index=False)
    z=x[['date','slot','entryUTC','exitUTC','outage','a7','r7','scale','raw']].copy()
    z.join(p).to_csv(ROOT/'late_audit.csv',index=False)
    print('Opportunities',len(z),'entered',p.asia_all.ne(0).sum())
    print(a[['policy','fee','trades','mean','net','dd','positive','negative']].round(3).to_string(index=False))

if __name__=='__main__':
    import sys
    if '--raw' in sys.argv:generate()
    main()
