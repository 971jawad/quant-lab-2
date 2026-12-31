"""Forward observations only. Wait for the market clock and never reconstruct a missed fill."""
import time,sys,subprocess,os
from datetime import date,datetime,timedelta
from account import (MIN,ROOT,json,initial,digest,iso,valid,log,enter,mark,close,LIMIT)
from seed import NY,clock,volatility,sample
from model import read,features,signal,recheck,np
from daily import fetch
STATE=ROOT.parent/'docs/gold-ny/state.json'
ERRORS=(ValueError,TimeoutError,subprocess.SubprocessError,ConnectionError,KeyError,IndexError,OSError)

def now():
    return time.time_ns()//1_000_000

def wait(target):
    time.sleep(max(0,target-now())/1000)

def save(s):
    temp=STATE.with_suffix('.tmp')
    temp.write_text(json.dumps(s,allow_nan=False,indent=2)+'\n')
    os.replace(temp,STATE)
    print(s['updated'],s['status'],flush=True)
    if '--publish' in sys.argv:
        subprocess.run(['bash',str(ROOT/'persist.sh')],cwd=ROOT.parent,check=True)

def retry(operation,until,delay=3):
    problem='deadline elapsed'
    while now()<=until:
        try:return operation()
        except ERRORS as exc:problem=type(exc).__name__+' '+str(exc)[:100]
        if now()+1000*delay>until:break
        time.sleep(delay)
    raise TimeoutError(problem)

def quote(after,until):
    def obtain():
        q=sample('quote',timeout=10)
        if not valid(q,now(),after):raise ValueError('No fresh post-decision bid/ask')
        return q
    wait(after)
    return retry(obtain,until,2)

def bars(end,count,silver_count=60):
    if now()<end:raise ValueError('Unfinished minute')
    z=sample('bars',end-count*MIN,end,timeout=16)
    def take(key,n):
        rows=z[key][-n:]
        if len(rows)!=n or any(r[0]!=end-(n-i)*MIN for i,r in enumerate(rows)):
            raise ValueError('Minute gap in '+key)
        return rows
    return take('gold',count),take('silver',silver_count),z['finalMinuteTicks']

def boundary(s,d):
    values=[]
    for i in range(1,100):
        day=d-timedelta(days=i)
        if day.weekday()<5:values.append(s['volatility'].get(str(day)))
        if len(values)==60:break
    finite=[v for v in values if v is not None and np.isfinite(v) and v>0]
    if len(finite)<30:raise ValueError('Insufficient earlier mornings')
    return float(np.quantile(finite,.75))

