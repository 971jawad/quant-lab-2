"""Post-hoc controls. Use daily blocks and compare on common dates."""
from expansion_data import pd,np,OUT
from select_expansion import weights
def main():
    d=pd.read_csv(OUT/'execution_daily.csv',index_col=0,parse_dates=True)
    w=d.resample('W-FRI').sum()*10000
    b=weights(len(w))
    rows=[]
    for k in w:
        model,lag,style,size,fees=k.split(':')
        for label,ref in [('confirmation',(model,'1',style,size,fees)),
                          ('trailing',(model,lag,'timed',size,fees)),
                          ('extension',(model,lag,'trail',size,fees)),
                          ('sizing',(model,lag,style,'fixed',fees)),
                          ('spread alone',(model,lag,style,'fees_only',fees))]:
            if label=='spread alone' and size!='spread':continue
            if label=='extension' and style!='adaptive':continue
            if label=='trailing' and style!='trail':continue
            name=':'.join(ref)
            if k==name:continue
            delta=w[k]-w[name]
            rows.append((k,label,name,delta.mean(),*np.quantile(b@delta.values,[.025,.975])))
    pd.DataFrame(rows,columns='variant effect reference change low high'.split()).to_csv(OUT/'quote_effects.csv',index=False)
    frame=pd.read_csv(OUT/'barriers.csv',parse_dates=['date']).set_index(['clock','date'])
    candle=pd.concat([pd.read_parquet(OUT/('paths'+suffix+'.parquet')) for suffix in ['','_extended']])
    results=[]
    for lag in ['now','confirm1']:
        x=candle[(candle.entry==lag)&(candle['style']=='time')&candle.allowed&candle.clock.isin([240,525,630,780])].copy()
        x=x.join(frame[['side','high_now']],on=['clock','date'],rsuffix='_signal')
        for model,side in [('before',x.side_signal*(~x.high_now)),('active',x.side_signal*x.high_now),('opposite',-x.side_signal*x.high_now)]:
            trades=x[x.side==side]
            assert not trades.duplicated(['date','clock']).any()
            for bp in (1,2,4,8):
                r=trades.side*(trades.exitPx/trades.px-1)-bp/10000*(1+trades.exitPx/trades.px)
                day=r.groupby(trades.date).sum().reindex(pd.bdate_range('2021-01-01','2026-12-10'),fill_value=0)
                for period,s in [('discovery',day.loc[:'2025']),('reused',day.loc['2026-02':'2026-09']),('extension',day.loc['2026-10':])]:
                    v=s.resample('W-FRI').sum()*1e4
                    lo,hi=np.quantile(weights(len(v))@v.values,[.025,.975])
                    eq=(1+s).cumprod()
                    results.append([lag,model,bp,period,len(s),s.ne(0).sum(),v.mean(),v.drop(v.nlargest(3).index).mean(),(v>=100).sum(),
                                    (eq/eq.cummax().clip(lower=1)-1).min(),lo,hi])
    a=pd.DataFrame(results,columns='entry model bp period days active_days weekly ex_top3 hit100 DD low high'.split())
    a.to_csv(OUT/'direction_test.csv',index=False)
    print(a.query("entry=='now' and bp==2").round(2).to_string(index=False))
if __name__=='__main__':main()
