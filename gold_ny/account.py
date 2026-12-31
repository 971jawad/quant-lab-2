"""A matched pair of simulated accounts. Only validated observed quotes can move cash."""
from datetime import datetime,timezone
import math,json,hashlib
from model import ROOT
from seed import clock
BOOKS=('V12','V13')
MIN=60000
LIMIT=60_000
def iso(ms):
    return datetime.fromtimestamp(ms/1000,timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')

def digest():
    h=hashlib.sha256()
    for name in ('account.py','model.py','daily.py','seed.py','feed.mjs','candles.mjs','frozen.json','warmup.json','observer.py','requirements.txt','package-lock.json'):
        h.update(name.encode()+b'\0'+(ROOT/name).read_bytes())
    return h.hexdigest()

def initial(now):
    return dict(version='gold-ny-1',started=iso(now),registeredMs=now,fingerprint=digest(),status='REGISTERED',
            data='Dukascopy M1 bid/ask midpoints and observed ticks, FRED, Cboe and GLD',
            execution='Paper only. Observed spread plus 1 bp per fill. Stress doubles the spread and the extra fee.',
            volatility=json.loads((ROOT/'warmup.json').read_text()),observations=[],position=None,
            books={k:dict(balance=10000.,equity=10000.,peak=10000.,maxObservedDD=0.,trades=[]) for k in BOOKS})

def log(s,now,kind,**data):
    s['status']=kind
    s['updated']=iso(now)
    s['observations'].append(dict(at=s['updated'],event=kind,**data))

def valid(q,now,earliest):
    return (isinstance(q.get('ms'),int) and earliest<=q['ms']<=now and now-q['ms']<=15000
            and math.isfinite(q.get('ask',float('nan'))) and 0<q.get('bid',0)<=q['ask'])

def price(q,direction,stress=False):
    px=q['ask'] if direction>0 else q['bid']
    if stress:px+=direction*(q['ask']-q['bid'])/2
    return px

def enter(s,d,now,decided,q,decision,prior):
    due=clock(d)+MIN
    side=decision['side']
    if (s['position'] or s.get('lastSession')==d.isoformat() or s['registeredMs']>=clock(d)
        or not clock(d)<=decided<due or now>due+LIMIT or not valid(q,now,due)
        or side not in (-1,1)):raise ValueError('Invalid or repeated entry')
    fills={}
    for name in BOOKS:
        size=decision[name]
        capital=min(10000.,s['books'][name]['balance'])
        if size not in (.5,1.,1.5,2.) or capital<=0:raise ValueError('Risk limit')
        notional=size*capital
        fills[name]=dict(tier=size,notional=notional,ounces=notional/price(q,side))
    s['lastSession']=d.isoformat()
    s['position']=dict(day=d.isoformat(),side=side,entry=q,entryPrice=price(q,side),
        entryMid=(q['ask']+q['bid'])/2,entryAt=iso(q['ms']),scheduled=due,entryDelayMs=q['ms']-due,
        decisionAt=iso(decided),decision=decision,fills=fills,initial=prior,nextCheck=90,checks=[],exitDue=None)
    log(s,now,'OPEN',side=side,fills=fills,quote=q,delayMs=q['ms']-due)
    mark(s,now,q)

def pnl(p,name,q,stress=False):
    side=p['side']
    opening=price(p['entry'],side,stress)
    closing=price(q,-side,stress)
    fee=.0002 if stress else .0001
    return p['fills'][name]['ounces']*(side*(closing-opening)-fee*(opening+closing))

def mark(s,now,q):
    p=s['position']
    if not valid(q,now,p.get('lastMark',p['entry'])['ms']):raise ValueError('Stale mark')
    p['lastMark']=q
    for name,b in s['books'].items():
        b['equity']=b['balance']+pnl(p,name,q)
        b['peak']=max(b['equity'],b['peak'])
        b['maxObservedDD']=max(b['maxObservedDD'],1-b['equity']/b['peak'])

def close(s,now,q):
    p=s['position']
    if not p or p['exitDue'] is None or not valid(q,now,p['exitDue']):raise ValueError('Invalid exit')
    mark(s,now,q)
    for name,b in s['books'].items():
        b['balance']=b['equity']
        b['trades'].append(dict(day=p['day'],side=p['side'],entry=p['entryAt'],exit=iso(q['ms']),
            entryPrice=p['entryPrice'],exitPrice=price(q,-p['side']),entryDelayMs=p['entryDelayMs'],
            exitDelayMs=q['ms']-p['exitDue'],reason=p['reason'],pnl=pnl(p,name,q),stressPnl=pnl(p,name,q,True),
            balance=b['balance'],**p['fills'][name]))
    log(s,now,'CLOSED',quote=q,reason=p['reason'],delayMs=q['ms']-p['exitDue'])
    s['position']=None