def observe(s,d,probe):
    t=clock(d)
    today=str(d)
    if s.get('lastSession')==today and not probe:return
    # A diagnostic after the window can update the volatility history only.
    if probe or now()>=t+MIN or s['registeredMs']>=t:
        late=now()>=t+MIN
        try:
            ds=fetch(d)
            end=min(t,now()//MIN*MIN-MIN)
            g,silver,ticks=retry(lambda:bars(end,120,120),now()+30000)
            if late:s['volatility'].setdefault(today,volatility(g))
            q=quote(now(),now()+30000)
            kind='FEED_CHECK' if probe else 'MISSED_ENTRY'
            log(s,now(),kind,day=today,quote=q,asof=ds['asof'],through=iso(end),gold=len(g),silver=len(silver),finalMinuteTicks=ticks)
        except ERRORS as exc:
            log(s,now(),'DATA_UNAVAILABLE',day=today,detail=str(exc)[:160])
            save(s)
            raise
        if late and not probe:s['lastSession']=today
        save(s)
        if not probe:raise RuntimeError('The observer missed the New York decision window')
        return
    if d.weekday()>=5:return
    if t-now()>100*MIN:return
    if t-now()>4*MIN:
        # This readiness check never supplies a model input or an execution price.
        # Even a failed preflight must leave enough time for the scheduled live retry.
        health={}
        try:
            end=now()//MIN*MIN
            gold,silver,counts=retry(lambda:bars(end,120,120),now()+26000)
            health.update(through=iso(end),gold=len(gold),silver=len(silver),finalMinuteTicks=counts)
            health['quote']=quote(now(),now()+15000)
        except ERRORS as exc:
            health['warning']=str(exc)[:140]
        log(s,now(),'ARMED',day=today,decisionAt=iso(t),run=os.getenv('GITHUB_RUN_ID'),**health)
        save(s)
    wait(t-8*MIN)
    try:
        ds=retry(lambda:fetch(d),t+15000,20)
    except ERRORS as exc:
        log(s,now(),'MISSED_ENTRY',day=today,detail='Daily data: '+str(exc)[:160])
        s['lastSession']=today
        save(s)
        raise
    if t-now()>3*MIN:
        log(s,now(),'INPUTS_READY',day=today,decisionAt=iso(t),asof=ds['asof'],run=os.getenv('GITHUB_RUN_ID'))
        save(s)
    try:
        wait(t+1300)
        g,sv,ticks=retry(lambda:bars(t,120,120),t+48000,2)
        row,scale,prior=features(d,g,sv,ds['values'])
        threshold=boundary(s,d)
        s['volatility'][today]=row['vol']
        decision=signal(read(),row,scale) if row['vol']>threshold else dict(side=0)
        decided=now()
        if decided>=t+MIN:raise TimeoutError('Signal computed too late')
        log(s,decided,'DECISION',day=today,inputs=row,asof=ds['asof'],volThreshold=threshold,
            scale=scale,decision=decision,through=iso(t),finalMinuteTicks=ticks)
        if not decision['side']:
            log(s,now(),'NO_SIGNAL',day=today)
        else:
            q=quote(t+MIN,t+MIN+LIMIT)
            enter(s,d,now(),decided,q,decision,prior)
    except ERRORS as exc:
        log(s,now(),'MISSED_ENTRY',day=today,detail=str(exc)[:160])
    s['lastSession']=today
    save(s)
    if s['status']=='MISSED_ENTRY':raise RuntimeError('Skipped entry on data or timing failure')

def checkpoint(s,m):
    p=s['position'];h=p['nextCheck']
    due=p['scheduled']+h*MIN
    if h==240:
        p.update(exitDue=due,reason='TIME_LIMIT')
        return
    cutoff=due-MIN
    wait(cutoff+1300)
    try:
        g,sv,ticks=retry(lambda:bars(cutoff,max(120,h-1)),due-10000,3)
        result=recheck(m,date.fromisoformat(p['day']),g,sv,p['initial'],p['entryMid'],h,p['side'])
        result['finalMinuteTicks']=ticks
        if now()>=due:raise TimeoutError('Late checkpoint')
    except ERRORS as exc:
        result=dict(close=True,detail=str(exc)[:160])
    p['checks'].append(dict(elapsed=h,**result))
    log(s,now(),'CHECKPOINT',elapsed=h,**result)
    if result['close']:
        p.update(exitDue=due,reason='DATA_GAP' if 'detail' in result else 'WINNER_RECHECK')
    else:p['nextCheck']+=30

def manage(s):
    m=read()
    while s['position']:
        p=s['position']
        if p['exitDue'] is None and now()>=p['scheduled']+240*MIN:
            p.update(exitDue=p['scheduled']+240*MIN,reason='LATE_RECOVERY')
        if p['exitDue'] is not None:
            due=p['exitDue']
            try:
                q=quote(due,max(due,now())+90000)
                close(s,now(),q)
            except ERRORS:
                log(s,now(),'EXIT_PENDING',due=iso(due))
                save(s)
                raise
            save(s)
            return
        action=p['scheduled']+(p['nextCheck']-1)*MIN
        if now()+45000>=action:
            checkpoint(s,m)
            save(s)
            continue
        check=min(action,now()+5*MIN)
        wait(check)
        if now()+45000>=action:continue
        try:
            q=quote(now(),now()+15000)
            mark(s,now(),q)
            log(s,now(),'MONITORING',quote=q)
        except ERRORS:log(s,now(),'MISSING_MARK')
        save(s)

def main():
    if '--publish' in sys.argv and os.environ.get('GITHUB_ACTIONS')!='true':
        raise RuntimeError('Publishing is restricted to the scheduled observer')
    registered=initial(now())
    s=json.loads(STATE.read_text()) if STATE.exists() else registered
    if s['fingerprint']!=digest():raise RuntimeError('Frozen code or model changed. Keep the existing ledger intact.')
    d=datetime.now(NY).date()
    if s['position']:manage(s)
    if s['position'] is None:observe(s,d,'--probe' in sys.argv)
    if s['position']:manage(s)

if __name__=='__main__':main()
