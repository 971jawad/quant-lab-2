"""Build compressed, signed extrema for adverse drawdown checks from local M1 candles."""
from prepare import read_bars
from execution import ROOT,pd,np,plans,SPLIT,MAIN,subset

if __name__=='__main__':
    t=subset(pd.read_parquet(ROOT/'predictions.parquet'),MAIN)
    direction=np.sign(plans(t)[SPLIT])
    g=read_bars('/tmp/g7','XAU')
    records=[]
    for i in np.flatnonzero(direction):
        r=t.iloc[i]
        bars=g.loc[r.entryUTC:r.exitUTC]
        assert (not r.outage and len(bars)==1+(r.exitUTC-r.entryUTC)/pd.Timedelta(minutes=1))
        assert bars.open.iloc[0]==r.entry and bars.open.iloc[-1]==r.exit
        # Include exit open only. For an intraminute tie assume favorable extreme first.
        a=bars[['high','low']].values.copy()/r.entry
        a[-1]=r.exit/r.entry
        if direction[i]<0:a=a[:,::-1]
        signed=direction[i]*(a-1)*1e4
        # Keep extrema only when they affect ordered peak or trough.
        record=(np.diff(np.maximum.accumulate(signed[:,0]),prepend=-np.inf)>0)
        last=np.maximum.accumulate(np.where(record,np.arange(len(record)),0))
        for j in np.flatnonzero(record):
            k=np.flatnonzero(last==j)
            records.append([i,direction[i],signed[j,0],signed[k,1].min()])
    pd.DataFrame(records,columns=['opportunity','direction','peak_bp','low_bp']).to_parquet(ROOT/'extrema.parquet',index=False)
    print('Extrema',len(records))
