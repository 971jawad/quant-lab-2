"""Isolated $10k paper account. No order API. Run at repository root."""
import json,statistics,math,hashlib,time
from pathlib import Path
from datetime import datetime,timezone
def clock(ms):return datetime.fromtimestamp(ms/1000,timezone.utc)
def update(s,a,m,now):
    obs=s['observations'][-1]
    if a.get('seen')==obs['at']:return
    a['seen']=obs['at']
    a['checks']+=1
    bid,ask=obs.get('bid',0),obs.get('ask',0)
    qt=obs.get('quoteAt')
    if not qt or not 0<bid<=ask or not 0<=now-datetime.fromisoformat(qt.replace('Z','+00:00')).timestamp()<=120:
        a['bad_quotes']+=1
        return
    t=datetime.fromisoformat(qt.replace('Z','+00:00'))
    day=str(t.date())
    minute=t.hour*60+t.minute
    pos=a.get('position')
    fee=.0004
    if pos:
        if bid<=pos['stop'] or minute>=1290 or day!=pos['day']:
            pnl=pos['units']*(bid*(1-fee)-pos['price']*(1+fee))
            a['balance']+=pnl
            a['events'].append([qt,'exit',bid,pnl])
            a['position']=None
        elif bid>=pos['price']+pos['R']:
            pos['stop']=max(pos['stop'],pos['price']*(1+fee)/(1-fee),bid-2*pos['R'])
        return
    b=s['bars']['xauusd']
    if len(b)<1801:return
    stamp=b[-1][0]+900000
    end=clock(stamp)
    if a.get('boundary')==stamp or end>t:return
    a['boundary']=stamp
    if not 75<=end.hour*60+end.minute<1260 or a.get('day')==str(end.date()):return
    a['eligible']+=1
    if (t-end).total_seconds()>150:a['late']+=1
    if b[-1][4]<=max(i[2] for i in b[-1801:-1]):return
    a['day']=str(end.date())
    c=[i[4] for i in b]
    trend=c[-1]/c[-97]-1
    vol=statistics.stdev(c[i]/c[i-1]-1 for i in range(-96,0))
    z=[trend,vol,(c[-1]-b[-1][1])/c[-1],trend*vol,clock(b[-1][0]).hour,c[-1]/c[-481]-1,1]
    score=m['bias']+sum(x*y for x,y in zip(z,m['coef']))
    reason='skip'
    if score>m['threshold'] and (t-end).total_seconds()<=150 and a['balance']>0:
        risk=max(.005*c[-1],2*statistics.mean(i[2]-i[3] for i in b[-20:]))
        a['position']=dict(price=ask,units=min(10000,a['balance'])/ask,day=day,R=risk,stop=ask-risk)
        reason='entry'
    a['events'].append([qt,reason,ask,score])

if __name__=='__main__':
    root=Path(__file__).parent
    path=root/'shadow.json'
    spec=(root/'frozen.json').read_bytes()
    digest=hashlib.sha256(Path(__file__).read_bytes()+spec).hexdigest()
    a=json.loads(path.read_text()) if path.exists() else dict(version=digest,balance=10000,events=[],checks=0,late=0,eligible=0,bad_quotes=0)
    if a['version']!=digest:raise ValueError('Frozen account changed')
    update(json.loads(Path('docs/gold-m15/state.json').read_text()),a,json.loads(spec),time.time())
    path.write_text(json.dumps(a,indent=2))
