"""Audit raw timestamps and units before inferring any lag."""
from prepare import ROOT,Path,sys,early
from get_data import jobs
import pandas as pd
import numpy as np
SYMBOLS=["XAU","XAG","EUR","USD","USB"]
NY="America/New_York"

def inputs(root,sym,lo,hi):
    t=1 if sym in SYMBOLS[:2] else 5
    iterator=early if hi<2010 else jobs
    files=sorted(p for p,u in iterator(root) if p.name.startswith("OANDA_"+sym)
                 and lo<=int(p.name.split("_")[-1][:4])<=hi)
    assert len(files)==(hi-lo+1)*12-2*(lo==2006)
    x=pd.concat(pd.read_parquet(f,columns=["time","open","close"]) for f in files)
    x.index=pd.to_datetime(x.pop("time"),unit="s",utc=True)
    assert x.index.is_unique and x.index.is_monotonic_increasing and (x>0).all().all()
    return x,t

def audit(root,lo,hi):
    rows=[]
    for yr in range(lo,hi+1):
        marks={}
        for sym in SYMBOLS:
            bars,t=inputs(root,sym,yr,yr)
            c=bars.close.shift(freq=f"{t}min")
            c=c[c.index.minute%5==0]
            marks[sym]=c/c.shift(freq="5min")-1
        df=pd.DataFrame(marks)
        offsets=[-300,-240,-180,-120,-60,-15,-10,-5,0,5,10,15,60,120,180,240,300]
        for sym,side in zip(SYMBOLS[1:],[1,1,-1,1]):
            r=df[sym]*side
            scores=np.array([df.XAU.corr(r.shift(freq=f"{m}min")) for m in offsets])
            hour=r.abs().groupby(r.index.tz_convert(NY).strftime("%H:%M")).mean()
            rows.append([yr,sym,r.count(),offsets[np.nanargmax(abs(scores))],np.nanmax(abs(scores)),hour.idxmax(),*scores])
    return pd.DataFrame(rows,columns=["year","asset","n","peak_shift_min","peak_abs","largest_avg_NY_end"]+
            [f"shift{m}" for m in offsets])
if __name__=="__main__":
    out=pd.concat([audit(Path(sys.argv[1]),2010,2026),audit(Path(sys.argv[2]),2006,2009)],ignore_index=True)
    out.to_csv(ROOT/"clock.csv",index=False)
    print(out.pivot(index="year",columns="asset",values=["shift0","peak_shift_min"]).round(3).to_string())
