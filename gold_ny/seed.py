"""Historical warmup only. Store prior same-clock volatility, never hypothetical fills."""
from datetime import date,time,datetime,timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from statistics import stdev
import subprocess,json
ROOT=Path(__file__).resolve().parent
NY=ZoneInfo('America/New_York')
def clock(d):
    return int(datetime.combine(d,time(8,45),NY).timestamp()*1000)
def sample(mode,*args,timeout=22):
    resp=subprocess.run(['node',str(ROOT/'feed.mjs'),mode,*map(str,args)],timeout=timeout,capture_output=True,check=True)
    return json.loads(resp.stdout)
def volatility(rows):
    closes=[r[4] for r in rows[-61:]]
    return stdev(y/x-1 for x,y in zip(closes,closes[1:]))
def main():
    stamp=date(2026,12,29)
    out={}
    while len(out)<60:
        stamp-=timedelta(days=1)
        if stamp.weekday()>4:continue
        t=clock(stamp)
        for attempt in range(2):
            try:
                bars=sample('seed',t-61*60000,t)
                if len(bars)==61 and all(b[0]==t-(61-i)*60000 for i,b in enumerate(bars)):
                    out[stamp.isoformat()]=volatility(bars)
                    break
            except Exception as exc:print('retry',stamp,type(exc).__name__,flush=True)
        else:out[stamp.isoformat()]=None
        print(stamp,len(out),out[stamp.isoformat()],flush=True)
        (ROOT/'warmup.json').write_text(json.dumps(out,sort_keys=True,indent=2)+'\n')
if __name__=='__main__':main()
